"""
OI Gravity Strategy - Technical Indicators Module

Secondary indicators for timing and filtering (OI data is primary).
Implements:
- EMA(20) on 1H and 4H
- Bollinger Bands(20, 2.0) on 15m
- RSI(14) on 15m
- Volume SMA(20) on 15m
- ATR(14) on 1H
- Volatility regime classification
- OI map analysis (max pain, PCR, level classification)
"""

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


# =============================================================================
# Technical Indicators
# =============================================================================

def calculate_ema(df: pd.DataFrame, period: int,
                  column: str = "close") -> pd.Series:
    """Calculate Exponential Moving Average."""
    return df[column].ewm(span=period, adjust=False).mean()


def calculate_ema_slope(ema: pd.Series, lookback: int = 3) -> pd.Series:
    """
    Calculate EMA slope as percentage change over lookback bars.
    slope = (EMA_now - EMA_N_bars_ago) / EMA_N_bars_ago
    """
    return (ema - ema.shift(lookback)) / ema.shift(lookback)


def calculate_bollinger_bands(df: pd.DataFrame, period: int = 20,
                               std_dev: float = 2.0,
                               column: str = "close") -> Dict[str, pd.Series]:
    """
    Calculate Bollinger Bands.

    Returns dict with 'upper', 'middle', 'lower' bands.
    """
    middle = df[column].rolling(window=period).mean()
    std = df[column].rolling(window=period).std()
    return {
        "upper": middle + std_dev * std,
        "middle": middle,
        "lower": middle - std_dev * std
    }


def calculate_rsi(df: pd.DataFrame, period: int = 14,
                  column: str = "close") -> pd.Series:
    """Calculate Relative Strength Index."""
    delta = df[column].diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)

    avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50)


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Average True Range."""
    high = df["high"]
    low = df["low"]
    close = df["close"].shift(1)

    tr1 = high - low
    tr2 = (high - close).abs()
    tr3 = (low - close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    return tr.ewm(alpha=1 / period, min_periods=period).mean()


def calculate_volume_sma(df: pd.DataFrame, period: int = 20) -> pd.Series:
    """Calculate Volume Simple Moving Average."""
    return df["volume"].rolling(window=period).mean()


def calculate_volume_ratio(df: pd.DataFrame, period: int = 20) -> pd.Series:
    """Calculate volume ratio: current volume / SMA(volume)."""
    sma = calculate_volume_sma(df, period)
    return df["volume"] / sma.replace(0, np.nan)


# =============================================================================
# Candle Pattern Detection
# =============================================================================

def detect_bullish_patterns(df: pd.DataFrame) -> pd.Series:
    """
    Detect bullish candle patterns: engulfing, hammer, morning star.
    Returns boolean Series.
    """
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    body = (c - o).abs()
    candle_range = h - l

    # Bullish engulfing
    prev_bearish = o.shift(1) > c.shift(1)
    curr_bullish = c > o
    engulfing = prev_bearish & curr_bullish & (c > o.shift(1)) & (o < c.shift(1))

    # Hammer (long lower wick, small body at top)
    lower_wick = pd.concat([o, c], axis=1).min(axis=1) - l
    upper_wick = h - pd.concat([o, c], axis=1).max(axis=1)
    hammer = (lower_wick > 2 * body) & (upper_wick < body * 0.5) & (candle_range > 0)

    # Morning star (3-candle): bearish, small body, bullish
    prev2_bearish = (o.shift(2) > c.shift(2)) & (body.shift(2) > body.shift(2).rolling(10).mean() * 0.5)
    small_body = body.shift(1) < body.shift(1).rolling(10).mean() * 0.5
    morning_star = prev2_bearish & small_body & curr_bullish & (c > (o.shift(2) + c.shift(2)) / 2)

    return engulfing | hammer | morning_star


def detect_bearish_patterns(df: pd.DataFrame) -> pd.Series:
    """
    Detect bearish candle patterns: engulfing, shooting star, evening star.
    Returns boolean Series.
    """
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    body = (c - o).abs()
    candle_range = h - l

    # Bearish engulfing
    prev_bullish = c.shift(1) > o.shift(1)
    curr_bearish = o > c
    engulfing = prev_bullish & curr_bearish & (o > c.shift(1)) & (c < o.shift(1))

    # Shooting star (long upper wick, small body at bottom)
    upper_wick = h - pd.concat([o, c], axis=1).max(axis=1)
    lower_wick = pd.concat([o, c], axis=1).min(axis=1) - l
    shooting_star = (upper_wick > 2 * body) & (lower_wick < body * 0.5) & (candle_range > 0)

    # Evening star
    prev2_bullish = (c.shift(2) > o.shift(2)) & (body.shift(2) > body.shift(2).rolling(10).mean() * 0.5)
    small_body = body.shift(1) < body.shift(1).rolling(10).mean() * 0.5
    evening_star = prev2_bullish & small_body & curr_bearish & (c < (o.shift(2) + c.shift(2)) / 2)

    return engulfing | shooting_star | evening_star


def detect_declining_volume(df: pd.DataFrame, direction: str,
                            min_candles: int = 2) -> pd.Series:
    """
    Detect declining volume on candles in a given direction.
    direction: 'up' (green candles) or 'down' (red candles)
    """
    is_up = df["close"] > df["open"]
    is_down = df["close"] < df["open"]

    result = pd.Series(False, index=df.index)

    for i in range(min_candles, len(df)):
        volumes = []
        for j in range(min_candles + 1):
            idx = i - j
            if idx < 0:
                break
            if direction == "up" and is_up.iloc[idx]:
                volumes.append(df["volume"].iloc[idx])
            elif direction == "down" and is_down.iloc[idx]:
                volumes.append(df["volume"].iloc[idx])

        if len(volumes) >= min_candles + 1:
            # Check if volumes are declining
            declining = all(volumes[k] < volumes[k + 1] for k in range(len(volumes) - 1))
            result.iloc[i] = declining

    return result


# =============================================================================
# OI Map Analysis
# =============================================================================

def calculate_max_pain(oi_df: pd.DataFrame) -> float:
    """
    Calculate max pain strike: the price that minimizes total option
    holder losses (or equivalently, total payout by option writers).

    max_pain = strike that minimizes:
      sum(call_oi[i] * max(0, strike[i] - S)) +
      sum(put_oi[i] * max(0, S - strike[i]))
    for all strikes, where S is the candidate.
    """
    if oi_df.empty:
        return 0.0

    strikes = oi_df["strike"].values
    call_oi = oi_df["call_oi"].values
    put_oi = oi_df["put_oi"].values

    min_pain = float("inf")
    max_pain_strike = strikes[0]

    for s in strikes:
        call_pain = np.sum(call_oi * np.maximum(0, strikes - s))
        put_pain = np.sum(put_oi * np.maximum(0, s - strikes))
        total_pain = call_pain + put_pain

        if total_pain < min_pain:
            min_pain = total_pain
            max_pain_strike = s

    return float(max_pain_strike)


def calculate_pcr(oi_df: pd.DataFrame) -> float:
    """
    Calculate Put-Call Ratio across all strikes.
    PCR = total_put_oi / total_call_oi
    """
    if oi_df.empty:
        return 1.0

    total_put = oi_df["put_oi"].sum()
    total_call = oi_df["call_oi"].sum()

    if total_call == 0:
        return 999.0
    return total_put / total_call


def classify_pcr(pcr: float, config: dict) -> str:
    """Classify PCR into bias label."""
    pcr_cfg = config.get("pcr", {})
    if pcr > pcr_cfg.get("bullish", 1.5):
        return "BULLISH"
    elif pcr > pcr_cfg.get("mildly_bullish_low", 1.2):
        return "MILDLY_BULLISH"
    elif pcr >= pcr_cfg.get("neutral_low", 0.8):
        return "NEUTRAL"
    elif pcr >= pcr_cfg.get("mildly_bearish_low", 0.5):
        return "MILDLY_BEARISH"
    else:
        return "BEARISH"


def classify_oi_levels(oi_df: pd.DataFrame,
                       config: dict) -> List[dict]:
    """
    Identify and classify major OI levels.

    Returns list of dicts: {strike, total_oi, call_oi, put_oi, tier, classification}
    Classification: PUT_WALL, CALL_WALL, FORTRESS
    """
    if oi_df.empty:
        return []

    oi_config = config.get("oi_data", {})
    tier1_count = oi_config.get("tier1_count", 3)
    tier2_mult = oi_config.get("tier2_threshold_mult", 1.5)
    put_wall_ratio = oi_config.get("put_wall_ratio", 2.0)
    call_wall_ratio = oi_config.get("call_wall_ratio", 2.0)

    # Sort by total OI descending
    sorted_df = oi_df.sort_values("total_oi", ascending=False)
    median_oi = oi_df["total_oi"].median()

    levels = []
    tier1_strikes = set()

    # Tier 1: top N by total OI
    for _, row in sorted_df.head(tier1_count).iterrows():
        strike = row["strike"]
        tier1_strikes.add(strike)
        classification = _classify_single_level(
            row["call_oi"], row["put_oi"], put_wall_ratio, call_wall_ratio
        )
        levels.append({
            "strike": strike,
            "total_oi": row["total_oi"],
            "call_oi": row["call_oi"],
            "put_oi": row["put_oi"],
            "tier": 1,
            "classification": classification
        })

    # Tier 2: OI > tier2_mult * median, not already Tier 1
    for _, row in sorted_df.iterrows():
        strike = row["strike"]
        if strike in tier1_strikes:
            continue
        if row["total_oi"] > tier2_mult * median_oi:
            classification = _classify_single_level(
                row["call_oi"], row["put_oi"], put_wall_ratio, call_wall_ratio
            )
            levels.append({
                "strike": strike,
                "total_oi": row["total_oi"],
                "call_oi": row["call_oi"],
                "put_oi": row["put_oi"],
                "tier": 2,
                "classification": classification
            })

    return sorted(levels, key=lambda x: x["strike"])


def _classify_single_level(call_oi: float, put_oi: float,
                           put_wall_ratio: float,
                           call_wall_ratio: float) -> str:
    """Classify a single OI level as PUT_WALL, CALL_WALL, or FORTRESS."""
    if call_oi == 0 and put_oi == 0:
        return "FORTRESS"
    if put_oi > put_wall_ratio * call_oi:
        return "PUT_WALL"
    if call_oi > call_wall_ratio * put_oi:
        return "CALL_WALL"
    return "FORTRESS"


def assess_oi_clarity(oi_levels: List[dict], spot_price: float,
                      max_pain: float, oi_df: pd.DataFrame,
                      config: dict) -> str:
    """
    Assess OI map clarity: CLEAR, AMBIGUOUS, or NO_MAP.

    CLEAR: >= 2 Tier 1 levels within +/-5%, one above/below, max pain in range
    AMBIGUOUS: 1 Tier 1, or levels too close, or flat OI
    NO_MAP: no Tier 1, or total OI < threshold
    """
    clarity_cfg = config.get("oi_clarity", {})
    oi_config = config.get("oi_data", {})
    min_oi = oi_config.get("min_total_oi_btc", 1000)

    # Check total OI
    total_oi = oi_df["total_oi"].sum() if not oi_df.empty else 0
    if total_oi < min_oi:
        return "NO_MAP"

    # Filter Tier 1 levels within +/-5% of spot
    tier1_levels = [l for l in oi_levels
                    if l["tier"] == 1
                    and abs(l["strike"] - spot_price) / spot_price <= 0.05]

    if len(tier1_levels) < 1:
        return "NO_MAP"

    if len(tier1_levels) < 2:
        return "AMBIGUOUS"

    # Check above and below
    above = [l for l in tier1_levels if l["strike"] > spot_price]
    below = [l for l in tier1_levels if l["strike"] < spot_price]
    if not above or not below:
        return "AMBIGUOUS"

    # Check Tier 1 levels not too close (< 1% apart)
    strikes = sorted([l["strike"] for l in tier1_levels])
    for i in range(len(strikes) - 1):
        if (strikes[i + 1] - strikes[i]) / strikes[i] < 0.01:
            return "AMBIGUOUS"

    # Check Tier 1 OI strength
    median_oi = oi_df["total_oi"].median() if not oi_df.empty else 0
    min_mult = clarity_cfg.get("clear", {}).get("tier1_min_oi_mult", 3.0)
    strong_count = sum(1 for l in tier1_levels if l["total_oi"] > min_mult * median_oi)
    if strong_count < 2:
        return "AMBIGUOUS"

    return "CLEAR"


def compute_oi_changes(current_oi: pd.DataFrame,
                       previous_oi: Optional[pd.DataFrame]) -> pd.DataFrame:
    """
    Compute OI changes between current and previous snapshot.

    Returns DataFrame with: strike, call_oi_delta, put_oi_delta, interpretation
    """
    if previous_oi is None or previous_oi.empty:
        result = current_oi[["strike"]].copy()
        result["call_oi_delta"] = 0.0
        result["put_oi_delta"] = 0.0
        result["interpretation"] = "NO_DATA"
        return result

    merged = pd.merge(
        current_oi[["strike", "call_oi", "put_oi"]],
        previous_oi[["strike", "call_oi", "put_oi"]],
        on="strike", how="outer", suffixes=("_now", "_prev")
    ).fillna(0)

    merged["call_oi_delta"] = merged["call_oi_now"] - merged["call_oi_prev"]
    merged["put_oi_delta"] = merged["put_oi_now"] - merged["put_oi_prev"]

    return merged[["strike", "call_oi_delta", "put_oi_delta"]]


def interpret_oi_change(call_delta: float, put_delta: float,
                        price_rising: bool) -> str:
    """
    Interpret OI change direction:
    - call_delta > 0 AND price rising   -> BULLISH_BUILDUP
    - put_delta > 0 AND price falling   -> BEARISH_BUILDUP
    - call_delta < 0 AND price falling  -> LONG_UNWINDING
    - put_delta < 0 AND price rising    -> SHORT_COVERING
    """
    if call_delta > 0 and price_rising:
        return "BULLISH_BUILDUP"
    if put_delta > 0 and not price_rising:
        return "BEARISH_BUILDUP"
    if call_delta < 0 and not price_rising:
        return "LONG_UNWINDING"
    if put_delta < 0 and price_rising:
        return "SHORT_COVERING"
    return "MIXED"


# =============================================================================
# Volatility Regime Classification
# =============================================================================

def classify_volatility_regime(atr_series: pd.Series,
                                config: dict) -> pd.Series:
    """
    Classify volatility regime based on ATR percentile (30-day rolling).

    Returns Series with regime labels: DEAD, LOW, NORMAL, HIGH, EXTREME
    """
    regime_cfg = config.get("volatility_regime", {})
    rolling_days = regime_cfg.get("atr_rolling_days", 30)
    # Approximate rolling window in 1H bars
    window = rolling_days * 24

    percentile = atr_series.rolling(window=window, min_periods=max(24, window // 4)).apply(
        lambda x: pd.Series(x).rank(pct=True).iloc[-1] * 100,
        raw=False
    )

    regimes = regime_cfg.get("regimes", {})

    def _classify(pctl):
        if pd.isna(pctl):
            return "NORMAL"
        if pctl < regimes.get("dead", {}).get("percentile_max", 10):
            return "DEAD"
        elif pctl < regimes.get("low", {}).get("percentile_max", 30):
            return "LOW"
        elif pctl < regimes.get("normal", {}).get("percentile_max", 80):
            return "NORMAL"
        elif pctl < regimes.get("high", {}).get("percentile_max", 95):
            return "HIGH"
        else:
            return "EXTREME"

    return percentile.apply(_classify)


# =============================================================================
# Session Classification
# =============================================================================

def classify_session(timestamp: pd.Timestamp, config: dict) -> Tuple[str, float]:
    """
    Classify time of day into session type and size multiplier.

    Returns (session_type, size_multiplier)
    """
    session_cfg = config.get("session", {})
    hour_minute = timestamp.strftime("%H:%M")

    for period in session_cfg.get("preferred", []):
        if period["start"] <= hour_minute < period["end"]:
            return "PREFERRED", 1.0

    for period in session_cfg.get("acceptable", []):
        if period["start"] <= hour_minute < period["end"]:
            return "ACCEPTABLE", 0.75

    # Handle wrap-around for avoid periods (20:00-00:00)
    for period in session_cfg.get("avoid", []):
        start = period["start"]
        end = period["end"]
        if start > end:  # Wraps midnight
            if hour_minute >= start or hour_minute < end:
                return "AVOID", 0.0
        elif start <= hour_minute < end:
            return "AVOID", 0.0

    return "ACCEPTABLE", 0.75


# =============================================================================
# Master Indicator Function
# =============================================================================

def add_all_indicators(data: Dict[str, pd.DataFrame],
                       config: dict) -> Dict[str, pd.DataFrame]:
    """
    Add all technical indicators to multi-timeframe data.

    Args:
        data: Dict with keys '15m', '1h', '4h' containing OHLCV DataFrames
        config: Strategy configuration

    Returns:
        Same dict with indicators added as columns
    """
    ind_cfg = config.get("indicators", {})

    # 15m indicators
    if "15m" in data:
        df = data["15m"]
        bb_period = ind_cfg.get("bollinger_bands", {}).get("period", 20)
        bb_std = ind_cfg.get("bollinger_bands", {}).get("std_dev", 2.0)
        bb = calculate_bollinger_bands(df, bb_period, bb_std)
        df["bb_upper"] = bb["upper"]
        df["bb_middle"] = bb["middle"]
        df["bb_lower"] = bb["lower"]

        rsi_period = ind_cfg.get("rsi", {}).get("period", 14)
        df["rsi"] = calculate_rsi(df, rsi_period)

        vol_period = ind_cfg.get("volume_sma", {}).get("period", 20)
        df["volume_sma"] = calculate_volume_sma(df, vol_period)
        df["volume_ratio"] = calculate_volume_ratio(df, vol_period)

        df["bullish_pattern"] = detect_bullish_patterns(df)
        df["bearish_pattern"] = detect_bearish_patterns(df)

        data["15m"] = df

    # 1H indicators
    if "1h" in data:
        df = data["1h"]
        ema_period = ind_cfg.get("ema", {}).get("period_1h", 20)
        df["ema_20"] = calculate_ema(df, ema_period)
        df["ema_20_slope"] = calculate_ema_slope(df["ema_20"], lookback=3)

        atr_period = ind_cfg.get("atr", {}).get("period", 14)
        df["atr"] = calculate_atr(df, atr_period)
        df["volatility_regime"] = classify_volatility_regime(df["atr"], config)

        data["1h"] = df

    # 4H indicators
    if "4h" in data:
        df = data["4h"]
        ema_period = ind_cfg.get("ema", {}).get("period_4h", 20)
        df["ema_20"] = calculate_ema(df, ema_period)
        df["ema_20_slope"] = calculate_ema_slope(df["ema_20"], lookback=3)

        data["4h"] = df

    logger.info("All indicators calculated across timeframes")
    return data
