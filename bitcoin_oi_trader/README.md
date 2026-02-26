# Bitcoin OI Trader

Automated Bitcoin futures trading system based on Options Open Interest (OI) analysis and flow detection.

## Overview

This system analyzes Bitcoin options Open Interest data to generate trading signals for Bitcoin futures. It tracks:

- **Absolute OI**: Total call/put OI, Put/Call ratio, Max Pain
- **Delta OI (Flow)**: Changes in OI over time (15min, 1h, 4h, 24h)
- **Key Levels**: Gamma walls, support/resistance based on OI
- **Special Setups**: Gamma squeeze potential, flow reversals

## Key Features

- Real-time OI data fetching from Deribit
- Multi-timeframe flow analysis (15min to 24h lookback)
- Weighted signal generation combining multiple factors
- Automatic alert system for important events
- SQLite database for historical analysis
- Configurable intervals and thresholds
- Risk management with position sizing

## Architecture

```
bitcoin_oi_trader/
├── config/                 # Configuration files
│   ├── settings.py         # System settings
│   └── strategy_config.py  # Trading strategy rules
├── data/                   # Data layer
│   ├── api_client.py       # Exchange API wrapper
│   ├── database.py         # SQLite database manager
│   └── oi_fetcher.py       # OI data fetcher
├── analysis/               # Analysis modules
│   ├── oi_analyzer.py      # Absolute OI analysis
│   └── delta_oi_analyzer.py # Flow analysis (Delta OI)
├── strategy/               # Trading strategy
│   └── signal_generator.py # Signal generation
├── execution/              # Execution layer
│   └── notifier.py         # Alert system
├── utils/                  # Utilities
│   ├── logger.py           # Logging
│   └── visualizer.py       # ASCII visualizations
└── main.py                 # Main entry point
```

## Installation

### Requirements

- Python 3.8+
- pip

### Setup

1. Clone the repository:
```bash
cd bitcoin_oi_trader
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Create a `.env` file (optional for API keys):
```bash
cp .env.example .env
# Edit .env with your API keys
```

4. Configure settings:
   - Edit `config/settings.py` for system settings
   - Edit `config/strategy_config.py` for trading rules

## Configuration

### Key Settings in `config/settings.py`:

```python
# Data collection frequency
OI_FETCH_INTERVAL = 15  # Fetch OI every 15 minutes

# Lookback periods for Delta OI
LOOKBACK_PERIODS = {
    "15min": 15,
    "1h": 60,
    "4h": 240,
    "24h": 1440
}

# Alert thresholds
OI_SPIKE_THRESHOLD = 20  # Alert if OI increases >20%
STRONG_BULLISH_FLOW = 5000  # Net call flow threshold
MAX_PAIN_PROXIMITY_PERCENT = 2  # Alert if price within 2% of max pain

# Trading
AUTO_TRADE = False  # Set to True for automatic execution
DRY_RUN = True  # Log trades without executing
```

### Strategy Configuration in `config/strategy_config.py`:

```python
# Signal weights (total 100)
SIGNAL_WEIGHTS = {
    "oi_flow": 30,          # OI change direction
    "oi_magnitude": 20,     # Size of OI change
    "pc_ratio": 15,         # Put/Call ratio
    "max_pain": 10,         # Distance from max pain
    "gamma_walls": 15,      # Proximity to gamma walls
    "price_action": 10      # Price action confirmation
}

# Position sizing
POSITION_SIZING = {
    "base_size_percent": 3,      # 3% of capital
    "max_size_percent": 10,      # Never exceed 10%
    "scale_with_confidence": True
}
```

## Usage

### Run Continuous Mode

Start the system to run continuously at configured intervals:

```bash
python main.py --mode run
```

This will:
1. Fetch OI data every N minutes
2. Analyze OI and flow
3. Generate trading signals
4. Send alerts for important events

### Run Single Analysis Cycle

For testing or manual analysis:

```bash
python main.py --mode once
```

### Check System Status

```bash
python main.py --mode status
```

### Generate Report

```bash
python main.py --mode report
```

## Understanding the Signals

### Signal Output

```
SIGNAL: LONG
CONFIDENCE: 75%
ENTRY PRICE: $43,250.00
TARGET: $44,380.00
STOP LOSS: $42,385.00
POSITION SIZE: 4.5% of capital
RISK/REWARD: 1:2.5

REASON:
[OK] oi_flow: Aligned long flow across 1h and 4h
[OK] oi_magnitude: Call OI spike at $44,000 (+35% in 1h)
[OK] pc_ratio: P/C ratio 0.85 indicates bullish bias
[OK] gamma_walls: Strong call wall at $44,000 acting as magnet
```

### Confidence Levels

- **80-100%**: High confidence - Strong alignment across multiple factors
- **60-79%**: Medium confidence - Moderate signal strength
- **<60%**: Low confidence or NEUTRAL - No clear setup

### Alert Types

1. **OI Spike**: Unusual increase in OI at a strike (>20%)
2. **Flow Reversal**: OI flow changed direction significantly
3. **Trading Signal**: New LONG/SHORT signal generated
4. **Max Pain Proximity**: Price near max pain level (<2%)
5. **Gamma Squeeze Setup**: Heavy call accumulation near price
6. **Divergence**: Price and OI flow moving in opposite directions

## How It Works

### 1. Data Collection

- Fetches options OI from Deribit for next expiry
- Stores time-series data in SQLite database
- Tracks OI at each strike for calls and puts

### 2. OI Analysis

**Absolute Metrics:**
- Total Call OI vs Total Put OI
- Put/Call Ratio (bearish >1.2, bullish <0.9)
- Max Pain calculation
- Gamma walls (strikes with high OI)

**Delta OI (Flow):**
- OI changes over 15min, 1h, 4h, 24h
- Net flow direction (call - put)
- Spike detection (>20% change)
- Flow reversal detection

### 3. Signal Generation

Combines all factors using weighted scoring:

```
Final Score = Σ (Component Score × Weight)

If Long Score > Short Score and > 60%:
    Signal = LONG
Elif Short Score > Long Score and > 60%:
    Signal = SHORT
Else:
    Signal = NEUTRAL
```

### 4. Risk Management

- Position size scales with confidence (3-10% of capital)
- 2% stop loss by default
- Multiple take-profit levels
- Trailing stop after 3% profit

## Example Workflow

```
CYCLE #1 - 2026-01-30 14:00:00
======================================================================

STEP 1: Fetching OI Data...
[OK] Fetched OI for 45 strikes. BTC Price: $43,250.00
[OK] Stored 45 OI snapshots
  Total Call OI: 180,000
  Total Put OI: 150,000
  P/C Ratio: 0.83

STEP 2: Analyzing Open Interest...
  P/C Ratio: 0.83 (bullish)
  Max Pain: $42,500 (-1.7%)
  Gamma Walls: 3 detected

STEP 3: Analyzing OI Flow...
  1h Flow: bullish (strong) - Net: +12,500
  4h Flow: bullish (moderate) - Net: +8,200
  🔥 2 call spikes detected

STEP 4: Generating Trading Signal...
SIGNAL: LONG
CONFIDENCE: 78%
ENTRY: $43,250
TARGET: $44,550
STOP: $42,385

CYCLE COMPLETED
======================================================================
```

## Visualization

ASCII visualizations available:

```bash
# In Python
from utils.visualizer import OIVisualizer
viz = OIVisualizer()

# OI Heatmap
viz.print_oi_heatmap()

# Flow Chart
viz.print_flow_chart('1h')

# Key Levels
viz.print_key_levels()
```

## Database

SQLite database (`data/oi_database.db`) stores:

- **oi_snapshots**: Time-series OI data per strike
- **oi_metrics**: Aggregated metrics per timestamp
- **oi_changes**: Delta OI for each timeframe
- **signals**: Generated trading signals
- **alerts**: System alerts

Query examples:

```python
from data.database import OIDatabase
db = OIDatabase()

# Get latest OI snapshot
snapshot = db.get_latest_oi_snapshot()

# Get OI changes for 1h
changes = db.get_oi_changes('1h', limit=100)

# Get recent signals
signals = db.get_recent_signals(10)
```

## Viewing and Managing Signals

### View Stored Signals

All signals are automatically saved to the database. Use the signal viewer:

```bash
# Quick table view (last 20 signals)
python view_signals.py

# View more signals
python view_signals.py --limit 50

# Detailed view with full reason and metrics
python view_signals.py --action details --limit 5

# View statistics
python view_signals.py --action stats
```

**Example output:**
```
====================================================================================================================
TRADING SIGNALS HISTORY
====================================================================================================================
Time                 Signal   Conf   Entry        Target       Stop         R/R
--------------------------------------------------------------------------------------------------------------------
2026-01-30 22:26:21  LONG     78%    $82,450.00   $84,899.00   $80,761.00   1.45
2026-01-30 21:45:12  SHORT    72%    $82,100.00   $80,458.00   $83,742.00   1.00
====================================================================================================================
```

### Export Signals

Export for trading journal or analysis:

```bash
# Export to CSV (open in Excel/Google Sheets)
python view_signals.py --action csv

# Export last 30 days
python view_signals.py --action csv --days 30

# Custom filename
python view_signals.py --action csv --output my_signals.csv

# Export to JSON (for backtesting/analysis)
python view_signals.py --action json --days 7
```

### Track Performance

Mark signal outcomes and track performance:

```bash
# Mark a signal as win/loss/breakeven
python track_performance.py --mark 1 --outcome win --exit 84500 --notes "Hit target"
python track_performance.py --mark 2 --outcome loss --exit 82100 --notes "Stopped out"

# View performance report
python track_performance.py --report
```

**Performance report output:**
```
================================================================================
SIGNAL PERFORMANCE REPORT
================================================================================
Total Tracked Trades: 25
Wins: 18
Losses: 5
Breakeven: 2
Win Rate: 72.0%

Performance by Confidence Level:
  80-100%: 8/10 (80.0% WR)
  70-79%: 7/10 (70.0% WR)
  60-69%: 3/5 (60.0% WR)
================================================================================
```

## API Data Sources

- **Options OI**: Deribit (via ccxt)
- **Futures Price**: Binance (via ccxt)

API keys not required for public data, but rate-limited.

## Important Notes

### Testnet Mode

By default, the system runs in testnet mode (`USE_TESTNET = True`). Set to `False` for live data.

### Auto-Trading Disabled

`AUTO_TRADE = False` by default - system only generates signals. Set to `True` and implement execution logic for automated trading.

### Data Requirements

- Requires at least 2-3 data points for Delta OI analysis
- First run will only show absolute OI metrics
- Flow analysis available after 15+ minutes

### Performance

- OI fetching takes 30-60 seconds (rate limits)
- Analysis cycle: ~5 seconds
- Recommended interval: 15-30 minutes

### Signal Storage

- All signals are **automatically saved** to SQLite database
- Access via `python view_signals.py` or `python main.py --mode status`
- Export to CSV/JSON for trading journal
- Track performance with `track_performance.py`

## Quick Command Reference

```bash
# Running
python main.py --mode run          # Start continuous monitoring
python main.py --mode once         # Run single cycle
python main.py --mode status       # Check system status
python main.py --mode report       # Generate summary report

# Viewing Signals
python view_signals.py             # View recent signals
python view_signals.py --action details --limit 5
python view_signals.py --action stats

# Exporting
python view_signals.py --action csv --days 30
python view_signals.py --action json

# Performance Tracking
python track_performance.py --mark 1 --outcome win --exit 84500
python track_performance.py --report
```

## Troubleshooting

### No OI data fetched

- Check internet connection
- Verify Deribit API is accessible
- Check if expiry date is valid

### No flow analysis

- Need historical data (run for 15+ min)
- Check database has multiple timestamps

### Signal always NEUTRAL

- Adjust `MIN_SIGNAL_CONFIDENCE` in settings
- Check strategy weights in config
- Review component scores in output

## Advanced Usage

### Custom Strategy

Edit `config/strategy_config.py` to customize:

- Signal weights
- Entry/exit rules
- Position sizing
- Confidence thresholds

### Backtesting

```python
# Set in settings.py
BACKTEST_MODE = True
BACKTEST_START_DATE = "2024-01-01"
BACKTEST_END_DATE = "2024-12-31"
```

### Notifications

Configure in `config/settings.py`:

```python
NOTIFICATION_METHODS = ["console", "telegram", "file"]
TELEGRAM_BOT_TOKEN = "your_token"
TELEGRAM_CHAT_ID = "your_chat_id"
```

## Disclaimer

This software is for educational purposes. Trading cryptocurrencies involves substantial risk. Use at your own risk. Past performance does not guarantee future results.

## License

MIT License

## Support

For issues or questions, please check the code comments or review the configuration files.

---

Built with Claude Code
