"""
OI Analyzer - Analyzes absolute Open Interest metrics
"""
from typing import Dict, List, Optional, Tuple
from datetime import datetime
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import settings, strategy_config
from data.database import OIDatabase


class OIAnalyzer:
    """Analyzes Open Interest data and calculates key metrics"""

    def __init__(self, db: OIDatabase = None):
        """Initialize analyzer"""
        self.db = db or OIDatabase()

    # ========================================================================
    # ABSOLUTE OI METRICS
    # ========================================================================

    def get_current_metrics(self) -> Optional[Dict]:
        """Get current OI metrics"""
        return self.db.get_latest_metrics()

    def get_put_call_ratio_signal(self, pc_ratio: float) -> Dict:
        """
        Analyze Put/Call ratio for directional bias

        Returns:
            {
                'signal': 'bullish' / 'bearish' / 'neutral',
                'strength': 'extreme' / 'strong' / 'moderate' / 'weak',
                'score': int (0-100)
            }
        """
        if pc_ratio > settings.EXTREME_PC_RATIO_HIGH:
            return {
                'signal': 'bearish',
                'strength': 'extreme',
                'score': 90,
                'reason': f'P/C ratio {pc_ratio:.2f} is extremely high (bearish positioning)'
            }
        elif pc_ratio > strategy_config.BEARISH_CONDITIONS['pc_ratio_above']:
            return {
                'signal': 'bearish',
                'strength': 'strong',
                'score': 70,
                'reason': f'P/C ratio {pc_ratio:.2f} indicates bearish bias'
            }
        elif pc_ratio < settings.EXTREME_PC_RATIO_LOW:
            return {
                'signal': 'bullish',
                'strength': 'extreme',
                'score': 90,
                'reason': f'P/C ratio {pc_ratio:.2f} is extremely low (bullish positioning)'
            }
        elif pc_ratio < strategy_config.BULLISH_CONDITIONS['pc_ratio_below']:
            return {
                'signal': 'bullish',
                'strength': 'strong',
                'score': 70,
                'reason': f'P/C ratio {pc_ratio:.2f} indicates bullish bias'
            }
        else:
            return {
                'signal': 'neutral',
                'strength': 'weak',
                'score': 30,
                'reason': f'P/C ratio {pc_ratio:.2f} is neutral'
            }

    def calculate_max_pain(self, expiry_date: str = None) -> Dict:
        """
        Calculate max pain strike - the price where option buyers lose most

        Returns:
            {
                'max_pain_strike': float,
                'current_price': float,
                'distance_percent': float,
                'signal': 'bullish' / 'bearish' / 'neutral'
            }
        """
        try:
            # Get latest OI snapshot
            snapshot = self.db.get_latest_oi_snapshot(expiry_date)
            if not snapshot:
                return None

            # Get current price
            current_price = snapshot[0]['underlying_price']

            # Build OI dictionary
            oi_by_strike = {}
            for row in snapshot:
                oi_by_strike[row['strike_price']] = {
                    'call_oi': row['call_oi'],
                    'put_oi': row['put_oi']
                }

            strikes = sorted(oi_by_strike.keys())
            max_pain_strike = None
            min_pain = float('inf')

            # Calculate pain at each strike
            for test_strike in strikes:
                total_pain = 0

                for strike, oi in oi_by_strike.items():
                    # ITM calls lose money if price is below their strike
                    if strike < test_strike:
                        total_pain += (test_strike - strike) * oi['call_oi']

                    # ITM puts lose money if price is above their strike
                    if strike > test_strike:
                        total_pain += (strike - test_strike) * oi['put_oi']

                if total_pain < min_pain:
                    min_pain = total_pain
                    max_pain_strike = test_strike

            # Calculate distance from current price
            distance_percent = ((max_pain_strike - current_price) / current_price) * 100

            # Determine signal
            if abs(distance_percent) < strategy_config.MAX_PAIN_MAGNET['distance_threshold']:
                signal = 'magnet'  # Price likely to be pulled toward max pain
            elif distance_percent > 0:
                signal = 'bullish'  # Max pain above, upward pull
            else:
                signal = 'bearish'  # Max pain below, downward pull

            return {
                'max_pain_strike': max_pain_strike,
                'current_price': current_price,
                'distance_percent': distance_percent,
                'distance_dollars': max_pain_strike - current_price,
                'signal': signal,
                'score': self._max_pain_score(abs(distance_percent))
            }

        except Exception as e:
            print(f"Error calculating max pain: {e}")
            return None

    def _max_pain_score(self, distance_percent: float) -> int:
        """Calculate score based on distance from max pain"""
        if distance_percent < 1:
            return 90  # Very close, strong signal
        elif distance_percent < 2:
            return 70
        elif distance_percent < 5:
            return 50
        else:
            return 20  # Too far, weak signal

    # ========================================================================
    # GAMMA WALLS
    # ========================================================================

    def identify_gamma_walls(self, expiry_date: str = None) -> Dict:
        """
        Identify gamma walls - strikes with unusually high OI

        Returns:
            {
                'call_walls': [{'strike': float, 'oi': float, 'distance_percent': float}],
                'put_walls': [{'strike': float, 'oi': float, 'distance_percent': float}],
                'nearest_wall_above': dict,
                'nearest_wall_below': dict
            }
        """
        try:
            snapshot = self.db.get_latest_oi_snapshot(expiry_date)
            if not snapshot:
                return None

            current_price = snapshot[0]['underlying_price']
            threshold = settings.GAMMA_WALL_THRESHOLD

            # Find high OI strikes
            call_walls = []
            put_walls = []

            for row in snapshot:
                strike = row['strike_price']
                distance_pct = ((strike - current_price) / current_price) * 100

                if row['call_oi'] >= threshold:
                    call_walls.append({
                        'strike': strike,
                        'oi': row['call_oi'],
                        'distance_percent': distance_pct,
                        'distance_dollars': strike - current_price
                    })

                if row['put_oi'] >= threshold:
                    put_walls.append({
                        'strike': strike,
                        'oi': row['put_oi'],
                        'distance_percent': distance_pct,
                        'distance_dollars': strike - current_price
                    })

            # Sort by strike
            call_walls.sort(key=lambda x: x['strike'])
            put_walls.sort(key=lambda x: x['strike'])

            # Find nearest walls
            nearest_above = None
            nearest_below = None

            for wall in call_walls + put_walls:
                if wall['strike'] > current_price:
                    if not nearest_above or wall['strike'] < nearest_above['strike']:
                        nearest_above = wall
                elif wall['strike'] < current_price:
                    if not nearest_below or wall['strike'] > nearest_below['strike']:
                        nearest_below = wall

            return {
                'current_price': current_price,
                'call_walls': call_walls,
                'put_walls': put_walls,
                'nearest_wall_above': nearest_above,
                'nearest_wall_below': nearest_below,
                'total_walls': len(call_walls) + len(put_walls)
            }

        except Exception as e:
            print(f"Error identifying gamma walls: {e}")
            return None

    def get_gamma_wall_signal(self, walls: Dict) -> Dict:
        """
        Generate signal based on gamma walls

        Returns:
            {
                'signal': str,
                'score': int,
                'reason': str
            }
        """
        if not walls:
            return {'signal': 'neutral', 'score': 0, 'reason': 'No gamma walls found'}

        nearest_above = walls['nearest_wall_above']
        nearest_below = walls['nearest_wall_below']

        # Check if price is approaching a wall
        wall_threshold = strategy_config.BULLISH_CONDITIONS['wall_distance_percent']

        if nearest_above and abs(nearest_above['distance_percent']) < wall_threshold:
            return {
                'signal': 'resistance',
                'score': 70,
                'reason': f"Strong call wall at ${nearest_above['strike']:,.0f} ({nearest_above['oi']:,.0f} OI) acting as resistance"
            }

        if nearest_below and abs(nearest_below['distance_percent']) < wall_threshold:
            return {
                'signal': 'support',
                'score': 70,
                'reason': f"Strong put wall at ${nearest_below['strike']:,.0f} ({nearest_below['oi']:,.0f} OI) acting as support"
            }

        return {
            'signal': 'neutral',
            'score': 30,
            'reason': 'No nearby gamma walls'
        }

    # ========================================================================
    # KEY LEVELS
    # ========================================================================

    def get_key_oi_levels(self, top_n: int = None) -> Dict:
        """
        Identify key support/resistance levels based on OI

        Returns:
            {
                'resistance_levels': [strikes with high call OI above price],
                'support_levels': [strikes with high put OI below price],
                'current_price': float
            }
        """
        top_n = top_n or settings.TOP_STRIKES_COUNT

        try:
            snapshot = self.db.get_latest_oi_snapshot()
            if not snapshot:
                return None

            current_price = snapshot[0]['underlying_price']

            # Separate strikes above and below current price
            strikes_above = [s for s in snapshot if s['strike_price'] > current_price]
            strikes_below = [s for s in snapshot if s['strike_price'] < current_price]

            # Find resistance levels (high call OI above price)
            resistance = sorted(strikes_above, key=lambda x: x['call_oi'], reverse=True)[:top_n]
            resistance_levels = [
                {
                    'strike': s['strike_price'],
                    'call_oi': s['call_oi'],
                    'distance_percent': ((s['strike_price'] - current_price) / current_price) * 100
                }
                for s in resistance
            ]

            # Find support levels (high put OI below price)
            support = sorted(strikes_below, key=lambda x: x['put_oi'], reverse=True)[:top_n]
            support_levels = [
                {
                    'strike': s['strike_price'],
                    'put_oi': s['put_oi'],
                    'distance_percent': ((s['strike_price'] - current_price) / current_price) * 100
                }
                for s in support
            ]

            return {
                'current_price': current_price,
                'resistance_levels': sorted(resistance_levels, key=lambda x: x['strike']),
                'support_levels': sorted(support_levels, key=lambda x: x['strike'], reverse=True)
            }

        except Exception as e:
            print(f"Error getting key OI levels: {e}")
            return None

    # ========================================================================
    # COMPREHENSIVE ANALYSIS
    # ========================================================================

    def get_full_oi_analysis(self) -> Dict:
        """
        Get comprehensive OI analysis combining all metrics

        Returns:
            Complete analysis dictionary
        """
        try:
            metrics = self.get_current_metrics()
            if not metrics:
                return None

            analysis = {
                'timestamp': metrics['timestamp'],
                'current_price': metrics['underlying_price'],
                'expiry_date': metrics['expiry_date'],

                # Basic metrics
                'total_call_oi': metrics['total_call_oi'],
                'total_put_oi': metrics['total_put_oi'],
                'put_call_ratio': metrics['put_call_ratio'],

                # Put/Call ratio analysis
                'pc_ratio_analysis': self.get_put_call_ratio_signal(metrics['put_call_ratio']),

                # Max pain
                'max_pain_analysis': self.calculate_max_pain(),

                # Gamma walls
                'gamma_walls': self.identify_gamma_walls(),

                # Key levels
                'key_levels': self.get_key_oi_levels()
            }

            # Add gamma wall signal
            analysis['gamma_wall_signal'] = self.get_gamma_wall_signal(analysis['gamma_walls'])

            return analysis

        except Exception as e:
            print(f"Error in full OI analysis: {e}")
            return None


# ============================================================================
# USAGE EXAMPLE
# ============================================================================
if __name__ == "__main__":
    """Test the OI analyzer"""
    analyzer = OIAnalyzer()

    print("=== Full OI Analysis ===\n")
    analysis = analyzer.get_full_oi_analysis()

    if analysis:
        print(f"Time: {analysis['timestamp']}")
        print(f"BTC Price: ${analysis['current_price']:,.2f}")
        print(f"\nTotal Call OI: {analysis['total_call_oi']:,.0f}")
        print(f"Total Put OI: {analysis['total_put_oi']:,.0f}")
        print(f"P/C Ratio: {analysis['put_call_ratio']:.2f}")

        pc_analysis = analysis['pc_ratio_analysis']
        print(f"\nP/C Signal: {pc_analysis['signal']} ({pc_analysis['strength']}) - Score: {pc_analysis['score']}")
        print(f"Reason: {pc_analysis['reason']}")

        if analysis['max_pain_analysis']:
            mp = analysis['max_pain_analysis']
            print(f"\nMax Pain: ${mp['max_pain_strike']:,.0f}")
            print(f"Distance: {mp['distance_percent']:.2f}% (${mp['distance_dollars']:,.0f})")
            print(f"Signal: {mp['signal']} - Score: {mp['score']}")

        if analysis['gamma_walls']:
            gw = analysis['gamma_walls']
            print(f"\nGamma Walls: {gw['total_walls']} total")
            if gw['nearest_wall_above']:
                print(f"  Nearest above: ${gw['nearest_wall_above']['strike']:,.0f} ({gw['nearest_wall_above']['distance_percent']:.1f}%)")
            if gw['nearest_wall_below']:
                print(f"  Nearest below: ${gw['nearest_wall_below']['strike']:,.0f} ({gw['nearest_wall_below']['distance_percent']:.1f}%)")
