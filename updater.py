"""Keeps the bot up to date: on start it asks one web page for the newest version number and, if there is a newer
one, downloads champions.py, logic.py and updater.py itself, checks them, and swaps them in (the old ones are kept in
the 'backup' folder). Your config.json is never touched. Nothing happens when no address is set or the internet is down.

The address is UPDATE_URL below (or "update_url" in config.json): the folder that holds version.txt and the three
files, for example  https://raw.githubusercontent.com/NAME/REPO/main
"""
import ast
import json
import os
import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UPDATE_URL = "https://raw.githubusercontent.com/janette16/champions-bot/main"  # the GitHub repo (files at its top level)
FILES = ["champions.py", "logic.py", "gui.py", "updater.py"]
VERSION_FILE = ROOT / "version.txt"


def local_version():
    try:
        return int(VERSION_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def base_url():
    url = UPDATE_URL
    try:
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        url = cfg.get("update_url", url) or url
    except (OSError, ValueError):
        pass
    return url.strip().rstrip("/")


def _get(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "champions-bot", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def check(say=print):
    """True if new files were installed (the caller then starts the new version). Never raises."""
    try:  # a test folder: "auto_update": false in config.json, so your own experiments never get replaced
        if json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("auto_update") is False:
            say("Updates are off in this folder (test folder).")
            return False
    except (OSError, ValueError):
        pass
    url = base_url()
    if not url:
        return False
    try:
        remote = int(_get(url + "/version.txt").decode("utf-8").strip())
    except Exception as exc:  # no internet, wrong address, bad file: just carry on with what we have
        say(f"Update check skipped ({type(exc).__name__}).")
        return False
    have = local_version()
    if remote <= have:
        say(f"Bot is up to date (version {have}).")
        return False
    say(f"New version {remote} found (you have {have}): downloading...")
    try:
        new = {}
        for name in FILES:
            data = _get(url + "/" + name)
            ast.parse(data.decode("utf-8"))          # must at least be valid Python
            new[name] = data
        if b"def main" not in new["champions.py"] or b"DEFAULT_CONFIG" not in new["logic.py"]:
            raise ValueError("downloaded files don't look right")
    except Exception as exc:
        say(f"Update not installed ({type(exc).__name__}: {exc}). Carrying on with the current version.")
        return False
    backup = ROOT / "backup" / f"v{have}"
    try:
        backup.mkdir(parents=True, exist_ok=True)
        for name in FILES:
            if (ROOT / name).exists():
                shutil.copy2(ROOT / name, backup / name)
        for name, data in new.items():
            tmp = ROOT / (name + ".new")
            tmp.write_bytes(data)
            os.replace(tmp, ROOT / name)
        VERSION_FILE.write_text(str(remote), encoding="utf-8")
    except Exception as exc:
        say(f"Update failed while installing ({exc}): putting the old files back.")
        for name in FILES:
            if (backup / name).exists():
                shutil.copy2(backup / name, ROOT / name)
        return False
    say(f"Updated to version {remote}. Restarting the bot...")
    return True
