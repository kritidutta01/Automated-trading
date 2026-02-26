# Bitcoin OI Trader - Command Reference

Quick reference for all commands and features.

---

## 🚀 Running the System

```bash
# Start continuous monitoring (recommended after first test)
python main.py --mode run

# Run single analysis cycle (for testing)
python main.py --mode once

# Check system status
python main.py --mode status

# Generate summary report
python main.py --mode report
```

**Stopping:** Press `Ctrl+C` to stop gracefully

---

## 📊 Viewing Signals

All signals are automatically saved to `data/oi_database.db`

### Quick Table View
```bash
# View last 20 signals
python view_signals.py

# View last 50 signals
python view_signals.py --limit 50
```

**Output:**
```
Time                 Signal   Conf   Entry        Target       Stop         R/R
--------------------------------------------------------------------------------------------------------------------
2026-01-30 22:26:21  LONG     78%    $82,450.00   $84,899.00   $80,761.00   1.45
```

### Detailed View
```bash
# View with full reasons and metrics
python view_signals.py --action details --limit 5
```

**Output:**
```
SIGNAL #1
Time:       2026-01-30 21:45:12
Signal:     LONG
Confidence: 78%
Entry:      $82,450.00

Reason:
[OK] oi_flow: Strong bullish flow +12,500 contracts
[OK] pc_ratio: P/C 0.82 indicates bullish bias
```

### Statistics
```bash
python view_signals.py --action stats
```

**Output:**
```
Total Signals: 47
By Type: LONG: 18 | SHORT: 12 | NEUTRAL: 17
Average Confidence: 64.3%
High Confidence (>=75%): 8
```

---

## 💾 Exporting Signals

### Export to CSV (Excel/Google Sheets)
```bash
# Export last 7 days
python view_signals.py --action csv

# Export last 30 days
python view_signals.py --action csv --days 30

# Custom filename
python view_signals.py --action csv --output my_signals_jan2026.csv
```

### Export to JSON (Analysis/Backtesting)
```bash
# Export with all details
python view_signals.py --action json --days 30
```

---

## 📈 Performance Tracking

### Mark Signal Outcomes
```bash
# Mark as win
python track_performance.py --mark 1 --outcome win --exit 84500 --notes "Hit target 1"

# Mark as loss
python track_performance.py --mark 2 --outcome loss --exit 82100 --notes "Stopped out"

# Mark as breakeven
python track_performance.py --mark 3 --outcome breakeven --exit 83000

# Mark as skipped
python track_performance.py --mark 4 --outcome skipped --notes "Against trend"
```

### View Performance Report
```bash
python track_performance.py --report
```

**Output:**
```
Total Tracked Trades: 25
Wins: 18 | Losses: 5 | Breakeven: 2
Win Rate: 72.0%

Performance by Confidence:
  80-100%: 8/10 (80.0% WR)
  70-79%: 7/10 (70.0% WR)
  60-69%: 3/5 (60.0% WR)
```

---

## 🗄️ Database Access

### Using SQLite CLI
```bash
# Open database
sqlite3 data/oi_database.db

# View recent signals
SELECT timestamp, signal_type, confidence, entry_price, target_price
FROM signals
ORDER BY timestamp DESC
LIMIT 10;

# View all unnotified alerts
SELECT * FROM alerts WHERE notified = 0;

# Count signals by type
SELECT signal_type, COUNT(*) FROM signals GROUP BY signal_type;

# Exit
.quit
```

### Using Python
```python
from data.database import OIDatabase

db = OIDatabase()

# Get recent signals
signals = db.get_recent_signals(10)

# Get latest OI metrics
metrics = db.get_latest_metrics()

# Get OI changes for 1h
changes = db.get_oi_changes('1h', limit=100)
```

---

## 📉 Visualizations

### ASCII Visualizations
```python
from utils.visualizer import OIVisualizer

viz = OIVisualizer()

# OI distribution heatmap
viz.print_oi_heatmap()

# OI flow chart (1h changes)
viz.print_flow_chart('1h')

# Key support/resistance levels
viz.print_key_levels()
```

---

## ⚙️ Configuration

### Main Settings
Edit `config/settings.py`:

```python
# Update frequency
OI_FETCH_INTERVAL = 15  # Minutes (5, 15, 30, 60)

# Alert sensitivity
OI_SPIKE_THRESHOLD = 20  # Lower = more alerts (15-30)
MIN_SIGNAL_CONFIDENCE = 60  # Lower = more signals (50-70)

# Position sizing
DEFAULT_POSITION_SIZE_PERCENT = 5  # % of capital
DEFAULT_STOP_LOSS_PERCENT = 2  # % stop loss
```

### Strategy Weights
Edit `config/strategy_config.py`:

```python
SIGNAL_WEIGHTS = {
    "oi_flow": 30,          # OI change direction
    "oi_magnitude": 20,     # Size of OI change
    "pc_ratio": 15,         # Put/Call ratio
    "max_pain": 10,         # Max pain proximity
    "gamma_walls": 15,      # Gamma wall proximity
    "price_action": 10      # Price confirmation
}
```

---

## 🔔 Notifications

### Console (Default)
Enabled by default, prints to terminal

### Telegram
```bash
# 1. Create bot with @BotFather on Telegram
# 2. Get bot token and chat ID
# 3. Create .env file:
TELEGRAM_BOT_TOKEN=your_token_here
TELEGRAM_CHAT_ID=your_chat_id_here

# 4. Edit config/settings.py:
NOTIFICATION_METHODS = ["console", "telegram"]
```

### File
```bash
# Edit config/settings.py:
NOTIFICATION_METHODS = ["console", "file"]

# Alerts saved to: logs/alerts.txt
```

---

## 🧪 Testing & Debugging

### Run Single Cycle
```bash
python main.py --mode once
```

### Check Database Stats
```bash
python main.py --mode status
```

### View Logs
```bash
# If logging enabled
cat logs/oi_trader.log

# View alerts
cat logs/alerts.txt
```

### Clear Old Data
```python
from data.database import OIDatabase

db = OIDatabase()
db.cleanup_old_data(days_to_keep=7)  # Keep only last 7 days
```

---

## 🚨 Troubleshooting

### Connection Issues
```bash
# Test API connections
cd data
python api_client.py
```

### No Signals Generated
```bash
# Lower confidence threshold in config/settings.py:
MIN_SIGNAL_CONFIDENCE = 50  # Default: 60

# Check if data is being collected:
python main.py --mode status
```

### Rate Limit Errors
```bash
# Increase interval in config/settings.py:
OI_FETCH_INTERVAL = 30  # Default: 15
```

---

## 📁 File Locations

```
bitcoin_oi_trader/
├── data/oi_database.db          # SQLite database (all signals/OI data)
├── logs/oi_trader.log           # System logs (if enabled)
├── logs/alerts.txt              # Alert history (if file output enabled)
├── config/settings.py           # Main configuration
├── config/strategy_config.py    # Trading strategy rules
└── .env                         # API keys (create from .env.example)
```

---

## 🎯 Typical Workflow

### Day 1: Setup & Data Collection
```bash
# 1. Install
pip install -r requirements.txt

# 2. Test single run
python main.py --mode once

# 3. Start continuous collection
python main.py --mode run

# Let run for 1-2 hours to build historical data
```

### Daily: Monitor & Trade
```bash
# 1. View recent signals
python view_signals.py

# 2. Check for high-confidence signals
python view_signals.py --action details --limit 5

# 3. Export for trading journal
python view_signals.py --action csv

# 4. Mark outcomes after trading
python track_performance.py --mark 1 --outcome win --exit 84500
```

### Weekly: Review Performance
```bash
# 1. View performance report
python track_performance.py --report

# 2. Export all signals for analysis
python view_signals.py --action csv --days 7

# 3. Check system status
python main.py --mode status

# 4. Generate summary report
python main.py --mode report
```

---

## 💡 Pro Tips

1. **First hour**: Signals will be NEUTRAL (need historical data)
2. **High confidence**: Only trade signals with 75%+ confidence
3. **Combine with TA**: Use OI signals + your own price action analysis
4. **Track everything**: Export signals daily to build performance data
5. **Max pain magnet**: Price tends toward max pain near expiry
6. **Flow reversals**: High probability setups when detected
7. **Gamma squeezes**: Can lead to explosive moves

---

## 📞 Quick Help

- **Full docs**: [README.md](README.md)
- **Getting started**: [QUICKSTART.md](QUICKSTART.md)
- **Settings**: `config/settings.py` (commented)
- **Strategy**: `config/strategy_config.py` (commented)

---

**Save this file for quick reference!** 📋
