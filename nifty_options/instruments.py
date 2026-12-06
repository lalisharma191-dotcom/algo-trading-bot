"""Option contract selection from Angel One's public scrip master."""
from dataclasses import dataclass
from datetime import date, datetime
from typing import List, Optional

import requests

SCRIP_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"


@dataclass
class OptionContract:
    symbol: str
    token: str
    strike: float
    side: str       # CE / PE
    expiry: date
    lot_size: int


def atm_strike(spot: float, step: int) -> int:
    return int(round(spot / step) * step)


def pick_strike(spot: float, side: str, step: int, offset: int = 0) -> int:
    """offset > 0 moves out of the money (higher for CE, lower for PE)."""
    atm = atm_strike(spot, step)
    return atm + offset * step if side == "CE" else atm - offset * step


def load_scrip_master() -> List[dict]:
    resp = requests.get(SCRIP_MASTER_URL, timeout=60)
    resp.raise_for_status()
    return resp.json()


def parse_options(rows: List[dict], underlying: str) -> List[OptionContract]:
    out = []
    for r in rows:
        if r.get("exch_seg") != "NFO" or r.get("instrumenttype") != "OPTIDX" or r.get("name") != underlying:
            continue
        sym = r["symbol"]
        side = sym[-2:]
        if side not in ("CE", "PE"):
            continue
        out.append(OptionContract(
            symbol=sym,
            token=str(r["token"]),
            strike=float(r["strike"]) / 100.0,  # scrip master stores strike x100
            side=side,
            expiry=datetime.strptime(r["expiry"], "%d%b%Y").date(),
            lot_size=int(float(r["lotsize"])),
        ))
    return out


def choose_expiry(contracts: List[OptionContract], today: date, avoid_expiry_day: bool) -> Optional[date]:
    expiries = sorted({c.expiry for c in contracts if c.expiry >= today})
    if avoid_expiry_day and expiries and expiries[0] == today:
        expiries = expiries[1:]
    return expiries[0] if expiries else None


def find_contract(contracts: List[OptionContract], spot: float, side: str, today: date, cfg) -> Optional[OptionContract]:
    expiry = choose_expiry(contracts, today, cfg.avoid_expiry_day)
    if expiry is None:
        return None
    strike = pick_strike(spot, side, cfg.strike_step, cfg.strike_offset)
    for c in contracts:
        if c.expiry == expiry and c.side == side and abs(c.strike - strike) < 1e-6:
            return c
    return None
