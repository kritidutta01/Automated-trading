"""
Backtest Signal Generator

Analyzes historical OI data to see what signals would have been generated.
Use this to validate the system against past price movements.
"""
import sys
import os
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Tuple

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from data.database import OIDatabase
from data.api_client import ExchangeClient
from analysis.oi_analyzer import OIAnalyzer
from strategy.signal_generator import SignalGenerator


def get_historical_snapshots(db: OIDatabase) -> List[Tuple[str, Dict]]:
    """Get all historical OI snapshots grouped by timestamp"""
    db.cursor.execute('''
        SELECT DISTINCT timestamp
        FROM oi_snapshots
        ORDER BY timestamp ASC
    ''')
    timestamps = [row[0] for row in db.cursor.fetchall()]

    snapshots = []
    for ts in timestamps:
        db.cursor.execute('''
            SELECT strike_price, call_oi, put_oi, underlying_price
            FROM oi_snapshots
            WHERE timestamp = ?
        ''', (ts,))

        oi_data = {}
        underlying_price = None
        for row in db.cursor.fetchall():
            strike = row[0]
            oi_data[strike] = {
                'call_oi': row[1],
                'put_oi': row[2],
                'underlying_price': row[3]
            }
            if row[3]:
                underlying_price = row[3]

        if oi_data:
            snapshots.append((ts, oi_data, underlying_price))

    return snapshots


def calculate_oi_change(old_data: Dict, new_data: Dict) -> Dict:
    """Calculate OI changes between two snapshots"""
    changes = {
        'call_oi_change': 0,
        'put_oi_change': 0,
        'net_change': 0,
        'strike_changes': []
    }

    all_strikes = set(old_data.keys()) | set(new_data.keys())

    for strike in all_strikes:
        old_call = old_data.get(strike, {}).get('call_oi', 0) or 0
        old_put = old_data.get(strike, {}).get('put_oi', 0) or 0
        new_call = new_data.get(strike, {}).get('call_oi', 0) or 0
        new_put = new_data.get(strike, {}).get('put_oi', 0) or 0

        call_change = new_call - old_call
        put_change = new_put - old_put

        changes['call_oi_change'] += call_change
        changes['put_oi_change'] += put_change

        if abs(call_change) > 100 or abs(put_change) > 100:
            changes['strike_changes'].append({
                'strike': strike,
                'call_change': call_change,
                'put_change': put_change
            })

    changes['net_change'] = changes['call_oi_change'] - changes['put_oi_change']

    # Sort by magnitude
    changes['strike_changes'].sort(key=lambda x: abs(x['call_change']) + abs(x['put_change']), reverse=True)

    return changes


def analyze_flow_direction(changes: Dict) -> str:
    """Determine flow direction from OI changes"""
    net = changes['net_change']
    call_change = changes['call_oi_change']
    put_change = changes['put_oi_change']

    if call_change > 500 and call_change > put_change * 1.5:
        return "BULLISH (strong call buying)"
    elif call_change > 100 and call_change > put_change:
        return "BULLISH (moderate)"
    elif put_change > 500 and put_change > call_change * 1.5:
        return "BEARISH (strong put buying)"
    elif put_change > 100 and put_change > call_change:
        return "BEARISH (moderate)"
    else:
        return "NEUTRAL"


def backtest_historical():
    """Run backtest on historical data"""
    print("=" * 80)
    print("BACKTEST: HISTORICAL OI ANALYSIS")
    print("=" * 80)

    db = OIDatabase()
    snapshots = get_historical_snapshots(db)

    if len(snapshots) < 2:
        print("\n[!] Not enough historical data for backtest")
        print("    Need at least 2 snapshots. Run 'python main.py --mode run' to collect data.")
        return

    print(f"\nFound {len(snapshots)} historical snapshots")
    print("-" * 80)

    # Analyze changes between consecutive snapshots
    for i in range(1, len(snapshots)):
        old_ts, old_data, old_price = snapshots[i-1]
        new_ts, new_data, new_price = snapshots[i]

        # Calculate time difference
        try:
            old_dt = datetime.fromisoformat(old_ts)
            new_dt = datetime.fromisoformat(new_ts)
            time_diff = new_dt - old_dt
            time_diff_mins = time_diff.total_seconds() / 60
        except:
            time_diff_mins = 0

        changes = calculate_oi_change(old_data, new_data)
        flow = analyze_flow_direction(changes)

        price_change = 0
        price_change_pct = 0
        if old_price and new_price:
            price_change = new_price - old_price
            price_change_pct = (price_change / old_price) * 100

        print(f"\n[{i}] {old_ts[:19]} -> {new_ts[:19]} ({time_diff_mins:.0f} mins)")
        print(f"    Price: ${old_price or 0:,.2f} -> ${new_price or 0:,.2f} ({price_change_pct:+.2f}%)")
        print(f"    Call OI Change: {changes['call_oi_change']:+,.0f}")
        print(f"    Put OI Change:  {changes['put_oi_change']:+,.0f}")
        print(f"    Net Change:     {changes['net_change']:+,.0f}")
        print(f"    Flow Signal:    {flow}")

        # Show significant strike changes
        if changes['strike_changes'][:3]:
            print(f"    Top Strike Changes:")
            for sc in changes['strike_changes'][:3]:
                print(f"      ${sc['strike']:,.0f}: Call {sc['call_change']:+,.0f}, Put {sc['put_change']:+,.0f}")

        # Generate signal recommendation
        if "BULLISH" in flow and price_change < 0:
            print(f"    >>> SIGNAL: Potential LONG (bullish OI + price dip)")
        elif "BEARISH" in flow and price_change > 0:
            print(f"    >>> SIGNAL: Potential SHORT (bearish OI + price rise)")
        elif "BULLISH" in flow:
            print(f"    >>> SIGNAL: LONG bias confirmed by OI flow")
        elif "BEARISH" in flow:
            print(f"    >>> SIGNAL: SHORT bias confirmed by OI flow")

    print("\n" + "=" * 80)


def fetch_and_compare_live():
    """Fetch current OI and compare with most recent historical"""
    print("\n" + "=" * 80)
    print("LIVE COMPARISON: Current OI vs Last Snapshot")
    print("=" * 80)

    db = OIDatabase()
    client = ExchangeClient()

    # Get last historical snapshot
    db.cursor.execute('''
        SELECT DISTINCT timestamp
        FROM oi_snapshots
        ORDER BY timestamp DESC
        LIMIT 1
    ''')
    result = db.cursor.fetchone()

    if not result:
        print("\n[!] No historical data found")
        return

    last_ts = result[0]
    print(f"\nLast snapshot: {last_ts}")

    # Get historical data
    db.cursor.execute('''
        SELECT strike_price, call_oi, put_oi, underlying_price
        FROM oi_snapshots
        WHERE timestamp = ?
    ''', (last_ts,))

    old_data = {}
    old_price = None
    for row in db.cursor.fetchall():
        old_data[row[0]] = {'call_oi': row[1], 'put_oi': row[2]}
        if row[3]:
            old_price = row[3]

    # Fetch current data
    print("\nFetching current OI data...")
    expiry = client.get_next_expiry_date('daily')
    current_oi = client.fetch_all_oi_for_expiry(expiry)
    current_price = client.get_current_price()

    if not current_oi:
        print("[!] Could not fetch current OI data")
        return

    # Convert to comparable format
    new_data = {}
    for strike, data in current_oi.items():
        new_data[strike] = {
            'call_oi': data.get('call_oi', 0),
            'put_oi': data.get('put_oi', 0)
        }

    # Calculate changes
    changes = calculate_oi_change(old_data, new_data)
    flow = analyze_flow_direction(changes)

    price_change = 0
    price_change_pct = 0
    if old_price and current_price:
        price_change = current_price - old_price
        price_change_pct = (price_change / old_price) * 100

    print(f"\n" + "-" * 80)
    print(f"ANALYSIS RESULTS")
    print("-" * 80)
    print(f"Time Period: {last_ts[:19]} -> NOW")
    print(f"Price: ${old_price or 0:,.2f} -> ${current_price or 0:,.2f} ({price_change_pct:+.2f}%)")
    print(f"\nOI Changes:")
    print(f"  Call OI Change: {changes['call_oi_change']:+,.0f} contracts")
    print(f"  Put OI Change:  {changes['put_oi_change']:+,.0f} contracts")
    print(f"  Net Change:     {changes['net_change']:+,.0f} contracts")
    print(f"\nFlow Direction: {flow}")

    # Top strike changes
    if changes['strike_changes']:
        print(f"\nSignificant Strike Changes:")
        for sc in changes['strike_changes'][:5]:
            direction = ""
            if sc['call_change'] > 100:
                direction = "[CALL BUYING]"
            elif sc['call_change'] < -100:
                direction = "[CALL SELLING]"
            elif sc['put_change'] > 100:
                direction = "[PUT BUYING]"
            elif sc['put_change'] < -100:
                direction = "[PUT SELLING]"
            print(f"  ${sc['strike']:,.0f}: Call {sc['call_change']:+,.0f}, Put {sc['put_change']:+,.0f} {direction}")

    # Trading Signal
    print("\n" + "=" * 80)
    print("TRADING SIGNAL")
    print("=" * 80)

    if "BULLISH" in flow:
        if price_change < -500:
            print(">>> STRONG LONG SIGNAL")
            print("    Reason: Bullish OI flow + significant price drop")
            print("    Action: Consider LONG entry on support")
        elif price_change < 0:
            print(">>> MODERATE LONG SIGNAL")
            print("    Reason: Bullish OI flow + minor price dip")
            print("    Action: Look for LONG entry")
        else:
            print(">>> LONG BIAS")
            print("    Reason: OI flow confirms upward momentum")
    elif "BEARISH" in flow:
        if price_change > 500:
            print(">>> STRONG SHORT SIGNAL")
            print("    Reason: Bearish OI flow + significant price rise")
            print("    Action: Consider SHORT entry on resistance")
        elif price_change > 0:
            print(">>> MODERATE SHORT SIGNAL")
            print("    Reason: Bearish OI flow + minor price rise")
            print("    Action: Look for SHORT entry")
        else:
            print(">>> SHORT BIAS")
            print("    Reason: OI flow confirms downward momentum")
    else:
        print(">>> NEUTRAL")
        print("    Reason: No clear OI flow direction")
        print("    Action: Wait for clearer signal")

    print("=" * 80)


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Backtest OI signals")
    parser.add_argument('--mode', choices=['historical', 'live', 'both'],
                       default='both', help='Analysis mode')

    args = parser.parse_args()

    if args.mode in ['historical', 'both']:
        backtest_historical()

    if args.mode in ['live', 'both']:
        fetch_and_compare_live()


if __name__ == "__main__":
    main()
