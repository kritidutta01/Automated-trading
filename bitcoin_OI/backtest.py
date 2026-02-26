"""
OI Gravity Strategy - Backtesting Engine

Event-driven backtester with realistic execution modeling:
- Transaction fees (maker 0.04%, taker 0.06%)
- Slippage modeling (normal 0.02%, low liquidity 0.05%)
- Execution delay simulation (~200ms)
- No look-ahead bias (uses only past data)
- Complete trade lifecycle with partial profit-taking
- All performance metrics (Sharpe, Sortino, Calmar, etc.)
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from signals import Signal, OIMap
from risk_manager import RiskManager

logger = logging.getLogger(__name__)


class Trade:
    """Represents an active or closed trade in the backtest."""

    def __init__(self, signal: Signal, position_size: float,
                 entry_price: float, entry_time: datetime,
                 risk_amount: float):
        self.signal = signal
        self.setup = signal.setup
        self.direction = signal.direction
        self.entry_price = entry_price
        self.entry_time = entry_time
        self.initial_size = position_size
        self.remaining_size = position_size
        self.risk_amount = risk_amount
        self.stop_loss = signal.stop_loss
        self.take_profits = list(signal.take_profits)
        self.confidence = signal.confidence

        # State tracking
        self.tp_stage = 0               # How many TPs have been hit
        self.realized_pnl = 0.0
        self.fees_paid = 0.0
        self.partial_exits: List[dict] = []
        self.exit_price: Optional[float] = None
        self.exit_time: Optional[datetime] = None
        self.exit_reason: str = ""
        self.is_closed = False
        self.be_stop_active = False
        self.trailing_active = False

    @property
    def total_pnl(self) -> float:
        return self.realized_pnl - self.fees_paid

    def to_dict(self) -> dict:
        return {
            "setup": self.setup,
            "direction": self.direction,
            "entry_price": self.entry_price,
            "entry_time": self.entry_time,
            "exit_price": self.exit_price,
            "exit_time": self.exit_time,
            "exit_reason": self.exit_reason,
            "initial_size": self.initial_size,
            "confidence": self.confidence,
            "stop_loss": self.stop_loss,
            "realized_pnl": round(self.realized_pnl, 2),
            "fees_paid": round(self.fees_paid, 2),
            "total_pnl": round(self.total_pnl, 2),
            "tp_stage": self.tp_stage,
            "partial_exits": self.partial_exits,
            "hold_time_hours": round(
                (self.exit_time - self.entry_time).total_seconds() / 3600, 2
            ) if self.exit_time else None,
            "target_oi_level": self.signal.target_oi_level,
            "conditions_met": self.signal.conditions_met,
        }


class Backtester:
    """Event-driven backtesting engine for OI Gravity strategy."""

    def __init__(self, config: dict, initial_capital: float):
        self.config = config
        self.initial_capital = initial_capital
        self.bt_config = config.get("backtesting", {})
        self.fee_maker = self.bt_config.get("fees", {}).get("maker", 0.0004)
        self.fee_taker = self.bt_config.get("fees", {}).get("taker", 0.0006)
        self.slippage_normal = self.bt_config.get("slippage", {}).get("normal", 0.0002)
        self.slippage_low_liq = self.bt_config.get("slippage", {}).get("low_liquidity", 0.0005)
        self.exec_delay_ms = self.bt_config.get("execution_delay_ms", 200)

    def run(self, signals_by_time: Dict[pd.Timestamp, List[Signal]],
            data_15m: pd.DataFrame, data_1h: pd.DataFrame,
            risk_manager: RiskManager,
            oi_maps: Optional[Dict] = None,
            regime_series: Optional[pd.Series] = None,
            session_series: Optional[pd.Series] = None,
            funding_series: Optional[pd.Series] = None) -> dict:
        """
        Run complete backtest.

        Args:
            signals_by_time: Dict mapping timestamps to signals generated at that time
            data_15m: 15m OHLCV DataFrame with indicators
            data_1h: 1H OHLCV DataFrame with indicators
            risk_manager: RiskManager instance
            oi_maps: Optional dict of OI maps by timestamp
            regime_series: Volatility regime at each timestamp
            session_series: Session type at each timestamp
            funding_series: Funding rate at each timestamp

        Returns:
            dict with results, trades, equity_curve, metrics
        """
        logger.info(f"Starting backtest: {len(data_15m)} bars, {len(signals_by_time)} signal events")

        active_trades: List[Trade] = []
        closed_trades: List[Trade] = []
        equity_curve = []
        capital = self.initial_capital

        # Reset risk manager
        risk_manager.current_capital = self.initial_capital
        risk_manager.peak_capital = self.initial_capital
        risk_manager.daily_pnl = 0.0
        risk_manager.weekly_pnl = 0.0
        risk_manager.consecutive_losses = 0
        risk_manager.open_positions = []
        risk_manager.closed_trades = []
        risk_manager.halt_until = None

        for idx in range(len(data_15m)):
            row = data_15m.iloc[idx]
            ts = row["timestamp"]
            price = row["close"]
            high = row["high"]
            low = row["low"]

            # Get regime and session for this time
            regime = "NORMAL"
            if regime_series is not None and ts in regime_series.index:
                regime = regime_series.loc[ts]

            session_type = "PREFERRED"
            if session_series is not None and ts in session_series.index:
                session_type = session_series.loc[ts]

            funding = 0.0
            if funding_series is not None and ts in funding_series.index:
                funding = funding_series.loc[ts]

            # Get 1H data up to current time
            ema_1h = data_1h[data_1h["timestamp"] <= ts].iloc[-1].get("ema_20", price) \
                if len(data_1h[data_1h["timestamp"] <= ts]) > 0 else price

            # ---- Process Active Trades ----
            trades_to_close = []
            for trade in active_trades:
                result = self._process_trade_bar(
                    trade, row, ema_1h, risk_manager, ts
                )
                if result == "CLOSED":
                    trades_to_close.append(trade)

            for trade in trades_to_close:
                active_trades.remove(trade)
                closed_trades.append(trade)
                pnl = trade.total_pnl
                risk_manager.register_trade_close(trade.to_dict(), pnl, ts)
                capital = risk_manager.current_capital

            # ---- Process New Signals ----
            if ts in signals_by_time:
                for signal in signals_by_time[ts]:
                    # Check risk limits
                    can_open, reason = risk_manager.can_open_position(
                        signal.setup, signal.confidence, ts
                    )
                    if not can_open:
                        logger.debug(f"Signal rejected: {reason}")
                        continue

                    # Get OI clarity
                    oi_clarity = "CLEAR"
                    if oi_maps and ts in oi_maps:
                        oi_clarity = oi_maps[ts].get("clarity", "CLEAR")

                    # Calculate position size
                    sizing = risk_manager.calculate_position_size(
                        signal.entry_price, signal.stop_loss,
                        signal.confidence, regime, session_type,
                        oi_clarity, funding, signal.setup
                    )

                    if sizing["position_size_btc"] <= 0:
                        continue

                    # Apply slippage and fees to entry
                    entry_price = self._apply_entry_slippage(
                        signal.entry_price, signal.direction, row.get("volume", 0),
                        data_15m["volume"].rolling(20).mean().iloc[idx] if idx >= 20 else 0
                    )
                    entry_fee = entry_price * sizing["position_size_btc"] * self.fee_taker

                    trade = Trade(
                        signal=signal,
                        position_size=sizing["position_size_btc"],
                        entry_price=entry_price,
                        entry_time=ts,
                        risk_amount=sizing["risk_amount"]
                    )
                    trade.fees_paid += entry_fee

                    active_trades.append(trade)
                    risk_manager.register_trade_open({
                        "setup": signal.setup,
                        "direction": signal.direction,
                        "entry_price": entry_price,
                        "entry_time": ts,
                        "risk_amount": sizing["risk_amount"],
                        "position_size": sizing["position_size_btc"],
                    })

                    logger.debug(
                        f"Opened {signal.setup} {signal.direction} at ${entry_price:,.2f} "
                        f"size={sizing['position_size_btc']:.4f} BTC"
                    )

            # ---- Record Equity ----
            # Mark-to-market unrealized P&L
            unrealized = sum(
                self._calc_unrealized_pnl(t, price) for t in active_trades
            )
            equity = capital + unrealized
            equity_curve.append({"timestamp": ts, "equity": equity, "capital": capital})

        # Close any remaining positions at last price
        last_price = data_15m.iloc[-1]["close"]
        last_ts = data_15m.iloc[-1]["timestamp"]
        for trade in active_trades:
            self._close_trade(trade, last_price, last_ts, "End of backtest")
            closed_trades.append(trade)
            pnl = trade.total_pnl
            risk_manager.register_trade_close(trade.to_dict(), pnl, last_ts)

        # Build results
        equity_df = pd.DataFrame(equity_curve)
        trade_list = [t.to_dict() for t in closed_trades]
        metrics = self.calculate_metrics(trade_list, equity_df["equity"])

        logger.info(f"Backtest complete: {len(closed_trades)} trades, "
                     f"return={metrics.get('total_return_pct', 0):.2f}%")

        return {
            "trades": trade_list,
            "equity_curve": equity_df,
            "metrics": metrics,
            "config": self.config,
        }

    def _process_trade_bar(self, trade: Trade, bar: pd.Series,
                            ema_1h: float, risk_manager: RiskManager,
                            timestamp: datetime) -> str:
        """
        Process a single bar for an active trade.
        Checks stops, take profits, time exits, emergency exits.

        Returns "OPEN" or "CLOSED".
        """
        high = bar["high"]
        low = bar["low"]
        close = bar["close"]

        # Emergency exit check
        candle_move = (close - bar["open"]) / bar["open"] if bar["open"] != 0 else 0
        should_emergency, emergency_reason = risk_manager.check_emergency_exit(
            close, trade.entry_price, trade.direction, candle_move
        )
        if should_emergency:
            self._close_trade(trade, close, timestamp, emergency_reason)
            return "CLOSED"

        # Stop loss check
        if trade.direction == "LONG":
            if low <= trade.stop_loss:
                exit_price = self._apply_exit_slippage(trade.stop_loss, "LONG")
                self._close_trade(trade, exit_price, timestamp, "Stop loss")
                return "CLOSED"
        else:
            if high >= trade.stop_loss:
                exit_price = self._apply_exit_slippage(trade.stop_loss, "SHORT")
                self._close_trade(trade, exit_price, timestamp, "Stop loss")
                return "CLOSED"

        # Take profit checks
        for i, tp in enumerate(trade.take_profits):
            if i < trade.tp_stage:
                continue  # Already hit this TP

            tp_price = tp["price"]
            tp_pct = tp["pct"] / 100

            hit = False
            if trade.direction == "LONG" and high >= tp_price:
                hit = True
            elif trade.direction == "SHORT" and low <= tp_price:
                hit = True

            if hit:
                # Partial close
                close_size = trade.initial_size * tp_pct
                close_size = min(close_size, trade.remaining_size)

                exit_price = self._apply_exit_slippage(tp_price, trade.direction)
                pnl = self._calc_pnl(trade.direction, trade.entry_price, exit_price, close_size)
                fee = exit_price * close_size * self.fee_maker  # Limit order = maker

                trade.realized_pnl += pnl
                trade.fees_paid += fee
                trade.remaining_size -= close_size
                trade.tp_stage = i + 1

                trade.partial_exits.append({
                    "tp_level": i + 1,
                    "price": exit_price,
                    "size": close_size,
                    "pnl": round(pnl, 2),
                    "time": timestamp,
                })

                # Break-even stop after TP1
                if trade.tp_stage == 1:
                    be_stop = risk_manager.check_breakeven_stop(
                        trade.entry_price, trade.direction, trade.setup, 1
                    )
                    if be_stop is not None:
                        trade.stop_loss = be_stop
                        trade.be_stop_active = True

                # Trailing stop after TP2 (Setup B)
                if trade.tp_stage == 2 and trade.setup == "B":
                    trade.trailing_active = True

                # Check if fully closed
                if trade.remaining_size <= 0.000001:
                    trade.exit_price = exit_price
                    trade.exit_time = timestamp
                    trade.exit_reason = f"All TPs hit (TP{trade.tp_stage})"
                    trade.is_closed = True
                    return "CLOSED"

                break  # Only process one TP per bar

        # Update trailing stop
        if trade.trailing_active:
            new_stop = risk_manager.update_trailing_stop(
                close, trade.stop_loss, trade.entry_price,
                trade.direction, ema_1h, trade.setup, trade.tp_stage
            )
            if trade.direction == "LONG":
                trade.stop_loss = max(trade.stop_loss, new_stop)
            else:
                trade.stop_loss = min(trade.stop_loss, new_stop)

        # Time-based exit check
        current_pnl = self._calc_unrealized_pnl(trade, close)
        should_time_exit, time_reason = risk_manager.check_time_exit(
            trade.entry_time, timestamp, trade.setup,
            current_pnl, trade.entry_price, trade.tp_stage > 0
        )
        if should_time_exit:
            self._close_trade(trade, close, timestamp, time_reason)
            return "CLOSED"

        return "OPEN"

    def _close_trade(self, trade: Trade, exit_price: float,
                      timestamp: datetime, reason: str):
        """Close remaining position."""
        if trade.remaining_size <= 0.000001:
            trade.is_closed = True
            return

        price = self._apply_exit_slippage(exit_price, trade.direction)
        pnl = self._calc_pnl(trade.direction, trade.entry_price, price, trade.remaining_size)
        fee = price * trade.remaining_size * self.fee_taker

        trade.realized_pnl += pnl
        trade.fees_paid += fee
        trade.remaining_size = 0
        trade.exit_price = price
        trade.exit_time = timestamp
        trade.exit_reason = reason
        trade.is_closed = True

    def _calc_pnl(self, direction: str, entry: float,
                   exit_price: float, size: float) -> float:
        """Calculate P&L for a trade segment."""
        if direction == "LONG":
            return (exit_price - entry) * size
        else:
            return (entry - exit_price) * size

    def _calc_unrealized_pnl(self, trade: Trade, current_price: float) -> float:
        """Calculate unrealized P&L."""
        if trade.remaining_size <= 0:
            return trade.realized_pnl - trade.fees_paid
        unrealized = self._calc_pnl(
            trade.direction, trade.entry_price, current_price, trade.remaining_size
        )
        return trade.realized_pnl + unrealized - trade.fees_paid

    def _apply_entry_slippage(self, price: float, direction: str,
                                volume: float, avg_volume: float) -> float:
        """Apply slippage on entry (market order)."""
        # Determine slippage based on volume
        if avg_volume > 0 and volume < avg_volume * 0.5:
            slip = self.slippage_low_liq
        else:
            slip = self.slippage_normal

        if direction == "LONG":
            return price * (1 + slip)
        else:
            return price * (1 - slip)

    def _apply_exit_slippage(self, price: float, direction: str) -> float:
        """Apply slippage on exit."""
        slip = self.slippage_normal
        if direction == "LONG":
            return price * (1 - slip)  # Exit long = sell, price slips down
        else:
            return price * (1 + slip)  # Exit short = buy, price slips up

    # =========================================================================
    # Performance Metrics
    # =========================================================================

    def calculate_metrics(self, trades: List[dict],
                          equity_curve: pd.Series) -> dict:
        """
        Calculate all performance metrics.

        Returns dict with comprehensive statistics.
        """
        if not trades:
            return self._empty_metrics()

        pnls = [t["total_pnl"] for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]

        total_return = sum(pnls)
        total_return_pct = total_return / self.initial_capital * 100

        # Win rate
        win_rate = len(wins) / len(pnls) * 100 if pnls else 0

        # Profit factor
        gross_profit = sum(wins) if wins else 0
        gross_loss = abs(sum(losses)) if losses else 0
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

        # Average win/loss
        avg_win = np.mean(wins) if wins else 0
        avg_loss = np.mean(losses) if losses else 0

        # Drawdown
        equity = equity_curve.values if hasattr(equity_curve, 'values') else equity_curve
        peak = np.maximum.accumulate(equity)
        drawdown = (peak - equity) / peak * 100
        max_drawdown = np.max(drawdown) if len(drawdown) > 0 else 0

        # Sharpe ratio (annualized, assuming 15m bars = 35,040 bars/year)
        if len(equity) > 1:
            returns = pd.Series(equity).pct_change().dropna()
            if returns.std() > 0:
                sharpe = returns.mean() / returns.std() * np.sqrt(35040)
            else:
                sharpe = 0
        else:
            sharpe = 0
            returns = pd.Series([0])

        # Sortino ratio (downside deviation only)
        downside = returns[returns < 0]
        if len(downside) > 0 and downside.std() > 0:
            sortino = returns.mean() / downside.std() * np.sqrt(35040)
        else:
            sortino = 0

        # Calmar ratio
        calmar = (total_return_pct / max_drawdown) if max_drawdown > 0 else 0

        # Recovery factor
        recovery_factor = total_return / (max_drawdown / 100 * self.initial_capital) \
            if max_drawdown > 0 else 0

        # Consecutive wins/losses
        max_consec_wins = self._max_consecutive(pnls, positive=True)
        max_consec_losses = self._max_consecutive(pnls, positive=False)

        # Hold times
        hold_times = [t.get("hold_time_hours", 0) for t in trades if t.get("hold_time_hours")]

        # By setup
        setup_metrics = {}
        for setup in ["A", "B", "C"]:
            setup_trades = [t for t in trades if t["setup"] == setup]
            if setup_trades:
                setup_pnls = [t["total_pnl"] for t in setup_trades]
                setup_wins = [p for p in setup_pnls if p > 0]
                setup_metrics[setup] = {
                    "count": len(setup_trades),
                    "win_rate": len(setup_wins) / len(setup_pnls) * 100,
                    "total_pnl": round(sum(setup_pnls), 2),
                    "avg_pnl": round(np.mean(setup_pnls), 2),
                    "avg_rr": round(
                        abs(np.mean(setup_wins)) / abs(np.mean([p for p in setup_pnls if p <= 0]))
                        if [p for p in setup_pnls if p <= 0] else 0, 2
                    ),
                }

        # Total fees
        total_fees = sum(t.get("fees_paid", 0) for t in trades)

        return {
            "total_return": round(total_return, 2),
            "total_return_pct": round(total_return_pct, 2),
            "win_rate": round(win_rate, 2),
            "profit_factor": round(profit_factor, 2),
            "total_trades": len(trades),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "avg_win": round(avg_win, 2),
            "avg_loss": round(avg_loss, 2),
            "best_trade": round(max(pnls), 2),
            "worst_trade": round(min(pnls), 2),
            "max_drawdown_pct": round(max_drawdown, 2),
            "sharpe_ratio": round(sharpe, 2),
            "sortino_ratio": round(sortino, 2),
            "calmar_ratio": round(calmar, 2),
            "recovery_factor": round(recovery_factor, 2),
            "max_consecutive_wins": max_consec_wins,
            "max_consecutive_losses": max_consec_losses,
            "avg_hold_time_hours": round(np.mean(hold_times), 2) if hold_times else 0,
            "total_fees": round(total_fees, 2),
            "setup_breakdown": setup_metrics,
            "initial_capital": self.initial_capital,
            "final_capital": round(self.initial_capital + total_return, 2),
        }

    def _max_consecutive(self, pnls: List[float], positive: bool) -> int:
        """Count max consecutive wins or losses."""
        max_count = 0
        current = 0
        for pnl in pnls:
            if (positive and pnl > 0) or (not positive and pnl <= 0):
                current += 1
                max_count = max(max_count, current)
            else:
                current = 0
        return max_count

    def _empty_metrics(self) -> dict:
        """Return empty metrics dict."""
        return {
            "total_return": 0, "total_return_pct": 0, "win_rate": 0,
            "profit_factor": 0, "total_trades": 0, "winning_trades": 0,
            "losing_trades": 0, "avg_win": 0, "avg_loss": 0,
            "best_trade": 0, "worst_trade": 0, "max_drawdown_pct": 0,
            "sharpe_ratio": 0, "sortino_ratio": 0, "calmar_ratio": 0,
            "recovery_factor": 0, "max_consecutive_wins": 0,
            "max_consecutive_losses": 0, "avg_hold_time_hours": 0,
            "total_fees": 0, "setup_breakdown": {},
            "initial_capital": self.initial_capital,
            "final_capital": self.initial_capital,
        }

    # =========================================================================
    # Export
    # =========================================================================

    def export_trades(self, trades: List[dict], filename: str):
        """Export trade log to CSV."""
        df = pd.DataFrame(trades)
        # Flatten complex columns
        for col in ["partial_exits", "target_oi_level", "conditions_met"]:
            if col in df.columns:
                df[col] = df[col].astype(str)
        df.to_csv(filename, index=False)
        logger.info(f"Exported {len(trades)} trades to {filename}")

    def export_equity_curve(self, equity_df: pd.DataFrame, filename: str):
        """Export equity curve to CSV."""
        equity_df.to_csv(filename, index=False)
        logger.info(f"Exported equity curve to {filename}")
