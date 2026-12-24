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
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UPDATE_URL = "https://raw.githubusercontent.com/janette16/champions-bot/main"  # the GitHub repo (files at its top level)
FILES = ["champions.py", "logic.py", "gui.py", "updater.py", "webui.py"]    # Python: must parse before it is installed
ASSETS = ["ui.html"]                                                        # the new window's page
EXTRAS = ["Launcher.cs", "icons/icon.ico"]   # (ChampionsBot.exe's source and icon: nice to have, never block an update)
VERSION_FILE = ROOT / "version.txt"
NOTE_ENV = "CHAMPIONS_UPDATE_NOTE"   # v32: what the update check did at this start, for the log and the window (see note)


def _note(state, text):
    """Keep what the check did ("ok" / "bad" / "off", one line). It goes in the environment so the macro started
    after an update (a new process) has it too."""
    try:
        os.environ[NOTE_ENV] = json.dumps([state, text])
    except Exception:
        pass


def note():
    """(state, text) of this start's update check, or None when none ran (or it was an older updater's)."""
    try:
        state, text = json.loads(os.environ.get(NOTE_ENV, ""))
        return (state, text) if state in ("ok", "bad", "off") and isinstance(text, str) else None
    except Exception:
        return None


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


# v41 (a member, Dec 10: "version 40 couldn't be installed (PermissionError): still on version 39", his macro in an
# ordinary folder in Downloads; it went through after he restarted the PC). Windows refuses to write or swap a file
# while something else holds it: an antivirus looking at the fresh download, a copy of the macro that is still
# closing. That usually lasts a moment, so each file is tried again for up to BUSY_FOR seconds before the update is
# given up, and the message then says what worked for him.
BUSY_FOR = 6.0


def _busy(do):
    """do(), tried again while Windows says "access denied / in use" (PermissionError), for up to BUSY_FOR seconds."""
    until, rest = time.monotonic() + BUSY_FOR, 0.25
    while True:
        try:
            return do()
        except PermissionError:
            if time.monotonic() >= until:
                raise
            time.sleep(rest)
            rest = min(1.0, rest * 2)


def _checked(name, data):
    """The downloaded file if it looks right, else ValueError / SyntaxError."""
    if name.endswith(".py"):
        ast.parse(data.decode("utf-8"))              # must at least be valid Python
        if name == "seven_paths.py" and b"def failed(" not in data:
            raise ValueError(f"{name} doesn't look right")          # (cut short: its last function is missing)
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


GAME_FILES = ["gamehub.py", "game_catalog.py", "hub_runtime.py", "seven_paths.py"]

def package_files(gui=None):
    if gui is None:
        try:gui=(ROOT/"gui.py").read_bytes()
        except OSError:gui=b""
    return FILES + ASSETS + (GAME_FILES if b"gamehub.supervise(" in gui else [])


def repair(say=print):
    """Fetches files of THIS version that are missing in the folder (an update from a version whose updater didn't
    know them yet). True if something was fetched. Never raises; does nothing when a newer version is out (the normal
    update brings everything then) or when updates are off."""
    missing = [n for n in package_files() if not (ROOT / n).exists()]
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
            _busy(lambda t=tmp, d=data: t.write_bytes(d))
            _busy(lambda t=tmp, n=name: os.replace(t, ROOT / n))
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
            _note("off", "updates are off in this folder")
            return False
    except (OSError, ValueError):
        pass
    url = base_url()
    if not url:
        return False
    have = local_version()
    remote = None
    for attempt in (1, 2):      # (v32: a second try a moment later: one failed connection isn't "no update")
        try:
            remote = int(_get(url + "/version.txt").decode("utf-8").strip())
            break
        except Exception as exc:  # no internet, wrong address, bad file: just carry on with what we have
            if attempt == 1:
                try:
                    import time
                    time.sleep(2)
                except Exception:
                    pass
                continue
            say(f"Update check skipped ({type(exc).__name__}).")
            _note("bad", f"couldn't check for a new version ({type(exc).__name__}): this is version {have} and may be "
                         "old. If it stays like this, open run_gui.bat in the macro folder once.")
            return False
    if remote <= have:
        say(f"Macro is up to date (version {have}).")
        _note("ok", f"up to date (version {have})")
        return False
    say(f"New version {remote} found (you have {have}): downloading...")
    try:
        new = {}
        for name in FILES + ASSETS:
            new[name] = _checked(name, _get(url + "/" + name))
        for name in package_files(new["gui.py"]):
            if name not in new:
                new[name] = _checked(name, _get(url + "/" + name))
        if b"def main" not in new["champions.py"] or b"DEFAULT_CONFIG" not in new["logic.py"]:
            raise ValueError("downloaded files don't look right")
    except Exception as exc:
        say(f"Update not installed ({type(exc).__name__}: {exc}). Carrying on with the current version.")
        _note("bad", f"version {remote} is out but couldn't be downloaded ({type(exc).__name__}): still on version "
                     f"{have}. Open run_gui.bat in the macro folder once.")
        return False
    backup = ROOT / "backup" / f"v{have}"
    try:
        backup.mkdir(parents=True, exist_ok=True)
        for name in new:
            if (ROOT / name).exists():
                _busy(lambda n=name: shutil.copy2(ROOT / n, backup / n))
        for name, data in new.items():
            tmp = ROOT / (name + ".new")
            _busy(lambda t=tmp, d=data: t.write_bytes(d))
            _busy(lambda t=tmp, n=name: os.replace(t, ROOT / n))
        _busy(lambda: VERSION_FILE.write_text(str(remote), encoding="utf-8"))
        extras(url, say)
    except Exception as exc:
        say(f"Update failed while installing ({exc}): putting the old files back.")
        left = []
        for name in new:
            try:
                if (backup / name).exists():
                    _busy(lambda n=name: shutil.copy2(backup / n, ROOT / n))
                tmp = ROOT / (name + ".new")
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                left.append(name)       # (v41: one file that can't be put back no longer stops the others)
        if isinstance(exc, PermissionError):
            _note("bad", f"version {remote} couldn't be installed: Windows wouldn't let the macro save its files "
                         f"(something else on this PC was holding them). Still on version {have}. Close the macro, "
                         "restart your PC and open the macro again: that clears it. If it says this again after a "
                         "restart, the macro folder is in a place Windows protects: move the whole folder to Downloads.")
        else:
            _note("bad", f"version {remote} couldn't be installed ({type(exc).__name__}): still on version {have}. Is the "
                         "macro folder unzipped and not in a protected place?")
        if left:
            say(f"Couldn't put back: {', '.join(left)}.")
        return False
    say(f"Updated to version {remote}. Restarting the macro...")
    _note("ok", f"updated from version {have} to {remote}")
    return True
