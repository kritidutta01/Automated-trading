"""
OI Gravity Strategy - Risk Management Module

Implements all risk management from strategy.md Section H:
- Position sizing formula with confidence/regime/session/clarity multipliers
- Daily and weekly loss limits
- Drawdown tier management (4 tiers)
- Consecutive loss protocol
- Maximum concurrent positions
- Leverage cap (5x)
- Funding rate position size adjustment
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)


class RiskManager:
    """Handles all risk management for the OI Gravity strategy."""

    def __init__(self, config: dict, initial_capital: float):
        self.config = config
        self.risk_cfg = config.get("risk", {})
        self.confidence_cfg = config.get("confidence", {})
        self.regime_cfg = config.get("volatility_regime", {})
        self.funding_cfg = config.get("funding_rate", {})

        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.peak_capital = initial_capital

        # Tracking
        self.daily_pnl = 0.0
        self.weekly_pnl = 0.0
        self.daily_reset_date: Optional[datetime] = None
        self.weekly_reset_date: Optional[datetime] = None
        self.consecutive_losses = 0
        self.consecutive_loss_trades_remaining = 0  # Reduced size trades after halt
        self.open_positions: List[dict] = []
        self.closed_trades: List[dict] = []
        self.halt_until: Optional[datetime] = None

    # =========================================================================
    # Position Sizing
    # =========================================================================

    def calculate_position_size(self, entry_price: float, stop_loss: float,
                                 confidence: int, regime: str,
                                 session_type: str, oi_clarity: str,
                                 funding_rate: float = 0.0,
                                 setup: str = "A") -> Dict[str, float]:
        """
        Calculate final position size using the full sizing formula:
        final_size = base_size * confidence_mult * regime_mult * session_mult * clarity_mult

        Returns dict with:
            position_size_btc, notional_usd, leverage, risk_amount,
            risk_per_trade_pct, all multipliers
        """
        # Base risk per trade
        base_risk_pct = self._get_base_risk_pct()

        # Confidence multiplier
        conf_mult = self._confidence_multiplier(confidence)

        # Apply confidence cap for high scores
        if confidence >= 5:
            max_risk = self.confidence_cfg.get("sizing_multipliers", {}).get(
                "high", {}).get("max_risk_pct", 1.25) / 100
            effective_risk = min(base_risk_pct * conf_mult, max_risk)
        else:
            effective_risk = base_risk_pct * conf_mult

        # Regime multiplier
        regime_mult = self._regime_multiplier(regime)

        # Session multiplier
        session_mult = self._session_multiplier(session_type)

        # Clarity multiplier
        clarity_mult = self._clarity_multiplier(oi_clarity)

        # Extreme funding rate adjustment
        funding_mult = self._funding_multiplier(funding_rate)

        # Consecutive loss reduction
        consec_mult = self._consecutive_loss_multiplier()

        # Drawdown tier adjustment
        drawdown_mult, _ = self._drawdown_tier_adjustment()

        # Final risk percentage
        final_risk_pct = (effective_risk * regime_mult * session_mult *
                          clarity_mult * funding_mult * consec_mult * drawdown_mult)

        # Calculate stop distance
        stop_distance_pct = abs(entry_price - stop_loss) / entry_price
        if stop_distance_pct == 0:
            logger.warning("Stop distance is zero, using 0.5% default")
            stop_distance_pct = 0.005

        # Wider stops in HIGH regime
        regime_cfgs = self.regime_cfg.get("regimes", {})
        if regime.upper() == "HIGH":
            stop_widening = regime_cfgs.get("high", {}).get("stop_widening", 1.25)
            stop_distance_pct *= stop_widening

        # Position size
        risk_amount = self.current_capital * final_risk_pct
        position_size_btc = risk_amount / (entry_price * stop_distance_pct)
        notional_usd = position_size_btc * entry_price
        leverage = notional_usd / self.current_capital

        # Leverage cap
        max_leverage = self.risk_cfg.get("max_leverage", 5.0)
        if leverage > max_leverage:
            leverage = max_leverage
            notional_usd = self.current_capital * leverage
            position_size_btc = notional_usd / entry_price
            risk_amount = position_size_btc * entry_price * stop_distance_pct

        # Combined risk check
        existing_risk = sum(p.get("risk_amount", 0) for p in self.open_positions)
        max_combined = self.risk_cfg.get("max_combined_risk_pct", 1.5) / 100 * self.current_capital
        if existing_risk + risk_amount > max_combined:
            allowed_risk = max(0, max_combined - existing_risk)
            if allowed_risk <= 0:
                return self._zero_position()
            position_size_btc = allowed_risk / (entry_price * stop_distance_pct)
            notional_usd = position_size_btc * entry_price
            leverage = notional_usd / self.current_capital
            risk_amount = allowed_risk

        return {
            "position_size_btc": round(position_size_btc, 6),
            "notional_usd": round(notional_usd, 2),
            "leverage": round(leverage, 2),
            "risk_amount": round(risk_amount, 2),
            "risk_per_trade_pct": round(final_risk_pct * 100, 4),
            "stop_distance_pct": round(stop_distance_pct * 100, 4),
            "multipliers": {
                "confidence": round(conf_mult, 2),
                "regime": round(regime_mult, 2),
                "session": round(session_mult, 2),
                "clarity": round(clarity_mult, 2),
                "funding": round(funding_mult, 2),
                "consecutive_loss": round(consec_mult, 2),
                "drawdown": round(drawdown_mult, 2),
            }
        }

    def _get_base_risk_pct(self) -> float:
        """Get base risk per trade, adjusted for drawdown tier."""
        _, tier_cfg = self._drawdown_tier_adjustment()
        if tier_cfg and "risk_per_trade_pct" in tier_cfg:
            return tier_cfg["risk_per_trade_pct"] / 100
        return self.risk_cfg.get("risk_per_trade_pct", 0.75) / 100

    def _confidence_multiplier(self, score: int) -> float:
        """Get confidence-based multiplier per Section B.5."""
        sizing = self.confidence_cfg.get("sizing_multipliers", {})
        if score <= sizing.get("low", {}).get("max_score", 2):
            return sizing.get("low", {}).get("multiplier", 0.5)
        elif score <= sizing.get("normal", {}).get("max_score", 4):
            return sizing.get("normal", {}).get("multiplier", 1.0)
        else:
            return sizing.get("high", {}).get("multiplier", 1.25)

    def _regime_multiplier(self, regime: str) -> float:
        """Get regime-based size multiplier per Section G.1."""
        regimes = self.regime_cfg.get("regimes", {})
        regime_cfg = regimes.get(regime.lower(), {})
        if regime.upper() == "DEAD":
            return 0.0
        return regime_cfg.get("size_mult", 1.0)

    def _session_multiplier(self, session_type: str) -> float:
        """Get session-based multiplier per Section G.3."""
        if session_type == "PREFERRED":
            return 1.0
        elif session_type == "ACCEPTABLE":
            return 0.75
        else:  # AVOID
            return 0.0

    def _clarity_multiplier(self, clarity: str) -> float:
        """Get OI clarity multiplier per Section G.2."""
        if clarity == "CLEAR":
            return 1.0
        elif clarity == "AMBIGUOUS":
            return self.config.get("oi_clarity", {}).get("ambiguous", {}).get("size_mult", 0.5)
        else:  # NO_MAP
            return 0.0

    def _funding_multiplier(self, funding_rate: float) -> float:
        """Reduce size in extreme funding per Section F.3."""
        extreme_pos = self.funding_cfg.get("extreme_positive", 0.0008)
        extreme_neg = self.funding_cfg.get("extreme_negative", -0.0008)
        if funding_rate > extreme_pos or funding_rate < extreme_neg:
            return self.funding_cfg.get("extreme_size_mult", 0.5)
        return 1.0

    def _consecutive_loss_multiplier(self) -> float:
        """Apply consecutive loss size reduction per Section H.5."""
        consec_cfg = self.risk_cfg.get("consecutive_losses", {})
        if self.consecutive_losses >= 7:
            return 0.0  # Should be halted
        elif self.consecutive_losses >= 5:
            return consec_cfg.get("after_5", {}).get("size_mult", 0.5)
        elif self.consecutive_losses >= 3:
            return consec_cfg.get("after_3", {}).get("size_mult", 0.5)

        # Reduced trades after halt
        if self.consecutive_loss_trades_remaining > 0:
            return 0.5

        return 1.0

    def _drawdown_tier_adjustment(self) -> Tuple[float, Optional[dict]]:
        """Get drawdown-adjusted multiplier and tier config per Section H.4."""
        drawdown_pct = self._current_drawdown_pct()
        dd_cfg = self.risk_cfg.get("drawdown", {})

        if drawdown_pct > dd_cfg.get("tier4", {}).get("max_pct", 100):
            return 0.0, dd_cfg.get("tier4")
        elif drawdown_pct > dd_cfg.get("tier3", {}).get("max_pct", 12):
            return 0.0, dd_cfg.get("tier4")  # Full halt
        elif drawdown_pct > dd_cfg.get("tier2", {}).get("max_pct", 8):
            # Tier 3: 0.25% risk
            tier3 = dd_cfg.get("tier3", {})
            base = self.risk_cfg.get("risk_per_trade_pct", 0.75) / 100
            tier_risk = tier3.get("risk_per_trade_pct", 0.25) / 100
            return tier_risk / base if base > 0 else 0.33, tier3
        elif drawdown_pct > dd_cfg.get("tier1", {}).get("max_pct", 5):
            # Tier 2: 0.5% risk
            tier2 = dd_cfg.get("tier2", {})
            base = self.risk_cfg.get("risk_per_trade_pct", 0.75) / 100
            tier_risk = tier2.get("risk_per_trade_pct", 0.5) / 100
            return tier_risk / base if base > 0 else 0.67, tier2
        else:
            return 1.0, dd_cfg.get("tier1")

    def _zero_position(self) -> Dict[str, float]:
        """Return zero-size position dict."""
        return {
            "position_size_btc": 0.0,
            "notional_usd": 0.0,
            "leverage": 0.0,
            "risk_amount": 0.0,
            "risk_per_trade_pct": 0.0,
            "stop_distance_pct": 0.0,
            "multipliers": {}
        }

    # =========================================================================
    # Trade Lifecycle
    # =========================================================================

    def can_open_position(self, setup: str, confidence: int,
                          timestamp: Optional[datetime] = None) -> Tuple[bool, str]:
        """
        Check if a new position can be opened.
        Returns (allowed, reason).
        """
        now = timestamp or datetime.now(timezone.utc)

        # Check halt
        if self.halt_until and now < self.halt_until:
            remaining = (self.halt_until - now).total_seconds() / 3600
            return False, f"Strategy halted for {remaining:.1f} more hours"

        # Check daily loss limit
        self._check_reset_periods(now)
        daily_limit = self.risk_cfg.get("daily_loss_limit_pct", 3.0) / 100
        if self.daily_pnl / self.current_capital < -daily_limit:
            return False, f"Daily loss limit reached ({self.daily_pnl / self.current_capital:.2%})"

        # Check weekly loss limit
        weekly_limit = self.risk_cfg.get("weekly_loss_limit_pct", 6.0) / 100
        if self.weekly_pnl / self.current_capital < -weekly_limit:
            return False, f"Weekly loss limit reached ({self.weekly_pnl / self.current_capital:.2%})"

        # Check drawdown
        dd_pct = self._current_drawdown_pct()
        dd_cfg = self.risk_cfg.get("drawdown", {})
        if dd_pct > dd_cfg.get("tier3", {}).get("max_pct", 12):
            return False, f"Drawdown {dd_pct:.1f}% exceeds tier 4 threshold - full halt"

        # Tier-specific confidence requirements
        _, tier_cfg = self._drawdown_tier_adjustment()
        if tier_cfg:
            min_conf = tier_cfg.get("min_confidence", 0)
            if confidence < min_conf:
                return False, f"Confidence {confidence} < {min_conf} required in current drawdown tier"

        # Consecutive loss requirements
        consec_cfg = self.risk_cfg.get("consecutive_losses", {})
        if self.consecutive_losses >= 7:
            return False, "7 consecutive losses - full halt and review required"
        elif self.consecutive_losses >= 3:
            min_conf = consec_cfg.get("after_3", {}).get("min_confidence", 3)
            if confidence < min_conf:
                return False, f"After {self.consecutive_losses} losses, confidence {confidence} < {min_conf}"

        # Max concurrent positions
        max_pos = self.risk_cfg.get("max_concurrent_positions", 2)
        # Drawdown tier 2+: max 1 position
        if dd_pct > dd_cfg.get("tier1", {}).get("max_pct", 5):
            max_pos = 1

        if len(self.open_positions) >= max_pos:
            return False, f"Max positions reached ({len(self.open_positions)}/{max_pos})"

        # No dual Setup B
        if setup == "B" and self.risk_cfg.get("no_dual_setup_b", True):
            if any(p.get("setup") == "B" for p in self.open_positions):
                return False, "Cannot have 2 concurrent Setup B positions"

        return True, "OK"

    def register_trade_open(self, trade: dict):
        """Register a new position opening."""
        self.open_positions.append(trade)
        logger.info(f"Position opened: {trade.get('setup')} {trade.get('direction')} "
                     f"at ${trade.get('entry_price', 0):,.2f}")

    def register_trade_close(self, trade: dict, pnl: float,
                              timestamp: Optional[datetime] = None):
        """
        Register a position closing and update all tracking metrics.
        """
        now = timestamp or datetime.now(timezone.utc)
        self._check_reset_periods(now)

        # Update capital
        self.current_capital += pnl
        self.peak_capital = max(self.peak_capital, self.current_capital)

        # Update daily/weekly PnL
        self.daily_pnl += pnl
        self.weekly_pnl += pnl

        # Update consecutive losses
        if pnl < 0:
            self.consecutive_losses += 1
            self._check_consecutive_loss_halt(now)
        else:
            self.consecutive_losses = 0
            self.consecutive_loss_trades_remaining = max(0, self.consecutive_loss_trades_remaining - 1)

        # Remove from open positions
        self.open_positions = [
            p for p in self.open_positions
            if p.get("entry_time") != trade.get("entry_time") or p.get("setup") != trade.get("setup")
        ]

        # Add to closed trades
        trade_record = {**trade, "pnl": pnl, "close_time": now}
        self.closed_trades.append(trade_record)

        logger.info(f"Position closed: PnL=${pnl:+,.2f} | Capital=${self.current_capital:,.2f} | "
                     f"DD={self._current_drawdown_pct():.2f}% | Consec losses={self.consecutive_losses}")

    def _check_consecutive_loss_halt(self, now: datetime):
        """Check and apply consecutive loss halt rules."""
        consec_cfg = self.risk_cfg.get("consecutive_losses", {})

        if self.consecutive_losses >= 7:
            halt_hours = consec_cfg.get("after_7", {}).get("halt_hours", 24)
            self.halt_until = now + timedelta(hours=halt_hours)
            logger.warning(f"7 consecutive losses - halting for {halt_hours}h")
        elif self.consecutive_losses >= 5:
            halt_hours = consec_cfg.get("after_5", {}).get("halt_hours", 4)
            self.halt_until = now + timedelta(hours=halt_hours)
            reduced = consec_cfg.get("after_5", {}).get("reduced_trades", 3)
            self.consecutive_loss_trades_remaining = reduced
            logger.warning(f"5 consecutive losses - halting for {halt_hours}h, "
                           f"then {reduced} reduced-size trades")

    def _check_reset_periods(self, now: datetime):
        """Reset daily/weekly PnL at appropriate intervals."""
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if self.daily_reset_date is None or today > self.daily_reset_date:
            self.daily_pnl = 0.0
            self.daily_reset_date = today

        # Weekly reset on Monday
        monday = today - timedelta(days=today.weekday())
        if self.weekly_reset_date is None or monday > self.weekly_reset_date:
            self.weekly_pnl = 0.0
            self.weekly_reset_date = monday

    def _current_drawdown_pct(self) -> float:
        """Calculate current drawdown percentage from peak."""
        if self.peak_capital == 0:
            return 0.0
        return (self.peak_capital - self.current_capital) / self.peak_capital * 100

    # =========================================================================
    # Exit Management
    # =========================================================================

    def update_trailing_stop(self, current_price: float, current_stop: float,
                              entry_price: float, direction: str,
                              ema_1h: float, setup: str,
                              tp_stage: int = 0) -> float:
        """
        Update trailing stop based on setup type and TP stage.

        Setup B after TP2: trail with 1H EMA(20) +/- 0.15%
        All setups after TP1: break-even stop
        """
        if setup == "B" and tp_stage >= 2:
            # Trail with 1H EMA
            buffer = self.config.get("setups", {}).get("setup_b", {}).get(
                "trail_ema_buffer_pct", 0.15) / 100
            if direction == "LONG":
                new_stop = ema_1h * (1 - buffer)
                return max(new_stop, current_stop)  # Only tighten
            else:
                new_stop = ema_1h * (1 + buffer)
                return min(new_stop, current_stop)

        return current_stop

    def check_breakeven_stop(self, entry_price: float, direction: str,
                              setup: str, tp_stage: int) -> Optional[float]:
        """
        Calculate break-even stop after TP1 per Section C.3.
        Returns new stop price or None if not applicable.
        """
        if tp_stage < 1:
            return None

        setup_cfg = self.config.get("setups", {}).get(f"setup_{setup.lower()}", {})
        buffer = setup_cfg.get("be_buffer_pct", 0.05) / 100

        if direction == "LONG":
            return entry_price * (1 + buffer)
        else:
            return entry_price * (1 - buffer)

    def check_time_exit(self, entry_time: datetime, current_time: datetime,
                         setup: str, current_pnl: float,
                         entry_price: float, tp1_hit: bool) -> Tuple[bool, str]:
        """
        Check time-based exit rules per Section C.5.

        Returns (should_exit, reason)
        """
        setup_cfg = self.config.get("setups", {}).get(f"setup_{setup.lower()}", {})
        max_hold = setup_cfg.get("max_hold_hours", 6)
        tp1_check = setup_cfg.get("tp1_not_hit_hours", 4)

        hold_hours = (current_time - entry_time).total_seconds() / 3600

        # Setup C special: exit after 2h if TP1 not hit
        if setup == "C" and not tp1_hit and hold_hours >= tp1_check:
            return True, f"Setup C: TP1 not hit after {tp1_check}h - market exit"

        # Max hold time
        if hold_hours >= max_hold:
            return True, f"Max hold time {max_hold}h reached"

        # TP1 not hit check
        if not tp1_hit and hold_hours >= tp1_check:
            if current_pnl < 0:
                if setup != "B":
                    return True, f"TP1 not hit after {tp1_check}h and at a loss"
                else:
                    # Setup B: check if price back below/above broken level
                    return True, f"Setup B: TP1 not hit after {tp1_check}h and at a loss"

        return False, ""

    def check_emergency_exit(self, current_price: float, entry_price: float,
                              direction: str, candle_move_pct: float) -> Tuple[bool, str]:
        """
        Check emergency exit conditions per Section C.6.

        Returns (should_exit, reason)
        """
        emergency_cfg = self.config.get("emergency", {})

        # Single candle adverse move > 2%
        threshold = emergency_cfg.get("single_candle_adverse_pct", 2.0) / 100
        if direction == "LONG" and candle_move_pct < -threshold:
            return True, f"Emergency: {candle_move_pct:.2%} adverse move in single candle"
        elif direction == "SHORT" and candle_move_pct > threshold:
            return True, f"Emergency: {candle_move_pct:.2%} adverse move in single candle"

        # Daily loss limit
        daily_limit = self.risk_cfg.get("daily_loss_limit_pct", 3.0) / 100
        if self.daily_pnl / self.current_capital < -daily_limit:
            return True, "Emergency: Daily loss limit reached"

        return False, ""

    # =========================================================================
    # Reporting
    # =========================================================================

    def get_risk_status(self) -> dict:
        """Get current risk management status."""
        dd_pct = self._current_drawdown_pct()
        _, tier_cfg = self._drawdown_tier_adjustment()
        tier_name = "NORMAL"
        dd_cfg = self.risk_cfg.get("drawdown", {})
        if dd_pct > dd_cfg.get("tier3", {}).get("max_pct", 12):
            tier_name = "TIER_4_HALT"
        elif dd_pct > dd_cfg.get("tier2", {}).get("max_pct", 8):
            tier_name = "TIER_3_MINIMAL"
        elif dd_pct > dd_cfg.get("tier1", {}).get("max_pct", 5):
            tier_name = "TIER_2_REDUCED"
        else:
            tier_name = "TIER_1_NORMAL"

        return {
            "capital": round(self.current_capital, 2),
            "peak_capital": round(self.peak_capital, 2),
            "drawdown_pct": round(dd_pct, 2),
            "drawdown_tier": tier_name,
            "daily_pnl": round(self.daily_pnl, 2),
            "daily_pnl_pct": round(self.daily_pnl / self.current_capital * 100, 2),
            "weekly_pnl": round(self.weekly_pnl, 2),
            "weekly_pnl_pct": round(self.weekly_pnl / self.current_capital * 100, 2),
            "consecutive_losses": self.consecutive_losses,
            "open_positions": len(self.open_positions),
            "total_closed_trades": len(self.closed_trades),
            "halt_until": self.halt_until.isoformat() if self.halt_until else None,
        }
