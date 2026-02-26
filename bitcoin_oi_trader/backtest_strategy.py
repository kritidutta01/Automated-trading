"""
Backtesting Framework for BTC OI Trading Strategy

This script analyzes historical OI data and simulates trades to measure strategy performance.
"""
import sys
import os
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import json

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from data.database import OIDatabase
from data.api_client import ExchangeClient


class BacktestEngine:
    """Backtesting engine for OI-based trading strategy"""

    def __init__(self):
        self.db = OIDatabase()
        self.trades = []
        self.signals = []

    def get_historical_snapshots(self) -> List[Tuple]:
        """Get all historical OI snapshots with prices"""
        self.db.cursor.execute('''
            SELECT DISTINCT timestamp
            FROM oi_snapshots
            ORDER BY timestamp ASC
        ''')
        timestamps = [row[0] for row in self.db.cursor.fetchall()]

        snapshots = []
        for ts in timestamps:
            self.db.cursor.execute('''
                SELECT strike_price, call_oi, put_oi, underlying_price
                FROM oi_snapshots
                WHERE timestamp = ?
            ''', (ts,))

            oi_data = {}
            price = None
            total_call = 0
            total_put = 0

            for row in self.db.cursor.fetchall():
                strike, call_oi, put_oi, underlying = row
                oi_data[strike] = {'call_oi': call_oi or 0, 'put_oi': put_oi or 0}
                total_call += call_oi or 0
                total_put += put_oi or 0
                if underlying:
                    price = underlying

            if oi_data and price:
                snapshots.append({
                    'timestamp': ts,
                    'price': price,
                    'oi_data': oi_data,
                    'total_call_oi': total_call,
                    'total_put_oi': total_put,
                    'pc_ratio': total_put / total_call if total_call > 0 else 1
                })

        return snapshots

    def calculate_oi_flow(self, old_snapshot: Dict, new_snapshot: Dict) -> Dict:
        """Calculate OI flow between two snapshots"""
        old_oi = old_snapshot['oi_data']
        new_oi = new_snapshot['oi_data']

        call_change = 0
        put_change = 0

        all_strikes = set(old_oi.keys()) | set(new_oi.keys())

        for strike in all_strikes:
            old_call = old_oi.get(strike, {}).get('call_oi', 0) or 0
            old_put = old_oi.get(strike, {}).get('put_oi', 0) or 0
            new_call = new_oi.get(strike, {}).get('call_oi', 0) or 0
            new_put = new_oi.get(strike, {}).get('put_oi', 0) or 0

            call_change += new_call - old_call
            put_change += new_put - old_put

        net_change = call_change - put_change

        return {
            'call_change': call_change,
            'put_change': put_change,
            'net_change': net_change
        }

    def generate_signal(self, flow: Dict, snapshot: Dict, prev_snapshot: Dict) -> Dict:
        """Generate trading signal based on OI flow"""
        call_change = flow['call_change']
        put_change = flow['put_change']
        net_change = flow['net_change']
        pc_ratio = snapshot['pc_ratio']
        price = snapshot['price']

        signal = 'NEUTRAL'
        confidence = 0
        reasons = []

        # Flow-based signal
        if call_change > 500 and call_change > put_change * 1.5:
            signal = 'LONG'
            confidence += 40
            reasons.append(f"Strong call buying (+{call_change:,.0f})")
        elif call_change > 100 and call_change > put_change:
            signal = 'LONG'
            confidence += 25
            reasons.append(f"Moderate call buying (+{call_change:,.0f})")
        elif put_change > 500 and put_change > call_change * 1.5:
            signal = 'SHORT'
            confidence += 40
            reasons.append(f"Strong put buying (+{put_change:,.0f})")
        elif put_change > 100 and put_change > call_change:
            signal = 'SHORT'
            confidence += 25
            reasons.append(f"Moderate put buying (+{put_change:,.0f})")

        # P/C ratio confirmation
        if pc_ratio < 0.85 and signal == 'LONG':
            confidence += 15
            reasons.append(f"Bullish P/C ratio ({pc_ratio:.2f})")
        elif pc_ratio > 1.15 and signal == 'SHORT':
            confidence += 15
            reasons.append(f"Bearish P/C ratio ({pc_ratio:.2f})")

        # Price action confirmation
        price_change = price - prev_snapshot['price']
        price_change_pct = (price_change / prev_snapshot['price']) * 100

        if signal == 'LONG' and price_change < 0:
            confidence += 20
            reasons.append(f"Bullish divergence (price down {price_change_pct:.2f}%)")
        elif signal == 'SHORT' and price_change > 0:
            confidence += 20
            reasons.append(f"Bearish divergence (price up {price_change_pct:.2f}%)")

        return {
            'signal': signal,
            'confidence': confidence,
            'price': price,
            'timestamp': snapshot['timestamp'],
            'reasons': reasons,
            'flow': flow
        }

    def simulate_trade(self, signal: Dict, future_prices: List[float],
                      stop_loss_pct: float = 2.0, take_profit_pct: float = 3.0) -> Dict:
        """Simulate a trade based on signal and future prices"""
        if signal['signal'] == 'NEUTRAL' or signal['confidence'] < 50:
            return None

        entry_price = signal['price']
        direction = signal['signal']

        if direction == 'LONG':
            stop_loss = entry_price * (1 - stop_loss_pct / 100)
            take_profit = entry_price * (1 + take_profit_pct / 100)
        else:  # SHORT
            stop_loss = entry_price * (1 + stop_loss_pct / 100)
            take_profit = entry_price * (1 - take_profit_pct / 100)

        # Simulate price movement
        exit_price = None
        exit_reason = None
        bars_held = 0

        for i, price in enumerate(future_prices):
            bars_held = i + 1

            if direction == 'LONG':
                if price <= stop_loss:
                    exit_price = stop_loss
                    exit_reason = 'STOP_LOSS'
                    break
                elif price >= take_profit:
                    exit_price = take_profit
                    exit_reason = 'TAKE_PROFIT'
                    break
            else:  # SHORT
                if price >= stop_loss:
                    exit_price = stop_loss
                    exit_reason = 'STOP_LOSS'
                    break
                elif price <= take_profit:
                    exit_price = take_profit
                    exit_reason = 'TAKE_PROFIT'
                    break

        # If no exit, close at last price
        if exit_price is None:
            exit_price = future_prices[-1] if future_prices else entry_price
            exit_reason = 'TIME_EXIT'

        # Calculate P&L
        if direction == 'LONG':
            pnl_pct = ((exit_price - entry_price) / entry_price) * 100
        else:
            pnl_pct = ((entry_price - exit_price) / entry_price) * 100

        return {
            'entry_time': signal['timestamp'],
            'direction': direction,
            'confidence': signal['confidence'],
            'entry_price': entry_price,
            'exit_price': exit_price,
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'exit_reason': exit_reason,
            'pnl_pct': pnl_pct,
            'bars_held': bars_held,
            'win': pnl_pct > 0
        }

    def run_backtest(self, min_confidence: int = 50,
                    stop_loss_pct: float = 2.0,
                    take_profit_pct: float = 3.0) -> Dict:
        """Run full backtest on historical data"""
        print("=" * 80)
        print("BACKTESTING OI TRADING STRATEGY")
        print("=" * 80)

        snapshots = self.get_historical_snapshots()

        if len(snapshots) < 3:
            print(f"\n[!] Not enough data for backtest. Need at least 3 snapshots.")
            print(f"    Current snapshots: {len(snapshots)}")
            print(f"    Run 'python main.py --mode run' to collect more data.")
            return None

        print(f"\nData range: {snapshots[0]['timestamp']} to {snapshots[-1]['timestamp']}")
        print(f"Total snapshots: {len(snapshots)}")
        print(f"Settings: Min confidence={min_confidence}%, SL={stop_loss_pct}%, TP={take_profit_pct}%")
        print("-" * 80)

        trades = []
        signals_generated = []

        for i in range(1, len(snapshots) - 1):
            prev_snapshot = snapshots[i - 1]
            curr_snapshot = snapshots[i]

            # Calculate flow
            flow = self.calculate_oi_flow(prev_snapshot, curr_snapshot)

            # Generate signal
            signal = self.generate_signal(flow, curr_snapshot, prev_snapshot)
            signals_generated.append(signal)

            if signal['signal'] != 'NEUTRAL' and signal['confidence'] >= min_confidence:
                # Get future prices for simulation
                future_prices = [s['price'] for s in snapshots[i + 1:min(i + 10, len(snapshots))]]

                if future_prices:
                    trade = self.simulate_trade(
                        signal, future_prices,
                        stop_loss_pct=stop_loss_pct,
                        take_profit_pct=take_profit_pct
                    )
                    if trade:
                        trades.append(trade)

        # Calculate statistics
        results = self.calculate_statistics(trades, signals_generated)
        self.print_results(results, trades)

        return results

    def calculate_statistics(self, trades: List[Dict], signals: List[Dict]) -> Dict:
        """Calculate backtest statistics"""
        if not trades:
            return {
                'total_trades': 0,
                'win_rate': 0,
                'total_pnl': 0,
                'avg_pnl': 0,
                'max_drawdown': 0,
                'profit_factor': 0
            }

        wins = [t for t in trades if t['win']]
        losses = [t for t in trades if not t['win']]

        total_profit = sum(t['pnl_pct'] for t in wins)
        total_loss = abs(sum(t['pnl_pct'] for t in losses))

        # Calculate drawdown
        cumulative_pnl = []
        running_pnl = 0
        peak = 0
        max_dd = 0

        for t in trades:
            running_pnl += t['pnl_pct']
            cumulative_pnl.append(running_pnl)
            if running_pnl > peak:
                peak = running_pnl
            dd = peak - running_pnl
            if dd > max_dd:
                max_dd = dd

        return {
            'total_signals': len(signals),
            'actionable_signals': len([s for s in signals if s['signal'] != 'NEUTRAL']),
            'total_trades': len(trades),
            'wins': len(wins),
            'losses': len(losses),
            'win_rate': len(wins) / len(trades) * 100 if trades else 0,
            'total_pnl': sum(t['pnl_pct'] for t in trades),
            'avg_pnl': sum(t['pnl_pct'] for t in trades) / len(trades) if trades else 0,
            'avg_win': total_profit / len(wins) if wins else 0,
            'avg_loss': total_loss / len(losses) if losses else 0,
            'max_drawdown': max_dd,
            'profit_factor': total_profit / total_loss if total_loss > 0 else float('inf'),
            'by_confidence': self.stats_by_confidence(trades),
            'by_direction': self.stats_by_direction(trades)
        }

    def stats_by_confidence(self, trades: List[Dict]) -> Dict:
        """Calculate stats grouped by confidence level"""
        ranges = [(80, 100), (70, 79), (60, 69), (50, 59)]
        stats = {}

        for low, high in ranges:
            range_trades = [t for t in trades if low <= t['confidence'] <= high]
            if range_trades:
                wins = len([t for t in range_trades if t['win']])
                stats[f"{low}-{high}%"] = {
                    'trades': len(range_trades),
                    'wins': wins,
                    'win_rate': wins / len(range_trades) * 100,
                    'avg_pnl': sum(t['pnl_pct'] for t in range_trades) / len(range_trades)
                }

        return stats

    def stats_by_direction(self, trades: List[Dict]) -> Dict:
        """Calculate stats by trade direction"""
        stats = {}

        for direction in ['LONG', 'SHORT']:
            dir_trades = [t for t in trades if t['direction'] == direction]
            if dir_trades:
                wins = len([t for t in dir_trades if t['win']])
                stats[direction] = {
                    'trades': len(dir_trades),
                    'wins': wins,
                    'win_rate': wins / len(dir_trades) * 100,
                    'avg_pnl': sum(t['pnl_pct'] for t in dir_trades) / len(dir_trades)
                }

        return stats

    def print_results(self, results: Dict, trades: List[Dict]):
        """Print backtest results"""
        print("\n" + "=" * 80)
        print("BACKTEST RESULTS")
        print("=" * 80)

        if results['total_trades'] == 0:
            print("\nNo trades executed. Try lowering min_confidence or collecting more data.")
            return

        print(f"\n{'SUMMARY':^80}")
        print("-" * 80)
        print(f"Total Signals Generated:  {results['total_signals']}")
        print(f"Actionable Signals:       {results['actionable_signals']}")
        print(f"Trades Executed:          {results['total_trades']}")
        print(f"Wins:                     {results['wins']}")
        print(f"Losses:                   {results['losses']}")
        print(f"Win Rate:                 {results['win_rate']:.1f}%")
        print(f"Total P&L:                {results['total_pnl']:+.2f}%")
        print(f"Average P&L per Trade:    {results['avg_pnl']:+.2f}%")
        print(f"Average Win:              {results['avg_win']:+.2f}%")
        print(f"Average Loss:             {results['avg_loss']:.2f}%")
        print(f"Profit Factor:            {results['profit_factor']:.2f}")
        print(f"Max Drawdown:             {results['max_drawdown']:.2f}%")

        # By confidence
        if results['by_confidence']:
            print(f"\n{'PERFORMANCE BY CONFIDENCE LEVEL':^80}")
            print("-" * 80)
            for level, stats in results['by_confidence'].items():
                print(f"  {level}: {stats['wins']}/{stats['trades']} trades, "
                      f"{stats['win_rate']:.1f}% WR, {stats['avg_pnl']:+.2f}% avg P&L")

        # By direction
        if results['by_direction']:
            print(f"\n{'PERFORMANCE BY DIRECTION':^80}")
            print("-" * 80)
            for direction, stats in results['by_direction'].items():
                print(f"  {direction}: {stats['wins']}/{stats['trades']} trades, "
                      f"{stats['win_rate']:.1f}% WR, {stats['avg_pnl']:+.2f}% avg P&L")

        # Trade log
        print(f"\n{'TRADE LOG':^80}")
        print("-" * 80)
        print(f"{'Time':<20} {'Dir':<6} {'Conf':<6} {'Entry':<12} {'Exit':<12} {'P&L':<8} {'Result':<10}")
        print("-" * 80)

        for t in trades[-20:]:  # Last 20 trades
            result = "WIN" if t['win'] else "LOSS"
            print(f"{t['entry_time'][:19]:<20} {t['direction']:<6} {t['confidence']:<6}% "
                  f"${t['entry_price']:<11,.2f} ${t['exit_price']:<11,.2f} "
                  f"{t['pnl_pct']:+.2f}%  {result:<10}")

        print("=" * 80)

    def optimize_parameters(self):
        """Find optimal parameters through grid search"""
        print("\n" + "=" * 80)
        print("PARAMETER OPTIMIZATION")
        print("=" * 80)

        best_result = None
        best_params = None

        # Grid search
        for min_conf in [40, 50, 60, 70]:
            for sl in [1.5, 2.0, 2.5, 3.0]:
                for tp in [2.0, 3.0, 4.0, 5.0]:
                    result = self.run_backtest_silent(min_conf, sl, tp)
                    if result and result['total_trades'] >= 5:
                        score = result['total_pnl'] * (result['win_rate'] / 100)
                        if best_result is None or score > best_result:
                            best_result = score
                            best_params = {
                                'min_confidence': min_conf,
                                'stop_loss_pct': sl,
                                'take_profit_pct': tp,
                                'result': result
                            }

        if best_params:
            print(f"\nBest Parameters Found:")
            print(f"  Min Confidence: {best_params['min_confidence']}%")
            print(f"  Stop Loss: {best_params['stop_loss_pct']}%")
            print(f"  Take Profit: {best_params['take_profit_pct']}%")
            print(f"\nExpected Performance:")
            print(f"  Win Rate: {best_params['result']['win_rate']:.1f}%")
            print(f"  Total P&L: {best_params['result']['total_pnl']:+.2f}%")
            print(f"  Trades: {best_params['result']['total_trades']}")
        else:
            print("\nNot enough data for optimization. Collect more OI snapshots first.")

        return best_params

    def run_backtest_silent(self, min_confidence, stop_loss_pct, take_profit_pct):
        """Run backtest without printing (for optimization)"""
        snapshots = self.get_historical_snapshots()
        if len(snapshots) < 3:
            return None

        trades = []
        for i in range(1, len(snapshots) - 1):
            prev_snapshot = snapshots[i - 1]
            curr_snapshot = snapshots[i]
            flow = self.calculate_oi_flow(prev_snapshot, curr_snapshot)
            signal = self.generate_signal(flow, curr_snapshot, prev_snapshot)

            if signal['signal'] != 'NEUTRAL' and signal['confidence'] >= min_confidence:
                future_prices = [s['price'] for s in snapshots[i + 1:min(i + 10, len(snapshots))]]
                if future_prices:
                    trade = self.simulate_trade(signal, future_prices, stop_loss_pct, take_profit_pct)
                    if trade:
                        trades.append(trade)

        return self.calculate_statistics(trades, [])


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Backtest OI Trading Strategy")
    parser.add_argument('--mode', choices=['backtest', 'optimize', 'quick'],
                       default='backtest', help='Run mode')
    parser.add_argument('--min-confidence', type=int, default=50,
                       help='Minimum signal confidence (default: 50)')
    parser.add_argument('--stop-loss', type=float, default=2.0,
                       help='Stop loss percentage (default: 2.0)')
    parser.add_argument('--take-profit', type=float, default=3.0,
                       help='Take profit percentage (default: 3.0)')

    args = parser.parse_args()

    engine = BacktestEngine()

    if args.mode == 'optimize':
        engine.optimize_parameters()
    elif args.mode == 'quick':
        engine.run_backtest(min_confidence=40, stop_loss_pct=2.0, take_profit_pct=3.0)
    else:
        engine.run_backtest(
            min_confidence=args.min_confidence,
            stop_loss_pct=args.stop_loss,
            take_profit_pct=args.take_profit
        )


if __name__ == "__main__":
    main()
