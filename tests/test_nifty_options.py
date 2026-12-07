from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from nifty_options.config import Config
from nifty_options.indicators import ema, rsi
from nifty_options.instruments import OptionContract, atm_strike, choose_expiry, find_contract, parse_options, pick_strike
from nifty_options.risk import RiskManager
from nifty_options.strategy import get_signal


@pytest.fixture
def cfg():
    return Config()


def test_ema_constant_series():
    s = pd.Series([10.0] * 30)
    assert ema(s, 9).iloc[-1] == pytest.approx(10.0)


def test_rsi_bounds_and_extremes():
    up = pd.Series(range(1, 40), dtype=float)
    assert rsi(up, 14).iloc[-1] == pytest.approx(100.0)
    down = pd.Series(range(40, 1, -1), dtype=float)
    assert rsi(down, 14).iloc[-1] == pytest.approx(0.0)


def test_strike_selection():
    assert atm_strike(24537, 50) == 24550
    assert atm_strike(24512, 50) == 24500
    assert pick_strike(24512, "CE", 50, 1) == 24550
    assert pick_strike(24512, "PE", 50, 1) == 24450


def test_parse_scrip_master_row():
    rows = [{"token": "123", "symbol": "NIFTY09DEC2524500CE", "name": "NIFTY", "expiry": "09DEC2025",
             "strike": "2450000.000000", "lotsize": "75", "instrumenttype": "OPTIDX", "exch_seg": "NFO"},
            {"token": "9", "symbol": "BANKNIFTY09DEC2550000CE", "name": "BANKNIFTY", "expiry": "09DEC2025",
             "strike": "5000000.000000", "lotsize": "35", "instrumenttype": "OPTIDX", "exch_seg": "NFO"}]
    out = parse_options(rows, "NIFTY")
    assert len(out) == 1
    c = out[0]
    assert (c.strike, c.side, c.lot_size, c.expiry) == (24500, "CE", 75, date(2025, 12, 9))


def test_expiry_skips_expiry_day(cfg):
    d1, d2 = date(2026, 12, 8), date(2026, 12, 15)
    cs = [OptionContract("A", "1", 24500, "CE", d1, 65), OptionContract("B", "2", 24500, "CE", d2, 65)]
    assert choose_expiry(cs, d1, avoid_expiry_day=True) == d2
    assert choose_expiry(cs, d1, avoid_expiry_day=False) == d1
    cfg.avoid_expiry_day = True
    assert find_contract(cs, 24510, "CE", d1, cfg).symbol == "B"


def test_position_size_respects_risk(cfg):
    cfg.capital, cfg.risk_per_trade, cfg.sl_pct, cfg.max_lots = 100000, 0.02, 0.25, 5
    rm = RiskManager(cfg)
    # risk per lot = 100 * 0.25 * 65 = 1625 ; budget 2000 -> 1 lot
    assert rm.quantity(100, 65) == 65
    # premium so high that one lot risks too much -> 0
    assert rm.quantity(200, 65) == 0


def test_stop_target_breakeven(cfg):
    rm = RiskManager(cfg)
    now = datetime(2026, 12, 7, 10, 0)
    rm.new_day_if_needed(now)
    c = OptionContract("X", "1", 24500, "CE", date(2026, 12, 8), 65)
    p = rm.open(c, 65, 100.0, now)
    assert (p.stop, p.target) == (75.0, 150.0)
    assert rm.check_exit(p, 126, now) is None and p.stop == 100.0  # moved to breakeven
    assert rm.check_exit(p, 99, now) == "Breakeven stop"
    assert rm.check_exit(p, 150, now) == "Target hit"
    assert rm.check_exit(p, 110, now.replace(hour=15, minute=20)) == "Time square-off"


def test_daily_limits(cfg):
    rm = RiskManager(cfg)
    now = datetime(2026, 12, 7, 10, 0)
    rm.new_day_if_needed(now)
    assert rm.can_enter(now)[0]
    assert not rm.can_enter(now.replace(hour=9, minute=20))[0]
    rm.realized = -cfg.capital * cfg.max_daily_loss_pct
    assert rm.can_enter(now) == (False, "daily loss limit hit")


def _candles(closes, start):
    idx = [start + timedelta(minutes=5 * i) for i in range(len(closes))]
    return pd.DataFrame({"open": closes, "high": [c + 2 for c in closes], "low": [c - 2 for c in closes],
                         "close": closes}, index=pd.DatetimeIndex(idx))


def test_orb_breakout_gives_ce(cfg):
    prev = _candles([24500 + (8 if i % 2 else -8) for i in range(40)], datetime(2026, 12, 4, 9, 15))
    # today: opening range 24500-24520, then a steady climb and a close above the range high
    today_closes = [24510, 24515, 24505] + [24500 + (6 if i % 2 else -2) + i for i in range(1, 9)] + [24530]
    today = _candles(today_closes, datetime(2026, 12, 7, 9, 15))
    sig = get_signal(pd.concat([prev, today]), cfg)
    assert sig is not None and sig.side == "CE"


def test_no_signal_inside_range(cfg):
    prev = _candles([24500.0] * 40, datetime(2026, 12, 4, 9, 15))
    today = _candles([24510, 24515, 24505, 24508, 24509], datetime(2026, 12, 7, 9, 15))
    assert get_signal(pd.concat([prev, today]), cfg) is None


def test_live_requires_confirmation(cfg):
    cfg.mode, cfg.feed, cfg.live_confirm = "live", "angel", ""
    with pytest.raises(ValueError):
        cfg.validate()


def test_telegram_obeys_only_owner_chat():
    from nifty_options.telegram_control import Notifier, TelegramControl

    class FakeBot:
        paused = False
        def pause(self):
            self.paused = True
            return "Paused"
        status_text = resume = request_exit = kill = lambda self: "ok"

    n = Notifier("", "111")
    n.chat_id = "111"
    bot = FakeBot()
    ctl = TelegramControl(n, bot)
    ctl.handle("999", "/pause")
    assert bot.paused is False          # stranger ignored
    ctl.handle("111", "/pause")
    assert bot.paused is True


def test_parse_yahoo_chart():
    import os
    os.environ["BACKTEST_NO_RUN"] = "1"
    import backtest_nifty
    payload = {"chart": {"result": [{"timestamp": [1764560700, 1764561000],  # 2025-12-01 09:15 / 09:20 IST
                                     "indicators": {"quote": [{"open": [1, 2], "high": [3, 4],
                                                               "low": [0, 1], "close": [2, 3]}]}}]}}
    df = backtest_nifty.parse_yahoo_chart(payload)
    assert str(df.index[0]) == "2025-12-01 09:15:00"
    assert list(df["close"]) == [2, 3]


def test_signal_mode_alert_text():
    from nifty_options.bot import signal_buy_text, signal_sell_text
    from nifty_options.risk import Position
    c = OptionContract("NIFTY08DEC2624550CE", "1", 24550, "CE", date(2026, 12, 8), 65)
    p = Position(c, 65, 112.8, 84.6, 169.2, datetime(2026, 12, 7, 10, 0))
    t = signal_buy_text(p, "ORB breakout")
    assert "NIFTY 08 DEC 24550 CE" in t and "Qty 65 (1 lot)" in t and "84.6" in t
    assert "SELL Qty 65" in signal_sell_text(p, 150, "Target hit", 2418, 2418)
    cfg = Config()
    cfg.mode = "signal"
    cfg.validate()


def test_angel_candles_fetched_only_when_new_candle_due():
    from nifty_options.broker import AngelBroker, parse_candles

    class FakeApi:
        calls = 0

        def getCandleData(self, p):
            FakeApi.calls += 1
            end = datetime.strptime(p["todate"], "%Y-%m-%d %H:%M")
            t, rows = datetime(2026, 12, 7, 9, 15), []
            while t + timedelta(minutes=5) <= end:
                rows.append([t.strftime("%Y-%m-%dT%H:%M:%S+05:30"), 1, 2, 0, 1.5, 0])
                t += timedelta(minutes=5)
            return {"data": rows}

    b = AngelBroker.__new__(AngelBroker)
    b.cfg, b.api, b._candles, b._last_fetch = Config(), FakeApi(), None, None
    now = datetime(2026, 12, 7, 9, 42, 30)
    df = b.candles(now)
    assert df.index[-1] == datetime(2026, 12, 7, 9, 35)
    for s in range(15, 150, 15):          # polling every 15 s until 9:45:05 -> no new calls
        b.candles(now + timedelta(seconds=s))
    assert FakeApi.calls == 1
    df = b.candles(datetime(2026, 12, 7, 9, 45, 10))
    assert FakeApi.calls == 2 and df.index[-1] == datetime(2026, 12, 7, 9, 40)
    assert parse_candles({"data": None}).empty


def test_rate_limit_retry():
    from nifty_options import broker as br

    b = br.AngelBroker.__new__(br.AngelBroker)
    n = {"c": 0}

    def flaky():
        n["c"] += 1
        if n["c"] == 1:
            raise Exception("Access denied because of exceeding access rate")
        return "ok"

    orig = br._time.sleep
    br._time.sleep = lambda s: None
    try:
        assert b._call(flaky) == "ok" and n["c"] == 2
    finally:
        br._time.sleep = orig
