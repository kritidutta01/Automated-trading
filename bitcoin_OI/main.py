"""
OI Gravity - Bitcoin OI-Driven Futures Trading Strategy
Main Execution Script

Modes:
  LIVE (default) — starts the live dashboard immediately.
    - Spins up LiveEngine: fetches real-time Binance OHLCV + Deribit options OI
    - Loads historical OI from local SQLite DB (oi_gravity.db)
    - Generates live signals every 60 s
    - Dashboard at http://localhost:8050

  BACKTEST — runs historical backtest then optionally shows the result dashboard.
    - Set MODE = "backtest" below and adjust START_DATE / END_DATE
"""

import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("oi_gravity.log", mode="a"),
    ]
)
logger = logging.getLogger(__name__)

# =============================================================================
# CONFIGURATION — change MODE here to switch between live and backtest
# =============================================================================
MODE            = "live"          # "live" | "backtest"
CONFIG_PATH     = "config.yaml"
SYMBOL          = "BTC/USDT"
OUTPUT_DIR      = "results"
DB_PATH         = "oi_gravity.db"

# Backtest-only settings (ignored in live mode)
START_DATE      = "2026-02-18"
END_DATE        = "2026-02-19"
# =============================================================================


def run_live():
    """Launch live dashboard with real-time Binance + Deribit data."""
    import yaml

    logger.info("=" * 60)
    logger.info("  OI GRAVITY STRATEGY — LIVE MODE")
    logger.info("=" * 60)

    # Load config
    with open(CONFIG_PATH) as f:
        config = yaml.safe_load(f)

    # Start live engine (background thread)
    from live_engine import LiveEngine
    engine = LiveEngine(config, db_path=DB_PATH)
    engine.start()

    logger.info("LiveEngine started — fetching initial data (takes ~15 s)…")

    # We still need a minimal strategy object for the dashboard constructor
    from strategy import OIGravityStrategy
    strategy = OIGravityStrategy(CONFIG_PATH)

    # Launch live dashboard
    try:
        from dashboard import OIGravityDashboard
        logger.info("Launching LIVE dashboard at http://localhost:8050")
        dash = OIGravityDashboard(strategy)
        # Pass live_engine; run() will build the live layout and start Dash
        dash.run(mode="live", live_engine=engine)
    except ImportError:
        logger.error(
            "Dashboard dependencies missing. Install with:\n"
            "  pip install dash dash-bootstrap-components"
        )
    except KeyboardInterrupt:
        logger.info("\nDashboard closed.")
    finally:
        engine.stop()


def run_backtest():
    """Run historical backtest and launch result dashboard."""
    Path(OUTPUT_DIR).mkdir(exist_ok=True)

    logger.info("=" * 60)
    logger.info("  OI GRAVITY STRATEGY — BACKTEST MODE")
    logger.info("=" * 60)

    from strategy import OIGravityStrategy
    strategy = OIGravityStrategy(CONFIG_PATH)

    logger.info(f"\nLoading data for {SYMBOL} from {START_DATE} to {END_DATE}")
    strategy.prepare_data(SYMBOL, START_DATE, END_DATE)

    logger.info("\nGenerating OI-based trading signals…")
    signals_df = strategy.generate_signals()

    if signals_df.empty:
        logger.warning("No signals generated. Check data and configuration.")
    else:
        logger.info(f"Total signals: {len(signals_df)}")
        if "setup" in signals_df.columns:
            for setup in ["A", "B", "C"]:
                count = len(signals_df[signals_df["setup"] == setup])
                name = {"A": "OI Magnet Pull", "B": "OI Breakout Cascade",
                        "C": "OI Divergence Fade"}.get(setup, setup)
                logger.info(f"  Setup {setup} ({name}): {count} signals")
        if "direction" in signals_df.columns:
            longs  = len(signals_df[signals_df["direction"] == "LONG"])
            shorts = len(signals_df[signals_df["direction"] == "SHORT"])
            logger.info(f"  LONG: {longs} | SHORT: {shorts}")

    logger.info("\nRunning backtest with realistic execution…")
    results = strategy.backtest()

    if not results or not results.get("trades"):
        logger.warning("No trades executed during backtest.")
        return

    strategy.print_performance_report()

    logger.info("Generating visualizations…")
    strategy.plot_equity_curve(save_path=f"{OUTPUT_DIR}/equity_curve.png")
    strategy.plot_drawdown(save_path=f"{OUTPUT_DIR}/drawdown.png")
    strategy.plot_trades_on_chart(num_trades=30,
                                   save_path=f"{OUTPUT_DIR}/trades_chart.png")

    from visualizations import (
        plot_returns_distribution, plot_monthly_returns,
        plot_performance_heatmap, plot_metrics_dashboard,
        create_performance_report_html,
    )

    trades       = results.get("trades", [])
    equity_curve = results.get("equity_curve")
    metrics      = results.get("metrics", {})

    if trades:
        plot_returns_distribution(trades,
                                  save_path=f"{OUTPUT_DIR}/returns_dist.png")
        plot_performance_heatmap(trades,
                                  save_path=f"{OUTPUT_DIR}/heatmap.png")
    if equity_curve is not None:
        plot_monthly_returns(equity_curve,
                             save_path=f"{OUTPUT_DIR}/monthly_returns.png")
        plot_metrics_dashboard(metrics, equity_curve, trades,
                               save_path=f"{OUTPUT_DIR}/dashboard.png")

    try:
        if equity_curve is not None and trades:
            create_performance_report_html(
                metrics, equity_curve, trades,
                output_path=f"{OUTPUT_DIR}/report.html"
            )
    except Exception as e:
        logger.warning(f"Could not create HTML report: {e}")

    logger.info(f"\nExporting results to {OUTPUT_DIR}/")
    strategy.export_results(OUTPUT_DIR)

    logger.info("\nBacktest complete!")

    try:
        from dashboard import OIGravityDashboard
        logger.info("Launching backtest dashboard at http://localhost:8050")
        dash = OIGravityDashboard(strategy)
        dash.run(mode="backtest", results=results)
    except ImportError:
        pass
    except KeyboardInterrupt:
        logger.info("\nDashboard closed.")
    except Exception as e:
        logger.warning(f"Dashboard error: {e}")


def main():
    if MODE == "live":
        run_live()
    else:
        run_backtest()


if __name__ == "__main__":
    main()
