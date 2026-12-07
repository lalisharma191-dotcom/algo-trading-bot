"""Control the bot from your phone via Telegram. Only TELEGRAM_CHAT_ID is obeyed."""
import logging
import platform
import subprocess
import threading
import time

import requests

log = logging.getLogger("telegram")

HELP = ("/status - position, P&L, trades\n"
        "/pause - stop new entries\n"
        "/resume - allow new entries\n"
        "/exit - square off open position now\n"
        "/kill - square off and stop the bot\n"
        "/help - this list")


def local_alert(text: str):
    """Alert on the device running the bot (used for trade signals, with or without Telegram)."""
    title, _, body = text.partition("\n")
    print("\n" + "=" * 40 + "\n" + text + "\n" + "=" * 40 + "\a", flush=True)
    try:
        if platform.system() == "Darwin":  # Mac: notification banner + spoken alert
            msg = body.replace('"', "'")[:200]
            subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "{title}" sound name "Glass"'],
                           timeout=5, check=False)
            subprocess.Popen(["say", title.replace("SIGNAL:", "Signal")])
            return
        import os
        if "ANDROID_ROOT" in os.environ:  # Pydroid terminal: no notification API, banner above is the alert
            return
        from plyer import notification  # Windows / Linux desktop, if installed
        notification.notify(title=title, message=body[:250], timeout=30)
    except Exception as e:  # alerts must never crash the bot
        log.debug("local alert unavailable: %s", e)


class Notifier:
    """Prints always; trade/signal messages also pop a local alert; sends to Telegram when configured."""

    ALERT_PREFIXES = ("SIGNAL", "[PAPER] BUY", "[PAPER] SELL", "[LIVE]", "ERROR")

    def __init__(self, token: str = "", chat_id: str = "", local: bool = True):
        self.token, self.chat_id = token, str(chat_id)
        self.enabled = bool(token and chat_id)
        self.local = local

    def send(self, text: str):
        log.info(text.replace("\n", " | "))
        if self.local and text.startswith(self.ALERT_PREFIXES):
            local_alert(text)
        if not self.enabled:
            return
        try:
            requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                          json={"chat_id": self.chat_id, "text": text}, timeout=10)
        except requests.RequestException as e:
            log.warning("Telegram send failed: %s", e)


class TelegramControl(threading.Thread):
    def __init__(self, notifier: Notifier, bot):
        super().__init__(daemon=True)
        self.n, self.bot, self.offset = notifier, bot, None

    def handle(self, chat_id: str, text: str):
        if str(chat_id) != self.n.chat_id:
            log.warning("Ignored message from unknown chat %s", chat_id)
            return
        cmd = text.strip().split()[0].split("@")[0].lower() if text.strip() else ""
        actions = {
            "/status": self.bot.status_text,
            "/pause": self.bot.pause,
            "/resume": self.bot.resume,
            "/exit": self.bot.request_exit,
            "/kill": self.bot.kill,
            "/help": lambda: HELP,
            "/start": lambda: HELP,
        }
        reply = actions.get(cmd, lambda: "Unknown command.\n" + HELP)()
        self.n.send(reply)

    def run(self):
        url = f"https://api.telegram.org/bot{self.n.token}/getUpdates"
        while True:
            try:
                r = requests.get(url, params={"timeout": 30, "offset": self.offset}, timeout=40).json()
                for u in r.get("result", []):
                    self.offset = u["update_id"] + 1
                    msg = u.get("message") or {}
                    if "text" in msg:
                        self.handle(msg["chat"]["id"], msg["text"])
            except Exception as e:  # keep polling no matter what
                log.warning("Telegram poll error: %s", e)
                time.sleep(5)
