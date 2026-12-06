"""Opening-range breakout + EMA trend + RSI filter on Nifty 5-minute candles.

BUY_CE: a candle closes above the opening-range high (first 15 min), EMA fast > EMA slow,
        and RSI between 50 and 75 (momentum, not overbought).
BUY_PE: mirror image below the opening-range low.
Exit early (besides SL/target/time) when the index closes back through the slow EMA.
"""
from dataclasses import dataclass
from datetime import time
from typing import Optional

import pandas as pd

from .indicators import ema, rsi

MARKET_OPEN = time(9, 15)


@dataclass
class Signal:
    side: str          # "CE" or "PE"
    spot: float
    reason: str


def add_indicators(df: pd.DataFrame, cfg) -> pd.DataFrame:
    df = df.copy()
    df["ema_fast"] = ema(df["close"], cfg.ema_fast)
    df["ema_slow"] = ema(df["close"], cfg.ema_slow)
    df["rsi"] = rsi(df["close"], cfg.rsi_period)
    return df


def opening_range(df: pd.DataFrame, day, orb_end: time):
    today = df[df.index.date == day]
    rng = today[(today.index.time >= MARKET_OPEN) & (today.index.time < orb_end)]
    if rng.empty:
        return None
    return float(rng["high"].max()), float(rng["low"].min())


def get_signal(df: pd.DataFrame, cfg) -> Optional[Signal]:
    """df = closed 5-min candles (index = candle start time), including previous days for warm-up."""
    if len(df) < cfg.ema_slow + 2:
        return None
    df = add_indicators(df, cfg)
    last, prev = df.iloc[-1], df.iloc[-2]
    day = df.index[-1].date()
    if df.index[-1].time() < cfg.orb_end or df.index[-2].date() != day:
        return None
    orb = opening_range(df, day, cfg.orb_end)
    if orb is None:
        return None
    orb_high, orb_low = orb
    if pd.isna(last["rsi"]):
        return None

    up = last["ema_fast"] > last["ema_slow"]
    down = last["ema_fast"] < last["ema_slow"]
    if last["close"] > orb_high >= prev["close"] and up and 50 < last["rsi"] < 75:
        return Signal("CE", float(last["close"]),
                      f"ORB breakout {last['close']:.1f} > {orb_high:.1f}, EMA up, RSI {last['rsi']:.0f}")
    if last["close"] < orb_low <= prev["close"] and down and 25 < last["rsi"] < 50:
        return Signal("PE", float(last["close"]),
                      f"ORB breakdown {last['close']:.1f} < {orb_low:.1f}, EMA down, RSI {last['rsi']:.0f}")
    return None


def trend_exit(df: pd.DataFrame, side: str, cfg) -> bool:
    """True when the index closed back through the slow EMA against the position."""
    if len(df) < cfg.ema_slow:
        return False
    last = add_indicators(df, cfg).iloc[-1]
    return last["close"] < last["ema_slow"] if side == "CE" else last["close"] > last["ema_slow"]
