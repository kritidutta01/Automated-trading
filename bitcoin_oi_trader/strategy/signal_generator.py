"""
Signal Generator - Combines all analysis to generate trading signals
"""
from typing import Dict, Optional, List
from datetime import datetime
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import settings, strategy_config
from data.database import OIDatabase
from data.api_client import ExchangeClient
from analysis.oi_analyzer import OIAnalyzer
from analysis.delta_oi_analyzer import DeltaOIAnalyzer


class SignalGenerator:
    """Generates trading signals by combining OI and flow analysis"""

    def __init__(self):
        """Initialize signal generator"""
        self.db = OIDatabase()
        self.client = ExchangeClient()
        self.oi_analyzer = OIAnalyzer(self.db)
        self.delta_analyzer = DeltaOIAnalyzer(self.db)

    # ========================================================================
    # SIGNAL GENERATION
    # ========================================================================

    def generate_signal(self) -> Optional[Dict]:
        """
        Main method: Generate comprehensive trading signal

        Returns:
            {
                'timestamp': datetime,
                'signal': 'LONG' / 'SHORT' / 'NEUTRAL',
                'confidence': int (0-100),
                'entry_price': float,
                'target_price': float,
                'stop_loss': float,
                'position_size_percent': float,
                'reason': str,
                'analysis_breakdown': dict,
                'risk_reward': float
            }
        """
        try:
            print("\n" + "="*70)
            print("GENERATING TRADING SIGNAL")
            print("="*70)

            # Get current price
            current_price = self.client.get_current_price()
            if not current_price:
                print("[ERROR] Failed to get current price")
                return None

            print(f"\nCurrent BTC Price: ${current_price:,.2f}")

            # Get OI analysis
            oi_analysis = self.oi_analyzer.get_full_oi_analysis()
            if not oi_analysis:
                print("[ERROR] No OI analysis available")
                return None

            # Get Delta OI analysis
            flow_analysis = self.delta_analyzer.get_full_flow_analysis(current_price)
            if not flow_analysis:
                print("[ERROR] No flow analysis available")
                return None

            # Score each component
            scores = self._calculate_component_scores(oi_analysis, flow_analysis, current_price)

            # Calculate final signal
            signal_result = self._calculate_final_signal(scores, current_price)

            # Add analysis breakdown
            signal_result['analysis_breakdown'] = {
                'oi_analysis': oi_analysis,
                'flow_analysis': flow_analysis,
                'component_scores': scores
            }

            # Store signal in database
            if signal_result['signal'] != 'NEUTRAL':
                self.db.insert_signal(
                    timestamp=signal_result['timestamp'],
                    signal_type=signal_result['signal'],
                    confidence=signal_result['confidence'],
                    entry_price=signal_result['entry_price'],
                    target_price=signal_result.get('target_price'),
                    stop_loss=signal_result.get('stop_loss'),
                    reason=signal_result['reason'],
                    metrics=scores
                )

            self._print_signal_summary(signal_result)

            return signal_result

        except Exception as e:
            print(f"[ERROR] Error generating signal: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _calculate_component_scores(self, oi_analysis: Dict, flow_analysis: Dict,
                                    current_price: float) -> Dict:
        """
        Score each analysis component

        Returns dict of scores and signals for each component
        """
        scores = {}

        # 1. OI Flow Score - USE 5MIN ONLY for fastest signal detection
        flow_5min = flow_analysis['signals']['flow_1h']  # 5min data

        if flow_5min:
            scores['oi_flow'] = {
                'score': flow_5min['score'],
                'signal': flow_5min['signal'],
                'weight': strategy_config.SIGNAL_WEIGHTS['oi_flow'],
                'reason': f"5min flow: {flow_5min['signal']} ({flow_5min.get('net_flow', 0):+,.0f} contracts)"
            }
        else:
            scores['oi_flow'] = {
                'score': 30,
                'signal': 'neutral',
                'weight': strategy_config.SIGNAL_WEIGHTS['oi_flow'],
                'reason': 'No 5min flow data available'
            }

        # 2. OI Magnitude Score (spikes)
        spike_signal = flow_analysis['signals'].get('spike_signal')
        if spike_signal and spike_signal['score'] > 50:
            scores['oi_magnitude'] = {
                'score': spike_signal['score'],
                'signal': spike_signal['signal'],
                'weight': strategy_config.SIGNAL_WEIGHTS['oi_magnitude'],
                'reason': spike_signal['reason']
            }
        else:
            scores['oi_magnitude'] = {
                'score': 30,
                'signal': 'neutral',
                'weight': strategy_config.SIGNAL_WEIGHTS['oi_magnitude'],
                'reason': 'No significant OI spikes'
            }

        # 3. Put/Call Ratio Score (absolute value)
        pc_analysis = oi_analysis['pc_ratio_analysis']
        pc_score = pc_analysis['score']
        pc_signal = 'long' if pc_analysis['signal'] == 'bullish' else \
                   'short' if pc_analysis['signal'] == 'bearish' else 'neutral'

        scores['pc_ratio'] = {
            'score': pc_score,
            'signal': pc_signal,
            'weight': strategy_config.SIGNAL_WEIGHTS['pc_ratio'],
            'reason': pc_analysis['reason']
        }

        # 3b. PCR Change Score (CONTRARIAN: PCR down=bearish, PCR up=bullish)
        pcr_change_signal = self._calculate_pcr_change_signal()
        if pcr_change_signal:
            scores['pcr_change'] = {
                'score': pcr_change_signal['score'],
                'signal': pcr_change_signal['signal'],
                'weight': 20,  # Strong weight for PCR change
                'reason': pcr_change_signal['reason']
            }

        # 4. Max Pain Score
        if oi_analysis['max_pain_analysis']:
            mp = oi_analysis['max_pain_analysis']
            mp_signal = 'long' if mp['signal'] == 'bullish' else \
                       'short' if mp['signal'] == 'bearish' else 'neutral'

            scores['max_pain'] = {
                'score': mp['score'],
                'signal': mp_signal,
                'weight': strategy_config.SIGNAL_WEIGHTS['max_pain'],
                'reason': f"Max pain at ${mp['max_pain_strike']:,.0f} ({mp['distance_percent']:.1f}% away)"
            }
        else:
            scores['max_pain'] = {
                'score': 0,
                'signal': 'neutral',
                'weight': strategy_config.SIGNAL_WEIGHTS['max_pain'],
                'reason': 'Max pain data not available'
            }

        # 5. Gamma Walls Score
        gw_signal_data = oi_analysis['gamma_wall_signal']
        if gw_signal_data['signal'] == 'resistance':
            gw_signal = 'short'
            gw_score = gw_signal_data['score']
        elif gw_signal_data['signal'] == 'support':
            gw_signal = 'long'
            gw_score = gw_signal_data['score']
        else:
            gw_signal = 'neutral'
            gw_score = gw_signal_data['score']

        scores['gamma_walls'] = {
            'score': gw_score,
            'signal': gw_signal,
            'weight': strategy_config.SIGNAL_WEIGHTS['gamma_walls'],
            'reason': gw_signal_data['reason']
        }

        # 6. Price Action Score (placeholder - can be enhanced with actual TA)
        scores['price_action'] = {
            'score': 50,  # Neutral for now
            'signal': 'neutral',
            'weight': strategy_config.SIGNAL_WEIGHTS['price_action'],
            'reason': 'Price action analysis not implemented (use your manual TA)'
        }

        # Check for flow reversal (bonus score)
        reversal = flow_analysis.get('flow_reversal')
        if reversal and reversal.get('reversal_detected'):
            scores['flow_reversal'] = {
                'score': 85,
                'signal': reversal['signal']['signal'],
                'weight': 15,  # Bonus weight
                'reason': reversal['signal']['reason']
            }

        return scores

    def _calculate_pcr_change_signal(self) -> Optional[Dict]:
        """
        Calculate signal based on PCR change (delta PCR) - CONTRARIAN approach
        Uses 5-minute window for fast signal detection

        PCR decreasing = too many calls = overbought = BEARISH
        PCR increasing = too many puts = oversold = BULLISH

        Returns:
            {'signal': 'long'/'short'/'neutral', 'score': int, 'reason': str}
        """
        try:
            # Get recent metrics (last 15 mins for 5min window comparison)
            metrics = self.db.get_metrics_history(hours_back=0.25)  # 15 minutes

            if not metrics or len(metrics) < 2:
                return None

            # Get newest and oldest in the window
            newest = metrics[-1]
            oldest = metrics[0]

            new_pcr = newest.get('put_call_ratio', 1.0)
            old_pcr = oldest.get('put_call_ratio', 1.0)

            if old_pcr <= 0:
                return None

            pcr_change = new_pcr - old_pcr
            pcr_change_pct = (pcr_change / old_pcr) * 100

            # Determine signal based on PCR change (CONTRARIAN logic)
            # PCR decreasing = too many calls = overbought = BEARISH
            # PCR increasing = too many puts = oversold = BULLISH
            if pcr_change < -0.05:  # PCR dropped significantly (call heavy)
                return {
                    'signal': 'short',
                    'score': 85,
                    'reason': f"PCR dropping: {old_pcr:.3f} → {new_pcr:.3f} ({pcr_change_pct:+.1f}%) - overbought/bearish"
                }
            elif pcr_change < -0.02:  # PCR dropped moderately
                return {
                    'signal': 'short',
                    'score': 70,
                    'reason': f"PCR decreasing: {old_pcr:.3f} → {new_pcr:.3f} ({pcr_change_pct:+.1f}%) - bearish"
                }
            elif pcr_change > 0.05:  # PCR increased significantly (put heavy)
                return {
                    'signal': 'long',
                    'score': 85,
                    'reason': f"PCR rising: {old_pcr:.3f} → {new_pcr:.3f} ({pcr_change_pct:+.1f}%) - oversold/bullish"
                }
            elif pcr_change > 0.02:  # PCR increased moderately
                return {
                    'signal': 'long',
                    'score': 70,
                    'reason': f"PCR increasing: {old_pcr:.3f} → {new_pcr:.3f} ({pcr_change_pct:+.1f}%) - bullish"
                }
            else:
                return {
                    'signal': 'neutral',
                    'score': 50,
                    'reason': f"PCR stable: {old_pcr:.3f} → {new_pcr:.3f} ({pcr_change_pct:+.1f}%)"
                }

        except Exception as e:
            print(f"Error calculating PCR change: {e}")
            return None

    def _calculate_final_signal(self, scores: Dict, current_price: float) -> Dict:
        """
        Calculate final signal from component scores

        Uses weighted scoring system
        """
        # Calculate weighted scores for long and short
        long_score = 0
        short_score = 0
        total_weight = 0

        conditions_met = {'long': 0, 'short': 0}

        for component, data in scores.items():
            weight = data['weight']
            score = data['score']
            signal = data['signal']

            if signal == 'long':
                long_score += (score / 100) * weight
                conditions_met['long'] += 1
            elif signal == 'short':
                short_score += (score / 100) * weight
                conditions_met['short'] += 1
            else:  # neutral
                # Neutral contributes partial score to both
                long_score += (score / 200) * weight
                short_score += (score / 200) * weight

            total_weight += weight

        # Normalize scores
        long_score = (long_score / total_weight) * 100 if total_weight > 0 else 0
        short_score = (short_score / total_weight) * 100 if total_weight > 0 else 0

        # Determine final signal
        final_signal = 'NEUTRAL'
        confidence = 0
        reason_parts = []

        if long_score > short_score and long_score >= settings.MIN_SIGNAL_CONFIDENCE:
            final_signal = 'LONG'
            confidence = int(long_score)

            # Build reason
            for comp, data in scores.items():
                if data['signal'] == 'long':
                    reason_parts.append(f"[OK] {comp}: {data['reason']}")

        elif short_score > long_score and short_score >= settings.MIN_SIGNAL_CONFIDENCE:
            final_signal = 'SHORT'
            confidence = int(short_score)

            # Build reason
            for comp, data in scores.items():
                if data['signal'] == 'short':
                    reason_parts.append(f"[OK] {comp}: {data['reason']}")

        else:
            final_signal = 'NEUTRAL'
            confidence = int(max(long_score, short_score))
            reason_parts.append("No clear directional bias or confidence too low")

        reason = "\n".join(reason_parts)

        # Calculate entry, target, stop
        result = {
            'timestamp': datetime.now(),
            'signal': final_signal,
            'confidence': confidence,
            'entry_price': current_price,
            'reason': reason,
            'long_score': round(long_score, 2),
            'short_score': round(short_score, 2),
            'conditions_met': conditions_met
        }

        if final_signal != 'NEUTRAL':
            result.update(self._calculate_trade_parameters(final_signal, current_price, confidence))

        return result

    def _calculate_trade_parameters(self, signal: str, entry_price: float,
                                   confidence: int) -> Dict:
        """
        Calculate target and stop loss based on signal

        Returns trade parameters
        """
        stop_loss_pct = strategy_config.EXIT_RULES['stop_loss_percent']

        if signal == 'LONG':
            stop_loss = entry_price * (1 - stop_loss_pct / 100)

            # Target based on confidence
            if confidence >= 80:
                target_pct = 4  # High confidence: 4% target
            elif confidence >= 70:
                target_pct = 3
            else:
                target_pct = 2

            target_price = entry_price * (1 + target_pct / 100)

        else:  # SHORT
            stop_loss = entry_price * (1 + stop_loss_pct / 100)

            if confidence >= 80:
                target_pct = 4
            elif confidence >= 70:
                target_pct = 3
            else:
                target_pct = 2

            target_price = entry_price * (1 - target_pct / 100)

        # Calculate position size based on confidence
        sizing_config = strategy_config.POSITION_SIZING
        base_size = sizing_config['base_size_percent']

        if confidence >= 80:
            multiplier = sizing_config['confidence_multipliers']['high']
        elif confidence >= 60:
            multiplier = sizing_config['confidence_multipliers']['medium']
        else:
            multiplier = sizing_config['confidence_multipliers']['low']

        position_size = min(base_size * multiplier, sizing_config['max_size_percent'])

        # Risk/Reward
        risk = abs(entry_price - stop_loss)
        reward = abs(target_price - entry_price)
        risk_reward = reward / risk if risk > 0 else 0

        return {
            'target_price': round(target_price, 2),
            'stop_loss': round(stop_loss, 2),
            'position_size_percent': round(position_size, 2),
            'risk_reward': round(risk_reward, 2)
        }

    def _print_signal_summary(self, signal: Dict):
        """Print formatted signal summary"""
        print("\n" + "="*70)
        print("SIGNAL RESULT")
        print("="*70)

        print(f"\n{'SIGNAL:'.ljust(20)} {signal['signal']}")
        print(f"{'CONFIDENCE:'.ljust(20)} {signal['confidence']}%")
        print(f"{'ENTRY PRICE:'.ljust(20)} ${signal['entry_price']:,.2f}")

        if signal['signal'] != 'NEUTRAL':
            print(f"{'TARGET:'.ljust(20)} ${signal['target_price']:,.2f}")
            print(f"{'STOP LOSS:'.ljust(20)} ${signal['stop_loss']:,.2f}")
            print(f"{'POSITION SIZE:'.ljust(20)} {signal['position_size_percent']}% of capital")
            print(f"{'RISK/REWARD:'.ljust(20)} 1:{signal['risk_reward']:.2f}")

        print(f"\n{'SCORE BREAKDOWN:'.ljust(20)}")
        print(f"  Long Score:  {signal['long_score']}")
        print(f"  Short Score: {signal['short_score']}")

        print(f"\n{'REASON:'.ljust(20)}")
        for line in signal['reason'].split('\n'):
            print(f"  {line}")

        print("\n" + "="*70 + "\n")

    # ========================================================================
    # HELPER METHODS
    # ========================================================================

    def get_recent_signals(self, limit: int = 5) -> List[Dict]:
        """Get recent signals from database"""
        return self.db.get_recent_signals(limit)

    def get_signal_performance(self, signal_id: int) -> Dict:
        """
        Calculate performance of a past signal (if price data available)

        Returns performance metrics
        """
        # TODO: Implement signal tracking and performance calculation
        pass


# ============================================================================
# USAGE EXAMPLE
# ============================================================================
if __name__ == "__main__":
    """Test signal generation"""
    generator = SignalGenerator()

    print("Generating trading signal...\n")
    signal = generator.generate_signal()

    if signal:
        print("\nSignal generated successfully!")

        # Show recent signals
        print("\n=== Recent Signals ===")
        recent = generator.get_recent_signals(3)
        for i, s in enumerate(recent, 1):
            print(f"{i}. {s['timestamp']} - {s['signal_type']} ({s['confidence']}%)")
    else:
        print("\nFailed to generate signal")
