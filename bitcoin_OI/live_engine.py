"""
OI Gravity Live Data Engine
============================
Background thread that continuously fetches real-time market data:
  - BTC price + 24h stats from Binance Futures REST
  - Latest 15m / 1h / 4h OHLCV candles from Binance Futures
  - Live Deribit options OI snapshot (every 5 min)
  - Historical OI snapshots from SQLite database (last 48h)

Runs signal generation on each new bar and exposes shared state
via get_state() for the Dash dashboard to poll.
"""

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd
import requests

logger = logging.getLogger(__name__)


class LiveEngine:
    """Real-time data engine for the OI Gravity live dashboard."""

    # Refresh intervals (seconds)
    PRICE_INTERVAL   = 15     # BTC spot + 24h stats
    OHLCV_INTERVAL   = 60     # OHLCV candles + signal generation
    OI_INTERVAL      = 300    # Deribit live OI snapshot (5 min)
    DB_HISTORY_INTERVAL = 1800  # Reload DB OI history (30 min)

    def __init__(self, config: dict, db_path: str = "oi_gravity.db"):
        self.config = config
        self.db_path = db_path

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "OIGravityLive/1.0"})

        # Last fetch timestamps (monotonic)
        self._last_price_t   = 0.0
        self._last_ohlcv_t   = 0.0
        self._last_oi_t      = 0.0
        self._last_db_t      = 0.0

        # Shared state — read by Dash via get_state()
        self._state = {
            # Price
            "price":              0.0,
            "price_change_pct":   0.0,
            "price_high_24h":     0.0,
            "price_low_24h":      0.0,
            "volume_24h_btc":     0.0,
            "funding_rate":       0.0,
            # OHLCV
            "ohlcv_15m":          pd.DataFrame(),
            "ohlcv_1h":           pd.DataFrame(),
            "ohlcv_4h":           pd.DataFrame(),
            # OI
            "oi_df":              pd.DataFrame(),   # current live OI strike table
            "oi_map":             None,             # OIMap object
            "oi_history":         pd.DataFrame(),   # last 48h from DB
            "max_pain_series":    pd.DataFrame(),   # computed from DB history
            # Signal
            "signal":             None,             # latest Signal object
            # DB
            "db_stats":           {},
            # Meta
            "last_price_update":  None,
            "last_ohlcv_update":  None,
            "last_oi_update":     None,
            "error":              None,
            "ready":              False,
        }

    # =========================================================================
    # Public API
    # =========================================================================

    def start(self):
        """Start background data collection thread."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="LiveEngine"
        )
        self._thread.start()
        logger.info("LiveEngine started")

    def stop(self):
        """Stop background thread."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=10)
        logger.info("LiveEngine stopped")

    def get_state(self) -> dict:
        """Return a shallow copy of current state (thread-safe)."""
        with self._lock:
            return dict(self._state)

    # =========================================================================
    # Background Loop
    # =========================================================================

    def _run(self):
        """Main refresh loop — runs every 5 seconds, dispatches tasks."""
        logger.info("LiveEngine loop starting…")
        # Immediate first fetch on startup
        try:
            self._fetch_price()
            self._fetch_ohlcv()
            self._fetch_oi()
            self._load_db_history()
            self._run_signals()
            with self._lock:
                self._state["ready"] = True
        except Exception as exc:
            logger.error(f"LiveEngine startup fetch failed: {exc}", exc_info=True)

        while not self._stop_event.is_set():
            now = time.monotonic()
            try:
                if now - self._last_price_t >= self.PRICE_INTERVAL:
                    self._fetch_price()
                    self._last_price_t = time.monotonic()

                if now - self._last_ohlcv_t >= self.OHLCV_INTERVAL:
                    self._fetch_ohlcv()
                    self._run_signals()
                    self._last_ohlcv_t = time.monotonic()

                if now - self._last_oi_t >= self.OI_INTERVAL:
                    self._fetch_oi()
                    self._run_signals()
                    self._last_oi_t = time.monotonic()

                if now - self._last_db_t >= self.DB_HISTORY_INTERVAL:
                    self._load_db_history()
                    self._last_db_t = time.monotonic()

            except Exception as exc:
                logger.error(f"LiveEngine loop error: {exc}", exc_info=True)
                with self._lock:
                    self._state["error"] = str(exc)

            self._stop_event.wait(timeout=5)

    # =========================================================================
    # Price Fetch
    # =========================================================================

    def _fetch_price(self):
        """Fetch current BTC price + 24h stats + funding rate from Binance."""
        try:
            resp = self._session.get(
                "https://fapi.binance.com/fapi/v1/ticker/24hr",
                params={"symbol": "BTCUSDT"}, timeout=8
            )
            resp.raise_for_status()
            d = resp.json()

            price       = float(d.get("lastPrice", 0))
            change_pct  = float(d.get("priceChangePercent", 0))
            high_24h    = float(d.get("highPrice", 0))
            low_24h     = float(d.get("lowPrice", 0))
            vol_24h     = float(d.get("volume", 0))   # in BTC

            funding = self._fetch_funding_rate()

            with self._lock:
                self._state.update({
                    "price":             price,
                    "price_change_pct":  change_pct,
                    "price_high_24h":    high_24h,
                    "price_low_24h":     low_24h,
                    "volume_24h_btc":    vol_24h,
                    "funding_rate":      funding,
                    "last_price_update": datetime.now(timezone.utc),
                })

            logger.debug(f"Price: ${price:,.0f} ({change_pct:+.2f}%) funding={funding*100:.4f}%")

        except Exception as exc:
            logger.warning(f"Price fetch failed: {exc}")

    def _fetch_funding_rate(self) -> float:
        try:
            resp = self._session.get(
                "https://fapi.binance.com/fapi/v1/premiumIndex",
                params={"symbol": "BTCUSDT"}, timeout=6
            )
            resp.raise_for_status()
            return float(resp.json().get("lastFundingRate", 0))
        except Exception:
            with self._lock:
                return self._state.get("funding_rate", 0.0)

    # =========================================================================
    # OHLCV Fetch
    # =========================================================================

    def _fetch_ohlcv(self):
        """Fetch 15m (500), 1h (200), 4h (100) candles from Binance Futures."""
        try:
            from indicators import add_all_indicators

            tf_limits = {"15m": 500, "1h": 200, "4h": 100}
            new_data = {}

            for tf, limit in tf_limits.items():
                resp = self._session.get(
                    "https://fapi.binance.com/fapi/v1/klines",
                    params={"symbol": "BTCUSDT", "interval": tf, "limit": limit},
                    timeout=12
                )
                resp.raise_for_status()
                raw = resp.json()

                cols = ["timestamp", "open", "high", "low", "close", "volume",
                        "close_time", "qv", "trades", "tbv", "tqv", "ignore"]
                df = pd.DataFrame(raw, columns=cols)[
                    ["timestamp", "open", "high", "low", "close", "volume"]
                ].copy()

                for col in ["open", "high", "low", "close", "volume"]:
                    df[col] = pd.to_numeric(df[col])
                df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)

                # Drop the last (still-forming) bar
                df = df.iloc[:-1].reset_index(drop=True)
                new_data[tf] = df

            # Calculate all technical indicators
            new_data = add_all_indicators(new_data, self.config)

            with self._lock:
                self._state["ohlcv_15m"]         = new_data.get("15m", pd.DataFrame())
                self._state["ohlcv_1h"]           = new_data.get("1h", pd.DataFrame())
                self._state["ohlcv_4h"]           = new_data.get("4h", pd.DataFrame())
                self._state["last_ohlcv_update"]  = datetime.now(timezone.utc)

            n15 = len(new_data.get("15m", []))
            logger.debug(f"OHLCV updated: 15m={n15} bars")

        except Exception as exc:
            logger.warning(f"OHLCV fetch failed: {exc}", exc_info=True)

    # =========================================================================
    # Live OI Fetch (Deribit)
    # =========================================================================

    def _fetch_oi(self):
        """Fetch current Deribit options OI and build OI map."""
        try:
            from data_fetcher import DataFetcher
            from signals import SignalGenerator

            with self._lock:
                spot     = self._state.get("price", 0.0) or 90000.0
                prev_oi  = self._state.get("oi_df", pd.DataFrame())

            if spot <= 0:
                return

            fetcher   = DataFetcher(self.config)
            oi_df     = fetcher.fetch_deribit_options_oi_live(spot)

            if oi_df.empty:
                logger.warning("Live OI returned empty — keeping previous OI map")
                return

            sig_gen   = SignalGenerator(self.config)
            prev      = prev_oi if not prev_oi.empty else None
            ts        = pd.Timestamp.now("UTC")
            oi_map    = sig_gen.build_oi_map(oi_df, spot, prev, ts)

            with self._lock:
                self._state["oi_df"]         = oi_df
                self._state["oi_map"]        = oi_map
                self._state["last_oi_update"] = datetime.now(timezone.utc)

            logger.info(
                f"Live OI: {len(oi_df)} strikes, "
                f"max_pain=${oi_map.max_pain:,.0f}, "
                f"PCR={oi_map.pcr:.2f} ({oi_map.pcr_bias})"
            )

        except Exception as exc:
            logger.warning(f"OI fetch failed: {exc}", exc_info=True)

    # =========================================================================
    # DB OI History
    # =========================================================================

    def _load_db_history(self):
        """Load last 48h of OI snapshots from SQLite and compute max pain series."""
        try:
            from oi_database import OIDatabase

            db    = OIDatabase(self.db_path)
            stats = db.stats()

            end_dt   = pd.Timestamp.now("UTC")
            start_dt = end_dt - pd.Timedelta(hours=48)

            history = db.load_range(
                start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            )

            # Compute max pain at each snapshot for rolling chart
            max_pain_series = _compute_max_pain_series(history)

            with self._lock:
                self._state["oi_history"]      = history
                self._state["max_pain_series"]  = max_pain_series
                self._state["db_stats"]         = stats

            n_snaps = stats.get("n_snapshots", 0)
            logger.info(
                f"DB history: {len(history)} rows across {n_snaps} total snapshots"
            )

        except Exception as exc:
            logger.warning(f"DB history load failed: {exc}")

    # =========================================================================
    # Signal Generation
    # =========================================================================

    def _run_signals(self):
        """Run signal generation on the latest 15m bar using current OI map."""
        try:
            from signals import SignalGenerator
            from indicators import classify_session

            with self._lock:
                df_15m   = self._state.get("ohlcv_15m", pd.DataFrame())
                df_1h    = self._state.get("ohlcv_1h", pd.DataFrame())
                df_4h    = self._state.get("ohlcv_4h", pd.DataFrame())
                oi_map   = self._state.get("oi_map")
                spot     = self._state.get("price", 0.0)
                funding  = self._state.get("funding_rate", 0.0)

            # Need enough bars and a valid OI map
            if df_15m.empty or len(df_15m) < 30 or oi_map is None:
                return
            if oi_map.clarity == "NO_MAP":
                return

            sig_gen = SignalGenerator(self.config)

            last_row  = df_15m.iloc[-1]
            last_ts   = last_row["timestamp"]
            if not spot:
                spot  = float(last_row["close"])

            # Context slices
            ctx_15m = df_15m.tail(30).reset_index(drop=True)
            ctx_1h  = df_1h.tail(20).reset_index(drop=True) if not df_1h.empty else pd.DataFrame()
            ctx_4h  = df_4h.tail(10).reset_index(drop=True) if not df_4h.empty else pd.DataFrame()

            # Volatility regime from 1H
            regime = "NORMAL"
            if not ctx_1h.empty and "volatility_regime" in ctx_1h.columns:
                regime = ctx_1h.iloc[-1].get("volatility_regime", "NORMAL")

            # Session type
            session_type, _ = classify_session(last_ts, self.config)

            # Mock liquidation clusters (no CoinGlass key)
            from data_fetcher import DataFetcher
            fetcher = DataFetcher(self.config)
            liq_clusters = fetcher._generate_mock_liquidations(spot)

            signals = sig_gen.generate_signals(
                oi_map, spot, ctx_15m, ctx_1h, ctx_4h,
                liq_clusters, funding, regime, session_type
            )

            best = max(signals, key=lambda s: s.confidence) if signals else None

            with self._lock:
                self._state["signal"] = best

            if best:
                logger.info(
                    f"Signal: Setup {best.setup} {best.direction} "
                    f"@ ${best.entry_price:,.0f}  conf={best.confidence}"
                )

        except Exception as exc:
            logger.debug(f"Signal generation failed: {exc}", exc_info=True)


# =============================================================================
# Helpers
# =============================================================================

def _compute_max_pain_series(history: pd.DataFrame) -> pd.DataFrame:
    """
    Given DB OI history, compute max pain at each snapshot timestamp.
    Returns DataFrame with columns: snapshot_ts, max_pain, spot_price, pcr
    """
    if history.empty:
        return pd.DataFrame(columns=["snapshot_ts", "max_pain", "spot_price", "pcr"])

    rows = []
    for ts, grp in history.groupby("snapshot_ts"):
        if grp.empty:
            continue

        # Max pain: strike that minimises total option value at expiry
        strikes = grp["strike"].values
        call_oi = grp["call_oi"].values
        put_oi  = grp["put_oi"].values

        if len(strikes) == 0:
            continue

        pains = []
        for s in strikes:
            call_val = np.sum(call_oi * np.maximum(s - strikes, 0))
            put_val  = np.sum(put_oi  * np.maximum(strikes - s, 0))
            pains.append(call_val + put_val)

        max_pain_idx = int(np.argmin(pains))
        max_pain     = float(strikes[max_pain_idx])

        total_put  = float(put_oi.sum())
        total_call = float(call_oi.sum())
        pcr = total_put / total_call if total_call > 0 else 1.0

        spot = float(grp["spot_price"].iloc[0])
        rows.append({
            "snapshot_ts": ts,
            "max_pain":    max_pain,
            "spot_price":  spot,
            "pcr":         pcr,
        })

    if not rows:
        return pd.DataFrame(columns=["snapshot_ts", "max_pain", "spot_price", "pcr"])

    df = pd.DataFrame(rows).sort_values("snapshot_ts").reset_index(drop=True)
    df["snapshot_ts"] = pd.to_datetime(df["snapshot_ts"], utc=True)
    return df
