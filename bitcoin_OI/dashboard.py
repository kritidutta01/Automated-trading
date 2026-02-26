"""
OI Gravity Strategy - Interactive Dashboard

Dash-based web dashboard at localhost:8050 with dark theme.
Provides interactive visualization of backtest results:
- Signal summary cards (price, signal, confidence, regime)
- Interactive candlestick chart with indicators
- Trade signal panel with condition checklist
- Risk/reward panel
- Indicator status panel
- Session performance and account status
- Alert feed

Modes: backtest (replay), paper, live
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# Dashboard color scheme
THEME = {
    "buy": "#00ff88",
    "sell": "#ff4444",
    "neutral": "#ffaa00",
    "background": "#1a1a2e",
    "card_bg": "#16213e",
    "text": "#eaeaea",
    "grid": "#2a2a4a",
    "put_wall": "#00ff88",
    "call_wall": "#ff4444",
    "fortress": "#ffaa00",
    "max_pain": "#aa55ff",
    "equity": "#00bfff",
    "muted": "#888888",
}


class OIGravityDashboard:
    """Interactive dashboard for OI Gravity strategy."""

    def __init__(self, strategy, config: dict = None):
        """
        Initialize dashboard.

        Args:
            strategy: OIGravityStrategy instance with results
            config: Dashboard-specific config overrides
        """
        self.strategy = strategy
        self.dash_config = config or strategy.config.get("dashboard", {})
        self.app = None
        self.current_trade_idx = 0
        self.live_engine = None   # Set by run() when mode == "live"

    def run(self, mode: str = "backtest", results: dict = None,
            port: int = None, debug: bool = None,
            live_engine=None):
        """
        Launch the dashboard.

        Args:
            mode: 'backtest', 'paper', or 'live'
            results: Backtest results dict (required for backtest mode)
            port: Port number (default from config)
            debug: Debug mode (default from config)
        """
        try:
            import dash
            from dash import html, dcc, callback_context
            from dash.dependencies import Input, Output, State
            import dash_bootstrap_components as dbc
            import plotly.graph_objects as go
            from plotly.subplots import make_subplots
        except ImportError:
            logger.error(
                "Dashboard requires: pip install dash dash-bootstrap-components\n"
                "Install with: pip install dash dash-bootstrap-components plotly"
            )
            return

        port = port or self.dash_config.get("port", 8050)
        debug = debug if debug is not None else self.dash_config.get("debug", False)

        # ---- LIVE mode: spin up live engine and render live layout ----
        if mode == "live":
            self.live_engine = live_engine
            if self.live_engine is None:
                logger.error("live mode requires a LiveEngine instance (pass live_engine=...)")
                return
            app = dash.Dash(
                __name__,
                external_stylesheets=[dbc.themes.DARKLY],
                title="OI Gravity — LIVE",
            )
            self.app = app
            app.layout = self._build_live_layout()
            self._register_live_callbacks(app)
            logger.info(f"LIVE dashboard at http://localhost:{port}")
            app.run(debug=debug, port=port)
            return

        # ---- BACKTEST / PAPER modes ----
        if mode == "backtest" and results is None:
            results = self.strategy.results

        if results is None:
            logger.error("No results available. Run backtest first.")
            return

        trades = results.get("trades", [])
        equity_curve = results.get("equity_curve", pd.DataFrame())
        metrics = results.get("metrics", {})
        data_15m = self.strategy.data.get("15m", pd.DataFrame())

        # Build app
        app = dash.Dash(
            __name__,
            external_stylesheets=[dbc.themes.DARKLY],
            title="OI Gravity Dashboard"
        )
        self.app = app

        # =====================================================================
        # Layout
        # =====================================================================
        app.layout = dbc.Container([
            # Header
            dbc.Row([
                dbc.Col([
                    html.H2("OI GRAVITY STRATEGY DASHBOARD",
                             style={"color": THEME["text"], "fontWeight": "bold", "margin": "0"}),
                    html.Span(f"Mode: {mode.upper()}", className="badge bg-info ms-2",
                              style={"fontSize": "14px"}),
                ], width=8),
                dbc.Col([
                    html.Div([
                        html.Span(f"Trades: {metrics.get('total_trades', 0)} | ",
                                  style={"color": THEME["muted"]}),
                        html.Span(f"Return: {metrics.get('total_return_pct', 0):+.2f}%",
                                  style={"color": THEME["buy"] if metrics.get('total_return_pct', 0) > 0
                                         else THEME["sell"]}),
                    ], style={"textAlign": "right", "paddingTop": "10px"})
                ], width=4),
            ], className="mb-3 mt-2", style={"borderBottom": f"1px solid {THEME['grid']}",
                                               "paddingBottom": "10px"}),

            # Signal Summary Cards
            dbc.Row([
                dbc.Col(self._card("Initial Capital",
                                    f"${metrics.get('initial_capital', 0):,.0f}",
                                    THEME["muted"]), width=3),
                dbc.Col(self._card("Final Capital",
                                    f"${metrics.get('final_capital', 0):,.0f}",
                                    THEME["buy"] if metrics.get('total_return', 0) > 0
                                    else THEME["sell"]), width=3),
                dbc.Col(self._card("Win Rate",
                                    f"{metrics.get('win_rate', 0):.1f}%",
                                    THEME["buy"] if metrics.get('win_rate', 0) > 55
                                    else THEME["neutral"]), width=3),
                dbc.Col(self._card("Max Drawdown",
                                    f"{metrics.get('max_drawdown_pct', 0):.2f}%",
                                    THEME["sell"] if metrics.get('max_drawdown_pct', 0) > 10
                                    else THEME["neutral"]), width=3),
            ], className="mb-3"),

            # Main Chart
            dbc.Row([
                dbc.Col([
                    dcc.Graph(
                        id="main-chart",
                        figure=self._build_main_chart(data_15m, trades),
                        style={"height": f"{self.dash_config.get('chart_height', 600)}px"}
                    )
                ], width=12),
            ], className="mb-3"),

            # Middle Row: Trade details + Risk metrics
            dbc.Row([
                # Trade Signal Panel
                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("TRADE SIGNAL PANEL", style={"color": THEME["neutral"],
                                                                      "fontWeight": "bold"}),
                        dbc.CardBody([
                            html.Div(id="trade-signal-content",
                                     children=self._build_trade_list(trades)),
                        ], style={"maxHeight": "400px", "overflowY": "auto"})
                    ], color="dark", outline=True)
                ], width=6),

                # Risk / Account Panel
                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("RISK & ACCOUNT STATUS", style={"color": THEME["neutral"],
                                                                         "fontWeight": "bold"}),
                        dbc.CardBody([
                            self._build_risk_panel(metrics),
                        ])
                    ], color="dark", outline=True)
                ], width=6),
            ], className="mb-3"),

            # Bottom Row: Setup breakdown + Equity mini + Metrics
            dbc.Row([
                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("SETUP BREAKDOWN", style={"color": THEME["neutral"],
                                                                    "fontWeight": "bold"}),
                        dbc.CardBody([
                            dcc.Graph(
                                id="setup-chart",
                                figure=self._build_setup_chart(metrics),
                                style={"height": "300px"}
                            )
                        ])
                    ], color="dark", outline=True)
                ], width=4),

                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("EQUITY & DRAWDOWN", style={"color": THEME["neutral"],
                                                                      "fontWeight": "bold"}),
                        dbc.CardBody([
                            dcc.Graph(
                                id="equity-dd-chart",
                                figure=self._build_equity_dd_chart(equity_curve),
                                style={"height": "300px"}
                            )
                        ])
                    ], color="dark", outline=True)
                ], width=4),

                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("DETAILED METRICS", style={"color": THEME["neutral"],
                                                                     "fontWeight": "bold"}),
                        dbc.CardBody([
                            self._build_metrics_table(metrics),
                        ], style={"maxHeight": "350px", "overflowY": "auto"})
                    ], color="dark", outline=True)
                ], width=4),
            ]),

            # Footer
            dbc.Row([
                dbc.Col([
                    html.Hr(style={"borderColor": THEME["grid"]}),
                    html.P("OI Gravity Strategy Dashboard | Backtest Mode",
                           style={"color": THEME["muted"], "textAlign": "center",
                                  "fontSize": "12px"}),
                ])
            ], className="mt-3"),

            # Auto-refresh interval (10s) — updates trade panel from disk
            dcc.Interval(id="trades-refresh", interval=10_000, n_intervals=0),

        ], fluid=True, style={"backgroundColor": THEME["background"],
                                "minHeight": "100vh", "padding": "20px"})

        # =====================================================================
        # Callback: reload trade panel from results/trades.csv every 10s
        # =====================================================================
        from pathlib import Path

        @app.callback(
            Output("trade-signal-content", "children"),
            Input("trades-refresh", "n_intervals"),
        )
        def refresh_trade_panel(_):
            csv_path = Path("results/trades.csv")
            if not csv_path.exists():
                try:
                    from dash import html as _html
                except ImportError:
                    return []
                return _html.P("No trades yet", style={"color": THEME["muted"]})
            try:
                fresh_df = pd.read_csv(csv_path)
                fresh_trades = fresh_df.to_dict("records")
            except Exception:
                fresh_trades = []
            return self._build_trade_list(fresh_trades)

        logger.info(f"Dashboard starting at http://localhost:{port}")
        app.run(debug=debug, port=port)

    # =========================================================================
    # Component Builders
    # =========================================================================

    def _card(self, title: str, value: str, color: str):
        """Build a metric summary card."""
        try:
            import dash_bootstrap_components as dbc
            from dash import html
        except ImportError:
            return None

        return dbc.Card([
            dbc.CardBody([
                html.P(title, style={"color": THEME["muted"], "fontSize": "12px",
                                     "marginBottom": "4px"}),
                html.H4(value, style={"color": color, "fontWeight": "bold",
                                      "marginBottom": "0"}),
            ])
        ], color="dark", outline=True, style={"backgroundColor": THEME["card_bg"]})

    def _build_main_chart(self, df: pd.DataFrame, trades: List[dict]):
        """Build interactive candlestick chart with trades."""
        try:
            import plotly.graph_objects as go
            from plotly.subplots import make_subplots
        except ImportError:
            return {}

        if df.empty:
            return go.Figure()

        # Limit to last 500 bars for performance
        chart_df = df.tail(500).reset_index(drop=True)

        fig = make_subplots(
            rows=3, cols=1,
            shared_xaxes=True,
            vertical_spacing=0.03,
            row_heights=[0.65, 0.15, 0.20],
            subplot_titles=("BTC/USDT Price", "RSI(14)", "Volume"),
        )

        # Candlestick
        fig.add_trace(go.Candlestick(
            x=chart_df["timestamp"],
            open=chart_df["open"],
            high=chart_df["high"],
            low=chart_df["low"],
            close=chart_df["close"],
            name="BTC",
            increasing_line_color=THEME["buy"],
            decreasing_line_color=THEME["sell"],
        ), row=1, col=1)

        # Bollinger Bands
        if "bb_upper" in chart_df.columns:
            fig.add_trace(go.Scatter(
                x=chart_df["timestamp"], y=chart_df["bb_upper"],
                mode="lines", line=dict(color="#4488ff", width=0.5, dash="dot"),
                name="BB Upper", showlegend=False
            ), row=1, col=1)
            fig.add_trace(go.Scatter(
                x=chart_df["timestamp"], y=chart_df["bb_lower"],
                mode="lines", line=dict(color="#4488ff", width=0.5, dash="dot"),
                name="BB Lower", fill="tonexty", fillcolor="rgba(68,136,255,0.05)",
                showlegend=False
            ), row=1, col=1)

        # Trade markers
        for t in trades[-30:]:  # Last 30 trades
            entry_time = t.get("entry_time")
            exit_time = t.get("exit_time")
            if entry_time is None:
                continue

            color = THEME["buy"] if t["direction"] == "LONG" else THEME["sell"]
            symbol = "triangle-up" if t["direction"] == "LONG" else "triangle-down"
            pnl = t.get("total_pnl", 0)

            fig.add_trace(go.Scatter(
                x=[entry_time], y=[t["entry_price"]],
                mode="markers+text",
                marker=dict(symbol=symbol, size=12, color=color),
                text=[f"{t['setup']}{t['direction'][0]}"],
                textposition="top center",
                textfont=dict(size=8, color=color),
                name=f"{t['setup']} {t['direction']}",
                showlegend=False,
            ), row=1, col=1)

            if exit_time and t.get("exit_price"):
                pnl_color = THEME["buy"] if pnl > 0 else THEME["sell"]
                fig.add_trace(go.Scatter(
                    x=[exit_time], y=[t["exit_price"]],
                    mode="markers+text",
                    marker=dict(symbol="x", size=8, color=pnl_color),
                    text=[f"${pnl:+.0f}"],
                    textposition="bottom center",
                    textfont=dict(size=7, color=pnl_color),
                    showlegend=False,
                ), row=1, col=1)

        # RSI
        if "rsi" in chart_df.columns:
            fig.add_trace(go.Scatter(
                x=chart_df["timestamp"], y=chart_df["rsi"],
                mode="lines", line=dict(color=THEME["neutral"], width=1),
                name="RSI"
            ), row=2, col=1)
            fig.add_hline(y=70, line_dash="dash", line_color=THEME["sell"],
                          opacity=0.3, row=2, col=1)
            fig.add_hline(y=30, line_dash="dash", line_color=THEME["buy"],
                          opacity=0.3, row=2, col=1)

        # Volume
        vol_colors = [THEME["buy"] if chart_df.iloc[i]["close"] >= chart_df.iloc[i]["open"]
                       else THEME["sell"] for i in range(len(chart_df))]
        fig.add_trace(go.Bar(
            x=chart_df["timestamp"], y=chart_df["volume"],
            marker_color=vol_colors, opacity=0.5, name="Volume"
        ), row=3, col=1)

        if "volume_sma" in chart_df.columns:
            fig.add_trace(go.Scatter(
                x=chart_df["timestamp"], y=chart_df["volume_sma"],
                mode="lines", line=dict(color=THEME["neutral"], width=1, dash="dot"),
                name="Vol SMA(20)"
            ), row=3, col=1)

        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=THEME["background"],
            plot_bgcolor=THEME["card_bg"],
            showlegend=False,
            xaxis_rangeslider_visible=False,
            margin=dict(l=60, r=20, t=40, b=20),
        )

        return fig

    def _build_trade_list(self, trades: List[dict]):
        """Build trade history list."""
        try:
            from dash import html
            import dash_bootstrap_components as dbc
        except ImportError:
            return []

        if not trades:
            return html.P("No trades", style={"color": THEME["muted"]})

        items = []
        for i, t in enumerate(trades[-20:]):  # Last 20 trades
            pnl = t.get("total_pnl", 0)
            color = THEME["buy"] if pnl > 0 else THEME["sell"]
            direction_badge = "LONG" if t["direction"] == "LONG" else "SHORT"
            badge_color = "success" if t["direction"] == "LONG" else "danger"

            setup_name = {"A": "Magnet Pull", "B": "Breakout", "C": "Div Fade"}.get(
                t.get("setup", "?"), t.get("setup", "?"))

            hold = t.get("hold_time_hours", 0)
            reason = t.get("exit_reason", "")

            items.append(
                dbc.ListGroupItem([
                    html.Div([
                        dbc.Badge(direction_badge, color=badge_color, className="me-2"),
                        dbc.Badge(f"Setup {t.get('setup', '?')}", color="info", className="me-2"),
                        html.Span(f"${t.get('entry_price', 0):,.0f}",
                                  style={"color": THEME["text"], "fontSize": "13px"}),
                        html.Span(f"  ->  ", style={"color": THEME["muted"]}),
                        html.Span(f"${t.get('exit_price', 0):,.0f}",
                                  style={"color": THEME["text"], "fontSize": "13px"}),
                        html.Span(f"  |  {hold:.1f}h  |  ",
                                  style={"color": THEME["muted"], "fontSize": "12px"}),
                        html.Span(f"${pnl:+,.2f}", style={"color": color, "fontWeight": "bold"}),
                    ]),
                    html.Small(f"Conf: {t.get('confidence', 0)} | {reason}",
                               style={"color": THEME["muted"]}),
                ], style={"backgroundColor": THEME["card_bg"], "borderColor": THEME["grid"],
                           "padding": "8px"})
            )

        return dbc.ListGroup(items)

    def _build_risk_panel(self, metrics: dict):
        """Build risk and account status panel."""
        try:
            from dash import html
            import dash_bootstrap_components as dbc
        except ImportError:
            return []

        risk_status = self.strategy.risk_manager.get_risk_status()

        rows = [
            ("Capital", f"${risk_status.get('capital', 0):,.2f}"),
            ("Peak Capital", f"${risk_status.get('peak_capital', 0):,.2f}"),
            ("Current Drawdown", f"{risk_status.get('drawdown_pct', 0):.2f}%"),
            ("Drawdown Tier", risk_status.get("drawdown_tier", "N/A")),
            ("Sharpe Ratio", f"{metrics.get('sharpe_ratio', 0):.2f}"),
            ("Sortino Ratio", f"{metrics.get('sortino_ratio', 0):.2f}"),
            ("Profit Factor", f"{metrics.get('profit_factor', 0):.2f}"),
            ("Calmar Ratio", f"{metrics.get('calmar_ratio', 0):.2f}"),
            ("Total Fees Paid", f"${metrics.get('total_fees', 0):,.2f}"),
            ("Avg Hold Time", f"{metrics.get('avg_hold_time_hours', 0):.1f}h"),
            ("Max Consec Wins", f"{metrics.get('max_consecutive_wins', 0)}"),
            ("Max Consec Losses", f"{metrics.get('max_consecutive_losses', 0)}"),
        ]

        table_rows = []
        for label, value in rows:
            table_rows.append(html.Tr([
                html.Td(label, style={"color": THEME["muted"], "fontSize": "12px",
                                      "padding": "4px 8px"}),
                html.Td(value, style={"color": THEME["text"], "fontSize": "12px",
                                      "padding": "4px 8px", "textAlign": "right"}),
            ]))

        return html.Table(
            [html.Tbody(table_rows)],
            style={"width": "100%", "borderCollapse": "collapse"}
        )

    def _build_setup_chart(self, metrics: dict):
        """Build setup breakdown chart."""
        try:
            import plotly.graph_objects as go
        except ImportError:
            return {}

        setup_data = metrics.get("setup_breakdown", {})
        if not setup_data:
            return go.Figure()

        names = []
        pnls = []
        win_rates = []
        counts = []
        for s in ["A", "B", "C"]:
            if s in setup_data:
                names.append({"A": "Magnet Pull", "B": "Breakout", "C": "Div Fade"}[s])
                pnls.append(setup_data[s]["total_pnl"])
                win_rates.append(setup_data[s]["win_rate"])
                counts.append(setup_data[s]["count"])

        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=names, y=pnls, name="P&L",
            marker_color=[THEME["buy"] if p > 0 else THEME["sell"] for p in pnls],
            text=[f"${p:,.0f}<br>{c} trades<br>{wr:.0f}% WR"
                  for p, c, wr in zip(pnls, counts, win_rates)],
            textposition="auto",
            textfont=dict(size=10, color=THEME["text"]),
        ))

        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=THEME["background"],
            plot_bgcolor=THEME["card_bg"],
            margin=dict(l=40, r=20, t=20, b=40),
            yaxis_title="P&L ($)",
        )
        return fig

    def _build_equity_dd_chart(self, equity_curve: pd.DataFrame):
        """Build combined equity and drawdown chart."""
        try:
            import plotly.graph_objects as go
            from plotly.subplots import make_subplots
        except ImportError:
            return {}

        if equity_curve.empty:
            return go.Figure()

        fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                             vertical_spacing=0.05, row_heights=[0.7, 0.3])

        equity = equity_curve["equity"].values
        fig.add_trace(go.Scatter(
            y=equity, mode="lines", name="Equity",
            line=dict(color=THEME["equity"], width=1.5),
        ), row=1, col=1)

        peak = np.maximum.accumulate(equity)
        dd = -(peak - equity) / peak * 100
        fig.add_trace(go.Scatter(
            y=dd, mode="lines", name="Drawdown",
            line=dict(color=THEME["sell"], width=1),
            fill="tozeroy", fillcolor="rgba(255,68,68,0.15)",
        ), row=2, col=1)

        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=THEME["background"],
            plot_bgcolor=THEME["card_bg"],
            showlegend=False,
            margin=dict(l=40, r=20, t=10, b=20),
        )
        return fig

    def _build_metrics_table(self, metrics: dict):
        """Build detailed metrics table."""
        try:
            from dash import html
        except ImportError:
            return []

        rows_data = [
            ("Total Return", f"${metrics.get('total_return', 0):,.2f}"),
            ("Return %", f"{metrics.get('total_return_pct', 0):+.2f}%"),
            ("Total Trades", f"{metrics.get('total_trades', 0)}"),
            ("Winning Trades", f"{metrics.get('winning_trades', 0)}"),
            ("Losing Trades", f"{metrics.get('losing_trades', 0)}"),
            ("Win Rate", f"{metrics.get('win_rate', 0):.1f}%"),
            ("Profit Factor", f"{metrics.get('profit_factor', 0):.2f}"),
            ("Avg Win", f"${metrics.get('avg_win', 0):,.2f}"),
            ("Avg Loss", f"${metrics.get('avg_loss', 0):,.2f}"),
            ("Best Trade", f"${metrics.get('best_trade', 0):,.2f}"),
            ("Worst Trade", f"${metrics.get('worst_trade', 0):,.2f}"),
            ("Max Drawdown", f"{metrics.get('max_drawdown_pct', 0):.2f}%"),
            ("Sharpe Ratio", f"{metrics.get('sharpe_ratio', 0):.2f}"),
            ("Sortino Ratio", f"{metrics.get('sortino_ratio', 0):.2f}"),
            ("Calmar Ratio", f"{metrics.get('calmar_ratio', 0):.2f}"),
            ("Recovery Factor", f"{metrics.get('recovery_factor', 0):.2f}"),
            ("Avg Hold Time", f"{metrics.get('avg_hold_time_hours', 0):.1f}h"),
            ("Total Fees", f"${metrics.get('total_fees', 0):,.2f}"),
        ]

        table_rows = []
        for label, value in rows_data:
            table_rows.append(html.Tr([
                html.Td(label, style={"color": THEME["muted"], "fontSize": "11px",
                                      "padding": "3px 6px", "borderBottom": f"1px solid {THEME['grid']}"}),
                html.Td(value, style={"color": THEME["text"], "fontSize": "11px",
                                      "padding": "3px 6px", "textAlign": "right",
                                      "borderBottom": f"1px solid {THEME['grid']}"}),
            ]))

        return html.Table(
            [html.Tbody(table_rows)],
            style={"width": "100%", "borderCollapse": "collapse"}
        )

    # =========================================================================
    # LIVE MODE — layout + callbacks
    # =========================================================================

    def _build_live_layout(self):
        """Build the full live-mode Dash layout (called once at startup)."""
        try:
            import dash_bootstrap_components as dbc
            from dash import html, dcc
        except ImportError:
            return None

        return dbc.Container([
            # --- Header ---
            dbc.Row([
                dbc.Col([
                    html.H2("OI GRAVITY — LIVE",
                            style={"color": THEME["text"], "fontWeight": "bold",
                                   "margin": "0", "display": "inline-block"}),
                    html.Span("LIVE", className="badge bg-danger ms-3",
                              style={"fontSize": "14px", "verticalAlign": "middle"}),
                ], width=4),
                dbc.Col(html.Div(id="live-price-bar",
                                 style={"textAlign": "center"}), width=5),
                dbc.Col(html.Div(id="live-meta-bar",
                                 style={"textAlign": "right", "fontSize": "11px",
                                        "color": THEME["muted"], "paddingTop": "8px"}),
                        width=3),
            ], className="mb-2 mt-2",
               style={"borderBottom": f"1px solid {THEME['grid']}",
                      "paddingBottom": "10px"}),

            # --- Main row: Signal Panel (left, prominent) + OHLCV Chart (right) ---
            dbc.Row([
                # Signal Panel — moved left so it's seen immediately
                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("CURRENT SIGNAL",
                                       style={"color": THEME["neutral"],
                                              "fontWeight": "bold",
                                              "fontSize": "13px"}),
                        dbc.CardBody(
                            html.Div(id="live-signal-panel"),
                            style={"overflowY": "auto", "maxHeight": "490px",
                                   "padding": "12px"},
                        ),
                    ], color="dark", outline=True,
                       style={"minHeight": "540px",
                              "borderColor": THEME["buy"] + "55"}),
                ], width=5),

                # OHLCV Chart
                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("BTC/USDT 15m  •  LIVE",
                                       style={"color": THEME["neutral"],
                                              "fontWeight": "bold"}),
                        dbc.CardBody([
                            dcc.Graph(id="live-ohlcv-chart",
                                      style={"height": "490px"},
                                      config={"displayModeBar": False}),
                        ], style={"padding": "4px"}),
                    ], color="dark", outline=True),
                ], width=7),
            ], className="mb-3"),

            # --- Bottom row: OI Wall + OI Analytics + Max Pain ---
            dbc.Row([
                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("OPTIONS OI WALL  •  LIVE",
                                       style={"color": THEME["neutral"],
                                              "fontWeight": "bold"}),
                        dbc.CardBody([
                            dcc.Graph(id="live-oi-wall-chart",
                                      style={"height": "300px"},
                                      config={"displayModeBar": False}),
                        ], style={"padding": "4px"}),
                    ], color="dark", outline=True),
                ], width=4),

                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("OI ANALYTICS",
                                       style={"color": THEME["neutral"],
                                              "fontWeight": "bold"}),
                        dbc.CardBody(
                            html.Div(id="live-oi-analytics"),
                            style={"overflowY": "auto", "maxHeight": "320px"},
                        ),
                    ], color="dark", outline=True),
                ], width=4),

                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader("MAX PAIN HISTORY  •  48h",
                                       style={"color": THEME["neutral"],
                                              "fontWeight": "bold"}),
                        dbc.CardBody([
                            dcc.Graph(id="live-maxpain-chart",
                                      style={"height": "300px"},
                                      config={"displayModeBar": False}),
                        ], style={"padding": "4px"}),
                    ], color="dark", outline=True),
                ], width=4),
            ]),

            dbc.Row([dbc.Col([
                html.Hr(style={"borderColor": THEME["grid"]}),
                html.P("OI Gravity Strategy — Live Dashboard  |  "
                       "Data: Binance Futures + Deribit Options + Local DB",
                       style={"color": THEME["muted"], "textAlign": "center",
                              "fontSize": "11px"}),
            ])], className="mt-2"),

            # Refresh intervals
            dcc.Interval(id="live-fast-interval",  interval=15_000,  n_intervals=0),
            dcc.Interval(id="live-slow-interval",  interval=60_000,  n_intervals=0),
            dcc.Interval(id="live-db-interval",    interval=300_000, n_intervals=0),

        ], fluid=True,
           style={"backgroundColor": THEME["background"],
                  "minHeight": "100vh", "padding": "20px"})

    def _register_live_callbacks(self, app):
        """Register all live-mode Dash callbacks."""
        from dash.dependencies import Input, Output
        engine = self.live_engine

        @app.callback(
            [Output("live-price-bar", "children"),
             Output("live-meta-bar",  "children")],
            Input("live-fast-interval", "n_intervals"),
        )
        def update_price_bar(_):
            try:
                from dash import html
                state  = engine.get_state()
                price  = state.get("price", 0.0)
                chg    = state.get("price_change_pct", 0.0)
                high   = state.get("price_high_24h", 0.0)
                low    = state.get("price_low_24h", 0.0)
                fr     = state.get("funding_rate", 0.0)
                upd    = state.get("last_price_update")
                upd_s  = upd.strftime("%H:%M:%S UTC") if upd else "—"

                chg_color = THEME["buy"] if chg >= 0 else THEME["sell"]
                chg_sign  = "+" if chg >= 0 else ""

                price_bar = html.Div([
                    html.Span(f"${price:,.0f} ",
                              style={"color": THEME["text"], "fontSize": "28px",
                                     "fontWeight": "bold", "fontFamily": "monospace"}),
                    html.Span(f"{chg_sign}{chg:.2f}%",
                              style={"color": chg_color, "fontSize": "16px",
                                     "fontWeight": "bold"}),
                    html.Span(f"  |  H: ${high:,.0f}  L: ${low:,.0f}",
                              style={"color": THEME["muted"], "fontSize": "13px",
                                     "marginLeft": "16px"}),
                    html.Span(
                        f"  |  Funding: {fr*100:+.4f}%",
                        style={
                            "color": (THEME["neutral"] if abs(fr) < 0.0005
                                      else THEME["sell"] if fr > 0 else THEME["buy"]),
                            "fontSize": "13px",
                        },
                    ),
                ], style={"paddingTop": "8px"})

                oi_upd   = state.get("last_oi_update")
                oi_upd_s = oi_upd.strftime("%H:%M:%S UTC") if oi_upd else "—"
                db_stats = state.get("db_stats", {})
                n_snaps  = db_stats.get("n_snapshots", 0)

                meta_bar = [
                    html.Div(f"Price: {upd_s}"),
                    html.Div(f"OI:    {oi_upd_s}"),
                    html.Div(f"DB:    {n_snaps:,} snaps"),
                ]
                return price_bar, meta_bar

            except Exception as exc:
                from dash import html
                return html.Span(f"Error: {exc}", style={"color": THEME["sell"]}), ""

        @app.callback(
            Output("live-ohlcv-chart", "figure"),
            Input("live-slow-interval", "n_intervals"),
        )
        def update_ohlcv_chart(_):
            try:
                state  = engine.get_state()
                return self._build_live_ohlcv_chart(
                    state.get("ohlcv_15m", pd.DataFrame()),
                    state.get("signal"),
                    state.get("oi_map"),
                )
            except Exception as exc:
                import plotly.graph_objects as go
                return go.Figure().update_layout(
                    template="plotly_dark", paper_bgcolor=THEME["background"],
                    annotations=[dict(text=str(exc), xref="paper", yref="paper",
                                      x=0.5, y=0.5, showarrow=False,
                                      font=dict(color=THEME["sell"]))]
                )

        @app.callback(
            Output("live-oi-wall-chart", "figure"),
            Input("live-slow-interval", "n_intervals"),
        )
        def update_oi_wall(_):
            try:
                state = engine.get_state()
                return self._build_oi_wall_chart(
                    state.get("oi_df", pd.DataFrame()),
                    state.get("price", 0.0),
                    state.get("oi_map"),
                )
            except Exception:
                import plotly.graph_objects as go
                return go.Figure().update_layout(template="plotly_dark",
                                                 paper_bgcolor=THEME["background"])

        @app.callback(
            Output("live-signal-panel", "children"),
            Input("live-fast-interval", "n_intervals"),
        )
        def update_signal_panel(_):
            try:
                state = engine.get_state()
                return self._build_live_signal_panel(
                    state.get("signal"), state.get("price", 0.0)
                )
            except Exception as exc:
                from dash import html
                return html.P(str(exc), style={"color": THEME["sell"]})

        @app.callback(
            Output("live-oi-analytics", "children"),
            Input("live-slow-interval", "n_intervals"),
        )
        def update_oi_analytics(_):
            try:
                state = engine.get_state()
                return self._build_oi_analytics_panel(
                    state.get("oi_map"),
                    state.get("oi_df", pd.DataFrame()),
                    state.get("db_stats", {}),
                )
            except Exception as exc:
                from dash import html
                return html.P(str(exc), style={"color": THEME["sell"]})

        @app.callback(
            Output("live-maxpain-chart", "figure"),
            Input("live-db-interval", "n_intervals"),
        )
        def update_maxpain_chart(_):
            try:
                state = engine.get_state()
                return self._build_maxpain_history_chart(
                    state.get("max_pain_series", pd.DataFrame()),
                    state.get("price", 0.0),
                )
            except Exception:
                import plotly.graph_objects as go
                return go.Figure().update_layout(template="plotly_dark",
                                                 paper_bgcolor=THEME["background"])

    # =========================================================================
    # Live Chart Builders
    # =========================================================================

    def _build_live_ohlcv_chart(self, df: pd.DataFrame, signal=None, oi_map=None):
        """Candlestick + RSI + Volume chart with OI levels and signal overlay."""
        try:
            import plotly.graph_objects as go
            from plotly.subplots import make_subplots
        except ImportError:
            return {}

        if df.empty:
            return go.Figure().update_layout(
                template="plotly_dark", paper_bgcolor=THEME["background"],
                annotations=[dict(text="Fetching candles…", xref="paper",
                                  yref="paper", x=0.5, y=0.5, showarrow=False,
                                  font=dict(color=THEME["muted"], size=18))]
            )

        chart_df = df.tail(200).reset_index(drop=True)

        fig = make_subplots(
            rows=3, cols=1, shared_xaxes=True,
            vertical_spacing=0.02,
            row_heights=[0.65, 0.15, 0.20],
        )

        fig.add_trace(go.Candlestick(
            x=chart_df["timestamp"],
            open=chart_df["open"], high=chart_df["high"],
            low=chart_df["low"],   close=chart_df["close"],
            name="BTC",
            increasing_line_color=THEME["buy"],
            decreasing_line_color=THEME["sell"],
        ), row=1, col=1)

        if "bb_upper" in chart_df.columns:
            fig.add_trace(go.Scatter(
                x=chart_df["timestamp"], y=chart_df["bb_upper"],
                mode="lines", line=dict(color="#4488ff", width=0.8, dash="dot"),
                showlegend=False,
            ), row=1, col=1)
            fig.add_trace(go.Scatter(
                x=chart_df["timestamp"], y=chart_df["bb_lower"],
                mode="lines", line=dict(color="#4488ff", width=0.8, dash="dot"),
                fill="tonexty", fillcolor="rgba(68,136,255,0.04)",
                showlegend=False,
            ), row=1, col=1)

        if "ema_20" in chart_df.columns:
            fig.add_trace(go.Scatter(
                x=chart_df["timestamp"], y=chart_df["ema_20"],
                mode="lines", line=dict(color=THEME["neutral"], width=1),
                showlegend=False,
            ), row=1, col=1)

        # OI key levels
        if oi_map and oi_map.levels:
            level_colors = {
                "PUT_WALL":  THEME["put_wall"],
                "CALL_WALL": THEME["call_wall"],
                "FORTRESS":  THEME["fortress"],
            }
            for lvl in oi_map.levels[:8]:
                ltype  = lvl.get("classification", "")
                lcolor = level_colors.get(ltype, THEME["muted"])
                fig.add_hline(
                    y=lvl["strike"], line_dash="dot", line_color=lcolor,
                    opacity=0.5, row=1, col=1,
                    annotation_text=f"{ltype[0]} ${lvl['strike']:,.0f}",
                    annotation_font=dict(color=lcolor, size=9),
                    annotation_position="left",
                )

        if oi_map and oi_map.max_pain:
            fig.add_hline(
                y=oi_map.max_pain, line_dash="dash",
                line_color=THEME["max_pain"], opacity=0.8, row=1, col=1,
                annotation_text=f"MaxPain ${oi_map.max_pain:,.0f}",
                annotation_font=dict(color=THEME["max_pain"], size=9),
                annotation_position="right",
            )

        if signal:
            sig_color = THEME["buy"] if signal.direction == "LONG" else THEME["sell"]
            sym = "triangle-up" if signal.direction == "LONG" else "triangle-down"
            fig.add_trace(go.Scatter(
                x=[chart_df["timestamp"].iloc[-1]], y=[signal.entry_price],
                mode="markers+text",
                marker=dict(symbol=sym, size=16, color=sig_color),
                text=[f"  {signal.setup} {signal.direction}"],
                textposition="middle right",
                textfont=dict(size=11, color=sig_color),
                showlegend=False,
            ), row=1, col=1)
            if signal.stop_loss:
                fig.add_hline(y=signal.stop_loss, line_dash="dash",
                              line_color=THEME["sell"], opacity=0.6, row=1, col=1)
            for tp in signal.take_profits:
                if tp.get("price"):
                    fig.add_hline(y=tp["price"], line_dash="dot",
                                  line_color=THEME["buy"], opacity=0.5, row=1, col=1)

        if "rsi" in chart_df.columns:
            fig.add_trace(go.Scatter(
                x=chart_df["timestamp"], y=chart_df["rsi"],
                mode="lines", line=dict(color=THEME["neutral"], width=1),
                name="RSI",
            ), row=2, col=1)
            fig.add_hline(y=70, line_dash="dash", line_color=THEME["sell"],
                          opacity=0.3, row=2, col=1)
            fig.add_hline(y=30, line_dash="dash", line_color=THEME["buy"],
                          opacity=0.3, row=2, col=1)

        vol_colors = [
            THEME["buy"] if chart_df.iloc[i]["close"] >= chart_df.iloc[i]["open"]
            else THEME["sell"]
            for i in range(len(chart_df))
        ]
        fig.add_trace(go.Bar(
            x=chart_df["timestamp"], y=chart_df["volume"],
            marker_color=vol_colors, opacity=0.5, showlegend=False,
        ), row=3, col=1)

        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=THEME["background"],
            plot_bgcolor=THEME["card_bg"],
            showlegend=False,
            xaxis_rangeslider_visible=False,
            margin=dict(l=60, r=80, t=20, b=20),
        )
        return fig

    def _build_oi_wall_chart(self, oi_df: pd.DataFrame, price: float, oi_map=None):
        """Horizontal bar chart: put OI (green, left) vs call OI (red, right) per strike."""
        try:
            import plotly.graph_objects as go
        except ImportError:
            return {}

        if oi_df.empty:
            return go.Figure().update_layout(
                template="plotly_dark", paper_bgcolor=THEME["background"],
                annotations=[dict(text="Fetching OI…", xref="paper", yref="paper",
                                  x=0.5, y=0.5, showarrow=False,
                                  font=dict(color=THEME["muted"], size=16))]
            )

        df = oi_df.copy()
        if price > 0:
            df = df[(df["strike"] >= price * 0.92) & (df["strike"] <= price * 1.08)]
        if df.empty:
            df = oi_df.copy()

        df = df.sort_values("strike").reset_index(drop=True)
        labels   = [f"${s:,.0f}" for s in df["strike"].values]
        call_oi  = df["call_oi"].values
        put_oi   = df["put_oi"].values

        fig = go.Figure()
        fig.add_trace(go.Bar(
            y=labels, x=[-v for v in put_oi],
            orientation="h", name="Put OI",
            marker_color=THEME["put_wall"], opacity=0.8,
        ))
        fig.add_trace(go.Bar(
            y=labels, x=call_oi,
            orientation="h", name="Call OI",
            marker_color=THEME["call_wall"], opacity=0.8,
        ))

        if oi_map and oi_map.max_pain:
            mp_label = f"${oi_map.max_pain:,.0f}"
            if mp_label in labels:
                fig.add_hline(
                    y=mp_label, line_dash="dash",
                    line_color=THEME["max_pain"], opacity=0.8,
                    annotation_text=f"  MaxPain ${oi_map.max_pain:,.0f}",
                    annotation_font=dict(color=THEME["max_pain"], size=9),
                )

        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=THEME["background"],
            plot_bgcolor=THEME["card_bg"],
            barmode="overlay",
            showlegend=True,
            legend=dict(orientation="h", yanchor="bottom", y=1.01,
                        xanchor="right", x=1,
                        font=dict(color=THEME["text"], size=10)),
            margin=dict(l=80, r=20, t=20, b=20),
            xaxis=dict(title="OI (BTC contracts)", gridcolor=THEME["grid"]),
            yaxis=dict(gridcolor=THEME["grid"]),
        )
        return fig

    def _build_live_signal_panel(self, signal, price: float):
        """Signal card showing direction, entry, SL, TPs, confidence."""
        try:
            from dash import html
            import dash_bootstrap_components as dbc
        except ImportError:
            return []

        if signal is None:
            return html.Div([
                html.Div("—", style={"fontSize": "48px", "color": THEME["muted"],
                                     "textAlign": "center", "lineHeight": "1"}),
                html.Div("NO ACTIVE SIGNAL",
                         style={"color": THEME["muted"], "fontSize": "16px",
                                "textAlign": "center", "fontWeight": "bold",
                                "marginTop": "8px"}),
                html.P("Scanning for setup conditions…",
                       style={"color": THEME["muted"], "textAlign": "center",
                              "fontSize": "12px", "marginTop": "4px"}),
            ], style={"padding": "40px 0"})

        dir_color  = THEME["buy"] if signal.direction == "LONG" else THEME["sell"]
        conf_color = THEME["sell"]
        conf_pct   = int(signal.confidence / 7 * 100) if signal.confidence else 0
        if conf_pct >= 70:
            conf_color = THEME["buy"]
        elif conf_pct >= 40:
            conf_color = THEME["neutral"]

        dir_arrow  = "▲" if signal.direction == "LONG" else "▼"
        setup_name = {"A": "OI Magnet Pull", "B": "OI Breakout Cascade",
                      "C": "OI Divergence Fade"}.get(signal.setup, signal.setup)

        # R:R from first TP
        rr_str = "—"
        if signal.take_profits:
            tp1_price = signal.take_profits[0].get("price", 0)
            if tp1_price and signal.stop_loss and signal.entry_price:
                reward = abs(tp1_price - signal.entry_price)
                risk   = abs(signal.entry_price - signal.stop_loss)
                if risk > 0:
                    rr_str = f"{reward / risk:.1f}:1"

        # Distance from current price to entry
        dist_str = ""
        if price and signal.entry_price:
            d = (price - signal.entry_price) / signal.entry_price * 100
            dist_str = f"({d:+.2f}% from now)"

        # Build TP rows
        tp_rows = []
        for i, tp in enumerate(signal.take_profits, 1):
            tp_price   = tp.get("price", 0)
            tp_pct_sz  = tp.get("pct", 0)
            trail_mark = " ⟳" if tp.get("trail") else ""
            if tp_price:
                move_pct = abs(tp_price - signal.entry_price) / signal.entry_price * 100
                tp_rows.append(html.Tr([
                    html.Td(f"TP{i} ({tp_pct_sz:.0f}%){trail_mark}",
                            style={"color": THEME["muted"], "fontSize": "11px",
                                   "padding": "3px 8px"}),
                    html.Td(f"${tp_price:,.2f}",
                            style={"color": THEME["buy"], "fontSize": "13px",
                                   "padding": "3px 8px", "fontFamily": "monospace",
                                   "fontWeight": "bold"}),
                    html.Td(f"+{move_pct:.2f}%",
                            style={"color": THEME["buy"], "fontSize": "10px",
                                   "padding": "3px 8px"}),
                ]))

        stop_pct_str = ""
        if signal.stop_loss and signal.entry_price:
            sp = abs(signal.entry_price - signal.stop_loss) / signal.entry_price * 100
            stop_pct_str = f"−{sp:.2f}%"

        return html.Div([
            # Direction banner
            html.Div([
                html.Span(f"{dir_arrow} {signal.direction}",
                          style={"color": dir_color, "fontSize": "30px",
                                 "fontWeight": "bold", "fontFamily": "monospace"}),
                html.Span(f"  Setup {signal.setup}",
                          style={"color": THEME["muted"], "fontSize": "15px",
                                 "marginLeft": "10px"}),
            ], style={"marginBottom": "4px"}),

            html.Div(setup_name,
                     style={"color": THEME["neutral"], "fontSize": "13px",
                            "marginBottom": "14px"}),

            # Confidence bar
            html.Div([
                html.Div([
                    html.Span(f"Confidence: {signal.confidence}/7  ({conf_pct}%)",
                              style={"color": THEME["muted"], "fontSize": "11px"}),
                    html.Span(f"  R:R {rr_str}",
                              style={"color": THEME["equity"], "fontSize": "13px",
                                     "fontWeight": "bold", "marginLeft": "12px"}),
                ], style={"marginBottom": "5px"}),
                dbc.Progress(value=conf_pct,
                             style={"height": "8px",
                                    "backgroundColor": THEME["grid"]},
                             color=("success" if conf_pct >= 70
                                    else "warning" if conf_pct >= 40 else "danger")),
            ], style={"marginBottom": "16px"}),

            # Entry / Stop / TPs table
            html.Table([html.Tbody([
                html.Tr([
                    html.Td("Entry",
                            style={"color": THEME["muted"], "padding": "4px 8px",
                                   "fontSize": "12px", "width": "80px"}),
                    html.Td(f"${signal.entry_price:,.2f}",
                            style={"color": THEME["text"], "padding": "4px 8px",
                                   "fontWeight": "bold", "fontFamily": "monospace",
                                   "fontSize": "15px"}),
                    html.Td(dist_str,
                            style={"color": THEME["muted"], "padding": "4px 8px",
                                   "fontSize": "10px"}),
                ]),
                html.Tr([
                    html.Td("Stop Loss",
                            style={"color": THEME["muted"], "padding": "4px 8px",
                                   "fontSize": "12px"}),
                    html.Td(f"${signal.stop_loss:,.2f}",
                            style={"color": THEME["sell"], "padding": "4px 8px",
                                   "fontFamily": "monospace", "fontSize": "15px",
                                   "fontWeight": "bold"}),
                    html.Td(stop_pct_str,
                            style={"color": THEME["sell"], "padding": "4px 8px",
                                   "fontSize": "10px"}),
                ]),
                *tp_rows,
            ])], style={"width": "100%", "borderCollapse": "collapse",
                        "borderTop": f"1px solid {THEME['grid']}",
                        "borderBottom": f"1px solid {THEME['grid']}",
                        "marginBottom": "14px", "padding": "4px 0"}),

            # Conditions
            html.Details([
                html.Summary(f"✓ {len(signal.conditions_met)} conditions met",
                             style={"color": THEME["buy"], "fontSize": "11px",
                                    "cursor": "pointer", "userSelect": "none",
                                    "marginBottom": "4px"}),
                html.Ul([html.Li(c, style={"color": THEME["buy"], "fontSize": "10px",
                                            "lineHeight": "1.7"})
                         for c in signal.conditions_met],
                        style={"paddingLeft": "16px", "marginTop": "4px"}),
            ], style={"marginBottom": "6px"}),

            (html.Details([
                html.Summary(f"✗ {len(signal.conditions_failed)} conditions failed",
                             style={"color": THEME["sell"], "fontSize": "11px",
                                    "cursor": "pointer", "userSelect": "none",
                                    "marginBottom": "4px"}),
                html.Ul([html.Li(c, style={"color": THEME["sell"], "fontSize": "10px",
                                            "lineHeight": "1.7"})
                         for c in signal.conditions_failed],
                        style={"paddingLeft": "16px", "marginTop": "4px"}),
            ], style={"marginBottom": "6px"}) if signal.conditions_failed else html.Div()),

            # Footer meta
            html.Div([
                html.Span(f"Regime: {signal.regime}",
                          style={"color": THEME["muted"], "fontSize": "10px",
                                 "marginRight": "12px"}),
                html.Span(f"Session: {signal.session}",
                          style={"color": THEME["muted"], "fontSize": "10px",
                                 "marginRight": "12px"}),
                html.Span(
                    signal.timestamp.strftime("%H:%M UTC") if signal.timestamp else "",
                    style={"color": THEME["muted"], "fontSize": "10px"},
                ),
            ], style={"marginTop": "10px", "paddingTop": "8px",
                      "borderTop": f"1px solid {THEME['grid']}"}),
        ])

    def _build_oi_analytics_panel(self, oi_map, oi_df: pd.DataFrame,
                                   db_stats: dict):
        """OI map summary + DB stats panel."""
        try:
            from dash import html
        except ImportError:
            return []

        if oi_map is None:
            return html.P("OI map loading…",
                          style={"color": THEME["muted"], "textAlign": "center",
                                 "padding": "20px"})

        bias_color = (THEME["buy"] if oi_map.pcr_bias in ("BULLISH", "EXTREME_BULLISH")
                      else THEME["sell"] if oi_map.pcr_bias in ("BEARISH", "EXTREME_BEARISH")
                      else THEME["neutral"])
        clarity_color = (THEME["buy"] if oi_map.clarity == "CLEAR"
                         else THEME["neutral"] if oi_map.clarity == "AMBIGUOUS"
                         else THEME["sell"])

        n_snaps  = db_stats.get("n_snapshots", 0)
        db_mb    = db_stats.get("db_size_mb", 0)
        coverage = n_snaps / (24 * 60 / 5)

        rows = [
            ("Max Pain",      f"${oi_map.max_pain:,.0f}",   THEME["max_pain"]),
            ("PCR",           f"{oi_map.pcr:.3f}",           bias_color),
            ("PCR Bias",      oi_map.pcr_bias,               bias_color),
            ("Clarity",       oi_map.clarity,                clarity_color),
            ("Total OI",      f"{oi_map.total_oi:,.0f} BTC", THEME["text"]),
            ("Levels Found",  f"{len(oi_map.levels)}",       THEME["text"]),
            (None,            None,                          None),     # divider
            ("DB Snapshots",  f"{n_snaps:,}",                THEME["muted"]),
            ("DB Coverage",   f"~{coverage:.1f} days",       THEME["muted"]),
            ("DB Size",       f"{db_mb:.1f} MB",             THEME["muted"]),
            ("Oldest",        str(db_stats.get("oldest","—"))[:16], THEME["muted"]),
            ("Newest",        str(db_stats.get("newest","—"))[:16], THEME["muted"]),
        ]

        table_rows = []
        for label, value, color in rows:
            if label is None:
                table_rows.append(html.Tr([
                    html.Td(colSpan=2, style={"borderTop": f"1px solid {THEME['grid']}",
                                              "padding": "2px"})
                ]))
                continue
            table_rows.append(html.Tr([
                html.Td(label, style={"color": THEME["muted"], "fontSize": "12px",
                                      "padding": "4px 8px"}),
                html.Td(value, style={"color": color, "fontSize": "12px",
                                      "fontWeight": "bold", "padding": "4px 8px",
                                      "textAlign": "right",
                                      "fontFamily": "monospace"}),
            ]))

        level_items = []
        for lvl in oi_map.levels[:6]:
            ltype  = lvl.get("classification", "")
            lcolor = {"PUT_WALL": THEME["put_wall"],
                      "CALL_WALL": THEME["call_wall"],
                      "FORTRESS": THEME["fortress"]}.get(ltype, THEME["muted"])
            level_items.append(html.Li(
                f"${lvl['strike']:,.0f}  [{ltype}]  OI={lvl.get('total_oi',0):,.0f}",
                style={"color": lcolor, "fontSize": "11px", "fontFamily": "monospace"},
            ))

        return html.Div([
            html.Table([html.Tbody(table_rows)],
                       style={"width": "100%", "borderCollapse": "collapse",
                              "marginBottom": "12px"}),
            html.P("Key OI Levels:",
                   style={"color": THEME["muted"], "fontSize": "11px",
                          "marginBottom": "4px"}),
            html.Ul(level_items, style={"paddingLeft": "16px"}),
        ])

    def _build_maxpain_history_chart(self, mp_series: pd.DataFrame,
                                      current_price: float):
        """Rolling max pain vs spot price + PCR from DB (last 48h)."""
        try:
            import plotly.graph_objects as go
            from plotly.subplots import make_subplots
        except ImportError:
            return {}

        if mp_series.empty:
            return go.Figure().update_layout(
                template="plotly_dark", paper_bgcolor=THEME["background"],
                annotations=[dict(
                    text="No DB history yet — data is being collected…",
                    xref="paper", yref="paper", x=0.5, y=0.5,
                    showarrow=False, font=dict(color=THEME["muted"], size=14))]
            )

        fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                            vertical_spacing=0.05, row_heights=[0.7, 0.3])

        ts = mp_series["snapshot_ts"]

        fig.add_trace(go.Scatter(
            x=ts, y=mp_series["spot_price"],
            mode="lines", name="Spot Price",
            line=dict(color=THEME["text"], width=1.5),
        ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=ts, y=mp_series["max_pain"],
            mode="lines", name="Max Pain",
            line=dict(color=THEME["max_pain"], width=2, dash="dot"),
        ), row=1, col=1)

        if current_price and not mp_series.empty:
            fig.add_trace(go.Scatter(
                x=[ts.iloc[-1]], y=[current_price],
                mode="markers",
                marker=dict(symbol="circle", size=10, color=THEME["equity"]),
                name="Current Price",
            ), row=1, col=1)

        fig.add_trace(go.Scatter(
            x=ts, y=mp_series["pcr"],
            mode="lines", name="PCR",
            line=dict(color=THEME["neutral"], width=1),
            fill="tozeroy", fillcolor="rgba(255,170,0,0.1)",
        ), row=2, col=1)
        fig.add_hline(y=1.0, line_dash="dash", line_color=THEME["muted"],
                      opacity=0.5, row=2, col=1)

        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=THEME["background"],
            plot_bgcolor=THEME["card_bg"],
            showlegend=True,
            legend=dict(orientation="h", yanchor="bottom", y=1.01,
                        xanchor="right", x=1,
                        font=dict(color=THEME["text"], size=10)),
            margin=dict(l=60, r=20, t=10, b=20),
            yaxis=dict(title="Price ($)", gridcolor=THEME["grid"]),
            yaxis2=dict(title="PCR", gridcolor=THEME["grid"]),
        )
        return fig
