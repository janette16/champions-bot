"""Anime Champions raid bot: runs the Marines raid over and over by reading the screen.

You start a raid yourself; press F7 and the bot takes over: it walks each stage's four areas (waiting for the
enemies to be gone, read from the top bar), picks the best card, clicks Next Stage, fights the boss, opens the
chest with E, clicks through the item screens and clicks Retry. Then the same again, until you press F7.

Usage:
    python champions.py            # run (F7 turns it on/off, 'help' lists the commands)
    python champions.py --look     # look at the Roblox window once and say what it sees (for checking)

Everything it decides is in logic.py; the numbers (walking times, cards, waits) are in config.json.
"""
import argparse
import collections
import ctypes
import json
import msvcrt
import base64
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from ctypes import wintypes
from pathlib import Path

if __name__ == "__main__" and not os.environ.get("CHAMPIONS_NO_UPDATE"):
    # on start: look for a newer version of the bot's files (see updater.py); if installed, run the new one
    try:
        import updater
        if updater.check(print):
            sys.exit(subprocess.call([sys.executable, "-W", "ignore", "-u", str(Path(__file__).resolve())] + sys.argv[1:],
                                     env=dict(os.environ, CHAMPIONS_NO_UPDATE="1")))
    except SystemExit:
        raise
    except Exception as exc:  # never stop the bot from starting because of the updater
        print(f"Update check skipped ({type(exc).__name__}).")

import cv2
import mss
import numpy as np

import logic

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # real pixels for window coordinates
except (AttributeError, OSError):
    ctypes.windll.user32.SetProcessDPIAware()

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"
LOG_FILE = ROOT / "champions.log"
STATS_FILE = ROOT / "stats.json"
DEBUG_DIR = ROOT / "debug"
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
ROBLOX_PROCESS = "RobloxPlayerBeta.exe"
VK_F7 = 0x76
VK_F8 = 0x77
VK_F6 = 0x75

# --- Win32 plumbing ---------------------------------------------------------------------------------------------


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
user32.VkKeyScanW.restype = ctypes.c_short
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
kernel32.GetStdHandle.restype = wintypes.HANDLE
kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.SetConsoleTitleW.argtypes = [wintypes.LPCWSTR]

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x0001, 0x8000, 0x4000
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x0002, 0x0008
SW_RESTORE = 9


def _process_name(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(512), wintypes.DWORD(512)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return buf.value.rsplit("\\", 1)[-1] if ok else ""
    finally:
        kernel32.CloseHandle(handle)


def find_roblox_windows():
    """All visible Roblox player windows."""
    found = []

    def on_window(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title, 256)
            if title.value and _process_name(hwnd).lower() == ROBLOX_PROCESS.lower():
                found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(on_window), 0)
    return found


def find_roblox_window():
    found = find_roblox_windows()
    return found[0] if found else None


def foreground_roblox():
    """The Roblox window that is in front right now, or None (if something else is)."""
    fg = user32.GetForegroundWindow()
    return fg if fg and fg in find_roblox_windows() else None


def client_rect(hwnd):
    """Screen rectangle of the window's client area (no title bar), as an mss monitor dict."""
    rect = wintypes.RECT()
    if user32.IsIconic(hwnd) or not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        return None
    return {"left": origin.x, "top": origin.y, "width": width, "height": height}


def is_uncovered(hwnd, rect):
    """True if `rect` on screen actually shows this window (a screenshot only sees what's on top)."""
    for fx in (0.05, 0.5, 0.95):
        for fy in (0.05, 0.5, 0.95):
            point = wintypes.POINT(rect["left"] + int(fx * rect["width"]), rect["top"] + int(fy * rect["height"]))
            if user32.GetAncestor(user32.WindowFromPoint(point), 2) != hwnd:  # GA_ROOT
                return False
    return True


# --- stopping (F7) -----------------------------------------------------------------------------------------------

class Stopped(BaseException):
    """F7 was pressed while ON: stop what's being done right away. (A BaseException so nothing swallows it.)"""


STOP = threading.Event()
F7_PRESSED = threading.Event()
ENABLED = False
FARMING = False                      # F6: the gem-farm sway (left, wait, right), a separate mode from the raid bot
FARM_PRESSED = threading.Event()
CAMP_SETUP = {"i": None, "order": None}
AUTOCLICK = {"on": False, "capture": False}   # auto clicker at the mouse (only while Roblox is in front)
VK_CONTROL, VK_MENU, VK_SHIFT = 0x11, 0x12, 0x10
DEFAULT_CLICK_KEY = {"vk": 0x4B, "ctrl": True, "alt": False, "shift": False}   # Ctrl+K


def key_name(k):
    """Ctrl+K style name for a key setting."""
    vk = k.get("vk", 0)
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        base = chr(vk)
    elif 0x70 <= vk <= 0x87:
        base = f"F{vk - 0x6F}"
    else:
        buf = ctypes.create_unicode_buffer(32)
        sc = user32.MapVirtualKeyW(vk, 0)
        ext = 1 << 24 if vk in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E) else 0
        base = buf.value if user32.GetKeyNameTextW((sc << 16) | ext, buf, 32) else f"key {vk}"
    mods = [m for m, on in (("Ctrl", k.get("ctrl")), ("Alt", k.get("alt")), ("Shift", k.get("shift"))) if on]
    return "+".join(mods + [base])


def click_key():
    k = (SHARED.get("cfg") or {}).get("autoclick_key")
    return k if isinstance(k, dict) and k.get("vk") else DEFAULT_CLICK_KEY


def _down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def capture_click_key(done):
    """Window button: the next key (with Ctrl/Alt/Shift held) becomes the auto clicker key. done(name) after."""
    AUTOCLICK["capture"] = True
    AUTOCLICK["on"] = False

    def run():
        time.sleep(0.4)
        skip = {0x01, 0x02, 0x04, 0x05, 0x06, VK_CONTROL, VK_MENU, VK_SHIFT, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,
                0x5B, 0x5C}
        end = time.time() + 15
        while time.time() < end:
            for vk in range(0x08, 0xFF):
                if vk in skip or not _down(vk):
                    continue
                if vk in (VK_F6, VK_F7, VK_F8):
                    log("!! F6, F7 and F8 are the bot's own keys: press a different one")
                    time.sleep(0.6)
                    break
                if vk == 0x1B:  # Esc: cancel
                    AUTOCLICK["capture"] = False
                    done(None)
                    return
                k = {"vk": vk, "ctrl": _down(VK_CONTROL), "alt": _down(VK_MENU), "shift": _down(VK_SHIFT)}
                save_user_config({"autoclick_key": k})
                if SHARED.get("cfg") is not None:
                    SHARED["cfg"]["autoclick_key"] = k
                while _down(vk):
                    time.sleep(0.02)
                AUTOCLICK["capture"] = False
                log(f"Auto clicker key is now {key_name(k)}")
                done(key_name(k))
                return
            time.sleep(0.02)
        AUTOCLICK["capture"] = False
        done(None)

    threading.Thread(target=run, daemon=True).start()             # setting the rooftop camp spots: which camp F8 saves next (None = not setting)
DEBUG = [False]
GUI_LOG = queue.Queue(maxsize=1000)   # log lines for the optional window (gui.py)
SHARED = {}                          # what the window shows: brain, cfg, stats, last HUD read, ready


def check_stop():
    if STOP.is_set():
        raise Stopped()


def pause(seconds):
    """time.sleep that F7 cuts short."""
    end = time.monotonic() + seconds
    while True:
        check_stop()
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.02, left))


def autoclicker():
    """The auto clicker key: left-click where the mouse is, every interval (Tune), until stopped or the set number of
    clicks is done. Only clicks while Roblox is the window in front (pauses otherwise)."""
    done = 0
    while True:
        if not AUTOCLICK["on"]:
            done = 0
            time.sleep(0.03)
            continue
        cfg_ = SHARED.get("cfg") or {}
        try:
            every = max(0.02, float(cfg_.get("autoclick_ms", 100)) / 1000.0)
            times = int(cfg_.get("autoclick_times", 0))   # 0 = until stopped
        except (TypeError, ValueError):
            every, times = 0.1, 0
        if foreground_roblox():
            _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
            time.sleep(0.015)
            _mouse(0, 0, MOUSEEVENTF_LEFTUP)
            done += 1
            if times > 0 and done >= times:
                AUTOCLICK["on"] = False
                log(f"Auto clicker done ({done} clicks).")
                continue
        end = time.monotonic() + max(0.0, every - 0.015)
        while AUTOCLICK["on"] and time.monotonic() < end:   # (stops at once even with a long interval)
            time.sleep(min(0.02, max(0.0, end - time.monotonic())))


def watch_f7():
    was_down = was_down6 = was_down8 = was_downh = False
    while True:
        down = bool(user32.GetAsyncKeyState(VK_F7) & 0x8000)
        if down and not was_down:
            if ENABLED or FARMING:
                STOP.set()
            F7_PRESSED.set()
        was_down = down
        down6 = bool(user32.GetAsyncKeyState(VK_F6) & 0x8000)
        if down6 and not was_down6:
            if ENABLED or FARMING:
                STOP.set()
            FARM_PRESSED.set()
        was_down6 = down6
        k = click_key()
        downh = (not AUTOCLICK["capture"] and _down(k["vk"]) and _down(VK_CONTROL) == bool(k.get("ctrl"))
                 and _down(VK_MENU) == bool(k.get("alt")) and _down(VK_SHIFT) == bool(k.get("shift")))
        if downh and not was_downh:
            AUTOCLICK["on"] = not AUTOCLICK["on"]
            log(f"Auto clicker ON (clicks where your mouse is, only in Roblox). {key_name(k)} stops it." if AUTOCLICK["on"]
                else "Auto clicker OFF.")
        was_downh = downh
        down8 = bool(user32.GetAsyncKeyState(VK_F8) & 0x8000)
        if down8 and not was_down8 and CAMP_SETUP["i"] is not None:
            save_camp_spot()
        was_down8 = down8
        time.sleep(0.015)


# --- input -------------------------------------------------------------------------------------------------------

NAMED_KEYS = {"space": 0x20, "enter": 0x0D, "esc": 0x1B}
# Letters and digits by where they sit on a US (QWERTY) keyboard, whatever the player's layout: Roblox reads keys by
# position, and the recordings were made on QWERTY (on AZERTY, "w" must still be the key under 2/3, "a" the one by Tab).
US_SCAN = dict(zip("1234567890", range(0x02, 0x0C)))
US_SCAN.update(zip("qwertyuiop", range(0x10, 0x1A)))
US_SCAN.update(zip("asdfghjkl", range(0x1E, 0x27)))
US_SCAN.update(zip("zxcvbnm", range(0x2C, 0x33)))


def scan_code(key):
    key = key.lower()
    if key in US_SCAN:
        return US_SCAN[key]
    if key in NAMED_KEYS:
        vk = NAMED_KEYS[key]
    elif len(key) == 1 and (vk := user32.VkKeyScanW(key) & 0xFF) != 0xFF:
        pass
    else:
        raise ValueError(f"Unknown key {key!r}")
    return user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC


def _send(*inputs):
    user32.SendInput(len(inputs), (INPUT * len(inputs))(*inputs), ctypes.sizeof(INPUT))


def _key_input(scan, flags):
    return INPUT(INPUT_KEYBOARD, _INPUTUNION(ki=KEYBDINPUT(0, scan, KEYEVENTF_SCANCODE | flags, 0, 0)))


def hold_key(key, seconds):
    """Hold a key down for `seconds` (Roblox reads scan codes). F7 releases it at once."""
    scan = scan_code(key)
    _send(_key_input(scan, 0))
    try:
        pause(seconds)
    finally:
        _send(_key_input(scan, KEYEVENTF_KEYUP))


def hold_key_timed(key, seconds):
    """Like hold_key, but returns how long the key was really down (key-down to key-up), in seconds."""
    scan = scan_code(key)
    _send(_key_input(scan, 0))
    t0 = time.perf_counter()
    try:
        pause(seconds)
    finally:
        _send(_key_input(scan, KEYEVENTF_KEYUP))
    return time.perf_counter() - t0


def prep_corner(cv):
    """Curse City, start of a stage: the spawn is random. Hold S into the back wall (jumping now and then, swaying
    left/right so props don't hold the party), then D together with S (stays pinned to the wall) into the corner, then S to sit flat in it."""
    jump_every = float(cv.get("jump_every", 0.8))
    sway_every = float(cv.get("sway_every", 0.4))

    def phase(main, seconds, sway, also=None):
        scans = {k: scan_code(k) for k in ("w", "a", "s", "d", "space")}
        down = set()

        def press(k):
            if k not in down:
                down.add(k)
                _send(_key_input(scans[k], 0))

        def release(k):
            if k in down:
                down.discard(k)
                _send(_key_input(scans[k], KEYEVENTF_KEYUP))

        press(main)
        if also:
            press(also)
        t0 = time.perf_counter()
        next_jump, next_sway, side = jump_every, sway_every, "d"
        try:
            if sway:
                press(side)
            while True:
                t = time.perf_counter() - t0
                if t >= seconds:
                    break
                if t >= next_jump:
                    next_jump += jump_every
                    press("space")
                    pause(0.06)
                    release("space")
                if sway and t >= next_sway:
                    next_sway += sway_every
                    release(side)
                    side = "a" if side == "d" else "d"
                    press(side)
                pause(0.05)
        finally:
            for k in list(down):
                release(k)

    if cv.get("mode") == "boss":   # boss stage: only the S hold with sway (the rest is a normal recorded walk)
        phase("s", float(cv.get("s", 7.5)), True)
        return
    phase("s", float(cv.get("back_s", 4.0)), True)
    phase("d", float(cv.get("side_d", 2.0)), False, also="s")   # along the back wall (it catches on the shutter)
    phase("w", float(cv.get("up_w", 0.3)), False)               # a slight step away from the wall, past the shutter
    phase("d", float(cv.get("side_d2", 3.0)), False)            # on into the corner
    phase("s", float(cv.get("flat_s", 1.2)), False)             # back flat against the wall/corner


def play_timed(keys, t0=None):
    """Speedrun: play a recorded part exactly: [[seconds from the start, key, held], ...]. Every key down/up is timed
    from the part's start (keys may overlap: W held while Q is tapped, W+D at once). F7 releases everything."""
    events = []
    for at, key, held in keys:
        scan = scan_code(key)
        events.append((float(at), 0, scan))
        events.append((float(at) + float(held), 1, scan))
    events.sort(key=lambda e: (e[0], -e[1]))   # (at the same moment: let go first, then press)
    down = set()
    # t0: the start (time.monotonic(), e.g. the moment of a right-click); default: now
    t0 = time.perf_counter() + ((t0 - time.monotonic()) if t0 is not None else 0.0)   # (perf_counter: finer)
    try:
        for at, up, scan in events:
            while True:
                check_stop()
                left = t0 + at - time.perf_counter()
                if left <= 0:
                    break
                time.sleep(min(0.004, left))
            if up:
                if scan in down:
                    _send(_key_input(scan, KEYEVENTF_KEYUP))
                    down.discard(scan)
            else:
                _send(_key_input(scan, 0))
                down.add(scan)
    finally:
        for scan in down:
            _send(_key_input(scan, KEYEVENTF_KEYUP))


def tap_key(key):
    check_stop()
    hold_key(key, 0.08)


def _mouse(dx, dy, flags):
    _send(INPUT(INPUT_MOUSE, _INPUTUNION(mi=MOUSEINPUT(dx, dy, 0, flags, 0, 0))))


def _mouse_to(x, y):
    """Move the mouse with a real input event (SetCursorPos doesn't reach Roblox)."""
    left, top, width, height = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # the whole virtual desktop
    _mouse(round((x - left) * 65535 / (width - 1)), round((y - top) * 65535 / (height - 1)),
           MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK)


def click_at(x, y):
    """Left-click a screen point, then put the mouse back. Roblox only takes a click once the mouse has been seen
    over the button: come in from just outside, rest on it, wiggle, click."""
    check_stop()
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    try:
        _mouse_to(x - 30, y + 20)
        pause(0.15)
        _mouse_to(x, y)
        pause(0.3)
        _mouse(2, 0, MOUSEEVENTF_MOVE)
        pause(0.1)
        _mouse(-2, 0, MOUSEEVENTF_MOVE)
        pause(0.25)
    except Stopped:
        _mouse_to(saved.x, saved.y)
        raise
    _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.1)
    _mouse(0, 0, MOUSEEVENTF_LEFTUP)
    time.sleep(0.2)
    _mouse_to(saved.x, saved.y)


MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010


def right_click_at(x, y, quick=False):
    """Right-click a screen point (Click to Move walks there), then put the mouse back. Same approach as click_at;
    quick=True goes straight there (the spot may be sliding as the camera follows you: no time to lose)."""
    check_stop()
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    try:
        if quick:
            _mouse_to(x, y)
            pause(0.05)
            _mouse(1, 0, MOUSEEVENTF_MOVE)
            pause(0.03)
            _mouse(-1, 0, MOUSEEVENTF_MOVE)
            pause(0.04)
        else:
            _mouse_to(x - 30, y + 20)
            pause(0.15)
            _mouse_to(x, y)
            pause(0.3)
            _mouse(2, 0, MOUSEEVENTF_MOVE)
            pause(0.1)
            _mouse(-2, 0, MOUSEEVENTF_MOVE)
            pause(0.25)
    except Stopped:
        _mouse_to(saved.x, saved.y)
        raise
    _mouse(0, 0, MOUSEEVENTF_RIGHTDOWN)
    clicked = time.monotonic()
    time.sleep(0.1)    # (0.1s worked every time; much shorter wasn't picked up, much longer isn't either)
    _mouse(0, 0, MOUSEEVENTF_RIGHTUP)
    time.sleep(0.2)
    _mouse_to(saved.x, saved.y)
    return clicked     # (when the button went down: recordings timed from the click start here)


def find_castle_banners(img):
    """Marines: the two dark-blue banners on the castle above the stairs. Returns the top of the arch between them
    (window pixels), or None. Picks the biggest pair of tall blue blocks side by side at the same height."""
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (108, 110, 80), (126, 230, 190))
    mask[:int(0.10 * h)] = 0          # (the top bar's blue pills)
    mask[int(0.75 * h):] = 0          # (the unit cards)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    blocks = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if 0.025 * h <= bh <= 0.35 * h and 1.3 <= bh / max(bw, 1) <= 4.0 and area >= 0.45 * bw * bh:
            blocks.append((x, y, bw, bh))
    best = None
    for a in blocks:
        for b in blocks:
            if a[0] >= b[0]:
                continue
            size = (a[3] + b[3]) / 2
            gap = (b[0] + b[2] / 2) - (a[0] + a[2] / 2)
            if abs(a[3] - b[3]) > 0.3 * size or abs(a[1] - b[1]) > 0.3 * size or not 1.0 * size <= gap <= 3.5 * size:
                continue
            if best is None or size > best[0]:
                best = (size, a, b)
    if best is None:
        return None
    _, a, b = best
    # x: halfway between them. y: a quarter down from their tops = the top of the arch between them (where you click)
    top, height = (a[1] + b[1]) / 2, (a[3] + b[3]) / 2
    return int((a[0] + a[2] / 2 + b[0] + b[2] / 2) / 2), int(top + 0.25 * height)


# Marines boss: the big cannon by the fence (cut from your screenshot, grey). Found by its shape wherever it is.
CANNON_PNG = (
    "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"
)
CANNON_MID = (201, 77)  # the centre of the middle ball (your red dot), in the picture above
_CANNON = None
CANNON_SCORE = [0.0]


def find_cannon_ball(img, hint=None):
    """Marines boss: the middle of the three round barrel ends on the cannon (window pixels), or None. Looks for
    the cannon's shape at many sizes (near or far spawns); 'not sure' counts as not found."""
    global _CANNON
    if _CANNON is None:
        _CANNON = cv2.imdecode(np.frombuffer(base64.b64decode("".join(CANNON_PNG)), np.uint8), cv2.IMREAD_GRAYSCALE)
    h, w = img.shape[:2]
    k = 1280 / w
    g = cv2.cvtColor(cv2.resize(img, (1280, int(h * k))), cv2.COLOR_BGR2GRAY)[:int(0.75 * h * k)]
    best = (0.0, None, None)
    sizes = np.geomspace(max(0.3, hint * 0.75), min(3.0, hint * 1.45), 8) if hint else np.geomspace(0.3, 2.5, 28)
    for s in sizes:
        t = cv2.resize(_CANNON, None, fx=s, fy=s)
        if t.shape[0] >= g.shape[0] or t.shape[1] >= g.shape[1]:
            continue
        _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED))
        if score > best[0]:
            best = (score, loc, s)
    score, loc, s = best
    CANNON_SCORE[0] = round(score, 2)
    # (on your pictures: the cannon 0.58-0.94, no cannon at most 0.50. A cannon half hidden behind your character
    # scores in between and its "middle ball" can be anywhere: not sure = not found, step forward and look again)
    if loc is None or score < 0.62:
        return None
    CANNON_SCORE.append(s)  # (last size found: the next look only tries sizes near it, much quicker)
    del CANNON_SCORE[1:-1]
    return int((loc[0] + CANNON_MID[0] * s) / k), int((loc[1] + CANNON_MID[1] * s) / k)


# Curse City Speedrun: the red lantern on the house wall (the right-click spot in your recording), with the
# windows/door around it so it can't be mistaken for pink skill effects. 130x100 at 1920x1080.
LANTERN_PNG = (
    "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"
)
LANTERN_MID = (87, 55)   # the lantern itself, in the picture above
_LANTERN = None
LANTERN_SCORE = [0.0]


def find_lantern(img):
    """The red lantern (window pixels) or None. On your videos: the lantern scene 0.86-0.98, anything else <= 0.70."""
    global _LANTERN
    if _LANTERN is None:
        _LANTERN = cv2.imdecode(np.frombuffer(base64.b64decode("".join(LANTERN_PNG)), np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    k = 960 / w      # (searched at half size: quick)
    x0, y0, x1, y1 = int(0.2 * w), int(0.1 * h), int(0.8 * w), int(0.75 * h)
    sub = cv2.resize(img[y0:y1, x0:x1], None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    best = (0.0, None)
    for s in np.geomspace(0.75, 1.35, 7) * 0.5:
        t = cv2.resize(_LANTERN, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        if t.shape[0] >= sub.shape[0] or t.shape[1] >= sub.shape[1]:
            continue
        _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED))
        if score > best[0]:
            best = (score, (loc[0] + LANTERN_MID[0] * s, loc[1] + LANTERN_MID[1] * s))
    LANTERN_SCORE[0] = round(best[0], 2)
    if best[1] is None or best[0] < 0.78:
        return None
    return int(x0 + best[1][0] / k), int(y0 + best[1][1] / k)


KEY_PNG = (
    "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"
    "TkSuQmCC"
)
_KEY = None
KEY_GAP = 548   # from "Obtained Rewards" to "Key used" (left edges) on the screen the picture above came from


def find_key(img, lines, used_slot=False):
    """The raid key (helmet + key) among the Obtained Rewards of a results screen: its match score (0..1), or None
    when the rewards can't be placed (both titles must be read). The "Key used" slot on the right is left out;
    used_slot=True looks only in that slot instead (a key you used this raid)."""
    global _KEY
    got = logic.has_phrase(lines, "obtained rewards", 0.8)
    used = logic.has_phrase(lines, "key used", 0.8)
    if got is None or used is None:
        return None
    gap = used[1][0] - got[1][0]   # (the size of the panel on this screen: both text boxes are padded alike)
    if gap < 150:
        return None
    if _KEY is None:
        _KEY = cv2.imdecode(np.frombuffer(base64.b64decode("".join(KEY_PNG)), np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    k = gap / KEY_GAP
    if used_slot:   # (the slot under "Key used": from just left of that title to past its right end)
        sx0, sx1 = max(0, int(used[1][0] - 40 * k)), min(w, int(used[1][0] + 100 * k))
    else:
        sx0, sx1 = max(0, int(got[1][0] - 10 * k)), min(w, int(used[1][0] - 25 * k))   # (stops before "Key used")
    sy0, sy1 = max(0, int(got[1][3])), min(h, int(got[1][3] + 150 * k))
    sub = img[sy0:sy1, sx0:sx1]
    best = 0.0
    for f in np.geomspace(0.85, 1.18, 5):
        s = k * f
        t = cv2.resize(_KEY, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        if t.shape[0] >= sub.shape[0] or t.shape[1] >= sub.shape[1]:
            continue
        best = max(best, float(cv2.minMaxLoc(cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED))[1]))
    return best


KEY_CHECK = {"until": 0.0, "done": True, "used": True}   # after a raid is counted: look for keys for a few seconds


def key_check(img, lines, stats, brain):
    """While the results screen is up after a counted raid: a key in Obtained Rewards (dropped) and a key in the
    Key used slot (used) each count once."""
    if (KEY_CHECK["done"] and KEY_CHECK["used"]) or time.monotonic() > KEY_CHECK["until"] or img is None:
        return
    changed = False
    for name, slot, stat in (("done", False, "keys"), ("used", True, "keys_used")):
        if KEY_CHECK[name]:
            continue
        score = find_key(img, lines, used_slot=slot)
        if score is None or score < 0.6:
            continue
        KEY_CHECK[name] = True
        brain.session[stat] = brain.session.get(stat, 0) + 1
        stats[stat] = stats.get(stat, 0) + 1
        changed = True
        if stat == "keys":
            log(f"Key dropped! ({brain.session['keys']} this session, {stats['keys']} all time)")
        else:
            log(f"Key used this raid ({brain.session['keys_used']} this session, {stats['keys_used']} all time)")
    if changed:
        try:
            STATS_FILE.write_text(json.dumps(stats), encoding="utf-8")
        except OSError:
            pass


def lantern_then(part, rect):
    """Curse City Speedrun: right-click the red lantern (Click to Move), then play the part's keys timed from the
    click. Not seen in ~3s: right-click where it was in your recording."""
    point = None
    for _ in range(10):
        with mss.MSS() as s:
            point = find_lantern(grab(s, rect))
        if point is not None:
            break
        pause(0.3)
    if point is None:
        point = (int(part.get("click_fx", 0.511) * rect["width"]), int(part.get("click_fy", 0.393) * rect["height"]))
        log(f"!! Curse City: can't see the red lantern (best match {LANTERN_SCORE[0]:.2f}): right-clicking where "
            f"it was in your recording {point}")
    else:
        log(f"Curse City: red lantern found, right-clicking it {point}, match {LANTERN_SCORE[0]:.2f}")
    clicked = right_click_at(rect["left"] + point[0], rect["top"] + point[1], quick=True)
    play_timed(part["keys"], t0=clicked)


def target_click(cfg, rect, finder, what, recheck=0.0):
    """Right-click what `finder` sees (Click to Move walks there). It can be hidden for a moment (effects, the
    countdown): look again for a few seconds. Never clicks blind: True if it clicked, False if not found."""
    for attempt in range(8):
        with mss.MSS() as s:
            img = grab(s, rect)
        point = finder(img)
        if point is not None:
            sure = f", match {CANNON_SCORE[0]:.2f}" if "cannon" in what else ""
            log(f"Marines: {what} found, right-clicking it {point}{sure}")
            right_click_at(rect["left"] + point[0], rect["top"] + point[1])
            if recheck:
                # backup: if it's still in the same place on screen after a moment, you didn't move (the game
                # ignored the click): right-click it once more (same spot, so it's safe)
                pause(recheck)
                with mss.MSS() as s:
                    again = finder(grab(s, rect))
                if again is not None and abs(again[0] - point[0]) + abs(again[1] - point[1]) < 0.015 * rect["width"]:
                    log(f"Marines: not moving yet, right-clicking the {what} again {again}")
                    right_click_at(rect["left"] + again[0], rect["top"] + again[1], quick=True)
            return True
        pause(0.6)
    log(f"!! Marines: can't see the {what}" + (f" (best match {CANNON_SCORE[0]:.2f})" if "cannon" in what else "")
        + ": not clicking (will look again)")
    return False


def cannon_click(cfg, rect):
    """Marines boss: find the cannon, right-click its middle ball, then WATCH it on screen: the camera follows you,
    so while you walk it slides, and when it stops sliding you have arrived (no fixed wait). Not sliding at all 2s
    after the click = the click was ignored: click once more. Returns (clicked, arrived)."""
    point = None
    for attempt in range(10):
        with mss.MSS() as s:
            point = find_cannon_ball(grab(s, rect))
        if point is not None:
            break
        pause(0.3)
    if point is None:
        log(f"!! Marines: can't see the boss cannon (best match {CANNON_SCORE[0]:.2f}): not clicking (will look again)")
        cfg["lost"] = True       # (after an earlier click: most likely you're right at it, too close to recognise)
        return False, False
    cfg["lost"] = False
    log(f"Marines: boss cannon (middle ball) found, right-clicking it {point}, match {CANNON_SCORE[0]:.2f}")
    right_click_at(rect["left"] + point[0], rect["top"] + point[1], quick=True)
    cfg["clicked"] = True
    t0 = time.monotonic()
    w = rect["width"]

    def small(img):
        h = img.shape[0]
        return cv2.resize(cv2.cvtColor(img[int(0.15 * h):int(0.75 * h)], cv2.COLOR_BGR2GRAY),
                          (160, 72)).astype(np.float32)

    # "Walking" is judged ONLY by the cannon itself sliding / growing on screen (skill effects at the start of the
    # fight flash the whole picture and fooled a frame-difference check). "Arrived" = it was walking, and now the
    # picture has been calm for ~0.8s (or the cannon got too close to see while calm).
    prev, moved, calm, again_done, last_scale = None, False, 0, False, None
    with mss.MSS() as s:
        while time.monotonic() - t0 < float(cfg.get("boss_arrive_wait", 12)):
            pause(0.2)
            img = grab(s, rect)
            cur = small(img)
            diff = float(np.abs(cur - prev).mean()) if prev is not None else 99.0
            prev = cur
            el = time.monotonic() - t0
            p = find_cannon_ball(img, CANNON_SCORE[-1] if len(CANNON_SCORE) > 1 else None)
            scale = CANNON_SCORE[-1] if p is not None and len(CANNON_SCORE) > 1 else None
            if p is not None and not moved:
                shifted = abs(p[0] - point[0]) + abs(p[1] - point[1]) > 0.04 * w
                grew = last_scale is not None and scale is not None and scale > 1.12 * last_scale
                if shifted or grew:
                    moved = True
                    log(f"Marines: walking to the cannon ({el:.1f}s after the click)")
            if last_scale is None and scale is not None:
                last_scale = scale
            if moved:
                calm = calm + 1 if diff < 8 else 0
                if calm >= 4:
                    log(f"Marines: at the cannon ({el:.1f}s after the click)")
                    return True, True
            if not moved and el > 7.0:
                break   # (never saw you walk: don't watch the whole 12s, the recording plays after the usual wait)
            if not moved and el > 1.2 and not again_done:
                again_done = True
                if p is not None:
                    log(f"Marines: not moving yet, right-clicking the boss cannon again {p}")
                    right_click_at(rect["left"] + p[0], rect["top"] + p[1], quick=True)
                    point = p
    if not moved:
        # clicked, but walking wasn't seen (units / effects in front of the cannon): no more clicks or steps after a
        # cannon click, the boss recording plays (after the usual "couldn't see you arrive" wait)
        log("Marines: clicked the cannon but couldn't see you walk there: playing the boss recording anyway")
    return True, False


def castle_arrival(cfg, rect, clicked, start_y=None):
    """Speedrun: watch until you're up at the castle (the banners sit still, high on the screen) so the recording
    starts from the right spot even when something slowed you down on the way. Returns when (monotonic), or None."""
    last, still, seen, gone = None, 0, None, 0
    limit = clicked + cfg.get("arrive_max", 5.5)
    h = rect["height"]
    while time.monotonic() < limit:
        with mss.MSS() as s:
            point = find_castle_banners(grab(s, rect))
        if point is not None:
            seen = point
            gone = 0
        else:
            gone += 1
        # gone over the top of the screen (the top band isn't searched) a while after the click: you're up there
        if (gone >= 3 and seen is not None and seen[1] <= 0.16 * h and time.monotonic() - clicked >= 3.0):
            at = time.monotonic()
            log(f"Marines: up at the castle ({at - clicked:.1f}s after the click, banners above the screen)")
            return at
        # up at the castle: the banners sit still, high on the screen (or well above where they were at the click:
        # the camera tilt differs from stage to stage)
        high = point is not None and (point[1] <= cfg.get("arrive_y", 0.20) * h
                                      or (start_y is not None and point[1] <= start_y - 0.03 * h))
        if high and last is not None and abs(point[0] - last[0]) + abs(point[1] - last[1]) <= 0.006 * rect["width"]:
            still += 1
            if still >= 3:
                at = time.monotonic()
                log(f"Marines: up at the castle ({at - clicked:.1f}s after the click)")
                return at
        else:
            still = 0
        last = point
        pause(0.08)
    log(f"Marines: didn't see you arrive at the castle (banners last seen at {seen}): starting the recording")
    return None


def castle_click(cfg, rect):
    """Marines stage start: right-click the top of the arch between the castle banners, wherever they are on screen
    (Click to Move then walks the party up to the castle). The banners can be hidden for a moment (skill effects,
    the countdown): look again for a few seconds. Never clicks blind: True if it clicked, False if not found."""
    for attempt in range(8):
        with mss.MSS() as s:
            img = grab(s, rect)
        point = find_castle_banners(img)
        if point is not None:
            log(f"Marines: castle banners found, right-clicking the arch between them {point}")
            clicked = right_click_at(rect["left"] + point[0], rect["top"] + point[1])
            cfg["clicked_at"] = clicked
            qs = cfg.get("click_qs") or []
            # Speedrun: your Qs (dashes) at the times you pressed them after the click, as [seconds after, held]
            for after, held in qs:
                pause(max(0.0, clicked + after - time.monotonic()))
                hold_key("q", held)
            # backup: still in the same place on screen 2s later = you didn't move (click ignored): once more
            if qs:
                pause(max(0.0, clicked + 2.3 - time.monotonic()))
            else:
                pause(2.0)
            with mss.MSS() as s2:
                again = find_castle_banners(grab(s2, rect))
            if again is not None and abs(again[0] - point[0]) + abs(again[1] - point[1]) < 0.015 * rect["width"]:
                log(f"Marines: not moving yet, right-clicking the castle again {again}")
                right_click_at(rect["left"] + again[0], rect["top"] + again[1], quick=True)
            if cfg.get("arrive_check"):
                cfg["arrived_at"] = castle_arrival(cfg, rect, clicked, start_y=point[1])
            return True
        pause(0.6)
    log("!! Marines: can't see the castle banners: not clicking (will look again)")
    return False


# --- rooftop gem farm (F6 with a "camps" mode): left-click the mob camps around the building one after another ---

CAMP_NAMES = ["top-left", "top-right", "right (single mob)", "bottom-right"]


def three_camps():
    """True for "3 Camps (Roof/Street)": its camps are just camp 1 / 2 / 3 (roof or street)."""
    return (SHARED.get("cfg") or {}).get("farm_mode", "sway") == "camps3"


def camp_name(i):
    """How the log names camp i: "camp 2" for 3 Camps (Roof/Street), "top-right camp" on the 4-camp roof."""
    return f"camp {[0, 1, 3].index(i) + 1}" if three_camps() and i in (0, 1, 3) else f"{CAMP_NAMES[i]} camp"


def farm_name():
    return "Camp farm" if three_camps() else "Rooftop farm"
DEFAULT_CAMPS = [[0.151, 0.362], [0.656, 0.085], [0.740, 0.325], [0.893, 0.818]]  # (from your recording)


def start_camp_setup():
    """Window button / command: save the camp spots one by one (mouse over the camp, F8). Only the camps the chosen
    mode uses: 3 camps = top-left, top-right, bottom-right; 4 camps (or not chosen yet) = all 4."""
    mode = (SHARED.get("cfg") or {}).get("farm_mode", "sway")
    CAMP_SETUP["order"] = [0, 1, 3] if mode == "camps3" else [0, 1, 2, 3]
    CAMP_SETUP["i"] = 0
    first = CAMP_SETUP["order"][0]
    log(f"Setting the camp spots ({len(CAMP_SETUP['order'])}): put the mouse on {'' if three_camps() else 'the '}{camp_name(first)} in "
        "Roblox and press F8.")


def save_camp_spot():
    order = CAMP_SETUP.get("order") or [0, 1, 2, 3]
    step = CAMP_SETUP["i"]
    i = order[step]
    hwnd = foreground_roblox() or find_roblox_window()
    rect = client_rect(hwnd) if hwnd else None
    if rect is None:
        log("!! Camp spots: can't see the Roblox window")
        return
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    fx, fy = (p.x - rect["left"]) / rect["width"], (p.y - rect["top"]) / rect["height"]
    if not (0 <= fx <= 1 and 0 <= fy <= 1):
        log("!! Camp spots: the mouse isn't over the Roblox window. Put it on the camp and press F8 again.")
        return
    camps = list((load_user_config() or {}).get("camps") or [list(c) for c in DEFAULT_CAMPS])
    camps[i] = [round(fx, 4), round(fy, 4)]
    save_user_config({"camps": camps})
    if SHARED.get("cfg") is not None:
        SHARED["cfg"]["camps"] = camps
    log(f"{camp_name(i)[0].upper() + camp_name(i)[1:]} saved ({step + 1}/{len(order)}).")
    if step + 1 < len(order):
        CAMP_SETUP["i"] = step + 1
        log(f"Now {'' if three_camps() else 'the '}{camp_name(order[step + 1])}: mouse on it, F8.")
    else:
        CAMP_SETUP["i"] = None
        log("All camp spots saved. " + ("Keep the camera as it is now, then F6." if three_camps() else
                                         "Stand on the roof, camera all the way out, then F6."))


def el_since(t):
    return time.monotonic() - t


def quick_click(x, y):
    """A fast left click on the game world (no slow hover like for buttons)."""
    check_stop()
    _mouse_to(x, y)
    pause(0.04)
    _mouse(1, 0, MOUSEEVENTF_MOVE)
    pause(0.03)
    _mouse(-1, 0, MOUSEEVENTF_MOVE)
    pause(0.03)
    _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.05)
    _mouse(0, 0, MOUSEEVENTF_LEFTUP)


def units_home(sct, rect):
    """How much green (your units' health bars + their arrival flash) is around your character, in the middle of
    the screen (the camera follows you). Near 0 while they're out fighting or idle; it jumps to hundreds the moment
    they dash back from a dead camp (measured on your recordings: 1-13 out, 80-1500 coming back)."""
    w, h = rect["width"], rect["height"]
    box = {"left": rect["left"] + int(0.39 * w), "top": rect["top"] + int(0.33 * h),
           "width": int(0.22 * w), "height": int(0.32 * h)}
    img = grab(sct, box)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return int(cv2.countNonZero(cv2.inRange(hsv, (38, 110, 110), (90, 255, 255))))


def camp_box(rect, x, y):
    """The area around a camp spot where hovering shows the enemies' red health bars (they sit above the enemies,
    so the box reaches well above the spot). Sized to the window, so any zoom / window size works."""
    w, h = rect["width"], rect["height"]
    x0 = max(rect["left"], int(x - 0.08 * w))
    y0 = max(rect["top"], int(y - 0.22 * h))
    x1 = min(rect["left"] + w, int(x + 0.08 * w))
    y1 = min(rect["top"] + h, int(y + 0.05 * h))
    return {"left": x0, "top": y0, "width": max(1, x1 - x0), "height": max(1, y1 - y0)}


def red_bars(sct, rect, box):
    """Bright red pixels in the box (the enemies' health bars), scaled to a 1920x1010 window. Measured on your
    video: 0 on an empty or not-hovered camp, 166-417 while the mouse is over a live one."""
    hsv = cv2.cvtColor(grab(sct, box), cv2.COLOR_BGR2HSV)
    red = cv2.countNonZero(cv2.inRange(hsv, (0, 150, 170), (5, 255, 255))) + \
        cv2.countNonZero(cv2.inRange(hsv, (170, 150, 170), (179, 255, 255)))
    return red * (1920 * 1010) / max(1, rect["width"] * rect["height"])


def camp_alive(sct, rect, x, y, before):
    """Hover the camp (no click): a live camp shows its red health bars, the yellow outline and ATTACK under the
    mouse; an empty spot shows nothing. `before` = the red in that box while the mouse was elsewhere (so red
    things in the scene don't count). True / False."""
    box = camp_box(rect, x, y)
    _mouse_to(x, y)
    pause(0.04)
    _mouse(1, 0, MOUSEEVENTF_MOVE)    # (a small wiggle: Roblox notices the hover)
    pause(0.03)
    _mouse(-1, 0, MOUSEEVENTF_MOVE)
    best = 0.0
    for _ in range(3):                # (the bars take a moment to show)
        pause(0.07)
        best = max(best, red_bars(sct, rect, box) - before)
        if best >= 40:
            return True
    return False


def combat_strip(sct, rect):
    """(in_combat, leaving): the "In combat" pill at the top (pink outline) and the "Leaving combat" countdown
    ring under it (yellow). On your recordings: pill ~750 pink pixels in combat, ~140 out; ring ~100 yellow."""
    w, h = rect["width"], rect["height"]
    box = {"left": rect["left"] + int(0.44 * w), "top": rect["top"] + int(0.005 * h),
           "width": int(0.13 * w), "height": int(0.145 * h)}
    hsv = cv2.cvtColor(grab(sct, box), cv2.COLOR_BGR2HSV)
    bh, bw = hsv.shape[:2]
    pill = hsv[:int(bh * 0.45), :int(bw * 0.92)]
    pink = cv2.countNonZero(cv2.inRange(pill, (160, 120, 120), (179, 255, 255))) + \
        cv2.countNonZero(cv2.inRange(pill, (0, 120, 120), (4, 255, 255)))
    ring = hsv[int(bh * 0.45):, int(bw * 0.46):]
    yellow = cv2.countNonZero(cv2.inRange(ring, (18, 140, 170), (35, 255, 255)))
    scale = (1920 * 1010) / max(1, w * h)  # (the counts above were measured on a 1920x1010 window)
    return pink * scale > 400, yellow * scale > 30


def afk_screen_spot(sct, rect):
    """The game's "AFK MODE" screen ("Click anywhere to continue", "Rejoining in ..."): where to click to close
    it, or None if it isn't up. Reads only the middle strip, so it's quick."""
    w, h = rect["width"], rect["height"]
    box = {"left": rect["left"] + int(0.25 * w), "top": rect["top"] + int(0.12 * h),
           "width": int(0.5 * w), "height": int(0.75 * h)}
    lines = read_lines(grab(sct, box))
    hit = logic.has_phrase(lines, "click anywhere to continue", 0.8) or logic.has_phrase(lines, "afk mode", 0.85)
    if not hit:
        return None
    x0, y0, x1, y1 = hit[1]
    return box["left"] + (x0 + x1) // 2, box["top"] + (y0 + y1) // 2


def focus(hwnd):
    """Bring the Roblox window to the front (Windows only lets the foreground process do that: a synthetic Alt
    tap lifts the lock). True once it is in front."""
    check_stop()
    if user32.GetForegroundWindow() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)

    def took():
        for _ in range(15):
            if user32.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.01)
        return False

    alt = 0x38  # the Alt key's scan code
    for attempt in range(3):
        if attempt < 2:
            _send(_key_input(alt, 0), _key_input(alt, KEYEVENTF_KEYUP))
            user32.SetForegroundWindow(hwnd)
        else:
            fg_thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
            me = kernel32.GetCurrentThreadId()
            attached = fg_thread and fg_thread != me and user32.AttachThreadInput(me, fg_thread, True)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            if attached:
                user32.AttachThreadInput(me, fg_thread, False)
            if not took():
                user32.SwitchToThisWindow(hwnd, True)
        if took():
            return True
    return False


# --- reading the screen ------------------------------------------------------------------------------------------

OCR_DET_MAX_SIDE = 960
OCR_MAX_BOX_RATIO = 14
_ocr = None


def ocr_engine():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR(det_limit_type="max", intra_op_num_threads=2, inter_op_num_threads=1)
    return _ocr


def read_lines(img):
    """OCR an image; returns the short text lines found as (text, (x0, y0, x1, y1)), in reading order."""
    engine = ocr_engine()
    scale = min(1.0, OCR_DET_MAX_SIDE / max(img.shape[:2]))
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else img
    boxes, _ = engine(small, use_cls=False, use_rec=False)
    crops, rects = [], []
    for box in boxes or []:
        pts = np.asarray(box, dtype=np.float32) / scale
        x0, y0 = (int(v) for v in np.maximum(np.floor(pts.min(0)).astype(int) - 2, 0))
        x1, y1 = (int(v) for v in np.ceil(pts.max(0)).astype(int) + 2)
        crop = img[y0:y1, x0:x1]  # read from the full-size picture: sharper than the shrunken copy
        if crop.size and crop.shape[1] / crop.shape[0] <= OCR_MAX_BOX_RATIO:
            crops.append(crop)
            rects.append((x0, y0, x1, y1))
    if not crops:
        return []
    results, _ = engine.text_rec(crops)
    return [(text, rect) for (text, conf, *_), rect in zip(results, rects) if conf >= 0.5]


def read_hud(img):
    """The top bar ("Raid - Stage 1" and the enemies / time / area pills): the top-centre band, enlarged (the
    digits are small), read on its own."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(0.33 * w), int(0.02 * h), int(0.67 * w), int(0.16 * h)
    band = cv2.resize(img[y0:y1, x0:x1], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    lines = read_lines(band)
    hud = logic.parse_hud(lines)
    if hud["title"] and hud["enemies"] is None:
        # the skull pill on its own, enlarged more (the number is tiny and the skull confuses the reader)
        bh, bw = band.shape[:2]
        pill = band[int(0.38 * bh):, : int(0.40 * bw)]
        big = cv2.resize(pill, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        hud["enemies"] = logic.enemies_from_lines(read_lines(big))
    return hud, lines


def find_green(img):
    """The green "Next Stage" button, by its colour: centre (x, y) or None."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(0.36 * w), int(0.24 * h), int(0.64 * w), int(0.37 * h)
    sub = img[y0:y1, x0:x1].astype(int)
    b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
    mask = (g > 200) & (r < 120) & (b < 120) & (g - r > 100)
    if mask.sum() < 300:
        return None
    ys, xs = np.nonzero(mask)
    return int(x0 + (xs.min() + xs.max()) / 2), int(y0 + (ys.min() + ys.max()) / 2)


def find_yellow(img):
    """The yellow "Retry" button, by its colour: centre (x, y) or None."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(0.45 * w), int(0.6 * h), int(0.8 * w), int(0.9 * h)
    sub = img[y0:y1, x0:x1].astype(int)
    b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
    mask = (r > 230) & (g > 190) & (b < 90)
    if mask.sum() < 800:
        return None
    ys, xs = np.nonzero(mask)
    return int(x0 + (xs.min() + xs.max()) / 2), int(y0 + (ys.min() + ys.max()) / 2)


def red_share(img):
    """Share of the arena floor (middle of the picture) that is tinted strongly red: the game does this while
    an area still has enemies. (About 0.5 then, under 0.01 otherwise.)"""
    h, w = img.shape[:2]
    sub = img[int(0.45 * h):int(0.78 * h), int(0.2 * w):int(0.8 * w)].astype(int)
    b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
    return float(((r > 200) & (g < 125) & (b < 110) & (r - g > 100)).mean())


def grab(sct, rect):
    check_stop()
    return cv2.cvtColor(np.asarray(sct.grab(rect)), cv2.COLOR_BGRA2BGR)


class FarmEye:
    """Remembers the street at the farm's starting spot (a grid of small patches) and later measures how far the
    picture has slid since, in pixels. Positive = the scene moved right = the character is LEFT of the start.
    Each patch votes, the middle vote wins, so moving units and tall-building parallax can't fool it."""
    COLS = ((0.15, 0.35), (0.35, 0.55), (0.55, 0.75), (0.75, 0.95))
    ROWS = ((0.05, 0.30), (0.30, 0.55), (0.55, 0.80))  # (no left menu, no bottom bar)
    SHRINK = 0.25  # matching is done on a quarter-size picture, it is plenty and fast

    def __init__(self, gray):
        self.width = gray.shape[1]
        small = self.small(gray)
        h, w = small.shape
        self.patches = []
        for x0, x1 in self.COLS:
            for y0, y1 in self.ROWS:
                px, py = int(w * x0), int(h * y0)
                patch = small[py:int(h * y1), px:int(w * x1)].copy()
                if patch.std() > 6:  # flat patches (empty road) match anything
                    self.patches.append((px, patch))

    def small(self, gray):
        return cv2.resize(gray, None, fx=self.SHRINK, fy=self.SHRINK, interpolation=cv2.INTER_AREA)

    def offset(self, gray):
        """(dx in full-size pixels, how many patches agree on it). Under 3 agreeing = not trustworthy."""
        small = self.small(gray)
        votes = []
        for px, patch in self.patches:
            _, best, _, loc = cv2.minMaxLoc(cv2.matchTemplate(small, patch, cv2.TM_CCOEFF_NORMED))
            if best >= 0.5:
                votes.append((loc[0] - px) / self.SHRINK)
        if not votes:
            return 0.0, 0
        mid = float(np.median(votes))
        agree = [v for v in votes if abs(v - mid) <= 0.3 * abs(mid) + 24]
        return (float(np.median(agree)) if agree else 0.0), len(agree)


# --- the console -------------------------------------------------------------------------------------------------

COLOR = False
PROMPT = "Champions> "
PROMPT_ON = False
typed = ""
SCREEN_LOCK = threading.RLock()
COMMANDS = collections.deque()


def paint(text, code):
    return f"\x1b[{code}m{text}\x1b[0m" if COLOR else text


def _clear_prompt_line():
    sys.stdout.write("\r\x1b[2K" if COLOR else "\r" + " " * (len(PROMPT) + len(typed) + 1) + "\r")


def _draw_prompt():
    sys.stdout.write(paint(PROMPT, "1;96") + typed)


def say(*lines):
    with SCREEN_LOCK:
        if PROMPT_ON:
            _clear_prompt_line()
        for line in lines:
            sys.stdout.write(line + "\n")
        if PROMPT_ON:
            _draw_prompt()
        sys.stdout.flush()


def style(msg):
    if msg.startswith("!!"):
        return paint(msg, "91")
    if "Raid #" in msg and "done" in msg:
        return paint(msg, "1;92")
    if msg.startswith(("Card picked", "Cards:")):
        return paint(msg, "96")
    if msg.startswith("Bot is ON"):
        return paint(msg, "1;92")
    if msg.startswith("Bot is OFF"):
        return paint(msg, "1;91")
    return msg


def log(msg):
    now = time.time()
    stamp = f"[{time.strftime('%H:%M:%S', time.localtime(now))}]"
    say(paint(stamp, "90") + " " + style(msg))
    try:
        GUI_LOG.put_nowait((stamp, msg))
    except queue.Full:
        pass
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))}] {msg}\n")
    except OSError:
        pass


def _read_command():
    global typed
    while msvcrt.kbhit():
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):  # function/arrow keys (F7 too) come as two codes: ignore
            msvcrt.getwch()
            continue
        if ch in ("\r", "\n"):
            if not typed.strip():
                continue
            line, typed = typed.strip(), ""
            sys.stdout.write("\n")
            sys.stdout.flush()
            return line
        if ch == "\x08":
            if typed:
                typed = typed[:-1]
                sys.stdout.write("\b \b")
        elif ch == "\x1b":
            typed = ""
            _clear_prompt_line()
            _draw_prompt()
        elif ch.isprintable():
            typed += ch
            sys.stdout.write(ch)
        sys.stdout.flush()
    return None


def typing_thread():
    """Reads what you type on its own, so it shows at once even while the main loop is busy."""
    while True:
        try:
            if PROMPT_ON:
                with SCREEN_LOCK:
                    line = _read_command()
                if line is not None:
                    COMMANDS.append(line)
        except Exception:
            pass
        time.sleep(0.02)


def set_title():
    state = "FARM" if FARMING else "ON" if ENABLED else "OFF"
    kernel32.SetConsoleTitleW(f"Anime Champions raid bot - {state}   (F7 raid, F6 farm sway)")


def prepare_console():
    """Clicking inside a console starts a text selection that freezes the program: turn that off, add colours."""
    global COLOR, PROMPT_ON
    handle = kernel32.GetStdHandle(-10 & 0xFFFFFFFF)
    mode = wintypes.DWORD()
    if handle and kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        kernel32.SetConsoleMode(handle, (mode.value & ~0x0040 & ~0x0010) | 0x0080)
        out = kernel32.GetStdHandle(-11 & 0xFFFFFFFF)
        out_mode = wintypes.DWORD()
        if out and kernel32.GetConsoleMode(out, ctypes.byref(out_mode)):
            COLOR = bool(kernel32.SetConsoleMode(out, out_mode.value | 0x0004))
        PROMPT_ON = sys.stdin.isatty() and sys.stdout.isatty()
    set_title()


HELP = [
    ("on / off", "turn the bot on or off (F7 does the same from any window; it also stops whatever it is doing)"),
    ("F6 / farm", "gem-farm sway (not the raid): hold A 1s, wait 3s, hold D the exact same time, wait 3s, repeat. F6 starts/stops it; "
                  "F6 and F7 never run together. farm hold 1.2 / farm wait 4 change the times"),
    ("status", "what it is doing and how many raids it has finished"),
    ("look", "what the bot sees in the Roblox window right now (for checking the screen reading)"),
    ("shot", "save a picture and what was read from it, into the debug folder (send me these if something is off)"),
    ("speed 1.1", "walk 10% longer everywhere (slower character); speed 0.9 = shorter; speed 1 = as recorded"),
    ("cards", "the card priority list and every card seen so far (with its number)"),
    ("prio 1 2 3 4", "set the card priority by those numbers, best first (e.g. prio 1 2 3 4 5); cards you leave out = random; prio reset = back to the default"),
    ("debug on / off", "print what is read every look"),
    ("help", "this list"),
]


FONT = {
    "X": ["#...#", ".#.#.", "..#..", ".#.#.", "#...#"],
    "I": ["#####", "..#..", "..#..", "..#..", "#####"],
    "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#"],
    "R": ["####.", "#...#", "####.", "#..#.", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", ".###."],
    "S": [".####", "#....", ".###.", "....#", "####."],
    "A": [".###.", "#...#", "#####", "#...#", "#...#"],
}


def banner(text="XINROSA"):
    rows = ["  ".join(FONT[ch][r] for ch in text).replace("#", "\u2588").replace(".", " ") for r in range(5)]
    return ["", paint("   M A D E   B Y", "1;95")] + [paint("   " + row, "1;95") for row in rows]


KNOWN_CARDS = [  # (name, words the card screen shows, what it does): numbers in "prio" refer to this list
    ("Elemental Fury (super effective x4)", ["elemental fury", "super effective"],
     "Super effective (elemental advantage) hits deal 4x damage instead of 2x."),
    ("Killer Instinct (crit x6)", ["killer instinct", "critical hits"],
     "Critical hits deal 6x damage instead of 3x."),
    ("Giant Slayer (+50% boss damage)", ["giant slayer", "damage to bosses"],
     "Deal 50% more boss damage."),
    ("Mend (healing doubled)", ["mend", "healing on your", "is doubled"],
     "Healing on champions is doubled."),
    ("Second Wind (revive)", ["second wind"],
     "Fully heals and revives your team, once."),
    ("Antidote", ["antidote"], "Champions are immune to burn, poison and bleed."),
    ("Steady Footing", ["steady footing"], "Cannot be knocked back or stunned."),
    ("Shackles", ["shackles"], "Enemies move at a slower speed."),
    ("Showdown", ["showdown"], "Champions are energized for the entire boss fight."),
    ("Grievous Wounds", ["grievous wound"], "Enemies cannot heal."),
    ("Overload", ["overload"], "Deal 50% more damage."),
    ("No Respite", ["no respite"], "Debuffs on enemies never expire (except stun)."),
    ("Quickcast", ["quickcast", "quick cast"], "50% faster ultimate."),
    ("Behind the Shield", ["behind the shield"], "Your Shielded champions deal 50% more damage."),
    ("Finisher", ["finisher"], "Your Slayers deal double damage to enemies below half health."),
    ("Triage", ["triage"], "Your Supports' abilities come back 50% faster."),
]

CARDS_SEEN_FILE = ROOT / "cards_seen.txt"   # every card the bot has seen, with its text (send it to XinRosa)
CARD_TEXTS_FILE = ROOT / "card_texts.json"  # the same, for the Cards window (shows the game's real description)


def record_cards(texts):
    """Every card pick: note each card's name and description as the game shows it (no extra waiting: it uses
    what was already read to pick). One entry per card, kept up to date in cards_seen.txt; cards that aren't on
    the bot's list are marked NEW. The Cards window shows these real descriptions."""
    try:
        saved = json.loads(CARD_TEXTS_FILE.read_text(encoding="utf-8")) if CARD_TEXTS_FILE.exists() else {}
    except (OSError, ValueError):
        saved = {}
    custom = []
    try:
        custom = [n for n in load_user_config().get("custom_cards", []) if isinstance(n, str)]
    except Exception:
        pass
    entries = [(name, words, desc) for name, words, desc in KNOWN_CARDS] + [(n, [n.lower()], "") for n in custom]
    changed = False
    for text in texts:
        clean = " ".join(text.split())
        norm = logic.normalize(clean)
        if len(norm) < 6:
            continue
        name = next((n for n, words, _ in entries
                     if any(logic.phrase_score(logic.normalize(w), norm) >= (0.9 if len(w) <= 5 else 0.82)
                            for w in words)), None)
        if name is None and len(clean.split()) < 3:
            continue   # a card always has a name AND a description: a lone word is something else (a unit's name)
        if name is None:  # not on the list: use the first words (the card's name) as its key
            name = "NEW: " + " ".join(clean.split()[:3])
            if any(k.startswith("NEW: ") and logic.normalize(k[5:]) == logic.normalize(name[5:]) for k in saved):
                continue
        old = saved.get(name)
        if old is not None and len(clean) <= len(old):
            continue           # already have it (keep the fullest read)
        saved[name] = clean
        changed = True
        if old is None:
            log(("New card seen" if name.startswith("NEW: ") else "Card text saved") + f" to cards_seen.txt: {clean[:90]}")
    if not changed:
        return
    try:
        CARD_TEXTS_FILE.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
        lines = ["Cards the bot has seen (name, then the text the game shows). NEW = not on the bot's list yet.",
                 f"Updated {time.strftime('%Y-%m-%d %H:%M')}", ""]
        for name in sorted(saved, key=lambda n: (not n.startswith("NEW: "), n.lower())):
            lines.append(f"{name}\n    {saved[name]}\n")
        CARDS_SEEN_FILE.write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass


def card_list_lines(cfg):
    order = [c["name"] for c in cfg["cards"]]
    lines = ["  Card priority right now (first match wins; none of them: a random card):"]
    lines += [f"    {i + 1}. {n}" for i, n in enumerate(order)] or ["    (empty: always random)"]
    lines.append("")
    lines.append("  All cards seen so far, with what they do (numbers are for the prio command):")
    for i, (name, _, what) in enumerate(KNOWN_CARDS):
        pos = order.index(name) + 1 if name in order else None
        lines.append(f"    [{i + 1}] {name}" + (f"   <- priority #{pos}" if pos else ""))
        lines.append(f"         {what}")
    lines.append("")
    lines.append("  Change it: prio 1 2 3 4   (numbers in [ ], best first)   |   prio reset   |   a card not in the list yet: "
                 "tell the developer its name")
    return lines


def set_card_priority(cfg, tokens):
    """tokens: numbers from the [ ] list or part of a card name. Returns (ok, message)."""
    chosen = []
    for tok in tokens:
        tok = tok.strip(",").lower()
        if not tok:
            continue
        if tok.isdigit():
            idx = int(tok) - 1
            if not 0 <= idx < len(KNOWN_CARDS):
                return False, f"There is no card [{tok}]. Type cards to see the numbers."
        else:
            hits = [i for i, (n, _, _) in enumerate(KNOWN_CARDS) if tok in n.lower()]
            if len(hits) != 1:
                return False, f"'{tok}' doesn't match exactly one card. Use the numbers from cards."
            idx = hits[0]
        if idx not in chosen:
            chosen.append(idx)
    if not chosen:
        return False, "Usage: prio 1 2 3 4   (numbers from the cards list, best first)"
    new = [{"name": KNOWN_CARDS[i][0], "words": list(KNOWN_CARDS[i][1])} for i in chosen]
    cfg["cards"] = new  # (the brain reads cfg["cards"] every time)
    save_user_config({"cards": new})
    return True, "Card priority is now: " + " > ".join(KNOWN_CARDS[i][0].split(" (")[0] for i in chosen) + " > random"


def help_lines():
    width = max(len(k) for k, _ in HELP)
    return banner() + ["", paint("  Anime Champions raid bot", "1;96"),
            "  Start a raid yourself, then press F7 (or type on). While it is ON it uses your keyboard and mouse, so",
            "  leave the PC alone; F7 stops it at once.", ""] + [f"  {paint(k.ljust(width), '1')}   {v}" for k, v in HELP] + [""]


# --- config and stats --------------------------------------------------------------------------------------------

def load_user_config():
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_user_config(changes):
    user = load_user_config() or {}
    user.update(changes)
    CONFIG_FILE.write_text(json.dumps(user, indent=2) + "\n", encoding="utf-8")


def load_stats():
    try:
        return json.loads(STATS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"raids": 0}


# --- Discord webhook ---------------------------------------------------------------------------------------------

WEBHOOK = {"since": 0, "last": 0.0, "streak": 0, "progress": 0.0, "stuck_told": False, "on_at": None,
           "on_total": 0.0}


def webhook_ok(url):
    return isinstance(url, str) and re.match(r"https://(ptb\.|canary\.)?discord(app)?\.com/api/webhooks/\d+/[\w-]+",
                                             url.strip()) is not None


def wl_text(d):
    """(wins, losses, win %, raids per hour, average raid) as text, like the window's WIN / LOSS panel."""
    wins, losses = d.get("wins", 0), d.get("losses", 0)
    pct = f"{round(100 * wins / (wins + losses))}%" if wins + losses else "-"
    rph = f"{3600 * d['cycles'] / d['cycle_secs']:.1f}" if d.get("cycles") and d.get("cycle_secs") else "-"
    avg = d.get("raid_secs", 0) / d["timed"] if d.get("timed") else None
    avg = f"{int(avg // 60)}:{int(avg % 60):02d}" if avg else "-"
    return str(wins), str(losses), pct, rph, avg


def webhook_post(url, payload, image=None):
    """Sends one message to the Discord webhook (in the background: the bot never waits for it)."""
    def go():
        boundary = uuid.uuid4().hex
        parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
                 f'Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n'.encode()]
        if image is not None:
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="files[0]"; filename="raid.jpg"\r\n'
                         f'Content-Type: image/jpeg\r\n\r\n'.encode() + image + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        req = urllib.request.Request(url.strip(), data=b"".join(parts), method="POST", headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "ChampionsRaidBot (https://github.com/janette16/champions-bot, 1)"})
        try:
            urllib.request.urlopen(req, timeout=20).close()
        except urllib.error.HTTPError as e:
            log(f"!! Webhook: Discord said {e.code}" + (" (the webhook URL is wrong or was deleted)"
                                                         if e.code in (401, 404) else ""))
        except Exception as e:
            log(f"!! Webhook: couldn't send ({type(e).__name__}: no internet?)")
    threading.Thread(target=go, daemon=True, name="webhook").start()


def webhook_shot(hwnd):
    """The Roblox window as a JPEG (bytes), or None."""
    try:
        rect = client_rect(hwnd) if hwnd else None
        if not rect:
            return None
        with mss.MSS() as s:
            img = cv2.cvtColor(np.asarray(s.grab(rect)), cv2.COLOR_BGRA2BGR)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return buf.tobytes() if ok else None
    except Exception:
        return None


def raid_title(brain):
    """ "Raid update - 68 raids · Curse City Tier 10 (Default)" (raid, tier and path of the last counted raid)."""
    title = f"Raid update - {brain.runs} raids"
    if getattr(brain, "last_raid", None):
        tier = getattr(brain, "last_tier", None)
        title += f" · {brain.last_raid}" + (f" Tier {tier}" if tier else "") + \
                 (f" ({brain.last_path})" if brain.last_path else "")
    return title


def loss_kinds(d):
    """(defeats, out of time) from session / all-time counts."""
    losses, timeouts = d.get("losses", 0), d.get("timeouts", 0)
    return max(0, losses - timeouts), timeouts


def webhook_send(cfg, title, colour, hwnd=None, text=None, force_shot=False):
    """A short message with the stats (this session, then all time in small grey text) and, if wanted, a
    screenshot. Plain lines, not fields: Discord on a phone puts every field on its own lines."""
    url = cfg.get("webhook_url", "")
    if not webhook_ok(url):
        return False
    brain, stats = SHARED.get("brain"), SHARED.get("stats") or {}
    session = brain.session if brain is not None else {}
    wins, losses, pct, rph, avg = wl_text(session)
    rows = [text] if text else []
    rows.append(f"✅ **{wins}** W · ❌ **{losses}** L · **{pct}**")
    defeats, late = loss_kinds(session)
    rows.append(f"☠ {defeats} defeated · ⌛ {late} out of time/broke")   # (always shown, 0 included)
    rows.append(f"🗝 **{session.get('keys', 0)}** keys obtained · **{session.get('keys_used', 0)}** used")
    rows.append(f"⚡ **{rph}** raids/h · ⏱ **{avg}** avg")
    when = []
    secs = int(session_seconds())
    if secs > 0:
        when.append(f"🕐 Session **{secs // 3600}h {secs % 3600 // 60:02d}m**" if secs >= 3600 else
                    f"🕐 Session **{secs // 60}m {secs % 60:02d}s**")
    if brain is not None and brain.last_run_seconds:
        last = brain.last_run_seconds
        how = {"win": "Won", "lost": "Defeated", "timeout": "Out of time/broke"}.get(brain.last_result, "Done")
        when.append(f"{how} in {int(last // 60)}m{int(last % 60):02d}s")
    if when:
        rows.append(" · ".join(when))
    a_wins, a_losses, a_pct, _, _ = wl_text(stats)
    a_def, a_late = loss_kinds(stats)
    a_kinds = f" (☠{a_def} ⌛{a_late})"
    rows.append(f"-# All time: {a_wins} W · {a_losses} L{a_kinds} · {a_pct} · 🗝 {stats.get('keys', 0)} obtained · {stats.get('keys_used', 0)} used · "
                f"{stats.get('raids', 0)} raids")
    embed = {"title": title, "color": colour, "description": "\n".join(rows),
             "footer": {"text": "Champions Raid Bot - by XinRosa"},
             "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if callable(hwnd):
        hwnd = hwnd()
    image = webhook_shot(hwnd) if (cfg.get("webhook_shot", True) or force_shot) else None
    if image is not None:
        embed["image"] = {"url": "attachment://raid.jpg"}
    webhook_post(url, {"embeds": [embed]}, image)   # (the name / picture: the webhook's own, set in Discord)
    return True


def webhook_test():
    """The Test button in Tune: one message now, with a screenshot if Roblox is open."""
    cfg = SHARED.get("cfg") or {}
    if not webhook_ok(cfg.get("webhook_url", "")):
        log("!! Webhook: paste a Discord webhook URL first (https://discord.com/api/webhooks/...)")
        return
    hwnd = find_roblox_window()
    webhook_send(cfg, "Test: the bot can post here", 0xFFB020, hwnd,
                 text="This is where your raid updates will show up." + ("" if hwnd else " (Roblox isn't open, "
                                                                          "so no screenshot)"), force_shot=True)
    log("Webhook: test message sent - check your Discord channel")


def result_colour(brain):
    """The stripe on the left of the message: green = won, red = defeat, orange = out of time."""
    return {"lost": 0xFF6B6B, "timeout": 0xFFB020}.get(getattr(brain, "last_result", None), 0x7EE081)


def webhook_after_raid(cfg, brain, hwnd):
    """After each counted raid: the regular update (every N raids) and the losses-in-a-row alert."""
    if not webhook_ok(cfg.get("webhook_url", "")):
        return
    WEBHOOK["progress"] = time.monotonic()
    WEBHOOK["stuck_told"] = False
    if brain.last_result in ("lost", "timeout"):
        WEBHOOK["streak"] += 1
        if WEBHOOK["streak"] == 3 and cfg.get("webhook_alerts", True):
            webhook_send(cfg, "⚠️ 3 losses in a row", 0xFF6B6B, hwnd, force_shot=True)
    elif brain.last_result == "win":
        WEBHOOK["streak"] = 0
    if cfg.get("webhook_mode", "raids") == "raids":
        WEBHOOK["since"] += 1
        if WEBHOOK["since"] >= max(1, int(cfg.get("webhook_raids", 5) or 5)):
            WEBHOOK["since"] = 0
            webhook_send(cfg, raid_title(brain), result_colour(brain), hwnd)
    else:
        # every N minutes: once the time is up, sent here at the next results screen (screenshot of the result)
        every = max(1.0, float(cfg.get("webhook_minutes", 30) or 30)) * 60
        if time.monotonic() - WEBHOOK["last"] >= every:
            WEBHOOK["last"] = time.monotonic()
            webhook_send(cfg, raid_title(brain), result_colour(brain), hwnd)


def webhook_tick(cfg, hwnd):
    """While the bot runs: the 'nothing finished for 15 minutes' alert (its screenshot shows what it's stuck on)."""
    if not webhook_ok(cfg.get("webhook_url", "")):
        return
    now = time.monotonic()
    if (cfg.get("webhook_alerts", True) and not WEBHOOK["stuck_told"] and WEBHOOK["progress"]
            and now - WEBHOOK["progress"] > 15 * 60):
        WEBHOOK["stuck_told"] = True
        webhook_send(cfg, "⚠️ No raid finished for 15 minutes", 0xFF6B6B, hwnd,
                     text="It may be stuck: have a look.", force_shot=True)


def session_seconds():
    """How long the raid bot has been ON since the window opened (or since Reset): every on-stretch added up, so it
    goes with the raid count. Paused while the bot is off."""
    run = time.monotonic() - WEBHOOK["on_at"] if WEBHOOK["on_at"] is not None else 0.0
    return WEBHOOK["on_total"] + run


def session_reset():
    """Reset (the WIN / LOSS panel): session time starts again from 0."""
    WEBHOOK["on_total"] = 0.0
    if WEBHOOK["on_at"] is not None:
        WEBHOOK["on_at"] = time.monotonic()


def webhook_off():
    """The bot was switched off: bank this on-stretch into the session time."""
    if WEBHOOK["on_at"] is not None:
        WEBHOOK["on_total"] += time.monotonic() - WEBHOOK["on_at"]
        WEBHOOK["on_at"] = None


def webhook_on():
    """The bot was switched on: the timers start now."""
    WEBHOOK["last"] = time.monotonic()
    if WEBHOOK["on_at"] is None:
        WEBHOOK["on_at"] = time.monotonic()   # (session time: this on-stretch, added to the earlier ones)
    WEBHOOK["progress"] = time.monotonic()
    WEBHOOK["stuck_told"] = False
    WEBHOOK["streak"] = 0


# --- doing what the brain says -----------------------------------------------------------------------------------

class Runner:
    def __init__(self):
        self.hwnd = None
        self.told_missing = 0.0
        self.last_look = None

    def window(self):
        if self.hwnd is None or not user32.IsWindowVisible(self.hwnd):
            self.hwnd = find_roblox_window()
        return self.hwnd

    def execute(self, actions, rect):
        for action in actions:
            check_stop()
            if not focus(self.hwnd):
                log("!! Couldn't bring the Roblox window to the front: skipping that action")
                return
            kind = action[0]
            if kind == "click":
                x, y = action[1]
                click_at(rect["left"] + x, rect["top"] + y)
            elif kind == "walk":
                for key, seconds in action[1]:
                    hold_key(key, seconds)
                    pause(0.05)
            elif kind == "timed":
                play_timed(action[1])
            elif kind == "lantern":
                lantern_then(action[1], rect)
            elif kind == "press":
                tap_key(action[1])
            elif kind == "prep":
                prep_corner(action[1])
                pause(0.2)
            elif kind == "castle":
                action[1]["found"] = castle_click(action[1], rect)
            elif kind == "cannon":
                action[1]["found"], action[1]["arrived"] = cannon_click(action[1], rect)


def describe(obs):
    hud = obs.hud
    title = hud["title"]
    shown = "none" if not title else "Boss" if title[0] == "boss" else f"Stage {title[1]}"
    return f"bar: {shown}, enemies {hud['enemies']}, area {hud['area']}, time {hud['timer']}"


def save_shot(img, obs, lines, hud_lines):
    DEBUG_DIR.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    cv2.imwrite(str(DEBUG_DIR / f"shot_{stamp}.png"), img)
    with open(DEBUG_DIR / f"shot_{stamp}.txt", "w", encoding="utf-8") as f:
        f.write(describe(obs) + "\n\n-- top bar lines --\n")
        for text, rect in hud_lines:
            f.write(f"{rect}  {text}\n")
        f.write("\n-- all lines --\n")
        for text, rect in lines:
            f.write(f"{rect}  {text}\n")
    return f"debug/shot_{stamp}.png"


LAST_FULL_READ = [0.0]


def look(sct, runner, brain, cfg, shot=False):
    """One look at the window: reading only, no clicks. Returns the Observation (or None)."""
    hwnd = runner.window()
    if hwnd is None:
        return None, None, None, None
    rect = client_rect(hwnd)
    if rect is None:
        return None, None, None, None
    if not is_uncovered(hwnd, rect) and not focus(hwnd):
        return None, None, None, None
    time.sleep(0.02)
    img = grab(sct, rect)
    if getattr(brain, "fast_gate", None) and time.monotonic() - LAST_FULL_READ[0] < 1.5:
        lines = []   # (Speedrun, waiting for the area counter: only the top bar, read quickly; the whole screen
                     #  is still read every 1.5s so a results / defeat screen is never missed)
    else:
        lines = read_lines(img)
        LAST_FULL_READ[0] = time.monotonic()
    hud, hud_lines = read_hud(img)
    h, w = img.shape[:2]
    obs = logic.Observation(lines, hud, (w, h), time.monotonic(),
                            green=lambda: find_green(img), yellow=lambda: find_yellow(img),
                            red=lambda: red_share(img))
    return obs, rect, img, (lines, hud_lines)


def look_command(sct, runner, brain, cfg):
    obs, rect, img, both = look(sct, runner, brain, cfg)
    if obs is None:
        say("  I can't see a Roblox window (open it, don't minimize it).")
        return
    lines, hud_lines = both
    say(f"  Window {obs.size[0]}x{obs.size[1]}.  {describe(obs)}")
    checks = [("Choose a card", "cards"), ("Next Stage", "next stage"), ("Click to continue", "click to continue"),
              ("Raid Completed / Retry", "retry"), ("VICTORY", "victory"), ("Stage Completed", "stage completed")]
    found = [name for name, phrase in checks if logic.has_phrase(obs.lines, phrase, 0.8)]
    say("  Screens it recognizes right now: " + (", ".join(found) if found else "none of the raid screens"))
    cards = logic.find_cards(obs.lines, obs.size) if logic.has_phrase(obs.lines, "choose a card", 0.75) else []
    for c in cards:
        rank = logic.card_rank(c, runner.cfg["cards"])
        say(f"    card: {c['text'][:70]!r}   -> " + (f"#{rank + 1} on your list" if rank is not None else "not on your list"))
    say(f"  ({len(lines)} text lines read; 'shot' saves them to the debug folder)")


# --- the main loop -----------------------------------------------------------------------------------------------

def main():
    global ENABLED, PROMPT_ON
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--look", action="store_true", help="look at the Roblox window once and say what is seen")
    args = parser.parse_args()

    prepare_console()
    cfg = logic.merged_config(load_user_config())
    if load_user_config() is None:
        CONFIG_FILE.write_text('{\n  "walk_scale": 1.0\n}\n', encoding="utf-8")  # only YOUR settings; the rest is built in
    brain = logic.Brain(cfg)
    runner = Runner()
    runner.cfg = cfg
    stats = load_stats()
    SHARED.update(brain=brain, cfg=cfg, stats=stats)

    if args.look:
        PROMPT_ON = False
        print("Loading OCR...")
        ocr_engine()
        with mss.MSS() as sct:
            look_command(sct, runner, brain, cfg)
        return

    say(*help_lines())
    log("Loading OCR (the first start takes a moment)...")
    ocr_engine()
    log("Bot is OFF. Start a raid, then press F7 (or type on).")
    SHARED["ready"] = True
    set_title()
    threading.Thread(target=watch_f7, daemon=True, name="F7").start()
    threading.Thread(target=autoclicker, daemon=True, name="autoclick").start()
    threading.Thread(target=typing_thread, daemon=True, name="typing").start()

    def switch(on):
        global ENABLED
        ENABLED = on
        STOP.clear()
        if on:
            webhook_on()
            brain.reset_run()
            brain.run_started = None
            brain.last_results_at = None  # (time spent OFF isn't part of raids per hour)
            brain.known_at = None
            mine = foreground_roblox()
            if mine:
                runner.hwnd = mine  # the Roblox window you were in when you pressed F7
                log("Bot is ON, working in the Roblox window you were in. It takes over the keyboard and mouse: "
                    "leave the PC alone. F7 turns it off.")
            else:
                runner.hwnd = None
                count = len(find_roblox_windows())
                log("Bot is ON. It takes over the keyboard and mouse: leave the PC alone. F7 turns it off.")
                if count > 1:
                    log(f"!! {count} Roblox windows are open and none was in front: using the first one it found. "
                        "Click the raid window and press F7 instead, so it knows which one.")
        else:
            webhook_off()
            log("Bot is OFF.")
        set_title()

    farm = {"net": 0.0, "rounds": 0, "told": 0.0, "eye": None, "pxps": 0.0, "bad": 0, "off_px": 0.0,
            "home": None, "ci": 0, "fast": []}

    def farm_look(hwnd):
        """The Roblox window as a grey picture (None if it can't be captured)."""
        rect = client_rect(hwnd)
        if rect is None:
            return None
        with mss.MSS() as s3:
            return cv2.cvtColor(grab(s3, rect), cv2.COLOR_BGR2GRAY)

    def farm_setup(hwnd):
        """Remember the starting spot and measure how many pixels the picture slides per second of holding A.
        A short hop first (a zoomed-in camera slides far in half a second), a shorter one if that can't be read."""
        farm["eye"] = None
        home = farm_look(hwnd)
        if home is None:
            return
        eye = FarmEye(home)
        width, seen = eye.width, []
        for secs in (0.25, 0.15):
            real = hold_key_timed("a", secs)
            pause(0.9)
            moved = farm_look(hwnd)
            dx, score = eye.offset(moved) if moved is not None else (0.0, 0.0)
            back = hold_key_timed("d", real)
            pause(0.9)
            seen.append(f"{real:.2f}s hop: moved {dx:+.0f}px, {score} patches agree")
            if score >= 3 and 0.01 * width < dx < 1.5 * width:
                farm["eye"], farm["pxps"], farm["bad"] = eye, dx / real, 0
                log(f"Farm: remembered the starting spot (picture slides ~{dx / real:.0f} px per second of A). "
                    f"It will fix drift after every round.")
                return
            farm["net"] += real - back
        log("!! Farm: couldn't read the street to correct drift (it will use timing only): " + "; ".join(seen)
            + f"; window {width}px wide. Send me this line.")

    def farm_switch(on):
        global FARMING
        FARMING = on
        STOP.clear()
        if on:
            farm["net"], farm["rounds"], farm["eye"] = 0.0, 0, None
            farm["home"], farm["ci"], farm["fast"] = None, 0, []
            farm.update(hover_ok=True, blind_now=False, blind_fights=0, n=0, told_n=None)
            mine = foreground_roblox()
            runner.hwnd = mine or None
            mode = cfg.get("farm_mode", "sway")
            if mode in ("camps3", "camps4"):
                n = 4 if mode == "camps4" else 3
                log(f"{farm_name()} is ON ({n} camps): clicking the next live camp as soon as one is done. "
                    + ("Keep the camera as it was when you set the camp spots. " if n == 3 else
                       "Stay on the roof, camera all the way out. ") + "F6 turns it off.")
                if not (load_user_config() or {}).get("camps"):
                    log("!! The camp spots were never set (Tune > Set camp spots): using rough default spots")
                if not mine:
                    log("!! No Roblox window was in front: click the Roblox window and press F6 instead.")
                set_title()
                return
            log(f"Farm sway is ON (A {cfg.get('farm_hold', 1.0):g}s, wait {cfg.get('farm_wait', 3.0):g}s, D the same time, "
                f"wait {cfg.get('farm_wait', 3.0):g}s). It takes over the keyboard: leave the PC alone. F6 turns it off.")
            if not mine:
                log("!! No Roblox window was in front: using the first one it found. Click the farm window and press F6 "
                    "instead, so it knows which one.")
        else:
            if cfg.get("farm_mode", "sway") in ("camps3", "camps4"):
                log(f"{farm_name()} is OFF after {farm.get('n', 0)} camps.")
            else:
                log(f"Farm sway is OFF after {farm['rounds']} rounds.")
        set_title()

    def camps_cycle():
        """One camp: click it, then the moment the units dash back to the roof (the camp is dead) go on to the next
        one. If they never come back (camp not there), it moves on after camp_max seconds."""
        hwnd = runner.window()
        if hwnd is None:
            if time.monotonic() - farm["told"] > 30:
                farm["told"] = time.monotonic()
                log("!! Can't see the Roblox window (closed or minimized)")
            time.sleep(1)
            return
        check_stop()
        if not focus(hwnd):
            log("!! Couldn't bring the Roblox window to the front")
            time.sleep(1)
            return
        rect = client_rect(hwnd)
        if rect is None:
            time.sleep(1)
            return
        camps = cfg.get("camps") or DEFAULT_CAMPS
        order = [0, 1, 2, 3] if cfg.get("farm_mode") == "camps4" else [0, 1, 3]
        with mss.MSS() as s4:
            # the game's AFK screen can come up (it doesn't count clicks as activity): close it first
            spot_afk = None
            if time.monotonic() - farm.get("afk_check", 0.0) > 30.0:   # (reading text takes a moment: not every camp)
                farm["afk_check"] = time.monotonic()
                spot_afk = afk_screen_spot(s4, rect)
            if spot_afk is not None:
                log(f"{farm_name()}: the AFK MODE screen came up, clicking it away")
                quick_click(*spot_afk)
                pause(1.0)
                return
            spots = {j: (rect["left"] + int(camps[j][0] * rect["width"]),
                         rect["top"] + int(camps[j][1] * rect["height"])) for j in order}
            i = order[farm["ci"] % len(order)]
            farm["blind_now"] = False
            if cfg.get("camp_hover", True) and farm.get("hover_ok", True):
                # check before clicking: hover each camp (next one first) and click the first that's alive. None
                # alive (all killed, not respawned yet): keep checking and click the moment one is back.
                start = farm["ci"] % len(order)
                tries = [order[(start + k) % len(order)] for k in range(len(order))]
                waited_from = None
                while True:
                    check_stop()
                    _mouse_to(rect["left"] + rect["width"] // 2, rect["top"] + int(0.06 * rect["height"]))
                    pause(0.12)                # (mouse off the camps: what's red there anyway)
                    before = {j: red_bars(s4, rect, camp_box(rect, *spots[j])) for j in tries}
                    alive = next((j for j in tries if camp_alive(s4, rect, *spots[j], before[j])), None)
                    if alive is not None:
                        if waited_from is not None:
                            log(f"{farm_name()}: {camp_name(alive)} is back after "
                                f"{time.monotonic() - waited_from:.1f}s")
                        i = alive
                        farm["ci"] = order.index(i)
                        break
                    if waited_from is None:
                        waited_from = time.monotonic()
                        log(f"{farm_name()}: no camp is alive right now: waiting for one to respawn")
                    if time.monotonic() - waited_from > float(cfg.get("camp_wait_max", 25.0)):
                        # nothing for this long: maybe the hover can't be seen on this screen. Click like before.
                        farm["blind_now"] = True
                        log(f"{farm_name()}: no camp showed up for a while: clicking the next one anyway")
                        break
                    if time.monotonic() - farm.get("afk_check", 0.0) > 30.0:
                        farm["afk_check"] = time.monotonic()
                        spot_afk = afk_screen_spot(s4, rect)
                        if spot_afk is not None:
                            log(f"{farm_name()}: the AFK MODE screen came up, clicking it away")
                            quick_click(*spot_afk)
                            pause(1.0)
                            return
                    pause(0.25)
            fx, fy = camps[i]
            t0 = time.monotonic()
            quick_click(*spots[i])
            farm["ci"] += 1
            farm["n"] = farm.get("n", 0) + 1   # (camps visited: ci jumps around now that dead camps are skipped)
            # The camp is dead the moment the units dash back to the roof: lots of green around your character for
            # half a second (a unit just running past the roof to another camp flashes much shorter). Backups:
            # the "Leaving combat" ring, and a camp that never starts a fight (not respawned) is left after a while.
            scale = (1920 * 1010) / max(1, rect["width"] * rect["height"])
            hi_since, fought, gone, recent = None, False, False, []
            # The mouse stays on this camp after the click, so its red health bars show while it's alive. Once
            # they've been seen and then stay gone, the camp is dead: go to the next camp right away, from where the
            # units are, instead of waiting for them to come back first.
            cbox = camp_box(rect, *spots[i])
            bars_seen, bars_gone = False, None
            early = cfg.get("camp_hover", True) and farm.get("hover_ok", True)
            while True:
                pause(0.05)
                if early:
                    red = red_bars(s4, rect, cbox)
                    tnow = time.monotonic()
                    if red >= 40:
                        bars_seen, bars_gone = True, None
                    elif bars_seen and red < 10:
                        bars_gone = bars_gone or tnow
                        if tnow - bars_gone >= 0.4 and tnow - t0 > 1.5:
                            farm["fast"].append(tnow - t0)
                            farm["early"] = farm.get("early", 0) + 1
                            log(f"{farm_name()}: {camp_name(i)} done in {tnow - t0:.1f}s (its bars are gone)")
                            break                      # camp dead: on to the next live one now
                g = units_home(s4, rect) * scale
                if g < 30 and el_since(t0) > 0.3:
                    gone = True                    # the units really left the roof for this camp
                fighting, leaving = combat_strip(s4, rect)
                now = time.monotonic()
                el = now - t0
                if fighting:
                    farm["pill_seen"] = True       # (the "In combat" pill can be read on this screen)
                if fighting and not leaving and el > 0.5:
                    if not fought and farm.get("blind_now"):
                        farm["blind_fights"] = farm.get("blind_fights", 0) + 1
                        if farm["blind_fights"] >= 2 and farm.get("hover_ok", True):
                            farm["hover_ok"] = False
                            log(f"!! {farm_name()}: camps were alive but hovering didn't show it on this screen: "
                                "going back to clicking camps in turn")
                    fought = True                  # a fight at this camp has started
                recent.append((now, g))
                while recent and now - recent[0][0] > 0.6:
                    recent.pop(0)
                strong = [v for _, v in recent if v >= 150]
                # all the units landing = a big, lasting jump. One unit that stayed on the roof (or a skill flash
                # going past) is much smaller or shorter, so it doesn't count.
                hi_since = (hi_since or now) if (len(recent) >= 6 and len(strong) >= 0.7 * len(recent)) else None
                # (only after a fight at THIS camp: units running across the roof to it don't count)
                if gone and (fought or not farm.get("pill_seen")) and el > 3.0 and hi_since is not None:
                    farm["fast"].append(el)        # units are back: next camp now
                    log(f"{farm_name()}: {camp_name(i)} done in {el:.1f}s (units back"
                        + (", bars never seen)" if early and not bars_seen else ")"))
                    break
                if fought and leaving and el > 6.0:
                    farm["fast"].append(el)        # (backup) "Leaving combat" after this camp's fight
                    log(f"{farm_name()}: {camp_name(i)} done in {el:.1f}s (leaving combat"
                        + (", bars never seen)" if early and not bars_seen else ")"))
                    break
                if not fought and el > float(cfg.get("camp_idle", 9.0)):
                    farm["afk_check"] = 0.0        # (nothing happened: maybe the AFK screen is up, look next time)
                    farm["skips"] = farm.get("skips", 0) + 1
                    log(f"{farm_name()}: no fight at {camp_name(i)} (not respawned yet?): next camp"
                        + ("" if gone else " (the units never left the roof)"))
                    break                          # no fight here: camp not there yet, try the next one
                if el > float(cfg.get("camp_max", 40.0)):
                    break
        if farm.get("n", 0) and farm["n"] % 20 == 0 and farm["fast"] and farm.get("told_n") != farm["n"]:
            farm["told_n"] = farm["n"]
            avg = sum(farm["fast"][-20:]) / len(farm["fast"][-20:])
            log(f"{farm_name()}: {farm['n']} camps, about {avg:.1f}s each lately")

    def farm_cycle():
        """One round: A for `hold`, wait, D for exactly as long as A really lasted (plus any leftover from earlier
        rounds, so the character never drifts), wait."""
        hwnd = runner.window()
        if hwnd is None:
            if time.monotonic() - farm["told"] > 30:
                farm["told"] = time.monotonic()
                log("!! Can't see the Roblox window (closed or minimized)")
            time.sleep(1)
            return
        check_stop()
        if not focus(hwnd):
            log("!! Couldn't bring the Roblox window to the front")
            time.sleep(1)
            return
        hold, wait = float(cfg.get("farm_hold", 1.0)), float(cfg.get("farm_wait", 3.0))
        if farm["rounds"] == 0 and farm["eye"] is None:
            farm_setup(hwnd)
        eye = farm["eye"]
        went = hold_key_timed("a", hold)
        pause(wait)
        if eye is None:  # timing only: D as long as everything held on A so far
            farm["net"] += went
            farm["net"] -= hold_key_timed("d", max(0.05, farm["net"]))
        else:
            hold_key_timed("d", went)  # (the picture below fixes whatever is left over)
        farm["rounds"] += 1
        pause(wait)
        if eye is not None:  # look at the street and nudge back onto the starting spot
            check_stop()
            now = farm_look(hwnd)
            dx, score = eye.offset(now) if now is not None else (0.0, 0.0)
            if score < 4:
                farm["bad"] += 1
                if farm["bad"] in (1, 10):
                    log("!! Farm: can't find the starting view right now, skipping the drift fix this round")
            else:
                farm["bad"], farm["off_px"] = 0, dx
                if abs(dx) >= max(6.0, 0.006 * eye.width):
                    secs = min(0.4, 0.8 * abs(dx) / farm["pxps"])
                    if secs >= 0.03:
                        hold_key_timed("d" if dx > 0 else "a", secs)
                        pause(0.5)
        if farm["rounds"] % 10 == 0:
            msg = f"Farm: {farm['rounds']} rounds"
            if eye is not None:
                msg += f", {farm['off_px']:+.0f} px off the start before the last fix"
            else:
                msg += f", leftover drift {farm['net'] * 1000:+.0f} ms"
            log(msg)

    def run_command(line):
        words = line.lower().split()
        if not words:
            return
        if words[0] in ("on", "off"):
            switch(words[0] == "on")
        elif words[0] == "status":
            where = "off" if not ENABLED else (f"in stage {brain.stage}" if brain.stage is not None else "waiting for a raid screen")
            say(f"  The bot is {'ON' if ENABLED else 'OFF'}: {where}.",
                f"  Raids finished: {brain.runs} since this window opened, {stats.get('raids', 0)} in all."
                + (f"  The last took {int(brain.last_run_seconds // 60)}m{int(brain.last_run_seconds % 60):02d}s."
                   if brain.last_run_seconds else ""),
                f"  Walking speed: x{cfg.get('walk_scale', 1.0):g}")
        elif words[0] == "farm":
            arg = words[1] if len(words) > 1 else "on" if not FARMING else "off"
            if arg in ("on", "off"):
                if arg == "on" and ENABLED:
                    switch(False)
                farm_switch(arg == "on")
            elif arg in ("hold", "wait") and len(words) > 2:
                try:
                    value = float(words[2].replace(",", "."))
                    assert 0.1 <= value <= 30
                except (ValueError, AssertionError):
                    say("  Usage: farm hold 1.2   or   farm wait 4   (seconds, 0.1 to 30)")
                    return
                cfg["farm_" + arg] = value
                save_user_config({"farm_" + arg: value})
                log(f"Farm {arg} is now {value:g}s")
            else:
                say("  Usage: farm on / farm off / farm hold 1.2 / farm wait 4")
        elif words[0] == "look":
            with mss.MSS() as s2:
                look_command(s2, runner, brain, cfg)
        elif words[0] == "shot":
            with mss.MSS() as s2:
                obs, rect, img, both = look(s2, runner, brain, cfg)
                if obs is None:
                    say("  I can't see a Roblox window.")
                else:
                    say(f"  Saved {save_shot(img, obs, *both)} (and a .txt next to it)")
        elif words[0] == "speed" and len(words) > 1:
            try:
                value = float(words[1])
                assert 0.3 <= value <= 3
            except (ValueError, AssertionError):
                say("  Usage: speed 1.1   (a number between 0.3 and 3)")
                return
            cfg["walk_scale"] = value
            save_user_config({"walk_scale": value})
            log(f"Walking times are now x{value:g}")
        elif words[0] == "cards":
            say(*card_list_lines(cfg))
        elif words[0] == "prio":
            if len(words) > 1 and words[1] == "reset":
                ok, msg = set_card_priority(cfg, ["1", "2", "3", "4"])
            else:
                ok, msg = set_card_priority(cfg, words[1:])
            (log if ok else say)(msg if ok else "  " + msg)
        elif words[0] == "debug" and len(words) > 1:
            DEBUG[0] = words[1] == "on"
            say(f"  Debug is {'on' if DEBUG[0] else 'off'}.")
        elif words[0] in ("help", "?"):
            say(*help_lines())
        else:
            say(f"  Unknown command {line!r}. Type help for the list.")

    next_tick = 0.0
    last_unknown = 0.0
    with mss.MSS() as sct:
        while True:
            try:
                while COMMANDS:
                    run_command(COMMANDS.popleft())
                if F7_PRESSED.is_set():
                    F7_PRESSED.clear()
                    STOP.clear()
                    if FARMING:
                        farm_switch(False)  # (F7 while farming only stops the farm)
                    else:
                        switch(not ENABLED)
                if FARM_PRESSED.is_set():
                    FARM_PRESSED.clear()
                    STOP.clear()
                    if ENABLED:
                        switch(False)  # (F6 while the raid bot runs only stops the raid bot)
                    else:
                        farm_switch(not FARMING)
                if FARMING:
                    if cfg.get("farm_mode", "sway") in ("camps3", "camps4"):
                        camps_cycle()
                    else:
                        farm_cycle()
                    continue
                if not ENABLED:
                    time.sleep(0.05)
                    continue
                if time.monotonic() < next_tick:
                    time.sleep(0.03)
                    continue
                next_tick = time.monotonic() + (0.1 if getattr(brain, "fast_gate", None) else cfg["tick"])

                obs, rect, img, both = look(sct, runner, brain, cfg)
                if obs is None:
                    if time.monotonic() - runner.told_missing > 30:
                        runner.told_missing = time.monotonic()
                        log("!! Can't see the Roblox window (closed, minimized or can't be brought to the front)")
                    continue
                SHARED["hud"], SHARED["hud_t"] = obs.hud, time.monotonic()
                before = brain.runs
                actions = brain.tick(obs)
                for note in brain.take_notes():
                    log(note)
                if brain.seen_cards:
                    seen, brain.seen_cards = brain.seen_cards, []
                    try:
                        record_cards(seen)
                    except Exception as e:
                        log(f"(couldn't check the cards for new ones: {e})")
                if DEBUG[0]:
                    log("   " + describe(obs) + f"; {len(obs.lines)} lines; action: {actions[0][2] if actions else 'none'}")
                if brain.runs > before:   # (the Reset button can set it back to 0)
                    stats["raids"] = stats.get("raids", 0) + 1
                    result = brain.last_result
                    if result == "win":
                        stats["wins"] = stats.get("wins", 0) + 1
                    elif result in ("lost", "timeout"):
                        stats["losses"] = stats.get("losses", 0) + 1
                        if result == "timeout":
                            stats["timeouts"] = stats.get("timeouts", 0) + 1
                    if brain.last_timed and brain.last_run_seconds:
                        stats["raid_secs"] = round(stats.get("raid_secs", 0) + brain.last_run_seconds, 1)
                        stats["timed"] = stats.get("timed", 0) + 1
                    if brain.last_cycle:
                        stats["cycle_secs"] = round(stats.get("cycle_secs", 0) + brain.last_cycle, 1)
                        stats["cycles"] = stats.get("cycles", 0) + 1
                    try:
                        STATS_FILE.write_text(json.dumps(stats), encoding="utf-8")
                    except OSError:
                        pass
                    KEY_CHECK.update(until=time.monotonic() + 15, done=False, used=True)   # (keys used: from the chest popup)
                    key_check(img, obs.lines, stats, brain)   # (before the webhook, so its count has it)
                    webhook_after_raid(cfg, brain, lambda: runner.hwnd or find_roblox_window())
                elif not (KEY_CHECK["done"] and KEY_CHECK["used"]) and obs.lines:
                    key_check(img, obs.lines, stats, brain)
                if brain.keys_used_new:   # (the big chest's "Key used" popup, seen by the brain)
                    stats["keys_used"] = stats.get("keys_used", 0) + brain.keys_used_new
                    brain.keys_used_new = 0
                    try:
                        STATS_FILE.write_text(json.dumps(stats), encoding="utf-8")
                    except OSError:
                        pass
                webhook_tick(cfg, lambda: runner.hwnd or find_roblox_window())
                if (brain.known_at is not None and time.monotonic() - brain.known_at > 90
                        and time.monotonic() - last_unknown > 300):
                    last_unknown = time.monotonic()
                    log("No raid screen seen for 90s (a loading screen, the lobby or a menu?). Waiting. "
                        "'shot' saves what it sees.")
                runner.execute(actions, rect)
            except Stopped:
                STOP.clear()
                F7_PRESSED.clear()
                FARM_PRESSED.clear()
                if FARMING:
                    farm_switch(False)
                elif ENABLED:
                    switch(False)
            except KeyboardInterrupt:
                raise
            except Exception as e:  # a bad read must not end a night of raids: say so and carry on
                log(f"!! {type(e).__name__}: {e}")
                time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
