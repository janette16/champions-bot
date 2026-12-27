"""Per-game files and exclusive keyboard ownership. No game imports here."""
from pathlib import Path
import time
import os
import sys
import threading

def paths(root, key):
    if not key.isascii() or not key.isidentifier() or key.lower()!=key:
        raise ValueError("Unknown game")
    base=Path(root).resolve()
    direct=base/key
    if direct.resolve()!=direct:raise ValueError('Shared game folder')
    return direct

class Profile:
    def __init__(self,root,key):
        self.base=paths(root,key)
    def file(self,kind,name=None):
        if kind not in ('settings','stats','hotkeys','pictures','paths','logs','screens'):
            raise ValueError('Unknown data type')
        group=kind in ('logs','paths','pictures','screens')
        if group!=(name is not None):raise ValueError('File name required only for grouped data.')
        if group:
            if (not isinstance(name,str) or not name or len(name)>120 or name.startswith('.') or
                any(x not in '_.-' and not x.isalnum() for x in name) or name.endswith('.') or Path(name).is_reserved()):
                raise ValueError('Invalid file name.')
            p=self.base/kind/name
        else:p=self.base/(kind+'.json')
        if p.resolve()!=p:raise ValueError('Unexpected file location')
        p.parent.mkdir(exist_ok=True,parents=True)
        return p

class Keys:
    def __init__(self,game,owner):
        self.game=game
        self.owner=owner
        self._map={}
        self._lock=threading.RLock()
        self._open=True
    def bind(self,key,handler):
        with self._lock:
            if not self._open or key in self._map or not callable(handler):
                raise ValueError('Key unavailable')
            self._map[key]=handler
    def send(self,key):
        with self._lock:
            if not self._open or self.game!=self.owner() or key not in self._map:return False
            self._map[key]()
            return True
    def close(self):
        with self._lock:
            self._open=False
            self._map.clear()

# A surviving child keeps the same named app mutex open if its parent exits first.
# No hotkeys exist in the supervisor. The child never starts if the parent lock is gone.
_guard=None
def retain(parent):
    global _guard
    if sys.platform!='win32' or not parent or _guard:return True
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenMutexW.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.LPCWSTR]
    kernel.OpenMutexW.restype=wintypes.HANDLE
    _guard=kernel.OpenMutexW(0x00100000,False,r'Local\XinRosaMacroRunning')
    return bool(_guard)

def occupied(name=r'Local\XinRosaMacroRunning'):
    if os.name!='nt':return False
    import ctypes
    from ctypes import wintypes
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.OpenMutexW.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.LPCWSTR]
    api.OpenMutexW.restype=wintypes.HANDLE
    api.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=api.OpenMutexW(0x00100000,False,name)
    if handle:
        api.CloseHandle(handle)
        return True
    return ctypes.get_last_error()!=2


# --- v85: open the macro from Discord while it is closed -------------------------------------------------------------
# (XinRosa, Dec 27: "Opening the macro from Discord when it's closed: yes please".) A small program of its own, started by the
# macro and by Windows (the user's own start list, only while "Open from Discord" is switched on). While the macro runs it sleeps.
# While the macro is closed it holds the bot's connection: the panel then says so and has one button, Open. It presses no key, reads
# no screen, changes no setting. The bot token is read from config.json, goes to Discord only and is never written anywhere.
OPENER_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
OPENER_NAME = "XinRosa Macro (open from Discord)"
OPENER_LOCK = r"Local\XinRosaMacroOpener"
OPENER_API = "https://discord.com/api/v10"
OPENER_GATE = "wss://gateway.discord.gg/?v=10&encoding=json"
OPENER_GRACE = 6.0          # seconds without the macro until the panel says it is closed (an update or a restart takes less)
OPENER_WAIT = 150.0         # how long the macro may take to come up after Open (an update is downloaded first)


def opener_command(root):
    """The line that starts the helper: the same Python as the macro's, without a console window."""
    exe = Path(sys.executable)
    quiet = exe.with_name("pythonw.exe")
    return f'"{quiet if quiet.exists() else exe}" -W ignore "{Path(root).resolve() / "hub_runtime.py"}" --opener'


def opener_entry(*new):
    """The helper's line in Windows' start list of this user (Task Manager > Startup shows it): the line, or None. With a text it is
    written, with None it is taken out. OSError when Windows doesn't let us."""
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, OPENER_RUN, 0, winreg.KEY_READ | (winreg.KEY_WRITE if new else 0)) as key:
        try:
            if new and new[0] is None:
                winreg.DeleteValue(key, OPENER_NAME)
            elif new:
                winreg.SetValueEx(key, OPENER_NAME, 0, winreg.REG_SZ, new[0])
            return winreg.QueryValueEx(key, OPENER_NAME)[0]
        except FileNotFoundError:
            return None


def opener_spawn(command, folder):
    """Starts a program that lives on when this one ends."""
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CHAMPIONS_", "XR_"))}     # (what this start of the macro left there)
    quiet = dict(cwd=str(folder), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.name != "nt":
        return subprocess.Popen(command, **quiet)
    try:                                    # (no console window, a group of its own; out of its starter's job where Windows allows it)
        return subprocess.Popen(command, creationflags=0x09000200, **quiet)
    except OSError:
        return subprocess.Popen(command, creationflags=0x08000200, **quiet)


def opener_up():
    """Is a helper running?"""
    return occupied(OPENER_LOCK)


def opener_apply(root, on):
    """The macro's side (at its start, and when the switch is changed): Windows' start list and the helper made to match the switch.
    A helper that isn't wanted any more sees that in the start list within seconds and ends by itself. Returns "on" / "off"."""
    if os.name != "nt":
        return "off"
    mine, have = opener_command(root), opener_entry()
    if not on:
        if have == mine:
            opener_entry(None)
        return "off"
    if have != mine:
        opener_entry(mine)          # (another folder's helper ends then; this one waits for that)
    if have != mine or not opener_up():
        opener_spawn(mine, Path.home())
    return "on"


class OpenerClosed(Exception):
    """Discord closed the connection. code: its reason (1006: it just dropped)."""
    def __init__(self, code):
        super().__init__(f"closed ({code})")
        self.code = code


class OpenerLine:
    """The live connection to Discord: a small websocket client (RFC 6455), text both ways. The same as the macro's own."""

    def __init__(self, url, timeout=20):
        import base64, hashlib, socket, ssl
        from urllib.parse import urlsplit
        u = urlsplit(url)
        secure = u.scheme == "wss"
        port = u.port or (443 if secure else 80)
        raw = socket.create_connection((u.hostname, port), timeout=timeout)
        try:
            raw.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            if hasattr(socket, "SIO_KEEPALIVE_VALS"):
                raw.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 10000, 2000))
        except (OSError, ValueError, AttributeError):
            pass
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=u.hostname) if secure else raw
            self.buf, self.parts = bytearray(), []
            key = base64.b64encode(os.urandom(16)).decode()
            path = (u.path or "/") + ("?" + u.query if u.query else "")
            self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {u.hostname}" + ("" if port in (80, 443) else f":{port}")
                               + f"\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                               "Sec-WebSocket-Version: 13\r\nUser-Agent: XinRosaMacro\r\n\r\n").encode("ascii"))
            head = b""
            while b"\r\n\r\n" not in head:
                more = self.sock.recv(4096)
                if not more or len(head) > 65536:
                    raise OSError("no websocket answer")
                head += more
            head, rest = head.split(b"\r\n\r\n", 1)
            want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            lines = head.decode("latin-1").split("\r\n")
            got = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
            if lines[0].split()[1:2] != ["101"] or got.get("sec-websocket-accept") != want:
                raise OSError("the websocket was refused")
            self.buf += rest
            self.sock.settimeout(1.0)
        except BaseException:
            raw.close()
            raise

    def send(self, data, kind=1):
        data = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        n, mask = len(data), os.urandom(4)
        size = bytes([0x80 | n]) if n < 126 else b"\xfe" + n.to_bytes(2, "big") if n < 65536 else b"\xff" + n.to_bytes(8, "big")
        self.sock.sendall(bytes([0x80 | kind]) + size + mask + bytes(b ^ mask[i & 3] for i, b in enumerate(data)))

    def piece(self):
        """One whole piece out of what has arrived: (the last one of its message?, its kind, its data), or None."""
        b = self.buf
        if len(b) < 2:
            return None
        n, i = b[1] & 0x7F, 2
        if n > 125:
            wide = 2 if n == 126 else 8
            if len(b) < 2 + wide:
                return None
            n, i = int.from_bytes(b[2:2 + wide], "big"), 2 + wide
        if n > 32_000_000:
            raise OSError("a message is too big")
        if len(b) < i + n:
            return None
        got = bool(b[0] & 0x80), b[0] & 0x0F, bytes(b[i:i + n])
        del b[:i + n]
        return got

    def recv(self, timeout):
        """The next text, or None when none came in `timeout` seconds."""
        import socket, ssl
        end = time.monotonic() + timeout
        while True:
            got = self.piece()
            if got is None:
                if time.monotonic() >= end:
                    return None
                try:
                    more = self.sock.recv(65536)
                except (socket.timeout, TimeoutError, ssl.SSLWantReadError):
                    continue
                if not more:
                    raise OpenerClosed(1006)
                self.buf += more
                continue
            last, kind, data = got
            if kind == 8:
                raise OpenerClosed(int.from_bytes(data[:2], "big") if len(data) >= 2 else 1005)
            if kind == 9:
                self.send(data, 10)         # (a ping: answered)
            elif kind in (0, 1, 2):
                self.parts = self.parts + [data] if kind == 0 else [data]
                if last:
                    whole, self.parts = b"".join(self.parts), []
                    return whole.decode("utf-8", errors="replace")

    def close(self):
        try:
            self.send((1000).to_bytes(2, "big"), 8)
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


class Opener:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.mine = opener_command(self.root)
        self.code = self.look()
        self.line = None            # the live connection, and what it needs
        self.used, self.refused, self.session, self.seq = None, None, None, None
        self.again, self.fails, self.starts = 0.0, 0, []
        self.beat = self.beat_at = 0.0
        self.acked = True
        self.gone = self.since = self.opening = None
        self.seen, self.typed_at, self.deaf = None, 0.0, False     # (typed commands: the last message that was looked at)
        self.own = []               # messages of the helper's own, taken away when the macro is up
        self.last = ""
        self.missing = None
        self.cfg, self.cfg_at = None, None
        self.told = set()

    # -- small things --
    def look(self):
        try:
            at = (self.root / "hub_runtime.py").stat()
            return at.st_mtime_ns, at.st_size
        except OSError:
            return None

    def say(self, text):
        """A line in the macro's own log (the macro is closed when the helper has something to say)."""
        try:
            with open(self.root / "champions.log", "a", encoding="utf-8") as f:
                f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + "Open from Discord: " + text + "\n")
        except OSError:
            pass

    def version(self):
        try:
            return int((self.root / "version.txt").read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return ""

    def settings(self):
        """The macro's settings (read again only when the file has changed), or None: being written right now, or none yet."""
        import json
        try:
            path = self.root / "config.json"
            at = path.stat()
            at = at.st_mtime_ns, at.st_size
            if at != self.cfg_at or self.cfg is None:
                cfg = json.loads(path.read_text(encoding="utf-8-sig"))
                self.cfg, self.cfg_at = cfg if isinstance(cfg, dict) else {}, at
            return self.cfg
        except (OSError, ValueError, RecursionError):
            return None

    def setup(self):
        """(token, channel, owner), or None while Discord commands are off or not filled in."""
        cfg = self.settings()
        if cfg is None:
            return self.used
        token, chan, owner = (str(cfg.get(k) or "").strip() for k in ("discord_token", "discord_channel", "discord_owner"))
        ok = bool(cfg.get("discord_on")) and token.count(".") == 2 and len(token) >= 50 and chan.isdigit() and owner.isdigit()
        return (token, chan, owner) if ok else None

    def wanted(self):
        """False when the switch is off, another macro folder has taken over, or this folder is gone."""
        if not (self.root / "gui.py").exists():
            self.missing = self.missing or time.monotonic()
            if time.monotonic() - self.missing > 60:
                try:
                    if opener_entry() == self.mine:
                        opener_entry(None)
                except OSError:
                    pass
                return False
            return True
        self.missing = None
        try:
            return opener_entry() == self.mine
        except OSError:
            return True                 # (Windows was busy: asked again in a moment)

    def updated(self):
        """True when an update brought a new helper (it takes over then)."""
        now = self.look()
        if now is None or now == self.code:
            return False
        import ast
        try:
            ast.parse((self.root / "hub_runtime.py").read_text(encoding="utf-8"))
        except (OSError, ValueError, SyntaxError):
            return False
        return True

    # -- Discord --
    def call(self, method, path, payload=None, timeout=10):
        import json
        import urllib.request
        headers = {"Authorization": "Bot " + self.used[0],
                   "User-Agent": "DiscordBot (https://github.com/janette16/champions-bot, 22)"}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(OPENER_API + path, data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        return json.loads(raw.decode("utf-8")) if raw else None

    def body(self):
        """The panel while the macro is closed: what is going on, and the one button."""
        head = f"**XinRosa Macro V{self.version()} \u00b7 "
        if self.opening:
            text, rows = [head + "opening\u2026**", "The macro is starting on your PC. The panel comes back in about 20 seconds."], []
        else:
            text = [head + "closed**", "The macro is closed" + (f" since {self.since}" if self.since else "") + ". Your PC is on.",
                    "Press **Open** to start it on your PC. Typing `!open` works too."]
            rows = [{"type": 1, "components": [{"type": 2, "style": 3, "label": "\u25b6 Open the macro", "custom_id": "xr:open"}]}]
        if self.last:
            text.append("> " + self.last)
        text.append(f"*Only <@{self.used[2]}> can use this panel.*")
        return {"content": "\n".join(text), "components": rows, "allowed_mentions": {"parse": []}}

    def panel(self):
        """The macro's own panel message in the channel, as its settings say, or the helper's own one."""
        if self.own:
            return self.own[-1]
        saved = (self.settings() or {}).get("discord_panel")
        return str(saved[1]) if isinstance(saved, list) and len(saved) == 2 and str(saved[0]) == self.used[1] and str(saved[1]).isdigit() else None

    def show(self, new=False):
        """The panel brought up to date. new, or no panel there: a message of the helper's own (taken away when the macro is up)."""
        import urllib.error
        at = None if new else self.panel()
        if at:
            try:
                self.call("PATCH", f"/channels/{self.used[1]}/messages/{at}", self.body())
                return
            except urllib.error.HTTPError as exc:
                if exc.code not in (403, 404):
                    raise
                if at in self.own:
                    self.own.remove(at)
        try:
            got = self.call("POST", f"/channels/{self.used[1]}/messages", self.body()) or {}
        except urllib.error.HTTPError as exc:
            if exc.code not in (400, 403, 404):
                raise
            if "write" not in self.told:        # (said once; !open may still be read)
                self.told.add("write")
                self.say(f"!! your bot can't write in that channel (Discord answered {exc.code}), so there is no Open button")
            return
        if got.get("id"):
            self.own.append(str(got["id"]))

    def tidy(self):
        """The macro is up: the helper's own messages are taken away."""
        for at in self.own:
            try:
                self.call("DELETE", f"/channels/{self.used[1]}/messages/{at}")
            except Exception:
                pass
        self.own = []

    def open(self, how):
        """Starts the macro, as its starter does."""
        if self.opening or occupied():
            return                          # (it is coming up already)
        exe = Path(sys.executable)
        quiet = exe.with_name("pythonw.exe")
        self.last = ""
        try:
            opener_spawn([str(quiet if quiet.exists() else exe), "-W", "ignore", "gui.py"], self.root)
            self.opening = time.monotonic()
            self.say(f"{how}: the macro starts")
        except OSError as exc:
            self.last = f"It couldn't be started ({type(exc).__name__}). Look at your PC \u00b7 {time.strftime('%H:%M')}"
            self.say(f"!! {how}, but Windows didn't start the macro ({type(exc).__name__})")

    def press(self, d):
        """A button press. Only the owner's Open does anything."""
        data = d.get("data") or {}
        if d.get("type") != 3 or str(data.get("custom_id") or "") != "xr:open":
            return
        answer = f"/interactions/{d['id']}/{d['token']}/callback"
        user = str(((d.get("member") or {}).get("user") or d.get("user") or {}).get("id") or "")
        if user != self.used[2]:
            self.call("POST", answer, {"type": 4, "data": {"content": "This panel isn't yours.", "flags": 64}})
            return
        self.open("Open pressed by you")
        try:
            self.call("POST", answer, {"type": 7, "data": self.body()}, timeout=6)      # (the answer is the panel itself)
        except Exception:
            self.show()

    def typed(self):
        """!open typed in the channel (the other commands get told that the macro is closed)."""
        import re
        import urllib.error
        chan = self.used[1]
        try:
            if self.seen is None:
                got = self.call("GET", f"/channels/{chan}/messages?limit=1") or []
                self.seen = got[0]["id"] if got else "0"
                return
            got = self.call("GET", f"/channels/{chan}/messages?after={self.seen}&limit=20") or []
        except urllib.error.HTTPError as exc:
            self.deaf = exc.code in (401, 403, 404)      # (it may not read there: the button still works)
            return
        for m in sorted(got, key=lambda x: int(x["id"])):
            self.seen = m["id"]
            who = m.get("author") or {}
            if str(who.get("id")) != self.used[2] or who.get("bot"):
                continue
            word = (re.sub(r"^\s*<@!?\d+>\s*", "", m.get("content") or "").strip().lower().split() or [""])[0]
            if word == "!open" and not self.opening:
                self.open("!open from you")
                self.show()
            elif word == "!panel":
                old, self.own = self.own, []
                self.show(new=True)
                for at in old:
                    try:
                        self.call("DELETE", f"/channels/{chan}/messages/{at}")
                    except Exception:
                        pass
            elif word in ("!status", "!start", "!stop", "!pause", "!resume", "!screenshot", "!shot", "!reset", "!help"):
                self.call("POST", f"/channels/{chan}/messages", {
                    "content": "The macro is starting." if self.opening else "The macro is closed. `!open` starts it on your PC.",
                    "message_reference": {"message_id": m["id"]}, "allowed_mentions": {"parse": []}})

    def drop(self, keep=False):
        """The connection is closed. keep: its session is picked up again next time."""
        if self.line is not None:
            self.line.close()
        self.line = None
        if not keep:
            self.session = self.seq = None

    def later(self):
        """Not connected: how long to wait before the next try."""
        self.fails += 1
        self.again = time.monotonic() + min(60.0, 3.0 * self.fails)

    def connect(self):
        import json
        now = time.monotonic()
        self.starts = [t for t in self.starts if now - t < 86400]
        if not self.session and len(self.starts) >= 300:       # (Discord allows 1000 fresh starts a day)
            self.again = now + 600
            return
        self.line = OpenerLine(self.session[1].rstrip("/") + "/?v=10&encoding=json" if self.session else OPENER_GATE)
        hello = json.loads(self.line.recv(20) or "{}")
        if hello.get("op") != 10:
            raise OSError("no hello")
        self.beat = max(5.0, float(hello["d"]["heartbeat_interval"]) / 1000.0)
        self.beat_at, self.acked = time.monotonic() + self.beat * 0.5, True
        if self.session:
            self.line.send(json.dumps({"op": 6, "d": {"token": self.used[0], "session_id": self.session[0], "seq": self.seq}}))
        else:
            self.starts.append(now)
            self.line.send(json.dumps({"op": 2, "d": {"token": self.used[0], "intents": 0, "properties": {
                "os": "windows", "browser": "xinrosa-macro", "device": "xinrosa-macro"}}}))

    def listen(self):
        """One look at the connection (a second at most)."""
        import json
        now = time.monotonic()
        if now >= self.beat_at:
            if not self.acked:
                raise OSError("no heartbeat answer")
            self.line.send(json.dumps({"op": 1, "d": self.seq}))
            self.acked, self.beat_at = False, now + self.beat
        text = self.line.recv(max(0.05, min(1.0, self.beat_at - now)))
        if text is None:
            return
        msg = json.loads(text)
        op, d = msg.get("op"), msg.get("d")
        if msg.get("s") is not None:
            self.seq = msg["s"]
        if op == 0 and msg.get("t") in ("READY", "RESUMED"):
            if msg["t"] == "READY":
                self.session = (d.get("session_id"), d.get("resume_gateway_url")) if d.get("session_id") and d.get("resume_gateway_url") else None
            self.fails = 0
            self.show()
        elif op == 0 and msg.get("t") == "INTERACTION_CREATE":
            self.press(d or {})
        elif op == 1:
            self.line.send(json.dumps({"op": 1, "d": self.seq}))
        elif op == 11:
            self.acked = True
        elif op in (7, 9):                  # (Discord asks for a new connection)
            self.drop(keep=op == 7 or bool(d))
            self.again = time.monotonic() + 2.0

    def serve(self):
        """The macro is closed: the panel says so, and a press opens it."""
        setup = self.setup()
        if setup != self.used:
            self.drop()
            self.used, self.refused, self.seen, self.deaf, self.fails, self.again, self.own = setup, None, None, False, 0, 0.0, []
        if not setup or setup[0] == self.refused:
            time.sleep(3.0)
            return
        now = time.monotonic()
        if self.opening and now - self.opening > OPENER_WAIT:
            self.opening = None
            self.last = f"It didn't open. Look at your PC, or press Open again \u00b7 {time.strftime('%H:%M')}"
            self.say("!! the macro didn't come up")
            if self.line is not None:
                self.show()
        if self.line is None:
            if now < self.again:
                time.sleep(min(1.0, self.again - now))
            else:
                self.connect()
            return
        self.listen()
        if self.line is not None and not self.deaf and now - self.typed_at >= 5.0:
            self.typed_at = now
            self.typed()

    def step(self):
        """One round. False: the helper isn't needed any more (or a newer one takes over)."""
        if not self.wanted():
            return False
        if self.updated():
            return None
        if occupied():
            if self.line is not None or self.own:
                self.drop()
                self.tidy()
            self.gone, self.opening, self.last, self.seen = None, None, "", None
            self.since = "?"                # (it was open: the next time it is closed, the time is known)
            time.sleep(2.0)
            return True
        now = time.monotonic()
        if self.gone is None:
            self.gone = now
            self.since = time.strftime("%H:%M") if self.since else None
        if now - self.gone < OPENER_GRACE:
            time.sleep(0.5)
            return True
        self.serve()
        return True

    def run(self):
        while True:
            try:
                go = self.step()
            except OpenerClosed as exc:
                keep = exc.code not in (4004, 4007, 4009, 4010, 4011, 4012, 4013, 4014)
                self.drop(keep=keep)
                if exc.code == 4004:
                    self.refused = self.used[0] if self.used else None     # (a wrong token: a new one is waited for)
                self.later()
                if exc.code in (4010, 4011, 4012, 4013, 4014):
                    self.again = time.monotonic() + 600
                continue
            except Exception:               # (no internet, a hiccup: quietly again, slower each time)
                self.drop(keep=self.fails < 2)
                self.later()
                time.sleep(1.0)
                continue
            if go is not True:
                self.drop()
                return go


def opener_main(root):
    """The helper itself: one at a time, for as long as it is wanted."""
    lock = opener_lock()
    if not lock:
        return
    me = Opener(root)
    again = me.run() is None
    if again:                               # (an update: the new code goes on)
        opener_unlock(lock)
        opener_spawn(me.mine, Path.home())


def opener_lock():
    """Only one helper: waits up to 20 s for another one that is on its way out."""
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    for _ in range(20):
        lock = k32.CreateMutexW(None, False, OPENER_LOCK)
        if lock and ctypes.get_last_error() != 183:
            return lock
        if lock:
            k32.CloseHandle(lock)
        time.sleep(1.0)
    return None


def opener_unlock(lock):
    import ctypes
    k32 = ctypes.WinDLL("kernel32")
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle(lock)


if __name__ == "__main__" and "--opener" in sys.argv:
    for _name in ("stdout", "stderr"):      # (started without a console: nothing to write to)
        if getattr(sys, _name) is None:
            setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))
    opener_main(Path(__file__).resolve().parent)
