"""
Deribit OI Snapshot Collector
==============================
Fetches live BTC options OI from Deribit's free public API and writes
each snapshot into the OI SQLite database (oi_gravity.db).

Designed to run every 5 minutes via Windows Task Scheduler (or cron).
After 30 days you will have ~8,600 snapshots of real historical options OI
that the OI Gravity strategy uses for backtesting.

Usage:
    # Single collection (use with Task Scheduler):
    python collect_oi_snapshots.py --once

    # Run continuously in a terminal (for testing):
    python collect_oi_snapshots.py --loop

    # Custom database path:
    python collect_oi_snapshots.py --once --db my_oi.db

    # Show database stats:
    python collect_oi_snapshots.py --stats

    # Delete data older than 90 days (keep DB small):
    python collect_oi_snapshots.py --prune 90

Windows Task Scheduler setup (5-minute interval):
    Already configured as "OI_Gravity_Snapshot_Collector".
    If you need to reconfigure manually:
      Action:  D:\\python\\python.exe "d:\\Claude code\\bitcoin_OI\\collect_oi_snapshots.py" --once
      Trigger: Daily, repeat every 5 minutes indefinitely
      Working: d:\\Claude code\\bitcoin_OI
"""

import argparse
import logging
import sys
import time
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("oi_collector.log", mode="a"),
    ]
)
logger = logging.getLogger(__name__)


def get_spot_price(session) -> float:
    """Fetch current BTC spot price from Binance."""
    try:
        resp = session.get(
            "https://fapi.binance.com/fapi/v1/ticker/price",
            params={"symbol": "BTCUSDT"}, timeout=10
        )
        return float(resp.json().get("price", 0))
    except Exception:
        return 0.0


def collect_once(db_path: str = "oi_gravity.db") -> bool:
    """Fetch one Deribit OI snapshot and insert it into the database."""
    try:
        import yaml
        config = yaml.safe_load(Path("config.yaml").read_text()) if Path("config.yaml").exists() else {}
    except Exception:
        config = {}

    from data_fetcher import DataFetcher
    from oi_database import OIDatabase

    fetcher = DataFetcher(config)
    db = OIDatabase(db_path)

    # Get spot price
    spot = get_spot_price(fetcher.session)

    # Fetch live Deribit options OI
    oi_df = fetcher.fetch_deribit_options_oi_live(spot)
    if oi_df.empty:
        logger.warning("No OI data returned from Deribit — skipping this collection")
        return False

    import pandas as pd
    ts = pd.Timestamp.now("UTC")
    rows_inserted = db.insert_snapshot(oi_df, spot_price=spot, snapshot_ts=ts)

    logger.info(
        f"Collected: {rows_inserted} strikes | "
        f"spot=${spot:,.0f} | "
        f"ts={ts.strftime('%Y-%m-%d %H:%M:%S')} UTC | "
        f"db={db_path}"
    )
    return True


def show_stats(db_path: str = "oi_gravity.db"):
    """Print database statistics."""
    from oi_database import OIDatabase
    db = OIDatabase(db_path)
    s = db.stats()
    print(f"\nDatabase: {db_path}")
    print(f"  Snapshots:  {s.get('n_snapshots', 0):,}")
    print(f"  Total rows: {s.get('n_rows', 0):,}")
    print(f"  Oldest:     {s.get('oldest', 'n/a')}")
    print(f"  Newest:     {s.get('newest', 'n/a')}")
    print(f"  File size:  {s.get('db_size_mb', 0):.2f} MB")
    days = s.get('n_snapshots', 0) / (24 * 60 / 5)  # 5-min intervals
    print(f"  Coverage:   ~{days:.1f} days at 5-min interval\n")


def prune_old(days: int, db_path: str = "oi_gravity.db"):
    """Delete snapshots older than N days."""
    import pandas as pd
    from oi_database import OIDatabase
    cutoff = (pd.Timestamp.now("UTC") - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
    db = OIDatabase(db_path)
    deleted = db.delete_before(cutoff)
    print(f"Pruned {deleted} rows older than {days} days ({cutoff})")


def run_loop(interval_minutes: int = 5, db_path: str = "oi_gravity.db"):
    """Run continuous collection (for testing; prefer Task Scheduler for production)."""
    logger.info(f"Starting continuous collection every {interval_minutes} min → {db_path}")
    logger.info("Press Ctrl+C to stop.")
    count = 0
    while True:
        success = collect_once(db_path)
        if success:
            count += 1
        logger.info(f"Next collection in {interval_minutes} minutes (session total: {count})")
        time.sleep(interval_minutes * 60)


def main():
    parser = argparse.ArgumentParser(
        description="Collect Deribit BTC options OI into SQLite database"
    )
    parser.add_argument("--once",  action="store_true",
                        help="Collect one snapshot and exit (use with Task Scheduler)")
    parser.add_argument("--loop",  action="store_true",
                        help="Run continuously (for testing)")
    parser.add_argument("--stats", action="store_true",
                        help="Show database statistics and exit")
    parser.add_argument("--prune", type=int, metavar="DAYS",
                        help="Delete snapshots older than N days")
    parser.add_argument("--db", default="oi_gravity.db",
                        help="Database file path (default: oi_gravity.db)")
    parser.add_argument("--interval", type=int, default=5,
                        help="Interval in minutes for --loop mode (default: 5)")
    args = parser.parse_args()

    if args.stats:
        show_stats(args.db)
    elif args.prune is not None:
        prune_old(args.prune, args.db)
    elif args.once:
        success = collect_once(args.db)
        sys.exit(0 if success else 1)
    elif args.loop:
        try:
            run_loop(args.interval, args.db)
        except KeyboardInterrupt:
            logger.info("Collector stopped.")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
