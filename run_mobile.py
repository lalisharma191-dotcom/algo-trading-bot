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


HERE = _find_project_dir()
os.chdir(HERE)
sys.path.insert(0, HERE)
print("Project folder:", HERE)

from dotenv import load_dotenv  # noqa: E402

settings = os.path.join(HERE, "settings.txt")
if not os.path.exists(settings):
    settings = os.path.join(HERE, "settings.example.txt")
    print("settings.txt not found -> using settings.example.txt (DEMO mode)")
load_dotenv(settings, override=True)
os.environ.setdefault("DEMO_SPEED", "0.05")

from nifty_options.bot import main  # noqa: E402

main()
