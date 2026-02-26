"""
Bitcoin OI Trader - Main Entry Point
Automated trading system based on Bitcoin options Open Interest analysis
"""
import schedule
import time
from datetime import datetime
from typing import Dict
import sys
import os

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from config import settings
from data.oi_fetcher import OIFetcher
from data.database import OIDatabase
from analysis.oi_analyzer import OIAnalyzer
from analysis.delta_oi_analyzer import DeltaOIAnalyzer
from strategy.signal_generator import SignalGenerator
from execution.notifier import Notifier


class BitcoinOITrader:
    """Main orchestrator for the trading system"""

    def __init__(self):
        """Initialize all components"""
        print("\n" + "="*70)
        print("BITCOIN OI TRADER - INITIALIZATION")
        print("="*70 + "\n")

        self.db = OIDatabase()
        self.oi_fetcher = OIFetcher()
        self.oi_analyzer = OIAnalyzer(self.db)
        self.delta_analyzer = DeltaOIAnalyzer(self.db)
        self.signal_generator = SignalGenerator()
        self.notifier = Notifier()

        self.running = False
        self.cycle_count = 0

        print("[OK] All components initialized successfully\n")

    # ========================================================================
    # MAIN WORKFLOW
    # ========================================================================

    def run_analysis_cycle(self):
        """
        Main analysis cycle - runs at configured intervals
        1. Fetch OI data
        2. Analyze OI and flow
        3. Generate trading signals
        4. Send alerts
        """
        try:
            self.cycle_count += 1
            print(f"\n{'#'*70}")
            print(f"ANALYSIS CYCLE #{self.cycle_count} - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"{'#'*70}\n")

            # Step 1: Fetch OI data
            print("STEP 1: Fetching OI Data...")
            fetch_success = self.oi_fetcher.fetch_and_store_oi()

            if not fetch_success:
                print("[ERROR] Failed to fetch OI data, skipping this cycle\n")
                return

            # Step 2: Analyze OI
            print("\nSTEP 2: Analyzing Open Interest...")
            oi_analysis = self.oi_analyzer.get_full_oi_analysis()

            if oi_analysis:
                self._print_oi_summary(oi_analysis)
            else:
                print("[ERROR] OI analysis failed\n")
                return

            # Step 3: Analyze OI Flow (Delta OI)
            print("\nSTEP 3: Analyzing OI Flow (Delta OI)...")
            current_price = oi_analysis['current_price']
            flow_analysis = self.delta_analyzer.get_full_flow_analysis(current_price)

            if flow_analysis:
                self._print_flow_summary(flow_analysis)
                self._check_and_send_flow_alerts(flow_analysis)
            else:
                print("[ERROR] Flow analysis failed\n")

            # Step 4: Generate Trading Signal
            print("\nSTEP 4: Generating Trading Signal...")
            signal = self.signal_generator.generate_signal()

            if signal and signal['signal'] != 'NEUTRAL':
                # Send signal alert
                self.notifier.alert_trading_signal(signal)

            # Step 5: Check for special conditions
            print("\nSTEP 5: Checking Special Conditions...")
            self._check_special_conditions(oi_analysis, flow_analysis, current_price)

            print(f"\n{'#'*70}")
            print(f"CYCLE #{self.cycle_count} COMPLETED")
            print(f"{'#'*70}\n")

        except Exception as e:
            print(f"\n[ERROR] Error in analysis cycle: {e}")
            import traceback
            traceback.print_exc()

    def _print_oi_summary(self, analysis: Dict):
        """Print OI analysis summary"""
        print(f"  Current Price: ${analysis['current_price']:,.2f}")
        print(f"  Total Call OI: {analysis['total_call_oi']:,.0f}")
        print(f"  Total Put OI: {analysis['total_put_oi']:,.0f}")
        print(f"  P/C Ratio: {analysis['put_call_ratio']:.2f} ({analysis['pc_ratio_analysis']['signal']})")

        if analysis['max_pain_analysis']:
            mp = analysis['max_pain_analysis']
            print(f"  Max Pain: ${mp['max_pain_strike']:,.0f} ({mp['distance_percent']:+.1f}%)")

        if analysis['gamma_walls']:
            gw = analysis['gamma_walls']
            print(f"  Gamma Walls: {gw['total_walls']} detected")

    def _print_flow_summary(self, flow_analysis: Dict):
        """Print flow analysis summary"""
        flow_1h = flow_analysis['multi_timeframe_flow'].get('1h')
        flow_4h = flow_analysis['multi_timeframe_flow'].get('4h')

        if flow_1h:
            print(f"  1h Flow: {flow_1h['flow_direction']} ({flow_1h['flow_strength']}) - "
                  f"Net: {flow_1h['net_flow']:+,.0f}")

        if flow_4h:
            print(f"  4h Flow: {flow_4h['flow_direction']} ({flow_4h['flow_strength']}) - "
                  f"Net: {flow_4h['net_flow']:+,.0f}")

        # Check for spikes
        spikes = flow_analysis.get('spikes_1h')
        if spikes:
            if spikes['call_spikes']:
                print(f"  [SPIKE] {len(spikes['call_spikes'])} call spikes detected")
            if spikes['put_spikes']:
                print(f"  [SPIKE] {len(spikes['put_spikes'])} put spikes detected")

        # Check for reversal
        reversal = flow_analysis.get('flow_reversal')
        if reversal and reversal.get('reversal_detected'):
            print(f"  [REVERSAL] FLOW REVERSAL: {reversal['previous_direction']} -> {reversal['current_direction']}")

    def _check_and_send_flow_alerts(self, flow_analysis: Dict):
        """Check flow analysis and send relevant alerts"""
        # OI Spikes
        spikes = flow_analysis.get('spikes_1h')
        if spikes:
            for spike in spikes.get('call_spikes', [])[:3]:  # Top 3 only
                self.notifier.alert_oi_spike(
                    strike=spike['strike'],
                    option_type='call',
                    change_percent=spike['change_percent'],
                    change_amount=spike['change'],
                    timeframe='1h'
                )

            for spike in spikes.get('put_spikes', [])[:3]:
                self.notifier.alert_oi_spike(
                    strike=spike['strike'],
                    option_type='put',
                    change_percent=spike['change_percent'],
                    change_amount=spike['change'],
                    timeframe='1h'
                )

        # Flow Reversal
        reversal = flow_analysis.get('flow_reversal')
        if reversal and reversal.get('reversal_detected'):
            self.notifier.alert_flow_reversal(
                previous_direction=reversal['previous_direction'],
                current_direction=reversal['current_direction'],
                magnitude=reversal['magnitude']
            )

    def _check_special_conditions(self, oi_analysis: Dict, flow_analysis: Dict,
                                  current_price: float):
        """Check for special conditions and send alerts"""
        # Max Pain Proximity
        if oi_analysis['max_pain_analysis']:
            mp = oi_analysis['max_pain_analysis']
            if abs(mp['distance_percent']) < settings.MAX_PAIN_PROXIMITY_PERCENT:
                self.notifier.alert_max_pain_proximity(
                    current_price=current_price,
                    max_pain=mp['max_pain_strike'],
                    distance_percent=mp['distance_percent']
                )

        # Gamma Squeeze Setup
        spikes = flow_analysis.get('spikes_1h')
        if spikes and spikes.get('call_spikes'):
            for spike in spikes['call_spikes']:
                distance_pct = abs((spike['strike'] - current_price) / current_price * 100)
                if distance_pct < 2 and spike['change'] > 5000:
                    self.notifier.alert_gamma_squeeze_setup(
                        strike=spike['strike'],
                        oi_amount=spike['change'],
                        distance_percent=distance_pct
                    )
                    break  # Only alert once

    # ========================================================================
    # SCHEDULER
    # ========================================================================

    def start(self):
        """Start the automated trading system"""
        print("\n" + "="*70)
        print("STARTING BITCOIN OI TRADER")
        print("="*70)
        print(f"Fetch Interval: {settings.OI_FETCH_INTERVAL} minutes")
        print(f"Analysis Interval: {settings.ANALYSIS_INTERVAL} minutes")
        print(f"Trading Mode: {'AUTO' if settings.AUTO_TRADE else 'MANUAL (Signals Only)'}")
        print("="*70 + "\n")

        self.running = True

        # Run initial cycle immediately
        print("Running initial analysis cycle...\n")
        self.run_analysis_cycle()

        # Schedule recurring cycles
        schedule.every(settings.ANALYSIS_INTERVAL).minutes.do(self.run_analysis_cycle)

        # Database cleanup (daily)
        schedule.every().day.at("00:00").do(self._cleanup_old_data)

        # Main loop
        print("\n[OK] System is now running. Press Ctrl+C to stop.\n")

        try:
            while self.running:
                schedule.run_pending()
                time.sleep(1)

        except KeyboardInterrupt:
            print("\n\nReceived stop signal...")
            self.stop()

    def stop(self):
        """Stop the system gracefully"""
        print("\n" + "="*70)
        print("STOPPING BITCOIN OI TRADER")
        print("="*70 + "\n")

        self.running = False

        # Close database connections
        self.db.close()
        self.oi_fetcher.close()

        print("[OK] System stopped gracefully\n")

    def _cleanup_old_data(self):
        """Clean up old database entries"""
        print("\n=== Running Database Cleanup ===")
        self.db.cleanup_old_data()
        stats = self.db.get_database_stats()
        print(f"Database size: {stats.get('db_size_mb', 0):.2f} MB")
        print(f"Total snapshots: {stats.get('oi_snapshots_count', 0):,}\n")

    # ========================================================================
    # MANUAL OPERATIONS
    # ========================================================================

    def run_once(self):
        """Run a single analysis cycle (for testing)"""
        print("Running single analysis cycle...\n")
        self.run_analysis_cycle()

    def generate_report(self):
        """Generate and print summary report"""
        report = self.notifier.generate_summary_report()
        print(report)

        # Save to file
        with open("logs/report.txt", "w") as f:
            f.write(report)

        print("Report saved to logs/report.txt")

    def get_current_status(self):
        """Get current system status"""
        print("\n" + "="*70)
        print("SYSTEM STATUS")
        print("="*70 + "\n")

        # Database stats
        stats = self.db.get_database_stats()
        print("DATABASE:")
        print(f"  Size: {stats.get('db_size_mb', 0):.2f} MB")
        print(f"  OI Snapshots: {stats.get('oi_snapshots_count', 0):,}")
        print(f"  Signals: {stats.get('signals_count', 0):,}")
        print(f"  Alerts: {stats.get('alerts_count', 0):,}")

        # Recent activity
        print("\nRECENT ACTIVITY:")
        metrics = self.db.get_latest_metrics()
        if metrics:
            print(f"  Last Update: {metrics['timestamp']}")
            print(f"  BTC Price: ${metrics['underlying_price']:,.2f}")
            print(f"  P/C Ratio: {metrics['put_call_ratio']:.2f}")

        # Recent signals
        signals = self.db.get_recent_signals(3)
        if signals:
            print("\n  Last 3 Signals:")
            for s in signals:
                print(f"    {s['timestamp']} - {s['signal_type']} ({s['confidence']}%)")

        print("\n" + "="*70 + "\n")


# ============================================================================
# COMMAND LINE INTERFACE
# ============================================================================
def main():
    """Main entry point with CLI"""
    import argparse

    parser = argparse.ArgumentParser(description="Bitcoin OI Trader")
    parser.add_argument('--mode', choices=['run', 'once', 'status', 'report'],
                       default='run',
                       help='Operation mode (default: run)')

    args = parser.parse_args()

    # Create trader instance
    trader = BitcoinOITrader()

    if args.mode == 'run':
        # Start continuous operation
        trader.start()

    elif args.mode == 'once':
        # Run single cycle
        trader.run_once()

    elif args.mode == 'status':
        # Show status
        trader.get_current_status()

    elif args.mode == 'report':
        # Generate report
        trader.generate_report()


if __name__ == "__main__":
    main()
