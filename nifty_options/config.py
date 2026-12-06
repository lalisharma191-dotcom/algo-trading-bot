"""All settings come from environment variables (.env). Never hard-code keys here."""
import os
from dataclasses import dataclass, field
from datetime import time

from dotenv import load_dotenv

load_dotenv()


def _f(name, default):
    return float(os.getenv(name, default))


def _i(name, default):
    return int(os.getenv(name, default))


def _t(name, default):
    h, m = os.getenv(name, default).split(":")
    return time(int(h), int(m))


def _b(name, default):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "y")


@dataclass
class Config:
    bot_name: str = field(default_factory=lambda: os.getenv("BOT_NAME", "AmanBot"))
    # paper = simulated fills (default). signal = paper + step-by-step alerts for placing the
    # order yourself in the Angel One app (no VPS/static IP needed). live = real orders, needs LIVE_CONFIRM=YES.
    mode: str = field(default_factory=lambda: os.getenv("MODE", "paper").lower())
    live_confirm: str = field(default_factory=lambda: os.getenv("LIVE_CONFIRM", ""))
    # angel = real market data from Angel One. demo = synthetic data, no login needed.
    feed: str = field(default_factory=lambda: os.getenv("FEED", "demo").lower())

    # Angel One SmartAPI
    angel_api_key: str = field(default_factory=lambda: os.getenv("ANGEL_API_KEY", ""))
    angel_client_code: str = field(default_factory=lambda: os.getenv("ANGEL_CLIENT_CODE", ""))
    angel_pin: str = field(default_factory=lambda: os.getenv("ANGEL_PIN", ""))
    angel_totp_secret: str = field(default_factory=lambda: os.getenv("ANGEL_TOTP_SECRET", ""))

    # Telegram (mobile control)
    telegram_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat_id: str = field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", ""))

    local_alerts: bool = field(default_factory=lambda: _b("LOCAL_ALERTS", "true"))

    # Instrument
    underlying: str = field(default_factory=lambda: os.getenv("UNDERLYING", "NIFTY"))
    index_token: str = field(default_factory=lambda: os.getenv("INDEX_TOKEN", "99926000"))
    strike_step: int = field(default_factory=lambda: _i("STRIKE_STEP", "50"))
    strike_offset: int = field(default_factory=lambda: _i("STRIKE_OFFSET", "0"))  # 0 = ATM, 1 = 1 step OTM
    fallback_lot_size: int = field(default_factory=lambda: _i("LOT_SIZE", "65"))  # real value read from scrip master
    avoid_expiry_day: bool = field(default_factory=lambda: _b("AVOID_EXPIRY_DAY", "true"))

    # Strategy (5-minute candles)
    ema_fast: int = field(default_factory=lambda: _i("EMA_FAST", "9"))
    ema_slow: int = field(default_factory=lambda: _i("EMA_SLOW", "21"))
    rsi_period: int = field(default_factory=lambda: _i("RSI_PERIOD", "14"))
    orb_end: time = field(default_factory=lambda: _t("ORB_END", "09:30"))

    # Risk
    capital: float = field(default_factory=lambda: _f("CAPITAL", "100000"))
    risk_per_trade: float = field(default_factory=lambda: _f("RISK_PER_TRADE", "0.02"))
    max_lots: int = field(default_factory=lambda: _i("MAX_LOTS", "1"))
    sl_pct: float = field(default_factory=lambda: _f("SL_PCT", "0.25"))          # premium stop-loss
    target_pct: float = field(default_factory=lambda: _f("TARGET_PCT", "0.50"))  # premium target
    breakeven_at_pct: float = field(default_factory=lambda: _f("BREAKEVEN_AT_PCT", "0.25"))
    max_trades_per_day: int = field(default_factory=lambda: _i("MAX_TRADES_PER_DAY", "3"))
    max_daily_loss_pct: float = field(default_factory=lambda: _f("MAX_DAILY_LOSS_PCT", "0.03"))
    entry_start: time = field(default_factory=lambda: _t("ENTRY_START", "09:30"))
    entry_end: time = field(default_factory=lambda: _t("ENTRY_END", "14:30"))
    square_off: time = field(default_factory=lambda: _t("SQUARE_OFF", "15:15"))

    poll_seconds: int = field(default_factory=lambda: _i("POLL_SECONDS", "15"))

    def validate(self):
        if self.mode not in ("paper", "signal", "live"):
            raise ValueError("MODE must be 'paper', 'signal' or 'live'")
        if self.feed not in ("angel", "demo"):
            raise ValueError("FEED must be 'angel' or 'demo'")
        if self.mode == "live":
            if self.live_confirm != "YES":
                raise ValueError("Live trading needs LIVE_CONFIRM=YES in .env (deliberate opt-in).")
            if self.feed != "angel":
                raise ValueError("Live trading needs FEED=angel.")
        if self.feed == "angel":
            missing = [n for n, v in [("ANGEL_API_KEY", self.angel_api_key),
                                      ("ANGEL_CLIENT_CODE", self.angel_client_code),
                                      ("ANGEL_PIN", self.angel_pin),
                                      ("ANGEL_TOTP_SECRET", self.angel_totp_secret)] if not v]
            if missing:
                raise ValueError(f"Missing in .env: {', '.join(missing)}")
        return self
