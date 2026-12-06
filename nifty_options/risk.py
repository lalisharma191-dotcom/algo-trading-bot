"""Position sizing, stop-loss / target / breakeven, daily limits. Knows nothing about brokers."""
import math
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional, Tuple

from .instruments import OptionContract


@dataclass
class Position:
    contract: OptionContract
    qty: int
    entry: float
    stop: float
    target: float
    opened_at: datetime
    breakeven_moved: bool = False

    def pnl(self, ltp: float) -> float:
        return (ltp - self.entry) * self.qty


class RiskManager:
    def __init__(self, cfg):
        self.cfg = cfg
        self.day: Optional[date] = None
        self.realized = 0.0
        self.trades_today = 0

    def new_day_if_needed(self, now: datetime):
        if self.day != now.date():
            self.day = now.date()
            self.realized = 0.0
            self.trades_today = 0

    def daily_loss_limit(self) -> float:
        return self.cfg.capital * self.cfg.max_daily_loss_pct

    def can_enter(self, now: datetime) -> Tuple[bool, str]:
        t = now.time()
        if not (self.cfg.entry_start <= t <= self.cfg.entry_end):
            return False, "outside entry window"
        if self.trades_today >= self.cfg.max_trades_per_day:
            return False, "max trades for today reached"
        if self.realized <= -self.daily_loss_limit():
            return False, "daily loss limit hit"
        return True, ""

    def quantity(self, premium: float, lot_size: int) -> int:
        """Lots so that hitting the stop loses at most capital * risk_per_trade."""
        risk_per_lot = premium * self.cfg.sl_pct * lot_size
        if risk_per_lot <= 0:
            return 0
        lots = math.floor(self.cfg.capital * self.cfg.risk_per_trade / risk_per_lot)
        lots = min(lots, self.cfg.max_lots)
        # never spend more premium than the capital
        lots = min(lots, math.floor(self.cfg.capital / (premium * lot_size)))
        return max(lots, 0) * lot_size

    def open(self, contract: OptionContract, qty: int, premium: float, now: datetime) -> Position:
        self.trades_today += 1
        return Position(contract, qty, premium,
                        stop=round(premium * (1 - self.cfg.sl_pct), 2),
                        target=round(premium * (1 + self.cfg.target_pct), 2),
                        opened_at=now)

    def check_exit(self, pos: Position, ltp: float, now: datetime) -> Optional[str]:
        if now.time() >= self.cfg.square_off:
            return "Time square-off"
        if ltp >= pos.target:
            return "Target hit"
        if ltp <= pos.stop:
            return "Breakeven stop" if pos.breakeven_moved else "Stop-loss hit"
        if not pos.breakeven_moved and ltp >= pos.entry * (1 + self.cfg.breakeven_at_pct):
            pos.stop = pos.entry
            pos.breakeven_moved = True
        return None

    def close(self, pos: Position, exit_price: float) -> float:
        pnl = pos.pnl(exit_price)
        self.realized += pnl
        return pnl
