"""
Delta OI Analyzer - Analyzes changes in Open Interest (flow analysis)
This is CRITICAL for trading decisions - tracks where new money is flowing
"""
from typing import Dict, List, Optional
from datetime import datetime, timedelta
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import settings, strategy_config
from data.database import OIDatabase


class DeltaOIAnalyzer:
    """Analyzes OI changes and flow direction"""

    def __init__(self, db: OIDatabase = None):
        """Initialize analyzer"""
        self.db = db or OIDatabase()

    # ========================================================================
    # OI FLOW ANALYSIS
    # ========================================================================

    def get_oi_flow(self, timeframe: str = '1h') -> Dict:
        """
        Calculate net OI flow for a timeframe

        Returns:
            {
                'timeframe': str,
                'total_call_flow': float,
                'total_put_flow': float,
                'net_flow': float,
                'flow_direction': 'bullish' / 'bearish' / 'neutral',
                'flow_strength': float,
                'top_call_increases': [strikes with largest call OI increases],
                'top_put_increases': [strikes with largest put OI increases]
            }
        """
        try:
            # Get OI changes for this timeframe
            changes = self.db.get_oi_changes(timeframe, limit=500)

            if not changes:
                return None

            # Get latest changes (most recent timestamp)
            latest_time = max(c['timestamp'] for c in changes)
            latest_changes = [c for c in changes if c['timestamp'] == latest_time]

            # Calculate totals
            total_call_flow = sum(c['call_oi_change'] for c in latest_changes)
            total_put_flow = sum(c['put_oi_change'] for c in latest_changes)
            net_flow = total_call_flow - total_put_flow

            # Determine flow direction and strength
            if net_flow > settings.STRONG_BULLISH_FLOW:
                direction = 'bullish'
                strength = 'strong'
            elif net_flow > 0:
                direction = 'bullish'
                strength = 'moderate'
            elif net_flow < settings.STRONG_BEARISH_FLOW:
                direction = 'bearish'
                strength = 'strong'
            elif net_flow < 0:
                direction = 'bearish'
                strength = 'moderate'
            else:
                direction = 'neutral'
                strength = 'weak'

            # Find top increases
            call_increases = sorted(
                [c for c in latest_changes if c['call_oi_change'] > 0],
                key=lambda x: x['call_oi_change'],
                reverse=True
            )[:5]

            put_increases = sorted(
                [c for c in latest_changes if c['put_oi_change'] > 0],
                key=lambda x: x['put_oi_change'],
                reverse=True
            )[:5]

            return {
                'timeframe': timeframe,
                'timestamp': latest_time,
                'total_call_flow': total_call_flow,
                'total_put_flow': total_put_flow,
                'net_flow': net_flow,
                'flow_direction': direction,
                'flow_strength': strength,
                'top_call_increases': [
                    {
                        'strike': c['strike_price'],
                        'change': c['call_oi_change'],
                        'change_percent': c['call_oi_change_percent']
                    }
                    for c in call_increases
                ],
                'top_put_increases': [
                    {
                        'strike': c['strike_price'],
                        'change': c['put_oi_change'],
                        'change_percent': c['put_oi_change_percent']
                    }
                    for c in put_increases
                ]
            }

        except Exception as e:
            print(f"Error calculating OI flow: {e}")
            return None

    def get_multi_timeframe_flow(self) -> Dict:
        """
        Get OI flow across all configured timeframes

        Returns:
            {
                '15min': flow_data,
                '1h': flow_data,
                '4h': flow_data,
                '24h': flow_data
            }
        """
        flows = {}

        for timeframe in settings.LOOKBACK_PERIODS.keys():
            flow = self.get_oi_flow(timeframe)
            if flow:
                flows[timeframe] = flow

        return flows

    def get_flow_signal(self, flow_data: Dict) -> Dict:
        """
        Generate trading signal based on flow

        Returns:
            {
                'signal': 'long' / 'short' / 'neutral',
                'confidence': int,
                'score': int,
                'reason': str
            }
        """
        if not flow_data:
            return {'signal': 'neutral', 'confidence': 0, 'score': 0, 'reason': 'No flow data'}

        net_flow = flow_data['net_flow']
        direction = flow_data['flow_direction']
        strength = flow_data['flow_strength']

        # Calculate score
        if strength == 'strong':
            score = 80
            confidence = 85
        elif strength == 'moderate':
            score = 60
            confidence = 65
        else:
            score = 30
            confidence = 40

        if direction == 'bullish':
            signal = 'long'
            reason = f"Strong call flow ({net_flow:+,.0f} net) indicates bullish positioning"
        elif direction == 'bearish':
            signal = 'short'
            reason = f"Strong put flow ({net_flow:+,.0f} net) indicates bearish positioning"
        else:
            signal = 'neutral'
            reason = "Balanced flow, no clear directional bias"

        return {
            'signal': signal,
            'confidence': confidence,
            'score': score,
            'reason': reason,
            'net_flow': net_flow
        }

    # ========================================================================
    # OI SPIKE DETECTION
    # ========================================================================

    def detect_oi_spikes(self, timeframe: str = '5min') -> Dict:
        """
        Detect unusual OI spikes at specific strikes

        Uses timeframe-specific thresholds for early detection:
        - 5min: 8% threshold (catch spikes BEFORE moves)
        - 10min: 10% threshold
        - 15min: 12% threshold
        - 1h: 20% threshold

        Returns:
            {
                'call_spikes': [strikes with unusual call OI increases],
                'put_spikes': [strikes with unusual put OI increases],
                'alerts': [alert messages]
            }
        """
        try:
            changes = self.db.get_oi_changes(timeframe, limit=500)
            if not changes:
                return None

            # Get latest changes
            latest_time = max(c['timestamp'] for c in changes)
            latest_changes = [c for c in changes if c['timestamp'] == latest_time]

            # Use timeframe-specific threshold for early detection
            spike_thresholds = getattr(settings, 'OI_SPIKE_THRESHOLDS', {})
            threshold = spike_thresholds.get(timeframe, settings.OI_SPIKE_THRESHOLD)

            call_spikes = []
            put_spikes = []
            alerts = []

            for change in latest_changes:
                strike = change['strike_price']

                # Check call spikes with timeframe-specific threshold
                if change['call_oi_change_percent'] and \
                   change['call_oi_change_percent'] >= threshold:
                    severity = 'critical' if change['call_oi_change_percent'] > 30 else \
                              'high' if change['call_oi_change_percent'] > 20 else 'medium'
                    call_spikes.append({
                        'strike': strike,
                        'change': change['call_oi_change'],
                        'change_percent': change['call_oi_change_percent'],
                        'severity': severity,
                        'timeframe': timeframe
                    })
                    alerts.append(
                        f"[EARLY SPIKE] CALL: ${strike:,.0f} +{change['call_oi_change_percent']:.1f}% "
                        f"({change['call_oi_change']:+,.0f}) in {timeframe}"
                    )

                # Check put spikes with timeframe-specific threshold
                if change['put_oi_change_percent'] and \
                   change['put_oi_change_percent'] >= threshold:
                    severity = 'critical' if change['put_oi_change_percent'] > 30 else \
                              'high' if change['put_oi_change_percent'] > 20 else 'medium'
                    put_spikes.append({
                        'strike': strike,
                        'change': change['put_oi_change'],
                        'change_percent': change['put_oi_change_percent'],
                        'severity': severity,
                        'timeframe': timeframe
                    })
                    alerts.append(
                        f"[EARLY SPIKE] PUT: ${strike:,.0f} +{change['put_oi_change_percent']:.1f}% "
                        f"({change['put_oi_change']:+,.0f}) in {timeframe}"
                    )

            return {
                'timeframe': timeframe,
                'timestamp': latest_time,
                'threshold_used': threshold,
                'call_spikes': sorted(call_spikes, key=lambda x: x['change_percent'], reverse=True),
                'put_spikes': sorted(put_spikes, key=lambda x: x['change_percent'], reverse=True),
                'alerts': alerts
            }

        except Exception as e:
            print(f"Error detecting OI spikes: {e}")
            return None

    def get_spike_signal(self, spikes: Dict, current_price: float) -> Dict:
        """
        Generate signal based on OI spikes

        Returns trading signal if spikes indicate strong directional move
        """
        if not spikes or (not spikes['call_spikes'] and not spikes['put_spikes']):
            return {'signal': 'neutral', 'score': 0, 'reason': 'No significant OI spikes'}

        call_spikes = spikes['call_spikes']
        put_spikes = spikes['put_spikes']

        # Analyze spike locations relative to current price
        call_strikes_above = [s for s in call_spikes if s['strike'] > current_price]
        put_strikes_below = [s for s in put_spikes if s['strike'] < current_price]

        # Gamma squeeze potential
        if call_strikes_above and len(call_strikes_above) >= 2:
            closest_spike = min(call_strikes_above, key=lambda x: abs(x['strike'] - current_price))
            distance_pct = abs((closest_spike['strike'] - current_price) / current_price * 100)

            if distance_pct < strategy_config.GAMMA_SQUEEZE['price_distance_percent']:
                return {
                    'signal': 'long',
                    'score': 85,
                    'confidence': 80,
                    'reason': f"Gamma squeeze setup: Heavy call accumulation at ${closest_spike['strike']:,.0f} "
                            f"({distance_pct:.1f}% above price)",
                    'trade_type': 'gamma_squeeze'
                }

        # Protective puts or bearish positioning
        if put_strikes_below and len(put_strikes_below) >= 2:
            total_put_increase = sum(s['change'] for s in put_strikes_below)
            if total_put_increase > 5000:
                return {
                    'signal': 'short',
                    'score': 75,
                    'confidence': 70,
                    'reason': f"Heavy put accumulation below price ({total_put_increase:,.0f} contracts)",
                    'trade_type': 'bearish_flow'
                }

        return {'signal': 'neutral', 'score': 40, 'reason': 'OI spikes present but no clear setup'}

    # ========================================================================
    # FLOW REVERSAL DETECTION
    # ========================================================================

    def detect_flow_reversal(self) -> Optional[Dict]:
        """
        Detect if OI flow has reversed direction

        Returns:
            {
                'reversal_detected': bool,
                'previous_direction': str,
                'current_direction': str,
                'magnitude': float,
                'signal': dict
            }
        """
        try:
            # Use 5min window for fast reversal detection
            current_flow = self.get_oi_flow('5min')
            past_flow = self.get_oi_flow('15min')  # Compare to 15min for reversal

            if not current_flow or not past_flow:
                return None

            current_direction = current_flow['flow_direction']
            past_direction = past_flow['flow_direction']

            # Check if reversed
            reversal_detected = False
            if (past_direction == 'bullish' and current_direction == 'bearish') or \
               (past_direction == 'bearish' and current_direction == 'bullish'):

                # Calculate magnitude of reversal
                magnitude = abs(current_flow['net_flow'] - past_flow['net_flow'])

                if magnitude >= strategy_config.FLOW_REVERSAL['reversal_threshold']:
                    reversal_detected = True

                    return {
                        'reversal_detected': True,
                        'previous_direction': past_direction,
                        'current_direction': current_direction,
                        'magnitude': magnitude,
                        'signal': {
                            'signal': 'long' if current_direction == 'bullish' else 'short',
                            'score': 85,
                            'confidence': 80,
                            'reason': f"Flow reversal: {past_direction} -> {current_direction} "
                                     f"(magnitude: {magnitude:,.0f})"
                        }
                    }

            return {
                'reversal_detected': False,
                'previous_direction': past_direction,
                'current_direction': current_direction,
                'magnitude': 0
            }

        except Exception as e:
            print(f"Error detecting flow reversal: {e}")
            return None

    # ========================================================================
    # COMPREHENSIVE FLOW ANALYSIS
    # ========================================================================

    def get_full_flow_analysis(self, current_price: float) -> Dict:
        """
        Complete Delta OI analysis across all timeframes

        Returns comprehensive flow analysis dictionary
        """
        try:
            # Multi-timeframe flow (collect ALL timeframes for data)
            multi_flow = self.get_multi_timeframe_flow()

            # OI spikes - detect across multiple timeframes
            spikes_5min = self.detect_oi_spikes('5min')
            spikes_15min = self.detect_oi_spikes('15min')
            spikes_1h = self.detect_oi_spikes('1h')

            # Flow reversal
            reversal = self.detect_flow_reversal()

            # Generate signals - USE 5MIN ONLY for fastest reaction
            flow_signal_5min = self.get_flow_signal(multi_flow.get('5min'))

            # Use 5min spikes ONLY for signal generation
            spike_signal = None
            if spikes_5min and (spikes_5min.get('call_spikes') or spikes_5min.get('put_spikes')):
                spike_signal = self.get_spike_signal(spikes_5min, current_price)

            analysis = {
                'timestamp': datetime.now(),
                'current_price': current_price,

                # Flow across ALL timeframes (for display/data)
                'multi_timeframe_flow': multi_flow,

                # OI spikes across timeframes
                'spikes_5min': spikes_5min,
                'spikes_15min': spikes_15min,
                'spikes_1h': spikes_1h,

                # Flow reversal
                'flow_reversal': reversal,

                # Signals - USE 5MIN ONLY for analysis
                'signals': {
                    'flow_1h': flow_signal_5min,  # Using 5min data for signals
                    'flow_4h': flow_signal_5min,  # Using 5min data for signals
                    'spike_signal': spike_signal,
                    'reversal_signal': reversal['signal'] if reversal and reversal.get('reversal_detected') else None
                }
            }

            return analysis

        except Exception as e:
            print(f"Error in full flow analysis: {e}")
            return None

    # ========================================================================
    # FLOW STRENGTH SCORING
    # ========================================================================

    def calculate_flow_confluence_score(self, multi_flow: Dict) -> Dict:
        """
        Calculate confluence score when multiple timeframes align

        Returns:
            {
                'score': int (0-100),
                'aligned_timeframes': int,
                'direction': str,
                'strength': str
            }
        """
        if not multi_flow:
            return {'score': 0, 'aligned_timeframes': 0, 'direction': 'neutral', 'strength': 'none'}

        # Count aligned directions
        directions = [flow['flow_direction'] for flow in multi_flow.values() if flow]

        bullish_count = directions.count('bullish')
        bearish_count = directions.count('bearish')
        total_count = len(directions)

        if bullish_count >= 3:
            return {
                'score': 90,
                'aligned_timeframes': bullish_count,
                'direction': 'bullish',
                'strength': 'very_strong'
            }
        elif bearish_count >= 3:
            return {
                'score': 90,
                'aligned_timeframes': bearish_count,
                'direction': 'bearish',
                'strength': 'very_strong'
            }
        elif bullish_count >= 2:
            return {
                'score': 70,
                'aligned_timeframes': bullish_count,
                'direction': 'bullish',
                'strength': 'strong'
            }
        elif bearish_count >= 2:
            return {
                'score': 70,
                'aligned_timeframes': bearish_count,
                'direction': 'bearish',
                'strength': 'strong'
            }
        else:
            return {
                'score': 30,
                'aligned_timeframes': 0,
                'direction': 'neutral',
                'strength': 'weak'
            }


# ============================================================================
# USAGE EXAMPLE
# ============================================================================
if __name__ == "__main__":
    """Test the Delta OI analyzer"""
    analyzer = DeltaOIAnalyzer()

    print("=== Delta OI Flow Analysis ===\n")

    # Multi-timeframe flow
    multi_flow = analyzer.get_multi_timeframe_flow()
    if multi_flow:
        for tf, flow in multi_flow.items():
            print(f"\n{tf.upper()} Flow:")
            print(f"  Direction: {flow['flow_direction']} ({flow['flow_strength']})")
            print(f"  Net Flow: {flow['net_flow']:+,.0f} contracts")
            print(f"  Call Flow: {flow['total_call_flow']:+,.0f}")
            print(f"  Put Flow: {flow['total_put_flow']:+,.0f}")

    # Check for spikes - USE 5MIN ONLY for signal generation
    print("\n=== OI Spikes (5min - Signal Window) ===")
    spikes = analyzer.detect_oi_spikes('5min')
    if spikes and spikes['alerts']:
        for alert in spikes['alerts']:
            print(alert)
    else:
        print("No significant OI spikes detected")

    # Check for flow reversal
    print("\n=== Flow Reversal ===")
    reversal = analyzer.detect_flow_reversal()
    if reversal:
        if reversal['reversal_detected']:
            print(f"[REVERSAL] REVERSAL DETECTED!")
            print(f"  {reversal['previous_direction']} -> {reversal['current_direction']}")
            print(f"  Magnitude: {reversal['magnitude']:,.0f} contracts")
        else:
            print(f"No reversal. Direction: {reversal['current_direction']}")
