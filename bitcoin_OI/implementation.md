# Bitcoin Scalping Strategy - Python Implementation Requirements

## Overview
Implement the Bitcoin scalping strategy defined in strategy_design.md as production-ready Python code with comprehensive backtesting capabilities.

## Architecture Requirements

### File Structure
Create the following modular architecture:

```
/bitcoin_scalping_strategy/
├── config.yaml                 # All parameters and settings
├── data_fetcher.py            # OHLCV and on-chain data acquisition
├── indicators.py              # Technical indicator calculations
├── signals.py                 # Entry/exit signal generation
├── risk_manager.py            # Position sizing, stops, limits
├── backtest.py                # Backtesting engine
├── strategy.py                # Main strategy orchestration
├── visualizations.py          # Chart and performance plotting
├── main.py                    # Execution script
├── requirements.txt           # Python dependencies
└── README.md                  # Documentation
```

---

## Module Specifications

### 1. config.yaml
Configuration file containing all adjustable parameters:

**Required Sections**:
```yaml
strategy:
  name: "BTC Scalping Multi-Factor"
  symbol: "BTC/USDT"
  exchange: "binance"
  base_timeframe: "5m"
  
indicators:
  # All technical indicator parameters from strategy_design.md
  rsi:
    period: 14
    oversold: 30
    overbought: 70
  ema:
    fast: 9
    slow: 21
    trend: 50
    context: 200
  macd:
    fast: 12
    slow: 26
    signal: 9
  atr:
    period: 14
    multiplier: 1.5
  volume:
    period: 20
    surge_threshold: 1.5
  adx:
    period: 14
    trend_threshold: 25
    range_threshold: 20

timeframes:
  execution: "5m"      # Primary trading timeframe
  confirmation: "15m"   # Signal confirmation
  trend: "1h"          # Trend direction
  context: "4h"        # Market context

onchain:
  enabled: true
  update_frequency: 300  # seconds
  weight: 0.25          # Influence weight (0-1)
  whale_threshold: 100  # BTC for whale detection
  api_provider: "glassnode"  # or "cryptoquant"
  
entry:
  # Entry filter parameters from strategy design
  min_volume_ratio: 1.5
  require_trend_alignment: true
  max_distance_from_support: 0.002  # 0.2%
  min_confidence_score: 0.6
  
exit:
  # Exit parameters from strategy design
  take_profit_ratio: 1.5
  stop_loss_atr_multiplier: 1.5
  trailing_stop_activation: 0.006  # 0.6%
  trailing_stop_distance: 0.4  # 40% of ATR
  max_hold_time_minutes: 120
  partial_profit_enabled: true
  partial_profit_percent: 50
  partial_profit_ratio: 1.2
  break_even_trigger: 0.004  # 0.4%

risk:
  risk_per_trade_percent: 1.0
  max_daily_loss_percent: 3.0
  max_weekly_loss_percent: 7.0
  max_drawdown_percent: 15.0
  max_concurrent_positions: 3
  reduce_size_after_losses: 3
  size_reduction_percent: 50

filters:
  volatility:
    low_percentile: 25
    high_percentile: 75
    high_vol_size_reduction: 30
  time:
    avoid_hours: [0, 1, 2, 3, 4, 5]  # UTC hours to avoid
    prefer_hours: [12, 13, 14, 15, 16, 17, 18, 19]
  market_regime:
    classify_enabled: true
    use_adx: true
    adapt_strategy: true

backtesting:
  start_date: "2024-01-01"
  end_date: "2024-06-30"
  initial_capital: 10000
  fees:
    maker: 0.0004  # 0.04%
    taker: 0.0006  # 0.06%
  slippage:
    normal: 0.0002  # 0.02%
    low_liquidity: 0.0005  # 0.05%
  execution_delay_ms: 200
```

---

### 2. data_fetcher.py

**Purpose**: Fetch and manage OHLCV data and on-chain metrics

**Required Classes/Functions**:

```python
class DataFetcher:
    """Handles all data acquisition for the strategy"""
    
    def __init__(self, config: dict):
        """Initialize with config parameters"""
        
    def fetch_ohlcv(self, symbol: str, timeframe: str, 
                    start: str, end: str) -> pd.DataFrame:
        """
        Fetch OHLCV data from exchange
        
        Args:
            symbol: Trading pair (e.g., 'BTC/USDT')
            timeframe: Candle timeframe (e.g., '5m', '1h')
            start: Start date (ISO format)
            end: End date (ISO format)
            
        Returns:
            DataFrame with columns: timestamp, open, high, low, close, volume
        """
        
    def fetch_multiple_timeframes(self, symbol: str, 
                                  timeframes: list, 
                                  start: str, end: str) -> dict:
        """Fetch data for multiple timeframes simultaneously"""
        
    def fetch_onchain_metrics(self, metrics: list, 
                             start: str, end: str) -> pd.DataFrame:
        """
        Fetch on-chain metrics (exchange flows, whale movements, etc.)
        
        Args:
            metrics: List of metric names
            start: Start date
            end: End date
            
        Returns:
            DataFrame with on-chain metrics
        """
        
    def resample_timeframe(self, df: pd.DataFrame, 
                          from_tf: str, to_tf: str) -> pd.DataFrame:
        """Resample data to different timeframe"""
        
    def cache_data(self, data: pd.DataFrame, filename: str):
        """Cache data to avoid redundant API calls"""
        
    def load_cached_data(self, filename: str) -> pd.DataFrame:
        """Load previously cached data"""
```

**Implementation Notes**:
- Use `ccxt` library for exchange data
- Implement rate limiting and retry logic
- Handle API errors gracefully
- Cache data locally to reduce API calls
- Support multiple exchanges (Binance primary)
- Validate data integrity (no gaps, correct timestamps)

---

### 3. indicators.py

**Purpose**: Calculate all technical indicators

**Required Functions**:

```python
def calculate_ema(df: pd.DataFrame, period: int, 
                 column: str = 'close') -> pd.Series:
    """Calculate Exponential Moving Average"""
    
def calculate_rsi(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Relative Strength Index"""
    
def calculate_macd(df: pd.DataFrame, fast: int = 12, 
                  slow: int = 26, signal: int = 9) -> dict:
    """
    Calculate MACD indicator
    
    Returns:
        dict with 'macd', 'signal', 'histogram'
    """
    
def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Average True Range"""
    
def calculate_adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Average Directional Index"""
    
def calculate_volume_surge(df: pd.DataFrame, period: int = 20) -> pd.Series:
    """Detect volume surges above average"""
    
def calculate_vwap(df: pd.DataFrame) -> pd.Series:
    """Calculate Volume Weighted Average Price"""
    
def identify_support_resistance(df: pd.DataFrame, 
                               window: int = 20) -> dict:
    """
    Identify key support and resistance levels
    
    Returns:
        dict with 'support' and 'resistance' levels
    """
    
def calculate_volume_profile(df: pd.DataFrame, bins: int = 50) -> dict:
    """
    Calculate volume profile (HVN and LVN nodes)
    
    Returns:
        dict with 'prices', 'volumes', 'hvn', 'lvn'
    """
    
def calculate_pivot_points(df: pd.DataFrame) -> dict:
    """
    Calculate pivot points (PP, R1, R2, S1, S2)
    
    Returns:
        dict with pivot levels
    """
    
def add_all_indicators(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    """
    Add all indicators to dataframe based on config
    
    This is the main function that adds all technical indicators
    """
    
def classify_market_regime(df: pd.DataFrame, config: dict) -> pd.Series:
    """
    Classify market regime: trending, ranging, volatile
    
    Returns:
        Series with regime labels
    """
```

**Implementation Notes**:
- Use `pandas_ta` or `ta-lib` for standard indicators
- Implement custom indicators (volume profile, S/R) manually
- Ensure all indicators align with multi-timeframe requirements
- Handle edge cases (insufficient data, NaN values)
- Optimize for performance (vectorized operations)

---

### 4. signals.py

**Purpose**: Generate entry and exit signals based on strategy rules

**Required Classes/Functions**:

```python
class SignalGenerator:
    """Generates trading signals based on strategy rules"""
    
    def __init__(self, config: dict):
        """Initialize with strategy config"""
        
    def generate_entry_signals(self, data: dict, 
                              onchain_data: pd.DataFrame = None) -> pd.DataFrame:
        """
        Generate long/short entry signals
        
        Args:
            data: Dict of DataFrames for each timeframe
            onchain_data: On-chain metrics DataFrame
            
        Returns:
            DataFrame with 'long_signal', 'short_signal', 'confidence_score'
        """
        
    def check_technical_conditions(self, df: pd.DataFrame, 
                                   direction: str) -> pd.Series:
        """
        Check if technical conditions are met
        
        Implement ALL technical rules from strategy_design.md
        Example: RSI cross, EMA alignment, volume surge, etc.
        """
        
    def check_trend_alignment(self, data: dict) -> pd.Series:
        """Check multi-timeframe trend alignment"""
        
    def check_onchain_confirmation(self, onchain_data: pd.DataFrame, 
                                  direction: str) -> pd.Series:
        """Check if on-chain metrics support the trade direction"""
        
    def check_market_structure(self, df: pd.DataFrame, 
                              direction: str) -> pd.Series:
        """
        Check support/resistance, volume profile, VWAP
        
        Ensure price is near support for longs, resistance for shorts
        """
        
    def apply_filters(self, signals: pd.DataFrame, 
                     df: pd.DataFrame) -> pd.DataFrame:
        """
        Apply all filters: volatility, time-of-day, market regime
        
        Remove signals that don't pass filters
        """
        
    def calculate_confidence_score(self, df: pd.DataFrame, 
                                   direction: str) -> pd.Series:
        """
        Calculate 0-1 confidence score for each signal
        
        Based on: indicator alignment, volume, on-chain, structure
        """
        
    def generate_exit_signals(self, df: pd.DataFrame, 
                             entry_price: float, 
                             entry_time: pd.Timestamp,
                             position_type: str) -> dict:
        """
        Generate exit signals for open position
        
        Returns:
            dict with 'stop_loss', 'take_profit', 'trailing_stop', 
            'time_exit', 'break_even'
        """
```

**Implementation Notes**:
- Implement EXACT entry conditions from strategy_design.md
- Use boolean masks for signal generation
- Combine multiple conditions with AND/OR logic
- Calculate confidence scores (0-1) for trade quality
- Support both long and short signals
- Implement all filters (volatility, time, regime)

---

### 5. risk_manager.py

**Purpose**: Manage position sizing, stops, and risk limits

**Required Classes/Functions**:

```python
class RiskManager:
    """Handles all risk management calculations"""
    
    def __init__(self, config: dict, initial_capital: float):
        """Initialize with risk config and capital"""
        
    def calculate_position_size(self, capital: float, 
                               entry_price: float,
                               stop_loss: float, 
                               atr: float = None) -> float:
        """
        Calculate position size based on risk percentage
        
        Formula: (Capital * Risk%) / (Entry - Stop Loss)
        Consider ATR for volatility adjustment
        
        Returns:
            Position size in base currency
        """
        
    def calculate_stop_loss(self, entry_price: float, 
                           atr: float, 
                           direction: str) -> float:
        """
        Calculate stop loss price
        
        Use ATR multiplier from config
        """
        
    def calculate_take_profit(self, entry_price: float, 
                             stop_loss: float,
                             ratio: float) -> float:
        """Calculate take profit based on risk-reward ratio"""
        
    def update_trailing_stop(self, current_price: float, 
                            current_stop: float,
                            entry_price: float, 
                            atr: float,
                            direction: str) -> float:
        """Update trailing stop if profit threshold reached"""
        
    def check_daily_loss_limit(self, daily_pnl: float, 
                              capital: float) -> bool:
        """Check if daily loss limit exceeded"""
        
    def check_drawdown_limit(self, current_capital: float, 
                            peak_capital: float) -> bool:
        """Check if maximum drawdown exceeded"""
        
    def should_reduce_position_size(self, consecutive_losses: int) -> bool:
        """Determine if position size should be reduced"""
        
    def get_adjusted_position_size(self, base_size: float, 
                                   consecutive_losses: int,
                                   volatility_regime: str) -> float:
        """
        Adjust position size based on:
        - Consecutive losses
        - Volatility regime (reduce in high vol)
        - Current drawdown
        """
        
    def can_open_position(self, open_positions: int, 
                         daily_pnl: float,
                         current_drawdown: float) -> bool:
        """
        Check if new position can be opened
        
        Checks: max positions, daily loss limit, drawdown limit
        """
```

**Implementation Notes**:
- Always round position sizes to exchange precision
- Implement hard stops (daily loss, drawdown)
- Track consecutive wins/losses
- Adjust sizing based on market conditions
- Log all risk decisions for analysis

---

### 6. backtest.py

**Purpose**: Backtesting engine with realistic execution

**Required Classes/Functions**:

```python
class Backtester:
    """Event-driven backtesting engine"""
    
    def __init__(self, config: dict, initial_capital: float):
        """Initialize backtester with config"""
        
    def run(self, data: dict, signals: pd.DataFrame) -> dict:
        """
        Run complete backtest
        
        Args:
            data: Dict of DataFrames for each timeframe
            signals: Entry/exit signals
            
        Returns:
            dict with results, trades, equity_curve, metrics
        """
        
    def simulate_trade(self, signal: dict, current_data: pd.DataFrame) -> dict:
        """
        Simulate single trade execution
        
        Apply:
        - Entry slippage
        - Exit slippage
        - Transaction fees (maker/taker)
        - Execution delay
        - Partial fills (optional)
        
        Returns:
            dict with trade details
        """
        
    def calculate_fees(self, entry_value: float, exit_value: float) -> float:
        """Calculate total trading fees"""
        
    def apply_slippage(self, price: float, volume: float, 
                      direction: str) -> float:
        """
        Apply realistic slippage based on liquidity
        
        Higher slippage during low volume periods
        """
        
    def update_equity(self, timestamp: pd.Timestamp, value: float):
        """Update equity curve"""
        
    def calculate_metrics(self, trades: list, equity_curve: pd.Series) -> dict:
        """
        Calculate all performance metrics:
        
        - Total return (%)
        - Win rate (%)
        - Profit factor
        - Sharpe ratio
        - Maximum drawdown (%)
        - Average win vs. average loss
        - Total trades
        - Average holding time
        - Best/worst trade
        - Consecutive wins/losses
        - Recovery factor
        - Calmar ratio
        - Sortino ratio
        
        Returns:
            dict with all metrics
        """
        
    def export_trades(self, filename: str):
        """Export trade log to CSV"""
        
    def export_equity_curve(self, filename: str):
        """Export equity curve to CSV"""
```

**Critical Requirements**:
- Realistic transaction costs (0.04% maker / 0.06% taker)
- Slippage modeling (0.02% normal, 0.05% low liquidity)
- No look-ahead bias (use only past data)
- Execution delay simulation (~200ms)
- Track peak equity for drawdown calculation
- Log every trade with entry/exit details

---

### 7. strategy.py

**Purpose**: Main strategy class that orchestrates all components

**Required Class**:

```python
class BTCScalpingStrategy:
    """Main strategy class integrating all components"""
    
    def __init__(self, config_path: str):
        """
        Initialize strategy with config file
        
        Creates instances of:
        - DataFetcher
        - SignalGenerator
        - RiskManager
        - Backtester
        """
        
    def load_config(self, config_path: str) -> dict:
        """Load configuration from YAML file"""
        
    def prepare_data(self, symbol: str, start_date: str, end_date: str):
        """
        Fetch and prepare all required data:
        - Multi-timeframe OHLCV
        - On-chain metrics
        - Calculate indicators
        - Align timeframes
        """
        
    def generate_signals(self) -> pd.DataFrame:
        """Generate all entry/exit signals"""
        
    def backtest(self) -> dict:
        """
        Run complete backtest
        
        Returns:
            dict with full results
        """
        
    def print_performance_report(self):
        """Print formatted performance metrics"""
        
    def plot_equity_curve(self, save_path: str = None):
        """Plot and optionally save equity curve"""
        
    def plot_drawdown(self, save_path: str = None):
        """Plot drawdown chart"""
        
    def plot_trades_on_chart(self, num_trades: int = 20, 
                            save_path: str = None):
        """
        Plot price chart with entry/exit points
        
        Show first num_trades with annotations
        """
        
    def export_results(self, output_dir: str):
        """
        Export all results:
        - trades.csv
        - equity_curve.csv
        - metrics.json
        - config_used.yaml
        """
        
    def optimize_parameters(self, param_grid: dict) -> pd.DataFrame:
        """
        Optional: Parameter optimization
        
        Args:
            param_grid: Dict of parameters to test
            
        Returns:
            DataFrame with results for each combination
        """
```

---

### 8. visualizations.py

**Purpose**: Generate all charts and visualizations

**Required Functions**:

```python
def plot_equity_curve(equity_curve: pd.Series, 
                     trades: list = None,
                     title: str = "Equity Curve",
                     save_path: str = None):
    """
    Plot equity curve over time
    
    Optionally mark trade entry/exit points
    """
    
def plot_drawdown(equity_curve: pd.Series, 
                 title: str = "Drawdown",
                 save_path: str = None):
    """
    Plot underwater/drawdown chart
    
    Show percentage below peak equity
    """
    
def plot_returns_distribution(trades: list, 
                             save_path: str = None):
    """Plot histogram of trade returns"""
    
def plot_trades_on_chart(df: pd.DataFrame, 
                        trades: list,
                        indicators: list = None,
                        num_trades: int = 20,
                        save_path: str = None):
    """
    Plot candlestick chart with:
    - Entry points (green arrows)
    - Exit points (red arrows)
    - Stop loss levels (red lines)
    - Take profit levels (green lines)
    - Optional: EMAs, RSI, volume
    
    Show first num_trades for clarity
    """
    
def plot_monthly_returns(equity_curve: pd.Series, 
                        save_path: str = None):
    """Plot monthly returns as bar chart"""
    
def plot_performance_heatmap(trades: list, 
                            save_path: str = None):
    """
    Heatmap showing profitability by:
    - Hour of day (rows)
    - Day of week (columns)
    """
    
def plot_metrics_dashboard(metrics: dict, 
                          equity_curve: pd.Series,
                          trades: list,
                          save_path: str = None):
    """
    Create comprehensive dashboard with:
    - Equity curve
    - Drawdown
    - Returns distribution
    - Monthly returns
    - Key metrics table
    
    All in one figure (subplots)
    """
    
def create_performance_report_html(metrics: dict, 
                                   equity_curve: pd.Series,
                                   trades: list,
                                   output_path: str):
    """
    Generate interactive HTML report with all visualizations
    
    Using plotly for interactivity
    """
```

**Implementation Notes**:
- Use `matplotlib` for static charts
- Use `plotly` for interactive visualizations (optional)
- Include `mplfinance` for candlestick charts
- Add proper labels, titles, legends
- Use consistent color scheme
- Save figures in high resolution (300 DPI)

---

### 9. main.py

**Purpose**: Example usage script

**Required Content**:

```python
"""
Bitcoin Scalping Strategy - Main Execution Script

This script demonstrates how to:
1. Initialize the strategy
2. Load and prepare data
3. Run backtest
4. Display results
5. Export trades and visualizations
"""

import logging
from pathlib import Path
from strategy import BTCScalpingStrategy

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def main():
    """Main execution function"""
    
    # Configuration
    CONFIG_PATH = "config.yaml"
    SYMBOL = "BTC/USDT"
    START_DATE = "2024-01-01"
    END_DATE = "2024-06-30"
    OUTPUT_DIR = "results"
    
    # Create output directory
    Path(OUTPUT_DIR).mkdir(exist_ok=True)
    
    # Initialize strategy
    logger.info("Initializing strategy...")
    strategy = BTCScalpingStrategy(CONFIG_PATH)
    
    # Load data
    logger.info(f"Loading data for {SYMBOL} from {START_DATE} to {END_DATE}")
    strategy.prepare_data(SYMBOL, START_DATE, END_DATE)
    
    # Generate signals
    logger.info("Generating trading signals...")
    signals = strategy.generate_signals()
    logger.info(f"Generated {len(signals[signals['long_signal'] | signals['short_signal']])} signals")
    
    # Run backtest
    logger.info("Running backtest...")
    results = strategy.backtest()
    
    # Display results
    logger.info("\n" + "="*50)
    logger.info("BACKTEST RESULTS")
    logger.info("="*50)
    strategy.print_performance_report()
    
    # Generate visualizations
    logger.info("\nGenerating visualizations...")
    strategy.plot_equity_curve(save_path=f"{OUTPUT_DIR}/equity_curve.png")
    strategy.plot_drawdown(save_path=f"{OUTPUT_DIR}/drawdown.png")
    strategy.plot_trades_on_chart(num_trades=30, save_path=f"{OUTPUT_DIR}/trades_chart.png")
    
    # Export results
    logger.info(f"Exporting results to {OUTPUT_DIR}/")
    strategy.export_results(OUTPUT_DIR)
    
    logger.info("\n✓ Backtest complete! Results saved to results/ directory")
    logger.info(f"  - Equity curve: {OUTPUT_DIR}/equity_curve.png")
    logger.info(f"  - Drawdown chart: {OUTPUT_DIR}/drawdown.png")
    logger.info(f"  - Trade log: {OUTPUT_DIR}/trades.csv")
    logger.info(f"  - Performance metrics: {OUTPUT_DIR}/metrics.json")

if __name__ == "__main__":
    main()
```

---

### 10. requirements.txt

**Required Dependencies**:

```
# Core
python>=3.8
pandas>=1.5.0
numpy>=1.23.0

# Data acquisition
ccxt>=4.0.0
requests>=2.28.0
python-dotenv>=0.21.0

# Technical analysis
pandas-ta>=0.3.14
ta-lib>=0.4.24  # Optional, may require manual installation

# Backtesting
backtrader>=1.9.78  # Optional, if using backtrader
vectorbt>=0.25.0    # Optional, if using vectorbt

# Visualization
matplotlib>=3.6.0
mplfinance>=0.12.9
plotly>=5.11.0
seaborn>=0.12.0

# Configuration
PyYAML>=6.0

# Utilities
tqdm>=4.64.0
```

---

### 11. README.md

**Required Sections**:

```markdown
# Bitcoin Scalping Strategy

Multi-factor Bitcoin scalping strategy combining technical indicators, on-chain metrics, and market microstructure analysis.

## Features
- Multi-timeframe analysis (5m, 15m, 1h, 4h)
- Technical indicators: RSI, EMA, MACD, ATR, ADX, Volume
- On-chain integration: Exchange flows, whale tracking
- Market microstructure: S/R, volume profile, VWAP
- Adaptive risk management
- Comprehensive backtesting with realistic costs

## Installation

### 1. Clone Repository
[Installation steps]

### 2. Install Dependencies
[pip install commands]

### 3. Configuration
[How to configure config.yaml]

### 4. API Keys
[How to set up exchange and on-chain API keys]

## Usage

### Basic Backtest
[python main.py example]

### Custom Parameters
[How to modify config.yaml]

### Live Trading Preparation
[Paper trading setup]

## Strategy Overview
[Brief explanation of strategy logic]

## Performance Metrics
[Explanation of reported metrics]

## Risk Warning
[Standard disclaimer]

## License
[License info]
```

---

## Code Quality Standards

### 1. Type Hints
```python
def calculate_position_size(capital: float, 
                           risk_percent: float,
                           entry: float, 
                           stop: float) -> float:
    """All functions must have type hints"""
```

### 2. Docstrings
```python
def generate_signals(data: pd.DataFrame, config: dict) -> pd.DataFrame:
    """
    Generate trading signals based on strategy rules.
    
    Args:
        data: DataFrame with OHLCV and indicators
        config: Strategy configuration dictionary
        
    Returns:
        DataFrame with 'long_signal' and 'short_signal' columns
        
    Raises:
        ValueError: If required indicators are missing
    """
```

### 3. Error Handling
```python
try:
    data = fetch_ohlcv(symbol, timeframe, start, end)
except ccxt.NetworkError as e:
    logger.error(f"Network error: {e}")
    raise
except Exception as e:
    logger.error(f"Unexpected error: {e}")
    return None
```

### 4. Logging
```python
import logging

logger = logging.getLogger(__name__)

logger.info("Generating signals...")
logger.warning("Low volume detected")
logger.error("Failed to fetch data")
```

### 5. Configuration Validation
```python
def validate_config(config: dict) -> bool:
    """
    Validate configuration parameters
    
    Check:
    - Required fields present
    - Values in valid ranges
    - Type correctness
    """
    required_fields = ['strategy', 'indicators', 'risk']
    for field in required_fields:
        if field not in config:
            raise ValueError(f"Missing required config field: {field}")
    
    if config['risk']['risk_per_trade_percent'] > 5:
        logger.warning("Risk per trade > 5% is very aggressive")
    
    return True
```

---

### 12. dashboard.py

**Purpose**: Real-time interactive trading dashboard with clear visual signals and trade decision support

**Technology Stack**:
- `Dash` by Plotly for web-based interactive dashboard
- `dash-bootstrap-components` for professional UI layout
- `plotly` for interactive charts
- Runs locally on `http://localhost:8050`

---

**Dashboard Layout Overview**:

```
┌─────────────────────────────────────────────────────────────────────┐
│  🟡 BTC SCALPING STRATEGY DASHBOARD          [LIVE] [BACKTEST]      │
├──────────────┬──────────────┬──────────────┬───────────────────────┤
│  BTC PRICE   │  SIGNAL      │  CONFIDENCE  │  MARKET REGIME        │
│  $67,430     │  🟢 BUY      │  ████░ 78%   │  📈 TRENDING BULLISH  │
├──────────────┴──────────────┴──────────────┴───────────────────────┤
│                                                                     │
│   [PRICE CHART - Interactive Candlestick with indicators]           │
│   - EMA 9/21/50 overlaid on chart                                  │
│   - Entry/Exit arrows on chart                                      │
│   - Volume profile on the right side                               │
│   - VWAP line                                                       │
│   - Support/Resistance zones highlighted                           │
│                                                                     │
├────────────────────────────┬────────────────────────────────────────┤
│  TRADE SIGNAL PANEL        │  RISK / REWARD PANEL                  │
│                            │                                        │
│  Direction:  🟢 LONG       │  Entry:        $67,430                │
│  Signal:     STRONG BUY    │  Stop Loss:    $67,100  (-0.49%)      │
│  Timeframe:  15m           │  Target 1:     $67,925  (+0.73%)      │
│                            │  Target 2:     $68,290  (+1.27%)      │
│  ✅ RSI Cross above 50     │  R:R Ratio:    🟢 1:1.5               │
│  ✅ EMA 9 > EMA 21         │  Position Size: 0.15 BTC              │
│  ✅ Volume Surge 1.8x      │  Risk Amount:  $99.50  (1% acct)      │
│  ✅ 1H Trend Bullish       │  Max Profit:   $127.50                │
│  ✅ Price near Support     │                                        │
│  ✅ On-chain Neutral+      │  [🟢 TAKE TRADE] [🔴 SKIP TRADE]     │
│  ⚠️ ADX = 22 (Weak trend) │                                        │
├────────────────────────────┴────────────────────────────────────────┤
│  INDICATOR PANEL                                                    │
│                                                                     │
│  RSI(14):  [████████░░]  57.3  🟢          ATR:    $245  🟡        │
│  MACD:     [Signal cross above]  🟢         ADX:    22.1  🟡        │
│  EMA:      [9 > 21 > 50]  🟢               Volume: 1.8x  🟢        │
│  VWAP:     [Price above]  🟢               Regime: Trending 🟢     │
│                                                                     │
├─────────────────────────────────────────────────────────────────────┤
│  ON-CHAIN SIGNALS                                                   │
│                                                                     │
│  Exchange Netflow:  🟢 Outflow (-1,240 BTC)   Funding: 🟢 0.01%   │
│  Whale Moves:       🟡 Neutral (last 1h)       Fear/Greed: 62 🟢   │
│  Active Addresses:  🟢 +4.2% (24h)                                 │
│                                                                     │
├─────────────────────────────────────────────────────────────────────┤
│  SESSION PERFORMANCE          │  ACCOUNT STATUS                    │
│  Trades Today:    7           │  Balance:      $10,240             │
│  Win Rate:        71.4%       │  Daily P&L:    +$124  🟢           │
│  Daily P&L:       +$124       │  Daily Limit:  ████░░  41% used    │
│  Best Trade:      +$87        │  Drawdown:     ██░░░░  8.2%        │
│  Worst Trade:     -$45        │  Open Pos:     1 of 3 max          │
└─────────────────────────────────────────────────────────────────────┘
```

---

**Required Components**:

#### A. Header Bar
```python
def create_header() -> html.Div:
    """
    Top navigation bar showing:
    - Strategy name and logo
    - Current BTC price (live updating)
    - Market status badge (OPEN / LOW LIQUIDITY)
    - Mode toggle: [LIVE] [PAPER] [BACKTEST]
    - Last updated timestamp
    - Connection status indicator (green/red dot)
    """
```

#### B. Signal Summary Cards (Top Row)
```python
def create_signal_cards(signal_data: dict) -> html.Div:
    """
    Four prominent metric cards:

    Card 1 - Current Price
    - Large BTC/USDT price
    - 24h change % (green/red)
    - Price direction arrow

    Card 2 - Trade Signal
    - BIG colored badge: 🟢 BUY / 🔴 SELL / 🟡 HOLD / ⚪ NO SIGNAL
    - Signal strength: STRONG / MODERATE / WEAK
    - Signal timeframe

    Card 3 - Confidence Score
    - Animated progress bar (0-100%)
    - Color coded: <50% red, 50-70% yellow, >70% green
    - Number of conditions met (e.g., "6/8 conditions")

    Card 4 - Market Regime
    - Regime label: TRENDING / RANGING / VOLATILE / CHOPPY
    - Emoji indicator
    - ADX value
    - Recommendation (e.g., "Trade with trend")
    """
```

#### C. Interactive Price Chart
```python
def create_price_chart(df: pd.DataFrame, signals: pd.DataFrame, 
                       indicators: dict) -> dcc.Graph:
    """
    Multi-panel interactive candlestick chart:

    Panel 1 (70% height) - Main price chart:
    - Candlestick OHLCV
    - EMA 9 (blue line)
    - EMA 21 (orange line)
    - EMA 50 (red line, dashed)
    - VWAP (purple line)
    - Support zones (green shaded area)
    - Resistance zones (red shaded area)
    - Volume profile bars on right side (horizontal)
    - Buy signals: green upward triangle at entry
    - Sell signals: red downward triangle at entry
    - Stop loss: red dashed horizontal line
    - Take profit 1: green dashed horizontal line
    - Take profit 2: green dotted horizontal line
    - Trade annotations showing P&L

    Panel 2 (15% height) - RSI:
    - RSI line (14)
    - Overbought line (70) in red
    - Oversold line (30) in green
    - Midline (50) dashed
    - Background color: red above 70, green below 30

    Panel 3 (15% height) - Volume:
    - Volume bars (green/red matching candle)
    - 20-period volume average (orange line)
    - Volume surge highlights (bright yellow bars)

    Features:
    - Zoom, pan, crosshair
    - Hover tooltips showing all indicator values
    - Timeframe selector: [1m][5m][15m][1h][4h]
    - Range slider at bottom
    """
```

#### D. Trade Signal Panel
```python
def create_signal_panel(signal_data: dict) -> html.Div:
    """
    Detailed signal breakdown panel:

    Header:
    - Direction badge: 🟢 LONG / 🔴 SHORT (large, colored)
    - Overall signal: STRONG BUY / BUY / HOLD / SELL / STRONG SELL

    Checklist Section - "Signal Conditions":
    Display each condition with status icon:
    ✅ RSI(14) crossed above 50 (current: 57.3)
    ✅ EMA 9 > EMA 21 (bullish cross)
    ✅ Price above EMA 50 (trend aligned)
    ✅ Volume surge detected (1.8x average)
    ✅ 1H trend: Bullish (EMA alignment)
    ✅ Price near support ($67,100 zone)
    ✅ On-chain: Neutral to Bullish
    ⚠️ ADX = 22 (trend strength moderate)
    ❌ 4H context: Ranging (caution)

    Color coding:
    - ✅ Green: Condition met
    - ⚠️ Yellow: Partial/borderline condition
    - ❌ Red: Condition not met

    Multi-timeframe Alignment:
    5m:  🟢 Bullish
    15m: 🟢 Bullish
    1h:  🟢 Bullish
    4h:  🟡 Neutral

    Action Buttons:
    [🟢 TAKE TRADE]  [🔴 SKIP TRADE]  [⏳ WAIT]
    (Buttons are visual in backtest mode, can trigger orders in live mode)
    """
```

#### E. Risk/Reward Panel
```python
def create_risk_reward_panel(rr_data: dict) -> html.Div:
    """
    Trade parameters and R:R visualization:

    Trade Levels Section:
    - Entry Price:     $67,430  ──────────────── (reference line)
    - Stop Loss:       $67,100  (-0.49%)  🔴
    - Target 1 (50%): $67,925  (+0.73%)  🟢
    - Target 2 (50%): $68,290  (+1.27%)  🟢
    - R:R Ratio:       1:1.5   🟢 GOOD

    Visual R:R Bar:
    [LOSS ████░░░░░░ GAIN] - Horizontal bar showing risk vs reward visually

    Position Sizing Section:
    - Account Balance:    $10,240
    - Risk Per Trade:     1.0% = $102.40
    - Position Size:      0.152 BTC ($10,240)
    - Risk Amount:        $99.50
    - Max Profit (T2):    $130.00

    Trade Quality Score:
    ⭐⭐⭐⭐☆ (4/5) - Good Setup

    Color coding for R:R ratio:
    - R:R < 1:1   → 🔴 RED (poor)
    - R:R 1:1-1:1.5 → 🟡 YELLOW (acceptable)
    - R:R > 1:1.5 → 🟢 GREEN (good)
    - R:R > 1:2   → 💎 BLUE (excellent)
    """
```

#### F. Indicator Status Panel
```python
def create_indicator_panel(indicator_data: dict) -> html.Div:
    """
    All indicator readings with status:

    Technical Indicators Table:
    ┌──────────────┬───────────┬──────────────────┬────────┐
    │ Indicator    │ Value     │ Status           │ Signal │
    ├──────────────┼───────────┼──────────────────┼────────┤
    │ RSI (14)     │ 57.3      │ Neutral-Bullish  │ 🟢     │
    │ MACD         │ +24.5     │ Above Signal     │ 🟢     │
    │ EMA 9/21     │ 67,430    │ Bull Cross       │ 🟢     │
    │ EMA 50       │ 66,890    │ Price Above      │ 🟢     │
    │ ATR (14)     │ $245      │ Normal Volatility│ 🟡     │
    │ ADX (14)     │ 22.1      │ Weak Trend       │ 🟡     │
    │ Volume Ratio │ 1.8x      │ Surge Detected   │ 🟢     │
    │ VWAP         │ $67,180   │ Price Above      │ 🟢     │
    │ Stoch RSI    │ 0.72      │ Bullish          │ 🟢     │
    └──────────────┴───────────┴──────────────────┴────────┘

    Each row clickable to see indicator chart in main panel
    Gauge charts for RSI and ADX (semicircle gauges)
    """
```

#### G. On-Chain Signals Panel
```python
def create_onchain_panel(onchain_data: dict) -> html.Div:
    """
    On-chain metrics display:

    Exchange Flow Gauge:
    - Netflow arrow: 🟢 OUTFLOW (-1,240 BTC) / 🔴 INFLOW (+890 BTC)
    - 24h exchange balance change
    - Visual flow direction indicator

    Whale Activity:
    - Last large transaction: "2h ago: 250 BTC moved OFF exchange" 🟢
    - Whale trend: Accumulating / Distributing / Neutral
    - Count of whale moves (last 6h)

    Network Health:
    - Active Addresses: 🟢 +4.2% (24h growth)
    - Transaction Volume: 🟡 Neutral
    - Network congestion: Low / Medium / High

    Market Sentiment:
    - Fear & Greed Index: 62 (Greed) 🟢
    - Funding Rate: 0.01% 🟢 (Neutral, not overheated)
    - Long/Short Ratio: 1.3 (Slightly Long-biased)

    Overall On-chain Score:
    [🟢 BULLISH 7/10]
    """
```

#### H. Session Performance Panel
```python
def create_session_panel(session_data: dict) -> html.Div:
    """
    Today's trading performance:

    Live Stats:
    - Trades Today:     7
    - Win Rate:         71.4% (5W / 2L)
    - P&L Today:        +$124.50 🟢
    - Best Trade:       +$87.00
    - Worst Trade:      -$45.00
    - Avg Hold Time:    38 minutes

    Risk Meter:
    Daily Loss Used:  ████░░░░░░ 41% ($124 of $307 limit)
    Color: Green < 50%, Yellow 50-75%, Red > 75%

    Recent Trades Mini-Table:
    ┌──────────┬──────┬────────┬────────┐
    │ Time     │ Dir  │ Hold   │ P&L    │
    ├──────────┼──────┼────────┼────────┤
    │ 14:23    │ 🟢 L │ 42min  │ +$87   │
    │ 13:45    │ 🔴 S │ 28min  │ +$54   │
    │ 12:58    │ 🟢 L │ 55min  │ -$45   │
    │ 11:30    │ 🟢 L │ 31min  │ +$62   │
    └──────────┴──────┴────────┴────────┘
    """
```

#### I. Account Status Panel
```python
def create_account_panel(account_data: dict) -> html.Div:
    """
    Account health and risk status:

    Balance Card:
    - Current Balance: $10,240 (large, prominent)
    - All-time P&L: +$240 (+2.4%) since strategy start
    - Peak Balance: $10,385

    Drawdown Meter:
    Current Drawdown: 1.4% from peak
    [██░░░░░░░░] - colored bar
    Max Allowed: 15%
    Color: Green < 5%, Yellow 5-10%, Red > 10%

    Position Status:
    Open Positions: 1 of 3 max
    [🟢 OPEN] BTC/USDT LONG - Entry $67,200 - P&L: +$34

    Risk Limits Status:
    ✅ Daily Loss: 41% used (safe)
    ✅ Weekly Loss: 18% used (safe)
    ✅ Drawdown: 1.4% (well within limits)
    ✅ Positions: 1/3 (capacity available)

    Trading Status:
    🟢 TRADING ENABLED - All limits within range
    (turns RED and shows warning if limits breached)
    """
```

#### J. Alert & Notification System
```python
def create_alert_system() -> html.Div:
    """
    Scrolling notification feed:

    Alert Types:
    🟢 [14:45] NEW SIGNAL: LONG BTC/USDT - Confidence 78%
    🔴 [14:12] STOP HIT: Short closed at $67,100 (-$45)
    🟢 [13:58] TARGET HIT: Long T1 reached +$54
    🟡 [13:30] WARNING: Approaching daily loss limit (75%)
    🔵 [13:10] WHALE ALERT: 500 BTC moved off exchange
    ⚠️ [12:45] LOW LIQUIDITY: Reducing position sizes by 30%
    🔴 [12:00] REGIME CHANGE: Market switched to RANGING

    Browser notifications for critical signals
    Sound alert option (on/off toggle)
    Alert history log (last 50 alerts)
    """
```

---

**Dashboard Configuration**:

```python
DASHBOARD_CONFIG = {
    "theme": "dark",  # dark / light
    "refresh_interval": 5,  # seconds for live updates
    "chart_height": 600,  # pixels
    "default_timeframe": "15m",
    "show_onchain": True,
    "show_alerts": True,
    "alert_sound": False,
    "color_scheme": {
        "buy": "#00ff88",     # bright green
        "sell": "#ff4444",    # bright red
        "neutral": "#ffaa00", # amber
        "background": "#1a1a2e",
        "card_bg": "#16213e",
        "text": "#eaeaea",
        "grid": "#2a2a4a"
    },
    "port": 8050,
    "debug": False
}
```

**Add to requirements.txt**:
```
dash>=2.14.0
dash-bootstrap-components>=1.5.0
dash-daq>=0.5.0          # For gauges and indicators
mplfinance>=0.12.9       # For candlestick charts
```

**Add to main.py**:
```python
from dashboard import BTCDashboard

# Launch dashboard (after loading strategy and data)
dashboard = BTCDashboard(strategy, config=DASHBOARD_CONFIG)

# Run in backtest mode (no live data)
dashboard.run(mode='backtest', results=backtest_results)

# Or run in live mode (with real-time updates)
# dashboard.run(mode='live')
```

**Dashboard Modes**:
- **Backtest Mode**: Replay historical signals and trades, step through trade-by-trade
- **Paper Mode**: Live data but simulated trades (no real orders)
- **Live Mode**: Real-time data with actual signal generation

---

## Testing Requirements

### Unit Tests (Optional but Recommended)
Create `tests/` directory with:

```python
# tests/test_indicators.py
import pytest
from indicators import calculate_rsi, calculate_ema

def test_rsi_calculation():
    """Test RSI calculation produces expected results"""
    # Test implementation
    
def test_ema_calculation():
    """Test EMA calculation"""
    # Test implementation
```

### Validation Tests
```python
# Validate strategy logic
def test_entry_signals():
    """Ensure entry signals follow rules from strategy_design.md"""
    
def test_risk_limits():
    """Ensure risk limits are enforced"""
```

---

## Performance Optimization

### 1. Vectorization
```python
# Use pandas vectorized operations
df['signal'] = (df['rsi'] > 50) & (df['volume'] > df['volume_avg'])

# Avoid loops when possible
# BAD: for i in range(len(df)): ...
# GOOD: df['result'] = df['column'].apply(function)
```

### 2. Caching
```python
@lru_cache(maxsize=128)
def expensive_calculation(param):
    """Cache expensive calculations"""
```

### 3. Efficient Data Structures
```python
# Use appropriate data types
df['timestamp'] = pd.to_datetime(df['timestamp'])
df['price'] = df['price'].astype('float32')  # If precision allows
```

---

## Implementation Priority

**Phase 1** (Core Functionality):
1. config.yaml
2. data_fetcher.py
3. indicators.py
4. signals.py (basic entry/exit)
5. Simple backtest

**Phase 2** (Risk & Enhancement):
6. risk_manager.py
7. Enhanced backtest.py (fees, slippage)
8. strategy.py integration

**Phase 3** (Analysis & Polish):
9. visualizations.py
10. main.py
11. README.md
12. Testing and optimization

---

## Success Criteria

The implementation is complete when:

✓ All modules are created and functional
✓ Config file has all parameters from strategy_design.md
✓ All technical indicators are calculated correctly
✓ Entry/exit signals match strategy rules exactly
✓ Risk management enforces all limits
✓ Backtest runs without errors
✓ Realistic transaction costs are applied
✓ All performance metrics are calculated
✓ Visualizations render correctly
✓ main.py executes full backtest successfully
✓ Code is documented and follows PEP 8
✓ Results are exportable (CSV, JSON, images)

---

## Notes

- Prioritize correctness over optimization initially
- Make parameters easily adjustable via config
- Log important decisions for debugging
- Handle missing/invalid data gracefully
- Comment complex logic thoroughly
- Test with small data samples first
- Validate against strategy_design.md frequently