"""Keeps the bot up to date: on start it asks one web page for the newest version number and, if there is a newer
one, downloads the bot's files (FILES and ASSETS below), checks them, and swaps them in (the old ones are kept in
the 'backup' folder). Your config.json is never touched. Nothing happens when no address is set or the internet is down.

The address is UPDATE_URL below (or "update_url" in config.json): the folder that holds version.txt and the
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
FILES = ["champions.py", "logic.py", "gui.py", "updater.py", "webui.py"]    # Python: must parse before it is installed
ASSETS = ["ui.html"]                                                        # the new window's page
EXTRAS = ["Launcher.cs", "icons/icon.ico"]   # (ChampionsBot.exe's source and icon: nice to have, never block an update)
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


def _checked(name, data):
    """The downloaded file if it looks right, else ValueError / SyntaxError."""
    if name.endswith(".py"):
        ast.parse(data.decode("utf-8"))              # must at least be valid Python
    elif name.endswith(".cs"):
        if b"static void Main" not in data:
            raise ValueError(f"{name} doesn't look right")
    elif name.endswith(".ico"):
        if not data.startswith(b"\x00\x00\x01\x00") or len(data) < 1000:
            raise ValueError(f"{name} doesn't look right")
    elif b"</html>" not in data[-200:] or len(data) < 2000:
        raise ValueError(f"{name} doesn't look right")
    return data


def extras(url, say=print):
    """EXTRAS, each on its own: fetched, checked and swapped in; a missing or broken one is skipped quietly."""
    got = []
    for name in EXTRAS:
        try:
            data = _checked(name, _get(url + "/" + name))
            dest = ROOT / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".new")
            tmp.write_bytes(data)
            os.replace(tmp, dest)
            got.append(name)
        except Exception:
            pass
    if got:
        say(f"Also updated: {', '.join(got)}.")
    return got


def _extras_same_version(say=print):
    """EXTRAS missing (an update made by an older updater that didn't know them): fetch them, quietly."""
    try:
        if json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("auto_update") is False:
            return
    except (OSError, ValueError):
        pass
    url = base_url()
    try:
        if url and int(_get(url + "/version.txt").decode("utf-8").strip()) == local_version():
            extras(url, say)
    except Exception:
        pass


def repair(say=print):
    """Fetches files of THIS version that are missing in the folder (an update from a version whose updater didn't
    know them yet). True if something was fetched. Never raises; does nothing when a newer version is out (the normal
    update brings everything then) or when updates are off."""
    missing = [n for n in FILES + ASSETS if not (ROOT / n).exists()]
    if not missing:
        if any(not (ROOT / n).exists() for n in EXTRAS):
            _extras_same_version(say)
        return False
    try:
        if json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("auto_update") is False:
            return False
    except (OSError, ValueError):
        pass
    url = base_url()
    if not url:
        return False
    try:
        if int(_get(url + "/version.txt").decode("utf-8").strip()) != local_version():
            return False
        new = {name: _checked(name, _get(url + "/" + name)) for name in missing}
        for name, data in new.items():
            tmp = ROOT / (name + ".new")
            tmp.write_bytes(data)
            os.replace(tmp, ROOT / name)
    except Exception as exc:
        say(f"Couldn't fetch {', '.join(missing)} ({type(exc).__name__}).")
        return False
    say(f"Fetched: {', '.join(missing)}.")
    return True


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
        say(f"Macro is up to date (version {have}).")
        return False
    say(f"New version {remote} found (you have {have}): downloading...")
    try:
        new = {}
        for name in FILES + ASSETS:
            new[name] = _checked(name, _get(url + "/" + name))
        if b"def main" not in new["champions.py"] or b"DEFAULT_CONFIG" not in new["logic.py"]:
            raise ValueError("downloaded files don't look right")
    except Exception as exc:
        say(f"Update not installed ({type(exc).__name__}: {exc}). Carrying on with the current version.")
        return False
    backup = ROOT / "backup" / f"v{have}"
    try:
        backup.mkdir(parents=True, exist_ok=True)
        for name in FILES + ASSETS:
            if (ROOT / name).exists():
                shutil.copy2(ROOT / name, backup / name)
        for name, data in new.items():
            tmp = ROOT / (name + ".new")
            tmp.write_bytes(data)
            os.replace(tmp, ROOT / name)
        VERSION_FILE.write_text(str(remote), encoding="utf-8")
        extras(url, say)
    except Exception as exc:
        say(f"Update failed while installing ({exc}): putting the old files back.")
        for name in FILES + ASSETS:
            if (backup / name).exists():
                shutil.copy2(backup / name, ROOT / name)
        return False
    say(f"Updated to version {remote}. Restarting the macro...")
    return True
