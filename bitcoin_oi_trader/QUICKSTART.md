# Quick Start Guide

Get the Bitcoin OI Trader running in 5 minutes!

## Installation

```bash
cd bitcoin_oi_trader
pip install -r requirements.txt
```

## First Run

```bash
# Run a single analysis cycle (test mode)
python main.py --mode once
```

This will:
1. Connect to Deribit and Binance
2. Fetch current options OI data
3. Analyze OI metrics
4. Generate a trading signal (if conditions met)

## Expected Output

```
======================================================================
BITCOIN OI TRADER - INITIALIZATION
======================================================================

[OK] All components initialized successfully

######################################################################
ANALYSIS CYCLE #1 - 2026-01-30 14:00:00
######################################################################

STEP 1: Fetching OI Data...
============================================================
Fetching OI Data - 2026-01-30 14:00:00
Target Expiry: 2026-01-31
============================================================
[OK] Fetched OI for 45 strikes. BTC Price: $43,250.00
[OK] Stored 45 OI snapshots
  Total Call OI: 180,000
  Total Put OI: 150,000
  P/C Ratio: 0.83
  Max Pain: $42,500

STEP 2: Analyzing Open Interest...
  Current Price: $43,250.00
  Total Call OI: 180,000
  Total Put OI: 150,000
  P/C Ratio: 0.83 (bullish)
  Max Pain: $42,500 (-1.7%)
  Gamma Walls: 3 detected

STEP 3: Analyzing OI Flow...
  Warning: Could not calculate OI changes (need historical data)

STEP 4: Generating Trading Signal...
======================================================================
GENERATING TRADING SIGNAL
======================================================================
Current BTC Price: $43,250.00

SIGNAL: NEUTRAL
(First run - need more data for flow analysis)

######################################################################
CYCLE #1 COMPLETED
######################################################################
```

## Continuous Mode

After the first successful run, start continuous monitoring:

```bash
python main.py --mode run
```

The system will:
- Fetch OI data every 15 minutes (configurable)
- Track OI changes over time
- Generate trading signals
- Send alerts for important events

Press `Ctrl+C` to stop.

## Understanding First Run

**Why NEUTRAL signal on first run?**
- Delta OI analysis requires historical data
- Need at least 2-3 data points (15-30 min)
- After 1 hour, full analysis will be available

**What data is being collected?**
- Open Interest at each strike price
- Call vs Put OI distribution
- Current BTC price
- Volume data

## After 1 Hour

Once you have enough data, you'll see:

```
STEP 3: Analyzing OI Flow...
  1h Flow: bullish (strong) - Net: +12,500
  4h Flow: bullish (moderate) - Net: +8,200
  🔥 2 call spikes detected

STEP 4: Generating Trading Signal...
======================================================================
SIGNAL: LONG
CONFIDENCE: 78%
ENTRY PRICE: $43,250.00
TARGET: $44,550.00
STOP LOSS: $42,385.00
POSITION SIZE: 4.5% of capital
RISK/REWARD: 1:2.5

REASON:
[OK] oi_flow: Aligned long flow across 1h and 4h
[OK] oi_magnitude: Call OI spike at $44,000 (+35% in 1h)
[OK] pc_ratio: P/C ratio 0.85 indicates bullish bias
```

## Configuration

### Change Update Frequency

Edit `config/settings.py`:

```python
OI_FETCH_INTERVAL = 15  # Change to 30, 60, etc.
```

### Adjust Alert Sensitivity

Edit `config/settings.py`:

```python
OI_SPIKE_THRESHOLD = 20  # Lower = more alerts (e.g., 15)
MIN_SIGNAL_CONFIDENCE = 60  # Lower = more signals (e.g., 50)
```

### Modify Signal Weights

Edit `config/strategy_config.py`:

```python
SIGNAL_WEIGHTS = {
    "oi_flow": 40,        # Increase if you trust flow more
    "oi_magnitude": 20,
    "pc_ratio": 10,
    "max_pain": 10,
    "gamma_walls": 15,
    "price_action": 5
}
```

## Useful Commands

```bash
# Run once (test)
python main.py --mode once

# Run continuously
python main.py --mode run

# Check status
python main.py --mode status

# Generate report
python main.py --mode report
```

## Viewing & Managing Signals

### All signals are automatically saved!

View stored signals:

```bash
# Quick table view
python view_signals.py

# Detailed view with reasons
python view_signals.py --action details --limit 5

# Statistics
python view_signals.py --action stats
```

### Export Signals

For your trading journal:

```bash
# Export to CSV (Excel/Google Sheets)
python view_signals.py --action csv

# Export to JSON
python view_signals.py --action json --days 30
```

### Track Performance

Mark outcomes and track win rate:

```bash
# Mark signal result
python track_performance.py --mark 1 --outcome win --exit 84500 --notes "Hit TP1"

# View performance report
python track_performance.py --report
```

**Example performance report:**
```
Total Tracked Trades: 25
Wins: 18 | Losses: 5 | Breakeven: 2
Win Rate: 72.0%

Performance by Confidence:
  80-100%: 8/10 (80.0% WR)
  70-79%: 7/10 (70.0% WR)
```

## Visualizations

```python
# In Python console
from utils.visualizer import OIVisualizer

viz = OIVisualizer()
viz.print_oi_heatmap()      # ASCII OI distribution
viz.print_flow_chart('1h')   # Flow changes
viz.print_key_levels()       # Support/resistance
```

## Common Issues

### "No OI data received"
- Check internet connection
- Deribit might be rate-limiting
- Wait 10-20 seconds and try again

### "Could not fetch current price"
- Binance connection issue
- Check if symbol is correct in settings
- System will use Deribit price as fallback

### "Warning: Could not calculate OI changes"
- Normal on first run
- Need historical data
- Run for 15+ minutes

## Complete Command Reference

### Running the System
```bash
python main.py --mode run          # Continuous monitoring (recommended)
python main.py --mode once         # Single cycle test
python main.py --mode status       # Check system status
python main.py --mode report       # Generate summary report
```

### Viewing Signals
```bash
python view_signals.py                              # Table view (last 20)
python view_signals.py --limit 50                   # View more signals
python view_signals.py --action details --limit 5   # Detailed with reasons
python view_signals.py --action stats               # Statistics
```

### Exporting Data
```bash
python view_signals.py --action csv                 # Export to CSV
python view_signals.py --action csv --days 30       # Last 30 days
python view_signals.py --action csv --output my.csv # Custom filename
python view_signals.py --action json                # Export to JSON
```

### Tracking Performance
```bash
# Mark signal outcomes
python track_performance.py --mark 1 --outcome win --exit 84500
python track_performance.py --mark 2 --outcome loss --exit 82100

# View performance report
python track_performance.py --report
```

### Direct Database Access
```bash
sqlite3 data/oi_database.db

# View recent signals
SELECT * FROM signals ORDER BY timestamp DESC LIMIT 10;

# View all alerts
SELECT * FROM alerts WHERE notified = 0;

# Exit
.quit
```

## Next Steps

1. **Let it run for 1 hour** to collect enough data
2. **Review generated signals** with `python view_signals.py`
3. **Export signals** to CSV for your trading journal
4. **Adjust configuration** based on your preferences
5. **Track performance** as you take trades
6. **Enable notifications** (Telegram, etc.) if desired

## Trading with Signals

**IMPORTANT**: System generates signals but does NOT execute trades automatically (by default).

To use signals:
1. Review the signal output
2. Check your own price action analysis
3. Manually enter trades on your exchange
4. Use the suggested stop loss and targets

For auto-trading (advanced):
- Set `AUTO_TRADE = True` in settings
- Implement execution logic in `execution/` folder
- Test thoroughly with small positions

## Support

Review:
- [README.md](README.md) - Full documentation
- `config/settings.py` - All settings explained
- `config/strategy_config.py` - Strategy rules

## Disclaimer

This is for educational purposes. Always do your own research and risk management. Past performance doesn't guarantee future results.

---

Happy Trading! 📊🚀
