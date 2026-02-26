"""
Strategy rules and trading logic configuration
"""

# ============================================================================
# SIGNAL GENERATION RULES
# ============================================================================

# Rule weights (total should be 100)
SIGNAL_WEIGHTS = {
    "oi_flow": 30,          # OI change direction weight
    "oi_magnitude": 20,     # Size of OI change weight
    "pc_ratio": 15,         # Put/Call ratio weight
    "max_pain": 10,         # Distance from max pain weight
    "gamma_walls": 15,      # Proximity to gamma walls weight
    "price_action": 10      # Price action confirmation weight
}

# ============================================================================
# BULLISH SIGNAL CONDITIONS
# ============================================================================
BULLISH_CONDITIONS = {
    # OI Flow
    "call_flow_positive": True,          # Call OI increasing
    "put_flow_negative": False,          # Put OI decreasing (optional)
    "net_flow_threshold": 3000,          # Net flow > 3000 contracts

    # OI Magnitude
    "call_oi_spike_1h": 15,              # Call OI up >15% in 1h
    "call_oi_spike_4h": 25,              # Call OI up >25% in 4h

    # Put/Call Ratio
    "pc_ratio_below": 0.9,               # P/C ratio < 0.9 is bullish

    # Max Pain
    "price_above_max_pain": True,        # Price above max pain
    "max_pain_distance_min": 1.0,        # At least 1% above max pain

    # Gamma Walls
    "call_wall_above": True,             # High call OI above current price
    "wall_distance_percent": 3,          # Wall within 3% above price

    # Price Action
    "price_breakout": True,              # Price breaking resistance
    "volume_confirmation": False,        # Volume spike (optional)
}

# ============================================================================
# BEARISH SIGNAL CONDITIONS
# ============================================================================
BEARISH_CONDITIONS = {
    # OI Flow
    "put_flow_positive": True,           # Put OI increasing
    "call_flow_negative": False,         # Call OI decreasing (optional)
    "net_flow_threshold": -3000,         # Net flow < -3000 contracts

    # OI Magnitude
    "put_oi_spike_1h": 15,               # Put OI up >15% in 1h
    "put_oi_spike_4h": 25,               # Put OI up >25% in 4h

    # Put/Call Ratio
    "pc_ratio_above": 1.2,               # P/C ratio > 1.2 is bearish

    # Max Pain
    "price_below_max_pain": True,        # Price below max pain
    "max_pain_distance_min": 1.0,        # At least 1% below max pain

    # Gamma Walls
    "put_wall_below": True,              # High put OI below current price
    "wall_distance_percent": 3,          # Wall within 3% below price

    # Price Action
    "price_rejection": True,             # Price rejecting resistance
    "volume_confirmation": False,        # Volume spike (optional)
}

# ============================================================================
# CONFLUENCE SCORING
# ============================================================================
# How many conditions must be met for different confidence levels
CONFIDENCE_LEVELS = {
    "high": {
        "min_conditions": 5,             # At least 5 conditions met
        "min_score": 75,                 # Weighted score >= 75
        "require_flow": True,            # Must have OI flow in direction
        "require_price": True            # Must have price confirmation
    },
    "medium": {
        "min_conditions": 3,
        "min_score": 60,
        "require_flow": True,
        "require_price": False
    },
    "low": {
        "min_conditions": 2,
        "min_score": 45,
        "require_flow": False,
        "require_price": False
    }
}

# ============================================================================
# SPECIAL SCENARIOS
# ============================================================================

# Gamma Squeeze Detection
GAMMA_SQUEEZE = {
    "enabled": True,
    "call_oi_threshold": 15000,          # High call OI at strike
    "price_distance_percent": 2,         # Price within 2% of strike
    "oi_increase_1h": 30,                # OI spiked >30% in 1h
    "confidence_boost": 20               # Add 20 points to confidence
}

# Max Pain Magnet
MAX_PAIN_MAGNET = {
    "enabled": True,
    "distance_threshold": 1.5,           # Price within 1.5% of max pain
    "expiry_hours_away": 8,              # Less than 8h until expiry
    "bias_toward_max_pain": True         # Predict move toward max pain
}

# OI Divergence (contrarian signal)
OI_DIVERGENCE = {
    "enabled": True,
    "price_up_oi_down": {                # Price rising but bearish OI flow
        "signal": "warning",              # Warn, don't take position
        "confidence_penalty": -30         # Reduce confidence
    },
    "price_down_oi_up": {                # Price falling but bullish OI flow
        "signal": "warning",
        "confidence_penalty": -30
    }
}

# Flow Reversal
FLOW_REVERSAL = {
    "enabled": True,
    "lookback_hours": 4,                 # Check flow direction 4h ago
    "reversal_threshold": 5000,          # Net flow changed by >5000 contracts
    "high_confidence": True              # Flow reversals are high confidence
}

# ============================================================================
# POSITION MANAGEMENT
# ============================================================================

# Entry rules
ENTRY_RULES = {
    "wait_for_confirmation": True,       # Wait for price to confirm
    "confirmation_candles": 2,           # Wait for 2 candles (e.g., 2x 15min)
    "avoid_low_liquidity": True,         # Skip if volume too low
}

# Exit rules
EXIT_RULES = {
    "take_profit_levels": [              # Multiple TP levels
        {"percent": 2, "size": 50},      # Take 50% at 2% profit
        {"percent": 4, "size": 30},      # Take 30% at 4% profit
        {"percent": 6, "size": 20}       # Take 20% at 6% profit
    ],
    "stop_loss_percent": 2,              # 2% stop loss
    "trailing_stop": True,               # Enable trailing stop
    "trailing_stop_activation": 3,       # Activate after 3% profit
    "trailing_stop_distance": 1.5        # Trail by 1.5%
}

# Time-based exits
TIME_EXITS = {
    "enabled": True,
    "max_hold_hours": 24,                # Close position after 24h
    "close_before_expiry_hours": 2       # Close 2h before options expiry
}

# ============================================================================
# RISK MANAGEMENT
# ============================================================================

# Position sizing
POSITION_SIZING = {
    "method": "confidence_based",        # Options: 'fixed', 'confidence_based', 'kelly'
    "base_size_percent": 3,              # Base position: 3% of capital
    "max_size_percent": 10,              # Never exceed 10% of capital
    "scale_with_confidence": True,       # Larger size for high confidence
    "confidence_multipliers": {
        "high": 1.5,                     # 1.5x base size for high confidence
        "medium": 1.0,                   # 1.0x base size for medium
        "low": 0.5                       # 0.5x base size for low
    }
}

# Portfolio limits
PORTFOLIO_LIMITS = {
    "max_open_positions": 3,             # Max 3 concurrent positions
    "max_daily_trades": 10,              # Max 10 trades per day
    "max_daily_loss_percent": 5,         # Stop trading if -5% daily loss
    "max_correlation": 0.7               # Don't open correlated positions
}

# ============================================================================
# MARKET CONDITION FILTERS
# ============================================================================

# Don't trade in certain conditions
MARKET_FILTERS = {
    "min_btc_price": 20000,              # Don't trade if BTC < $20k
    "max_btc_price": 150000,             # Don't trade if BTC > $150k
    "max_volatility": 100,               # Skip if IV > 100%
    "min_volume_24h": 1000000000,        # Require $1B+ daily volume
    "avoid_major_news": True,            # Skip during major news (manual)
}
