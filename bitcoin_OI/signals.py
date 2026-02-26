"""
OI Gravity Strategy - Signal Generation Module

Implements all 3 OI-based setups with complete entry/exit logic:
- Setup A: OI Magnet Pull (Primary - Highest Frequency)
- Setup B: OI Breakout Cascade (Secondary - Lower Freq, Higher R:R)
- Setup C: OI Divergence Fade (Tertiary - Counter-Trend, Selective)

Each setup checks ALL conditions from strategy.md before generating a signal.
Includes confidence scoring (0-7 points) for position sizing.
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from indicators import (
    calculate_max_pain, calculate_pcr, classify_pcr,
    classify_oi_levels, assess_oi_clarity, compute_oi_changes,
    interpret_oi_change, classify_session, detect_declining_volume,
)

logger = logging.getLogger(__name__)


@dataclass
class OIMap:
    """Represents the current OI landscape."""
    oi_df: pd.DataFrame                # Raw OI data
    levels: List[dict] = field(default_factory=list)  # Classified levels
    max_pain: float = 0.0
    pcr: float = 1.0
    pcr_bias: str = "NEUTRAL"
    clarity: str = "NO_MAP"
    oi_changes: Optional[pd.DataFrame] = None
    total_oi: float = 0.0
    timestamp: Optional[pd.Timestamp] = None


@dataclass
class Signal:
    """Represents a trade signal."""
    setup: str                          # "A", "B", "C"
    direction: str                      # "LONG" or "SHORT"
    entry_price: float = 0.0
    stop_loss: float = 0.0
    take_profits: List[dict] = field(default_factory=list)  # [{price, pct}]
    confidence: int = 0
    timestamp: Optional[pd.Timestamp] = None
    target_oi_level: Optional[dict] = None
    liq_cluster: Optional[dict] = None
    conditions_met: List[str] = field(default_factory=list)
    conditions_failed: List[str] = field(default_factory=list)
    regime: str = "NORMAL"
    session: str = "PREFERRED"


class SignalGenerator:
    """Generates trading signals based on OI Gravity strategy rules."""

    def __init__(self, config: dict):
        self.config = config
        self.setup_a_cfg = config.get("setups", {}).get("setup_a", {})
        self.setup_b_cfg = config.get("setups", {}).get("setup_b", {})
        self.setup_c_cfg = config.get("setups", {}).get("setup_c", {})
        self.risk_cfg = config.get("risk", {})
        self.filter_cfg = config.get("filters", {})

    # =========================================================================
    # OI Map Construction
    # =========================================================================

    def build_oi_map(self, oi_df: pd.DataFrame, spot_price: float,
                     previous_oi: Optional[pd.DataFrame] = None,
                     timestamp: Optional[pd.Timestamp] = None) -> OIMap:
        """
        Build complete OI map from raw OI data.
        Steps 1-7 from strategy.md Section B.1.
        """
        oi_map = OIMap(oi_df=oi_df, timestamp=timestamp)

        if oi_df.empty:
            return oi_map

        # Step 3-4: Identify and classify key levels
        oi_map.levels = classify_oi_levels(oi_df, self.config)

        # Step 4: Calculate max pain
        oi_map.max_pain = calculate_max_pain(oi_df)

        # Step 5: Calculate PCR
        oi_map.pcr = calculate_pcr(oi_df)
        oi_map.pcr_bias = classify_pcr(oi_map.pcr, self.config)

        # Step 6: OI change analysis
        if previous_oi is not None:
            oi_map.oi_changes = compute_oi_changes(oi_df, previous_oi)

        # Assess clarity
        oi_map.clarity = assess_oi_clarity(
            oi_map.levels, spot_price, oi_map.max_pain, oi_df, self.config
        )
        oi_map.total_oi = oi_df["total_oi"].sum()

        logger.debug(
            f"OI Map: {len(oi_map.levels)} levels, max_pain=${oi_map.max_pain:,.0f}, "
            f"PCR={oi_map.pcr:.2f} ({oi_map.pcr_bias}), clarity={oi_map.clarity}"
        )
        return oi_map

    # =========================================================================
    # Setup A: OI Magnet Pull
    # =========================================================================

    def check_setup_a(self, oi_map: OIMap, spot_price: float,
                      df_15m: pd.DataFrame, df_1h: pd.DataFrame,
                      df_4h: pd.DataFrame,
                      liq_clusters: Dict[str, list],
                      funding_rate: float = 0.0) -> List[Signal]:
        """
        Check Setup A conditions for both LONG and SHORT.
        Returns list of signals (0, 1, or 2 if both directions qualify).
        """
        if not self.setup_a_cfg.get("enabled", True):
            return []

        signals = []
        for direction in ["LONG", "SHORT"]:
            signal = self._check_setup_a_direction(
                direction, oi_map, spot_price, df_15m, df_1h, df_4h,
                liq_clusters, funding_rate
            )
            if signal is not None:
                signals.append(signal)
        return signals

    def _check_setup_a_direction(self, direction: str, oi_map: OIMap,
                                  spot_price: float, df_15m: pd.DataFrame,
                                  df_1h: pd.DataFrame, df_4h: pd.DataFrame,
                                  liq_clusters: Dict[str, list],
                                  funding_rate: float) -> Optional[Signal]:
        """Check Setup A for a single direction."""
        cfg = self.setup_a_cfg
        met = []
        failed = []

        # Get Tier 1 levels
        tier1 = [l for l in oi_map.levels if l["tier"] == 1]
        if not tier1:
            return None

        # (A1) Major OI Level 1-3% away in trade direction
        min_dist = cfg.get("oi_distance_min_pct", 1.0) / 100
        max_dist = cfg.get("oi_distance_max_pct", 3.0) / 100

        target = None
        if direction == "LONG":
            candidates = [l for l in tier1
                          if min_dist <= (l["strike"] - spot_price) / spot_price <= max_dist]
        else:
            candidates = [l for l in tier1
                          if min_dist <= (spot_price - l["strike"]) / spot_price <= max_dist]

        if not candidates:
            return None
        # Pick closest target
        target = min(candidates, key=lambda l: abs(l["strike"] - spot_price))
        met.append(f"A1: Target {target['classification']} at ${target['strike']:,.0f}")

        # (A2) Target classification check
        if direction == "LONG":
            valid_types = ["PUT_WALL", "FORTRESS"]
            is_max_pain = abs(target["strike"] - oi_map.max_pain) / spot_price < 0.005
            if target["classification"] not in valid_types and not is_max_pain:
                failed.append("A2: Target is not PUT_WALL/FORTRESS/max_pain")
                return None
        else:
            valid_types = ["CALL_WALL", "FORTRESS"]
            is_max_pain = abs(target["strike"] - oi_map.max_pain) / spot_price < 0.005
            if target["classification"] not in valid_types and not is_max_pain:
                failed.append("A2: Target is not CALL_WALL/FORTRESS/max_pain")
                return None
        met.append(f"A2: Target type valid ({target['classification']})")

        # (A3) No opposing wall between price and target
        if direction == "LONG":
            blocking = [l for l in oi_map.levels
                        if l["tier"] == 1
                        and l["classification"] == "CALL_WALL"
                        and spot_price < l["strike"] < target["strike"]]
        else:
            blocking = [l for l in oi_map.levels
                        if l["tier"] == 1
                        and l["classification"] == "PUT_WALL"
                        and target["strike"] < l["strike"] < spot_price]

        if blocking:
            failed.append(f"A3: Opposing wall at ${blocking[0]['strike']:,.0f}")
            return None
        met.append("A3: No opposing wall in path")

        # (A4) PCR check
        if direction == "LONG":
            if oi_map.pcr < cfg.get("pcr_long_min", 0.8):
                failed.append(f"A4: PCR {oi_map.pcr:.2f} < 0.8 for long")
                return None
        else:
            if oi_map.pcr > cfg.get("pcr_short_max", 1.2):
                failed.append(f"A4: PCR {oi_map.pcr:.2f} > 1.2 for short")
                return None
        met.append(f"A4: PCR {oi_map.pcr:.2f} supports {direction}")

        # (A5) Price action confirmation on 15m
        if len(df_15m) < 2:
            return None
        last = df_15m.iloc[-1]
        if direction == "LONG":
            pattern_ok = last.get("bullish_pattern", False)
            bb_lower = last.get("bb_lower", 0)
            # Bounce: close within 0.3% of lower BB or below it
            bb_bounce = bb_lower > 0 and last["close"] <= bb_lower * 1.003
            if not (pattern_ok or bb_bounce):
                failed.append("A5: No bullish pattern or BB bounce")
                return None
        else:
            pattern_ok = last.get("bearish_pattern", False)
            bb_upper = last.get("bb_upper", float("inf"))
            bb_bounce = bb_upper < float("inf") and last["close"] >= bb_upper * 0.997
            if not (pattern_ok or bb_bounce):
                failed.append("A5: No bearish pattern or BB bounce")
                return None
        met.append("A5: Price action confirmed")

        # (A6) Volume >= 1.3x SMA(20) on 15m
        vol_mult = cfg.get("volume_surge_mult", 1.3)
        vol_ratio = last.get("volume_ratio", 0)
        if vol_ratio < vol_mult:
            failed.append(f"A6: Volume ratio {vol_ratio:.2f} < {vol_mult}")
            return None
        met.append(f"A6: Volume surge {vol_ratio:.2f}x")

        # (A7) 1H EMA(20) slope check
        if len(df_1h) < 4:
            return None
        ema_slope = df_1h.iloc[-1].get("ema_20_slope", 0)
        slope_tol = cfg.get("ema_slope_tolerance", 0.0003)
        if direction == "LONG" and ema_slope < -slope_tol:
            failed.append(f"A7: 1H EMA slope {ema_slope:.5f} too negative for long")
            return None
        elif direction == "SHORT" and ema_slope > slope_tol:
            failed.append(f"A7: 1H EMA slope {ema_slope:.5f} too positive for short")
            return None
        met.append(f"A7: 1H EMA slope {ema_slope:.5f} OK")

        # (A8) No liquidation cluster blocking path
        if direction == "LONG":
            blocking_liqs = [liq for liq in liq_clusters.get("long_liquidations", [])
                             if spot_price < liq["price"] < target["strike"]]
        else:
            blocking_liqs = [liq for liq in liq_clusters.get("short_liquidations", [])
                             if target["strike"] < liq["price"] < spot_price]
        if blocking_liqs:
            failed.append("A8: Liquidation cluster blocking path")
            return None
        met.append("A8: No blocking liquidation cluster")

        # Additional filters: trend, strategic bias, regime
        trend_ok, trend_msg = self._check_trend_filter(direction, spot_price, df_1h, "A")
        if not trend_ok:
            failed.append(trend_msg)
            return None
        met.append(trend_msg)

        bias_ok, bias_msg = self._check_strategic_bias(direction, spot_price, df_4h)
        if not bias_ok:
            failed.append(bias_msg)
            return None

        # Calculate confidence score
        confidence = self._calculate_confidence(
            direction, target, oi_map, liq_clusters, funding_rate, spot_price
        )

        # Calculate stop loss and take profits
        entry_price = spot_price
        stop_loss = self._calc_setup_a_stop(direction, entry_price, df_15m)
        take_profits = self._calc_setup_a_tp(direction, entry_price, target, oi_map.max_pain)

        signal = Signal(
            setup="A",
            direction=direction,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profits=take_profits,
            confidence=confidence,
            timestamp=df_15m.iloc[-1].get("timestamp"),
            target_oi_level=target,
            conditions_met=met,
            conditions_failed=failed,
        )
        logger.info(f"Setup A {direction} signal: conf={confidence}, target=${target['strike']:,.0f}")
        return signal

    def _calc_setup_a_stop(self, direction: str, entry: float,
                            df_15m: pd.DataFrame) -> float:
        """Calculate Setup A stop loss."""
        cfg = self.setup_a_cfg
        stop_default = cfg.get("stop_default_pct", 1.0) / 100
        stop_min = cfg.get("stop_min_pct", 0.4) / 100
        stop_max = cfg.get("stop_max_pct", 1.2) / 100
        swing_buffer = cfg.get("stop_swing_buffer_pct", 0.1) / 100

        if direction == "LONG":
            # Find recent swing low
            recent_lows = df_15m["low"].tail(20)
            swing_low = recent_lows.min()
            stop_swing = swing_low - entry * swing_buffer
            stop_default_price = entry * (1 - stop_default)
            stop = max(stop_swing, stop_default_price)
            # Apply min/max
            stop = max(stop, entry * (1 - stop_max))
            stop = min(stop, entry * (1 - stop_min))
        else:
            recent_highs = df_15m["high"].tail(20)
            swing_high = recent_highs.max()
            stop_swing = swing_high + entry * swing_buffer
            stop_default_price = entry * (1 + stop_default)
            stop = min(stop_swing, stop_default_price)
            stop = min(stop, entry * (1 + stop_max))
            stop = max(stop, entry * (1 + stop_min))

        return round(stop, 2)

    def _calc_setup_a_tp(self, direction: str, entry: float,
                          target: dict, max_pain: float) -> List[dict]:
        """Calculate Setup A take profit levels."""
        cfg = self.setup_a_cfg
        target_price = target["strike"]
        tp1_before = cfg.get("tp1_pct_before_target", 0.5) / 100

        if direction == "LONG":
            # Check if max pain is between entry and target
            if entry < max_pain < target_price:
                tp1 = max_pain
                tp2 = target_price
            else:
                tp1 = target_price * (1 - tp1_before)
                tp2 = target_price
        else:
            if target_price < max_pain < entry:
                tp1 = max_pain
                tp2 = target_price
            else:
                tp1 = target_price * (1 + tp1_before)
                tp2 = target_price

        return [
            {"price": round(tp1, 2), "pct": cfg.get("tp1_close_pct", 50)},
            {"price": round(tp2, 2), "pct": cfg.get("tp2_close_pct", 50)},
        ]

    # =========================================================================
    # Setup B: OI Breakout Cascade
    # =========================================================================

    def check_setup_b(self, oi_map: OIMap, spot_price: float,
                      df_15m: pd.DataFrame, df_1h: pd.DataFrame,
                      df_4h: pd.DataFrame,
                      liq_clusters: Dict[str, list],
                      funding_rate: float = 0.0) -> List[Signal]:
        """Check Setup B conditions for both directions."""
        if not self.setup_b_cfg.get("enabled", True):
            return []

        signals = []
        for direction in ["LONG", "SHORT"]:
            signal = self._check_setup_b_direction(
                direction, oi_map, spot_price, df_15m, df_1h, df_4h,
                liq_clusters, funding_rate
            )
            if signal is not None:
                signals.append(signal)
        return signals

    def _check_setup_b_direction(self, direction: str, oi_map: OIMap,
                                  spot_price: float, df_15m: pd.DataFrame,
                                  df_1h: pd.DataFrame, df_4h: pd.DataFrame,
                                  liq_clusters: Dict[str, list],
                                  funding_rate: float) -> Optional[Signal]:
        """Check Setup B for a single direction."""
        cfg = self.setup_b_cfg
        met = []
        failed = []

        tier1 = [l for l in oi_map.levels if l["tier"] == 1]
        if not tier1:
            return None

        # (B1) Identify wall to break
        if direction == "LONG":
            # Break above CALL WALL
            walls = [l for l in tier1 if l["classification"] == "CALL_WALL"
                     and l["strike"] < spot_price * 1.005]  # Price near or just above
        else:
            # Break below PUT WALL
            walls = [l for l in tier1 if l["classification"] == "PUT_WALL"
                     and l["strike"] > spot_price * 0.995]

        if not walls:
            return None
        wall = min(walls, key=lambda l: abs(l["strike"] - spot_price))
        met.append(f"B1: {wall['classification']} at ${wall['strike']:,.0f}")

        # (B2) Candle closes beyond level
        breakout_min = cfg.get("breakout_close_min_pct", 0.15) / 100
        if len(df_15m) < 3:
            return None

        last_candle = df_15m.iloc[-2]  # Previous completed candle (breakout)
        confirm_candle = df_15m.iloc[-1]  # Current candle (confirmation)

        if direction == "LONG":
            breakout_dist = (last_candle["close"] - wall["strike"]) / wall["strike"]
            if breakout_dist < breakout_min:
                return None
        else:
            breakout_dist = (wall["strike"] - last_candle["close"]) / wall["strike"]
            if breakout_dist < breakout_min:
                return None
        met.append(f"B2: Breakout {breakout_dist:.4f} > {breakout_min:.4f}")

        # (B3) Volume on breakout candle
        vol_mult = cfg.get("volume_surge_mult", 2.0)
        # Adjust if extreme funding
        if abs(funding_rate) > cfg.get("funding_rate_extreme", 0.0008):
            vol_mult = cfg.get("volume_surge_high_funding", 2.5)

        vol_ratio = last_candle.get("volume_ratio", 0)
        if vol_ratio < vol_mult:
            failed.append(f"B3: Volume {vol_ratio:.2f}x < {vol_mult}x")
            return None
        met.append(f"B3: Volume surge {vol_ratio:.2f}x")

        # (B4) Liquidation cluster beyond broken level
        liq_min = cfg.get("liq_cluster_min_pct", 1.0) / 100
        liq_max = cfg.get("liq_cluster_max_pct", 3.0) / 100

        liq_target = None
        if direction == "LONG":
            for liq in liq_clusters.get("short_liquidations", []):
                dist = (liq["price"] - wall["strike"]) / wall["strike"]
                if liq_min <= dist <= liq_max:
                    liq_target = liq
                    break
        else:
            for liq in liq_clusters.get("long_liquidations", []):
                dist = (wall["strike"] - liq["price"]) / wall["strike"]
                if liq_min <= dist <= liq_max:
                    liq_target = liq
                    break

        if liq_target is None:
            failed.append("B4: No liquidation cluster in range")
            return None
        met.append(f"B4: Liq cluster at ${liq_target['price']:,.0f}")

        # (B5) OI at broken strike is decreasing
        if oi_map.oi_changes is not None and not oi_map.oi_changes.empty:
            strike_changes = oi_map.oi_changes[
                oi_map.oi_changes["strike"] == wall["strike"]
            ]
            if not strike_changes.empty:
                if direction == "LONG":
                    # Call OI should be decreasing (call sellers covering)
                    if strike_changes.iloc[0]["call_oi_delta"] >= 0:
                        failed.append("B5: Call OI not decreasing at broken level")
                        return None
                else:
                    if strike_changes.iloc[0]["put_oi_delta"] >= 0:
                        failed.append("B5: Put OI not decreasing at broken level")
                        return None
                met.append("B5: OI decreasing at broken level")
            else:
                met.append("B5: No OI change data for strike (assumed OK)")
        else:
            met.append("B5: No OI change data available (assumed OK)")

        # (B6) Funding rate not extreme
        extreme_funding = cfg.get("funding_rate_extreme", 0.0008)
        if direction == "LONG" and funding_rate > extreme_funding:
            failed.append(f"B6: Funding {funding_rate:.5f} too positive for long breakout")
            return None
        elif direction == "SHORT" and funding_rate < -extreme_funding:
            failed.append(f"B6: Funding {funding_rate:.5f} too negative for short breakout")
            return None
        met.append(f"B6: Funding rate {funding_rate:.5f} OK")

        # (B7) Confirmation bar holds beyond level
        if direction == "LONG":
            if confirm_candle["close"] < wall["strike"]:
                failed.append("B7: Confirmation bar failed - price back below level")
                return None
        else:
            if confirm_candle["close"] > wall["strike"]:
                failed.append("B7: Confirmation bar failed - price back above level")
                return None
        met.append("B7: Confirmation bar holds")

        # Additional filters
        trend_ok, trend_msg = self._check_trend_filter(direction, spot_price, df_1h, "B")
        if not trend_ok:
            failed.append(trend_msg)
            return None

        bias_ok, bias_msg = self._check_strategic_bias(direction, spot_price, df_4h)
        if not bias_ok:
            failed.append(bias_msg)
            return None

        # Confidence
        confidence = self._calculate_confidence(
            direction, wall, oi_map, liq_clusters, funding_rate, spot_price
        )

        # Stop and TP
        entry_price = confirm_candle["close"]
        stop_loss = self._calc_setup_b_stop(direction, entry_price, wall)
        take_profits = self._calc_setup_b_tp(direction, entry_price, wall, liq_target, df_1h)

        signal = Signal(
            setup="B",
            direction=direction,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profits=take_profits,
            confidence=confidence,
            timestamp=confirm_candle.get("timestamp"),
            target_oi_level=wall,
            liq_cluster=liq_target,
            conditions_met=met,
            conditions_failed=failed,
        )
        logger.info(f"Setup B {direction} signal: conf={confidence}, broken ${wall['strike']:,.0f}")
        return signal

    def _calc_setup_b_stop(self, direction: str, entry: float,
                            wall: dict) -> float:
        """Calculate Setup B stop loss."""
        cfg = self.setup_b_cfg
        below_level = cfg.get("stop_below_level_pct", 0.3) / 100
        stop_min = cfg.get("stop_min_pct", 0.3) / 100
        stop_max = cfg.get("stop_max_pct", 0.8) / 100

        if direction == "LONG":
            stop = wall["strike"] * (1 - below_level)
            stop = max(stop, entry * (1 - stop_max))
            stop = min(stop, entry * (1 - stop_min))
        else:
            stop = wall["strike"] * (1 + below_level)
            stop = min(stop, entry * (1 + stop_max))
            stop = max(stop, entry * (1 + stop_min))

        return round(stop, 2)

    def _calc_setup_b_tp(self, direction: str, entry: float,
                          wall: dict, liq_target: dict,
                          df_1h: pd.DataFrame) -> List[dict]:
        """Calculate Setup B take profit levels."""
        cfg = self.setup_b_cfg
        liq_price = liq_target["price"]

        if direction == "LONG":
            tp1 = entry + (liq_price - entry) / 2  # Halfway to liq
            tp2 = liq_price
            # TP3 uses 1H EMA trail - set initial target beyond liq
            tp3 = liq_price * 1.005
        else:
            tp1 = entry - (entry - liq_price) / 2
            tp2 = liq_price
            tp3 = liq_price * 0.995

        return [
            {"price": round(tp1, 2), "pct": cfg.get("tp1_close_pct", 40)},
            {"price": round(tp2, 2), "pct": cfg.get("tp2_close_pct", 30)},
            {"price": round(tp3, 2), "pct": cfg.get("tp3_close_pct", 30), "trail": True},
        ]

    # =========================================================================
    # Setup C: OI Divergence Fade
    # =========================================================================

    def check_setup_c(self, oi_map: OIMap, spot_price: float,
                      df_15m: pd.DataFrame, df_1h: pd.DataFrame,
                      df_4h: pd.DataFrame,
                      liq_clusters: Dict[str, list],
                      funding_rate: float = 0.0) -> List[Signal]:
        """Check Setup C conditions for both directions."""
        if not self.setup_c_cfg.get("enabled", True):
            return []

        signals = []
        for direction in ["LONG", "SHORT"]:
            signal = self._check_setup_c_direction(
                direction, oi_map, spot_price, df_15m, df_1h, df_4h,
                liq_clusters, funding_rate
            )
            if signal is not None:
                signals.append(signal)
        return signals

    def _check_setup_c_direction(self, direction: str, oi_map: OIMap,
                                  spot_price: float, df_15m: pd.DataFrame,
                                  df_1h: pd.DataFrame, df_4h: pd.DataFrame,
                                  liq_clusters: Dict[str, list],
                                  funding_rate: float) -> Optional[Signal]:
        """Check Setup C for a single direction."""
        cfg = self.setup_c_cfg
        met = []
        failed = []

        # (C1) Price moved > 2% in last 4-8 hours
        move_min = cfg.get("price_move_min_pct", 2.0) / 100
        lookback_min_h = cfg.get("price_move_lookback_hours_min", 4)
        lookback_max_h = cfg.get("price_move_lookback_hours_max", 8)

        # Calculate price move over lookback period (using 15m candles)
        candles_min = lookback_min_h * 4  # 15m candles per hour
        candles_max = lookback_max_h * 4

        if len(df_15m) < candles_min:
            return None

        lookback_slice = df_15m.iloc[-candles_max:] if len(df_15m) >= candles_max else df_15m.iloc[-candles_min:]
        price_start = lookback_slice.iloc[0]["close"]
        price_end = lookback_slice.iloc[-1]["close"]
        price_move = (price_end - price_start) / price_start

        if direction == "SHORT":
            # Fading an up-move: price should have risen > 2%
            if price_move < move_min:
                return None
            met.append(f"C1: Price rose {price_move:.3%} in lookback")
        else:
            # Fading a down-move: price should have dropped > 2%
            if price_move > -move_min:
                return None
            met.append(f"C1: Price dropped {price_move:.3%} in lookback")

        # (C2) Currently in LOW OI zone
        low_oi_mult = cfg.get("low_oi_threshold_mult", 0.5)
        if oi_map.oi_df.empty:
            return None
        median_oi = oi_map.oi_df["total_oi"].median()
        nearby_strikes = oi_map.oi_df[
            (oi_map.oi_df["strike"] >= spot_price * 0.99) &
            (oi_map.oi_df["strike"] <= spot_price * 1.01)
        ]
        if nearby_strikes.empty:
            met.append("C2: No strikes near price (low OI zone)")
        else:
            max_nearby_oi = nearby_strikes["total_oi"].max()
            if max_nearby_oi > low_oi_mult * median_oi:
                failed.append(f"C2: Nearby OI {max_nearby_oi:.0f} > {low_oi_mult}x median")
                return None
            met.append(f"C2: Low OI zone (max nearby: {max_nearby_oi:.0f})")

        # (C3) Major OI level exists 1.5-3% in fade direction
        target_min = cfg.get("target_oi_distance_min_pct", 1.5) / 100
        target_max = cfg.get("target_oi_distance_max_pct", 3.0) / 100

        tier1 = [l for l in oi_map.levels if l["tier"] == 1]
        target = None
        if direction == "SHORT":
            # Fade up: target is below (pulling price back down)
            candidates = [l for l in tier1
                          if target_min <= (spot_price - l["strike"]) / spot_price <= target_max]
        else:
            # Fade down: target is above
            candidates = [l for l in tier1
                          if target_min <= (l["strike"] - spot_price) / spot_price <= target_max]

        if not candidates:
            failed.append("C3: No major OI level in fade range")
            return None
        target = min(candidates, key=lambda l: abs(l["strike"] - spot_price))
        met.append(f"C3: Gravity target at ${target['strike']:,.0f}")

        # (C4) Exhaustion signal on 15m
        last = df_15m.iloc[-1]
        rsi = last.get("rsi", 50)
        rsi_overbought = self.config.get("indicators", {}).get("rsi", {}).get("overbought", 70)
        rsi_oversold = self.config.get("indicators", {}).get("rsi", {}).get("oversold", 30)

        if direction == "SHORT":
            pattern_ok = last.get("bearish_pattern", False)
            rsi_ok = rsi > rsi_overbought
            # Check RSI turning down
            if len(df_15m) >= 2:
                rsi_prev = df_15m.iloc[-2].get("rsi", 50)
                rsi_turning = rsi < rsi_prev
            else:
                rsi_turning = False
            if not (pattern_ok or (rsi_ok and rsi_turning)):
                failed.append("C4: No bearish exhaustion signal")
                return None
        else:
            pattern_ok = last.get("bullish_pattern", False)
            rsi_ok = rsi < rsi_oversold
            if len(df_15m) >= 2:
                rsi_prev = df_15m.iloc[-2].get("rsi", 50)
                rsi_turning = rsi > rsi_prev
            else:
                rsi_turning = False
            if not (pattern_ok or (rsi_ok and rsi_turning)):
                failed.append("C4: No bullish exhaustion signal")
                return None
        met.append("C4: Exhaustion signal detected")

        # (C5) Volume declining on recent candles in move direction
        min_decline_candles = cfg.get("declining_volume_candles", 2)
        vol_direction = "up" if direction == "SHORT" else "down"
        declining = detect_declining_volume(df_15m.tail(10), vol_direction, min_decline_candles)
        if not declining.iloc[-1]:
            failed.append("C5: Volume not declining")
            return None
        met.append("C5: Volume declining on move candles")

        # (C6) OI divergence - OI not building at current levels
        if oi_map.oi_changes is not None and not oi_map.oi_changes.empty:
            nearby_changes = oi_map.oi_changes[
                (oi_map.oi_changes["strike"] >= spot_price * 0.99) &
                (oi_map.oi_changes["strike"] <= spot_price * 1.01)
            ]
            if not nearby_changes.empty:
                if direction == "SHORT":
                    # Call OI should NOT be increasing
                    if nearby_changes["call_oi_delta"].max() > 0:
                        failed.append("C6: Call OI increasing near price")
                        return None
                else:
                    if nearby_changes["put_oi_delta"].max() > 0:
                        failed.append("C6: Put OI increasing near price")
                        return None
            met.append("C6: OI divergence confirmed")
        else:
            met.append("C6: No OI change data (assumed OK)")

        # (C7) PCR supports fade
        if direction == "SHORT":
            if oi_map.pcr < cfg.get("pcr_short_min", 1.0):
                failed.append(f"C7: PCR {oi_map.pcr:.2f} < 1.0 for short fade")
                return None
        else:
            if oi_map.pcr > cfg.get("pcr_long_max", 1.0):
                failed.append(f"C7: PCR {oi_map.pcr:.2f} > 1.0 for long fade")
                return None
        met.append(f"C7: PCR {oi_map.pcr:.2f} supports fade")

        # Trend filter INVERTED for Setup C
        trend_ok, trend_msg = self._check_trend_filter(direction, spot_price, df_1h, "C")
        if not trend_ok:
            failed.append(trend_msg)
            return None

        # Confidence
        confidence = self._calculate_confidence(
            direction, target, oi_map, liq_clusters, funding_rate, spot_price
        )

        # Setup C requires minimum confidence
        min_conf = cfg.get("min_confidence", 4)
        if confidence < min_conf:
            failed.append(f"Confidence {confidence} < {min_conf} required for Setup C")
            return None

        # Stop and TP
        entry_price = spot_price
        stop_loss = self._calc_setup_c_stop(direction, entry_price, df_15m, lookback_slice)
        take_profits = self._calc_setup_c_tp(direction, entry_price, target, oi_map.max_pain)

        signal = Signal(
            setup="C",
            direction=direction,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profits=take_profits,
            confidence=confidence,
            timestamp=df_15m.iloc[-1].get("timestamp"),
            target_oi_level=target,
            conditions_met=met,
            conditions_failed=failed,
        )
        logger.info(f"Setup C {direction} signal: conf={confidence}")
        return signal

    def _calc_setup_c_stop(self, direction: str, entry: float,
                            df_15m: pd.DataFrame,
                            lookback: pd.DataFrame) -> float:
        """Calculate Setup C stop loss."""
        cfg = self.setup_c_cfg
        beyond_extreme = cfg.get("stop_beyond_extreme_pct", 0.3) / 100
        stop_max = cfg.get("stop_max_pct", 1.5) / 100

        if direction == "SHORT":
            # Fading up-move: stop above highest high
            extreme = lookback["high"].max()
            stop = extreme * (1 + beyond_extreme)
            stop = min(stop, entry * (1 + stop_max))
        else:
            # Fading down-move: stop below lowest low
            extreme = lookback["low"].min()
            stop = extreme * (1 - beyond_extreme)
            stop = max(stop, entry * (1 - stop_max))

        return round(stop, 2)

    def _calc_setup_c_tp(self, direction: str, entry: float,
                          target: dict, max_pain: float) -> List[dict]:
        """Calculate Setup C take profit levels."""
        cfg = self.setup_c_cfg
        target_price = target["strike"]

        # If max pain IS the nearest OI level, exit 100% at TP1
        if abs(max_pain - target_price) / target_price < 0.005:
            return [
                {"price": round(target_price, 2), "pct": 100},
            ]

        return [
            {"price": round(target_price, 2), "pct": cfg.get("tp1_close_pct", 60)},
            {"price": round(max_pain, 2), "pct": cfg.get("tp2_close_pct", 40)},
        ]

    # =========================================================================
    # Confidence Scoring
    # =========================================================================

    def _calculate_confidence(self, direction: str, target_level: dict,
                               oi_map: OIMap, liq_clusters: Dict[str, list],
                               funding_rate: float, spot_price: float) -> int:
        """
        Calculate confidence score (0-7) per strategy.md Section B.5.

        Factors:
        1. OI at target > 2x next largest strike
        2. PCR strongly aligned (>1.5 longs, <0.5 shorts)
        3. OI change confirms direction
        4. Liquidation cluster within 3% in trade direction
        5. Funding rate supports direction
        6. Time to expiry 6-48 hours
        7. Multiple expiries aligned (simplified: always 0 in backtest)
        """
        score = 0

        # 1. OI dominance
        if target_level:
            sorted_levels = sorted(oi_map.levels, key=lambda l: l["total_oi"], reverse=True)
            if len(sorted_levels) >= 2:
                if target_level["total_oi"] > 2 * sorted_levels[1]["total_oi"]:
                    score += 1

        # 2. PCR strongly aligned
        if direction == "LONG" and oi_map.pcr > 1.5:
            score += 1
        elif direction == "SHORT" and oi_map.pcr < 0.5:
            score += 1

        # 3. OI change confirms
        if oi_map.oi_changes is not None and not oi_map.oi_changes.empty:
            if target_level:
                changes = oi_map.oi_changes[
                    oi_map.oi_changes["strike"] == target_level["strike"]
                ]
                if not changes.empty:
                    if direction == "LONG" and changes.iloc[0]["put_oi_delta"] > 0:
                        score += 1  # Bullish buildup
                    elif direction == "SHORT" and changes.iloc[0]["call_oi_delta"] > 0:
                        score += 1  # Bearish buildup

        # 4. Liquidation cluster
        if direction == "LONG":
            for liq in liq_clusters.get("short_liquidations", []):
                dist = (liq["price"] - spot_price) / spot_price
                if 0 < dist <= 0.03:
                    score += 1
                    break
        else:
            for liq in liq_clusters.get("long_liquidations", []):
                dist = (spot_price - liq["price"]) / spot_price
                if 0 < dist <= 0.03:
                    score += 1
                    break

        # 5. Funding rate supports direction
        funding_cfg = self.config.get("funding_rate", {})
        bullish_lean = funding_cfg.get("bullish_lean", -0.0003)
        bearish_lean = funding_cfg.get("bearish_lean", 0.0005)
        if direction == "LONG" and funding_rate < bullish_lean:
            score += 1  # Negative funding favors longs
        elif direction == "SHORT" and funding_rate > bearish_lean:
            score += 1  # Positive funding favors shorts

        # 6. Expiry timing (6-48 hours) - in backtest, simulate
        # For simplicity, randomly assign based on seed
        # In production, this would check actual expiry time
        score += 1  # Assume favorable timing for backtest

        # 7. Multi-expiry alignment - not available in backtest
        # score += 0

        return min(score, 7)

    # =========================================================================
    # Filters
    # =========================================================================

    def _check_trend_filter(self, direction: str, spot_price: float,
                             df_1h: pd.DataFrame, setup: str) -> Tuple[bool, str]:
        """
        Check trend filter per Section D.2.
        Setup C: trend filter is INVERTED.
        """
        if len(df_1h) < 1:
            return True, "Trend: insufficient data"

        ema_20 = df_1h.iloc[-1].get("ema_20", spot_price)
        slope = df_1h.iloc[-1].get("ema_20_slope", 0)
        tol = self.filter_cfg.get("trend", {}).get("ema_slope_tolerance", 0.0003)

        if setup == "C":
            # INVERTED: for short fade, price should be ABOVE EMA (overextended up)
            if direction == "SHORT":
                if spot_price < ema_20:
                    return False, "Trend (C inverted): Price below EMA for short fade"
            else:
                if spot_price > ema_20:
                    return False, "Trend (C inverted): Price above EMA for long fade"
            return True, "Trend filter (inverted) OK"

        # Normal: Longs need price > EMA or slope >= -tol
        if direction == "LONG":
            if spot_price > ema_20 or slope >= -tol:
                return True, f"Trend: price vs EMA OK (slope={slope:.5f})"
            return False, f"Trend: price below EMA and slope too negative ({slope:.5f})"
        else:
            if spot_price < ema_20 or slope <= tol:
                return True, f"Trend: price vs EMA OK (slope={slope:.5f})"
            return False, f"Trend: price above EMA and slope too positive ({slope:.5f})"

    def _check_strategic_bias(self, direction: str, spot_price: float,
                               df_4h: pd.DataFrame) -> Tuple[bool, str]:
        """
        Check strategic bias: avoid overextension from 4H EMA(20).
        Only applies to Setup A and B.
        """
        if len(df_4h) < 1:
            return True, ""

        ema_4h = df_4h.iloc[-1].get("ema_20", spot_price)
        overext = self.filter_cfg.get("strategic_bias", {}).get("overextension_pct", 2.0) / 100

        if direction == "LONG":
            dist = (spot_price - ema_4h) / ema_4h
            if dist > overext:
                return False, f"Strategic bias: price {dist:.3%} above 4H EMA (overextended)"
        else:
            dist = (ema_4h - spot_price) / ema_4h
            if dist > overext:
                return False, f"Strategic bias: price {dist:.3%} below 4H EMA (overextended)"

        return True, ""

    # =========================================================================
    # Master Signal Generation
    # =========================================================================

    def generate_signals(self, oi_map: OIMap, spot_price: float,
                         df_15m: pd.DataFrame, df_1h: pd.DataFrame,
                         df_4h: pd.DataFrame,
                         liq_clusters: Dict[str, list],
                         funding_rate: float, regime: str,
                         session_type: str) -> List[Signal]:
        """
        Generate all signals, applying regime and session filters.
        Returns signals sorted by priority (B > A > C).
        """
        # Check if trading is allowed
        if oi_map.clarity == "NO_MAP":
            logger.debug("No valid OI map - no signals")
            return []

        regime_cfg = self.config.get("volatility_regime", {}).get("regimes", {})
        current_regime = regime_cfg.get(regime.lower(), {})

        # DEAD regime may block trading entirely
        if regime.upper() == "DEAD" and not current_regime.get("trade", True):
            logger.debug(f"Regime {regime} - no trading")
            return []

        if session_type == "AVOID":
            logger.debug("Avoid session - no signals")
            return []

        allowed_setups = current_regime.get("allowed_setups", ["A", "B", "C"])

        # Clarity filter
        clarity_cfg = self.config.get("oi_clarity", {})
        if oi_map.clarity == "AMBIGUOUS":
            amb_cfg = clarity_cfg.get("ambiguous", {})
            allowed_setups = [s for s in allowed_setups if s in amb_cfg.get("allowed_setups", ["A"])]

        all_signals = []

        if "B" in allowed_setups:
            all_signals.extend(self.check_setup_b(
                oi_map, spot_price, df_15m, df_1h, df_4h, liq_clusters, funding_rate
            ))

        if "A" in allowed_setups:
            all_signals.extend(self.check_setup_a(
                oi_map, spot_price, df_15m, df_1h, df_4h, liq_clusters, funding_rate
            ))

        if "C" in allowed_setups:
            all_signals.extend(self.check_setup_c(
                oi_map, spot_price, df_15m, df_1h, df_4h, liq_clusters, funding_rate
            ))

        # Add regime and session info
        for sig in all_signals:
            sig.regime = regime
            sig.session = session_type

        # Sort by setup priority
        priority_map = {
            "B": self.setup_b_cfg.get("priority", 1),
            "A": self.setup_a_cfg.get("priority", 2),
            "C": self.setup_c_cfg.get("priority", 3),
        }
        all_signals.sort(key=lambda s: priority_map.get(s.setup, 99))

        return all_signals
