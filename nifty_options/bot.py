"""Main loop. Run:  python -m nifty_options.bot"""
import logging
import threading
import time as _time
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

from .broker import AngelBroker, DemoBroker
from .config import Config
from .instruments import find_contract
from .risk import RiskManager
from .strategy import get_signal, trend_exit
from .telegram_control import Notifier, TelegramControl

IST = ZoneInfo("Asia/Kolkata")
log = logging.getLogger("bot")


class TradingBot:
    def __init__(self, cfg: Config, broker, notifier: Notifier):
        self.cfg, self.broker, self.n = cfg, broker, notifier
        self.risk = RiskManager(cfg)
        self.position = None
        self.paused = False
        self.exit_requested = False
        self.stopped = False
        self.last_candle = None
        self.trades = []
        self.lock = threading.RLock()
        self.now = None

    # ---------- commands (called from Telegram thread) ----------
    def pause(self):
        self.paused = True
        return "Paused: no new entries. Open position is still managed."

    def resume(self):
        self.paused = False
        return "Resumed: new entries allowed."

    def request_exit(self):
        with self.lock:
            if not self.position:
                return "No open position."
            self.exit_requested = True
        return "Square-off requested; will exit on next tick."

    def kill(self):
        self.paused = True
        self.stopped = True
        self.request_exit()
        return "Kill switch: squaring off and stopping the bot."

    def status_text(self):
        with self.lock:
            lines = [f"{self.cfg.bot_name}",
                     f"Mode: {self.cfg.mode.upper()} | Feed: {self.cfg.feed} | {'PAUSED' if self.paused else 'ACTIVE'}",
                     f"Trades today: {self.risk.trades_today}/{self.cfg.max_trades_per_day}",
                     f"Realized P&L: Rs {self.risk.realized:,.0f}"]
            if self.position and self.now:
                p = self.position
                ltp = self.broker.ltp(p.contract, self.now)
                lines.append(f"OPEN {p.contract.symbol} x{p.qty} @ {p.entry} | LTP {ltp} | "
                             f"SL {p.stop} | TGT {p.target} | P&L Rs {p.pnl(ltp):,.0f}")
            else:
                lines.append("No open position.")
            return "\n".join(lines)

    # ---------- orders ----------
    def _execute(self, contract, qty, side, price):
        if self.cfg.mode == "live":
            self.broker.place(contract, qty, side)
        return price  # paper: simulated fill at LTP

    def _enter(self, sig, now):
        contract = find_contract(self.broker.contracts(now.date()), sig.spot, sig.side, now.date(), self.cfg)
        if not contract:
            log.warning("No %s contract found near %.1f", sig.side, sig.spot)
            return
        premium = self.broker.ltp(contract, now)
        qty = self.risk.quantity(premium, contract.lot_size)
        if qty == 0:
            self.n.send(f"Signal {sig.side} skipped: 1 lot at Rs {premium} risks more than "
                        f"{self.cfg.risk_per_trade:.0%} of capital. Raise CAPITAL/RISK_PER_TRADE or wait.")
            return
        fill = self._execute(contract, qty, "BUY", premium)
        self.position = self.risk.open(contract, qty, fill, now)
        p = self.position
        if self.cfg.mode == "signal":
            self.n.send(signal_buy_text(p, sig.reason))
            return
        self.n.send(f"[{self.cfg.mode.upper()}] BUY {contract.symbol} x{qty} @ {fill}\n"
                    f"SL {p.stop} | Target {p.target}\nWhy: {sig.reason}")

    def _exit(self, reason, now):
        p = self.position
        ltp = self.broker.ltp(p.contract, now)
        fill = self._execute(p.contract, p.qty, "SELL", ltp)
        pnl = self.risk.close(p, fill)
        self.trades.append((p.contract.symbol, p.entry, fill, p.qty, pnl, reason))
        self.position = None
        self.exit_requested = False
        if self.cfg.mode == "signal":
            self.n.send(signal_sell_text(p, fill, reason, pnl, self.risk.realized))
            return
        self.n.send(f"[{self.cfg.mode.upper()}] SELL {p.contract.symbol} x{p.qty} @ {fill} ({reason})\n"
                    f"Trade P&L Rs {pnl:,.0f} | Day P&L Rs {self.risk.realized:,.0f}")

    # ---------- one decision step ----------
    def tick(self, now: datetime):
        with self.lock:
            self.now = now
            self.risk.new_day_if_needed(now)
            if self.position:
                ltp = self.broker.ltp(self.position.contract, now)
                reason = "Manual square-off" if self.exit_requested else self.risk.check_exit(self.position, ltp, now)
                if not reason:
                    candles = self.broker.candles(now)
                    if len(candles) and candles.index[-1] != self.last_candle:
                        self.last_candle = candles.index[-1]
                        if trend_exit(candles, self.position.contract.side, self.cfg):
                            reason = "Trend reversal"
                if reason:
                    self._exit(reason, now)
                return
            if self.paused:
                return
            ok, why = self.risk.can_enter(now)
            if not ok:
                return
            candles = self.broker.candles(now)
            if candles.empty or candles.index[-1] == self.last_candle:
                return  # evaluate each closed candle once
            self.last_candle = candles.index[-1]
            sig = get_signal(candles, self.cfg)
            if sig:
                self._enter(sig, now)

    def summary(self):
        lines = [f"Day summary: {len(self.trades)} trades, P&L Rs {self.risk.realized:,.0f}"]
        for s, e, x, q, pnl, r in self.trades:
            lines.append(f"  {s} {e} -> {x} x{q}: Rs {pnl:,.0f} ({r})")
        return "\n".join(lines)


def app_search_name(c) -> str:
    """How the contract is shown/searched in the Angel One app, e.g. 'NIFTY 08 DEC 24550 CE'."""
    return f"{c.underlying if hasattr(c, 'underlying') else 'NIFTY'} {c.expiry:%d %b}".upper() + f" {int(c.strike)} {c.side}"


def signal_buy_text(p, reason) -> str:
    c, lots = p.contract, p.qty // p.contract.lot_size
    return (f"SIGNAL: BUY {c.side} NOW\n"
            f"Angel One app -> search: {app_search_name(c)}\n"
            f"BUY | Qty {p.qty} ({lots} lot) | MARKET | Intraday\n"
            f"Price now ~Rs {p.entry}\n"
            f"Then place SELL stop-loss (SL-M) trigger Rs {p.stop}\n"
            f"Target: sell at Rs {p.target} (bot will also alert)\n"
            f"Skip if price is already > Rs {round(p.entry * 1.05, 1)}\n"
            f"Why: {reason}")


def signal_sell_text(p, price, reason, pnl, day_pnl) -> str:
    return (f"SIGNAL: EXIT NOW ({reason})\n"
            f"Angel One app -> {app_search_name(p.contract)} -> SELL Qty {p.qty} MARKET\n"
            f"(cancel your pending stop-loss order first)\n"
            f"Price now ~Rs {price} | Trade P&L ~Rs {pnl:,.0f} | Day ~Rs {day_pnl:,.0f}")


def market_open(now: datetime) -> bool:
    return now.weekday() < 5 and time(9, 15) <= now.time() <= time(15, 30)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler("nifty_bot.log")])
    cfg = Config().validate()
    notifier = Notifier(cfg.telegram_token, cfg.telegram_chat_id, cfg.local_alerts)

    if cfg.feed == "demo":
        start = datetime.now(IST).replace(tzinfo=None, hour=9, minute=15, second=0, microsecond=0)
        broker = DemoBroker(cfg, start)
        bot = TradingBot(cfg, broker, notifier)
        notifier.send(f"{cfg.bot_name} started in DEMO (synthetic data, paper fills).")
        if notifier.enabled:
            TelegramControl(notifier, bot).start()
        now, delay = start, float(__import__("os").getenv("DEMO_SPEED", "0.3"))
        while now.time() <= time(15, 30) and not bot.stopped:
            bot.tick(now)
            now += timedelta(minutes=1)
            _time.sleep(delay)
        if bot.position:
            bot._exit("Demo end", now)
        notifier.send(bot.summary())
        return

    broker = AngelBroker(cfg)
    bot = TradingBot(cfg, broker, notifier)
    notifier.send(f"{cfg.bot_name} started: MODE={cfg.mode.upper()}, FEED={cfg.feed.upper()}.")
    if notifier.enabled:
        TelegramControl(notifier, bot).start()
    summary_sent_for = None
    last_error = {}
    while not bot.stopped:
        now = datetime.now(IST).replace(tzinfo=None)
        try:
            if now.weekday() < 5 and time(9, 0) <= now.time() <= time(15, 30):
                broker.contracts(now.date())  # load option list before the open (cached per day)
            if market_open(now):
                bot.tick(now)
            elif now.time() > time(15, 30) and summary_sent_for != now.date() and now.weekday() < 5:
                notifier.send(bot.summary())
                bot.trades.clear()
                summary_sent_for = now.date()
        except Exception as e:  # never crash silently with a position open
            msg = str(e)
            rate_limited = "access rate" in msg.lower()
            log.warning("tick failed: %s", msg)
            key = "rate" if rate_limited else msg[:80]
            if last_error.get(key) is None or now - last_error[key] > timedelta(minutes=10):
                last_error[key] = now
                hint = ("Angel One rate limit: bot 1 minute ruk kar phir try karega."
                        if rate_limited else "Bot keeps running; check any open position in the Angel One app.")
                notifier.send(f"ERROR: {msg[:200]}\n{hint}")
            if rate_limited:
                _time.sleep(60)
        _time.sleep(cfg.poll_seconds)
    if bot.position:
        bot._exit("Kill switch", datetime.now(IST).replace(tzinfo=None))
    notifier.send(f"{cfg.bot_name} stopped.\n" + bot.summary())


if __name__ == "__main__":
    main()
