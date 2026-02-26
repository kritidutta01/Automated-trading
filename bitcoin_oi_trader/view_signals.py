"""
View and Export Trading Signals
"""
import sys
import os
from datetime import datetime, timedelta
import json

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from data.database import OIDatabase


def view_signals(limit=20):
    """View recent signals in formatted table"""
    db = OIDatabase()
    signals = db.get_recent_signals(limit)

    if not signals:
        print("No signals found in database.")
        return

    print("\n" + "="*120)
    print("TRADING SIGNALS HISTORY")
    print("="*120)
    print(f"{'Time':<20} {'Signal':<8} {'Conf':<6} {'Entry':<12} {'Target':<12} {'Stop':<12} {'R/R':<6}")
    print("-"*120)

    for sig in signals:
        timestamp = sig['timestamp']
        signal_type = sig['signal_type']
        confidence = sig['confidence']
        entry = sig.get('entry_price', 0)
        target = sig.get('target_price', 0)
        stop = sig.get('stop_loss', 0)

        # Calculate R/R
        if entry and target and stop:
            risk = abs(entry - stop)
            reward = abs(target - entry)
            rr = reward / risk if risk > 0 else 0
        else:
            rr = 0

        print(f"{timestamp:<20} {signal_type:<8} {confidence:<6}% ${entry:>10,.2f} ${target:>10,.2f} ${stop:>10,.2f} {rr:>5.2f}")

    print("="*120 + "\n")


def view_signal_details(limit=5):
    """View detailed signal information"""
    db = OIDatabase()
    signals = db.get_recent_signals(limit)

    if not signals:
        print("No signals found.")
        return

    for i, sig in enumerate(signals, 1):
        print("\n" + "="*80)
        print(f"SIGNAL #{i}")
        print("="*80)
        print(f"Time:       {sig['timestamp']}")
        print(f"Signal:     {sig['signal_type']}")
        print(f"Confidence: {sig['confidence']}%")
        print(f"Entry:      ${sig.get('entry_price', 0):,.2f}")
        print(f"Target:     ${sig.get('target_price', 0):,.2f}")
        print(f"Stop Loss:  ${sig.get('stop_loss', 0):,.2f}")

        if sig.get('reason'):
            print(f"\nReason:\n{sig['reason']}")

        if sig.get('metrics'):
            print(f"\nMetrics:")
            for key, value in sig['metrics'].items():
                print(f"  {key}: {value}")

        print("="*80)


def export_signals_to_csv(filename="signals_export.csv", days=7):
    """Export signals to CSV file"""
    db = OIDatabase()

    # Get signals from last N days
    cutoff = datetime.now() - timedelta(days=days)

    # Query database
    db.cursor.execute("""
        SELECT timestamp, signal_type, confidence, entry_price,
               target_price, stop_loss, reason, status
        FROM signals
        WHERE timestamp >= ?
        ORDER BY timestamp DESC
    """, (cutoff,))

    signals = db.cursor.fetchall()

    if not signals:
        print(f"No signals found in last {days} days.")
        return

    # Write to CSV
    with open(filename, 'w') as f:
        # Header
        f.write("Timestamp,Signal,Confidence,Entry,Target,Stop,R/R,Status,Reason\n")

        # Data rows
        for sig in signals:
            timestamp = sig[0]
            signal_type = sig[1]
            confidence = sig[2]
            entry = sig[3] or 0
            target = sig[4] or 0
            stop = sig[5] or 0
            reason = (sig[6] or "").replace("\n", " | ")
            status = sig[7]

            # Calculate R/R
            risk = abs(entry - stop) if entry and stop else 0
            reward = abs(target - entry) if target and entry else 0
            rr = reward / risk if risk > 0 else 0

            f.write(f"{timestamp},{signal_type},{confidence},{entry:.2f},{target:.2f},{stop:.2f},{rr:.2f},{status},{reason}\n")

    print(f"\n[OK] Exported {len(signals)} signals to {filename}")
    print(f"     Signals from last {days} days\n")


def export_signals_to_json(filename="signals_export.json", days=7):
    """Export signals to JSON file"""
    db = OIDatabase()

    cutoff = datetime.now() - timedelta(days=days)

    db.cursor.execute("""
        SELECT timestamp, signal_type, confidence, entry_price,
               target_price, stop_loss, reason, metrics, status
        FROM signals
        WHERE timestamp >= ?
        ORDER BY timestamp DESC
    """, (cutoff,))

    signals = []
    for row in db.cursor.fetchall():
        sig = {
            'timestamp': row[0],
            'signal': row[1],
            'confidence': row[2],
            'entry_price': row[3],
            'target_price': row[4],
            'stop_loss': row[5],
            'reason': row[6],
            'metrics': json.loads(row[7]) if row[7] else None,
            'status': row[8]
        }
        signals.append(sig)

    with open(filename, 'w') as f:
        json.dump(signals, f, indent=2)

    print(f"\n[OK] Exported {len(signals)} signals to {filename}")
    print(f"     Signals from last {days} days\n")


def signal_statistics():
    """Show signal statistics"""
    db = OIDatabase()

    print("\n" + "="*80)
    print("SIGNAL STATISTICS")
    print("="*80)

    # Total signals
    db.cursor.execute("SELECT COUNT(*) FROM signals")
    total = db.cursor.fetchone()[0]
    print(f"\nTotal Signals: {total}")

    # By type
    db.cursor.execute("""
        SELECT signal_type, COUNT(*)
        FROM signals
        GROUP BY signal_type
    """)
    print("\nBy Signal Type:")
    for row in db.cursor.fetchall():
        print(f"  {row[0]}: {row[1]}")

    # Average confidence
    db.cursor.execute("SELECT AVG(confidence) FROM signals")
    avg_conf = db.cursor.fetchone()[0] or 0
    print(f"\nAverage Confidence: {avg_conf:.1f}%")

    # High confidence signals (>75%)
    db.cursor.execute("SELECT COUNT(*) FROM signals WHERE confidence >= 75")
    high_conf = db.cursor.fetchone()[0]
    print(f"High Confidence (>=75%): {high_conf}")

    # Recent signals (last 24h)
    cutoff = datetime.now() - timedelta(hours=24)
    db.cursor.execute("SELECT COUNT(*) FROM signals WHERE timestamp >= ?", (cutoff,))
    recent = db.cursor.fetchone()[0]
    print(f"Last 24 Hours: {recent}")

    print("="*80 + "\n")


def main():
    """Main menu"""
    import argparse

    parser = argparse.ArgumentParser(description="View and export trading signals")
    parser.add_argument('--action', '-a',
                       choices=['view', 'details', 'csv', 'json', 'stats'],
                       default='view',
                       help='Action to perform')
    parser.add_argument('--limit', '-l', type=int, default=20,
                       help='Number of signals to show (default: 20)')
    parser.add_argument('--days', '-d', type=int, default=7,
                       help='Days to export (default: 7)')
    parser.add_argument('--output', '-o', type=str,
                       help='Output filename')

    args = parser.parse_args()

    if args.action == 'view':
        view_signals(args.limit)

    elif args.action == 'details':
        view_signal_details(args.limit)

    elif args.action == 'csv':
        filename = args.output or f"signals_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        export_signals_to_csv(filename, args.days)

    elif args.action == 'json':
        filename = args.output or f"signals_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        export_signals_to_json(filename, args.days)

    elif args.action == 'stats':
        signal_statistics()


if __name__ == "__main__":
    main()
