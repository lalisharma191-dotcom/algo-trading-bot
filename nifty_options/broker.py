"""Market data + order execution. AngelBroker = real SmartAPI. DemoBroker = synthetic, no login."""
import logging
import random
import time as _time
from datetime import date, datetime, timedelta
from typing import List

import pandas as pd

from .instruments import OptionContract, load_scrip_master, parse_options

log = logging.getLogger("broker")
CANDLE = timedelta(minutes=5)


def closed_candles(df: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Drop the candle that is still forming."""
    return df[df.index + CANDLE <= now]


def parse_candles(resp) -> pd.DataFrame:
    """SmartAPI getCandleData reply -> OHLC DataFrame indexed by IST-naive candle start."""
    rows = (resp or {}).get("data") or []
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    if df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close"], index=pd.DatetimeIndex([]), dtype=float)
    idx = pd.to_datetime(df.pop("ts"))
    if idx.dt.tz is not None:
        idx = idx.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    df.index = pd.DatetimeIndex(idx)
    return df[["open", "high", "low", "close"]].astype(float)


class AngelBroker:
    def __init__(self, cfg):
        import pyotp
        from SmartApi import SmartConnect

        self.cfg = cfg
        self.api = SmartConnect(api_key=cfg.angel_api_key)
        totp = pyotp.TOTP(cfg.angel_totp_secret).now()
        resp = self.api.generateSession(cfg.angel_client_code, cfg.angel_pin, totp)
        if not resp or not resp.get("status"):
            raise RuntimeError(f"Angel One login failed: {resp and resp.get('message')}")
        log.info("Logged in to Angel One as %s", cfg.angel_client_code)
        self._contracts = None
        self._contracts_day = None
        self._candles = None
        self._last_fetch = None

    def contracts(self, today: date) -> List[OptionContract]:
        if self._contracts_day != today:
            self._contracts = parse_options(load_scrip_master(), self.cfg.underlying)
            self._contracts_day = today
            log.info("Loaded %d %s option contracts", len(self._contracts), self.cfg.underlying)
        return self._contracts

    def _call(self, fn, *args):
        """Call SmartAPI; on Angel's rate-limit reply wait a little and retry once."""
        for attempt in range(2):
            try:
                return fn(*args)
            except Exception as e:
                if "access rate" in str(e).lower() and attempt == 0:
                    log.warning("Angel One rate limit, retrying in 3s")
                    _time.sleep(3)
                    continue
                raise

    def candles(self, now: datetime) -> pd.DataFrame:
        """Index 5-min candles. Fetched only when a new candle should have closed (Angel rate limits)."""
        if self._candles is not None and len(self._candles):
            next_close = self._candles.index[-1] + 2 * CANDLE + timedelta(seconds=5)
            if now < next_close and now.date() == self._candles.index[-1].date():
                return closed_candles(self._candles, now)
            if self._last_fetch and now - self._last_fetch < timedelta(seconds=20):
                return closed_candles(self._candles, now)
        self._last_fetch = now
        resp = self._call(self.api.getCandleData, {
            "exchange": "NSE",
            "symboltoken": self.cfg.index_token,
            "interval": "FIVE_MINUTE",
            "fromdate": (now - timedelta(days=5)).strftime("%Y-%m-%d 09:15"),
            "todate": now.strftime("%Y-%m-%d %H:%M"),
        })
        self._candles = closed_candles(parse_candles(resp), now)
        return self._candles

    def ltp(self, c: OptionContract, now: datetime) -> float:
        resp = self._call(self.api.ltpData, "NFO", c.symbol, c.token)
        return float(resp["data"]["ltp"])

    def place(self, c: OptionContract, qty: int, side: str) -> str:
        order_id = self.api.placeOrder({
            "variety": "NORMAL",
            "tradingsymbol": c.symbol,
            "symboltoken": c.token,
            "transactiontype": side,   # BUY / SELL
            "exchange": "NFO",
            "ordertype": "MARKET",
            "producttype": "INTRADAY",
            "duration": "DAY",
            "quantity": str(qty),
        })
        log.info("LIVE %s %s x%d -> order %s", side, c.symbol, qty, order_id)
        return str(order_id)


class DemoBroker:
    """Generates a random-walk Nifty day so the whole bot can be tried without any account."""

    def __init__(self, cfg, start: datetime, seed: int = None, spot: float = 24500.0):
        self.cfg = cfg
        rnd = random.Random(seed)
        idx, rows, price = [], [], spot
        drift = rnd.choice([-1, 1]) * rnd.uniform(1.5, 4.0)
        # previous day (warm-up) + today, 75 candles each
        for d in (1, 0):
            t = start.replace(hour=9, minute=15) - timedelta(days=d)
            for _ in range(75):
                o = price
                c = o + rnd.gauss(drift if d == 0 else 0, 12)
                rows.append((o, max(o, c) + abs(rnd.gauss(0, 5)), min(o, c) - abs(rnd.gauss(0, 5)), c))
                idx.append(t)
                price, t = c, t + CANDLE
        self.df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=pd.DatetimeIndex(idx))

    def contracts(self, today: date) -> List[OptionContract]:
        expiry = today + timedelta(days=(1 - today.weekday()) % 7 or 7)  # next Tuesday
        out = []
        atm = round(self.df["close"].iloc[-1] / 50) * 50
        for k in range(int(atm) - 1500, int(atm) + 1550, 50):
            for side in ("CE", "PE"):
                out.append(OptionContract(f"NIFTY{expiry:%d%b%y}{k}{side}".upper(), f"D{k}{side}", k, side,
                                          expiry, self.cfg.fallback_lot_size))
        return out

    def candles(self, now: datetime) -> pd.DataFrame:
        return closed_candles(self.df, now)

    def spot(self, now: datetime) -> float:
        df = self.candles(now)
        return float(df["close"].iloc[-1])

    def ltp(self, c: OptionContract, now: datetime) -> float:
        s = self.spot(now)
        intrinsic = (s - c.strike) if c.side == "CE" else (c.strike - s)
        return round(max(2.0, 110 + 0.5 * intrinsic), 2)  # crude delta-0.5 model, demo only

    def place(self, c: OptionContract, qty: int, side: str) -> str:
        raise RuntimeError("DemoBroker never places real orders")
