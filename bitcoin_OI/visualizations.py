"""
OI Gravity Strategy - Visualizations Module

Generates all charts and performance visualizations:
- Equity curve with trade markers
- Drawdown chart
- Returns distribution histogram
- Trades on price chart (candlestick + indicators)
- Monthly returns bar chart
- Performance heatmap (hour x day)
- Comprehensive dashboard figure
- Interactive HTML report (Plotly)
"""

import logging
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# Use Agg backend for non-interactive environments
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.gridspec import GridSpec

# Color scheme matching dashboard config
COLORS = {
    "buy": "#00ff88",
    "sell": "#ff4444",
    "neutral": "#ffaa00",
    "bg": "#1a1a2e",
    "card_bg": "#16213e",
    "text": "#eaeaea",
    "grid": "#2a2a4a",
    "equity": "#00bfff",
    "drawdown": "#ff6b6b",
    "win": "#00ff88",
    "loss": "#ff4444",
}


def _style_ax(ax, title: str = ""):
    """Apply consistent dark styling to axes."""
    ax.set_facecolor(COLORS["bg"])
    ax.tick_params(colors=COLORS["text"], labelsize=8)
    ax.xaxis.label.set_color(COLORS["text"])
    ax.yaxis.label.set_color(COLORS["text"])
    ax.title.set_color(COLORS["text"])
    ax.spines["bottom"].set_color(COLORS["grid"])
    ax.spines["top"].set_color(COLORS["grid"])
    ax.spines["left"].set_color(COLORS["grid"])
    ax.spines["right"].set_color(COLORS["grid"])
    ax.grid(True, alpha=0.2, color=COLORS["grid"])
    if title:
        ax.set_title(title, fontsize=11, fontweight="bold", color=COLORS["text"])


def plot_equity_curve(equity_curve: pd.Series, trades: List[dict] = None,
                      title: str = "OI Gravity - Equity Curve",
                      save_path: str = None):
    """
    Plot equity curve over time with optional trade markers.
    """
    fig, ax = plt.subplots(figsize=(14, 6))
    fig.patch.set_facecolor(COLORS["bg"])
    _style_ax(ax, title)

    x = range(len(equity_curve))
    equity = equity_curve.values if hasattr(equity_curve, "values") else equity_curve

    ax.plot(x, equity, color=COLORS["equity"], linewidth=1.5, label="Equity")
    ax.fill_between(x, equity[0], equity, alpha=0.1, color=COLORS["equity"])

    # Mark wins and losses
    if trades:
        for t in trades:
            if t.get("total_pnl", 0) > 0:
                color = COLORS["win"]
                marker = "^"
            else:
                color = COLORS["loss"]
                marker = "v"

    ax.set_xlabel("Bar")
    ax.set_ylabel("Equity ($)", color=COLORS["text"])
    ax.legend(loc="upper left", facecolor=COLORS["card_bg"], edgecolor=COLORS["grid"],
              labelcolor=COLORS["text"])

    initial = equity[0]
    final = equity[-1]
    ret_pct = (final - initial) / initial * 100
    ax.text(0.99, 0.02, f"Return: {ret_pct:+.2f}%  |  Final: ${final:,.0f}",
            transform=ax.transAxes, ha="right", va="bottom",
            fontsize=9, color=COLORS["text"],
            bbox=dict(boxstyle="round", facecolor=COLORS["card_bg"], alpha=0.8))

    plt.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=300, facecolor=COLORS["bg"], bbox_inches="tight")
        logger.info(f"Saved equity curve to {save_path}")
    plt.close(fig)
    return fig


def plot_drawdown(equity_curve: pd.Series,
                  title: str = "OI Gravity - Drawdown",
                  save_path: str = None):
    """Plot underwater/drawdown chart."""
    fig, ax = plt.subplots(figsize=(14, 4))
    fig.patch.set_facecolor(COLORS["bg"])
    _style_ax(ax, title)

    equity = equity_curve.values if hasattr(equity_curve, "values") else equity_curve
    peak = np.maximum.accumulate(equity)
    drawdown = (peak - equity) / peak * 100

    x = range(len(drawdown))
    ax.fill_between(x, 0, -drawdown, color=COLORS["drawdown"], alpha=0.4)
    ax.plot(x, -drawdown, color=COLORS["drawdown"], linewidth=1)

    max_dd = np.max(drawdown)
    max_dd_idx = np.argmax(drawdown)
    ax.axhline(y=-max_dd, color=COLORS["sell"], linestyle="--", alpha=0.5, linewidth=0.8)
    ax.text(max_dd_idx, -max_dd - 0.3, f"Max DD: {max_dd:.2f}%",
            fontsize=8, color=COLORS["sell"], ha="center")

    ax.set_xlabel("Bar")
    ax.set_ylabel("Drawdown (%)", color=COLORS["text"])
    ax.set_ylim(bottom=-max_dd * 1.3 if max_dd > 0 else -5)

    plt.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=300, facecolor=COLORS["bg"], bbox_inches="tight")
        logger.info(f"Saved drawdown chart to {save_path}")
    plt.close(fig)
    return fig


def plot_returns_distribution(trades: List[dict], save_path: str = None):
    """Plot histogram of trade returns."""
    fig, ax = plt.subplots(figsize=(10, 5))
    fig.patch.set_facecolor(COLORS["bg"])
    _style_ax(ax, "Trade Returns Distribution")

    pnls = [t["total_pnl"] for t in trades]
    colors = [COLORS["win"] if p > 0 else COLORS["loss"] for p in pnls]

    bins = min(30, max(10, len(pnls) // 3))
    n, bin_edges, patches = ax.hist(pnls, bins=bins, edgecolor=COLORS["grid"], alpha=0.7)

    # Color bars
    for patch, edge in zip(patches, bin_edges):
        if edge >= 0:
            patch.set_facecolor(COLORS["win"])
        else:
            patch.set_facecolor(COLORS["loss"])

    ax.axvline(x=0, color=COLORS["text"], linestyle="--", alpha=0.5)
    ax.axvline(x=np.mean(pnls), color=COLORS["neutral"], linestyle="-",
               alpha=0.7, label=f"Mean: ${np.mean(pnls):.2f}")

    ax.set_xlabel("P&L ($)")
    ax.set_ylabel("Count")
    ax.legend(facecolor=COLORS["card_bg"], edgecolor=COLORS["grid"],
              labelcolor=COLORS["text"])

    plt.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=300, facecolor=COLORS["bg"], bbox_inches="tight")
    plt.close(fig)
    return fig


def plot_trades_on_chart(df: pd.DataFrame, trades: List[dict],
                          num_trades: int = 20,
                          save_path: str = None):
    """
    Plot candlestick-style chart with entry/exit markers
    and indicator overlays.
    """
    if not trades:
        return

    display_trades = trades[:num_trades]

    # Find time range covering these trades
    entry_times = [t["entry_time"] for t in display_trades if t.get("entry_time")]
    exit_times = [t["exit_time"] for t in display_trades if t.get("exit_time")]

    if not entry_times:
        return

    all_times = entry_times + [t for t in exit_times if t is not None]
    min_time = min(all_times)
    max_time = max(all_times)

    # Add buffer
    chart_df = df[(df["timestamp"] >= min_time - pd.Timedelta(hours=6)) &
                  (df["timestamp"] <= max_time + pd.Timedelta(hours=6))].copy()

    if chart_df.empty:
        return

    fig, axes = plt.subplots(3, 1, figsize=(16, 10),
                              gridspec_kw={"height_ratios": [5, 1.5, 1.5]})
    fig.patch.set_facecolor(COLORS["bg"])

    # Panel 1: Price + trades
    ax1 = axes[0]
    _style_ax(ax1, f"OI Gravity - Trades Chart ({num_trades} trades)")

    # Simple OHLC rendering
    for idx, row in chart_df.iterrows():
        color = COLORS["win"] if row["close"] >= row["open"] else COLORS["loss"]
        ax1.plot([idx, idx], [row["low"], row["high"]], color=color, linewidth=0.5)
        ax1.plot([idx, idx], [row["open"], row["close"]], color=color, linewidth=2)

    # Bollinger Bands
    if "bb_upper" in chart_df.columns:
        indices = range(len(chart_df))
        ax1.plot(indices, chart_df["bb_upper"].values, color="#4488ff", linewidth=0.5, alpha=0.5)
        ax1.plot(indices, chart_df["bb_lower"].values, color="#4488ff", linewidth=0.5, alpha=0.5)
        ax1.fill_between(indices, chart_df["bb_upper"].values, chart_df["bb_lower"].values,
                          alpha=0.05, color="#4488ff")

    # Trade markers
    for t in display_trades:
        entry_time = t.get("entry_time")
        exit_time = t.get("exit_time")
        if entry_time is None:
            continue

        # Find bar index for entry
        entry_idx = chart_df.index[chart_df["timestamp"] == entry_time]
        if len(entry_idx) == 0:
            entry_idx = chart_df.index[chart_df["timestamp"] >= entry_time][:1]
        if len(entry_idx) == 0:
            continue

        entry_pos = list(chart_df.index).index(entry_idx[0])

        if t["direction"] == "LONG":
            ax1.annotate("L", xy=(entry_pos, t["entry_price"]),
                          fontsize=8, color=COLORS["buy"], fontweight="bold",
                          ha="center", va="top",
                          arrowprops=dict(arrowstyle="->", color=COLORS["buy"]))
        else:
            ax1.annotate("S", xy=(entry_pos, t["entry_price"]),
                          fontsize=8, color=COLORS["sell"], fontweight="bold",
                          ha="center", va="bottom",
                          arrowprops=dict(arrowstyle="->", color=COLORS["sell"]))

        # Stop loss line
        if t.get("stop_loss"):
            ax1.axhline(y=t["stop_loss"], xmin=0, xmax=1, color=COLORS["sell"],
                        linestyle=":", alpha=0.2, linewidth=0.5)

        # Exit marker
        if exit_time:
            exit_idx = chart_df.index[chart_df["timestamp"] == exit_time]
            if len(exit_idx) == 0:
                exit_idx = chart_df.index[chart_df["timestamp"] >= exit_time][:1]
            if len(exit_idx) > 0:
                exit_pos = list(chart_df.index).index(exit_idx[0])
                pnl = t.get("total_pnl", 0)
                color = COLORS["win"] if pnl > 0 else COLORS["loss"]
                ax1.annotate(f"${pnl:+.0f}", xy=(exit_pos, t.get("exit_price", t["entry_price"])),
                              fontsize=7, color=color, ha="center", va="bottom")

    ax1.set_ylabel("Price ($)")

    # Panel 2: RSI
    ax2 = axes[1]
    _style_ax(ax2, "RSI(14)")
    if "rsi" in chart_df.columns:
        ax2.plot(range(len(chart_df)), chart_df["rsi"].values, color=COLORS["neutral"], linewidth=1)
        ax2.axhline(y=70, color=COLORS["sell"], linestyle="--", alpha=0.3)
        ax2.axhline(y=30, color=COLORS["buy"], linestyle="--", alpha=0.3)
        ax2.axhline(y=50, color=COLORS["text"], linestyle=":", alpha=0.2)
        ax2.set_ylim(0, 100)
    ax2.set_ylabel("RSI")

    # Panel 3: Volume
    ax3 = axes[2]
    _style_ax(ax3, "Volume")
    vol_colors = [COLORS["win"] if chart_df.iloc[i]["close"] >= chart_df.iloc[i]["open"]
                   else COLORS["loss"] for i in range(len(chart_df))]
    ax3.bar(range(len(chart_df)), chart_df["volume"].values, color=vol_colors, alpha=0.6, width=0.8)
    if "volume_sma" in chart_df.columns:
        ax3.plot(range(len(chart_df)), chart_df["volume_sma"].values,
                  color=COLORS["neutral"], linewidth=1, alpha=0.7)
    ax3.set_ylabel("Volume")
    ax3.set_xlabel("Bar")

    plt.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=300, facecolor=COLORS["bg"], bbox_inches="tight")
        logger.info(f"Saved trades chart to {save_path}")
    plt.close(fig)
    return fig


def plot_monthly_returns(equity_curve: pd.DataFrame, save_path: str = None):
    """Plot monthly returns as bar chart."""
    if "timestamp" not in equity_curve.columns:
        return

    df = equity_curve.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.set_index("timestamp")

    monthly = df["equity"].resample("ME").last()
    monthly_returns = monthly.pct_change().dropna() * 100

    fig, ax = plt.subplots(figsize=(12, 5))
    fig.patch.set_facecolor(COLORS["bg"])
    _style_ax(ax, "Monthly Returns (%)")

    colors = [COLORS["win"] if r > 0 else COLORS["loss"] for r in monthly_returns.values]
    labels = [d.strftime("%Y-%m") for d in monthly_returns.index]
    ax.bar(labels, monthly_returns.values, color=colors, alpha=0.8)
    ax.axhline(y=0, color=COLORS["text"], linewidth=0.5)

    ax.set_xlabel("Month")
    ax.set_ylabel("Return (%)")
    plt.xticks(rotation=45, ha="right")

    plt.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=300, facecolor=COLORS["bg"], bbox_inches="tight")
    plt.close(fig)
    return fig


def plot_performance_heatmap(trades: List[dict], save_path: str = None):
    """
    Heatmap showing profitability by hour of day (rows) x day of week (columns).
    """
    if not trades:
        return

    rows = []
    for t in trades:
        entry = t.get("entry_time")
        if entry is None:
            continue
        if isinstance(entry, str):
            entry = pd.Timestamp(entry)
        rows.append({
            "hour": entry.hour,
            "day": entry.dayofweek,
            "pnl": t.get("total_pnl", 0)
        })

    if not rows:
        return

    df = pd.DataFrame(rows)
    pivot = df.pivot_table(values="pnl", index="hour", columns="day",
                           aggfunc="sum", fill_value=0)

    # Rename columns
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    pivot.columns = [day_names[d] for d in pivot.columns]

    fig, ax = plt.subplots(figsize=(10, 8))
    fig.patch.set_facecolor(COLORS["bg"])
    _style_ax(ax, "P&L Heatmap: Hour x Day of Week")

    # Custom colormap
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("pnl",
                                              [COLORS["loss"], COLORS["bg"], COLORS["win"]])

    vmax = max(abs(pivot.values.min()), abs(pivot.values.max())) or 1
    im = ax.imshow(pivot.values, cmap=cmap, aspect="auto",
                    vmin=-vmax, vmax=vmax)

    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels(pivot.columns)
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels([f"{h:02d}:00" for h in pivot.index])
    ax.set_xlabel("Day of Week")
    ax.set_ylabel("Hour (UTC)")

    # Add text annotations
    for i in range(len(pivot.index)):
        for j in range(len(pivot.columns)):
            val = pivot.values[i, j]
            if val != 0:
                ax.text(j, i, f"${val:,.0f}", ha="center", va="center",
                        fontsize=7, color=COLORS["text"])

    cbar = plt.colorbar(im, ax=ax, label="P&L ($)")
    cbar.ax.yaxis.label.set_color(COLORS["text"])
    cbar.ax.tick_params(colors=COLORS["text"])

    plt.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=300, facecolor=COLORS["bg"], bbox_inches="tight")
    plt.close(fig)
    return fig


def plot_metrics_dashboard(metrics: dict, equity_curve: pd.DataFrame,
                            trades: List[dict], save_path: str = None):
    """
    Create comprehensive dashboard with all key visualizations in one figure.
    """
    fig = plt.figure(figsize=(20, 14))
    fig.patch.set_facecolor(COLORS["bg"])
    fig.suptitle("OI Gravity Strategy - Performance Dashboard",
                  fontsize=16, fontweight="bold", color=COLORS["text"], y=0.98)

    gs = GridSpec(3, 3, figure=fig, hspace=0.35, wspace=0.3)

    # 1. Equity curve (top, full width)
    ax1 = fig.add_subplot(gs[0, :])
    _style_ax(ax1, "Equity Curve")
    equity = equity_curve["equity"].values
    ax1.plot(equity, color=COLORS["equity"], linewidth=1.2)
    ax1.fill_between(range(len(equity)), equity[0], equity, alpha=0.1, color=COLORS["equity"])
    ax1.set_ylabel("Equity ($)")

    # 2. Drawdown (middle left)
    ax2 = fig.add_subplot(gs[1, 0])
    _style_ax(ax2, "Drawdown")
    peak = np.maximum.accumulate(equity)
    dd = (peak - equity) / peak * 100
    ax2.fill_between(range(len(dd)), 0, -dd, color=COLORS["drawdown"], alpha=0.4)
    ax2.set_ylabel("DD (%)")

    # 3. Returns distribution (middle center)
    ax3 = fig.add_subplot(gs[1, 1])
    _style_ax(ax3, "Returns Distribution")
    pnls = [t["total_pnl"] for t in trades]
    if pnls:
        bins = min(25, max(8, len(pnls) // 3))
        n, edges, patches = ax3.hist(pnls, bins=bins, edgecolor=COLORS["grid"], alpha=0.7)
        for patch, edge in zip(patches, edges):
            patch.set_facecolor(COLORS["win"] if edge >= 0 else COLORS["loss"])
        ax3.axvline(x=0, color=COLORS["text"], linestyle="--", alpha=0.4)

    # 4. Key metrics table (middle right)
    ax4 = fig.add_subplot(gs[1, 2])
    ax4.set_facecolor(COLORS["bg"])
    ax4.axis("off")

    metric_text = [
        f"Total Return:     ${metrics.get('total_return', 0):>10,.2f}  ({metrics.get('total_return_pct', 0):+.2f}%)",
        f"Win Rate:         {metrics.get('win_rate', 0):>10.1f}%",
        f"Profit Factor:    {metrics.get('profit_factor', 0):>10.2f}",
        f"Total Trades:     {metrics.get('total_trades', 0):>10}",
        f"Max Drawdown:     {metrics.get('max_drawdown_pct', 0):>10.2f}%",
        f"Sharpe Ratio:     {metrics.get('sharpe_ratio', 0):>10.2f}",
        f"Sortino Ratio:    {metrics.get('sortino_ratio', 0):>10.2f}",
        f"Avg Win:          ${metrics.get('avg_win', 0):>10,.2f}",
        f"Avg Loss:         ${metrics.get('avg_loss', 0):>10,.2f}",
        f"Avg Hold Time:    {metrics.get('avg_hold_time_hours', 0):>9.1f}h",
        f"Total Fees:       ${metrics.get('total_fees', 0):>10,.2f}",
    ]

    ax4.text(0.05, 0.95, "KEY METRICS", transform=ax4.transAxes,
             fontsize=11, fontweight="bold", color=COLORS["neutral"], va="top")
    for i, line in enumerate(metric_text):
        ax4.text(0.05, 0.85 - i * 0.075, line, transform=ax4.transAxes,
                 fontsize=8, color=COLORS["text"], va="top", fontfamily="monospace")

    # 5. Setup breakdown (bottom left)
    ax5 = fig.add_subplot(gs[2, 0])
    _style_ax(ax5, "P&L by Setup")
    setup_data = metrics.get("setup_breakdown", {})
    if setup_data:
        names = []
        pnl_vals = []
        for setup in ["A", "B", "C"]:
            if setup in setup_data:
                label = {"A": "Magnet", "B": "Breakout", "C": "Fade"}.get(setup, setup)
                names.append(label)
                pnl_vals.append(setup_data[setup]["total_pnl"])
        bar_colors = [COLORS["win"] if v > 0 else COLORS["loss"] for v in pnl_vals]
        ax5.barh(names, pnl_vals, color=bar_colors, alpha=0.8)
        ax5.set_xlabel("P&L ($)")

    # 6. Win rate by setup (bottom center)
    ax6 = fig.add_subplot(gs[2, 1])
    _style_ax(ax6, "Win Rate by Setup")
    if setup_data:
        names = []
        wr_vals = []
        for setup in ["A", "B", "C"]:
            if setup in setup_data:
                label = {"A": "Magnet", "B": "Breakout", "C": "Fade"}.get(setup, setup)
                names.append(label)
                wr_vals.append(setup_data[setup]["win_rate"])
        ax6.barh(names, wr_vals, color=COLORS["equity"], alpha=0.7)
        ax6.axvline(x=50, color=COLORS["neutral"], linestyle="--", alpha=0.4)
        ax6.set_xlabel("Win Rate (%)")
        ax6.set_xlim(0, 100)

    # 7. Trade count by setup (bottom right)
    ax7 = fig.add_subplot(gs[2, 2])
    _style_ax(ax7, "Trade Count by Setup")
    if setup_data:
        names = []
        counts = []
        for setup in ["A", "B", "C"]:
            if setup in setup_data:
                label = {"A": "Magnet", "B": "Breakout", "C": "Fade"}.get(setup, setup)
                names.append(label)
                counts.append(setup_data[setup]["count"])
        ax7.barh(names, counts, color=COLORS["neutral"], alpha=0.7)
        ax7.set_xlabel("Trades")

    if save_path:
        fig.savefig(save_path, dpi=300, facecolor=COLORS["bg"], bbox_inches="tight")
        logger.info(f"Saved dashboard to {save_path}")
    plt.close(fig)
    return fig


def create_performance_report_html(metrics: dict, equity_curve: pd.DataFrame,
                                     trades: List[dict], output_path: str):
    """
    Generate interactive HTML report using Plotly.
    """
    try:
        import plotly.graph_objects as go
        from plotly.subplots import make_subplots
        import plotly.express as px
    except ImportError:
        logger.warning("Plotly not installed, skipping HTML report")
        return

    fig = make_subplots(
        rows=3, cols=2,
        subplot_titles=("Equity Curve", "Drawdown",
                         "Returns Distribution", "Setup P&L",
                         "Win Rate by Setup", "Monthly Returns"),
        vertical_spacing=0.08,
        horizontal_spacing=0.08,
    )

    # Template
    template = "plotly_dark"

    # 1. Equity curve
    equity = equity_curve["equity"].values
    fig.add_trace(go.Scatter(
        y=equity, mode="lines", name="Equity",
        line=dict(color="#00bfff", width=1.5),
        fill="tozeroy", fillcolor="rgba(0,191,255,0.1)"
    ), row=1, col=1)

    # 2. Drawdown
    peak = np.maximum.accumulate(equity)
    dd = -(peak - equity) / peak * 100
    fig.add_trace(go.Scatter(
        y=dd, mode="lines", name="Drawdown",
        line=dict(color="#ff6b6b", width=1),
        fill="tozeroy", fillcolor="rgba(255,107,107,0.2)"
    ), row=1, col=2)

    # 3. Returns distribution
    pnls = [t["total_pnl"] for t in trades]
    if pnls:
        fig.add_trace(go.Histogram(
            x=pnls, nbinsx=25, name="P&L",
            marker_color=["#00ff88" if p > 0 else "#ff4444" for p in sorted(pnls)]
        ), row=2, col=1)

    # 4. Setup P&L
    setup_data = metrics.get("setup_breakdown", {})
    if setup_data:
        names = []
        vals = []
        colors = []
        for s in ["A", "B", "C"]:
            if s in setup_data:
                names.append({"A": "Magnet Pull", "B": "Breakout", "C": "Div Fade"}[s])
                vals.append(setup_data[s]["total_pnl"])
                colors.append("#00ff88" if setup_data[s]["total_pnl"] > 0 else "#ff4444")
        fig.add_trace(go.Bar(
            x=names, y=vals, name="Setup P&L",
            marker_color=colors
        ), row=2, col=2)

    # 5. Win rate
    if setup_data:
        names = []
        wr = []
        for s in ["A", "B", "C"]:
            if s in setup_data:
                names.append({"A": "Magnet", "B": "Breakout", "C": "Fade"}[s])
                wr.append(setup_data[s]["win_rate"])
        fig.add_trace(go.Bar(
            x=names, y=wr, name="Win Rate",
            marker_color="#00bfff"
        ), row=3, col=1)

    # 6. Monthly returns
    if "timestamp" in equity_curve.columns:
        ec = equity_curve.copy()
        ec["timestamp"] = pd.to_datetime(ec["timestamp"])
        ec = ec.set_index("timestamp")
        monthly = ec["equity"].resample("ME").last().pct_change().dropna() * 100
        fig.add_trace(go.Bar(
            x=[d.strftime("%Y-%m") for d in monthly.index],
            y=monthly.values, name="Monthly %",
            marker_color=["#00ff88" if v > 0 else "#ff4444" for v in monthly.values]
        ), row=3, col=2)

    fig.update_layout(
        template=template,
        title_text="OI Gravity Strategy - Interactive Performance Report",
        title_font_size=18,
        showlegend=False,
        height=1200,
        paper_bgcolor="#1a1a2e",
        plot_bgcolor="#16213e",
    )

    fig.write_html(output_path)
    logger.info(f"Saved interactive HTML report to {output_path}")
