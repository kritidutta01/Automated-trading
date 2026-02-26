"""
Visualization utilities for OI data
"""
import sys
import os
from typing import Dict, List

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from data.database import OIDatabase


class OIVisualizer:
    """Create visualizations of OI data"""

    def __init__(self, db: OIDatabase = None):
        """Initialize visualizer"""
        self.db = db or OIDatabase()

    def print_oi_heatmap(self, expiry_date: str = None):
        """
        Print ASCII heatmap of OI distribution

        Shows call and put OI at each strike level
        """
        try:
            snapshot = self.db.get_latest_oi_snapshot(expiry_date)
            if not snapshot:
                print("No OI data available")
                return

            # Sort by strike
            snapshot = sorted(snapshot, key=lambda x: x['strike_price'])

            current_price = snapshot[0]['underlying_price']

            print("\n" + "="*80)
            print("OI HEATMAP")
            print("="*80)
            print(f"Current Price: ${current_price:,.2f}\n")

            # Find max OI for scaling
            max_call_oi = max(s['call_oi'] for s in snapshot)
            max_put_oi = max(s['put_oi'] for s in snapshot)
            max_oi = max(max_call_oi, max_put_oi)

            print(f"{'Strike':<10} {'Puts':<30} {'|'} {'Calls':<30}")
            print("-" * 80)

            for row in snapshot:
                strike = row['strike_price']
                call_oi = row['call_oi']
                put_oi = row['put_oi']

                # Scale to bar width
                call_bar_width = int((call_oi / max_oi) * 25) if max_oi > 0 else 0
                put_bar_width = int((put_oi / max_oi) * 25) if max_oi > 0 else 0

                # Create bars
                put_bar = '█' * put_bar_width
                call_bar = '█' * call_bar_width

                # Mark ATM strike
                strike_str = f"${strike:,.0f}"
                if abs(strike - current_price) < (current_price * 0.01):  # Within 1%
                    strike_str += " *"

                # Print row
                print(f"{strike_str:<10} {put_bar:<25} {put_oi:>5,.0f} | {call_oi:<5,.0f} {call_bar:<25}")

            print("\n* = Current price level")
            print("="*80 + "\n")

        except Exception as e:
            print(f"Error creating heatmap: {e}")

    def print_flow_chart(self, timeframe: str = '1h'):
        """
        Print flow direction chart across strikes
        """
        try:
            changes = self.db.get_oi_changes(timeframe, limit=500)
            if not changes:
                print("No OI change data available")
                return

            # Get latest timestamp
            latest_time = max(c['timestamp'] for c in changes)
            latest_changes = [c for c in changes if c['timestamp'] == latest_time]

            # Sort by strike
            latest_changes = sorted(latest_changes, key=lambda x: x['strike_price'])

            print("\n" + "="*80)
            print(f"OI FLOW CHART ({timeframe})")
            print("="*80)
            print(f"Timestamp: {latest_time}\n")

            print(f"{'Strike':<10} {'Call Flow':<30} {'Put Flow':<30}")
            print("-" * 80)

            for change in latest_changes:
                strike = change['strike_price']
                call_change = change['call_oi_change']
                put_change = change['put_oi_change']

                # Create flow indicators
                call_indicator = self._flow_indicator(call_change)
                put_indicator = self._flow_indicator(put_change)

                print(f"${strike:,.0f:<10} {call_indicator:<30} {put_indicator:<30}")

            print("\n" + "="*80 + "\n")

        except Exception as e:
            print(f"Error creating flow chart: {e}")

    def _flow_indicator(self, change: float) -> str:
        """Create ASCII flow indicator"""
        if change > 1000:
            return f">>>>> +{change:,.0f} (Strong increase)"
        elif change > 500:
            return f">>> +{change:,.0f} (Increase)"
        elif change > 0:
            return f"> +{change:,.0f} (Small increase)"
        elif change > -500:
            return f"< {change:,.0f} (Small decrease)"
        elif change > -1000:
            return f"<<< {change:,.0f} (Decrease)"
        else:
            return f"<<<<< {change:,.0f} (Strong decrease)"

    def print_key_levels(self):
        """Print key support/resistance levels based on OI"""
        try:
            snapshot = self.db.get_latest_oi_snapshot()
            if not snapshot:
                print("No OI data available")
                return

            current_price = snapshot[0]['underlying_price']

            # Separate strikes above and below
            above = [s for s in snapshot if s['strike_price'] > current_price]
            below = [s for s in snapshot if s['strike_price'] < current_price]

            # Top resistance (call OI above)
            resistance = sorted(above, key=lambda x: x['call_oi'], reverse=True)[:5]

            # Top support (put OI below)
            support = sorted(below, key=lambda x: x['put_oi'], reverse=True)[:5]

            print("\n" + "="*70)
            print("KEY OI LEVELS")
            print("="*70)
            print(f"Current Price: ${current_price:,.2f}\n")

            print("RESISTANCE LEVELS (High Call OI Above):")
            print("-" * 70)
            for i, s in enumerate(resistance, 1):
                distance = ((s['strike_price'] - current_price) / current_price) * 100
                print(f"{i}. ${s['strike_price']:,.0f} (+{distance:.1f}%) - "
                      f"{s['call_oi']:,.0f} call OI")

            print("\nSUPPORT LEVELS (High Put OI Below):")
            print("-" * 70)
            for i, s in enumerate(support, 1):
                distance = ((current_price - s['strike_price']) / current_price) * 100
                print(f"{i}. ${s['strike_price']:,.0f} (-{distance:.1f}%) - "
                      f"{s['put_oi']:,.0f} put OI")

            print("\n" + "="*70 + "\n")

        except Exception as e:
            print(f"Error printing key levels: {e}")


# ============================================================================
# USAGE EXAMPLE
# ============================================================================
if __name__ == "__main__":
    """Test visualizations"""
    viz = OIVisualizer()

    print("Creating visualizations...\n")

    # OI Heatmap
    viz.print_oi_heatmap()

    # Flow Chart
    viz.print_flow_chart('1h')

    # Key Levels
    viz.print_key_levels()
