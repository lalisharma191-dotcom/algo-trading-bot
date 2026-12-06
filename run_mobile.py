"""Pydroid 3 / phone launcher: open this file and press Run.

Settings are read from settings.txt (same folder). Copy settings.example.txt to settings.txt first.
"""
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
    valid = []
    for d in cands:
        if os.path.isfile(os.path.join(d, "nifty_options", "bot.py")) and d not in valid:
            valid.append(d)
    if valid:
        # The folder of the file actually being run wins; otherwise prefer the copy whose keys are
        # filled in, then the one with settings.txt, then the most recently changed.
        if valid[0] in cands[:2]:
            return valid[0]

        def rank(d):
            keys = os.path.join(d, "my_keys.py")
            filled = 0
            if os.path.isfile(keys):
                txt = open(keys, errors="ignore").read()
                filled = sum(1 for k in ("ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_API_KEY", "ANGEL_TOTP_SECRET")
                             if f'{k} = ""' not in txt and k in txt)
            has_settings = os.path.isfile(os.path.join(d, "settings.txt"))
            mtime = max((os.path.getmtime(os.path.join(d, f)) for f in ("my_keys.py", "settings.txt", "run_mobile.py")
                         if os.path.isfile(os.path.join(d, f))), default=0)
            return (filled, has_settings, mtime)

        best = max(valid, key=rank)
        if len(valid) > 1:
            print("Bot ke", len(valid), "folder mile; ye use ho raha hai (keys wala):")
        return best
    sys.exit("Could not find the 'nifty_options' folder. Keep run_mobile.py inside the extracted "
             "algo-trading-bot folder (e.g. Download/algo-trading-bot-...).")


START_CWD = os.getcwd()
HERE = _find_project_dir()
os.chdir(HERE)
sys.path.insert(0, HERE)
print("Project folder:", HERE)

from dotenv import load_dotenv  # noqa: E402

def _find_settings():
    """Look for settings.txt in the project folder and other places Pydroid may have saved it."""
    folders = [HERE, os.path.dirname(HERE), START_CWD, os.path.expanduser("~"),
               "/storage/emulated/0/Download", "/storage/emulated/0/Documents", "/storage/emulated/0",
               "/sdcard/Download", "/sdcard"]
    names = ["settings.txt", "settings.txt.txt", "settings", "Settings.txt"]
    for folder in folders:
        for name in names:
            p = os.path.join(folder, name)
            if os.path.isfile(p):
                return p
    return None


def _ask(prompt, default=""):
    try:
        val = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    except EOFError:
        return default
    return (val or default).replace(" ", "")


def _setup_wizard():
    """Ask for keys on screen and write settings.txt, so nothing has to be edited by hand."""
    print("\n=== AmanBot setup ===\n(Paste na ho to: Stop karein, my_keys.py kholkar keys wahan bharein.)")
    if _ask("Angel One keys abhi bharne hain? (y = haan, n = demo chalao)", "y").lower() != "y":
        return None
    values = {
        "BOT_NAME": "AmanBot",
        "MODE": "signal",
        "FEED": "angel",
        "LOCAL_ALERTS": "true",
        "ANGEL_CLIENT_CODE": _ask("Client ID (jaise A123456)").upper(),
        "ANGEL_PIN": _ask("Login PIN"),
        "ANGEL_API_KEY": _ask("SmartAPI API Key"),
        "ANGEL_TOTP_SECRET": _ask("TOTP secret (QR ke neeche wala code)").upper(),
        "CAPITAL": _ask("Trading capital in Rs (sirf number)", "100000").replace(",", ""),
        "MAX_LOTS": "1",
    }
    missing = [k for k, v in values.items() if not v]
    if missing:
        print("Ye khaali reh gaye:", ", ".join(missing), "-> setup cancel. Dobara Run karein.")
        sys.exit(1)
    text = "".join(f"{k}={v}\n" for k, v in values.items())
    for folder in (HERE, "/storage/emulated/0/Download", os.path.expanduser("~")):
        path = os.path.join(folder, "settings.txt")
        try:
            with open(path, "w") as f:
                f.write(text)
            print("Saved:", path, "(ye file kisi ko mat bhejna)")
            return path
        except OSError:
            continue
    print("settings.txt save nahi ho payi (storage permission check karein).")
    sys.exit(1)


def _load_my_keys():
    """Keys typed into my_keys.py (easiest to edit/paste in Pydroid's editor). Returns True if complete."""
    path = os.path.join(HERE, "my_keys.py")
    if not os.path.isfile(path):
        return False
    ns = {}
    try:
        exec(open(path).read(), ns)
    except Exception as e:
        print("my_keys.py mein galti hai (quotes check karein):", e)
        return False
    keys = ("ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_API_KEY", "ANGEL_TOTP_SECRET")
    vals = {k: str(ns.get(k, "")).strip().replace(" ", "") for k in keys}
    if not all(vals.values()):
        if any(vals.values()):
            print("my_keys.py adhoori hai. Khaali:", ", ".join(k for k, v in vals.items() if not v))
        return False
    vals["ANGEL_CLIENT_CODE"] = vals["ANGEL_CLIENT_CODE"].upper()
    vals["ANGEL_TOTP_SECRET"] = vals["ANGEL_TOTP_SECRET"].upper()
    os.environ.update(vals)
    os.environ["CAPITAL"] = str(ns.get("CAPITAL", "100000")).replace(",", "").strip() or "100000"
    os.environ["MODE"] = str(ns.get("MODE", "signal")).strip().lower() or "signal"
    os.environ.setdefault("FEED", "angel")
    os.environ.setdefault("BOT_NAME", "AmanBot")
    os.environ["FEED"] = "angel"
    print("Keys loaded from my_keys.py")
    return True


settings = _find_settings()
if not settings and _load_my_keys():
    settings = "my_keys.py"
if not settings:
    settings = _setup_wizard()
if settings == "my_keys.py":
    pass
elif settings:
    print("Settings file:", settings)
else:
    settings = os.path.join(HERE, "settings.example.txt")
    print("settings.txt not found -> using settings.example.txt (DEMO mode)")
if settings != "my_keys.py":
    load_dotenv(settings, override=True)
print("MODE =", os.getenv("MODE"), "| FEED =", os.getenv("FEED"),
      "| Angel keys filled:", all(os.getenv(k) for k in
                                  ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET")))
os.environ.setdefault("DEMO_SPEED", "0.05")

from nifty_options.bot import main  # noqa: E402

try:
    main()
except ModuleNotFoundError as e:
    pkg = {"SmartApi": "smartapi-python", "pyotp": "pyotp", "logzero": "logzero",
           "websocket": "websocket-client", "dotenv": "python-dotenv"}.get(e.name, e.name)
    print(f"\nPackage missing: {e.name}\nPydroid -> menu -> Pip -> install: {pkg}\nPhir dobara Run karein.")
except OSError as e:  # includes requests' ConnectionError / ProxyError
    print(f"\nInternet / Angel One server se connect nahi hua: {type(e).__name__}\n"
          "WiFi/data check karein aur dobara Run karein.")
except RuntimeError as e:
    print(f"\n{e}\nClient ID / PIN / API key / TOTP secret check karein. Galat ho to settings.txt delete "
          f"karke dobara Run karein, setup phir se poochega.")
