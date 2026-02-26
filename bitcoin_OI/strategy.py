"""
OI Gravity Strategy - Main Orchestration Class

Integrates all components:
- DataFetcher: OHLCV + OI data acquisition
- Indicators: Technical indicator calculation
- SignalGenerator: OI-based signal generation (3 setups)
- RiskManager: Position sizing and risk management
- Backtester: Realistic backtesting engine

Provides high-level API for data preparation, signal generation,
backtesting, and results export.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import yaml

from data_fetcher import DataFetcher
from indicators import (
    add_all_indicators, classify_session, classify_volatility_regime,
    calculate_max_pain, calculate_pcr, classify_oi_levels,
    assess_oi_clarity, compute_oi_changes,
)
from signals import SignalGenerator, OIMap, Signal
from risk_manager import RiskManager
from backtest import Backtester

logger = logging.getLogger(__name__)


class OIGravityStrategy:
    """Main strategy class integrating all OI Gravity components."""

    def __init__(self, config_path: str):
        """
        Initialize strategy with config file.

        Args:
            config_path: Path to config.yaml
        """
        self.config_path = config_path
        self.config = self.load_config(config_path)

        # Initialize components
        self.data_fetcher = DataFetcher(self.config)
        self.signal_generator = SignalGenerator(self.config)

        bt_cfg = self.config.get("backtesting", {})
        initial_capital = bt_cfg.get("initial_capital", 50000)
        self.risk_manager = RiskManager(self.config, initial_capital)
        self.backtester = Backtester(self.config, initial_capital)

        # Data storage
        self.data: Dict[str, pd.DataFrame] = {}
        self.signals: List[Signal] = []
        self.oi_maps: Dict[pd.Timestamp, OIMap] = {}
        self.results: Optional[dict] = None

        logger.info(f"OI Gravity Strategy initialized (capital=${initial_capital:,.0f})")

    def load_config(self, config_path: str) -> dict:
        """Load configuration from YAML file."""
        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")

        with open(path, "r") as f:
            config = yaml.safe_load(f)

        self._validate_config(config)
        logger.info(f"Config loaded: {config.get('strategy', {}).get('name', 'Unknown')}")
        return config

    def _validate_config(self, config: dict):
        """Validate configuration parameters."""
        required = ["strategy", "indicators", "risk", "setups"]
        for field in required:
            if field not in config:
                raise ValueError(f"Missing required config section: {field}")

        risk = config.get("risk", {})
        if risk.get("risk_per_trade_pct", 0) > 5:
            logger.warning("Risk per trade > 5% is very aggressive")
        if risk.get("max_leverage", 0) > 10:
            logger.warning("Max leverage > 10x is extremely risky")

    # =========================================================================
    # Data Preparation
    # =========================================================================

    def prepare_data(self, symbol: str, start_date: str, end_date: str):
        """
        Fetch and prepare all required data:
        - Multi-timeframe OHLCV (15m, 1H, 4H)
        - Calculate all indicators
        - Generate mock OI data for backtesting
        - Compute regime and session classifications
        """
        logger.info(f"Preparing data: {symbol} from {start_date} to {end_date}")

        # Fetch multi-timeframe data
        timeframes = ["15m", "1h", "4h"]
        self.data = self.data_fetcher.fetch_multiple_timeframes(
            symbol, timeframes, start_date, end_date
        )

        # Add all technical indicators
        self.data = add_all_indicators(self.data, self.config)

        # Generate volatility regime series from 1H ATR
        if "1h" in self.data and "volatility_regime" in self.data["1h"].columns:
            logger.info("Volatility regime classification complete")

        # Generate mock OI and funding data for backtesting
        self._prepare_oi_data()
        self._prepare_funding_data()

        # Session classification for 15m bars
        self._prepare_session_data()

        logger.info("Data preparation complete")
        for tf, df in self.data.items():
            logger.info(f"  {tf}: {len(df)} bars, columns: {list(df.columns)}")

    def _prepare_oi_data(self):
        """
        Build OI maps for each 15m bar.

        Mode is controlled by config oi_data.mode:
          'deribit_snapshots' - use accumulated Deribit live snapshots (best quality,
                                requires running collect_oi_snapshots.py for 30+ days)
          'binance_proxy'     - derive options OI from free Binance futures OI snapshot
                                + real funding rates + OHLCV volume profile (default)
          'deribit_live'      - fetch current Deribit options chain each bar
                                (very slow, paper/live trading only, not for backtests)
          'mock'              - fully synthetic OI (fastest, no API calls)
        """
        if "15m" not in self.data:
            return

        df = self.data["15m"]
        oi_cfg = self.config.get("oi_data", {})
        mode = oi_cfg.get("mode", "binance_proxy")
        logger.info(f"Building OI maps (mode={mode})...")

        # ---- Pre-load data depending on mode ----
        futures_oi_df = pd.DataFrame()
        ls_df = pd.DataFrame()
        deribit_hist = pd.DataFrame()

        if mode == "deribit_snapshots":
            db_path = oi_cfg.get("db_path", "oi_gravity.db")
            # Load all snapshots in the DB (not just the backtest date range)
            # so we can always find the nearest real snapshot for any bar
            from oi_database import OIDatabase
            _db = OIDatabase(db_path)
            _stats = _db.stats()
            if _stats.get("n_snapshots", 0) == 0:
                raise RuntimeError(
                    "No Deribit OI snapshots in database. "
                    "Run: python collect_oi_snapshots.py --once  (or wait for Task Scheduler)"
                )
            deribit_hist = self.data_fetcher.load_deribit_oi_history(
                _stats["oldest"], _stats["newest"], db_path
            )
            logger.info(
                f"Loaded {_stats['n_snapshots']} real Deribit snapshots "
                f"({_stats['oldest']} → {_stats['newest']})"
            )

        if mode == "binance_proxy":
            symbol = oi_cfg.get("binance_symbol", "BTCUSDT")
            period = oi_cfg.get("oi_period", "1h")

            futures_oi_df = self.data_fetcher.fetch_binance_futures_oi_history(symbol, period)
            ls_df = self.data_fetcher.fetch_binance_long_short_ratio(symbol, "1h")

            if futures_oi_df.empty:
                logger.warning("Binance futures OI returned empty — falling back to mock")
                mode = "mock"
            else:
                logger.info(f"Loaded {len(futures_oi_df)} futures OI bars for proxy derivation")

        oi_maps = {}
        prev_oi = None

        # Build OI map every 2 bars (30 min) to match strategy spec
        for idx in range(0, len(df), 2):
            row = df.iloc[idx]
            spot = row["close"]
            ts = row["timestamp"]

            if mode == "deribit_snapshots" and not deribit_hist.empty:
                # Find the nearest real snapshot to this bar (no time cutoff — always real)
                before = deribit_hist[deribit_hist["snapshot_ts"] <= ts]
                after  = deribit_hist[deribit_hist["snapshot_ts"] >  ts]

                if not before.empty and not after.empty:
                    # Pick whichever is closer
                    snap_ts = before["snapshot_ts"].iloc[-1]
                    snap_ts_after = after["snapshot_ts"].iloc[0]
                    if (ts - snap_ts).total_seconds() <= (snap_ts_after - ts).total_seconds():
                        best_ts = snap_ts
                    else:
                        best_ts = snap_ts_after
                elif not before.empty:
                    best_ts = before["snapshot_ts"].iloc[-1]
                else:
                    best_ts = after["snapshot_ts"].iloc[0]

                snap_rows = deribit_hist[deribit_hist["snapshot_ts"] == best_ts]
                snap_df = snap_rows[["strike", "call_oi", "put_oi", "total_oi"]].copy()
                # Re-center strikes if price moved >5% since snapshot
                snap_spot = float(snap_rows["spot_price"].iloc[-1])
                if abs(snap_spot - spot) / spot > 0.05:
                    ratio = spot / snap_spot
                    snap_df["strike"] = (snap_df["strike"] * ratio / 1000).round() * 1000
                oi_df = snap_df.groupby("strike").sum().reset_index()

            elif mode == "binance_proxy" and not futures_oi_df.empty:
                # Slice futures OI up to this bar (last 48 bars = ~12h context)
                fut_slice = futures_oi_df[futures_oi_df["timestamp"] <= ts].tail(48)
                price_slice = df.iloc[max(0, idx - 48):idx + 1]

                # Get funding and L/S ratio at this timestamp
                funding = row.get("funding_rate", 0.0)
                ls_ratio = 1.0
                if not ls_df.empty:
                    ls_at_ts = ls_df[ls_df["timestamp"] <= ts]
                    if not ls_at_ts.empty:
                        ls_ratio = float(ls_at_ts.iloc[-1]["ls_ratio"])

                oi_df = self.data_fetcher.derive_options_oi_from_futures(
                    fut_slice, price_slice, spot, funding, ls_ratio
                )

            elif mode == "deribit_live":
                oi_df = self.data_fetcher.fetch_deribit_options_oi_live(spot)

            else:
                oi_df = self.data_fetcher._generate_mock_oi(spot)

            # Build OI map with previous snapshot for change analysis
            oi_map = self.signal_generator.build_oi_map(oi_df, spot, prev_oi, ts)

            oi_maps[ts] = oi_map
            # Also map the next bar to same OI map
            if idx + 1 < len(df):
                oi_maps[df.iloc[idx + 1]["timestamp"]] = oi_map

            prev_oi = oi_df

        self.oi_maps = oi_maps
        logger.info(f"Built {len(set(id(v) for v in oi_maps.values()))} unique OI maps")

    def _prepare_funding_data(self):
        """
        Prepare funding rate series for backtesting.
        In binance_proxy mode, uses real Binance historical funding rates (every 8h).
        Otherwise generates mock funding.
        """
        if "15m" not in self.data:
            return

        df = self.data["15m"]
        oi_cfg = self.config.get("oi_data", {})
        mode = oi_cfg.get("mode", "mock")

        if mode in ("binance_proxy", "deribit_snapshots"):
            symbol = oi_cfg.get("binance_symbol", "BTCUSDT")
            start_ts = df["timestamp"].min().strftime("%Y-%m-%d")
            end_ts = df["timestamp"].max().strftime("%Y-%m-%d")

            funding_series = self.data_fetcher.fetch_binance_funding_history(
                symbol, start_ts, end_ts
            )

            if not funding_series.empty:
                # Funding is every 8h — forward-fill to match 15m bars
                funding_aligned = funding_series.reindex(
                    df["timestamp"], method="ffill"
                ).fillna(0.0)
                df["funding_rate"] = funding_aligned.values
                logger.info(f"Applied real Binance funding rates ({len(funding_series)} entries)")
                self.data["15m"] = df
                return

            logger.warning("Real funding history empty — using mock funding")

        # Default: mock funding (only reached in 'mock' mode or if Binance funding fails)
        funding = self.data_fetcher.generate_mock_funding_series(df["timestamp"])
        df["funding_rate"] = funding.values
        self.data["15m"] = df

    def _prepare_session_data(self):
        """Classify each 15m bar by session type."""
        if "15m" not in self.data:
            return

        df = self.data["15m"]
        sessions = []
        session_mults = []
        for _, row in df.iterrows():
            s_type, s_mult = classify_session(row["timestamp"], self.config)
            sessions.append(s_type)
            session_mults.append(s_mult)

        df["session_type"] = sessions
        df["session_mult"] = session_mults
        self.data["15m"] = df

    # =========================================================================
    # Signal Generation
    # =========================================================================

    def generate_signals(self) -> pd.DataFrame:
        """
        Generate all entry signals by scanning each 15m bar.

        Returns DataFrame with signal information.
        """
        logger.info("Generating trading signals...")

        df_15m = self.data.get("15m")
        df_1h = self.data.get("1h")
        df_4h = self.data.get("4h")

        if df_15m is None or df_1h is None or df_4h is None:
            raise ValueError("Missing required timeframe data. Run prepare_data first.")

        all_signals = []
        signals_by_time = {}

        # Need enough history for indicators
        min_bars = 30

        for idx in range(min_bars, len(df_15m)):
            row = df_15m.iloc[idx]
            ts = row["timestamp"]
            spot = row["close"]

            # Get OI map for this time
            oi_map = self.oi_maps.get(ts)
            if oi_map is None:
                continue

            # Skip if no valid map
            if oi_map.clarity == "NO_MAP":
                continue

            # Get regime
            regime = "NORMAL"
            # Find closest 1H bar
            h1_before = df_1h[df_1h["timestamp"] <= ts]
            if len(h1_before) > 0:
                regime = h1_before.iloc[-1].get("volatility_regime", "NORMAL")

            # Get session
            session_type = row.get("session_type", "PREFERRED")

            # Get funding
            funding = row.get("funding_rate", 0.0)

            # Get liquidation clusters (mock)
            liq_clusters = self.data_fetcher._generate_mock_liquidations(spot)

            # Generate signals
            signals = self.signal_generator.generate_signals(
                oi_map, spot,
                df_15m.iloc[max(0, idx - 30):idx + 1],  # Last 30 bars context
                h1_before.tail(20) if len(h1_before) >= 20 else h1_before,
                df_4h[df_4h["timestamp"] <= ts].tail(10),
                liq_clusters, funding, regime, session_type
            )

            if signals:
                signals_by_time[ts] = signals
                for sig in signals:
                    all_signals.append({
                        "timestamp": ts,
                        "setup": sig.setup,
                        "direction": sig.direction,
                        "entry_price": sig.entry_price,
                        "stop_loss": sig.stop_loss,
                        "confidence": sig.confidence,
                        "regime": regime,
                        "session": session_type,
                        "oi_clarity": oi_map.clarity,
                        "pcr": oi_map.pcr,
                        "max_pain": oi_map.max_pain,
                    })

        self.signals = all_signals
        self._signals_by_time = signals_by_time

        signals_df = pd.DataFrame(all_signals) if all_signals else pd.DataFrame()
        logger.info(f"Generated {len(all_signals)} signals "
                     f"({len(signals_by_time)} unique timestamps)")

        if all_signals:
            for setup in ["A", "B", "C"]:
                count = sum(1 for s in all_signals if s["setup"] == setup)
                if count > 0:
                    logger.info(f"  Setup {setup}: {count} signals")

        return signals_df

    # =========================================================================
    # Backtesting
    # =========================================================================

    def backtest(self) -> dict:
        """
        Run complete backtest using generated signals.

        Returns dict with results, trades, equity_curve, metrics.
        """
        if not hasattr(self, "_signals_by_time") or not self._signals_by_time:
            logger.warning("No signals generated. Run generate_signals first.")
            return {}

        logger.info("Running backtest...")

        # Reset risk manager
        bt_cfg = self.config.get("backtesting", {})
        initial_capital = bt_cfg.get("initial_capital", 50000)
        self.risk_manager = RiskManager(self.config, initial_capital)

        # Build regime and session series indexed by timestamp
        df_15m = self.data["15m"]
        df_1h = self.data["1h"]

        regime_series = pd.Series("NORMAL", index=df_15m["timestamp"])
        for idx, row in df_15m.iterrows():
            h1_before = df_1h[df_1h["timestamp"] <= row["timestamp"]]
            if len(h1_before) > 0:
                regime_series.iloc[idx] = h1_before.iloc[-1].get("volatility_regime", "NORMAL")

        session_series = pd.Series(
            df_15m["session_type"].values,
            index=df_15m["timestamp"]
        )

        funding_series = pd.Series(
            df_15m["funding_rate"].values,
            index=df_15m["timestamp"]
        )

        # Build OI clarity dict
        oi_info = {}
        for ts, oi_map in self.oi_maps.items():
            oi_info[ts] = {"clarity": oi_map.clarity}

        # Run backtest
        self.results = self.backtester.run(
            signals_by_time=self._signals_by_time,
            data_15m=df_15m,
            data_1h=df_1h,
            risk_manager=self.risk_manager,
            oi_maps=oi_info,
            regime_series=regime_series,
            session_series=session_series,
            funding_series=funding_series,
        )

        return self.results

    # =========================================================================
    # Reporting
    # =========================================================================

    def print_performance_report(self):
        """Print formatted performance metrics."""
        if not self.results:
            logger.warning("No backtest results. Run backtest first.")
            return

        metrics = self.results.get("metrics", {})
        trades = self.results.get("trades", [])

        print("\n" + "=" * 65)
        print("  OI GRAVITY STRATEGY - BACKTEST RESULTS")
        print("=" * 65)

        print(f"\n  Initial Capital:     ${metrics.get('initial_capital', 0):>12,.2f}")
        print(f"  Final Capital:       ${metrics.get('final_capital', 0):>12,.2f}")
        print(f"  Total Return:        ${metrics.get('total_return', 0):>12,.2f}  "
              f"({metrics.get('total_return_pct', 0):+.2f}%)")

        print(f"\n  {'-' * 61}")
        print(f"  TRADE STATISTICS")
        print(f"  {'-' * 61}")
        print(f"  Total Trades:        {metrics.get('total_trades', 0):>8}")
        print(f"  Win Rate:            {metrics.get('win_rate', 0):>7.1f}%")
        print(f"  Profit Factor:       {metrics.get('profit_factor', 0):>8.2f}")
        print(f"  Avg Win:             ${metrics.get('avg_win', 0):>12,.2f}")
        print(f"  Avg Loss:            ${metrics.get('avg_loss', 0):>12,.2f}")
        print(f"  Best Trade:          ${metrics.get('best_trade', 0):>12,.2f}")
        print(f"  Worst Trade:         ${metrics.get('worst_trade', 0):>12,.2f}")
        print(f"  Total Fees:          ${metrics.get('total_fees', 0):>12,.2f}")

        print(f"\n  {'-' * 61}")
        print(f"  RISK METRICS")
        print(f"  {'-' * 61}")
        print(f"  Max Drawdown:        {metrics.get('max_drawdown_pct', 0):>7.2f}%")
        print(f"  Sharpe Ratio:        {metrics.get('sharpe_ratio', 0):>8.2f}")
        print(f"  Sortino Ratio:       {metrics.get('sortino_ratio', 0):>8.2f}")
        print(f"  Calmar Ratio:        {metrics.get('calmar_ratio', 0):>8.2f}")
        print(f"  Recovery Factor:     {metrics.get('recovery_factor', 0):>8.2f}")
        print(f"  Max Consec Wins:     {metrics.get('max_consecutive_wins', 0):>8}")
        print(f"  Max Consec Losses:   {metrics.get('max_consecutive_losses', 0):>8}")
        print(f"  Avg Hold Time:       {metrics.get('avg_hold_time_hours', 0):>6.1f}h")

        # Setup breakdown
        setup_breakdown = metrics.get("setup_breakdown", {})
        if setup_breakdown:
            print(f"\n  {'-' * 61}")
            print(f"  SETUP BREAKDOWN")
            print(f"  {'-' * 61}")
            print(f"  {'Setup':<12} {'Trades':>8} {'Win%':>8} {'Total PnL':>12} {'Avg PnL':>10} {'Avg R:R':>8}")
            for setup, data in sorted(setup_breakdown.items()):
                name = {"A": "Magnet Pull", "B": "Breakout", "C": "Div Fade"}.get(setup, setup)
                print(f"  {name:<12} {data['count']:>8} {data['win_rate']:>7.1f}% "
                      f"${data['total_pnl']:>11,.2f} ${data['avg_pnl']:>9,.2f} "
                      f"{data.get('avg_rr', 0):>7.2f}")

        print(f"\n{'=' * 65}\n")

    # =========================================================================
    # Visualization Helpers
    # =========================================================================

    def plot_equity_curve(self, save_path: str = None):
        """Plot equity curve using visualizations module."""
        if not self.results:
            return
        from visualizations import plot_equity_curve
        equity = self.results.get("equity_curve")
        trades = self.results.get("trades")
        if equity is not None:
            plot_equity_curve(equity["equity"], trades, save_path=save_path)

    def plot_drawdown(self, save_path: str = None):
        """Plot drawdown chart."""
        if not self.results:
            return
        from visualizations import plot_drawdown
        equity = self.results.get("equity_curve")
        if equity is not None:
            plot_drawdown(equity["equity"], save_path=save_path)

    def plot_trades_on_chart(self, num_trades: int = 20, save_path: str = None):
        """Plot price chart with trade entry/exit markers."""
        if not self.results:
            return
        from visualizations import plot_trades_on_chart
        df = self.data.get("15m")
        trades = self.results.get("trades")
        if df is not None and trades:
            plot_trades_on_chart(df, trades, num_trades=num_trades, save_path=save_path)

    # =========================================================================
    # Export
    # =========================================================================

    def export_results(self, output_dir: str):
        """
        Export all results:
        - trades.csv
        - equity_curve.csv
        - metrics.json
        - config_used.yaml
        """
        if not self.results:
            logger.warning("No results to export")
            return

        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        # Trades CSV
        trades = self.results.get("trades", [])
        if trades:
            self.backtester.export_trades(trades, str(out / "trades.csv"))

        # Equity curve
        equity = self.results.get("equity_curve")
        if equity is not None:
            self.backtester.export_equity_curve(equity, str(out / "equity_curve.csv"))

        # Metrics JSON
        metrics = self.results.get("metrics", {})
        with open(out / "metrics.json", "w") as f:
            json.dump(metrics, f, indent=2, default=str)
        logger.info(f"Exported metrics to {out / 'metrics.json'}")

        # Config used
        with open(out / "config_used.yaml", "w") as f:
            yaml.dump(self.config, f, default_flow_style=False)
        logger.info(f"Exported config to {out / 'config_used.yaml'}")

        logger.info(f"All results exported to {output_dir}/")
