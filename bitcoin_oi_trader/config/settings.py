"""
Configuration settings for Bitcoin OI Trader
"""
import os
from datetime import time

# ============================================================================
# EXCHANGE API SETTINGS
# ============================================================================
# Options exchanges to fetch OI from (can use multiple)
OPTIONS_EXCHANGES = ["delta"]  # Delta Exchange only
FUTURES_EXCHANGE = "binance"  # Exchange for futures price data

# API Credentials (use environment variables for security)
DERIBIT_API_KEY = os.getenv("DERIBIT_API_KEY", "")
DERIBIT_API_SECRET = os.getenv("DERIBIT_API_SECRET", "")
DELTA_API_KEY = os.getenv("DELTA_API_KEY", "")
DELTA_API_SECRET = os.getenv("DELTA_API_SECRET", "")
BINANCE_API_KEY = os.getenv("BINANCE_API_KEY", "")
BINANCE_API_SECRET = os.getenv("BINANCE_API_SECRET", "")

# Testnet mode (set to False for live trading)
USE_TESTNET = False  # Delta Exchange doesn't have testnet in CCXT

# ============================================================================
# DATA COLLECTION SETTINGS
# ============================================================================
# Symbols
BASE_CURRENCY = "BTC"
QUOTE_CURRENCY = "USD"
FUTURES_SYMBOL = "BTC/USDT"

# OI data collection frequency (in minutes)
OI_FETCH_INTERVAL = 5  # Fetch OI every 5 minutes

# Expiry to track
# Options: 'daily', 'weekly', 'monthly', 'all', or specific date 'YYYY-MM-DD'
# 'all' fetches OI from ALL available expiries (recommended for full OI picture)
TRACK_EXPIRY = "all"

# How many days of historical data to fetch on first run
INITIAL_HISTORY_DAYS = 7

# ============================================================================
# LOOKBACK PERIODS (in minutes)
# ============================================================================
LOOKBACK_PERIODS = {
    "5min": 5,
    "10min": 10,
    "15min": 15,
    "30min": 30,
    "1h": 60,
    "4h": 240,
    "24h": 1440
}

# ============================================================================
# DATABASE SETTINGS
# ============================================================================
DB_PATH = "D:/Claude code/bitcoin_OI/data/oi_database.db"  # SQLite database path
DB_RETENTION_DAYS = 30  # Keep data for 30 days

# ============================================================================
# ANALYSIS SETTINGS
# ============================================================================
# Strike price range to analyze (percentage from current price)
STRIKE_RANGE_PERCENT = 15  # Analyze strikes within ±15% of current price

# Minimum OI threshold to consider (filter noise)
MIN_OI_THRESHOLD = 1  # Minimum 1 contract (lowered for Delta Exchange)

# Number of top OI strikes to track
TOP_STRIKES_COUNT = 5

# ============================================================================
# ALERT TRIGGER THRESHOLDS
# ============================================================================
# OI Change thresholds (percentage) - LOWER for early detection
OI_SPIKE_THRESHOLD = 10  # Alert if OI increases >10% (lowered for 5-10min detection)
OI_DROP_THRESHOLD = -10  # Alert if OI decreases >10%

# Timeframe-specific spike thresholds (use these for multi-TF analysis)
OI_SPIKE_THRESHOLDS = {
    "5min": 8,    # 8% spike in 5min is significant
    "10min": 10,  # 10% spike in 10min
    "15min": 12,  # 12% spike in 15min
    "1h": 20,     # 20% spike in 1h (original)
}

# Flow thresholds (net call - put flow in contracts) - LOWER for faster detection
STRONG_BULLISH_FLOW = 5000  # Net call flow > 5000 contracts
STRONG_BEARISH_FLOW = -5000  # Net put flow > 5000 contracts

# Max Pain proximity (percentage)
MAX_PAIN_PROXIMITY_PERCENT = 2  # Alert if price within 2% of max pain

# Put/Call ratio thresholds
EXTREME_PC_RATIO_HIGH = 1.5  # Extremely bearish
EXTREME_PC_RATIO_LOW = 0.67  # Extremely bullish

# Gamma wall threshold (OI concentration)
GAMMA_WALL_THRESHOLD = 10000  # Single strike with >10k OI considered a wall

# ============================================================================
# TRADING STRATEGY SETTINGS
# ============================================================================
# Signal confidence thresholds
MIN_SIGNAL_CONFIDENCE = 70  # Minimum 70% confidence to generate signal

# Risk management
DEFAULT_STOP_LOSS_PERCENT = 2  # 2% stop loss
DEFAULT_POSITION_SIZE_PERCENT = 5  # 5% of capital per trade

# ============================================================================
# EXECUTION SETTINGS
# ============================================================================
# Trading mode
AUTO_TRADE = False  # Set to True to enable automatic trade execution
DRY_RUN = True  # Log trades without executing

# ============================================================================
# NOTIFICATION SETTINGS
# ============================================================================
ENABLE_NOTIFICATIONS = True

# Available notification methods:
#   'console'  - Print to terminal (always enabled)
#   'telegram' - Send to Telegram bot (requires bot token and chat ID)
#   'desktop'  - Windows desktop notifications (popup)
#   'sound'    - Play beep sound on alerts
#   'file'     - Write to logs/alerts.txt
#
# Enable multiple methods by adding to the list:
NOTIFICATION_METHODS = ["console", "desktop", "sound"]  # Add "telegram" after setup

# Telegram settings (if enabled)
# Setup guide:
#   1. Message @BotFather on Telegram, send /newbot
#   2. Copy the bot token
#   3. Message your bot, then visit: https://api.telegram.org/bot<TOKEN>/getUpdates
#   4. Find your chat_id in the response
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Alert frequency (avoid spam)
MIN_ALERT_INTERVAL_MINUTES = 5  # Don't send same alert type within 5 minutes

# ============================================================================
# WEB DASHBOARD SETTINGS
# ============================================================================
DASHBOARD_HOST = "127.0.0.1"  # Use "0.0.0.0" to allow external access
DASHBOARD_PORT = 5000
DASHBOARD_AUTO_REFRESH = 30  # Auto-refresh interval in seconds

# ============================================================================
# LOGGING SETTINGS
# ============================================================================
LOG_LEVEL = "INFO"  # Options: DEBUG, INFO, WARNING, ERROR
LOG_FILE = "logs/oi_trader.log"
LOG_TO_CONSOLE = True
LOG_TO_FILE = True

# ============================================================================
# SCHEDULER SETTINGS
# ============================================================================
# Trading hours (24-hour format, UTC)
TRADING_START_TIME = time(0, 0)  # 00:00 UTC
TRADING_END_TIME = time(23, 59)  # 23:59 UTC (24/7 for crypto)

# Run analysis every N minutes
ANALYSIS_INTERVAL = 5  # Run analysis every 5 minutes

# ============================================================================
# ADVANCED SETTINGS
# ============================================================================
# Price action confirmation
REQUIRE_PRICE_CONFIRMATION = True  # Wait for price action to confirm OI signals

# Divergence detection
ENABLE_DIVERGENCE_ALERTS = True  # Alert when price and OI flow diverge

# Backtesting mode
BACKTEST_MODE = False  # Set to True to run historical analysis
BACKTEST_START_DATE = "2024-01-01"
BACKTEST_END_DATE = "2024-12-31"
