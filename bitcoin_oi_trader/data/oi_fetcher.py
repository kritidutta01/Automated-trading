"""
OI Data Fetcher - Fetches and stores OI data at regular intervals
"""
from datetime import datetime
from typing import Dict, Optional
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import settings
from data.api_client import ExchangeClient
from data.database import OIDatabase


class OIFetcher:
    """Fetches and stores Open Interest data"""

    def __init__(self):
        """Initialize fetcher with API client and database"""
        self.client = ExchangeClient()
        self.db = OIDatabase()
        self.last_fetch_time = None
        self.current_expiry = None

    def get_target_expiry(self) -> str:
        """Get the expiry date to track based on settings"""
        if settings.TRACK_EXPIRY == 'all':
            return 'all'  # Fetch all expiries
        elif settings.TRACK_EXPIRY == 'daily':
            return self.client.get_next_expiry_date('daily')
        elif settings.TRACK_EXPIRY == 'weekly':
            return self.client.get_next_expiry_date('weekly')
        elif settings.TRACK_EXPIRY == 'monthly':
            return self.client.get_next_expiry_date('monthly')
        else:
            # Assume specific date provided
            return settings.TRACK_EXPIRY

    def fetch_and_store_oi(self) -> bool:
        """
        Main method: Fetch OI data and store in database

        Returns:
            True if successful, False otherwise
        """
        try:
            timestamp = datetime.now()
            expiry_date = self.get_target_expiry()

            print(f"\n{'='*60}")
            print(f"Fetching OI Data - {timestamp.strftime('%Y-%m-%d %H:%M:%S')}")
            if expiry_date == 'all':
                print(f"Target Expiry: ALL EXPIRIES")
            else:
                print(f"Target Expiry: {expiry_date}")
            print(f"{'='*60}")

            # Fetch OI data from exchange
            oi_data = self.client.fetch_all_oi_for_expiry(expiry_date)

            if not oi_data:
                print("[ERROR] No OI data received")
                return False

            # Get current price
            current_price = self.client.get_current_price()
            if not current_price:
                print("Warning: Could not fetch current price")
                current_price = list(oi_data.values())[0].get('underlying_price')

            # Filter strikes within range
            filtered_oi = self.client.filter_strikes_by_range(
                oi_data, current_price, settings.STRIKE_RANGE_PERCENT
            )

            print(f"Filtered to {len(filtered_oi)} strikes within ±{settings.STRIKE_RANGE_PERCENT}% of ${current_price:,.0f}")

            # Store individual snapshots
            snapshots = []
            total_call_oi = 0
            total_put_oi = 0
            total_call_oi_usd = 0
            total_put_oi_usd = 0
            total_call_volume = 0
            total_put_volume = 0

            for strike, data in filtered_oi.items():
                # Skip if below minimum threshold
                if data['call_oi'] < settings.MIN_OI_THRESHOLD and \
                   data['put_oi'] < settings.MIN_OI_THRESHOLD:
                    continue

                snapshots.append({
                    'timestamp': timestamp,
                    'strike_price': strike,
                    'expiry_date': expiry_date,
                    'call_oi': data['call_oi'],
                    'put_oi': data['put_oi'],
                    'call_oi_usd': data.get('call_oi_usd', 0),
                    'put_oi_usd': data.get('put_oi_usd', 0),
                    'call_volume': data.get('call_volume', 0),
                    'put_volume': data.get('put_volume', 0),
                    'underlying_price': current_price
                })

                total_call_oi += data['call_oi']
                total_put_oi += data['put_oi']
                total_call_oi_usd += data.get('call_oi_usd', 0)
                total_put_oi_usd += data.get('put_oi_usd', 0)
                total_call_volume += data.get('call_volume', 0)
                total_put_volume += data.get('put_volume', 0)

            # Bulk insert snapshots
            success = self.db.insert_oi_snapshots_bulk(snapshots)
            if not success:
                print("[ERROR] Failed to store OI snapshots")
                return False

            print(f"[OK] Stored {len(snapshots)} OI snapshots")

            # Calculate aggregated metrics
            put_call_ratio = total_put_oi / total_call_oi if total_call_oi > 0 else 0
            atm_strike = self.client.get_atm_strike(filtered_oi, current_price)

            # Calculate max pain (will be done in analysis module, placeholder for now)
            max_pain_strike = self._calculate_max_pain(filtered_oi, current_price)

            # Store aggregated metrics
            self.db.insert_oi_metrics(
                timestamp=timestamp,
                expiry_date=expiry_date,
                total_call_oi=total_call_oi,
                total_put_oi=total_put_oi,
                put_call_ratio=put_call_ratio,
                max_pain_strike=max_pain_strike,
                underlying_price=current_price,
                atm_strike=atm_strike,
                total_call_volume=total_call_volume,
                total_put_volume=total_put_volume
            )

            print(f"[OK] Stored aggregated metrics")
            print(f"  Total Call OI: ${total_call_oi_usd:,.0f} ({total_call_oi:,.0f} contracts)")
            print(f"  Total Put OI: ${total_put_oi_usd:,.0f} ({total_put_oi:,.0f} contracts)")
            print(f"  P/C Ratio: {put_call_ratio:.2f}")
            print(f"  Max Pain: ${max_pain_strike:,.0f}")

            # Calculate and store OI changes if we have historical data
            self._calculate_and_store_oi_changes(timestamp, expiry_date)

            self.last_fetch_time = timestamp
            self.current_expiry = expiry_date

            print(f"{'='*60}\n")
            return True

        except Exception as e:
            print(f"[ERROR] Error in fetch_and_store_oi: {e}")
            import traceback
            traceback.print_exc()
            return False

    def _calculate_max_pain(self, oi_data: Dict, current_price: float) -> float:
        """
        Calculate max pain strike (simplified version)
        More detailed calculation in analysis module
        """
        try:
            strikes = sorted(oi_data.keys())
            max_pain = None
            min_loss = float('inf')

            for strike in strikes:
                total_loss = 0

                # Calculate loss for call writers
                for s, data in oi_data.items():
                    if s < strike:
                        total_loss += (strike - s) * data['call_oi']

                # Calculate loss for put writers
                for s, data in oi_data.items():
                    if s > strike:
                        total_loss += (s - strike) * data['put_oi']

                if total_loss < min_loss:
                    min_loss = total_loss
                    max_pain = strike

            return max_pain if max_pain else current_price

        except Exception as e:
            print(f"Error calculating max pain: {e}")
            return current_price

    def _calculate_and_store_oi_changes(self, current_time: datetime,
                                       expiry_date: str):
        """Calculate OI changes for all configured lookback periods"""
        try:
            for timeframe_name, lookback_minutes in settings.LOOKBACK_PERIODS.items():
                changes = self.db.calculate_oi_change(
                    current_time, lookback_minutes, expiry_date
                )

                for change in changes:
                    self.db.insert_oi_changes(
                        timestamp=current_time,
                        strike_price=change['strike_price'],
                        expiry_date=expiry_date,
                        timeframe=timeframe_name,
                        call_oi_change=change['call_oi_change'],
                        put_oi_change=change['put_oi_change'],
                        call_oi_change_percent=change['call_oi_change_percent'],
                        put_oi_change_percent=change['put_oi_change_percent']
                    )

                print(f"  [OK] Calculated {timeframe_name} OI changes for {len(changes)} strikes")

        except Exception as e:
            print(f"Warning: Could not calculate OI changes: {e}")

    def get_current_oi_summary(self) -> Optional[Dict]:
        """Get a summary of the current OI situation"""
        try:
            latest_metrics = self.db.get_latest_metrics()
            if not latest_metrics:
                return None

            latest_snapshot = self.db.get_latest_oi_snapshot()
            top_call_strikes = sorted(latest_snapshot,
                                    key=lambda x: x['call_oi'],
                                    reverse=True)[:5]
            top_put_strikes = sorted(latest_snapshot,
                                   key=lambda x: x['put_oi'],
                                   reverse=True)[:5]

            return {
                'timestamp': latest_metrics['timestamp'],
                'current_price': latest_metrics['underlying_price'],
                'total_call_oi': latest_metrics['total_call_oi'],
                'total_put_oi': latest_metrics['total_put_oi'],
                'put_call_ratio': latest_metrics['put_call_ratio'],
                'max_pain': latest_metrics['max_pain_strike'],
                'atm_strike': latest_metrics['atm_strike'],
                'top_call_strikes': [
                    {'strike': s['strike_price'], 'oi': s['call_oi']}
                    for s in top_call_strikes
                ],
                'top_put_strikes': [
                    {'strike': s['strike_price'], 'oi': s['put_oi']}
                    for s in top_put_strikes
                ]
            }

        except Exception as e:
            print(f"Error getting OI summary: {e}")
            return None

    def close(self):
        """Clean up resources"""
        self.db.close()


# ============================================================================
# USAGE EXAMPLE
# ============================================================================
if __name__ == "__main__":
    """Test the OI fetcher"""
    fetcher = OIFetcher()

    print("Starting OI fetch test...")
    success = fetcher.fetch_and_store_oi()

    if success:
        print("\n=== OI Summary ===")
        summary = fetcher.get_current_oi_summary()
        if summary:
            print(f"Time: {summary['timestamp']}")
            print(f"BTC Price: ${summary['current_price']:,.2f}")
            print(f"Total Call OI: {summary['total_call_oi']:,.0f}")
            print(f"Total Put OI: {summary['total_put_oi']:,.0f}")
            print(f"P/C Ratio: {summary['put_call_ratio']:.2f}")
            print(f"Max Pain: ${summary['max_pain']:,.0f}")
            print(f"\nTop 5 Call Strikes:")
            for strike_data in summary['top_call_strikes']:
                print(f"  ${strike_data['strike']:,.0f}: {strike_data['oi']:,.0f} contracts")
            print(f"\nTop 5 Put Strikes:")
            for strike_data in summary['top_put_strikes']:
                print(f"  ${strike_data['strike']:,.0f}: {strike_data['oi']:,.0f} contracts")

    fetcher.close()
