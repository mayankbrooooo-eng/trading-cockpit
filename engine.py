import pandas as pd
import numpy as np
import yfinance as yf
from ta.trend import EMAIndicator, MACD, ADXIndicator
from ta.momentum import RSIIndicator, StochasticOscillator
from ta.volatility import BollingerBands, AverageTrueRange

def fetch_data(symbol: str, interval: str) -> pd.DataFrame:
    period = "1d" if interval == "1m" else "5d"
    df = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=False)
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna().copy()
    return df

def calc_supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0) -> pd.Series:
    atr = AverageTrueRange(df["High"], df["Low"], df["Close"], window=period).average_true_range()
    hl2 = (df["High"] + df["Low"]) / 2
    upper = hl2 + (multiplier * atr)
    lower = hl2 - (multiplier * atr)
    direction = np.ones(len(df))
    for i in range(1, len(df)):
        if df["Close"].iloc[i] > upper.iloc[i - 1]:
            direction[i] = 1
        elif df["Close"].iloc[i] < lower.iloc[i - 1]:
            direction[i] = -1
        else:
            direction[i] = direction[i - 1]
    return pd.Series(direction, index=df.index)

def analyze_pair(pair_name: str, symbol: str, tf: str, settings: dict) -> dict:
    df = fetch_data(symbol, tf)
    if len(df) < 60:
        return {"signal": None, "chart": None}

    df["ema9"] = EMAIndicator(df["Close"], window=9).ema_indicator()
    df["ema21"] = EMAIndicator(df["Close"], window=21).ema_indicator()
    df["adx"] = ADXIndicator(df["High"], df["Low"], df["Close"], window=14).adx()
    df["supertrend"] = calc_supertrend(df)
    df["rsi"] = RSIIndicator(df["Close"], window=14).rsi()
    macd = MACD(df["Close"])
    df["macd_diff"] = macd.macd_diff()
    stoch = StochasticOscillator(df["High"], df["Low"], df["Close"], window=14, smooth_window=3)
    df["stoch_k"] = stoch.stoch()
    df["stoch_d"] = stoch.stoch_signal()
    bb = BollingerBands(df["Close"], window=20, window_dev=2)
    df["bb_upper"] = bb.bollinger_hband()
    df["bb_lower"] = bb.bollinger_lband()
    df["vol_sma"] = df["Volume"].rolling(20).mean()

    lookback = df.iloc[-32:-2]
    sr_high = float(lookback["High"].max())
    sr_low = float(lookback["Low"].min())

    # STRICT ANTI-REPAINT: Evaluate ONLY closed candle iloc[-2]
    c = df.iloc[-2]
    p = df.iloc[-3]

    htf_bias = 0
    if settings["checks"].get("htf_bias", True):
        df_15m = df if tf == "15m" else fetch_data(symbol, "15m")
        if len(df_15m) >= 50:
            ema50 = EMAIndicator(df_15m["Close"], window=50).ema_indicator().iloc[-2]
            ema200 = EMAIndicator(df_15m["Close"], window=min(200, len(df_15m) - 5)).ema_indicator().iloc[-2]
            if ema50 > ema200:
                htf_bias = 1
            elif ema50 < ema200:
                htf_bias = -1

    checks = settings["checks"]
    call_groups = {"trend": 0, "momentum": 0, "pa": 0}
    put_groups = {"trend": 0, "momentum": 0, "pa": 0}
    reasons_call, reasons_put = [], []

    # Group 1: Trend
    if checks.get("htf_bias"):
        if htf_bias == 1:
            call_groups["trend"] += 1; reasons_call.append("HTF Bull")
        elif htf_bias == -1:
            put_groups["trend"] += 1; reasons_put.append("HTF Bear")

    if checks.get("ema_align"):
        if c["ema9"] > c["ema21"] and c["Close"] > c["ema9"]:
            call_groups["trend"] += 1; reasons_call.append("EMA 9>21")
        elif c["ema9"] < c["ema21"] and c["Close"] < c["ema9"]:
            put_groups["trend"] += 1; reasons_put.append("EMA 9<21")

    if checks.get("supertrend"):
        if c["supertrend"] == 1:
            call_groups["trend"] += 1; reasons_call.append("SuperTrend+")
        elif c["supertrend"] == -1:
            put_groups["trend"] += 1; reasons_put.append("SuperTrend-")

    if checks.get("adx_filter") and c["adx"] > 20:
        call_groups["trend"] += 1; reasons_call.append("ADX>20")
        put_groups["trend"] += 1; reasons_put.append("ADX>20")

    # Group 2: Momentum & Volume
    if checks.get("rsi_pullback"):
        if 42 <= c["rsi"] <= 66:
            call_groups["momentum"] += 1; reasons_call.append("RSI Zone")
        if 34 <= c["rsi"] <= 58:
            put_groups["momentum"] += 1; reasons_put.append("RSI Zone")

    if checks.get("macd_flip"):
        if c["macd_diff"] > p["macd_diff"] and c["macd_diff"] > 0:
            call_groups["momentum"] += 1; reasons_call.append("MACD+")
        elif c["macd_diff"] < p["macd_diff"] and c["macd_diff"] < 0:
            put_groups["momentum"] += 1; reasons_put.append("MACD-")

    if checks.get("stoch_cross"):
        if c["stoch_k"] > c["stoch_d"] and p["stoch_k"] <= p["stoch_d"]:
            call_groups["momentum"] += 1; reasons_call.append("Stoch↑")
        elif c["stoch_k"] < c["stoch_d"] and p["stoch_k"] >= p["stoch_d"]:
            put_groups["momentum"] += 1; reasons_put.append("Stoch↓")

    if checks.get("vol_spike"):
        if c["vol_sma"] > 0 and c["Volume"] >= c["vol_sma"] * 1.15:
            call_groups["momentum"] += 1; reasons_call.append("Vol Spike")
            put_groups["momentum"] += 1; reasons_put.append("Vol Spike")

    # Group 3: Price Action & Liquidity
    body = abs(c["Close"] - c["Open"])
    rng = max(c["High"] - c["Low"], 1e-9)
    lower_wick = min(c["Open"], c["Close"]) - c["Low"]
    upper_wick = c["High"] - max(c["Open"], c["Close"])

    if checks.get("sr_bounce"):
        if c["Low"] <= sr_low * 1.0015 and c["Close"] > c["Open"]:
            call_groups["pa"] += 1; reasons_call.append("S/R Bounce")
        if c["High"] >= sr_high * 0.9985 and c["Close"] < c["Open"]:
            put_groups["pa"] += 1; reasons_put.append("S/R Reject")

    if checks.get("liq_sweep"):
        if c["Low"] < sr_low and c["Close"] > sr_low:
            call_groups["pa"] += 1; reasons_call.append("Liq Sweep↓")
        if c["High"] > sr_high and c["Close"] < sr_high:
            put_groups["pa"] += 1; reasons_put.append("Liq Sweep↑")

    if checks.get("candle_pat"):
        bull_engulf = (c["Close"] > c["Open"] and p["Close"] < p["Open"] and c["Close"] >= p["Open"] and c["Open"] <= p["Close"])
        bear_engulf = (c["Close"] < c["Open"] and p["Close"] > p["Open"] and c["Close"] <= p["Open"] and c["Open"] >= p["Close"])
        bull_pin = lower_wick > body * 1.8 and lower_wick > rng * 0.5
        bear_pin = upper_wick > body * 1.8 and upper_wick > rng * 0.5
        if bull_engulf or bull_pin:
            call_groups["pa"] += 1; reasons_call.append("Bull Pattern")
        if bear_engulf or bear_pin:
            put_groups["pa"] += 1; reasons_put.append("Bear Pattern")

    if checks.get("bb_reject"):
        if c["Low"] <= c["bb_lower"] and c["Close"] > c["bb_lower"]:
            call_groups["pa"] += 1; reasons_call.append("BB Lower Reject")
        if c["High"] >= c["bb_upper"] and c["Close"] < c["bb_upper"]:
            put_groups["pa"] += 1; reasons_put.append("BB Upper Reject")

    min_score = int(settings.get("min_score", 8))
    call_total = sum(call_groups.values())
    put_total = sum(put_groups.values())

    signal = None
    if call_total >= min_score and all(v >= 1 for v in call_groups.values()) and call_total > put_total:
        signal = {
            "pair": pair_name,
            "timeframe": tf,
            "direction": "CALL",
            "score": call_total,
            "entry_price": round(float(c["Close"]), 5),
            "candle_time": str(df.index[-2]),
            "reasons": ", ".join(reasons_call),
        }
    elif put_total >= min_score and all(v >= 1 for v in put_groups.values()) and put_total > call_total:
        signal = {
            "pair": pair_name,
            "timeframe": tf,
            "direction": "PUT",
            "score": put_total,
            "entry_price": round(float(c["Close"]), 5),
            "candle_time": str(df.index[-2]),
            "reasons": ", ".join(reasons_put),
        }

    chart_df = df.tail(80).reset_index()
    time_col = chart_df.columns[0]
    candles, ema9_data, ema21_data, bb_u, bb_l, vols = [], [], [], [], [], []
    for _, row in chart_df.iterrows():
        ts = int(pd.Timestamp(row[time_col]).timestamp())
        candles.append({
            "time": ts,
            "open": round(float(row["Open"]), 5),
            "high": round(float(row["High"]), 5),
            "low": round(float(row["Low"]), 5),
            "close": round(float(row["Close"]), 5),
        })
        if pd.notna(row["ema9"]): ema9_data.append({"time": ts, "value": round(float(row["ema9"]), 5)})
        if pd.notna(row["ema21"]): ema21_data.append({"time": ts, "value": round(float(row["ema21"]), 5)})
        if pd.notna(row["bb_upper"]): bb_u.append({"time": ts, "value": round(float(row["bb_upper"]), 5)})
        if pd.notna(row["bb_lower"]): bb_l.append({"time": ts, "value": round(float(row["bb_lower"]), 5)})
        color = "rgba(0, 230, 118, 0.45)" if row["Close"] >= row["Open"] else "rgba(255, 59, 92, 0.45)"
        vols.append({"time": ts, "value": float(row["Volume"]), "color": color})

    return {
        "signal": signal,
        "chart": {
            "candles": candles,
            "ema9": ema9_data,
            "ema21": ema21_data,
            "bb_upper": bb_u,
            "bb_lower": bb_l,
            "volumes": vols,
            "sr_high": round(sr_high, 5),
            "sr_low": round(sr_low, 5),
        },
    }
