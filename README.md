# algo-trading-bot

## Nifty 50 options bot (Angel One SmartAPI) + phone control via Telegram

Intraday **option buying** bot for NIFTY 50 (ATM CE / PE). Paper trading by default.

### Strategy (5-minute Nifty candles)
- **Opening range** = high/low of 09:15–09:30.
- **BUY CE** when a candle closes above the range high, EMA 9 > EMA 21, RSI 50–75.
- **BUY PE** when a candle closes below the range low, EMA 9 < EMA 21, RSI 25–50.
- Contract: ATM strike (configurable OTM offset), nearest weekly expiry, skips expiry day by default.
  Lot size comes from Angel One's scrip master.

### Risk rules
| Rule | Default |
|---|---|
| Stop-loss on premium | 25% |
| Target on premium | 50% |
| Move stop to cost | after +25% |
| Exit if Nifty closes back through EMA 21 | yes |
| Max loss per trade | 2% of capital (sizes lots; skips trade if 1 lot is too risky) |
| Max lots | 1 |
| Max trades/day | 3 |
| Daily loss limit | 3% of capital |
| New entries | 09:30–14:30 only |
| Auto square-off | 15:15 |

### Telegram commands (from your phone)
`/status` `/pause` `/resume` `/exit` (square off now) `/kill` (square off + stop) `/help`.
Only your `TELEGRAM_CHAT_ID` is obeyed; every trade is pushed to your phone.

### Setup
```bash
pip install -r requirements.txt
cp .env.example .env      # fill in keys; never commit .env
```

1. **Try it with no account** (synthetic market, paper trades): `FEED=demo`
   ```bash
   python -m nifty_options.bot
   ```
2. **Paper trade on real data**: set `FEED=angel` and the four `ANGEL_*` values
   (SmartAPI app + TOTP enabled in Angel One). Orders are simulated.
3. **Live** (only after weeks of paper results): `MODE=live`, `LIVE_CONFIRM=YES`.

Telegram: create a bot with @BotFather → `TELEGRAM_BOT_TOKEN`; get your id from @userinfobot → `TELEGRAM_CHAT_ID`.

### Important
- SEBI's retail algo framework requires API trading through your broker with a registered **static IP**
  and broker-approved setup for live orders. Check Angel One's current requirements before `MODE=live`.
- Stops are managed by the bot polling LTP (every 15 s), not by an exchange stop order. If the bot or
  internet goes down, the position stays open: watch it in the Angel One app.
- The demo option-price model is crude (delta 0.5). Demo P&L means nothing about real performance.
- Options buying loses money for most retail traders. This is educational software, not advice.

### Tests
```bash
python -m pytest -q
```
