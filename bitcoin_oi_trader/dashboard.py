"""
Bitcoin OI Trader - Web Dashboard
Real-time monitoring and signal visualization
"""
import sys
import os
import json
from datetime import datetime, timedelta
from flask import Flask, render_template_string, jsonify, Response
import threading
import time
from datetime import timezone

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
# Add bitcoin_OI to path for OI Gravity database and indicators
BITCOIN_OI_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bitcoin_OI")
sys.path.append(BITCOIN_OI_DIR)

from data.database import OIDatabase
from data.api_client import ExchangeClient

# Import from bitcoin_OI project
from oi_database import OIDatabase as OIGravityDB
from indicators import (
    calculate_max_pain, calculate_pcr, classify_pcr,
    classify_oi_levels, assess_oi_clarity,
)

# Path to the OI Gravity database
OI_GRAVITY_DB_PATH = os.path.join(BITCOIN_OI_DIR, "oi_gravity.db")

# OI Gravity config subset needed for indicators
OI_GRAVITY_CONFIG = {
    "oi_data": {
        "tier1_count": 3,
        "tier2_threshold_mult": 1.5,
        "min_total_oi_btc": 1000,
        "put_wall_ratio": 2.0,
        "call_wall_ratio": 2.0,
    },
    "pcr": {
        "bullish": 1.5,
        "mildly_bullish_low": 1.2,
        "neutral_low": 0.8,
        "mildly_bearish_low": 0.5,
    },
    "oi_clarity": {
        "clear": {"tier1_min_oi_mult": 2.0},
    },
}


def generate_oi_gravity_signals(oi_df, spot_price, previous_oi_df=None):
    """
    Generate trading signals from OI Gravity database data.

    Uses OI map analysis (max pain, PCR, wall classification, level proximity)
    to produce actionable LONG/SHORT signals with confidence scoring.

    Args:
        oi_df: DataFrame with columns: strike, call_oi, put_oi, total_oi
        spot_price: Current BTC spot price
        previous_oi_df: Previous snapshot for OI change analysis (optional)

    Returns:
        List of signal dicts with keys:
            signal_type, confidence, entry_price, target_price, stop_loss,
            reason, setup, timestamp
    """
    if oi_df.empty or spot_price <= 0:
        return []

    # Build OI map
    max_pain = calculate_max_pain(oi_df)
    pcr = calculate_pcr(oi_df)
    pcr_bias = classify_pcr(pcr, OI_GRAVITY_CONFIG)
    levels = classify_oi_levels(oi_df, OI_GRAVITY_CONFIG)
    clarity = assess_oi_clarity(levels, spot_price, max_pain, oi_df, OI_GRAVITY_CONFIG)

    if clarity == "NO_MAP":
        return []

    tier1 = [l for l in levels if l["tier"] == 1]
    if not tier1:
        return []

    signals = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Use Tier 1 + Tier 2 levels for signal candidates
    all_levels = sorted(levels, key=lambda l: l["total_oi"], reverse=True)

    # -------------------------------------------------------------------------
    # Setup A: OI Magnet Pull - price gravitates toward high-OI levels
    # -------------------------------------------------------------------------
    for level in all_levels:
        strike = level["strike"]
        distance_pct = (strike - spot_price) / spot_price
        abs_dist = abs(distance_pct)

        # Only consider targets 0.8% - 3.5% away
        if abs_dist < 0.008 or abs_dist > 0.035:
            continue

        if distance_pct > 0:
            direction = "LONG"
            # For longs, target should be PUT_WALL or FORTRESS (support above)
            if level["classification"] not in ("PUT_WALL", "FORTRESS"):
                # Also allow if near max pain
                if abs(strike - max_pain) / spot_price > 0.005:
                    continue
        else:
            direction = "SHORT"
            if level["classification"] not in ("CALL_WALL", "FORTRESS"):
                if abs(strike - max_pain) / spot_price > 0.005:
                    continue

        # Check for blocking walls
        blocking = False
        for other in tier1:
            if other["strike"] == strike:
                continue
            if direction == "LONG" and spot_price < other["strike"] < strike:
                if other["classification"] == "CALL_WALL":
                    blocking = True
                    break
            elif direction == "SHORT" and strike < other["strike"] < spot_price:
                if other["classification"] == "PUT_WALL":
                    blocking = True
                    break
        if blocking:
            continue

        # PCR filter
        if direction == "LONG" and pcr < 0.8:
            continue
        if direction == "SHORT" and pcr > 1.2:
            continue

        # Confidence scoring (0-7)
        confidence = 0

        # 1. OI dominance: target > 2x next largest
        sorted_levels = sorted(levels, key=lambda l: l["total_oi"], reverse=True)
        if len(sorted_levels) >= 2 and level["total_oi"] > 2 * sorted_levels[1]["total_oi"]:
            confidence += 1

        # 2. PCR strongly aligned
        if direction == "LONG" and pcr > 1.5:
            confidence += 1
        elif direction == "SHORT" and pcr < 0.5:
            confidence += 1

        # 3. Max pain alignment
        if direction == "LONG" and max_pain > spot_price:
            confidence += 1
        elif direction == "SHORT" and max_pain < spot_price:
            confidence += 1

        # 4. Clarity bonus
        if clarity == "CLEAR":
            confidence += 1

        # 5. OI change confirms (if previous snapshot available)
        if previous_oi_df is not None and not previous_oi_df.empty:
            prev_row = previous_oi_df[previous_oi_df["strike"] == strike]
            if not prev_row.empty:
                if direction == "LONG" and prev_row.iloc[0]["put_oi"] < level["put_oi"]:
                    confidence += 1  # Put OI building at target = support strengthening
                elif direction == "SHORT" and prev_row.iloc[0]["call_oi"] < level["call_oi"]:
                    confidence += 1  # Call OI building at target = resistance strengthening

        # 6. Distance score: closer targets more reliable
        if abs_dist <= 0.02:
            confidence += 1

        confidence = min(confidence, 7)

        # Convert to percentage (0-100)
        confidence_pct = int(confidence / 7 * 100)

        # Calculate stop loss and target
        stop_pct = max(0.004, min(0.012, abs_dist * 0.5))
        if direction == "LONG":
            stop_loss = spot_price * (1 - stop_pct)
            target_price = strike * 0.995  # 0.5% before target
        else:
            stop_loss = spot_price * (1 + stop_pct)
            target_price = strike * 1.005

        # Build reason
        reasons = []
        reasons.append(f"Setup A: OI Magnet Pull toward {level['classification']} at ${strike:,.0f}")
        reasons.append(f"Distance: {distance_pct:+.2%}")
        reasons.append(f"PCR: {pcr:.2f} ({pcr_bias})")
        reasons.append(f"Max Pain: ${max_pain:,.0f}")
        reasons.append(f"OI at target: {level['total_oi']:.0f} BTC")
        reasons.append(f"Map clarity: {clarity}")

        signals.append({
            "signal_type": direction,
            "confidence": confidence_pct,
            "entry_price": round(spot_price, 2),
            "target_price": round(target_price, 2),
            "stop_loss": round(stop_loss, 2),
            "reason": " | ".join(reasons),
            "setup": "A",
            "timestamp": now_str,
        })

    # -------------------------------------------------------------------------
    # Max Pain Gravity Signal - price tends toward max pain near expiry
    # -------------------------------------------------------------------------
    mp_dist = (max_pain - spot_price) / spot_price
    if 0.005 < abs(mp_dist) < 0.08:
        direction = "LONG" if mp_dist > 0 else "SHORT"

        # PCR must not contradict
        pcr_ok = True
        if direction == "LONG" and pcr < 0.7:
            pcr_ok = False
        if direction == "SHORT" and pcr > 1.3:
            pcr_ok = False

        if pcr_ok:
            confidence = 3  # Base confidence for max pain pull
            if clarity == "CLEAR":
                confidence += 1
            if (direction == "LONG" and pcr > 1.2) or (direction == "SHORT" and pcr < 0.8):
                confidence += 1
            # Check no wall blocking path to max pain
            blocking = False
            for level in tier1:
                if direction == "LONG" and spot_price < level["strike"] < max_pain:
                    if level["classification"] == "CALL_WALL":
                        blocking = True
                elif direction == "SHORT" and max_pain < level["strike"] < spot_price:
                    if level["classification"] == "PUT_WALL":
                        blocking = True
            if not blocking:
                confidence += 1
            confidence = min(confidence, 7)
            confidence_pct = int(confidence / 7 * 100)

            stop_pct = max(0.005, abs(mp_dist) * 0.6)
            if direction == "LONG":
                stop_loss = spot_price * (1 - stop_pct)
            else:
                stop_loss = spot_price * (1 + stop_pct)

            signals.append({
                "signal_type": direction,
                "confidence": confidence_pct,
                "entry_price": round(spot_price, 2),
                "target_price": round(max_pain, 2),
                "stop_loss": round(stop_loss, 2),
                "reason": f"Max Pain Gravity: Price pulled toward ${max_pain:,.0f} ({mp_dist:+.2%}) | PCR: {pcr:.2f} ({pcr_bias}) | Clarity: {clarity}",
                "setup": "MaxPain",
                "timestamp": now_str,
            })

    # Sort by confidence descending
    signals.sort(key=lambda s: s["confidence"], reverse=True)
    return signals


def get_oi_gravity_data():
    """
    Fetch latest OI data from bitcoin_OI's oi_gravity.db and compute
    all gravity metrics + signals.

    Returns dict with: oi_df, spot_price, max_pain, pcr, pcr_bias,
        levels, clarity, signals, previous_oi_df, snapshot_ts
    """
    try:
        grav_db = OIGravityDB(db_path=OI_GRAVITY_DB_PATH)
        stats = grav_db.stats()

        if stats["n_snapshots"] == 0:
            return None

        # Load latest snapshot
        import pandas as pd
        latest_ts = stats["newest"]
        with grav_db._conn() as conn:
            cur = conn.execute(
                "SELECT strike, call_oi, put_oi, total_oi, spot_price "
                "FROM oi_snapshots WHERE snapshot_ts = ? ORDER BY strike",
                (latest_ts,)
            )
            rows = cur.fetchall()

        if not rows:
            return None

        oi_df = pd.DataFrame(rows, columns=["strike", "call_oi", "put_oi", "total_oi", "spot_price"])
        spot_price = float(oi_df["spot_price"].iloc[0])

        # Try to get previous snapshot for OI change analysis
        previous_oi_df = None
        with grav_db._conn() as conn:
            cur = conn.execute(
                "SELECT DISTINCT snapshot_ts FROM oi_snapshots "
                "WHERE snapshot_ts < ? ORDER BY snapshot_ts DESC LIMIT 1",
                (latest_ts,)
            )
            prev_row = cur.fetchone()
            if prev_row:
                prev_ts = prev_row["snapshot_ts"]
                cur = conn.execute(
                    "SELECT strike, call_oi, put_oi, total_oi, spot_price "
                    "FROM oi_snapshots WHERE snapshot_ts = ? ORDER BY strike",
                    (prev_ts,)
                )
                prev_rows = cur.fetchall()
                if prev_rows:
                    previous_oi_df = pd.DataFrame(
                        prev_rows,
                        columns=["strike", "call_oi", "put_oi", "total_oi", "spot_price"]
                    )

        # Compute metrics
        max_pain = calculate_max_pain(oi_df)
        pcr = calculate_pcr(oi_df)
        pcr_bias = classify_pcr(pcr, OI_GRAVITY_CONFIG)
        levels = classify_oi_levels(oi_df, OI_GRAVITY_CONFIG)
        clarity = assess_oi_clarity(levels, spot_price, max_pain, oi_df, OI_GRAVITY_CONFIG)

        # Generate signals
        sigs = generate_oi_gravity_signals(oi_df, spot_price, previous_oi_df)

        return {
            "oi_df": oi_df,
            "spot_price": spot_price,
            "max_pain": max_pain,
            "pcr": round(pcr, 3),
            "pcr_bias": pcr_bias,
            "levels": levels,
            "clarity": clarity,
            "signals": sigs,
            "previous_oi_df": previous_oi_df,
            "snapshot_ts": latest_ts,
            "stats": stats,
        }
    except Exception as e:
        print(f"[OI Gravity] Error loading data: {e}")
        import traceback
        traceback.print_exc()
        return None

app = Flask(__name__)

# HTML Template with embedded CSS and JavaScript
DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>BTC OI Trader Dashboard</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            color: #fff;
            min-height: 100vh;
            padding: 20px;
        }

        .header {
            text-align: center;
            margin-bottom: 30px;
            padding: 20px;
            background: rgba(255,255,255,0.05);
            border-radius: 15px;
            border: 1px solid rgba(255,255,255,0.1);
        }

        .header h1 {
            font-size: 2.5em;
            background: linear-gradient(90deg, #00d4ff, #7b2cbf);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 10px;
        }

        .header .price {
            font-size: 2em;
            color: #00d4ff;
        }

        .header .update-time {
            color: #888;
            font-size: 0.9em;
            margin-top: 10px;
        }

        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(350px, 1fr));
            gap: 20px;
            margin-bottom: 20px;
        }

        .card {
            background: rgba(255,255,255,0.05);
            border-radius: 15px;
            padding: 20px;
            border: 1px solid rgba(255,255,255,0.1);
            transition: transform 0.3s, box-shadow 0.3s;
        }

        .card:hover {
            transform: translateY(-5px);
            box-shadow: 0 10px 30px rgba(0,0,0,0.3);
        }

        .card h2 {
            color: #00d4ff;
            margin-bottom: 15px;
            font-size: 1.2em;
            border-bottom: 1px solid rgba(255,255,255,0.1);
            padding-bottom: 10px;
        }

        .metric {
            display: flex;
            justify-content: space-between;
            padding: 10px 0;
            border-bottom: 1px solid rgba(255,255,255,0.05);
        }

        .metric:last-child {
            border-bottom: none;
        }

        .metric-label {
            color: #888;
        }

        .metric-value {
            font-weight: bold;
            font-size: 1.1em;
        }

        .metric-value.bullish {
            color: #00ff88;
        }

        .metric-value.bearish {
            color: #ff4444;
        }

        .metric-value.neutral {
            color: #ffaa00;
        }

        .signal-card {
            padding: 15px;
            margin: 10px 0;
            border-radius: 10px;
            background: rgba(0,0,0,0.2);
        }

        .signal-card.long {
            border-left: 4px solid #00ff88;
        }

        .signal-card.short {
            border-left: 4px solid #ff4444;
        }

        .signal-card.neutral {
            border-left: 4px solid #888;
        }

        .signal-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 10px;
        }

        .signal-type {
            font-size: 1.3em;
            font-weight: bold;
        }

        .signal-type.long {
            color: #00ff88;
        }

        .signal-type.short {
            color: #ff4444;
        }

        .confidence-badge {
            padding: 5px 15px;
            border-radius: 20px;
            font-weight: bold;
        }

        .confidence-high {
            background: linear-gradient(90deg, #00ff88, #00cc6a);
            color: #000;
        }

        .confidence-medium {
            background: linear-gradient(90deg, #ffaa00, #ff8800);
            color: #000;
        }

        .confidence-low {
            background: #444;
            color: #fff;
        }

        .signal-details {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 10px;
            margin-top: 10px;
        }

        .signal-detail {
            text-align: center;
            padding: 10px;
            background: rgba(255,255,255,0.05);
            border-radius: 8px;
        }

        .signal-detail-label {
            color: #888;
            font-size: 0.8em;
        }

        .signal-detail-value {
            font-size: 1.1em;
            font-weight: bold;
            margin-top: 5px;
        }

        .oi-bar-container {
            margin: 10px 0;
        }

        .oi-bar {
            display: flex;
            height: 30px;
            border-radius: 5px;
            overflow: hidden;
        }

        .oi-bar-calls {
            background: linear-gradient(90deg, #00ff88, #00cc6a);
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: bold;
            color: #000;
        }

        .oi-bar-puts {
            background: linear-gradient(90deg, #ff4444, #cc3333);
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: bold;
            color: #fff;
        }

        .alert-box {
            padding: 15px;
            border-radius: 10px;
            margin: 10px 0;
            animation: pulse 2s infinite;
        }

        .alert-box.critical {
            background: linear-gradient(135deg, #ff4444 0%, #cc0000 100%);
        }

        .alert-box.high {
            background: linear-gradient(135deg, #ff8800 0%, #cc6600 100%);
        }

        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.8; }
        }

        .flow-indicator {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 15px;
            background: rgba(0,0,0,0.2);
            border-radius: 10px;
            margin: 10px 0;
        }

        .flow-arrow {
            font-size: 2em;
        }

        .flow-arrow.bullish {
            color: #00ff88;
        }

        .flow-arrow.bearish {
            color: #ff4444;
        }

        .no-data {
            text-align: center;
            color: #666;
            padding: 30px;
        }

        .refresh-btn {
            position: fixed;
            bottom: 20px;
            right: 20px;
            padding: 15px 25px;
            background: linear-gradient(90deg, #00d4ff, #7b2cbf);
            border: none;
            border-radius: 30px;
            color: #fff;
            font-weight: bold;
            cursor: pointer;
            transition: transform 0.3s;
        }

        .refresh-btn:hover {
            transform: scale(1.1);
        }

        .status-dot {
            display: inline-block;
            width: 10px;
            height: 10px;
            border-radius: 50%;
            margin-right: 5px;
            animation: blink 1s infinite;
        }

        .status-dot.live {
            background: #00ff88;
        }

        @keyframes blink {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.3; }
        }

        .strike-table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 10px;
        }

        .strike-table th, .strike-table td {
            padding: 8px;
            text-align: right;
            border-bottom: 1px solid rgba(255,255,255,0.1);
        }

        .strike-table th {
            color: #888;
            font-weight: normal;
        }

        .strike-table td:first-child {
            text-align: left;
        }
    </style>
</head>
<body>
    <div class="header">
        <h1>BTC OI Trader Dashboard</h1>
        <div class="price" id="btc-price">Loading...</div>
        <div class="update-time">
            <span class="status-dot live"></span>
            Last Update: <span id="last-update">--</span>
        </div>
    </div>

    <div class="grid">
        <!-- Current Signal -->
        <div class="card">
            <h2>Latest Signal</h2>
            <div id="latest-signal">
                <div class="no-data">Loading signals...</div>
            </div>
        </div>

        <!-- OI Metrics -->
        <div class="card">
            <h2>Open Interest Metrics</h2>
            <div id="oi-metrics">
                <div class="no-data">Loading metrics...</div>
            </div>
        </div>

        <!-- Flow Analysis -->
        <div class="card">
            <h2>OI Flow Analysis</h2>
            <div id="flow-analysis">
                <div class="no-data">Loading flow data...</div>
            </div>
        </div>

        <!-- Recent Alerts -->
        <div class="card">
            <h2>Recent Alerts</h2>
            <div id="recent-alerts">
                <div class="no-data">No recent alerts</div>
            </div>
        </div>
    </div>

    <!-- Signal History -->
    <div class="card">
        <h2>Signal History (Last 10)</h2>
        <div id="signal-history">
            <div class="no-data">Loading history...</div>
        </div>
    </div>

    <!-- Key Levels -->
    <div class="card">
        <h2>Key OI Levels (Support/Resistance)</h2>
        <div id="key-levels">
            <div class="no-data">Loading key levels...</div>
        </div>
    </div>

    <!-- Top Strikes -->
    <div class="card">
        <h2>Top OI Strikes</h2>
        <div id="top-strikes">
            <div class="no-data">Loading strikes...</div>
        </div>
    </div>

    <!-- OI Gravity Section -->
    <div style="margin-top: 30px; margin-bottom: 10px;">
        <h2 style="color: #aa55ff; font-size: 1.5em; text-align: center; border-bottom: 2px solid #aa55ff; padding-bottom: 10px;">
            OI Gravity Signals (from oi_gravity.db)
        </h2>
    </div>

    <div class="grid">
        <!-- OI Gravity Map -->
        <div class="card" style="border-color: rgba(170,85,255,0.3);">
            <h2 style="color: #aa55ff;">OI Gravity Map</h2>
            <div id="gravity-map">
                <div class="no-data">Loading OI Gravity data...</div>
            </div>
        </div>

        <!-- OI Gravity Signals -->
        <div class="card" style="border-color: rgba(170,85,255,0.3);">
            <h2 style="color: #aa55ff;">OI Gravity Trade Signals</h2>
            <div id="gravity-signals">
                <div class="no-data">Loading signals...</div>
            </div>
        </div>
    </div>

    <!-- OI Gravity Levels -->
    <div class="card" style="border-color: rgba(170,85,255,0.3);">
        <h2 style="color: #aa55ff;">OI Gravity Levels (Walls &amp; Fortresses)</h2>
        <div id="gravity-levels">
            <div class="no-data">Loading levels...</div>
        </div>
    </div>

    <button class="refresh-btn" onclick="refreshData()">Refresh Data</button>

    <script>
        function formatNumber(num) {
            if (num === null || num === undefined) return '--';
            return num.toLocaleString('en-US', {maximumFractionDigits: 0});
        }

        function formatPrice(num) {
            if (num === null || num === undefined) return '--';
            return '$' + num.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
        }

        function formatOI(usdValue, contracts) {
            // Format: $4,421 (56)
            if (usdValue === null || usdValue === undefined || usdValue === 0) {
                // Fallback to just contracts if no USD value
                return formatNumber(contracts || 0) + ' contracts';
            }
            const usdStr = '$' + usdValue.toLocaleString('en-US', {maximumFractionDigits: 0});
            const contractsStr = formatNumber(contracts || 0);
            return usdStr + ' (' + contractsStr + ')';
        }

        function getConfidenceClass(conf) {
            if (conf >= 75) return 'confidence-high';
            if (conf >= 60) return 'confidence-medium';
            return 'confidence-low';
        }

        function renderSignal(signal) {
            if (!signal) return '<div class="no-data">No signals yet</div>';

            const signalClass = signal.signal_type ? signal.signal_type.toLowerCase() : 'neutral';
            const confClass = getConfidenceClass(signal.confidence || 0);

            return `
                <div class="signal-card ${signalClass}">
                    <div class="signal-header">
                        <span class="signal-type ${signalClass}">${signal.signal_type || 'NEUTRAL'}</span>
                        <span class="confidence-badge ${confClass}">${signal.confidence || 0}%</span>
                    </div>
                    <div class="signal-details">
                        <div class="signal-detail">
                            <div class="signal-detail-label">Entry</div>
                            <div class="signal-detail-value">${formatPrice(signal.entry_price)}</div>
                        </div>
                        <div class="signal-detail">
                            <div class="signal-detail-label">Target</div>
                            <div class="signal-detail-value">${formatPrice(signal.target_price)}</div>
                        </div>
                        <div class="signal-detail">
                            <div class="signal-detail-label">Stop</div>
                            <div class="signal-detail-value">${formatPrice(signal.stop_loss)}</div>
                        </div>
                    </div>
                    <div style="margin-top: 10px; color: #888; font-size: 0.9em;">
                        ${signal.timestamp || ''}
                    </div>
                </div>
            `;
        }

        function renderOIMetrics(metrics) {
            if (!metrics) return '<div class="no-data">No metrics available</div>';

            const pcRatio = metrics.put_call_ratio || 0;
            const pcClass = pcRatio < 0.9 ? 'bullish' : (pcRatio > 1.1 ? 'bearish' : 'neutral');

            const totalOI = (metrics.total_call_oi || 0) + (metrics.total_put_oi || 0);
            const callPct = totalOI > 0 ? ((metrics.total_call_oi || 0) / totalOI * 100) : 50;
            const putPct = 100 - callPct;

            return `
                <div class="oi-bar-container">
                    <div class="oi-bar">
                        <div class="oi-bar-calls" style="width: ${callPct}%">
                            Calls ${callPct.toFixed(0)}%
                        </div>
                        <div class="oi-bar-puts" style="width: ${putPct}%">
                            Puts ${putPct.toFixed(0)}%
                        </div>
                    </div>
                </div>
                <div class="metric">
                    <span class="metric-label">Total Call OI</span>
                    <span class="metric-value bullish">${formatNumber(metrics.total_call_oi)}</span>
                </div>
                <div class="metric">
                    <span class="metric-label">Total Put OI</span>
                    <span class="metric-value bearish">${formatNumber(metrics.total_put_oi)}</span>
                </div>
                <div class="metric">
                    <span class="metric-label">P/C Ratio</span>
                    <span class="metric-value ${pcClass}">${pcRatio.toFixed(2)}</span>
                </div>
                <div class="metric">
                    <span class="metric-label">Max Pain</span>
                    <span class="metric-value">${formatPrice(metrics.max_pain_strike)}</span>
                </div>
            `;
        }

        function renderFlowAnalysis(flow) {
            if (!flow || !flow.direction) {
                return '<div class="no-data">Need more data for flow analysis</div>';
            }

            const isBullish = flow.direction.toLowerCase().includes('bullish');
            const isBearish = flow.direction.toLowerCase().includes('bearish');
            const arrowClass = isBullish ? 'bullish' : (isBearish ? 'bearish' : '');
            const arrow = isBullish ? '↑' : (isBearish ? '↓' : '→');

            // PCR change indicator (CONTRARIAN: PCR down = bearish, PCR up = bullish)
            const pcrChange = flow.pcr_change || 0;
            const pcrChangePct = flow.pcr_change_pct || 0;
            const pcrClass = pcrChange < 0 ? 'bearish' : (pcrChange > 0 ? 'bullish' : '');
            const pcrArrow = pcrChange < 0 ? '↓' : (pcrChange > 0 ? '↑' : '→');

            return `
                <div class="flow-indicator">
                    <span class="flow-arrow ${arrowClass}">${arrow}</span>
                    <div>
                        <div style="font-weight: bold; font-size: 1.2em;" class="metric-value ${arrowClass}">
                            ${flow.direction}
                        </div>
                        <div style="color: #888; font-size: 0.9em;">
                            Net Flow: ${formatNumber(flow.net_change)} contracts
                        </div>
                    </div>
                </div>
                <div style="background: rgba(0,0,0,0.2); padding: 10px; border-radius: 8px; margin: 10px 0;">
                    <div style="color: #00d4ff; font-size: 0.85em; margin-bottom: 8px; font-weight: bold;">PREVIOUS SNAPSHOT</div>
                    <div class="metric">
                        <span class="metric-label">Prev Call OI</span>
                        <span class="metric-value">${formatOI(flow.old_call_oi_usd, flow.old_call_oi)}</span>
                    </div>
                    <div class="metric">
                        <span class="metric-label">Prev Put OI</span>
                        <span class="metric-value">${formatOI(flow.old_put_oi_usd, flow.old_put_oi)}</span>
                    </div>
                    <div class="metric">
                        <span class="metric-label">Prev PCR</span>
                        <span class="metric-value">${flow.old_pcr || '-'}</span>
                    </div>
                </div>
                <div style="background: rgba(0,0,0,0.2); padding: 10px; border-radius: 8px; margin: 10px 0;">
                    <div style="color: #00d4ff; font-size: 0.85em; margin-bottom: 8px; font-weight: bold;">CURRENT SNAPSHOT</div>
                    <div class="metric">
                        <span class="metric-label">Curr Call OI</span>
                        <span class="metric-value bullish">${formatOI(flow.new_call_oi_usd, flow.new_call_oi)}</span>
                    </div>
                    <div class="metric">
                        <span class="metric-label">Curr Put OI</span>
                        <span class="metric-value bearish">${formatOI(flow.new_put_oi_usd, flow.new_put_oi)}</span>
                    </div>
                    <div class="metric">
                        <span class="metric-label">Curr PCR</span>
                        <span class="metric-value ${pcrClass}">${flow.new_pcr || '-'}</span>
                    </div>
                </div>
                <div class="metric">
                    <span class="metric-label">PCR Change</span>
                    <span class="metric-value ${pcrClass}">
                        ${pcrArrow} ${flow.old_pcr || '-'} → ${flow.new_pcr || '-'} (${pcrChangePct > 0 ? '+' : ''}${pcrChangePct}%)
                    </span>
                </div>
                <div class="metric">
                    <span class="metric-label">Call OI Change</span>
                    <span class="metric-value ${(flow.call_change || 0) > 0 ? 'bullish' : 'bearish'}">
                        ${flow.call_change > 0 ? '+' : ''}${formatNumber(flow.call_change)}
                    </span>
                </div>
                <div class="metric">
                    <span class="metric-label">Put OI Change</span>
                    <span class="metric-value ${(flow.put_change || 0) > 0 ? 'bearish' : 'bullish'}">
                        ${flow.put_change > 0 ? '+' : ''}${formatNumber(flow.put_change)}
                    </span>
                </div>
            `;
        }

        function renderAlerts(alerts) {
            if (!alerts || alerts.length === 0) {
                return '<div class="no-data">No recent alerts</div>';
            }

            return alerts.slice(0, 3).map(alert => `
                <div class="alert-box ${alert.severity}" style="overflow: hidden;">
                    <strong>${alert.alert_type.toUpperCase()}</strong>
                    <pre style="font-size: 0.85em; margin-top: 8px; white-space: pre-wrap; word-wrap: break-word; font-family: inherit; max-height: 120px; overflow-y: auto;">${alert.message}</pre>
                    <div style="font-size: 0.75em; color: rgba(255,255,255,0.6); margin-top: 8px; border-top: 1px solid rgba(255,255,255,0.2); padding-top: 5px;">
                        ${alert.timestamp}
                    </div>
                </div>
            `).join('');
        }

        function renderSignalHistory(signals) {
            if (!signals || signals.length === 0) {
                return '<div class="no-data">No signal history</div>';
            }

            return signals.map(sig => {
                const signalClass = sig.signal_type ? sig.signal_type.toLowerCase() : 'neutral';
                return `
                    <div class="signal-card ${signalClass}" style="padding: 10px;">
                        <div style="display: flex; justify-content: space-between; align-items: center;">
                            <span class="signal-type ${signalClass}" style="font-size: 1em;">${sig.signal_type || 'NEUTRAL'}</span>
                            <span>${sig.confidence || 0}%</span>
                            <span>${formatPrice(sig.entry_price)}</span>
                            <span style="color: #888; font-size: 0.8em;">${sig.timestamp || ''}</span>
                        </div>
                    </div>
                `;
            }).join('');
        }

        function renderTopStrikes(strikes, currentPrice, dataTimestamp) {
            if (!strikes || strikes.length === 0) {
                return '<div class="no-data">No strike data</div>';
            }

            // Sort by total OI (should already be sorted, but ensure it)
            const sortedStrikes = [...strikes].sort((a, b) => b.total - a.total);

            const tsDisplay = dataTimestamp ? new Date(dataTimestamp).toLocaleString() : 'Unknown';

            let html = `
                <div style="color: #888; font-size: 0.85em; margin-bottom: 10px;">
                    Current Price: ${formatPrice(currentPrice)} | Data from: ${tsDisplay}
                </div>
                <table class="strike-table">
                    <tr>
                        <th>Strike</th>
                        <th>Position</th>
                        <th>Call OI</th>
                        <th>Put OI</th>
                        <th>Total</th>
                    </tr>
            `;

            sortedStrikes.forEach(s => {
                const isAbove = s.strike > currentPrice;
                const isAtMoney = Math.abs(s.strike - currentPrice) / currentPrice < 0.01;
                const positionClass = isAtMoney ? 'neutral' : (isAbove ? 'bearish' : 'bullish');
                const position = isAtMoney ? 'ATM' : (isAbove ? '↑ Above' : '↓ Below');
                const distance = ((s.strike - currentPrice) / currentPrice * 100).toFixed(1);

                html += `
                    <tr>
                        <td style="font-weight: bold;">${formatPrice(s.strike)}</td>
                        <td class="${positionClass}" style="font-size: 0.9em;">${position} (${distance > 0 ? '+' : ''}${distance}%)</td>
                        <td class="bullish">${formatOI(s.call_oi_usd, s.call_oi)}</td>
                        <td class="bearish">${formatOI(s.put_oi_usd, s.put_oi)}</td>
                        <td style="font-weight: bold;">${formatNumber(s.total)}</td>
                    </tr>
                `;
            });

            html += '</table>';
            return html;
        }

        function renderKeyLevels(keyLevels, currentPrice) {
            if (!keyLevels) {
                return '<div class="no-data">No key levels data</div>';
            }

            let html = `
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 15px;">
            `;

            // Resistance (above price)
            html += `<div style="background: rgba(255,68,68,0.1); padding: 15px; border-radius: 10px; border-left: 4px solid #ff4444;">
                <div style="color: #ff4444; font-weight: bold; margin-bottom: 10px;">RESISTANCE (Sell Wall)</div>`;

            if (keyLevels.resistance) {
                const r = keyLevels.resistance;
                const distPct = ((r.strike - currentPrice) / currentPrice * 100).toFixed(1);
                html += `
                    <div style="font-size: 1.5em; font-weight: bold; color: #ff4444;">${formatPrice(r.strike)}</div>
                    <div style="color: #888; margin-top: 5px;">+${distPct}% above price</div>
                    <div style="margin-top: 10px;">
                        <span style="color: #00ff88;">Calls: ${formatOI(r.call_oi_usd, r.call_oi)}</span>
                    </div>
                    <div style="margin-top: 5px;">
                        <span style="color: #ff4444;">Puts: ${formatOI(r.put_oi_usd, r.put_oi)}</span>
                    </div>
                `;
            } else {
                html += '<div class="no-data">No resistance found</div>';
            }
            html += '</div>';

            // Support (below price)
            html += `<div style="background: rgba(0,255,136,0.1); padding: 15px; border-radius: 10px; border-left: 4px solid #00ff88;">
                <div style="color: #00ff88; font-weight: bold; margin-bottom: 10px;">SUPPORT (Buy Wall)</div>`;

            if (keyLevels.support) {
                const s = keyLevels.support;
                const distPct = ((s.strike - currentPrice) / currentPrice * 100).toFixed(1);
                html += `
                    <div style="font-size: 1.5em; font-weight: bold; color: #00ff88;">${formatPrice(s.strike)}</div>
                    <div style="color: #888; margin-top: 5px;">${distPct}% below price</div>
                    <div style="margin-top: 10px;">
                        <span style="color: #00ff88;">Calls: ${formatOI(s.call_oi_usd, s.call_oi)}</span>
                    </div>
                    <div style="margin-top: 5px;">
                        <span style="color: #ff4444;">Puts: ${formatOI(s.put_oi_usd, s.put_oi)}</span>
                    </div>
                `;
            } else {
                html += '<div class="no-data">No support found</div>';
            }
            html += '</div>';

            html += '</div>';

            // Top 3 High OI Strikes
            if (keyLevels.top_strikes && keyLevels.top_strikes.length > 0) {
                html += `
                    <div style="margin-top: 20px; background: rgba(0,212,255,0.1); padding: 15px; border-radius: 10px; border-left: 4px solid #00d4ff;">
                        <div style="color: #00d4ff; font-weight: bold; margin-bottom: 15px;">TOP 3 HIGH OI STRIKES</div>
                        <table style="width: 100%; border-collapse: collapse;">
                            <tr style="color: #888; font-size: 0.9em;">
                                <th style="text-align: left; padding: 8px;">Strike</th>
                                <th style="text-align: center; padding: 8px;">Position</th>
                                <th style="text-align: right; padding: 8px; color: #00ff88;">Calls</th>
                                <th style="text-align: right; padding: 8px; color: #ff4444;">Puts</th>
                                <th style="text-align: right; padding: 8px;">Total</th>
                            </tr>
                `;

                keyLevels.top_strikes.forEach((strike, idx) => {
                    const isAbove = strike.strike > currentPrice;
                    const distPct = ((strike.strike - currentPrice) / currentPrice * 100).toFixed(1);
                    const posClass = isAbove ? 'bearish' : 'bullish';
                    const posText = isAbove ? '↑ Above' : '↓ Below';
                    const rankColor = idx === 0 ? '#FFD700' : (idx === 1 ? '#C0C0C0' : '#CD7F32');

                    html += `
                        <tr style="border-bottom: 1px solid rgba(255,255,255,0.1);">
                            <td style="padding: 10px; font-weight: bold;">
                                <span style="color: ${rankColor}; margin-right: 8px;">#${idx + 1}</span>
                                ${formatPrice(strike.strike)}
                            </td>
                            <td style="text-align: center; padding: 10px;" class="${posClass}">
                                ${posText} (${distPct > 0 ? '+' : ''}${distPct}%)
                            </td>
                            <td style="text-align: right; padding: 10px; color: #00ff88; font-weight: bold;">
                                ${formatOI(strike.call_oi_usd, strike.call_oi)}
                            </td>
                            <td style="text-align: right; padding: 10px; color: #ff4444; font-weight: bold;">
                                ${formatOI(strike.put_oi_usd, strike.put_oi)}
                            </td>
                            <td style="text-align: right; padding: 10px; font-weight: bold; color: #00d4ff;">
                                ${formatNumber(strike.total)}
                            </td>
                        </tr>
                    `;
                });

                html += '</table></div>';
            }

            // Nearest Strikes to Current Price (sorted by OI)
            if (keyLevels.nearest_strikes && keyLevels.nearest_strikes.length > 0) {
                html += `
                    <div style="margin-top: 20px; background: rgba(255,170,0,0.1); padding: 15px; border-radius: 10px; border-left: 4px solid #ffaa00;">
                        <div style="color: #ffaa00; font-weight: bold; margin-bottom: 15px;">NEAREST STRIKES TO PRICE (by OI)</div>
                        <table style="width: 100%; border-collapse: collapse;">
                            <tr style="color: #888; font-size: 0.9em;">
                                <th style="text-align: left; padding: 8px;">Strike</th>
                                <th style="text-align: center; padding: 8px;">Distance</th>
                                <th style="text-align: right; padding: 8px; color: #00ff88;">Calls</th>
                                <th style="text-align: right; padding: 8px; color: #ff4444;">Puts</th>
                                <th style="text-align: right; padding: 8px;">Total</th>
                            </tr>
                `;

                keyLevels.nearest_strikes.forEach((strike) => {
                    const isAbove = strike.strike > currentPrice;
                    const distPct = ((strike.strike - currentPrice) / currentPrice * 100).toFixed(2);
                    const posClass = isAbove ? 'bearish' : 'bullish';
                    const posText = isAbove ? '↑' : '↓';

                    html += `
                        <tr style="border-bottom: 1px solid rgba(255,255,255,0.1);">
                            <td style="padding: 10px; font-weight: bold;">
                                ${formatPrice(strike.strike)}
                            </td>
                            <td style="text-align: center; padding: 10px;" class="${posClass}">
                                ${posText} ${distPct > 0 ? '+' : ''}${distPct}%
                            </td>
                            <td style="text-align: right; padding: 10px; color: #00ff88; font-weight: bold;">
                                ${formatOI(strike.call_oi_usd, strike.call_oi)}
                            </td>
                            <td style="text-align: right; padding: 10px; color: #ff4444; font-weight: bold;">
                                ${formatOI(strike.put_oi_usd, strike.put_oi)}
                            </td>
                            <td style="text-align: right; padding: 10px; font-weight: bold; color: #ffaa00;">
                                ${formatNumber(strike.total)}
                            </td>
                        </tr>
                    `;
                });

                html += '</table></div>';
            }

            return html;
        }

        function renderGravityMap(gravity) {
            if (!gravity) return '<div class="no-data">No OI Gravity data (oi_gravity.db not found or empty)</div>';

            const pcrClass = gravity.pcr > 1.2 ? 'bullish' : (gravity.pcr < 0.8 ? 'bearish' : 'neutral');
            const clarityColor = gravity.clarity === 'CLEAR' ? '#00ff88' :
                                 (gravity.clarity === 'AMBIGUOUS' ? '#ffaa00' : '#ff4444');

            const mpDist = ((gravity.max_pain - gravity.spot_price) / gravity.spot_price * 100).toFixed(2);
            const mpClass = gravity.max_pain > gravity.spot_price ? 'bullish' : 'bearish';

            return `
                <div class="metric">
                    <span class="metric-label">Spot Price</span>
                    <span class="metric-value">${formatPrice(gravity.spot_price)}</span>
                </div>
                <div class="metric">
                    <span class="metric-label">Max Pain</span>
                    <span class="metric-value ${mpClass}">${formatPrice(gravity.max_pain)} (${mpDist > 0 ? '+' : ''}${mpDist}%)</span>
                </div>
                <div class="metric">
                    <span class="metric-label">Put/Call Ratio</span>
                    <span class="metric-value ${pcrClass}">${gravity.pcr} (${gravity.pcr_bias})</span>
                </div>
                <div class="metric">
                    <span class="metric-label">Map Clarity</span>
                    <span class="metric-value" style="color: ${clarityColor};">${gravity.clarity}</span>
                </div>
                <div class="metric">
                    <span class="metric-label">Snapshot Time</span>
                    <span class="metric-value" style="font-size: 0.9em; color: #888;">${gravity.snapshot_ts}</span>
                </div>
                <div class="metric">
                    <span class="metric-label">DB Snapshots</span>
                    <span class="metric-value" style="font-size: 0.9em; color: #888;">${gravity.db_stats.n_snapshots} (${gravity.db_stats.n_rows} rows)</span>
                </div>
            `;
        }

        function renderGravitySignals(gravity) {
            if (!gravity || !gravity.signals || gravity.signals.length === 0) {
                return '<div class="no-data">No OI Gravity signals generated</div>';
            }

            return gravity.signals.map(sig => {
                const sigClass = sig.signal_type.toLowerCase();
                const confClass = getConfidenceClass(sig.confidence);

                const rr = sig.signal_type === 'LONG'
                    ? ((sig.target_price - sig.entry_price) / (sig.entry_price - sig.stop_loss)).toFixed(1)
                    : ((sig.entry_price - sig.target_price) / (sig.stop_loss - sig.entry_price)).toFixed(1);

                const reasons = sig.reason.split(' | ');
                const setupLabel = sig.setup === 'A' ? 'OI Magnet Pull' :
                                   sig.setup === 'MaxPain' ? 'Max Pain Gravity' : sig.setup;

                return `
                    <div class="signal-card ${sigClass}" style="margin: 10px 0;">
                        <div class="signal-header">
                            <div>
                                <span class="signal-type ${sigClass}">${sig.signal_type}</span>
                                <span style="color: #aa55ff; font-size: 0.85em; margin-left: 10px;">${setupLabel}</span>
                            </div>
                            <span class="confidence-badge ${confClass}">${sig.confidence}%</span>
                        </div>
                        <div class="signal-details">
                            <div class="signal-detail">
                                <div class="signal-detail-label">Entry</div>
                                <div class="signal-detail-value">${formatPrice(sig.entry_price)}</div>
                            </div>
                            <div class="signal-detail">
                                <div class="signal-detail-label">Target</div>
                                <div class="signal-detail-value" style="color: #00ff88;">${formatPrice(sig.target_price)}</div>
                            </div>
                            <div class="signal-detail">
                                <div class="signal-detail-label">Stop</div>
                                <div class="signal-detail-value" style="color: #ff4444;">${formatPrice(sig.stop_loss)}</div>
                            </div>
                        </div>
                        <div style="display: flex; justify-content: space-between; margin-top: 10px; padding-top: 8px; border-top: 1px solid rgba(255,255,255,0.1);">
                            <span style="color: #00d4ff; font-size: 0.85em;">R:R ${rr}:1</span>
                            <span style="color: #888; font-size: 0.8em;">${sig.timestamp}</span>
                        </div>
                        <div style="margin-top: 8px; font-size: 0.8em; color: #888;">
                            ${reasons.map(r => '<div style="padding: 2px 0;">' + r + '</div>').join('')}
                        </div>
                    </div>
                `;
            }).join('');
        }

        function renderGravityLevels(gravity) {
            if (!gravity || !gravity.levels || gravity.levels.length === 0) {
                return '<div class="no-data">No OI levels classified</div>';
            }

            const spot = gravity.spot_price;

            let html = `
                <div style="color: #888; font-size: 0.85em; margin-bottom: 10px;">
                    Spot: ${formatPrice(spot)} | Max Pain: ${formatPrice(gravity.max_pain)}
                </div>
                <table class="strike-table">
                    <tr>
                        <th style="text-align: left;">Strike</th>
                        <th>Tier</th>
                        <th>Type</th>
                        <th style="text-align: right;">Call OI</th>
                        <th style="text-align: right;">Put OI</th>
                        <th style="text-align: right;">Total OI</th>
                        <th>Position</th>
                    </tr>
            `;

            gravity.levels.forEach(lvl => {
                const isAbove = lvl.strike > spot;
                const distPct = ((lvl.strike - spot) / spot * 100).toFixed(1);
                const posClass = isAbove ? 'bearish' : 'bullish';

                const typeColors = {
                    'PUT_WALL': '#00ff88',
                    'CALL_WALL': '#ff4444',
                    'FORTRESS': '#ffaa00'
                };
                const typeColor = typeColors[lvl.classification] || '#888';
                const tierBadge = lvl.tier === 1
                    ? '<span style="background: #aa55ff; color: #000; padding: 2px 8px; border-radius: 10px; font-size: 0.8em; font-weight: bold;">T1</span>'
                    : '<span style="background: #444; color: #aaa; padding: 2px 8px; border-radius: 10px; font-size: 0.8em;">T2</span>';

                html += `
                    <tr style="border-bottom: 1px solid rgba(255,255,255,0.1);">
                        <td style="text-align: left; font-weight: bold; padding: 10px;">${formatPrice(lvl.strike)}</td>
                        <td style="text-align: center; padding: 10px;">${tierBadge}</td>
                        <td style="text-align: center; padding: 10px; color: ${typeColor}; font-weight: bold;">${lvl.classification}</td>
                        <td style="text-align: right; padding: 10px; color: #00ff88;">${lvl.call_oi.toFixed(1)}</td>
                        <td style="text-align: right; padding: 10px; color: #ff4444;">${lvl.put_oi.toFixed(1)}</td>
                        <td style="text-align: right; padding: 10px; font-weight: bold; color: #00d4ff;">${lvl.total_oi.toFixed(1)}</td>
                        <td style="text-align: center; padding: 10px;" class="${posClass}">${isAbove ? '↑' : '↓'} ${distPct > 0 ? '+' : ''}${distPct}%</td>
                    </tr>
                `;
            });

            html += '</table>';
            return html;
        }

        async function refreshData() {
            try {
                const response = await fetch('/api/dashboard');
                const data = await response.json();

                // Update price
                if (data.price) {
                    document.getElementById('btc-price').innerHTML = formatPrice(data.price);
                }

                // Update timestamp
                document.getElementById('last-update').innerHTML = new Date().toLocaleTimeString();

                // Update sections
                document.getElementById('latest-signal').innerHTML = renderSignal(data.latest_signal);
                document.getElementById('oi-metrics').innerHTML = renderOIMetrics(data.metrics);
                document.getElementById('flow-analysis').innerHTML = renderFlowAnalysis(data.flow);
                document.getElementById('recent-alerts').innerHTML = renderAlerts(data.alerts);
                document.getElementById('signal-history').innerHTML = renderSignalHistory(data.signals);
                document.getElementById('key-levels').innerHTML = renderKeyLevels(data.key_levels, data.price);
                document.getElementById('top-strikes').innerHTML = renderTopStrikes(data.top_strikes, data.price, data.data_timestamp);

                // OI Gravity sections
                document.getElementById('gravity-map').innerHTML = renderGravityMap(data.oi_gravity);
                document.getElementById('gravity-signals').innerHTML = renderGravitySignals(data.oi_gravity);
                document.getElementById('gravity-levels').innerHTML = renderGravityLevels(data.oi_gravity);

            } catch (error) {
                console.error('Error fetching data:', error);
            }
        }

        // Initial load
        refreshData();

        // Auto-refresh every 30 seconds
        setInterval(refreshData, 30000);

        // Server-Sent Events for real-time updates
        const eventSource = new EventSource('/api/stream');
        eventSource.onmessage = function(event) {
            const data = JSON.parse(event.data);
            if (data.type === 'signal') {
                document.getElementById('latest-signal').innerHTML = renderSignal(data.signal);
            } else if (data.type === 'alert') {
                refreshData();  // Refresh all data on new alert
            }
        };
    </script>
</body>
</html>
"""


@app.route('/')
def dashboard():
    """Main dashboard page"""
    return render_template_string(DASHBOARD_HTML)


@app.route('/api/dashboard')
def api_dashboard():
    """API endpoint for dashboard data"""
    try:
        db = OIDatabase()

        # Get latest signal
        signals = db.get_recent_signals(10)
        latest_signal = signals[0] if signals else None

        # Get latest metrics
        metrics = db.get_metrics_history(hours_back=1)
        latest_metrics = metrics[-1] if metrics else None

        # Get recent alerts
        db.cursor.execute('''
            SELECT * FROM alerts
            ORDER BY timestamp DESC
            LIMIT 5
        ''')
        alerts = [dict(row) for row in db.cursor.fetchall()]

        # Get current price first for strike filtering
        current_price = None
        if latest_metrics:
            current_price = latest_metrics.get('underlying_price')

        # Get the actual latest timestamp
        db.cursor.execute('SELECT MAX(timestamp) FROM oi_snapshots')
        latest_ts = db.cursor.fetchone()[0]

        # Get top strikes by OI from latest snapshot
        # Filter to strikes within ±20% of current price for relevance
        if current_price and latest_ts:
            min_strike = current_price * 0.80
            max_strike = current_price * 1.20
            db.cursor.execute('''
                SELECT strike_price, call_oi, put_oi, (call_oi + put_oi) as total,
                       COALESCE(call_oi_usd, 0) as call_usd, COALESCE(put_oi_usd, 0) as put_usd
                FROM oi_snapshots
                WHERE timestamp = ?
                AND strike_price BETWEEN ? AND ?
                ORDER BY total DESC
                LIMIT 10
            ''', (latest_ts, min_strike, max_strike))
        else:
            db.cursor.execute('''
                SELECT strike_price, call_oi, put_oi, (call_oi + put_oi) as total,
                       COALESCE(call_oi_usd, 0) as call_usd, COALESCE(put_oi_usd, 0) as put_usd
                FROM oi_snapshots
                WHERE timestamp = (SELECT MAX(timestamp) FROM oi_snapshots)
                ORDER BY total DESC
                LIMIT 10
            ''')

        top_strikes = [
            {'strike': row[0], 'call_oi': row[1], 'put_oi': row[2], 'total': row[3],
             'call_oi_usd': row[4], 'put_oi_usd': row[5]}
            for row in db.cursor.fetchall()
        ]

        # Add data timestamp for user reference
        data_timestamp = latest_ts

        # Calculate flow (if we have historical data)
        flow = None
        db.cursor.execute('''
            SELECT DISTINCT timestamp FROM oi_snapshots
            ORDER BY timestamp DESC LIMIT 2
        ''')
        timestamps = [row[0] for row in db.cursor.fetchall()]

        if len(timestamps) >= 2:
            # Get old and new OI totals (contracts and USD)
            db.cursor.execute('''
                SELECT SUM(call_oi), SUM(put_oi),
                       SUM(COALESCE(call_oi_usd, 0)), SUM(COALESCE(put_oi_usd, 0))
                FROM oi_snapshots
                WHERE timestamp = ?
            ''', (timestamps[0],))
            new_oi = db.cursor.fetchone()

            db.cursor.execute('''
                SELECT SUM(call_oi), SUM(put_oi),
                       SUM(COALESCE(call_oi_usd, 0)), SUM(COALESCE(put_oi_usd, 0))
                FROM oi_snapshots
                WHERE timestamp = ?
            ''', (timestamps[1],))
            old_oi = db.cursor.fetchone()

            if new_oi and old_oi:
                new_call = new_oi[0] or 0
                new_put = new_oi[1] or 0
                new_call_usd = new_oi[2] or 0
                new_put_usd = new_oi[3] or 0
                old_call = old_oi[0] or 0
                old_put = old_oi[1] or 0
                old_call_usd = old_oi[2] or 0
                old_put_usd = old_oi[3] or 0

                call_change = new_call - old_call
                put_change = new_put - old_put
                net_change = call_change - put_change

                # Calculate PCR change (CONTRARIAN indicator)
                # PCR decreasing = more calls = overbought = BEARISH
                # PCR increasing = more puts = oversold = BULLISH
                new_pcr = new_put / new_call if new_call > 0 else 1.0
                old_pcr = old_put / old_call if old_call > 0 else 1.0
                pcr_change = new_pcr - old_pcr  # Negative = bearish, Positive = bullish
                pcr_change_pct = (pcr_change / old_pcr * 100) if old_pcr > 0 else 0

                # Combined logic: OI flow + PCR change (CONTRARIAN)
                # PCR decreasing = overbought = bearish, PCR increasing = oversold = bullish
                bullish_score = 0
                bearish_score = 0

                # OI flow component
                if call_change > put_change:
                    bullish_score += 1
                    if call_change > put_change * 1.5 and call_change > 500:
                        bullish_score += 1
                elif put_change > call_change:
                    bearish_score += 1
                    if put_change > call_change * 1.5 and put_change > 500:
                        bearish_score += 1

                # PCR change component (CONTRARIAN - stronger signal)
                # PCR decreasing = too many calls = overbought = BEARISH
                # PCR increasing = too many puts = oversold = BULLISH
                if pcr_change < -0.02:  # PCR dropped by 0.02+ (call heavy)
                    bearish_score += 2
                elif pcr_change < 0:
                    bearish_score += 1
                elif pcr_change > 0.02:  # PCR increased by 0.02+ (put heavy)
                    bullish_score += 2
                elif pcr_change > 0:
                    bullish_score += 1

                # Determine direction based on combined score
                if bullish_score >= 3:
                    direction = "BULLISH (strong)"
                elif bullish_score >= 2 and bullish_score > bearish_score:
                    direction = "BULLISH (moderate)"
                elif bearish_score >= 3:
                    direction = "BEARISH (strong)"
                elif bearish_score >= 2 and bearish_score > bullish_score:
                    direction = "BEARISH (moderate)"
                else:
                    direction = "NEUTRAL"

                flow = {
                    'direction': direction,
                    'call_change': call_change,
                    'put_change': put_change,
                    'net_change': net_change,
                    'old_call_oi': old_call,
                    'old_put_oi': old_put,
                    'new_call_oi': new_call,
                    'new_put_oi': new_put,
                    'old_call_oi_usd': old_call_usd,
                    'old_put_oi_usd': old_put_usd,
                    'new_call_oi_usd': new_call_usd,
                    'new_put_oi_usd': new_put_usd,
                    'old_pcr': round(old_pcr, 3),
                    'new_pcr': round(new_pcr, 3),
                    'pcr_change': round(pcr_change, 4),
                    'pcr_change_pct': round(pcr_change_pct, 2)
                }

        # Get current price
        price = None
        if latest_metrics:
            price = latest_metrics.get('underlying_price')

        # Calculate key levels (highest OI above and below price)
        key_levels = {'resistance': None, 'support': None, 'top_strikes': []}
        if current_price and latest_ts:
            # Get highest OI strike ABOVE current price (resistance)
            db.cursor.execute('''
                SELECT strike_price, call_oi, put_oi, (call_oi + put_oi) as total,
                       COALESCE(call_oi_usd, 0), COALESCE(put_oi_usd, 0)
                FROM oi_snapshots
                WHERE timestamp = ?
                AND strike_price > ?
                ORDER BY total DESC
                LIMIT 1
            ''', (latest_ts, current_price))
            resistance = db.cursor.fetchone()
            if resistance:
                key_levels['resistance'] = {
                    'strike': resistance[0],
                    'call_oi': resistance[1],
                    'put_oi': resistance[2],
                    'total': resistance[3],
                    'call_oi_usd': resistance[4],
                    'put_oi_usd': resistance[5]
                }

            # Get highest OI strike BELOW current price (support)
            db.cursor.execute('''
                SELECT strike_price, call_oi, put_oi, (call_oi + put_oi) as total,
                       COALESCE(call_oi_usd, 0), COALESCE(put_oi_usd, 0)
                FROM oi_snapshots
                WHERE timestamp = ?
                AND strike_price < ?
                ORDER BY total DESC
                LIMIT 1
            ''', (latest_ts, current_price))
            support = db.cursor.fetchone()
            if support:
                key_levels['support'] = {
                    'strike': support[0],
                    'call_oi': support[1],
                    'put_oi': support[2],
                    'total': support[3],
                    'call_oi_usd': support[4],
                    'put_oi_usd': support[5]
                }

            # Get top 3 strikes by total OI (overall highest)
            db.cursor.execute('''
                SELECT strike_price, call_oi, put_oi, (call_oi + put_oi) as total,
                       COALESCE(call_oi_usd, 0), COALESCE(put_oi_usd, 0)
                FROM oi_snapshots
                WHERE timestamp = ?
                ORDER BY total DESC
                LIMIT 3
            ''', (latest_ts,))
            top_3 = db.cursor.fetchall()
            key_levels['top_strikes'] = [
                {'strike': row[0], 'call_oi': row[1], 'put_oi': row[2], 'total': row[3],
                 'call_oi_usd': row[4], 'put_oi_usd': row[5]}
                for row in top_3
            ]

            # Get nearest strikes to current price (within ±5%), sorted by OI
            near_min = current_price * 0.95
            near_max = current_price * 1.05
            db.cursor.execute('''
                SELECT strike_price, call_oi, put_oi, (call_oi + put_oi) as total,
                       ABS(strike_price - ?) as distance,
                       COALESCE(call_oi_usd, 0), COALESCE(put_oi_usd, 0)
                FROM oi_snapshots
                WHERE timestamp = ?
                AND strike_price BETWEEN ? AND ?
                ORDER BY total DESC
                LIMIT 5
            ''', (current_price, latest_ts, near_min, near_max))
            nearest = db.cursor.fetchall()
            key_levels['nearest_strikes'] = [
                {'strike': row[0], 'call_oi': row[1], 'put_oi': row[2], 'total': row[3],
                 'distance': row[4], 'call_oi_usd': row[5], 'put_oi_usd': row[6]}
                for row in nearest
            ]

        # ===================================================================
        # OI Gravity data from bitcoin_OI/oi_gravity.db
        # ===================================================================
        oi_gravity = None
        gravity_data = get_oi_gravity_data()
        if gravity_data:
            gravity_levels = []
            for lvl in gravity_data["levels"]:
                gravity_levels.append({
                    "strike": lvl["strike"],
                    "total_oi": lvl["total_oi"],
                    "call_oi": lvl["call_oi"],
                    "put_oi": lvl["put_oi"],
                    "tier": lvl["tier"],
                    "classification": lvl["classification"],
                })

            oi_gravity = {
                "spot_price": gravity_data["spot_price"],
                "max_pain": gravity_data["max_pain"],
                "pcr": gravity_data["pcr"],
                "pcr_bias": gravity_data["pcr_bias"],
                "clarity": gravity_data["clarity"],
                "levels": gravity_levels,
                "signals": gravity_data["signals"],
                "snapshot_ts": gravity_data["snapshot_ts"],
                "db_stats": {
                    "n_snapshots": gravity_data["stats"]["n_snapshots"],
                    "n_rows": gravity_data["stats"]["n_rows"],
                    "oldest": gravity_data["stats"]["oldest"],
                    "newest": gravity_data["stats"]["newest"],
                },
            }

            # Also store OI Gravity signals into the trader DB for history
            if gravity_data["signals"]:
                for sig in gravity_data["signals"]:
                    db.insert_signal(
                        timestamp=sig["timestamp"],
                        signal_type=sig["signal_type"],
                        confidence=sig["confidence"],
                        entry_price=sig["entry_price"],
                        target_price=sig["target_price"],
                        stop_loss=sig["stop_loss"],
                        reason=sig["reason"],
                        metrics={"setup": sig["setup"], "source": "oi_gravity"},
                    )

        return jsonify({
            'price': price,
            'latest_signal': latest_signal,
            'signals': signals,
            'metrics': latest_metrics,
            'alerts': alerts,
            'flow': flow,
            'top_strikes': top_strikes,
            'key_levels': key_levels,
            'data_timestamp': data_timestamp,
            'oi_gravity': oi_gravity,
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stream')
def stream():
    """Server-Sent Events for real-time updates"""
    def generate():
        db = OIDatabase()
        last_signal_count = 0
        last_alert_count = 0

        while True:
            try:
                # Check for new signals
                signals = db.get_recent_signals(1)
                current_signal_count = len(signals) if signals else 0

                if signals and current_signal_count > last_signal_count:
                    yield f"data: {json.dumps({'type': 'signal', 'signal': signals[0]})}\n\n"
                    last_signal_count = current_signal_count

                # Check for new alerts
                db.cursor.execute('SELECT COUNT(*) FROM alerts')
                current_alert_count = db.cursor.fetchone()[0]

                if current_alert_count > last_alert_count:
                    yield f"data: {json.dumps({'type': 'alert'})}\n\n"
                    last_alert_count = current_alert_count

                time.sleep(5)

            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                time.sleep(10)

    return Response(generate(), mimetype='text/event-stream')


def run_dashboard(host='127.0.0.1', port=5000, debug=False):
    """Run the dashboard server"""
    print(f"\n{'='*60}")
    print("BTC OI TRADER - WEB DASHBOARD")
    print(f"{'='*60}")
    print(f"\nDashboard URL: http://{host}:{port}")
    print("\nFeatures:")
    print("  - Real-time signal updates")
    print("  - OI metrics visualization")
    print("  - Flow analysis")
    print("  - Alert notifications")
    print(f"\nPress Ctrl+C to stop the dashboard")
    print(f"{'='*60}\n")

    app.run(host=host, port=port, debug=debug, threaded=True)


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description="BTC OI Trader Web Dashboard")
    parser.add_argument('--host', default='127.0.0.1', help='Host address')
    parser.add_argument('--port', type=int, default=5000, help='Port number')
    parser.add_argument('--debug', action='store_true', help='Enable debug mode')

    args = parser.parse_args()

    run_dashboard(host=args.host, port=args.port, debug=args.debug)
