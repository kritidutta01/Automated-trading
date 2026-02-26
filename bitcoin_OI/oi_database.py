"""
OI Database - SQLite storage for Deribit BTC options OI snapshots.

Schema:
    oi_snapshots(snapshot_ts, spot_price, strike, call_oi, put_oi, total_oi)

Designed for fast time-range queries: load all strikes for a given
window of time to feed the OI Gravity strategy's backtest engine.
"""

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = "oi_gravity.db"


class OIDatabase:
    """SQLite-backed store for real-time Deribit BTC options OI snapshots."""

    DDL = """
    CREATE TABLE IF NOT EXISTS oi_snapshots (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        snapshot_ts  TEXT    NOT NULL,        -- ISO-8601 UTC
        spot_price   REAL    NOT NULL,
        strike       REAL    NOT NULL,
        call_oi      REAL    NOT NULL DEFAULT 0,
        put_oi       REAL    NOT NULL DEFAULT 0,
        total_oi     REAL    NOT NULL DEFAULT 0
    );

    CREATE INDEX IF NOT EXISTS idx_ts    ON oi_snapshots(snapshot_ts);
    CREATE INDEX IF NOT EXISTS idx_ts_st ON oi_snapshots(snapshot_ts, strike);
    """

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)
        self._init_db()

    def _init_db(self):
        """Create tables and indexes if they don't exist."""
        with self._conn() as conn:
            conn.executescript(self.DDL)
        logger.debug(f"OI database ready: {self.db_path}")

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # -------------------------------------------------------------------------
    # Write
    # -------------------------------------------------------------------------

    def insert_snapshot(self, oi_df: pd.DataFrame,
                        spot_price: float,
                        snapshot_ts: pd.Timestamp = None) -> int:
        """
        Insert one OI snapshot (all strikes at a single point in time).

        Args:
            oi_df:       DataFrame with columns: strike, call_oi, put_oi, total_oi
            spot_price:  BTC spot price at snapshot time
            snapshot_ts: Timestamp (defaults to now UTC)

        Returns:
            Number of rows inserted.
        """
        if oi_df.empty:
            return 0

        ts = snapshot_ts or pd.Timestamp.now("UTC")
        ts_str = ts.strftime("%Y-%m-%dT%H:%M:%S")

        rows = [
            (ts_str, spot_price,
             float(r["strike"]), float(r["call_oi"]),
             float(r["put_oi"]), float(r["total_oi"]))
            for _, r in oi_df.iterrows()
        ]

        with self._conn() as conn:
            conn.executemany(
                "INSERT INTO oi_snapshots "
                "(snapshot_ts, spot_price, strike, call_oi, put_oi, total_oi) "
                "VALUES (?,?,?,?,?,?)",
                rows
            )
        return len(rows)

    # -------------------------------------------------------------------------
    # Read
    # -------------------------------------------------------------------------

    def load_range(self, start_dt: str, end_dt: str) -> pd.DataFrame:
        """
        Load all OI snapshots between start_dt and end_dt (inclusive).

        Args:
            start_dt: e.g. "2026-02-01" or "2026-02-01T00:00:00"
            end_dt:   e.g. "2026-02-28" or "2026-02-28T23:59:59"

        Returns:
            DataFrame with columns:
                snapshot_ts (UTC datetime), spot_price, strike,
                call_oi, put_oi, total_oi
            Sorted by snapshot_ts, strike.
            Empty DataFrame if no data in range.
        """
        # Normalise to ISO strings
        start_str = pd.Timestamp(start_dt, tz="UTC").strftime("%Y-%m-%dT%H:%M:%S")
        end_str   = pd.Timestamp(end_dt,   tz="UTC").strftime("%Y-%m-%dT%H:%M:%S")

        with self._conn() as conn:
            cur = conn.execute(
                "SELECT snapshot_ts, spot_price, strike, call_oi, put_oi, total_oi "
                "FROM oi_snapshots "
                "WHERE snapshot_ts BETWEEN ? AND ? "
                "ORDER BY snapshot_ts, strike",
                (start_str, end_str)
            )
            rows = cur.fetchall()

        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows, columns=[
            "snapshot_ts", "spot_price", "strike",
            "call_oi", "put_oi", "total_oi"
        ])
        df["snapshot_ts"] = pd.to_datetime(df["snapshot_ts"], utc=True)
        return df

    def get_snapshot_at(self, ts: pd.Timestamp,
                        tolerance_minutes: int = 10) -> pd.DataFrame:
        """
        Get the OI snapshot closest to ts (within tolerance_minutes).

        Returns:
            DataFrame with columns: strike, call_oi, put_oi, total_oi, spot_price
            Empty if nothing within tolerance.
        """
        lo = (ts - pd.Timedelta(minutes=tolerance_minutes)).strftime("%Y-%m-%dT%H:%M:%S")
        hi = (ts + pd.Timedelta(minutes=tolerance_minutes)).strftime("%Y-%m-%dT%H:%M:%S")
        ts_str = ts.strftime("%Y-%m-%dT%H:%M:%S")

        with self._conn() as conn:
            # Find the closest snapshot timestamp within tolerance
            cur = conn.execute(
                "SELECT DISTINCT snapshot_ts FROM oi_snapshots "
                "WHERE snapshot_ts BETWEEN ? AND ? "
                "ORDER BY ABS(strftime('%s', snapshot_ts) - strftime('%s', ?)) "
                "LIMIT 1",
                (lo, hi, ts_str)
            )
            row = cur.fetchone()
            if not row:
                return pd.DataFrame()

            best_ts = row["snapshot_ts"]
            cur = conn.execute(
                "SELECT strike, call_oi, put_oi, total_oi, spot_price "
                "FROM oi_snapshots WHERE snapshot_ts = ? ORDER BY strike",
                (best_ts,)
            )
            rows = cur.fetchall()

        if not rows:
            return pd.DataFrame()

        return pd.DataFrame(rows, columns=[
            "strike", "call_oi", "put_oi", "total_oi", "spot_price"
        ])

    # -------------------------------------------------------------------------
    # Info / Maintenance
    # -------------------------------------------------------------------------

    def stats(self) -> dict:
        """Return summary statistics about stored snapshots."""
        with self._conn() as conn:
            cur = conn.execute(
                "SELECT COUNT(DISTINCT snapshot_ts) AS n_snapshots, "
                "       COUNT(*) AS n_rows, "
                "       MIN(snapshot_ts) AS oldest, "
                "       MAX(snapshot_ts) AS newest "
                "FROM oi_snapshots"
            )
            row = dict(cur.fetchone())

        db_mb = self.db_path.stat().st_size / 1_048_576 if self.db_path.exists() else 0
        row["db_size_mb"] = round(db_mb, 2)
        return row

    def delete_before(self, cutoff_dt: str) -> int:
        """Delete snapshots older than cutoff_dt. Returns rows deleted."""
        cutoff_str = pd.Timestamp(cutoff_dt, tz="UTC").strftime("%Y-%m-%dT%H:%M:%S")
        with self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM oi_snapshots WHERE snapshot_ts < ?", (cutoff_str,)
            )
            deleted = cur.rowcount
        if deleted:
            logger.info(f"Pruned {deleted} rows older than {cutoff_dt}")
        return deleted
