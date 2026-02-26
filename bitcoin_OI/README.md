# OI Gravity - Bitcoin OI-Driven Futures Trading Strategy

A systematic Bitcoin futures trading strategy that uses options Open Interest data to identify high-probability trade setups based on delta-hedging mechanics and market maker positioning.

## Core Thesis

Bitcoin options Open Interest creates observable gravitational fields around key strike prices. Market makers who sell options must delta-hedge, creating predictable buying pressure near high-put-OI strikes (support) and selling pressure near high-call-OI strikes (resistance). This strategy systematically trades these dynamics through three setups.

## Three Trade Setups

| Setup | Name | Description | Frequency | R:R |
|-------|------|-------------|-----------|-----|
| A | OI Magnet Pull | Price drifts toward highest-OI concentration | Highest | 1.5-2.5:1 |
| B | OI Breakout Cascade | Price breaks through OI level triggering liquidation cascades | Lowest | 2-4:1 |
| C | OI Divergence Fade | Fade weak moves into low-OI territory | Selective | 1.5-3:1 |

## Features

- **OI-Driven Signals**: Primary signal engine based on options OI map analysis
- **Multi-Source OI Data**: Deribit (70% weight) + Delta Exchange (30% weight)
- **Max Pain Calculation**: Gravitational center for price pinning near expiry
- **Put-Call Ratio Analysis**: Market sentiment and directional bias
- **Liquidation Cluster Integration**: Fuel detection for cascade moves
- **Multi-Timeframe Analysis**: 15m (entry), 1H (trend), 4H (strategic bias)
- **Technical Filters**: EMA, Bollinger Bands, RSI, ATR, Volume
- **Confidence Scoring**: 0-7 point system for position sizing
- **Volatility Regime Adaptation**: DEAD/LOW/NORMAL/HIGH/EXTREME
- **Risk Management**: Drawdown tiers, consecutive loss protocol, daily/weekly limits
- **Realistic Backtesting**: Fees (0.04%/0.06%), slippage, execution delay
- **Interactive Dashboard**: Dash web app at localhost:8050
- **Comprehensive Reporting**: Charts, CSV exports, HTML reports

## Installation

### 1. Clone/Download

```bash
cd bitcoin_OI
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configuration

Edit `config.yaml` to adjust:
- Risk parameters (risk per trade, max leverage, loss limits)
- OI data source weights
- Technical indicator periods
- Volatility regime thresholds
- Session time preferences
- Backtesting date range and capital

### 4. API Keys (Optional)

For live OI data, set environment variables:
```bash
export COINGLASS_API_KEY=your_key_here
```

Without API keys, the strategy uses realistic mock data for backtesting.

## Usage

### Run Full Backtest

```bash
python main.py
```

This will:
1. Load multi-timeframe BTC price data
2. Build OI maps and calculate indicators
3. Generate signals from all 3 setups
4. Run backtest with realistic execution
5. Display performance report
6. Save charts and results to `results/`
7. Launch interactive dashboard

### Output Files

After running, the `results/` directory contains:
- `equity_curve.png` - Equity curve visualization
- `drawdown.png` - Drawdown chart
- `trades_chart.png` - Price chart with trade markers
- `returns_dist.png` - Returns distribution histogram
- `heatmap.png` - P&L by hour and day of week
- `dashboard.png` - Comprehensive dashboard image
- `report.html` - Interactive Plotly report
- `trades.csv` - Complete trade log
- `equity_curve.csv` - Equity time series
- `metrics.json` - All performance metrics
- `config_used.yaml` - Configuration snapshot

## Architecture

```
bitcoin_OI/
├── config.yaml          # All strategy parameters
├── data_fetcher.py      # OHLCV + OI data acquisition (Deribit, Delta, CoinGlass)
├── indicators.py        # Technical indicators + OI map analysis
├── signals.py           # Signal generation (3 setups with full conditions)
├── risk_manager.py      # Position sizing, drawdown tiers, loss limits
├── backtest.py          # Event-driven backtesting engine
├── strategy.py          # Main orchestration class
├── visualizations.py    # Static charts (matplotlib)
├── dashboard.py         # Interactive web dashboard (Dash)
├── main.py              # Execution script
├── requirements.txt     # Dependencies
├── strategy.md          # Strategy design document
└── implementation.md    # Implementation specification
```

## Risk Management

- **Per-trade risk**: 0.75% of equity (adjustable 0.5-1.0%)
- **Max leverage**: 5x
- **Daily loss limit**: 3%
- **Weekly loss limit**: 6%
- **Drawdown tiers**: Normal (0-5%), Reduced (5-8%), Minimal (8-12%), Halt (>12%)
- **Consecutive losses**: Size reduction after 3, halt after 5, full review after 7
- **Max concurrent positions**: 2

## Risk Warning

This software is for educational and research purposes only. Cryptocurrency trading carries substantial risk of loss. Past performance does not guarantee future results. Never trade with money you cannot afford to lose.

## License

MIT
