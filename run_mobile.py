"""Pydroid 3 / phone launcher: open this file and press Run.

Settings are read from settings.txt (same folder). Copy settings.example.txt to settings.txt first.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

from dotenv import load_dotenv  # noqa: E402

settings = os.path.join(HERE, "settings.txt")
if not os.path.exists(settings):
    settings = os.path.join(HERE, "settings.example.txt")
    print("settings.txt not found -> using settings.example.txt (DEMO mode)")
load_dotenv(settings, override=True)
os.environ.setdefault("DEMO_SPEED", "0.05")

from nifty_options.bot import main  # noqa: E402

main()
