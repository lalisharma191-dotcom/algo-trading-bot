"""Backtest the Nifty options strategy on REAL Nifty 5-minute data.

  python3 backtest_nifty.py            # downloads last ~60 days of Nifty from Yahoo (only needs requests)
  python3 backtest_nifty.py data.csv   # or your own CSV with columns: datetime,open,high,low,close

Option premium is APPROXIMATED (ATM premium ~0.45% of spot, delta 0.5, no time decay / IV change),
so treat rupee P&L as a rough guide. Win rate and trade count come straight from the strategy logic.
"""
import logging
from datetime import date, timedelta

import pandas as pd

import glob
import os
import sys


def _find_project_dir():
    """Pydroid 3 runs scripts via exec(), so __file__ can point elsewhere. Search sensible places."""
    cands = []
    for p in (globals().get("__file__"), sys.argv[0] if sys.argv else None):
        if p:
            cands.append(os.path.dirname(os.path.abspath(p)))
    cands.append(os.getcwd())
    for root in ("/storage/emulated/0", "/sdcard", os.path.expanduser("~")):
        for pattern in ("*", "Download/*", "Download/*/*", "Documents/*", "Documents/*/*", "*/*"):
            cands += sorted(glob.glob(os.path.join(root, pattern)), reverse=True)
    for d in cands:
        if os.path.isfile(os.path.join(d, "nifty_options", "bot.py")):
            return d
    sys.exit("Could not find the 'nifty_options' folder. Keep run_mobile.py inside the extracted "
             "algo-trading-bot folder (e.g. Download/algo-trading-bot-...).")


HERE = _find_project_dir()
os.chdir(HERE)
sys.path.insert(0, HERE)
print("Project folder:", HERE)

from nifty_options.bot import TradingBot  # noqa: E402
from nifty_options.broker import CANDLE, closed_candles  # noqa: E402
from nifty_options.config import Config  # noqa: E402
from nifty_options.instruments import OptionContract  # noqa: E402


class SilentNotifier:
    enabled = False

    def send(self, text):
        pass


class BacktestBroker:
    def __init__(self, df, lot_size):
        self.df, self.lot_size, self.entry_spot = df, lot_size, {}

    def candles(self, now):
        return closed_candles(self.df, now)

    def contracts(self, today: date):
        expiry = today + timedelta(days=7)
        spot = float(self.candles(pd.Timestamp(today) + pd.Timedelta(hours=16))["close"].iloc[-1])
        atm = round(spot / 50) * 50
        return [OptionContract(f"NIFTY{k}{s}", f"{k}{s}", k, s, expiry, self.lot_size)
                for k in range(int(atm) - 1000, int(atm) + 1050, 50) for s in ("CE", "PE")]

    def ltp(self, c, now):
        spot = float(self.candles(now)["close"].iloc[-1])
        base = 0.0045 * c.strike
        move = (spot - c.strike) if c.side == "CE" else (c.strike - spot)
        return round(max(1.0, base + 0.5 * move), 2)


YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"


def parse_yahoo_chart(payload):
    """Turn Yahoo's chart JSON into an IST-naive OHLC DataFrame."""
    res = payload["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    idx = (pd.to_datetime(res["timestamp"], unit="s", utc=True)
           .tz_convert("Asia/Kolkata").tz_localize(None))
    return pd.DataFrame({k: q[k] for k in ("open", "high", "low", "close")}, index=idx)


def fetch_yahoo(symbol, rng, interval):
    """Plain-requests download (works on Pydroid/Android, no yfinance needed)."""
    import requests
    r = requests.get(YAHOO_URL.format(symbol=symbol), params={"range": rng, "interval": interval},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    return parse_yahoo_chart(r.json())


def load_data(argv):
    if len(argv) > 1:
        df = pd.read_csv(argv[1])
        df.columns = [c.lower() for c in df.columns]
        df.index = pd.to_datetime(df.pop(df.columns[0]))
    else:
        df = fetch_yahoo("^NSEI", "60d", "5m")
    df = df[["open", "high", "low", "close"]].astype(float).dropna()
    return df[(df.index.time >= pd.Timestamp("09:15").time()) & (df.index.time < pd.Timestamp("15:30").time())]


def run(df, cfg=None):
    cfg = cfg or Config()
    cfg.mode = "paper"
    bot = TradingBot(cfg, BacktestBroker(df, cfg.fallback_lot_size), SilentNotifier())
    for start in df.index:
        bot.tick((start + CANDLE).to_pydatetime())
        if start.time() == pd.Timestamp("15:25").time() and bot.position:  # end of day safety
            bot._exit("End of day", (start + CANDLE).to_pydatetime())
    return bot.trades


def report(trades, df):
    days = df.index.normalize().nunique()
    print(f"\nData: {df.index[0]:%d-%b-%Y} to {df.index[-1]:%d-%b-%Y}  ({days} trading days)")
    if not trades:
        print("No trades.")
        return
    t = pd.DataFrame(trades, columns=["symbol", "entry", "exit", "qty", "pnl", "reason"])
    wins, losses = t[t.pnl > 0], t[t.pnl <= 0]
    gross_win, gross_loss = wins.pnl.sum(), -losses.pnl.sum()
    equity = t.pnl.cumsum()
    print(f"Trades           : {len(t)}  (CE {t.symbol.str.endswith('CE').sum()}, PE {t.symbol.str.endswith('PE').sum()})")
    print(f"Win rate         : {len(wins) / len(t):.0%}  ({len(wins)} wins / {len(losses)} losses)")
    print(f"Avg win / loss   : Rs {wins.pnl.mean() if len(wins) else 0:,.0f} / Rs {losses.pnl.mean() if len(losses) else 0:,.0f}")
    print(f"Profit factor    : {gross_win / gross_loss:.2f}" if gross_loss else "Profit factor    : inf")
    print(f"Total P&L (approx): Rs {t.pnl.sum():,.0f}   (before brokerage & taxes ~Rs 60-80/trade)")
    print(f"Max drawdown     : Rs {(equity.cummax() - equity).max():,.0f}")
    print("Exit reasons     :", t.reason.value_counts().to_dict())


if __name__ == "__main__" and not os.environ.get("BACKTEST_NO_RUN"):
    logging.disable(logging.CRITICAL)
    data = load_data(sys.argv)
    report(run(data), data)
