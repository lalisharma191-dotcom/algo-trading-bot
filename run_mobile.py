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
    for d in cands:
        if os.path.isfile(os.path.join(d, "nifty_options", "bot.py")):
            return d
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


settings = _find_settings()
if settings:
    print("Settings file:", settings)
else:
    settings = os.path.join(HERE, "settings.example.txt")
    print("settings.txt not found -> using settings.example.txt (DEMO mode)")
load_dotenv(settings, override=True)
print("MODE =", os.getenv("MODE"), "| FEED =", os.getenv("FEED"),
      "| Angel keys filled:", all(os.getenv(k) for k in
                                  ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET")))
os.environ.setdefault("DEMO_SPEED", "0.05")

from nifty_options.bot import main  # noqa: E402

main()
