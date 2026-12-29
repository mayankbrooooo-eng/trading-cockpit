# Real Liquid Market Pairs (yfinance symbols)
REAL_PAIRS = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "JPY=X",
    "AUD/USD": "AUDUSD=X",
    "USD/CAD": "CAD=X",
    "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X",
    "EUR/GBP": "EURGBP=X",
    "BTC/USD": "BTC-USD",
    "ETH/USD": "ETH-USD",
    "SOL/USD": "SOL-USD",
}

TIMEFRAMES = ["1m", "5m", "15m"]

DEFAULT_SETTINGS = {
    "min_score": 8,
    "cooldown_candles": 3,
    "scan_interval_sec": 15,
    "checks": {
        "htf_bias": True,
        "ema_align": True,
        "supertrend": True,
        "adx_filter": True,
        "rsi_pullback": True,
        "macd_flip": True,
        "stoch_cross": True,
        "vol_spike": True,
        "sr_bounce": True,
        "liq_sweep": True,
        "candle_pat": True,
        "bb_reject": True,
    },
}

DB_PATH = "trading_journal.db"
