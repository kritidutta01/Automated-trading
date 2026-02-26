"""
Track signal performance
"""
import sys
import os
from datetime import datetime

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from data.database import OIDatabase


def mark_signal_outcome(signal_id, outcome, actual_exit_price=None, notes=""):
    """
    Mark the outcome of a signal

    Args:
        signal_id: ID of the signal
        outcome: 'win', 'loss', 'breakeven', 'skipped'
        actual_exit_price: Price where you exited
        notes: Any notes about the trade
    """
    db = OIDatabase()

    # Update signal status
    db.cursor.execute("""
        UPDATE signals
        SET status = ?,
            reason = reason || '\n\nOutcome: ' || ? || ' | Exit: ' || ? || ' | Notes: ' || ?
        WHERE id = ?
    """, (outcome, outcome, actual_exit_price or 'N/A', notes, signal_id))

    db.conn.commit()
    print(f"[OK] Signal #{signal_id} marked as {outcome}")


def performance_report():
    """Generate performance report"""
    db = OIDatabase()

    print("\n" + "="*80)
    print("SIGNAL PERFORMANCE REPORT")
    print("="*80)

    # Get all signals with outcomes
    db.cursor.execute("""
        SELECT COUNT(*), status
        FROM signals
        WHERE status IN ('win', 'loss', 'breakeven')
        GROUP BY status
    """)

    results = dict(db.cursor.fetchall())

    wins = results.get('win', 0)
    losses = results.get('loss', 0)
    breakeven = results.get('breakeven', 0)
    total = wins + losses + breakeven

    print(f"\nTotal Tracked Trades: {total}")
    print(f"Wins: {wins}")
    print(f"Losses: {losses}")
    print(f"Breakeven: {breakeven}")

    if total > 0:
        win_rate = (wins / total) * 100
        print(f"\nWin Rate: {win_rate:.1f}%")

    # Performance by confidence level
    print("\n" + "-"*80)
    print("Performance by Confidence Level:")
    print("-"*80)

    for conf_range in [(80, 100), (70, 79), (60, 69)]:
        db.cursor.execute("""
            SELECT COUNT(*)
            FROM signals
            WHERE confidence >= ? AND confidence <= ?
            AND status = 'win'
        """, conf_range)

        range_wins = db.cursor.fetchone()[0]

        db.cursor.execute("""
            SELECT COUNT(*)
            FROM signals
            WHERE confidence >= ? AND confidence <= ?
            AND status IN ('win', 'loss', 'breakeven')
        """, conf_range)

        range_total = db.cursor.fetchone()[0]

        if range_total > 0:
            range_wr = (range_wins / range_total) * 100
            print(f"  {conf_range[0]}-{conf_range[1]}%: {range_wins}/{range_total} ({range_wr:.1f}% WR)")

    print("="*80 + "\n")


# Example usage
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Track signal performance")
    parser.add_argument('--mark', type=int, help='Signal ID to mark')
    parser.add_argument('--outcome', choices=['win', 'loss', 'breakeven', 'skipped'],
                       help='Trade outcome')
    parser.add_argument('--exit', type=float, help='Exit price')
    parser.add_argument('--notes', type=str, default='', help='Trade notes')
    parser.add_argument('--report', action='store_true', help='Show performance report')

    args = parser.parse_args()

    if args.report:
        performance_report()
    elif args.mark and args.outcome:
        mark_signal_outcome(args.mark, args.outcome, args.exit, args.notes)
    else:
        parser.print_help()
