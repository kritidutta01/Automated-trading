"""
Exchange API client for fetching options and futures data
Supports multiple exchanges: Deribit, Delta Exchange
"""
import ccxt
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import settings


class DeribitClient:
    """Client for Deribit exchange"""

    def __init__(self):
        """Initialize Deribit connection"""
        self.exchange = None
        self.name = "deribit"
        self._connect()

    def _connect(self):
        """Connect to Deribit"""
        try:
            self.exchange = ccxt.deribit({
                'apiKey': settings.DERIBIT_API_KEY,
                'secret': settings.DERIBIT_API_SECRET,
                'enableRateLimit': True,
            })

            if settings.USE_TESTNET:
                self.exchange.set_sandbox_mode(True)

            print(f"[OK] Connected to Deribit")

        except Exception as e:
            print(f"[ERROR] Deribit connection failed: {e}")

    def get_options_instruments(self, currency: str = "BTC", expiry_date: str = None) -> List[Dict]:
        """Fetch all options instruments"""
        try:
            markets = self.exchange.fetch_markets()
            options = [m for m in markets if m.get('option') and m.get('base') == currency]

            if expiry_date:
                # Deribit uses format like "1FEB26" (no leading zero for day)
                expiry_dt = datetime.strptime(expiry_date, "%Y-%m-%d")
                day = expiry_dt.day  # No leading zero
                month = expiry_dt.strftime("%b").upper()
                year = expiry_dt.strftime("%y")
                expiry_str = f"{day}{month}{year}"  # e.g., "1FEB26"
                options = [o for o in options if expiry_str in o['id']]

            return options
        except Exception as e:
            print(f"[ERROR] Deribit get_options_instruments: {e}")
            return []

    def fetch_option_oi(self, instrument_id: str) -> Optional[Dict]:
        """Fetch OI for a specific option"""
        try:
            ticker = self.exchange.fetch_ticker(instrument_id)

            parts = instrument_id.split('-')
            strike = float(parts[2])
            option_type = 'call' if parts[3] == 'C' else 'put'

            open_interest = float(ticker.get('info', {}).get('open_interest', 0) or 0)
            volume_24h = float(ticker.get('baseVolume', 0) or 0)
            underlying_price = float(ticker.get('info', {}).get('underlying_price', 0) or 0)

            return {
                'instrument_id': instrument_id,
                'exchange': 'deribit',
                'strike': strike,
                'expiry': parts[1],
                'type': option_type,
                'open_interest': open_interest,
                'volume_24h': volume_24h,
                'underlying_price': underlying_price
            }
        except Exception as e:
            return None

    def fetch_all_oi_for_expiry(self, expiry_date: str, currency: str = "BTC") -> Dict[str, Dict]:
        """Fetch OI for all strikes at a given expiry"""
        options = self.get_options_instruments(currency, expiry_date)

        calls = [i for i in options if i['id'].endswith('-C')]
        puts = [i for i in options if i['id'].endswith('-P')]

        print(f"  [Deribit] Fetching OI for {len(calls)} calls and {len(puts)} puts...")

        oi_by_strike = {}
        underlying_price = None

        for call in calls:
            oi_data = self.fetch_option_oi(call['id'])
            if oi_data:
                strike = oi_data['strike']
                if strike not in oi_by_strike:
                    oi_by_strike[strike] = {
                        'call_oi': 0, 'put_oi': 0,
                        'call_volume': 0, 'put_volume': 0,
                        'underlying_price': oi_data['underlying_price'],
                        'exchanges': {'deribit': {'call_oi': 0, 'put_oi': 0}}
                    }
                oi_by_strike[strike]['call_oi'] += oi_data['open_interest']
                oi_by_strike[strike]['call_volume'] += oi_data['volume_24h']
                oi_by_strike[strike]['exchanges']['deribit']['call_oi'] = oi_data['open_interest']
                underlying_price = oi_data['underlying_price']

        for put in puts:
            oi_data = self.fetch_option_oi(put['id'])
            if oi_data:
                strike = oi_data['strike']
                if strike not in oi_by_strike:
                    oi_by_strike[strike] = {
                        'call_oi': 0, 'put_oi': 0,
                        'call_volume': 0, 'put_volume': 0,
                        'underlying_price': oi_data['underlying_price'],
                        'exchanges': {'deribit': {'call_oi': 0, 'put_oi': 0}}
                    }
                oi_by_strike[strike]['put_oi'] += oi_data['open_interest']
                oi_by_strike[strike]['put_volume'] += oi_data['volume_24h']
                oi_by_strike[strike]['exchanges']['deribit']['put_oi'] = oi_data['open_interest']
                underlying_price = oi_data['underlying_price']

        if underlying_price:
            print(f"  [Deribit] Fetched {len(oi_by_strike)} strikes. BTC: ${underlying_price:,.2f}")

        return oi_by_strike, underlying_price


class DeltaClient:
    """Client for Delta Exchange"""

    def __init__(self):
        """Initialize Delta Exchange connection"""
        self.exchange = None
        self.name = "delta"
        self._connect()

    def _connect(self):
        """Connect to Delta Exchange"""
        try:
            self.exchange = ccxt.delta({
                'apiKey': settings.DELTA_API_KEY,
                'secret': settings.DELTA_API_SECRET,
                'enableRateLimit': True,
            })
            print(f"[OK] Connected to Delta Exchange")

        except Exception as e:
            print(f"[ERROR] Delta Exchange connection failed: {e}")

    def get_options_instruments(self, currency: str = "BTC", expiry_date: str = None) -> List[Dict]:
        """Fetch all options instruments from Delta"""
        try:
            markets = self.exchange.fetch_markets()

            # Delta options format: C-BTC-88000-310126 (Call, BTC, Strike, DDMMYY)
            options = [m for m in markets if m.get('option') and 'BTC' in m.get('id', '')]

            if expiry_date:
                # Convert YYYY-MM-DD to Delta format DDMMYY
                expiry_dt = datetime.strptime(expiry_date, "%Y-%m-%d")
                # Delta uses DDMMYY format like "310126" for Jan 31, 2026
                delta_expiry = expiry_dt.strftime("%d%m%y")  # 310126

                options = [o for o in options if delta_expiry in o['id']]

            return options
        except Exception as e:
            print(f"[ERROR] Delta get_options_instruments: {e}")
            return []

    def fetch_option_oi(self, instrument_id: str) -> Optional[Dict]:
        """Fetch OI for a specific Delta option"""
        try:
            ticker = self.exchange.fetch_ticker(instrument_id)

            # Parse instrument ID
            # Delta format: C-BTC-88000-310126 (Type-Currency-Strike-DateDDMMYY)
            parts = instrument_id.split('-')

            # Extract option type (C or P)
            option_type = 'call' if parts[0].upper() == 'C' else 'put'

            # Extract strike (third part)
            strike = float(parts[2]) if len(parts) >= 3 else None

            # Get OI from ticker info
            # Delta reports: oi_contracts (actual contracts), oi (in BTC), oi_value_usd (in USD)
            info = ticker.get('info', {})

            # Get OI in contracts
            if info.get('oi_contracts'):
                open_interest = float(info.get('oi_contracts'))
            elif info.get('oi'):
                # oi is in BTC, contract size is 0.001 BTC
                open_interest = float(info.get('oi')) / 0.001
            else:
                open_interest = float(info.get('open_interest', 0) or
                                      ticker.get('openInterest', 0) or 0)

            # Get OI in USD value
            oi_usd = float(info.get('oi_value_usd', 0) or 0)

            volume_24h = float(ticker.get('baseVolume', 0) or
                              info.get('volume', 0) or 0)

            underlying_price = float(info.get('underlying_price', 0) or
                                    info.get('spot_price', 0) or
                                    info.get('mark_price', 0) or 0)

            return {
                'instrument_id': instrument_id,
                'exchange': 'delta',
                'strike': strike,
                'type': option_type,
                'open_interest': open_interest,
                'oi_usd': oi_usd,
                'volume_24h': volume_24h,
                'underlying_price': underlying_price
            }
        except Exception as e:
            return None

    def fetch_all_oi_for_expiry(self, expiry_date: str = None, currency: str = "BTC") -> Dict[str, Dict]:
        """
        Fetch OI for all strikes from Delta

        Args:
            expiry_date: Specific date (YYYY-MM-DD) or None/"all" for ALL expiries
            currency: BTC or other
        """
        try:
            # If expiry_date is None or "all", fetch ALL options
            if expiry_date is None or expiry_date.lower() == "all":
                options = self.get_options_instruments(currency, expiry_date=None)
                print(f"  [Delta] Fetching ALL expiries...")
            else:
                options = self.get_options_instruments(currency, expiry_date)

            # Delta format: C-BTC-88000-310126 - first part is C or P
            calls = [i for i in options if i['id'].startswith('C-')]
            puts = [i for i in options if i['id'].startswith('P-')]

            print(f"  [Delta] Fetching OI for {len(calls)} calls and {len(puts)} puts...")

            oi_by_strike = {}
            underlying_price = None

            for call in calls:
                oi_data = self.fetch_option_oi(call['id'])
                if oi_data and oi_data.get('strike'):
                    strike = oi_data['strike']
                    if strike not in oi_by_strike:
                        oi_by_strike[strike] = {
                            'call_oi': 0, 'put_oi': 0,
                            'call_oi_usd': 0, 'put_oi_usd': 0,
                            'call_volume': 0, 'put_volume': 0,
                            'underlying_price': oi_data['underlying_price']
                        }
                    oi_by_strike[strike]['call_oi'] += oi_data['open_interest']
                    oi_by_strike[strike]['call_oi_usd'] += oi_data.get('oi_usd', 0)
                    oi_by_strike[strike]['call_volume'] += oi_data['volume_24h']
                    if oi_data['underlying_price']:
                        underlying_price = oi_data['underlying_price']

            for put in puts:
                oi_data = self.fetch_option_oi(put['id'])
                if oi_data and oi_data.get('strike'):
                    strike = oi_data['strike']
                    if strike not in oi_by_strike:
                        oi_by_strike[strike] = {
                            'call_oi': 0, 'put_oi': 0,
                            'call_oi_usd': 0, 'put_oi_usd': 0,
                            'call_volume': 0, 'put_volume': 0,
                            'underlying_price': oi_data['underlying_price']
                        }
                    oi_by_strike[strike]['put_oi'] += oi_data['open_interest']
                    oi_by_strike[strike]['put_oi_usd'] += oi_data.get('oi_usd', 0)
                    oi_by_strike[strike]['put_volume'] += oi_data['volume_24h']
                    if oi_data['underlying_price']:
                        underlying_price = oi_data['underlying_price']

            if underlying_price:
                total_call_usd = sum(d['call_oi_usd'] for d in oi_by_strike.values())
                total_put_usd = sum(d['put_oi_usd'] for d in oi_by_strike.values())
                print(f"  [Delta] Fetched {len(oi_by_strike)} strikes. BTC: ${underlying_price:,.2f}")
                print(f"  [Delta] Total Call OI: ${total_call_usd:,.0f}, Put OI: ${total_put_usd:,.0f}")

            return oi_by_strike, underlying_price

        except Exception as e:
            print(f"[ERROR] Delta fetch_all_oi_for_expiry: {e}")
            return {}, None


class ExchangeClient:
    """Unified client for fetching data from multiple exchanges"""

    def __init__(self):
        """Initialize exchange connections"""
        self.exchanges = {}
        self.futures_exchange = None
        self._initialize_exchanges()

    def _initialize_exchanges(self):
        """Setup exchange connections"""
        try:
            # Initialize options exchanges
            for exchange_name in settings.OPTIONS_EXCHANGES:
                if exchange_name.lower() == "deribit":
                    self.exchanges['deribit'] = DeribitClient()
                elif exchange_name.lower() == "delta":
                    self.exchanges['delta'] = DeltaClient()

            # Initialize futures exchange (Binance)
            if settings.FUTURES_EXCHANGE.lower() == "binance":
                self.futures_exchange = ccxt.binance({
                    'apiKey': settings.BINANCE_API_KEY,
                    'secret': settings.BINANCE_API_SECRET,
                    'enableRateLimit': True,
                    'options': {'defaultType': 'future'}
                })
                print(f"[OK] Connected to Binance for futures")

        except Exception as e:
            print(f"Error initializing exchanges: {e}")

    # ========================================================================
    # AGGREGATED OPTIONS DATA
    # ========================================================================

    def get_next_expiry_date(self, expiry_type: str = 'daily') -> str:
        """Get the next expiry date based on type"""
        now = datetime.utcnow()

        # Return "all" for fetching all expiries
        if expiry_type == 'all':
            return "all"

        if expiry_type == 'daily':
            if now.hour >= 8:
                expiry = now + timedelta(days=1)
            else:
                expiry = now
            return expiry.strftime("%Y-%m-%d")

        elif expiry_type == 'weekly':
            days_until_friday = (4 - now.weekday()) % 7
            if days_until_friday == 0 and now.hour >= 8:
                days_until_friday = 7
            expiry = now + timedelta(days=days_until_friday)
            return expiry.strftime("%Y-%m-%d")

        elif expiry_type == 'monthly':
            if now.month == 12:
                expiry = datetime(now.year + 1, 1, 1) - timedelta(days=1)
            else:
                expiry = datetime(now.year, now.month + 1, 1) - timedelta(days=1)
            return expiry.strftime("%Y-%m-%d")

        return now.strftime("%Y-%m-%d")

    def fetch_all_oi_for_expiry(self, expiry_date: str = None, currency: str = "BTC") -> Dict[str, Dict]:
        """
        Fetch OI from ALL configured exchanges and aggregate

        Args:
            expiry_date: Specific date (YYYY-MM-DD), "all" for all expiries, or None

        Returns:
            {
                strike: {
                    'call_oi': float (total from all exchanges),
                    'put_oi': float (total),
                    'call_volume': float,
                    'put_volume': float,
                    'underlying_price': float
                }
            }
        """
        aggregated_oi = {}
        underlying_price = None

        print(f"\nFetching OI from {len(self.exchanges)} exchanges...")

        for name, client in self.exchanges.items():
            try:
                oi_data, price = client.fetch_all_oi_for_expiry(expiry_date, currency)

                if price and not underlying_price:
                    underlying_price = price

                # Merge into aggregated data
                for strike, data in oi_data.items():
                    if strike not in aggregated_oi:
                        aggregated_oi[strike] = {
                            'call_oi': 0, 'put_oi': 0,
                            'call_oi_usd': 0, 'put_oi_usd': 0,
                            'call_volume': 0, 'put_volume': 0,
                            'underlying_price': data.get('underlying_price', underlying_price)
                        }

                    aggregated_oi[strike]['call_oi'] += data.get('call_oi', 0)
                    aggregated_oi[strike]['put_oi'] += data.get('put_oi', 0)
                    aggregated_oi[strike]['call_oi_usd'] += data.get('call_oi_usd', 0)
                    aggregated_oi[strike]['put_oi_usd'] += data.get('put_oi_usd', 0)
                    aggregated_oi[strike]['call_volume'] += data.get('call_volume', 0)
                    aggregated_oi[strike]['put_volume'] += data.get('put_volume', 0)

            except Exception as e:
                print(f"[ERROR] Failed to fetch from {name}: {e}")

        if aggregated_oi and underlying_price:
            total_call_oi = sum(d['call_oi'] for d in aggregated_oi.values())
            total_put_oi = sum(d['put_oi'] for d in aggregated_oi.values())
            print(f"\n[OK] TOTAL: {len(aggregated_oi)} strikes. Call OI: {total_call_oi:,.0f}, Put OI: {total_put_oi:,.0f}")

        return aggregated_oi

    # ========================================================================
    # FUTURES DATA
    # ========================================================================

    def get_current_price(self, symbol: str = None) -> Optional[float]:
        """Get current futures price"""
        symbol = symbol or settings.FUTURES_SYMBOL

        try:
            ticker = self.futures_exchange.fetch_ticker(symbol)
            return ticker['last']
        except Exception as e:
            print(f"Error fetching price: {e}")
            return None

    def get_ohlcv(self, symbol: str = None, timeframe: str = '15m',
                  limit: int = 100) -> List[List]:
        """Get OHLCV data"""
        symbol = symbol or settings.FUTURES_SYMBOL

        try:
            ohlcv = self.futures_exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            return ohlcv
        except Exception as e:
            print(f"Error fetching OHLCV: {e}")
            return []

    # ========================================================================
    # HELPER METHODS
    # ========================================================================

    def filter_strikes_by_range(self, oi_data: Dict[str, Dict],
                                current_price: float,
                                range_percent: float = None) -> Dict[str, Dict]:
        """Filter strikes within a percentage range of current price"""
        range_percent = range_percent or settings.STRIKE_RANGE_PERCENT

        min_strike = current_price * (1 - range_percent / 100)
        max_strike = current_price * (1 + range_percent / 100)

        filtered = {
            strike: data for strike, data in oi_data.items()
            if min_strike <= strike <= max_strike
        }

        return filtered

    def get_atm_strike(self, oi_data: Dict[str, Dict], current_price: float) -> float:
        """Find the at-the-money (ATM) strike closest to current price"""
        strikes = list(oi_data.keys())
        if not strikes:
            return current_price

        atm_strike = min(strikes, key=lambda x: abs(x - current_price))
        return atm_strike

    def get_exchange_breakdown(self, oi_data: Dict[str, Dict]) -> Dict:
        """Get OI breakdown by exchange"""
        breakdown = {}

        for strike, data in oi_data.items():
            for ex_name, ex_data in data.get('exchanges', {}).items():
                if ex_name not in breakdown:
                    breakdown[ex_name] = {'call_oi': 0, 'put_oi': 0, 'strikes': 0}

                breakdown[ex_name]['call_oi'] += ex_data.get('call_oi', 0)
                breakdown[ex_name]['put_oi'] += ex_data.get('put_oi', 0)
                breakdown[ex_name]['strikes'] += 1

        return breakdown

    def test_connection(self) -> bool:
        """Test if exchange connections are working"""
        try:
            for name, client in self.exchanges.items():
                if client.exchange:
                    client.exchange.fetch_status()
                    print(f"[OK] {name} connection OK")

            if self.futures_exchange:
                self.futures_exchange.fetch_status()
                print(f"[OK] {settings.FUTURES_EXCHANGE} connection OK")

            return True

        except Exception as e:
            print(f"[ERROR] Connection test failed: {e}")
            return False


# ============================================================================
# USAGE EXAMPLE
# ============================================================================
if __name__ == "__main__":
    """Test the API client with multiple exchanges"""
    client = ExchangeClient()

    print("\n=== Testing Exchange Connections ===")
    client.test_connection()

    # Get next expiry
    print("\n=== Next Expiry Dates ===")
    daily_expiry = client.get_next_expiry_date('daily')
    print(f"Daily expiry: {daily_expiry}")

    # Get current BTC price
    print("\n=== Current BTC Price ===")
    btc_price = client.get_current_price()
    if btc_price:
        print(f"BTC/USDT: ${btc_price:,.2f}")

    # Fetch aggregated OI from all exchanges
    print(f"\n=== Fetching OI for {daily_expiry} ===")
    oi_data = client.fetch_all_oi_for_expiry(daily_expiry)

    if oi_data:
        print(f"\nTotal strikes: {len(oi_data)}")

        # Show exchange breakdown
        breakdown = client.get_exchange_breakdown(oi_data)
        print("\n=== OI by Exchange ===")
        for ex_name, data in breakdown.items():
            print(f"{ex_name.upper()}:")
            print(f"  Call OI: {data['call_oi']:,.0f}")
            print(f"  Put OI: {data['put_oi']:,.0f}")
            print(f"  Strikes: {data['strikes']}")
