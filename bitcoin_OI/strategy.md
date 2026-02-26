# Bitcoin OI-Driven Futures Trading Strategy
## Codename: "OI Gravity"

---

## Section A: Executive Summary

**Core Thesis:** Bitcoin options Open Interest creates observable gravitational fields around key strike prices. Market makers who sell options must delta-hedge by buying or selling BTC futures, creating predictable buying pressure near high-put-OI strikes (support) and selling pressure near high-call-OI strikes (resistance). When price approaches these high-OI zones, it either pins (reversion toward max pain) or breaks through with a liquidation cascade. This strategy systematically trades both behaviors: (1) OI Magnet trades that ride price toward the highest-OI concentration, (2) OI Breakout trades that catch the cascade when price punches through a major OI level with volume, and (3) OI Divergence Fade trades that exploit weak moves into low-OI territory. The edge comes from options market structure data that most futures traders ignore.

**Expected Performance:** Targeting 55–65% win rate with average R:R of 1.5–2.5:1. Holding period of 1–6 hours on 15m–1H timeframes. 1–3 trades per day. The strategy is inactive when OI data doesn't present a clear setup (no high-OI clusters near price, or ambiguous PCR). Monthly return target: 5–12% with max drawdown tolerance of 10%.

**Risk Profile:** Moderate. 0.5–1% account risk per trade. Maximum 2 concurrent positions. 3% daily loss limit, 6% weekly loss limit. All position sizing is adaptive based on setup confidence and distance to stop. The strategy systematically avoids news events, extreme funding rate regimes, and periods where OI data is stale or ambiguous.

---

## Section B: Complete Entry Logic

### B.1 Pre-Trade Analysis (OI Map Construction)

Before any trade can be considered, the OI map must be constructed. This is done every 30 minutes or when a new options expiry becomes the "active" expiry.

```
STEP 1: SELECT ACTIVE EXPIRY
  - Use the nearest daily/weekly expiry with ≥ 24 hours remaining
  - If nearest expiry < 24 hours: use NEXT expiry (current one is too 
    subject to last-minute manipulation)
  - EXCEPTION: If nearest expiry is 6–24 hours away AND has heavy OI 
    (total OI > 5,000 BTC equivalent), it remains valid (max pain pinning 
    is strongest here)

STEP 2: FETCH OI DATA
  - Source: Delta Exchange API /v2/options/chain
  - Filter strikes within ±10% of current BTC spot price
  - Record: strike, call_OI, put_OI, call_OI_change_4h, put_OI_change_4h
  - Also fetch from Deribit API (largest BTC options venue) for confirmation

STEP 3: IDENTIFY KEY OI LEVELS
  - Rank all strikes by TOTAL OI (call_OI + put_OI) descending
  - Mark top 3 strikes as "Major OI Levels" (Tier 1)
  - Mark strikes with OI > 1.5× median strike OI as "Minor OI Levels" (Tier 2)
  
  Then classify each major level:
    IF put_OI > 2× call_OI at that strike → "PUT WALL" (strong support)
    IF call_OI > 2× put_OI at that strike → "CALL WALL" (strong resistance)
    IF call_OI and put_OI are within 2× of each other → "FORTRESS" 
       (strongest S/R, price pins here)

STEP 4: CALCULATE MAX PAIN
  max_pain_strike = strike that minimizes:
    Σ(call_OI[i] × max(0, strike[i] - S)) + Σ(put_OI[i] × max(0, S - strike[i]))
    for all strikes, where S is the candidate strike
  
  Max pain is the "gravity center" — price drifts toward it as expiry approaches.

STEP 5: CALCULATE PCR (Put-Call Ratio)
  PCR = total_put_OI / total_call_OI (across all strikes within range)
  
  PCR > 1.5:  BULLISH bias (heavy put protection = support floor is strong)
  PCR 1.2–1.5: MILDLY BULLISH
  PCR 0.8–1.2: NEUTRAL
  PCR 0.5–0.8: MILDLY BEARISH
  PCR < 0.5:  BEARISH bias (heavy call selling = ceiling is strong)

STEP 6: ANALYZE OI CHANGES (last 4 hours)
  For each major strike, compute:
    call_OI_delta = call_OI_now - call_OI_4h_ago
    put_OI_delta = put_OI_now - put_OI_4h_ago
  
  OI BUILD interpretation:
    call_OI_delta > 0 AND price rising   → BULLISH BUILDUP (new longs)
    put_OI_delta > 0 AND price falling   → BEARISH BUILDUP (new shorts)
    call_OI_delta < 0 AND price falling  → LONG UNWINDING (bearish)
    put_OI_delta < 0 AND price rising    → SHORT COVERING (weakly bullish)

STEP 7: MAP LIQUIDATION CLUSTERS
  Source: CoinGlass liquidation heatmap API or manual observation
  - Identify large LONG liquidation clusters below current price
  - Identify large SHORT liquidation clusters above current price
  - Liquidation clusters = "fuel" — price accelerates when it hits them
```

### B.2 Setup A: OI Magnet Pull (Primary Setup — Highest Frequency)

**Thesis:** Price is between two major OI levels and will drift toward the one with stronger gravitational pull (higher OI, closer to max pain, aligned with PCR bias).

```
ENTRY CONDITIONS — LONG (OI Magnet Pull Up):
  (A1) A Major OI Level (Tier 1) exists 1–3% ABOVE current price
       This is the "target magnet"
  (A2) The target level is a PUT WALL or FORTRESS 
       (put_OI ≥ call_OI at that strike — meaning support/magnet, not ceiling)
       OR: the target level IS the max pain strike
  (A3) No CALL WALL exists between current price and target 
       (no major resistance blocking the path)
       EXCEPTION: Minor OI levels (Tier 2) between are acceptable
  (A4) PCR ≥ 0.8 (not bearish — neutral or bullish)
  (A5) Price action confirmation on 15m chart:
       - Bullish candle pattern: engulfing, hammer, or morning star
         at a local support (swing low or minor OI level or 1H EMA(20))
       - OR: price bouncing off lower Bollinger Band(20, 2.0) on 15m
  (A6) Volume on the signal candle ≥ 1.3× the 20-period SMA of volume (15m)
  (A7) 1H EMA(20) slope is flat or positive 
       (slope = (EMA_now - EMA_3_bars_ago) / EMA_3_bars_ago; ≥ -0.03%)
  (A8) No liquidation cluster blocking the path between price and target

ENTRY CONDITIONS — SHORT (OI Magnet Pull Down): (mirror)
  (A1) Major OI Level exists 1–3% BELOW current price
  (A2) Target is a CALL WALL or FORTRESS, or is max pain strike
  (A3) No PUT WALL between current price and target
  (A4) PCR ≤ 1.2 (not bullish)
  (A5) Bearish candle pattern on 15m at local resistance
  (A6) Volume ≥ 1.3× SMA(20) on 15m
  (A7) 1H EMA(20) slope is flat or negative (≤ +0.03%)
  (A8) No liquidation cluster blocking the path
```

**Stop Loss:**
```
FOR LONGS: 
  stop = max(entry - 1.0%, swing_low_below_entry - 0.1%)
  Minimum stop: 0.4% below entry
  Maximum stop: 1.2% below entry

FOR SHORTS: mirror
```

**Take Profit:**
```
TP1 (50% of position): 0.5% before the target OI level
  (e.g., if target is $90,000, TP1 = $89,550 for longs)
  Rationale: price often stalls slightly before the exact level

TP2 (remaining 50%): AT the target OI level
  After TP1: move stop to breakeven + 0.05%
  
If max pain is BETWEEN entry and target OI level:
  TP1 = max pain (close 50%)
  TP2 = target OI level (close 50%)

Expected R:R: 1.5:1 to 2.5:1 depending on distance
```

### B.3 Setup B: OI Breakout Cascade (Secondary Setup — Lower Frequency, Higher R:R)

**Thesis:** When price breaks through a major OI level with force, it triggers delta-hedging cascades and liquidations that propel price toward the next level.

```
ENTRY CONDITIONS — LONG (Breakout above CALL WALL):
  (B1) A Major CALL WALL (Tier 1) has been identified as resistance
  (B2) Price breaks ABOVE the CALL WALL strike price:
       - 15m candle closes ≥ 0.15% above the strike
       - (Not just a wick — must be a candle BODY close above)
  (B3) Volume on the breakout candle is ≥ 2.0× SMA(20) volume on 15m
  (B4) SHORT liquidation cluster exists 1–3% above the broken level
       (this is the fuel for the cascade)
  (B5) OI CHANGE confirmation: call_OI at the broken strike is DECREASING
       in the last 1–2 hours (shorts/call sellers are covering — 
       the wall is crumbling)
  (B6) Funding rate is NOT extremely positive (< 0.08%)
       (if funding > 0.08%, longs are overleveraged; breakout may be a trap)
  (B7) Next 15m candle holds above the broken level (confirmation bar)
       Entry is on the CLOSE of the confirmation bar

ENTRY CONDITIONS — SHORT (Breakdown below PUT WALL): (mirror)
  (B1) Major PUT WALL identified as support
  (B2) 15m candle closes ≥ 0.15% below the strike
  (B3) Volume ≥ 2.0× SMA(20)
  (B4) LONG liquidation cluster 1–3% below the broken level
  (B5) put_OI at the broken strike is decreasing
  (B6) Funding rate is NOT extremely negative (> -0.08%)
  (B7) Confirmation bar holds below
```

**Stop Loss:**
```
FOR LONGS:
  stop = broken_OI_level - 0.3%
  (If price re-enters below the broken level, the breakout has failed)
  
  Minimum stop: 0.3%
  Maximum stop: 0.8%

FOR SHORTS: mirror
```

**Take Profit:**
```
TP1 (40% of position): Halfway to liquidation cluster
TP2 (30% of position): At the liquidation cluster
TP3 (30% of position): Trail with 1H EMA(20) or next major OI level

After TP1: move stop to breakeven
After TP2: trail stop at 1H EMA(20) - checked every closed 15m bar

Expected R:R: 2:1 to 4:1 (cascades can run hard)
```

### B.4 Setup C: OI Divergence Fade (Tertiary Setup — Counter-Trend, Selective)

**Thesis:** When price pushes into a zone with LOW OI (no options defense), the move lacks structural support and will revert to the nearest high-OI zone.

```
ENTRY CONDITIONS — SHORT (Fade Overextension into Low OI):
  (C1) Price has moved > 2% in the last 4–8 hours in one direction
  (C2) Price is now in a "LOW OI ZONE": 
       The nearest strikes to current price have OI < 0.5× median strike OI
       (There are no significant call or put walls near current price)
  (C3) A MAJOR OI level (Tier 1) exists 1.5–3% below current price
       This is the "gravity pull-back" target
  (C4) Bearish exhaustion signal on 15m chart:
       - Bearish engulfing, shooting star, or evening star
       - OR: RSI(14) on 15m > 70 and turning down
  (C5) Volume on the most recent up-candles is DECREASING 
       (at least last 2 green candles show declining volume)
       This confirms the move is running out of steam
  (C6) OI DIVERGENCE: Despite price making new highs, call OI is NOT 
       increasing at strikes near current price 
       (call_OI_change_4h at nearest strikes ≤ 0)
       This means no one is building positions to defend this level
  (C7) PCR ≥ 1.0 (puts still outweigh calls — bearish positioning persists 
       despite the price rise → divergence)

ENTRY CONDITIONS — LONG (Fade Overextension into Low OI): (mirror)
  (C1) Price has dropped > 2% in last 4–8 hours
  (C2) Current zone has low OI
  (C3) Major OI level exists 1.5–3% above current price
  (C4) Bullish exhaustion reversal pattern on 15m
  (C5) Volume declining on recent down-candles
  (C6) put_OI is not increasing at strikes near current price
  (C7) PCR ≤ 1.0
```

**Stop Loss:**
```
FOR SHORTS (fading up-move):
  stop = highest high of the move + 0.3%
  Maximum stop: 1.5% (if move was very extended, cap the risk)

FOR LONGS: mirror (lowest low of the move - 0.3%)
```

**Take Profit:**
```
TP1 (60% of position): Nearest major OI level (the gravity target)
TP2 (40% of position): Max pain strike (if different from TP1)

If max pain IS the nearest major OI level: exit 100% at TP1

After TP1: trail stop at breakeven + 0.1%

Expected R:R: 1.5:1 to 3:1
```

### B.5 Confidence Scoring (Applies to All Setups)

Each setup has a confidence score that modifies position size:

| Factor | +1 Point |
|---|---|
| OI at target level is Tier 1 AND > 2× next largest strike | +1 |
| PCR strongly aligned (> 1.5 for longs, < 0.5 for shorts) | +1 |
| OI change in last 4h confirms direction (buildup, not unwinding) | +1 |
| Liquidation cluster exists in the trade direction within 3% | +1 |
| Funding rate supports direction (negative for longs, positive for shorts) | +1 |
| Time to nearest expiry is 6–48 hours (max pain pinning strongest) | +1 |
| Multiple expiries show same OI structure (weekly + monthly aligned) | +1 |

- **Score 0–2**: Use 50% of standard position size (weak setup — consider skipping)
- **Score 3–4**: Use 100% of standard position size
- **Score 5–7**: Use 125% of standard position size (capped at 1.25% risk)

### B.6 Setup Priority

When multiple setups trigger simultaneously:
```
Priority 1: Setup B (Breakout Cascade) — highest R:R, rarest
Priority 2: Setup A (OI Magnet Pull) — highest frequency, bread and butter
Priority 3: Setup C (OI Divergence Fade) — counter-trend, only when high confidence
```

---

## Section C: Complete Exit Logic

### C.1 Stop-Loss Rules (by Setup)

| Setup | Stop Method | Min Distance | Max Distance |
|---|---|---|---|
| A (Magnet Pull) | Below swing low or 1.0% from entry | 0.4% | 1.2% |
| B (Breakout) | Below broken OI level - 0.3% | 0.3% | 0.8% |
| C (Divergence Fade) | Beyond extreme of the move + 0.3% | 0.5% | 1.5% |

**Hard rule: stop-loss orders are placed on the EXCHANGE as limit orders at time of entry. Never rely solely on bot-managed stops.**

### C.2 Take-Profit Schedule (Summary)

| Setup | TP1 (partial) | TP2 (partial) | TP3 (trail) |
|---|---|---|---|
| A | 50% at 0.5% before target OI level | 50% at target OI level | — |
| B | 40% halfway to liq cluster | 30% at liq cluster | 30% trail with 1H EMA(20) |
| C | 60% at nearest major OI level | 40% at max pain | — |

### C.3 Break-Even Stop Activation

```
FOR ALL SETUPS:
  After TP1 is filled → move stop to entry_price + 0.05% (longs) 
  or entry_price - 0.05% (shorts)
  
  The 0.05% buffer covers exchange fees so breakeven is truly breakeven.
```

### C.4 Trailing Stop (Setup B only, after TP2)

```
After TP2 is filled on remaining 30%:
  Trail stop = 1H EMA(20) value, updated every closed 15m candle
  
  FOR LONGS: stop = 1H_EMA20 - 0.15%
  FOR SHORTS: stop = 1H_EMA20 + 0.15%
  
  Trail only moves in favorable direction (never widens)
```

### C.5 Time-Based Exits

```
SETUP A (Magnet Pull):
  Maximum hold: 6 hours
  If TP1 not hit after 4 hours:
    - If in profit: tighten stop to entry + 30% of current profit
    - If at a loss: exit at market
  At 6 hours: exit any remaining position at market

SETUP B (Breakout):
  Maximum hold: 8 hours (cascades can take time)
  If TP1 not hit after 4 hours:
    - If in profit: tighten stop to entry + 50% of current profit
    - If at a loss and price is back below/above broken level: exit immediately
  At 8 hours: exit remaining at market

SETUP C (Divergence Fade):
  Maximum hold: 4 hours (counter-trend trades should work fast or not at all)
  If TP1 not hit after 2 hours:
    - Exit at market regardless of P&L
  At 4 hours: hard exit
```

### C.6 Emergency Exit Conditions

```
EXIT IMMEDIATELY at market if ANY of:
  - BTC moves > 2% against position in a single 15m candle
  - Exchange connectivity lost for > 60 seconds
  - Daily loss limit reached (-3%)
  - Major unscheduled news event (hack, regulation announcement, etc.)
  - OI data becomes stale (> 1 hour old) while in a position
    → tighten stop to breakeven or small loss, don't exit blindly
  - The OI level you're trading TOWARD disappears 
    (e.g., massive OI decrease at your target strike while in trade)
    → exit 50% immediately, trail remainder tightly
```

---

## Section D: Technical Indicator Specifications

The technical indicators in this strategy are SECONDARY — they serve as timing tools and filters, not primary signals. OI data is primary.

### D.1 Indicator Stack

| Indicator | Timeframe | Parameters | Role |
|---|---|---|---|
| EMA | 1H | Period: 20 | Trend direction filter, trailing stop reference |
| EMA | 4H | Period: 20 | Strategic bias filter |
| Bollinger Bands | 15m | Period: 20, StdDev: 2.0 | Entry timing (bounces off bands) |
| RSI | 15m | Period: 14 | Exhaustion detection (Setup C) |
| Volume SMA | 15m | Period: 20 | Volume surge detection |
| ATR | 1H | Period: 14 | Volatility regime classification |

### D.2 Technical Filter Rules

```
TREND FILTER (applies to all setups):
  LONGS require: Price > 1H EMA(20) OR 1H EMA(20) slope ≥ -0.03%
  SHORTS require: Price < 1H EMA(20) OR 1H EMA(20) slope ≤ +0.03%
  
  EXCEPTION for Setup C (counter-trend): 
    Trend filter is INVERTED (we're fading the move, so price SHOULD be 
    extended away from the EMA)

STRATEGIC BIAS (Setup A and B only):
  4H EMA(20):
    If price is > 2% above 4H EMA(20): avoid new longs (overextended)
    If price is < 2% below 4H EMA(20): avoid new shorts (overextended)
    This prevents chasing trends that are already extended.
    
VOLUME CONFIRMATION:
  Setup A: signal candle volume ≥ 1.3× SMA(20) on 15m
  Setup B: breakout candle volume ≥ 2.0× SMA(20) on 15m
  Setup C: declining volume on the last 2+ candles in the move direction
```

### D.3 Multi-Timeframe Interaction

```
4H Chart → Strategic bias (EMA20 slope, overextension check)
  ↓
1H Chart → Tactical trend (EMA20 direction, ATR regime)
  ↓
15m Chart → Entry timing (candle patterns, volume, Bollinger Bands, RSI)
  ↓
OI Data → PRIMARY signal generation (all setups trigger from OI map)
```

**The OI map is the STRATEGY. Technicals are the TACTICS.**

---

## Section E: OI Data Integration (Core Signal Engine)

### E.1 Data Sources and Priority

| Source | Data | Update Frequency | Priority |
|---|---|---|---|
| Delta Exchange API | Options chain (OI, volume, IV by strike) | Every 15 min | PRIMARY (your execution venue) |
| Deribit API | Options chain (largest BTC options market) | Every 15 min | PRIMARY (largest OI data) |
| CoinGlass | Liquidation heatmap, funding rates, OI (futures) | Every 5 min | SECONDARY |
| Exchange APIs (Binance/Bybit) | Funding rate, futures OI | Every 5 min | SECONDARY |

### E.2 OI Data Processing Pipeline

```python
# Pseudocode for the OI processing engine (runs every 15 minutes)

def build_oi_map():
    # 1. Fetch raw data
    delta_chain = fetch_delta_options_chain(expiry=active_expiry)
    deribit_chain = fetch_deribit_options_chain(expiry=active_expiry)
    
    # 2. Merge and weight OI data
    # Deribit typically has 5-10× more OI than Delta
    # Weight: 70% Deribit, 30% Delta (proportional to market share)
    combined_oi = {}
    for strike in all_strikes:
        combined_oi[strike] = {
            'call_oi': deribit_chain[strike].call_oi * 0.7 
                     + delta_chain[strike].call_oi * 0.3,
            'put_oi':  deribit_chain[strike].put_oi * 0.7 
                     + delta_chain[strike].put_oi * 0.3,
            'total_oi': call_oi + put_oi
        }
    
    # 3. Filter to ±10% of spot price
    spot = get_btc_spot_price()
    relevant_strikes = [s for s in combined_oi 
                        if abs(s - spot) / spot <= 0.10]
    
    # 4. Identify major levels (Tier 1)
    sorted_by_oi = sorted(relevant_strikes, 
                          key=lambda s: combined_oi[s]['total_oi'], 
                          reverse=True)
    tier1_levels = sorted_by_oi[:3]  # Top 3 by total OI
    
    # 5. Identify minor levels (Tier 2)
    median_oi = median([combined_oi[s]['total_oi'] for s in relevant_strikes])
    tier2_levels = [s for s in relevant_strikes 
                    if combined_oi[s]['total_oi'] > 1.5 * median_oi
                    and s not in tier1_levels]
    
    # 6. Classify each major level
    for strike in tier1_levels:
        call_oi = combined_oi[strike]['call_oi']
        put_oi = combined_oi[strike]['put_oi']
        if put_oi > 2 * call_oi:
            classification = "PUT_WALL"      # Strong support
        elif call_oi > 2 * put_oi:
            classification = "CALL_WALL"     # Strong resistance
        else:
            classification = "FORTRESS"       # Strongest S/R
    
    # 7. Calculate max pain
    max_pain = calculate_max_pain(combined_oi, relevant_strikes)
    
    # 8. Calculate PCR
    total_put_oi = sum(combined_oi[s]['put_oi'] for s in relevant_strikes)
    total_call_oi = sum(combined_oi[s]['call_oi'] for s in relevant_strikes)
    pcr = total_put_oi / total_call_oi if total_call_oi > 0 else 999
    
    # 9. OI change analysis (compare to 4h ago snapshot)
    oi_changes = compute_oi_changes(combined_oi, snapshot_4h_ago)
    
    return OIMap(tier1_levels, tier2_levels, max_pain, pcr, 
                 oi_changes, classifications)
```

### E.3 OI Signal Generation

```
The OI map feeds directly into setup detection:

EVERY 15 MINUTES:
  1. Rebuild OI map
  2. Check current price position relative to OI levels
  3. Evaluate:
     - Is price 1-3% away from a Tier 1 level? → Check Setup A conditions
     - Is price approaching a Tier 1 level with momentum? → Watch for Setup B
     - Is price > 2% from nearest Tier 1 level in low-OI zone? → Check Setup C
  4. If setup conditions met → generate signal with confidence score
  5. Log signal regardless of whether trade is taken (for backtesting)
```

### E.4 OI Data Staleness Rules

```
If OI data is > 30 minutes old:
  - Still valid for identifying major levels (they don't move fast)
  - NOT valid for OI change analysis (stale delta)
  - Confidence score reduced by 2 points

If OI data is > 1 hour old:
  - No new entries allowed
  - Existing positions: tighten stops, do not add

If OI data is > 2 hours old:
  - Close all positions at market
  - Strategy is HALTED until data resumes
```

### E.5 Expiry Transition Rules

```
When active expiry has < 6 hours remaining:
  - Begin monitoring NEXT expiry's OI map in parallel
  - If next expiry's Tier 1 levels are significantly different:
    → Reduce position size to 50% on current expiry levels
    → Begin using next expiry's levels for new trades
  
When active expiry has < 2 hours remaining:
  - Switch fully to next expiry
  - No new trades based on expiring options
  - Note: In the final 2 hours, max pain pinning is strongest but also 
    most manipulated — experienced traders only
```

---

## Section F: Market Microstructure Framework

### F.1 OI-Derived Support and Resistance (PRIMARY — replaces traditional S/R)

```
SUPPORT LEVELS (ranked by strength):
  1. PUT WALL (Tier 1): Highest priority support. Put OI > 2× call OI at strike.
     Market makers who sold puts defend this level by buying BTC as price approaches.
  2. FORTRESS (Tier 1): High combined OI. Both calls and puts create two-way defense.
  3. Max Pain Strike: Price gravitational center, especially within 48h of expiry.
  4. PUT WALL (Tier 2): Same as #1 but with less OI.

RESISTANCE LEVELS (ranked by strength):
  1. CALL WALL (Tier 1): Highest priority resistance. Call OI > 2× put OI.
     Market makers who sold calls hedge by selling BTC as price approaches.
  2. FORTRESS (Tier 1): Two-way defense.
  3. Max Pain Strike: If above current price, it's a magnet from below.
  4. CALL WALL (Tier 2): Same as #1 but less OI.

LOW OI ZONES (Setup C territory):
  Strikes where OI < 0.5× median → "air pockets"
  Price moves quickly through these because there's no hedging activity.
```

### F.2 Liquidation Cluster Integration

```
Source: CoinGlass liquidation heatmap

LONG LIQUIDATION CLUSTERS below current price:
  - These are where leveraged longs will get stopped out
  - If price breaks support, these clusters ADD FUEL to the drop
  - Used for: Setup B short targets, Setup C short confirmation

SHORT LIQUIDATION CLUSTERS above current price:
  - Where leveraged shorts will get squeezed
  - If price breaks resistance, these ADD FUEL to the rally
  - Used for: Setup B long targets, Setup C long confirmation

RULE: A liquidation cluster within 3% of a broken OI level makes 
Setup B significantly higher probability. Confidence +1.
```

### F.3 Funding Rate as Microstructure Signal

```
Source: Binance/Bybit perpetual futures funding rate

Funding Rate > +0.05%: Market is paying to be long (crowded long)
  → Bearish lean: shorts are cheaper, longs are vulnerable
  → Setup A shorts get +1 confidence
  → Setup A longs get -1 confidence
  → Setup B longs require extra confirmation (volume ≥ 2.5× not 2.0×)

Funding Rate < -0.03%: Market is paying to be short (crowded short)
  → Bullish lean: longs benefit from funding, shorts are vulnerable
  → Setup A longs get +1 confidence
  → Setup A shorts get -1 confidence

Funding Rate > +0.08% or < -0.08%: EXTREME
  → Reduce all position sizes to 50%
  → Expect volatility spike (squeeze risk)
```

### F.4 Futures OI (Open Interest on Perpetual Futures)

```
Source: CoinGlass / Exchange APIs

Futures OI increasing + Price rising:  New longs entering (bullish)
Futures OI increasing + Price falling: New shorts entering (bearish)
Futures OI decreasing + Price rising:  Short covering (weakly bullish)
Futures OI decreasing + Price falling: Long unwinding (weakly bearish)

SIGNAL USAGE:
  Futures OI change over 4h is logged alongside options OI
  Used as CONFIRMATION only (not standalone trigger):
    - Setup A long: futures OI stable or increasing with price = +1 confidence
    - Setup B: futures OI spiking on breakout = +1 confidence (new positions 
      opening in breakout direction)
```

---

## Section G: Adaptive Market Regime Rules

### G.1 Volatility Regime (ATR-Based)

```
ATR(14) on 1H chart, compared to 30-day rolling percentile:

REGIME CLASSIFICATION:
  atr_percentile < 10:   "DEAD"    → DO NOT TRADE (no movement = no edge)
  10 ≤ atr_pctl < 30:    "LOW"     → Trade Setup A only, 75% size, 
                                      tighter targets (TP at 75% of normal distance)
  30 ≤ atr_pctl < 80:    "NORMAL"  → All setups active, 100% size
  80 ≤ atr_pctl < 95:    "HIGH"    → All setups active, 75% size, 
                                      wider stops (+25%), expect faster moves
  atr_pctl ≥ 95:         "EXTREME" → Setup B only (breakouts thrive in volatility),
                                      50% size, very wide stops
```

### G.2 OI Clarity Filter

```
Not all OI maps are tradeable. Assess OI "clarity":

CLEAR MAP (tradeable):
  - At least 2 Tier 1 levels within ±5% of price
  - One level above AND one below current price
  - Max pain is within the range of Tier 1 levels
  - Tier 1 levels have > 3× median OI
  
AMBIGUOUS MAP (reduced activity):
  - Only 1 Tier 1 level identifiable
  - OR Tier 1 levels are very close together (< 1% apart)
  - OR OI is relatively flat across strikes (no clear concentration)
  → Only take Setup A with confidence ≥ 4, 50% size

NO MAP (do not trade):
  - No Tier 1 levels (OI is uniformly distributed)
  - OR total options OI is very low (< 1,000 BTC equivalent across all strikes)
  - OR data is stale
  → Strategy is HALTED
```

### G.3 Time-of-Day Preferences (UTC)

```
PREFERRED (100% size):
  00:00–03:00 UTC: Asian open, moderate options activity
  08:00–11:00 UTC: London open, high activity
  13:30–16:00 UTC: US open, highest activity and OI changes

ACCEPTABLE (75% size):
  03:00–08:00 UTC: Asian session
  16:00–20:00 UTC: US afternoon

AVOID (no new entries):
  20:00–00:00 UTC: Low liquidity
  Final 30 min before options expiry: Max manipulation
  ±30 min around FOMC, CPI, NFP announcements
```

### G.4 Expiry Cycle Awareness

```
DAILY EXPIRY: Strongest max pain effect in final 6–24 hours
  → Setup A (Magnet Pull) is most effective here

WEEKLY EXPIRY (Friday): Larger OI, stronger levels
  → All setups effective, especially Setup B (breakout through 
    weekly OI levels causes larger cascades)

MONTHLY EXPIRY (last Friday): Largest OI, strongest gravitational pull
  → Setup A toward monthly max pain is highest conviction
  → Monthly levels often override daily levels

QUARTERLY EXPIRY: Massive OI, can dominate price for days before
  → Monitor quarterly OI levels even when trading shorter expiries
  → Quarterly max pain is the strongest "gravity center"
```

---

## Section H: Risk Management Protocol

### H.1 Position Sizing Formula

```
risk_per_trade = 0.75% of account equity (default)
  Adjustable: 0.5% (low confidence), 1.0% (high confidence, capped)

stop_distance_pct = abs(entry_price - stop_loss) / entry_price

position_size_btc = (account_equity × risk_per_trade) / 
                    (entry_price × stop_distance_pct)

EXAMPLE (Setup A Long):
  Account equity: $50,000
  Entry price: $95,000
  Target OI level: $97,000 (PUT WALL, 2.1% above)
  Stop: swing low at $94,300 → $94,200 (0.84% below entry)
  
  Risk per trade: 0.75% = $375
  Position size = $375 / ($95,000 × 0.0084) = $375 / $798 = 0.47 BTC
  Notional = 0.47 × $95,000 = $44,650
  Leverage = $44,650 / $50,000 = 0.89× (very conservative)
  
  TP1 = $96,515 (0.5% before target), closing 50% → +$711
  TP2 = $97,000 (at target), closing 50% → +$940
  Blended profit if both hit: ~$826 → R:R = 2.2:1

MAXIMUM LEVERAGE CAP: 5×
  If calculated position requires > 5× → reduce size to stay within 5×
```

### H.2 Confidence-Based Sizing

```
final_size = base_size × confidence_mult × regime_mult × session_mult × clarity_mult

confidence_mult:
  Score 0-2: 0.5 (likely skip, but if taken: half size)
  Score 3-4: 1.0
  Score 5-7: 1.25

regime_mult:
  Dead/Extreme: 0 or 0.5 (per regime rules)
  Low/High: 0.75
  Normal: 1.0

session_mult:
  Preferred: 1.0
  Acceptable: 0.75
  Avoid: 0 (no trade)

clarity_mult:
  Clear map: 1.0
  Ambiguous map: 0.5
  No map: 0 (no trade)
```

### H.3 Daily and Weekly Loss Limits

```
DAILY LOSS LIMIT: 3% of account equity
  → After reaching -3%: STOP all trading for the day (reset 00:00 UTC)

WEEKLY LOSS LIMIT: 6% of account equity
  → After reaching -6%: STOP until Monday 00:00 UTC

These are calculated on CLOSED P&L only.
```

### H.4 Drawdown Management

```
Tier 1: Drawdown 0–5%   → Normal operations
Tier 2: Drawdown 5–8%   → Risk reduced to 0.5%/trade, max 1 position, 
                           confidence ≥ 3 required
Tier 3: Drawdown 8–12%  → Halt 24 hours, then 0.25%/trade, confidence ≥ 5,
                           review last 20 trades
Tier 4: Drawdown > 12%  → Full halt. Strategy review before resuming.
```

### H.5 Consecutive Loss Protocol

```
After 3 consecutive losses: 50% size on next trade, confidence ≥ 3 required
After 5 consecutive losses: Halt 4 hours, 50% size for next 3 trades
After 7 consecutive losses: Halt 24 hours, full review
```

### H.6 Maximum Concurrent Positions

```
Default: 2 positions maximum
  - Can be 2 Setup A's at different OI targets
  - Can be 1 Setup A + 1 Setup B
  - Cannot be 2 Setup B's (too much breakout risk)
  - Combined risk must not exceed 1.5% of equity
  
Drawdown Tier 2+: 1 position maximum
```

---

## Section I: Strategy Documentation

### I.1 Market Hypothesis and Edge

**The inefficiency:** Options market makers must delta-hedge their exposure. When large OI accumulates at a strike, the hedging activity creates real, measurable buying or selling pressure at that price level. Most BTC futures traders do NOT look at options OI — they trade purely on price action and momentum indicators. This information asymmetry is the edge.

**Why it persists:**
- Options and futures markets are still partially siloed — different trader populations
- OI data requires specialized tools and analysis that most retail traders don't use
- Delta-hedging mechanics are structural — they MUST happen as long as options exist
- BTC options market is growing rapidly (Deribit alone: $30B+ daily notional), making OI levels increasingly impactful on spot price

**Why this works better than mean-reversion:**
- OI levels provide OBJECTIVE support/resistance, not subjective technical levels
- The strategy can be trend-following (Setup B breakout) OR range-bound (Setup A magnet) depending on how price interacts with OI levels
- It respects the trend: Setup A only pulls toward OI levels IN the trend direction when trend is present; Setup B explicitly trades breakouts
- Setup C (divergence) only fades moves into LOW-OI zones — not high-conviction trends

### I.2 Known Limitations and Failure Modes

1. **OI data manipulation:** Large players can build OI at a strike to attract traders, then close the position. Mitigation: require OI to be persistent (>= 4 hours) and confirmed across both Delta and Deribit.

2. **Flash crash / black swan:** Stops blown through. Mitigation: exchange-placed stops, leverage cap, emergency exit rules.

3. **Low liquidity on Delta Exchange options:** If OI is primarily on Deribit but you're reading Delta, the levels may not match. Mitigation: use Deribit as primary OI source (70% weight), Delta as secondary.

4. **Regime shift — OI becomes less predictive:** If options market structure changes (e.g., AMM-based options, different hedging behavior). Mitigation: monthly review of hit rate by setup.

5. **Expiry manipulation in final hours:** Market makers may push price sharply in last 1–2 hours. Mitigation: no new trades in final 2 hours of expiry.

6. **Data API downtime:** If Delta or Deribit API goes down, OI data becomes stale. Mitigation: staleness rules (Section E.4) halt trading.

### I.3 Monitoring Procedures

**Every Trade:**
- Log: setup type, OI map snapshot, all entry conditions, confidence score, entry/exit prices, P&L, hold time

**Daily:**
- Win rate by setup (rolling 20 trades per setup)
- Average R:R by setup
- Verify OI data freshness and API health
- Check if max pain predictions are tracking actual expiry pins

**Weekly:**
- Sharpe ratio, max drawdown
- Setup A vs B vs C performance comparison
- PCR prediction accuracy (did bullish PCR lead to up moves?)
- OI level hit rate (how often did price reach Tier 1 levels?)

**Monthly:**
- Full strategy review
- Compare returns to BTC buy-and-hold
- Evaluate whether OI levels are still predictive
- Re-assess Deribit vs Delta OI weighting

### I.4 Psychology and Discipline

- **The OI map is your edge, not your price prediction instinct.** If the map says no setup → no trade. Even if you "feel" the market will move.
- **Setup C (divergence fade) is the most dangerous.** It's counter-trend. Only take it with confidence ≥ 4. When in doubt, skip it.
- **You've been reading OI manually and profiting — this system formalizes that.** Trust the formalization. Don't override it because "this time is different."
- **Losing streaks happen.** A 60% win rate means 4 losses in a row occurs ~2.5% of the time. Follow the halt protocol.
- **Review your trade log weekly.** Look for pattern: are you breaking rules? Which setup is your strongest? Lean into what works.

---

## Section J: Trade Examples

### Example 1: Setup A Long — OI Magnet Pull

**Context:** BTC at $94,200. Options expiring in 32 hours (weekly expiry).

**OI Map:**
- $95,000 strike: Put OI = 3,200 BTC, Call OI = 800 BTC → **PUT WALL** (Tier 1)
- $93,000 strike: Put OI = 1,100 BTC, Call OI = 2,800 BTC → **CALL WALL** (Tier 1)  
- $92,000 strike: Put OI = 2,600 BTC, Call OI = 900 BTC → PUT WALL (Tier 2)
- Max Pain: $94,500
- PCR: 1.35 (Mildly Bullish)

**Setup Detection:**
- Price is $94,200, which is 0.85% below the $95,000 PUT WALL ✅ (1-3% range)
- $95,000 is a PUT WALL ✅ (strong support/magnet above)
- No CALL WALL between $94,200 and $95,000 ✅ (path is clear)
- PCR = 1.35 ≥ 0.8 ✅
- 15m chart: bullish hammer at $94,100 (local swing low), bouncing off 1H EMA(20) at $94,050 ✅
- Volume on hammer: 380 BTC; SMA(20) = 260 BTC → 1.46× ✅ (≥ 1.3×)
- 1H EMA(20) slope: +0.04% (positive) ✅
- No liquidation cluster between $94,200 and $95,000 ✅

**Confidence Score:**
- $95,000 OI is 3× median (+1)
- PCR = 1.35, mildly bullish but not > 1.5 (+0)
- OI change: put OI at $95,000 increased by 400 BTC in 4h (bullish buildup) (+1)
- Short liquidation cluster at $95,800 — beyond target, but present (+0)
- Funding rate: -0.02% (slightly negative, favors longs) (+1)
- Time to expiry: 32h (within 6-48h sweet spot) (+1)
- **Score: 4 → 100% size**

**Execution:**
- Entry: $94,250 (on open of candle after hammer)
- Stop: Swing low at $94,050, minus 0.1% = $93,956. Distance = 0.31%.
  (below min of 0.4%? → use minimum: $94,250 × 0.996 = $93,873)
  Use $93,873. Distance = 0.4%.
- TP1: $95,000 - 0.5% = $94,525 → close 50%
- TP2: $95,000 → close 50%

**Outcome:** Price rises over 3 hours. Hits $94,525 → close 50%, move stop to $94,263 (breakeven + 0.05%). Price continues to $94,950, pauses, then touches $95,020 → close remaining 50%.

Blended P&L: (50% × $275) + (50% × $750) = $512.50 on ~0.4% risk ($375). **R:R ≈ 1.37:1.**

---

### Example 2: Setup B Short — OI Breakout Cascade

**Context:** BTC at $97,800. Major monthly expiry in 3 days.

**OI Map:**
- $98,000 strike: Put OI = 4,500 BTC, Call OI = 1,200 BTC → **PUT WALL** (Tier 1)
- $96,000 strike: Put OI = 1,800 BTC, Call OI = 3,100 BTC → **CALL WALL** (Tier 1)
- $95,000 strike: Put OI = 2,200 BTC, Call OI = 600 BTC → PUT WALL (Tier 2)
- Max Pain: $96,500
- Long liquidation cluster at $96,500–$96,000

**Setup Detection:**
- $98,000 PUT WALL has been supporting price for 12 hours
- Suddenly: 15m candle closes at $97,680 — that's 0.33% below the $98,000 strike
- Wait — need ≥ 0.15% BELOW the level ✅ ($97,680 is 0.33% below $98,000)
- Volume on breakdown candle: 620 BTC; SMA(20) = 290 → 2.14× ✅ (≥ 2.0×)
- Long liquidation cluster at $96,500–$96,000 below ✅ (fuel for cascade)
- OI change: put_OI at $98,000 decreased by 800 BTC in 2 hours ✅ (the wall is crumbling — put sellers closing their hedges)
- Funding rate: +0.04% ✅ (< 0.08% absolute, but positive = longs are paying, vulnerable)
- Next 15m candle: closes at $97,550, holds below $98,000 ✅ (confirmation)

**Entry:** Short at $97,550 (close of confirmation bar)
**Stop:** $98,000 + 0.3% = $98,294. Distance = 0.76%.
**TP1 (40%):** Halfway to liq cluster = $97,025
**TP2 (30%):** At liq cluster = $96,500
**TP3 (30%):** Trail with 1H EMA(20)

**Outcome:** Price cascades as long liquidations trigger. Hits $97,025 in 45 minutes → close 40%, move stop to breakeven. Hits $96,500 in 2.5 hours → close 30%. 1H EMA(20) trails down. Trail stop eventually hit at $96,200 → close final 30%.

Blended P&L: enormous. **R:R ≈ 2.4:1.** This is the strategy's home run setup.

---

### Example 3: Rejected Entry — Ambiguous OI Map

**Context:** BTC at $91,500. Daily expiry in 18 hours.

**OI Map:**
- $92,000: Call OI = 900, Put OI = 1,100 → total 2,000 (modest)
- $91,000: Call OI = 800, Put OI = 950 → total 1,750
- $90,000: Call OI = 1,200, Put OI = 1,300 → total 2,500 (highest, but still low)
- Median strike OI: 1,400. Tier 1 threshold (3× median) = 4,200.
  - NO strike meets Tier 1 threshold.
- Total OI across all strikes: ~800 BTC equivalent

**Assessment:** OI Clarity = **"NO MAP"**. Total OI is below 1,000 BTC threshold. No Tier 1 levels identifiable. The options market is too thin to create meaningful hedging flows.

**Decision:** REJECT. Strategy is HALTED until a clearer OI map develops (likely the weekly expiry 4 days out, which has heavier OI). No trades today.

---

### Example 4: Setup A — Stop-Loss Exit

**Context:** Short from $96,300 targeting the $95,000 CALL WALL below. Stop at $96,750 (above swing high).

- Minutes 0–30: Price drifts to $96,100. Looking good.
- Minute 35: Surprise — large whale buy detected. Price spikes to $96,500 on heavy volume.
- Minute 40: Price continues to $96,720.
- Minute 42: Stop triggered at $96,750. **Loss: 0.47% of entry price.**

With 0.75% risk sizing on a 0.47% stop distance, this is approximately a 0.75% account loss. One loss. Daily limit is 3%. Proceed with normal operations, but note that the OI level at $95,000 may have weakened (check OI changes — did the call OI there change?).

---

### Example 5: Setup C — OI Divergence Fade (Counter-Trend)

**Context:** BTC rallied from $92,000 to $95,500 in 6 hours (+3.8%). Now at $95,500.

**OI Map:**
- Nearest strikes to $95,500: OI is sparse. $95,000 has 400 BTC total, $96,000 has 300 BTC. Both well below median (1,800 BTC). → **LOW OI ZONE** ✅
- $93,000 strike: Put OI = 3,800, Call OI = 900 → **PUT WALL** (Tier 1), 2.6% below current price ✅
- Max pain: $93,500

**Setup C Detection:**
- Price moved > 2% in 6 hours ✅
- Currently in low-OI zone ✅
- Major OI level ($93,000) exists 2.6% below ✅
- 15m chart: shooting star at $95,600 with RSI(14) = 74, turning down ✅
- Volume on last 3 green candles: 450, 380, 290 → declining ✅
- Call OI change at $95,000/$96,000: flat or slightly negative (no buildup) ✅
- PCR = 1.4 ≥ 1.0 (puts still outweigh calls despite rally) ✅

**Confidence:** 5 (high). But this is counter-trend, so extra caution.

**Execution:**
- Entry: Short at $95,400 (after shooting star confirmation)
- Stop: $95,600 (high of shooting star) + 0.3% = $95,887. Distance = 0.51%.
- TP1 (60%): $93,000 (PUT WALL) — wait, that's 2.5% away on a 0.51% stop → R:R = 4.9:1. This is unusually high. Cap TP1 at a more realistic $94,200 (max pain area at $93,500 is aggressive). Use nearest Tier 2 level or max pain.
  - Revised TP1: $93,500 (max pain). Close 60%.
  - Revised TP2: $93,000 (PUT WALL). Close 40%.

**Outcome:** Price pulls back to $94,800 over 2 hours, then consolidates. After 3 hours, drops to $93,600 → close 60% at TP1 near $93,500. Remaining 40% rides to $93,100 → close near TP2.

**Blended R:R ≈ 3.5:1.** High reward on this counter-trend setup because the OI divergence was clear: rally into a vacuum, gravity pulling back toward the OI concentration below.

---

## Appendix: Quick Reference — Entry Checklists

### Setup A: OI Magnet Pull
```
□ Major OI Level (Tier 1) exists 1-3% away in trade direction
□ Target is PUT WALL/FORTRESS (for longs) or CALL WALL/FORTRESS (for shorts)
□ No opposing wall between price and target
□ PCR supports direction (≥ 0.8 longs, ≤ 1.2 shorts)
□ Bullish/bearish candle pattern on 15m at local S/R
□ Volume ≥ 1.3× SMA(20) on 15m
□ 1H EMA(20) slope not opposing trade
□ No liquidation cluster blocking path
□ OI map clarity: CLEAR
□ Regime: not DEAD or EXTREME
□ Active session hours
□ Risk limits not breached
```

### Setup B: OI Breakout Cascade
```
□ Major OI Level (CALL WALL or PUT WALL) identified
□ 15m candle CLOSES ≥ 0.15% beyond the level
□ Volume ≥ 2.0× SMA(20) on breakout candle
□ Liquidation cluster 1-3% beyond broken level
□ OI at broken level is DECREASING (wall crumbling)
□ Funding rate not extreme (< |0.08%|)
□ Confirmation bar holds beyond broken level
□ Risk limits not breached
```

### Setup C: OI Divergence Fade
```
□ Price moved > 2% in last 4-8 hours
□ Currently in LOW OI zone (< 0.5× median)
□ Major OI level exists 1.5-3% in fade direction
□ Exhaustion candle pattern on 15m (or RSI > 70 / < 30)
□ Volume DECLINING on recent candles in move direction
□ OI NOT building at current levels (no new defense)
□ PCR supports fade (≥ 1.0 for shorts, ≤ 1.0 for longs)
□ Confidence score ≥ 4 (mandatory for counter-trend)
□ Risk limits not breached
```