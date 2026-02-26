"""
OI Gravity Strategy - Data Fetcher Module

Handles all data acquisition:
- OHLCV price data via ccxt (Binance)
- Options OI data from Deribit (70% weight) and Delta Exchange (30% weight)
- Liquidation heatmap and funding rates from CoinGlass
- Futures OI from exchange APIs
- Mock data generation for backtesting without API keys
"""

import logging
import time
import json
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests

logger = logging.getLogger(__name__)

CACHE_DIR = Path("cache")


class DataFetcher:
    """Handles all data acquisition for the OI Gravity strategy."""

    def __init__(self, config: dict):
        self.config = config
        self.oi_config = config.get("oi_data", {})
        self.bt_config = config.get("backtesting", {})
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "OIGravityBot/1.0"})
        CACHE_DIR.mkdir(exist_ok=True)
        self._oi_snapshots: List[dict] = []  # Historical OI snapshots for change analysis

    # =========================================================================
    # OHLCV Price Data
    # =========================================================================

    def fetch_ohlcv(self, symbol: str, timeframe: str,
                    start: str, end: str) -> pd.DataFrame:
        """
        Fetch OHLCV data from Binance via ccxt.

        Args:
            symbol: Trading pair (e.g., 'BTC/USDT')
            timeframe: Candle timeframe (e.g., '15m', '1h', '4h')
            start: Start date ISO format
            end: End date ISO format

        Returns:
            DataFrame with columns: timestamp, open, high, low, close, volume
        """
        cache_key = self._cache_key("ohlcv", symbol, timeframe, start, end)
        cached = self._load_cache(cache_key)
        if cached is not None:
            logger.info(f"Loaded cached OHLCV data: {symbol} {timeframe}")
            return cached

        try:
            import ccxt
            exchange = ccxt.binance({"enableRateLimit": True})
            since = exchange.parse8601(f"{start}T00:00:00Z")
            end_ts = exchange.parse8601(f"{end}T23:59:59Z")

            all_candles = []
            while since < end_ts:
                candles = exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
                if not candles:
                    break
                all_candles.extend(candles)
                since = candles[-1][0] + 1
                time.sleep(exchange.rateLimit / 1000)

            df = pd.DataFrame(all_candles, columns=["timestamp", "open", "high", "low", "close", "volume"])
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
            df = df[(df["timestamp"] >= pd.Timestamp(start, tz="UTC")) &
                    (df["timestamp"] <= pd.Timestamp(end, tz="UTC"))]
            df = df.drop_duplicates(subset="timestamp").sort_values("timestamp").reset_index(drop=True)

            self._save_cache(cache_key, df)
            logger.info(f"Fetched {len(df)} candles for {symbol} {timeframe}")
            return df

        except ImportError:
            logger.warning("ccxt not installed, generating mock OHLCV data")
            return self._generate_mock_ohlcv(symbol, timeframe, start, end)
        except Exception as e:
            logger.error(f"Failed to fetch OHLCV: {e}")
            logger.info("Falling back to mock data")
            return self._generate_mock_ohlcv(symbol, timeframe, start, end)

    def fetch_multiple_timeframes(self, symbol: str, timeframes: List[str],
                                   start: str, end: str) -> Dict[str, pd.DataFrame]:
        """Fetch data for multiple timeframes."""
        data = {}
        for tf in timeframes:
            data[tf] = self.fetch_ohlcv(symbol, tf, start, end)
            logger.info(f"  {tf}: {len(data[tf])} candles")
        return data

    # =========================================================================
    # Options OI Data
    # =========================================================================

    def fetch_deribit_options_chain(self, expiry: str = None) -> pd.DataFrame:
        """
        Fetch BTC options chain from Deribit API.

        Returns DataFrame with: strike, call_oi, put_oi, call_volume, put_volume
        """
        try:
            base = self.oi_config.get("sources", {}).get("deribit", {}).get(
                "base_url", "https://www.deribit.com/api/v2")

            # Get instruments for BTC options
            resp = self.session.get(f"{base}/public/get_instruments", params={
                "currency": "BTC",
                "kind": "option",
                "expired": "false"
            }, timeout=10)
            resp.raise_for_status()
            instruments = resp.json().get("result", [])

            if expiry:
                instruments = [i for i in instruments if expiry in i.get("instrument_name", "")]

            rows = []
            for inst in instruments:
                name = inst["instrument_name"]
                strike = inst.get("strike", 0)
                option_type = "call" if "-C" in name else "put"

                # Get ticker for OI
                ticker_resp = self.session.get(f"{base}/public/ticker", params={
                    "instrument_name": name
                }, timeout=10)
                if ticker_resp.status_code == 200:
                    ticker = ticker_resp.json().get("result", {})
                    oi = ticker.get("open_interest", 0)
                    rows.append({
                        "strike": strike,
                        "option_type": option_type,
                        "oi": oi,
                        "volume": ticker.get("stats", {}).get("volume", 0),
                        "source": "deribit"
                    })
                time.sleep(0.05)

            df = pd.DataFrame(rows)
            if df.empty:
                return pd.DataFrame(columns=["strike", "call_oi", "put_oi"])

            # Pivot to strike-level
            return self._pivot_options_chain(df)

        except Exception as e:
            logger.warning(f"Deribit API error: {e}")
            return pd.DataFrame(columns=["strike", "call_oi", "put_oi"])

    def fetch_delta_options_chain(self, expiry: str = None) -> pd.DataFrame:
        """
        Fetch BTC options chain from Delta Exchange API.

        Returns DataFrame with: strike, call_oi, put_oi
        """
        try:
            base = self.oi_config.get("sources", {}).get("delta_exchange", {}).get(
                "base_url", "https://api.delta.exchange/v2")

            resp = self.session.get(f"{base}/products", params={
                "contract_types": "call_options,put_options",
                "underlying_asset_symbol": "BTC"
            }, timeout=10)
            resp.raise_for_status()
            products = resp.json().get("result", [])

            rows = []
            for prod in products:
                strike = prod.get("strike_price")
                if strike is None:
                    continue
                option_type = "call" if prod.get("contract_type") == "call_options" else "put"
                rows.append({
                    "strike": float(strike),
                    "option_type": option_type,
                    "oi": float(prod.get("open_interest", 0)),
                    "volume": float(prod.get("volume", 0)),
                    "source": "delta"
                })

            df = pd.DataFrame(rows)
            if df.empty:
                return pd.DataFrame(columns=["strike", "call_oi", "put_oi"])

            return self._pivot_options_chain(df)

        except Exception as e:
            logger.warning(f"Delta Exchange API error: {e}")
            return pd.DataFrame(columns=["strike", "call_oi", "put_oi"])

    def fetch_combined_oi(self, spot_price: float, expiry: str = None) -> pd.DataFrame:
        """
        Fetch and combine OI data from Deribit (70%) and Delta Exchange (30%).
        Filter to +/-10% of spot price.

        Returns DataFrame with: strike, call_oi, put_oi, total_oi
        """
        deribit_weight = self.oi_config.get("sources", {}).get("deribit", {}).get("weight", 0.7)
        delta_weight = self.oi_config.get("sources", {}).get("delta_exchange", {}).get("weight", 0.3)

        deribit_df = self.fetch_deribit_options_chain(expiry)
        delta_df = self.fetch_delta_options_chain(expiry)

        if deribit_df.empty and delta_df.empty:
            logger.warning("No OI data from either source, using mock data")
            return self._generate_mock_oi(spot_price)

        # Combine with weights
        all_strikes = set()
        if not deribit_df.empty:
            all_strikes.update(deribit_df["strike"].values)
        if not delta_df.empty:
            all_strikes.update(delta_df["strike"].values)

        combined = []
        for strike in sorted(all_strikes):
            call_oi = 0.0
            put_oi = 0.0

            if not deribit_df.empty and strike in deribit_df["strike"].values:
                row = deribit_df[deribit_df["strike"] == strike].iloc[0]
                call_oi += row.get("call_oi", 0) * deribit_weight
                put_oi += row.get("put_oi", 0) * deribit_weight

            if not delta_df.empty and strike in delta_df["strike"].values:
                row = delta_df[delta_df["strike"] == strike].iloc[0]
                call_oi += row.get("call_oi", 0) * delta_weight
                put_oi += row.get("put_oi", 0) * delta_weight

            combined.append({
                "strike": strike,
                "call_oi": call_oi,
                "put_oi": put_oi,
                "total_oi": call_oi + put_oi
            })

        df = pd.DataFrame(combined)

        # Filter to +/-10% of spot
        range_pct = self.oi_config.get("strike_range_pct", 0.10)
        df = df[(df["strike"] >= spot_price * (1 - range_pct)) &
                (df["strike"] <= spot_price * (1 + range_pct))]

        return df.sort_values("strike").reset_index(drop=True)

    # =========================================================================
    # Funding Rate
    # =========================================================================

    def fetch_funding_rate(self, symbol: str = "BTCUSDT") -> float:
        """Fetch current funding rate from Binance perpetual futures."""
        try:
            resp = self.session.get(
                "https://fapi.binance.com/fapi/v1/premiumIndex",
                params={"symbol": symbol}, timeout=10
            )
            resp.raise_for_status()
            data = resp.json()
            rate = float(data.get("lastFundingRate", 0))
            logger.info(f"Funding rate: {rate:.6f}")
            return rate
        except Exception as e:
            logger.warning(f"Failed to fetch funding rate: {e}")
            return 0.0

    # =========================================================================
    # Liquidation Data
    # =========================================================================

    def fetch_liquidation_clusters(self, spot_price: float) -> Dict[str, List[dict]]:
        """
        Fetch liquidation cluster data from CoinGlass.

        Returns dict with 'long_liquidations' (below price) and
        'short_liquidations' (above price).
        """
        try:
            api_key = self.oi_config.get("sources", {}).get("coinglass", {}).get("api_key_env", "")
            import os
            key = os.environ.get(api_key, "")

            if not key:
                logger.info("No CoinGlass API key, generating mock liquidation data")
                return self._generate_mock_liquidations(spot_price)

            base = self.oi_config.get("sources", {}).get("coinglass", {}).get(
                "base_url", "https://open-api.coinglass.com/public/v2")

            resp = self.session.get(
                f"{base}/liquidation/info",
                headers={"coinglassSecret": key},
                params={"symbol": "BTC", "timeType": 2},
                timeout=10
            )
            resp.raise_for_status()
            data = resp.json().get("data", [])

            long_liqs = []
            short_liqs = []
            for entry in data:
                price = float(entry.get("price", 0))
                amount = float(entry.get("volUsd", 0))
                if price < spot_price:
                    long_liqs.append({"price": price, "amount_usd": amount})
                else:
                    short_liqs.append({"price": price, "amount_usd": amount})

            return {
                "long_liquidations": sorted(long_liqs, key=lambda x: x["price"], reverse=True),
                "short_liquidations": sorted(short_liqs, key=lambda x: x["price"])
            }

        except Exception as e:
            logger.warning(f"Liquidation data fetch error: {e}")
            return self._generate_mock_liquidations(spot_price)

    # =========================================================================
    # Futures OI
    # =========================================================================

    def fetch_futures_oi(self, symbol: str = "BTCUSDT") -> float:
        """Fetch open interest for BTC perpetual futures from Binance."""
        try:
            resp = self.session.get(
                "https://fapi.binance.com/fapi/v1/openInterest",
                params={"symbol": symbol}, timeout=10
            )
            resp.raise_for_status()
            return float(resp.json().get("openInterest", 0))
        except Exception as e:
            logger.warning(f"Failed to fetch futures OI: {e}")
            return 0.0

    # =========================================================================
    # Free Binance Historical Data (no API key required)
    # =========================================================================

    def fetch_binance_futures_oi_history(self, symbol: str = "BTCUSDT",
                                          period: str = "1h") -> pd.DataFrame:
        """
        Fetch the most recent futures open interest snapshot from Binance FAPI (free, no key).

        Endpoint: GET /futures/data/openInterestHist
        IMPORTANT: Despite documentation, Binance does NOT accept startTime/endTime
        for this endpoint — requests with those params return HTTP 400.
        This endpoint always returns the most recent rows (up to 500, limit param works).

        The snapshot is used as a structural reference for the proxy OI derivation:
        it tells us the current OI magnitude and level, which we scale/shift to
        match historical price levels via derive_options_oi_from_futures().

        Returns DataFrame with columns:
            timestamp (UTC), open_interest_btc, open_interest_usd
        """
        cache_key = self._cache_key("binance_oi_hist", symbol, period)
        cached = self._load_cache(cache_key)
        if cached is not None:
            logger.info(f"Loaded cached Binance futures OI snapshot: {symbol} {period}")
            return cached

        url = "https://fapi.binance.com/futures/data/openInterestHist"
        try:
            resp = self.session.get(
                url,
                params={"symbol": symbol, "period": period, "limit": 500},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()

            rows = [{
                "timestamp": pd.Timestamp(row["timestamp"], unit="ms", tz="UTC"),
                "open_interest_btc": float(row["sumOpenInterest"]),
                "open_interest_usd": float(row["sumOpenInterestValue"]),
            } for row in data]

            df = pd.DataFrame(rows)
            if df.empty:
                logger.warning(f"Binance futures OI returned no rows for {symbol} {period}")
                return df

            df = df.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
            self._save_cache(cache_key, df)
            logger.info(
                f"Fetched {len(df)} Binance futures OI rows ({symbol} {period}, "
                f"{df['timestamp'].iloc[0].date()} → {df['timestamp'].iloc[-1].date()})"
            )
            return df

        except Exception as e:
            logger.error(f"Binance futures OI history failed: {e}")
            return pd.DataFrame(columns=["timestamp", "open_interest_btc", "open_interest_usd"])

    def fetch_binance_funding_history(self, symbol: str = "BTCUSDT",
                                       start_dt: str = None,
                                       end_dt: str = None) -> pd.Series:
        """
        Fetch full funding rate history from Binance FAPI (free, no key).
        Funding is paid every 8 hours; full history available since 2019.

        Returns Series indexed by UTC timestamp with float funding rates.
        """
        cache_key = self._cache_key("binance_funding", symbol, start_dt, end_dt)
        cached = self._load_cache(cache_key)
        if cached is not None:
            logger.info(f"Loaded cached Binance funding history: {symbol}")
            series = cached.set_index("timestamp")["funding_rate"]
            series.index = pd.to_datetime(series.index, utc=True)
            return series

        url = "https://fapi.binance.com/fapi/v1/fundingRate"
        all_rows = []

        try:
            start_ms = int(pd.Timestamp(start_dt, tz="UTC").timestamp() * 1000) if start_dt else None
            end_ms = int(pd.Timestamp(end_dt, tz="UTC").timestamp() * 1000) if end_dt else None
            cursor = start_ms

            while True:
                params = {"symbol": symbol, "limit": 1000}
                if cursor:
                    params["startTime"] = cursor
                if end_ms:
                    params["endTime"] = end_ms

                resp = self.session.get(url, params=params, timeout=15)
                resp.raise_for_status()
                data = resp.json()

                if not data:
                    break

                for row in data:
                    all_rows.append({
                        "timestamp": pd.Timestamp(row["fundingTime"], unit="ms", tz="UTC"),
                        "funding_rate": float(row["fundingRate"]),
                    })

                last_ts = data[-1]["fundingTime"]
                if end_ms and last_ts >= end_ms:
                    break
                if len(data) < 1000:
                    break
                cursor = last_ts + 1
                time.sleep(0.3)

            df = pd.DataFrame(all_rows)
            if df.empty:
                logger.warning("No funding history from Binance")
                return pd.Series(dtype=float)

            df = df.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
            self._save_cache(cache_key, df)
            logger.info(f"Fetched {len(df)} funding rate entries ({symbol})")

            series = df.set_index("timestamp")["funding_rate"]
            series.index = pd.to_datetime(series.index, utc=True)
            return series

        except Exception as e:
            logger.error(f"Binance funding history failed: {e}")
            return pd.Series(dtype=float)

    def fetch_binance_long_short_ratio(self, symbol: str = "BTCUSDT",
                                        period: str = "1h") -> pd.DataFrame:
        """
        Fetch global long/short account ratio from Binance FAPI (free, no key).

        IMPORTANT: Despite documentation, Binance does NOT accept startTime/endTime
        for this endpoint — requests with those params return HTTP 400.
        Always returns the most recent rows (up to 500).

        Returns DataFrame with columns:
            timestamp (UTC), long_ratio, short_ratio, ls_ratio
        """
        cache_key = self._cache_key("binance_ls_ratio", symbol, period)
        cached = self._load_cache(cache_key)
        if cached is not None:
            logger.info(f"Loaded cached Binance L/S ratio: {symbol} {period}")
            return cached

        url = "https://fapi.binance.com/futures/data/globalLongShortAccountRatio"
        try:
            resp = self.session.get(
                url,
                params={"symbol": symbol, "period": period, "limit": 500},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()

            rows = [{
                "timestamp": pd.Timestamp(row["timestamp"], unit="ms", tz="UTC"),
                "long_ratio": float(row["longAccount"]),
                "short_ratio": float(row["shortAccount"]),
                "ls_ratio": float(row["longShortRatio"]),
            } for row in data]

            df = pd.DataFrame(rows)
            if df.empty:
                return df
            df = df.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
            self._save_cache(cache_key, df)
            logger.info(f"Fetched {len(df)} L/S ratio rows ({symbol} {period})")
            return df

        except Exception as e:
            logger.error(f"Binance L/S ratio fetch failed: {e}")
            return pd.DataFrame(columns=["timestamp", "long_ratio", "short_ratio", "ls_ratio"])

    def fetch_binance_taker_ratio(self, symbol: str = "BTCUSDT",
                                   period: str = "15m",
                                   start_dt: str = None,
                                   end_dt: str = None) -> pd.DataFrame:
        """
        Fetch taker buy/sell volume ratio from Binance FAPI (free, no key).
        Ratio > 1 = buyers more aggressive (bullish pressure).
        Supports startTime/endTime pagination; data retained ~30 days at 15m.

        Returns DataFrame with columns:
            timestamp (UTC), buy_sell_ratio, buy_vol, sell_vol
        """
        cache_key = self._cache_key("binance_taker", symbol, period, start_dt, end_dt)
        cached = self._load_cache(cache_key)
        if cached is not None:
            logger.info(f"Loaded cached Binance taker ratio: {symbol} {period}")
            return cached

        url = "https://fapi.binance.com/futures/data/takerlongshortRatio"
        all_rows = []

        try:
            start_ms = int(pd.Timestamp(start_dt, tz="UTC").timestamp() * 1000) if start_dt else None
            end_ms = int(pd.Timestamp(end_dt, tz="UTC").timestamp() * 1000) if end_dt else None
            cursor = start_ms

            while True:
                params = {"symbol": symbol, "period": period, "limit": 500}
                if cursor:
                    params["startTime"] = cursor
                if end_ms:
                    params["endTime"] = end_ms

                resp = self.session.get(url, params=params, timeout=15)
                resp.raise_for_status()
                data = resp.json()

                if not data:
                    break

                for row in data:
                    all_rows.append({
                        "timestamp": pd.Timestamp(row["timestamp"], unit="ms", tz="UTC"),
                        "buy_sell_ratio": float(row["buySellRatio"]),
                        "buy_vol": float(row["buyVol"]),
                        "sell_vol": float(row["sellVol"]),
                    })

                last_ts = data[-1]["timestamp"]
                if end_ms and last_ts >= end_ms:
                    break
                if len(data) < 500:
                    break
                cursor = last_ts + 1
                time.sleep(0.3)

            df = pd.DataFrame(all_rows)
            if df.empty:
                logger.warning("No taker ratio data from Binance")
                return df

            df = df.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
            self._save_cache(cache_key, df)
            logger.info(f"Fetched {len(df)} taker ratio rows ({symbol} {period})")
            return df

        except Exception as e:
            logger.error(f"Binance taker ratio fetch failed: {e}")
            return pd.DataFrame(columns=["timestamp", "buy_sell_ratio", "buy_vol", "sell_vol"])

    def derive_options_oi_from_futures(self, futures_oi_df: pd.DataFrame,
                                        price_df: pd.DataFrame,
                                        spot_price: float,
                                        funding_rate: float = 0.0,
                                        ls_ratio: float = 1.0) -> pd.DataFrame:
        """
        Derive a proxy options OI map from free Binance futures data.

        Since historical Deribit options OI snapshots are not freely available,
        this method builds an approximate options OI distribution using:
        1. Futures OI levels (where OI builds = key support/resistance = option concentration)
        2. Funding rate (positive = more call writers above; negative = more put writers below)
        3. Long/Short ratio (high longs = put walls below; high shorts = call walls above)

        The resulting DataFrame matches the schema expected by build_oi_map():
            strike, call_oi, put_oi, total_oi

        Args:
            futures_oi_df: Historical futures OI (from fetch_binance_futures_oi_history)
            price_df: Historical OHLCV (used to map OI to price levels)
            spot_price: Current spot price
            funding_rate: Current/recent funding rate
            ls_ratio: Long/short account ratio
        """
        range_pct = self.oi_config.get("strike_range_pct", 0.10)
        low_strike = int(spot_price * (1 - range_pct) / 1000) * 1000
        high_strike = int(spot_price * (1 + range_pct) / 1000) * 1000
        strikes = list(range(low_strike, high_strike + 1000, 1000))

        if futures_oi_df.empty or price_df is None or price_df.empty:
            # Fall back to mock if no futures data
            return self._generate_mock_oi(spot_price)

        # ---- Step 1: Find price levels where futures OI peaked ----
        # Merge futures OI with price data on timestamp (forward-fill OI to match price bars)
        merged = pd.merge_asof(
            price_df[["timestamp", "close", "high", "low"]].sort_values("timestamp"),
            futures_oi_df[["timestamp", "open_interest_btc"]].sort_values("timestamp"),
            on="timestamp", direction="backward"
        ).dropna(subset=["open_interest_btc"])

        # Identify OI buildup zones: bars where OI is in the top 25%
        if len(merged) < 4:
            return self._generate_mock_oi(spot_price)

        oi_p75 = merged["open_interest_btc"].quantile(0.75)
        high_oi_bars = merged[merged["open_interest_btc"] >= oi_p75]

        # Build price-level OI weights using recent high-OI bars' price ranges
        # Snap each high-OI price level to nearest $1000 strike
        level_weights: Dict[int, float] = {}
        if not high_oi_bars.empty:
            for _, row in high_oi_bars.iterrows():
                # Weight = excess OI above median, normalized
                weight = float(row["open_interest_btc"]) / float(merged["open_interest_btc"].median())
                for level in [row["close"], row["high"], row["low"]]:
                    snapped = int(round(level / 1000) * 1000)
                    level_weights[snapped] = level_weights.get(snapped, 0) + weight

        # ---- Step 2: Estimate max pain from OI-weighted price levels ----
        # Max pain ~ where OI buildup is heaviest (option writers defend this level)
        if level_weights:
            total_w = sum(level_weights.values())
            estimated_max_pain = sum(k * v for k, v in level_weights.items()) / total_w
        else:
            estimated_max_pain = spot_price

        # Clamp to ±5% of spot
        estimated_max_pain = max(spot_price * 0.95, min(spot_price * 1.05, estimated_max_pain))

        # ---- Step 3: Build OI for each strike ----
        # Base OI = Gaussian decay from spot + OI weight from futures levels
        # Call/Put split from: level vs max_pain, funding rate, L/S ratio
        rows = []
        total_futures_oi = float(merged["open_interest_btc"].mean()) if not merged.empty else 50000.0

        # Scale factor: options OI is typically ~20-50% of futures OI per strike
        scale = total_futures_oi * 0.003

        for strike in strikes:
            # Distance-based base OI (Gaussian decay from spot)
            dist_pct = abs(strike - spot_price) / spot_price
            base_oi = scale * np.exp(-dist_pct * 12)

            # Boost from futures OI level weight
            snap_weight = level_weights.get(strike, 0)
            level_boost = 1.0 + min(snap_weight * 0.8, 3.0)  # cap at 4x boost
            base_oi *= level_boost

            # ---- Call/Put split ----
            # Factor 1: position relative to estimated max pain
            # Below max pain → put wall territory; above → call wall territory
            if strike < estimated_max_pain:
                # Below max pain: puts dominate (downside protection)
                put_skew = 1.4 + min(abs(strike - estimated_max_pain) / estimated_max_pain * 5, 1.0)
                call_skew = 1.0
            else:
                # Above max pain: calls dominate (upside resistance)
                call_skew = 1.4 + min(abs(strike - estimated_max_pain) / estimated_max_pain * 5, 1.0)
                put_skew = 1.0

            # Factor 2: funding rate tilt
            # Positive funding (longs paying) → call writers increase above price
            # Negative funding (shorts paying) → put writers increase below price
            if funding_rate > 0.0003:
                if strike > spot_price:
                    call_skew *= (1.0 + funding_rate * 500)   # more call writing above
                else:
                    put_skew *= 0.85                            # less put writing below
            elif funding_rate < -0.0003:
                if strike < spot_price:
                    put_skew *= (1.0 + abs(funding_rate) * 500)
                else:
                    call_skew *= 0.85

            # Factor 3: L/S ratio
            # High long ratio → traders are long → hedging with puts → more put OI below
            # High short ratio → traders are short → hedging with calls → more call OI above
            if ls_ratio > 1.2:
                if strike < spot_price:
                    put_skew *= min(ls_ratio * 0.7, 1.8)  # put walls below
            elif ls_ratio < 0.8:
                if strike > spot_price:
                    call_skew *= min((1 / max(ls_ratio, 0.1)) * 0.7, 1.8)  # call walls above

            # Add light noise for realism
            np.random.seed(int(spot_price * 3 + strike) % 9999)
            noise = np.random.lognormal(0, 0.25)

            call_oi = max(base_oi * call_skew * noise, 10.0)
            put_oi = max(base_oi * put_skew * noise, 10.0)

            rows.append({
                "strike": float(strike),
                "call_oi": round(call_oi, 2),
                "put_oi": round(put_oi, 2),
                "total_oi": round(call_oi + put_oi, 2),
            })

        df = pd.DataFrame(rows).sort_values("strike").reset_index(drop=True)
        logger.debug(
            f"Derived proxy OI: {len(df)} strikes, "
            f"est_max_pain=${estimated_max_pain:,.0f}, "
            f"scale={scale:.1f}"
        )
        return df

    def fetch_deribit_options_oi_live(self, spot_price: float) -> pd.DataFrame:
        """
        Fetch live BTC options OI from Deribit public API (no key required).
        Uses book_summary endpoint which is faster than per-ticker calls.
        Best for near-term expiries (≤7 days) to capture max pain gravity.

        Returns same schema as _generate_mock_oi(): strike, call_oi, put_oi, total_oi
        """
        try:
            base = "https://www.deribit.com/api/v2"
            resp = self.session.get(
                f"{base}/public/get_book_summary_by_currency",
                params={"currency": "BTC", "kind": "option"},
                timeout=15
            )
            resp.raise_for_status()
            summaries = resp.json().get("result", [])

            rows = []
            now = pd.Timestamp.now("UTC")
            for s in summaries:
                name = s.get("instrument_name", "")
                # Parse strike and type from name: BTC-DDMMMYY-STRIKE-C/P
                parts = name.split("-")
                if len(parts) < 4:
                    continue
                try:
                    strike = float(parts[2])
                    option_type = "call" if parts[3] == "C" else "put"
                    oi = float(s.get("open_interest", 0))
                    rows.append({
                        "strike": strike,
                        "option_type": option_type,
                        "oi": oi,
                    })
                except (ValueError, IndexError):
                    continue

            if not rows:
                logger.warning("Deribit live OI: no data, falling back to mock")
                return self._generate_mock_oi(spot_price)

            df = pd.DataFrame(rows)
            result = self._pivot_options_chain(df)

            # Filter to ±10% of spot
            range_pct = self.oi_config.get("strike_range_pct", 0.10)
            result = result[
                (result["strike"] >= spot_price * (1 - range_pct)) &
                (result["strike"] <= spot_price * (1 + range_pct))
            ]

            logger.info(f"Deribit live OI: {len(result)} strikes near ${spot_price:,.0f}")
            return result.reset_index(drop=True)

        except Exception as e:
            logger.warning(f"Deribit live OI fetch failed: {e}")
            return self._generate_mock_oi(spot_price)

    # =========================================================================
    # Deribit OI Snapshot Collector (free, no key — build historical data)
    # =========================================================================

    def load_deribit_oi_history(self, start_dt: str, end_dt: str,
                                 db_path: str = "oi_gravity.db") -> pd.DataFrame:
        """
        Load Deribit OI snapshots for a date range from the SQLite database.

        The database is populated by collect_oi_snapshots.py running every 5 minutes.
        Run that script (or the Task Scheduler job) to accumulate data.

        Returns DataFrame with columns:
            snapshot_ts (UTC datetime), spot_price, strike, call_oi, put_oi, total_oi
        Or empty DataFrame if no data in range / database doesn't exist yet.
        """
        if not Path(db_path).exists():
            logger.info(
                f"OI database not found at '{db_path}'. "
                "Run: python collect_oi_snapshots.py --once  to start collecting."
            )
            return pd.DataFrame()

        try:
            from oi_database import OIDatabase
            db = OIDatabase(db_path)
            df = db.load_range(start_dt, end_dt)

            if df.empty:
                s = db.stats()
                n = s.get("n_snapshots", 0)
                oldest = s.get("oldest", "n/a")
                newest = s.get("newest", "n/a")
                logger.info(
                    f"No Deribit OI data for {start_dt} → {end_dt}. "
                    f"DB has {n:,} snapshots ({oldest} to {newest}). "
                    "Snapshots are only available from when you started collecting."
                )
            else:
                n_snaps = df["snapshot_ts"].nunique()
                logger.info(
                    f"Loaded {n_snaps:,} Deribit OI snapshots from DB "
                    f"({start_dt} → {end_dt}, {len(df):,} rows)"
                )
            return df

        except Exception as e:
            logger.error(f"Failed to load OI history from database: {e}")
            return pd.DataFrame()

    # =========================================================================
    # OI Snapshot Management (for change tracking)
    # =========================================================================

    def store_oi_snapshot(self, oi_df: pd.DataFrame, timestamp: datetime):
        """Store an OI snapshot for later change analysis."""
        self._oi_snapshots.append({
            "timestamp": timestamp,
            "data": oi_df.copy()
        })
        # Keep only last 24 hours of snapshots
        cutoff = timestamp - timedelta(hours=24)
        self._oi_snapshots = [s for s in self._oi_snapshots if s["timestamp"] >= cutoff]

    def get_oi_snapshot_hours_ago(self, hours: float) -> Optional[pd.DataFrame]:
        """Get the OI snapshot closest to N hours ago."""
        if not self._oi_snapshots:
            return None
        target = datetime.now(timezone.utc) - timedelta(hours=hours)
        best = min(self._oi_snapshots, key=lambda s: abs((s["timestamp"] - target).total_seconds()))
        # Only return if within 1 hour of target
        if abs((best["timestamp"] - target).total_seconds()) < 3600:
            return best["data"]
        return None

    # =========================================================================
    # Mock Data Generation
    # =========================================================================

    def _generate_mock_ohlcv(self, symbol: str, timeframe: str,
                              start: str, end: str) -> pd.DataFrame:
        """Generate realistic mock BTC OHLCV data for backtesting."""
        tf_minutes = self._timeframe_to_minutes(timeframe)
        start_dt = pd.Timestamp(start, tz="UTC")
        end_dt = pd.Timestamp(end, tz="UTC")
        periods = int((end_dt - start_dt).total_seconds() / (tf_minutes * 60))

        timestamps = pd.date_range(start=start_dt, periods=periods, freq=f"{tf_minutes}min", tz="UTC")

        # Simulate BTC price with realistic characteristics
        np.random.seed(42)
        base_price = 65000.0
        returns = np.random.normal(0.00002, 0.003, len(timestamps))
        # Add momentum and mean reversion
        prices = [base_price]
        for r in returns[1:]:
            momentum = (prices[-1] / base_price - 1) * 0.001
            prices.append(prices[-1] * (1 + r - momentum))

        closes = np.array(prices[:len(timestamps)])
        # Generate OHLC from closes with realistic wicks and body sizes
        volatility = np.abs(np.random.normal(0, 0.005, len(timestamps)))
        # Vary candle body size: sometimes big bodies (directional), sometimes doji
        body_size = np.random.lognormal(-1.5, 1.0, len(timestamps)) * 0.003
        direction = np.sign(returns[:len(timestamps)])
        opens = closes - direction * closes * body_size
        highs = np.maximum(opens, closes) * (1 + volatility)
        lows = np.minimum(opens, closes) * (1 - volatility)

        # Realistic volume with periodic surges (lognormal creates fat tails)
        base_volume = 500 if tf_minutes <= 15 else (1500 if tf_minutes <= 60 else 5000)
        volumes = np.abs(np.random.lognormal(np.log(base_volume), 0.8, len(timestamps)))
        # Inject periodic volume spikes (every ~30-50 bars)
        for i in range(0, len(volumes), np.random.randint(25, 50)):
            spike_len = np.random.randint(1, 4)
            for j in range(spike_len):
                if i + j < len(volumes):
                    volumes[i + j] *= (2.0 + np.random.random() * 2.0)

        df = pd.DataFrame({
            "timestamp": timestamps,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes
        })

        logger.info(f"Generated {len(df)} mock candles for {symbol} {timeframe}")
        return df

    def _generate_mock_oi(self, spot_price: float) -> pd.DataFrame:
        """
        Generate realistic mock OI data around current BTC price.
        Creates varied distributions with:
        - PUT_WALLs both above and below (hedging creates support at various levels)
        - CALL_WALLs both above and below
        - FORTRESS levels (balanced call/put OI)
        - Occasional high-OI concentration zones
        """
        np.random.seed(int(spot_price * 7) % 10000)

        # Generate strikes at $1000 intervals within +/-10%
        range_pct = self.oi_config.get("strike_range_pct", 0.10)
        low = int(spot_price * (1 - range_pct) / 1000) * 1000
        high = int(spot_price * (1 + range_pct) / 1000) * 1000
        strikes = list(range(low, high + 1000, 1000))

        # Pick 2-3 "hot" strikes with concentrated OI
        hot_indices = np.random.choice(len(strikes), size=min(3, len(strikes)), replace=False)
        hot_strikes = set(strikes[i] for i in hot_indices)

        # Randomly assign OI type for each strike to create diverse map
        rows = []
        for strike in strikes:
            distance = abs(strike - spot_price) / spot_price
            base_oi = max(100, 2500 * np.exp(-distance * 15))
            noise = np.random.lognormal(0, 0.4)

            # Hot strikes get 3-5x more OI
            if strike in hot_strikes:
                base_oi *= (3.0 + np.random.random() * 2.0)

            # Randomize call/put distribution per strike
            # This creates realistic mixed scenarios
            roll = np.random.random()
            if roll < 0.25:
                # PUT_WALL: put OI dominates (support)
                put_oi = base_oi * noise * (2.5 + np.random.random())
                call_oi = base_oi * noise * (0.3 + np.random.random() * 0.5)
            elif roll < 0.50:
                # CALL_WALL: call OI dominates (resistance)
                call_oi = base_oi * noise * (2.5 + np.random.random())
                put_oi = base_oi * noise * (0.3 + np.random.random() * 0.5)
            elif roll < 0.75:
                # FORTRESS: balanced OI
                call_oi = base_oi * noise * (1.0 + np.random.random() * 0.5)
                put_oi = base_oi * noise * (1.0 + np.random.random() * 0.5)
            else:
                # Low OI zone
                call_oi = base_oi * noise * 0.3
                put_oi = base_oi * noise * 0.3

            rows.append({
                "strike": float(strike),
                "call_oi": round(max(call_oi, 10), 2),
                "put_oi": round(max(put_oi, 10), 2),
                "total_oi": round(max(call_oi, 10) + max(put_oi, 10), 2)
            })

        df = pd.DataFrame(rows)
        return df

    def _generate_mock_liquidations(self, spot_price: float) -> Dict[str, List[dict]]:
        """Generate mock liquidation cluster data."""
        np.random.seed(int(spot_price) % 500)

        long_liqs = []
        short_liqs = []

        # Long liquidation clusters below price
        for i in range(3):
            offset = spot_price * (0.01 + i * 0.01) * (1 + np.random.random() * 0.5)
            amount = np.random.lognormal(18, 1)  # USD amount
            long_liqs.append({
                "price": round(spot_price - offset, 2),
                "amount_usd": round(amount, 2)
            })

        # Short liquidation clusters above price
        for i in range(3):
            offset = spot_price * (0.01 + i * 0.01) * (1 + np.random.random() * 0.5)
            amount = np.random.lognormal(18, 1)
            short_liqs.append({
                "price": round(spot_price + offset, 2),
                "amount_usd": round(amount, 2)
            })

        return {
            "long_liquidations": sorted(long_liqs, key=lambda x: x["price"], reverse=True),
            "short_liquidations": sorted(short_liqs, key=lambda x: x["price"])
        }

    def generate_mock_funding_series(self, timestamps: pd.DatetimeIndex) -> pd.Series:
        """Generate a time series of mock funding rates."""
        np.random.seed(len(timestamps))
        base = np.random.normal(0.0001, 0.0003, len(timestamps))
        # Add persistence
        funding = pd.Series(base, index=timestamps).rolling(8, min_periods=1).mean()
        return funding.clip(-0.001, 0.001)

    def generate_mock_oi_series(self, price_df: pd.DataFrame) -> pd.DataFrame:
        """
        Generate a time series of OI maps aligned with price data.
        Used for backtesting when no real OI data is available.
        Each row contains the OI map data for that timestamp.
        """
        oi_maps = []
        for idx, row in price_df.iterrows():
            spot = row["close"]
            np.random.seed(int(spot * 100) % 10000 + idx)
            oi_df = self._generate_mock_oi(spot)
            oi_maps.append({
                "timestamp": row["timestamp"],
                "spot_price": spot,
                "oi_data": oi_df.to_dict("records")
            })

        return pd.DataFrame(oi_maps)

    # =========================================================================
    # Helpers
    # =========================================================================

    def _pivot_options_chain(self, df: pd.DataFrame) -> pd.DataFrame:
        """Pivot raw options data into strike-level call/put OI."""
        calls = df[df["option_type"] == "call"].groupby("strike")["oi"].sum().reset_index()
        calls.columns = ["strike", "call_oi"]
        puts = df[df["option_type"] == "put"].groupby("strike")["oi"].sum().reset_index()
        puts.columns = ["strike", "put_oi"]

        merged = pd.merge(calls, puts, on="strike", how="outer").fillna(0)
        merged["total_oi"] = merged["call_oi"] + merged["put_oi"]
        return merged.sort_values("strike").reset_index(drop=True)

    def _timeframe_to_minutes(self, timeframe: str) -> int:
        """Convert timeframe string to minutes."""
        mapping = {
            "1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30,
            "1h": 60, "2h": 120, "4h": 240, "6h": 360,
            "8h": 480, "12h": 720, "1d": 1440
        }
        return mapping.get(timeframe.lower(), 15)

    def _cache_key(self, *args) -> str:
        """Generate a cache key from arguments."""
        raw = "_".join(str(a) for a in args)
        return hashlib.md5(raw.encode()).hexdigest()

    def _save_cache(self, key: str, df: pd.DataFrame):
        """Save DataFrame to cache."""
        path = CACHE_DIR / f"{key}.parquet"
        try:
            df.to_parquet(path, index=False)
        except Exception as e:
            logger.debug(f"Cache save failed: {e}")

    def _load_cache(self, key: str) -> Optional[pd.DataFrame]:
        """Load DataFrame from cache if exists and fresh (< 24h)."""
        path = CACHE_DIR / f"{key}.parquet"
        if path.exists():
            age = time.time() - path.stat().st_mtime
            if age < 86400:  # 24 hours
                try:
                    return pd.read_parquet(path)
                except Exception:
                    pass
        return None

    def resample_timeframe(self, df: pd.DataFrame,
                           from_tf: str, to_tf: str) -> pd.DataFrame:
        """Resample OHLCV data to a higher timeframe."""
        df = df.set_index("timestamp")
        to_min = self._timeframe_to_minutes(to_tf)
        rule = f"{to_min}min" if to_min < 1440 else "1D"

        resampled = df.resample(rule).agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum"
        }).dropna()

        return resampled.reset_index()
