"""Anime Champions raid macro: runs the Marines raid over and over by reading the screen.

You start a raid yourself; press F7 and the macro takes over: it walks each stage's four areas (waiting for the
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
import difflib
import hashlib
import json
import math
import msvcrt
import base64
import os
import queue
import random
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
import zlib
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
VK_F9 = 0x23   # (the End key: F9 opens Roblox's dev console)
VK_F5 = 0x74   # Geto (test): Champion City > Curse City > your recorded walk to Geto
VK_F4 = 0x73   # auto raid (test): into a Curse City raid on your tier, then the raid bot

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
user32.IsWindow.argtypes = [wintypes.HWND]                 # (v37: the dock, see DOCK below and webui.Dock)
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
user32.SetParent.restype = wintypes.HWND
user32.SetFocus.argtypes = [wintypes.HWND]
user32.SetFocus.restype = wintypes.HWND
user32.GetFocus.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wintypes.UINT]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
if hasattr(user32, "SetWindowLongPtrW"):          # (64-bit Windows: a window's owner is a whole pointer)
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    user32.SetWindowLongPtrW.restype = ctypes.c_void_p
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_void_p
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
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


# v37: "Game inside the macro window" (Customize page, off unless you turn it on): webui.Dock puts the Roblox
# window and the settings page inside one window of the macro's. The Roblox window is then a child window (not a
# top-level one any more), so the finders below know it from here; focus() brings the macro's window to the front
# and gives the game the keyboard; fixed_window() leaves its size to the dock (it keeps the game at FIXED_SIZE).
DOCK = {"on": False, "host": None, "game": None, "panel": None, "release": None, "mode": "glue"}
# v37 build 2 (XinRosa's test, Dec 8 23:06: with the game a CHILD of the macro's window she couldn't walk or click:
# Roblox only takes the mouse and keyboard as a window of its own). So the dock now leaves the game a window of its
# own and pins it over its place in the macro's window (DOCK["mode"] "glue"): for everything in this file it is
# the ordinary Roblox window it always was, and the "child" ways below stay asleep (docked_game() is None).


def docked_game():
    """The Roblox window as a child inside the macro's window ("child" mode only; else None: see above)."""
    if DOCK.get("mode") != "child":
        return None
    game, host = DOCK.get("game"), DOCK.get("host")
    if game and host and user32.IsWindow(game) and user32.IsWindow(host) and user32.GetParent(game):
        return game
    return None


def dock_top(hwnd):
    """The top-level window that holds `hwnd`: the macro's window for the docked game, else `hwnd` itself."""
    return DOCK.get("host") if hwnd and hwnd == docked_game() else hwnd


def find_roblox_windows():
    """All visible Roblox player windows (the one inside the macro's window first, when the dock is on)."""
    found = []
    docked = docked_game()
    if docked:
        found.append(docked)

    def on_window(hwnd, _):
        if user32.IsWindowVisible(hwnd) and hwnd != docked:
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
    docked = docked_game()
    if docked and fg and fg == DOCK.get("host"):
        return docked
    return fg if fg and fg in find_roblox_windows() else None


def client_rect(hwnd):
    """Screen rectangle of the window's client area (no title bar), as an mss monitor dict."""
    rect = wintypes.RECT()
    if user32.IsIconic(hwnd) or not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    if hwnd == docked_game() and user32.IsIconic(DOCK.get("host")):
        return None      # (v37: the macro's window, with the game inside, is minimized)
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        return None
    return {"left": origin.x, "top": origin.y, "width": width, "height": height}


def is_uncovered(hwnd, rect):
    """True if `rect` on screen actually shows this window (a screenshot only sees what's on top)."""
    root = user32.GetAncestor(hwnd, 2) or hwnd      # (v37: the docked game's top-level window is the macro's)
    for fx in (0.05, 0.5, 0.95):
        for fy in (0.05, 0.5, 0.95):
            point = wintypes.POINT(rect["left"] + int(fx * rect["width"]), rect["top"] + int(fy * rect["height"]))
            if user32.GetAncestor(user32.WindowFromPoint(point), 2) != root:  # GA_ROOT
                return False
    return True


# --- v32: one Roblox window size for everyone ---------------------------------------------------------------------
# (XinRosa, Dec 7: "when you open the macro your resolution changes to a fixed resolution". The Roblox WINDOW is
#  resized, never the monitor: with one size every button is at the same place and looks the same for everyone, so
#  the picture clicks that come next match exactly. 16:9 like a 1920x1080 screen, so the game's 3D picture and the
#  camp points saved as shares of the window stay where they were for fullscreen players.)
FIXED_SIZE = (1280, 720)        # the inside of the Roblox window (no title bar, no borders), in real pixels
FIXED = {"tried": -1e9, "told": None, "checked": -1e9}
WS_CAPTION = 0x00C00000


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def fixed_wanted():
    return bool((SHARED.get("cfg") or {}).get("fixed_window", True))


def fixed_place(outer, client, work, want=FIXED_SIZE):
    """Where to put the Roblox window so its inside is `want` and all of the inside is on the screen.
    outer: (x, y, w, h) of the whole window now; client: (w, h) of its inside now; work: (left, top, right, bottom)
    of its screen without the taskbar. Returns (x, y, w, h) for the whole window, or None when that screen is too
    small for it. The window stays where it is when it fits there; the title bar may go above the top of a small
    screen (the inside never does)."""
    ox, oy, ow, oh = outer
    cw, ch = client
    wl, wt, wr, wb = work
    if wr - wl < want[0] or wb - wt < want[1]:
        return None
    dw, dh = max(0, ow - cw), max(0, oh - ch)        # the frame: side borders; title bar + bottom border
    side = dw // 2                                   # (one border; the bottom one is as thick)
    x = min(max(ox, wl - side), wr - want[0] - side)
    y = min(max(oy, wt), wb - want[1] - dh + side)
    return int(x), int(y), int(want[0] + dw), int(want[1] + dh)


def _window_frame(hwnd):
    """((x, y, w, h) of the whole window, (w, h) of its inside, its screen's work area, its whole screen), or None."""
    r, c = wintypes.RECT(), wintypes.RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(r)) or not user32.GetClientRect(hwnd, ctypes.byref(c)):
        return None
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    mon = user32.MonitorFromWindow(hwnd, 2)          # MONITOR_DEFAULTTONEAREST
    if not mon or not user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        return None
    w_, m_ = info.rcWork, info.rcMonitor
    return ((r.left, r.top, r.right - r.left, r.bottom - r.top), (c.right - c.left, c.bottom - c.top),
            (w_.left, w_.top, w_.right, w_.bottom), (m_.left, m_.top, m_.right, m_.bottom))


def fixed_window(hwnd, force=False):
    """Put the Roblox window at FIXED_SIZE (its inside). True when it is that size afterwards. Fullscreen is left
    first (F11, Roblox's own key), a maximized window is un-maximized. Nothing is done when the setting is off, the
    window is minimized, or it already has the size. A failure is told once and tried again a minute later at the
    earliest; the macro then goes on as before (reading the text works at any size)."""
    if not hwnd or not fixed_wanted():
        return False
    try:
        if user32.IsIconic(hwnd):
            return False
        fr = _window_frame(hwnd)
        if fr is None:
            return False
        outer, client, work, screen = fr
        if tuple(client) == FIXED_SIZE:
            return True
        if hwnd == docked_game():
            return False        # (v37: inside the macro's window the dock itself keeps the game at FIXED_SIZE)
        now = mono()
        if not force and now - FIXED["tried"] < 60:
            return False
        FIXED["tried"] = now
        was = f"{client[0]}x{client[1]}"
        if fixed_place(outer, client, work) is None:
            if FIXED["told"] != "small":
                FIXED["told"] = "small"
                log(f"!! Roblox window: this screen is too small for the macro's {FIXED_SIZE[0]}x{FIXED_SIZE[1]} "
                    f"window (free space {work[2] - work[0]}x{work[3] - work[1]}): left at {was}, the macro goes on "
                    "as before")
                window_size_alarm(f"{work[2] - work[0]}x{work[3] - work[1]} free on this screen")
            return False
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        style = int(user32.GetWindowLongW(hwnd, -16))        # GWL_STYLE
        full = (not style & WS_CAPTION and outer[0] <= screen[0] and outer[1] <= screen[1]
                and outer[0] + outer[2] >= screen[2] and outer[1] + outer[3] >= screen[3])
        if full:
            was += ", fullscreen"
            if focus(hwnd):
                _send(_key_input(0x57, 0))                   # F11: Roblox's fullscreen key
                time.sleep(0.08)
                _send(_key_input(0x57, KEYEVENTF_KEYUP))
                for _ in range(25):
                    time.sleep(0.1)
                    if int(user32.GetWindowLongW(hwnd, -16)) & WS_CAPTION:
                        break
                time.sleep(0.4)
        if user32.IsZoomed(hwnd):
            was += ", maximized" if "fullscreen" not in was else ""
            user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.4)
        got = None
        for _ in range(4):
            fr = _window_frame(hwnd)
            if fr is None:
                break
            outer, client, work, screen = fr
            got = tuple(client)
            if got == FIXED_SIZE:
                break
            place = fixed_place(outer, client, work)
            if place is None:
                break
            user32.MoveWindow(hwnd, place[0], place[1], place[2], place[3], True)
            time.sleep(0.35)
        fr = _window_frame(hwnd)
        got = tuple(fr[1]) if fr else got
        if got == FIXED_SIZE:
            log(f"Roblox window: set to {FIXED_SIZE[0]}x{FIXED_SIZE[1]} (it was {was}). The macro uses this one size "
                "for everyone now, so every button is at the same place.")
            FIXED["told"] = None
            FIXED["alarm"] = None      # (v37: the Health card is back to normal)
            return True
        if FIXED["told"] != "failed":
            FIXED["told"] = "failed"
            log(f"!! Roblox window: couldn't set it to {FIXED_SIZE[0]}x{FIXED_SIZE[1]} (it was {was}, it is "
                + (f"{got[0]}x{got[1]}" if got else "not readable") + "): the macro goes on as before. If Roblox "
                "is in fullscreen, press F11 once and start the macro again.")
            window_size_alarm(f"it is {got[0]}x{got[1]}" if got else "its size can't be read")
        return False
    except Stopped:
        raise
    except Exception as exc:
        if FIXED["told"] != "error":
            FIXED["told"] = "error"
            log(f"(Roblox window size: {type(exc).__name__}: {exc}: left as it is)")
        return False


# --- v43: the macro's window next to the game ---------------------------------------------------------------------
# (XinRosa, Dec 11: "we are gonna remove window option next update. We will make window mode automatic go to right of
#  roblox, and not attached to it. So it doesnt interfere with rblx at all." Customize > Window: Off (as it comes),
#  the game on the left with the macro to its right, or the other way round. Roblox stays an ordinary window: it is
#  only MOVED, to a top corner of its screen, and the macro's own window is put next to it. Done when something is
#  started (F4, F5, F7...) and after a rejoin; never while the macro plays.)
SIDE = {"fn": None, "told": None}     # fn: webui.side_place (it knows the macro's own window)
SIDE_GAP = 2            # pixels between the game's inside and the macro's window: its border, never over the picture
SIDE_MIN = 480          # the macro's window needs at least this many pixels of width next to the game


def side_plan(side, outer, client, work):
    """Where the two windows go. side: "right" (the game at the top left, the macro's window to its right) or "left"
    (the game at the top right, the macro's window to its left). outer: (x, y, w, h) of the whole Roblox window;
    client: (w, h) of its inside; work: (left, top, right, bottom) of its screen without the taskbar.
    Returns ((x, y) for the whole Roblox window, (x, y, w, h) for the macro's window), or the reason (a text) why
    this screen is too small for it. The game's inside always ends up fully on the screen, and the macro's window
    never covers a pixel of it."""
    _ox, _oy, ow, oh = outer
    cw, ch = client
    wl, wt, wr, wb = work
    dw, dh = max(0, ow - cw), max(0, oh - ch)        # the frame: two side borders; title bar + bottom border
    border = dw // 2                                 # (one side border; the bottom one is as thick)
    room = (wr - wl) - cw - SIDE_GAP
    if room < SIDE_MIN:
        return (f"this screen is {wr - wl} wide: the game takes {cw} and the macro's window needs at least "
                f"{SIDE_MIN} next to it ({cw + SIDE_GAP + SIDE_MIN} in all)")
    if ch + (dh - border) > wb - wt:                 # (title bar + inside must fit; the bottom border may hang over)
        return f"this screen is {wb - wt} high: the game's window needs {ch + dh - border}"
    if side == "left":
        return (int(wr - cw - border), int(wt)), (int(wl), int(wt), int(room), int(wb - wt))
    return (int(wl - border), int(wt)), (int(wl + cw + SIDE_GAP), int(wt), int(room), int(wb - wt))


def side_now(hwnd, why=""):
    """The windows next to each other, if that is switched on (Customize > Window). Never raises."""
    fn = SIDE.get("fn")
    if fn is None or not hwnd:
        return None
    try:
        return fn(hwnd, why)
    except Exception as exc:
        log(f"(macro window next to the game: {type(exc).__name__}: {exc})")
        return None


def start_window(hwnd):
    """When something is started: the Roblox window at its one size (v32), then the two windows next to each other
    (v43, only if switched on)."""
    fixed_window(hwnd, force=True)
    side_now(hwnd, "start")


WINDOW_ALARM_TEXT = ("Buttons can be missed and paths can go wrong at another size. Fix it: Windows display scaling "
                     "at 100% (Settings > System > Display > Scale), Roblox not in fullscreen (F11 once), and a "
                     "screen with at least 1280x720 free above the taskbar. Then close and reopen the macro.")


WINDOW_ALARM_WAIT = 90.0      # seconds before Discord is told: a window that is right by then was only slow to follow


def window_size_alarm(how):
    """v37 (Gosey's son, Dec 8: the window could never be set and the macro misread everything; it only said so in
    one quiet log line): when the Roblox window can't be set to the macro's one size, the Health card turns red
    (startup_checks) and Discord is told, once per run of the macro, if a webhook is set. Discord only hears of it
    when the window is still wrong WINDOW_ALARM_WAIT seconds later (the macro tries again after a minute by itself:
    a window that only needed a second try isn't worth a message). The dock's own tries (FIXED["no_alarm"]) are
    its business: it sizes the game itself once it is inside."""
    if FIXED.get("no_alarm"):
        return
    FIXED["alarm"] = how
    if FIXED.get("posted"):
        return                 # (Discord is told once per run of the macro)
    FIXED["posted"] = True

    def post():
        try:
            time.sleep(WINDOW_ALARM_WAIT)
            hwnd = find_roblox_window()
            rect = client_rect(hwnd) if hwnd else None
            if not FIXED.get("alarm") or (rect and (rect["width"], rect["height"]) == FIXED_SIZE):
                FIXED["posted"] = False          # (it came right: nothing to tell; a later failure may still be told)
                return
            cfg = SHARED.get("cfg") or load_user_config() or {}
            rejoin_webhook(cfg, f"Roblox window: not {FIXED_SIZE[0]}x{FIXED_SIZE[1]}",
                           f"The macro couldn't set the Roblox window to its size ({FIXED.get('alarm') or how}). "
                           + WINDOW_ALARM_TEXT, 0xFF5050)
        except Exception as exc:
            log(f"(Discord: the window-size note wasn't sent: {type(exc).__name__})")

    threading.Thread(target=post, daemon=True, name="window-alarm").start()


# --- stopping (F7) -----------------------------------------------------------------------------------------------

class Stopped(BaseException):
    """F7 was pressed while ON: stop what's being done right away. (A BaseException so nothing swallows it.)"""


STOP = threading.Event()
F7_PRESSED = threading.Event()
REJOINING = {"on": False}            # a rejoin (and its way back into the raid / gem spot) is going on
GETO = {"on": False}                 # F5: the Geto trip (test) is going on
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
    if not vk:
        return "None"                 # (no key set: Pause starts without one)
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


def gem_vk():
    """The gem farm trip key (Tune > Gem farm > Change): End by default."""
    vk = (SHARED.get("cfg") or {}).get("gem_key")
    return int(vk) if isinstance(vk, int) and 0 < vk < 0xFF else VK_F9


def gem_key_name():
    return key_name({"vk": gem_vk()})


# Every key of the bot: name -> (what it is called in the window, the key it has until you change it).
# "gem" and "click" keep their own settings (gem_key, autoclick_key) so keys set in older versions carry over;
# the others are saved under "hotkeys" in config.json.
VK_F2 = 0x71
HOTKEYS = {
    "queue": ("Queue", {"vk": 0x74}),                  # F5
    "raid": ("Raid macro", {"vk": 0x76}),                # F7
    "autoraid": ("Auto raid", {"vk": 0x73}),           # F4
    "farm": ("Gem farm here", {"vk": 0x75}),           # F6
    "gem": ("Auto gem farm", {"vk": 0x23}),            # End
    "camp": ("Save a camp spot", {"vk": 0x77}),        # F8
    "click": ("Auto clicker", {"vk": 0x4B, "ctrl": True, "alt": False, "shift": False}),   # Ctrl+K
    "pause": ("Pause", {"vk": VK_F2}),                 # F2 (change or clear it on the Hotkeys page)
    "record": ("Stop a recording", {"vk": 0x52, "ctrl": True, "alt": False, "shift": False}),   # Ctrl+R
    "test": ("Test: zoom out and look from above", {"vk": 0}),   # no key until you set one
    "test_right": ("Test: pan a bit to the right", {"vk": 0}),
    "test_down": ("Test: pan down a bit", {"vk": 0}),
    "test_left": ("Test: pan a bit to the left", {"vk": 0}),
}
TEST_KEYS = ("test", "test_right", "test_down", "test_left")   # (only act while Roblox is the window in front)
# A test key pressed while you record goes into the recording as a camera move (see CAM_KEYS), played back with it.
TEST_CAM = {"test": "look", "test_right": "panright", "test_down": "pandown", "test_left": "panleft"}
# keys the game or the bot itself uses: never a hotkey on their own (with Ctrl or Alt they are fine)
GAME_KEYS = (0x57, 0x41, 0x53, 0x44, 0x51, 0x45, 0x54, 0x20, 0x25, 0x26, 0x27, 0x28, 0x0D, 0x09, 0x08, 0x49, 0x4F,
             0xBF)   # W A S D Q E T Space arrows Enter Tab Backspace I O /
KEEP = "\x00"        # around a key name inside a log line: it is already the right one (see key_words)


def keep(text):
    return KEEP + text + KEEP


def hotkey(name):
    """The key set for one of the bot's actions: {"vk": .., "ctrl": .., "alt": .., "shift": ..}."""
    if name == "gem":
        return {"vk": gem_vk()}
    if name == "click":
        return click_key()
    k = ((SHARED.get("cfg") or {}).get("hotkeys") or {}).get(name)
    if isinstance(k, dict) and isinstance(k.get("vk"), int) and 0 <= k["vk"] < 0xFF:
        return k                      # (vk 0 = "no key": allowed for Pause and Record)
    return HOTKEYS[name][1]


def hotkey_name(name):
    return key_name(hotkey(name))


def hk_down(name):
    """Is that action's key down right now? Extra Ctrl / Alt / Shift don't matter (the bot itself may be holding
    Shift while you press the stop key); the auto clicker's key keeps its own exact check."""
    k = hotkey(name)
    if not k.get("vk"):
        return False
    return bool(_down(k["vk"]) and (not k.get("ctrl") or _down(VK_CONTROL)) and (not k.get("alt") or _down(VK_MENU))
                and (not k.get("shift") or _down(VK_SHIFT)))


def hotkey_clash(name, vk):
    """The other action that already uses this key (whatever Ctrl / Alt / Shift go with it), or None."""
    for other in HOTKEYS:
        if other != name and hotkey(other)["vk"] == vk:
            return other
    return None


def key_words(msg):
    """Log lines are written with the keys' first names (F7, F6, F2...). If a key was changed, show the one that
    is set now. Names between KEEP marks are left alone (they were looked up already)."""
    changed = {}
    if (SHARED.get("cfg") or {}).get("hotkeys"):
        for name, (_label, first) in HOTKEYS.items():
            if name not in ("gem", "click") and first.get("vk"):
                a, b = key_name(first), hotkey_name(name)
                if a != b:
                    changed[a] = b
    parts = msg.split(KEEP)
    if changed:
        pattern = re.compile(r"\b(" + "|".join(re.escape(k) for k in changed) + r")\b")
        parts[::2] = [pattern.sub(lambda m: changed[m.group(1)], part) for part in parts[::2]]
    return "".join(parts)


def capture_hotkey(name, done):
    """Window button "Change": the next key pressed becomes the key for `name` (Ctrl / Alt / Shift may be held with
    it; the gem farm key is always a single key). Esc cancels; gives up after 15 s. done(key name or None) after."""
    label = HOTKEYS[name][0]
    if running_now():                    # (the keys must keep stopping the bot while it runs)
        log("!! Stop the macro before changing a key.")
        done(None)
        return
    AUTOCLICK["capture"] = True          # (while this is on, no hotkey does anything: see watch_f7)
    if name == "click":
        AUTOCLICK["on"] = False

    def run():
        time.sleep(0.4)
        skip = {0x01, 0x02, 0x04, 0x05, 0x06, VK_CONTROL, VK_MENU, VK_SHIFT, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,
                0x5B, 0x5C}
        end = time.time() + 15
        try:
            while time.time() < end:
                for vk in range(0x08, 0xFF):
                    if vk in skip or not _down(vk):
                        continue
                    if vk == 0x1B:  # Esc: cancel
                        done(None)
                        return
                    k = {"vk": vk, "ctrl": _down(VK_CONTROL), "alt": _down(VK_MENU), "shift": _down(VK_SHIFT)}
                    if name == "gem":
                        k = {"vk": vk}
                    other = hotkey_clash(name, vk)
                    plain = not (k.get("ctrl") or k.get("alt"))
                    if other or (plain and vk in GAME_KEYS):
                        log(f"!! {keep(key_name({'vk': vk}))} is already the key for {HOTKEYS[other][0]}: press a "
                            "different one" if other else
                            f"!! {keep(key_name(k))} is used by the game or the macro: press a different key"
                            + ("" if name == "gem" else ", or hold Ctrl or Alt with it"))
                        while _down(vk):
                            time.sleep(0.02)
                        continue
                    if name == "gem":
                        changes = {"gem_key": vk}
                    elif name == "click":
                        changes = {"autoclick_key": k}
                    else:
                        changes = {"hotkeys": dict(((load_user_config() or {}).get("hotkeys") or {}), **{name: k})}
                    save_user_config(changes)
                    if SHARED.get("cfg") is not None:
                        SHARED["cfg"].update(changes)
                    while _down(vk):
                        time.sleep(0.02)
                    log(f"{label} key is now {keep(key_name(k))}")
                    done(key_name(k))
                    return
                time.sleep(0.02)
            done(None)
        finally:
            AUTOCLICK["capture"] = False

    threading.Thread(target=run, daemon=True).start()


def hotkey_clear(name):
    """Window: take the key off Pause or Record (they then only work from the window's buttons)."""
    if name not in ("pause", "record") + TEST_KEYS:
        raise ValueError("this one needs a key")
    changes = {"hotkeys": dict(((load_user_config() or {}).get("hotkeys") or {}), **{name: {"vk": 0}})}
    save_user_config(changes)
    if SHARED.get("cfg") is not None:
        SHARED["cfg"].update(changes)
    log(f"{HOTKEYS[name][0]}: no key now.")


def hotkeys_reset():
    """Every key back to its first one (F5, F7, F4, F6, End, F8, Ctrl+K, Ctrl+R; Pause and the test keys: none)."""
    user = load_user_config() or {}
    for k in ("hotkeys", "gem_key", "autoclick_key"):
        user.pop(k, None)
        if SHARED.get("cfg") is not None:
            SHARED["cfg"].pop(k, None)
    CONFIG_FILE.write_text(json.dumps(user, indent=2) + "\n", encoding="utf-8")
    log("Hotkeys: back to the first keys (" + ", ".join(keep(key_name(v[1])) for v in HOTKEYS.values()) + ").")


def capture_gem_key(done):
    """Window button: the next key pressed becomes the gem farm key (no Ctrl/Alt/Shift). done(name) after."""
    capture_hotkey("gem", done)


def click_key():
    k = (SHARED.get("cfg") or {}).get("autoclick_key")
    return k if isinstance(k, dict) and k.get("vk") else DEFAULT_CLICK_KEY


def _down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def capture_click_key(done):
    """Window button: the next key (with Ctrl/Alt/Shift held) becomes the auto clicker key. done(name) after."""
    capture_hotkey("click", done)


# (CAMP_SETUP above: setting the rooftop camp spots: which camp F8 saves next; None = not setting)
DEBUG = [False]
GUI_LOG = queue.Queue(maxsize=1000)   # log lines for the optional window (gui.py)
SHARED = {}                          # what the window shows: brain, cfg, stats, last HUD read, ready


# --- the bot's clock, and Pause ------------------------------------------------------------------------------------
# Pause (its key, F2 by default, or the window's button) stops the bot on the spot and carries on from exactly there:
#  - every wait, hold and timer runs on mono() / perf(), which stand still while paused: a key that was held for
#    2.6 of 5 seconds is held 2.4 more after the pause; raid clocks and queue timers don't count the pause
#  - keys the bot was holding are let go, and pressed again (in Roblox) when it carries on
#  - nothing is pressed or clicked while paused. The game itself keeps going.

PAUSE = {"on": False, "since": 0.0, "since_perf": 0.0, "total": 0.0, "count": 0}
PAUSE_LOCK = threading.RLock()
HELD = {}                            # what the bot is holding down right now: ("key", scan, extended) / ("mouse", n)


def mono():
    """time.monotonic() for the bot: stands still while paused."""
    with PAUSE_LOCK:
        return (PAUSE["since"] if PAUSE["on"] else time.monotonic()) - PAUSE["total"]


def perf():
    """time.perf_counter() for the bot (finer; path playback): stands still while paused."""
    with PAUSE_LOCK:
        return (PAUSE["since_perf"] if PAUSE["on"] else time.perf_counter()) - PAUSE["total"]


def macro_running():
    """The raid bot, a gem farm, the queue or a trip is going on (everything but the panel's Reset Character)."""
    return bool(ENABLED or FARMING or QUEUE["on"] or GETO["on"] or AUTORAID["on"] or GOTO["on"] or REJOINING["on"]
                or PTEST["on"])


def running_now():
    """Something is going on that Pause can hold: the raid bot, a gem farm, the queue, a trip, or Reset Character."""
    return macro_running() or bool(RESET["on"])


def _held_ups():
    return [_key_input(h[1], (0x0001 if h[2] else 0) | KEYEVENTF_KEYUP) if h[0] == "key"
            else INPUT(INPUT_MOUSE, _INPUTUNION(mi=MOUSEINPUT(0, 0, 0, h[1] << 1, 0, 0))) for h in HELD]


def _held_downs():
    return [_key_input(h[1], 0x0001 if h[2] else 0) if h[0] == "key"
            else INPUT(INPUT_MOUSE, _INPUTUNION(mi=MOUSEINPUT(0, 0, 0, h[1], 0, 0))) for h in HELD]


def pause_set(on, quiet=False):
    """Pause / carry on. quiet: the bot was stopped while paused (nothing is pressed again, nothing is said)."""
    with PAUSE_LOCK:
        if on == PAUSE["on"]:
            return
        if on:
            ups = _held_ups()
            if ups:
                _send_raw(*ups)                      # (let go of everything; HELD remembers what to press again)
            PAUSE.update(on=True, since=time.monotonic(), since_perf=time.perf_counter(), count=PAUSE["count"] + 1)
            log("Paused. " + (f"{keep(hotkey_name('pause'))} or Resume" if hotkey("pause")["vk"] else
                              "Resume (in the macro's window)")  # F2 by default; can be cleared on the Hotkeys page
                + " carries on from here. The game itself keeps going: Roblox disconnects after 20 minutes "
                "without any input.")
            return
        gone = time.monotonic() - PAUSE["since"]
        if quiet:
            HELD.clear()
        else:
            hwnd = find_roblox_window()
            if hwnd and user32.GetForegroundWindow() != hwnd:   # (the held keys must land in Roblox)
                alt = 0x38
                _send_raw(_key_input(alt, 0), _key_input(alt, KEYEVENTF_KEYUP))
                user32.SetForegroundWindow(hwnd)
                for _ in range(40):
                    if user32.GetForegroundWindow() == hwnd:
                        break
                    time.sleep(0.01)
                time.sleep(0.15)
            downs = _held_downs()
            if downs:
                _send_raw(*downs)
        PAUSE["total"] += gone
        PAUSE["on"] = False
        if GETO_INFO.get("due"):
            GETO_INFO["due"] -= gone                 # (Geto's timer is the game's: it kept running)
        if not quiet:
            log(f"Resumed after {int(gone // 60)}m {int(gone % 60):02d}s.")


def toggle_pause():
    if PAUSE["on"]:
        pause_set(False)
    elif running_now():
        pause_set(True)
    else:
        log("Pause: nothing is running.")


def check_stop():
    if STOP.is_set():
        raise Stopped()
    while PAUSE["on"]:               # paused: wait right here (Stop still works)
        time.sleep(0.02)
        if STOP.is_set():
            raise Stopped()


def pause(seconds):
    """time.sleep that F7 cuts short (and that Pause holds: the bot's clock stands still then)."""
    end = mono() + seconds
    while True:
        check_stop()
        left = end - mono()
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
        if PAUSE["on"]:                  # (paused: no clicks either)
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
        end = mono() + max(0.0, every - 0.015)
        while AUTOCLICK["on"] and mono() < end:   # (stops at once even with a long interval)
            time.sleep(min(0.02, max(0.0, end - mono())))


def watch_f7():
    """The bot's keys, from any window. (Log lines name the keys' first names: log() shows the ones set now.)"""
    was = {}
    stoppers = ("autoraid", "queue", "raid", "farm", "gem")

    def fresh(name, down):
        """True once per press."""
        hit = down and not was.get(name, False)
        was[name] = down
        return hit

    while True:
        if AUTOCLICK["capture"]:          # a key is being changed in the window: no key does anything meanwhile
            for name in HOTKEYS:
                was[name] = True          # (and a key still held when it ends isn't a new press)
            time.sleep(0.015)
            continue
        if fresh("pause", hk_down("pause")):
            toggle_pause()
        if fresh("record", hk_down("record")):
            rec_hotkey()
        # the test keys: only while Roblox is the window in front (a plain letter can be set for them, and it must
        # not fire while you type somewhere else)
        for name in TEST_KEYS:
            if not fresh(name, hk_down(name)):
                continue
            if not foreground_roblox():
                continue
            recording = bool((REC["armed"] and REC["on"]) or FREE_REC["on"])
            if running_now() or (REC["armed"] and not REC["on"]) or CAMERA_TEST["on"] or PTEST["on"]:
                log("Test key: stop what is running first.")
                continue
            if recording:                 # (the recorder picks it up: the camera move becomes part of the recording)
                REC_CAM.append((time.perf_counter(), TEST_CAM[name]))
            if name == "test":
                threading.Thread(target=camera_from_above, daemon=True, name="camera-test").start()
            else:
                threading.Thread(target=camera_nudge, args=(name[5:],), daemon=True, name="camera-test").start()
        if REC["armed"] and not REC["on"] and _down(0x1B):
            rec_cancel()
        if PAUSE["on"] and not running_now():
            pause_set(False, quiet=True)  # (stopped while paused: nothing left to carry on with)
        if REJOINING["on"] or GETO["on"] or QUEUE["on"] or PTEST["on"]:
            # during a rejoin (and the trip back into the raid / to the gem spot) or the Geto trip: F4, F5, F7, F6
            # or End stop it all, and nothing new starts on top of it
            hit = [name for name in stoppers if hk_down(name)]
            new = [name for name in hit if not was.get(name, False)]
            if new and not (STOP.is_set() and QUEUE["stop"] == QUEUE["on"]):
                log(f"{keep(hotkey_name(new[0]))} pressed: stopping the "
                    + ((QUEUE.get("label") or "auto raid") if QUEUE["on"] and QUEUE.get("auto") else "queue" if QUEUE["on"]
                       else "rejoin" if REJOINING["on"]
                       else PTEST.get("what", "path test") if PTEST["on"] else "Geto trip") + ". The macro is off.")
                QUEUE["stop"] = QUEUE["on"]
                STOP.set()
            for name in stoppers:
                was[name] = name in hit
            time.sleep(0.015)
            continue
        if fresh("queue", hk_down("queue")):
            log("F5 pressed")
            start_queue()
        if fresh("autoraid", hk_down("autoraid")):
            log("F4 pressed")
            if AUTORAID["on"]:
                STOP.set()          # (F4 again: stop the auto raid)
            else:
                start_auto_raid_test()
        if fresh("raid", hk_down("raid")):
            if AUTORAID["on"]:
                log("F7: the auto raid (F4) is going in: F4 stops it")
            else:
                if ENABLED or FARMING:
                    STOP.set()
                F7_PRESSED.set()
        if fresh("farm", hk_down("farm")):
            if AUTORAID["on"]:
                log("F6: the auto raid (F4) is going in: F4 stops it")
            else:
                if ENABLED or FARMING:
                    STOP.set()
                FARM_PRESSED.set()
        k = click_key()
        if fresh("click", _down(k["vk"]) and _down(VK_CONTROL) == bool(k.get("ctrl"))
                 and _down(VK_MENU) == bool(k.get("alt")) and _down(VK_SHIFT) == bool(k.get("shift"))):
            AUTOCLICK["on"] = not AUTOCLICK["on"]
            log(f"Auto clicker ON (clicks where your mouse is, only in Roblox). {keep(key_name(k))} stops it."
                if AUTOCLICK["on"] else "Auto clicker OFF.")
        if fresh("gem", hk_down("gem")):
            log(f"{keep(gem_key_name())} pressed (gem farm key)")
            if AUTORAID["on"]:
                log(f"{keep(gem_key_name())}: the auto raid (F4) is going in: F4 stops it")
            elif GOTO["on"]:
                STOP.set()          # (End again: stop the trip)
            elif not (ENABLED or FARMING):
                threading.Thread(target=goto_gem_spot, daemon=True, name="goto").start()
            elif FARMING:
                log(f"{keep(gem_key_name())}: stopping the gem farm")    # (same as F6: also stops a reset trip on the way)
                STOP.set()
                FARM_PRESSED.set()
            else:
                log(f"{keep(gem_key_name())} (go to the gem spot): stop the raid macro first (F7)")
        if fresh("camp", hk_down("camp")) and CAMP_SETUP["i"] is not None:
            save_camp_spot()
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
    if key == "shift":
        return 0x2A                   # (left Shift: in a recording, slow walk)
    if key in US_SCAN:
        return US_SCAN[key]
    if key in NAMED_KEYS:
        vk = NAMED_KEYS[key]
    elif len(key) == 1 and (vk := user32.VkKeyScanW(key) & 0xFF) != 0xFF:
        pass
    else:
        raise ValueError(f"Unknown key {key!r}")
    return user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC


def _send_raw(*inputs):
    user32.SendInput(len(inputs), (INPUT * len(inputs))(*inputs), ctypes.sizeof(INPUT))


def _hold_change(inp):
    """(what, True = pressed / False = let go) for a key or mouse-button event; None for moves and the wheel."""
    if inp.type == INPUT_KEYBOARD:
        f = inp.u.ki.dwFlags
        return ("key", inp.u.ki.wScan, bool(f & 0x0001)), not f & KEYEVENTF_KEYUP
    f = inp.u.mi.dwFlags
    for down in (MOUSEEVENTF_LEFTDOWN, 0x0008, 0x0020):          # left, right, middle (the "up" flag is down << 1)
        if f & down:
            return ("mouse", down), True
        if f & (down << 1):
            return ("mouse", down), False
    return None


def _send(*inputs):
    """Every key press, click and mouse move of the bot goes through here."""
    changes = [_hold_change(i) for i in inputs]
    while True:
        with PAUSE_LOCK:
            if not PAUSE["on"]:
                for c in changes:
                    if c is not None:
                        if c[1]:
                            HELD[c[0]] = True
                        else:
                            HELD.pop(c[0], None)
                _send_raw(*inputs)
                return
            if all(c is not None and not c[1] for c in changes):
                for c in changes:                    # letting go while paused: Pause already did; don't press it again
                    HELD.pop(c[0], None)
                return
        time.sleep(0.02)                             # paused: wait (Stop still works)
        if STOP.is_set():
            raise Stopped()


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
    t0 = perf()
    try:
        pause(seconds)
    finally:
        _send(_key_input(scan, KEYEVENTF_KEYUP))
    return perf() - t0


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
        t0 = perf()
        next_jump, next_sway, side = jump_every, sway_every, "d"
        try:
            if sway:
                press(side)
            while True:
                t = perf() - t0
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


ARROW_SCANS = {"left": 0x4B, "right": 0x4D}   # (scan codes of the arrow keys; they need the extended flag)


def play_timed(keys, t0=None):
    """Speedrun: play a recorded part exactly: [[seconds from the start, key, held], ...]. Every key down/up is timed
    from the part's start (keys may overlap: W held while Q is tapped, W+D at once). F7 releases everything."""
    events = []
    for at, key, held in keys:
        if key in CAM_KEYS:               # a recorded camera move: done at its moment, next to the keys (see camera_move)
            events.append((float(at), 2, key))
            continue
        # (v28: the Left / Right arrow keys, which turn the camera: XinRosa's Marines boss recording ends with one.
        #  They are "extended" keys: marked here with 0x100, sent with the extended flag below.)
        scan = ARROW_SCANS[key] | 0x100 if key in ARROW_SCANS else scan_code(key)
        events.append((float(at), 0, scan))
        events.append((float(at) + float(held), 1, scan))
    events.sort(key=lambda e: (e[0], -e[1]))   # (at the same moment: let go first, then press)
    down = set()
    cams = []
    # t0: the start (mono(), e.g. the moment of a right-click); default: now
    t0 = perf() + ((t0 - mono()) if t0 is not None else 0.0)   # (perf_counter: finer)
    late_n, late_max = 0, 0.0
    try:
        for at, up, scan in events:
            while True:
                check_stop()
                left = t0 + at - perf()
                if left <= 0:
                    break
                time.sleep(min(0.004, left))
            late = perf() - (t0 + at)
            if late > 0.03:
                late_n, late_max = late_n + 1, max(late_max, late)
            if up == 2:
                th = threading.Thread(target=camera_move, args=(scan,), daemon=True, name="camera-move")
                th.start()
                cams.append(th)
            elif up:
                if scan in down:
                    _send(_key_input(scan & 0xFF, KEYEVENTF_KEYUP | (0x0001 if scan & 0x100 else 0)))
                    down.discard(scan)
            else:
                _send(_key_input(scan & 0xFF, 0x0001 if scan & 0x100 else 0))
                down.add(scan)
    finally:
        for scan in down:
            _send(_key_input(scan & 0xFF, KEYEVENTF_KEYUP | (0x0001 if scan & 0x100 else 0)))
        for th in cams:                   # (a camera move still going: let it finish, or stop, before anything else)
            th.join(timeout=5)
        if late_max > 0.06 and mono() - LATE["told"] > 20:
            LATE["told"], LATE["count"] = mono(), LATE["count"] + 1
            log(f"(Keys fired late in this part: {late_n} of {len(events)}, the worst by {late_max * 1000:.0f} ms. "
                "The PC was busy: the walk may be off.)")


LATE = {"told": 0.0, "count": 0}     # play_timed: key events that went out more than 30 ms late
HEALTH = {"watchdog": 0, "rejoins": 0, "rejoin_tries": 0, "queue_rescues": 0}   # what the Health card counts


def tap_key(key):
    check_stop()
    hold_key(key, 0.08)


def _mouse(dx, dy, flags):
    _send(INPUT(INPUT_MOUSE, _INPUTUNION(mi=MOUSEINPUT(dx, dy, 0, flags, 0, 0))))


def arrow_tap(direction, seconds=0.03):
    """A short tap of the left / right arrow key (Roblox: turns the camera ~3.5 degrees). Extended scan code."""
    scan = 0x4B if direction == "left" else 0x4D
    check_stop()
    _send(_key_input(scan, 0x0001))
    time.sleep(seconds)
    _send(_key_input(scan, 0x0001 | KEYEVENTF_KEYUP))


CAMERA_TEST = {"on": False, "right": 0, "down": 0, "left": 0}
NUDGE_PX = 60        # one press of "pan a bit to the right" / "pan down a bit": the right mouse button dragged this far
# Camera moves a recording can hold next to its key presses (a test key pressed while recording): name -> about how
# long one takes, in seconds (that is what the timeline shows; a move always runs its full length).
CAM_KEYS = {"look": 2.6, "panleft": 0.4, "panright": 0.4, "pandown": 0.4}
CAM_LOCK = threading.Lock()                # (one camera move at a time: they hold the right mouse button)
REC_CAM = collections.deque()              # test keys pressed while recording: (time.perf_counter(), camera move)


def look_from_above(rect):
    """Zoom all the way out, then hold the right mouse button and drag down until the camera can't go further (the
    game stops it at its steepest angle): you look at your character from above. Both moves run into the game's
    own limits, so it ends the same every time. Stop keys stop it (Stopped); the right button is always let go."""
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    _mouse_to(rect["left"] + rect["width"] // 2, rect["top"] + rect["height"] // 2)
    pause(0.15)
    scroll(-40)                        # (more notches than the game allows: it stops at its limit)
    pause(0.4)
    _mouse(0, 0, MOUSEEVENTF_RIGHTDOWN)
    try:
        pause(0.12)
        # (200 x 25 = 5000 px down. The game's camera sensitivity setting scales this: at the lowest (0.2) that is
        # still 1000 px at normal sensitivity, more than the whole way from looking up to looking down)
        for _ in range(200):
            check_stop()
            _mouse(0, 25, MOUSEEVENTF_MOVE)
            time.sleep(0.008)
        pause(0.12)
    finally:
        _mouse(0, 0, MOUSEEVENTF_RIGHTUP)
    pause(0.1)
    _mouse_to(saved.x, saved.y)


def camera_from_above(hwnd=None):
    """The Test key: zoom all the way out, then hold the right mouse button and drag down until the camera can't
    go further (the game stops it at its steepest angle), so you look at your character from above. The same
    every time, whatever the camera was before: both moves run into the game's own limits."""
    CAMERA_TEST["on"] = True
    try:
        hwnd = hwnd or foreground_roblox() or find_roblox_window()
        if hwnd is None or not focus(hwnd):
            log("!! Test key: can't find the Roblox window")
            return False
        rect = client_rect(hwnd)
        if rect is None:
            return False
        with CAM_LOCK:
            look_from_above(rect)
        CAMERA_TEST.update(right=0, down=0, left=0)
        log("Test key: zoomed all the way out and tilted the camera to look from above.")
        return True
    except Stopped:
        log("Test key: stopped.")
        return False
    except Exception as exc:
        log(f"!! Test key: {type(exc).__name__}: {exc}")
        return False
    finally:
        CAMERA_TEST["on"] = False
        STOP.clear()


def nudge_camera(rect, which):
    """Hold the right mouse button and drag NUDGE_PX: "right" / "left" turn the view that way, "down" (a drag up)
    tilts the camera back down a little. The right button is always let go; the mouse goes back where it was."""
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    _mouse_to(rect["left"] + rect["width"] // 2, rect["top"] + rect["height"] // 2)
    pause(0.08)
    dx, dy = {"right": (10, 0), "left": (-10, 0), "down": (0, -10)}[which]
    _mouse(0, 0, MOUSEEVENTF_RIGHTDOWN)
    try:
        pause(0.08)
        for _ in range(NUDGE_PX // 10):
            check_stop()
            _mouse(dx, dy, MOUSEEVENTF_MOVE)
            time.sleep(0.008)
        pause(0.08)
    finally:
        _mouse(0, 0, MOUSEEVENTF_RIGHTUP)
    pause(0.05)
    _mouse_to(saved.x, saved.y)


def camera_move(which):
    """A camera move inside a recording (CAM_KEYS), played back by play_timed in its own thread so the keys around
    it keep their timing: "look" = zoom all the way out and look from above, "panleft" / "panright" / "pandown" =
    one small pan. A stop key stops it; nothing here clears the stop (the run that plays the recording does)."""
    try:
        with CAM_LOCK:
            check_stop()
            hwnd = foreground_roblox() or find_roblox_window()
            rect = client_rect(hwnd) if hwnd else None
            if rect is None:
                log("!! Camera move: can't find the Roblox window")
                return
            if which == "look":
                look_from_above(rect)
            else:
                nudge_camera(rect, which[3:])
    except Stopped:
        pass
    except Exception as exc:
        log(f"!! Camera move: {type(exc).__name__}: {exc}")


def camera_nudge(which):
    """The small test keys: one small pan to the right, to the left or down (nudge_camera). The log counts the
    presses since the last look-from-above, so the numbers can be told and built in."""
    CAMERA_TEST["on"] = True
    try:
        hwnd = foreground_roblox() or find_roblox_window()
        rect = client_rect(hwnd) if hwnd else None
        if rect is None:
            log("!! Test key: can't find the Roblox window")
            return False
        with CAM_LOCK:
            nudge_camera(rect, which)
        CAMERA_TEST[which] += 1
        log(f"Test key: panned {which} a bit ({NUDGE_PX} px). Since the last look-from-above: "
            f"right x{CAMERA_TEST['right']}, left x{CAMERA_TEST['left']}, down x{CAMERA_TEST['down']}.")
        return True
    except Stopped:
        return False
    except Exception as exc:
        log(f"!! Test key: {type(exc).__name__}: {exc}")
        return False
    finally:
        CAMERA_TEST["on"] = False
        STOP.clear()


def scroll(notches, gap=0.03):
    """Mouse wheel over the window under the mouse: negative = towards you (Roblox: zoom out). gap: the rest
    after each notch."""
    step = -120 if notches < 0 else 120
    for _ in range(abs(int(notches))):
        check_stop()
        _send(INPUT(INPUT_MOUSE, _INPUTUNION(mi=MOUSEINPUT(0, 0, ctypes.c_ulong(step).value, 0x0800, 0, 0))))
        time.sleep(gap)


def _mouse_to(x, y):
    """Move the mouse with a real input event (SetCursorPos doesn't reach Roblox)."""
    left, top, width, height = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # the whole virtual desktop
    _mouse(round((x - left) * 65535 / (width - 1)), round((y - top) * 65535 / (height - 1)),
           MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK)


def click_at(x, y, times=1):
    """Left-click a screen point, then put the mouse back. Roblox only takes a click once the mouse has been seen
    over the button: come in from just outside, rest on it, wiggle, click. times: that many clicks in a row on
    the spot (a card: one click doesn't always take)."""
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
    for _ in range(max(0, int(times) - 1)):
        time.sleep(0.12)
        _mouse(1, 0, MOUSEEVENTF_MOVE)        # (a nudge, so each one is a click of its own and not a double click)
        _mouse(-1, 0, MOUSEEVENTF_MOVE)
        _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
        time.sleep(0.08)
        _mouse(0, 0, MOUSEEVENTF_LEFTUP)
    time.sleep(0.2)
    _mouse_to(saved.x, saved.y)


CARD_CLICKS = 3      # left clicks on the picked card, one after the other (XinRosa: "just to be safe")
QUICK_CLICKS = ("Results", "Retry", "Confirm Retry")     # (after the boss: clicked with click_quick, v24)


def click_quick(x, y):
    """click_at in half the time (about 0.55 s instead of 1.1 s), for the buttons between two raids (Results,
    Retry, the question's green Retry): XinRosa, Dec 5: "make it click Results > Retry much faster". The same
    steps, shorter rests: in from just outside, rest on the button, wiggle, click, mouse back. If a click doesn't
    take, the brain sees the same screen at its next look and clicks again, as it always did."""
    check_stop()
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    _mouse_to(x - 30, y + 20)
    time.sleep(0.06)
    _mouse_to(x, y)
    time.sleep(0.18)
    _mouse(2, 0, MOUSEEVENTF_MOVE)
    time.sleep(0.05)
    _mouse(-2, 0, MOUSEEVENTF_MOVE)
    time.sleep(0.08)
    _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.08)
    _mouse(0, 0, MOUSEEVENTF_LEFTUP)
    time.sleep(0.08)
    _mouse_to(saved.x, saved.y)


def click_card(x, y, times=3):
    """v32 (XinRosa's clip, Dec 7: "it hovers over the card ... make it click faster"): the picked card. click_at
    rests on the spot for 0.8 s before its first click; here the first click comes after 0.17 s and the others
    0.2 s apart (still `times` clicks, each one its own: a card's first click doesn't always take). About 0.7 s
    in all, was 1.5 s."""
    check_stop()
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    _mouse_to(x - 12, y + 8)
    time.sleep(0.03)
    _mouse_to(x, y)
    time.sleep(0.09)
    _mouse(2, 0, MOUSEEVENTF_MOVE)
    time.sleep(0.02)
    _mouse(-2, 0, MOUSEEVENTF_MOVE)
    time.sleep(0.03)
    for i in range(max(1, int(times))):
        if i:
            time.sleep(0.12)
            _mouse(1, 0, MOUSEEVENTF_MOVE)        # (a nudge, so each one is a click of its own and not a double click)
            _mouse(-1, 0, MOUSEEVENTF_MOVE)
        _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
        time.sleep(0.06)
        _mouse(0, 0, MOUSEEVENTF_LEFTUP)
    time.sleep(0.08)
    _mouse_to(saved.x, saved.y)


def click_snap(x, y):
    """The quickest click (about 0.25 s): only for a remembered place whose result is checked right after (the
    Travel menu's three, Select Raid): if it doesn't take, the reading way does the step again."""
    check_stop()
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    _mouse_to(x - 12, y + 8)
    time.sleep(0.03)
    _mouse_to(x, y)
    time.sleep(0.09)
    _mouse(2, 0, MOUSEEVENTF_MOVE)
    time.sleep(0.02)
    _mouse(-2, 0, MOUSEEVENTF_MOVE)
    time.sleep(0.03)
    _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.05)
    _mouse(0, 0, MOUSEEVENTF_LEFTUP)
    time.sleep(0.04)
    _mouse_to(saved.x, saved.y)


def confirm_there(img, fx, fy):
    """True when the green Retry of the "Retry Raid?" question is at its place (fx, fy = shares of the window):
    green in more than 4.5% of the window's width, in a band around that spot. (Its green is cut into two
    short pieces by the word, too short for next_there's rule: measured in XinRosa's video, 7.6% with the button,
    0.2% on the results window before it.)"""
    h, w = img.shape[:2]
    x0, x1 = max(0, int((fx - 0.11) * w)), min(w, int((fx + 0.11) * w))
    y0, y1 = max(0, int((fy - 0.025) * h)), min(h, int((fy + 0.025) * h))
    sub = img[y0:y1, x0:x1].astype(int)
    if sub.size == 0:
        return False
    b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
    mask = (g > 110) & (g - r > 60) & (g - b > 60)
    return int((mask.sum(axis=0) >= 0.3 * mask.shape[0]).sum()) >= 0.045 * w


FAST_DARK = 18       # a loading screen: the window's top and bottom are darker than this (0 to 255)


def loading_now(sct, rect):
    """True while a stage loads: the screen is dark above and below the banner in the middle. Measured in XinRosa's
    four videos (Dec 5): two bands, 8 to 22% and 72 to 86% down the window, the middle 60% of its width. Loading:
    both at 0 to 15 (Curse City black, Fire Clan dark blue). A stage, also behind the dimmed card screen: 50 and
    up. Two small grabs, no reading: quick enough for ten checks a second."""
    w, h = rect["width"], rect["height"]
    for y0, y1 in ((0.08, 0.22), (0.72, 0.86)):
        box = {"left": rect["left"] + int(0.2 * w), "top": rect["top"] + int(y0 * h),
               "width": max(8, int(0.6 * w)), "height": max(4, int((y1 - y0) * h))}
        band = grab(sct, box)[::3, ::3]
        if float(cv2.cvtColor(np.ascontiguousarray(band[..., :3]), cv2.COLOR_BGR2GRAY).mean()) >= FAST_DARK:
            return False
    return True


def fast_pick(rect, card, nxt, most=10.0):
    """Fast Cards Pick (Raids page): three quick clicks on the card's place, three on Next Stage's place, and
    again, about fifteen clicks a second (XinRosa, Dec 5 10:16), for `most` seconds or until the next stage loads.
    The screen is checked for the loading screen (loading_now) after every click: dark twice in a row = loading,
    and it stops at once. card, nxt: screen points. Returns (seconds, clicks,
    "loading" / "timeout"). The stop keys end it between two clicks."""
    check_stop()
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    t0, clicks, dark, how = time.perf_counter(), 0, 0, "timeout"
    try:
        with mss.MSS() as sct:
            while how == "timeout" and time.perf_counter() - t0 < most:
                for x, y in (card, nxt):
                    _mouse_to(x - 5, y + 3)
                    time.sleep(0.008)
                    _mouse_to(x, y)
                    time.sleep(0.012)
                    for i in range(3):
                        check_stop()
                        _mouse(1 if i % 2 == 0 else -1, 0, MOUSEEVENTF_MOVE)     # (a nudge: each click its own)
                        time.sleep(0.008)
                        _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
                        time.sleep(0.03)
                        _mouse(0, 0, MOUSEEVENTF_LEFTUP)
                        clicks += 1
                        time.sleep(0.008)
                        try:                         # (after every click: about fifteen checks a second)
                            dark = dark + 1 if loading_now(sct, rect) else 0
                        except Exception:
                            dark = 0
                        if dark >= 2:
                            how = "loading"
                            break
                    if how != "timeout":
                        break
    except BaseException:
        _mouse_to(saved.x, saved.y)
        raise
    # (v25: the mouse goes back to where it was only when the stage is over. Between two stretches of clicking the
    #  macro takes one look at the screen, under a second: the mouse waits on Next Stage's place meanwhile, so it
    #  no longer jumps to your cursor's old place and back. A stretch is 10 s now, was 4.)
    if how == "loading":
        _mouse_to(saved.x, saved.y)
    return time.perf_counter() - t0, clicks, how


def next_there(img, fx, fy):
    """True when the green Next Stage button is at its place (fx, fy = shares of the window): wide, flat green
    (button_bits) in a band around that spot."""
    h, w = img.shape[:2]
    x0, x1 = max(0, int((fx - 0.1) * w)), min(w, int((fx + 0.1) * w))
    y0, y1 = max(0, int((fy - 0.025) * h)), min(h, int((fy + 0.025) * h))
    sub = img[y0:y1, x0:x1].astype(int)
    if sub.size == 0:
        return False
    b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
    bits = button_bits((g > 200) & (r < 120) & (b < 120) & (g - r > 100), w, h)
    return sum(q[2] for q in bits) >= 0.05 * w


NEXT_QUICK = {"fails": 0}      # (times in a row the quick Next Stage never saw its button: after 2 it is left out)


def next_spam(x, y, rect, most=4.5, gap=0.2, there_fn=None, tally=True):
    """Next Stage straight after a card pick (XinRosa's video: the card says CHOSEN, about 2.4 s later the button
    appears, and a click on it works at once). The mouse waits on the button's place and the screen is checked ten
    times a second (only the colour, no reading); the moment the green button is there it is clicked, again every
    `gap` s while it stays. Nothing is clicked before the button is there: the cards are still up at first, and
    with three cards the middle one lies under that spot. Stops when the button was there and is gone (the stage
    loads) or after `most` seconds. Returns (seconds it took, clicks, "gone" / "timeout").
    there_fn, tally: the same wait-and-click for another green button (the "Retry Raid?" question's Retry, with
    confirm_there): its own rule for "the button is there", and not counted in NEXT_QUICK."""
    check_stop()
    there_fn = there_fn or next_there
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    t0, clicks, seen, how = time.perf_counter(), 0, False, "timeout"
    fx, fy = (x - rect["left"]) / rect["width"], (y - rect["top"]) / rect["height"]
    _mouse_to(x - 20, y + 12)
    time.sleep(0.05)
    _mouse_to(x, y)
    try:
        with mss.MSS() as sct:
            while time.perf_counter() - t0 < most:
                check_stop()
                try:
                    there = there_fn(grab(sct, rect), fx, fy)
                except Exception:
                    there = False
                if there:
                    seen = True
                    _mouse(2, 0, MOUSEEVENTF_MOVE)
                    _mouse(-2, 0, MOUSEEVENTF_MOVE)
                    time.sleep(0.03)
                    _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
                    time.sleep(0.06)
                    _mouse(0, 0, MOUSEEVENTF_LEFTUP)
                    clicks += 1
                    time.sleep(gap)
                elif seen:
                    how = "gone"
                    break
                else:
                    time.sleep(0.08)
    finally:
        _mouse_to(saved.x, saved.y)
    if tally:
        NEXT_QUICK["fails"] = 0 if how == "gone" else NEXT_QUICK["fails"] + 1
    return time.perf_counter() - t0, clicks, how


def click_spam(x, y, times=3, gap=0.25):
    """A few quick left clicks on a spot where a button is about to be (Next Stage right after a card): the mouse
    goes there, and every click comes with a small wiggle so Roblox has seen the mouse over it. About 1 second."""
    check_stop()
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    _mouse_to(x - 20, y + 12)
    time.sleep(0.05)
    _mouse_to(x, y)
    time.sleep(0.12)
    for i in range(max(1, int(times))):
        _mouse(2, 0, MOUSEEVENTF_MOVE)
        _mouse(-2, 0, MOUSEEVENTF_MOVE)
        time.sleep(0.05)
        _mouse(0, 0, MOUSEEVENTF_LEFTDOWN)
        time.sleep(0.07)
        _mouse(0, 0, MOUSEEVENTF_LEFTUP)
        if i < times - 1:
            time.sleep(gap)
    time.sleep(0.15)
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
    clicked = mono()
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
KEY_SCALE_1280 = 0.71   # v37: the key picture's size in a 1280-wide game window (measured: Fire Clan results, Dec 8)


def find_key(img, lines, used_slot=False):
    """The raid key (helmet + key) among the Obtained Rewards of a results screen: its match score (0..1), or None
    when the rewards can't be placed (both titles must be read). The "Key used" slot on the right is left out;
    used_slot=True looks only in that slot instead (a key you used this raid)."""
    global _KEY
    got = logic.has_phrase(lines, "obtained rewards", 0.8)
    used = logic.has_phrase(lines, "key used", 0.8)
    if got is None:
        return None
    h, w = img.shape[:2]
    if used is None:
        # v37 (XinRosa, Dec 8, 19:24: a key in Fire Clan's rewards, "0 keys obtained" on Discord; Bresiak's Small
        # chest keys on Dec 7 too): with no "Key used" slot on the screen (Fire Clan has none: no keys are used
        # there) or its title not read, the key was never looked for. The panel's size then comes from the
        # window's (the macro keeps the game at one size), and only the first rewards are looked at, so a "Key
        # used" slot whose title wasn't read can't count as a dropped key.
        if used_slot:
            return None
        k = KEY_SCALE_1280 * w / FIXED_SIZE[0]
        sx0, sx1 = max(0, int(got[1][0] - 10 * k)), min(w, int(got[1][0] + 420 * k))
    else:
        gap = used[1][0] - got[1][0]   # (the size of the panel on this screen: both text boxes are padded alike)
        if gap < 150:
            return None
        k = gap / KEY_GAP
        if used_slot:   # (the slot under "Key used": from just left of that title to past its right end)
            sx0, sx1 = max(0, int(used[1][0] - 40 * k)), min(w, int(used[1][0] + 100 * k))
        else:
            sx0, sx1 = max(0, int(got[1][0] - 10 * k)), min(w, int(used[1][0] - 25 * k))   # (stops before "Key used")
    if _KEY is None:
        _KEY = cv2.imdecode(np.frombuffer(base64.b64decode("".join(KEY_PNG)), np.uint8), cv2.IMREAD_COLOR)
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
    if (KEY_CHECK["done"] and KEY_CHECK["used"]) or mono() > KEY_CHECK["until"] or img is None:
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


def key_fresh(sct, rect, lines, stats, brain):
    """v35 (Bresiak, Dec 7: "here I drop one but not showing", on Small chest; the logs: 0 keys counted in 394 raids
    won on the Small chest path (Rin 320, XinRosa 19, Bresiak 55), 37 in 425 with the chests opened, 9%): on the
    Small chest path the macro clicks Results itself and the very next look catches the results window the moment
    it opens: its titles are there, its rewards aren't yet (they pop in a few tenths of a second later). That
    picture was the only one the key was looked for in: Retry is clicked right after. By the time the window's text
    has been read the rewards are in (the webhook's own picture, taken at that moment, shows them): so the key is
    looked for once more, in a picture taken now, at the places the titles were read at. Costs one grab."""
    if KEY_CHECK["done"] or rect is None or not lines:
        return
    try:
        key_check(grab(sct, rect), lines, stats, brain)
    except Stopped:
        raise
    except Exception as exc:
        log(f"(couldn't take a second look for the raid key: {type(exc).__name__})")
        return
    if KEY_CHECK["done"]:
        log("(the key was seen on the second picture, taken after the results window was read)")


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
    t0 = mono()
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
        while mono() - t0 < float(cfg.get("boss_arrive_wait", 12)):
            pause(0.2)
            img = grab(s, rect)
            cur = small(img)
            diff = float(np.abs(cur - prev).mean()) if prev is not None else 99.0
            prev = cur
            el = mono() - t0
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
    while mono() < limit:
        with mss.MSS() as s:
            point = find_castle_banners(grab(s, rect))
        if point is not None:
            seen = point
            gone = 0
        else:
            gone += 1
        # gone over the top of the screen (the top band isn't searched) a while after the click: you're up there
        if (gone >= 3 and seen is not None and seen[1] <= 0.16 * h and mono() - clicked >= 3.0):
            at = mono()
            log(f"Marines: up at the castle ({at - clicked:.1f}s after the click, banners above the screen)")
            return at
        # up at the castle: the banners sit still, high on the screen (or well above where they were at the click:
        # the camera tilt differs from stage to stage)
        high = point is not None and (point[1] <= cfg.get("arrive_y", 0.20) * h
                                      or (start_y is not None and point[1] <= start_y - 0.03 * h))
        if high and last is not None and abs(point[0] - last[0]) + abs(point[1] - last[1]) <= 0.006 * rect["width"]:
            still += 1
            if still >= 3:
                at = mono()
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
                pause(max(0.0, clicked + after - mono()))
                hold_key("q", held)
            # backup: still in the same place on screen 2s later = you didn't move (click ignored): once more
            if qs:
                pause(max(0.0, clicked + 2.3 - mono()))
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


def points_mode():
    """True for "Camp points": your own 2 to 6 camp spots, anywhere on the screen (a named set)."""
    return (SHARED.get("cfg") or {}).get("farm_mode", "sway") == "points"


def camp_sets():
    """Your camp point sets: {name: [[x, y], ...]} (only well-formed ones, 2 to 6 points each)."""
    sets = (SHARED.get("cfg") or {}).get("camp_sets")
    good = {}
    for name, pts in (sets.items() if isinstance(sets, dict) else ()):
        try:
            pts = [[float(x), float(y)] for x, y in pts]
        except (TypeError, ValueError):
            continue
        if 2 <= len(pts) <= 6 and all(0 <= x <= 1 and 0 <= y <= 1 for x, y in pts):
            good[str(name)] = pts
    return good


def camp_points():
    """The points of the set in use ([] if there is none yet)."""
    sets = camp_sets()
    name = (SHARED.get("cfg") or {}).get("camp_set")
    return sets.get(name) or (next(iter(sets.values())) if sets else [])


def save_camp_sets(sets, use=None):
    changes = {"camp_sets": sets}
    if use is not None:
        changes["camp_set"] = use
    if SHARED.get("cfg") is not None:
        SHARED["cfg"].update(changes)
    save_user_config(changes)


def start_point_setup(name, count):
    """Window button "Set camp points": F8 on each of `count` camps (2 to 6) saves them as the set `name`."""
    name = " ".join(str(name or "").split())[:24]
    if not name:                         # (no name typed: always "My camps", setting it again replaces it)
        name = "My camps"
    if len(name) < 2:
        raise ValueError("a name of 2 to 24 letters for the set")
    if not 2 <= int(count) <= 6:
        raise ValueError("2 to 6 camps")
    if FARMING:
        raise ValueError("stop the farm first")
    CAMP_SETUP.update(i=0, order=list(range(int(count))), set=name, points=[], street=False)
    log(f"Setting camp points '{name}' ({int(count)}): in Roblox, put the mouse on camp 1 and press F8. "
        "They can be anywhere on the screen. Keep the camera as it is while you set them.")


def camp_name(i):
    """How the log names camp i: "camp 2" for 3 Camps (Roof/Street) and Camp points, "top-right camp" on the
    4-camp roof."""
    if points_mode() and not CAMP_SETUP.get("street"):
        return f"camp {i + 1}"
    street = three_camps() or CAMP_SETUP.get("street")
    return f"camp {[0, 1, 3].index(i) + 1}" if street and i in (0, 1, 3) else f"{CAMP_NAMES[i]} camp"


AFK_JUMP = 540.0     # seconds of standing before the Ant Invasion farm jumps: 9 minutes (see afk_cycle)


def afk_mode():
    """True for the Ant Invasion farm: stand at the boss with auto attack on (set by End / the queue, not by F6)."""
    return (SHARED.get("cfg") or {}).get("farm_mode", "sway") == "afk"


# --- v45: the Ant Invasion farm notices that it isn't standing at the boss any more ----------------------------------
# (XinRosa's other PC, Dec 12: the game updated from v1.1.0 to v1.1.3 and moved her to a new server, with no
#  "Disconnected" box. She respawned in a town, and the farm "stood at the boss" there for hours: it jumped, clicked
#  the AFK screen away and counted the gems that still came in by themselves, 4,080 an hour where the boss had given
#  more than twice that. Nothing looked at where it stood. Her words: "shouldn't it go to the gem farm again after?")
# How it tells: every 5 minutes of standing it notes the gems per hour of those 5 minutes. Once it has 3 notes (15
# minutes at the boss), a new one below 60% of their middle value counts as slow (the middle value, so one lucky or
# unlucky stretch changes nothing). Two slow ones in a row, 10 minutes: the trip to the boss again. At most twice, 20
# minutes apart; if the gems are still slow after that, the game gives less now (an event ended, another team) and
# the slow rate is the normal one from there.
MOVED = {"rates": [], "t0": None, "g0": None, "seen": 0.0, "low": 0, "tries": 0, "trip_t": -1e9, "due": False,
         "base": None, "rate": None, "keep": False}
MOVED_SAMPLE = 300.0      # seconds of standing per note
MOVED_MIN = 3             # notes before a slow one can be told
MOVED_FRACTION = 0.6      # below this share of the usual rate = slow
MOVED_TRIES = 2           # trips back before the slow rate is taken as normal
MOVED_GAP = 1200.0        # seconds between two trips back
MOVED_KEEP = 24           # notes kept (the last 2 hours)


def moved_reset():
    MOVED.update(rates=[], t0=None, g0=None, seen=0.0, low=0, tries=0, trip_t=-1e9, due=False, base=None, rate=None,
                 keep=False)


def moved_window(now=None):
    """A new 5 minutes start here (after a trip: its seconds without gems aren't the boss's rate)."""
    now = mono() if now is None else now
    MOVED.update(t0=now, g0=GEMS.get("last"), seen=now)


def moved_tick(now=None):
    """Called about once a second while the Ant Invasion farm stands at the boss. "trip": the gems have come in far
    slower than before for 10 minutes, go back to the boss. "back": they are as before again after such a trip.
    "settled": still slow after the trips, taken as normal now. Else None. MOVED["rate"] / ["base"]: the last 5
    minutes' gems per hour and the usual ones."""
    now = mono() if now is None else now
    gap = now - MOVED["seen"] > 30.0          # (the farm wasn't standing: Geto, a rejoin, a pause: a new 5 minutes)
    MOVED["seen"] = now
    g = GEMS.get("last")
    if gap or MOVED["t0"] is None or MOVED["g0"] is None or g is None:
        MOVED.update(t0=now, g0=g)
        return None
    if now - MOVED["t0"] < MOVED_SAMPLE:
        return None
    secs, g0 = now - MOVED["t0"], MOVED["g0"]
    MOVED.update(t0=now, g0=g)
    if now - (GEMS.get("last_t") or -1e9) > 60.0 or g < g0:
        return None            # (the gem number wasn't read lately, or the count began again: no note from this)
    rate = (g - g0) * 3600.0 / secs
    rates = MOVED["rates"]
    if len(rates) < MOVED_MIN:
        rates.append(rate)
        return None
    mid = sorted(rates)
    base = mid[len(mid) // 2] if len(mid) % 2 else (mid[len(mid) // 2 - 1] + mid[len(mid) // 2]) / 2.0
    MOVED.update(base=base, rate=rate)
    if base <= 0 or rate >= MOVED_FRACTION * base:
        was = MOVED["tries"]
        MOVED.update(low=0, tries=0)
        rates.append(rate)
        del rates[:-MOVED_KEEP]
        return "back" if was else None
    MOVED["low"] += 1
    if MOVED["low"] < 2:
        return None
    if MOVED["tries"] >= MOVED_TRIES:
        MOVED.update(rates=[rate], low=0, tries=0)
        return "settled"
    if now - MOVED["trip_t"] < MOVED_GAP:
        return None
    MOVED.update(tries=MOVED["tries"] + 1, trip_t=now, low=0)
    return "trip"


FARM_POST_MINUTES = 30.0     # v45: the gem farm's own Discord messages with "Every N raids" picked (see below)


def farm_post_every(cfg):
    """Seconds between the gem farm's own Discord messages. v45 (XinRosa, Dec 12: gem farm only from the panel, no
    message all night: "I thought it'd show like it always does with raids ... every 30 minutes would send a
    screenshot if set to gem farm only"): with "Every N raids" picked the gem farm has no raids to count, so it
    posts every 30 minutes by itself; with "Every N minutes" it is that number, as before."""
    if cfg.get("webhook_mode", "raids") == "minutes":
        return max(1.0, float(cfg.get("webhook_minutes", 30) or 30)) * 60
    return FARM_POST_MINUTES * 60


def farm_name():
    return ("Ant Invasion farm" if afk_mode() else "Camp points" if points_mode() else "Camp farm" if three_camps()
            else "Rooftop farm")
DEFAULT_CAMPS = [[0.151, 0.362], [0.656, 0.085], [0.740, 0.325], [0.893, 0.818]]  # (from your recording)
OLD_FARMS = {"camps3": ("My 3 camps", [0, 1, 3]), "camps4": ("Rooftop 4 camps", [0, 1, 2, 3])}


def farm_mode_upgrade(user):
    """v22: F6 has only Sway and Camp points. An old "3 camps" / "Rooftop: all 4 camps" choice (also inside a saved
    profile) becomes a camp point set made of the same saved camp spots, and F6 clicks them as before. The camp
    spots themselves stay: End and the queue's gem step use them. Returns the changes to save ({} if none)."""
    sets = dict(user.get("camp_sets") or {}) if isinstance(user.get("camp_sets"), dict) else {}
    camps = [list(c) for c in (user.get("camps") or DEFAULT_CAMPS)]
    camps += [list(c) for c in DEFAULT_CAMPS[len(camps):]]
    changes = {}

    def upgrade(mode):
        name, idx = OLD_FARMS[mode]
        if name not in sets:
            sets[name] = [[round(float(camps[i][0]), 4), round(float(camps[i][1]), 4)] for i in idx]
            changes["camp_sets"] = sets
        return name

    if user.get("farm_mode") in OLD_FARMS:
        changes.update(farm_mode="points", camp_set=upgrade(user["farm_mode"]))
    profs = user.get("profiles")
    if isinstance(profs, dict):
        new = {}
        for pname, p in profs.items():
            if isinstance(p, dict) and p.get("farm_mode") in OLD_FARMS:
                p = dict(p, farm_mode="points", camp_set=upgrade(p["farm_mode"]))
                changes["profiles"] = new
            new[pname] = p
    return changes


FAST_RESET_KEY = "fast_cards_v33"


def fast_cards_upgrade(user):
    """v33 (XinRosa, Dec 7: "have Fast Cards unchecked for all raids, even if already checked for people, upon
    updating to v33 or downloading v33 for the first time"): once per PC, Fast Cards Pick is switched off, also
    inside every saved profile. After that it is the user's switch again. Returns the changes to save ({} if this
    was done before)."""
    if user.get(FAST_RESET_KEY) is True:
        return {}
    changes = {"fast_cards": False, FAST_RESET_KEY: True}
    profs = user.get("profiles")
    if isinstance(profs, dict) and any(isinstance(p, dict) and p.get("fast_cards") for p in profs.values()):
        changes["profiles"] = {name: (dict(p, fast_cards=False) if isinstance(p, dict) and p.get("fast_cards") else p)
                               for name, p in profs.items()}
    return changes


GETO_SWITCH_KEY = "gem_geto_v34"


def geto_switch_upgrade(user):
    """v34 (XinRosa, Dec 7: people's queues went to Geto in their gem step although they had no Geto step: the
    "Geto and Gem farm" preset had switched "In a Gem farm step, go to Geto every time he is back" on, and it stayed
    on for the queue they built afterwards). From v34 the Queue page keeps that switch in step with the steps; this
    is the same for what is saved already, once per PC: a queue without a Geto step gets the switch off, also inside
    saved profiles. It is never switched ON here. Returns the changes to save ({} if this was done before)."""
    if user.get(GETO_SWITCH_KEY) is True:
        return {}

    def off(d):
        q = d.get("queue")
        q = q if isinstance(q, list) else DEFAULT_QUEUE
        return bool(d.get("gem_geto")) and not any(isinstance(x, dict) and x.get("type") == "geto" for x in q)
    changes = {GETO_SWITCH_KEY: True}
    if off(user):
        changes["gem_geto"] = False
    profs = user.get("profiles")
    if isinstance(profs, dict) and any(isinstance(p, dict) and off(p) for p in profs.values()):
        changes["profiles"] = {name: (dict(p, gem_geto=False) if isinstance(p, dict) and off(p) else p)
                               for name, p in profs.items()}
    return changes


def start_camp_setup():
    """Window button / command: save the street's 3 camp spots one by one (mouse over the camp, F8): the ones End
    and the queue's gem step click at the Curse City street spot, whatever farm is picked for F6."""
    if FARMING:
        raise ValueError("stop the farm first")
    CAMP_SETUP["order"] = [0, 1, 3]
    CAMP_SETUP["set"] = None             # (the street camp spots, not a camp point set)
    CAMP_SETUP["street"] = True
    CAMP_SETUP["i"] = 0
    log(f"Setting the street camp spots (3): stand at the Curse City street gem spot, put the mouse on "
        f"{camp_name(0)} in Roblox and press F8.")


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
    if CAMP_SETUP.get("set"):            # a camp point set (2 to 6 points, anywhere): its own list, saved at the end
        pts = CAMP_SETUP["points"] + [[round(fx, 4), round(fy, 4)]]
        CAMP_SETUP["points"] = pts
        log(f"Camp {len(pts)} saved ({len(pts)}/{len(order)}).")
        if len(pts) < len(order):
            CAMP_SETUP["i"] = len(pts)
            log(f"Now camp {len(pts) + 1}: mouse on it, F8.")
        else:
            name = CAMP_SETUP["set"]
            CAMP_SETUP.update(i=None, set=None, points=[])
            save_camp_sets(dict(camp_sets(), **{name: pts}), use=name)
            log(f"Camp points '{name}' saved ({len(pts)} camps). Keep the camera as it is now, then F6.")
        return
    street = three_camps() or CAMP_SETUP.get("street")
    camps = list((load_user_config() or {}).get("camps") or [list(c) for c in DEFAULT_CAMPS])
    camps[i] = [round(fx, 4), round(fy, 4)]
    save_user_config({"camps": camps})
    if SHARED.get("cfg") is not None:
        SHARED["cfg"]["camps"] = camps
    log(f"{camp_name(i)[0].upper() + camp_name(i)[1:]} saved ({step + 1}/{len(order)}).")
    if step + 1 < len(order):
        CAMP_SETUP["i"] = step + 1
        log(f"Now {'' if street else 'the '}{camp_name(order[step + 1])}: mouse on it, F8.")
    else:
        CAMP_SETUP["i"] = None
        CAMP_SETUP["street"] = False
        if street:
            # (remember where the Sakura-Dori sign is in this view: the End trip turns the camera back to it, so
            # the saved camp spots fit)
            try:
                with mss.MSS() as sct:
                    sx = sign_x(sct, rect)
                if sx is not None:
                    save_user_config({"street_sign_x2": round(sx, 3)})
                    if SHARED.get("cfg") is not None:
                        SHARED["cfg"]["street_sign_x2"] = round(sx, 3)
                    log(f"(Street view saved too: the End trip will turn the camera to this view, sign at {sx:.2f})")
            except Exception:
                pass
        log("All 3 street camp spots saved. End and the queue's gem step click them at the street spot.")


def el_since(t):
    return mono() - t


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


GEM_PLACE = {"gem": None, "next": None}   # v36: where the gem number and the currency right of it stand (see below)


# v42 (a member's Discord report, Dec 10: his "Geto defeated" message had no gems line at all. His currency bar starts
# with the gems: the game lets you choose what the bar shows, and he doesn't show the coins. The gem number was
# found as "the number right of the coins (a number of 7 digits or more)", so with no coins in the bar, or fewer
# than 1,000,000 of them, it was never found.) Now the gem number is the one with the blue gem icon right before
# it. The icon, measured on 76 of our pictures at 1280x720: a blue shape 16 px wide and 21 px high that fills 0.60
# to 0.68 of its box, median hue 109-110, saturation 166-171, brightness 215-228. Everything is taken in units of
# the number's own height, so it holds at any window size. The old way stays as the fallback.
# (A blue piece of a champion's card, cut off by the edge of the place looked at, once passed for it in a Geto
# picture: hue 113, brightness 176. So the hue and brightness are held close to the icon's own, and a shape that
# touches the edge of the place looked at doesn't count.)
GEM_ICON = {"lo": (100, 110, 110), "hi": (130, 255, 255), "hue": (107, 112), "sat": 140, "val": 195,
            "fill": (0.52, 0.76), "shape": (0.62, 0.92), "high": (0.75, 1.7), "wide": (0.5, 1.3), "gap": 1.2}
GEM_HOW = {"told": False}


def gem_icon_left(img, box):
    """v42: the blue gem icon stands right before the number in `box` (x0, y0, x1, y1 in img's own pixels)?"""
    a, b, c, d = (int(v) for v in box)
    ch = d - b
    if ch < 6 or img is None:
        return False
    h, w = img.shape[:2]
    x0, x1 = max(0, a - int(2.6 * ch)), min(w, a + max(2, int(0.6 * ch)))
    y0, y1 = max(0, b - int(0.9 * ch)), min(h, d + int(0.9 * ch))
    if x1 - x0 < 6 or y1 - y0 < 6:
        return False
    hsv = cv2.cvtColor(np.ascontiguousarray(img[y0:y1, x0:x1, :3]), cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, GEM_ICON["lo"], GEM_ICON["hi"])
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask, 8)
    cy = (b + d) / 2
    for i in range(1, n):
        bx, by, bw, bh, area = (int(v) for v in st[i])
        if bx <= 0 or by <= 0 or bx + bw >= x1 - x0 or by + bh >= y1 - y0:
            continue                                    # (cut off by the edge of the place looked at)
        if not (GEM_ICON["high"][0] * ch <= bh <= GEM_ICON["high"][1] * ch
                and GEM_ICON["wide"][0] * ch <= bw <= GEM_ICON["wide"][1] * ch):
            continue
        if not (GEM_ICON["shape"][0] <= bw / bh <= GEM_ICON["shape"][1]
                and GEM_ICON["fill"][0] <= area / (bw * bh) <= GEM_ICON["fill"][1]):
            continue
        if a - (x0 + bx + bw) > GEM_ICON["gap"] * ch or abs(y0 + by + bh / 2 - cy) > 0.45 * ch:
            continue                                    # (too far left of the number, or not on its line)
        px = hsv[lab == i]
        if (GEM_ICON["hue"][0] <= float(np.median(px[:, 0])) <= GEM_ICON["hue"][1]
                and float(np.median(px[:, 1])) >= GEM_ICON["sat"] and float(np.median(px[:, 2])) >= GEM_ICON["val"]):
            return True
    return False


def gems_from_lines(lines, img=None):
    """The gem total in the currency bar at the bottom. v42: with the picture the text was read from (img), it is
    the number that has the blue gem icon right before it (see gem_icon_left): the bar may show any currencies, in
    any order. When no number has the icon (or no picture is given), the old way: in the row that holds the
    coins (the long number), the next number to its right. None if it can't be found.
    v36 (XinRosa: "Gems is the only thing needs to be counted there"): when the gem number itself isn't read on a
    look, the next currency along (the red one) used to be taken for it. Now the bar's layout is remembered from
    the looks that read both: how far right of the coins the gems and the currency after them stand (in units of
    the coins' text height, so it holds at any window size). A lone number that stands nearer the next currency's
    place than the gems' place is not the gems: None."""
    nums = []
    for text, r in lines:
        t = text.replace(" ", "").replace(".", ",")
        if re.fullmatch(r"[0-9][0-9,]*", t):
            nums.append((int(t.replace(",", "")), r, len(t.replace(",", ""))))
    if img is not None and nums:
        try:
            marked = [n for n in nums if n[2] <= 9 and gem_icon_left(img, n[1])]
        except Exception:
            marked = []
        if len(marked) == 1:                            # (none, or more than one: the old way decides)
            if not GEM_HOW["told"]:
                GEM_HOW["told"] = True
                log("(gems: the gem number is found by the blue gem icon in front of it)")
            return marked[0][0]
    coins = [n for n in nums if n[2] >= 7]
    if not coins:
        return None
    c = max(coins, key=lambda n: n[1][2] - n[1][0])     # (the widest long number: the coins)
    cy, ch = (c[1][1] + c[1][3]) / 2, max(1, c[1][3] - c[1][1])
    right = sorted((n for n in nums if n[1][0] > c[1][2] and abs((n[1][1] + n[1][3]) / 2 - cy) < 0.8 * ch),
                   key=lambda n: n[1][0])
    if not right:
        return None
    gx = (right[0][1][0] - c[1][2]) / ch               # (the first number's distance from the coins' right end)
    if len(right) >= 2:
        GEM_PLACE["gem"], GEM_PLACE["next"] = gx, (right[1][1][0] - c[1][2]) / ch
    elif GEM_PLACE["gem"] is not None and GEM_PLACE["next"] is not None:
        if gx > (GEM_PLACE["gem"] + GEM_PLACE["next"]) / 2:
            return None                                 # (the gems weren't read: that is the currency after them)
    return right[0][0]


def read_gems(sct, rect):
    """The gem total from the bottom bar (read with OCR), or None."""
    w, h = rect["width"], rect["height"]
    box = {"left": rect["left"] + int(0.15 * w), "top": rect["top"] + int(0.78 * h),
           "width": int(0.7 * w), "height": int(0.17 * h)}
    img = grab(sct, box)
    img = cv2.resize(img, None, fx=1.6, fy=1.6, interpolation=cv2.INTER_CUBIC)   # (small digits)
    try:
        return gems_from_lines(exact_lines(img), img)
    except Exception:
        return None


# --- Gems this run: ONE count for raids, Geto and the gem farm. Every reading of the gem total in the bottom bar
# goes through session_gems(). v25 (XinRosa: "+39,407 and 443,524 per hour, impossible"): it counts from the moment
# something is started (F4, F5, F6, F7, a button) and is back at 0 once everything is stopped; and a higher total
# only counts once the NEXT reading agrees with it, so one misread digit (312,289 read as 342,289) never shows.
SGEMS = {"last": None, "last_t": 0.0, "pend": None, "gained": 0, "secs": 0.0, "odd": None, "odd_n": 0,
         "looked": 0.0, "idle": False, "rises": [], "odd_told": -1e9}
SGEMS_STEP = 50000      # (more than this between two readings isn't farming: a misread, or gems bought / traded)
SGEMS_GAP = 600.0       # (no reading for this long: that time and its gems don't count)
SGEMS_UNDO = 600.0      # v34: a drop of the total takes the rises counted in the last this-many seconds out again
SGEMS_LOCK = threading.Lock()       # (the raid loop and the queue's Geto both hand in readings)
# v34 (Rin's webhook, Dec 7: "+1,979,296 Gems this session (190,445 per hour)" after 8.5 hours of Fire Clan Tier 12;
# his log: the total went from 17,000 to 49,000 that whole day). Two changes:
#  - during raids the gem total used to be picked out of ALL the text read off the window ("the number right of the
#    longest number"): in a fight other long numbers are up. Now only the currency bar's strip counts (GEM_STRIP,
#    the gem farm's own box), and only in stages 1 to 3 (not at the boss: chests, rewards, the results window).
#  - a rise that was counted and then turns out wrong (the total reads lower again, three readings in a row) is
#    taken out of the count again. Gems only go down by spending them (summons), which nobody does while the macro
#    has the keyboard and mouse; if it does happen, the count loses the last SGEMS_UNDO seconds' rises at most.
GEM_STRIP = (0.15, 0.78, 0.85, 0.95)    # the currency bar at the bottom, as fractions of the window (x0, y0, x1, y1)


def session_gems_reset():
    with SGEMS_LOCK:
        SGEMS.update(last=None, last_t=0.0, pend=None, gained=0, secs=0.0, odd=None, odd_n=0, looked=0.0, idle=False,
                     rises=[], odd_told=-1e9)


def session_gems_idle():
    """Nothing is running any more (the main loop says so): the count shows 0 from now on, and the next reading,
    after something is started again, begins a new count."""
    SGEMS["idle"] = True


def session_gems(v, now=None):
    """A reading of the gem total (None = couldn't read it). What it went up by is added to this run's count, once
    the next reading agrees (it is the same or higher, by no more than SGEMS_STEP). A lower total, or a jump of more
    than SGEMS_STEP, is ignored until three readings in a row agree on it: then the count goes on from that total
    (v34: and a lower total takes the rises counted above it in the last SGEMS_UNDO seconds out again; what the
    count did with such a reading is written to the log)."""
    if v is None:
        return
    with SGEMS_LOCK:
        told = _session_gems(v, mono() if now is None else now)
    if told:
        log(told)


def _session_gems(v, now):
    """Returns a line for the log, or None."""
    g = SGEMS
    if g["idle"]:                    # (everything had been stopped: a new count)
        g.update(last=None, last_t=0.0, pend=None, gained=0, secs=0.0, odd=None, odd_n=0, idle=False, rises=[])
    if g["last"] is None or now - g["last_t"] > SGEMS_GAP:
        g.update(last=v, last_t=now, pend=None, odd=None, odd_n=0, rises=[])
        return None
    g["secs"] += now - g["last_t"]
    g["last_t"] = now
    d = v - g["last"]
    if 0 <= d <= SGEMS_STEP:
        p = g["pend"]
        if p is not None and p <= v:             # (the higher total read before is confirmed: it counts now)
            g["gained"] += p - g["last"]
            g["rises"].append((now, g["last"], p))
            del g["rises"][:-200]
            g["last"] = p
        g["pend"] = v if v > g["last"] else None  # (this reading waits for the next one)
        g.update(odd=None, odd_n=0)
        return None
    g["odd_n"] = g["odd_n"] + 1 if g["odd"] is not None and 0 <= v - g["odd"] <= SGEMS_STEP else 1
    g["odd"] = v
    if g["odd_n"] < 3:
        if now - g["odd_told"] >= 60:            # (for a log that shows what the count was handed: once a minute)
            g["odd_told"] = now
            return (f"(gems: a reading of {v:,} doesn't fit the total of {g['last']:,}: not counted, unless the next "
                    f"readings agree with it)")
        return None
    was, undone = g["last"], 0
    if v < was:
        rises = g["rises"]
        while rises and rises[-1][2] > v and now - rises[-1][0] <= SGEMS_UNDO:
            _t, low, high = rises.pop()
            undone += high - max(low, v)
            if low <= v:
                break
        g["gained"] = max(0, g["gained"] - undone)
    g.update(last=v, pend=None, odd=None, odd_n=0)
    if v < was and undone:
        return (f"\U0001F48E Gems: the total reads {v:,} (three readings in a row), not {was:,}: +{undone:,} that was "
                f"counted in the last {SGEMS_UNDO / 60:g} minutes is taken out of this session's count again")
    if v < was:
        return (f"\U0001F48E Gems: the total reads {v:,} (three readings in a row), it was {was:,}: the session's "
                f"count goes on from here")
    return (f"\U0001F48E Gems: the total reads {v:,} (three readings in a row), up from {was:,} in one go: that isn't "
            f"farmed, so it isn't counted; the session's count goes on from here")


def session_gems_look(sct, rect):
    """Reads the gem total for the session count, at most every 30s (for the parts that don't read it by
    themselves: waiting for Geto and fighting him). (v25: every 12 s; was 30.)"""
    now = mono()
    if now - SGEMS["looked"] < 12:
        return
    SGEMS["looked"] = now
    try:
        session_gems(read_gems(sct, rect))
    except Exception:
        pass


def gems_row():
    """For the webhook messages: "💎 **+5,252** Gems this session (**623** per hour)", or None before the first reading."""
    rate, gained = gems_display()
    if not gained:
        return None
    return f"💎 **{gained}** Gems this session" + (f" (**{rate}** per hour)" if rate != "-" else "")


GEMS = {"start": None, "start_t": 0.0, "last": None, "last_t": 0.0, "checked": 0.0, "told": 0.0, "hist": [],
        "fails": 0}


def gems_reset():
    GEMS.update(start=None, start_t=0.0, last=None, last_t=0.0, checked=0.0, told=0.0, hist=[], fails=0,
                up_t=mono())


def gems_rate(since_secs):
    """Gems per hour over the last `since_secs` seconds (from the readings), or None."""
    hist = GEMS["hist"]
    if len(hist) < 2:
        return None
    now_t, now_v = hist[-1]
    old = next(((t, v) for t, v in hist if now_t - t <= since_secs), None)
    if old is None or now_t - old[0] < 60:
        return None
    return (now_v - old[1]) * 3600 / (now_t - old[0])


def gems_tick(sct, rect):
    """While a gem farm runs: read the gem total every 10s (v25; was 30) and log gems/hour every 5 minutes."""
    now = mono()
    if now - GEMS["checked"] < 10:
        return
    GEMS["checked"] = now
    v = read_gems(sct, rect)
    session_gems(v, now)
    if v is None or (GEMS["last"] is not None and not (GEMS["last"] <= v <= GEMS["last"] + 20000)):
        GEMS["fails"] += 1     # (misread, or gems were spent: ignore it; three in a row: start counting again)
        if GEMS["fails"] >= 3 and v is not None:
            GEMS.update(start=v, start_t=now, last=v, last_t=now, hist=[(now, v)], fails=0)
        elif GEMS["fails"] == 6 and v is None:
            log("!! Gems/hour: can't read the gem number in the bottom bar")
        return
    GEMS["fails"] = 0
    if GEMS["last"] is None or v > GEMS["last"]:
        GEMS["up_t"] = now                      # (gems went up: the farm works)
    if GEMS["start"] is None:
        GEMS.update(start=v, start_t=now, told=now)
        GEMS["first"] = v
        log(f"💎 Gems: {v:,} now, counting from here (gems/hour every 5 minutes)")
    GEMS.update(last=v, last_t=now)
    GEMS["hist"].append((now, v))
    GEMS["hist"] = [p for p in GEMS["hist"] if now - p[0] <= 3600]
    SHARED["gems"] = dict(total=v, gained=v - GEMS["start"], mins=(now - GEMS["start_t"]) / 60)
    if now - GEMS["told"] >= 300:
        GEMS["told"] = now
        mins = (now - GEMS["start_t"]) / 60
        gained = v - GEMS["start"]
        avg = gained * 60 / mins if mins > 0 else 0
        recent = gems_rate(300)
        log(f"💎 Gems: +{gained:,} in {mins:.0f}m ({avg:,.0f}/h"
            + (f", last 5 min {recent:,.0f}/h" if recent is not None else "") + f") · total {v:,}")


RGEMS = {"start": None, "start_t": 0.0, "last": None, "last_t": 0.0, "checked": 0.0, "runs0": 0, "secs": 0.0}


def raid_gems_reset():
    RGEMS.update(start=None, start_t=0.0, last=None, last_t=0.0, checked=0.0, runs0=0, secs=0.0)


def strip_lines(lines, size):
    """The pieces of text whose middle lies in the currency bar's strip (GEM_STRIP) of a window of this size."""
    w, h = size
    x0, y0, x1, y1 = GEM_STRIP
    return [(t, r) for t, r in lines
            if x0 * w <= (r[0] + r[2]) / 2 <= x1 * w and y0 * h <= (r[1] + r[3]) / 2 <= y1 * h]


def raid_gems_tick(lines, brain, size=None, img=None):
    """While raiding: the gem total, from the text the raid macro has read anyway (no extra look). v34: only what
    stands in the currency bar's strip, only in stages 1 to 3, and every 10 s at most (it was: anything on the
    window, at any moment, every 6 s; see SGEMS). v42: img is the picture that text was read from (the gem number
    is told by its icon, see gems_from_lines); it is only used when it has the size the text places belong to."""
    now = mono()
    if not lines or not size or now - RGEMS["checked"] < 10:
        return
    if getattr(brain, "stage", None) not in (1, 2, 3):
        return
    if img is not None and (img.shape[1], img.shape[0]) != tuple(size):
        img = None
    v = gems_from_lines(strip_lines(lines, size), img)
    if v is None:
        return
    session_gems(v, now)
    RGEMS["checked"] = now
    if RGEMS["start"] is None or v < RGEMS["last"] or v > RGEMS["last"] + 50000:
        # (first reading, gems were spent, or a misread: count from here)
        RGEMS.update(start=v, start_t=now, runs0=brain.runs, secs=0.0)
    elif now - RGEMS["last_t"] < 90:
        RGEMS["secs"] += now - RGEMS["last_t"]   # (only time the bot was on: a long gap = it was switched off)
    RGEMS.update(last=v, last_t=now)


def gems_display():
    """For the window, Discord and the webhook: (per hour, gained this session) = ("623", "+5,252"); ("-", "")
    before the first reading, "-" per hour in the first two minutes."""
    if SGEMS["last"] is None:
        return "-", ""
    if SGEMS["idle"]:                 # (everything is stopped: back at 0 until something is started)
        return "-", "+0"
    gained, secs = max(0, SGEMS["gained"]), SGEMS["secs"]
    rate = f"{gained * 3600 / secs:,.0f}" if secs >= 120 else "-"
    return rate, f"+{gained:,}"


# --- End key: from Champion City to the street gem spot in Curse City (Travel, then the recorded walk) ---------------

GOTO = {"on": False}
RESET = {"on": False, "cancel": False}   # the panel's Reset Character (go to Champion City) is going on; Stop pressed
# the recorded walk (from the moment you can move in Curse City): W held with Q dashes, then D, then W
# Your recorded camera turn after the zoom-out (sakura.txt): (gap before the tap, how long the left arrow is held), seconds
SIGN_TAPS = [(0.85, 0.026), (0.566, 0.023), (1.269, 0.044), (1.199, 0.039), (0.8, 0.038), (0.502, 0.034),
             (0.44, 0.058), (0.413, 0.04), (0.378, 0.051), (0.499, 0.044), (2.202, 0.024)]
GEM_WALK = [[0.0, "w", 7.99]] + [[t, "q", h] for t, h in ((1.342, 0.112), (1.989, 0.091), (2.603, 0.121),
                                                          (3.259, 0.121), (3.883, 0.125), (4.519, 0.111),
                                                          (5.148, 0.104), (5.786, 0.116), (6.396, 0.105))] + \
           [[8.669, "d", 0.825], [10.549, "w", 0.614]]
# where your clicks were on your 1920x1080 screen (only used if the text can't be read)
GOTO_SPOTS = {"travel": (95 / 1920, 343 / 1080), "curse": (1601 / 1920, 576 / 1080), "go": (1180 / 1920, 821 / 1080)}


def word_in_piece(text, rect, phrase):
    """v40 (XinRosa's test, Dec 10 01:09: the queue's Geto step clicked the Summon button instead of Travel, the
    Summon window opened and every click after it went wrong: Mane's stopped queue of Dec 8-9, see fast_missed).
    The words under those two buttons stand 16 pixels apart, about one text height: the Fast reader sometimes gives
    them as one piece, "Travel Summon", and the middle of that piece is the edge of the Summon button.
    The rectangle of `phrase` inside a piece of text that holds more words than it: by the words' share of the
    piece's letters. `rect` itself when the piece is the phrase, or the phrase isn't one run of its words."""
    words = text.split()
    if len(words) < 2:
        return rect
    want = logic.normalize(phrase)
    best = None
    for i in range(len(words)):
        for j in range(i + 1, len(words) + 1):
            run = logic.normalize("".join(words[i:j]))
            if not run:
                continue
            score = difflib.SequenceMatcher(None, want, run).ratio()
            if best is None or score > best[0]:
                best = (score, i, j)
    if best is None or best[0] < 0.8 or (best[1] == 0 and best[2] == len(words)):
        return rect
    _score, i, j = best
    total = sum(len(w) for w in words) + len(words) - 1
    start = sum(len(w) + 1 for w in words[:i])
    end = start + sum(len(w) for w in words[i:j]) + (j - i - 1)
    x0, y0, x1, y1 = rect
    return (x0 + int(round((x1 - x0) * start / total)), y0, x0 + int(round((x1 - x0) * end / total)), y1)


def goto_find(sct, rect, words, region=None, exact=False):
    """Screen point of the first text that matches one of `words` (OCR), or None. region = (x0, y0, x1, y1) as
    fractions of the window. exact (v40): read by the Standard reader whatever reader is in use (see fast_missed)."""
    x0, y0, x1, y1 = region or (0, 0, 1, 1)
    box = {"left": rect["left"] + int(x0 * rect["width"]), "top": rect["top"] + int(y0 * rect["height"]),
           "width": int((x1 - x0) * rect["width"]), "height": int((y1 - y0) * rect["height"])}
    lines = (exact_lines if exact else read_lines)(grab(sct, box))
    for w in words:
        hit = logic.has_phrase(lines, w, 0.8)
        if hit:
            a, b, c, d = word_in_piece(hit[0], hit[1], w)      # (v40: the word itself, not the middle of a longer piece)
            return box["left"] + (a + c) // 2, box["top"] + (b + d) // 2
    return None


def behind_sign(sct, rect):
    """Fast check (no reading): the camera is in the Sakura-Dori shop, behind its sign = the top of the view is
    mostly the white sign with red letters. Measured on your videos: white 0.52-0.79 / red 0.11-0.22 there; any
    other view while turning: white 0.07 at most."""
    w, h = rect["width"], rect["height"]
    for top in SIGN_BANDS:
        box = {"left": rect["left"] + int(0.12 * w), "top": rect["top"] + int(top * h),
               "width": int(0.76 * w), "height": int(0.24 * h)}
        band = grab(sct, box)
        gray = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
        red = (cv2.inRange(hsv, (0, 120, 120), (8, 255, 255)) | cv2.inRange(hsv, (170, 120, 120), (179, 255, 255)))
        if float((gray > 200).mean()) > 0.35 and float(red.mean()) / 255 > 0.05:
            return True
    return False


# How high the sign sits in the view: yours at the top (0.04); a camera pushed in by the shop's beams (zinglebob's
# video) has it lower (0.20: white 0.44, red 0.11-0.16 there; 0.15-0.24 white in the top band). Tried in order.
SIGN_BANDS = (0.04, 0.12, 0.20)


# Where the sign's red letters sit (middle, as a fraction of the window width) in a good farming view:
# your screenshots 0.48-0.65; the "camps too close to the buttons" view was 0.77, just before the sign 0.86.
SIGN_X_MIN, SIGN_X_MAX = 0.30, 0.78     # (letters only, pillars left out: your good views 0.33-0.77; the
                                        # "camps too close to the buttons" one 0.83)


def sign_x(sct, rect):
    """None if the view behind the sign isn't there; else the middle (x, 0-1 of the window) of the red letters."""
    w, h = rect["width"], rect["height"]
    for top in SIGN_BANDS:
        box = {"left": rect["left"] + int(0.12 * w), "top": rect["top"] + int(top * h),
               "width": int(0.88 * w), "height": int(0.24 * h)}
        band = grab(sct, box)
        hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
        red = (cv2.inRange(hsv, (0, 120, 120), (8, 255, 255)) | cv2.inRange(hsv, (170, 120, 120), (179, 255, 255)))
        cut = int(0.76 * w)
        gray = cv2.cvtColor(band[:, :cut], cv2.COLOR_BGR2GRAY)
        if float((gray > 200).mean()) > 0.35 and float(red[:, :cut].mean()) / 255 > 0.05:
            break
    else:
        return None
    # (only the letters on the white sign: the red pillars at the sides have no white around them)
    gray_all = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
    red = red.copy()
    red[:, (gray_all > 200).mean(axis=0) < 0.25] = 0
    xs = np.nonzero(red)[1]
    if len(xs) < 300:
        return None
    return (float(xs.mean()) + 0.12 * w) / w


def big_sign(sct, rect):
    """The SHOPPING STREET sign seen from behind (your farming view: the camera sits in the shop, the sign's text
    is big across the top). The same sign far away / from the front is small, so it doesn't count. Screen point
    of its text, or None."""
    box = {"left": rect["left"], "top": rect["top"], "width": rect["width"], "height": int(0.55 * rect["height"])}
    for text, (x0, y0, x1, y1) in read_lines(grab(sct, box)):
        if (logic.phrase_score("shoppingstreet", logic.normalize(text)) >= 0.8 or
                logic.phrase_score("shopping", logic.normalize(text)) >= 0.9):
            if (y1 - y0) >= 0.03 * rect["height"]:      # (big letters: measured ~0.07 of the window from behind,
                return box["left"] + (x0 + x1) // 2, box["top"] + (y0 + y1) // 2   # ~0.01 from the front)
    return None


SPOTS_FILE = ROOT / "spots.json"
SPOTS = {"loaded": False, "map": {}}
GOTO_LAST = {"pt": None}        # (where goto_click last clicked a text it had read; None: it clicked a guess)


def _spot_key(name, rect):
    return f"{name}@{rect['width']}x{rect['height']}"


def spot_get(name, rect):
    """Remembered places (v25): where a button was the last time it was found by reading, for this window size.
    The next time it is clicked straight there, without reading; the reading way takes over (and the place is
    forgotten) whenever the click doesn't do what it should. Kept in spots.json next to the macro. Returns the
    screen point, or None."""
    if not SPOTS["loaded"]:
        SPOTS["loaded"] = True
        try:
            data = json.loads(SPOTS_FILE.read_text(encoding="utf-8"))
            SPOTS["map"] = data if isinstance(data, dict) else {}
        except Exception:
            SPOTS["map"] = {}
    v = SPOTS["map"].get(_spot_key(name, rect))
    try:
        fx, fy = float(v[0]), float(v[1])
    except Exception:
        return None
    if not (0 <= fx <= 1 and 0 <= fy <= 1):
        return None
    return rect["left"] + int(fx * rect["width"]), rect["top"] + int(fy * rect["height"])


def spot_set(name, rect, pt):
    if not pt:
        return
    spot_get(name, rect)                # (loads the file once)
    v = [round((pt[0] - rect["left"]) / rect["width"], 4), round((pt[1] - rect["top"]) / rect["height"], 4)]
    if SPOTS["map"].get(_spot_key(name, rect)) == v:
        return
    SPOTS["map"][_spot_key(name, rect)] = v
    try:
        SPOTS_FILE.write_text(json.dumps(SPOTS["map"], indent=1), encoding="utf-8")
    except OSError:
        pass


def memo_get(name, rect):
    """A remembered number for this window size (kept with the places in spots.json), or None."""
    spot_get(name, rect)
    return SPOTS["map"].get(_spot_key(name, rect))


def memo_set(name, rect, value):
    spot_get(name, rect)
    if SPOTS["map"].get(_spot_key(name, rect)) == value:
        return
    SPOTS["map"][_spot_key(name, rect)] = value
    try:
        SPOTS_FILE.write_text(json.dumps(SPOTS["map"], indent=1), encoding="utf-8")
    except OSError:
        pass


def spot_forget(rect, *names):
    spot_get(names[0], rect)
    gone = [SPOTS["map"].pop(_spot_key(n, rect), None) for n in names]
    if any(gone):
        try:
            SPOTS_FILE.write_text(json.dumps(SPOTS["map"], indent=1), encoding="utf-8")
        except OSError:
            pass


# v40 (Mane's log, Dec 8-9: the queue's Geto step, wins used, Geto dead for another minute: the step starts over
# while the character stands in Curse City. On the Standard reader that went "already in Curse City: through
# Champion City" 31 times out of 31. After the macro switched his PC to the Fast reader it failed 4 times out of 4:
# "couldn't read the 'curse city' text: clicking where it normally is", then every reopening the same, "3 steps in a
# row didn't work: stopping the queue", and Roblox kicked him for being idle. Same PC, same V39, only the reader
# changed: Windows' reader misses something in the Travel menu when you are in that town already.)
# So in the Travel menu, what the Fast reader doesn't find after its tries is looked for once by the Standard
# reader before the macro gives up on it or clicks blind. A small piece of the window, and only when Fast missed.
FAST_MISSED = {}


def fast_missed(sct, rect, words, region):
    """With the Fast reader in use: the screen point of `words` as the Standard reader finds them in `region`, or
    None (also when the Standard reader is the one in use: it has read already)."""
    if READER["use"] != "fast":
        return None
    try:
        spot = goto_find(sct, rect, words, region, exact=True)
    except Stopped:
        raise
    except Exception:
        return None
    if spot and mono() - FAST_MISSED.get(words[0], -1e9) > 600:
        FAST_MISSED[words[0]] = mono()
        log(f"(the Fast reader didn't read '{words[0]}': the Standard reader found it)")
    return spot


TRAVEL_LEFT = (0, 0.1, 0.2, 0.8)        # where the Travel button stands: the left buttons


def travel_button_seen(sct, rect, waited=None):
    """The Travel button is on the left = the game's buttons are back (landed, loaded): its word is read there.
    v40 (XinRosa's test, Dec 10: "in Ant Invasion, landed after 14.5s", twice, and she watched the macro stand at
    the landing "for so long": the loading screen's 2.5 s plus the whole 12 s this wait may take. Every other town
    landed in 4 to 5.5 s. Windows' reader didn't read the word Travel there, and the wait ran to its end).
    When the Fast reader hasn't read the word `waited` seconds into the wait (a second or more; None: right away),
    the Standard reader looks at the same small piece of the window."""
    if goto_find(sct, rect, ["travel"], TRAVEL_LEFT):
        return True
    if waited is not None and waited < 1.0:
        return False
    return bool(fast_missed(sct, rect, ["travel"], TRAVEL_LEFT))


def goto_click(sct, rect, name, words, region=None, tries=6, quick=False):
    """quick: the click takes half the time (click_quick; the Travel menu, v25)."""
    GOTO_LAST["pt"] = None
    for _ in range(tries):
        spot = goto_find(sct, rect, words, region)
        if spot:
            (click_quick if quick else click_at)(*spot)
            GOTO_LAST["pt"] = spot
            return True
        pause(0.25 if quick else 0.5)
    # (v40: before giving up or clicking blind. Only for the Travel menu's pieces, which come with a region.)
    spot = fast_missed(sct, rect, words, region) if region is not None else None
    if spot:
        (click_quick if quick else click_at)(*spot)
        GOTO_LAST["pt"] = spot
        return True
    if name not in GOTO_SPOTS:
        log(f"(couldn't read the '{words[0]}' text)")
        return False
    fx, fy = GOTO_SPOTS[name]
    log(f"(couldn't read the '{words[0]}' text: clicking where it normally is)")
    click_at(rect["left"] + int(fx * rect["width"]), rect["top"] + int(fy * rect["height"]))
    return False


STREET = {"prev": None}   # End / the queue's gem step: the street farm, whatever farm mode is picked for F6


def street_mode(on, kind="street"):
    """End and the queue farm what is picked under Auto gem farm, whatever is picked for F6 (that one is for F6 on
    its own): kind "street" = the street's 3 camps, "roof" = Camp points on the rooftop's 3 camps (the Cursed Street
    30 minutes farm). Not saved: the F6 farm (and its camp point set) comes back when the gem farm stops."""
    cfg = SHARED.get("cfg")
    if cfg is None:
        return
    if on:
        if STREET["prev"] is None:
            STREET["prev"] = (cfg.get("farm_mode", "sway"), cfg.get("camp_set"))
        if kind == "roof":
            roof_set_saved()
            cfg["farm_mode"], cfg["camp_set"] = "points", GEM_PATH2_SET
        elif kind == "ant":
            cfg["farm_mode"] = "afk"         # (the Ant Invasion farm: stand at the boss, auto attack on)
        else:
            cfg["farm_mode"] = "camps3"
    elif STREET["prev"] is not None:
        mode, used = STREET["prev"]
        cfg["farm_mode"] = mode
        if used is None:
            cfg.pop("camp_set", None)
        else:
            cfg["camp_set"] = used
        STREET["prev"] = None
        ROOF["until"] = None


# (v23: "Curse City - Street 3 Camps" is gone from the list; a setting that still says it means the first one here)
# (also gone: "Cursed Street 30 minutes farm". A setting or a queue step that still names one of them gets Ant Invasion.)
GEM_SPOT_NAMES = {"ant_boss": "Ant Invasion - Boss camps"}
ROOF = {"until": None, "min": 30}   # (the rooftop farm's minutes end here: then the trip again)
ROOF_MINUTES = 30


def gem_spot():
    spot = (SHARED.get("cfg") or {}).get("gem_spot")
    return spot if spot in GEM_SPOT_NAMES else "ant_boss"


def roof_set_saved():
    """The rooftop's 3 camps as the camp point set "Gem path 2 rooftop" (saved once, so Camp points can use it)."""
    if camp_sets().get(GEM_PATH2_SET) == GEM_PATH2_CAMPS:
        return
    sets = dict(camp_sets(), **{GEM_PATH2_SET: [list(p) for p in GEM_PATH2_CAMPS]})
    save_user_config({"camp_sets": sets})
    if SHARED.get("cfg") is not None:
        SHARED["cfg"]["camp_sets"] = sets


def roof_trip(hwnd, rect, in_champion=False, who="Go to gem spot"):
    """The Cursed Street 30 minutes farm's trip: Champion City > Curse City, the walk to the rooftop (XinRosa's
    recordings), zoom out and look from above, then the farm mode is Camp points on the rooftop's 3 camps. True
    when it got there. Stop keys stop it (Stopped)."""
    PILL_BASE["pink"] = None
    with mss.MSS() as sct:
        if in_champion:
            log(f"{who}: already in Champion City (just arrived): straight to Curse City")
        elif not town_travel(sct, rect, "Champion City", "champion", who=who):
            return False
        if not town_travel(sct, rect, "Curse City", "curse", who=who):
            return False
    if not focus(hwnd):
        log(f"!! {who}: couldn't bring Roblox to the front")
        return False
    log(f"{who}: walking to the rooftop")
    play_timed(gem_path2_keys())
    pause(3.0)
    look_from_above(rect)
    pause(1.0)
    street_mode(True, "roof")
    log(f"{who}: on the rooftop, looking from above: farming its 3 camps")
    return True


def boss_marker(sct, rect, wide=False):
    """Ant Invasion's "Boss" marker (a red helmet with the word Boss under it, in the upper middle of the screen:
    "Click to warp"): where to click it (the helmet), or None when it isn't in view. wide: the whole width and
    further down (while the camera is being turned to find it)."""
    for text, r in lines_in(sct, rect, (0.03, 0.03, 0.97, 0.75) if wide else (0.2, 0.03, 0.8, 0.6)):
        if logic.normalize(text) == "boss":
            a, b, c, d = r
            BOSS_SEEN["h"] = max(6, d - b)                # (the word's height: boss_click_point)
            return (a + c) // 2, int(b - 1.6 * (d - b))
    return None


# v33 (a user's log and video, Dec 7): on his PC (a 1280x697 Roblox window) a click on the marker warped only about
# one time in four: of 226 trips, 40 warped on the first click, 70 on the second, 35 on the third, 81 not at all
# (the whole trip was then made again, and again). On XinRosa's PC (a bigger window then) 200 of 210 warped on the
# first click. The mouse was on the marker each time ("Click to warp" showed in his video). Why his clicks don't
# take isn't known: a guess is where on the marker the click lands in a small window. So a click that doesn't warp
# is followed by one a little lower on the helmet, then one on the word, and round again; the place that warped is
# remembered for that window size and tried first the next time. The log says which place it was.
BOSS_SEEN = {"h": 18}
BOSS_TARGETS = (("the helmet (the usual place)", 0.0), ("the helmet's lower half", 0.8), ("the word Boss", 2.1))


def boss_click_point(spot, idx):
    """Where to click for target idx: `spot` is boss_marker's point (the usual place on the helmet); the others lie
    under it, by that many heights of the word."""
    return spot[0], int(spot[1] + BOSS_TARGETS[idx][1] * BOSS_SEEN["h"])


ANT_TURNS = 40          # (taps of 0.1 s with the left arrow: more than one full turn of the camera)


def boss_marker_turn(sct, rect, who):
    """XinRosa, Dec 6 (and Han_troli's video): sometimes the game lands you in Ant Invasion with the camera not in
    its usual direction, so the Boss marker isn't in view, and the trip was tried again and again. Now the camera
    is turned to the left, a look after every tap (like the search for the Raids sign), until the marker shows;
    then a few small taps bring it to the middle, which is the direction the walk after the warp was made for.
    Where to click it, or None after more than a full turn."""
    log(f"{who}: can't see the Boss marker (the camera isn't in its usual direction): turning the camera to find it")
    spot = None
    for taps in range(1, ANT_TURNS + 1):
        arrow_tap("left", 0.1)
        pause(0.25)
        spot = boss_marker(sct, rect, wide=True)
        if spot:
            log(f"{who}: Boss marker found after {taps} taps to the left")
            break
    if not spot:
        return None
    mid = rect["left"] + rect["width"] // 2
    for _ in range(12):                       # (to the middle: left arrow = the view turns left, the marker moves right)
        off = spot[0] - mid
        if abs(off) <= 0.08 * rect["width"]:
            break
        arrow_tap("right" if off > 0 else "left", 0.04)
        pause(0.25)
        again = boss_marker(sct, rect, wide=True)
        if not again:
            break                             # (turned past it: the last place it was seen is clicked)
        spot = again
    return spot


ANT_STEP = [[0.0, "w", 1.0], [0.0, "a", 1.0]]      # (after the Boss marker's warp: W and A held together for 1 second)
ANT_WARP_WAIT = 90.0    # v33: how long the Boss marker is clicked again and again when its clicks don't warp (see ant_trip)
ANT_SAME_SCENE = 15.0   # v33: the picture changed less than this (0 to 255) after a click on the marker: we didn't move


def ant_trip(hwnd, rect, who="Go to gem spot", direct=False):
    """The Ant Invasion farm's trip: Travel > Champion City (skipped when direct: the queue), Travel > Ant
    Invasion, click the Boss marker (it warps you in front of the boss, with camps all around), W + A held for
    1 second, auto attack on.
    That is the whole farm: you stand there and your champions fight whatever comes in range. True when it got
    there. Stop keys stop it (Stopped)."""
    PILL_BASE["pink"] = None
    with mss.MSS() as sct:
        if not direct and not town_travel(sct, rect, "Champion City", "champion", who=who):
            return False
        if not town_travel(sct, rect, "Ant Invasion", "ant", who=who):
            return False
        if not focus(hwnd):
            log(f"!! {who}: couldn't bring Roblox to the front")
            return False
        spot = None
        for _ in range(5):                    # (the marker shows a moment after landing)
            spot = boss_marker(sct, rect)
            if spot:
                break
            pause(1.0)
        if not spot:
            spot = boss_marker(sct, rect, wide=True) or boss_marker_turn(sct, rect, who)
        if not spot:
            log(f"!! {who}: can't see the Boss marker in Ant Invasion, even after turning the camera all the way "
                "round")
            # (for the log: what could be read where the marker should be. Han_troli's log, Dec 6: 15 landings, the
            #  marker never once read, also on fresh landings: not only a turned camera)
            seen = [t.strip()[:24] for t, _r in lines_in(sct, rect, (0.03, 0.03, 0.97, 0.75)) if t.strip()][:12]
            log(f"{who}: what it could read in that part of the screen: " + (" | ".join(seen) if seen else "nothing")
                + ". If the macro's own window (or anything else) covers the game there, move it away.")
            return False
        t_click = mono()
        first = memo_get("boss-target", rect)
        first = first if isinstance(first, int) and 0 <= first < len(BOSS_TARGETS) else 0
        tried = {"n": 0, "idx": first}

        def warp_click(spot_):
            """One click on the marker (the next of BOSS_TARGETS each time). (True, None) when we moved; else
            (False, where the marker is now, or None when it couldn't be read).
            v33 (the same user: "it says that I did tp, but I didn't and just stood on the spawn"): the marker not
            being read after the click used to count as "moved". Its small word isn't read on every look, and then
            the macro walked and farmed at the landing spot. Now the picture decides in that case: a warp changes
            nearly all of it; standing still it changes by 4 to 9 (measured in his video)."""
            tried["idx"] = (first + tried["n"]) % len(BOSS_TARGETS)
            tried["n"] += 1
            before = scene_now(sct, rect)
            click_at(*boss_click_point(spot_, tried["idx"]))
            pause(3.0)
            change = scene_change(sct, rect, before)
            again = boss_marker(sct, rect, wide=True)
            if again and abs(again[0] - spot_[0]) + abs(again[1] - spot_[1]) <= 0.04 * rect["width"]:
                return False, again               # (still there, in the same place)
            if again or change >= ANT_SAME_SCENE:
                return True, None                 # (the marker is somewhere else, or the picture changed: we moved)
            return False, None                    # (not read, and the picture is the same: no warp)

        def where():
            nxt = (first + tried["n"]) % len(BOSS_TARGETS)
            return "" if nxt == 0 and tried["n"] == 0 else f": on {BOSS_TARGETS[nxt][0]}"

        warped = False
        for attempt in range(3):
            log(f"{who}: clicking the Boss marker (it warps to the boss)" + (f", try {attempt + 1}" if attempt else "")
                + where())
            warped, again = warp_click(spot)
            if warped:
                break
            spot = again or spot
        if not warped:
            # (it used to give up here and make the whole trip again)
            log(f"{who}: the Boss marker is still in the same place after 3 clicks: the clicks didn't warp. Clicking "
                f"it again every few seconds, for up to {ANT_WARP_WAIT:g} seconds")
            deadline = mono() + ANT_WARP_WAIT
            while not warped and mono() < deadline:
                pause(2.0)
                focus(hwnd)
                spot = boss_marker(sct, rect, wide=True) or spot
                warped, again = warp_click(spot)
                if not warped:
                    spot = again or spot
            if not warped:
                log(f"!! {who}: the Boss marker is still in the same place after {tried['n']} clicks in "
                    f"{mono() - t_click:.0f} seconds: the warp didn't happen")
                return False
        if tried["n"] > 1 or tried["idx"] != 0:
            log(f"{who}: the warp worked on click {tried['n']}, {mono() - t_click:.0f}s after the first one, with the "
                f"click on {BOSS_TARGETS[tried['idx']][0]} (the word is {BOSS_SEEN['h']} px high in a "
                f"{rect['width']}x{rect['height']} window). That place is tried first from now on")
        if tried["idx"] != first:
            memo_set("boss-target", rect, tried["idx"])
        log(f"{who}: W + A for 1 second")
        focus(hwnd)
        play_timed(ANT_STEP)
        pause(0.3)
        set_auto_attack(sct, rect, True, who)
    street_mode(True, "ant")
    log(f"{who}: at the boss in Ant Invasion with auto attack on: farming from here")
    return True


def gem_trip(hwnd, rect, in_champion=False, who="Go to gem spot", spot=None, roof_min=None):
    """To the farm picked under Auto gem farm. The street: the whole trip up to twice; if it doesn't work out (camps
    not found, Sakura-Dori sign not found), the Cursed Street 30 minutes farm instead (after 30 minutes the street
    is tried again). True when it is at a farm. spot / roof_min: a queue step's own farm and minutes (30 at most)."""
    spot = spot or gem_spot()
    roof_min = max(1.0, min(float(roof_min or ROOF_MINUTES), ROOF_MINUTES))
    if spot == "ant_boss":
        for attempt in (1, 2):
            if ant_trip(hwnd, rect, who, direct=in_champion and attempt == 1):
                ROOF["until"] = None
                return True
            if attempt == 1:
                log(f"{who}: that didn't work out: the Ant Invasion trip again (2/2)")
        log(f"!! {who}: couldn't get to the Ant Invasion farm (send me the log / a video)")
        return False
    if spot == "curse_street":
        street_mode(True)
        if goto_retry(hwnd, rect, tries=2, in_champion=in_champion):
            ROOF["until"] = None
            return True
        log(f"{who}: the street didn't work out: farming the rooftop for {roof_min:g} minutes instead, then the "
            "street again")
        in_champion = False
    for attempt in (1, 2):
        if roof_trip(hwnd, rect, in_champion and attempt == 1, who):
            ROOF["until"] = mono() + roof_min * 60
            ROOF["min"] = roof_min
            return True
        if attempt == 1:
            log(f"{who}: that didn't work out: the rooftop trip again (2/2)")
    log(f"!! {who}: couldn't get to a gem farm (send me the log / a video)")
    return False


def goto_gem_spot():
    """End key: Travel > Champion City, then Travel > Curse City (each time waiting for the loading screen), then
    walk to the gem spot. End again stops it."""
    GOTO["on"] = True
    STOP.clear()
    try:
        hwnd = foreground_roblox() or find_roblox_window()
        if hwnd is None or not focus(hwnd):
            log("!! Go to gem spot: can't find the Roblox window")
            return
        side_now(hwnd, "start")          # (v43: the two windows next to each other, if switched on)
        rect = client_rect(hwnd)
        if rect is None:
            return
        log(f"Go to gem spot ({GEM_SPOT_NAMES[gem_spot()]}): "
            + ("Travel > Champion City > Ant Invasion, then the Boss marker. " if gem_spot() == "ant_boss"
               else "Travel > Champion City > Curse City, then the walk. ")
            + f"{keep(gem_key_name())} again stops it.")
        ok = gem_trip(hwnd, rect)
        mode = (SHARED.get("cfg") or {}).get("farm_mode", "sway")
        if ok and mode in ("camps3", "points", "afk") and not (ENABLED or FARMING):
            log("Go to gem spot: starting the farm (like F6)")
            FARM_PRESSED.set()
        elif ok:
            log("Go to gem spot: there (something else is running, so the farm didn't start)")
    except Stopped:
        log("Go to gem spot: stopped.")
    except Exception as exc:   # (show it instead of failing silently)
        log(f"!! Go to gem spot: {type(exc).__name__}: {exc}")
    finally:
        GOTO["on"] = False
        STOP.clear()
        if not FARMING and not FARM_PRESSED.is_set():
            street_mode(False)          # (no farm started: back to the mode picked for F6)


def wait_champion(sct, rect, most=45):
    """Wait for Champion City to land: the loading screen comes and goes, then the Travel button shows. (The same
    wait as Auto raid's Return step; the 6-second fallback covers a transition that doesn't darken fully.)"""
    mid = {"left": rect["left"] + rect["width"] // 4, "top": rect["top"] + rect["height"] // 4,
           "width": rect["width"] // 2, "height": rect["height"] // 2}
    t0, seen = mono(), False
    while mono() - t0 < most:
        if STOP.is_set():
            raise Stopped()
        gray = cv2.cvtColor(grab(sct, mid), cv2.COLOR_BGR2GRAY)
        if float(gray.mean()) < 45 and float(gray.std()) < 42:      # (the loading screen)
            seen = True
        elif (seen or mono() - t0 > 6) and travel_button_seen(sct, rect):
            return True
        pause(0.3)
    return False


def land_after_return(sct, rect, click_pt, who):
    """Click Return on a results screen, then wait for Champion City to land. True when landed."""
    click_at(*click_pt)
    return wait_champion(sct, rect)


def leave_confirm(sct, rect):
    """After Leave Run: the game's "are you sure" box, if one is up: (text, screen point) of its button that
    leaves, else None. A box counts only when its question ("Leave Run?", "Forfeit...", "Are you sure") or its
    Stay / Cancel button is read in the middle of the screen; the button is a short line of its own on the right
    half, below the question, that says Leave / Forfeit / Yes / Confirm (whole line: a card's text that merely
    contains such a word is never clicked, and neither is the question itself)."""
    box = {"left": rect["left"] + int(0.2 * rect["width"]), "top": rect["top"] + int(0.25 * rect["height"]),
           "width": int(0.6 * rect["width"]), "height": int(0.6 * rect["height"])}
    lines = read_lines(grab(sct, box))

    def says(text, words):
        t = logic.normalize(text)
        return any(len(t) <= len(w) + 2 and difflib.SequenceMatcher(None, w, t).ratio() >= 0.8 for w in words)

    question = next(((t, r) for t, r in lines if "?" in t and logic.phrase_score("leave", logic.normalize(t)) >= 0.8
                     or logic.phrase_score("forfeit", logic.normalize(t)) >= 0.85
                     or logic.phrase_score("areyousure", logic.normalize(t)) >= 0.85), None)
    stay = next(((t, r) for t, r in lines if says(t, ("stay", "cancel", "no"))), None)
    if question is None and stay is None:
        return None
    floor = question[1][3] if question else 0                 # (below the question)
    for t, r in lines:
        if (question and r == question[1]) or (stay and r == stay[1]):
            continue
        if (r[0] + r[2]) // 2 > box["width"] // 2 and r[1] >= floor and says(t, ("leave", "leaverun", "forfeit", "yes", "confirm")):
            return t, (box["left"] + (r[0] + r[2]) // 2, box["top"] + (r[1] + r[3]) // 2)
    return None


def reset_to_champion(sct, hwnd, rect):
    """Get the character to Champion City from wherever it is, by reading the screen (it only ever clicks a button
    it can actually read): on a results screen it clicks Return; in a raid it clicks Forfeit; with the results not
    open yet it clicks Results first; already out in a town it travels Blue Planet > Champion City (a fresh
    landing). True when in Champion City."""
    who = "Reset Character"
    full = (0.0, 0.0, 1.0, 1.0)
    for _ in range(6):              # (each change of screen is one step: Forfeit -> town, Results -> results screen)
        if STOP.is_set():
            raise Stopped()
        if not focus(hwnd):
            log(f"!! {who}: lost the Roblox window")
            return False
        lines = lost_seen(sct, rect, lines_in(sct, rect, full))      # (v40: a lost raid's window, see lost_seen)
        ret = next((r for t, r in lines if logic.normalize(t) == "return"), None)
        forfeit = logic.has_phrase(lines, "forfeit", 0.8)
        travel = logic.has_phrase(lines, "travel", 0.8)
        results = logic.has_phrase(lines, "results", 0.8)
        if not (ret or forfeit or travel or results) and not logic.has_phrase(lines, "leave run", 0.8):
            # v45 (XinRosa's other PC, Dec 12 04:43: out in a town with the Travel button on screen, and twice
            # "can't tell what this screen is": the Fast reader hadn't read the word Travel there. A minute later
            # the trip's own look at the button said "the Fast reader didn't read 'travel': the Standard reader
            # found it"). Before giving up, the Travel button is looked for the way the trip does it: its piece of
            # the window, and the Standard reader when the Fast one misses it.
            travel = travel_button_seen(sct, rect)

        if ret and (logic.has_phrase(lines, "retry", 0.8) or logic.has_phrase(lines, "next tier", 0.8) or results):
            a, b, c, d = ret
            log(f"{who}: on the results screen: Return (to Champion City)")
            if land_after_return(sct, rect, ((a + c) // 2, (b + d) // 2), who):
                pause(1.5)
                log(f"{who}: in Champion City. Done.")
                return True
            log(f"!! {who}: didn't land in Champion City after Return")
            return False

        if forfeit:
            a, b, c, d = forfeit[1]
            log(f"{who}: in a raid: Forfeit, then to Champion City")
            click_at((a + c) // 2, (b + d) // 2)              # the Forfeit button in the left menu
            # the "Forfeit Match?" box comes up: Stay on the left, a green Forfeit on the right. Click that Forfeit
            # (the word "Forfeit", on the right half, below the title: never Stay). It takes a moment to show.
            conf = None
            for _ in range(10):
                if STOP.is_set():
                    raise Stopped()
                conf = goto_find(sct, rect, ["forfeit"], (0.5, 0.52, 0.98, 0.82))
                if conf:
                    break
                pause(0.3)
            if not conf:
                log(f"!! {who}: the Forfeit confirm button didn't show up")
                return False
            click_at(*conf)
            if wait_champion(sct, rect):                       # Forfeit takes you straight back to Champion City
                pause(1.5)
                log(f"{who}: in Champion City. Done.")
                return True
            log(f"!! {who}: didn't land in Champion City after Forfeit")
            return False

        if travel:
            log(f"{who}: out in a town: Blue Planet, then Champion City (a fresh landing)")
            if not town_travel(sct, rect, "Blue Planet", "blue", who=who):
                return False
            if not town_travel(sct, rect, "Champion City", "champion", who=who):
                return False
            pause(1.0)
            log(f"{who}: in Champion City. Done.")
            return True

        leave = logic.has_phrase(lines, "leave run", 0.8)
        if leave and not forfeit:
            # v37 (XinRosa, Dec 8 22:15: stopped on "Choose a card", then Reset Character: "can't tell what this
            # screen is"): the card screen has no Forfeit, only Leave Run (bottom left). Click it; if the game then
            # asks (a box like "Forfeit Match?": Stay on the left, the way out on the right), click the way out,
            # never Stay; then wait for Champion City.
            a, b, c, d = leave[1]
            log(f"{who}: on the card screen: Leave Run, then to Champion City")
            click_at((a + c) // 2, (b + d) // 2)
            for _ in range(10):
                if STOP.is_set():
                    raise Stopped()
                pause(0.3)
                conf = leave_confirm(sct, rect)
                if conf:
                    log(f"{who}: the game asks: confirming ('{conf[0]}')")
                    click_at(*conf[1])
                    break
            if wait_champion(sct, rect):
                pause(1.5)
                log(f"{who}: in Champion City. Done.")
                return True
            log(f"!! {who}: didn't land in Champion City after Leave Run (send me a screenshot of what the game "
                "showed after it)")
            return False

        if results:
            pt = goto_find(sct, rect, ["results"], full)
            log(f"{who}: opening the results screen")
            if pt:
                click_at(*pt)
            pause(1.5)
            continue

        log(f"!! {who}: can't tell what this screen is (no Forfeit, Leave Run, Return, Results or Travel). Nothing was clicked.")
        return False
    log(f"!! {who}: gave up after too many steps.")
    return False


def reset_character_run(stopped=False):
    """The panel's Reset Character, on its own thread. stopped: something was running and has just been told to
    stop; it is given up to 15 s to let go of the keyboard and mouse first (the wait is here, not in the button's
    answer: Discord wants that within 3 seconds)."""
    RESET["on"] = True
    mine = False                            # (STOP is this thread's to clear only once the other one has let go)
    try:
        if stopped:
            t0 = time.monotonic()
            while macro_running() and time.monotonic() - t0 < 15:
                time.sleep(0.2)
            if macro_running():
                log("!! Reset Character: what was running didn't stop in time. Press Stop, then Reset Character again.")
                return
            time.sleep(0.5)
        mine = True
        if RESET["cancel"]:                 # (Stop was pressed while it waited)
            raise Stopped()
        STOP.clear()
        hwnd = foreground_roblox() or find_roblox_window()
        if hwnd is None or not focus(hwnd):
            log("!! Reset Character: can't find the Roblox window")
            return
        rect = client_rect(hwnd)
        if rect is None:
            return
        log("Reset Character: going to Champion City. Stop ends it.")
        with mss.MSS() as sct:
            reset_to_champion(sct, hwnd, rect)
    except Stopped:
        log("Reset Character: stopped.")
    except Exception as exc:   # (show it instead of failing silently)
        log(f"!! Reset Character: {type(exc).__name__}: {exc}")
    finally:
        RESET.update(on=False, cancel=False)
        if mine:
            STOP.clear()


def remote_reset():
    """The panel's Reset Character: stop whatever is running, then go to Champion City. Returns the line to show;
    ValueError(reason) when it can't."""
    if RESET["on"]:
        raise ValueError("already going to Champion City")
    if PAUSE["on"]:
        raise ValueError("it is paused: press Pause / Resume first")
    stopped = remote_stop()
    RESET.update(on=True, cancel=False)     # (at once: a second press while it waits says "already going")
    threading.Thread(target=reset_character_run, args=(stopped,), daemon=True, name="reset").start()
    return "stopped what was running; going to Champion City" if stopped else "going to Champion City"


CHAT_ICON = (135, 31)      # the chat bubble in Roblox's top bar, from the window's top left corner (100% scaling)
CHAT_WORDS = ("send quick words", "use quick words to coordinate gameplay", "to chat click here or press",
              "chat isn't available in your region")
CHAT_ICON_CLOSED = 0.25                            # (v44: at most this much of an outline bubble's inside is white: see chat_icon)
CHAT_SEEN = {"by": "", "at": None}                 # (how the open chat was noticed the last time, and where its lit button is)


def chat_icon(sct, rect):
    """v44: Roblox's chat button in the top bar, by its look. True = the bubble is filled white (the chat is on:
    its window is open, or has only faded and comes back with the next message), False = it is an outline (off),
    None = it isn't where it is looked for (another top bar, another scaling, a loading screen): then nothing is
    said and the words decide.
    (XinRosa, Dec 11: "White one = open, black empty one = closed", with pictures of hers and of a member's whose
    top bar also has a microphone: there the bubble sits 6 pixels further left and is a little smaller. The lit
    bubble is a white box about 21 wide and 14 high with a small tail under its middle, on the bar's dark pill.
    Measured on 362 pictures of ours with the chat off: the outline's inside is 0.03 to 0.09 white (its two little
    lines), the pill around it reads 23 to 37. Another white button, like Roblox's own tilted square, has another
    shape: nothing is said.)"""
    x0, y0 = 100, 16
    img = grab(sct, {"left": rect["left"] + x0, "top": rect["top"] + y0, "width": 68, "height": 36})
    if img is None or img.ndim != 3 or img.shape[0] < 36 or img.shape[1] < 68:
        return None
    low, high = img[:, :, :3].min(axis=2), img[:, :, :3].max(axis=2)
    white = (low > 190).astype(np.uint8)
    n, _labels, stats, _centres = cv2.connectedComponentsWithStats(white, connectivity=8)
    for k in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[k])
        if not (19 <= w <= 23 and 16 <= h <= 20 and 225 <= area <= 345 and 116 <= x0 + x <= 136 and 20 <= y0 + y <= 32):
            continue
        if x < 8 or x + w + 7 > white.shape[1] or y + h > white.shape[0]:
            continue
        if float(high[y + 2:y + 12, x - 8:x - 2].mean()) > 70 or float(high[y + 8:y + h - 3, x + w + 2:x + w + 7].mean()) > 70:
            continue                             # (no dark pill left and right of it: not the bar's button)
        box = white[y:y + h, x:x + w]
        tail = box[-3:]
        cols = np.nonzero(tail.any(axis=0))[0]
        if (float(box[:4].mean()) >= 0.85 and float(box[:h - 5].mean()) >= 0.75 and float(tail.mean()) <= 0.45
                and len(cols) and abs((cols[0] + cols[-1]) / 2.0 - (w - 1) / 2.0) <= 2.5):
            CHAT_SEEN["at"] = (x0 + x + w // 2, y0 + y + 7)      # (its middle: where chat_close clicks)
            return True                          # (a filled box with a tail under its middle: the lit bubble)
    if float(high[12:26, 12:22].mean()) > 70 or float(high[19:27, 54:59].mean()) > 70:
        return None                              # (no dark pill where ours is)
    inside = float(white[12:22, 31:47].mean())   # (where the bubble's inside is on a top bar like ours)
    return False if 0.015 <= inside <= CHAT_ICON_CLOSED else None


def chat_open(sct, rect):
    """Roblox's chat window is open (top left: it covers the Travel button and the top of the Travel list): its
    button at the top is lit (v44), or its own lines are there, or the game's "... summoned ..." messages."""
    CHAT_SEEN.update(by="its button at the top is lit", at=None)
    if chat_icon(sct, rect) is True:
        return True
    CHAT_SEEN["by"] = "its words were read"
    lines = lines_in(sct, rect, (0, 0.03, 0.45, 0.42))
    if any(logic.has_phrase(lines, words, 0.8) for words in CHAT_WORDS):
        return True
    return sum(1 for text, _r in lines if " summoned " in f" {text.lower()} ") >= 2


def chat_close(sct, rect, who="Go to gem spot"):
    """If the chat window is open: click the chat bubble at the top (that closes it), up to twice. True when the
    chat is closed (or was never open)."""
    if not chat_open(sct, rect):
        return True
    for attempt in range(2):
        log(f"{who}: the chat is open (it covers the Travel button; {CHAT_SEEN['by']}): closing it with the chat bubble at the top")
        at = CHAT_SEEN.get("at") or CHAT_ICON      # (v44: the lit bubble itself where it was seen; else where it usually is)
        click_at(rect["left"] + at[0], rect["top"] + at[1])
        pause(0.8)
        if not chat_open(sct, rect):
            return True
    log(f"!! {who}: the chat is still open: close it yourself (the chat bubble at the top left)")
    return False


IN_RAID = {"t": -1e9}       # v34: when a trip found a raid's buttons where a town's should be (see in_raid_told)
RAID_PENDING = {"t": -1e9}  # v34: when a way in gave up waiting for its raid to load (the raid may still come up)
RAID_PENDING_FOR = 600.0


def in_raid_told(who):
    """v34 (XinRosa, Dec 7 20:16: the way in was done again while she stood in the raid, and the click "where Travel
    normally is" landed on the Store button, which sits there in a raid): the left buttons show Forfeit and no
    Travel, so this is a raid (or another mode): no trip is started from here, and nothing is clicked."""
    if mono() - IN_RAID["t"] > 10:
        log(f"!! {who}: this isn't a town: Forfeit is on the left and there is no Travel button (inside a raid?). "
            "No trip from here, nothing clicked")
    IN_RAID["t"] = mono()


def in_raid_seen():
    return mono() - IN_RAID["t"] < 10


def raid_buttons(sct, rect):
    """The left buttons are a raid's: Forfeit is there and Travel isn't."""
    left = lines_in(sct, rect, (0, 0.1, 0.2, 0.8))
    return bool(logic.has_phrase(left, "forfeit", 0.85)) and not logic.has_phrase(left, "travel", 0.8)


# v41 (Sincy's log and XinRosa's picture, Dec 10): the game can show its buttons as icons only, without their names.
# The macro finds Travel, Auto and the Boss marker by those names: with that UI every landing waited its full 12
# seconds, the gem farm never found the Boss marker, and a rejoin said "the game didn't finish loading" for two and
# a half hours. XinRosa: "only normal ui works", and the macro should say so. When the word Travel can't be read on
# the left, the Travel button's green planet is looked for by its picture (cut from her own town picture): it is
# there but no white name stands under it (her normal pictures: 21% of that strip is white; her icons-only picture:
# none) = the icons-only UI. Said in the log and on the Health card until the name is read again. Nothing else
# changes: the macro doesn't use the picture to click.
UI_PLANET_PNG = (
    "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"
)
UI_PLANET_FIT = 0.8         # how alike (her normal pictures: 1.00, her icons-only picture: 0.885)
UI_NAME_WHITE = 0.04        # at most this share of white under the planet for "no name there"
UI_ICONS = {"at": None, "told": -1e9, "pic": None}
UI_ICONS_TEXT = ("the game shows its buttons without their names (icons only). The macro reads those names to find "
                 "Travel, Auto and the Boss marker, so trips, the gem farm and rejoin don't work like this. Switch the "
                 "game's interface back to the normal one, with the names under the buttons.")


def ui_icons_only(img):
    """True when the window picture has the Travel button's planet on the left with no name under it (see above)."""
    try:
        if img is None or (img.shape[1], img.shape[0]) != FIXED_SIZE:
            return False
        t = UI_ICONS["pic"]
        if t is None:
            t = UI_ICONS["pic"] = cv2.imdecode(np.frombuffer(base64.b64decode("".join(UI_PLANET_PNG)), np.uint8), cv2.IMREAD_COLOR)
        h, w = img.shape[:2]
        y0 = int(0.1 * h)
        strip = img[y0:int(0.8 * h), 0:int(0.2 * w), :3]
        _lo, fit, _p, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(np.ascontiguousarray(strip), t, cv2.TM_CCOEFF_NORMED))
        if not np.isfinite(fit) or fit < UI_PLANET_FIT:
            return False
        th, tw = t.shape[:2]
        under = strip[y + th + 1:y + th + 19, max(0, x - 6):x + tw + 6]
        if under.shape[0] < 12:
            return False
        return float((under.min(axis=2) > 200).mean()) <= UI_NAME_WHITE
    except Exception:
        return False


def ui_icons_look(sct, rect, who=None):
    """Called when the word Travel can't be read on the left: notes the icons-only UI if that is why."""
    try:
        found = ui_icons_only(grab(sct, rect))
    except Stopped:
        raise
    except Exception:
        found = False
    if not found:
        return False
    UI_ICONS["at"] = mono()
    if mono() - UI_ICONS["told"] > 600:
        UI_ICONS["told"] = mono()
        log("!! " + (f"{who}: " if who else "") + UI_ICONS_TEXT)
    return True


def town_travel(sct, rect, town, key, open_menu=True, who="Go to gem spot"):
    """town_travel_once, up to three times: a trip that didn't happen (the game froze for a moment after the click
    on Travel, so no loading screen came) is tried again from the Travel button. If the first try did get there
    after all, the second finds the town's button saying "Return" and that counts as arrived."""
    for attempt in (1, 2, 3):
        if town_travel_once(sct, rect, town, key, open_menu or attempt > 1, who):
            return True
        if in_raid_seen():              # (v34: this is a raid: trying the trip again can't work)
            return False
        if attempt < 3:
            log(f"{who}: the trip to {town} didn't happen: trying again ({attempt + 1}/3)")
            pause(2.0)
    return False


def town_travel_once(sct, rect, town, key, open_menu=True, who="Go to gem spot"):
    """Travel > town > its button, then wait for the loading screen to come and go. In the town you're
    already in, the button says "Return" (back to that town's spawn, no loading screen).
    v25 (XinRosa: "trips much faster"): the same steps and the same checks, with the quick click and shorter rests
    between them (a trip's clicking took about 9 s in his video, the game's own loading 4 s)."""
    places = {}

    def open_travel():
        chat_close(sct, rect, who)      # (an open chat window covers the Travel button)
        # (the Travel button: click the middle of its square (the globe), not the word under it)
        left = lines_in(sct, rect, (0, 0.1, 0.2, 0.8))
        hit = logic.has_phrase(left, "travel", 0.8)
        if not hit and logic.has_phrase(left, "forfeit", 0.85):
            in_raid_told(who)           # (v34: a raid's buttons: no Travel there, and Store sits in its place)
            return False
        if hit:
            UI_ICONS["at"] = None       # (v41: the name is read: not the icons-only UI, or no longer)
            a, b, c, d = word_in_piece(hit[0], hit[1], "travel")     # (v40: "Travel Summon" read as one piece)
            places["button"] = ((a + c) // 2, int(b - 1.6 * (d - b)))
            click_quick(*places["button"])
        else:
            ui_icons_look(sct, rect, who)                            # (v41: is it the icons-only UI?)
            goto_click(sct, rect, "travel", ["travel"], region=(0, 0.1, 0.2, 0.8), quick=True)
        pause(0.7)                      # (the menu's list slides in: 0.5 s in his video; was 1.5)
        return True

    if open_menu:
        if travel_fast(sct, rect, town, key, who):
            return True
        if in_raid_seen() or not open_travel():
            return False
    reopened = 0
    region = (0.3, 0.55, 0.9, 0.95)
    ret, go = None, None
    for attempt in range(5):
        # (click the town: in the list on the left or its name on the map, either opens its panel;
        # sometimes a click doesn't take, so up to 3 times)
        # (the town's card in the list on the left: always clickable; the names on the map are only labels)
        if not goto_click(sct, rect, key, [town.lower()], region=(0, 0.15, 0.3, 1.0), quick=True):
            if open_menu and reopened < 2:
                # (right after landing somewhere the game can ignore the first click on Travel, so the menu
                # isn't up and the town can't be read: wait a moment and open it again, twice at most)
                reopened += 1
                log(f"{who}: can't find {town} in the Travel menu (just landed?): opening the menu again "
                    f"({reopened}/2)")
                close_travel_menu(sct, rect)
                pause(2.5)
                if not open_travel():
                    return False
                continue
            close_travel_menu(sct, rect)
            return False
        places["town"] = GOTO_LAST["pt"]
        pause(0.35)                     # (the town's panel flies in; was 1.0. It is looked for up to 8 times)
        for look in range(8):
            ret = goto_find(sct, rect, ["return"], region)
            go = None if ret else goto_find(sct, rect, ["travel", "teleport"], region)
            if not (ret or go) and look in (2, 7):
                # (v40: the Fast reader may not read the panel's button, see fast_missed: white "Return" on red
                #  is one it doesn't read on the results window either)
                ret = fast_missed(sct, rect, ["return"], region)
                go = None if ret else fast_missed(sct, rect, ["travel", "teleport"], region)
            if ret or go:
                break
            pause(0.2)
        if ret or go:
            break
        log(f"{who}: {town}'s Travel button didn't show up, clicking {town} again")
    if ret and key not in ("champion", "blue"):
        # v26 (XinRosa: F5 pressed in Curse City played the Geto walk from the wrong start; and his 8-hour log:
        # "already in Ant Invasion: Return", then "can't see the Boss marker", 47 times out of 47): the menu's Return
        # puts you at the spawn but leaves the camera as it was, and every walk / marker click after a trip needs
        # the fresh landing's camera. So: to Champion City first, then here again, which is a real trip.
        log(f"{who}: already in {town}: through Champion City, so it lands fresh (Return keeps the old camera)")
        close_travel_menu(sct, rect)
        if not town_travel_once(sct, rect, "Champion City", "champion", who=who):
            return False
        return town_travel_once(sct, rect, town, key, who=who)
    if ret:
        click_quick(*ret)
        log(f"{who}: already in {town}: Return (back to its spawn)")
        pause(2.5)
        return True
    if go:
        click_quick(*go)
    else:
        log(f"!! {who}: {town}'s Travel button never showed up")
        close_travel_menu(sct, rect)
        return False
    if not travel_wait(sct, rect, town, who):
        # (no loading screen = the trip didn't happen: the menu may still be open. Don't walk off.)
        log(f"!! {who}: no loading screen after clicking Travel: didn't get to {town}")
        close_travel_menu(sct, rect)
        return False
    # (it worked: these three places are clicked straight away from now on, see travel_fast)
    spot_set("travel-button", rect, places.get("button"))
    spot_set("travel-town-" + key, rect, places.get("town"))
    spot_set("travel-go-" + key, rect, go)
    return True


TRAVEL_QUICK = {"on": False}    # v32: set by Auto raid's way in (enter_raid) for its two trips, see travel_fast / travel_wait


def travel_wait(sct, rect, town, who, first=8.0):
    """After the click on a town's Travel button: the loading screen (plain dark blue with the game's logo; measured
    brightness ~32) seen, then gone, then the landing (the camera flies in with the game's buttons hidden: landed =
    the Travel button is back on the left). True when landed. False when no loading screen came within `first`
    seconds: the trip didn't happen."""
    mid = {"left": rect["left"] + rect["width"] // 4, "top": rect["top"] + rect["height"] // 4,
           "width": rect["width"] // 2, "height": rect["height"] // 2}
    t0, seen = mono(), False
    while mono() - t0 < 20:
        gray = cv2.cvtColor(grab(sct, mid), cv2.COLOR_BGR2GRAY)
        loading = float(gray.mean()) < 45 and float(gray.std()) < 42
        if loading:
            seen = True
        elif seen:
            break                       # (loading screen gone)
        elif mono() - t0 > first:
            return False                # (no loading screen seen)
        pause(0.1)
    t1 = mono()
    while mono() - t1 < 12:
        # (the Travel button on the left, and not the Travel menu: its title also says "Travel")
        if travel_button_seen(sct, rect, mono() - t1) and not travel_menu_open(sct, rect):
            break
        pause(0.15)
    # (was 1.5; a first click the game ignores is caught: the menu is opened again. v32, Auto raid's way in: 0.2:
    #  what follows there, the M key or the turn to the Raids sign, is checked and done again if it didn't take.
    #  The other trips keep 0.6: a recorded walk starts right after them.)
    pause(0.2 if TRAVEL_QUICK["on"] else 0.6)
    log(f"{who}: in {town}, landed after {mono() - t0:.1f}s")
    return True


def travel_town_there(sct, rect, town, pt):
    """v40 (PRTS's log and screenshot, Dec 9: "gem farm: in Ant Invasion, landed after 5.0s", and he stood in Curse
    City: "It just randomly teleports to curse city instead of ant invasion ... Sometimes"). travel_fast clicked the
    place where the town's name was read on an earlier trip without looking: when the Travel list sat differently
    (scrolled, another order), that click hit the town next to it, a trip started all the same, and the macro
    wrote the town it had meant.
    True when the list shows `town`'s name at the remembered place `pt` (a small read around it; the name must be
    where it was, a few pixels of slack, so a neighbour's name in the same piece doesn't count)."""
    region = near_region(rect, pt, 0.12, 0.05, (0, 0.15, 0.3, 1.0))
    if region is None:
        return False
    hit = goto_find(sct, rect, [town.lower()], region) or fast_missed(sct, rect, [town.lower()], region)
    if not hit:
        return False
    return abs(hit[0] - pt[0]) <= 0.04 * rect["width"] and abs(hit[1] - pt[1]) <= 0.02 * rect["height"]


# v40 (XinRosa's test and video, Dec 10 02:45: End pressed in Champion City: "it tried to go to champ city while I was
# already in it, Twice"). In the town you stand in, the town's panel has a Return button where the others have
# Travel. travel_fast clicked that place without looking: Return put her at the spawn, no loading screen came, "the
# quick way didn't start a trip", the two places were forgotten, and the reading way opened the menu again and
# clicked Return a second time. The button's word is looked at before the click now, by its shape: the white
# letters of "Return" from her own Travel menu picture (Curse City's panel; in her video, on Champion City's panel,
# they fit 0.95-0.97 from the moment the panel is in, the blue Travel button and everything else in the same video
# under 0.45). Not seen: everything goes as it did.
TRAVEL_RETURN_BITS = ("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD+AAAAAAAAAAAB/4AADgAAAAAAAf/AAA4AAAAAAAH/4AAOAAAAAAAB4eAADg"
                      "AAAAAAAeDwOD/HBxzDGAHg8f4/5wcf5/4B4PP/P+cHH+f/AeHj/z/nBx/n/wH/58ePBwceB8eB/8eHjgcHHAeHgf/H/w4HBxwHg4"
                      "H/5/4OBwccB4OB4eeADwePHAeDgeDj5w/H/xwHg4Hg8/8Pw/8cB4OB4PH/B8H/HAeDgMBAPAHA5xwDA4AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
TRAVEL_RETURN_SIZE = (80, 24)       # the word with 3 px around it, in a 1280x720 window
TRAVEL_RETURN_NEED = 0.8            # how alike the white letters must be (1 = the same)
TRAVEL_RETURN_ROOM = (110, 60)      # how far from the remembered button's middle it is looked for (x, y; 1280x720)
_TRAVEL_RETURN = {}


def travel_return_seen(sct, rect, pt):
    """True when the town panel's button around the screen point `pt` (its remembered place) says Return: you are
    in that town already. Looked at by the shape of the white word, no reading. False whenever it isn't sure."""
    try:
        if not pt or rect["width"] < 200:
            return False
        t = _TRAVEL_RETURN.get("t")
        if t is None:
            tw, th = TRAVEL_RETURN_SIZE
            raw = np.frombuffer(base64.b64decode(TRAVEL_RETURN_BITS), np.uint8)
            t = _TRAVEL_RETURN["t"] = np.unpackbits(raw)[:tw * th].reshape(th, tw).astype(np.float32)
        k = FIXED_SIZE[0] / float(rect["width"])
        rx, ry = int(TRAVEL_RETURN_ROOM[0] / k), int(TRAVEL_RETURN_ROOM[1] / k)
        x0, y0 = max(rect["left"], int(pt[0]) - rx), max(rect["top"], int(pt[1]) - ry)
        x1 = min(rect["left"] + rect["width"], int(pt[0]) + rx)
        y1 = min(rect["top"] + rect["height"], int(pt[1]) + ry)
        if x1 - x0 < 20 or y1 - y0 < 20:
            return False
        img = grab(sct, {"left": x0, "top": y0, "width": x1 - x0, "height": y1 - y0})
        if abs(k - 1.0) > 0.01:         # (another window size: brought to the macro's own)
            img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
        white = (img.min(axis=2) > 200).astype(np.float32)
        if white.shape[0] < t.shape[0] or white.shape[1] < t.shape[1]:
            return False
        _lo, score, _p, (bx, by) = cv2.minMaxLoc(cv2.matchTemplate(white, t, cv2.TM_CCOEFF_NORMED))
        if not np.isfinite(score) or score < TRAVEL_RETURN_NEED:
            return False
        there = float(white[by:by + t.shape[0], bx:bx + t.shape[1]].sum())      # (as much white as the word has)
        return 0.6 * float(t.sum()) <= there <= 1.5 * float(t.sum())
    except Stopped:
        raise
    except Exception:
        return False


HUD_STILL = 3.0         # the picture at the Travel button changes by less than this (0-255, on average) when it stands still
HUD_LOOKS = 8           # ...looked at this many times at most, HUD_EVERY seconds apart
HUD_EVERY = 0.06


def hud_settled(sct, rect, pt):
    """v41 (XinRosa, Dec 10: "make it wait cus its really fast anyway not worth the risk"). After a landing, and
    after a menu is closed, the buttons on the left slide in from the side for about 0.2 s; the Summon button passes
    the place where Travel ends up. The quick trip clicks Travel's remembered place without reading: this waits
    until the picture there has stopped changing (two looks HUD_EVERY apart that are the same: the middle of the
    button, where nothing of the game shows through). True when it stands still; False when it still moved after
    HUD_LOOKS looks (the click is made anyway, as before)."""
    try:
        half = max(8, int(0.014 * rect["width"]))
        box = {"left": max(rect["left"], int(pt[0]) - half), "top": max(rect["top"], int(pt[1]) - half),
               "width": 2 * half, "height": 2 * half}
        before = grab(sct, box).astype(np.int16)
        for _ in range(HUD_LOOKS):
            pause(HUD_EVERY)
            now = grab(sct, box).astype(np.int16)
            if now.shape == before.shape and float(np.abs(now - before).mean()) < HUD_STILL:
                return True
            before = now
        return False
    except Stopped:
        raise
    except Exception:
        return False


def travel_fast(sct, rect, town, key, who):
    """A trip by the remembered places (v25, XinRosa: "trips much faster"): the Travel button, the town in the
    list, its Travel button, clicked one after the other without reading, when all three were found by reading on
    an earlier trip in this window size. True: landed. None: nothing remembered yet. False: the loading screen
    didn't come (the game was slow, the menu looks different, already in that town): the places are forgotten, the
    menu is closed, and the reading way does this trip and learns them again."""
    names = ("travel-button", "travel-town-" + key, "travel-go-" + key)
    pts = [spot_get(n, rect) for n in names]
    if not all(pts):
        return None
    chat_close(sct, rect, who)
    opened = False
    if TRAVEL_QUICK["on"]:
        # v32 (XinRosa, Dec 7: "can also press M to open it instantly without clicking"): the Travel button's own
        # key. That the menu came up is seen by the whole picture changing (it covers the window); if it doesn't
        # within half a second, the button is clicked as before.
        try:
            before = scene_now(sct, rect)
            hold_key("m", 0.05)
            t_m = mono()
            while mono() - t_m < 0.5:
                pause(0.05)
                if scene_change(sct, rect, before) > 40:
                    opened = True
                    break
        except Stopped:
            raise
        except Exception:
            opened = False
    if opened:
        pause(0.4)                      # (the list slides in)
    else:
        if mono() - RAID_PENDING["t"] < RAID_PENDING_FOR and quick_try(raid_buttons, sct, rect):
            # (v34: in a raid the Store button sits near the Travel button's place: never clicked blind there. Only
            #  looked at in the ten minutes after a way in gave up waiting for its raid to load: any other trip
            #  goes as before, without a reading)
            in_raid_told(who)
            return False
        hud_settled(sct, rect, pts[0])  # (v41: not while the left buttons are still sliding in)
        click_snap(*pts[0])
        pause(0.55)                     # (the menu's list slides in: 0.5 s in XinRosa's video)
    # v40: the town must be where it was before its place is clicked (see travel_town_there). Looked at twice, a
    # moment apart (the list may still be sliding in); if it isn't there, the menu is read, which finds the town
    # wherever it is and learns its place again.
    if not travel_town_there(sct, rect, town, pts[1]):
        pause(0.3)
        if not travel_town_there(sct, rect, town, pts[1]):
            log(f"{who}: {town} isn't where it was in the Travel list (the list sits differently this time): "
                "reading the Travel menu instead")
            close_travel_menu(sct, rect)
            return False
    click_snap(*pts[1])
    pause(0.45)                         # (the town's panel flies in)
    back = travel_return_seen(sct, rect, pts[2])       # (v40: the button says Return: already in this town)
    if back and key not in ("champion", "blue"):
        # (here the reading way goes through Champion City, so it lands fresh: Return isn't clicked first, and the
        #  remembered places stay: they are right)
        log(f"{who}: already in {town} (its button says Return): not clicked; reading the Travel menu instead")
        close_travel_menu(sct, rect)
        return False
    click_snap(*pts[2])
    if travel_wait(sct, rect, town, who, first=2.5):
        return True
    if back:
        # (Champion City / Blue Planet: Return is all it takes, as in the reading way. No loading screen came,
        #  as it should be: nothing is forgotten and the menu isn't opened a second time)
        log(f"{who}: already in {town}: Return (back to its spawn)")
        return True
    log(f"{who}: the quick way to {town} didn't start a trip: reading the Travel menu instead")
    spot_forget(rect, *names[1:])
    close_travel_menu(sct, rect)
    return False


def travel_menu_open(sct, rect):
    return goto_find(sct, rect, ["coming soon", "home base"], (0, 0.15, 0.3, 1.0)) is not None

# v41: where the Travel menu's red X is clicked. It was (0.982, 0.09) of the window = (1257, 65) at 1280x720: on
# XinRosa's three pictures of the menu (Dec 10) the X's red body is 1211-1253 across and 69-104 down, so that click
# lay outside it, on the dark sky (measured: not red on any of them). (0.961, 0.121) = (1230, 87) is on the X in
# all three.
TRAVEL_X = (0.961, 0.121)


def close_travel_menu(sct, rect):
    # (v40: a menu the Fast reader doesn't see stayed open, and every click after it went wrong: see fast_missed)
    if travel_menu_open(sct, rect) or fast_missed(sct, rect, ["coming soon", "home base"], (0, 0.15, 0.3, 1.0)):
        click_at(rect["left"] + int(TRAVEL_X[0] * rect["width"]), rect["top"] + int(TRAVEL_X[1] * rect["height"]))
        pause(1.0)



# --- auto raid: from anywhere into a Curse City raid on your tier (your recording, read by text) -------------------

RAID_GATE_WALK = [[0.0, "q", 0.12], [0.5, "q", 0.12]]     # (two dashes: right at the gate)
RAID_GATE_STEP = [[0.0, "w", 0.07], [0.0, "d", 0.07]]      # (one small W+D step: only if "Raids / Play" isn't up)


def raids_prompt(sct, rect):
    """The "E  Raids / Play" prompt at the gate is showing."""
    lines = lines_in(sct, rect, (0.2, 0.2, 0.95, 0.9))
    return any(logic.normalize(t) == "play" for t, _ in lines) and logic.has_phrase(lines, "raids", 0.85)


def lines_in(sct, rect, region, up=1, exact=False):
    """OCR lines of a part of the window, with their rects turned into screen points. up=2: the picture is
    enlarged first and read finer (tiny / blurry text on small windows and low graphics; slower).
    exact (v38): by the Standard reader whatever reader is in use (see exact_lines)."""
    read_lines = exact_lines if exact else globals()["read_lines"]
    x0, y0, x1, y1 = region
    box = {"left": rect["left"] + int(x0 * rect["width"]), "top": rect["top"] + int(y0 * rect["height"]),
           "width": int((x1 - x0) * rect["width"]), "height": int((y1 - y0) * rect["height"])}
    img = grab(sct, box)
    if up > 1:
        img = cv2.resize(img, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
        found = read_lines(img, det_max=2400)
    else:
        found = read_lines(img)
    out = []
    for text, (a, b, c, d) in found:
        a, b, c, d = (int(v / up) for v in (a, b, c, d))
        out.append((text, (box["left"] + a, box["top"] + b, box["left"] + c, box["top"] + d)))
    return out


RAIDS_GUESS = {"pt": None}   # a small "Raids" label read, but its "Click to warp" not (tiny text): try a click


def find_raids_sign(sct, rect, strong=False):
    """The floating Raids sign in Champion City (orange icon, "Raids" under it; "Click to warp" shows only while
    the mouse is on it): the screen point of its icon, or None. Every "Raids" seen is hovered to check, so the big
    red RAIDS sign on the building doesn't count. strong: read enlarged (small windows / low graphics), and if a
    small "Raids" label is there but "Click to warp" can't be read, it's kept in RAIDS_GUESS for a try-click."""
    region = (0.12, 0.05, 1.0, 0.85)                       # (not the buttons on the left)
    up = 2 if strong else 1
    if strong:
        RAIDS_GUESS["pt"] = None
    lines = lines_in(sct, rect, region, up)
    hit = logic.has_phrase(lines, "click to warp", 0.8)
    if hit:                                                # (already hovered: "Raids" is just above it)
        a, b, c, d = hit[1]
        return (a + c) // 2, int(b - 1.0 * (d - b))        # (the word "Raids": that's what takes the click)
    cands = [(t, r) for t, r in lines if logic.normalize(t) == "raids"]
    cands.sort(key=lambda tr: tr[0].isupper())             # ("Raids" first, the building's "RAIDS" last)
    for text, (a, b, c, d) in cands:
        h = max(8, d - b)
        icon = ((a + c) // 2, int(b - 1.4 * h))
        _mouse_to(*icon)
        pause(0.08)
        _mouse(1, 0, MOUSEEVENTF_MOVE)
        _mouse(-1, 0, MOUSEEVENTF_MOVE)
        pause(0.35)
        near = (max(0.0, (a - rect["left"]) / rect["width"] - 0.08), max(0.0, (b - rect["top"]) / rect["height"] - 0.05),
                min(1.0, (c - rect["left"]) / rect["width"] + 0.08), min(1.0, (d - rect["top"]) / rect["height"] + 0.12))
        if logic.has_phrase(lines_in(sct, rect, near, up), "click to warp", 0.75):
            return (a + c) // 2, int(b + 0.2 * h)          # (the word "Raids": that's what takes the click)
        if strong and not text.isupper() and RAIDS_GUESS["pt"] is None:
            RAIDS_GUESS["pt"] = ((a + c) // 2, int(b + 0.2 * h))
    return None


def scene_change(sct, rect, before):
    """How much the picture changed since `before` (0-255): a warp changes nearly everything."""
    now = cv2.resize(cv2.cvtColor(grab(sct, rect), cv2.COLOR_BGR2GRAY), (160, 90), interpolation=cv2.INTER_AREA)
    return float(cv2.absdiff(now, before).mean())


def scene_now(sct, rect):
    return cv2.resize(cv2.cvtColor(grab(sct, rect), cv2.COLOR_BGR2GRAY), (160, 90), interpolation=cv2.INTER_AREA)


def _tier_num(t):
    """A tier's number as it was read ("12", "l2", "1O"): the letters a reader puts where a digit stands are put
    back (o -> 0; l, I, | -> 1). None when it still isn't a number of one or two digits.
    v38: it raised an error on "L1" (XinRosa's log, Dec 9 00:57: Auto raid stopped with "invalid literal for int()";
    the Fast reader had read a tier's name that way)."""
    t = "".join({"o": "0", "O": "0", "l": "1", "L": "1", "I": "1", "i": "1", "|": "1"}.get(c, c) for c in t.strip())
    return int(t) if t.isdigit() and 1 <= len(t) <= 2 else None


def tier_rows_fix(names, height=720):
    """The tier list's names as read -> {tier: box}. names: [(what stands after "Tier", box)], one per row read;
    height: the game window's (a row is about 0.13 of it below the one before).
    The list's rows are one tier after the other, top to bottom, the same distance apart. So a name whose number
    didn't come out as a number (the Fast reader gave "Tier ILI" for Tier 14) is told by its place among the rows
    whose numbers did; and a number that doesn't fit its place, where two other rows agree, is put right.
    Rows that can't be placed keep the number they were read with (or are left out when that is no number)."""
    rows = sorted(((box[1] + box[3]) / 2.0, raw, box) for raw, box in names)
    strict = [int(raw) if raw.isdigit() and 1 <= len(raw) <= 2 else None for _y, raw, _b in rows]
    loose = [_tier_num(raw) for _y, raw, _b in rows]
    out = {}
    steps = [b[0] - a[0] for a, b in zip(rows, rows[1:]) if b[0] - a[0] > 12]
    if len(rows) >= 2 and steps and 0.105 * height <= min(steps) <= 0.16 * height:
        step = min(steps)
        place = [(y - rows[0][0]) / step for y, _r, _b in rows]
        if all(abs(p - round(p)) <= 0.25 for p in place):
            place = [int(round(p)) for p in place]
            for votes in (strict, loose):
                firsts = [n - i for n, i in zip(votes, place) if n is not None]
                if not firsts:
                    continue
                first = max(set(firsts), key=firsts.count)
                agree = firsts.count(first)
                if agree * 2 <= len(firsts) and len(set(firsts)) > 1:
                    break                             # (the rows that were read don't agree: nothing is put right)
                for (y, raw, box), i, n in zip(rows, place, votes):
                    told = first + i
                    if told < 1:
                        continue
                    if n is None or n == told or agree >= 2:
                        out[told] = box
                    else:
                        out[n] = box
                return out
    for (_y, _raw, box), n in zip(rows, loose):
        if n is not None:
            out[n] = box
    return out


def tier_lines(sct, rect):
    """The tier list's rows: {tier number: (screen point, locked?)}.
    A locked tier has "Clear Tier N to open" under its name, N being the tier before it (under Tier 13: "Clear
    Tier 12 to open"). v28 (XinRosa, Dec 6: "Tier 12 is locked", and it wasn't: Tier 13 was): that line used to
    lock any tier name within 2.5 text heights above it, so it could land on the row above too. Now it locks
    only Tier N+1; when its number can't be read, only the tier name right above it (the nearest one)."""
    quick = tier_rows_quick(sct, rect)          # (v40: by their shapes, when that is sure; else read as before)
    if quick is not None:
        return quick
    lines = lines_in(sct, rect, (0.40, 0.15, 0.95, 0.90), exact=True)
    labels, clears, locked = {}, [], {}
    names = []                            # (v38: every row's name as read, also one whose number is no number)
    for text, box in lines:
        low = text.lower()
        lab = re.match(r"\s*tier\s*([0-9oOlI]{1,2})\b", text, re.I)
        if lab and "clear" in low:        # (name and "Clear Tier .. to open" read as one line: that row is locked)
            n = _tier_num(lab.group(1))
            if n is not None:
                labels[n] = box
                locked[n] = text.strip()
        elif "clear" in low or ("tier" in low and "open" in low):
            # (the lock line, also when its first word was lost: "Tier 12 to open" is not Tier 12's name)
            m = re.search(r"clear\s*tier\s*([0-9oOlI]{1,2})\b", text, re.I) or \
                re.search(r"tier\s*([0-9oOlI]{1,2})\b", text, re.I)
            clears.append((_tier_num(m.group(1)) if m else None, box, text.strip()))
        else:
            name = re.match(r"\s*tier(?:\s+([0-9A-Za-z|]{1,3})|([0-9oOlI|]{1,2}))\b", text, re.I)
            if name:
                names.append((name.group(1) or name.group(2), box))
    for n, box in tier_rows_fix(names, rect["height"]).items():
        labels.setdefault(n, box)
    for n, (aa, bb, cc, dd), text in clears:
        if n is not None and (n + 1) in labels:
            locked[n + 1] = text
            continue
        if n is not None:
            continue                      # (its own row's name isn't in view: it locks nothing that is)
        # (number not read: the tier name right above it, and only if it sits directly above: the line is written
        #  straight under its own row's name, within about one name's height)
        above = [(bb - box[3], tier) for tier, box in labels.items()
                 if -4 <= bb - box[3] <= 1.5 * (box[3] - box[1]) and abs(box[0] - aa) < 120]
        if above:
            locked.setdefault(min(above)[1], text)
    TIER_LOCKS.clear()
    TIER_LOCKS.update(locked)
    return {tier: (((a + c) // 2, (b + d) // 2), tier in locked) for tier, (a, b, c, d) in labels.items()}


TIER_LOCKS = {}          # (the last tier list read: locked tier -> the line that says so, for the log)


PLAYED = {"raid": None, "tier": None}   # v28: the raid + tier the raid macro (F7) was playing when its wins ran out


def played_raid(brain=None):
    """(raid, tier, name) the raid macro is playing, from the last Results window ("Curse City (Tier 11)"), or None
    when it hasn't been read (or is a raid Auto raid can't go into)."""
    brain = brain or SHARED.get("brain")
    key = {name: key for key, name in logic.RAID_NAMES.items()}.get(getattr(brain, "last_raid", None))
    tier = getattr(brain, "last_tier", None)
    return (key, int(tier), logic.RAID_NAMES[key]) if key and isinstance(tier, int) and tier >= 1 else None


def raid_choice(cfg=None):
    """(raid, tier, name) picked for Auto raid on the Raids & Paths page: ("curse", auto_tier, "Curse City"),
    ("fire", fire_tier, "Fire Clan"), ("ant", ant_tier, "Ant Hive") or ("marines", marines_tier, "Marines"). The
    queue's raid steps and a rejoin use it too.
    v28 (basedstreamsam: "why did i suddenly farm t1 when i left it on t11"): while Auto raid's loop runs because
    the raid macro (F7) used up the hour's wins, the raid and tier it was playing (PLAYED) instead: he picks his
    tier in the game and never set the page, so that loop went into Tier 1."""
    if PLAYED["raid"] in logic.RAID_NAMES and PLAYED["tier"]:
        return PLAYED["raid"], PLAYED["tier"], logic.RAID_NAMES[PLAYED["raid"]]
    cfg = cfg if cfg is not None else (SHARED.get("cfg") or {})
    raid = cfg.get("auto_raid", "curse")
    raid = raid if raid in logic.RAID_NAMES else "curse"
    return raid, raid_tier(raid, cfg), logic.RAID_NAMES[raid]


def raid_tier(raid, cfg=None):
    """The tier set for this raid on Raids & Paths (every raid has its own)."""
    cfg = cfg if cfg is not None else (SHARED.get("cfg") or {})
    try:
        return max(1, int(cfg.get(logic.RAID_TIER_KEYS.get(raid, "auto_tier"), 1) or 1))
    except (TypeError, ValueError):
        return 1


def raid_fallbacks(raid, cfg=None):
    """v28 (XinRosa, Dec 6: the game rotates its raids): the other raids in the order of the priority list on Raids
    & Paths, each with its own tier: [(raid, tier), ...]. When the picked raid isn't in the raid menu, Auto raid
    goes into the first of these that is."""
    cfg = cfg if cfg is not None else (SHARED.get("cfg") or {})
    return [(r, raid_tier(r, cfg)) for r in logic.raid_priority(cfg) if r != raid]


RAID_CARDS = {"curse": "curse city", "fire": "fire clan", "marines": "marines", "ant": "ant hive"}   # (the raid menu)


# v33 (XinRosa, Dec 7: "when it rotates camera it needs to find and click Raid faster, and picking the selected Raid
# faster and the scroll as well"): on the way in, three things are found by reading a large part of the window
# (0.6 to 1 s each on her PC): the Raids sign, the picked raid's card and the tier's row. Each of them is at the
# same place every time. So its place is remembered (spots.json, per window size) and the next time only a small
# piece of the window around that place is read (about a tenth of the time). It is still READ there, never
# clicked blind: when the small read doesn't show it, the large read does the step exactly as before.
QUICK_MISS_MAX = 2      # a shortcut that led to a wrong step this many times IN A ROW is switched off on this PC for good


def quick_ok(name, rect):
    """This shortcut hasn't gone wrong QUICK_MISS_MAX times on this PC (for this window size)."""
    n = memo_get(f"miss-{name}", rect)
    return not (isinstance(n, int) and n >= QUICK_MISS_MAX)


def quick_miss(name, rect, who, what):
    """A shortcut led to a step that then didn't work: after QUICK_MISS_MAX times in a row it isn't used on this
    PC any more (the way in is then exactly as before v33 there)."""
    n = memo_get(f"miss-{name}", rect)
    n = (n if isinstance(n, int) else 0) + 1
    memo_set(f"miss-{name}", rect, n)
    log(f"{who}: {what}" + (" (this shortcut is switched off on this PC now)" if n >= QUICK_MISS_MAX else ""))


def quick_fine(name, rect):
    """A shortcut just worked: its misses so far don't count any more (only misses in a row switch it off)."""
    n = memo_get(f"miss-{name}", rect)
    if isinstance(n, int) and 0 < n < QUICK_MISS_MAX:
        memo_set(f"miss-{name}", rect, 0)


def quick_try(fn, *args):
    """A shortcut's look, never in the way: whatever goes wrong inside it counts as "not seen there" (the step is
    then done the old way). F7 / a stop still gets through (Stopped is not an Exception)."""
    try:
        return fn(*args)
    except Exception as exc:
        if not QUICK_TOLD.get(fn.__name__):
            QUICK_TOLD[fn.__name__] = True
            log(f"(a shortcut on the way in couldn't look ({fn.__name__}: {type(exc).__name__}): done the usual way)")
        return None


QUICK_TOLD = {}


def near_region(rect, pt, dx, dy, bounds=(0.0, 0.0, 1.0, 1.0)):
    """The part of the window dx / dy (fractions of its width / height) around the screen point pt, kept inside
    `bounds`: (x0, y0, x1, y1) as fractions, or None when that leaves too little to read."""
    w, h = rect["width"], rect["height"]
    fx, fy = (pt[0] - rect["left"]) / w, (pt[1] - rect["top"]) / h
    x0, y0 = max(bounds[0], fx - dx), max(bounds[1], fy - dy)
    x1, y1 = min(bounds[2], fx + dx), min(bounds[3], fy + dy)
    if x1 - x0 < min(0.08, dx) or y1 - y0 < min(0.05, dy):
        return None
    return (x0, y0, x1, y1)


def raids_sign_near(sct, rect, pt):
    """The floating Raids sign, read only around the place it had the last time its warp worked: the screen point
    that takes the click, or None. Its word reads "Raids" (the building's red sign says RAIDS: never taken), and
    it must be within a tenth of the window's width of that place."""
    region = near_region(rect, pt, 0.14, 0.14, (0.12, 0.05, 1.0, 0.85))
    if region is None:
        return None
    lines = lines_in(sct, rect, region)
    hit = logic.has_phrase(lines, "click to warp", 0.8)
    if hit:                                                # (the mouse happens to be on it: as find_raids_sign)
        a, b, c, d = hit[1]
        return (a + c) // 2, int(b - 1.0 * (d - b))
    best = None
    for text, (a, b, c, d) in lines:
        if logic.normalize(text) != "raids" or text.strip().isupper():
            continue
        p = ((a + c) // 2, int(b + 0.2 * max(8, d - b)))
        far = abs(p[0] - pt[0]) + abs(p[1] - pt[1])
        if far <= 0.10 * rect["width"] and (best is None or far < best[0]):
            best = (far, p)
    return best[1] if best else None


def tier_row_near(sct, rect, tier, pt):
    """The tier list's row "Tier <tier>", read only around the place that row had the last time (the list scrolled
    the same way): its screen point, or None. None too when anything there says the row is locked ("Clear Tier N
    to open") or another tier's name is in that piece: the whole list is read then, as before."""
    quick = tier_rows_quick(sct, rect)          # (v40: the list's rows by their shapes, when that is sure)
    if quick is not None:
        hit = quick.get(tier)
        return hit[0] if hit and not hit[1] else None
    region = near_region(rect, pt, 0.10, 0.075, (0.40, 0.15, 0.95, 0.90))
    if region is None:
        return None
    found = None
    for text, (a, b, c, d) in lines_in(sct, rect, region, exact=True):
        low = text.lower()
        if "clear" in low or ("tier" in low and "open" in low):
            return None
        lab = re.match(r"\s*tier\s*([0-9oOlI]{1,2})\b", text, re.I)
        if lab:
            if found is not None or _tier_num(lab.group(1)) != tier:
                return None
            found = ((a + c) // 2, (b + d) // 2)
    return found


def raid_menu_up(sct, rect):
    """The raid menu is open: its own top line shows ("Wins left 13/15 ... Refills in 17:25"). Nothing else on the
    game's screen says that (a quest line can name a raid; it can't say this)."""
    return goto_find(sct, rect, ["wins left", "refills in"], (0.05, 0.05, 0.95, 0.6)) is not None


RAID_LIST = (0.15, 0.15, 0.85, 0.90)      # the part of the window the raid menu's raid cards are read in


def raid_menu_quick(sct, rect, name):
    """v40 (XinRosa's log, Dec 9 05:25: Auto raid was set to Marines, which wasn't one of that day's raids. The raid
    menu was open and showed the others, but the macro took the missing card for "not at the gate yet": four small
    steps closer, E again, more looks: 9.7 s before it went into the next raid of her list. Her: "it should react
    fast and choose next priority").
    The raid's card wasn't read after the E's. If the raid menu IS open (its own top line, raid_menu_up), nothing
    needs walking or pressing: the card is looked for twice more, 0.6 s apart (the list may still be drawing).
    Returns (the card's place or None, the menu is open). Open and no card = the raid isn't one of today's. When
    the menu isn't open, or is gone again after the looks, (None, False): the way it always went takes over."""
    if not raid_menu_up(sct, rect):
        return None, False
    for _ in range(2):
        pause(0.6)
        card = goto_find(sct, rect, [name], RAID_LIST)
        if card:
            return card, True
    return None, raid_menu_up(sct, rect)


# --- v42: a raid that won't start with this team ("No Vanguards"), and the team swap -------------------------------
# (XinRosa, Dec 10, with clips: a raid can carry a rule, shown under its name in the raid menu. "No Vanguards" = no
#  Vanguard champion may be in the team. With one in the team, Start only puts a banner "No Vanguards" at the top of
#  the screen for about 5 seconds, and nothing loads. The macro logged "started, loading", waited 90 s and did the
#  whole way in again, three times.) Now the banner is read right after Start. Then, as picked on Raids & Paths:
#  the next raid of the raid priority list is played instead (E opens the raid menu again, also with the party panel
#  up), or the team is switched first (Champions > Teams > the team's row) and the same raid is tried once more.
#  The team is not switched back afterwards (her call: the picked raid has to stay playable).
RAID_RULES = {"no vanguards": "No Vanguards"}
RAID_RULE_WHY = {"no vanguards": "this raid doesn't allow Vanguard champions, and your team has one"}
RULE_BANNER = (0.3, 0.0, 0.7, 0.11)   # where the banner shows, as fractions of the window
RULE_PANEL = (0.68, 0.42, 1.0, 0.6)   # the party panel's "You" row: the rule stands under it, at (1000, 373) of 1280x720
RULE_PANEL_AFTER = 4.0                # seconds after Start with nothing loading: the party panel is read for the rule
RAID_BLOCKED = {}                     # raid -> {"why": the rule, "t": when, "team": .., "sure": ..}, see kept_out
RULE_TOLD = {}                        # raid -> what Discord was told last (told once per change)
TEAM_ROWS = 5                         # the Teams window shows five teams
# The Teams window at 1280x720 (her clip): its title "Teams" at (640, 146); row 1's number at (477, 214), the rows
# 78.75 px apart, a row's tick at x 800; the window's own X at (821, 156). The Inventory: its title at (129, 115),
# its Teams button at (217, 658), its X at (1213, 121). The Champions button of the left buttons at (126, 356).
TEAM_AT = {"champions": (0.098, 0.494), "teams": (0.170, 0.914), "close": (0.948, 0.168),
           "row_dx": -163, "row_dy": 68, "row_step": 78.75, "tick_dx": 160, "x_dx": 181, "x_dy": 10}
TEAM_SEES = {"inventory": (0.0, 0.1, 0.35, 0.22), "title": (0.42, 0.185, 0.58, 0.235),
             "button": (0.1, 0.885, 0.23, 0.945), "hud": (0.0, 0.2, 0.2, 0.62)}


def team_swap_no(cfg=None):
    """The team picked on Raids & Paths for a raid that keeps the team out (1 to 5), or 0: no team swap."""
    cfg = cfg if cfg is not None else (SHARED.get("cfg") or {})
    try:
        n = int(cfg.get("team_swap", 0) or 0)
    except (TypeError, ValueError):
        return 0
    return n if 1 <= n <= TEAM_ROWS else 0


def raid_rule_in(lines):
    """The rule (a key of RAID_RULES) these lines show, or None."""
    for rule in RAID_RULES:
        if logic.has_phrase(lines, rule, 0.85):
            return rule
    return None


def raid_rule_label(sct, rect, raid):
    """The raid menu's list is up: the rule written under `raid`'s name on its card, or None. Read enlarged (the
    words are about 10 px high in a 1280x720 window). A rule belongs to the raid whose name stands nearest above
    it (her clip: "Marines" at x 380, its "No Vanguards" at x 506, 30 px lower; "Ant Hive" at x 822)."""
    lines = lines_in(sct, rect, (0.15, 0.15, 0.85, 0.95), up=2)
    names = []
    for key, words in RAID_CARDS.items():
        hit = logic.has_phrase(lines, words, 0.8)
        if hit:
            a, b, c, d = hit[1]
            names.append((key, (a + c) / 2, (b + d) / 2))
    if not any(n[0] == raid for n in names):
        return None
    for text, (a, b, c, d) in lines:
        for rule in RAID_RULES:
            if logic.phrase_score(logic.normalize(rule), logic.normalize(text)) < 0.85:
                continue
            lx, ly = (a + c) / 2, (b + d) / 2
            above = [n for n in names if 0 < ly - n[2] < 0.14 * rect["height"]]
            if above and min(above, key=lambda n: abs(n[1] - lx))[0] == raid:
                return rule
    return None


def rule_tell(raid, key, title, text, hwnd=None):
    """Discord, once per raid and outcome (key): the raid that kept the team out and what the macro does about it."""
    if RULE_TOLD.get(raid) == key:
        return
    RULE_TOLD[raid] = key
    threading.Thread(target=rejoin_webhook, daemon=True,
                     args=(SHARED.get("cfg") or {}, title, text, 0xFFB020, hwnd)).start()


# ---- v44: auto ability off, slot by slot, after the macro's own team switch --------------------------------------
# (Zhi's wish, XinRosa Dec 10-11. Each champion card on the bar has round arrows: green = it uses its ability by
#  itself, red = it doesn't. Some champions do more with it off. The game puts the arrows back to green for champions
#  a team switch brings in, so after ITS OWN team switch the macro turns it off again for the slots ticked on
#  Raids & Paths. Her words: "Must Right click the unit slot to select it > Hover over green arrow > Left click then
#  it will turn red > Must Right click the same unit again to de-select"; the arrow to click is the one on the info
#  card that opens, the small one on the slot can't be clicked; a red arrow stays red after a rejoin.
#  Measured on her clip (1280x720, all five slots): the cards' middles at x 411, 526, 640, 754, 868, y 658; the info
#  card's button is a square of 35 to 40 px whose middle is 164 px right of its slot's middle, at y 554: green
#  (hue 55-62) when on, red (hue 0-7) when off, white arrows on it (0.10 to 0.24 of it), the dark card left of it.)
ABILITY_AT = {"slots": (411, 526, 640, 754, 868), "y": 658, "dx": 164, "btn_y": 554, "near": 16,
              "strip": (480, 505, 1110, 600)}
ABILITY_SLOTS = len(ABILITY_AT["slots"])
# The number on each card (top right, white with a dark edge; 14 px high, its right edge 37 to 38 px right of the
# card's middle, its top at y 620 to 622), as it is drawn at 1280x720. Before anything is clicked the macro reads the
# number at the slot's place: only a card that shows the slot's own number is touched. (With three champions a bar
# drawn in the middle would have champion 1's card where slot 2's is on a five-champion bar: XinRosa, Dec 11, "you
# start the game with 3 and you upgrade to 5 max".) Measured on three real pictures of hers: the right number scores
# 0.89 to 1.00, every other number 0.66 at most; on 112 pictures the macro took itself (towns: the bar is bright there)
# the number's right edge is 37 to 38 px right of the card's middle and its top at y 619 to 620. A SELECTED card is
# drawn bigger (her clip: right edge 39 to 44, top 610 to 617), so its number isn't read at rest's place: that is how
# the macro knows a card is selected even when its info card has no arrows on it. In a fight the cards are dimmed
# while an ability recharges: then no number is read and nothing is touched.
ABILITY_DIGITS = {
    1: ("....#.", "...###", ".#####", "######", "######", "##.###", "...###", "...###", "...###", "...###", "...###", "...###", "...###", "...##."),
    2: ("...###....", ".#######..", ".########.", "###...###.", "###....##.", "##.....##.", "......###.", ".....####.", "...#####..", "..#####...", ".####.....", "##########", "##########", ".########."),
    3: ("...###....", ".#######..", ".########.", "###...###.", ".#.....##.", "....#####.", "....####..", "....#####.", ".......##.", "##.....###", "###....###", "#########.", ".#######..", "...###...."),
    4: ("..#....##", ".###..###", ".###..###", ".###..###", "###...###", "###...###", "###...###", "#########", "#########", "#########", "......###", "......###", "......###", ".......##"),
    5: (".#######", ".#######", ".#######", "###.....", "###.....", "######..", "#######.", "########", ".....###", "......##", "##...###", "########", "#######.", "...##..."),
}
ABILITY_DIGIT_MASKS = {n: np.array([[c == "#" for c in row] for row in rows]) for n, rows in ABILITY_DIGITS.items()}


def _shape_match(a, b):
    """How alike two small shapes are (0 to 1): the share of their joined area that both cover, with their right
    edges and tops together, and one pixel of play."""
    hh, ww = max(a.shape[0], b.shape[0]), max(a.shape[1], b.shape[1])
    best = 0.0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            one, two = np.zeros((hh + 2, ww + 2), bool), np.zeros((hh + 2, ww + 2), bool)
            one[1:1 + a.shape[0], 1 + ww - a.shape[1]:1 + ww] = a
            two[1 + dy:1 + dy + b.shape[0], 1 + dx + ww - b.shape[1]:1 + dx + ww] = b
            joined = int((one | two).sum())
            if joined:
                best = max(best, float((one & two).sum()) / joined)
    return best


def ability_slot_number(sct, rect, slot):
    """The number written on the card that sits at `slot`'s place on a five-champion bar (1 to 5), or None when no
    number is readable there. Read by the number's shape, with nothing selected and the mouse away from the bar."""
    cx = ABILITY_AT["slots"][slot - 1]
    x0, y0 = cx + 14, 612
    img = grab(sct, {"left": rect["left"] + x0, "top": rect["top"] + y0, "width": 40, "height": 34})
    white = (img[:, :, :3].min(axis=2) >= 220).astype(np.uint8)
    n, labels, stats, _centres = cv2.connectedComponentsWithStats(white, connectivity=8)
    best = None
    for k in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[k])
        if not (4 <= w <= 13 and 12 <= h <= 16 and area >= 30):
            continue
        if not (35 <= x0 + x + w - cx <= 39 and 618 <= y0 + y <= 622):
            continue                             # (not where a card at rest has its number)
        scores = sorted(((_shape_match(labels[y:y + h, x:x + w] == k, mask), digit)
                         for digit, mask in ABILITY_DIGIT_MASKS.items()), reverse=True)
        if scores[0][0] >= 0.8 and scores[0][0] - scores[1][0] >= 0.15 and (best is None or scores[0][0] > best[0]):
            best = scores[0]
    return best[1] if best else None


def ability_slots(cfg=None):
    """The slots (1 to 5) ticked on Raids & Paths for "auto ability off after a team switch", in order."""
    cfg = cfg if cfg is not None else (SHARED.get("cfg") or {})
    raw = cfg.get("ability_off") or []
    if not isinstance(raw, (list, tuple)):
        return []
    out = set()
    for v in raw:
        if isinstance(v, bool) or not isinstance(v, (int, str)):
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if 1 <= n <= ABILITY_SLOTS:
            out.add(n)
    return sorted(out)


def ability_buttons(sct, rect):
    """The info card's auto ability button(s) in view above the unit bar: [("on" | "off", x, y)], x, y = its middle
    from the window's top left corner. Green = on, red = off. Told by colour, size, the white arrows on it and the
    dark card left of it."""
    x0, y0, x1, y1 = ABILITY_AT["strip"]
    img = grab(sct, {"left": rect["left"] + x0, "top": rect["top"] + y0, "width": x1 - x0, "height": y1 - y0})
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    found = []
    masks = (("on", cv2.inRange(hsv, (48, 55, 190), (72, 255, 255))),
             ("off", cv2.inRange(hsv, (0, 40, 190), (10, 255, 255)) | cv2.inRange(hsv, (170, 40, 190), (180, 255, 255))))
    for state, mask in masks:
        n, _labels, stats, _centres = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for k in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[k])
            if not (32 <= w <= 46 and 32 <= h <= 46 and abs(w - h) <= 6 and area >= 0.3 * w * h) or x < 26:
                continue
            box = hsv[y:y + h, x:x + w]
            arrows = float(((box[:, :, 1] < 60) & (box[:, :, 2] > 200)).mean())
            beside = float(np.median(hsv[y + 4:y + h - 4, x - 26:x - 6, 2]))
            if 0.05 <= arrows <= 0.35 and beside <= 110:
                found.append((state, x0 + x + w // 2, y0 + y + h // 2))
    return found


def ability_off(sct, hwnd, rect, slots, who="Auto raid"):
    """Turns auto ability off for the unit slots `slots` (1 to 5), the way it is done by hand: right-click the slot
    (its info card opens and stays), left-click the green arrows on the card (they turn red), right-click the slot
    again. A slot whose arrows are red already is left as it is. Every step is checked on the screen: the card at
    the slot's place must show the slot's own number, its info card must open where that slot's card opens, the
    arrows must turn red, and the champion must be de-selected again. When something isn't as expected nothing more
    is clicked. Returns {slot: "off" | "was off" | "none" | "failed"}."""
    done = {}
    slots = [n for n in slots if isinstance(n, int) and 1 <= n <= ABILITY_SLOTS]
    if not slots:
        return done
    w, h = rect["width"], rect["height"]
    if abs(w - FIXED_SIZE[0]) > 6 or abs(h - FIXED_SIZE[1]) > 6:
        log(f"!! {who}: auto ability: the game's window isn't at the macro's size ({w}x{h}): left as it is")
        return done
    L0, T0, at = rect["left"], rect["top"], ABILITY_AT
    t0 = mono()
    while auto_attack_on(sct, rect)[0] is None:         # (right after the Inventory closes the bar can take a moment to come back)
        if mono() - t0 >= 3.0:
            log(f"!! {who}: auto ability: the unit bar isn't in view (no Auto button): left as it is")
            return done
        pause(0.4)
    px, py = L0 + w // 2, T0 + int(h * 0.36)            # (where the mouse waits, away from the bar)

    def park():
        """The mouse away from the bar, with a small wiggle. (XinRosa's test, Dec 11 19:00: after a right-click the
        macro's mouse jumps back here, but the game went on showing the card it had been over: "it disappears once
        you move your cursor". The macro took the champion for still selected and right-clicked it again, which
        selected it. A jump alone doesn't always tell the game the mouse has left; a little movement does.)"""
        for dx, dy in ((0, 0), (6, 4), (-4, -3), (0, 0)):
            _mouse_to(px + dx, py + dy)
            pause(0.06)

    park()
    pause(0.3)

    def near(slot):
        """This slot's own arrows button, if its info card is open: (state, x, y), else None."""
        want = at["slots"][slot - 1] + at["dx"]
        return next((b for b in ability_buttons(sct, rect)
                     if abs(b[1] - want) <= at["near"] and abs(b[2] - at["btn_y"]) <= at["near"]), None)

    def wait(test, limit=1.6):
        t0 = mono()
        while True:
            got = test()
            if got or mono() - t0 >= limit:
                return got
            pause(0.12)

    def at_rest(slot):
        """Nothing of this slot is selected: no arrows button of its card in view, and its card shows its number
        at rest's place (a selected card is drawn bigger)."""
        return near(slot) is None and ability_slot_number(sct, rect, slot) == slot

    def rested(slot, limit):
        """Waits up to `limit` seconds for this slot to be at rest, moving the parked mouse a little now and then
        (so a card the game only still shows because the mouse was over it goes away)."""
        t0 = mono()
        while True:
            if at_rest(slot):
                return True
            if mono() - t0 >= limit:
                return False
            park()
            pause(0.15)

    def refresh(slot):
        """The mouse onto this slot's card for a moment and away again, without a click. (In her video the card the
        game had gone on showing went away the moment the mouse came back to that slot.)"""
        _mouse_to(L0 + at["slots"][slot - 1] - 30, T0 + at["y"] + 20)
        pause(0.2)
        park()
        pause(0.2)

    def settle(slot, has_arrows=True):
        """De-select this slot's champion: right-click it, then wait until its card is at rest again. In her test
        (Dec 11, 19:00) the right-click DID de-select, but the game went on showing the info card (now with "Right-
        click to pin" on it) because it hadn't noticed the mouse leave; the macro right-clicked once more and so
        selected the champion again. Now: after the right-click the parked mouse is moved a little; if the card is
        still there after two seconds the mouse goes to the slot and away again without a click; a second right-
        click comes only when the card with its arrows is still in view after all of that."""
        if rested(slot, 0.0):
            return True
        for _attempt in (1, 2):
            right_click_at(L0 + at["slots"][slot - 1], T0 + at["y"])
            if rested(slot, 2.0):
                return True
            refresh(slot)
            if rested(slot, 1.5):
                return True
            if has_arrows and near(slot) is None:
                return True                       # (its info card is gone: de-selected; only its number isn't readable right now)
        log(f"!! {who}: auto ability: slot {slot} may still be selected (its card stays open or drawn bigger): "
            "right-click that champion once yourself")
        return False

    # A champion that is selected already (its info card is open): de-selected first, so the bar is at rest and the
    # numbers on the cards can be read.
    opened = ability_buttons(sct, rect)
    if opened:
        mine = [n for n in range(1, ABILITY_SLOTS + 1)
                if abs(opened[0][1] - at["slots"][n - 1] - at["dx"]) <= at["near"] and abs(opened[0][2] - at["btn_y"]) <= at["near"]]
        if len(opened) != 1 or not mine:
            log(f"!! {who}: auto ability: a champion's card is open at a place the macro doesn't know (the unit bar "
                "isn't laid out as five champions?): nothing changed")
            return done
        refresh(mine[0])                          # (a card the game only still shows goes away without a click)
        pause(0.4)
        if ability_buttons(sct, rect):            # (still there: that champion is selected)
            right_click_at(L0 + at["slots"][mine[0] - 1], T0 + at["y"])
            t0 = mono()
            while ability_buttons(sct, rect) and mono() - t0 < 2.0:
                park()
                pause(0.15)
            if ability_buttons(sct, rect):
                refresh(mine[0])
                pause(0.6)
        if ability_buttons(sct, rect):
            log(f"!! {who}: auto ability: the champion that was selected (slot {mine[0]}) stays selected: right-click "
                "it once yourself, then try again. Nothing changed.")
            return done
        pause(0.4)

    # The number on the card at each ticked slot's place. (Read again for up to 4 s: a card can be dimmed for a
    # moment while an ability recharges.)
    numbers = {n: ability_slot_number(sct, rect, n) for n in slots}
    t0 = mono()
    while any(v is None for v in numbers.values()) and mono() - t0 < 4.0:
        pause(0.3)
        numbers.update({n: ability_slot_number(sct, rect, n) for n in slots if numbers[n] is None})
    wrong = [n for n in slots if numbers[n] not in (None, n)]
    if wrong:
        log(f"!! {who}: auto ability: the card at slot {wrong[0]}'s place shows the number {numbers[wrong[0]]}: the unit "
            "bar isn't laid out as five champions in a row, so the macro can't tell the slots apart. Nothing changed. "
            "(It works with five champions on the bar.)")
        return {n: "failed" for n in slots}
    for n in [n for n in slots if numbers[n] is None]:
        done[n] = "none"
        log(f"{who}: auto ability: slot {n}: the number {n} isn't readable on a card at its place (no champion in that "
            "slot, or the cards are dimmed in a fight: try it in a town): left as it is")
    slots = [n for n in slots if numbers[n] == n]

    for slot in slots:
        sx, sy = L0 + at["slots"][slot - 1], T0 + at["y"]
        btn = None
        for _attempt in (1, 2):
            right_click_at(sx, sy)
            park()
            btn = wait(lambda: near(slot))
            if btn or ability_buttons(sct, rect) or ability_slot_number(sct, rect, slot) != slot:
                break                             # (its card is open, or something else happened: no second right-click)
        if btn is None:
            if ability_buttons(sct, rect):
                # (an info card opened, but not where this slot's card opens: the bar isn't five champions in a row)
                settle(slot, has_arrows=False)
                log(f"!! {who}: auto ability: slot {slot}'s card didn't open where it should (the unit bar isn't "
                    "laid out as five champions?): nothing changed, the rest is left as it is")
                done[slot] = "failed"
                break
            if ability_slot_number(sct, rect, slot) != slot:
                settle(slot, has_arrows=False)        # (it is selected, but its card has no arrows: de-select)
                log(f"{who}: auto ability: slot {slot} has no auto ability arrows on its card: left as it is")
            else:
                log(f"{who}: auto ability: slot {slot}: the right-click didn't select the champion: left as it is")
            done[slot] = "none"
            continue
        if btn[0] == "off":
            done[slot] = "was off"
            log(f"{who}: auto ability: slot {slot} is off already (red arrows)")
        else:
            now = None
            for _attempt in (1, 2):
                click_at(L0 + btn[1], T0 + btn[2])
                park()
                now = wait(lambda: (lambda b: b if b and b[0] == "off" else None)(near(slot)))
                if now:
                    break
                still = near(slot)
                if still is None or still[0] != "on":
                    break                             # (the card is gone or unreadable: no second click on a guess)
                btn = still
            if now:
                done[slot] = "off"
                log(f"{who}: auto ability: slot {slot}: turned off (the arrows are red now)")
            else:
                done[slot] = "failed"
                log(f"!! {who}: auto ability: slot {slot}: the arrows didn't turn red. Turn it off yourself: right-click "
                    "the champion, click the green arrows on its card, right-click it again.")
        if not settle(slot):
            break                                     # (a champion that stays selected: nothing more is clicked)
    return done


def ability_after_swap(sct, hwnd, rect, who="Auto raid"):
    """After the macro's own team switch: auto ability off for the slots ticked on Raids & Paths (none ticked:
    nothing). Never raises (a problem here must not cost the raid)."""
    slots = ability_slots()
    if not slots:
        return {}
    try:
        log(f"{who}: auto ability: off for slot{'s' if len(slots) > 1 else ''} {', '.join(str(n) for n in slots)}"
            " after the team switch (Raids & Paths)")
        return ability_off(sct, hwnd, rect, slots, who)
    except Exception as exc:
        log(f"!! {who}: auto ability: {type(exc).__name__}: {exc}. Left as it is.")
        return {}


def team_switch(sct, hwnd, rect, team, who="Auto raid"):
    """v42: puts team `team` (1 to 5) on: the Champions button of the left buttons, the Inventory's Teams button, the
    team's row, then the Inventory's X. "on" when the row was clicked and the Teams window closed by itself (in her
    clip the click on the row puts the team on and closes that window), "same" when that team was on already (its
    row has the green tick), None when it didn't work. Every step is checked by reading the windows' titles; the
    Inventory is closed again whatever happened."""
    w, h = rect["width"], rect["height"]
    s = h / 720.0

    def at(f):
        return rect["left"] + int(f[0] * w), rect["top"] + int(f[1] * h)

    def seen(word, where, tries=1):
        """The screen point of `word` in that piece of the window, or None (a close match only: "Items" is not
        "Teams"). With the Fast reader in use, the last try is read by the Standard reader too (as in the Travel
        menu, see fast_missed: Windows' reader misses a word now and then)."""
        for i in range(tries):
            hit = logic.has_phrase(lines_in(sct, rect, TEAM_SEES[where]), word, 0.9)
            if not hit and i + 1 == tries and READER["use"] == "fast":
                try:
                    hit = logic.has_phrase(lines_in(sct, rect, TEAM_SEES[where], exact=True), word, 0.9)
                except Stopped:
                    raise
                except Exception:
                    hit = None
            if hit:
                a, b, c, d = hit[1]
                return (a + c) // 2, (b + d) // 2
            if i + 1 < tries:
                pause(0.25)
        return None

    def ticked(pt):
        """The green tick at the right end of the row whose number is at pt: that team is the one that is on."""
        x, y, r = pt[0] + int((TEAM_AT["tick_dx"] - TEAM_AT["row_dx"]) * s), pt[1], max(6, int(11 * s))
        box = {"left": x - r, "top": y - r, "width": 2 * r, "height": 2 * r}
        hsv = cv2.cvtColor(np.ascontiguousarray(grab(sct, box)[..., :3]), cv2.COLOR_BGR2HSV)
        return int(cv2.countNonZero(cv2.inRange(hsv, (40, 120, 150), (80, 255, 255)))) >= max(12, int(30 * s * s))

    def close_inventory():
        for _ in range(3):
            if not seen("inventory", "inventory"):
                return True
            click_at(*at(TEAM_AT["close"]))
            pause(0.5)
        return not seen("inventory", "inventory")

    if not focus(hwnd):
        return None
    if not seen("inventory", "inventory"):
        click_at(*(seen("champions", "hud", tries=3) or at(TEAM_AT["champions"])))
        if not seen("inventory", "inventory", tries=12):
            log(f"!! {who}: team swap: the Inventory didn't open (the Champions button of the left buttons)")
            click_at(*at(TEAM_AT["close"]))     # (in case it is open and only its title wasn't read: its X)
            pause(0.4)
            return None
    title = seen("teams", "title")
    if not title:
        click_at(*(seen("teams", "button", tries=3) or at(TEAM_AT["teams"])))
        title = seen("teams", "title", tries=12)
    if not title:
        log(f"!! {who}: team swap: the Teams window didn't open (the Inventory's Teams button)")
        close_inventory()
        return None
    row = (int(title[0] + TEAM_AT["row_dx"] * s),
           int(title[1] + (TEAM_AT["row_dy"] + TEAM_AT["row_step"] * (team - 1)) * s))
    got = None
    if ticked(row):
        got = "same"
    else:
        for _ in range(2):
            click_at(*row)
            t0 = mono()
            while mono() - t0 < 2.0 and seen("teams", "title"):
                pause(0.15)
            if not seen("teams", "title"):
                got = "on"                      # (the window closed by itself: the team is on)
                break
            if ticked(row):
                got = "on"                      # (it stayed open, but the tick is on this row now)
                break
    if seen("teams", "title"):                  # (still open: its own X)
        click_at(int(title[0] + TEAM_AT["x_dx"] * s), int(title[1] + TEAM_AT["x_dy"] * s))
        pause(0.4)
    if not close_inventory():
        log(f"!! {who}: team swap: the Inventory didn't close")
        return None
    if got is None:
        log(f"!! {who}: team swap: clicking team {team}'s row didn't put it on")
    return got


def enter_raid(hwnd, rect, raid="curse", tier=1, others=None, at_gate=False, origin=None, skip=()):
    """Blue Planet > Champion City (resets the camera), turn to the Raids sign, warp, walk to the gate (W+D), E,
    the raid's card, your tier, Select Raid, Start; then T (auto attack) once the raid starts. True when in.
    others (v28): [(raid, tier), ...] in priority order: when `raid` isn't in the raid menu (the game rotates its
    raids), the first of these that is gets played instead.
    v42: at_gate = it stands at the gate already (a raid just kept the team out, see RAID_RULES): no trip, no warp,
    straight to E and the raid menu. origin = the raid asked for first, skip = the raids that kept the team out on
    this way in."""
    who = "Auto raid"
    raid_name = logic.RAID_NAMES.get(raid, "Curse City")
    asked = origin or raid          # (v42: the raid this way in began with)
    marks = [("", mono())]          # (v25: how long each step of the way in took, for one "Timing:" line in the log)

    def mark(label):
        marks.append((label, mono()))
    with mss.MSS() as sct:
        def shot(name):
            """Test builds (the "shots" folder exists): one screenshot of this step of the way in, kept once, for
            cutting its button pictures out of (see keep_shot)."""
            try:
                if want_shot(name):                      # (v37: also with "Save reference pictures" on)
                    keep_shot(name, grab(sct, rect))
            except Stopped:
                raise
            except Exception:
                pass

        def dropped():
            """Roblox's Disconnected box is up: stop here (auto rejoin takes over if it's on)."""
            why = screen_disconnect(sct, rect)
            if why:
                log(f"!! {who}: disconnected ({why})")
            return why

        def rule_say(kept, playing):
            """v42: Discord, when a way in on which a raid kept the team out has ended: which raids, why, and what
            is played instead (playing = None: nothing). Told once per outcome."""
            kept = [r for r in kept if r in RAID_BLOCKED]
            if not kept:
                return
            rule = RAID_BLOCKED[kept[0]]["why"]
            names = ", ".join(f"**{logic.RAID_NAMES[r]}**" for r in kept)
            text = f"{names}: {RAID_RULE_WHY[rule]}.\n"
            if playing:
                text += f"Playing **{playing}** instead: the next one on your raid priority list."
                key = playing
            else:
                nxt = time.strftime("%H:%M", time.localtime(logic.next_hour()))
                text += ("No other raid of your priority list can be played right now. The macro farms gems "
                         f"instead and looks again at every xx:00 (next: **{nxt}**).")
                key = "none"
            rule_tell(kept[0], (tuple(kept), key), f"\u26a0\ufe0f {logic.RAID_NAMES[kept[0]]} won't start: "
                                                  f"{RAID_RULES[rule]}", text, hwnd)

        def next_raid(rule):
            """v42: this raid keeps the team out: into the next raid of the priority list (from the gate: E opens
            the raid menu again). False when there is none left: no raids until the next look at xx:00."""
            rest = [(r, t) for r, t in (others or []) if r != raid and r not in skip]
            if not rest:
                RAID_GONE.update(raid=asked, t=mono())
                log(f"!! {who}: there is no other raid on your raid priority list to go into. No raids until one "
                    "can be played (it looks again at the next xx:00). Take the Vanguard out of your team, or pick "
                    "a team to switch to on Raids & Paths.")
                rule_say(tuple(skip) + (raid,), None)
                return False
            r2, t2 = rest[0]
            log(f"{who}: going into {logic.RAID_NAMES[r2]} Tier {int(t2)} instead, the next one on your raid "
                "priority list (Raids & Paths)")
            return enter_raid(hwnd, rect, r2, int(t2), others=rest[1:], at_gate=True, origin=asked,
                              skip=tuple(skip) + (raid,))

        def kept_out(rule):
            """v42: Start only brought the game's banner (No Vanguards): the team swap if one is picked and wasn't
            done for this raid yet, then this raid once more; otherwise the next raid. What is remembered of the
            raid (RAID_BLOCKED): the team that was put on for it, and "sure" once nothing is left to try (then
            its card isn't clicked through again while it still carries the rule)."""
            was = RAID_BLOCKED.get(raid) or {}
            team = team_swap_no()
            log(f"!! {who}: {raid_name} Tier {tier} won't start with this team. The game says "
                f"\"{RAID_RULES[rule]}\": {RAID_RULE_WHY[rule]}.")
            entry = RAID_BLOCKED[raid] = {"why": rule, "t": mono(), "team": was.get("team"), "sure": False}
            if team and was.get("team") != team:
                log(f"{who}: team swap: switching to team {team} (Champions > Teams), as picked on Raids & Paths")
                got = team_switch(sct, hwnd, rect, team, who)
                if got:
                    entry["team"] = team
                if got == "on":
                    ability_after_swap(sct, hwnd, rect, who)       # (v44: only if slots are ticked on Raids & Paths)
                    log(f"{who}: team {team} is on: {raid_name} Tier {tier} once more")
                    rule_tell(raid, ("team", team), f"\U0001f501 Switched to team {team} for {raid_name}",
                              f"**{raid_name}**: {RAID_RULE_WHY[rule]}.\nSwitched to **team {team}** (your "
                              "choice on Raids & Paths) and starting it again. The team stays on.", hwnd)
                    return enter_raid(hwnd, rect, raid, tier, others=others, at_gate=True, origin=asked, skip=skip)
                if got == "same":
                    entry["sure"] = True
                    log(f"{who}: team swap: team {team} is the team that is on already, so it can't help here")
            else:
                entry["sure"] = True
            return next_raid(rule)

        def rule_banner(wait):
            """v42: the game's banner at the top right after Start when the team may not go in (about 5 s): its
            rule, or None. Looks for up to `wait` seconds; ends at once when the raid's loading screen comes."""
            t_b = mono()
            while True:
                hit = raid_rule_in(lines_in(sct, rect, RULE_BANNER))
                if hit or mono() - t_b >= wait or dark_now():
                    return hit

        if not at_gate:
            # on a raid's results screen: Return (it lands in Champion City with the camera reset: no Blue Planet trip)
            lines = lost_seen(sct, rect, lines_in(sct, rect, (0.0, 0.5, 1.0, 1.0)))      # (v40: see lost_seen)
            ret = next((r for t, r in lines if logic.normalize(t) == "return"), None)
            if ret and (logic.has_phrase(lines, "retry", 0.8) or logic.has_phrase(lines, "next tier", 0.8)):
                a, b, c, d = ret
                log(f"{who}: results screen: Return (to Champion City)")
                click_at((a + c) // 2, (b + d) // 2)
                mid = {"left": rect["left"] + rect["width"] // 4, "top": rect["top"] + rect["height"] // 4,
                       "width": rect["width"] // 2, "height": rect["height"] // 2}
                t0, seen = mono(), False
                while mono() - t0 < 40:
                    gray = cv2.cvtColor(grab(sct, mid), cv2.COLOR_BGR2GRAY)
                    dark = float(gray.mean()) < 45 and float(gray.std()) < 42
                    if dark:
                        seen = True
                    elif seen and travel_button_seen(sct, rect):
                        break
                    pause(0.3)
                else:
                    log(f"!! {who}: didn't land in Champion City after Return")
                    return False
                pause(1.5)
                log(f"{who}: in Champion City (after Return), landed after {mono() - t0:.1f}s")
            else:
                TRAVEL_QUICK["on"] = True
                try:
                    if not town_travel(sct, rect, "Blue Planet", "blue", who=who):
                        return False
                    if not town_travel(sct, rect, "Champion City", "champion", who=who):
                        return False
                finally:
                    TRAVEL_QUICK["on"] = False
            if not focus(hwnd):
                return False
            mark("trips")
            # turn left until the Raids sign shows (your recording: 4 short taps). Each view: the normal read; if
            # that finds nothing, an enlarged read (small windows / low graphics: the label and "Click to warp" are
            # tiny). A "Raids" label whose "Click to warp" still can't be read: clicked anyway (twice), and a warp is
            # judged by the whole picture changing.
            warped = False
            guesses = [0]

            def try_guess():
                pt = RAIDS_GUESS["pt"]
                if not pt or guesses[0] >= 4:        # (4 tries at most: then it only turns and reads)
                    return False
                guesses[0] += 1
                log(f"{who}: a 'Raids' label is there but 'Click to warp' can't be read (small / blurry): clicking it")
                for _ in range(2):
                    before = scene_now(sct, rect)
                    click_at(*pt)
                    pause(0.15)
                    click_at(*pt)
                    pause(2.6)
                    change = scene_change(sct, rect, before)
                    if change > 50:
                        log(f"{who}: warped (the picture changed {change:.0f})")
                        return True
                    log(f"{who}: no warp yet (change {change:.0f})")
                return False

            # v25: three taps to the left before the first look (after the trip the sign always needs 2 or 3, and it
            # stays in view for many more: it can't be turned past)
            # v32 (XinRosa: "it does 3 taps, try making it hold instead equal to those 3 taps"): the Left arrow held
            # for as long as the three taps were down together (3 x 0.05 s): the same turn without the rests between
            taps = 3
            arrow_tap("left", 0.15)
            pause(0.12)
            # v33: first only around the place the sign had the last time (see raids_sign_near)
            sign_was = spot_get("raids-sign", rect) if quick_ok("raids-sign", rect) else None
            spot = quick_try(raids_sign_near, sct, rect, sign_was) if sign_was else None
            quick_sign = spot is not None
            if spot is None:
                spot = find_raids_sign(sct, rect) or find_raids_sign(sct, rect, strong=True)
            while spot is None and taps < 60:
                if try_guess():
                    warped = True
                    break
                if taps % 15 == 14 and dropped():
                    return False
                arrow_tap("left" if taps < 40 else "right", 0.05)
                taps += 1
                pause(0.18)                 # (v25: was 0.35)
                # (v25: the enlarged reading, for small windows, takes twice as long: only every third view. The sign
                #  stays in view for many taps, so it is still found there.)
                spot = find_raids_sign(sct, rect) or (find_raids_sign(sct, rect, strong=True) if taps % 3 == 0 else None)
            if spot is None and not warped:
                log(f"!! {who}: couldn't find the Raids sign (Click to warp)")
                return False
            if not warped:
                # (v33: this line used to say "(3 taps)" although the turn is one hold since v32)
                log(f"{who}: Raids sign found (" + ("at its usual place" if quick_sign else "after the turn" if taps == 3
                                                   else f"after the turn and {taps - 3} more taps") + "), warping")
                shot("city_raids_sign")
                for attempt in range(4):
                    before = scene_now(sct, rect)
                    click_quick(*spot)
                    pause(0.1)
                    click_quick(*spot)              # (twice: a click on a slow PC can get lost)
                    t_w, jumped = mono(), False
                    while mono() - t_w < 2.6:       # (v25: on the moment the picture changes; it used to wait 2.6 s)
                        pause(0.25)
                        if scene_change(sct, rect, before) > 50:
                            jumped = True
                            break
                    if jumped:
                        # v32 (XinRosa: "it should dash faster instead of standing still"): the dashes 0.3 s after the
                        # warp's loading screen is gone. If no loading screen is seen: as before (the warp takes about
                        # 1.5 s before you can move: 1.7 s after the click).
                        dark_seen = False
                        while mono() - t_w < 6.0:
                            if loading_now(sct, rect):
                                dark_seen = True
                            elif dark_seen or mono() - t_w >= 1.7:
                                break
                            pause(0.05)
                        pause(0.3)
                        if quick_ok("raids-sign", rect):
                            spot_set("raids-sign", rect, spot)      # (v33: the warp worked: looked for here first next time)
                            if quick_sign:
                                quick_fine("raids-sign", rect)
                        break                       # (the whole picture changed: warped)
                    again = find_raids_sign(sct, rect) or find_raids_sign(sct, rect, strong=True)
                    if quick_sign:                  # (v33: the old way from here on, whatever happened)
                        quick_sign = False
                        if again:                   # (the sign is still there: the click at its usual place didn't warp)
                            spot_forget(rect, "raids-sign")
                            quick_miss("raids-sign", rect, who, "the click on the Raids sign at its usual place didn't "
                                                                "warp: found the long way instead")
                    if not again:
                        break                       # (still there: the click didn't take)
                    log(f"{who}: still outside: clicking Raids again")
                    spot = again
                else:
                    log(f"!! {who}: clicking the Raids sign doesn't warp")
                    return False
            # two dashes (Q, Q) to the gate, then E once "Raids / Play" shows (a small W+D step if not)
            mark("sign and warp")
            focus(hwnd)
            play_timed(RAID_GATE_WALK)
        name = RAID_CARDS[raid]
        # v25 (XinRosa: "E spam after the dash; pressing E again with the menu open doesn't close it"): E five
        # times straight after the dashes, then one look for the raid's card. Only if it isn't there: the old way
        # (is "Raids / Play" up? a small step closer if not, then E).
        pause(0.12)
        # v33: this raid's card was read at a place in the raid menu the last time: E, then only that piece of the
        # window is read, up to five times (five E, as before). The card is clicked the moment its name is read
        # there. If it never shows there (the game put the raid elsewhere, or the menu didn't open): the place is
        # forgotten and everything goes on as before, with the look at the whole menu.
        card, quick_card = None, False
        card_was = spot_get(f"raid-card-{raid}", rect)
        card_piece = quick_try(near_region, rect, card_was, 0.15, 0.08, (0.15, 0.15, 0.85, 0.90)) if card_was else None
        if card_piece:
            for _ in range(5):
                play_timed([[0.0, "e", 0.07]])
                card = goto_find(sct, rect, [name], card_piece)
                if card:
                    quick_card = True
                    break
            if not card:
                spot_forget(rect, f"raid-card-{raid}")
        else:
            play_timed([[round(0.12 * i, 2), "e", 0.07] for i in range(5)])
        if not card:
            pause(0.15)
            card = goto_find(sct, rect, [name], (0.15, 0.15, 0.85, 0.90))
        menu_up = False
        if not card:
            card, menu_up = raid_menu_quick(sct, rect, name)    # (v40: the menu is open and the raid isn't on it?)
        if not card and not menu_up:
            for step in range(4):
                if raids_prompt(sct, rect):
                    break
                log(f"{who}: no 'Raids / Play' yet: one small step closer")
                play_timed(RAID_GATE_STEP)
                pause(0.4)
            play_timed([[round(0.14 * i, 2), "e", 0.07] for i in range(3)])
        for attempt in range(6 if not card and not menu_up else 0):
            # (v25: 3 quick looks, then E again: it used to look for 6 s before the second E)
            for _ in range(3):
                card = goto_find(sct, rect, [name], (0.15, 0.15, 0.85, 0.90))
                if card:
                    break
                pause(0.2)
            if card:
                break
            # the menu is open, but on ANOTHER raid's tier page (Wins left, Select Raid, no raid cards)? Its back
            # arrow (top left of the raid's picture) leads to the raid cards. (A guess of v24, from XinRosa's
            # screenshot of that page: placed from the "Wins left" and "Select Raid" texts.)
            page = lines_in(sct, rect, (0.05, 0.1, 0.95, 0.95))
            wl, sr = logic.has_phrase(page, "wins left", 0.8), logic.has_phrase(page, "select raid", 0.8)
            if wl and sr:
                span = (sr[1][1] + sr[1][3]) // 2 - (wl[1][1] + wl[1][3]) // 2
                if span > 80:
                    log(f"{who}: the raid menu shows another raid's tiers: back to the raid list")
                    click_at(wl[1][0] + int(0.089 * span), (wl[1][1] + wl[1][3]) // 2 + int(0.165 * span))
                    pause(1.2)
                    continue
            # v28 (XinRosa's log, Dec 6, every xx:00: "the raid menu didn't open, pressing E again" six times, 17 s,
            #  with the menu open all along: it showed today's raids, and the picked one wasn't among them). The
            #  menu is up with another raid on it at the second look: no more E, the lines below say what it is.
            if attempt >= 1 and raid_menu_up(sct, rect):
                pause(0.6)
                card = goto_find(sct, rect, [name], (0.15, 0.15, 0.85, 0.90))   # (one last look for the picked raid)
                break
            log(f"{who}: the raid menu didn't open, pressing E again")
            play_timed([[round(0.14 * i, 2), "e", 0.07] for i in range(3)])
        if not card:
            if dropped():
                return False
            # (v28: the game rotates its raids now (XinRosa, Dec 6: Curse City gone, Marines in its place). The menu
            #  counts as open when it shows any other raid, "Wins left" or "Leaves in": then the picked raid is
            #  simply not on today's list, and trying again won't help.)
            # v30 (a user's Discord alert, Dec 6 23:09: "Marines isn't in the raid menu today" with a picture in
            # which the raid menu isn't even open, and Marines WAS on that day's list. The check took a quest line
            # at the right edge ("Defeat ... Curses") for a raid card). The menu only counts as open by its own
            # words now ("Wins left" / "Refills in", see raid_menu_up), and the picked raid is looked for twice more,
            # a second apart, before it is called missing.
            # (v40: not when raid_menu_quick has done exactly that already: menu open, two more looks, still open)
            if not menu_up and not raid_menu_up(sct, rect):
                log(f"!! {who}: the raid menu never opened (not at the gate?)")
                return False
            for _ in range(0 if menu_up else 2):
                pause(1.0)
                card = goto_find(sct, rect, [name], (0.15, 0.15, 0.85, 0.90))
                if card or not raid_menu_up(sct, rect):
                    break
            if not menu_up and not card and not raid_menu_up(sct, rect):
                log(f"!! {who}: the raid menu closed again before the raids could be read")
                return False
        if not card:
            # v28 (XinRosa, Dec 6): the picked raid has rotated out: the first raid of the priority list that IS in
            # the menu is played instead (each with its own tier from Raids & Paths)
            picked, picked_name, swap = raid, raid_name, None
            for r2, t2 in others or []:
                c2 = goto_find(sct, rect, [RAID_CARDS[r2]], (0.15, 0.15, 0.85, 0.90)) if r2 in RAID_CARDS else None
                if c2:
                    swap = (r2, int(t2), c2)
                    break
            if swap:
                raid, tier, card = swap
                raid_name, name = logic.RAID_NAMES[raid], RAID_CARDS[raid]
                log(f"{who}: {picked_name} isn't in the raid menu right now (the game rotates its raids): going "
                    f"into {raid_name} Tier {tier} instead, the next one on your raid priority list (Raids & Paths)")
            else:
                RAID_GONE.update(raid=asked, t=mono())   # (v42: the raid asked for first, see queue_raid)
                rule_say(skip, None)
                log(f"!! {who}: {raid_name} isn't in the raid menu right now: the game rotates its raids, and it "
                    f"isn't one of today's" + (", and neither is any other raid of your priority list" if others
                                               else "") + ". No raids until one is back.")
            if (swap or not skip) and RAID_GONE.get("told") != (picked, raid if swap else None):
                # (v28, XinRosa: today she found out by chance, hours later. Once, with the menu in the picture,
                #  until the raid is back or the raid it plays instead changes)
                RAID_GONE["told"] = (picked, raid if swap else None)
                nxt = time.strftime("%H:%M", time.localtime(logic.next_hour()))
                threading.Thread(target=rejoin_webhook, daemon=True, args=(
                    SHARED.get("cfg") or {}, f"⚠️ {picked_name} isn't in the raid menu today",
                    f"The game rotates its raids, and **{picked_name}** isn't one of today's (see the raid menu "
                    "below).\n" + (f"Playing **{raid_name} Tier {tier}** instead: the next one on your raid "
                                    "priority list." if swap else
                                    "The macro farms gems instead and looks again at every xx:00 (next: "
                                    f"**{nxt}**)."), 0xFFB020, hwnd)).start()
            if not swap:
                return False
        elif RAID_GONE.get("told") and RAID_GONE["told"][0] == raid:
            RAID_GONE["told"] = None
            threading.Thread(target=rejoin_webhook, daemon=True, args=(
                SHARED.get("cfg") or {}, f"✅ {raid_name} is back in the raid menu",
                "Raiding again.", 0x7EE081)).start()
        mark("dash, E, raid menu read")
        shot("raid_menu")
        # v42: this raid kept the team out before, and there is no team swap left to try: when its card still
        # carries that rule, it isn't clicked through again (tier list, Select Raid, Start, banner)
        was = RAID_BLOCKED.get(raid)
        if was and was.get("sure") and team_swap_no() in (0, was.get("team")):
            if raid_rule_label(sct, rect, raid) == was["why"]:
                log(f"{who}: {raid_name} still says \"{RAID_RULES[was['why']]}\" in the raid menu, and that "
                    "kept your team out before: not tried again")
                was["t"] = mono()
                return next_raid(was["why"])
        if not quick_card:
            spot_set(f"raid-card-{raid}", rect, card)     # (v33: read only there the next time)
        click_quick(*card)
        # v33 ("it takes like a second before it starts scrolling"): the tier page is up when its green Select Raid
        # button can be read at its remembered place: the list is scrolled from that moment. The wait was a fixed
        # 0.3 s; it still ends after 0.3 s when the button isn't read (nothing is clicked here either way).
        sel_was = spot_get("select-raid", rect) if quick_ok("tier-page", rect) else None
        sel_piece = quick_try(near_region, rect, sel_was, 0.12, 0.06) if sel_was else None
        quick_page = False
        if sel_piece:
            t_page = mono()
            while mono() - t_page < 0.3:
                if goto_find(sct, rect, ["select raid"], sel_piece):
                    quick_page = True
                    break
                pause(0.03)
        else:
            pause(0.3)
        # the tier: scroll the list all the way DOWN (mouse on it), then up step by step until your tier shows,
        # then click it. (v24, XinRosa: it used to go all the way up and then down; most people raid a high tier,
        # which is near the bottom.)
        lx, ly = rect["left"] + int(0.65 * rect["width"]), rect["top"] + int(0.50 * rect["height"])
        _mouse_to(lx, ly)
        pause(0.1)
        _mouse(1, 0, MOUSEEVENTF_MOVE)
        _mouse(-1, 0, MOUSEEVENTF_MOVE)
        pause(0.05)
        def to_bottom():
            for _ in range(4):
                scroll(-10, 0.008)       # (down: to the highest tier. v25: the 40 notches in 0.3 s, was 1.8 s)
            pause(0.3)

        # v25: how many steps up from the bottom this tier needed last time is remembered: the list is scrolled
        # there in one go and read once (it used to be read after every step: 5 s in XinRosa's run). The row is
        # still found by reading, so a list that has changed (a new tier unlocked) can't make it pick a wrong one.
        memo = f"tier-steps-{raid}-{tier}"
        known = memo_get(memo, rect)
        from_bottom, ups, chosen = False, 0, None
        row_memo = f"tier-row-{raid}-{tier}"
        quick_row = False
        if isinstance(known, int) and 0 <= known <= 30:
            to_bottom()
            for _ in range(known):
                scroll(2, 0.01)
                pause(0.05)
            pause(0.25)
            from_bottom, ups = True, known
            # v33: the list scrolled the same way puts the row at the same place: only that piece is read first
            # (it must say "Tier <tier>", and nothing there may say it is locked: see tier_row_near)
            row_was = spot_get(row_memo, rect)
            row_pt = quick_try(tier_row_near, sct, rect, tier, row_was) if row_was else None
            if row_pt:
                rows, quick_row = {tier: (row_pt, False)}, True
            else:
                rows = tier_lines(sct, rect)
            if tier not in rows:         # (not where it was: from the bottom again, step by step)
                if quick_page:           # (v33: scrolled the moment the page showed, and the row isn't there: the
                    #                       scroll may have come too early for this PC. Twice in a row: switched off)
                    quick_miss("tier-page", rect, who, "the tier wasn't where the scroll should have put it: "
                                                       "scrolling to it step by step")
                to_bottom()
                ups = 0
            elif quick_page:
                quick_fine("tier-page", rect)
        else:
            rows = tier_lines(sct, rect)
            if tier not in rows:
                to_bottom()
                from_bottom = True
                rows = None
        for step in range(30):
            rows = rows if rows is not None and step == 0 else tier_lines(sct, rect)
            if rows and not quick_row:
                # v40: one reference picture of every view of the tier list, named by the tiers read in it (kept
                # once, and only in test builds / with "Save reference pictures" on): the tier numbers' shapes for
                # reading this list without the slow reader are to be cut from these.
                shot(f"tier_list_{min(rows)}_{max(rows)}")
            if tier in rows:
                if rows[tier][1]:
                    log(f"!! {who}: Tier {tier} is locked (clear the tier before it first). The game says: "
                        f"\"{TIER_LOCKS.get(tier, '?')}\". Tiers in view: {sorted(rows)}")
                    return False
                chosen = rows[tier][0]
                break
            if step % 5 == 4 and dropped():
                return False
            if step % 5 == 0:
                log(f"{who}: tiers in view: {sorted(rows) or 'none read'}, scrolling to Tier {tier}")
            _mouse_to(lx, ly)
            pause(0.05)
            scroll(2)                    # (up: lower tiers)
            ups += 1
            pause(0.2)
        if chosen is not None and from_bottom:
            memo_set(memo, rect, ups)
            if not quick_row:
                spot_set(row_memo, rect, chosen)      # (v33: read only there the next time)
        if chosen is None:
            log(f"!! {who}: couldn't find Tier {tier} in the list")
            return False
        mark("tier list")
        shot("tier_list")
        click_quick(*chosen)
        pause(0.25)

        def find_start(tries):
            for _ in range(tries):
                for text, (a, b, c, d) in lines_in(sct, rect, (0.5, 0.3, 1.0, 0.95)):
                    if logic.normalize(text) == "start":
                        return (a + c) // 2, (b + d) // 2
                pause(0.25)
            return None

        # Select Raid: at its remembered place when there is one (v25); that it worked shows in the Start button
        # coming up. If it doesn't: found by reading, as before.
        def loading_soon(wait):
            """The raid's loading screen comes up within `wait` seconds: the window's upper and lower bands go
            dark. (In XinRosa's clip, Dec 7: 15 to 18 of 255 while a raid loads, 120 and more with the party
            panel up. The line is at 40 here, wider than loading_now's: missing a raid that IS loading would
            send the way in looking for a Start button that is gone.)"""
            t_s = mono()
            while mono() - t_s < wait:
                if dark_now():
                    return True
                pause(0.05)
            return False

        def dark_now():
            """One look at those two bands (v42: taken out of loading_soon, unchanged): both dark = loading."""
            w_, h_ = rect["width"], rect["height"]
            for y0, y1 in ((0.08, 0.22), (0.72, 0.86)):
                box = {"left": rect["left"] + int(0.2 * w_), "top": rect["top"] + int(y0 * h_),
                       "width": max(8, int(0.6 * w_)), "height": max(4, int((y1 - y0) * h_))}
                band = grab(sct, box)[::3, ::3]
                if float(cv2.cvtColor(np.ascontiguousarray(band[..., :3]), cv2.COLOR_BGR2GRAY).mean()) >= 40:
                    return False
            return True

        start, sel, started, rule = None, spot_get("select-raid", rect), False, None
        st = spot_get("raid-start", rect) if sel else None
        if sel:
            click_snap(*sel)
            if st:
                # v32 (XinRosa: "faster to click Start"): Start is always at the same place in the party panel.
                # Clicked there 0.6 s after Select Raid (the panel takes half a second to show); that it took is
                # seen by the raid's loading screen. If that doesn't come: found by reading, as before.
                pause(0.6)
                shot("party_panel")
                click_snap(*st)
                started = loading_soon(2.5)
                if not started:
                    rule = rule_banner(1.0)     # (v42: nothing loads because the team may not go in?)
                    if not rule:
                        spot_forget(rect, "raid-start")
            if not started and not rule:
                if not st:
                    pause(0.3)
                start = find_start(5)
                if not start:
                    spot_forget(rect, "select-raid")
        if not start and not started and not rule:
            if not goto_click(sct, rect, "select raid", ["select raid"], quick=True):
                log(f"!! {who}: no Select Raid button")
                return False
            sel = GOTO_LAST["pt"]
            pause(0.6)
            start = find_start(10)
            if start:
                spot_set("select-raid", rect, sel)
        if not start and not started and not rule:
            log(f"!! {who}: no Start button in the party panel")
            return False
        if not started and not rule:
            shot("party_panel")
            click_quick(*start)
            spot_set("raid-start", rect, start)       # (v32: clicked straight there the next time)
            rule = rule_banner(1.5)                   # (v42: ends the moment the loading screen comes)
        mark("tier, Select Raid, Start")
        log(f"{who}: timing: " + ", ".join(f"{label} {t - marks[i][1]:.1f}s" for i, (label, t) in enumerate(marks[1:]))
            + f" (in all {marks[-1][1] - marks[0][1]:.1f}s)")
        if rule:
            return kept_out(rule)
        if skip:
            rule_say(skip, f"{raid_name} Tier {tier}")
        ENTERED.update(raid=raid_name, tier=tier, key=raid)   # (for the window: the tier, before a results screen says it)
        log(f"{who}: {raid_name} Tier {tier}: started, loading")
        brain_ = SHARED.get("brain")
        if brain_ is not None:
            brain_.raid_seen, brain_.raid_seen_at = raid, mono()   # (the raid macro plays this raid's path: it may not be the picked one)
            brain_.raid_entered = raid          # (v30: and nothing read off the screen changes that, see Brain.section)
        # wait for the raid (countdown / Raid - Stage), then T for auto attack (once: it stays on after Retry)
        # v34 (XinRosa, Dec 7 20:14: "my loading screen got stuck when loading into a raid", for longer than the 90 s
        # this waited: it gave up, did the way in again while she was standing in the raid, and clicked the Store
        # button where Travel is in a town): while the loading screen is still up at 90 s the wait goes on, for up
        # to RAID_LOAD_MOST seconds in all.
        t0, looked, told, entered, load_seen = mono(), mono(), False, False, None
        panel_read = dark_seen = started
        while True:
            waited = mono() - t0
            dark_seen = dark_seen or dark_now()
            if not panel_read and not dark_seen and waited >= RULE_PANEL_AFTER:
                # v42: no loading screen at all for a few seconds after Start, and the banner wasn't read: the party
                # panel itself says it, in red under "You" (it stays there; gone when the team is allowed: her
                # clip). Read once, enlarged; with the Fast reader in use and nothing found, once more by the
                # Standard reader. Never in a raid that loads (the loading screen was seen): nothing is added there.
                panel_read = True
                rule = raid_rule_in(lines_in(sct, rect, RULE_PANEL, up=2))
                if not rule and READER["use"] == "fast":
                    rule = raid_rule_in(lines_in(sct, rect, RULE_PANEL, up=2, exact=True))
                if rule:
                    break
            if waited >= 90:
                if waited < RAID_LOAD_MOST and still_loading(sct, rect):
                    load_seen = mono()
                    if not told:
                        told = True
                        log(f"{who}: the raid is still loading after 90s: waiting on (for up to "
                            f"{RAID_LOAD_MOST / 60:g} minutes in all)")
                elif load_seen is None or waited >= RAID_LOAD_MOST or mono() - load_seen > RAID_AFTER_LOAD:
                    break               # (no loading screen at 90 s: as before. Or: it is gone and still no raid)
            if mono() - looked > 10:
                looked = mono()
                if dropped():
                    return False
            lines = lines_in(sct, rect, (0.25, 0.0, 0.75, 0.35))
            if (logic.has_phrase(lines, "starting in", 0.8) or logic.has_phrase(lines, "raid stage", 0.8)
                    or logic.has_phrase(lines, "stage 1", 0.85)):
                entered = True
                break
            rule = raid_rule_in([ln for ln in lines if (ln[1][1] + ln[1][3]) / 2
                                 < rect["top"] + RULE_BANNER[3] * rect["height"]])
            if rule:                                # (v42: the banner, read only now)
                break
            pause(0.1)                              # (v32: was 0.5: the countdown is seen sooner)
        if rule:
            return kept_out(rule)
        if not entered:
            RAID_PENDING["t"] = mono()      # (it may still load: see raid_late and travel_fast)
            log(f"!! {who}: the raid didn't start within {mono() - t0:.0f}s")
            return False
        if told:
            log(f"{who}: the raid loaded after {mono() - t0:.0f}s")
        if RAID_BLOCKED.pop(raid, None):            # (v42: it starts with this team now)
            RULE_TOLD.pop(raid, None)
        return raid_in(sct, hwnd, rect, who)


RAID_LOAD_MOST = 300.0    # v34: the longest the way in waits for a raid whose loading screen is still showing
RAID_AFTER_LOAD = 15.0    # ...and once that loading screen is gone, the raid's countdown / top bar has this long to be read


def still_loading(sct, rect):
    """A loading screen is up right now: a stage's (loading_now: dark above and below the middle) or a trip's
    (travel_wait's measure: the middle of the window dark and plain)."""
    if loading_now(sct, rect):
        return True
    mid = {"left": rect["left"] + rect["width"] // 4, "top": rect["top"] + rect["height"] // 4,
           "width": rect["width"] // 2, "height": rect["height"] // 2}
    gray = cv2.cvtColor(grab(sct, mid), cv2.COLOR_BGR2GRAY)
    return float(gray.mean()) < 45 and float(gray.std()) < 42


def raid_running(sct, rect):
    """A raid is on the screen right now: its top bar reads "Raid - Stage 1", or the countdown is up (the same two
    readings the way in's own wait goes by)."""
    lines = lines_in(sct, rect, (0.25, 0.0, 0.75, 0.35))
    return bool(logic.has_phrase(lines, "raid stage", 0.8) or logic.has_phrase(lines, "starting in", 0.8))


def raid_in(sct, hwnd, rect, who):
    """The raid is there (the end of the way in): auto attack on with T, and the raid macro's first looks are the
    quick ones. Always True."""
    brain_ = SHARED.get("brain")
    if brain_ is not None:
        brain_.entered_at = mono()      # (v43: the macro walked in itself: stage 1 plays from the spawn, see start_stage)
    focus(hwnd)
    # v32 (XinRosa, Dec 7: "part 1 no matter what at the same time as my video"): you can move, and T works,
    # the moment the countdown banner shows. This used to wait a second, read the Auto button, press T, wait and
    # read it again before the raid macro got its first look: in her friend's clip the first key came 2.7 s
    # after GO. Now: the Auto button is read once, T if it is grey, and straight on; whether that T took is
    # looked at after part 1 (AUTO_VERIFY, in the main loop).
    on, blue = None, 0.0
    for _ in range(4):
        on, blue = auto_attack_on(sct, rect)
        if on is not None:
            break
        pause(0.25)
    if on is None:
        # v40 (divine, Dec 9: started with F7, 11 raids fine, "then when it switched to gem farm and back to raid"
        # auto attack was off and every raid after it was lost; XinRosa: "everytime it enters raid for the first
        # time it checks for auto attack if its on ... if not it shud turn it on"): whatever was read or pressed
        # here, the button is looked at again after part 1 (as it always was after the T on a grey button), and T
        # is pressed if auto attack is off. This T is pressed without knowing what the button shows.
        play_timed([[0.0, "t", 0.12]])          # (button not read: T, as before)
        log(f"{who}: in the raid, auto attack on (T) (the Auto button couldn't be read: looked at again after part 1)")
        AUTO_VERIFY.update(at=mono() + 1.0, who=who, blue=AUTO_OFF_USUAL, tries=AUTO_VERIFY_TRIES, gate=False)
    elif on:                                    # (after Geto it's already on: no T)
        log(f"{who}: auto attack is on (Auto button blue, {blue:.2f})")
        log(f"{who}: in the raid")
        # (v40: looked at again after part 1 here as well: "on" read at this moment was wrong in divine's log)
        AUTO_VERIFY.update(at=mono() + 1.0, who=who, blue=AUTO_OFF_USUAL, tries=AUTO_VERIFY_TRIES, gate=False)
    else:
        log(f"{who}: auto attack is off ({blue:.2f}): T")
        play_timed([[0.0, "t", 0.12]])
        AUTO_VERIFY.update(at=mono() + 1.0, who=who, blue=blue, tries=AUTO_VERIFY_TRIES, gate=False)
        log(f"{who}: in the raid")
    FAST_START["until"] = mono() + 20.0         # (the raid macro's first looks: the banner, read quickly)
    LAST_FULL_READ[0] = mono()                  # (...its very first one too: the whole window 2.5 s from now)
    return True


AUTORAID = {"on": False}
ENTERED = {"raid": None, "tier": None}      # the raid Auto raid went into last (cleared when the macro is turned off)


def auto_raid_test():
    """F4: enter a Curse City raid on your tier (set in Tune), then turn the raid bot on (like F7). F4 stops it."""
    AUTORAID["on"] = True
    STOP.clear()
    try:
        hwnd = foreground_roblox() or find_roblox_window()
        if hwnd is None or not focus(hwnd):
            log("!! Auto raid: can't find the Roblox window")
            return
        rect = client_rect(hwnd)
        if rect is None:
            return
        raid, tier, raid_name = raid_choice()
        log(f"Auto raid: going into {raid_name} Tier {tier} (Blue Planet > Champion City > Raids). F4 stops it.")
        ok = enter_raid(hwnd, rect, raid, tier, others=raid_fallbacks(raid))
        if ok and not ENABLED:
            log("Auto raid: turning the raid macro on (like F7)")
            F7_PRESSED.set()
        elif not ok:
            with mss.MSS() as s9:
                why = screen_disconnect(s9, client_rect(hwnd) or rect)
            cfg_ = SHARED.get("cfg") or {}
            if why and cfg_.get("rejoin_on") and cfg_.get("rejoin_link"):
                log("Auto raid: disconnected: auto rejoin takes over (it goes back into the raid)")
                REJOIN["pending"] = why
            elif why:
                log("!! Auto raid: disconnected (auto rejoin is off in Tune)")
    except Stopped:
        log("Auto raid: stopped.")
    except Exception as exc:
        log(f"!! Auto raid: {type(exc).__name__}: {exc}")
    finally:
        AUTORAID["on"] = False
        STOP.clear()


# Geto: your recorded walk from the Curse City spawn to him (getoo_v2.txt), up to where you pressed T; plus a T
# with the Q at 18.45 (auto attack on near the end of the walk; it was turned off on landing)
GETO_WALK = [[0.0, "w", 3.975], [0.281, "q", 0.129], [0.797, "q", 0.146], [1.26, "q", 0.126], [1.718, "q", 0.127],
             [2.162, "q", 0.14], [2.562, "q", 0.137], [3.077, "q", 0.129], [3.556, "q", 0.127], [4.305, "a", 3.933],
             [4.53, "q", 0.096], [4.925, "q", 0.175], [5.437, "q", 0.134], [5.873, "q", 0.147], [6.385, "q", 0.143],
             [6.864, "q", 0.135], [7.314, "q", 0.133], [7.901, "q", 0.107], [9.042, "w", 1.386], [10.478, "a", 1.073],
             [10.691, "q", 0.141], [11.228, "q", 0.129], [12.087, "s", 2.919], [12.199, "q", 0.12], [12.661, "q", 0.131],
             [13.136, "q", 0.119], [13.603, "q", 0.12], [14.058, "q", 0.137], [14.729, "q", 0.104], [15.473, "w", 0.765],
             [15.637, "q", 0.11], [16.286, "a", 1.595], [16.542, "q", 0.143], [17.079, "q", 0.154], [17.628, "q", 0.095],
             [18.341, "a", 0.302], [18.447, "q", 0.108], [18.45, "t", 0.12], [19.048, "d", 0.484]]


GETO_INFO = {"due": None, "kills": 0}   # when Geto is back (mono()), from his "Respawns in m:ss"
GETO_RESPAWN = 300                      # seconds from his death until he is back (5:00: XinRosa's server, Dec 5 2026; his own timer always wins)


def geto_soon():
    """Worth going to Geto now: he is back, or will be within your wait (Queue page) once the trip is done. Not
    known yet: True."""
    due = GETO_INFO["due"]
    wait = float((SHARED.get("cfg") or {}).get("geto_wait", 60) or 0)
    return due is None or mono() >= due - 45 - wait


def geto_due():
    """Geto is back, or will be by the time the trip to him is done (about 45 s), going by his "Respawns in" timer.
    Not known yet (never been to him): True, so the first trip finds out."""
    due = GETO_INFO["due"]
    return due is None or mono() >= due - 45


def geto_webhook(hwnd, text):
    """Geto's rewards to your Discord webhook, with a screenshot of the rewards window (if screenshots are on)."""
    cfg = SHARED.get("cfg") or {}
    url = cfg.get("webhook_url", "")
    if not webhook_ok(url):
        return
    brain = SHARED.get("brain")
    session = brain.session if brain is not None else {}
    wins, losses, pct, _, _ = wl_text(session)
    secs = int(session_seconds())
    when = (f"{secs // 3600}h {secs % 3600 // 60:02d}m" if secs >= 3600 else f"{secs // 60}m {secs % 60:02d}s")
    nxt = GETO_INFO.get("next")
    rows = [f"Geto farm finished" + (f", back to **{nxt}**." if nxt else "."), "",
            f"👹 Geto done: **{GETO_INFO['kills']}**",
            f"🕐 Session: **{when}**",
            f"✅ **{wins}** W · ❌ **{losses}** L · 🏁 **{int(wins) + int(losses)}** raids"] + \
           ([gems_row()] if gems_row() else []) + [f"-# {text}"]
    embed = {"title": "✅ Geto defeated", "color": 0x7EE081, "description": "\n".join(rows),
             "footer": {"text": "Champions Raid Macro - by XinRosa"},
             "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    image = webhook_shot(hwnd) if cfg.get("webhook_shot", True) else None
    if image is not None:
        embed["image"] = {"url": "attachment://raid.jpg"}
    webhook_post(url, {"embeds": [embed]}, image)


def respawn_left(sct, rect):
    """Seconds until Geto is back, from "Respawns in 4:49" (over him, or on the rewards window), or None."""
    for text, _ in lines_in(sct, rect, (0.0, 0.0, 1.0, 0.75)):
        m = re.search(r"respawn\w*\s*in\W*([0-9]{1,2})\s*[:.;]\s*([0-9]{2})", text, re.I)
        if m:
            return int(m.group(1)) * 60 + int(m.group(2))
    return None


def geto_dead(sct, rect):
    """He's dead: "Respawns in m:ss" over him, or his bar at 0."""
    lines = lines_in(sct, rect, (0.0, 0.0, 1.0, 0.75))
    if logic.has_phrase(lines, "respawns in", 0.8):
        return True
    bar = geto_bar(sct, rect)
    return bool(bar and bar[0] == 0)


def chest_prompt(sct, rect):
    """The chest's "E  Chest  Open" prompt: True if it shows."""
    lines = lines_in(sct, rect, (0.05, 0.25, 0.95, 0.9))
    return any(logic.normalize(t) == "open" for t, _ in lines) or bool(logic.has_phrase(lines, "chest open", 0.8))


AUTO_BLUE = 0.085     # how blue the Auto button must be to count as on (see auto_attack_on)
AUTO_TOO_BLUE = 0.5   # v40: more blue than this above the word "Auto" isn't the button (see auto_attack_on)


# v40 (Gosey's son's logs, Dec 9: on his PC the one Standard read that finds the word "Auto" takes 5 to 26 s at
# every start of a raid; XinRosa: fine "as long it doesnt affect speed of everyone and only benefit the slow pcs").
# The word's place is remembered per PC and window size (spots.json), with a small picture of its white letters.
# From then on the check first looks whether those letters are still exactly there (a few pixels compared, no
# reading); if so, the blue is measured above the SAME box the reader gave, so the numbers mean what they always
# meant. Anything else (the letters aren't there: another number of units moves the button; a bright effect over
# them) and the word is read as before, and remembered again. Nobody gets slower: the look costs a millisecond.
AUTO_MEMO = "auto-word"
AUTO_LETTERS = (20, 235)       # the word's letters are pure white: saturation under, brightness over
AUTO_CLEAN = (0.06, 0.30)      # share of white in the word's box when only the letters are white (measured: 0.13)
AUTO_THERE = (0.9, 0.5)        # at least this much of the remembered letters white; at most this much white away from them
AUTO_WORD = {"told": False}


def auto_letters(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return (hsv[..., 2] > AUTO_LETTERS[1]) & (hsv[..., 1] < AUTO_LETTERS[0])


def auto_word_keep(sct, rect, hit):
    """The word "Auto" was just read at `hit` (screen points): its place and its letters are remembered, if the
    picture of it is a clean one (nothing bright behind the letters)."""
    try:
        a, b, c, d = (int(v) for v in hit)
        if c - a < 8 or d - b < 6 or c - a > 200 or d - b > 80:
            return
        mask = auto_letters(grab(sct, {"left": a, "top": b, "width": c - a, "height": d - b}))
        if mask.shape != (d - b, c - a) or not AUTO_CLEAN[0] <= float(mask.mean()) <= AUTO_CLEAN[1]:
            return
        memo_set(AUTO_MEMO, rect, {"at": [a - rect["left"], b - rect["top"], c - rect["left"], d - rect["top"]],
                                   "bits": base64.b64encode(np.packbits(mask).tobytes()).decode("ascii")})
        if not AUTO_WORD["told"]:
            AUTO_WORD["told"] = True
            log("(the Auto button's place is remembered for this PC: it is checked without reading from now on)")
    except Stopped:
        raise
    except Exception:
        pass


def auto_word_quick(sct, rect):
    """The remembered box of the word "Auto" (screen points) when its letters are still exactly there, else None
    (nothing remembered for this window size, or the word isn't there: it is read then)."""
    try:
        memo = memo_get(AUTO_MEMO, rect)
        if not isinstance(memo, dict):
            return None
        a, b, c, d = (int(v) for v in memo["at"])
        w, h = c - a, d - b
        if not (0 <= a < c <= rect["width"] and 0 <= b < d <= rect["height"]) or w > 200 or h > 80:
            return None
        raw = np.frombuffer(base64.b64decode(memo["bits"]), np.uint8)
        if raw.size * 8 < w * h:
            return None
        letters = np.unpackbits(raw)[:w * h].reshape(h, w).astype(bool)
        n = int(letters.sum())
        if not AUTO_CLEAN[0] * w * h <= n <= AUTO_CLEAN[1] * w * h:
            return None
        now = auto_letters(grab(sct, {"left": rect["left"] + a, "top": rect["top"] + b, "width": w, "height": h}))
        if now.shape != letters.shape:
            return None
        if float((now & letters).sum()) / n < AUTO_THERE[0]:
            return None                                       # (the letters aren't there)
        away = ~(cv2.dilate(letters.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2) > 0)
        if away.any() and float(now[away].mean()) > AUTO_THERE[1]:
            return None                                       # (white all over: a flash, a bright effect)
        return rect["left"] + a, rect["top"] + b, rect["left"] + c, rect["top"] + d
    except Stopped:
        raise
    except Exception:
        return None


def auto_attack_on(sct, rect):
    """The round Auto button (bottom right, next to your units, "Auto" under it): True = on (blue), False = off
    (grey), None = not found. Returns (state, how blue) for the log."""
    # (v38: by the Standard reader whatever reader is in use: the Fast one mostly doesn't read the small word "Auto"
    #  ("can't see the Auto button", XinRosa's log, Dec 9 01:09), and where it does its box for the word is another,
    #  so the blue it measures above it is another (0.42 where this check knows 0.11 to 0.29 as "on"))
    hit = auto_word_quick(sct, rect)        # (v40: the word is still where it was read the last time: no reading)
    if hit is None:
        lines = lines_in(sct, rect, (0.55, 0.78, 0.97, 1.0), exact=True)
        hit = next((r for t, r in lines if logic.normalize(t) == "auto"), None)
        if not hit:
            return None, 0.0
        auto_word_keep(sct, rect, hit)
    a, b, c, d = hit
    th = max(8, d - b)
    size = int(th * 4.5)                         # (the button above the word: about 4-5 times the word's height)
    box = {"left": (a + c) // 2 - size // 2, "top": b - size + int(size * 0.25),   # (lower 3/4: not the T badge)
           "width": size, "height": int(size * 0.75)}
    hsv = cv2.cvtColor(grab(sct, box), cv2.COLOR_BGR2HSV)
    blue = float((cv2.inRange(hsv, (85, 110, 110), (115, 255, 255)) > 0).mean())
    # (off reads 0.02 to 0.04; on reads 0.14 to 0.29 depending on the PC. The line used to be at 0.14: on muradlego's
    #  PC "on" is exactly 0.14, so it was taken for off, T was pressed again and that switched it off for the raid)
    if blue > AUTO_TOO_BLUE:
        # v40 (divine's log, Dec 9 03:00:35: "auto attack is on (Auto button blue, 0.64)" as his raid came up after the
        # gem farm; it was off, as at every one of his other entries (0.02). Nothing was pressed, area 1 was never
        # cleared, and that raid and every Retry after it were lost). The switched-on button reads 0.11 to 0.29:
        # this much blue above the word isn't the button (something blue is there instead): not read.
        return None, blue
    return blue > AUTO_BLUE, blue


AUTO_UNSURE = (0.05, 0.11)    # v32: a reading between "off" (0.02 to 0.04) and "on" (0.11 and up, in a 1280x720 window)


def auto_attack_sure(sct, rect):
    """auto_attack_on, and when the reading falls between off and on it is taken twice more, 0.2 s apart, and the
    middle one of the three counts. (XinRosa's test, Dec 7 06:23: the check after part 1, in the middle of the
    fight, read 0.08 with the button on: T was pressed, which switched it off, and T again a second later. In her
    whole log off is 0.02 to 0.04 and on in the 1280x720 window is 0.11 to 0.16.)"""
    on, blue = auto_attack_on(sct, rect)
    if on is None or not AUTO_UNSURE[0] <= blue < AUTO_UNSURE[1]:
        return on, blue
    got = [blue]
    for _ in range(2):
        pause(0.2)
        again, blue2 = auto_attack_on(sct, rect)
        if again is not None:
            got.append(blue2)
    blue = sorted(got)[len(got) // 2]
    return blue > AUTO_BLUE, blue


AUTO_ROSE = 0.03      # v34: the Auto button got at least this much bluer since the reading before T (see set_auto_attack)


def set_auto_attack(sct, rect, want, who, was=None):
    """Press T until the Auto button shows what you want (2 tries). True when it does.
    was (v34, only given by the check after part 1): how blue the button read on the way in, just before T was
    pressed there. XinRosa's log, Dec 7: in Fire Clan (17:00, 17:03, 17:32) and once in Ant Hive (06:23) the button,
    switched on by that T, read 0.08 in stage 1: just under the line (0.085), three readings in a row. It was taken
    for off, T switched it off, and a second T a second later switched it on again ("still off after T (0.08)"
    twice: 0.08 is what on reads there). Off read 0.01 to 0.03 in all 26 of that day's readings. So: a reading
    between off and on that is clearly bluer than the one before T means that T took: nothing is pressed.
    v40: the same rule after a T pressed here (the reading taken just before it is the one to compare with). On a
    PC where "on" reads 0.08, this function's own T switched auto attack on, the next reading (0.08) was taken for
    off, and its second T switched it off again."""
    before = was
    for n in range(2):
        on, blue = auto_attack_sure(sct, rect)
        if on is not None and want_shot("auto_button_on" if on else "auto_button_off"):   # (v37: reference pictures)
            try:
                keep_shot("auto_button_on" if on else "auto_button_off", grab(sct, rect))
            except Exception:
                pass
        if on is None:
            log(f"!! {who}: can't see the Auto button (bottom right)")
            return False
        if (want and not on and before is not None and AUTO_UNSURE[0] <= blue < AUTO_UNSURE[1]
                and blue - before >= AUTO_ROSE):
            log(f"{who}: auto attack is on (Auto button {blue:.2f}; it was {before:.2f} before T"
                f"{' on the way in' if n == 0 else ''}: that T switched it on)")
            return True
        if on == want:
            log(f"{who}: auto attack is {'on' if on else 'off'} (Auto button {'blue' if on else 'grey'}, "
                f"{blue:.2f})")
            return True
        log(f"{who}: auto attack is {'on' if on else 'off'} ({blue:.2f}): T")
        play_timed([[0.0, "t", 0.12]])
        pause(0.8)
        before = blue                   # (what the button read before this T)
    on, blue = auto_attack_sure(sct, rect)
    if (want and on is False and before is not None and AUTO_UNSURE[0] <= blue < AUTO_UNSURE[1]
            and blue - before >= AUTO_ROSE):
        log(f"{who}: auto attack is on (Auto button {blue:.2f}; it was {before:.2f} before T: that T switched it on)")
        return True
    if on != want:
        log(f"!! {who}: auto attack still {'on' if on else 'off'} after T ({blue:.2f})")
    return on == want


# v41 (Pulse's and damwyd's logs, Dec 8-9: "no health bar yet" on every visit to Geto, on both PCs; one visit was
# given up while the screen said "In combat | 348DPS"). His bar was only known by reading its name and its numbers.
# It is also known by its look now, in the 1280x720 window, where it always sits at the same place: a long bar under
# the top of the window, light blue where he has health left and dark blue where he doesn't, with its yellow
# numbers in the middle. XinRosa's two pictures of it (Dec 10: nearly full, and at 0): the bar's colours cover 90%
# and 94% of that strip and there are 256 and 181 yellow pixels where the numbers stand; on the 120 other pictures
# kept so far the strip is covered 53% at most with no yellow, or has yellow with 19% covered. How much of the bar
# is light gives his health as a share (hers: 100% and 0%).
GETO_BAR_ROWS = (86, 93)        # the health bar's rows and columns in the 1280x720 window
GETO_BAR_COLS = (410, 872)
GETO_BAR_MID = (590, 700)       # ...the numbers stand over this part of it
GETO_NUM_BOX = (560, 78, 720, 100)
GETO_BAR_COVER = 0.75           # this much of the strip has the bar's two colours
GETO_BAR_YELLOW = 60            # this many yellow pixels where the numbers are
GETO_BAR_TOLD = {"pic": False}


def geto_bar_look(img):
    """Geto's health bar by its look: the share of health left (0.0 to 1.0), or None when no such bar is there (or
    this isn't the 1280x720 window)."""
    try:
        if img is None or (img.shape[1], img.shape[0]) != FIXED_SIZE:
            return None
        (y0, y1), (x0, x1) = GETO_BAR_ROWS, GETO_BAR_COLS
        sub = img[y0:y1, x0:x1, :3].astype(np.int16)
        b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
        light = (b > 200) & (g > 140) & (r > 80) & (b - r > 60)
        dark = (b > 60) & (b < 115) & (g > 25) & (g < 60) & (r > 15) & (r < 45)
        keep = np.ones(x1 - x0, bool)
        keep[GETO_BAR_MID[0] - x0:GETO_BAR_MID[1] - x0] = False
        bar = (light | dark)[:, keep]
        if float(bar.mean()) < GETO_BAR_COVER:
            return None
        nx0, ny0, nx1, ny1 = GETO_NUM_BOX
        box = img[ny0:ny1, nx0:nx1, :3].astype(np.int16)
        yellow = int(((box[..., 2] > 225) & (box[..., 1] > 140) & (box[..., 1] < 235) & (box[..., 0] < 90)).sum())
        if yellow < GETO_BAR_YELLOW:
            return None
        return float(light[:, keep].sum()) / max(1, int(bar.sum()))
    except Exception:
        return None


def geto_bar(sct, rect):
    """Geto's health bar at the top ("Spirit User", 48,513/48,513): (hp, max) or None. Read as text; where that
    gives nothing, by its look (v41, see geto_bar_look): then as (percent, 100)."""
    got = geto_bar_text(sct, rect)
    if got is not None:
        return got
    try:
        share = geto_bar_look(grab(sct, rect))
    except Stopped:
        raise
    except Exception:
        share = None
    if share is None:
        return None
    if not GETO_BAR_TOLD["pic"]:
        GETO_BAR_TOLD["pic"] = True
        log("(Geto: his health bar is there but its name or numbers couldn't be read: it is told by its look, his "
            "health as a share of the bar)")
    return (0 if share < 0.02 else max(1, int(round(share * 100)))), 100


def geto_bar_text(sct, rect):
    lines = lines_in(sct, rect, (0.2, 0.0, 0.8, 0.2))
    if not logic.has_phrase(lines, "spirit user", 0.8):
        return None
    for text, _ in lines:
        m = re.search(r"([0-9][0-9,.]*)\s*/\s*([0-9][0-9,.]*)", text)
        if m:
            hp, top = (int(re.sub(r"[^0-9]", "", g) or 0) for g in m.groups())
            if top > 0:
                if want_shot("geto_fight"):                 # (v37: a reference picture of the Geto fight)
                    try:
                        keep_shot("geto_fight", grab(sct, rect))
                    except Exception:
                        pass
                return hp, top
    return None


def rewards_continue(sct, rect):
    """The rewards window (Gold, Cursed Fruit, ... "Click to continue..."): the point to click, or None."""
    lines = lines_in(sct, rect, (0.1, 0.3, 0.9, 1.0))
    hit = logic.has_phrase(lines, "click to continue", 0.8)
    if not hit:
        return None
    a, b, c, d = hit[1]
    return (a + c) // 2, (b + d) // 2


# Geto's chest sometimes lands out of reach: XinRosa's own wiggle (A, D, S, W... with E pressed all the way through),
# then S for 1 s and D for 2 s (her addition), E still going: 15 s. Played once if the rewards haven't come 4 s
# after his death. Recorded Dec 4 (keys only, no mouse).
GETO_SEARCH = [
    [0, "a", 1.004], [0.074, "e", 0.079], [0.227, "e", 0.067], [0.39, "e", 0.077], [0.547, "e", 0.064],
    [0.668, "e", 0.077], [0.799, "e", 0.095], [1.128, "d", 1.235], [1.249, "e", 0.097], [1.425, "e", 0.089],
    [1.58, "e", 0.087], [1.729, "e", 0.098], [1.896, "e", 0.101], [2.075, "e", 0.082], [2.222, "e", 0.098],
    [4.07, "s", 0.513], [4.158, "e", 0.101], [4.316, "e", 0.085], [4.473, "e", 0.069], [5.019, "w", 0.53],
    [5.15, "e", 0.106], [5.313, "e", 0.084], [5.827, "a", 0.331], [6.265, "e", 0.748], [6.332, "w", 0.127],
    [6.52, "w", 0.095], [6.674, "w", 0.076], [6.815, "w", 0.125], [7.195, "e", 0.078], [7.338, "e", 0.069],
    [7.477, "e", 0.074], [7.558, "s", 0.913], [7.627, "e", 0.068], [7.763, "e", 0.076], [7.905, "e", 0.08],
    [8.046, "e", 0.086], [8.185, "e", 0.095], [8.608, "d", 0.615], [8.652, "e", 0.097], [8.829, "e", 0.08],
    [8.975, "e", 0.075], [9.096, "e", 0.081], [9.279, "w", 0.826], [9.343, "e", 0.08], [9.483, "e", 0.077],
    [9.624, "e", 0.083], [9.77, "e", 0.084], [9.915, "e", 0.082], [9.974, "a", 0.898], [10.088, "e", 0.109],
    [10.271, "e", 0.078], [10.425, "e", 0.072], [10.575, "e", 0.145], [10.793, "s", 0.396], [10.879, "e", 0.109],
    [11.025, "e", 0.093], [11.1, "a", 0.617], [11.233, "e", 0.082], [11.403, "e", 0.085], [11.49, "w", 0.55],
    [11.586, "e", 0.111], [11.747, "e", 0.116], [11.951, "e", 0.092], [12.14, "s", 1], [12.19, "e", 0.08],
    [12.34, "e", 0.08], [12.49, "e", 0.08], [12.64, "e", 0.08], [12.79, "e", 0.08], [12.94, "e", 0.08],
    [13.09, "e", 0.08], [13.19, "d", 2], [13.24, "e", 0.08], [13.39, "e", 0.08], [13.54, "e", 0.08],
    [13.69, "e", 0.08], [13.84, "e", 0.08], [13.99, "e", 0.08], [14.14, "e", 0.08], [14.29, "e", 0.08],
    [14.44, "e", 0.08], [14.59, "e", 0.08], [14.74, "e", 0.08], [14.89, "e", 0.08], [15.04, "e", 0.08]]


GETO_TRIES = 3          # walks to Geto in one trip: a walk that ends away from him is done again (see geto_run)
GETO_NO_SIGN = 30       # seconds after the walk with no health bar, no timer and no rewards = not at his spot
GETO_LAST_WAIT = 90     # the same on the last walk: then the trip is given up


def geto_wait_for(sct, hwnd, rect, who, give_up_at, last):
    """After the walk: wait for Geto. (his bar, just_died) when the fight or the claiming can start; "later" / False
    as geto_run returns them; "again" = nothing of him at all (no health bar, no timer, no rewards) GETO_NO_SIGN
    seconds after the walk: this isn't his spot, the walk has to be done again (never on the last walk)."""
    t0, told = mono(), 0.0
    wait_max = float((SHARED.get("cfg") or {}).get("geto_wait", 60) or 0)
    just_died = None          # (he died a moment ago, e.g. killed on the way in: still claim his chest)
    woke = False
    sign = False              # (his timer or his bar was read at least once: this is his spot)
    while True:
        session_gems_look(sct, rect)
        bar = geto_bar(sct, rect)
        if bar and bar[0] > 0:
            break
        if bar:
            sign = True
        if not woke and mono() - t0 > 6 and respawn_left(sct, rect) is None and not rewards_continue(sct, rect):
            # v26 (XinRosa's 8-hour log: 26 of 81 trips ended "no health bar after 5.5 min", every one of them a
            # trip that got there AFTER he was back): he stands there alive but idle, your champions don't touch
            # him with auto attack off, so his health bar never shows and neither does his timer. Auto attack on
            # now: they start the fight. (If he isn't there at all it does no harm.)
            woke = True
            log(f"{who}: no health bar and no timer after 6s: auto attack on, in case he is standing there")
            focus(hwnd)
            set_auto_attack(sct, rect, True, who)
        if rewards_continue(sct, rect):
            just_died = 0
            break
        left = respawn_left(sct, rect)
        if left is not None:
            sign = True
            GETO_INFO["due"] = mono() + left
            if left >= GETO_RESPAWN - 160:      # (died in the last ~2.5 min: his chest / rewards are still ours)
                just_died = GETO_RESPAWN - left
                log(f"{who}: he just died (back in {left // 60}:{left % 60:02d}): claiming his chest")
                break
            if left > wait_max:
                log(f"{who}: he's dead, back in {left // 60}:{left % 60:02d} (more than your {wait_max:.0f}s "
                    f"wait): not waiting")
                return "later"
            if mono() - told > 20:
                told = mono()
                log(f"{who}: he's back in {left // 60}:{left % 60:02d}: waiting")
        if give_up_at and time.time() >= give_up_at:
            # v28 (XinRosa's log, Dec 6: a gem step "until xx:00" left for Geto at 06:58, he never showed, and
            # it stood there until 07:04: the hour's raids started 5 minutes late). give_up_at = that xx:00:
            # while he hasn't shown (no fight going on), the wait ends there.
            log(f"{who}: it is {time.strftime('%H:%M')} and he hasn't shown: not waiting any longer (the raid "
                "wins are back)")
            return "later"
        if not sign and mono() - t0 > (GETO_LAST_WAIT if last else GETO_NO_SIGN):
            seen = [t.strip()[:22] for t, _r in lines_in(sct, rect, (0.0, 0.0, 1.0, 1.0)) if t.strip()][:14]
            seen = "What it could read on the screen: " + (" | ".join(seen) if seen else "nothing")
            if not last:
                log(f"{who}: no health bar and no timer {GETO_NO_SIGN}s after the walk: this isn't his spot (the "
                    f"walk ended somewhere else). A fresh landing and the walk again. {seen}")
                return "again"
            log(f"!! {who}: nothing of him after {GETO_TRIES} walks (not there?): leaving it for this time. {seen}")
            return False
        if mono() - t0 > 330:
            seen = [t.strip()[:22] for t, _r in lines_in(sct, rect, (0.0, 0.0, 1.0, 1.0)) if t.strip()][:14]
            log(f"!! {who}: no health bar after 5.5 min (not there, or already dead?). What it could read on "
                "the screen: " + (" | ".join(seen) if seen else "nothing"))
            return False
        if mono() - told > 30:
            told = mono()
            log(f"{who}: no health bar yet" + (f" ({bar[0]}/{bar[1]:,})" if bar else ""))
        pause(1.0)
    return bar, just_died


def geto_run(hwnd, rect, who="Geto", in_champion=False, give_up_at=None):
    """Champion City > Curse City, auto attack off, your walk, T when his health bar shows, the step to the chest
    (only while he's alive), wait for him to die, E, then wait for the rewards (up to 2 min: you also get them by
    yourself after a while) and click "Click to continue". True when the rewards were claimed."""
    with mss.MSS() as sct:
        # (Champion City first: it resets the camera for the walk. Skipped when the raid's Return just put us
        # there: that is the same spot with the same camera.)
        # v28 (XinRosa's log, Dec 5-6: 46 of 146 trips ended "no health bar after 5.5 min", and he was alive and
        # well at the next visit: the walk had ended somewhere else, out of his reach. In every trip that did get to
        # him, his timer or his health bar showed within 22 s of the walk's end). So: nothing of him GETO_NO_SIGN
        # seconds after the walk = not at his spot: a fresh landing (through Champion City) and the walk again,
        # GETO_TRIES walks at most, instead of standing there for 5.5 minutes.
        attempt = 0
        while True:
            attempt += 1
            if attempt == 1 and in_champion:
                log(f"{who}: already in Champion City (after Return): straight to Curse City")
            elif not town_travel(sct, rect, "Champion City", "champion", who=who):
                return False
            if not town_travel(sct, rect, "Curse City", "curse", who=who):
                return False
            if not focus(hwnd):
                log(f"!! {who}: couldn't bring Roblox to the front")
                return False
            for _ in range(4):
                # (v28, her log: "can't see the Auto button" on 43 of 146 landings, the quick ones: the game's
                #  buttons were still fading in, so auto attack stayed on for the walk. Up to 1.2 s for it to show.)
                if auto_attack_on(sct, rect)[0] is not None:
                    break
                pause(0.3)
            set_auto_attack(sct, rect, False, who)      # (off for the walk: no stopping to fight on the way)
            log(f"{who}: walking to Geto (your recording, 20s)"
                + (f": walk {attempt} of {GETO_TRIES}" if attempt > 1 else ""))
            play_timed(GETO_WALK)
            log(f"{who}: walk done: waiting for his health bar")
            got = geto_wait_for(sct, hwnd, rect, who, give_up_at, last=attempt >= GETO_TRIES)
            if got != "again":
                break
        if not isinstance(got, tuple):
            return got                # ("later" or False: the log has said why)
        bar, just_died = got
        t1 = mono()

        def over():
            return geto_dead(sct, rect) or rewards_continue(sct, rect) is not None

        dead = just_died is not None
        if not dead:
            log(f"{who}: his health bar is up ({bar[0]:,}/{bar[1]:,}): checking auto attack is on")
            focus(hwnd)
            set_auto_attack(sct, rect, True, who)
            t1 = mono()
            # your step to the chest (S, D) comes 5.5s after T, as recorded: only if he's still alive by then
            while mono() - t1 < 5.5:
                if over():
                    dead = True
                    break
                pause(0.4)
        if not dead:
            log(f"{who}: the step to the chest (E, S, E, D, E E E)")
            focus(hwnd)
            play_timed([[0.0, "e", 0.08], [0.15, "s", 0.362], [0.6, "e", 0.08], [0.8, "d", 0.306],
                        [1.25, "e", 0.08], [1.45, "e", 0.08], [1.65, "e", 0.08]])
            told1 = mono()
            while not over():
                if mono() - t1 > 180:
                    log(f"!! {who}: still alive after 3 min: giving up")
                    return False
                if mono() - told1 > 30:
                    told1 = mono()
                    b2 = geto_bar(sct, rect)
                    log(f"{who}: still fighting" + ((f" (about {b2[0]}% of his health left)" if b2[1] == 100
                                                     else f" ({b2[0]:,}/{b2[1]:,})") if b2 else ""))
                pause(0.7)              # (v34: no gem reading during the fight: before it, while waiting for him, and
                #                          after it by whatever runs next: the gem farm, a raid's stage 1, the next wait)
        if just_died is None:
            log(f"{who}: dead after {mono() - t1:.0f}s: E, then waiting for the rewards")
            GETO_INFO["due"] = mono() + GETO_RESPAWN      # (the "Respawns in" timer below is more exact)
            timer_read = False
        else:
            timer_read = just_died > 0
        # the rewards come by themselves up to ~2 min after he dies: wait that long (from his death)
        claim_for = 180 - (just_died or 0)
        # E a few times anyway, E whenever the chest's "E Open" shows; the rewards come by themselves too
        # (1-120s after he dies when you're not at the chest): wait for them, then Click to continue
        t2, last_e = mono(), 0.0
        pressed = 0
        searched = False
        while mono() - t2 < max(20, claim_for):
            if not timer_read:
                left = respawn_left(sct, rect)
                if left is not None:
                    GETO_INFO["due"] = mono() + left
                    timer_read = True
            spot = rewards_continue(sct, rect)
            if spot:
                log(f"{who}: rewards after {mono() - t2:.0f}s: Click to continue")
                GETO_INFO["kills"] += 1
                try:
                    geto_webhook(hwnd, f"🎁 Rewards claimed ({mono() - t2:.0f}s after he died)")
                except Exception as exc:
                    log(f"!! Webhook (Geto): {type(exc).__name__}: {exc}")
                for _ in range(3):
                    click_at(*spot)
                    pause(1.2)
                    spot = rewards_continue(sct, rect)
                    if not spot:
                        break
                log(f"{who}: rewards claimed")
                return True
            if pressed < 3 and mono() - last_e > 1.5 or chest_prompt(sct, rect):
                focus(hwnd)
                play_timed([[i * 0.15, "e", 0.08] for i in range(4)])
                pressed += 1
                last_e = mono()
            elif not searched and mono() - t2 > 4.0:
                # no rewards 4 s after his death: the chest is out of reach. Walk around pressing E (once);
                # if that doesn't reach it either, the rewards still come by themselves and the wait goes on.
                searched = True
                log(f"{who}: no rewards after 4s (the chest is out of reach?): walking around it, pressing E")
                focus(hwnd)
                play_timed(GETO_SEARCH)
                last_e = mono()
            pause(0.6)
        log(f"!! {who}: no rewards window ({mono() - t2:.0f}s after he died)")
        return False


def geto_test():
    """F5: geto_run on its own (test)."""
    GETO["on"] = True
    STOP.clear()
    try:
        hwnd = foreground_roblox() or find_roblox_window()
        if hwnd is None or not focus(hwnd):
            log("!! Geto: can't find the Roblox window")
            return
        rect = client_rect(hwnd)
        if rect is None:
            return
        log("Geto: Champion City > Curse City, then your walk to Geto. F5 stops it.")
        geto_run(hwnd, rect)
        log("Geto: done")
    except Stopped:
        log("Geto: stopped.")
    except Exception as exc:
        log(f"!! Geto: {type(exc).__name__}: {exc}")
    finally:
        GETO["on"] = False
        STOP.clear()


# --- the queue (F5): Geto, raids and the gem farm in the order you set in Tune, round and round ---------------

QUEUE = {"on": False, "stop": False}
# (v23: the first queue is Geto, the hour's raids, then the gem farm until the raids are back)
DEFAULT_QUEUE = [{"type": "geto"}, {"type": "raid", "until": "wins"}, {"type": "gem", "until": "hour"}]
# Auto raid (F4): the hour's 15 raids, then the gem farm until xx:00, and again. The queue's loop runs these two
# steps (QUEUE["auto"] is on meanwhile; your own queue on the Queue page stays as it is).
AUTO_RAID_LOOP = [{"type": "raid", "until": "wins"}, {"type": "gem", "until": "hour"}]


def queue_list(cfg):
    q = cfg.get("queue")              # (never set: the first queue. An empty list is yours: no steps yet)
    return q if isinstance(q, list) else DEFAULT_QUEUE


def step_name(step):
    t = step.get("type")
    if t == "geto":
        return "Geto"
    if t == "gem":
        if step.get("until") == "hour":
            return "Gem farm: until xx:00 (the raid wins are back)"
        if step.get("until") == "free":
            return "Gem farm: until the queue has something to do"
        if "minutes" in step:
            return f"Gem farm: {int(step['minutes'])} min" if float(step["minutes"] or 0) > 0 else "Gem farm: non-stop"
        return f"Gem farm: {GEM_KILLS_MINUTES} min"     # (an old "N kills" step: there are no camps to count any more)
    until = step.get("until", "geto")
    if until == "wins":
        return f"Raid at xx:00: until the hour's {logic.RAID_WINS} wins are used"
    if until == "raids":
        return f"Raid: {int(step.get('n', 1) or 1)} raid(s)"
    if until == "minutes":
        return f"Raid: {int(step.get('n', 10) or 10)} min (finishes the raid it's in)"
    return "Raid: until Geto is back (finishes the raid it's in)"


GEM_KILLS_MINUTES = 15     # what a saved "Gem farm: N kills" step runs for now (kills were counted at the street's camps)


def qwait(seconds):
    """A pause the queue's stop cuts short (the raid bot / gem farm use STOP themselves while they run)."""
    end = mono() + seconds
    while mono() < end:
        if QUEUE["stop"]:
            raise Stopped()
        time.sleep(0.1)


def bot_mode(want_raid=None, want_farm=None):
    """Turn the raid bot / gem farm on or off like F7 / F6 would (the main loop does it), and wait for it."""
    for want, event, now in ((want_raid, F7_PRESSED, lambda: ENABLED), (want_farm, FARM_PRESSED, lambda: FARMING)):
        if want is None or now() == want:
            continue
        event.set()
        t0 = mono()
        while now() != want and mono() - t0 < 6:
            qwait(0.1)


def leave_results(sct, rect, who="Queue"):
    """On a raid's results screen: Return (to Champion City, a public server). True if it went back (or there
    was no results screen)."""
    lines = lost_seen(sct, rect, lines_in(sct, rect, (0.0, 0.5, 1.0, 1.0)))      # (v40: see lost_seen)
    ret = next((r for t, r in lines if logic.normalize(t) == "return"), None)
    if not ret:
        return True
    a, b, c, d = ret
    log(f"{who}: results screen: Return (to Champion City)")
    click_at((a + c) // 2, (b + d) // 2)
    mid = {"left": rect["left"] + rect["width"] // 4, "top": rect["top"] + rect["height"] // 4,
           "width": rect["width"] // 2, "height": rect["height"] // 2}
    t0, seen = mono(), False
    while mono() - t0 < 40:
        gray = cv2.cvtColor(grab(sct, mid), cv2.COLOR_BGR2GRAY)
        if float(gray.mean()) < 45 and float(gray.std()) < 42:
            seen = True
        elif seen and travel_button_seen(sct, rect):
            pause(2.5)                    # (just landed: the game takes a moment before its buttons answer)
            return "landed"               # (truthy; tells the caller we are in Champion City right now)
        pause(0.3)
    log(f"!! {who}: didn't land in Champion City after Return")
    return False


def queue_rejoin(reason, planned):
    """Ask the main loop to rejoin your server (Auto rejoin's way) and wait until that's done. True if it did."""
    cfg = SHARED.get("cfg") or {}
    if not (cfg.get("rejoin_link") and (planned or cfg.get("rejoin_on"))):
        return False
    REJOIN["pending"] = (reason, "planned" if planned else "queue")
    t0 = mono()
    while REJOIN.get("pending") and mono() - t0 < 30:
        qwait(0.3)
    while REJOINING["on"] and mono() - t0 < 720:
        qwait(0.5)
    return REJOIN.get("last_ok", False)


RAID_GONE = {"raid": None, "t": -1e9}   # the raid that wasn't on the raid menu's list, and when that was seen


def raid_menu_close(hwnd, rect, who="Queue"):
    """v28 (her log, Dec 6: the three trips right after a failed raid entry, Tier 12 "locked" and Curse City not
    on the list, all missed their quick way: the raid menu was most likely still open in front). If the raid menu
    is still up (its "Wins left" / "Select Raid" / "Leaves in"), its red X closes it."""
    try:
        with mss.MSS() as sct:
            page = lines_in(sct, rect, (0.05, 0.1, 0.95, 0.9))
            if any(logic.has_phrase(page, w, 0.8) for w in ("wins left", "select raid", "leaves in")):
                close_menu(sct, rect)
                log(f"{who}: closed the raid menu (it was still open)")
    except Stopped:
        raise
    except Exception as exc:   # (never let the tidy-up stop the queue)
        log(f"{who}: couldn't close the raid menu ({type(exc).__name__})")
RAID_TRIES = 3            # the queue's raid step: this many tries at the way in
RAID_RETRY_MIN = 10       # ...and when they all fail, the "until xx:00" gem farm after it only runs this long


def raid_late(hwnd, rect):
    """v34: the way in failed, but is a raid on the screen (it loaded late, see enter_raid's wait)? Then it is taken
    as entered: T for auto attack, and the raid macro plays it from where it is. True when that was done."""
    try:
        with mss.MSS() as sct:
            now_rect = client_rect(hwnd) or rect
            if not raid_running(sct, now_rect):
                return False
            log("Auto raid: a raid is running in the game after all (it loaded late): playing it, no second way in")
            return raid_in(sct, hwnd, now_rect, "Auto raid")
    except Stopped:
        raise
    except Exception as exc:
        log(f"(couldn't look for a running raid: {type(exc).__name__})")
        return False


def queue_raid(hwnd, rect, step):
    brain = SHARED.get("brain")
    raid, tier, _name = raid_choice()
    # v28 (XinRosa's log, Dec 6 12:04): the way in failed once (at the Raids sign the menu never opened), the step
    # was dropped, and its gem farm then ran "until xx:00": no raids for that whole hour. Now the way in is tried
    # up to 3 times (each a fresh landing in Champion City), and if it still fails the gem farm only fills
    # RAID_RETRY_MIN minutes before the raid is tried again.
    for attempt in range(1, RAID_TRIES + 1):
        if enter_raid(hwnd, rect, raid, tier, others=raid_fallbacks(raid)):
            break
        if STOP.is_set() or QUEUE["stop"]:
            return False
        if raid_late(hwnd, rect):       # (v34: the raid is running after all: it is played, no second way in)
            break
        raid_menu_close(hwnd, rect)
        if brain.raids_out():
            return False
        if RAID_GONE["raid"] == raid and mono() - RAID_GONE["t"] < 120:
            return False              # (not on today's list: no second try; the next look is at the next xx:00)
        if attempt < RAID_TRIES:
            log(f"Queue: couldn't get into the raid: the whole way in again ({attempt + 1}/{RAID_TRIES})")
    else:
        QUEUE["raid_retry"] = True
        return False
    until = step.get("until", "geto")
    n = float(step.get("n", 1) or 1)
    runs0, t0 = brain.runs, mono()

    def leave():
        if until == "wins":
            return False                # (it ends by itself when the results window says no wins are left)
        if until == "raids":
            return brain.runs - runs0 >= n
        if until == "minutes":
            return mono() - t0 >= n * 60
        due = GETO_INFO["due"]
        return due is None or mono() >= due - 45      # (the trip to him takes about 45s)

    brain.leave_fn = leave
    try:
        bot_mode(want_raid=True)
        brain.left_at = None
        while getattr(brain, "left_at", None) is None:
            if not ENABLED and not REJOINING["on"] and not REJOIN.get("pending"):
                log("!! Queue: the raid macro went off: stopping the queue")
                return None
            qwait(1.0)
        log("Queue: raid step done")
        bot_mode(want_raid=False)
        if getattr(brain, "stay_failed", False):
            # (v28, Stay and Retry: Retry never started a raid although the wins are back: the gem farm after this
            #  only fills a few minutes, then the raid is entered the usual way)
            brain.stay_failed = False
            QUEUE["raid_retry"] = True
        return True
    finally:
        brain.leave_fn = None


def step_idle(step):
    """Why this step of the queue can't do anything right now (a line for the log), or None when it can."""
    brain = SHARED.get("brain")
    if step.get("type") == "raid" and brain is not None and brain.raids_out():
        return ("the hour's raid wins are used up (raids are back at "
                + time.strftime("%H:%M", time.localtime(brain.raids_back)) + ")")
    if step.get("type") == "geto" and not geto_soon():
        left = max(0, int(GETO_INFO["due"] - mono()))
        return f"Geto is dead (back in {left // 60}:{left % 60:02d})"
    return None


def queue_gem(hwnd, rect, step, in_champion=False, until_fn=None):
    """A gem step of the queue. minutes 0 = non-stop; "until": "hour" = until the next xx:00; until_fn (the queue's
    own filler when nothing else can run): until it says so."""
    cfg = SHARED.get("cfg") or {}
    roof_step = False                        # (the "Cursed Street farm: N min" step is gone: a saved one farms the
    spot = gem_spot()                        # picked farm for its minutes)
    roof = False
    to_hour = step.get("until") == "hour" and not roof    # (until the next xx:00: the raid wins are back then)
    if roof or to_hour or until_fn is not None:
        minutes = 0.0
    elif "minutes" in step:
        minutes = max(0.0, float(step.get("minutes") or 0))      # (0: non-stop)
    else:
        minutes = float(GEM_KILLS_MINUTES)                       # (an old "N kills" step)
    roof_min = min(30.0, float(step.get("minutes") or 30)) if roof_step else float(ROOF_MINUTES)
    hour_end = logic.next_hour() if to_hour else None
    retry = False
    if to_hour and QUEUE.get("raid_retry"):
        QUEUE["raid_retry"] = False
        if not (SHARED.get("brain") and SHARED["brain"].raids_out()):
            cut = time.time() + RAID_RETRY_MIN * 60
            if cut < hour_end:
                hour_end, retry = cut, True
                log(f"Queue: gem farm: the raid couldn't be entered just now, so this farm runs {RAID_RETRY_MIN} "
                    "minutes, then the raid is tried again")
    back = "time to try the raid again" if retry else "the raid wins are back"
    if roof:
        with mss.MSS() as sct:
            set_auto_attack(sct, rect, False, "Queue: gem farm")    # (off: that farm clicks the camps itself)

    def trip(landed):
        # v26: this step follows a gem step that ended a moment ago (Geto in between was skipped): it still stands
        # at the boss, so no trip (it used to travel "to" Ant Invasion from Ant Invasion: about 50 s, every time)
        if spot == "ant_boss" and mono() - GEM_STOOD["t"] < 20:
            log("Queue: gem farm: still standing at the boss in Ant Invasion: no trip, farming on")
            with mss.MSS() as sct:
                set_auto_attack(sct, rect, True, "Queue: gem farm")
            ROOF["until"] = None
            return True
        # (in the queue always straight to Ant Invasion: after a raid's Return you are in Champion City anyway,
        # and from Curse City (Geto) it is one Travel as well)
        return gem_trip(hwnd, rect, in_champion=True, who="Queue: gem farm", spot=spot,
                        roof_min=roof_min if roof_step else None)
    def hour_left():
        """Seconds until this step's xx:00 (None when it isn't an "until xx:00" step)."""
        return None if not hour_end else hour_end - time.time()

    def geto_ok():
        """A Geto trip is worth starting: not when xx:00 (the raid wins) is less than a minute away."""
        left = hour_left()
        return left is None or left >= GETO_MIN_LEFT

    if gem_geto_on() and not REJOINING["on"] and geto_soon() and not geto_ok():
        log(f"Queue: gem farm: Geto is back, but it is less than a minute to {time.strftime('%H:%M', time.localtime(hour_end))}"
            " (the raid wins): no trip to him now")
    elif gem_geto_on() and not REJOINING["on"] and geto_soon():
        # v28 (XinRosa, Dec 6: "Geto first always if both geto and gem selected"): Geto is checked before the trip
        # to the farm, not only during it. It used to go to the farm, click the Boss marker, start farming, and
        # leave for Geto one second later (her log, 04:58:07 and 04:58:08). geto_soon: he is back, or will be
        # within your wait (Queue page) once the trip is done, or isn't known yet (the same rule as a Geto step).
        log("Queue: gem farm: Geto first (he is back or almost, or not known yet), then the gem farm")
        GETO_INFO["next"] = "Gem Farm"
        GEM_STOOD["t"] = -1e9                  # (leaving the boss: the farm needs its trip again afterwards)
        geto_run(hwnd, rect, who="Queue: Geto (before the gem farm)", in_champion=True,   # (straight to Curse City)
                 give_up_at=hour_end)
        if geto_due():                         # (his timer wasn't read: not straight back to him)
            GETO_INFO["due"] = mono() + GETO_RESPAWN
        in_champion = False
        if hour_end and time.time() >= hour_end:
            # (it used to travel to the farm first, only to leave it the same second)
            log("Queue: gem farm: it is " + time.strftime("%H:%M") + ", " + back + ": no trip to the farm")
            log("Queue: gem step done (0 min)")
            return True
    if not trip(in_champion):
        street_mode(False)
        return False
    bot_mode(want_farm=True)
    farm = SHARED.get("farm") or {}
    told = t_farm = mono()
    geto_at = 0.0
    away = False                               # (the step ended at Geto, not standing at the farm)
    while True:
        if minutes and mono() - t_farm >= minutes * 60:
            break
        if hour_end and time.time() >= hour_end:
            log("Queue: gem farm: it is " + time.strftime("%H:%M") + ", " + back + "")
            break
        if until_fn is not None and until_fn():
            log("Queue: gem farm: the queue has something to do again")
            break
        if roof and (mono() - t_farm >= roof_min * 60 or (ROOF["until"] and mono() >= ROOF["until"])):
            log(f"Queue: {roof_min:g} minutes on the rooftop done")
            break
        if not FARMING and not REJOINING["on"] and not REJOIN.get("pending"):
            log("!! Queue: the gem farm went off: stopping the queue")
            return None
        if (gem_geto_on() and FARMING and not REJOINING["on"] and geto_due()
                and mono() - geto_at > 120 and geto_ok()):
            # "During the gem farm, go to Geto when he is back": he takes over, then the farm again
            geto_at = mono()
            log("Queue: gem farm: Geto is back: to him first, then the gem farm again")
            bot_mode(want_farm=False)
            GETO_INFO["next"] = "Gem Farm"
            geto_run(hwnd, rect, who="Queue: Geto (during the gem farm)", in_champion=True,   # (straight to Curse City)
                     give_up_at=hour_end)
            if geto_due():                         # (his timer wasn't read: not straight back to him)
                GETO_INFO["due"] = mono() + GETO_RESPAWN
            if hour_end and time.time() >= hour_end:
                log("Queue: gem farm: it is " + time.strftime("%H:%M") + ", " + back + ": no trip back to "
                    "the farm")
                away = True
                break
            if not trip(False):
                street_mode(False)
                return False
            bot_mode(want_farm=True)
            farm = SHARED.get("farm") or {}
            t_farm += mono() - geto_at             # (v26: the trip to Geto doesn't count as farming minutes)
            continue
        if MOVED["due"] and FARMING and not REJOINING["on"] and not REJOIN.get("pending"):
            # v45: the Ant Invasion farm found the gems coming in far slower than before (moved away from the
            # boss, see MOVED): the trip again, from here, where the queue has the keyboard and mouse
            MOVED["due"] = False
            if spot == "ant_boss" and not roof:
                log("Queue: gem farm: the trip to the boss again")
                MOVED["keep"] = True
                bot_mode(want_farm=False)
                GEM_STOOD["t"] = -1e9
                if not trip(False):
                    MOVED["keep"] = False
                    street_mode(False)
                    return False
                bot_mode(want_farm=True)
                farm = SHARED.get("farm") or {}
                continue
        if mono() - told > 300:
            told = mono()
            log(f"Queue: gem farm {int((mono() - t_farm) // 60)} min"
                + (f" of {minutes:.0f}" if minutes else f", until {time.strftime('%H:%M', time.localtime(hour_end))}"
                   if hour_end else " (non-stop)" if until_fn is None else ""))
        qwait(2.0)
    mins = int((mono() - t_farm) // 60)
    log(f"Queue: gem step done ({mins} min)")
    try:
        farm_webhook(cfg, hwnd, farm, f"Queue \u00b7 gem farm step done \u00b7 {mins} min")
    except Exception as exc:
        log(f"!! Webhook (gem farm): {type(exc).__name__}: {exc}")
    bot_mode(want_farm=False)
    if spot == "ant_boss" and not roof and not away:
        GEM_STOOD["t"] = mono()
    return True


def wins_out(cfg=None):
    """ "gems" / "geto": what F4 (and F7 once it carries on by itself) does when the hour's wins are used, until
    xx:00 (Raids & Paths page). "geto" = Geto + Gem farm."""
    cfg = cfg if cfg is not None else (SHARED.get("cfg") or {})
    want = cfg.get("wins_out")
    return want if want in ("geto", "stay") else "gems"


WINS_OUT_NAMES = {"gems": "Gem farm only", "geto": "Geto + Gem farm", "stay": "Stay and Retry"}


def wins_out_text(cfg=None):
    """ "15 raids, then ..." for the log and the Discord panel."""
    want = wins_out(cfg)
    if want == "stay":
        return f"{logic.RAID_WINS} raids, then it stays on the results screen until xx:00 and clicks Retry"
    return f"{logic.RAID_WINS} raids, then {WINS_OUT_NAMES[want]} until xx:00"


def stay_choice():
    """v28, for the raid macro (Brain.stay_fn): "Stay and Retry" is picked and counts for this run: F4, and F7 on
    its own. Never the Queue (F5) or a preset: those do what their steps say."""
    if wins_out() != "stay":
        return False
    if QUEUE["on"]:
        return bool(QUEUE.get("auto")) and not QUEUE.get("label")
    return True


def gem_geto_on(cfg=None):
    """A gem step leaves for Geto whenever he is back?
    v28 (XinRosa, Dec 6: "F4 shouldnt go to geto"; her F4 run did, because the Queue page's switch was on):
     - the Queue (F5): the Queue page's switch, as before
     - a preset started from the Discord panel: what the preset says
     - F4 / F7 carrying on / the panel's "15 Raids then gem farm": the choice on Raids & Paths (wins_out), and the
       Queue page's switch doesn't count."""
    cfg = cfg if cfg is not None else (SHARED.get("cfg") or {})
    if QUEUE.get("auto"):
        return bool(QUEUE.get("force_geto")) if QUEUE.get("label") else wins_out(cfg) == "geto"
    return bool(cfg.get("gem_geto"))


GEM_STOOD = {"t": -1e9}      # when a queue gem step last ended standing at the Ant Invasion boss
GETO_MIN_LEFT = 60           # an "until xx:00" gem step starts no Geto trip with less than this many seconds left


# Presets the Discord panel can start (v27): the same step lists as the Queue page's preset buttons, run on the
# queue's loop the way Auto raid is: your own queue on the Queue page stays as it is. key: (name, steps, the Geto
# switch for this run: True = a Gem farm step leaves for Geto whenever he is back, whatever the saved switch says).
QUEUE_PRESETS = {
    "geto_gem": ("Geto and Gem farm", [{"type": "geto"}, {"type": "gem", "minutes": 5}], True),
    # (v45, XinRosa, Dec 11: "make the 1 Raid and Geto preset into 2 Raid and Geto": two raids, then Geto)
    "raid_geto": ("2 Raid and Geto", [{"type": "raid", "until": "raids", "n": 2}, {"type": "geto"}], False),
}


def queue_label():
    """What is running on the queue's loop, for the log, the window and Discord."""
    return QUEUE.get("label") or ("Auto raid" if QUEUE.get("auto") else "Queue")


def queue_run(auto=False, preset=None, played=None):
    """The queue's loop. auto: Auto raid (F4) instead of your queue: AUTO_RAID_LOOP's two steps. preset: one of
    QUEUE_PRESETS instead (from the Discord panel). played: (raid, tier) the raid macro was playing when it handed
    over to Auto raid's loop: its raids go into that one (only for this run of the loop)."""
    cfg = SHARED.get("cfg") or {}
    PLAYED.update(raid=played[0], tier=played[1]) if played else PLAYED.update(raid=None, tier=None)
    label, force_geto = None, False
    if preset:
        label, steps, force_geto = QUEUE_PRESETS[preset]
        steps, auto = [dict(x) for x in steps], True
    else:
        steps = [dict(x) for x in AUTO_RAID_LOOP] if auto else queue_list(cfg)
    QUEUE.update(on=True, stop=False, auto=bool(auto), steps=steps if auto else None, label=label,
                 force_geto=bool(force_geto))
    STOP.clear()
    start_window(foreground_roblox() or find_roblox_window())      # (v32: the one window size; v43: side by side)
    if preset:
        log(f"{label} is ON (F5 or Stop ends it): " + " > ".join(step_name(x) for x in steps) + " > (again). It runs "
            f"like a queue of these steps: its lines in the log start with \"{label}:\". Your own queue isn't changed.")
    elif auto:
        log(f"Auto raid is ON (F4 stops it): {wins_out_text(cfg)}, and again. Its lines in the log start with "
            "\"Auto raid:\". (Gem farm only, Geto + Gem farm or Stay and Retry: Raids & Paths.)")
    else:
        log("Queue is ON (F5 stops it): " + " > ".join(step_name(x) for x in steps) + " > (again)")
    fails, i, prev = 0, 0, None
    rescued = -1e9                   # (when the queue last rejoined for a fresh start)
    skipped = 0                      # (steps skipped in a row because they can't do anything right now)
    try:
        while True:
            step = steps[i % len(steps)]
            QUEUE["i"], QUEUE["step"] = i % len(steps), step_name(step)     # (for the window: which step it's on)
            idle = step_idle(step)
            if idle:
                # a step that can't do anything right now is skipped: a raid step while the hour's 15 wins are
                # used up, Geto while he is dead for longer than your wait. (Never because of the clock alone:
                # the queue just goes on in its order.)
                skipped += 1
                if skipped >= len(steps):
                    # nothing in the queue can run right now (only raid steps and the wins are used; only Geto and
                    # he is dead): the gem farm fills the time until something can
                    log(f"Queue: nothing to do right now ({idle}): gem farm until then")
                    hwnd = find_roblox_window()
                    rect = client_rect(hwnd) if hwnd else None
                    ok = False
                    if hwnd is not None and rect is not None and focus(hwnd):
                        with mss.MSS() as sct:
                            leave_results(sct, rect)
                        ok = queue_gem(hwnd, rect, {"type": "gem", "until": "free"},
                                       until_fn=lambda: any(not step_idle(x) for x in steps))
                    if ok is None:
                        return
                    skipped = 0
                    if ok:
                        fails, prev = 0, "gem"
                    else:
                        fails += 1
                        if fails >= 3:
                            log("!! Queue: couldn't get to the gem farm 3 times in a row: stopping the queue (send "
                                "me the log)")
                            return
                        qwait(10)
                    continue
                log(f"Queue: step {i % len(steps) + 1}/{len(steps)}: {step_name(step)}: skipped, {idle}")
                i += 1
                continue
            skipped = 0
            hwnd = find_roblox_window()
            rect = client_rect(hwnd) if hwnd else None
            if hwnd is None or rect is None or not focus(hwnd):
                log("!! Queue: can't find the Roblox window")
                qwait(10)
                fails += 1
            else:
                kind = step.get("type")
                log(f"Queue: step {i % len(steps) + 1}/{len(steps)}: {step_name(step)}")
                ok = True
                if kind != "raid":
                    with mss.MSS() as sct:
                        ok = leave_results(sct, rect)
                    if ok and prev == "raid" and cfg.get("queue_private"):
                        log("Queue: back to your private server first (after a raid you land in a public one)")
                        if queue_rejoin("queue: back to your private server", True):
                            ok = "landed"  # (a rejoin always puts you at Champion City's spawn too)
                            hwnd = find_roblox_window()
                            rect = client_rect(hwnd) if hwnd else rect
                if ok:
                    if kind == "geto":
                        after = steps[(i + 1) % len(steps)]
                        GETO_INFO["next"] = {"raid": "Raids", "gem": "Gem Farm", "geto": "Geto"}.get(
                            after.get("type"), "the queue")
                        # (in the queue always straight to Curse City: from a raid's Return, from the gem farm in
                        # Ant Invasion, from anywhere)
                        ok = geto_run(hwnd, rect, who="Queue: Geto", in_champion=True)
                        if ok == "later":
                            ok = True
                    elif kind == "gem":
                        ok = queue_gem(hwnd, rect, step, in_champion=ok == "landed")
                    else:
                        ok = queue_raid(hwnd, rect, step)
                if ok is None:
                    return
                if ok:
                    fails, prev = 0, kind
                else:
                    fails += 1
                    with mss.MSS() as sct:
                        why = screen_disconnect(sct, client_rect(find_roblox_window() or hwnd) or rect)
                    if why:
                        log(f"Queue: disconnected ({why}): rejoining, then this step again")
                        if not queue_rejoin(why, False):
                            log("!! Queue: disconnected and couldn't rejoin (Auto rejoin on in Tune?): stopping")
                            return
                        continue
                    log(f"!! Queue: '{step_name(step)}' didn't work out: on to the next step")
            if fails >= 3:
                # a fresh start instead of stopping (Auto rejoin on): rejoin your server once, then carry on. If
                # it fails 3 times again within 20 minutes of that, the queue stops as before.
                if cfg.get("rejoin_on") and mono() - rescued > 1200 and queue_rejoin(
                        "the queue: 3 steps in a row didn't work, starting fresh", True):
                    rescued, fails, prev = mono(), 0, None
                    HEALTH["queue_rescues"] += 1
                    hwnd = find_roblox_window() or hwnd
                    rect = client_rect(hwnd) or rect
                    log("Queue: 3 steps in a row didn't work: rejoined your server for a fresh start, carrying on")
                    continue
                log("!! Queue: 3 steps in a row didn't work: stopping the queue (send me the log)")
                return
            i += 1
    except Stopped:
        log("Queue: stopped.")
    except Exception as exc:
        log(f"!! Queue: {type(exc).__name__}: {exc}")
    finally:
        brain = SHARED.get("brain")
        if brain is not None:
            brain.leave_fn = None
        QUEUE.update(on=False, stop=False, i=None, step=None, auto=False, steps=None, label=None, force_geto=False,
                     raid_retry=False)
        PLAYED.update(raid=None, tier=None)
        try:
            if ENABLED:
                F7_PRESSED.set()
            if FARMING:
                FARM_PRESSED.set()
            else:
                street_mode(False)   # (stopped on the way to the gem spot: back to the farm mode picked for F6)
        finally:
            STOP.clear()


def start_queue():
    if AUTORAID["on"] or GOTO["on"] or ENABLED or FARMING or GETO["on"]:
        log("!! Queue: stop the raid macro / gem farm / gem trip / auto raid first")
        return
    if not queue_list(SHARED.get("cfg") or {}):
        log("!! Queue: it has no steps yet. Add one on the Queue page.")
        return
    threading.Thread(target=queue_run, daemon=True, name="queue").start()


def start_geto_test():
    if AUTORAID["on"] or GOTO["on"] or ENABLED or FARMING:
        log("!! Geto: stop the raid macro / gem farm / gem trip / auto raid first")
        return
    threading.Thread(target=geto_test, daemon=True, name="geto").start()


def start_auto_raid_test(played=None):
    """F4 / Auto raid: the hour's raids, then the gem farm until xx:00, and again (AUTO_RAID_LOOP). played: see
    queue_run (only when the raid macro hands over to this loop; F4 itself always uses the Raids & Paths page)."""
    if AUTORAID["on"] or GOTO["on"] or ENABLED or FARMING or GETO["on"] or QUEUE["on"]:
        log("!! Auto raid: stop the raid macro / gem farm / gem trip / queue first")
        return
    threading.Thread(target=queue_run, kwargs={"auto": True, "played": played}, daemon=True, name="autoraid").start()


def start_preset(key):
    """A queue preset from the Discord panel (QUEUE_PRESETS), on the queue's loop."""
    if AUTORAID["on"] or GOTO["on"] or ENABLED or FARMING or GETO["on"] or QUEUE["on"]:
        log("!! Preset: stop the raid macro / gem farm / gem trip / queue first")
        return
    threading.Thread(target=queue_run, kwargs={"preset": key}, daemon=True, name="preset").start()

def goto_run(hwnd, rect, in_champion=False):
    """Champion City (or Return there), Curse City, the walk, zoom out. True if the Sakura-Dori sign is in view at
    the end. F7 / F6 / End stop it (Stopped)."""
    PILL_BASE["pink"] = None             # (new view: calibrated again after the camp scan)
    if True:
        with mss.MSS() as sct:
            mid = {"left": rect["left"] + rect["width"] // 4, "top": rect["top"] + rect["height"] // 4,
                   "width": rect["width"] // 2, "height": rect["height"] // 2}

            def travel(town, key, open_menu=True):
                return town_travel(sct, rect, town, key, open_menu)

            # first Champion City (from anywhere: a fresh start, and it resets the gem gains), then Curse City.
            # If a trip doesn't happen: stop here (the whole trip is done again from the start).
            # in_champion: a rejoin or a raid's Return just put us at Champion City's spawn: that hop is done already.
            if in_champion:
                log("Go to gem spot: already in Champion City (just arrived): straight to Curse City")
            elif not travel("Champion City", "champion"):
                return False
            if not travel("Curse City", "curse"):
                return False
            log("Go to gem spot: walking to the gem spot")
            if not focus(hwnd):
                log("!! Go to gem spot: couldn't bring Roblox to the front")
                return False
            play_timed(GEM_WALK)
            # part 2: zoom all the way out (the game stops at its limit, so too many notches don't matter). The walk
            # always ends facing the same way, so the camera lands behind the Sakura-Dori shop sign every time.
            pause(0.5)
            _mouse_to(rect["left"] + rect["width"] // 2, rect["top"] + rect["height"] // 2)
            pause(0.1)
            scroll(-40)
            pause(1.0)
            # part 3: turn the camera with arrow taps until the big "SHOPPING STREET" sign (the Sakura-Dori shop:
            # the camera ends up behind it, your farming view) is in view. From the end of the walk: the left arrow
            # (as in your video); then a few small taps so the sign sits where it does in your view.
            # first: your recorded taps (11 x left arrow, same holds and gaps as your recording). The same tap
            # doesn't always turn the camera the same amount, so it looks before every tap: it stops when the sign's
            # red letters sit where they do in your farming view, and fixes it with small taps if not.
            want = (SHARED.get("cfg") or {}).get("street_sign_x2") or (load_user_config() or {}).get("street_sign_x2")
            lo, hi = SIGN_X_MIN, SIGN_X_MAX
            if want:     # (the view you saved the camp spots in: aim for it, a bit of room either side)
                lo, hi = max(0.30, float(want) - 0.07), min(SIGN_X_MAX, float(want) + 0.07)
            flips = {"n": 0, "last": None}

            def sign_state():
                x = sign_x(sct, rect)
                if x is None:
                    return "none", x
                if flips["n"] >= 6 and 0.28 <= x <= 0.80:
                    return "good", x       # (keeps jumping over the exact spot: any good farming view will do)
                if x > hi:
                    return "early", x      # (sign only on the right side: camps too close to the buttons: more left)
                if x < lo:
                    return "past", x       # (turned too far: back to the right)
                return "good", x

            def settled_good():
                pause(0.4)
                return sign_state()[0] == "good"

            lined, done_taps, last = False, 0, "none"
            for gap, hold in SIGN_TAPS:
                t_gap = mono()
                while mono() - t_gap < gap:
                    last = sign_state()[0]
                    if last == "good" and settled_good():
                        lined = True
                    if lined or last == "past":
                        break
                    time.sleep(0.04)
                if lined or last == "past":
                    break
                arrow_tap("left", hold)
                done_taps += 1
            if lined:
                log(f"Go to gem spot: camera behind the Sakura-Dori sign ({done_taps} recorded taps, sign at "
                    f"{sign_x(sct, rect) or 0:.2f})")
            nudges, blind = 0, 0
            seen_before = last != "none"
            for step in range(0 if lined else 140):
                pause(0.35)
                st, x = sign_state()
                if st == "good" and settled_good():
                    lined = True
                    log(f"Go to gem spot: camera behind the Sakura-Dori sign ({done_taps} recorded taps + "
                        f"{nudges} small taps, sign at {sign_x(sct, rect) or 0:.2f})")
                    break
                if st in ("early", "past"):
                    d = "left" if st == "early" else "right"
                    if flips["last"] and flips["last"] != d:
                        flips["n"] += 1
                    flips["last"] = d
                    arrow_tap(d, 0.025)
                else:
                    # (sign not in view: if it was seen, it went past to the left -> back right; else keep turning
                    # left; after a full turn without it, the other way)
                    blind += 1
                    seen_before = seen_before or last != "none"
                    go_right = (seen_before and last in ("past", "good")) or blind > 100
                    arrow_tap("right" if go_right else "left", 0.03)
                if st != "none":
                    last, seen_before = st, True
                nudges += 1
            if not lined:
                log("!! Go to gem spot: couldn't get the camera behind the Sakura-Dori sign")
            pause(0.8)
            sign = None
            for _ in range(3):
                sign = (behind_sign(sct, rect) and big_sign(sct, rect)) or (behind_sign(sct, rect) and "seen")
                if sign:
                    break
                pause(0.5)
        if sign:
            # (one extra tiny left tap, so camp 1 comes out from behind the buttons on the left)
            arrow_tap("left", 0.025)
            pause(0.5)
            log("Go to gem spot: at the gem spot, zoomed out, the Sakura-Dori sign is in view: finding the camps")
            with mss.MSS() as s5:
                camps_ok = find_street_camps(s5, rect)
            if not camps_ok:
                log("!! Go to gem spot: didn't find all 3 camps (not at the right spot?)")
                return False
            log("Go to gem spot: ready to farm")
        else:
            log("!! Go to gem spot: at the gem spot and zoomed out, but the Sakura-Dori sign isn't in view")
        return bool(sign)


def goto_retry(hwnd, rect, tries=3, in_champion=False):
    """The whole trip (Champion City > Curse City > walk > camera > camp scan); if any part didn't work out (lag,
    landed somewhere else, camps not found), the whole trip again, up to `tries` times. True when it worked."""
    for attempt in range(1, tries + 1):
        if goto_run(hwnd, rect, in_champion and attempt == 1):     # (a second try always does the whole trip)
            return True
        if attempt < tries:
            log(f"Go to gem spot: that didn't work out: doing the whole trip again ({attempt + 1}/{tries})")
    log(f"!! Go to gem spot: didn't work {tries} times in a row: stopping here (send me the log / a video)")
    return False


def farm_webhook(cfg, hwnd, farm, title):
    """A webhook message about the gem farm: camps, kills, gems gained and per hour (this round and in all)."""
    url = cfg.get("webhook_url", "")
    if not webhook_ok(url):
        return
    now = mono()
    r_secs = max(1.0, now - farm.get("round_t", now))
    t_secs = max(1.0, now - farm.get("start_t", now))
    afk = afk_mode()
    rows = [f"🐜 Standing at the boss in **Ant Invasion** ({int(t_secs // 60)}m {int(t_secs % 60):02d}s)"] if afk else [
            f"🏕 **{farm.get('round_camps', 0)}** camps · ⚔ **{farm.get('round_camps', 0) * 4}** kills this round "
            f"({int(r_secs // 60)}m {int(r_secs % 60):02d}s)"]
    base = farm.get("round_gems") if farm.get("round_gems") is not None else GEMS["start"]
    if GEMS["last"] is not None and base is not None:
        got = GEMS["last"] - base
        rows.append(f"💎 **+{got:,}** gems this round · **{got * 3600 / r_secs:,.0f}**/h")
    if gems_row():
        rows.append(gems_row())
    if afk and GEMS["last"] is not None:
        rows.append(f"-# total {GEMS['last']:,}")
    elif GEMS["last"] is not None and GEMS["start"] is not None:
        allg = GEMS["last"] - GEMS["start"]
        rows.append(f"-# All: {farm.get('done', 0)} camps · {farm.get('done', 0) * 4} kills · +{allg:,} gems · "
                    f"{allg * 3600 / t_secs:,.0f}/h · {int(t_secs // 3600)}h {int(t_secs % 3600 // 60):02d}m · "
                    f"{farm.get('resets', 0)} resets · total {GEMS['last']:,}")
    embed = {"title": title, "color": 0x7FB2FF, "description": "\n".join(rows),
             "footer": {"text": "Champions Raid Macro - by XinRosa"},
             "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    image = webhook_shot(hwnd) if cfg.get("webhook_shot", True) else None
    if image is not None:
        embed["image"] = {"url": "attachment://raid.jpg"}
    webhook_post(url, {"embeds": [embed]}, image)


def camp_box(rect, x, y, tight=False):
    """The area around a camp spot where hovering shows the enemies' red health bars (they sit above the enemies,
    so the box reaches well above the spot). Sized to the window, so any zoom / window size works.
    tight (Camp points, anywhere): a smaller box, just the bars. Measured on XinRosa's videos of Dec 4: the big box
    also held a red roof and the "In combat" sign, which looked like health bars coming and going."""
    w, h = rect["width"], rect["height"]
    x0 = max(rect["left"], int(x - (0.065 if tight else 0.08) * w))
    y0 = max(rect["top"], int(y - (0.11 if tight else 0.22) * h))
    x1 = min(rect["left"] + w, int(x + (0.065 if tight else 0.08) * w))
    y1 = min(rect["top"] + h, int(y + (0.04 if tight else 0.05) * h))
    return {"left": x0, "top": y0, "width": max(1, x1 - x0), "height": max(1, y1 - y0)}


def red_bars(sct, rect, box):
    """Bright red pixels in the box (the enemies' health bars), scaled to a 1920x1010 window. Measured on your
    video: 0 on an empty or not-hovered camp, 166-417 while the mouse is over a live one."""
    hsv = cv2.cvtColor(grab(sct, box), cv2.COLOR_BGR2HSV)
    red = cv2.countNonZero(cv2.inRange(hsv, (0, 150, 170), (5, 255, 255))) + \
        cv2.countNonZero(cv2.inRange(hsv, (170, 150, 170), (179, 255, 255)))
    return red * (1920 * 1010) / max(1, rect["width"] * rect["height"])


BARS_FREE = 150.0    # Camp points: this much new red in the tight box = health bars (measured: 350-800 on a live
                     # camp, 0-145 from effects flying past a dead one)


def camp_alive(sct, rect, x, y, before, tight=False, looks=3):
    """Hover the camp (no click): a live camp shows its red health bars, the yellow outline and ATTACK under the
    mouse; an empty spot shows nothing. `before` = the red in that box while the mouse was elsewhere (so red
    things in the scene don't count). True / False.
    tight (Camp points): only the health bars count, in the small box (white text doesn't: your own units' name
    tags walking past, or the white flash of a respawn, are not a camp you can attack yet)."""
    box = camp_box(rect, x, y, tight)
    white0 = white_marks(sct, rect, box)
    _mouse_to(x, y)
    pause(0.04)
    _mouse(1, 0, MOUSEEVENTF_MOVE)    # (a small wiggle: Roblox notices the hover)
    pause(0.03)
    _mouse(-1, 0, MOUSEEVENTF_MOVE)
    best = 0.0
    for _ in range(looks):            # (the bars take a moment to show: about 0.2 s after the mouse arrives)
        pause(0.07)
        best = max(best, red_bars(sct, rect, box) - before)
        if best >= (BARS_FREE if tight else 40):
            return True
        if tight:
            continue
        # (next to the red pillars the red bars hardly change the red count: the white ATTACK sign that shows
        # under a hovered camp counts too)
        if white_marks(sct, rect, box) - white0 >= 90:
            return True
    return False


GLOW_MIN = 100.0     # the yellow outline the game draws around a camp under the mouse, as new steady pixels (scaled
GLOW_UNSURE = 200.0  # to a 1920x1010 window). Measured on XinRosa's videos of Dec 4: 124-870 on a live camp, under 60
                     # on a dead one. UNSURE: asked for until the outline has been seen once on a camp with bars.


def glow_mask(img):
    hsv = cv2.cvtColor(np.ascontiguousarray(img[..., :3]), cv2.COLOR_BGR2HSV)
    return cv2.inRange(hsv, (10, 40, 215), (35, 170, 255))


def glow_box(rect, x, y):
    w, h = rect["width"], rect["height"]
    x0, y0 = max(rect["left"], int(x - 0.05 * w)), max(rect["top"], int(y - 0.06 * h))
    x1, y1 = min(rect["left"] + w, int(x + 0.05 * w)), min(rect["top"] + h, int(y + 0.06 * h))
    return {"left": x0, "top": y0, "width": max(1, x1 - x0), "height": max(1, y1 - y0)}


def new_glow(before, after1, after2, rect):
    """Outline-coloured pixels that weren't there before the mouse came and are in both pictures taken after
    (0.1 s apart): the outline stands still, gems and hit effects flying past don't. Scaled to 1920x1010."""
    k = np.ones((3, 3), np.uint8)
    was = cv2.bitwise_not(cv2.dilate(glow_mask(before), k))
    a1 = cv2.bitwise_and(glow_mask(after1), was)
    a2 = cv2.dilate(cv2.bitwise_and(glow_mask(after2), was), k)
    n = cv2.countNonZero(cv2.bitwise_and(a1, a2))
    return n * (1920 * 1010) / max(1, rect["width"] * rect["height"])


def hover_look(sct, rect, x, y, want_glow=True, always=False):
    """Camp points: put the mouse on a camp spot (it must NOT be on it yet) and see what the game shows because of
    it. Returns (bars, glow): bars = new red in the small box (health bars, see BARS_FREE), glow = new steady
    outline pixels (see GLOW_MIN; None if not measured: want_glow off, or the bars were there already and
    `always` isn't set). Everything is compared with a picture taken a moment
    before the mouse arrived, so what lies around the camp (roofs, gems on the ground) doesn't count."""
    rbox, gbox = camp_box(rect, x, y, True), glow_box(rect, x, y)
    red0 = red_bars(sct, rect, rbox)
    before = grab(sct, gbox)
    _mouse_to(x, y)
    pause(0.04)
    _mouse(1, 0, MOUSEEVENTF_MOVE)    # (a small wiggle: Roblox notices the hover)
    pause(0.03)
    _mouse(-1, 0, MOUSEEVENTF_MOVE)
    bars = 0.0
    for _ in range(3):                # (the outline is there at once, the bars about 0.2 s later)
        pause(0.07)
        bars = max(bars, red_bars(sct, rect, rbox) - red0)
        if bars >= BARS_FREE and not always:
            return bars, None
    if not want_glow:
        return bars, None
    after1 = grab(sct, gbox)
    pause(0.09)
    after2 = grab(sct, gbox)
    bars = max(bars, red_bars(sct, rect, rbox) - red0)
    return bars, new_glow(before, after1, after2, rect)


def camp_label(sct, rect, x, y):
    """The word the game shows under the mouse on a camp: "retreat" (your units are on this camp, and it is alive),
    "attack" (alive, your units are not on it) or None (nothing there / can't be read). Read as text, so it works
    whatever is around the camp and even when its health bars are off the top of the screen."""
    w, h = rect["width"], rect["height"]
    x0, y0 = max(rect["left"], int(x - 0.06 * w)), max(rect["top"], int(y - 0.05 * h))
    x1, y1 = min(rect["left"] + w, int(x + 0.06 * w)), min(rect["top"] + h, int(y + 0.05 * h))
    if x1 - x0 < 20 or y1 - y0 < 12:
        return None
    img = grab(sct, {"left": x0, "top": y0, "width": x1 - x0, "height": y1 - y0})
    big = cv2.resize(img[..., :3], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    try:
        lines = read_lines(big)
    except Stopped:
        raise
    except Exception:
        return None
    for text, _ in lines:
        word = "".join(ch for ch in str(text).upper() if ch.isalpha())
        if not 4 <= len(word) <= 9:
            continue
        if difflib.SequenceMatcher(None, word, "RETREAT").ratio() >= 0.72:
            return "retreat"
        if difflib.SequenceMatcher(None, word, "ATTACK").ratio() >= 0.72:
            return "attack"
    return None


def white_marks(sct, rect, box):
    """White text / icons in the box (the ATTACK sign, the health numbers), scaled to a 1920x1010 window."""
    hsv = cv2.cvtColor(grab(sct, box), cv2.COLOR_BGR2HSV)
    n = cv2.countNonZero(cv2.inRange(hsv, (0, 0, 215), (179, 50, 255)))
    return n * (1920 * 1010) / max(1, rect["width"] * rect["height"])


def scan_camps(sct, rect, want=3):
    """Find the camps by hovering (no clicks): sweep the mouse over the street; where a live camp is under the
    mouse its red health bars show up. Nearby hits are one camp. Returns up to `want` spots (x, y as 0-1 of the
    window), left to right."""
    w, h, L, T = rect["width"], rect["height"], rect["left"], rect["top"]

    def box_at(px, py):
        x0, y0 = max(L, int(px - 0.04 * w)), max(T, int(py - 0.12 * h))
        x1, y1 = min(L + w, int(px + 0.04 * w)), min(T + h, int(py + 0.03 * h))
        return {"left": x0, "top": y0, "width": max(1, x1 - x0), "height": max(1, y1 - y0)}

    def red_mask(img):
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        return (cv2.inRange(hsv, (0, 150, 170), (5, 255, 255)) | cv2.inRange(hsv, (170, 150, 170), (179, 255, 255)))

    scale = (1920 * 1010) / max(1, w * h)
    _mouse_to(L + w // 2, T + int(0.12 * h))         # (mouse on the sign: nothing hovered)
    pause(0.35)
    base = red_mask(grab(sct, rect))

    def base_red(b):
        return cv2.countNonZero(base[b["top"] - T:b["top"] - T + b["height"],
                                     b["left"] - L:b["left"] - L + b["width"]]) * scale

    hsv0 = cv2.cvtColor(grab(sct, rect), cv2.COLOR_BGR2HSV)
    base_w = cv2.inRange(hsv0, (0, 0, 215), (179, 50, 255))

    def base_white(b):
        return cv2.countNonZero(base_w[b["top"] - T:b["top"] - T + b["height"],
                                       b["left"] - L:b["left"] - L + b["width"]]) * scale

    def hover_score(fx, fy):
        """Hover one point: how much a camp shows up there (its red bars, or the white ATTACK sign). 0 = none."""
        px, py = L + int(fx * w), T + int(fy * h)
        b = box_at(px, py)
        _mouse_to(px, py)
        pause(0.03)
        _mouse(1, 0, MOUSEEVENTF_MOVE)
        _mouse(-1, 0, MOUSEEVENTF_MOVE)
        for _ in range(2):
            pause(0.06)
            red = red_bars(sct, rect, b) - base_red(b)
            if red >= 40:
                return red
            white = white_marks(sct, rect, b) - base_white(b)
            if white >= 90:
                return white * 0.45    # (counts a bit less than the red bars)
        return 0.0

    # (only where the camps are: the left part (camps 1 and 2) and the right part (camp 3), up to the beam
    # under the sign, as you drew it. The middle and the bottom never have a camp. Starts just right of the
    # buttons on the left: a camp spot on a button can't be hovered or clicked.)
    xs = [0.125 + 0.025 * k for k in range(10)] + [0.60 + 0.025 * k for k in range(15)]
    ys = [0.38, 0.42, 0.46, 0.50, 0.54, 0.58]
    hits = []
    for r, fy in enumerate(ys):
        for fx in (xs if r % 2 == 0 else xs[::-1]):
            v = hover_score(fx, fy)
            if v > 0:
                hits.append((fx, fy, v))
    # then a small separate sweep at camp 1's corner (just right of and under the Champions button), finer
    for b_ in range(6):
        for a_ in range(5):
            fx, fy = 0.10 + 0.01 * a_, 0.52 + 0.02 * b_
            if fx < 0.118 and fy < 0.535:
                continue               # (that's on the Champions button)
            v = hover_score(fx, fy)
            if v > 0:
                hits.append((fx, fy, v))
    # nearby hits = one camp
    groups = []
    for fx, fy, v in sorted(hits, key=lambda t: -t[2]):
        for g in groups:
            if abs(g["x"] - fx) < 0.06 and abs(g["y"] - fy) < 0.09:
                g["pts"].append((fx, fy, v))
                g["x"] = sum(p[0] * p[2] for p in g["pts"]) / sum(p[2] for p in g["pts"])
                g["y"] = sum(p[1] * p[2] for p in g["pts"]) / sum(p[2] for p in g["pts"])
                break
        else:
            groups.append({"x": fx, "y": fy, "pts": [(fx, fy, v)]})
    groups.sort(key=lambda g: -sum(p[2] for p in g["pts"]))
    # (one camp per place: camp 1 = left, low; camp 2 = left, up at the beam; camp 3 = right. So a camp whose
    # mobs stand apart can't count as two camps, and the right one can't be left out.)
    def pick(cond):
        return next((g for g in groups if cond(g)), None)
    right = pick(lambda g: g["x"] >= 0.55)
    # (camp 2 = the strongest one on the left that isn't down in camp 1's corner; camp 1 = clearly left of it)
    # (the beam stays at the same height whichever way the camera turns: camp 2 is up at it, camp 1 lower and
    # to its left. Turning only moves them sideways, so no fixed left/right limits.)
    left_up = pick(lambda g: g["x"] < 0.55 and g["y"] <= 0.48)
    left_low = pick(lambda g: g["x"] < 0.55 and g["y"] > 0.48 and left_up is not None
                    and g["x"] < left_up["x"] - 0.04)
    if left_up is not None and left_low is None:
        log("Camp scan: camp 1 (left, by the Champions button) not found")
    if want == 3:
        groups = [g for g in (left_low, left_up, right) if g is not None]
        if right is None:
            log("Camp scan: nothing found on the right (camp 3)")
    found = []
    for g in groups:
        if len(found) >= want:
            break
        # (check the hits the way the farm will: hover with its own check; the first spot that passes is the
        # camp's spot. Strongest first.)
        ok_spot = None
        for fx, fy, v in sorted(g["pts"], key=lambda q: -q[2])[:5]:
            px, py = L + int(fx * w), T + int(fy * h)
            _mouse_to(L + w // 2, T + int(0.12 * h))
            pause(0.12)
            before = red_bars(sct, rect, camp_box(rect, px, py))
            for _ in range(3):         # (Roblox can take a moment to notice the hover after a jump)
                if camp_alive(sct, rect, px, py, before):
                    ok_spot = (fx, fy)
                    break
            if ok_spot:
                break
        if ok_spot is None:
            # (seen in the sweep but the check didn't catch it: use the strongest hit anyway, like before)
            p = max(g["pts"], key=lambda q: q[2])
            ok_spot = (p[0], p[1])
            log(f"Camp scan: camp near ({p[0]:.2f}, {p[1]:.2f}): the double-check missed it, using it anyway")
        found.append((round(ok_spot[0], 4), round(ok_spot[1], 4)))
    _mouse_to(L + w // 2, T + int(0.12 * h))
    return sorted(found)


def find_street_camps(sct, rect):
    """After the End trip / a reset: find the 3 camps and save them as the camp spots (the view is never exactly
    the same, so the old spots can be off). Camps that are dead right now don't show: scans again a few times."""
    best = []
    for attempt in range(3):
        found = scan_camps(sct, rect)
        if len(found) > len(best):
            best = found
        if len(best) >= 3:
            break
        log(f"Camp scan: found {len(found)} of 3 camps")
        if attempt < 2:
            # (right after joining a server the far camps often aren't loaded yet, or a camp is respawning:
            # waiting here is quicker than the whole trip again)
            log("Camp scan: waiting 12s (camps still loading / respawning?), then scanning again")
            pause(12.0)
    if not best:
        log("!! Camp scan: no camps found: keeping the saved camp spots")
        return False
    camps = list((load_user_config() or {}).get("camps") or [list(c) for c in DEFAULT_CAMPS])
    camps = [list(c) for c in camps] + [list(c) for c in DEFAULT_CAMPS[len(camps):]]
    for j, spot in zip([0, 1, 3], best):
        camps[j] = [spot[0], spot[1]]
    save_user_config({"camps": camps})
    if SHARED.get("cfg") is not None:
        SHARED["cfg"]["camps"] = camps
    pill_calibrate(sct, rect)
    hud_calibrate(sct, rect)
    log("Camp scan: " + ", ".join(f"camp {k + 1} at ({c[0]:.2f}, {c[1]:.2f})" for k, c in enumerate(best))
        + ("" if len(best) >= 3 else " (the rest: kept the saved spots)"))
    return len(best) >= 3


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
    pink, yellow = pink * scale, yellow * scale
    if PILL_BASE.get("raw"):
        return pink, yellow
    base = PILL_BASE.get("pink")
    if base is not None:
        # (street: the sign's red letters sit right where the pill shows: compare with how that spot looked when
        # there was no fight, instead of counting red)
        return abs(pink - base) > 300, (yellow - PILL_BASE.get("yellow", 0.0)) > 30
    return pink > 400, yellow > 30


PILL_BASE = {"pink": None, "yellow": 0.0, "raw": False}


def pill_calibrate(sct, rect):
    """Street view: remember how the "In combat" spot looks with no fight (the sign's letters are there)."""
    PILL_BASE["raw"] = True
    try:
        vals = [combat_strip(sct, rect) for _ in range(3)]
    finally:
        PILL_BASE["raw"] = False
    PILL_BASE["pink"] = sorted(v[0] for v in vals)[1]
    PILL_BASE["yellow"] = sorted(v[1] for v in vals)[1]


HUD = {"rects": [], "rect": None, "read": False}   # the left buttons (Travel, Summon, ... Champions): never click a camp there
HUD_WORDS = ("travel", "summon", "store", "quests", "items", "champions", "index", "championpass")


def hud_calibrate(sct, rect):
    """Where the left buttons are (each button: its word + the icon above it), read once at the street spot, so a
    camp behind them is never clicked through a button (that opened the Champions inventory once)."""
    HUD["rect"], HUD["rects"], HUD["read"] = dict(rect), [], False
    for text, (a, b, c, d) in lines_in(sct, rect, (0.0, 0.2, 0.32, 0.95)):
        if any(logic.normalize(text) == w for w in HUD_WORDS) or "pass" in logic.normalize(text):
            h = max(6, d - b)
            pad = max(4, int(0.35 * (c - a)))
            HUD["rects"].append((a - pad, int(b - 2.8 * h), c + pad, d + int(0.3 * h)))
    HUD["read"] = len(HUD["rects"]) >= 3
    if len(HUD["rects"]) < 3:            # (not read: a safe box where the buttons always are)
        log(f"Camp scan: couldn't read the left buttons' words ({len(HUD['rects'])} read): keeping camp clicks out "
            "of the whole left strip instead (and it can't tell if a game window is open)")
        # (measured on your street video, 1920x1080: the buttons end at x = 222 px = 0.116 of the width = 0.206 of
        # the height; camps at 0.12-0.17 farmed fine in 29 rounds, the one at 0.10 opened the Inventory. So the box
        # ends just past the buttons, not further: a wider one would push good camp spots off their camps)
        w, h = rect["width"], rect["height"]
        HUD["rects"] = [(rect["left"], rect["top"] + int(0.26 * h),
                         rect["left"] + min(int(0.185 * w), int(0.21 * h)), rect["top"] + int(0.78 * h))]
    else:
        log(f"Camp scan: left buttons read ({len(HUD['rects'])}): camps behind them won't be clicked")


def on_hud(rect, x, y):
    """True if a screen point is on one of the left buttons."""
    if HUD["rect"] != rect:
        return False
    return any(a <= x <= c and b <= y <= d for a, b, c, d in HUD["rects"])


def safe_camp_point(rect, x, y):
    """A camp's click point moved off the left buttons (to the right, onto the camp's visible part), or None if
    there's no way around them."""
    if not on_hud(rect, x, y):
        return x, y
    for a, b, c, d in HUD["rects"]:
        if a <= x <= c and b <= y <= d:
            x2 = c + int(0.012 * rect["width"])
            if not on_hud(rect, x2, y) and x2 - x < 0.08 * rect["width"]:
                return x2, y
    return None


def menu_open(sct, rect):
    """A game window covers the screen (Inventory, Store, Quests...): the left buttons are hidden. True if so.
    (Only where the buttons' words could be read at the street spot: else it can't tell.)"""
    if not HUD.get("read"):
        return False
    lines = lines_in(sct, rect, (0.0, 0.2, 0.32, 0.95))
    seen = sum(1 for t, _ in lines if logic.normalize(t) in HUD_WORDS)
    return seen == 0


def close_menu(sct, rect):
    """Close an open game window with its red X (top right of the window). True if it went away."""
    for _ in range(3):
        box = {"left": rect["left"] + rect["width"] // 2, "top": rect["top"],
               "width": rect["width"] // 2, "height": int(rect["height"] * 0.4)}
        hsv = cv2.cvtColor(grab(sct, box), cv2.COLOR_BGR2HSV)
        red = cv2.inRange(hsv, (0, 140, 140), (8, 255, 255)) | cv2.inRange(hsv, (170, 140, 140), (180, 255, 255))
        n, _, stats, cents = cv2.connectedComponentsWithStats(red)
        best = None
        for k in range(1, n):
            x, y, w, h, area = stats[k]
            if 12 <= w <= 90 and 12 <= h <= 90 and 0.7 <= w / h <= 1.4 and area >= 0.45 * w * h:
                if best is None or x - y * 0.2 > best[0]:      # (the right-most, top-most red round button)
                    best = (x - y * 0.2, cents[k])
        if best is None:
            return False
        cx, cy = best[1]
        click_at(box["left"] + int(cx), box["top"] + int(cy))
        pause(0.8)
        if not menu_open(sct, rect):
            return True
    return False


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
    game, hwnd = hwnd, dock_top(hwnd)       # (v37: the docked game: its top-level window is the macro's)
    if user32.GetForegroundWindow() == hwnd:
        return dock_keyboard(game) if game != hwnd else True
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
            return dock_keyboard(game) if game != hwnd else True
    return False


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]


def dock_keyboard(game):
    """v37: the macro's window is in front; now the game inside it gets the keyboard (the keys the macro sends go
    to the window with the focus). The game's thread shares its input with the macro's window since it became a
    child of it; this thread joins for the moment it takes."""
    if not game or game != docked_game():
        return True
    try:
        tid = user32.GetWindowThreadProcessId(game, None)
        # it has the keyboard already (nearly always): nothing is touched. Joining another thread's input makes
        # Windows forget which keys are held down, and the macro holds W and friends for seconds: so that is done
        # only when the keyboard really is elsewhere (after a click on the settings or the strip).
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        if tid and user32.GetGUIThreadInfo(tid, ctypes.byref(info)) and info.hwndFocus == game:
            return True
        me = kernel32.GetCurrentThreadId()
        attached = bool(tid) and tid != me and bool(user32.AttachThreadInput(me, tid, True))
        try:
            user32.SetFocus(game)
            got = user32.GetFocus()
        finally:
            if attached:
                user32.AttachThreadInput(me, tid, False)
        if got != game and DOCK.get("focus_told") is None:
            DOCK["focus_told"] = True
            log("(Game inside the macro window: Windows didn't confirm the game has the keyboard; if the macro's "
                "keys don't reach the game, turn the option off on the Customize page)")
    except Exception as exc:
        if DOCK.get("focus_told") is None:
            DOCK["focus_told"] = True
            log(f"(Game inside the macro window: couldn't give the game the keyboard: {type(exc).__name__}: {exc})")
    return True


# --- reading the screen ------------------------------------------------------------------------------------------

OCR_DET_MAX_SIDE = 960
OCR_MAX_BOX_RATIO = 14
_ocr = None


OCR_MARK = ROOT / ".ocr_loading"    # v37: there while the screen reader loads (see ocr_load_watched)
CRASH_FILE = ROOT / "crash.txt"     # v37: what Python wrote when the macro crashed (faulthandler; read at the next start)
CRASH = {"file": None, "ocr_died": 0, "last": None, "ocr_since": None}
OCR_FIX = ("Fix: 1) install Microsoft's Visual C++ package (https://aka.ms/vs/17/release/vc_redist.x64.exe) and "
           "restart the PC; 2) if it still stops: in the macro folder click the address bar, type cmd, Enter, and "
           "run  powershell -ExecutionPolicy Bypass -File setup.ps1 -Fresh ; 3) check Windows Security > Protection "
           "history for python or XinRosa.")


def crash_watch():
    """v37 (MINH's log, Dec 8: twenty starts in a row ended at "Loading OCR..." with no word why; a Python error in
    the window or a thread was never written down either). From now on: an error nothing caught, in any thread,
    goes into the log with where it happened; a hard crash (the screen reader's engine taking Python down with it)
    is written by Python itself into crash.txt, and the next start puts the gist of it into the log."""
    import faulthandler
    import traceback
    try:
        if CRASH_FILE.exists() and CRASH_FILE.stat().st_size > 0:
            text = CRASH_FILE.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            gist = next((ln.strip() for ln in text if ln.startswith(("Fatal Python error", "Windows fatal exception"))),
                        text[0].strip() if text else "")
            where = ""
            for ln in text:        # (the first place named: file name only, no folders: they hold the PC's user name)
                m = re.match(r'\s*File "(.+?)", line (\d+)(?: in (.+))?', ln)
                if m:
                    name = re.split(r"[\\\\/]", m.group(1))[-1]
                    where = f"{name}:{m.group(2)}" + (f" {m.group(3)}" if m.group(3) else "")
                    break
            CRASH["last"] = (gist + (f" (at {where[:120]})" if where else ""))[:300]
            CRASH_FILE.write_text("", encoding="utf-8")
    except OSError:
        pass
    try:
        CRASH["file"] = open(CRASH_FILE, "a", encoding="utf-8")
        faulthandler.enable(file=CRASH["file"], all_threads=True)
    except (OSError, RuntimeError, ValueError):
        pass

    def told(kind, value, tb):
        if kind is None or issubclass(kind, (KeyboardInterrupt, SystemExit)):
            return
        frames = traceback.extract_tb(tb)[-3:] if tb else []
        where = " < ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(frames))
        log(f"!! Error nothing caught: {kind.__name__}: {value}" + (f" (at {where})" if where else ""))

    old_hook = sys.excepthook

    def main_hook(kind, value, tb):
        try:
            told(kind, value, tb)
        except Exception:
            pass
        old_hook(kind, value, tb)

    sys.excepthook = main_hook

    old_thread_hook = threading.excepthook

    def thread_hook(args):
        try:
            if args.exc_type is not Stopped:
                told(args.exc_type, args.exc_value, args.exc_traceback)
        except Exception:
            pass
        old_thread_hook(args)          # (and what Python did with it before: printed, where there is a console)

    threading.excepthook = thread_hook


def crash_clean():
    """The macro is closing the normal way: whatever Python noted in crash.txt during this run wasn't a crash (it
    notes some of Windows' own hiccups that programs get over), so the next start has nothing to report."""
    try:
        if CRASH.get("file") is not None:
            CRASH["file"].truncate(0)
            CRASH["file"].flush()
    except (OSError, ValueError):
        pass
    try:      # closed while the screen reader had been loading for under a minute: that start didn't die there
        since = CRASH.get("ocr_since")
        if since is not None and mono() - since < 60:
            OCR_MARK.unlink()
    except OSError:
        pass


def ocr_load_watched():
    """ocr_engine(), with a mark on disk while it loads (v37): a start that dies in there leaves the mark behind, and
    the next start sees it. Two such starts in a row: the Health card turns red with the fix, and the log says so.
    (One alone gets a quiet line only. A window closed the normal way within the first minute of loading doesn't
    count at all: crash_clean takes the mark away; one closed after waiting longer than that was stuck, and counts.)"""
    died = 0
    try:
        if OCR_MARK.exists():
            died = int((OCR_MARK.read_text(encoding="utf-8").strip() or "1").split()[0])
    except (OSError, ValueError):
        died = 1
    CRASH["ocr_died"] = died
    if CRASH.get("last"):
        log(f"!! The macro crashed the last time: {CRASH['last']}")
    if died >= 2:
        log(f"!! The last {died} starts ended while the screen reader (OCR) was loading. " + OCR_FIX)
    elif died == 1:
        log("(the last start ended while the screen reader was loading: closed then, or it crashed)")
    try:
        OCR_MARK.write_text(f"{died + 1}", encoding="utf-8")
    except OSError:
        pass
    CRASH["ocr_since"] = mono()
    engine = ocr_engine()
    CRASH["ocr_since"] = None
    CRASH["ocr_died"] = 0           # (it loaded: the Health card has nothing to say about it)
    try:
        OCR_MARK.unlink()
    except OSError:
        pass
    return engine


def ocr_engine():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR(det_limit_type="max", intra_op_num_threads=2, inter_op_num_threads=1)
    return _ocr


def read_lines(img, det_max=None):
    """Reads an image; returns the short text lines found as (text, (x0, y0, x1, y1)), in reading order.
    det_max: a bigger finding size for tiny text (slower); default OCR_DET_MAX_SIDE.
    v38: with the Fast reader in use (READER), Windows' own reader does it; when that fails, this read is done
    by the Standard reader (and after three failures in a row Fast is left alone until the macro is reopened)."""
    if READER["use"] == "fast":
        try:
            lines = fast_lines(img, det_max)
            READER["fails"] = 0
            return lines
        except Exception as exc:
            fast_failed(exc)
    return standard_lines(img, det_max)


def exact_lines(img, det_max=None):
    """read_lines by the Standard reader, whatever reader is in use: for the few looks where a number has to be
    right and that come seldom (the tier list, "Wins left 14/15", the gem total). Windows' reader mixes digits
    up with letters there ("Tier ILI" for Tier 14, "14/1S", "57:OO": XinRosa's pictures and log, Dec 9); a small
    piece of the window read now and then by the Standard reader costs little, also on a slow PC."""
    return standard_lines(img, det_max)


def standard_lines(img, det_max=None):
    """read_lines by the Standard reader (RapidOCR): the one the macro has always had."""
    engine = ocr_engine()
    scale = min(1.0, (det_max or OCR_DET_MAX_SIDE) / max(img.shape[:2]))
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


def read_hud(img, read=None, fast=None):
    """The top bar ("Raid - Stage 1" and the enemies / time / area pills): the top-centre band, enlarged (the
    digits are small), read on its own. read: the reader to use (v38, for "Compare readers"); read_lines if None.
    fast: the Fast reader's way (the bar by its shapes); None = when the Fast reader is the one in use."""
    if fast is None:
        fast = read is None and READER["use"] == "fast"
    if fast:
        # v38: with the Fast reader the bar is told by its shapes (fast_hud): Windows' reader can't read its small
        # numbers. Where that can't be done (another window size, shapes that don't fit here) the Standard reader
        # reads the bar, as it always did.
        got = fast_hud(img, read)
        if got is not None:
            return got
        read = standard_lines
    read_lines = read or globals()["read_lines"]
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
        weak, got, got2 = [], read_lines(big), []
        hud["enemies"] = logic.enemies_from_lines(got, weak)
        if hud["enemies"] is None:
            # v28 (XinRosa's log: right before the 0 the skull was often unreadable for a second or more): a third
            # try on the pill in black and white (the white digit alone, the skull and the glow gone)
            gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
            _t, bw_img = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
            got2 = read_lines(cv2.cvtColor(bw_img, cv2.COLOR_GRAY2BGR))
            hud["enemies"] = logic.enemies_from_lines(got2, weak)
            if hud["enemies"] is None:
                # (for the log: what the reader made of the pill, so the next fix can be aimed)
                hud["skull_raw"] = "|".join(t.strip()[:8] for t, _r in (got + got2)[:4]) or "nothing"
        if weak and hud["enemies"] == 0:
            hud["enemies_weak"] = True
            hud["skull_raw"] = "|".join(t.strip()[:8] for t, _r in (got + got2)[:4])
    return hud, lines


# --- v38: the top bar by its shapes -------------------------------------------------------------------------------
# "Compare readers" on XinRosa's PC (Dec 9): Windows' reader reads the title and the buttons, but the small numbers in
# the top bar's pills (enemies left, the area counter) came out right in 5 of 31 pictures. They are always the same
# letters at the same place in the 1280x720 window, so with the Fast reader the bar isn't read as text at all:
#   - the title is one of four known pictures ("Raid - Stage 1 / 2 / 3", "Raid - Boss"), looked for where it always
#     is, with only the letters and their outline compared (the game behind them doesn't matter, nor how dark the
#     screen is: the card screen dims everything);
#   - in the skull pill and the area pill the bright pieces are the digits: each is compared with the known digits.
# A piece that fits no known digit well and clearly gives "not read" for that number (never a guess: a wrong 0 would
# say the area is cleared). On XinRosa's 26 pictures with a top bar it was never wrong, and right in 3 where the
# Standard reader read nothing. The shapes below were cut from those pictures (0 to 6 and "/"), the 7 from her first
# Curse City raid with the Fast reader (where it had come out as "not read", as it should).
# v41: the 8 and the 9 from her Marines pictures (Dec 10: marines_skull_8, two with a 9). Checked on all 122
# pictures kept so far (hers, Denn's): nothing that was told before is told differently, the smallest lead of a told
# digit over the next best is 0.24.
BAR_PILLS = {"skull": (540, 48, 569, 72), "area": (726, 48, 763, 72)}      # the text part of the two pills
BAR_GW, BAR_GH = 12, 16          # every piece is brought to this size before it is compared
BAR = {"shapes": None, "titles": None, "bad": False, "misses": 0, "told": False}
# how well a piece must fit: the title's picture; a digit's shape (a 0 more strictly); its lead over the next best
# shape; the stage's number at the end of the title and its lead over the other two numbers.
# v41 (Denn_8's 24 pictures: his PC draws the game's text a touch differently). Until V40 these were 0.85 / 0.82 /
# 0.90 / 0.12 and the stage was the title picture that fitted best as a whole. On his PC that left "Raid - Boss"
# unknown (it fits at 0.84), a 6 on the skull untold (0.80, the next best shape 0.63) and "Stage 3" ahead of "Stage 1"
# by 0.011 only, so his PC was sent back to the Standard reader for the whole bar (bar_weak). Now: 0.82 / 0.78 /
# 0.90 with a lead of 0.15 (wider than before: on the 160 pictures and clip frames kept so far the smallest lead of
# a told digit is 0.24 on hers and 0.17 on his, his 6), and the stage's number is told from the title's last
# characters alone (bar_stage), where
# the three titles really differ: its lead over the next number is 0.31 or more on XinRosa's pictures and 0.27 or
# more on his. With these, every one of his pictures is told as it is named, and nothing of hers is told differently.
BAR_NEED = {"title": 0.82, "char": 0.78, "zero": 0.90, "lead": 0.15, "stage": 0.80, "stage_lead": 0.15}
BAR_TAIL = 16           # the title's last columns: where its number stands
BAR_SHAPES_DATA = (
    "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"
)


def bar_load():
    """The known shapes, unpacked once: ({character: (shape, usual width)}, {title: (picture, which of its pixels
    count, (x, y) where it sits)})."""
    if BAR["shapes"] is None and not BAR["bad"]:
        try:
            obj = json.loads(zlib.decompress(base64.b64decode("".join(BAR_SHAPES_DATA))).decode())
            shapes, titles = {}, {}
            for ch, (b, w) in obj["g"].items():
                t = np.frombuffer(base64.b64decode(b), dtype=np.int8).astype(np.float32).reshape(BAR_GH, BAR_GW)
                t = t - t.mean()
                shapes[ch] = (t / float(np.linalg.norm(t)), float(w))
            for key, (shape, b, m, pos) in obj["t"].items():
                h, w = shape
                picture = np.frombuffer(base64.b64decode(b), dtype=np.uint8).reshape(h, w).copy()
                counts = (np.unpackbits(np.frombuffer(base64.b64decode(m), dtype=np.uint8))[:h * w].reshape(h, w) * 255).astype(np.uint8)
                titles[key] = (picture, counts, (int(pos[0]), int(pos[1])))
            BAR["shapes"], BAR["titles"] = shapes, titles
        except Exception as exc:
            BAR["bad"] = True
            log(f"(top bar shapes: couldn't be unpacked: {type(exc).__name__}: {exc})")
    return BAR["shapes"], BAR["titles"]


def bar_glyphs(gray, which, dx=0, dy=0):
    """The bright pieces in a pill's text part: [(x, y, w, h, shape)] left to right; None when there is no dark
    pill with bright text there."""
    x0, y0, x1, y1 = BAR_PILLS[which]
    g = gray[y0 + dy:y1 + dy, x0 + dx:x1 + dx].astype(np.float32)
    if g.shape != (y1 - y0, x1 - x0):
        return None
    lo, hi = np.percentile(g, 25), np.percentile(g, 99)
    if hi - lo < 30:
        return None
    mask = (g > (lo + hi) / 2).astype(np.uint8)
    n, lab, st, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    for k in range(1, n):
        x, y, w, h, a = (int(v) for v in st[k])
        if a < 4:
            continue
        p = np.clip((g[y:y + h, x:x + w] - lo) / max(1.0, hi - lo), 0, 1)
        p = cv2.resize(p, (BAR_GW, BAR_GH), interpolation=cv2.INTER_AREA)
        p = p - p.mean()
        norm = float(np.linalg.norm(p))
        out.append((x, y, w, h, p / norm if norm > 0 else p))
    out.sort(key=lambda t: t[0])
    return out


def bar_unmerge(gray, pieces, dx=0, dy=0):
    """v41: the area counter's first digit and its slash come out as ONE bright piece when they touch: the 2 of
    "2/3" on Denn_8's PC (two of his pictures), and "2/4" in XinRosa's Marines clip of Dec 10 whenever the orange
    roof stood behind the pill (3 seconds of it in stage 2). Exactly that case is cut apart here: two tall pieces,
    the first as wide as two characters, the second a character. The wide one is cut at its darkest column and the
    three pieces are given back, left to right; each still has to fit a known shape as well and as clearly as any
    other (bar_char), and together they have to make "digit/digit". None for anything else."""
    tall = [g for g in pieces if g[3] >= 8]
    if len(tall) != 2:
        return None
    (x, y, w, h, _p), last = tall[0], tall[1]
    if not (13 <= w <= 17 and 11 <= h <= 13 and 4 <= y <= 8 and 10 <= last[3] <= 13 and 4 <= last[1] <= 8
            and 3 <= last[2] <= 10 and last[0] >= x + w):
        return None
    x0, y0, x1, y1 = BAR_PILLS["area"]
    g = gray[y0 + dy:y1 + dy, x0 + dx:x1 + dx].astype(np.float32)
    lo, hi = np.percentile(g, 25), np.percentile(g, 99)
    sub = np.clip((g[y:y + h, x:x + w] - lo) / max(1.0, hi - lo), 0, 1)
    cut = int(np.argmin(sub.sum(axis=0)[5:w - 5])) + 5
    out = []
    for part, off in ((sub[:, :cut], 0), (sub[:, cut:], cut)):
        rows, cols = np.where(part.max(axis=1) > 0.5)[0], np.where(part.max(axis=0) > 0.5)[0]
        if len(rows) == 0 or len(cols) == 0:
            return None
        b = part[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
        if not (10 <= b.shape[0] <= 13 and 3 <= b.shape[1] <= 10):
            return None
        p = cv2.resize(b, (BAR_GW, BAR_GH), interpolation=cv2.INTER_AREA)
        p = p - p.mean()
        norm = float(np.linalg.norm(p))
        if norm <= 0:
            return None
        out.append((x + off + int(cols[0]), y + int(rows[0]), int(b.shape[1]), int(b.shape[0]), p / norm))
    return out + [last]


def bar_char(glyph, shapes):
    """The character a bright piece is, or None when no known shape fits it well and clearly."""
    _x, _y, w, _h, p = glyph
    scores = sorted(((float((t * p).sum()) - 0.08 * max(0.0, abs(w - tw) - 1), ch) for ch, (t, tw) in shapes.items()),
                    reverse=True)
    best, second = scores[0], scores[1]
    need = BAR_NEED["zero"] if best[1] == "0" else BAR_NEED["char"]      # (a wrong 0 would say "all enemies are down")
    return best[1] if best[0] >= need and best[0] - second[0] >= BAR_NEED["lead"] else None


def bar_title(gray, titles):
    """(key, how well it fits 0..1, (dx, dy) from its usual place) for the title picture that fits best, or None."""
    best = None
    for key, (picture, counts, (tx, ty)) in titles.items():
        h, w = picture.shape
        sx, sy = max(0, tx - 6), max(0, ty - 4)
        win = gray[sy:ty + h + 4, sx:tx + w + 6]
        if win.shape[0] < h or win.shape[1] < w:
            continue
        r = np.nan_to_num(cv2.matchTemplate(win, picture, cv2.TM_CCOEFF_NORMED, mask=counts), nan=-1.0, posinf=-1.0, neginf=-1.0)
        _mn, mx, _l, loc = cv2.minMaxLoc(r)
        if best is None or mx > best[1]:
            best = (key, float(mx), (loc[0] + sx - tx, loc[1] + sy - ty))
    return best


def bar_stage(gray, titles, dx=0, dy=0):
    """The stage's number (1, 2 or 3) told from the end of the title alone, or None when it isn't clear (see
    BAR_NEED). dx, dy: how far the title stands from its usual place (bar_title)."""
    scores = []
    for key in ("1", "2", "3"):
        picture, counts, (tx, ty) = titles[key]
        h, w = picture.shape
        t, m = picture[:, w - BAR_TAIL:], counts[:, w - BAR_TAIL:]
        x, y, best = tx + dx + w - BAR_TAIL, ty + dy, -1.0
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                win = gray[y + oy:y + oy + h, x + ox:x + ox + BAR_TAIL]
                if win.shape != t.shape:
                    continue
                r = np.nan_to_num(cv2.matchTemplate(win, t, cv2.TM_CCOEFF_NORMED, mask=m), nan=-1.0, posinf=-1.0, neginf=-1.0)
                best = max(best, float(r[0, 0]))
        scores.append((best, key))
    scores.sort(reverse=True)
    if scores[0][0] < BAR_NEED["stage"] or scores[0][0] - scores[1][0] < BAR_NEED["stage_lead"]:
        return None
    return int(scores[0][1])


def bar_shapes(img):
    """The top bar by its shapes: {"title", "area", "enemies", "timer": None} like logic.parse_hud gives (a number
    that can't be told is None), or None when no top bar is there, it is still sliding in, or this isn't the
    1280x720 window (then the bar has to be read as text)."""
    if img.shape[0] != FIXED_SIZE[1] or img.shape[1] != FIXED_SIZE[0]:
        return None
    shapes, titles = bar_load()
    if not shapes or not titles:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    t = bar_title(gray, titles)
    if t is None or t[1] < BAR_NEED["title"] or abs(t[2][0]) > 2 or abs(t[2][1]) > 2:
        return None
    key, _fit, (dx, dy) = t
    BAR["fit"] = _fit                    # (v40: how well the title fits on this PC, see fast_hud)
    if key != "boss":
        stage = bar_stage(gray, titles, dx, dy)      # (v41: the number by the title's end alone)
        if stage is None:
            return None
        key = str(stage)
    hud = {"title": ("boss",) if key == "boss" else ("stage", int(key)), "area": None, "enemies": None, "timer": None}
    for which in ("skull", "area"):
        pieces = bar_glyphs(gray, which, dx, dy)
        if not pieces:
            continue
        chars = [g for g in pieces if 10 <= g[3] <= 13 and 4 <= g[1] <= 8 and 3 <= g[2] <= 10]
        if len(chars) != len([g for g in pieces if g[3] >= 8]):
            chars = bar_unmerge(gray, pieces, dx, dy) if which == "area" else None     # (v41: "2/" in one piece)
            if not chars:
                continue                              # (something else bright in the pill: not believed)
        text = [bar_char(g, shapes) for g in chars]
        if not text or None in text:
            continue
        text = "".join(text)
        if which == "skull" and text.isdigit() and len(text) <= 2:
            hud["enemies"] = int(text)
        elif (which == "area" and len(text) == 3 and text[1] == "/" and text[0].isdigit() and text[2].isdigit()
              and 1 <= int(text[0]) <= int(text[2])):
            hud["area"] = (int(text[0]), int(text[2]))
    return hud


# --- v40: the tier list by its shapes -----------------------------------------------------------------------------
# The raid menu's list of tiers ("Tier 12", "Tier 13" ...) was read by the Standard reader at every step of the
# scroll: 4 to 6 s a look on a slow PC, up to 99 s to reach a tier the first time (Gosey's son's logs, Dec 9). In the
# 1280x720 window the names are always the same letters at the same place, so they are told by their shapes:
#   - the word "Tier" is looked for by its picture down the column where the names stand (and 42 pixels further
#     right, where a locked row's name stands behind its padlock);
#   - the bright pieces right after it are the number's digits, each compared with the ten known digits.
# The shapes were cut from XinRosa's pictures of Tier 1 to 18 (Dec 9: "crop it or do whatever you want"); on those
# and on her full screenshot every digit fits its own shape at 1.00 and the nearest other one (3 and 8) at 0.77.
# It only answers when it is sure: every row that should be in view was found, at least two of them, their numbers
# go up by one from row to row, an open row has its orange "Enemy Lv." line and a locked one doesn't. Anything else
# (another window size, a row that looks different, a digit that fits badly) and the list is read as before.
TIER_SHAPES_DATA = (
    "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"
)
TIER_AT = (675, 42)            # the word's left edge in the 1280x720 window; how much further right a locked row's stands
TIER_PITCH = 94                # one row to the next
TIER_VIEW = (262, 512)         # the word's top edge when the name is fully in view (under the header, above Select Raid)
TIER_FIT = (0.92, 0.95, 0.15)  # the word's picture; a digit's shape; its lead over the next best digit
TIER = {"word": None, "shapes": None, "bad": False, "told": False}


def tier_load():
    """The word's picture and the ten digits, unpacked once: (picture, {digit: (shape, usual width)}) or (None, None)."""
    if TIER["word"] is None and not TIER["bad"]:
        try:
            obj = json.loads(zlib.decompress(base64.b64decode("".join(TIER_SHAPES_DATA))).decode())
            h, w, b = obj["w"]
            word = np.frombuffer(base64.b64decode(b), dtype=np.uint8).reshape(int(h), int(w)).copy()
            shapes = {}
            for ch, (b, width) in obj["g"].items():
                t = np.frombuffer(base64.b64decode(b), dtype=np.int8).astype(np.float32).reshape(BAR_GH, BAR_GW)
                t = t - t.mean()
                shapes[ch] = (t / float(np.linalg.norm(t)), float(width))
            if len(shapes) != 10:
                raise ValueError("not ten digits")
            TIER["word"], TIER["shapes"] = word, shapes
        except Exception as exc:
            TIER["bad"] = True
            log(f"(tier list shapes: couldn't be unpacked: {type(exc).__name__}: {exc})")
    return TIER["word"], TIER["shapes"]


def tier_digits(gray, wx, wy, shapes):
    """The number written after the word found at (wx, wy): (the number, x where it ends) or None when it can't
    be told for sure."""
    x0, y0 = wx + 58, wy
    box = gray[y0:y0 + 25, x0:x0 + 46]
    if box.shape != (25, 46):
        return None
    n, _lab, st, _c = cv2.connectedComponentsWithStats((box > 170).astype(np.uint8), connectivity=8)
    pieces = sorted((tuple(int(v) for v in st[k]) for k in range(1, n) if st[k][4] >= 8), key=lambda t: t[0])
    if not 1 <= len(pieces) <= 2:
        return None                                   # (something else bright there: not believed)
    text, end = "", 0
    for i, (x, y, w, h, _a) in enumerate(pieces):
        if not (19 <= h <= 23 and 1 <= y <= 3 and 7 <= w <= 17):
            return None
        if (i == 0 and not 4 <= x <= 6) or (i == 1 and not 1 <= x - end <= 4):
            return None                               # (not where a digit stands after the word / after the first digit)
        p = cv2.resize(box[y:y + h, x:x + w].astype(np.float32) / 255.0, (BAR_GW, BAR_GH), interpolation=cv2.INTER_AREA)
        p = p - p.mean()
        norm = float(np.linalg.norm(p))
        if norm <= 0:
            return None
        p = p / norm
        scores = sorted(((float((t * p).sum()) - 0.08 * max(0.0, abs(w - tw) - 1), ch) for ch, (t, tw) in shapes.items()),
                        reverse=True)
        if scores[0][0] < TIER_FIT[1] or scores[0][0] - scores[1][0] < TIER_FIT[2]:
            return None
        text += scores[0][1]
        end = x + w
    if text[0] == "0":
        return None
    return int(text), x0 + end


def tier_shapes(img):
    """The tier list's rows by their shapes: {tier: ((x, y) of its name in the picture, locked)}, or None when this
    isn't the 1280x720 window or it can't be told for sure (the list is read as text then). See the rules above."""
    if img is None or img.ndim != 3 or img.shape[0] != FIXED_SIZE[1] or img.shape[1] != FIXED_SIZE[0]:
        return None
    word, shapes = tier_load()
    if word is None or not shapes:
        return None
    gray = cv2.cvtColor(np.ascontiguousarray(img[..., :3]), cv2.COLOR_BGR2GRAY)
    hh, ww = word.shape
    x_lo, x_hi = TIER_AT[0] - 3, TIER_AT[0] + TIER_AT[1] + 3
    y_lo, y_hi = TIER_VIEW
    r = cv2.matchTemplate(gray[y_lo:y_hi + hh, x_lo:x_hi + ww], word, cv2.TM_CCOEFF_NORMED)
    r = np.nan_to_num(r, nan=-1.0, posinf=-1.0, neginf=-1.0)
    found = []
    for _ in range(6):
        _mn, mx, _l, loc = cv2.minMaxLoc(r)
        if mx < TIER_FIT[0]:
            break
        found.append((loc[1] + y_lo, loc[0] + x_lo))
        r[max(0, loc[1] - 40):loc[1] + 41, :] = -1.0
    found.sort()
    if len(found) < 2:
        return None
    rows, last = {}, None
    for wy, wx in found:
        dx = wx - TIER_AT[0]
        if abs(dx) <= 2:
            locked = False
        elif abs(dx - TIER_AT[1]) <= 2:
            locked = True
        else:
            return None                               # (the word stands where neither kind of row has it)
        got = tier_digits(gray, wx, wy, shapes)
        if got is None:
            return None
        tier, end = got
        if not 1 <= tier <= 60:
            return None
        if wy <= 455:                                 # (the line under the name is in full view: it must agree)
            hsv = cv2.cvtColor(np.ascontiguousarray(img[wy + 30:wy + 50, wx:wx + 130, :3]), cv2.COLOR_BGR2HSV)
            orange = int((cv2.inRange(hsv, (8, 120, 150), (28, 255, 255)) > 0).sum())
            if (not locked and orange < 300) or (locked and orange > 30):
                return None
        if last is not None:
            steps = (wy - last[0]) / TIER_PITCH
            if abs(steps - 1) > 0.04 or tier != last[1] + 1 or (last[2] and not locked):
                return None                           # (a row between them wasn't found, or the numbers don't go up by one)
        last = (wy, tier, locked)
        rows[tier] = (((wx + end) // 2, wy + hh // 2), locked)
    first, final = found[0][0], found[-1][0]
    if first - TIER_PITCH >= y_lo + 2 or final + TIER_PITCH <= y_hi - 2:
        return None                                   # (a row that should be in view above / below wasn't found)
    return rows


def tier_rows_quick(sct, rect):
    """tier_lines by the shapes: {tier: (screen point, locked)}, or None (not sure: the list is read as text)."""
    if (rect["width"], rect["height"]) != FIXED_SIZE:
        return None
    try:
        got = tier_shapes(grab(sct, rect))
    except Stopped:
        raise
    except Exception:
        return None
    if got is None:
        return None
    if not TIER["told"]:
        TIER["told"] = True
        log("(tier list: its rows are told by their shapes, without reading; read as text only where that isn't sure)")
    TIER_LOCKS.clear()
    TIER_LOCKS.update({t: "a padlock in front of its name" for t, (_pt, locked) in got.items() if locked})
    return {t: ((rect["left"] + x, rect["top"] + y), locked) for t, ((x, y), locked) in got.items()}


def bar_as_lines(hud):
    """The bar read by its shapes, as the text lines a reader would have given (for the log and "shot")."""
    title = hud.get("title")
    lines = [("Raid - Boss" if title and title[0] == "boss" else f"Raid - Stage {title[1]}", (580, 20, 700, 42))] if title else []
    if hud.get("enemies") is not None:
        lines.append((str(hud["enemies"]), BAR_PILLS["skull"]))
    if hud.get("area"):
        lines.append((f"{hud['area'][0]}/{hud['area'][1]}", BAR_PILLS["area"]))
    return lines


# v40 (Denn_8's pictures, Dec 10: 24 screenshots his macro kept in Curse City). On his PC the game's text is drawn
# a little differently: the bar's title fits its known picture at 0.88-0.90 where XinRosa's 52 pictures fit at
# 0.97-1.00 (one frame in Fire Clan at 0.90), and Mane's PC behaves like hers. That is enough to break the shapes
# there: "Raid - Boss" fits at 0.837, under the 0.85 it needs (so every boss stage waited for the Standard backup:
# 25 s on his PC); the 2 of "2/3" touches the slash and can't be told (his Marines stages stood 20 s at area 2);
# a 6 on the skull fits at 0.80; and "Stage 3" beats "Stage 1" by only 0.01. A PC whose first BAR_WEAK_LOOKS
# titles all fit under BAR_WEAK_GOOD draws the text that way: there the Standard reader reads the top bar for the
# rest of the run, as it did before v38 (a small piece of the window; everything else stays on Fast). One title
# fitting at BAR_WEAK_GOOD or better settles that the shapes fit this PC, for the whole run.
# v41: with the wider limits and the stage's number told from the title's end (BAR_NEED, bar_stage), a PC like his
# is told right by the shapes: every one of his 24 pictures comes out as it is named. So the line below which a PC
# is handed back to the Standard reader moves from 0.95 down to 0.86 (his titles: 0.88 to 0.90): only a PC that
# fits worse than his still goes that way.
BAR_WEAK_GOOD = 0.86
BAR_WEAK_LOOKS = 20
BAR_WEAK = {"n": 0, "good": False, "off": False, "best": 0.0}


def bar_weak(fit):
    """Counts how well the bar's title fits on this PC (see above). True from the look on which the shapes are
    given up for this run."""
    if BAR_WEAK["good"] or fit is None:
        return False
    BAR_WEAK["best"] = max(BAR_WEAK["best"], float(fit))
    if fit >= BAR_WEAK_GOOD:
        BAR_WEAK["good"] = True
        return False
    BAR_WEAK["n"] += 1
    if BAR_WEAK["n"] < BAR_WEAK_LOOKS:
        return False
    BAR_WEAK["off"] = True
    log(f"(top bar: on this PC the game's text is drawn a little differently (the bar's title fits its picture at "
        f"{BAR_WEAK['best']:.2f} at best in {BAR_WEAK['n']} looks; {BAR_WEAK_GOOD} or more is needed): the Standard "
        "reader reads the top bar for the rest of this run. Send me this line.)")
    return True


def fast_hud(img, read=None):
    """read_hud with the Fast reader in use: (hud, lines), or None when the Standard reader has to read the bar.
    The bar by its shapes; where they find none, Windows' reader has a look at the band: no title there either means
    there is no bar. A title it reads where the shapes found none, three looks in a row: on this PC (or in this
    raid) the bar doesn't look as the shapes know it, and the Standard reader reads the bar from then on."""
    if img.shape[0] != FIXED_SIZE[1] or img.shape[1] != FIXED_SIZE[0]:
        return None
    if BAR_WEAK["off"]:
        return None
    hud = bar_shapes(img)
    if hud is not None:
        if bar_weak(BAR.get("fit")):
            return None
        BAR["misses"] = 0
        return hud, bar_as_lines(hud)
    if BAR["misses"] >= 3:
        return None
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(0.33 * w), int(0.02 * h), int(0.67 * w), int(0.16 * h)
    band = cv2.resize(img[y0:y1, x0:x1], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    try:
        lines = (read or fast_lines)(band)
    except Exception as exc:
        fast_failed(exc)
        return None
    if logic.parse_hud(lines)["title"] is None:
        BAR["misses"] = 0
        return logic.parse_hud([]), lines
    BAR["misses"] += 1                  # (a title is there, its shapes aren't: the bar sliding in, for a look or two)
    if BAR["misses"] >= 3 and not BAR["told"]:
        BAR["told"] = True
        log("(top bar: Windows' reader sees its title, but its shapes don't fit on this PC or in this raid: the "
            "Standard reader reads the top bar from here on. Send me this line.)")
    return (logic.parse_hud([]), lines) if BAR["misses"] < 3 else None


# --- v38: the "Fast" reader ---------------------------------------------------------------------------------------
# "Standard" is the reader the macro has always had (RapidOCR): accurate, but heavy: on a slow laptop one look at the
# screen takes 3 to 80 seconds (Gosey's son, ShallowGamer, MINH, Mane: Dec 8) and it takes the processor away from
# the game. "Fast" is the text reader that comes with Windows (Windows.Media.Ocr): far lighter.
#   - Python reaches it through the "winrt" packages (PyPI, the place the macro's other packages come from); the
#     macro gets them by itself, once (fast_prepare). Windows must have its English reading pack ("no_language").
#   - Everything that talks to Windows' reader runs in ONE thread of its own (fast_worker): the reader's answers
#     are awaited there with an event loop of its own, whatever thread asked.
#   - It gives words with their places, a line being everything on one height: the pieces of a line that stand far
#     apart (the three pills of the top bar, two buttons side by side) are cut apart again (fast_group), so the
#     rest of the macro gets what the Standard reader gives: one (text, place) per piece of text.
READER = {"use": "standard",        # the reader read_lines uses right now: "standard" / "fast"
          "state": "off",           # Fast: "off" (not looked at yet), "installing", "ready", "no_package",
                                    #       "no_language", "error"
          "note": "",               # a sentence for the page and the log about that state
          "lang": None, "version": None, "fails": 0, "told": None, "jobs": None, "thread": None,
          "tried_install": False, "comparing": False, "lock": threading.Lock(), "lang_ask": False,
          "lang_default_done": False,       # v40: the "Fast is the default" question was answered in this run
          # v39: the install of Windows' English reading pack, as the page shows it: "state" None (never started),
          # "asking" (Windows' question is up), "installing", "checking", then how it ended: "ready", "reopen",
          # "restart", "declined", "failed"; "text" a sentence about it; "n" goes up with every change;
          # "fast": Fast was picked when it was started (the page's choice follows once it is ready)
          "lang_job": {"state": None, "text": "", "n": 0, "fast": False},
          # v39: "Check again" on the page: what it found ("n" goes up when a check has ended)
          "check": {"n": 0, "text": "", "ok": False}}
FAST_PACKAGES = ("winrt-runtime", "winrt-Windows.Foundation", "winrt-Windows.Foundation.Collections",
                 "winrt-Windows.Globalization", "winrt-Windows.Graphics.Imaging", "winrt-Windows.Media.Ocr",
                 "winrt-Windows.Storage.Streams")
FAST_MODULES = ("winrt.windows.foundation", "winrt.windows.foundation.collections", "winrt.windows.globalization",
                "winrt.windows.graphics.imaging", "winrt.windows.media.ocr", "winrt.windows.storage.streams")
FAST_SIDE = 3840            # the picture is enlarged until its longer side is about this: the game window 3x
                            # ("Compare readers", Dec 9: at 2x Windows' reader missed buttons, at 3x 1 picture in 31)
FAST_MAX_SCALE = 3.0
FAST_GAP = 1.0              # words further apart than this many text heights are two pieces of text
FAST_TIMEOUT = 20.0         # seconds one read may take before it counts as failed
FAST_LANG_FIX = 'Add-WindowsCapability -Online -Name "Language.OCR~~~en-US~0.0.1.0"'


class FastError(Exception):
    """The Fast reader couldn't do it (its .args[0] is one of READER's states, or a sentence)."""


def fast_worker():
    """The thread that talks to Windows' reader. Jobs: ("open", None, box) loads the packages and makes the
    reader; ("read", (bytes, w, h), box) reads one picture. The answer (or the error) goes into the job's box."""
    import asyncio
    mods, engine, loop = None, None, None
    while True:
        kind, arg, box = READER["jobs"].get()
        try:
            if kind == "open":
                import importlib
                importlib.invalidate_caches()
                loaded = {name.rsplit(".", 1)[-1]: importlib.import_module(name) for name in FAST_MODULES}
                try:                                  # (older "winrt" packages want this said; newer ones do it)
                    runtime = importlib.import_module("winrt.runtime")
                    runtime.init_apartment(runtime.ApartmentType.MULTI_THREADED)
                except Exception:
                    pass
                made, tag = fast_open(loaded)
                if loop is None:
                    loop = asyncio.new_event_loop()
                mods, engine = loaded, made
                box["out"] = tag
            elif kind == "read":
                if engine is None:
                    raise FastError("not open")
                box["out"] = fast_recognize(mods, engine, loop, *arg)
        except BaseException as exc:                  # (the asker gets it: nothing may end this thread)
            box["err"] = exc
        finally:
            box["done"].set()


def fast_open(mods):
    """Windows' reader for English: (the reader, its language tag). FastError("no_language") when Windows has no
    English reading pack."""
    ocr, language = mods["ocr"].OcrEngine, mods["globalization"].Language
    for tag in ("en-US", "en-GB", "en"):
        try:
            lang = language(tag)
            if ocr.is_language_supported(lang):
                engine = ocr.try_create_from_language(lang)
                if engine is not None:
                    return engine, tag
        except Exception:
            continue
    try:                                              # (any other English this Windows has)
        for lang in list(ocr.available_recognizer_languages):
            tag = str(lang.language_tag)
            if tag.lower().startswith("en"):
                engine = ocr.try_create_from_language(lang)
                if engine is not None:
                    return engine, tag
    except Exception:
        pass
    raise FastError("no_language")


def fast_recognize(mods, engine, loop, data, w, h):
    """One picture (RGBA bytes) read by Windows' reader: a list of lines, each a list of words
    (text, x, y, width, height) in the picture's own pixels."""
    import asyncio
    writer = mods["streams"].DataWriter()
    writer.write_bytes(data)
    imaging = mods["imaging"]
    bitmap = imaging.SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), imaging.BitmapPixelFormat.RGBA8, w, h)
    try:
        op = engine.recognize_async(bitmap)

        async def wait():
            return await op
        try:
            result = loop.run_until_complete(asyncio.wait_for(wait(), FAST_TIMEOUT))
        except TypeError:                             # (a "winrt" whose answers can't be awaited: asked the plain way)
            t0 = time.perf_counter()
            while int(op.status) == 0:                # 0 = still working
                if time.perf_counter() - t0 > FAST_TIMEOUT:
                    raise FastError("Windows' reader didn't answer") from None
                time.sleep(0.002)
            result = op.get_results()
        lines = []
        for line in result.lines:
            words = []
            for word in line.words:
                r = word.bounding_rect
                words.append((str(word.text), float(r.x), float(r.y), float(r.width), float(r.height)))
            lines.append(words)
        return lines
    finally:
        try:
            bitmap.close()
        except Exception:
            pass


def fast_ask(kind, arg=None, timeout=FAST_TIMEOUT + 5):
    """A job for the reader's thread (started here the first time), waited for. Raises what the job raised."""
    with READER["lock"]:
        if READER["thread"] is None or not READER["thread"].is_alive():
            READER["jobs"] = queue.Queue()
            READER["thread"] = threading.Thread(target=fast_worker, daemon=True, name="fast-reader")
            READER["thread"].start()
    box = {"done": threading.Event(), "out": None, "err": None}
    READER["jobs"].put((kind, arg, box))
    if not box["done"].wait(timeout):
        raise FastError("Windows' reader didn't answer")
    if box["err"] is not None:
        raise box["err"]
    return box["out"]


def fast_group(lines, scale=1.0, gap=FAST_GAP):
    """Windows' reader's lines of words -> what the macro reads with: [(text, (x0, y0, x1, y1))], top to bottom,
    in the pixels of the picture before it was enlarged by `scale`. A line is cut where two words stand more than
    `gap` text heights apart."""
    out = []
    for words in lines:
        words = sorted((w for w in words if w[0].strip() and w[3] > 0 and w[4] > 0), key=lambda w: w[1])
        if not words:
            continue
        height = max(w[4] for w in words)
        run = [words[0]]
        for w in words[1:]:
            if w[1] - (run[-1][1] + run[-1][3]) > gap * height:
                out.append(run)
                run = [w]
            else:
                run.append(w)
        out.append(run)
    pieces = []
    for run in out:
        x0, y0 = min(w[1] for w in run), min(w[2] for w in run)
        x1, y1 = max(w[1] + w[3] for w in run), max(w[2] + w[4] for w in run)
        pieces.append((" ".join(w[0].strip() for w in run),
                       (int(x0 / scale), int(y0 / scale), int(math.ceil(x1 / scale)), int(math.ceil(y1 / scale)))))
    # (reading order as the Standard reader gives it: top to bottom, and left to right on about the same height)
    pieces.sort(key=lambda p: (p[1][1], p[1][0]))
    for i in range(len(pieces) - 1):
        for j in range(i, -1, -1):
            a, b = pieces[j], pieces[j + 1]
            if abs(b[1][1] - a[1][1]) < 10 and b[1][0] < a[1][0]:
                pieces[j], pieces[j + 1] = b, a
            else:
                break
    return pieces


def fast_scale(shape, det_max=None, scale=None):
    """How much a picture is enlarged before Windows' reader gets it: its longer side to about FAST_SIDE (half as
    much again for tiny text, det_max), never smaller than it is, FAST_MAX_SCALE at most."""
    if scale:
        return float(scale)
    side = FAST_SIDE * (1.5 if det_max and det_max > OCR_DET_MAX_SIDE else 1.0)
    return min(FAST_MAX_SCALE, max(1.0, side / max(shape[:2])))


def fast_lines(img, det_max=None, scale=None):
    """read_lines by the Fast reader. Raises FastError (or what Windows' reader raised) when it can't."""
    if READER["state"] != "ready":
        raise FastError(READER["state"])
    k = fast_scale(img.shape, det_max, scale)
    big = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC) if k != 1.0 else img
    if big.ndim == 2:
        rgba = cv2.cvtColor(big, cv2.COLOR_GRAY2RGBA)
    elif big.shape[2] == 4:
        rgba = cv2.cvtColor(big, cv2.COLOR_BGRA2RGBA)
    else:
        rgba = cv2.cvtColor(big, cv2.COLOR_BGR2RGBA)
    h, w = rgba.shape[:2]
    return fast_group(fast_ask("read", (rgba.tobytes(), w, h)), k)


def fast_failed(exc):
    """A read by the Fast reader failed: said once, and after three in a row the Standard reader does all the
    reading until the macro is opened again (the page shows why)."""
    READER["fails"] += 1
    what = exc.args[0] if isinstance(exc, FastError) and exc.args else f"{type(exc).__name__}: {exc}"
    if READER["told"] != what:
        READER["told"] = what
        log(f"(Fast reader: a read failed ({what}): the Standard reader did this one)")
    if READER["fails"] >= 3 and READER["use"] == "fast":
        READER["use"] = "standard"
        READER["state"], READER["note"] = "error", f"it failed three times in a row ({what}): Standard is used until the macro is opened again"
        log(f"!! Fast reader: three reads in a row failed ({what}). The Standard reader is used until the macro is "
            "opened again.")


def fast_install():
    """Gets the packages Windows' reader is reached through, into the macro's own Python (pip, the way setup.ps1
    gets the others). True when pip said it worked. Once per run of the macro at most."""
    if READER["tried_install"] or os.name != "nt":
        return False
    READER["tried_install"] = True
    READER["state"], READER["note"] = "installing", "downloading Windows' reader helper (once, a few MB)"
    log("Fast reader: getting what it needs to use Windows' own text reader (once, a few MB)...")
    try:
        done = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                               "--only-binary=:all:", *FAST_PACKAGES],
                              capture_output=True, text=True, errors="replace", timeout=420,
                              creationflags=0x08000000)                                    # CREATE_NO_WINDOW
    except Exception as exc:
        log(f"(Fast reader: the download couldn't be started: {type(exc).__name__}: {exc})")
        return False
    if done.returncode != 0:
        last = [ln.strip() for ln in ((done.stderr or "") + "\n" + (done.stdout or "")).splitlines() if ln.strip()]
        log("(Fast reader: the download didn't work" + (f": {last[-1][:300]}" if last else "") + ")")
        return False
    return True


FAST_LANG_CAP = "Language.OCR~~~en-US~0.0.1.0"
LANG_RUNNING = ("asking", "installing", "checking")
# Why Windows refused, in plain words, by the code its installer ended with (the ones seen most for a language pack).
LANG_CODES = {
    0x800F0954: "this PC gets its Windows updates from a company or school server that doesn't offer it",
    0x800F0950: "Windows couldn't get the pack from Windows Update",
    0x800F081F: "Windows couldn't find the pack's files (Windows Update isn't reachable from this PC)",
    0x800F0906: "Windows couldn't download the pack (check the internet connection, a VPN or a firewall)",
    0x8024402C: "Windows Update couldn't be reached (check the internet connection, a VPN or a firewall)",
    0x80072EE2: "Windows Update didn't answer in time (check the internet connection)",
    0x80072EE7: "Windows Update couldn't be reached (check the internet connection)",
    0x80072EFD: "Windows Update couldn't be reached (check the internet connection, a VPN or a firewall)",
    0x80070005: "Windows said this account isn't allowed to install it",
    5: "Windows said this account isn't allowed to install it",
    740: "it wasn't started as administrator",
    87: "this Windows is too old for it",
}
LANG_SETTLE = [4, 3.0, 200]      # looks after the installer ended, seconds between them, looks when it gave no code
LANG_BY_HAND = ("By hand: Windows Settings > Time & language > Language & region > Add a language > English (United "
                "States), with \"Optical character recognition\" ticked; or PowerShell as administrator:  ")


def lang_code_text(code):
    """A sentence for the code Windows' installer ended with."""
    code = int(code) & 0xFFFFFFFF
    shown = f"0x{code:08X}" if code > 0xFFFF else str(code)
    return LANG_CODES.get(code, "Windows refused") + f" (code {shown})"


def lang_tool():
    """Windows' own installer for its optional parts (DISM), as this program has to start it: (path, arguments).
    (From a 32-bit Python on 64-bit Windows "System32" would give the 32-bit one, which can't do this: Sysnative.)"""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    native = os.path.join(root, "Sysnative", "dism.exe")
    exe = native if os.path.exists(native) else os.path.join(root, "System32", "dism.exe")
    return exe, f"/Online /Add-Capability /CapabilityName:{FAST_LANG_CAP} /NoRestart"


def lang_run_elevated(exe, args, started=None, timeout=1500.0):
    """Starts `exe` as administrator (Windows asks first) without a window, waits for it to end. Returns
    ("declined", None) when the question was answered No, ("nostart", Windows' error) when it couldn't be started,
    ("timeout", None) when it didn't end in `timeout` seconds, ("done", its exit code) otherwise (the code is None
    when Windows gave no handle to wait on). `started` is called once it runs."""
    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(Info)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    info = Info()
    info.cbSize = ctypes.sizeof(Info)
    info.fMask = 0x00000040 | 0x00000400          # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI
    info.lpVerb, info.lpFile, info.lpParameters, info.nShow = "runas", exe, args, 0      # (0: no window)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        err = ctypes.get_last_error()
        return ("declined", None) if err == 1223 else ("nostart", err)       # (1223: the question was answered No)
    if started:
        started()
    handle = info.hProcess
    if not handle:
        return "done", None
    try:
        t_end = time.monotonic() + timeout
        while kernel32.WaitForSingleObject(handle, 500) == 0x102:            # (0x102: still running)
            if time.monotonic() > t_end:
                return "timeout", None
        code = wintypes.DWORD(0)
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return "done", None
        return "done", int(code.value)
    finally:
        kernel32.CloseHandle(handle)


def lang_job_set(state, text):
    job = READER["lang_job"]
    job.update(state=state, text=text, n=job["n"] + 1)


def fast_lang_install(fast=False, on_ready=None):
    """v39: Windows' English reading pack, installed from start to end by the macro: Windows asks for permission
    once, its own installer runs without a window, the macro waits for it, looks whether the Fast reader is ready
    and says how it went (READER["lang_job"], the log). False when an install is running already. `fast`: the Fast
    reader was picked; `on_ready` is called once it is ready (the page's code switches to it).
    (V38 opened a PowerShell window that said "Done. Restart the PC" whatever had happened: a user restarted for
    nothing after Windows had refused, XinRosa's call of Dec 9.)"""
    with READER["lock"]:
        if READER["lang_job"]["state"] in LANG_RUNNING:
            return False
        READER["lang_job"]["fast"] = bool(fast)
        lang_job_set("asking", "Windows is asking for permission: answer Yes")
    threading.Thread(target=lang_job_run, args=(on_ready,), daemon=True, name="lang-install").start()
    return True


def lang_job_run(on_ready=None):
    try:
        lang_job_do(on_ready)
    except Exception as exc:
        lang_job_set("failed", f"the install stopped ({type(exc).__name__}: {str(exc)[:120]}). " + LANG_BY_HAND + FAST_LANG_FIX)
        log(f"Fast reader: Windows' English reading pack: the install stopped ({type(exc).__name__}: {str(exc)[:200]})")


def lang_job_do(on_ready=None):
    exe, args = lang_tool()
    log("Fast reader: Windows' English reading pack: installing it (Windows asks for permission once; a minute or "
        "two, nothing to do meanwhile).")
    how, code = lang_run_elevated(exe, args, started=lambda: lang_job_set(
        "installing", "Installing Windows' English reading pack: a minute or two, nothing to do meanwhile"))
    if how == "declined":
        lang_job_set("declined", "Not installed: Windows' question was answered No (or this account may not install "
                                 "things on this PC). Press Install to try again")
        log("Fast reader: Windows' English reading pack: not installed, Windows' question was answered No.")
        return
    if how == "nostart":
        lang_job_set("failed", "Windows couldn't start its installer (" + lang_code_text(code) + "). " + LANG_BY_HAND + FAST_LANG_FIX)
        log(f"Fast reader: Windows' English reading pack: Windows couldn't start its installer ({lang_code_text(code)}).")
        lang_failed_keep()
        return
    if how == "timeout":
        lang_job_set("failed", "Windows' installer is still running after 25 minutes: leave it, and press Check again "
                               "later")
        log("Fast reader: Windows' English reading pack: Windows' installer is still running after 25 minutes.")
        return
    lang_job_set("checking", "Windows' installer has ended: looking whether the Fast reader is ready")
    fast_prepare(install=True)
    # Windows can need a few seconds before it offers a pack it just installed. (No exit code: Windows gave nothing
    # to wait on, so the installer may still be running: looked at for ten minutes.)
    for _ in range(LANG_SETTLE[0] if code is not None else LANG_SETTLE[2]):
        if READER["state"] != "no_language":
            break
        time.sleep(LANG_SETTLE[1])
        fast_prepare(install=True)
    good = code in (0, 3010) or code is None
    if READER["state"] == "ready":
        PICK["told"] = None          # (a slow PC the macro wanted to switch: it does on the next slow looks)
        lang_job_set("ready", "Windows' English reading pack is installed: the Fast reader is ready")
        log("Fast reader: Windows' English reading pack is installed: the Fast reader is ready. No restart needed.")
        if on_ready:
            on_ready()
    elif READER["state"] == "no_language" and good:
        if code == 3010:
            lang_job_set("restart", "Installed. Windows needs a restart to finish it: restart the PC, then open the "
                                    "macro again")
            log("Fast reader: Windows' English reading pack is installed; Windows needs a restart to finish it.")
        else:
            lang_job_set("reopen", "Installed. Close the macro and open it again. (If this still shows then, restart "
                                   "the PC once.)")
            log("Fast reader: Windows' English reading pack is installed, but this run of the macro doesn't see it "
                "yet: close the macro and open it again (restart the PC if it still isn't seen).")
    elif READER["state"] == "no_language":
        why = lang_code_text(code)
        lang_job_set("failed", f"Not installed: {why}. " + LANG_BY_HAND + FAST_LANG_FIX)
        log(f"!! Fast reader: Windows' English reading pack wasn't installed: {why}. Send me this line.")
        lang_failed_keep()
    else:
        lang_job_set("failed", "The pack is there, but the Fast reader isn't ready: " + (READER["note"] or READER["state"]))
        log(f"Fast reader: Windows' English reading pack is there, but the Fast reader isn't ready ({READER['note'] or READER['state']}).")


def fast_recheck():
    """v39, "Check again" on the page: looks again whether the Fast reader is ready and says what it found
    (V38's button only wrote "Looking again...")."""
    fast_prepare(install=True)
    ok = READER["state"] == "ready"
    READER["check"] = {"n": READER["check"]["n"] + 1, "ok": ok,
                       "text": "The Fast reader is ready" if ok else
                               "Still not ready: " + (READER["note"] or READER["state"])}


def fast_prepare(install=True):
    """Makes the Fast reader ready, or says in READER why it isn't: the packages (downloaded once when `install`),
    then Windows' English reading pack. Then the reader the settings ask for is put to use (reader_apply)."""
    try:
        try:
            READER["lang"] = fast_ask("open", timeout=120)
        except ImportError:
            if not (install and fast_install()):
                raise
            READER["lang"] = fast_ask("open", timeout=120)
        try:
            from importlib import metadata
            READER["version"] = metadata.version("winrt-runtime")
        except Exception:
            READER["version"] = None
        READER["state"], READER["note"], READER["fails"], READER["told"] = "ready", f"Windows' reader, {READER['lang']}", 0, None
        log(f"Fast reader: ready (Windows' own text reader, language {READER['lang']}"
            + (f", helper {READER['version']}" if READER["version"] else "") + ")")
    except ImportError as exc:
        READER["state"] = "no_package"
        READER["note"] = ("its helper isn't installed and couldn't be downloaded (internet needed once); the macro "
                          "tries again the next time it is opened")
        log(f"(Fast reader: not ready: {READER['note']} [{type(exc).__name__}: {str(exc)[:160]}])")
    except FastError as exc:
        if exc.args and exc.args[0] == "no_language":
            READER["state"] = "no_language"
            READER["note"] = "Windows has no English reading pack on this PC"
            log("Fast reader: not ready: Windows has no English reading pack on this PC. Customize > Screen reader > "
                f"Install adds it (or by hand: PowerShell as administrator, then  {FAST_LANG_FIX} ).")
        else:
            READER["state"], READER["note"] = "error", str(exc.args[0] if exc.args else exc)
            log(f"(Fast reader: not ready: {READER['note']})")
    except Exception as exc:
        READER["state"], READER["note"] = "error", f"{type(exc).__name__}: {str(exc)[:200]}"
        log(f"(Fast reader: not ready: {READER['note']})")
    reader_default()
    reader_apply(SHARED.get("cfg") or {}, quiet=True)


# v40 (XinRosa, Dec 9: "next update lets make Fast default for eveyone"; her answers: "Everyone, once" and, for a PC
# without Windows' English reading pack, "Standard + offer install"): the Fast reader is the default. Once per PC,
# the first time the Fast reader is ready there, the macro switches to it: a new install, and whoever was on
# Standard before, also by their own choice. READER_V40_KEY in config.json says it was done, so going back to
# Standard afterwards (Undo, or the choice on the Customize page) stays. A PC without the pack keeps Standard and
# the page offers the install; the switch follows whenever the Fast reader gets ready there. Called by
# fast_prepare, when the Fast reader's state is known.
# (XinRosa, Dec 10, after a member's log with 17 s a look on Standard and no pack: "everyone shud be on Fast ...
#  even if they have to install something from a pop up".) The install is offered every time the macro is opened
# until the pack is there, once a run. It stops only on a PC where an install was tried and Windows couldn't do it
# (READER_ASKED_KEY in config.json): asking again there helps nobody; the Customize page keeps its Install button
# and says why it failed.
READER_V40_KEY = "reader_v40"
READER_ASKED_KEY = "reader_lang_asked"


def lang_failed_keep():
    """Windows couldn't install its English reading pack on this PC: remembered, so the V40 question isn't put
    again at every start (see above)."""
    cfg = SHARED.get("cfg")
    if isinstance(cfg, dict):
        cfg[READER_ASKED_KEY] = True
    try:
        save_user_config({READER_ASKED_KEY: True})
    except Exception:
        pass


def reader_default():
    cfg = SHARED.get("cfg")
    if not isinstance(cfg, dict) or cfg.get(READER_V40_KEY):
        return
    if READER["state"] == "no_language":
        if (not cfg.get(READER_ASKED_KEY) and not READER.get("lang_default_done") and not READER["lang_ask"]
                and READER["lang_job"]["state"] not in LANG_RUNNING):
            READER["lang_ask"] = "default"
        return
    if READER["state"] != "ready":
        return
    change = {READER_V40_KEY: True}
    switch = str(cfg.get("reader", "standard")) != "fast"
    if switch:
        change.update({"reader": "fast", "reader_switched": {"at": time.strftime("%Y-%m-%d %H:%M"), "v40": True}})
    cfg.update(change)
    try:
        save_user_config(change)
    except Exception as exc:
        log(f"(Reader: the switch to Fast couldn't be saved: {type(exc).__name__}: {exc})")
    if switch:
        log("V40: the Fast reader is the default now, and this PC was switched to it (Windows' own text reader, much "
            "lighter). To go back to Standard: Customize > Screen reader > Undo.")


def reader_apply(cfg, quiet=False):
    """The reader the settings ask for is put to use: "fast" only when it is ready. Returns the one in use."""
    want = "fast" if str(cfg.get("reader", "standard")) == "fast" else "standard"
    use = "fast" if want == "fast" and READER["state"] == "ready" else "standard"
    if use != READER["use"]:
        READER["use"], READER["fails"] = use, 0
        log("Reader: " + ("Fast (Windows' own text reader)" if use == "fast" else "Standard"))
    elif want == "fast" and use != "fast" and not quiet:
        log(f"Reader: Fast isn't ready ({READER['note'] or READER['state']}): Standard is used")
    return use


# v38: "Let the macro pick the reader for this PC" (Customize page, on unless switched off). The macro starts with
# the Standard reader. A PC on which reading the whole window takes over PICK_SLOW seconds, PICK_LOOKS looks in a
# row, is too slow for it (Gosey's son 10 to 80 s a look, ShallowGamer 11 to 13 s, Mane 2 to 3 s with spikes of 7:
# their raids ran out of time): the macro switches to Fast, saves that, and says so in the log, on the page (with
# Undo) and in Discord, with the time it measured. It never switches back by itself, and after Undo (or once a
# reader was picked by hand) it never switches again: "Let the macro pick" is off then.
PICK_SLOW = 2.0          # (XinRosa, Dec 9: 2, not 3: Mane's laptop read in 1.6 to 2.8 s and lost 4 of 5 raids)
PICK_LOOKS = 5
PICK = {"slow": 0, "sum": 0.0, "told": None, "backup_at": -1e9, "backup_told": -1e9}
BACKUP_AFTER = 12.0      # seconds of looking without a known raid screen before the Standard reader has a look too
BACKUP_EVERY = 20.0      # ...and at most this often
# v39: only the time the macro was LOOKING counts towards BACKUP_AFTER. While a path part is walked (or any other
# job runs) nothing is looked at, so after a 13 s walk the clock said "nothing recognised for 13 s" and the Standard
# reader was called for nothing: 0.7 s on a quick PC, 3 to 7.5 s on a slow one (zinglebob's, PRTS's and Mane's logs,
# Dec 8-9). A stretch of more than BACKUP_GAP seconds without any look is such a job and isn't counted.
BACKUP_GAP = 2.5
LOOKED = {"end": None, "gaps": []}       # when the last look ended; the recent stretches without a look (from, to)


def look_begins():
    now, end = mono(), LOOKED["end"]
    if end is not None and now - end > BACKUP_GAP:
        LOOKED["gaps"] = (LOOKED["gaps"] + [(end, now)])[-40:]


def look_ended():
    LOOKED["end"] = mono()


def looking_since(known, now):
    """The seconds between `known` and `now` in which the macro was looking at the screen (the stretches it was
    busy with something else, see BACKUP_GAP, taken off)."""
    away = sum(max(0.0, min(to, now) - max(frm, known)) for frm, to in LOOKED["gaps"] if to > known)
    return max(0.0, now - known - away)


def reader_pick(read_secs):
    """Called after every whole look read by the Standard reader, with the seconds its reading took."""
    cfg = SHARED.get("cfg") or {}
    if READER["use"] != "standard" or not cfg.get("reader_auto", True):
        PICK["slow"], PICK["sum"] = 0, 0.0
        return
    try:        # ("reader_slow_secs" in config.json: another line than 2 s, for testing the switch on a quick PC)
        slow = min(30.0, max(0.2, float(cfg.get("reader_slow_secs", PICK_SLOW))))
    except (TypeError, ValueError):
        slow = PICK_SLOW
    if read_secs < slow:
        PICK["slow"], PICK["sum"] = 0, 0.0
        return
    PICK["slow"] += 1
    PICK["sum"] += read_secs
    if PICK["slow"] < PICK_LOOKS:
        return
    took = PICK["sum"] / PICK["slow"]
    PICK["slow"], PICK["sum"] = 0, 0.0
    if READER["state"] != "ready":
        if PICK["told"] != READER["state"]:
            PICK["told"] = READER["state"]
            if READER["state"] == "no_language":
                READER["lang_ask"] = "slow"       # (the page asks whether to install Windows' English reading pack)
                log(f"!! Reader: reading the screen takes {took:.1f}s a look on this PC. The Fast reader would be much "
                    "lighter, but Windows has no English reading pack here: the Customize page (Screen reader) can "
                    "install it.")
            else:
                log(f"(Reader: reading the screen takes {took:.1f}s a look on this PC; the Fast reader isn't ready "
                    f"here ({READER['note'] or READER['state']}), so the Standard reader stays)")
        return
    change = {"reader": "fast", "reader_switched": {"at": time.strftime("%Y-%m-%d %H:%M"), "secs": round(took, 1)}}
    cfg.update(change)
    try:
        save_user_config(change)
    except Exception as exc:
        log(f"(Reader: the switch couldn't be saved: {type(exc).__name__}: {exc})")
    reader_apply(cfg, quiet=True)
    text = (f"Reading the screen took {took:.1f}s a look on this PC ({PICK_LOOKS} looks in a row over {slow:g}s), "
            "so the macro switched to the Fast reader (Windows' own text reader, much lighter). To go back: "
            "Customize > Screen reader > Undo.")
    log("!! Reader: " + text)

    def post():
        try:
            rejoin_webhook(cfg, "Reader: switched to Fast", text, 0x4FA3FF)
        except Exception as exc:
            log(f"(Discord: the reader note wasn't sent: {type(exc).__name__})")
    threading.Thread(target=post, daemon=True, name="reader-note").start()


def stage_coming(brain, now):
    """v41 (Denn_8's and Gosey's son's logs, Dec 9: Standard backups of 16 to 40 s on their PCs). True while the
    macro is waiting for the stage it asked for itself: it clicked Next Stage or Retry (or picked the card) and the
    game is loading. Nothing is recognised then because there is nothing to recognise, and on a slow PC that takes
    longer than BACKUP_AFTER: the Standard reader was called right when the stage began, and the stage's first keys
    waited for it. No backup in that stretch: the brain's own window for it (25 s after Next Stage, 90 s after
    Retry: expect_for), after which the backup counts again."""
    try:
        since, span = getattr(brain, "expect_since", None), getattr(brain, "expect_for", 0) or 0
        want = getattr(brain, "expect", None)
        return bool(want in (1, 2, 3, "boss") and since is not None and 0.0 <= now - since < span
                    and getattr(brain, "stage", None) != want)
    except Exception:
        return False


def reader_backup_due(brain):
    """True when this whole look should be read by the Standard reader although Fast is in use: "Use Standard as a
    backup" is on (it is unless switched off), and no raid screen has been recognised for BACKUP_AFTER seconds of
    looking (the Fast reader may be missing what is on the screen; v39: the time a path part was walked isn't
    counted, see BACKUP_GAP; v41: not while the stage the macro asked for is loading, see stage_coming). At most
    every BACKUP_EVERY seconds."""
    cfg = SHARED.get("cfg") or {}
    if READER["use"] != "fast" or not cfg.get("reader_backup", True) or not ENABLED:
        return False
    known, now = getattr(brain, "known_at", None), mono()
    if known is None or now - known < BACKUP_AFTER or now - PICK["backup_at"] < BACKUP_EVERY:
        return False
    if stage_coming(brain, now):
        return False
    unseen = looking_since(known, now)
    if unseen < BACKUP_AFTER:
        return False
    PICK["backup_at"] = now
    if now - PICK["backup_told"] > 300:
        PICK["backup_told"] = now
        log(f"(Fast reader: no raid screen recognised in {unseen:.0f}s of looking: this look is read by the Standard "
            "reader as a backup; again every 20s while that lasts)")
    return True


COMPARE_FILE = ROOT / "reader_compare.txt"      # (per PC, like the log: never part of an update)
COMPARE_PHRASES = ("choose a card", "next stage", "click to continue", "retry", "raid completed", "victory",
                   "stage completed", "results", "leave run", "starting in", "select raid", "start", "defeat",
                   "out of time", "return to lobby")


def compare_same(mine, theirs):
    """How many of `mine` (texts) are also in `theirs`, and the ones that aren't. A text counts as there when one
    of theirs is nearly the same, or when it is part of theirs all put together (the two readers cut a line of
    text into pieces differently)."""
    norm = [logic.normalize(t) for t in theirs]
    whole = "".join(norm)
    hit, missed = 0, []
    for text in mine:
        n = logic.normalize(text)
        if len(n) < 2:
            continue
        if n in whole or any(difflib.SequenceMatcher(None, n, o).ratio() >= 0.8 for o in norm):
            hit += 1
        else:
            missed.append(text.strip())
    return hit, missed


def reader_compare():
    """The Customize page's "Compare readers": every saved reference picture (shots\\v38) is read by the Standard
    reader and by the Fast reader at two enlargements (its top bar by its shapes, as in a raid). What each read,
    how long it took, and whether the top bar (title, area, enemies) and the known screens came out the same goes
    into reader_compare.txt; the log gets the sums."""
    if ENABLED:
        raise ValueError("stop the macro first")
    if READER["state"] != "ready":
        raise ValueError("the Fast reader isn't ready: " + (READER["note"] or READER["state"]))
    files = sorted(REF_DIR.glob("*.png"))[:80]
    if not files:
        raise ValueError("no reference pictures yet: turn on \"Save reference pictures\" and play a raid")
    if READER["comparing"]:
        raise ValueError("it is comparing already: watch the log")
    READER["comparing"] = True
    try:
        ways = [("Standard", None), ("Fast x2", 2.0), ("Fast x3", 3.0)]
        bar_was = (BAR["misses"], BAR["told"])
        readers = {"Standard": standard_lines}
        for name, k in ways[1:]:
            readers[name] = (lambda img, det_max=None, k=k: fast_lines(img, det_max, k))
        sums = {name: {"t": 0.0, "hud_t": 0.0, "n": 0, "hit": 0, "of": 0, "hud": 0, "screens": 0, "errors": 0}
                for name, _k in ways}
        try:
            version = (ROOT / "version.txt").read_text(encoding="utf-8").strip()
        except OSError:
            version = "?"
        out = [f"XinRosa Macro V{version}: readers compared, {time.strftime('%Y-%m-%d %H:%M')}",
               f"PC: {os.cpu_count()} processor threads. Python {sys.version.split()[0]}. Fast: Windows' reader, "
               f"language {READER['lang']}, helper {READER['version']}", f"{len(files)} pictures from shots\\v38", ""]
        log(f"Compare readers: {len(files)} pictures, each read by the Standard reader and two ways by the Fast "
            "reader. This takes a minute...")
        for i, path in enumerate(files, 1):
            img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                continue
            got = {}
            for name, _k in ways:
                read = readers[name]
                try:
                    t0 = time.perf_counter()
                    lines = read(img)
                    t1 = time.perf_counter()
                    BAR["misses"] = 0
                    hud, _hl = read_hud(img, read, fast=name != "Standard")      # (Fast: the bar by its shapes)
                    t2 = time.perf_counter()
                    got[name] = (lines, hud, t1 - t0, t2 - t1)
                except Exception as exc:
                    got[name] = None
                    sums[name]["errors"] += 1
                    out.append(f"   {name}: FAILED: {type(exc).__name__}: {str(exc)[:300]}")
            base = got.get("Standard")
            out.append(f"== {path.name}  ({img.shape[1]}x{img.shape[0]})")
            for name, _k in ways:
                if got[name] is None:
                    continue
                lines, hud, t_read, t_hud = got[name]
                bar = (hud.get("title"), hud.get("area"), hud.get("enemies"))
                screens = tuple(bool(logic.has_phrase(lines, ph, 0.8)) for ph in COMPARE_PHRASES)
                s = sums[name]
                s["t"] += t_read
                s["hud_t"] += t_hud
                s["n"] += 1
                row = f"   {name}: whole window {t_read:.3f}s, {len(lines)} texts; top bar {t_hud:.3f}s -> {bar}"
                if base is not None and name != "Standard":
                    hit, missed = compare_same([t for t, _r in base[0]], [t for t, _r in lines])
                    of = hit + len(missed)
                    base_bar = (base[1].get("title"), base[1].get("area"), base[1].get("enemies"))
                    base_screens = tuple(bool(logic.has_phrase(base[0], ph, 0.8)) for ph in COMPARE_PHRASES)
                    s["hit"] += hit
                    s["of"] += of
                    s["hud"] += int(bar == base_bar)
                    s["screens"] += int(screens == base_screens)
                    row += f"; has {hit}/{of} of Standard's texts"
                    if bar != base_bar:
                        row += "; TOP BAR DIFFERENT"
                    if screens != base_screens:
                        row += "; SCREENS DIFFERENT: " + ", ".join(
                            f"{ph}={'yes' if a else 'no'} (Standard {'yes' if b else 'no'})"
                            for ph, a, b in zip(COMPARE_PHRASES, screens, base_screens) if a != b)
                    if missed:
                        row += "\n      not read: " + " | ".join(m[:40] for m in missed[:25])
                out.append(row)
                out.append("      texts: " + " | ".join(f"{t.strip()[:40]}@{r[0]},{r[1]}" for t, r in lines[:120]))
            if i % 10 == 0:
                log(f"Compare readers: {i}/{len(files)}...")
        out.append("")
        said = []
        for name, _k in ways:
            s = sums[name]
            if not s["n"]:
                said.append(f"{name}: failed on every picture")
                continue
            text = f"{name}: {s['t'] / s['n']:.2f}s a whole window, {s['hud_t'] / s['n']:.2f}s the top bar"
            if name != "Standard":
                text += (f"; it read {100 * s['hit'] / max(1, s['of']):.0f}% of what Standard read; the top bar the "
                         f"same in {s['hud']}/{s['n']} pictures, the known screens the same in {s['screens']}/{s['n']}")
            if s["errors"]:
                text += f"; {s['errors']} pictures failed"
            said.append(text)
        out += ["SUMS"] + ["   " + t for t in said]
        COMPARE_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")
        for t in said:
            log("Compare readers: " + t)
        log("Compare readers: done. Every picture's result is in reader_compare.txt in the macro folder.")
    finally:
        READER["comparing"] = False
        try:
            BAR["misses"], BAR["told"] = bar_was
        except NameError:
            pass


def button_bits(mask, w, h):
    """The pieces of a green button in a colour mask: blobs that are wide and flat (the button's green is cut into
    two or three pieces by its white text). A tick of the stage track is small and round, a card's green cross is
    tall: neither counts. Returns [(x, y, width, height)] in the mask's own pixels."""
    n, _lab, st, _cen = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return [(int(x), int(y), int(bw), int(bh)) for x, y, bw, bh, _a in (st[k] for k in range(1, n))
            if bw >= 0.022 * w and 0.006 * h <= bh <= 0.032 * h]


def find_green(img):
    """The green "Next Stage" button, by its colour: centre (x, y) or None. Only wide, flat green counts
    (button_bits): v24 found the old way (the middle of ALL green in the area) took in the green ticks of the stage
    track and a card's green cross, and its clicks landed above the button."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(0.36 * w), int(0.24 * h), int(0.64 * w), int(0.37 * h)
    sub = img[y0:y1, x0:x1].astype(int)
    b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
    mask = (g > 200) & (r < 120) & (b < 120) & (g - r > 100)
    if mask.sum() < 300 * (w * h) / (1920 * 1080):
        return None
    bits = button_bits(mask, w, h)
    if not bits:
        return None
    cy = max(bits, key=lambda q: q[2] * q[3])
    row = [q for q in bits if abs((q[1] + q[3] / 2) - (cy[1] + cy[3] / 2)) <= 0.015 * h]   # (same row as the biggest)
    left, right = min(q[0] for q in row), max(q[0] + q[2] for q in row)
    top, bottom = min(q[1] for q in row), max(q[1] + q[3] for q in row)
    if right - left < 0.05 * w:
        return None
    return int(x0 + (left + right) / 2), int(y0 + (top + bottom) / 2)


YELLOW_WIDE = 0.06      # the Retry button's yellow, as shares of the window: at least this wide (77 of 1280; the
YELLOW_FLAT = 0.07      # part of it in the search area is 107 wide and 24 high, the Gold coin 50 wide) and this flat


def find_yellow(img):
    """The yellow "Retry" button, by its colour: centre (x, y) or None."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(0.45 * w), int(0.6 * h), int(0.8 * w), int(0.9 * h)
    sub = img[y0:y1, x0:x1].astype(int)
    b, g, r = sub[..., 0], sub[..., 1], sub[..., 2]
    mask = (r > 230) & (g > 190) & (b < 90)
    if mask.sum() < 800:
        return None
    # v40 (Jay's report and log, Dec 9-10, Fast reader: "it seems to be trying to press retry on the gold currency",
    # "Retry did not take: clicking it again" 14 times). The middle of ALL the yellow was clicked. A raid that gives
    # five rewards (his: gems, the finger, the key that dropped, medals, gold) has the yellow Gold coin in the fifth
    # box, right above the Retry button and inside this area: the middle of the coin and the button together is the
    # bottom of the coin's box. The Standard reader reads the word Retry and never asked for the colour; the Fast
    # reader can't read it (white on yellow). The button is the wide, flat piece of yellow: its own middle is clicked.
    # No such piece: the middle of all the yellow, as before.
    n, _lab, st, _cen = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    wide = [(int(x), int(y), int(bw), int(bh)) for x, y, bw, bh, _a in (st[k] for k in range(1, n))
            if bw >= YELLOW_WIDE * w and bh <= YELLOW_FLAT * h and bw >= 2 * bh]
    if wide:
        x, y, bw, bh = max(wide, key=lambda q: q[2] * q[3])
        return int(x0 + x + (bw - 1) / 2), int(y0 + y + (bh - 1) / 2)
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
    if msg.startswith("Macro is ON"):
        return paint(msg, "1;92")
    if msg.startswith("Macro is OFF"):
        return paint(msg, "1;91")
    return msg


def log(msg):
    if QUEUE.get("on") and QUEUE.get("auto") and "Queue:" in msg[:10]:
        # v28 (XinRosa, Dec 6: she pressed F4, read "Queue: step 1/2: Raid at xx:00" and took it for the Queue
        # (F5)): Auto raid and the panel's presets run on the queue's loop, and their lines carry their own name
        msg = msg.replace("Queue:", queue_label() + ":", 1)
    msg = key_words(msg)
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
    kernel32.SetConsoleTitleW(f"Anime Champions raid macro - {state}   (F7 raid, F6 farm sway)")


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
    ("on / off", "turn the macro on or off (F7 does the same from any window; it also stops whatever it is doing)"),
    ("F6 / farm", "gem-farm sway (not the raid): hold A 1s, wait 3s, hold D the exact same time, wait 3s, repeat. F6 starts/stops it; "
                  "F6 and F7 never run together. farm hold 1.2 / farm wait 4 change the times"),
    ("status", "what it is doing and how many raids it has finished"),
    ("look", "what the macro sees in the Roblox window right now (for checking the screen reading)"),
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
    ("Hold the Line", ["hold the line"], "Your Vanguards take half damage."),
]

CARDS_SEEN_FILE = ROOT / "cards_seen.txt"   # every card the bot has seen, with its text (send it to XinRosa)
CARD_TEXTS_FILE = ROOT / "card_texts.json"  # the same, for the Cards window (shows the game's real description)


def record_cards(texts):
    """Every card pick: note each card's name and description as the game shows it (no extra waiting: it uses
    what was already read to pick). One entry per card, kept up to date in cards_seen.txt. Only cards on the
    bot's list (and your own added ones): unknown text isn't guessed at any more (it read unit names as "new
    cards"). The Cards window shows these real descriptions."""
    try:
        saved = json.loads(CARD_TEXTS_FILE.read_text(encoding="utf-8")) if CARD_TEXTS_FILE.exists() else {}
    except (OSError, ValueError):
        saved = {}
    changed = False
    for k in [k for k in saved if k.startswith("NEW: ")]:    # (old guesses: gone)
        saved.pop(k)
        changed = True
    custom = []
    try:
        custom = [n for n in load_user_config().get("custom_cards", []) if isinstance(n, str)]
    except Exception:
        pass
    entries = [(name, words, desc) for name, words, desc in KNOWN_CARDS] + [(n, [n.lower()], "") for n in custom]
    for text in texts:
        clean = " ".join(text.split())
        norm = logic.normalize(clean)
        if len(norm) < 6:
            continue
        name = next((n for n, words, _ in entries
                     if any(logic.phrase_score(logic.normalize(w), norm) >= (0.9 if len(w) <= 5 else 0.82)
                            for w in words)), None)
        if name is None:
            continue   # not on the list: skipped (people add new cards themselves in the Cards window)
        old = saved.get(name)
        if old is not None and len(clean) <= len(old):
            continue           # already have it (keep the fullest read)
        saved[name] = clean
        changed = True
        if old is None:
            log(f"Card text saved to cards_seen.txt: {clean[:90]}")
    if not changed:
        return
    try:
        CARD_TEXTS_FILE.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
        lines = ["Cards the macro has seen (name, then the text the game shows).",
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
    return banner() + ["", paint("  Anime Champions raid macro", "1;96"),
            "  Start a raid yourself, then press F7 (or type on). While it is ON it uses your keyboard and mouse, so",
            "  leave the PC alone; F7 stops it at once.", ""] + [f"  {paint(k.ljust(width), '1')}   {v}" for k, v in HELP] + [""]


# --- your own paths (the window's Paths page): copy a built-in path, record / test / edit its parts, share it -----
# A path is Curse City's parts as exact timelines, like the built-in ones:
#   {"raid": "curse", "stages": {"1": [part, ...], "2": [...], "3": [...]}, "boss": [[at, key, held], ...],
#    "stuck": {"after": 45, "then": "off" | "replay" | "checkpoint" | "reset", "then2": "off" | "reset"}}
#   part = {"gate": None | 2 | 3 | 4 (wait for that area to open), "by": "area" | "skull" | absent (v36: how the gate
#           opens: the area counter, or the enemies cleared (the skull); absent = the raid's usual way), "gap": seconds after the part before,
#           "keys": [[seconds from the part's start, key, held], ...], "checkpoint": seconds or None}
# Saved under "my_paths" in config.json; "path": "my:<name>" plays it. The built-in paths are never changed.

REC_KEYS = ("w", "a", "s", "d", "q", "e", "t", "space", "shift")
REC = {"armed": None, "on": False, "t0": 0.0, "count": 0, "last": ""}    # armed: (path, stage or "boss", part index)
PTEST = {"on": False, "what": "path test"}
PATH_CODE = "XRPATH2:"
# v28 (XinRosa, Dec 6): this order in the window's list, and these names. The keys stay (saved settings use them).
# (v24 names: Default (Stable) Improved, Default (Stage 3 fixed), Default (Fast); before: Default (Stable), Default (New))
# v39 (XinRosa, Dec 9): Curse City has ONE built-in path, Default (her "XinRosa 2", see logic.py). First she had
# Default (Fast - if it works it works), key "new", removed (people took it for the Fast screen reader and lost raids
# on it); then (05:00) Default (Stairs Stage 3), key "fixed", and the Default of v28-v38 too. The removed paths' data
# (speedrun "curse_new", "curse_fixed") stays in logic.py: your own paths are built on curse_new's settings.
# v40 (XinRosa, Dec 10): a second one, "Path for Slow PC/Laptop" (key "slow"): Default with another part 4, see logic.py.
BUILTIN_PATHS = dict(logic.CURSE_PATHS)       # {"1": ("Default", "curse_path1"), "slow": ("Path for Slow PC/Laptop", "curse_slow")}
DEFAULT_PATH = "1"       # the path for anyone who never picked one
REMOVED_PATHS = {"new": "Default (Fast - if it works it works)", "fixed": "Default (Stairs Stage 3)"}


def removed_path_upgrade(user):
    """v39: Curse City's "Default (Fast - if it works it works)" and "Default (Stairs Stage 3)" were removed.
    Whoever had one of them picked, also inside a saved profile, is on Default from now on. Paths of your own aren't
    touched. Returns the changes to save ({} if there is nothing to change)."""
    changes = {}
    if user.get("path") in REMOVED_PATHS:
        changes["path"] = DEFAULT_PATH
    profs = user.get("profiles")
    if isinstance(profs, dict) and any(isinstance(p, dict) and p.get("path") in REMOVED_PATHS for p in profs.values()):
        changes["profiles"] = {name: (dict(p, path=DEFAULT_PATH) if isinstance(p, dict) and p.get("path") in REMOVED_PATHS
                                      else p) for name, p in profs.items()}
    return changes


EXE_ICON_VERSION = "2"        # (ChampionsBot.exe with the XinRosa X icon, v22)


def exe_refresh():
    """People who downloaded the bot before v22 have ChampionsBot.exe with the old icon (the updater only replaces the
    bot's files). Once: build a new one next to the bot folder from Launcher.cs + icons\\icon.ico with the C# compiler
    that comes with Windows (what build_exe.bat does), keep the old one as "ChampionsBot OLD.exe". Nothing is
    downloaded. An exe that already has the new icon is left alone. Quiet; any problem = left as it is, tried again
    next start. Windows only."""
    import subprocess
    marker = ROOT / ".exe_icon"
    exe = ROOT.parent / "ChampionsBot.exe"
    src, ico = ROOT / "Launcher.cs", ROOT / "icons" / "icon.ico"
    try:
        if not sys.platform.startswith("win") or not exe.exists() or not src.exists() or not ico.exists():
            return False
        if marker.exists() and marker.read_text(encoding="utf-8").strip() == EXE_ICON_VERSION:
            return False
        icon = ico.read_bytes()
        n = int.from_bytes(icon[4:6], "little")
        size, off = int.from_bytes(icon[14:18], "little"), int.from_bytes(icon[18:22], "little")
        if n and icon[off:off + size] in exe.read_bytes():      # (already the new icon: a new download, or rebuilt)
            marker.write_text(EXE_ICON_VERSION, encoding="utf-8")
            return False
        win = Path(os.environ.get("WINDIR", r"C:\Windows"))
        csc = next((p for p in (win / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe",
                                win / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe") if p.exists()), None)
        if csc is None:
            return False
        new = ROOT / "ChampionsBot.new.exe"
        if new.exists():
            new.unlink()
        r = subprocess.run([str(csc), "/nologo", "/target:winexe", "/optimize+", f"/out:{new}", f"/win32icon:{ico}",
                            "/reference:System.Windows.Forms.dll", str(src)], cwd=str(ROOT), capture_output=True,
                           timeout=120, creationflags=0x08000000)       # (CREATE_NO_WINDOW: no black window)
        if r.returncode != 0 or not new.exists() or new.stat().st_size < 10000:
            if new.exists():
                new.unlink()
            return False
        old = ROOT.parent / "ChampionsBot OLD.exe"
        if old.exists():
            old.unlink()
        os.replace(exe, old)
        try:
            os.replace(new, exe)
        except OSError:
            os.replace(old, exe)          # (put the old one back)
            raise
        marker.write_text(EXE_ICON_VERSION, encoding="utf-8")
        log("ChampionsBot.exe got the new XinRosa icon (the old one is kept as \"ChampionsBot OLD.exe\"). Windows can "
            "take a while to show it in the folder.")
        return True
    except Exception:
        return False


def builtin_names_upgrade(user):
    """A path of your own with the same name as a built-in one (XinRosa's "Default (Stage 3 fixed)" became a built-in
    path in v22): the same as the built-in = removed and the built-in is used instead; changed = kept, renamed
    "<name> - my copy". Returns the changes to save ({} if none)."""
    mine = user.get("my_paths")
    if not isinstance(mine, dict):
        return {}
    names = {v[0]: k for k, v in BUILTIN_PATHS.items()}
    low = {v[0].lower(): k for k, v in BUILTIN_PATHS.items()}
    clash = [n for n in mine if n.lower() in low]           # (v28: any case: "default" and "Default" are one name)
    names.update({n: low[n.lower()] for n in clash})
    if not clash:
        return {}
    mine, path, changes = dict(mine), user.get("path"), {}
    for n in clash:
        p = mine.pop(n)
        try:
            same = clean_path(p) == builtin_path(names[n])
        except Exception:
            same = False
        if same:
            if path == "my:" + n:
                path = names[n]
        else:
            new = n + " - my copy"
            k = 2
            while new in mine or new.lower() in low:
                new, k = f"{n} - my copy {k}", k + 1
            mine[new] = p
            if path == "my:" + n:
                path = "my:" + new
    changes["my_paths"] = mine
    if path != user.get("path"):
        changes["path"] = path
    return changes


def my_paths():
    p = (SHARED.get("cfg") or {}).get("my_paths")
    return p if isinstance(p, dict) else {}


def save_my_paths(paths):
    if SHARED.get("cfg") is not None:
        SHARED["cfg"]["my_paths"] = paths
    save_user_config({"my_paths": paths})


def clean_keys(keys):
    """A part's key presses, checked and tidied: [[at, key, held], ...] sorted by time. Raises ValueError."""
    out = []
    if not isinstance(keys, list) or len(keys) > 400:
        raise ValueError("too many key presses (400 at most)")
    for item in keys:
        try:
            at, key, held = float(item[0]), str(item[1]).lower(), float(item[2])
        except (TypeError, ValueError, IndexError):
            raise ValueError("a key press needs: starts at, key, holds for") from None
        if key not in REC_KEYS and key not in CAM_KEYS and key not in ARROW_SCANS:
            raise ValueError(f"key {key!r}: only " + ", ".join(k.upper() if len(k) == 1 else k.title() for k in REC_KEYS)
                             + ", the Left / Right arrows (and the camera moves " + ", ".join(CAM_KEYS) + ")")
        if not (0 <= at <= 300 and 0.02 <= held <= 120):
            raise ValueError("times: start 0 to 300 s, hold 0.02 to 120 s")
        out.append([round(at, 3), key, round(held, 3)])
    return sorted(out)


def clean_path(p):
    """A whole path (from an edit, a file or a share code), checked. Raises ValueError."""
    if not isinstance(p, dict) or not isinstance(p.get("stages"), dict):
        raise ValueError("not a path")
    stages = {}
    for st in ("1", "2", "3"):
        parts = p["stages"].get(st) or []
        if not isinstance(parts, list) or len(parts) > 12:
            raise ValueError("12 parts per stage at most")
        stages[st] = []
        for part in parts:
            gate = part.get("gate")
            if gate not in (None, 2, 3, 4):
                raise ValueError("a part waits for area 2, 3 or 4, or nothing")
            gap = float(part.get("gap", 0) or 0)
            cp = part.get("checkpoint")
            if not 0 <= gap <= 300 or (cp is not None and not 0 <= float(cp) <= 300):
                raise ValueError("times: 0 to 300 s")
            by = part.get("by")             # (v36: how a gated part starts: "area" (the counter) / "skull" (enemies
            if by not in (None, "area", "skull"):   # cleared); None = the raid's usual way, see logic.part_by_skull)
                raise ValueError("a part starts when its area opens, or when the enemies are cleared")
            cleaned = {"gate": gate, "gap": round(gap, 3), "keys": clean_keys(part.get("keys") or []),
                       "checkpoint": None if cp is None else round(float(cp), 3)}
            if gate and by:
                cleaned["by"] = by
            stages[st].append(cleaned)
    stuck = p.get("stuck") if isinstance(p.get("stuck"), dict) else {}
    then, then2 = stuck.get("then", "off"), stuck.get("then2", "off")
    if then not in ("off", "replay", "checkpoint", "reset") or then2 not in ("off", "reset"):
        raise ValueError("unknown choice")
    after = float(stuck.get("after", 45) or 45)
    if not 10 <= after <= 600:
        raise ValueError("stuck after: 10 to 600 s")
    raid = p.get("raid") if p.get("raid") in logic.RAID_NAMES else "curse"      # (v30: a path belongs to one raid)
    return {"raid": raid, "stages": stages, "boss": clean_keys(p.get("boss") or []),
            "stuck": {"after": round(after, 1), "then": then, "then2": then2}}


FIRE_PATH = "new"      # Fire Clan has one path (kept under the key "new"): the only one shown for that raid
FIRE_PATH_NAME = "Default"   # v28 (XinRosa: "It is a different Raid... Just Default"): its name, wherever it is shown


def builtin_path(key, raid="curse"):
    """A built-in path in the same shape (a copy: changing it changes nothing). Curse City's, or with raid "fire" /
    "ant" / "marines" that raid's one path."""
    sp = (SHARED.get("cfg") or {}).get("speedrun") or logic.DEFAULT_CONFIG["speedrun"]
    own = logic.RAID_SECTIONS.get(raid)
    if raid == "ant":                     # (Ant Hive: two built-in paths, keys "new" and "ant_old")
        own = logic.ANT_PATHS.get(key, logic.ANT_PATHS["new"])[1]
    sec = (sp.get(own) or logic.DEFAULT_CONFIG["speedrun"][own]) if own else (
        sp.get(BUILTIN_PATHS[key][1]) or logic.DEFAULT_CONFIG["speedrun"][BUILTIN_PATHS[key][1]])
    return dict(clean_path({"stages": json.loads(json.dumps(sec.get("timeline") or {})),
                            "boss": json.loads(json.dumps(sec.get("boss_timeline") or []))}),
                raid=raid if own else "curse")


def path_get(key, raid="curse"):
    """The path for a "path" setting: "1" or "my:<name>" (None if there is no such path). With raid "fire"
    / "marines" / "ant": that raid's own path (its key is "new"; None for any other key)."""
    p = my_paths().get(key[3:]) if isinstance(key, str) and key.startswith("my:") else None
    if p is not None:                     # (v30: one of your own: only for the raid it was made for)
        p = clean_path(p)
        return p if p["raid"] == raid else None
    if raid in logic.RAID_SECTIONS:       # (Fire Clan / Marines: "Default" under the key "new"; Ant Hive: two)
        return builtin_path(key, raid) if key in logic.raid_builtin_paths(raid) else None
    if key in BUILTIN_PATHS:
        return builtin_path(key)
    return None


def path_label(key, raid="curse"):
    """A path's name for the log and the window."""
    if isinstance(key, str) and key.startswith("my:"):
        return key[3:]
    if raid in logic.RAID_SECTIONS:
        return logic.raid_builtin_paths(raid).get(key, ("Default",))[0]
    return BUILTIN_PATHS.get(key, (str(key),))[0]


def builtin_path_names():
    return ({v[0].lower() for v in BUILTIN_PATHS.values()}
            | {v[0].lower() for r in logic.RAID_SECTIONS for v in logic.raid_builtin_paths(r).values()})


def path_name_ok(name):
    name = " ".join(str(name or "").split())[:30]
    if len(name) < 2 or any(c in name for c in '\\/:*?"<>|'):
        raise ValueError("a name of 2 to 30 letters (no \\ / : * ? \" < > |)")
    if name.lower() in builtin_path_names():
        raise ValueError("that is the name of a built-in path: pick another one")
    return name


def path_new(name, copy_of=DEFAULT_PATH, raid="curse"):
    name, paths = path_name_ok(name), dict(my_paths())
    if any(name.lower() == n.lower() for n in paths) or len(paths) >= 30:
        raise ValueError("there is already a path with that name" if len(paths) < 30 else "30 paths at most")
    raid = raid if raid in logic.RAID_NAMES else "curse"
    src = path_get(copy_of, raid)
    if src is None:
        raise ValueError("nothing to copy")
    paths[name] = dict(src, raid=raid)
    save_my_paths(paths)
    log(f"Paths: '{name}' made for {logic.RAID_NAMES[raid]}, a copy of {path_label(copy_of, raid)}.")
    return name


def path_save(name, path):
    paths = dict(my_paths())
    if name not in paths:
        raise ValueError("no such path")
    paths[name] = dict(clean_path(path), raid=paths[name].get("raid", "curse"))   # (it stays with its raid)
    save_my_paths(paths)


def path_rename(name, new):
    new, paths = path_name_ok(new), dict(my_paths())
    if name not in paths or any(new.lower() == n.lower() for n in paths if n != name):
        raise ValueError("there is already a path with that name" if name in paths else "no such path")
    paths = {(new if n == name else n): p for n, p in paths.items()}
    save_my_paths(paths)
    cfg = SHARED.get("cfg") or {}
    for key in logic.RAID_PATH_KEYS.values():        # (the raid that had it picked keeps it picked)
        if cfg.get(key) == "my:" + name:
            cfg[key] = "my:" + new
            save_user_config({key: "my:" + new})
    return new


def path_delete(name):
    paths = dict(my_paths())
    if paths.pop(name, None) is None:
        raise ValueError("no such path")
    save_my_paths(paths)
    cfg = SHARED.get("cfg") or {}
    for raid, key in logic.RAID_PATH_KEYS.items():   # it was the one in use: back to that raid's default path
        if cfg.get(key) == "my:" + name:
            back = DEFAULT_PATH if raid == "curse" else "new"
            cfg[key] = back
            save_user_config({key: back})
    log(f"Paths: '{name}' deleted.")


def path_export(key, raid="curse"):
    """The path as a text code to share (paste it in Discord, or keep it in a file). The code says which raid the
    path is for (v30); a code from before has no raid in it and is taken as Curse City's."""
    raid = raid if raid in logic.RAID_NAMES else "curse"
    p = path_get(key, raid)
    if p is None:
        raise ValueError("no such path")
    name = path_label(key, raid)
    raw = json.dumps({"name": name, "path": p}, separators=(",", ":")).encode("utf-8")
    return PATH_CODE + base64.b64encode(zlib.compress(raw, 9)).decode("ascii")


def path_import(text):
    """Add a shared path from its code (or from a path file's text). Returns the name it got. Raises ValueError."""
    text = "".join(str(text or "").split())
    not_a_code = "that isn't a path code (copy the whole thing, it starts with XRPATH2:)"
    try:
        if not text.startswith(PATH_CODE) or len(text) > 400000:
            raise ValueError
        raw = zlib.decompressobj().decompress(base64.b64decode(text[len(PATH_CODE):], validate=True), 2000000)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or "path" not in data:
            raise ValueError
    except Exception:
        raise ValueError(not_a_code) from None
    raw_name = " ".join(str(data.get("name") or "Shared path").split())[:30]
    if raw_name.lower() in builtin_path_names():
        raw_name = (raw_name[:21] + " (shared)")         # (a built-in path's name: the copy gets its own)
    path, name = clean_path(data["path"]), path_name_ok(raw_name)
    paths = dict(my_paths())
    if len(paths) >= 30:
        raise ValueError("30 paths at most")
    base, i = name, 2
    while any(name.lower() == n.lower() for n in paths):
        name, i = f"{base[:26]} ({i})", i + 1
    paths[name] = path
    save_my_paths(paths)
    log(f"Paths: '{name}' imported (a {logic.RAID_NAMES[path['raid']]} path).")
    PATH_IMPORTED["raid"] = path["raid"]
    return name


PATH_IMPORTED = {"raid": "curse"}     # the raid of the path imported last (the window says where to find it)


REC_SCANS = {0x11: "w", 0x1E: "a", 0x1F: "s", 0x20: "d", 0x10: "q", 0x12: "e", 0x14: "t", 0x39: "space",
             0x2A: "shift", 0x36: "shift"}
REC_NAMES = {"space": "space", "lshift": "shift", "rshift": "shift", "shift": "shift", "lshiftkey": "shift"}


def recording_keys(text):
    """The key presses in an old recorder's file, as a part's keys. Two kinds are read:
      .rec   lines "start ms | KEY | held ms | scXXX" (the key by its scan code); "start ms | CAM | ms | name" is a
             camera move (a test key pressed while recording, see CAM_KEYS)
      .txt   InformaalTask: lines "KEY_DOWN|ms since the line before|key" / "KEY_UP|..|key" (a held key repeats
             KEY_DOWN until its KEY_UP)
    Only W A S D, Q, E, T, Space and Shift are kept (no mouse, no Ctrl+R). Time 0 is the first key. ValueError if
    nothing usable is in it."""
    keys, down, now, kind = [], {}, 0.0, None
    for line in str(text or "").splitlines()[:20000]:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        cells = [c.strip() for c in line.split("|")]
        try:
            if len(cells) == 4 and cells[1].upper() in ("KEY", "WAIT", "CAM"):   # .rec
                kind = kind or "rec"
                if cells[1].upper() == "CAM" and cells[3].lower() in CAM_KEYS:     # (a camera move: a test key)
                    keys.append([int(cells[0]) / 1000.0, cells[3].lower(), CAM_KEYS[cells[3].lower()]])
                elif cells[1].upper() == "KEY" and cells[3].lower().startswith("sc"):
                    key = REC_SCANS.get(int(cells[3][2:], 16) & 0xFF)
                    if key:
                        keys.append([int(cells[0]) / 1000.0, key, max(0.03, int(cells[2]) / 1000.0)])
            elif len(cells) == 3 and cells[0].upper() in ("KEY_DOWN", "KEY_UP", "MOVE", "MOUSE_DOWN", "MOUSE_UP"):
                kind = kind or "txt"                                               # InformaalTask .txt
                now += int(float(cells[1])) / 1000.0
                name = cells[2].lower()
                key = name if name in REC_KEYS else REC_NAMES.get(name)
                if not key:
                    continue
                if cells[0].upper() == "KEY_DOWN":
                    down.setdefault(key, now)                                      # (the repeats are the same press)
                elif cells[0].upper() == "KEY_UP" and key in down:
                    t = down.pop(key)
                    keys.append([t, key, max(0.03, now - t)])
        except ValueError:
            continue
    for key, t in down.items():                # (still held when the recording ended)
        keys.append([t, key, max(0.03, now - t)])
    if not keys:
        raise ValueError("no key presses found: paste the text of a .rec or .txt recording (W A S D, Q, E, T, "
                         "Space, Shift)")
    first = min(k[0] for k in keys)
    return clean_keys([[k[0] - first, k[1], min(120.0, k[2])] for k in keys])


def rec_arm(name, stage, index):
    """The window's Record button: record one part (stage "1" / "2" / "3" with a part index, or "boss"). It starts
    by itself with the first key pressed in Roblox; the record key (Ctrl+R) or the window's Stop & save button ends
    and saves it; Esc (or Cancel) keeps what was there."""
    if running_now():
        raise ValueError("stop the macro first (you walk the part yourself)")
    p = my_paths().get(name)
    if not p:
        raise ValueError("no such path")
    if stage != "boss" and not (stage in ("1", "2", "3") and 0 <= int(index) < len(p["stages"].get(stage) or [])):
        raise ValueError("no such part")
    if REC["armed"]:
        raise ValueError("a recording is already going")
    REC_CAM.clear()
    REC.update(armed=(name, stage, int(index) if stage != "boss" else 0), on=True, count=0, last="",
               t0=time.perf_counter())
    what = "the boss part" if stage == "boss" else f"stage {stage}, part {int(index) + 1}"
    stop = (f"press {keep(hotkey_name('record'))} or click Stop & save in the window" if hotkey("record")["vk"]
            else "click Stop & save in the window")
    log(f"Recording {what} of '{name}': it starts with your first key in Roblox. When the part is done, {stop}. "
        "Esc cancels. Recorded: W A S D, Q, E, T, Space and Shift (no mouse), and the Test keys' camera moves.")
    threading.Thread(target=rec_run, daemon=True, name="record").start()


def rec_cancel():
    if REC["armed"]:
        REC.update(armed=None, on=False, last="cancelled")
        log("Recording cancelled: the part is as it was.")


def rec_hotkey():
    """The record key: end the recording and save it. (Pressed before any key was recorded it does nothing: the
    recording is already waiting for the first key.)"""
    if REC["armed"] and REC["on"] and REC["count"]:
        REC["on"] = False            # (rec_run sees it, closes the keys still held and saves)
    elif FREE_REC["on"] and FREE_REC["count"]:
        free_rec_stop()


def rec_stop():
    """The window's Stop & save button."""
    if REC["armed"] and REC["on"]:
        REC["on"] = False


def rec_run():
    """Notes every recorded key going down and up, about 500 times a second, until the record key ends it.
    Time 0 is the first key you press (so a part always starts with a move)."""
    name, stage, index = REC["armed"]
    vks = {key: (VK_SHIFT if key == "shift" else user32.MapVirtualKeyW(0x39 if key == "space" else US_SCAN[key], 3))
           for key in REC_KEYS}      # (by where the key sits: AZERTY too)
    down, keys, t0 = {}, [], None
    front, front_at = False, 0.0
    while REC["on"] and REC["armed"]:
        now = time.perf_counter()
        if _down(0x1B):
            REC.update(armed=None, on=False, last="cancelled")
            log("Recording cancelled: the part is as it was.")
            return
        if t0 is None and now - front_at > 0.1:
            front, front_at = bool(foreground_roblox()), now    # (it only starts with a key pressed in Roblox)
        for key, vk in vks.items():
            is_down = _down(vk)
            if is_down and key not in down:
                if t0 is None:
                    if not front:
                        continue
                    t0 = now
                down[key] = now
            elif not is_down and key in down:
                t = down.pop(key)
                keys.append([round(t - t0, 3), key, round(max(0.03, now - t), 3)])
        while REC_CAM:                # a test key was pressed (in Roblox): its camera move goes in at that moment
            t, cam = REC_CAM.popleft()
            if t0 is None:
                t0 = t
            keys.append([round(max(0.0, t - t0), 3), cam, CAM_KEYS[cam]])
        REC["count"], REC["t0"] = len(keys) + len(down), (t0 or now)
        if t0 is not None and now - t0 > 290:
            break                    # (a part can't be longer than that)
        time.sleep(0.002)
    now = time.perf_counter()
    for key, t in down.items():      # (keys still held when it ended: they end now)
        keys.append([round(t - t0, 3), key, round(max(0.03, now - t), 3)])
    armed, REC["armed"], REC["on"] = REC["armed"], None, False
    if not armed:
        return
    if not keys:
        REC["last"] = "nothing recorded"
        log("Recording: no key was pressed, the part is as it was.")
        return
    try:
        paths = dict(my_paths())
        p = clean_path(paths[name])
        keys = clean_keys(keys)
        if stage == "boss":
            p["boss"] = keys
        else:
            p["stages"][stage][index] = dict(p["stages"][stage][index], keys=keys, checkpoint=None)
        paths[name] = p
        save_my_paths(paths)
    except (KeyError, IndexError, ValueError) as exc:
        REC["last"] = f"not saved ({exc})"
        log(f"!! Recording not saved: {exc}")
        return
    secs = max(at + held for at, _, held in keys)
    REC["last"] = f"saved: {len(keys)} key presses, {secs:.1f} s"
    log(f"Recorded {'the boss part' if stage == 'boss' else f'stage {stage}, part {index + 1}'} of '{name}': "
        f"{len(keys)} key presses, {secs:.1f} s. Saved.")


def reset_character():
    """Roblox's own Respawn (Esc, R, Enter: its menu, the Respawn button, the "are you sure" box): the stuck rule
    of a path can ask for it. In a raid you come back at the start of the stage."""
    log("Respawn (Esc, R, Enter)")
    tap_key("esc")
    pause(0.7)
    tap_key("r")
    pause(0.5)
    tap_key("enter")
    pause(0.4)


def path_test_stop():
    """The window's Stop test button (same as a stop key during a test)."""
    if PTEST["on"]:
        STOP.set()


def path_test(keys, what, start=0.0):
    """The window's Test button: after 3 seconds, play these keys in Roblox from where you stand (from `start`
    seconds in, if set). Any of the bot's stop keys, or the window's Stop test button, ends it."""
    if running_now() or REC["armed"]:
        raise ValueError("stop the macro (or the recording) first")
    keys = clean_keys(keys)
    keys = [[round(at - start, 3), k, held] for at, k, held in keys if at >= start] if start else keys
    if not keys:
        raise ValueError("no key presses to play")
    hwnd = find_roblox_window()
    if not hwnd:
        raise ValueError("Roblox isn't open")

    def run():
        PTEST["on"] = True
        try:
            log(f"Test: {what} plays in 3 seconds, from where you stand. F7 (or Stop test in the window) stops it.")
            focus(hwnd)
            pause(3.0)
            play_timed(keys)
            log("Test: done.")
        except Stopped:
            log("Test: stopped.")
        except Exception as exc:
            log(f"!! Test: {type(exc).__name__}: {exc}")
        finally:
            PTEST["on"] = False
            STOP.clear()

    threading.Thread(target=run, daemon=True, name="path-test").start()


# --- v45: Watch only, for a raid the macro doesn't know yet ---------------------------------------------------------
# (XinRosa, Dec 12, about the Holiday Raid: "maybe turn the macro on but not make it do anything, and it only sees /
#  reads my screen while I'm doing it ... for new raids, instead of me sending you clips and pics, I can do the new
#  raid manually while it watches me and saves things like 9 areas or 10+ enemies or new cards".)
# While it is on, the macro sends nothing to the game: no click, no key, no mouse move, and Roblox isn't brought to
# the front (that takes a made-up Alt tap). Only the window is set to its one size, once, at the start, as every
# start does. Once a second: a picture of the game window, and what the readers make of that very picture (the top
# bar by the reader in use and by the Standard reader, and every piece of text on the window). In between: the keys
# pressed and the mouse clicks made in Roblox, with their times. Stop packs it into zip files of 150 MB at most
# (watch\watch_<date>_<time>_1.zip, _2.zip ...) in the macro folder. Nothing is sent anywhere.
WATCH = {"on": False, "n": 0, "t0": 0.0, "last": "", "files": [], "keys": 0}
WATCH_DIR = ROOT / "watch"
WATCH_MAX = 20 * 60.0                # seconds: after this it stops and saves by itself
WATCH_PART = 150 * 1024 * 1024       # bytes in one zip file at most
WATCH_KEYS = ("w", "a", "s", "d", "q", "e", "r", "t", "f", "1", "2", "3", "4", "5", "space", "shift")
WATCH_MOUSE = {"left": 0x01, "right": 0x02, "middle": 0x04}
WATCH_WHAT = "Watch only run"
WATCH_GONE = 15.0                    # seconds without Roblox's window (closed, minimized) before it ends


def watch_start():
    """The Customize page's "Start watching"."""
    if WATCH["on"]:
        raise ValueError("it is watching already")
    if running_now() or REC["armed"] or FREE_REC["on"] or CAMERA_TEST["on"]:
        raise ValueError("stop what is running first")
    hwnd = find_roblox_window()
    if not hwnd:
        raise ValueError("Roblox isn't open")
    try:
        import shutil
        free = shutil.disk_usage(str(ROOT)).free
    except (OSError, ValueError):
        free = None
    if free is not None and free < 2 * 1024 ** 3:
        raise ValueError("less than 2 GB is free on this drive: Watch only needs room for its pictures")
    STOP.clear()
    WATCH.update(on=True, n=0, t0=time.perf_counter(), last="", files=[], keys=0)
    PTEST.update(on=True, what=WATCH_WHAT)       # (nothing else starts on top of it; the stop keys end it)
    threading.Thread(target=watch_run, args=(hwnd,), daemon=True, name="watch").start()


def watch_stop():
    """The page's "Stop & save" (a stop key does the same)."""
    WATCH["on"] = False


def watch_read(img, n):
    """What the readers make of this picture, as text lines for frames.txt. The top bar reader keeps count of how
    well its shapes fit on this PC and gives them up for the run when they don't (BAR, BAR_WEAK): a raid it doesn't
    know must not count there, so both are put back as they were."""
    out = []
    keep_bar, keep_weak = dict(BAR), dict(BAR_WEAK)
    fast = READER["use"] == "fast"
    try:
        looks = [("top bar, the reader in use (" + READER["use"] + ")", {})]
        if fast:
            looks.append(("top bar, Standard reader", {"read": standard_lines, "fast": False}))
        for label, kw in looks:
            try:
                hud, lines = read_hud(img, **kw)
                title = hud.get("title")
                shown = "none" if not title else "Boss" if title[0] == "boss" else f"Stage {title[1]}"
                out.append(f"-- {label}: title {shown}, enemies {hud.get('enemies')}, area {hud.get('area')}, "
                           f"time {hud.get('timer')}" + (f", skull as read: {hud.get('skull_raw')}" if hud.get("skull_raw") else ""))
                out += [f"   {tuple(int(v) for v in r)}  {text}" for text, r in lines]
            except Stopped:
                raise
            except Exception as exc:
                out.append(f"-- {label}: couldn't be read ({type(exc).__name__}: {exc})")
        looks = [("whole window, the reader in use (" + READER["use"] + ")", read_lines)]
        if fast and n % 5 == 1:
            looks.append(("whole window, Standard reader (every 5th picture)", standard_lines))
        for label, read in looks:
            try:
                lines = read(img)
                out.append(f"-- {label}: {len(lines)} pieces of text")
                out += [f"   {tuple(int(v) for v in r)}  {text}" for text, r in lines]
            except Stopped:
                raise
            except Exception as exc:
                out.append(f"-- {label}: couldn't be read ({type(exc).__name__}: {exc})")
    finally:
        # (only the counts are put back: the bar's shapes, once unpacked, stay unpacked)
        BAR.update(misses=keep_bar.get("misses", 0), told=keep_bar.get("told", False))
        BAR_WEAK.clear()
        BAR_WEAK.update(keep_weak)
    return out


def watch_keys(t0, events, done):
    """Its own thread: the keys of WATCH_KEYS and the mouse buttons, as they are pressed while Roblox is the window
    in front. events gets [seconds since t0, "KEY" / "MOUSE", name, seconds held, x, y] (x, y: where in the game
    window, mouse only). It only asks Windows whether a key is down: nothing is sent."""
    vks = {key: (VK_SHIFT if key == "shift" else user32.MapVirtualKeyW(0x39 if key == "space" else US_SCAN[key], 3))
           for key in WATCH_KEYS}
    down, front, front_at, rect = {}, None, -1e9, None
    while not done.is_set():
        now = time.perf_counter()
        if now - front_at > 0.1:
            front, front_at = foreground_roblox(), now
            rect = client_rect(front) if front else None
        for kind, names in (("KEY", vks), ("MOUSE", WATCH_MOUSE)):
            for name, vk in names.items():
                is_down = _down(vk)
                if is_down and (kind, name) not in down:
                    if not front:
                        continue                 # (pressed somewhere else: not the game's)
                    x = y = None
                    if kind == "MOUSE":
                        pt = wintypes.POINT()
                        user32.GetCursorPos(ctypes.byref(pt))
                        if not rect or not (0 <= pt.x - rect["left"] < rect["width"]
                                            and 0 <= pt.y - rect["top"] < rect["height"]):
                            continue             # (a click outside the game's picture: its title bar, another window)
                        x, y = pt.x - rect["left"], pt.y - rect["top"]
                    down[(kind, name)] = (now, x, y)
                elif not is_down and (kind, name) in down:
                    t, x, y = down.pop((kind, name))
                    events.append([round(t - t0, 3), kind, name, round(max(0.01, now - t), 3), x, y])
                    WATCH["keys"] = len(events)
        time.sleep(0.003)
    now = time.perf_counter()
    for (kind, name), (t, x, y) in down.items():
        events.append([round(t - t0, 3), kind, name, round(max(0.01, now - t), 3), x, y])


def watch_keys_text(events):
    lines = ["# XinRosa Macro, Watch only: what was pressed in Roblox. Seconds count from the same moment as in frames.txt.",
             "# seconds|KEY|name|seconds held", "# seconds|MOUSE|button|seconds held|x,y in the game window"]
    for at, kind, name, held, x, y in sorted(events, key=lambda e: e[0]):
        lines.append(f"{at:.3f}|{kind}|{name}|{held:.3f}" + (f"|{x},{y}" if kind == "MOUSE" else ""))
    return "\n".join(lines) + "\n"


def watch_pack(folder, stamp):
    """The folder's files into zip files of WATCH_PART at most (the text files first, in the first one); the
    pictures are stored as they are (they are packed already). Returns the zip files' names."""
    files = sorted(p for p in folder.iterdir() if p.is_file())
    files.sort(key=lambda p: (p.suffix != ".txt", p.name))
    parts, part, size = [], None, 0
    try:
        for p in files:
            n = p.stat().st_size
            if part is None or (size and size + n > WATCH_PART):
                if part is not None:
                    part.close()
                name = f"watch_{stamp}_{len(parts) + 1}.zip"
                part, size = zipfile.ZipFile(WATCH_DIR / name, "w", zipfile.ZIP_STORED), 0
                parts.append(name)
            part.write(p, p.name)
            size += n
    finally:
        if part is not None:
            part.close()
    return parts


def watch_save(path, ext, img, *params):
    """A picture into a file. Packed in memory and written as bytes: OpenCV's own file writing fails, without a
    word, where the folder's name has letters outside English (a Windows user name with an accent)."""
    ok, buf = cv2.imencode(ext, img, list(params))
    if not ok:
        raise ValueError(f"the picture couldn't be packed as {ext}")
    path.write_bytes(buf.tobytes())


def watch_run(hwnd):
    stamp = time.strftime("%Y%m%d_%H%M%S")
    folder = WATCH_DIR / f"watch_{stamp}"
    events, done = [], threading.Event()
    why, notes, t0, size_note = "you stopped it", None, time.perf_counter(), ""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        start_window(hwnd)                       # (the window's one size; nothing is sent to the game)
        time.sleep(0.5)
        rect = client_rect(hwnd)
        if rect and (rect["width"], rect["height"]) != FIXED_SIZE:
            size_note = (f" The game window is {rect['width']}x{rect['height']}, not {FIXED_SIZE[0]}x{FIXED_SIZE[1]}: "
                         "the pictures are taken as it is.")
        log("Watch only is ON: play by hand, the macro presses and clicks nothing. A picture of the game window is "
            "kept every second, with what the macro can read in it and your key presses and clicks in Roblox. "
            f"{keep(hotkey_name('raid')) if hotkey('raid')['vk'] else 'A stop key'} or Stop & save (Customize page) ends it; "
            f"{WATCH_MAX / 60:.0f} minutes at most." + size_note)
        t0 = time.perf_counter()
        WATCH["t0"] = t0
        threading.Thread(target=watch_keys, args=(t0, events, done), daemon=True, name="watch-keys").start()
        notes = open(folder / "frames.txt", "w", encoding="utf-8")
        notes.write("XinRosa Macro, Watch only: what the macro read in each picture (NNNNN.jpg). Places are in the "
                    "game window, (left, top, right, bottom).\n")
        last_png, last_small, gone = -1e9, None, None
        with mss.MSS() as sct:
            while WATCH["on"] and not STOP.is_set():
                t = time.perf_counter() - t0
                if t > WATCH_MAX:
                    why = f"{WATCH_MAX / 60:.0f} minutes were up"
                    break
                rect = client_rect(hwnd) if user32.IsWindow(hwnd) else None
                if not rect:
                    gone = t if gone is None else gone
                    if t - gone > WATCH_GONE:
                        why = "Roblox's window was gone (closed or minimized)"
                        break
                    time.sleep(0.5)
                    continue
                gone = None
                img = cv2.cvtColor(np.asarray(sct.grab(rect)), cv2.COLOR_BGRA2BGR)
                n = WATCH["n"] + 1
                h, w = img.shape[:2]
                watch_save(folder / f"{n:05d}.jpg", ".jpg", img, cv2.IMWRITE_JPEG_QUALITY, 90)
                watch_save(folder / f"{n:05d}_bar.png", ".png", img[0:int(0.17 * h), int(0.25 * w):int(0.75 * w)])
                small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (160, 90), interpolation=cv2.INTER_AREA)
                if t - last_png >= 5.0 and (last_small is None or float(cv2.absdiff(small, last_small).mean()) > 6.0):
                    # (the whole window with every pixel as it is, every 5 seconds, when the picture has changed)
                    watch_save(folder / f"{n:05d}.png", ".png", img)
                    last_png, last_small = t, small
                WATCH["n"] = n
                notes.write(f"\n=== {n:05d}  {t:.2f} s  {w}x{h}\n" + "\n".join(watch_read(img, n)) + "\n")
                notes.flush()
                while WATCH["on"] and not STOP.is_set() and time.perf_counter() - t0 < t + 1.0:
                    time.sleep(0.02)
    except Stopped:
        pass
    except Exception as exc:
        why = f"something went wrong ({type(exc).__name__}: {exc})"
        log(f"!! Watch only: {type(exc).__name__}: {exc}")
    finally:
        done.set()
        time.sleep(0.05)
        secs, n = time.perf_counter() - t0, WATCH["n"]
        try:
            if notes is not None:
                notes.close()
            (folder / "keys.txt").write_text(watch_keys_text(events), encoding="utf-8")
            try:
                version = (ROOT / "version.txt").read_text(encoding="utf-8").strip()
            except OSError:
                version = "?"
            (folder / "info.txt").write_text(
                f"XinRosa Macro V{version}, Watch only\nstarted {stamp}\npictures {n} in {secs:.0f} s\n"
                f"ended because {why}\nreader in use: {READER['use']}\nwindow size wanted: {FIXED_SIZE[0]}x{FIXED_SIZE[1]}\n"
                f"keys watched: {', '.join(WATCH_KEYS)} and the mouse buttons (only while Roblox was in front)\n"
                f"key presses and clicks: {len(events)}\n", encoding="utf-8")
            if n:
                parts = watch_pack(folder, stamp)
                mb = sum((WATCH_DIR / p).stat().st_size for p in parts) / 1048576
                for p in folder.iterdir():
                    p.unlink()
                folder.rmdir()
                WATCH.update(files=parts, last=f"Saved {n} pictures ({mb:.0f} MB) in the macro folder: watch\\{parts[0]}"
                             + (f" to _{len(parts)}.zip" if len(parts) > 1 else ""))
                log(f"Watch only is OFF ({why}): {n} pictures and {len(events)} key presses and clicks, {mb:.0f} MB, saved "
                    f"in the macro folder as watch\\{parts[0]}" + (f" to _{len(parts)}.zip ({len(parts)} files)" if len(parts) > 1 else "")
                    + ". Nothing was sent anywhere.")
            else:
                for p in folder.iterdir():
                    p.unlink()
                folder.rmdir()
                WATCH.update(files=[], last="Nothing was saved: no picture could be taken")
                log(f"Watch only is OFF ({why}): no picture could be taken, nothing was saved.")
        except Exception as exc:
            WATCH["last"] = f"Couldn't pack it ({type(exc).__name__}); the pictures are in watch\\watch_{stamp}"
            log(f"!! Watch only: couldn't pack the pictures ({type(exc).__name__}: {exc}). They are in the macro "
                f"folder, watch\\watch_{stamp}.")
        WATCH["on"] = False
        PTEST.update(on=False, what="path test")
        STOP.clear()


def ability_test():
    """v44, the Raids & Paths page's "Try it now": auto ability off for the ticked slots, right now, in the game as
    it stands (no team switch needed to see it work). A stop key, or the window's Stop, ends it."""
    if running_now() or REC["armed"]:
        raise ValueError("stop the macro (or the recording) first")
    slots = ability_slots()
    if not slots:
        raise ValueError("tick at least one slot first")
    hwnd = find_roblox_window()
    if not hwnd:
        raise ValueError("Roblox isn't open")

    def run():
        PTEST.update(on=True, what="auto ability test")
        try:
            log(f"Auto ability: trying it now for slot{'s' if len(slots) > 1 else ''} {', '.join(str(n) for n in slots)}"
                " (your champions' cards on the bar). F7 stops it.")
            focus(hwnd)
            pause(1.0)
            start_window(hwnd)
            pause(0.5)
            rect = client_rect(hwnd)
            if not rect:
                log("!! Auto ability: Roblox's window isn't in view (minimized?): nothing was changed")
                return
            with mss.mss() as sct:
                done = ability_off(sct, hwnd, rect, slots, "Try it now")
            log("Auto ability: done. " + (", ".join(f"slot {n}: {how}" for n, how in sorted(done.items())) or "Nothing was changed."))
        except Stopped:
            log("Auto ability: stopped. (If a champion's card stays open, right-click that champion once.)")
        except Exception as exc:
            log(f"!! Auto ability: {type(exc).__name__}: {exc}")
        finally:
            PTEST.update(on=False, what="path test")
            STOP.clear()

    threading.Thread(target=run, daemon=True, name="ability-test").start()


# The Cursed Street 30 minutes farm (XinRosa, Dec 4), from Curse City's spawn: 1. path_to_fridge.txt (W held with Q
# dashes, D, W), 2. fridge_gem.txt (Space, W and A taps), 3. one very short W tap, 4. one W+A tap (both keys
# together); then (roof_trip) 3 s, zoom all the way out and look from above, 1 s, and Camp points on the rooftop's
# 3 camps (GEM_PATH2_CAMPS).
GEM_PATH2_WALK = [
    [0, "w", 5.659], [0.461, "q", 0.167], [0.878, "q", 0.179], [1.301, "q", 0.202], [1.698, "q", 0.203],
    [2.149, "q", 0.205], [2.553, "q", 0.191], [3.012, "q", 0.185], [3.412, "q", 0.191], [3.872, "q", 0.16],
    [4.279, "q", 0.207], [4.746, "q", 0.184], [5.245, "q", 0.153], [6.514, "d", 1.503], [6.523, "w", 1.497],
    [6.649, "q", 0.158], [7.086, "q", 0.157], [7.531, "q", 0.173], [8.542, "d", 2.116], [8.755, "q", 0.149],
    [10.967, "w", 0.85], [12.142, "d", 0.482], [13.345, "d", 0.061], [14.097, "w", 1.045]]
GEM_PATH2_GAP = 0.5       # (between the two recordings)
GEM_PATH2_TAP = 0.04      # (the tiny W)
GEM_PATH2_WA = 0.07       # (the W+A tap after it: as long as her own taps in the recordings)
# The 3 camps in that view (left, top right, bottom right), from XinRosa's screenshots of Dec 4 15:30 (window
# 1920x1010, each screenshot lined up with the game's own Travel / Auto buttons). Saved as a camp point set.
GEM_PATH2_SET = "Gem path 2 rooftop"
GEM_PATH2_CAMPS = [[0.1432, 0.4], [0.6667, 0.1149], [0.8693, 0.8911]]
GEM_PATH2_KEYS = [
    [0, "space", 0.109], [0.236, "space", 0.117], [0.472, "w", 0.073], [0.606, "w", 0.082],
    [1.746, "space", 0.096], [1.942, "space", 0.119], [2.156, "w", 0.065], [2.276, "w", 0.065],
    [2.378, "w", 0.073], [3.865, "w", 0.068], [4.027, "w", 0.076], [4.575, "w", 0.056], [5.006, "w", 0.058],
    [5.433, "w", 0.068], [6.039, "space", 0.143], [6.33, "space", 0.14], [6.553, "a", 0.091], [6.695, "a", 0.113],
    [7.891, "a", 0.073], [8.169, "a", 0.062], [8.512, "a", 0.089], [8.941, "a", 0.073], [9.357, "a", 0.05],
    [9.691, "a", 0.043]]


def gem_path2_keys():
    """The walk, then fridge_gem, then the tiny W tap 0.3 s after the last key, then a W+A tap 0.3 s after that:
    one key list for play_timed."""
    walk, fridge = clean_keys(GEM_PATH2_WALK), clean_keys(GEM_PATH2_KEYS)
    off = max(at + held for at, _, held in walk) + GEM_PATH2_GAP
    keys = walk + [[round(at + off, 3), key, held] for at, key, held in fridge]
    end = max(at + held for at, _, held in keys)
    tap = round(end + 0.3, 3)
    wa = round(tap + GEM_PATH2_TAP + 0.3, 3)
    return clean_keys(keys + [[tap, "w", GEM_PATH2_TAP], [wa, "w", GEM_PATH2_WA], [wa, "a", GEM_PATH2_WA]])


# --- Free recorder: your own movement, anywhere (not tied to a raid path), saved as a file you can send -------------
FREE_REC = {"on": False, "count": 0, "t0": 0.0, "last": "", "text": "", "file": ""}
REC_DIR = ROOT / "recordings"


def free_rec_start():
    """Window button: record W A S D, Q, E, T, Space and Shift from the first key pressed in Roblox until the record
    key (Ctrl+R) or the window's Stop & save. Saved as recordings\\free_<date>_<time>.rec and kept as text to copy."""
    if running_now() or REC["armed"] or PTEST["on"]:
        raise ValueError("stop what is running first")
    if FREE_REC["on"]:
        raise ValueError("a recording is already going")
    REC_CAM.clear()
    FREE_REC.update(on=True, count=0, t0=time.perf_counter(), last="")
    stop = (f"press {keep(hotkey_name('record'))} or click Stop & save in the window" if hotkey("record")["vk"]
            else "click Stop & save in the window")
    log(f"Free recording: it starts with your first key in Roblox. When you are done, {stop}. "
        "Recorded: W A S D, Q, E, T, Space and Shift (no mouse), and the Test keys' camera moves.")
    threading.Thread(target=free_rec_run, daemon=True, name="free-record").start()


def free_rec_stop(save=True):
    if FREE_REC["on"]:
        FREE_REC["keep"] = bool(save)
        FREE_REC["on"] = False


def free_rec_text(keys):
    """The recording as text: one line per key press, "start ms|KEY|held ms|scXX" (the .rec kind recording_keys reads)."""
    scans = {v: k for k, v in REC_SCANS.items()}
    lines = ["# XinRosa Macro free recording: start ms|KEY|held ms|scan code. Time 0 is the first key."]
    for at, key, held in keys:
        if key in CAM_KEYS:              # (a camera move: "start ms|CAM|ms|name")
            lines.append(f"{int(round(at * 1000))}|CAM|{int(round(held * 1000))}|{key}")
            continue
        lines.append(f"{int(round(at * 1000))}|KEY|{int(round(held * 1000))}|sc{scans.get(key, 0):02X}")
    return "\n".join(lines) + "\n"


def free_rec_run():
    vks = {key: (VK_SHIFT if key == "shift" else user32.MapVirtualKeyW(0x39 if key == "space" else US_SCAN[key], 3))
           for key in REC_KEYS}
    down, keys, t0 = {}, [], None
    front, front_at = False, 0.0
    FREE_REC["keep"] = True
    while FREE_REC["on"]:
        now = time.perf_counter()
        if _down(0x1B):
            FREE_REC.update(on=False, keep=False)
            break
        if t0 is None and now - front_at > 0.1:
            front, front_at = bool(foreground_roblox()), now     # (it only starts with a key pressed in Roblox)
        for key, vk in vks.items():
            is_down = _down(vk)
            if is_down and key not in down:
                if t0 is None:
                    if not front:
                        continue
                    t0 = now
                down[key] = now
            elif not is_down and key in down:
                t = down.pop(key)
                keys.append([round(t - t0, 3), key, round(max(0.03, now - t), 3)])
        while REC_CAM:                # a test key was pressed (in Roblox): its camera move goes in at that moment
            t, cam = REC_CAM.popleft()
            if t0 is None:
                t0 = t
            keys.append([round(max(0.0, t - t0), 3), cam, CAM_KEYS[cam]])
        FREE_REC["count"], FREE_REC["t0"] = len(keys) + len(down), (t0 or now)
        if t0 is not None and now - t0 > 600:
            break                        # (10 minutes at most)
        time.sleep(0.002)
    FREE_REC["on"] = False
    now = time.perf_counter()
    for key, t in down.items():
        keys.append([round(t - t0, 3), key, round(max(0.03, now - t), 3)])
    if not FREE_REC.get("keep", True):
        FREE_REC["last"] = "cancelled"
        log("Free recording cancelled: nothing was saved.")
        return
    if not keys:
        FREE_REC["last"] = "nothing recorded"
        log("Free recording: no key was pressed, nothing was saved.")
        return
    keys.sort(key=lambda k: k[0])
    text = free_rec_text(keys)
    secs = max(at + held for at, _, held in keys)
    name = "free_" + time.strftime("%Y%m%d_%H%M%S") + ".rec"
    try:
        REC_DIR.mkdir(exist_ok=True)
        (REC_DIR / name).write_text(text, encoding="utf-8")
        where = f"recordings\\{name}"
    except OSError as exc:
        where = f"(the file couldn't be written: {exc})"
    FREE_REC.update(text=text, file=name, last=f"saved: {len(keys)} key presses, {secs:.1f} s")
    log(f"Free recording saved: {len(keys)} key presses, {secs:.1f} s, {where}. Copy it from the Hotkeys page, or send "
        "the file.")


# --- Discord commands (optional): your own bot answers you, and only you, in one channel -----------------------------
# Settings (Discord & Webhook page): discord_on, discord_token (YOUR OWN bot's token: it stays in config.json on this
# PC, it is never logged, never put in a report), discord_channel (the channel's ID), discord_owner (your user ID).
# The bot reads that one channel every few seconds over Discord's web API (no extra program, no open port) and
# answers !status !pause !resume !stop !screenshot !help, from the owner only. Everyone else is ignored, silently.

DISCORD = {"state": "off", "text": "off", "last": None, "last_cmd": "", "seen": None, "fail": 0}
DISCORD_API = "https://discord.com/api/v10"


def discord_set():
    cfg = SHARED.get("cfg") or {}
    token, chan, owner = (str(cfg.get(k) or "").strip() for k in ("discord_token", "discord_channel", "discord_owner"))
    ok = (bool(cfg.get("discord_on")) and token.count(".") == 2 and len(token) >= 50
          and chan.isdigit() and owner.isdigit())
    return (token, chan, owner) if ok else None


def discord_call(token, method, path, payload=None, image=None, timeout=15, file=None):
    """One call to Discord's API as your bot. Returns the decoded answer (or None for an empty one). image: a jpg
    to attach; file: any file to attach, as (name, type, bytes)."""
    if image is not None and file is None:
        file = ("roblox.jpg", "image/jpeg", image)
    headers = {"Authorization": "Bot " + token,
               "User-Agent": "DiscordBot (https://github.com/janette16/champions-bot, 22)"}
    data = None
    if file is not None:
        boundary = uuid.uuid4().hex
        data = (f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
                f'Content-Type: application/json\r\n\r\n{json.dumps(payload or {})}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="files[0]"; filename="{file[0]}"\r\n'
                f'Content-Type: {file[1]}\r\n\r\n').encode() + file[2] + f"\r\n--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(DISCORD_API + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8")) if raw else None


def discord_status_text():
    brain, cfg = SHARED.get("brain"), SHARED.get("cfg") or {}
    doing = ("Paused" if PAUSE["on"] else "Rejoining" if REJOINING["on"] else
             queue_label() + ": " + str(QUEUE.get("step") or "starting")
             if QUEUE["on"] else "Geto" if GETO["on"] else
             "Going into a raid" if AUTORAID["on"] else "Going to the gem spot" if GOTO["on"] else
             "Raid macro" if ENABLED else "Gem farm" if FARMING else "Idle")
    lines = ["**" + doing + "**"]
    if brain is not None:
        w, l = brain.session.get("wins", 0), brain.session.get("losses", 0)
        lines.append(f"Raids this session: {brain.runs} ({w} won, {l} lost)")
        left = brain.wins_now()
        if left is not None:
            lines.append(f"Wins left this hour: {'' if left[1] else 'about '}{left[0]}/{logic.RAID_WINS}")
    rate, gained = gems_display()
    if gained:
        lines.append(f"{gained} Gems this session" + (f" ({rate} per hour)" if rate != "-" else ""))
    if GETO_INFO.get("kills"):
        lines.append(f"Geto kills: {GETO_INFO['kills']}")
    return "\n".join(lines)


def discord_command(text):
    """What one command does. Returns (answer text, picture bytes or None)."""
    cmd = text.strip().lower().split()[0] if text.strip() else ""
    if cmd in ("!status", "status"):
        return discord_status_text(), None
    if cmd in ("!pause", "pause"):
        if PAUSE["on"]:
            return "Already paused. `!resume` carries on.", None
        if not running_now():
            return "Nothing is running.", None
        pause_set(True)
        return "Paused. `!resume` carries on from the same spot. (The game keeps going.)", None
    if cmd in ("!resume", "resume", "!unpause"):
        if not PAUSE["on"]:
            return "It isn't paused.", None
        pause_set(False)
        return "Resumed.", None
    if cmd in ("!stop", "stop"):
        if not remote_stop():
            return "Nothing is running.", None
        return "Stopped. The macro is off. (`!start`, or Start on the panel, starts it again.)", None
    if cmd in ("!start", "start"):
        try:
            return "Started: " + remote_start(panel_mode()) + ".", None
        except ValueError as exc:
            return f"Not started: {exc}.", None
    if cmd in ("!panel", "panel"):
        if PANEL["state"] != "on":
            return "The buttons aren't connected yet. Try again in a moment.", None
        PANEL["ask"] = True
        return "Posting the panel.", None
    if cmd in ("!screenshot", "!shot", "screenshot"):
        shot = webhook_shot(find_roblox_window())
        return ("Roblox right now:" if shot else "Can't see the Roblox window (closed or minimized)."), shot
    if cmd in ("!reset", "reset"):
        try:
            return "Reset Character: " + remote_reset() + ".", None
        except ValueError as exc:
            return f"Reset Character not started: {exc}.", None
    if cmd in ("!help", "help", "!commands"):
        return "`!status`  `!pause`  `!resume`  `!stop`  `!start`  `!screenshot`  `!reset`  `!panel`", None
    return None, None


def discord_loop():
    """Runs for as long as the bot does; does nothing until Discord commands are set up and switched on."""
    token_told = None
    while True:
        time.sleep(4.0)
        try:
            setup = discord_set()
            if not setup:
                DISCORD.update(state="off", text="off", seen=None, fail=0)
                continue
            token, chan, owner = setup
            if token_told == token:                   # (this token was refused: wait for a new one)
                time.sleep(10)
                continue
            if DISCORD["seen"] is None or DISCORD.get("chan") != chan:
                newest = discord_call(token, "GET", f"/channels/{chan}/messages?limit=1") or []
                DISCORD.update(seen=newest[0]["id"] if newest else "0", chan=chan, state="ok", text="connected", fail=0)
                log("Discord commands: connected. Type !status in your channel.")
                continue                              # (only what is written from now on counts)
            msgs = discord_call(token, "GET", f"/channels/{chan}/messages?after={DISCORD['seen']}&limit=20") or []
            DISCORD.update(state="ok", fail=0)
            for m in sorted(msgs, key=lambda x: int(x["id"])):
                DISCORD["seen"] = m["id"]
                if str((m.get("author") or {}).get("id")) != owner or (m.get("author") or {}).get("bot"):
                    continue                          # (not you: ignored, no answer)
                text = re.sub(r"^\s*<@!?\d+>\s*", "", m.get("content") or "")     # ("@YourBot status" works too)
                answer, shot = discord_command(text)
                if answer is None:
                    continue
                DISCORD.update(last=time.time(), last_cmd=text.strip().split()[0][:20], text="connected")
                log(f"Discord: {DISCORD['last_cmd']} from you, answered")
                discord_call(token, "POST", f"/channels/{chan}/messages",
                             {"content": answer, "message_reference": {"message_id": m["id"]},
                              "allowed_mentions": {"parse": []}}, shot)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                token_told = (discord_set() or [None])[0]
                DISCORD.update(state="bad", text="the bot token was refused")
                log("!! Discord commands: Discord refused the bot token. Paste a new one (Developer Portal > your "
                    "bot > Reset Token).")
            elif exc.code in (403, 404):
                if DISCORD["text"] != "can't read that channel":
                    log("!! Discord commands: the bot can't read that channel. Check the channel ID, and that your "
                        "bot was invited to the server and may read and send messages there.")
                DISCORD.update(state="bad", text="can't read that channel", seen=None)
                time.sleep(30)
            elif exc.code == 429:
                time.sleep(min(60.0, float(exc.headers.get("Retry-After") or 5)))
            else:
                DISCORD.update(state="warn", text=f"Discord answered {exc.code}")
                time.sleep(20)
        except Stopped:
            pass
        except Exception as exc:                      # (no internet, a hiccup: quietly try again, slower)
            DISCORD["fail"] += 1
            if DISCORD["fail"] >= 3:
                DISCORD.update(state="warn", text=f"can't reach Discord ({type(exc).__name__})")
            time.sleep(min(60.0, 5.0 * DISCORD["fail"]))


# --- Discord panel: buttons in your channel (Start, Pause / Resume, Stop, Status, Screenshot, Send log, Restart
# Roblox, and what Start runs). A button press reaches the macro over a live connection to Discord (its "gateway":
# one outgoing connection, no open port, no extra package); the typed commands above keep working without it.
# Only the owner's presses do anything. The token goes to Discord only: never into the log.

DISCORD_GATEWAY = "wss://gateway.discord.gg/?v=10&encoding=json"
# (v27, XinRosa: the Queue page's presets on the panel too, under the same names. "Auto raid" is now listed as
# "15 Raids then gem farm until Raid reset", "Auto gem farm" as "Gem farm only": what they start is unchanged.)
PANEL_MODES = (("queue", "Queue", "Your own steps from the Queue page"),
               ("gemtrip", "Gem farm only", "The farm picked on the Gem Farm page, non-stop"),
               ("geto_gem", "Geto and Gem farm", "Geto first, then the gem farm, back to Geto every time he is alive"),
               ("raid_geto", "2 Raid and Geto", "Two raids, then Geto, and again. Gems when the hour's wins are used"),
               ("autoraid", "15 Raids then gem farm until Raid reset",
                "The hour's 15 raids, then the gem farm until xx:00, and again"))
# v33 (XinRosa, Dec 7: "have it where you can switch between Small chest and Both chests from the panel")
PANEL_CHESTS = (("small", "Small chest", "After the boss: Results, then Retry. No chest is opened with E"),
                ("both", "Both chests", "After the boss E opens the chests (the Big chest takes a raid key)"))
PANEL = {"state": "off", "id": None, "chan": None, "last": "", "sig": None, "edited": 0.0, "ask": False,
         "restart": False, "tried": 0.0}
LOG_MINUTES = 30     # "Send log" on the panel: this much of the log (the window's Send log makes the long one)


class WSClosed(Exception):
    """The other side closed the websocket (code: its close code, 1006 = the connection just dropped)."""
    def __init__(self, code, why=""):
        super().__init__(f"closed ({code})")
        self.code = code


class WebSocket:
    """A small websocket client (RFC 6455), enough for Discord's gateway: text messages both ways, ping / pong,
    split messages, close. wss:// (TLS, the certificate is checked) or ws://."""

    def __init__(self, url, timeout=20):
        u = urllib.parse.urlsplit(url)
        secure = u.scheme == "wss"
        host, port = u.hostname, u.port or (443 if secure else 80)
        raw = socket.create_connection((host, port), timeout=timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host) if secure else raw
            self.buf, self.parts, self.lock = bytearray(), [], threading.Lock()
            key = base64.b64encode(os.urandom(16)).decode()
            path = (u.path or "/") + ("?" + u.query if u.query else "")
            where = host if port in (80, 443) else f"{host}:{port}"
            self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {where}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                               "User-Agent: XinRosaMacro\r\n\r\n").encode("ascii"))
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = self.sock.recv(4096)
                if not chunk or len(head) > 65536:
                    raise OSError("no websocket answer")
                head += chunk
            head, rest = head.split(b"\r\n\r\n", 1)
            lines = head.decode("latin-1").split("\r\n")
            if len(lines[0].split()) < 2 or lines[0].split()[1] != "101":
                raise OSError("the websocket was refused")
            got = {l.split(":", 1)[0].strip().lower(): l.split(":", 1)[1].strip() for l in lines[1:] if ":" in l}
            want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
            if got.get("sec-websocket-accept") != want.decode():
                raise OSError("the websocket answer doesn't match")
            self.buf += rest
            self.sock.settimeout(1.0)
        except BaseException:
            raw.close()
            raise

    def send(self, data, opcode=1):
        data = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        n, mask = len(data), os.urandom(4)
        head = bytes([0x80 | opcode]) + (bytes([0x80 | n]) if n < 126 else
                                         bytes([0x80 | 126]) + n.to_bytes(2, "big") if n < 65536 else
                                         bytes([0x80 | 127]) + n.to_bytes(8, "big"))
        body = bytes(b ^ mask[i & 3] for i, b in enumerate(data))    # (what a client sends is always masked)
        with self.lock:
            self.sock.sendall(head + mask + body)

    def _frame(self):
        """One whole frame out of what has arrived: (last piece?, opcode, data); None while it isn't all there."""
        b = self.buf
        if len(b) < 2:
            return None
        n, i = b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, i = int.from_bytes(b[2:4], "big"), 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, i = int.from_bytes(b[2:10], "big"), 10
        if n > 32_000_000:
            raise OSError("a websocket message is too big")
        mask = None
        if b[1] & 0x80:
            if len(b) < i + 4:
                return None
            mask, i = bytes(b[i:i + 4]), i + 4
        if len(b) < i + n:
            return None
        data = bytes(b[i:i + n])
        if mask:
            data = bytes(x ^ mask[j & 3] for j, x in enumerate(data))
        fin, op = bool(b[0] & 0x80), b[0] & 0x0F
        del b[:i + n]
        return fin, op, data

    def recv(self, timeout):
        """The next text message, or None if none came in `timeout` seconds. WSClosed when it is closed."""
        end = time.monotonic() + timeout
        while True:
            frame = self._frame()
            if frame is None:
                if time.monotonic() >= end:
                    return None
                try:
                    chunk = self.sock.recv(65536)
                except (socket.timeout, TimeoutError, ssl.SSLWantReadError):
                    continue
                if not chunk:
                    raise WSClosed(1006)
                self.buf += chunk
                continue
            fin, op, data = frame
            if op == 8:
                raise WSClosed(int.from_bytes(data[:2], "big") if len(data) >= 2 else 1005)
            if op == 9:
                self.send(data, 10)              # ping: answer it
                continue
            if op == 10:
                continue
            if op in (1, 2):
                self.parts = [data]
            elif op == 0:
                self.parts.append(data)
            if fin:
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


def panel_mode():
    mode = str((SHARED.get("cfg") or {}).get("discord_mode") or "queue")
    return mode if mode in [m[0] for m in PANEL_MODES] else "queue"


def panel_chests():
    """The Chests choice of Raids & Paths, as the panel shows it: "small" / "both"."""
    value = str((SHARED.get("cfg") or {}).get("chests") or "small")
    return value if value in ("small", "both") else "small"


def panel_body(owner):
    """The panel as Discord wants it: the text on top (what the macro is doing), then the rows of buttons."""
    mode = panel_mode()
    name = next(m[1] for m in PANEL_MODES if m[0] == mode)
    chests = panel_chests()
    text = ["**XinRosa Macro \u00b7 control panel**", discord_status_text(), f"Start runs: **{name}**",
            "Chests: **" + next(c[1] for c in PANEL_CHESTS if c[0] == chests) + "**"]
    if PANEL["last"]:
        text.append("> " + PANEL["last"])
    text.append(f"*Only <@{owner}> can use this panel.*")

    def button(cid, label, style):
        return {"type": 2, "style": style, "label": label, "custom_id": "xr:" + cid}
    # (Auto gem farm: the farm that is picked, by its name)
    farm_about = f"{GEM_SPOT_NAMES[gem_spot()]}: non-stop, a jump every {AFK_JUMP / 60:g} minutes"[:100]
    # (15 Raids then gem farm = F4: what it does until xx:00 is the choice on Raids & Paths)
    auto_about = (f"15 raids, then {WINS_OUT_NAMES[wins_out()]}" + ("" if wins_out() == "stay" else " until xx:00")
                  + " (set on Raids & Paths)")[:100]
    rows = [
        {"type": 1, "components": [button("start", "\u25b6 Start", 3), button("pause", "\u23f8 Pause / Resume", 1),
                                   button("stop", "\u23f9 Stop", 4)]},
        {"type": 1, "components": [button("status", "Status", 2), button("shot", "Screenshot", 2),
                                   button("log", f"Send log ({LOG_MINUTES} min)", 2),
                                   button("restart", "Restart Roblox", 4),
                                   button("reset", "Reset Character", 2)]},
        {"type": 1, "components": [{"type": 3, "custom_id": "xr:mode", "placeholder": "Switch mode\u2026",
                                    "options": [{"label": label, "value": value,
                                                 "description": (farm_about if value == "gemtrip" else
                                                                 auto_about if value == "autoraid" else about),
                                                 "default": value == mode} for value, label, about in PANEL_MODES]}]},
        {"type": 1, "components": [{"type": 3, "custom_id": "xr:chests", "placeholder": "Chests\u2026",
                                    "options": [{"label": label, "value": value, "description": about[:100],
                                                 "default": value == chests} for value, label, about in PANEL_CHESTS]}]},
    ]
    return {"content": "\n".join(text)[:1900], "components": rows, "allowed_mentions": {"parse": []}}


def panel_post(token, chan, owner):
    """A new panel at the bottom of the channel; the one before it is taken away."""
    old = PANEL["id"] if PANEL["chan"] == chan else None
    body = panel_body(owner)
    msg = discord_call(token, "POST", f"/channels/{chan}/messages", body) or {}
    PANEL.update(id=str(msg.get("id") or "") or None, chan=chan, sig=body["content"], edited=time.time(), ask=False)
    if PANEL["id"]:
        changes = {"discord_panel": [chan, PANEL["id"]]}
        save_user_config(changes)
        if SHARED.get("cfg") is not None:
            SHARED["cfg"].update(changes)
    if old and old != PANEL["id"]:
        try:
            discord_call(token, "DELETE", f"/channels/{chan}/messages/{old}")
        except Exception:
            pass


def panel_ensure(token, chan, owner):
    """Connected: the panel from last time gets its buttons back (it is brought up to date); none yet: a new one."""
    saved = (SHARED.get("cfg") or {}).get("discord_panel")
    if isinstance(saved, list) and len(saved) == 2 and str(saved[0]) == chan and str(saved[1]).isdigit():
        body = panel_body(owner)
        try:
            discord_call(token, "PATCH", f"/channels/{chan}/messages/{saved[1]}", body)
            PANEL.update(id=str(saved[1]), chan=chan, sig=body["content"], edited=time.time())
            return
        except urllib.error.HTTPError as exc:
            if exc.code not in (403, 404):
                raise
    panel_post(token, chan, owner)


def panel_tick(token, chan, owner):
    """Now and then while connected: post the panel if it was asked for, make sure there is one, and bring its
    text up to date."""
    now = time.time()
    if PANEL["ask"]:
        PANEL["ask"] = False
        panel_post(token, chan, owner)
        log("Discord panel: posted in your channel.")
        return
    if not PANEL["id"] or PANEL["chan"] != chan:
        if now - PANEL["tried"] >= 30:
            PANEL["tried"] = now
            panel_ensure(token, chan, owner)
        return
    if now - PANEL["edited"] < 20:
        return
    body = panel_body(owner)
    # (the gems line changes every half minute while farming: on its own it brings the panel up to date once a minute)
    calm = lambda text: [l for l in (text or "").split("\n") if "Gems this session" not in l]
    if body["content"] != PANEL["sig"] and (calm(body["content"]) != calm(PANEL["sig"]) or now - PANEL["edited"] >= 60):
        PANEL.update(sig=body["content"], edited=now)
        try:
            discord_call(token, "PATCH", f"/channels/{chan}/messages/{PANEL['id']}", body)
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            PANEL.update(id=None, tried=0.0)      # (the panel was deleted in Discord: a new one, next time round)


def remote_start(what):
    """Start one of the five things from Discord, with the same checks as the window's buttons. Returns what it
    started; ValueError(the reason) when it can't."""
    name = next((m[1] for m in PANEL_MODES if m[0] == what), None)
    if name is None:
        raise ValueError("unknown start")
    if not SHARED.get("ready"):
        raise ValueError("still loading the screen reader")
    if (REJOINING["on"] or GETO["on"] or QUEUE["on"] or AUTORAID["on"] or GOTO["on"] or PTEST["on"] or REC["armed"]
            or FREE_REC["on"] or CAMERA_TEST["on"]):
        raise ValueError("something is running: press Stop first")
    if ENABLED or FARMING:
        raise ValueError(("the raid macro" if ENABLED else "the gem farm") + " is on: press Stop first")
    hwnd = find_roblox_window()
    if not hwnd:
        raise ValueError("Roblox isn't open: press Restart Roblox, wait until the game is in, then Start")
    if what == "queue" and not queue_list(SHARED.get("cfg") or {}):
        raise ValueError("the queue has no steps yet: add one on the Queue page")
    try:
        focus(hwnd)                   # (Roblox to the front, so the keys land there)
    except BaseException:
        pass
    log(f"Discord: Start pressed: {name}")
    if what == "raid":
        F7_PRESSED.set()
    elif what == "queue":
        start_queue()
    elif what == "autoraid":
        start_auto_raid_test()
    elif what == "gemtrip":
        threading.Thread(target=goto_gem_spot, daemon=True, name="goto").start()
    elif what in QUEUE_PRESETS:
        start_preset(what)
    else:
        FARM_PRESSED.set()
    return name


def remote_stop():
    """Stop whatever is running (the same as !stop). False if nothing was."""
    if not running_now():
        return False
    log("Discord: stop asked: stopping. The macro is off.")
    QUEUE["stop"] = QUEUE["on"]
    RESET["cancel"] = RESET["on"]
    STOP.set()
    if ENABLED and not QUEUE["on"]:
        F7_PRESSED.set()
    elif FARMING and not QUEUE["on"]:
        FARM_PRESSED.set()
    return True


RESTART_LOCK = threading.Lock()


def restart_again():
    return bool(PANEL.get("again"))


def restart_idle():
    """Restart Roblox with nothing running: close it and open your server again, the way set on the Rejoin page.
    v40 (XinRosa's test, Dec 10 02:41: she closed the Roblox this had opened and pressed Restart Roblox three more
    times: "Not restarted: a restart is already going" each time, for four minutes: "its not opening at all or
    doing it"). Pressed again while this is still waiting for the game: it starts over from the top (see
    remote_restart), as many times as it is pressed."""
    try:
        while True:
            restart_idle_once()
            with RESTART_LOCK:
                if not PANEL.get("again"):
                    PANEL["restart"] = False
                    return
                PANEL["again"] = False
            log("Restart Roblox: pressed again: starting over")
    finally:
        PANEL["restart"] = False
        PANEL["again"] = False


def restart_idle_once():
    try:
        cfg = SHARED.get("cfg") or {}
        old = find_roblox_window()
        place = window_place(old) if old else None
        log("Restart Roblox (asked in Discord): closing Roblox and opening your server again")
        if old:
            kill_roblox(old)
            time.sleep(4.0)
        way = rejoin_way(cfg)
        if way in REJOIN_WAYS:
            # v40 (XinRosa's test, Dec 10 01:49: Automatic, her Roblox app not signed in: this button opened the
            # app's sign-in page four times in a row). Automatic is watched here as in a real rejoin: no Roblox
            # window after REJOIN_APP_AFTER seconds, or the app's sign-in page, and the other way is asked.
            log(f"Restart Roblox: opening your server {REJOIN_VIA.get(way, '')}")
            STOP.clear()          # (nothing is running, see remote_restart: a stop left over from before isn't this one's)
            new, used = rejoin_auto_open(cfg, way, place, again=restart_again)
            if new:
                rejoin_worked(cfg, used)
                log("Restart Roblox: the game is in" + ("" if used == way else f" ({REJOIN_VIA.get(used, used)})"))
            return
        rejoin_open(cfg)
        t0 = time.monotonic()
        while place and time.monotonic() - t0 < 90:      # (the new window goes where the old one was)
            time.sleep(2.0)
            if restart_again():
                return
            new = find_roblox_window()
            if new:
                time.sleep(2.0)
                window_put(find_roblox_window() or new, place)
                break
    except Stopped:
        log("Restart Roblox: stopped")
    except (OSError, ValueError) as exc:
        log(f"!! Restart Roblox: couldn't open Roblox: {exc}")
    except Exception as exc:
        log(f"!! Restart Roblox: {type(exc).__name__}")


def remote_restart():
    """The panel's Restart Roblox. Raid macro or gem farm running: a rejoin right now, then it carries on like after
    a disconnect. Nothing running: Roblox is closed and your server opened again. Returns what it said it does;
    ValueError(the reason) when it can't."""
    cfg = SHARED.get("cfg") or {}
    if not str(cfg.get("rejoin_link") or "").strip():
        raise ValueError("set your server link on the Rejoin page first")
    busy = (PAUSE["on"] or QUEUE["on"] or GETO["on"] or AUTORAID["on"] or GOTO["on"] or PTEST["on"] or REC["armed"]
            or FREE_REC["on"] or ENABLED or FARMING)
    if PANEL["restart"] and not (REJOINING["on"] or REJOIN.get("pending") or busy):
        # (v40: pressed again while the restart with nothing running is still waiting for the game: from the start)
        with RESTART_LOCK:
            if PANEL["restart"]:
                PANEL["again"] = True
                return "Restarting Roblox again, from the start: your server opens again. Press Start when the game is in"
    if REJOINING["on"] or PANEL["restart"] or REJOIN.get("pending"):
        raise ValueError("a restart is already going")
    if PAUSE["on"]:
        raise ValueError("it is paused: press Pause / Resume first")
    if QUEUE["on"] or GETO["on"] or AUTORAID["on"] or GOTO["on"] or PTEST["on"] or REC["armed"] or FREE_REC["on"]:
        raise ValueError("press Stop first, then Restart Roblox, then Start")
    if ENABLED or FARMING:
        REJOIN["pending"] = {"watchdog": "Restart Roblox pressed in Discord"}
        return ("Restarting Roblox now; then the " + ("raid macro" if ENABLED else "gem farm")
                + " carries on like after a disconnect")
    PANEL["restart"] = True
    PANEL["again"] = False
    threading.Thread(target=restart_idle, daemon=True, name="restart").start()
    return "Restarting Roblox: your server opens again. Press Start when the game is in"


def recent_log(minutes=LOG_MINUTES):
    """The last `minutes` of the log as a text file's bytes, private things taken out (like the window's Send log),
    and how many lines that is."""
    try:
        raw = LOG_FILE.read_bytes()[-1_500_000:]
    except OSError:
        return b"", 0
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - minutes * 60))
    lines, keeping = [], False
    for line in scrub(raw.decode("utf-8", errors="replace")).splitlines():
        stamp = re.match(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]", line)
        if stamp:
            keeping = stamp.group(1) >= since
        if keeping:
            lines.append(line)
    head = (f"XinRosa Macro log, the last {minutes} minutes, made {time.strftime('%Y-%m-%d %H:%M')}. "
            "Private things are replaced by [words].\n\n")
    return (head + "\n".join(lines) + "\n").encode("utf-8"), len(lines)


def panel_action(what, values):
    """What one press does. Returns (the line the panel shows, a job to do after answering or None); the job
    returns (text, file or None) to post under the panel."""
    if what == "status":
        return "Status brought up to date", None
    if what == "pause":
        if PAUSE["on"]:
            pause_set(False)
            return "Resumed", None
        if not running_now():
            return "Nothing is running", None
        pause_set(True)
        return "Paused (the game keeps going). Pause / Resume carries on from the same spot", None
    if what == "stop":
        return ("Stopped. The macro is off" if remote_stop() else "Nothing is running"), None
    if what == "start":
        try:
            return "Started: " + remote_start(panel_mode()), None
        except ValueError as exc:
            return f"Not started: {exc}", None
    if what == "restart":
        try:
            return remote_restart(), None
        except ValueError as exc:
            return f"Not restarted: {exc}", None
    if what == "reset":
        try:
            return "Reset Character: " + remote_reset(), None
        except ValueError as exc:
            return f"Reset Character not started: {exc}", None
    if what == "mode":
        value = str(values[0]) if values else ""
        name = next((m[1] for m in PANEL_MODES if m[0] == value), None)
        if name is None:
            return "Unknown mode", None
        changes = {"discord_mode": value}
        save_user_config(changes)
        if SHARED.get("cfg") is not None:
            SHARED["cfg"].update(changes)
        return f"Start now runs: {name}", None
    if what == "chests":
        value = str(values[0]) if values else ""
        name = next((c[1] for c in PANEL_CHESTS if c[0] == value), None)
        if name is None:
            return "Unknown chest choice", None
        changes = {"chests": value}             # (the same setting as Chests on Raids & Paths; a raid that is
        save_user_config(changes)               #  running takes it from its next boss on)
        if SHARED.get("cfg") is not None:
            SHARED["cfg"].update(changes)
        return f"Chests: {name}" + (" (Fire Clan stays Small chest)" if value == "both" else ""), None
    if what == "shot":
        def job():
            shot = webhook_shot(find_roblox_window())
            return (("Roblox right now:", ("roblox.jpg", "image/jpeg", shot)) if shot
                    else ("Can't see the Roblox window (closed or minimized).", None))
        return "Screenshot: posted below", job
    if what == "log":
        def job():
            data, n = recent_log()
            if not n:
                return f"Nothing was logged in the last {LOG_MINUTES} minutes.", None
            return (f"The last {LOG_MINUTES} minutes of the log ({n} lines, private things taken out):",
                    (f"XinRosa log last {LOG_MINUTES} min.txt", "text/plain; charset=utf-8", data))
        return f"Log: the last {LOG_MINUTES} minutes, posted below", job
    return "Unknown button", None


def panel_click(token, chan, owner, d):
    """One press on the panel (Discord wants an answer within 3 seconds: the answer is the panel, brought up to
    date). Anyone but the owner gets a private "not yours" and nothing happens."""
    try:
        data = d.get("data") or {}
        cid = str(data.get("custom_id") or "")
        if d.get("type") != 3 or not cid.startswith("xr:"):
            return
        user = str(((d.get("member") or {}).get("user") or d.get("user") or {}).get("id") or "")
        answer = f"/interactions/{d['id']}/{d['token']}/callback"
        if user != owner:
            discord_call(token, "POST", answer, {"type": 4, "data": {"content": "This panel isn't yours.",
                                                                     "flags": 64}})
            return
        note, job = panel_action(cid[3:], data.get("values") or [])
        PANEL["last"] = f"{note} \u00b7 {time.strftime('%H:%M')}"
        DISCORD.update(last=time.time(), last_cmd=cid[3:])
        log(f"Discord panel: {cid[3:]} pressed by you: {note}")
        body = panel_body(owner)
        discord_call(token, "POST", answer, {"type": 7, "data": body})
        here = str(d.get("channel_id") or chan)
        if here == chan:
            PANEL.update(id=str((d.get("message") or {}).get("id") or PANEL["id"] or "") or None, chan=chan,
                         sig=body["content"], edited=time.time())
        if job:
            text, file = job()
            discord_call(token, "POST", f"/channels/{here}/messages",
                         {"content": text, "allowed_mentions": {"parse": []}}, file=file)
    except urllib.error.HTTPError as exc:
        log(f"!! Discord panel: Discord answered {exc.code} to a button press")
    except Exception as exc:
        log(f"!! Discord panel: {type(exc).__name__} while answering a button press")


def discord_gateway():
    """Runs for as long as the macro does: holds the live connection the panel's buttons need. Does nothing until
    Discord commands are set up and switched on; reconnects by itself; a refused token waits for a new one."""
    session = {"id": None, "seq": None, "url": None}
    refused, fails, told, told_bad = None, 0, False, False
    while True:
        setup = discord_set()
        if not setup or setup[0] == refused:
            PANEL["state"] = "off"
            time.sleep(4.0)
            continue
        token, chan, owner = setup
        ws, wait = None, 3.0
        try:
            resume = bool(session["id"] and session["url"])
            ws = WebSocket(session["url"].rstrip("/") + "/?v=10&encoding=json" if resume else DISCORD_GATEWAY)
            hello = json.loads(ws.recv(20) or "{}")
            if hello.get("op") != 10:
                raise OSError("no hello")
            beat = max(5.0, float(hello["d"]["heartbeat_interval"]) / 1000.0)
            if resume:
                ws.send(json.dumps({"op": 6, "d": {"token": token, "session_id": session["id"],
                                                   "seq": session["seq"]}}))
            else:
                ws.send(json.dumps({"op": 2, "d": {"token": token, "intents": 0, "properties": {
                    "os": "windows", "browser": "xinrosa-macro", "device": "xinrosa-macro"}}}))
            next_beat, acked, ticked = time.monotonic() + beat * random.random(), True, 0.0
            while True:
                now = time.monotonic()
                if discord_set() != setup:
                    session.update(id=None, seq=None, url=None)   # (switched off, or other settings: start over)
                    wait = 0.5
                    break
                if now >= next_beat:
                    if not acked:
                        raise OSError("no heartbeat answer")
                    ws.send(json.dumps({"op": 1, "d": session["seq"]}))
                    acked, next_beat = False, now + beat
                if PANEL["state"] == "on" and (PANEL["ask"] or now - ticked > 5.0):
                    ticked = now
                    try:
                        panel_tick(token, chan, owner)
                        if PANEL["id"] and not told:
                            told = True
                            log("Discord panel: ready. The buttons are in your channel (!panel posts them again).")
                    except urllib.error.HTTPError as exc:
                        if exc.code in (403, 404):
                            PANEL["id"] = None            # (the panel was deleted, or the channel is closed to it)
                            if not told_bad:
                                told_bad = True
                                log(f"!! Discord panel: couldn't post the panel (Discord answered {exc.code}). "
                                    "Check that your bot may send messages in that channel.")
                    except Exception:
                        pass
                text = ws.recv(max(0.05, min(1.0, next_beat - now)))
                if text is None:
                    continue
                msg = json.loads(text)
                op = msg.get("op")
                if msg.get("s") is not None:
                    session["seq"] = msg["s"]
                if op == 0:
                    kind, d = msg.get("t"), msg.get("d") or {}
                    if kind == "READY":
                        session.update(id=d.get("session_id"), url=d.get("resume_gateway_url"))
                    if kind in ("READY", "RESUMED"):
                        fails = 0
                        PANEL["state"] = "on"         # (the loop above now keeps the panel in the channel)
                        ticked = 0.0
                    elif kind == "INTERACTION_CREATE":
                        threading.Thread(target=panel_click, args=(token, chan, owner, d), daemon=True,
                                         name="panel").start()
                elif op == 1:
                    ws.send(json.dumps({"op": 1, "d": session["seq"]}))
                elif op == 11:
                    acked = True
                elif op == 7:                          # Discord asks for a reconnect: come back and resume
                    wait = 1.0
                    break
                elif op == 9:                          # the session is no good: resume if it says so, else start over
                    if not msg.get("d"):
                        session.update(id=None, seq=None, url=None)
                    wait = 1.0 + 4.0 * random.random()
                    break
        except WSClosed as exc:
            if exc.code == 4004:                       # the token was refused
                refused = token
                session.update(id=None, seq=None, url=None)
                if DISCORD["state"] != "bad":
                    log("!! Discord panel: Discord refused the bot token. Paste a new one (Developer Portal > your "
                        "bot > Reset Token).")
            elif exc.code in (4007, 4009):             # the session can't be resumed: start over
                session.update(id=None, seq=None, url=None)
            elif exc.code in (4010, 4011, 4012, 4013, 4014):
                session.update(id=None, seq=None, url=None)
                if not told_bad:
                    told_bad = True
                    log(f"!! Discord panel: Discord closed the connection (code {exc.code}): the buttons are off, "
                        "typed commands still work.")
                wait = 300.0
            else:
                fails += 1
                wait = min(60.0, 3.0 * fails)
        except Exception:                              # (no internet, a hiccup: quietly again, slower each time)
            fails += 1
            if fails > 2:
                session.update(id=None, seq=None, url=None)
            wait = min(60.0, 3.0 * fails)
        finally:
            PANEL["state"] = "off" if PANEL["state"] == "on" else PANEL["state"]
            if ws is not None:
                ws.close()
        time.sleep(wait)


# --- startup checks and the log report ------------------------------------------------------------------------------

def startup_checks():
    """What the window's Health card shows about this PC: [(name, "ok" | "warn" | "bad" | "off", text), ...]
    ("off": nothing to check yet)."""
    out = []
    try:        # v32: what the update check did at this start (it used to be said only in a console nobody sees)
        import updater as _upd
        upd = _upd.note()
        if upd and upd[0] != "off":
            out.append(("Update", upd[0], upd[1]))
    except Exception:
        pass
    if UI_ICONS["at"] is not None:          # (v41: the game's icons-only UI was seen and the name not read since)
        out.append(("Game interface", "bad", UI_ICONS_TEXT))
    if CRASH.get("ocr_died", 0) >= 2:       # (v37: the screen reader's loading died at the last starts)
        out.append(("Screen reader", "bad", f"the last {CRASH['ocr_died']} starts stopped while it loaded. "
                    + OCR_FIX))
    hwnd = find_roblox_window()
    try:
        dpi = (user32.GetDpiForWindow(hwnd) if hwnd else 0) or user32.GetDpiForSystem()
        scale = int(round(int(dpi) * 100 / 96))
    except Exception:
        scale = 100
    out.append(("Display scaling", "ok" if scale == 100 else "warn", f"{scale}%" if scale == 100 else
                f"{scale}%: if the macro misreads the screen, set Windows scaling to 100% (Settings > System > Display)"))
    try:
        w, h = int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
    except Exception:
        w, h = 1920, 1080
    out.append(("Screen", "ok" if w >= 1280 and h >= 720 else "bad", f"{w}x{h}" if w >= 1280 and h >= 720 else
                f"{w}x{h}: too small, the macro needs at least 1280x720"))
    rect = None
    try:
        rect = client_rect(hwnd) if hwnd else None
    except Exception:
        pass
    if rect is None:
        out.append(("Roblox", "off", "not open yet"))
    else:
        rw, rh = rect["width"], rect["height"]
        good = rw >= 1280 and rh >= 700
        best = abs(rw - 1920) <= 16 and 1000 <= rh <= 1080
        if fixed_wanted():
            # v32: the macro sets the window to its one size itself (fixed_window) when it starts working
            fw, fh = FIXED_SIZE
            if (rw, rh) != FIXED_SIZE and FIXED.get("alarm"):      # (v37: tried and couldn't: red, with the fix)
                out.append(("Roblox window", "bad", f"{rw}x{rh}: the macro couldn't set it to {fw}x{fh}. "
                            + WINDOW_ALARM_TEXT))
            else:
                out.append(("Roblox window", "ok", f"{rw}x{rh}" if (rw, rh) == FIXED_SIZE else
                            f"{rw}x{rh}: the macro sets it to {fw}x{fh} when you start it"))
        else:
            out.append(("Roblox window", "ok" if best else "warn" if good else "bad",
                        f"{rw}x{rh}" if best else f"{rw}x{rh}: 1920x1080 (fullscreen or maximized) works best" if good
                        else f"{rw}x{rh}: too small, make the Roblox window bigger"))
    return out


SCRUB = (
    (re.compile(r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/[^\s\"']+", re.I), "[webhook]"),
    (re.compile(r"(privateServerLinkCode=|linkCode=|share\?code=|accessCode=)[^\s&\"']+", re.I), r"\1[hidden]"),
    (re.compile(r"\b[\w-]{24,28}\.[\w-]{6}\.[\w-]{27,}\b"), "[token]"),                 # a Discord bot token's shape
    (re.compile(r"([A-Za-z]:\\Users\\)[^\\\s]+", re.I), r"\1[you]"),
)


def scrub(text, cfg=None):
    """The text with everything private taken out: the webhook URL, the server link and its code, the Account
    Manager password, the Discord bot token, your Windows user name in paths."""
    user = dict(load_user_config() or {}, **(cfg or {}))
    for key in ("webhook_url", "rejoin_link", "rejoin_ram_password", "discord_token", "rejoin_ram_account"):
        value = str(user.get(key) or "").strip()
        if len(value) >= 4:
            text = text.replace(value, f"[{key}]")
    for pattern, put in SCRUB:
        text = pattern.sub(put, text)
    return text


def make_report():
    """The window's "Send log" button: a zip with ONLY champions.log (its last part, scrubbed) on the Desktop.
    Returns the file's path. Nothing else goes in: no config, no stats, no pictures."""
    try:
        raw = LOG_FILE.read_bytes()[-3_000_000:]
    except OSError:
        raise ValueError("there is no log yet") from None
    text = scrub(raw.decode("utf-8", errors="replace"))
    text = text[text.find("\n") + 1:] if len(raw) >= 3_000_000 else text          # (not half a first line)
    head = f"XinRosa Macro log, made {time.strftime('%Y-%m-%d %H:%M')}. Private things are replaced by [words].\n\n"
    name = f"XinRosa log {time.strftime('%Y-%m-%d %H%M')}.zip"
    folders = [Path(os.path.expanduser("~")) / "Desktop", Path(os.environ.get("OneDrive", "")) / "Desktop", ROOT]
    for folder in folders:
        try:
            if not str(folder).strip(".\\/") or not folder.is_dir():
                continue
            target = folder / name
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("champions.log", head + text)
            spot = "on your Desktop" if folder != ROOT else f"in the {ROOT.name} folder"
            log(f"Log report made: {name} ({spot}). "
                "Send that file to XinRosa.")
            return str(target)
        except OSError:
            continue
    raise ValueError("couldn't write the file")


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
    left = brain.wins_now() if brain is not None else None      # ("Wins left 14/15" on the results window)
    if left is not None:
        rows.append(f"🎟 {'' if left[1] else 'about '}**{left[0]}/{logic.RAID_WINS}** wins left this hour")
    defeats, late = loss_kinds(session)
    rows.append(f"☠ {defeats} defeated · ⌛ {late} out of time/broke")   # (always shown, 0 included)
    rows.append(f"🗝 **{session.get('keys', 0)}** keys obtained · **{session.get('keys_used', 0)}** used")
    rows.append(f"⚡ **{rph}** raids/h · ⏱ **{avg}** avg")
    if gems_row():
        rows.append(gems_row())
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
             "footer": {"text": "Champions Raid Macro - by XinRosa"},
             "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if callable(hwnd):
        hwnd = hwnd()
    image = webhook_shot(hwnd) if (cfg.get("webhook_shot", True) or force_shot) else None
    if image is not None:
        embed["image"] = {"url": "attachment://raid.jpg"}
    webhook_post(url, {"embeds": [embed]}, image)   # (the name / picture: the webhook's own, set in Discord)
    return True


# --- auto rejoin: Roblox disconnected (or closed): wait, open your server again, carry on ------------------------

REJOIN = {"missing_since": None, "last_check": 0.0}
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]


def rejoin_uri(link):
    """Your server link -> the roblox:// link that opens it in the Roblox app. Private server share links
    (roblox.com/share?code=...&type=Server), old private links (...?privateServerLinkCode=...) and the plain game
    page (roblox.com/games/<id>) all work. None if it isn't one of those."""
    link = (link or "").strip()
    m = re.search(r"[?&]code=([A-Za-z0-9_-]+)", link)
    if "share" in link and m:
        kind = re.search(r"[?&]type=([A-Za-z]+)", link)
        return f"roblox://navigation/share_links?code={m.group(1)}&type={kind.group(1) if kind else 'Server'}"
    g = re.search(r"/games/(\d+)", link)
    if g:
        c = re.search(r"privateServerLinkCode=([A-Za-z0-9_-]+)", link)
        return f"roblox://experiences/start?placeId={g.group(1)}" + (f"&linkCode={c.group(1)}" if c else "")
    return None


def _forget_old_login():
    """v18-v19 had a "Saved login" rejoin option (a Roblox cookie, locked to the PC). It's gone: delete its file."""
    try:
        (ROOT / "rejoin_login.dat").unlink()
    except OSError:
        pass


_forget_old_login()


def ram_launch(cfg, link):
    """Ask Roblox Account Manager (its Web Server, Developer settings: Enable Web Server + Allow LaunchAccount
    Method) to start your account into your server, the same as its own Join. Needs the long link with
    privateServerLinkCode= (or a plain game link for a public server)."""
    account = (cfg.get("rejoin_ram_account") or "").strip()
    if not account:
        raise OSError("no Account Manager account name in Tune")
    g = re.search(r"/games/(\d+)", link or "")
    if not g:
        raise OSError("Account Manager needs the long server link (roblox.com/games/...?privateServerLinkCode=...)")
    code = re.search(r"privateServerLinkCode=([A-Za-z0-9_-]+)", link)
    query = {"Account": account, "PlaceId": g.group(1)}
    if code:
        query["JobId"] = link.strip()     # (the whole link, like pasting it into Account Manager's Job ID box)
    if cfg.get("rejoin_ram_password"):
        query["Password"] = cfg["rejoin_ram_password"]
    port = int(cfg.get("rejoin_ram_port", 7963) or 7963)
    url = f"http://localhost:{port}/LaunchAccount?" + urllib.parse.urlencode(query)
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            answer = r.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as e:
        answer = e.read().decode("utf-8", "replace").strip()
        if "password" in answer.lower():
            sent = len(cfg.get("rejoin_ram_password") or "")
            answer += ((f" (the macro sent a {sent}-character password" if sent else
                        " (the macro sent no password: type it in Tune and press Apply")
                       + "; Account Manager wants 6+ characters, the same as its Webserver Password box)")
            raise OSError(f"Account Manager said: {answer[:220] or e.code}") from None
        # (it answers 400 even when it does start Roblox: wait and see whether the game opens)
        log(f"Rejoin: Account Manager answered {e.code}{': ' + answer[:120] if answer else ''} (it often still "
            f"starts Roblox: waiting for the game)")
        return
    except urllib.error.URLError:
        raise OSError(f"Account Manager isn't answering on port {port} (is it open, with Enable Web Server "
                      f"and Allow LaunchAccount Method ticked?)") from None
    if answer:
        log(f"Rejoin: Account Manager says: {answer[:120]}")


REJOIN_VIA = {"browser": "through your browser", "app": "in the Roblox app", "ram": "through Roblox Account Manager",
              "auto": "automatically (the Roblox app first, then your browser)"}
# v40 (XinRosa, Dec 9: "Automatic should be: Browser and Roblox App; Roblox account manager stays untouched. So 2
# options."; a user had picked "The Roblox app" and was told to try the browser instead: "this is confusing"):
# the Rejoin page has two choices, Automatic and Roblox Account Manager. Automatic asks the Roblox app, and goes
# through the browser when that doesn't bring the game: no Roblox window REJOIN_APP_AFTER seconds later, Roblox's
# own sign-in page in the window (the app isn't signed in), or the whole try failed (the next try starts with the
# other way). The way that got in is remembered ("rejoin_worked") and asked first the next time.
# "browser" and "app" saved by V39 and before both mean Automatic now.
REJOIN_WAYS = ("app", "browser")


def rejoin_via(cfg):
    """The choice on the Rejoin page: "ram" or "auto"."""
    return "ram" if cfg.get("rejoin_via") == "ram" else "auto"


def rejoin_way(cfg, attempt=1):
    """How this try opens your server: "ram", or for Automatic "app" / "browser": the way that got in the last
    time first (the Roblox app when nothing is known yet), the other one on every second try."""
    if rejoin_via(cfg) == "ram":
        return "ram"
    first = cfg.get("rejoin_worked") if cfg.get("rejoin_worked") in REJOIN_WAYS else "app"
    return first if attempt % 2 else rejoin_other(first)


def rejoin_other(way):
    return "browser" if way == "app" else "app"


def rejoin_auto_upgrade(user):
    """v40, once per PC: "Your browser" / "The Roblox app" saved by V39 and before become Automatic. With a server
    link saved, the way that was picked is the one Automatic asks first (so a rejoin that worked goes on exactly as
    it did). Returns the changes for config.json ({} when there is nothing to do)."""
    old = user.get("rejoin_via")
    if old not in REJOIN_WAYS:
        return {}
    changes = {"rejoin_via": "auto"}
    if user.get("rejoin_link") and user.get("rejoin_worked") not in REJOIN_WAYS:
        changes["rejoin_worked"] = old
    return changes


def rejoin_worked(cfg, way):
    """Automatic: this way got back in: it is asked first from now on (saved when that is news).
    v40 (XinRosa's test, Dec 10 02:40: the app showed its sign-in page, the browser was asked, she closed Roblox
    before the game had loaded and pressed Restart Roblox again: "to see if it would directly go for browser this
    time ... Have it maybe it remembers what worked, and stick to that?"): the Roblox app showing its sign-in page
    is remembered too, the moment it is seen: an app that isn't signed in can't join, so the browser is asked first
    from then on, whether or not that try gets as far as the game."""
    if way not in REJOIN_WAYS or cfg.get("rejoin_worked") == way:
        return
    cfg["rejoin_worked"] = way
    try:
        save_user_config({"rejoin_worked": way})
    except Exception as exc:
        log(f"(Rejoin: couldn't save which way worked: {type(exc).__name__}: {exc})")


def signin_in(lines):
    """Roblox's own sign-in page is what the window shows (the Roblox app isn't signed in): it never joins.
    Either of its two pages: the form ("Log In", "Password", "Sign Up"), or (v40, XinRosa's screenshot of Dec 10
    02:14: Restart Roblox stood on it for 37 s unseen) the app's first page: the ROBLOX logo with the buttons
    "Create Account" and "Sign In", and "Terms" and "Privacy" under them."""
    def has(words, score=0.85):
        return logic.has_phrase(lines, words, score)
    if (has("log in") or has("login")) and (has("password") or has("sign up")):
        return True
    return bool(has("create account") and (has("sign in") or has("privacy") or has("terms")))


def rejoin_open(cfg, way=None):
    """Open your server: the way chosen on the Rejoin page, or (Automatic) the `way` given: "app" / "browser".
    Raises OSError with a plain reason."""
    link = (cfg.get("rejoin_link") or "").strip()
    way = way if way in REJOIN_WAYS and rejoin_via(cfg) != "ram" else rejoin_way(cfg)
    if way == "ram":
        ram_launch(cfg, link)
    elif way == "app":
        uri = rejoin_uri(link)
        if not uri:
            raise OSError("the server link in Tune isn't one I can open")
        os.startfile(uri)
    else:
        if not link.lower().startswith("http"):
            link = "https://" + link
        os.startfile(link)


def disconnect_in(lines):
    """Roblox's own "Disconnected" / "Join Error" box (with its Error Code and Leave / Reconnect): its text, or
    None."""
    for words in ("error code", "lost connection", "join error", "kicked from this experience",
                  "please check your internet"):
        hit = logic.has_phrase(lines, words, 0.85)
        if hit:
            return hit[0] if isinstance(hit[0], str) else words
    if logic.has_phrase(lines, "disconnected", 0.9) and (logic.has_phrase(lines, "reconnect", 0.85)
                                                         or logic.has_phrase(lines, "leave", 0.9)):
        return "disconnected"
    return None


def screen_middle(sct, rect):
    """What can be read in the middle of the window (where Roblox puts its Disconnected box and its sign-in page)."""
    w, h = rect["width"], rect["height"]
    box = {"left": rect["left"] + int(0.2 * w), "top": rect["top"] + int(0.2 * h),
           "width": int(0.6 * w), "height": int(0.6 * h)}
    return read_lines(grab(sct, box))


def screen_disconnect(sct, rect):
    """Reads the middle of the window (where Roblox puts that box): disconnect_in for it."""
    return disconnect_in(screen_middle(sct, rect))


def kill_roblox(hwnd):
    """Close that one Roblox window's program (not any other Roblox you have open)."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x0001, False, pid.value)   # PROCESS_TERMINATE
    if handle:
        try:
            kernel32.TerminateProcess(handle, 0)
        finally:
            kernel32.CloseHandle(handle)


def rejoin_webhook(cfg, title, text, colour, hwnd=None):
    url = cfg.get("webhook_url", "")
    if not webhook_ok(url):
        return
    embed = {"title": title, "color": colour, "description": text,
             "footer": {"text": "Champions Raid Macro - by XinRosa"},
             "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    image = webhook_shot(hwnd) if hwnd else None
    if image is not None:
        embed["image"] = {"url": "attachment://raid.jpg"}
    try:
        webhook_post(url, {"embeds": [embed]}, image)
    except Exception as exc:
        log(f"(webhook: {exc})")


def window_place(hwnd):
    """Where a window is: (x, y, w, h, maximized), or None."""
    r = wintypes.RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(r)) or user32.IsIconic(hwnd):
        return None
    if hwnd == docked_game():
        return None     # (v37: inside the macro's window it has no place of its own: the dock takes the new one in)
    return r.left, r.top, r.right - r.left, r.bottom - r.top, bool(user32.IsZoomed(hwnd))


def window_put(hwnd, place):
    """Put a window back where `place` says: the same screen and size (maximized again if it was)."""
    if not hwnd or not place or DOCK.get("on"):     # (v37: with the dock on, the dock takes the new window in)
        return
    x, y, w, h, zoomed = place
    user32.ShowWindow(hwnd, SW_RESTORE)
    time.sleep(0.2)
    if zoomed:
        user32.MoveWindow(hwnd, x + 60, y + 60, max(400, w - 120), max(300, h - 120), True)   # (onto that screen)
        time.sleep(0.2)
        user32.ShowWindow(hwnd, 3)   # SW_MAXIMIZE
    else:
        user32.MoveWindow(hwnd, x, y, w, h, True)
    time.sleep(0.5)


REJOIN_APP_AFTER = 15.0   # v36: the browser way: Roblox not open this long after the link -> the Roblox app is asked


def rejoin_wait_game(place=None, fallback=None, signin=None, again=None):
    """After opening the server: the Roblox window, then the game loaded (its Travel button on the left).
    Returns the window, or None (not in after 4 minutes, or Roblox said it can't join).
    fallback (v36): called once when no Roblox window has come up REJOIN_APP_AFTER seconds after the link was
    opened (XinRosa's RDP, Dec 7 21:37: a browser only lets a page start Roblox once without a click in it, so the
    browser way opened the link three times and Roblox never came): it asks the Roblox app directly.
    signin (v40, Automatic): called once, with the window, when it shows Roblox's own sign-in page (the app isn't
    signed in, so it will never join): it closes that window and opens the link through the browser.
    again (v40, the Discord panel's Restart Roblox): asked every look; True = this wait is given up (None), without
    a word: the restart is starting over, see restart_idle."""
    t0 = mono()
    hwnd = None
    while mono() - t0 < 90:
        if again is not None and again():
            return None
        hwnd = find_roblox_window()
        if hwnd:
            break
        if fallback is not None and mono() - t0 >= REJOIN_APP_AFTER:
            try:
                fallback()
            except Stopped:
                raise
            except Exception as exc:
                log(f"!! Rejoin: the Roblox app couldn't be asked either: {exc}")
            fallback = None
        pause(2.0)
    if not hwnd:
        log("!! Rejoin: Roblox didn't open")
        return None
    pause(2.0)
    window_put(find_roblox_window() or hwnd, place)
    with mss.MSS() as sct:
        while mono() - t0 < 240:
            pause(3.0)
            if again is not None and again():
                return None
            hwnd = find_roblox_window()
            if not hwnd:
                continue
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)    # (Account Manager starts it minimized)
                pause(1.0)
            rect = client_rect(hwnd)
            if rect is None:
                continue
            middle = screen_middle(sct, rect)
            bad = disconnect_in(middle)
            if bad:
                log(f"!! Rejoin: Roblox says: {bad}")
                return None
            if signin is not None and signin_in(middle):
                try:
                    signin(hwnd)
                except Stopped:
                    raise
                except Exception as exc:
                    log(f"!! Rejoin: your browser couldn't be asked either: {exc}")
                signin = None
                continue
            if travel_button_seen(sct, rect):
                if place and window_place(hwnd) != place:
                    window_put(hwnd, place)    # (Roblox sometimes sizes itself again while loading)
                pause(3.0)                  # (a moment more: the character can move)
                return hwnd
    log("!! Rejoin: the game didn't finish loading")
    return None


def rejoin_auto_open(cfg, way, place=None, again=None):
    """Automatic, one try outside a running macro (the Discord panel's Restart Roblox): the server is opened the
    `way` given ("app" / "browser") and watched as rejoin_steps watches its tries: Roblox not open after
    REJOIN_APP_AFTER seconds, or the Roblox app showing its sign-in page, and the other way is asked.
    Returns (the Roblox window with the game loaded or None, the way that was used last)."""
    uri = rejoin_uri(cfg.get("rejoin_link", ""))
    used = {"way": way}
    rejoin_open(cfg, way)

    def via_app():
        log(f"Rejoin: Roblox hasn't opened {REJOIN_APP_AFTER:g}s after the link (the browser may be holding it back): "
            "asking the Roblox app directly")
        if not uri:
            raise OSError("the server link isn't one the Roblox app can open")
        os.startfile(uri)
        used["way"] = "app"

    def via_browser():
        log(f"Rejoin: Roblox hasn't opened {REJOIN_APP_AFTER:g}s after the Roblox app was asked: opening your server "
            "through your browser")
        rejoin_open(cfg, "browser")
        used["way"] = "browser"

    def not_signed_in(window):
        log("Rejoin: the Roblox app shows its sign-in page (it isn't signed in): closing it and opening your "
            "server through your browser")
        rejoin_worked(cfg, "browser")      # (v40: remembered right here, see rejoin_worked)
        kill_roblox(window)
        pause(4.0)
        rejoin_open(cfg, "browser")
        used["way"] = "browser"

    new = rejoin_wait_game(place, fallback={"browser": via_app, "app": via_browser}.get(way),
                           signin=not_signed_in if way == "app" else None, again=again)
    return new, used["way"]


def webhook_test():
    """The Test button in Tune: one message now, with a screenshot if Roblox is open."""
    cfg = SHARED.get("cfg") or {}
    if not webhook_ok(cfg.get("webhook_url", "")):
        log("!! Webhook: paste a Discord webhook URL first (https://discord.com/api/webhooks/...)")
        return
    hwnd = find_roblox_window()
    webhook_send(cfg, "Test: the macro can post here", 0xFFB020, hwnd,
                 text="This is where your raid updates will show up." + ("" if hwnd else " (Roblox isn't open, "
                                                                          "so no screenshot)"), force_shot=True)
    log("Webhook: test message sent - check your Discord channel")


def result_colour(brain):
    """The stripe on the left of the message: green = won, red = defeat, orange = out of time."""
    return {"lost": 0xFF6B6B, "timeout": 0xFFB020}.get(getattr(brain, "last_result", None), 0x7EE081)


WINS_OUT_POST = {"for": None}    # v36: the hour (raids_back) the "Out of raid wins" post was made for


def wins_out_post(cfg, brain, hwnd):
    """v36 (XinRosa, Dec 7 18:36, a member's suggestion): the moment the hour's raid wins are used up, one post:
    "Out of raid wins. They refill in about N minutes. Running <what> until then." Once per hour (WINS_OUT_POST),
    with the usual stats and screenshot under it."""
    back = getattr(brain, "raids_back", None)
    if back is None or not brain.raids_out() or WINS_OUT_POST["for"] == back:
        return
    WINS_OUT_POST["for"] = back
    mins = max(1, int(round((back - time.time()) / 60)))
    if QUEUE["on"] and not QUEUE.get("auto"):
        doing = "the queue's other steps (Geto, gem farm)"
    else:
        want = wins_out(cfg)
        doing = {"gems": "Gem farm", "geto": "Geto + Gem farm",
                 "stay": "nothing: staying on the results screen, then Retry"}.get(want, "Gem farm")
    webhook_send(cfg, "✅ Out of raid wins", 0x7EE081, hwnd,
                 text=f"They refill in about **{mins}** minute{'' if mins == 1 else 's'} "
                      f"({time.strftime('%H:%M', time.localtime(back))}). Running {doing} until then.")


def webhook_after_raid(cfg, brain, hwnd):
    """After each counted raid: the regular update (every N raids), the losses-in-a-row alert, and (v36) the
    "Out of raid wins" post."""
    if not webhook_ok(cfg.get("webhook_url", "")):
        return
    WEBHOOK["progress"] = mono()
    WEBHOOK["stuck_told"] = False
    try:
        wins_out_post(cfg, brain, hwnd)
    except Stopped:
        raise
    except Exception as exc:
        log(f"(the 'Out of raid wins' post couldn't be made: {type(exc).__name__})")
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
        if mono() - WEBHOOK["last"] >= every:
            WEBHOOK["last"] = mono()
            webhook_send(cfg, raid_title(brain), result_colour(brain), hwnd)


def webhook_tick(cfg, hwnd):
    """While the bot runs: the 'nothing finished for 15 minutes' alert (its screenshot shows what it's stuck on)."""
    if not webhook_ok(cfg.get("webhook_url", "")):
        return
    now = mono()
    if (cfg.get("webhook_alerts", True) and not WEBHOOK["stuck_told"] and WEBHOOK["progress"]
            and now - WEBHOOK["progress"] > 15 * 60):
        WEBHOOK["stuck_told"] = True
        webhook_send(cfg, "⚠️ No raid finished for 15 minutes", 0xFF6B6B, hwnd,
                     text="It may be stuck: have a look.", force_shot=True)


def session_seconds():
    """How long the macro has been WORKING since the window opened (or since Reset): every stretch added up.
    v42 (a member's Discord report, Dec 10: "Geto done: 47 ... Session: 0m 00s", a queue of Geto and gem farm
    only): it used to count only the time the raid macro was on, so a run without raids stayed at 0. Now it counts
    while anything runs: raids, Geto, a gem farm, the queue, a trip (see session_clock)."""
    run = mono() - WEBHOOK["on_at"] if WEBHOOK["on_at"] is not None else 0.0
    return WEBHOOK["on_total"] + run


def session_clock():
    """v42: starts the session time when something starts running and banks it when everything has stopped (see
    macro_running). Called on every turn of the main loop, and where the raid macro is switched on and off."""
    if macro_running():
        if WEBHOOK["on_at"] is None:
            WEBHOOK["on_at"] = mono()
    elif WEBHOOK["on_at"] is not None:
        WEBHOOK["on_total"] += mono() - WEBHOOK["on_at"]
        WEBHOOK["on_at"] = None


def session_reset():
    """Reset (the WIN / LOSS panel): session time starts again from 0."""
    WEBHOOK["on_total"] = 0.0
    if WEBHOOK["on_at"] is not None:
        WEBHOOK["on_at"] = mono()


def webhook_off():
    """The raid macro was switched off: the session time is banked, unless something else still runs (v42: the
    queue going from its raids to Geto or a gem farm keeps the session time running)."""
    session_clock()


def webhook_on():
    """The bot was switched on: the timers start now."""
    WEBHOOK["last"] = mono()
    if WEBHOOK["on_at"] is None:
        WEBHOOK["on_at"] = mono()   # (session time: this on-stretch, added to the earlier ones)
    WEBHOOK["progress"] = mono()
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
                if action[2] == "Next Stage now":       # (straight after a card: clicked the moment it shows)
                    if NEXT_QUICK["fails"] >= 2:
                        continue            # (its button wasn't seen twice in a row on this PC: the usual way only)
                    took, n, how = next_spam(rect["left"] + x, rect["top"] + y, rect)
                    log(f"Next Stage: " + (f"clicked {n}x, {took:.1f}s after the card: next stage loading"
                                           if how == "gone" else
                                           f"its button didn't show within {took:.1f}s (the usual way takes over)"
                                           + ("; not trying this again until the macro is restarted"
                                              if NEXT_QUICK["fails"] >= 2 else "")))
                elif action[2] == "Confirm Retry now":    # (straight after the yellow Retry: the question's green one)
                    took, n, how = next_spam(rect["left"] + x, rect["top"] + y, rect, most=2.5,
                                             there_fn=confirm_there, tally=False)
                    if how == "gone":
                        log(f"Retry Raid? question: its green Retry clicked {n}x, {took:.1f}s after Retry")
                    if len(action) > 3 and isinstance(action[3], dict):
                        action[3].update(how=how, clicks=n)     # (v40: the brain reads how it ended at its next look)
                elif action[2] in QUICK_CLICKS:
                    click_quick(rect["left"] + x, rect["top"] + y)
                elif action[2] == "card":
                    click_card(rect["left"] + x, rect["top"] + y, CARD_CLICKS)
                else:
                    click_at(rect["left"] + x, rect["top"] + y)
            elif kind == "fastpick":
                job = action[1]
                took, n, how = fast_pick(rect, (rect["left"] + job["card"][0], rect["top"] + job["card"][1]),
                                         (rect["left"] + job["next"][0], rect["top"] + job["next"][1]))
                job.update(took=took, clicks=n, how=how)     # (the brain reads how it ended at its next look)
            elif kind == "walk":
                for key, seconds in action[1]:
                    hold_key(key, seconds)
                    pause(0.05)
            elif kind == "timed":
                play_timed(action[1])
            elif kind == "reset_char":
                reset_character()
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


# --- v32: pictures of buttons that never change ----------------------------------------------------------------------
# (XinRosa, Dec 7: "the window reader where it needs an image and it would click right away". With the Roblox window
#  at its one size (FIXED_SIZE) a button looks the same, pixel for pixel, every time, so finding it is a comparison
#  with a small picture: a few thousandths of a second, against the better part of a second to read the window's
#  text. Cut from her own 1280x720 screenshots (the macro took them: keep_shot). Each picture is looked for only
#  around the place it has in that window. If the pictures turn out not to match on a PC (pic_audit), they are
#  switched off there and the text is read as before.)
PIC_PNG = {
    "results": (       # the purple "Results" button at the left edge, after VICTORY
    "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"
    "AAAAAElFTkSuQmCC"
    ),
    "return": (        # the red "Return" button of a won raid's results window (v40: a lost raid's is wider: lost_window)
    "iVBORw0KGgoAAAANSUhEUgAAANYAAAAgCAIAAADhShF9AAAXm0lEQVR4Ae3Be9jnhYA3/tf7vu85dTdKiSIq0WHMNMrYdQghpINpF3kcOghrcdnHQ5jJ"
    "qdRkhkRZK+xurUd2XdZhV/SgE7+1i2FJbAmVyqFNTZM7HWbmfj/T/f24Lnvt17+/fezV65U++BPuda//Oumu5xFqjFBjhBoj1Bihxgg1RqgxQo0RaoxQ"
    "Y4QaI9QYocYINUaoMUKNEWqMUGOEGiPUGKHGCDVGqDFCjRFqjFBjhPqNdNdz1Rihxgg1RqgxQo0RaoxQY4QaI9QYocYINUaoMUKNEWqMUGOEGiPUGKHG"
    "CDVGqDFCjRFqjFBjhBoj1Bihxgj129IHfsi97vVfJ93lz22VaI0kWiOJ1kiiNZJojSRaI4nWSKI1kmiNJFojidZIojWSaI0kWiOJ1kiiNZJojSRaI4nW"
    "SKI1kmiNJFojidZIojWSaI0kWiOJ1kiiNZJojSRaI4nWSKI1kmiNJLfP3nXl5l98bfKGbzzo1rsftOjZ63c8MkunMqk1kmiNJFojidZIojWSaI0kWiOJ"
    "1kiiNZJojSRaI4nWSKI1kmiNJFojidZIojWSaM1Jdz7Dvf7fcHe33Nzbr+hN31x446alO+5+8AF7PWrpdg/Y8cOHnvBnMwdMZQKRCdk+i+Zn0n8L6QPW"
    "UkIJJZRQQgkllFBCCSWUUEIJJZRQQgkllFBCCSWUUEIJJZRQQgkllFBCCSWUUEIJJZRQQgkllFBCCSWUUEIJJZRQQgkllFBCCSWUUEIJJZTQmW6a6Z03"
    "5o5Pzr9qw9L7PP3YZx/w+D/c4X47Llq0CK866Ln3veaOiSbusWh28pC7dn/4xA7TWUAJJZRQQgkllFBCCSWUUEIJJZRQQgkllFBCCSWUUEIJJZRQQgkl"
    "lFBC051OklCilVCilVCilVCilVCilVCilVCilVCilVCilVCilVCilVCilVCilVCilVCi/fHdP7jyzstmZm/b0tm4R5g3sfD+UzvvtXDpA6YepJVQopVQ"
    "opVQopXc3Ts3bL757t6149T9t5mYJloJJVoJJVoJJVoJJVoJJVoJJVoJJVoJJVoJJVrJJZuu+eKON+VpDz/8+c9eut9+2y7eNnPM+eFVP7zjjl+bMzs7"
    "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"
    "b37LvHlvufXWhdtth7t+9asFixf7jdt+9rMPPf7xG6699uUL93/IxH0k9Pin7bRqzdv3WrKvcZ524BMnZ7tkv2VbJmJqcmJiYnbT5oWLFh7w6Ecfdthh"
    "ixYtmrntV5/46HlXv+8jf3TDlkdPbEso0UoooYQSrYQSSijRSiihhBKthBJKKNFKKKGEEq2EEkoo0UoooYSmC5f7ffPGOy/bdcWKV69fb865Rxxxxfnn"
    "Y+dly479zGd2eOhDcfsvf/n2nXZ60Sc+sew5zzHOp1/xitktW579oQ/5T675ylfOftKTTpmZmT89jUvXrbtg1Spz1rXmXLB69aVr154yMzN/etp/9PPL"
    "LnvvIx95yszM/Olp4/zwS1/6y6c/fd+J+xw3fw9zjj9kz1VrTtlryRLjHHbooQcd9OSjjznab5mcnJw/f/709PTU1NSWLVtu3bDhnz792YveedZZN9Tv"
    "lXRqJ61EK9FKtBKtRCvRSrQSrUQr0Uq0Eq1EK9FKtBKtRCvRSrQSrUQr0Uq0Eq1EK9FKtBKtRHvCll/uumLFa9av97t9/cMfvvSMM954xRXm3Llx4+dP"
    "PHHjT3965Jln3ne33fDjSy89Z+XKJ772tcv+6I922W8/3H7zzd8899zNd9/97Y997Off+947ZmbmT0/j4nXrPr9qVQmnt+Z8fvXqi9aufcfMzPzpacxu"
    "3vzld7/7rttv32XZsi+fccZ1X/vaaTMz86enzbnhX//1piuvXHLEEQsWLzZn3T773PKDH6yZ3HEqE9rjDz9w1Wlr9lqyxDiHHXroQQc9+ehjjvZbJicn"
    "58+fPz09PTU1tWXLlls3bPinT3/m4nXvPvPaX0q0Eq1EK9FKtBKtRCvRSrQSrUQr0Uq0Eq1EK9FKtBKtRCvRSrQSrUQr0Uq0Eq1EK9FKtNlEKKGEEkoo"
    "oYQSSiihhBJKKKGEEkoooYQSSiihhBJKKKGEEkoo4bU8ZMWK161f73e47ec/f9ejHrXsWc866uyzzfnfL3rRN887b3Jy8sV///fLjjwSN15xxWlLloQX"
    "nHvuHxx7LH7x/e+/Y+nSUMI7Z2bmT0/jonXr/nHVqlDObM357OrVF61d+86ZmfnT0/jaX/7l377sZaGE8q6ZmfnT07j2X/7lzAMPnJ2d3espT3nVRReZ"
    "87fHH/+1c855HQ8kvGzlylWnnbbXkiXGedqBB07Ozu67fPmWJPPmTUxMzG7evHDhwgNWrDjssMMWLVo0c9ttn/joR3/8nvccec01KyihhBJKKKGEEkoo"
    "oYQSSiihhBJKKKGEEkoooYQSSiihhBJKKCF3UoNQg1CDUINQg1CDUINQg1CDUINQg1CDUINQg1CDE3jIihVvWL/e73D1P//zGY9//DNOPPGINWv8Dt/6"
    "u7875/nPx9HnnvuHxx6Ln3//+2uWLsVu/ITTN25ceJ/74KLTT//061+PicnJszZvNucfV6/+4tq1Z8zMzJ+expfWrfuHVasezQ58hxs5Y2Zm/vQ0vrh2"
    "7T+uXo2pBQvee+ed5nzmDW+48F3v+lMeTnnFypWrTjtt7yVLjPPGPfc87pprppKPLFz4hYc+9IEPfeiWb33roJmZn7/0pW984xtnNmz4mzPPvOu8846/"
    "7bb7tYsINQg1CDUINQg1CDUINQg1CDUINQg1CDUINQg1CCW3EUoooYQSSiihhBJKKKGEEkoooYQSSiihhBJKKKGEEkoooYQSSngdu69YsXr9enP+7Ytf"
    "3HD99XjIAQc8eP/9zTll+fKHPvaxLzz7bHNu/elPN915p5H2F1de+bFXvOKWG24Ix55zzmOPOw6/uOKKk5YswQLu4tSrr77fHnvgR//0T6c/4Ql4+EEH"
    "ve6SS8z59OrVX1i79syZmQXT0/jCunWfXrXqGJZxNj/mzJmZBdPTuGDNmn9485vL5NTUX2zaZM5nVq/+P2vXvpyHEV69cuWq007be8kS45y8226vvu66"
    "ebx9cvL+p5562OGHn/Hyly9Zv/7yI4547vOet/4Tn9j+858/7Ne/vi/zCSWUUEIJJZRQQgkllFBCCSWUUEIJJZRQQgkllFBCCSWUUEIJJeQW9wg1CDUI"
    "NQg1CDUINQg1CDUINQg1CDUINQg1CDUI5fXstmLFW9avN+esI4747vnnY8/HPW71V79qzqVnn/2lM8449Qc/SILLPvvZz69dO3PTTffddddHPOMZt1x3"
    "3SV/8RcoLzjzzKf+2Z9h8113ffx1r/v5FVdcefHF5U/OO+8PX/ACc67+2tdu/OEP9z/yyIWLF5vzydWrL1i79v0zMwump3HBunWfXLXqaPbjA1zN+2dm"
    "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"
    "AABJRU5ErkJggg=="
    ),
    "completed": (     # the results window's title on a won raid, "Raid Completed"
    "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"
    "/M4E9uO3DVvb9h6FNOCMYyfePCgzPZV/V1UTvfjuZ976bCESNtJdl59395U9+YNoLJ4SCZOwdktx4QUj1HBY7x3z0rMz00tnP0tS10F3LVy6GoNIjUR+"
    "ffWh1gc0JuGuSW/dO+Xtc7sdOfPhoZLYv0ZnXlddHSv97FmSDrno5mVrN+dkpX837d62LZqyf4PunzTt3S9DKT5+8maJLV9k/jolD7Ng6t1HHdqahKff"
    "+vS6h59HND+lvO1Fu8Op3vZt5orpuZXFYUx6w3jVjjCi2xEHf/z4zWkpEf6b3WUVf7vm/sUrN2RnppfOfpb9CwKHQuLffbjg5zNvGosYd2O/ov5nsX93"
    "TXrr3ilvI8bd2K+o/1kkTP9kQd87nsQg2rVoOn/KXfVzstiPi+96eu6Py9e+/Sj7sXZLcWHP4b1PPmr6/ddL4r+prK7pePFtKzdsQ1zb8+SnRw1k/9Zu"
    "KS48f7ga3NRr59dp2RnppXMmk3T92GnL120BcjLTr+912ildO5B09rCxny38ZeWMRwoa1edP5Z8xuKo6WjpnMkntLxq5dM3msUP6jbj4HP7UoPuenfbu"
    "F6FIcPzUYsy69zJXTc8GVr/9aGGzfBKufnDKpLc/kzhh0rZQiiUwtco3RUIhlr2Us+Pn1LTUlF9eHdP6gMbs34IlK4+5/K7sjPTSOZP5fxQELjjnhq07"
    "S8YNubjo4rPZv1g83q7XiNWbto8b0r/o4rNJmP7x/L63P0HCBxNGnXHM4SRV10TXbd3RqiA/Eg6T8MvqjUdcfNvKtx5p2bQh/80zb3066vFXVr71SH79"
    "XJJ2l1Xs3FPeqiCfpKfe+OT6sdPy6+eunvFoVkYa+7d2S3HheUPVYMiFO+elZmdllM6Zwv9m7ebidr2Gn398l+kPDiHpzdnfPPfO550OKbzzygsi4TBJ"
    "+adfW1VTUzpnKknt+4z4bd3W4k8m1svOJGH1pu2jn54eBL7/2j5tWjQhadC9E6e9+3ko4uOmbJfY+H7mqleyMcvfeqRti6YkXPX3yZNnzpb468TtkXRj"
    "EA6o2hqJleuHB/KCqC44+ag3xwwl6ctFS5964+PUSGRY/7P/0u5AkrpedvvStZtK50wladHytQ9Om3XBSV0uOu1YklZt3Db6qelHH9Z2aL8zSTrrpjEf"
    "fP3juCEXFw04h6RXPpz32PQPjjy48JFhl6SnppDwwHMzRz/92rib+hddfA4J0z/+uu/oxzEHNG6w4V9PkDR30bLet07YUlzy178cPHfSXSTlnni5pOb5"
    "DeZPuy8nM52EQfdOXLR8TVll1W/rtl581t9euvc6kp564+Ph41+qro6Ovrzn/YN7k/D90jWdL71txIDuY4f0J+mJ1z56b96i04/uOLTfWSSt3Vxc2GOI"
    "8q7vUTI/IzszvfSLafypIHD3oWPen7dowoiBQ/qeScLileuP6DcqCAyMvWnAiEu6k5R/6lVVNdHSL6aR1L7X8LTUlEX/HEPSX/rf/OPytUCH1s0XvzaO"
    "pEH3PD3tnc8V8VFTNtnsmJ+58pn6wOfP3nV8p/YkPP3Gx9c9NAVocnL5gX13h1JdPC9zw8ycqq0Rkh4Zfumw/meTsGztpsP7jqqJxoB62ZkrZ05oWC+H"
    "hJvGTZs6a07pF9NIOnfYw+9++X1OZsauOVPCoRAJQ8ZOe3z6B8Dad59o2bQRCVfcO3HqrM/GDR1QNKA7CRu27Wzd48ZoLA7ce22fO668gIQ53/1y0jX3"
    "jhs6oGhAdxKmf/R139smAD1P6vrW2CKS+t322G8btgBHtD1w8h3XkJR/6lXFJaVAyZyp9bIzSeh25d1zFy0lYcKIgUP6nklCSWn56dc/oJTA0dDAc0+4"
    "rvfpJCxZteGwPiNmjCs6/8SuJLw959ueI/5BwutjhvU65WgS1m4uLjz3BuVdf17JvNTsrPTSL1/gT+3YXVpw+jU1sfgL915/yTnHk/DMGx8PfnBS49Mq"
    "ir/IPPeYrm8/MpKk/FOuqKqOls59gaT2Fw4vyM/79Jk7SSirqMrpdmnWQdFQhNJlKbvmPJeXk0XCoLufmjZrjlLoOnmLUcXqyJJ7GmHff33f0VdcQMLu"
    "sor2FwzbvKMEO5RihYlXh8DUMkjYL95/44Czu5Hw8vtfDhj9eHqTILpH8SrNnXLfX/9yMAn3TXrz4RdmlX75PElH9B3504q1mG2fTs6vn0vChSP/8dbs"
    "BcAXk+/pdmR7Em4a+9xjr34wbtiAogHnkvDOF9/1GDYmt31N6fK0s4898t0Jt5Dw82/rDr9oxLihlxRdci4J0z+a1/fWCdiXn3/SlDsH86dWrNvc7vyb"
    "kLBLvphWLzuThG5X3Dn3h6VI2C/cd8Ml5xzPn5o049Or75v4xZR7ux15CAkjHn3xHy+90/jMym3vZ9zU/5zxIy4jYe3m7YXdr1fe4PNKvo5kZ6aXfvUS"
    "/5tLb3/8xX99/uiIgUMv7k7Cj8vXdOo3MggMPDz0kpGXnUdS/kmDqmqipV+9RFL7njdlpKd+/8pYko7sO2LRsjVA+1bNf3lrPEmD7npy2qzPQhGOmloq"
    "G7RwSHZ0t45oV7ho+jiSvv911XnDxmzYuoOk3KyMG/udHY3Fxz4/0/ZjN19+Y9+zSVi2ZtMRFxVV10SB/Pq5y2c+npeTRcLwf0yb9NYnpV+9RFLH3sMX"
    "/7YO2PLJ5CYN80joOfzhtz/7Bpgz+d4TOh9KwrBx08a//O644ZcWXdKDhNUbt7U778ZYPA7cdU2fu6/tQ8Ln3/1y4pV3Pjz0kpGXnUfCm5/O7zViHHDB"
    "KUe/OW4k+2F78W/rB931xHe/riJh1xfP5+VkkdDt8tvn/rCUhMduvvzGvmezH9FY/JMFP116+2PFJaUzx9/c44SuJMyc8+35w8aQMH3M8D6nH0fC2s3b"
    "C88erLzB55d8peysjNJ5L5PUtf/Ihb+swkb66fVHOrY9kITvflnZpf+o3qcd+9rYESTNmL1gyoxPOrU/6M5rekfCYZLyTxxUVVNdOu+fJLXvOWTl+s07"
    "Pn8hJyuDhHVbikc//nJNNHb/Df3btmxG0qA7n5g2a3YooqOnVEtgVr8U2fxRCGnm+Ft6nNiVpLKKqpf+9fkX3/8iaN+6xcAeJzVv0hAY/cQ/H5j0Rp8z"
    "/jr94SKS5v7w6xOvvp+VnjZy4PmHtDqApGMuuWXJyvWl814mqWOvoYt/Ww/e8unUJg3zSOg5bMzbny0AzZly7wmdO5AwbOzU8S//a9zwy4ou7UHS1Ldn"
    "P/LizK4d2j5521WZ6WkkPDT1rVsfe/ne6/recXVvEopL9jz92ofvz/1+7ebiDR89K4mEIWMmP/7K+9hIkXDo5KM6rtqw9bf1W8Ag7E2fTmnWqD4JQ8ZM"
    "efyVf4Gw+53d7Z8PDiOhJhr728Dbvl2yEhupXnbGiV06fv7d4pLSCvDNgy546KYBJD3z+oezPl946tEdh1/Sg6S1m7cXnnWN8q4+r+RrsjPTS+e/SlLX"
    "fiMWLvmNhKt7nT7xzutI6nbZrQt/WbnyvWcK8hvwp/KPv7SqpqZ0/qsktT/vhqWrN0y4+cohF3fnTw2647FpM2eHIhw1NW5bqGanF42MBDEK8hv88Pqj"
    "jRvU40+VV1Y1OXFgLB7/deYTrQ5owv59u3jFUf1HZmeml85/laSOFwxZ/Ns6YMtn05o0zCOh59AH3569AJgz9e8ndOlAwrCHp4x/6Z1xRYOKLjuP/YsH"
    "QfseN6xYt+nqXqdPvPM6/mDd5u0HnnHVO4/f3v2ELiSt2bRt+ZpNWRlph7U9sF525u6yivbnXb95+y4Svn5pzDGHH0xSEHjuD7+cfs3dIWntR5Pz6+eS"
    "tGjp6m07dzfMy+nY9sDUlMiCn5cfc/EooFl+/VXvTUxPS2X/1m7aXnjmVap39bm7vyIrM73sm9dI6tJn+He/rsRGZKalbZj9XP3cbBKee/vTy2+f0OPk"
    "o2Y+djt/qlG3i6uro6XfvEbSIedet2z1hvr1sn94ffyBBY3Zv4G3j3/+7dmhVB05uUYII7FxRmjT2yFMx3aF7z9z1wGNG7J/ZRVVLU4ZVFJW3rVD2znT"
    "HshMT+O/KSktP27AqF9Xrs/OyihdMJ2kw86/YcnKdZgtn7/QpGEeCecPeWDm7PmIOc89cEKXw0gY+tCkCS+/O65oUNHA89m/+ye+dsfjLyEObd1iycwn"
    "+YPqmmh65wvbtGj2wxsTsjPT2Y/hY6c8+vxMJOw7rr3o3hsu5t917jPs+19X9j2z2ytjR7J/nfoM/eGXVUjDLz3vHyMvZ//WbNrW6vQrVW/wWbs/D4VD"
    "oapFMyLhMAntu1+7dNUGBAbxcNGgkZdfSMKLs2ZfeusjmOv7d3/stmtCIZFUVlGVnZlOgu2crr2jsVjl9zNCIZHQ8uSB67cWA4e0av7R5PtbNG3EH9RE"
    "Y6kpERJ6DX3wzY+/CmfS4alqDAJbaNU/UkoXhzAN6+dMuPWa/uecIIn/8NPyNZfcPO6n5WswiJOOOvzlh0c0y2/Av1u7aVvfEQ/P/3EpkBqJVP4wIxQS"
    "CQedceWqDVuAlR9Mbt2iKQlnXHXHR/N+AN575u6zunUh4Yo7Jkx98+Nxo64oGtiTBNuS+IPnZ356xe0T4kGAQUy9f+ignqeStG7z9gNPGYT425GHvvXY"
    "6PwG9fhvLrjp7zM++RqDqJedNf/VfxzSqjl/0Ln3Td8vWYm4sf+540ZdkZoS4T9UVtW0OevKTdt2YhAPFw0aefmF/EFNNJaaEiFh8Yq1Hc+/Xvn3nL39"
    "lQA0ZsSgwX27p6ZE3v9yYc8b7gXVO87lvyhW4iYN6384+f6Cxg1fnPXpXY+/XFZRAQIf+5dD7xjc76+dDo1Ewgt+XDZy7OTB/c7pc+bxEi/Nmj34nifB"
    "j956zdV9zgpJs2bPv2j4Q2AQuH5uzuhrL+p1RreCxg1Wb9g6/oUZ5RXVj9xyVU5W5rc/L+9+7V0lpWWZrdXmDlPLSNgQY+0z7P5eYFCHNi0HXXD6Kcf+"
    "pU3LZqkpKZu37/zq+yWvfzD3nTnz43GDQ2kKqg1qUC/7movO7n1mtzYtC4IgWLZ6w+sffjlx+vul5RUgMOjRW6++us9ZIemdzxb0GfYACDzkkvPvuXFA"
    "Vkba14uWnnXVHRVVVaCepx779N03NsrLXbxizRlX3r51R8m4UVcUDbqQhKlvfhSLx88/5di83PRdW/EAAAgTSURBVOxfV64b/8LMaTM+AilkwnLUoKMP"
    "b/e3zocVNG4g6Z3PFny24CcwqF5O5nX9up970tHtCg+on5tTE41u3VGy6NdVU9/6cNbsBeD05qraYFBudsaoK3qfd8oxB7UoSEtN+eybH8+88vZYPACD"
    "2h5YcF3/7qcdd2SLpvnZmRkVVVUbthR/vWjp+Bdm/LRsDVhhOW7QWcd3Hnl5764d2waBP52/6K7HX3ryzuuOOeKQkj3lo8c/P+n193XQOz1W3VrlahB1"
    "DAJRODq9ckWwdXoN+xjEPqF0BVVmH4OoYxB1DKKOQewlcjqEShcH7GMQdQyijkG0GJjS6MQINhIYhC207ePYpjeiQTWIOgZRxyBqNTo+3KxHeN3zsd0/"
    "B9QyiDoGsU92m1DF2iCIspdB1DGIOgZRxyDqGEStcTdfXXT5hSRMeGHG0PufQdQxCEVodV1aEPO6STVBlL0Moo4JpSuoNrUMoo5B1DHhbLUZnbZjdqz4"
    "4xiijkHUMZF6iu0xtQyijkHUMWktQ/nnRTZNqQkqQNQxiDoGsY/afHBuxa/aMqUyqDJJitC4b0b9U1MFm5+rLPm8hqRIrhr3zcjpGNnySuWe+VEH7I/C"
    "EMJRfqcITXunNzo9decXNVvfqI6Vmv0RDU9MaXFpOmIfCRtRJ1ribe/X7PwqGisz/05hcjtGmp6dmt0uTELx5zWb366p2WX+XfoBoSanpTY6IWXnN7G1"
    "z1UFVSZJEfI6RUqXxmN7zB/kdY5Ubgiqtwb8u3G3XFN0RS8SJjw/Y+j9T/EHma3DLS5PT28eBqo3B9veqy79ORYtMQkKkds5paBfetkvsa2zqmu2Bfwn"
    "kdMx0qx/RlrTELDry5qtM6qjOwP+SDQ+L63hmWnF/6reObsmXm7+g1Kod2xKo3PTQhmK7gq2vVZdvjiG2Z9IfenAl85IaZEdL3P59zU1m+MEpDQM5XRJ"
    "DTcISWAQFUuiFUuiQHqrSPbhEaWFsCXFdsXLFsWi2+MOlNJQac3D1ZvisWI7FqQ0CuV2TlWq9nxTU7MtjknND+d0iaQ2CGMjOebyxbHKtbF4GeFsMgrD"
    "sT2u3hQ45pT6odwjImkHhDESGAQGgUFgJGwIKF8Rq1obr9kVECOcrYwW4ax2kUiOMAiMhG2ssuWxipXxaEmgVFIbhLLaRDJahhEYRGy3SxbWVG8NQKmN"
    "lNclJVI/FFR798Jo5Ya4Y6TUD+UcHklvHnacPYuilavj8SorTPFHNeBxt15bdGUfEiZMe3PofU+Csg8LZx+akt0+ktEqYlvIgMDUipc7VmrsSP1QOF0g"
    "Y6HKDbHK5fFoSTxegcIOZ4dTmyizbUqkfog/cEDFsmjV6nhsdxDESGmgnCNTU5uFDY45iFGxLFq9Ph7fEwQ1KEKkXii1aSi9TSSULvYRtaI7goqfo9Fd"
    "ASa1SSRSn+p18VipQ6lKaxHOOjJNzSeflFKYqxAYBBgJg8BIYCMwEhgEBoFBYEvCRsJGwkbCRsKWsJHASNhIYBAYBEbCRgKDsJHASNhIYBAYBEbCtiRs"
    "SbYlYSNhIzAIjAQGgUHYSLKRsEFgEBgEBoFB2EjYIDASNhI2EjYITM12/3ZzKTDutsFFV11Ewvipbwy77wngoAdzUpuEEBiEjYQNAoNkW8i2JGwk2wrJ"
    "RsIGgUFgEJg6km1JtpFwLWETEMRtiyAAYRB7CQxiLwlTR2AQGMReYi8JGwmsZhNPSC3MsRACU8vsJSQIqBMCWxYYCQwCI2GDwJJsi70kbAQGCdtCYCRs"
    "EFiSbYFBwkYkCMw+ErYlgYVsC4GRsEFgEBgEBoGFwCCwkLEk2yAwEjbIWJLNPhI2+wgZg8BI2CBqCRsBhhDR4mD1qFLw/SOvHn3jpSQ8+OSLt42ZCCp8"
    "KCclP2xbkrGQbSQwCBuJWmYvkSAwCBvJtpCxkDEIDAKDwCAwVhCYOLYJRIJBwoAEFjIWMhayDAILUcdIBknGQmAIqeDpk1Na5hICGwmDwEYSILCRMBK2"
    "JWEQ2EjYkrCRsEHYSNgIjISNBAaBQWBLopYgsCSDBDYSBoEtyUYCGwmzl01I2EjYkmxLYJCwERgERsJG1DEITIJBwkbCRsJGsq2QsEG2FRIGYVuSDQIb"
    "CeOAVTdtj1f60LatZk17uFWLZhs2b+8xcOSPv/6mFLV5Kh+xl0FgEBjEPgYhYyFjSRiEbUk2tYwl2QgMCAIQe1kOTID3kgMLjFEIDAJLsiEEGAQIjEOS"
    "2csgZAwCCxEyyBgE1gEvdQ/npYORsCUwSNgIjCTbEhgkbARGEjYCg4QtYSOBkcAgMAgMAlsSNhI2EjYStgQGgUFgEBgJDAIbCRsJW5JtSdgSNpKwERgk"
    "bARGkm0JG0m2ERgkbAQGCRuBQbItyTYSNpKNhG0kDAKDwGx/rWTXh2UIDAKDwOSdkp3fPw8JGwkbRC2BqWUQmN8JjMAgYSMwSLYRGCRswEYQxLFNQC3b"
    "EqaWqCVqCRkjYRMStiQbCQMCI2SMwCCBQWAkZJBazOjlEJKwJWEjYSNhS7ItgUFgEBgJDAKDwEjYSGAQGARGwkYCg8AgMBK2JWEjYSNhS7ItCRuBQWAk"
    "bCQwCAwCI2EjgUFgS7JBYCQwCAzCRsIGgUFgEBgEBoGNZCNhg8AgMAgMAoPAIAXRYPPj2yt+qULUMelt0w4Y1kSpwiAwCBsJGwQGgUFgEBiEjYSNhA0C"
    "U0dgDATYOLDAAQgMITBI2EjYSBjEXgKDMEjYSGCQwIBBEjaSbUkW+/wfG4DLurgpK1IAAAAASUVORK5CYII="
    ),
    "leave": (         # the red "Leave Run" button, bottom left: it is there while a stage's cards are up
    "iVBORw0KGgoAAAANSUhEUgAAAGoAAAAWCAIAAACno556AAALBUlEQVRYCe3BfbQXBH0H4OcDF7iAIogKIp4pmsrQFK3VIvBkejCdegHfprGlntRz0hXm"
    "a1N+NwRShy+Z6fAYI82XKb7cIubLcTZnLWJTSUhTTxpCJycoyGt47/3u0Pm52Lh/jbP9tedJjZjrPxXRgyJ6UEQPiuhBET0oogdF9KCIHhTRgyJ6UEQP"
    "iuhBEdtL7X2r7RXRgyJ6UEQPiuhBET0oogdF9KCIHhTRgyJ6UEQPiuhBEf8pNewGoQhFKE2hCEUoTaEIRShNoQhFKE2hCEUoTaEIRShNoQhFKE2hCEUo"
    "TaEIRShNoQhFKE2hCEUoTaEIRShNoQhFKE2RGnatKjtKVNlRosqOElV2lKiyo0SVHSWq7ChRZUeJKjtKVNlRosqOElV2lKiyo0RVao+rhCJRJRSJKqFI"
    "VAlFokooElViU9fG97pX75rdBrUMViSqhCJRJRSJKqFIVAlFokooElVCkagSikSVUCSqNtXGNZ3vdOlS1ZKWob336t97oCqhSFQJRaJKKBJVQpGoEopE"
    "lVAkqoQiUSUUiSqhSFSJ1NCv2Alvbn1j4fqFXbowfuCEI1uP9L/vza1vLFy/sEuXD0XGtI6ZMODoPunj/1BqyPm2KaKpiKYimopoKoIFGxa1Th43cd68"
    "JTfc8MKM6780eCrRVERTEU1FNBXRVERTEU1FNBVZsGFR6+Rxn7v77t59+2Lr++//atGiZ6ZNG7q69+m7nkgRTUU0FdFURFMRTUU0FdFURFMRv5cafLYi"
    "VEkUoUqiCFUSRaiSKEKVZP76xw+4+qLx7e2vPvbYo5MmXzH4LFUSRazuWru+Ng/QulfL4BSJ8u/dazd1b96996D3uja09uo7JAPf7l67R6/B/Xv1VbWx"
    "trzbtX54y+599Jas7lq3vjYN0G+vliGpCFXzNzxxwNUXjW9vt501r7zyncMPH9/rj0e27Dmi99De6b2ua+Pa2rBHr0FY3fX+oN4DP+jeusUHw3rt3q9X"
    "H1USRaiSKEKVRBGqJIpQJVGEKomS2vUkQhGKUIQiFKEIRShCEerOTf988DVfObrR+GVHx9+3TZq+658R6s2uNYu2vLS6e33ZZnCvAae0HrFbWhdsef43"
    "XWtDaWrRq1N3//Q9f8D4zdU5f/OPt1bnwPT7TN+DF3/wxjvd6xF26zXglNYj9us9lNy56Z8Ovmba0Y3Gqp/97LlvfGOX4cMn3nRTS//+C844Y/mDD2L3"
    "XgMP77PvM797Bb2l6FYIRYvex/Yb/Ym+oyhCEYpQhCIUoQhFKEIRiqQGTlAkqoQiFKFIVAlFKEKRqBK3b37+kOmXHtNovNzRcX/bpBkDJ6h6s3vd3235"
    "+UdOPumY6dP3HD16w9tv/2jmzKXz5remZei4Pzll7txB++zz0gMPHHraaSuXLFm+YMFxs2fffcIJu7345oburf0/N37Kd7/bceGFyxcsOOTkk4+ZPn3P"
    "0aM3vP32j2bOXDpv/oX9jxyeAbdvef6Q6Zce02i83NFxb1sbzn700dFtbf/49a+PmTJlwO6733rooZvfe+8z11wz4aqrOi64oLq7J91110sPPjhi7NjB"
    "++33/Lx5//DVr07qfeDYPsMUoQhFokooQhGKRJVQhCKUVL/R/psqiR1VSfxXt259Y3TjyuMajeUdHfe0tV3XbzRu3vqrwScce87ChbZzx4QJa15//dJX"
    "XmkdNMiH1q1cuWLx4sOmTHn1ySfvmjgxybSlS4cfdthPbrvtl48/fs7ChbZzx4QJQ3/y0ukte9+69Y3RjSuPazSWd3R8t61tl732unjx4iH77ffwBRdM"
    "mTsXNx566NvLl591//1HnHnm0zNndnd2Htfebjs/uOSSpbd862t9P9ILVRI7qpLYUZXE76XbTrmJMe3txzcayzo65rW13ch7XMvFzz47avz4Fx966PuX"
    "XTb13nv3HzfuiRkzMHH69PdWrPjBFVd85tJL9z3qqHWrVt11yimXLFmS5JZPfWq3ESPOWbCg83e/m33wwZ+/555R48e/+NBD37/ssqn33rv/uHFPzJix"
    "rNG4hJsY095+fKNhO1s3bfrGIYc0VqzA9Ycd9ttly/7igQfGnnHGU7NmdXd2Tmw0tqxb9/DFF48+/vgjzzrrnddem3XQQV9lpJ2SLZpCaQqlKZSmUJpC"
    "cSOHt7ef2Ggs7ei4s63tr3ib+7lu1ardRoywnTsnTx576qkfP+usJ667btFVV338vPM+f9dda1et+trIkX95992fmDr15aeeGjRs2D4f/eiT11//6JVX"
    "Xrdq1W4jRtjO3MmTP3j00fOZw+Ht7Sc2Grbzy6efvuXYY7/9wQe9WlpmH3HEW0uXnr9gwdgpUx6fNaurs/PERmNpR8fctrZ9jjjir194obur6+K+fc/r"
    "7h5jm1CaQmkKpSmUplC2yXo7ZQ5Htref3Gi80NFxW1ubD1313HMHjhu3/Mknfzh7dr+BA/sPHrz4vvvaZsw46ZprVr/55sNXXnn8ZZf90VFHvbdq1aUj"
    "Rw4ZOXL2q6/27d8fG1avvvLAAzevW3fVc88dOG7c8ief/OHs2f0GDuw/ePDi++6byseYw5Ht7Sc3Gr/66U8Xzpo1/OCDT58zp7ur64pRoy596qlhBx30"
    "L9/73vInnjjrW98aMHjwwlmzujs7T240/u3hh28/9dR9Dj10xksv4Yt9+pzb2XmYnZI1hCIUoQhFKEIRilCEIhR/w8cajSnt7Z1bt25Zv97vrfrFLxbd"
    "fPO0Rx7xoeru/vL++3d3ds555ZXWXXf1oXdXrrx4331bOenaa9uuvhrzL7rohW9/uy8jJk2a9sgjPlTd3V/ef//xK1Ycyw18rNGY0t7+r489dvOkSUlu"
    "fO21YQcc8MiMGZvff//sOXNs57GZM7s6O6e0t/9swYJvnnbayDFjrl+2DFNbWs7r6jqcIhShCEUoQhGKUIQiFCG/tVNuZcipp375nnv6tLb60Iply6Yd"
    "dtgx55476fLLh40atWXjxmXPPHPL2We3bN68/9FHXzh37uDhw3/84IOfPvPM15csaf/sZ0/k6V12mfXcc+vXrLl24sRzOjsH8U2OPvfcSZdfPmzUqC0b"
    "Ny575plbzj77zzdv/gTfZOhpp100f/7Cm2/+/tVXD2DshRee3mjccf75zy9a9IWbbjrmnHPWrFz52uLFnz7zzNu/+MXq7v7Sd77zyHXXPfj1r+8yZMjN"
    "y5ZtWb/+4kMOmcZH7JT8mmgqQhGKaCpCEYpoKpZzB12UplDsRbGask34U45lHisJpelwzuc2XiZ8ki/Y5hfcxzu2iW0+yVR683Pm0kmYzDD+lmIIY3mW"
    "TkpTL9t02+YElvCObQ5kGi0UoYimIhShiKYiFKEIed3O2sBbbPUH/TmAXvyGtfRjbwbapniLDezBavqzH6F4g17s5w+K37CWfuzNQH+wgVXszp62eYd3"
    "OYAWNvNr+tPKu+xN8VuGshedvEXYl952VpYTilCEIhShCEUoQhGKUIQiFKEIRShCEYpQhCIUoQhFKEIRilCEIhShCEUoQhGKUIQiFKEIRShCEYpQhCIU"
    "oQhFKEIRilCEIhQhL1KEIhShCEUoQhGKUIQiFKEIRShCEYpQhCIUoQhFKEIRilCEIhShCEUoQhGKUIQiFKEIRShCEYpQhCIUoQhFKEIRilCEIhShCEV+"
    "SihCEU1FKEIRTUUoQhFNRShCEU1FKEIRTUUoQhFNRShCEU1FKEIRTUUoQhFNRShCEU1FKEIRTUUoQhFNRShCEU1FyLP+3//cfwBJ0AphunbSFQAAAABJ"
    "RU5ErkJggg=="
    ),
}
PIC_AT = {"results": (22, 330), "return": (222, 551), "completed": (222, 66), "leave": (24, 676)}   # top-left corner in a 1280x720 window
PIC_ROOM = {"results": (60, 140), "return": (80, 60), "completed": (60, 40), "leave": (30, 24)}     # how far from there it is looked for (x, y)
RESULTS_FILL = 1.0       # seconds from the results window showing to its rewards and numbers being filled in (as logic's wait)
PIC_NEED = 0.85          # how alike it must be (1 = the same picture; on her screenshots: 1.00 there, under 0.45 elsewhere)
PICS = {"img": {}, "off": False, "missed": 0, "since": None, "told": None, "hits": 0}


def pic_there(img, name):
    """The window point rectangle (x0, y0, x1, y1) of that button if its picture is in the window picture `img`
    (only looked for near its place), else None. None too when the window isn't the macro's size."""
    if PICS["off"] or img is None or (img.shape[1], img.shape[0]) != FIXED_SIZE:
        return None
    t = PICS["img"].get(name)
    if t is None:
        t = cv2.imdecode(np.frombuffer(base64.b64decode("".join(PIC_PNG[name])), np.uint8), cv2.IMREAD_COLOR)
        PICS["img"][name] = t
    th, tw = t.shape[:2]
    (ax, ay), (rx, ry) = PIC_AT[name], PIC_ROOM[name]
    h, w = img.shape[:2]
    x0, y0 = max(0, ax - rx), max(0, ay - ry)
    x1, y1 = min(w, ax + tw + rx), min(h, ay + th + ry)
    if x1 - x0 < tw or y1 - y0 < th:
        return None
    res = cv2.matchTemplate(img[y0:y1, x0:x1], t, cv2.TM_CCOEFF_NORMED)
    _lo, score, _p, (bx, by) = cv2.minMaxLoc(res)
    if score < PIC_NEED:
        return None
    PICS["hits"] += 1                  # (v38: the pictures fit this PC: see pic_audit)
    return (x0 + bx, y0 + by, x0 + bx + tw, y0 + by + th)


# v40 (XinRosa's own log, Dec 9 20:32, the Fast reader: her first lost raid; the "Out of Time" window stood there for
# 8 minutes, Retry never clicked). A lost raid's results window has two buttons, not three: a red Return and a yellow
# Retry, each half the window wide. No picture the macro had fits it (the Return picture is the short button of a
# won raid: not found on her two Out of Time pictures) and Windows' reader doesn't read the white "Retry" on yellow.
# So the window is known without reading, by three things together in a 1280x720 window: the two wide buttons side
# by side by their colours (her pictures: Return 219-630, Retry 655-1066, both 548-583 down; a won raid's Return is
# half as wide), the dark of the window between and under them, and the purple Results button on the left, which
# the game shows only when a raid is over (its picture: found on both of her Out of Time pictures).
LOST_BAND = (530, 620)          # the rows the buttons are looked for in (they are at 548-583)
LOST_LEFT = (180, 646)          # the columns Return is looked for in
LOST_RIGHT = (640, 1100)        # ...and Retry
LOST_WIDE = 340                 # pixels of its colour a row of a button must have (the button is 412 wide)
LOST_FILL = 1.0                 # seconds from the window showing to its numbers being filled in (as RESULTS_FILL)
LOST_TITLE = (140, 50, 570, 114)        # where the window's title is ("Out of Time") with Return at LOST_RETURN
LOST_RETURN = (219, 548)        # Return's top-left corner on her pictures
LOST_HEADING = (214, 419, 372, 439)     # ...and where "Obtained Rewards" stands then
LOST_WIN = {"since": None, "told": None, "title": None}


def lost_run(mask):
    """(first, last) index of the longest run of True in a row of True/False, breaks of one or two False inside
    it not counted as its end; (0, -1) when there is none."""
    best, start, last = (0, -1), None, None
    for i, on in enumerate(list(mask) + [False, False, False]):
        if on:
            if start is None:
                start = i
            last = i
        elif start is not None and i - last > 2:
            if last - start > best[1] - best[0]:
                best = (start, last)
            start = None
    return best


def lost_window(img):
    """A lost raid's results window is up (see above): the rectangles of its Return and Retry buttons in window
    points, else None. Only in the macro's window size. No reading."""
    if img is None or (img.shape[1], img.shape[0]) != FIXED_SIZE:
        return None
    (y0, y1), xa, xb = LOST_BAND, LOST_LEFT[0], LOST_RIGHT[1]
    hsv = cv2.cvtColor(img[y0:y1, xa:xb], cv2.COLOR_BGR2HSV).astype(int)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    red = (((h < 10) | (h > 165)) & (s > 120) & (v > 120))[:, :LOST_LEFT[1] - xa]
    yellow = ((h >= 12) & (h <= 40) & (s > 100) & (v > 130))[:, LOST_RIGHT[0] - xa:]
    good = np.nonzero((red.sum(1) >= LOST_WIDE) & (yellow.sum(1) >= LOST_WIDE))[0]
    if len(good) < 3:
        return None
    low = int(good[-1])                       # (the buttons' lower edge: no letters there)
    rows = [r for r in (low - 2, low - 1, low) if r in good]
    if len(rows) < 3 or low + 11 > y1 - y0:
        return None
    r0, r1 = lost_run(red[rows].sum(0) >= 2)           # (the button itself: the window's red frame is left of it)
    c0, c1 = lost_run(yellow[rows].sum(0) >= 2)
    r0, r1, c0, c1 = r0 + xa, r1 + xa, c0 + LOST_RIGHT[0], c1 + LOST_RIGHT[0]
    if not (8 <= c0 - r1 <= 60) or not (380 <= r1 - r0 <= 440) or not (380 <= c1 - c0 <= 440):
        return None
    if int(v[rows, r1 + 4 - xa:c0 - 3 - xa].max()) > 120:          # (the dark strip between the two buttons)
        return None
    if float(v[low + 4:low + 10, r0 - xa:c1 - xa].mean()) > 90:    # (the dark of the window under them)
        return None
    if pic_there(img, "results") is None:                          # (the Results button: the raid is over)
        return None
    bottom = y0 + low + 1
    return (r0, bottom - 36, r1 + 1, bottom), (c0, bottom - 36, c1 + 1, bottom)


def lost_lines(img, lines, buttons):
    """The text of a look at a lost raid's results window (lost_window found it), with what the Fast reader leaves
    out put in: the two buttons' words at the buttons' places, the window's title when it wasn't read (that strip
    is read by the Standard reader once the window is filled in: a small piece, quick on any PC; remembered for as
    long as the window stays up), and its "Obtained Rewards" heading if the headings didn't come out."""
    out = list(lines)
    titles = ("out of time", "raid lost", "raid completed")
    since = LOST_WIN["since"]
    if not any(logic.has_phrase(out, t, 0.8) for t in titles) and since is not None and mono() - since >= LOST_FILL:
        memo = LOST_WIN["title"]
        if memo is None or memo[0] != since:
            memo = (since, [], 0)
        if not memo[1] and memo[2] < 3:          # (three tries at most for one window; then it counts as lost)
            extra = []
            try:
                dx, dy = buttons[0][0] - LOST_RETURN[0], buttons[0][1] - LOST_RETURN[1]   # (the window, a little off?)
                x0, y0 = max(0, LOST_TITLE[0] + dx), max(0, LOST_TITLE[1] + dy)
                x1, y1 = LOST_TITLE[2] + dx, LOST_TITLE[3] + dy
                extra = [(t, (r[0] + x0, r[1] + y0, r[2] + x0, r[3] + y0)) for t, r in exact_lines(img[y0:y1, x0:x1])
                         if any(logic.has_phrase([(t, r)], k, 0.8) for k in titles)]
            except Exception as exc:
                log(f"(a lost raid's window: its title couldn't be read: {type(exc).__name__})")
            memo = (since, extra, memo[2] + 1)
        LOST_WIN["title"] = memo
        out += memo[1]
    if not logic.results_body(out):
        # (the brain goes on from the results window when it sees one of its headings; this IS that window)
        dx, dy = buttons[0][0] - LOST_RETURN[0], buttons[0][1] - LOST_RETURN[1]
        a, b, c, d = LOST_HEADING
        out.append(("Obtained Rewards", (a + dx, b + dy, c + dx, d + dy)))
    return out + [("Return", buttons[0]), ("Retry", buttons[1])]


def lost_seen(sct, rect, lines):
    """For the ways out of a raid that read the results screen themselves (the queue's Return, a trip, Reset
    Character): `lines` (in screen points), plus the words of a lost raid's two buttons at the buttons when that
    window is up (lost_window) - the Fast reader doesn't read them."""
    buttons = lost_window(grab(sct, rect))
    if buttons is None:
        return lines
    ox, oy = rect["left"], rect["top"]
    return list(lines) + [(word, (a + ox, b + oy, c + ox, d + oy)) for word, (a, b, c, d) in zip(("Return", "Retry"), buttons)]


def results_soon(brain, size):
    """v32: Small chest (and Fire Clan): VICTORY was read and Retry isn't clicked yet. Nothing has to be read in
    that time: the macro waits for two pictures, the Results button and then the results window (see look)."""
    if PICS["off"] or tuple(size) != FIXED_SIZE:
        return False
    v = getattr(brain, "victory_at", None)
    if brain.stage != "boss" or v is None or brain.chests() != "small":
        return False
    r = getattr(brain, "retry_at", None)
    if (r is not None and r >= v) or getattr(brain, "left_at", None) is not None or brain.stay_until is not None:
        return False
    return 0.0 <= mono() - v < 45.0


def pic_audit(img, lines):
    """A whole read while the pictures are being used: if the text shows the Results button or the results window
    and its picture isn't found, the pictures don't fit this PC (another look of the game's buttons): after two
    such reads they are switched off until the macro is restarted, and everything is read as before."""
    h, w = img.shape[:2]
    miss = None
    if any(logic.phrase_score("results", logic.normalize(t)) >= 0.85 and len(logic.normalize(t)) <= 9
           and logic.center(r)[0] < 0.12 * w and 0.3 * h < logic.center(r)[1] < 0.7 * h for t, r in lines):
        if pic_there(img, "results") is None:
            miss = "Results button"
    if miss is None and logic.has_phrase(lines, "return", 0.9) and logic.has_phrase(lines, "obtained rewards", 0.8):
        if pic_there(img, "return") is None:
            miss = "results window"
    if miss is None:
        return
    if PICS["hits"]:
        # v38: a picture that was found on this PC before does fit it. This look only caught the button in another
        # state (the Results button dimmed behind the results window it just opened: its word is still read, its
        # picture isn't the same). That used to count, and after two such looks, in any two raids, the pictures were
        # off for the rest of the session: XinRosa's log, Dec 9 01:18 (raid 3: the next raids took twice the looks),
        # and a user's the same night (raid 3 too), both with "... doesn't match on this PC. Send me this line."
        return
    PICS["missed"] += 1
    if PICS["missed"] >= 2 and not PICS["off"]:
        PICS["off"] = True
        log(f"(button pictures: the {miss} is on the screen but its picture doesn't match on this PC: the pictures "
            "are off until the macro is restarted, the text is read as before. Send me this line.)")


# --- v32: the cards, known by their pictures -------------------------------------------------------------------------
# (XinRosa, Dec 7: "picking cards should be near instant too". Reading a card screen takes two looks of about a
#  second each. A card's art never changes, so: the first time a card is read, a picture of its art is kept
#  together with the text that was read off it (card_learn; in the folder card_pics next to the macro, per PC,
#  like spots.json). From then on, while a stage's last area is being fought, the macro looks many times a second
#  whether known cards have landed in their places (card_see: no reading), and hands the brain the remembered text
#  of exactly those cards: it picks from your list as always, only at once. A card it doesn't know yet is read
#  the usual way that time, and learned.)
CARD_DIR = ROOT / "card_pics"
CARD_BOX = (92, 172, 14)       # the art above a card's title, in a 1280x720 window: half its width; from / to above the
#                                title's top (measured on XinRosa's own card screen, Dec 7: the whole art is in it)
CARD_NEED = 0.90
CARD_NAME = (125, 4, 52)       # the card's name under its art: half the strip's width; from above / to below the title's top
CARD_NAME_NEED = 0.85          # (XinRosa, Dec 7: Showdown and Overload have the same art. Different names are 0.2 to
#                                0.5 alike on her card screens, the same name is 1.0: the game draws it the same every time)
CARD_CUT = list(CARD_BOX) + list(CARD_NAME)     # how the kept pictures were cut (kept in the index)
# v33 (XinRosa, Dec 7: "a card grows a little when you hover over it"): the card under the mouse pointer is drawn 4%
# bigger. Measured on her card_pics (three cards the macro had kept in both sizes): a picture resized by 1.04 (or
# by 1 / 1.04 when it was kept hovered) is 0.99 like the card's art in the other size and 0.87 to 0.93 like its
# name; different cards' names stay under 0.55. So a card that isn't found as it was kept is looked for in its
# other size too, with these two lines:
CARD_HOVER = 1.04
CARD_ALT_NEED = 0.95           # the art, resized
CARD_ALT_NAME_NEED = 0.78      # the name under it, resized
CARD_SLACK = 10                # a card's art is looked for this far around its learned place (the title's box, which the
#                                place is taken from, is read a few pixels differently each time)
CARDS_MEM = {"loaded": False, "cards": [], "layouts": [], "told": None, "last": None}


def card_mem_load():
    if CARDS_MEM["loaded"]:
        return
    CARDS_MEM["loaded"] = True
    try:
        data = json.loads((CARD_DIR / "index.json").read_text(encoding="utf-8"))
        if list(data.get("box") or []) != CARD_CUT:
            return                  # (pictures kept by a build that cut them differently, or without the name: learned afresh)
        for e in data.get("cards", []):
            im = cv2.imread(str(CARD_DIR / e["file"]), cv2.IMREAD_GRAYSCALE)
            nm = cv2.imread(str(CARD_DIR / e["name"]), cv2.IMREAD_GRAYSCALE)
            if (im is not None and im.shape == (CARD_BOX[1] - CARD_BOX[2], 2 * CARD_BOX[0])
                    and nm is not None and nm.shape == (CARD_NAME[1] + CARD_NAME[2], 2 * CARD_NAME[0])):
                CARDS_MEM["cards"].append({"file": e["file"], "name": e["name"], "img": im, "nimg": nm,
                                           "lines": [(str(t), tuple(int(v) for v in r)) for t, r in e["lines"]]})
        CARDS_MEM["layouts"] = [[tuple(int(v) for v in p) for p in lay] for lay in data.get("layouts", [])
                                if 2 <= len(lay) <= 3]
    except Exception:
        CARDS_MEM["cards"], CARDS_MEM["layouts"] = [], []


def card_mem_save():
    try:
        CARD_DIR.mkdir(exist_ok=True)
        data = {"size": list(FIXED_SIZE), "box": CARD_CUT,
                "cards": [{"file": c["file"], "name": c["name"], "lines": [[t, list(r)] for t, r in c["lines"]]}
                          for c in CARDS_MEM["cards"]],
                "layouts": [[list(p) for p in lay] for lay in CARDS_MEM["layouts"]]}
        tmp = CARD_DIR / "index.json.new"
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, CARD_DIR / "index.json")
    except Exception:
        pass


def _card_alt(c, scale):
    """This card's art and name as they look in its other size (resized, the middle cut out so it fits inside the
    part of the window that is searched): kept with the card once made."""
    alt = c.setdefault("alt", {})
    if scale not in alt:
        def mid(pic, cut):
            big = cv2.resize(pic, None, fx=scale, fy=scale,
                             interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
            ch, cw = pic.shape[0] - cut, pic.shape[1] - cut
            y, x = (big.shape[0] - ch) // 2, (big.shape[1] - cw) // 2
            return big[y:y + ch, x:x + cw]
        alt[scale] = (mid(c["img"], 28), mid(c["nimg"], 16))
    return alt[scale]


def card_at(gray, ax0, ay0, ax1, ay1):
    """The known card in this part of the grey window picture: its art must be there AND, right under it, its name
    (two cards can share one art: Showdown and Overload do). Returns (index, (x, y) of the art's corner, how
    alike, size): size is 1.0 when the card is there as it was kept, CARD_HOVER or 1 / CARD_HOVER when it is there
    in its other size (v33: the card under the mouse pointer is drawn bigger). (None, (0, 0), the best art score,
    1.0) when no known card is there."""
    h, w = gray.shape[:2]
    region = gray[ay0:ay1, ax0:ax1]
    half, up0, up1 = CARD_BOX
    nhalf, nup, ndown = CARD_NAME
    dx, dy = half - nhalf, up0 - nup            # (the name strip's corner, from the art's corner)
    best, who, at, top = 0.0, None, (0, 0), 0.0
    for i, c in enumerate(CARDS_MEM["cards"]):
        t = c["img"]
        if region.shape[0] < t.shape[0] or region.shape[1] < t.shape[1]:
            continue
        _lo, s_, _p, loc = cv2.minMaxLoc(cv2.matchTemplate(region, t, cv2.TM_CCOEFF_NORMED))
        top = max(top, float(s_))
        if s_ < CARD_NEED:
            continue
        px, py = ax0 + loc[0], ay0 + loc[1]
        nx0, ny0 = px + dx - 2, py + dy - 2
        nx1, ny1 = nx0 + 2 * nhalf + 4, ny0 + nup + ndown + 4
        if nx0 < 0 or ny0 < 0 or nx1 > w or ny1 > h:
            continue
        n_ = float(cv2.minMaxLoc(cv2.matchTemplate(gray[ny0:ny1, nx0:nx1], c["nimg"], cv2.TM_CCOEFF_NORMED))[1])
        if n_ < CARD_NAME_NEED:
            continue
        if s_ + n_ > best:
            best, who, at = float(s_ + n_), i, (px, py)
    if who is not None:
        return who, at, best / 2.0, 1.0
    # v33: not there as kept. In its other size? (only when nothing matched as kept, so a card found the plain way
    # is never second-guessed)
    aw, ah = 2 * half, up0 - up1
    size = 1.0
    for i, c in enumerate(CARDS_MEM["cards"]):
        for scale in (CARD_HOVER, 1.0 / CARD_HOVER):
            art, name = _card_alt(c, scale)
            if region.shape[0] < art.shape[0] or region.shape[1] < art.shape[1]:
                continue
            _lo, s_, _p, loc = cv2.minMaxLoc(cv2.matchTemplate(region, art, cv2.TM_CCOEFF_NORMED))
            if s_ < CARD_ALT_NEED:
                continue
            # the middle of the art on the screen; the name's middle is 117 px under it at the kept size
            mx, my = ax0 + loc[0] + art.shape[1] / 2.0, ay0 + loc[1] + art.shape[0] / 2.0
            ncx, ncy = mx + scale * (dx + nhalf - half), my + scale * (dy + (nup + ndown) / 2.0 - ah / 2.0)
            nx0, ny0 = int(ncx - name.shape[1] / 2.0) - 8, int(ncy - name.shape[0] / 2.0) - 8
            nx1, ny1 = nx0 + name.shape[1] + 16, ny0 + name.shape[0] + 16
            if nx0 < 0 or ny0 < 0 or nx1 > w or ny1 > h:
                continue
            n_ = float(cv2.minMaxLoc(cv2.matchTemplate(gray[ny0:ny1, nx0:nx1], name, cv2.TM_CCOEFF_NORMED))[1])
            if n_ < CARD_ALT_NAME_NEED:
                continue
            if s_ + n_ > best:
                # (the corner the art would have at the kept size around the same middle: the card's remembered
                #  text is laid out from it)
                best, who, at, size = float(s_ + n_), i, (int(round(mx - aw / 2.0)), int(round(my - ah / 2.0))), scale
    return who, at, (best / 2.0 if who is not None else top), size


def card_learn(img, lines, size, cfg):
    """The brain just picked from a card screen it READ (not one known by pictures): keep each card's art and its
    text. Only in the macro's window size, only when 2 or 3 cards were read cleanly. Returns how many were new."""
    try:
        if (img.shape[1], img.shape[0]) != FIXED_SIZE or PICS["off"]:
            return 0
        card_mem_load()
        found = [c for c in logic.find_cards(lines, size) if c["card"] or logic.card_rank(c, cfg["cards"]) is not None]
        if not 2 <= len(found) <= 3 or any("chosen" in logic.normalize(c["text"]) for c in found):
            return 0
        half, up0, up1 = CARD_BOX
        nhalf, nup, ndown = CARD_NAME
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gh, gw = gray.shape[:2]
        boxes = []
        for c in found:
            a, b, cc, d = c["title"]
            cx = (a + cc) // 2
            x0, y0, x1, y1 = cx - half, b - up0, cx + half, b - up1
            if x0 < 0 or y0 < 0 or x1 > gw or y1 > gh or cx - nhalf < 0 or cx + nhalf > gw or b + ndown > gh:
                return 0
            boxes.append((x0, y0, x1, y1))
        new = 0
        for c, (x0, y0, x1, y1) in zip(found, boxes):
            who, _at, _score, _size = card_at(gray, max(0, x0 - CARD_SLACK), max(0, y0 - CARD_SLACK),
                                              min(gw, x1 + CARD_SLACK), min(gh, y1 + CARD_SLACK))
            if who is not None or len(CARDS_MEM["cards"]) >= 120:
                continue
            name = re.sub(r"[^a-z0-9]+", "_", logic.normalize(c["lines"][0][0]))[:30].strip("_") or "card"
            file = f"{name}_{len(CARDS_MEM['cards']) + 1}.png"
            nfile = file[:-4] + "_name.png"
            nx0, ny0 = x0 + half - nhalf, y0 + up0 - nup       # (the name strip, cut from the same corner as the art)
            strip = gray[ny0:ny0 + nup + ndown, nx0:nx0 + 2 * nhalf]
            CARD_DIR.mkdir(exist_ok=True)
            cv2.imwrite(str(CARD_DIR / file), gray[y0:y1, x0:x1])
            cv2.imwrite(str(CARD_DIR / nfile), strip)
            CARDS_MEM["cards"].append({"file": file, "name": nfile, "img": gray[y0:y1, x0:x1].copy(), "nimg": strip.copy(),
                                       "lines": [(t, (r[0] - x0, r[1] - y0, r[2] - x0, r[3] - y0)) for t, r in c["lines"]]})
            new += 1
        lay = sorted((x0, y0) for x0, y0, _x1, _y1 in boxes)
        if not any(len(k) == len(lay) and all(abs(p[0] - q[0]) <= 8 and abs(p[1] - q[1]) <= 8 for p, q in zip(k, lay))
                   for k in CARDS_MEM["layouts"]) and len(CARDS_MEM["layouts"]) < 12:
            CARDS_MEM["layouts"].append(lay)
            new += 1
        if new:
            card_mem_save()
            log(f"(card pictures: {len(CARDS_MEM['cards'])} cards known now; a screen of known cards is picked "
                "without reading from here on)")
        return new
    except Exception as exc:
        log(f"(card pictures: couldn't keep this one: {type(exc).__name__}: {exc})")
        return 0


def card_see(img):
    """The text lines of the card screen if it is up and every card on it is known by its picture (the remembered
    text of those cards, at their places, plus the "Choose a card" title), else None. No reading.
    A card counts as known only when its art and, under it, its name are both there (XinRosa, Dec 7: Showdown and
    Overload have the same art; her 05:24 screen "Showdown | Showdown" was those two). Two more safeguards: the
    same card can't be in two places, and the cards must be found the same, in the same places, on two looks in a
    row (they fly in). v33: a card under the mouse pointer is drawn bigger: it is known in that size too (card_at)."""
    if PICS["off"] or (img.shape[1], img.shape[0]) != FIXED_SIZE:
        return None
    card_mem_load()
    if not CARDS_MEM["cards"] or not CARDS_MEM["layouts"]:
        return None
    half, up0, up1 = CARD_BOX
    tw, th = 2 * half, up0 - up1
    h, w = img.shape[:2]
    gray = None
    for lay in sorted(CARDS_MEM["layouts"], key=len, reverse=True):
        out, sig = [], []
        for x0, y0 in lay:
            ax0, ay0 = max(0, x0 - CARD_SLACK), max(0, y0 - CARD_SLACK)
            ax1, ay1 = min(w, x0 + tw + CARD_SLACK), min(h, y0 + th + CARD_SLACK)
            if gray is None:
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            who, (px, py), _score, _size = card_at(gray, ax0, ay0, ax1, ay1)
            if who is None or any(who == k for k, _x, _y in sig):
                out = None
                break
            sig.append((who, px, py))
            out += [(t, (r[0] + px, r[1] + py, r[2] + px, r[3] + py)) for t, r in CARDS_MEM["cards"][who]["lines"]]
        if out:
            last, now = CARDS_MEM["last"], mono()
            CARDS_MEM["last"] = (sig, now)
            steady = (last is not None and 0.02 <= now - last[1] <= 0.6 and len(last[0]) == len(sig)
                      and all(a[0] == b[0] and abs(a[1] - b[1]) <= 1 and abs(a[2] - b[2]) <= 1
                              for a, b in zip(last[0], sig)))
            if not steady:
                return None
            return [("Choose a card", (int(0.40 * w), int(0.17 * h), int(0.60 * w), int(0.22 * h)))] + out
    CARDS_MEM["last"] = None
    return None


def cards_coming(brain, size):
    """A stage's parts are all played and its card isn't picked yet (the last area is being fought, or the cards
    are coming up). Only in the macro's window size, and not with Fast Cards Pick (that clicks without looking)."""
    if PICS["off"] or tuple(size) != FIXED_SIZE or brain.fast_on():
        return False
    tl = getattr(brain, "timeline", None)
    if brain.stage not in (1, 2, 3) or not tl or brain.tl_i < len(tl) or brain.tl_end is None:
        return False
    return not (getattr(brain, "picked_at", None) is not None or mono() < brain.tl_end)


# v39: the red KNOCKED label the game puts on a champion that is down (XinRosa's cut-out of Dec 9 05:12, 83x22). It is
# found by its looks, not by reading: white letters about 10 pixels tall on a moving 3-D scene are too small to
# count on any reader for. A crimson plate of the label's shape is looked for (its darker frame keeps it apart from
# a red background), then the white letters in it are compared with the cut-out's, whatever size the label is
# drawn in. On her 85 reference pictures nothing is taken for it; pasted into them at 0.7x to 1.9x its size it is
# found 97% of the time (the misses: the cut-out's cut-off lower edge touching something crimson).
KNOCKED_PIC_DATA = (
    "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")
KNOCK = {"ref": None, "at": -1e9, "bad": False}
KNOCK_SIZE = (72, 12)        # the letters, brought to this size to be compared
KNOCK_FIT = 0.6              # how alike the letters must be (the same label: 0.9 and up; anything else: no letters)
KNOCK_EVERY = 0.5            # seconds between two looks for it


def knocked_text(img, hsv, box):
    """The white letters inside a plate (x0, y0, x1, y1), as a small gray picture of KNOCK_SIZE; None when the box
    has no line of white letters across it."""
    x0, y0, x1, y1 = box
    sub = hsv[y0:y1, x0:x1]
    white = ((sub[:, :, 1] <= 90) & (sub[:, :, 2] >= 185)).astype(np.uint8)
    if white.sum() < 0.08 * white.size:
        return None
    cols, rows = np.where(white.sum(axis=0) > 0)[0], np.where(white.sum(axis=1) > 0)[0]
    tx0, tx1, ty0, ty1 = int(cols[0]), int(cols[-1]) + 1, int(rows[0]), int(rows[-1]) + 1
    if tx1 - tx0 < 0.6 * (x1 - x0) or not 0.3 * (y1 - y0) <= ty1 - ty0 <= 0.85 * (y1 - y0):
        return None
    gray = cv2.cvtColor(img[y0 + ty0:y0 + ty1, x0 + tx0:x0 + tx1], cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, KNOCK_SIZE, interpolation=cv2.INTER_AREA if gray.shape[1] > KNOCK_SIZE[0] else cv2.INTER_LINEAR)


def knocked_ref():
    if KNOCK["ref"] is None and not KNOCK["bad"]:
        try:
            tpl = cv2.imdecode(np.frombuffer(base64.b64decode(KNOCKED_PIC_DATA), np.uint8), cv2.IMREAD_COLOR)
            KNOCK["ref"] = knocked_text(tpl, cv2.cvtColor(tpl, cv2.COLOR_BGR2HSV), (0, 0, tpl.shape[1], tpl.shape[0]))
        except Exception:
            KNOCK["ref"] = None
        KNOCK["bad"] = KNOCK["ref"] is None
    return KNOCK["ref"]


def knocked_pic(img):
    """Where the KNOCKED label is in this picture of the game window, (x0, y0, x1, y1), or None. Any error: None
    (the macro plays on as if the switch were off)."""
    try:
        ref = knocked_ref()
        if ref is None or img is None or img.ndim != 3:
            return None
        bgr = img[:, :, :3]
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
        plate = (((hue >= 170) | (hue <= 3)) & (sat >= 150) & (val >= 125) & (val <= 215)).astype(np.uint8)
        count, _labels, stats, _centres = cv2.connectedComponentsWithStats(plate, 8)
        best, where = KNOCK_FIT, None
        for i in range(1, count):
            x, y, w, h, area = (int(v) for v in stats[i])
            if not (36 <= w <= 220 and 9 <= h <= 60 and 2.4 <= w / h <= 6.0 and area >= 0.18 * w * h):
                continue
            letters = knocked_text(bgr, hsv, (x, y, x + w, y + h))
            if letters is None:
                continue
            fit = float(cv2.matchTemplate(letters, ref, cv2.TM_CCOEFF_NORMED)[0][0])
            if fit >= best:
                best, where = fit, (x, y, x + w, y + h)
        return where
    except Exception:
        return None


def knocked_look(img, cfg):
    """v39, "Second Wind first when a champion is knocked" (Cards page, off unless switched on): the label's place in
    this look's picture, or None. Looked for at most every KNOCK_EVERY seconds, and never with the switch off."""
    if not cfg.get("revive_first") or mono() - KNOCK["at"] < KNOCK_EVERY:
        return None
    KNOCK["at"] = mono()
    return knocked_pic(img)


def knocked_check_due(brain, seen):
    """v39 (Second Wind first while a champion is knocked, see logic.knocked_line): the cards on the screen are known
    by their pictures, so nothing would be read. When Second Wind is one of them and no knocked champion was read in
    this stage, the window is read once (once per card screen) to look for one. True then."""
    if not (SHARED.get("cfg") or {}).get("revive_first"):
        return False                     # (the switch is off: nothing changes)
    if getattr(brain, "knocked_at", None) is not None or CARDS_MEM.get("knock_checked") == brain.stage_since:
        return False
    if not any("secondwind" in logic.normalize(text) for text, _rect in seen):
        return False
    CARDS_MEM["knock_checked"] = brain.stage_since
    return True


def cards_soon(brain, size):
    """v32: cards_coming, and a first card screen was learned: the time in which card_see looks for known cards
    many times a second."""
    if not cards_coming(brain, size):
        return False
    card_mem_load()
    return bool(CARDS_MEM["cards"] and CARDS_MEM["layouts"])


CARD_REST = (0.92, 0.78)        # where the mouse pointer waits for the cards: right of them, above the Dash / Retreat keys
CARD_PARK = {"key": None}


def card_park(brain, rect):
    """v33 (XinRosa, Dec 7: a card grows when the mouse is on it): once per stage, when its cards are about to come
    and the mouse pointer is where a card will be, the pointer is moved off to the side. The cards then show in
    their normal size, the way their pictures were kept. (The pointer goes back there after every click the macro
    makes, so it stays off the cards.) Nothing is clicked."""
    try:
        key = (id(brain), brain.runs, brain.stage)
        if CARD_PARK["key"] == key:
            return
        CARD_PARK["key"] = key
        pos = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pos))
        fx = (pos.x - rect["left"]) / rect["width"]
        fy = (pos.y - rect["top"]) / rect["height"]
        if 0.10 <= fx <= 0.90 and 0.20 <= fy <= 0.80:
            _mouse_to(rect["left"] + int(CARD_REST[0] * rect["width"]), rect["top"] + int(CARD_REST[1] * rect["height"]))
    except Exception:
        pass


LAST_FULL_READ = [0.0]
FAST_START = {"until": 0.0}     # v32: Auto raid / the queue just went into a raid: the countdown banner is watched quickly
AUTO_VERIFY_TRIES = 3     # v40: the look after part 1 is taken again, twice at most, when it didn't end with auto attack on
AUTO_OFF_USUAL = 0.03     # v40: what the Auto button reads when off (0.01 to 0.04 in every log): stands in for "the
#                           reading before T" after a T pressed without one, so the rule of v34 (set_auto_attack:
#                           a reading between off and on that is clearly bluer than off means it is on) holds there too


def auto_verify_due(sct, rect, brain, actions):
    """v32: on the way in T was pressed without waiting to see it take (so part 1 isn't held up): with part 1
    played, the Auto button is looked at again (T once more if it is still grey). Called after every look of the
    raid macro; does nothing until that moment has come.
    v40: also after a T pressed without having read the button (raid_in), and when the look doesn't end with auto
    attack on (the button couldn't be seen, or it is still off after T), it is taken again ten seconds later,
    AUTO_VERIFY_TRIES times in all. True when the button was looked at."""
    if AUTO_VERIFY["at"] is None or actions or mono() < AUTO_VERIFY["at"]:
        return False
    if not (getattr(brain, "fast_gate", None) or (not AUTO_VERIFY.get("gate") and mono() >= AUTO_VERIFY["at"] + 8.0)):
        return False                    # ("gate": asked for after a lost raid, see auto_verify_after_loss: only in a stage)
    who, AUTO_VERIFY["at"] = AUTO_VERIFY["who"], None
    left = int(AUTO_VERIFY.get("tries") or 1) - 1
    done = set_auto_attack(sct, rect, True, who, was=AUTO_VERIFY.get("blue"))
    if not done and left > 0:
        AUTO_VERIFY.update(at=mono() + 10.0, tries=left)
        log(f"{who}: auto attack isn't confirmed on yet: the Auto button is looked at again in a moment "
            f"({left} more time{'' if left == 1 else 's'})")
    return True


def auto_verify_after_loss(result):
    """v40 (divine's night, Dec 9: one wrong look at the Auto button on the way in, and 30 raids in a row were lost
    on time, 03:05 to 05:38, because a Retry never looks at it). A raid that was just counted as lost: in the next
    one, once its part 1 is played and it waits for area 2 (the same moment as after a way in), the Auto button
    is looked at and T is pressed if auto attack is off. Nothing is done on the results or loading screen."""
    if result in ("lost", "timeout"):
        AUTO_VERIFY.update(at=mono(), who="After a lost raid", blue=AUTO_OFF_USUAL, tries=AUTO_VERIFY_TRIES, gate=True)


AUTO_VERIFY = {"at": None, "who": "", "blue": None, "tries": 1, "gate": False}   # v32: T was pressed on the way in: the Auto button is checked
#                                 after part 1 (blue, v34: what the button read just before that T)
SHOTS_DIR = ROOT / "shots"      # v32 (test builds): if this folder exists, a few screenshots are kept in it (keep_shot)


def banner_lines(img):
    """v32: only the middle of the window's upper part, where "<raid> / Raid - Tier N / Starting in 3" shows before
    a raid's first stage: read on its own it takes a fraction of the time of the whole window. (Not as wide as the
    results window's "Raid Completed" title on the left, so that is never read here.) Rects are window points."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(0.34 * w), int(0.14 * h), int(0.66 * w), int(0.40 * h)
    strip = img[y0:y1, x0:x1]
    up = 2 if h < 900 else 1         # ("Starting in 3" is small print in a 1280x720 window: enlarged first, like the top bar)
    if up > 1:
        strip = cv2.resize(strip, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
    return [(t, (a // up + x0, b // up + y0, c // up + x0, d // up + y0)) for t, (a, b, c, d) in read_lines(strip)]


# v33 (XinRosa's test, Dec 7 15:34: "stage 3 part 1 started waay too early, it caused me to lose"). Since v32 the top
# bar is read many times a second after Next Stage, and the first read that says the next stage's number starts
# part 1. The old stage's bar is still on the screen for a moment after the click (and is cut in half while the
# loading screen wipes in): one misread of its number in that moment (2 read as 3) and part 1 was played into the
# loading screen. Now the next stage's number only counts once the loading screen has been SEEN and is gone again.
# Her stage-change clip: both bands (see loading_now) are 70 and up in a stage, 10 to 17 while it loads.
STAGE_DARK = 30          # both bands darker than this: the loading screen between two stages
# (her test of 16:56: the wait starts when the card is picked, and the loading screen came 3.4 s after that (Next
#  Stage shows 2.5 s after the card): the nets must lie well behind it)
STAGE_WAIT_NET = 7.0     # no loading screen seen this long after the card pick: the bar is believed all the same
STAGE_WAIT_MOST = 10.0   # ...and after this long even when the picture is dark (a stage that is dark itself)
STAGE_WAIT = {"since": None, "dark_at": None, "clear_at": None, "told": None}


def loading_img(img):
    """loading_now on a picture of the window that is already there (no new grab): both bands dark."""
    h, w = img.shape[:2]
    for y0, y1 in ((0.08, 0.22), (0.72, 0.86)):
        band = img[int(y0 * h):int(y1 * h):3, int(0.2 * w):int(0.8 * w):3]
        if band.size == 0 or float(cv2.cvtColor(np.ascontiguousarray(band[..., :3]), cv2.COLOR_BGR2GRAY).mean()) >= STAGE_DARK:
            return False
    return True


def stage_loaded(brain, img):
    """Between Next Stage and stage 2 / 3: None when no such wait is on. False while the next stage's top bar must
    not be believed yet (the old stage is still on the screen, or the loading screen is up). True once the loading
    screen was seen and is gone (or, as a net, STAGE_WAIT_NET seconds went by without one)."""
    since = brain.expect_since
    if brain.expect not in (2, 3) or since is None or brain.stage == brain.expect:
        return None
    now = mono()
    if not 0.0 <= now - since < brain.expect_for:
        return None
    if STAGE_WAIT["since"] != since:
        STAGE_WAIT.update(since=since, dark_at=None, clear_at=None)
    dark = loading_img(img)
    if dark:
        if STAGE_WAIT["dark_at"] is None:
            STAGE_WAIT["dark_at"] = now
        STAGE_WAIT["clear_at"] = None
    elif STAGE_WAIT["dark_at"] is not None and STAGE_WAIT["clear_at"] is None:
        STAGE_WAIT["clear_at"] = now
    if now - since >= STAGE_WAIT_MOST:
        return True
    return not dark and (STAGE_WAIT["dark_at"] is not None or now - since >= STAGE_WAIT_NET)


def stage_wait_told(brain):
    """For the log, once per stage 2 / 3: how the change went (for the next time a start looks too early or late)."""
    since = STAGE_WAIT["since"]
    if since is None or STAGE_WAIT["told"] == since or brain.stage not in (2, 3) or brain.stage_since is None:
        return
    if brain.stage_since < since:
        return
    STAGE_WAIT["told"] = since
    dark_at, clear_at = STAGE_WAIT["dark_at"], STAGE_WAIT["clear_at"]
    if dark_at is None or clear_at is None:
        log(f"(stage {brain.stage}: no loading screen was seen after the card pick; started "
            f"{brain.stage_since - since:.1f}s after it)")
    else:
        log(f"(stage {brain.stage}: the loading screen came {dark_at - since:.1f}s after the card pick and lasted "
            f"{clear_at - dark_at:.1f}s; the stage's bar was read {brain.stage_since - clear_at:.2f}s after it ended, "
            f"part 1's first key {getattr(brain, 'start_shift', 0.0):.1f}s after that)")


def starting_soon(brain):
    """v32: a raid's first stage is about to show: the looks are quick ones (see Brain.waiting_start), also right
    after Auto raid / the queue went into a raid (FAST_START)."""
    now = mono()
    return bool((brain.stage is None and now < FAST_START["until"]) or brain.waiting_start(now))


REF_DIR = SHOTS_DIR / "v38"     # v37: "Save reference pictures" (Customize page, off unless turned on) keeps them here


def shots_dir():
    """Where keep_shot keeps its pictures: shots\\v38 while "Save reference pictures" is on (v37), else the
    "shots" folder of a test build, else None (nothing is kept)."""
    if (SHARED.get("cfg") or {}).get("ref_pics"):
        try:
            REF_DIR.mkdir(parents=True, exist_ok=True)
            return REF_DIR
        except OSError:
            return None
    return SHOTS_DIR if SHOTS_DIR.is_dir() else None


def ref_moments(img, obs, brain, actions):
    """v37, "Save reference pictures": the raid's moments the faster reading (V38) will need pictures of, one each,
    named by raid (keep_shot keeps a name only once): the top bar in every stage and area, the skull at 0 and not,
    and the screen at the moment of each click the macro makes (Next Stage, Retry, Retry Raid?, Results...)."""
    raid = getattr(brain, "raid_kind", None) or "raid"
    hud = obs.hud or {}
    area, enemies = hud.get("area"), hud.get("enemies")
    stage = brain.stage
    if stage and area and not hud.get("enemies_weak"):
        keep_shot(f"{raid}_stage{'_boss' if stage == 'boss' else stage}_area{area[0]}of{area[1]}", img)
    if stage and enemies is not None and not hud.get("enemies_weak"):
        # (v40: 9 and "10 or more" each get a name of their own. "skull_9" used to mean "9 or more", and the one
        #  picture kept under it on XinRosa's PC shows a 5: no shape for the 9 could be cut from it.)
        n = int(enemies)
        keep_shot(f"{raid}_skull_{n}" if n <= 8 else f"{raid}_skull_9_exact" if n == 9 else f"{raid}_skull_10plus", img)
    elif stage and area and enemies is None and hud.get("title"):
        # v40: the bar is up and its area counter was read, but the skull's number couldn't be told: with the Fast
        # reader that is what an 8 or a 9 looks like (their shapes aren't known yet). A few such pictures are kept,
        # so the missing shapes can be cut from them.
        for k in range(1, 7):
            if want_shot(f"{raid}_skull_unread_{k}"):
                keep_shot(f"{raid}_skull_unread_{k}", img)
                break
    for a in actions:
        if a and a[0] == "click" and len(a) > 2 and isinstance(a[2], str):
            keep_shot(f"click_{re.sub(r'[^a-z0-9]+', '_', a[2].lower()).strip('_')}_{raid}", img)


def want_shot(name):
    """True when a picture of this moment would be kept (keep_shot): asked before a screenshot is taken only for it."""
    where = shots_dir()
    return where is not None and not (where / f"{name}.png").exists()


def keep_shot(name, img):
    """Keep one screenshot of this moment (<name>.png) for cutting the button pictures out of: in test builds (the
    "shots" folder exists) and, since v37, while "Save reference pictures" is on (shots\\v38). Only the game
    window, only at the macro's size, one picture of each moment (kept once). Never sent anywhere."""
    try:
        where = shots_dir()
        if img is None or where is None or (img.shape[1], img.shape[0]) != FIXED_SIZE:
            return
        path = where / f"{name}.png"
        if path.exists():
            return
        cv2.imwrite(str(path), img)
        log(f"(reference picture kept: {where.relative_to(ROOT)}\\{name}.png)")
    except Exception:
        pass


def wins_boxes(img, rect):
    """The row of small boxes right of "Wins left N/15" on the results window (one per win; orange = still there):
    how many are orange, 0 to 15. None when there is nothing to look at."""
    x0, y0, x1, y1 = (int(v) for v in rect)
    H, W = img.shape[:2]
    h = max(8, y1 - y0)
    # (from the START of the words: the reading often takes the boxes into the same line as the words, and then
    #  nothing is left to the right of it: that is how the first try counted 0 on the real screen)
    bx0, bx1, by0, by1 = min(W, max(0, x0)), min(W, x1 + 15 * h), max(0, y0 - h // 4), min(H, y1 + h // 4)
    if bx1 - bx0 < 2 * h or by1 <= by0:
        return None
    hsv = cv2.cvtColor(img[by0:by1, bx0:bx1], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (7, 90, 120), (27, 255, 255)) > 0
    cols = mask.sum(axis=0) >= max(3, 0.18 * h)
    runs, start = [], None
    for x, on in enumerate(list(cols) + [False]):
        if on and start is None:
            start = x
        elif not on and start is not None:
            runs.append((start, x - start))
            start = None
    runs = [r for r in runs if r[1] >= max(3, 0.15 * h)]
    if not runs:
        return 0
    # the boxes come in a row with small gaps; anything after a wide gap (2 text heights) is not part of it
    kept = [runs[0]]
    for r in runs[1:]:
        if r[0] - (kept[-1][0] + kept[-1][1]) > 2 * h:
            break
        kept.append(r)
    unit = float(np.median([r[1] for r in kept]))          # one box's width (most runs are one box)
    unit = min(unit, 0.9 * h)
    n = sum(max(1, int(round(r[1] / (unit * 1.25)))) if r[1] > 1.6 * unit else 1 for r in kept)
    return min(15, n)


def wins_look(img, lines):
    """A closer look at "Wins left N/15" (top right of the results window), for Brain.count_wins: the row read
    again from a 3x enlargement (its thin 1 gets lost at normal size: 14 was read as 4), and the lit boxes next
    to it counted by their colour. None when the words aren't on the screen."""
    _text, rect = logic.wins_row(lines)
    if rect is None:
        return None
    x0, y0, x1, y1 = (int(v) for v in rect)
    H, W = img.shape[:2]
    h = max(8, y1 - y0)
    close = []
    try:
        crop = img[max(0, y0 - h // 2):min(H, y1 + h // 2), max(0, x0 - h // 2):min(W, x1 + 4 * h)]
        close = exact_lines(cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC))
    except Exception:
        close = []
    try:
        boxes = wins_boxes(img, rect)
    except Exception:
        boxes = None
    return {"lines": close, "boxes": boxes}


TIER_LINE = (212, 228, 724, 284)        # where the raid's line stands on the results window, 1280x720 (her pictures)


def tier_look(img, lines):
    """v40, for Brain.on_results (obs.tier): the raid's line on the results window ("Curse City (Tier 13)") read by
    the Standard reader, as text lines. Windows' reader gives that line as "Curse" and "13)", never "(Tier", so the
    tier in the Discord update came from somewhere else (see logic.on_results). The line is found under the small
    "Raid" label above it; in the macro's window size its known place is used when the label wasn't read.
    None when the Standard reader is the one in use (it has read the line already), when this isn't the results
    window, or when the line's place can't be told."""
    if READER["use"] != "fast" or not logic.results_body(lines):
        return None
    H, W = img.shape[:2]
    box = None
    for text, (x0, y0, x1, y1) in lines:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if logic.normalize(text) == "raid" and cx < 0.4 * W and 0.2 * H < cy < 0.45 * H:
            box = (int(x0 - 0.02 * W), int(cy + 0.006 * H), int(x0 + 0.38 * W), int(cy + 0.086 * H))
            break
    if box is None and (W, H) == FIXED_SIZE:
        box = TIER_LINE
    if box is None:
        return None
    x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(W, box[2]), min(H, box[3])
    try:
        return [(t, (r[0] + x0, r[1] + y0, r[2] + x0, r[3] + y0)) for t, r in exact_lines(img[y0:y1, x0:x1])]
    except Exception:
        return None


def full_speed():
    """Ask Windows to run the macro at full speed. Since v22 the window is Edge's, so the macro itself is a program
    without a window: Windows counts that as background work and, on PCs with performance and efficiency cores,
    puts it on the slow cores and lets its timers run coarse (reading the screen took three times as long, and
    everything waited on it). This opts out of both ("power throttling"). Returns what was switched off: 5 = both,
    1 = the slow running only (older Windows), 0 = Windows said no, None = not possible here."""
    try:
        class Throttling(ctypes.Structure):
            _fields_ = [("Version", ctypes.c_uint32), ("ControlMask", ctypes.c_uint32), ("StateMask", ctypes.c_uint32)]
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.SetProcessInformation.restype = wintypes.BOOL
        me = kernel32.GetCurrentProcess()
        for mask in (0x1 | 0x4, 0x1):       # (EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION, then EXECUTION_SPEED alone)
            state = Throttling(1, mask, 0)  # (in the mask and switched OFF in the state: never throttle)
            if kernel32.SetProcessInformation(me, 4, ctypes.byref(state), ctypes.sizeof(state)):   # 4 = ProcessPowerThrottling
                return mask
        return 0
    except Exception:
        return None


# how long the looks at the screen take (for the log, once per raid: is the PC or the macro the slow part?)
SPEED = {"n": 0, "look": 0.0, "read": 0.0, "max": 0.0, "front": 0, "t0": None, "texts": 0, "cpu": 0.0}


def speed_note():
    """"Speed: ..." for the log, and the count starts again. None before the first look."""
    n = SPEED["n"]
    if not n:
        return None
    every = (time.perf_counter() - SPEED["t0"]) / n if SPEED["t0"] else 0.0
    text = (f"Speed: {n} looks at the screen this raid, {SPEED['look'] / n:.2f}s each (reading the text "
            f"{SPEED['read'] / n:.2f}s, slowest look {SPEED['max']:.2f}s), one look every {every:.2f}s; "
            f"{SPEED['texts'] / n:.0f} pieces of text a look, {SPEED['cpu'] / n:.2f}s of processor time a look"
            + (f"; Roblox had to be brought to the front {SPEED['front']}x" if SPEED["front"] else ""))
    SPEED.update(n=0, look=0.0, read=0.0, max=0.0, front=0, t0=None, texts=0, cpu=0.0)
    return text


def look(sct, runner, brain, cfg, shot=False):
    """One look at the window: reading only, no clicks. Returns the Observation (or None). (v39: when it began and
    ended is kept, so the Fast reader's backup counts only the time the macro was looking: BACKUP_GAP.)"""
    look_begins()
    try:
        return look_inner(sct, runner, brain, cfg, shot)
    finally:
        look_ended()


# v40 (Denn_8's log, Dec 9 22:10-22:23, his first Marines raids on the Fast reader): in every stage the wait for
# area 2 ended after 20 s with "can't see area 2 opening". V40 answered with a patch: in Marines the whole top bar
# was read by the Standard reader on every look. His pictures then showed it was his PC (it draws the game's text
# differently, see bar_weak), not Marines.
# v41 (XinRosa's Marines pictures, Dec 10, 32 of them: every area of every stage, the boss, the skull 0 to 9): on a
# PC like hers the shapes tell Marines' bar as they tell the others': the title, 1/4, 2/4, 3/4, the boss's 1/1 and
# (with the 8 and 9 added) every skull number. One thing they can't: when area 4 opens, a bright blue sparkle of the
# game lies over the left of the area pill in all three of her pictures (the pin and the first 4), and the pieces
# can't be cut apart. The Standard reader read "4/4" on exactly those pictures in her runs. So the patch is gone and
# only this is left: in a raid whose areas open by the counter (Marines: four areas), while a part is waiting for
# an area to open and the bar's shapes give the title but not the area counter, the Standard reader reads the bar
# for that look and its area counter is taken.
# Her clips of the same day (one Marines raid on this build, 60 pictures a second) then showed what the sparkle
# is: a flash of about a tenth of a second at the moment the counter changes, twice more in the next second, and
# the counter is told by its shape on every picture in between. So the next look, a quarter of a second later,
# tells it, and asking the Standard reader at once (as the first build of this did: once in her raid) only costs
# time, seconds on a slow PC. It is asked only when the counter has stayed untold for BAR_TEXT_AFTER seconds of
# such looks: the net for whatever isn't known yet.
BAR_TEXT_RAIDS = ("marines",)
BAR_TEXT_AFTER = 1.0            # the counter untold this long (title told, a part waiting): the Standard reader
BAR_TEXT_EVERY = 0.4            # seconds between two such reads at most
BAR_TEXT = {"told": False, "at": -1e9, "n": 0, "since": None}


def bar_area_due(brain, hud, gate):
    """True when the Standard reader should read the area counter on this look (see above)."""
    if (READER["use"] != "fast" or not gate or BAR_WEAK["off"] or BAR["misses"] >= 3
            or not hud or hud.get("title") is None or hud.get("area") is not None
            or (getattr(brain, "raid_kind", None) not in BAR_TEXT_RAIDS and getattr(brain, "raid_total", None) != 4)):
        BAR_TEXT["since"] = None        # (not on Fast, nothing waited for, the counter is told, or no bar)
        return False
    now = mono()
    if BAR_TEXT["since"] is None:
        BAR_TEXT["since"] = now
    return now - BAR_TEXT["since"] >= BAR_TEXT_AFTER and now - BAR_TEXT["at"] >= BAR_TEXT_EVERY


def bar_area_text(img, hud, hud_lines):
    """The same look with the area counter as the Standard reader reads it: (hud, lines). Unchanged when it reads
    no counter either."""
    BAR_TEXT["at"] = mono()
    try:
        got, _lines = read_hud(img, read=standard_lines, fast=False)
    except Stopped:
        raise
    except Exception:
        return hud, hud_lines
    area = got.get("area") if got else None
    if not area:
        return hud, hud_lines
    BAR_TEXT["n"] += 1
    if not BAR_TEXT["told"]:
        BAR_TEXT["told"] = True
        log(f"(top bar: the area counter couldn't be told by its shape for {BAR_TEXT_AFTER:g} second: the Standard "
            f"reader read it: {area[0]}/{area[1]}. Only such looks are read that way. Send me this line.)")
    return dict(hud, area=area), list(hud_lines) + [(f"{area[0]}/{area[1]}", BAR_PILLS["area"])]


def look_inner(sct, runner, brain, cfg, shot=False):
    hwnd = runner.window()
    if hwnd is None:
        return None, None, None, None
    rect = client_rect(hwnd)
    if rect is None:
        return None, None, None, None
    if (rect["width"], rect["height"]) != FIXED_SIZE and mono() - FIXED["checked"] > 5 and fixed_wanted():
        FIXED["checked"] = mono()        # (v32: a new Roblox window after a rejoin, or it was resized: back to the size)
        if fixed_window(hwnd):
            rect = client_rect(hwnd) or rect
    t_look = time.perf_counter()
    if not is_uncovered(hwnd, rect):
        SPEED["front"] += 1
        if not focus(hwnd):
            return None, None, None, None
    time.sleep(0.02)
    img = grab(sct, rect)
    t_read, cpu0 = time.perf_counter(), time.process_time()
    gate = getattr(brain, "fast_gate", None)
    soon = not gate and starting_soon(brain)
    # v32, Small chest after VICTORY: nothing to read until two pictures show (results_soon): the Results button
    # (clicked the moment it is there) and then the results window (read once, a second after it opened, when its
    # rewards and numbers are filled in; then Retry). The whole window is still read every 1.5 s, as a net.
    after = not gate and not soon and results_soon(brain, (img.shape[1], img.shape[0]))
    window_up = None
    if after:
        window_up = pic_there(img, "return")
        if window_up is None:
            PICS["since"] = None
        elif PICS["since"] is None:
            PICS["since"] = mono()
    else:
        PICS["since"] = None
    # v40: a lost raid's results window, known by its two buttons' colours (lost_window). Not while a won raid's
    # window is waited for (`after`: that one has its own pictures).
    lost = None if after else lost_window(img)
    if lost is None:
        LOST_WIN["since"] = None
    elif LOST_WIN["since"] is None:
        LOST_WIN["since"] = mono()
    # v32, list picks: while a stage's last area is fought, known cards are looked for by their pictures; the
    # whole window is read once a second in that time (a card that isn't known yet is read then, as before)
    loaded = stage_loaded(brain, img)    # (v33: None, or whether the next stage's bar can be believed yet)
    if not gate and not soon and not after and cards_coming(brain, (img.shape[1], img.shape[0])):
        card_park(brain, rect)           # (v33: the mouse pointer off the cards' places before they come)
    cards = not gate and not soon and not after and cards_soon(brain, (img.shape[1], img.shape[0]))
    cards_hit, seen = False, None
    full = not ((gate or soon or after) and mono() - LAST_FULL_READ[0] < (2.5 if soon else 1.5))
    backup = False
    if cards:
        # (her test, Dec 7 05:27: with the whole window read every second, two thirds of the time went into
        #  reading and known cards were picked a second late. Now: the cards are looked for first, always. The
        #  whole window is read only when the stage is over and its cards aren't known (the red Leave Run button
        #  is up: every 0.4 s then, so a new card is read as quickly as before), or every 2.5 s as a net.)
        seen = card_see(img)
        over = seen is None and pic_there(img, "leave") is not None
        full = seen is None and mono() - LAST_FULL_READ[0] >= (0.4 if over else 2.5)
        if seen is not None and knocked_check_due(brain, seen):
            seen, full = None, True       # (v39: Second Wind is offered: one read, is a champion knocked?)
    if after and window_up is not None:
        # (the results window: its text (title, wins left, raid and tier, the buttons) is there from the start, so
        #  it is read while the rewards and numbers fill in: see below. Again every 0.3 s while it stays up.)
        full = mono() - PICS["since"] >= 0.3 and mono() - LAST_FULL_READ[0] >= 0.3
    if lost is not None and not full:
        # (v40: the quick looks, a path part waiting for its area or the cards looked for by their pictures, read
        #  the whole window only now and then. A lost raid's window is read a second after it came up, when its
        #  numbers are filled in, and every second in its first 20 s; after that as often as those looks do.)
        up = mono() - LOST_WIN["since"]
        full = LOST_FILL <= up <= 20.0 and mono() - LAST_FULL_READ[0] >= 1.0
    if not full:
        lines = []   # (Speedrun, waiting for the area counter: only the top bar, read quickly; the whole screen
                     #  is still read every 1.5s so a results / defeat screen is never missed)
        if soon and brain.expect == 1:
            # v32: stage 1 is coming (Retry, or Auto raid went in): the countdown banner, read on its own, so part 1
            # starts the moment it shows (XinRosa's video: you can move as soon as "Starting in 3" is up).
            lines = banner_lines(img)
        elif after and window_up is None:
            button = pic_there(img, "results")
            if button is not None:
                lines = [("Results", button)]          # (the brain clicks it, as when it is read: Brain.on_boss)
                if PICS["told"] != brain.victory_at:
                    PICS["told"] = brain.victory_at
                    log(f"(picture: the Results button is there, {mono() - brain.victory_at:.1f}s after VICTORY was read)")
        elif cards:
            if seen:
                lines, cards_hit = seen, True
                if CARDS_MEM["told"] != brain.stage_since:
                    CARDS_MEM["told"] = brain.stage_since
                    log("(picture: the cards on the screen are known ones: picked without reading)")
    else:
        backup = reader_backup_due(brain)        # (v38: the Standard reader's turn, as the Fast reader's backup)
        lines = standard_lines(img) if backup else read_lines(img)
        LAST_FULL_READ[0] = mono()
        if lost is not None:
            lines = lost_lines(img, lines, lost)
            if LOST_WIN["told"] != LOST_WIN["since"]:
                LOST_WIN["told"] = LOST_WIN["since"]
                log("(picture: a lost raid's results window is up, known by its red Return and yellow Retry buttons, "
                    f"{mono() - LOST_WIN['since']:.1f}s after it came up)")
        if after:
            pic_audit(img, lines)
        if after and window_up is not None and PICS["since"] is not None:
            # the reading took its time: what is left of the second the window needs to fill in is waited here,
            # then a fresh picture of the (now filled in) window goes on to the key check; Retry follows at once
            title = pic_there(img, "completed")
            by_pic = title is not None and not logic.has_phrase(lines, "raid completed", 0.8)
            if by_pic:
                # (XinRosa's test, Dec 7 05:23: Retry came 3 s after Results, not 1.3: most likely the title wasn't
                #  read on this early read and the brain waited for it. A won raid's title is known by its picture.)
                lines = lines + [("Raid Completed", title)]
            took = mono() - PICS["since"]
            left = RESULTS_FILL - took
            if left > 0:
                pause(left)
            fresh = grab(sct, rect)
            if pic_there(fresh, "return") is not None:
                img = fresh
            if PICS.get("told_win") != PICS["since"]:
                PICS["told_win"] = PICS["since"]
                log(f"(picture: the results window was read {took:.1f}s after it came up"
                    + (", its title known by its picture" if by_pic else "")
                    + f"; {len(lines)} pieces of text; going on {mono() - PICS['since']:.1f}s after it came up)")
    PICS["live"] = bool(after or cards)       # (for the main loop: these looks follow each other without a pause)
    if (after or cards) and not full:
        hud, hud_lines = logic.parse_hud([]), []      # (the top bar isn't needed for this: nothing is read at all)
        if cards_hit:
            hud["cards_pic"] = True                   # (the brain: these cards have landed, no waiting for them)
    elif loaded is False and not full:
        hud, hud_lines = logic.parse_hud([]), []      # (v33: the old stage / the loading screen: no bar to believe)
    elif backup:
        hud, hud_lines = read_hud(img, read=standard_lines, fast=False)
    else:
        hud, hud_lines = read_hud(img)
        if bar_area_due(brain, hud, gate):            # (v41: Marines' area counter under the sparkle)
            hud, hud_lines = bar_area_text(img, hud, hud_lines)
    if loaded is not None:
        hud["loaded"] = loaded
    if after and window_up is not None and PICS["since"] is not None:
        hud["results_since"] = PICS["since"]      # (when the results window came up: the brain's 1 s starts there)
    elif lost is not None and full:
        hud["results_since"] = LOST_WIN["since"]  # (v40: the same for a lost raid's window)
    h, w = img.shape[:2]
    down = knocked_look(img, cfg)             # (v39: the KNOCKED label, by its picture; only with the switch on)
    if down is not None:
        hud["knocked"] = down
    obs = logic.Observation(lines, hud, (w, h), mono(),
                            green=lambda: find_green(img), yellow=lambda: find_yellow(img),
                            red=lambda: red_share(img), wins=lambda: wins_look(img, lines),
                            tier=lambda: tier_look(img, lines))
    if full:                 # (the quick top-bar-only looks aren't counted: they'd make the average look better)
        t_end = time.perf_counter()
        if SPEED["t0"] is None:
            SPEED["t0"] = t_look
        SPEED["n"] += 1
        SPEED["look"] += t_end - t_look
        SPEED["read"] += t_end - t_read
        SPEED["max"] = max(SPEED["max"], t_end - t_look)
        SPEED["texts"] += len(lines) + len(hud_lines or [])
        SPEED["cpu"] += time.process_time() - cpu0
        if READER["use"] == "standard":
            reader_pick(t_end - t_read)           # (v38: a PC that is slow at this is switched to the Fast reader)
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

    if CRASH["file"] is None:
        crash_watch()         # (v37: errors and hard crashes into the log; see there)
    prepare_console()
    upgraded = farm_mode_upgrade(load_user_config() or {})
    if upgraded:
        save_user_config(upgraded)
    renamed = builtin_names_upgrade(load_user_config() or {})
    if renamed:
        save_user_config(renamed)
    had_path = (load_user_config() or {}).get("path")
    unpathed = removed_path_upgrade(load_user_config() or {})
    if unpathed:
        save_user_config(unpathed)
        if "path" in unpathed:
            log(f"V39: the Curse City path \"{REMOVED_PATHS.get(had_path, had_path)}\" was removed. You had it picked: "
                "you are on Default now, which is a new path in V39. (Your own paths are still there.)")
    autoed = rejoin_auto_upgrade(load_user_config() or {})
    if autoed:
        save_user_config(autoed)
    was_fast = bool((load_user_config() or {}).get("fast_cards"))
    unfast = fast_cards_upgrade(load_user_config() or {})
    if unfast:
        save_user_config(unfast)
        if was_fast:
            log("V33: Fast Cards Pick was switched off once for everyone (cards are picked from your list). You can "
                "tick it again on Raids & Paths; it is never used in Marines.")
    ungeto = geto_switch_upgrade(load_user_config() or {})
    if ungeto:
        save_user_config(ungeto)
        if ungeto.get("gem_geto") is False:
            log("V34: the Queue page's switch \"In a Gem farm step, go to Geto every time he is back\" was switched "
                "off: your queue has no Geto step. From now on it follows your steps (on when you add a Geto step).")
    threading.Thread(target=exe_refresh, daemon=True, name="exe-icon").start()
    cfg = logic.merged_config(load_user_config())
    if load_user_config() is None:
        CONFIG_FILE.write_text('{\n  "walk_scale": 1.0\n}\n', encoding="utf-8")  # only YOUR settings; the rest is built in
    brain = logic.Brain(cfg)
    brain.stay_fn = stay_choice          # (v28: "Stay and Retry" when the hour's wins are used: F4 / F7 only)
    runner = Runner()
    runner.cfg = cfg
    stats = load_stats()
    SHARED.update(brain=brain, cfg=cfg, stats=stats)
    if renamed:
        kept = [n for n in (renamed.get("my_paths") or {}) if n.endswith("- my copy") or " - my copy " in n]
        log("Paths: one of your own paths had the name of a built-in path"
            + (f": it is kept as {', '.join(repr(n) for n in kept)}" if kept else
               ": it was the same as the built-in one, so the built-in one is used"))
    if upgraded.get("farm_mode"):
        log(f"F6's farm is now Camp points: your camp spots became the set '{upgraded['camp_set']}' "
            "(the 3 camps / rooftop choices are gone; Camp points does the same)")

    if args.look:
        PROMPT_ON = False
        print("Loading OCR...")
        ocr_engine()
        with mss.MSS() as sct:
            look_command(sct, runner, brain, cfg)
        return

    say(*help_lines())
    fast = full_speed()
    log(f"Speed: this PC has {os.cpu_count()} processor threads; "
        + ("Windows was asked to run the macro at full speed (not as background work)." if fast else
           "Windows wouldn't take the request for full speed: it may run the macro as background work."))
    log("Loading OCR (the first start takes a moment)...")
    ocr_load_watched()
    threading.Thread(target=fast_prepare, daemon=True, name="fast-prepare").start()    # (v38: the Fast reader)
    log("Macro is OFF. Start a raid, then press F7 (or type on).")
    for name, state, text in startup_checks():
        if state in ("warn", "bad"):
            log(f"{'!! ' if state == 'bad' else ''}Startup check: {name}: {text}")
        elif name == "Update":
            log(f"Update check: {text}")
    SHARED["ready"] = True
    set_title()
    threading.Thread(target=watch_f7, daemon=True, name="F7").start()
    threading.Thread(target=autoclicker, daemon=True, name="autoclick").start()
    threading.Thread(target=discord_loop, daemon=True, name="discord").start()
    threading.Thread(target=discord_gateway, daemon=True, name="discord-panel").start()
    threading.Thread(target=typing_thread, daemon=True, name="typing").start()

    def switch(on):
        global ENABLED
        ENABLED = on
        STOP.clear()
        if on:
            webhook_on()
            brain.raid_seen = None
            brain.reset_run()
            brain.run_started = None
            brain.last_results_at = None  # (time spent OFF isn't part of raids per hour)
            brain.known_at = None
            mine = foreground_roblox()
            start_window(mine or find_roblox_window())      # (v32: the one window size; v43: side by side)
            if mine:
                runner.hwnd = mine  # the Roblox window you were in when you pressed F7
                log("Macro is ON, working in the Roblox window you were in. It takes over the keyboard and mouse: "
                    "leave the PC alone. F7 turns it off.")
            else:
                runner.hwnd = None
                count = len(find_roblox_windows())
                log("Macro is ON. It takes over the keyboard and mouse: leave the PC alone. F7 turns it off.")
                if count > 1:
                    log(f"!! {count} Roblox windows are open and none was in front: using the first one it found. "
                        "Click the raid window and press F7 instead, so it knows which one.")
        else:
            webhook_off()
            ENTERED.update(raid=None, tier=None)
            brain.raid_entered = None           # (the macro is off: the next raid may be one you start yourself)
            brain.entered_at = None
            AUTO_VERIFY["at"], FAST_START["until"] = None, 0.0
            PICS.update(live=False, since=None)
            log("Macro is OFF.")
        set_title()

    farm = {"net": 0.0, "rounds": 0, "told": 0.0, "eye": None, "pxps": 0.0, "bad": 0, "off_px": 0.0,
            "home": None, "ci": 0, "fast": []}
    SHARED["farm"] = farm               # (the queue reads its kill count)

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
        was_afk = afk_mode()
        if not on:
            PILL_BASE["pink"] = None     # (the street's "In combat" calibration is only for that view)
            street_mode(False)           # (End / the queue were on the street farm: back to the mode picked for F6)
        else:
            REJOIN["joined_at"] = mono()   # ("Reconnect every X min" counts from here)
        if on:
            farm["net"], farm["rounds"], farm["eye"] = 0.0, 0, None
            farm["home"], farm["ci"], farm["fast"] = None, 0, []
            farm.update(hover_ok=True, blind_now=False, blind_fights=0, n=0, done=0, wh_last=0.0, told_n=None, round_camps=0, resets=0,
                        round_t=mono(), start_t=mono(), round_gems=None,
                        prog_t=None, last_i=None, pill_ok=None, ban={}, bars_ever=False, label_ok=None,
                        label_tries=0, glow_ok=None, glow_miss=0)
            gems_reset()
            mine = foreground_roblox()
            start_window(mine or find_roblox_window())      # (v32: the one window size; v43: side by side)
            runner.hwnd = mine or None
            mode = cfg.get("farm_mode", "sway")
            if mode == "points" and len(camp_points()) < 2:
                FARMING = False
                log("!! Camp points: no points are set yet. Gem Farm page > Set camp points, then F6.")
                set_title()
                return
            if mode == "afk":
                farm.update(afk_check=mono(), afk_look=mono(), afk_jump=mono())
                if MOVED.get("keep"):            # (v45: the queue's trip back to the boss: what was usual is kept)
                    MOVED["keep"] = False
                    moved_window()
                else:
                    moved_reset()
                log("Ant Invasion farm is ON: standing at the boss with auto attack on (your champions fight what "
                    "comes in range). F6 turns it off.")
                set_title()
                return
            if mode in ("camps3", "camps4", "points"):
                n = len(camp_points()) if mode == "points" else 4 if mode == "camps4" else 3
                log(f"{farm_name()} is ON ({n} camps): clicking the next live camp as soon as one is done. "
                    + ("Keep the camera as it was when you set the camp spots. " if mode != "camps4" else
                       "Stay on the roof, camera all the way out. ") + "F6 turns it off.")
                if mode != "points" and not (load_user_config() or {}).get("camps"):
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
            if GEMS["start"] is not None and GEMS["last"] is not None and GEMS["last_t"] > GEMS["start_t"]:
                mins = (GEMS["last_t"] - GEMS["start_t"]) / 60
                gained = GEMS["last"] - GEMS["start"]
                log(f"💎 Gems this farm: +{gained:,} in {mins:.0f}m (about {gained * 60 / max(mins, 0.1):,.0f}/h)")
            if was_afk:
                log(f"Ant Invasion farm is OFF after {(mono() - farm.get('start_t', mono())) / 60:.0f} minutes.")
            elif cfg.get("farm_mode", "sway") in ("camps3", "camps4", "points"):
                log(f"{farm_name()} is OFF after {farm.get('n', 0)} camps.")
            else:
                log(f"Farm sway is OFF after {farm['rounds']} rounds.")
        set_title()

    def rejoin_on():
        return bool(cfg.get("rejoin_on")) and bool(cfg.get("rejoin_link"))

    def rejoin_check(hwnd, sct_=None, rect=None):
        """While the raid bot / gem farm runs: Roblox closed for 20s, or its Disconnected box up (looked for every
        15s): rejoin. True if it rejoined (or tried): the caller starts its round again."""
        if not rejoin_on():
            return False
        now = mono()
        if hwnd is None:
            REJOIN["missing_since"] = REJOIN["missing_since"] or now
            if now - REJOIN["missing_since"] > 20:
                rejoin_now("Roblox closed")
                return True
            return False
        REJOIN["missing_since"] = None
        if rect is None or now - REJOIN["last_check"] < 15:
            return False
        REJOIN["last_check"] = now
        if sct_ is None:
            with mss.MSS() as s7:
                why = screen_disconnect(s7, rect)
        else:
            why = screen_disconnect(sct_, rect)
        if why:
            rejoin_now(why, hwnd)
            return True
        return False

    def planned_reconnect_due():
        """"Reconnect every X min" (Tune): Roblox uses more memory the longer it runs; a fresh join now and then.
        Gem farm only for now (it goes back to the spot by itself; the raid bot can't start raids by itself yet)."""
        every = float(cfg.get("rejoin_every_min", 0) or 0)
        if every <= 0 or not rejoin_on() or not FARMING or cfg.get("farm_mode") not in ("camps3", "afk"):
            return False
        REJOIN.setdefault("joined_at", mono())
        return mono() - REJOIN["joined_at"] > every * 60

    def rejoin_now(reason, hwnd=None, planned=False, raid=False, depth=0, queue=False):
        """(F4 / F7 / F6 / End stop it all while it runs: see REJOINING.)"""
        outer = REJOINING["on"]
        REJOINING["on"] = True
        try:
            rejoin_steps(reason, hwnd, planned, raid, depth, queue)
        finally:
            REJOINING["on"] = outer

    def rejoin_steps(reason, hwnd=None, planned=False, raid=False, depth=0, queue=False):
        """Wait the time you set, close that Roblox, open your server again (3 tries), then carry on: the gem farm
        does the trip and farms; the raid bot waits for a raid (or, if you chose it, the gem farm instead)."""
        wait = 3.0 if planned else max(5.0, float(cfg.get("rejoin_wait", 120) or 120))
        uri = rejoin_uri(cfg.get("rejoin_link", ""))
        was_raid = ENABLED or raid      # (raid: disconnected during F4's way into a raid)
        if planned:
            log(f"Planned reconnect ({reason}): rejoining your server now")
        else:
            log(f"!! Disconnected ({reason}): rejoining in {wait:.0f}s (F7 / F6 cancels)")
            rejoin_webhook(cfg, "Disconnected", f"{reason}\nRejoining in {wait:.0f}s", 0xFF6B6B, hwnd)
        if not uri:
            log("!! Rejoin: the server link in Tune isn't one I can open: rejoin it yourself")
            (switch if was_raid else farm_switch)(False)
            return
        new = None
        place = window_place(hwnd or find_roblox_window()) or REJOIN.get("place")
        if place:
            REJOIN["place"] = place          # (where your Roblox window was: the new one goes there too)
        attempt = 0
        while True:                      # it never gives up: 3 quick tries, then every 2, 4, 6... 10 minutes
            attempt += 1
            HEALTH["rejoin_tries"] += 1
            pause(wait if attempt == 1 else 30.0 if attempt <= 3 else min(600.0, 120.0 * (attempt - 3)))
            old = find_roblox_window()
            if old:
                kill_roblox(old)
                pause(4.0)
            way = rejoin_way(cfg, attempt)       # (v40: Automatic = the Roblox app, then your browser)
            used = {"way": way}
            log(f"Rejoin: opening your server {REJOIN_VIA.get(way, '')} (try {attempt})")
            try:
                rejoin_open(cfg, way)
            except (OSError, ValueError) as exc:
                log(f"!! Rejoin: couldn't open Roblox: {exc}")
            else:
                def via_app():
                    log(f"Rejoin: Roblox hasn't opened {REJOIN_APP_AFTER:g}s after the link (the browser may be "
                        "holding it back): asking the Roblox app directly")
                    os.startfile(uri)
                    used["way"] = "app"

                def via_browser():
                    log(f"Rejoin: Roblox hasn't opened {REJOIN_APP_AFTER:g}s after the Roblox app was asked: "
                        "opening your server through your browser")
                    rejoin_open(cfg, "browser")
                    used["way"] = "browser"

                def not_signed_in(window):
                    log("Rejoin: the Roblox app shows its sign-in page (it isn't signed in): closing it and "
                        "opening your server through your browser")
                    rejoin_worked(cfg, "browser")      # (v40: remembered right here, see rejoin_worked)
                    kill_roblox(window)
                    pause(4.0)
                    rejoin_open(cfg, "browser")
                    used["way"] = "browser"

                new = rejoin_wait_game(place, fallback={"browser": via_app, "app": via_browser}.get(way),
                                       signin=not_signed_in if way == "app" else None)
            if new:
                rejoin_worked(cfg, used["way"])
                break
            if attempt == 3:
                log("!! Rejoin: 3 tries didn't get back in (Roblox or the internet may be down). It keeps trying, "
                    "with longer waits in between. F7 stops it.")
                rejoin_webhook(cfg, "Still trying to rejoin", "3 tries didn't get back in. The macro keeps trying "
                               "every few minutes.", 0xFFB020, find_roblox_window())
            if not cfg.get("rejoin_forever", True) and attempt >= 3:
                break
        REJOIN.update(missing_since=None, last_check=mono(), joined_at=mono())
        if not new:
            log("!! Rejoin: couldn't get back in after 3 tries: stopping")
            rejoin_webhook(cfg, "Could not rejoin", "Tried 3 times. The macro is off.", 0xFF6B6B,
                           find_roblox_window())
            (switch if was_raid else farm_switch)(False)
            return
        log("Rejoined" + (f" (try {attempt})" if attempt > 1 else ""))
        HEALTH["rejoins"] += 1
        runner.hwnd = new
        side_now(new, "rejoin")          # (v43: the new Roblox window next to the macro's again, if switched on)
        focus(new)
        rect = client_rect(new)
        if queue:
            REJOIN["last_ok"] = True
            # (v28: stopped while it was rejoining: it said "the queue carries on" although nothing did)
            log("Rejoined: the queue carries on" if QUEUE["on"] and not QUEUE["stop"] else
                "Rejoined (the queue was stopped meanwhile: the macro is off)")
            return
        then = "same" if QUEUE["on"] else cfg.get("rejoin_then", "same")
        # (a farm End / the queue set up goes back to its spot by itself; so does "then the gem farm" after a raid)
        street = STREET["prev"] is not None or cfg.get("farm_mode") == "camps3" or (was_raid and then == "farm")
        if was_raid and then != "farm":
            # back into a raid by itself (like F4): Curse City on your tier, T, then the raid bot carries on
            raid, tier, raid_name = played_raid(brain) or raid_choice(cfg)   # (v28: the one it was playing)
            rejoin_webhook(cfg, "Rejoined", f"Back in. Going into {raid_name} Tier {tier}.", 0x7EE081, new)
            log(f"Rejoined: going into {raid_name} Tier {tier} (like F4)")
            ok = enter_raid(new, rect, raid, tier, others=raid_fallbacks(raid, cfg)) if rect else False
            brain.reset_run()
            brain.run_started = None
            brain.known_at = None
            if ok and not ENABLED:
                switch(True)
            if not ok:
                now_rect = client_rect(find_roblox_window() or new) or rect
                why = None
                if now_rect:
                    with mss.MSS() as s8:
                        why = screen_disconnect(s8, now_rect)
                if why and depth < 2:
                    log("!! Rejoin: disconnected again on the way into the raid: rejoining again")
                    rejoin_now(why, new, raid=True, depth=depth + 1)
                    return
                log("!! Rejoin: couldn't get into a raid: the raid macro is off")
                rejoin_webhook(cfg, "Could not enter a raid", "Rejoined, but getting into the raid failed. "
                               "The macro is off.", 0xFF6B6B, find_roblox_window())
                switch(False)
            return
        if not street:
            log("Rejoined: a gem farm started with F6 (Gem farm here) can't go back by itself (the Auto gem farm "
                "and the queue's do): farm off")
            rejoin_webhook(cfg, "Rejoined", "Back in. Gem farm off (only the Auto gem farm and the queue's gem "
                           "farm go back by themselves).", 0xFFB020, new)
            (switch if was_raid else farm_switch)(False)
            return
        if was_raid:
            switch(False)
        rejoin_webhook(cfg, "Rejoined", "Back in. Going to the gem spot, then farming.", 0x7EE081, new)
        ok = gem_trip(new, rect, in_champion=True) if rect else False    # (a rejoin spawns you in Champion City)
        if not ok:
            log("!! Rejoin: couldn't get to the gem spot: farm off")
            farm_switch(False)
            return
        if not FARMING:
            farm_switch(True)
        farm.update(ci=0, last_i=None, prog_t=None)

    def stuck_watch():
        """A webhook if the raid bot / gem farm runs but nothing happens (no camp done, no raid finished) for 10
        minutes: so you know, even away from the PC. Once per stuck spell."""
        last_key, last_t, told = None, mono(), False
        while True:
            time.sleep(20)
            try:
                if not (ENABLED or FARMING) or getattr(brain, "stay_until", None) is not None:
                    # (v28, Stay and Retry: waiting on the results screen for the hour's wins is not being stuck)
                    last_key, last_t, told = None, mono(), False
                    continue
                afk = FARMING and afk_mode()     # (the Ant Invasion farm has no camps to count: its gems going up)
                key = (bool(ENABLED), brain.runs, farm.get("n", 0), farm.get("resets", 0),
                       GEMS.get("last") if afk else None)
                if key != last_key:
                    last_key, last_t, told = key, mono(), False
                    continue
                mins = float(cfg.get("stuck_minutes", 10) or 10)
                if not told and mono() - last_t > mins * 60:
                    told = True
                    what = "raid finished" if ENABLED else "gems gained" if afk else "camp done"
                    log(f"!! Nothing happened for {mins:.0f} min (no {what}): stuck or disconnected?")
                    rejoin_webhook(cfg, "Macro stuck?", f"No {what} for {mins:.0f} minutes. Check Roblox "
                                   "(disconnected?) and the log.", 0xFF6B6B, find_roblox_window())
                # the stuck watchdog (Rejoin page): still nothing after its time -> rejoin your server, which also
                # takes the bot back into a raid / to the gem spot. Needs Auto rejoin on; the queue has its own way.
                dog = float(cfg.get("watchdog_min", 15) or 0)
                street = afk or (cfg.get("farm_mode") == "camps3" and PILL_BASE.get("pink") is not None)
                if (dog > 0 and mono() - last_t > max(dog, mins) * 60 and rejoin_on() and not QUEUE["on"]
                        and not REJOINING["on"] and not REJOIN.get("pending") and (ENABLED or street)):
                    # (only where a rejoin can bring the bot back by itself: the raid bot, and the street gem farm
                    # started by its key. A farm at your own spot is never touched.)
                    what = "raid finished" if ENABLED else "gems gained" if afk else "camp done"
                    log(f"!! Watchdog: no {what} for {max(dog, mins):.0f} min: rejoining your server to get unstuck")
                    HEALTH["watchdog"] += 1
                    last_key, last_t, told = None, mono(), False
                    REJOIN["pending"] = {"watchdog": f"stuck: no {what} for {max(dog, mins):.0f} min"}
            except Exception as exc:
                log(f"(stuck check: {exc})")

    threading.Thread(target=stuck_watch, daemon=True, name="stuck").start()

    def trip_or_rejoin(hwnd, rect):
        """The trip back to the gem spot (reset / something's off). If Roblox is disconnected (its box is up) or the
        trip fails 3 times (e.g. the game's buttons are gone: a disconnect), and auto rejoin is on: rejoin your
        server instead (it goes back to the spot by itself). Else the farm stops."""
        try:
            trip_or_rejoin_inner(hwnd, rect)
        finally:
            GEMS["up_t"] = mono()      # (the trip took a while with no gems: count from now)

    def trip_or_rejoin_inner(hwnd, rect):
        if rejoin_on():
            with mss.MSS() as s9:
                why = screen_disconnect(s9, rect)
            if why:
                rejoin_now(why, hwnd)
                return
        if gem_trip(hwnd, rect, who=farm_name()):
            farm.update(ci=0, last_i=None, prog_t=None, pill_ok=None, label_ok=None, label_tries=0, glow_ok=None,
                        glow_miss=0, ban={})      # (a new view: what can be read in it is learnt again)
            return
        if rejoin_on():
            rejoin_now("the trip back to the gem spot failed (disconnected?)", hwnd)
            return
        log(f"!! {farm_name()}: the reset trip didn't work 3 times: the camp farm stops here "
            "(turn on Auto rejoin in Tune and it rejoins instead)")
        FARM_PRESSED.set()       # (turns the farm off, like F6)

    def afk_cycle():
        """The Ant Invasion farm: stand at the boss with auto attack on. It mostly just looks; now and then: the gem
        count, the game's AFK screen clicked away, auto attack switched back on if it went off, and a jump (see
        below). You can't die or be sent back there; if the game restarts, the rejoin / stuck alerts take over."""
        hwnd = runner.window()
        if hwnd is None:
            if rejoin_check(None):
                return
            if mono() - farm["told"] > 30:
                farm["told"] = mono()
                log("!! Can't see the Roblox window (closed or minimized)")
            time.sleep(1)
            return
        check_stop()
        rect = client_rect(hwnd)
        if rect is None:
            time.sleep(1)
            return
        if rejoin_check(hwnd, rect=rect):
            return
        if planned_reconnect_due():
            rejoin_now(f"every {float(cfg.get('rejoin_every_min', 0)):g} min", hwnd, planned=True)
            return
        now = mono()
        moved = None
        with mss.MSS() as s5:
            gems_tick(s5, rect)
            moved = moved_tick(now)              # (v45: still at the boss? told by the gems coming in)
            if now - farm.get("afk_check", 0.0) > 30.0:
                farm["afk_check"] = now
                spot_afk = afk_screen_spot(s5, rect)
                if spot_afk is not None:
                    log(f"{farm_name()}: the AFK MODE screen came up, clicking it away")
                    focus(hwnd)
                    quick_click(*spot_afk)
                    pause(1.0)
                    return
            if now - farm.get("afk_look", 0.0) > 60.0:
                farm["afk_look"] = now
                on, _blue = auto_attack_on(s5, rect)
                if on is False and focus(hwnd):
                    set_auto_attack(s5, rect, True, farm_name())
            # the jump, so Roblox doesn't kick you for 20 minutes without a key press: after every 9 minutes of
            # standing. Raids and Geto trips in between are input enough, and they start this count again.
            if now - farm.get("afk_jump", now) > AFK_JUMP:
                farm["afk_jump"] = now
                if focus(hwnd):
                    log(f"{farm_name()}: a jump (so Roblox doesn't see you as away)")
                    tap_key("space")
        if moved is not None:
            moved_said(moved, hwnd, rect)
            if moved == "trip":
                return
        every = farm_post_every(cfg)             # (v45: also with "Every N raids" picked: every 30 minutes then)
        if not farm.get("wh_last"):
            farm["wh_last"] = mono()
        elif mono() - farm["wh_last"] >= every:
            farm["wh_last"] = mono()
            farm_webhook(cfg, hwnd, farm, "Gem farm \u00b7 Ant Invasion")
        pause(1.0)

    def moved_said(what, hwnd, rect):
        """v45: what moved_tick found, said in the log and in Discord; "trip": back to the boss (the queue's gem
        step does that trip itself, it has the keyboard and mouse there)."""
        rate, base = MOVED.get("rate") or 0.0, MOVED.get("base") or 0.0
        if what == "back":
            log(f"{farm_name()}: back at the boss, the gems come in as before ({rate:,.0f} an hour)")
            return
        if what == "settled":
            log(f"{farm_name()}: the gems still come in slower than before after going back to the boss "
                f"{MOVED_TRIES} times ({rate:,.0f} an hour): this is taken as the normal rate from here")
            return
        if what != "trip":
            return
        if gem_spot() != "ant_boss" and not QUEUE["on"]:
            return                               # (another farm is picked on the Gem Farm page now: no trip from here)
        log(f"!! {farm_name()}: the gems come in much slower than before ({rate:,.0f} an hour now, about "
            f"{base:,.0f} before). It looks like you were moved away from the boss (a game update does that): "
            "going back to the boss")
        try:
            rejoin_webhook(cfg, "Gem farm: moved away from the boss?",
                           f"Gems come in at {rate:,.0f} an hour now, about {base:,.0f} before.\n"
                           "Going back to the boss.", 0xFFB84D, hwnd)
        except Exception as exc:
            log(f"!! Webhook (gem farm): {type(exc).__name__}: {exc}")
        if QUEUE["on"]:
            MOVED["due"] = True
            return
        trip_or_rejoin(hwnd, rect)
        farm.update(afk_check=mono(), afk_look=mono(), afk_jump=mono())
        moved_window()

    def camps_cycle():
        """One camp: click it, then the moment the units dash back to the roof (the camp is dead) go on to the next
        one. If they never come back (camp not there), it moves on after camp_max seconds."""
        hwnd = runner.window()
        if hwnd is None:
            if rejoin_check(None):
                return
            if mono() - farm["told"] > 30:
                farm["told"] = mono()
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
        if rejoin_check(hwnd, rect=rect):
            return
        if ROOF["until"] and mono() >= ROOF["until"] and not QUEUE["on"] and STREET["prev"] is not None:
            # the rooftop's 30 minutes are up (End): the trip again (the street first, if that is the farm picked)
            ROOF["until"] = None
            log(f"{farm_name()}: {ROOF_MINUTES} minutes on the rooftop: the trip again")
            farm_webhook(cfg, hwnd, farm, f"Gem farm · {farm['round_camps'] * 4} kills · rooftop 30 minutes")
            trip_or_rejoin(hwnd, rect)
            farm.update(round_camps=0, round_t=mono(), round_gems=GEMS["last"], ci=0)
            return
        if planned_reconnect_due():
            # (a safe moment: between camps; let this fight end first, like before a reset)
            t_w = mono()
            with mss.MSS() as s8:
                while mono() - t_w < 15.0:
                    f_now, l_now = combat_strip(s8, rect)
                    if not f_now or l_now:
                        break
                    pause(0.5)
            rejoin_now(f"every {float(cfg.get('rejoin_every_min', 0)):g} min", hwnd, planned=True)
            return
        # (the two checks below: only the street farm that End / the queue set up (its "In combat" calibration is
        # there). F6 at your own camp spots is left alone: a reset trip would leave your spot and save street spots)
        street_farm = cfg.get("farm_mode") == "camps3" and PILL_BASE.get("pink") is not None
        # (a game window open over the farm, e.g. a click went onto a left button: close it)
        if street_farm and mono() - farm.get("menu_check", 0.0) > 20.0:
            farm["menu_check"] = mono()
            with mss.MSS() as s9:
                if menu_open(s9, rect):
                    log(f"!! {farm_name()}: a game window is open over the farm (Inventory / Store...): closing it")
                    if not close_menu(s9, rect):
                        log(f"!! {farm_name()}: couldn't close it: resetting (Champion City > Curse City > gem spot)")
                        trip_or_rejoin(hwnd, rect)
                    return
        # (no gems for 4 minutes while the street farm runs: something's wrong; reset)
        if (street_farm and GEMS.get("start") is not None and GEMS.get("up_t")
                and mono() - GEMS["up_t"] > 240):
            log(f"!! {farm_name()}: no gems for 4 minutes: something's off, resetting (Champion City > Curse City > "
                "gem spot)")
            GEMS["up_t"] = mono()
            trip_or_rejoin(hwnd, rect)
            return
        # (street: nothing done for 45s = something went wrong (camera moved, a camp spot is off...): reset)
        if (cfg.get("farm_mode") == "camps3" and int(cfg.get("street_reset_kills", 0) or 0) > 0
                and PILL_BASE.get("pink") is not None):
            if farm.get("prog_n") != farm.get("round_camps", 0) or not farm.get("prog_t"):
                farm["prog_n"], farm["prog_t"] = farm.get("round_camps", 0), mono()
            elif mono() - farm["prog_t"] > 45.0:
                log(f"{farm_name()}: no camp done for 45s: something's off, resetting (Champion City > Curse City > "
                    "gem spot)")
                farm["prog_t"] = None
                trip_or_rejoin(hwnd, rect)
                farm.update(ci=0, last_i=None)
                return
        camps = cfg.get("camps") or DEFAULT_CAMPS
        order = [0, 1, 2, 3] if cfg.get("farm_mode") == "camps4" else [0, 1, 3]
        if cfg.get("farm_mode") == "points":     # your own 2 to 6 points (the set in use)
            camps = camp_points()
            order = list(range(len(camps)))
            if len(camps) < 2:
                raise Stopped()
        with mss.MSS() as s4:
            gems_tick(s4, rect)
            # the game's AFK screen can come up (it doesn't count clicks as activity): close it first
            spot_afk = None
            if mono() - farm.get("afk_check", 0.0) > 30.0:   # (reading text takes a moment: not every camp)
                farm["afk_check"] = mono()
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
            by_label = None    # ("attack" / "retreat": the camp was found by the word under the mouse, not its bars)
            base_red = 0.0     # (the red that is at the clicked camp anyway: roofs, trees, blood on the ground)
            free_spot = cfg.get("farm_mode") == "points"   # (Camp points anywhere, not End's measured street view)
            if free_spot and farm.get("pill_ok") is None:
                # Can the "In combat" sign be read on this screen? Not if its spot is red anyway (a roof, red
                # ground: then it would read "fighting" all the time). Looked at once, before the first click.
                PILL_BASE["raw"] = True
                try:
                    farm["pill_ok"] = combat_strip(s4, rect)[0] < 250
                finally:
                    PILL_BASE["raw"] = False
                if not farm["pill_ok"]:
                    log(f"{farm_name()}: (the \"In combat\" sign can't be read in this view: going by the camps' "
                        "health bars only)")

            def pill():
                if free_spot and not farm.get("pill_ok"):
                    return False, False
                return combat_strip(s4, rect)
            if cfg.get("camp_hover", True) and farm.get("hover_ok", True):
                # check before clicking: hover each camp (next one first) and click the first that's alive. None
                # alive (all killed, not respawned yet): keep checking and click the moment one is back.
                start = farm["ci"] % len(order)
                tries = [order[(start + k) % len(order)] for k in range(len(order))]
                waited_from = None
                watch_n = 0
                while True:
                    check_stop()
                    _mouse_to(rect["left"] + rect["width"] // 2, rect["top"] + int(0.06 * rect["height"]))
                    pause(0.12)                # (mouse off the camps: what's red there anyway)
                    before = {j: red_bars(s4, rect, camp_box(rect, *spots[j], free_spot)) for j in tries}
                    # (never click the camp the units are still fighting: a 2nd click on it = Retreat. The one
                    # clicked last is skipped while the "In combat" pill is up and not counting down.)
                    fighting_now, leaving_now = pill()
                    busy = farm.get("last_i") if (fighting_now and not leaving_now) else None
                    # (a spot where the mouse just found nothing (one of your own units walking past looked like a
                    # camp) is left alone for a few seconds, so the other camps get their turn)
                    banned = {j for j, until in (farm.get("ban") or {}).items() if mono() < until}
                    watch_n += 1
                    if free_spot:
                        # Camp points: every camp in turn, in order. The mouse goes onto the camp and three things
                        # are looked for, any one of them means ALIVE:
                        #   - its red health bars (not shown for camps far away),
                        #   - the yellow outline the game draws around a camp under the mouse,
                        #   - the word ATTACK / RETREAT under the mouse (where it can be read).
                        # The word is read before a click: RETREAT = your units are on that camp already, and a
                        # click would call them off.
                        alive = None
                        glow_ok = farm.get("glow_ok")
                        for j in tries:
                            if j in banned:
                                continue
                            check_stop()
                            bars, glow = hover_look(s4, rect, *spots[j], want_glow=glow_ok is not False,
                                                    always=glow_ok is None)
                            seen = bars >= BARS_FREE
                            if seen and glow_ok is None and glow is not None:
                                # (does the outline show on this screen the way it is looked for? Learnt on camps
                                # whose bars prove they are alive.)
                                if glow >= GLOW_MIN:
                                    glow_ok = farm["glow_ok"] = True
                                else:
                                    farm["glow_miss"] = farm.get("glow_miss", 0) + 1
                                    if farm["glow_miss"] >= 3:
                                        glow_ok = farm["glow_ok"] = False
                                        log(f"{farm_name()}: (the yellow outline around a camp can't be seen in "
                                            "this view: going by health bars and the word under the mouse)")
                            lit = (glow is not None and glow_ok is not False
                                   and glow >= (GLOW_MIN if glow_ok else GLOW_UNSURE))
                            word = camp_label(s4, rect, *spots[j]) if farm.get("label_ok") else None
                            if seen or lit or word:
                                alive, by_label = j, (word or ("bars" if seen else "glow"))
                                break
                    else:
                        alive = next((j for j in tries if j != busy and j not in banned
                                      and camp_alive(s4, rect, *spots[j], before[j], free_spot,
                                                     looks=5 if free_spot else 3)), None)
                    if alive is not None:
                        if waited_from is not None:
                            log(f"{farm_name()}: {camp_name(alive)} is back after "
                                f"{mono() - waited_from:.1f}s")
                        i = alive
                        base_red = before[alive] if free_spot else 0.0
                        farm["ci"] = order.index(i)
                        break
                    if waited_from is None:
                        waited_from = mono()
                        log(f"{farm_name()}: no camp is alive right now: waiting for one to respawn")
                    if (mono() - waited_from > float(cfg.get("camp_wait_max", 25.0))
                            and not (free_spot and farm.get("bars_ever"))):   # (hovering works here: just wait)
                        # nothing for this long: maybe the hover can't be seen on this screen. Click like before.
                        farm["blind_now"] = True
                        log(f"{farm_name()}: no camp showed up for a while: clicking the next one anyway")
                        break
                    if mono() - farm.get("afk_check", 0.0) > 30.0:
                        farm["afk_check"] = mono()
                        spot_afk = afk_screen_spot(s4, rect)
                        if spot_afk is not None:
                            log(f"{farm_name()}: the AFK MODE screen came up, clicking it away")
                            quick_click(*spot_afk)
                            pause(1.0)
                            return
                    pause(0.05 if free_spot else 0.25)
            fx, fy = camps[i]
            t0 = mono()
            if farm.get("last_i") == i and not farm.get("blind_now"):
                # (same camp as last time: only if the fight there is over, else this click would be Retreat)
                fighting_now, leaving_now = pill()
                if fighting_now and not leaving_now:
                    pause(0.3)
                    return
            pt = safe_camp_point(rect, *spots[i])
            if pt is None:
                if mono() - farm.get("hud_told", 0.0) > 60.0:    # (not a line every half second)
                    farm["hud_told"] = mono()
                    log(f"{farm_name()}: {camp_name(i)} is behind the left buttons: skipping it (until the next reset)")
                farm["ci"] += 1
                pause(0.3)
                return
            if by_label != "retreat":          # (RETREAT: the units are on this camp already; a click would call them off)
                quick_click(*pt)
            farm["last_i"] = i
            farm["ci"] += 1
            farm["n"] = farm.get("n", 0) + 1   # (camps visited: ci jumps around now that dead camps are skipped)
            # The camp is dead the moment the units dash back to the roof: lots of green around your character for
            # half a second (a unit just running past the roof to another camp flashes much shorter). Backups:
            # the "Leaving combat" ring, and a camp that never starts a fight (not respawned) is left after a while.
            scale = (1920 * 1010) / max(1, rect["width"] * rect["height"])
            hi_since, fought, gone, recent = None, False, False, []
            fight_n = 0
            # The mouse stays on this camp after the click, so its red health bars show while it's alive. Once
            # they've been seen and then stay gone, the camp is dead: go to the next camp right away, from where the
            # units are, instead of waiting for them to come back first.
            cbox = camp_box(rect, *spots[i], free_spot)
            bars_seen, bars_gone, bars_peak = False, None, 0.0
            seen_at = BARS_FREE if free_spot else 40
            # (Camp points) the word under the mouse, read every half second once the bars are gone:
            label_next, label_alive, last_click, red_now, attack_since = 0.0, bool(by_label), t0, 0.0, None
            was_retreat = by_label == "retreat"
            glow_next, glow_alive, glow_dep = 0.0, False, by_label == "glow"
            word_seen = by_label in ("attack", "retreat")
            if by_label:
                bars_seen = True               # (found by its word: it is there, bars or not)
            early = cfg.get("camp_hover", True) and farm.get("hover_ok", True)
            while True:
                pause(0.05)
                if early and free_spot and (farm.get("label_ok") or farm.get("glow_ok") or by_label):
                    # Camp points. This camp is ALIVE while its health bars show, or the word (ATTACK / RETREAT)
                    # is under the mouse, or (when neither can be seen: a camp far away) the yellow outline comes
                    # back when the mouse is taken off it and put on it again. It is DEAD once all of that is gone.
                    # The word is read four times a second; the outline check (half a second, the mouse blinks
                    # away and back) only runs when bars and word are both missing. The "In combat" sign isn't
                    # waited for: the game keeps it up for 1.5 s after the last enemy dies.
                    red = red_bars(s4, rect, cbox) - base_red
                    red_now = red
                    tnow = mono()
                    bars = red >= seen_at
                    if bars:
                        bars_peak = max(bars_peak, red)
                        farm["bars_ever"] = True
                        if farm.get("label_ok") is None and tnow >= label_next:
                            # can the word under the mouse be read on this screen? Tried while the bars prove a
                            # camp is there (a few times at most): only then is it used.
                            label_next = tnow + 0.3
                            farm["label_tries"] = farm.get("label_tries", 0) + 1
                            if camp_label(s4, rect, *spots[i]):
                                farm["label_ok"] = True
                                log(f"{farm_name()}: (reading ATTACK / RETREAT under the mouse works here)")
                            elif farm["label_tries"] >= 6:
                                farm["label_ok"] = False
                                log(f"{farm_name()}: (the word under the mouse can't be read here: going by the "
                                    "health bars and the yellow outline)")
                    if farm.get("label_ok") and tnow >= label_next:
                        label_next = tnow + 0.22
                        word = camp_label(s4, rect, *spots[i])
                        label_alive = bool(word)
                        word_seen = word_seen or bool(word)
                        if word == "retreat":
                            was_retreat = True
                        if word == "attack":
                            # alive, but your units aren't on it (the click didn't take, or they were called off):
                            # after 1.5 s of ATTACK, click it again. Never while it says RETREAT.
                            attack_since = attack_since or tnow
                            if tnow - attack_since >= 1.5 and tnow - last_click > 3.0:
                                last_click, attack_since = tnow, None
                                quick_click(*pt)
                                if mono() - farm.get("again_told", 0.0) > 20.0:
                                    farm["again_told"] = mono()
                                    log(f"{farm_name()}: {camp_name(i)} still says ATTACK: clicking it again")
                        else:
                            attack_since = None
                    if (not (bars or label_alive) and not word_seen and farm.get("glow_ok") is not False
                            and tnow >= glow_next):
                        # no bars, and the word was never readable at this camp: is the outline still there?
                        # Mouse off the camp, and on it again. (Where the word was read, its going away is
                        # enough: no time lost on this.)
                        _mouse_to(rect["left"] + rect["width"] // 2, rect["top"] + int(0.06 * rect["height"]))
                        pause(0.09)
                        b2, g2 = hover_look(s4, rect, *spots[i])
                        glow_alive = (b2 >= BARS_FREE or (g2 is not None and g2 >= (
                            GLOW_MIN if farm.get("glow_ok") else GLOW_UNSURE)))
                        glow_dep = glow_dep or glow_alive      # (this camp is being followed by its outline)
                        tnow = mono()
                        glow_next = tnow + 0.5
                    elif bars or label_alive:
                        glow_alive, glow_dep = False, False
                    if bars or label_alive or glow_alive:
                        bars_seen, bars_gone = True, None
                    elif bars_seen:
                        bars_gone = bars_gone or tnow
                        el0, gone_for = tnow - t0, tnow - bars_gone
                        # (followed by its outline only: two checks in a row must find nothing, a hit effect can
                        # cover the outline for a moment)
                        need = 1.1 if glow_dep else 0.3
                        if not was_retreat and el0 < 3.0 and gone_for >= 1.2:
                            farm.setdefault("ban", {})[i] = mono() + 3.0
                            # it never said RETREAT (your units were never on it) and now nothing is there: not a
                            # kill. Back to checking the camps, this one first.
                            farm["n"] = max(0, farm.get("n", 1) - 1)
                            farm["ci"] = order.index(i)
                            if mono() - farm.get("empty_told", 0.0) > 20.0:
                                farm["empty_told"] = mono()
                                log(f"{farm_name()}: {camp_name(i)} went out of sight before the fight: checking "
                                    "the camps again")
                            break
                        # (in the first 3 s a full second of nothing is asked for: a camp that has just respawned
                        # can flicker for a moment)
                        if (was_retreat or el0 >= 3.0) and gone_for >= (need if el0 >= 3.0 else 1.1) and el0 > 1.5:
                            farm["fast"].append(tnow - t0)
                            farm["early"] = farm.get("early", 0) + 1
                            farm["round_camps"] = farm.get("round_camps", 0) + 1
                            farm["done"] = farm.get("done", 0) + 1     # (finished camps: across resets)
                            log(f"{farm_name()}: {camp_name(i)} done in {tnow - t0:.1f}s (nothing left under the "
                                f"mouse) · {farm['round_camps']} camps / {farm['round_camps'] * 4} kills")
                            break
                elif early:
                    red = red_bars(s4, rect, cbox) - base_red
                    red_now = red
                    tnow = mono()
                    if red >= seen_at:
                        if free_spot and not bars_seen and farm.get("label_ok") is None:
                            # can the word under the mouse be read on this screen? Tried while the bars prove a
                            # camp is there (a few camps at most): only then is it used.
                            farm["label_tries"] = farm.get("label_tries", 0) + 1
                            if camp_label(s4, rect, *spots[i]):
                                farm["label_ok"] = True
                                log(f"{farm_name()}: (reading ATTACK / RETREAT under the mouse works here: a camp "
                                    "counts as alive while that word shows)")
                            elif farm["label_tries"] >= 4:
                                farm["label_ok"] = False
                                log(f"{farm_name()}: (the word under the mouse can't be read here: going by the "
                                    "health bars and the fight sign)")
                        bars_seen, bars_gone = True, None
                        label_alive = False
                        bars_peak = max(bars_peak, red)
                        farm["bars_ever"] = True
                    elif bars_seen and red < (max(40.0, 0.2 * bars_peak) if free_spot else 10):
                        bars_gone = bars_gone or tnow
                        # (street: some of a camp walk away from the spot during the fight (ranged ones back,
                        # melee to the front), so its bars leave the mouse while they're alive: only "done" once the
                        # "In combat" pill is gone or counting down too)
                        still_fighting = False
                        if PILL_BASE.get("pink") is not None:
                            f_now, l_now = combat_strip(s4, rect)
                            still_fighting = f_now and not l_now
                        elif free_spot and farm.get("pill_ok"):
                            # Camp points where the "In combat" sign can be read: enemies run out from under the
                            # mouse when the fight starts (their bars go with them), and units that come from far
                            # away haven't even arrived yet. So "bars gone" alone is not "camp dead" here: the sign
                            # must be down or counting down too, and a fight must have been seen.
                            f_now, l_now = pill()
                            still_fighting = f_now and not l_now
                            if not still_fighting and not fought:
                                if tnow - bars_gone < 8.0:
                                    still_fighting = True      # (wait for the units to get there and start)
                                else:
                                    farm["ci"] = order.index(i)
                                    if mono() - farm.get("empty_told", 0.0) > 20.0:
                                        farm["empty_told"] = mono()
                                        log(f"{farm_name()}: no fight started at {camp_name(i)}: watching the "
                                            "camps again")
                                    break
                        if tnow - bars_gone >= 0.4 and tnow - t0 > 1.5 and not still_fighting:
                            farm["fast"].append(tnow - t0)
                            farm["early"] = farm.get("early", 0) + 1
                            farm["round_camps"] = farm.get("round_camps", 0) + 1
                            farm["done"] = farm.get("done", 0) + 1     # (finished camps: across resets)
                            log(f"{farm_name()}: {camp_name(i)} done in {tnow - t0:.1f}s (its bars are gone) · "
                                f"{farm['round_camps']} camps / {farm['round_camps'] * 4} kills")
                            break                      # camp dead: on to the next live one now
                g = units_home(s4, rect) * scale
                if g < 30 and el_since(t0) > 0.3:
                    gone = True                    # the units really left the roof for this camp
                fighting, leaving = pill()
                now = mono()
                el = now - t0
                if fighting:
                    farm["pill_seen"] = True       # (the "In combat" pill can be read on this screen)
                fight_n = fight_n + 1 if (fighting and not leaving) else 0
                if (early and free_spot and not bars_seen and not farm.get("blind_now") and el > 2.0
                        and fight_n == 0):
                    # (fight_n: not while the "In combat" pill is really up. `fought` alone doesn't count here: the
                    # pill of the camp before can still be fading when this one is clicked.)
                    # the mouse is on the spot and no health bars ever showed: nothing is there (the hover was
                    # fooled). Straight back to watching all the camps, this one gets a short rest.
                    farm.setdefault("ban", {})[i] = mono() + 3.0
                    farm["n"] = max(0, farm.get("n", 1) - 1)
                    farm["ci"] = order.index(i)
                    if mono() - farm.get("empty_told", 0.0) > 20.0:      # (not a line every few seconds)
                        farm["empty_told"] = mono()
                        log(f"{farm_name()}: nothing at {camp_name(i)} after all (not respawned yet): watching the "
                            "camps again")
                    break
                # (a fight counts once the pill has been up for a few looks in a row: right after the last camp the
                # old pill can still flicker for a moment)
                # (Camp points: 24 looks, well over a second. The sign of the camp before can stay up for a moment
                # after its "Leaving combat" ring has run out, and that is not a fight at this camp.)
                if fighting and not leaving and el > 0.5 and (fight_n >= 24 or not free_spot):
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
                min_el = 6.0 if PILL_BASE.get("pink") is not None else 3.0   # (street fights take 8-11s)
                if gone and (fought or not farm.get("pill_seen")) and el > min_el and hi_since is not None:
                    farm["fast"].append(el)        # units are back: next camp now
                    farm["round_camps"] = farm.get("round_camps", 0) + 1
                    farm["done"] = farm.get("done", 0) + 1     # (finished camps: across resets)
                    log(f"{farm_name()}: {camp_name(i)} done in {el:.1f}s (units back"
                        + (", bars never seen)" if early and not bars_seen else ")")
                        + f" · {farm['round_camps']} camps / {farm['round_camps'] * 4} kills")
                    break
                if fought and leaving and el > 6.0 and not (free_spot and (label_alive or red_now >= seen_at)):
                    farm["fast"].append(el)        # (backup) "Leaving combat" after this camp's fight
                    farm["round_camps"] = farm.get("round_camps", 0) + 1
                    farm["done"] = farm.get("done", 0) + 1     # (finished camps: across resets)
                    log(f"{farm_name()}: {camp_name(i)} done in {el:.1f}s (leaving combat"
                        + (", bars never seen)" if early and not bars_seen else ")")
                        + f" · {farm['round_camps']} camps / {farm['round_camps'] * 4} kills")
                    break
                if not fought and el > float(cfg.get("camp_idle", 9.0)) and not (free_spot and bars_seen):
                    farm["afk_check"] = 0.0        # (nothing happened: maybe the AFK screen is up, look next time)
                    farm["skips"] = farm.get("skips", 0) + 1
                    log(f"{farm_name()}: no fight at {camp_name(i)} (not respawned yet?): next camp"
                        + ("" if gone else " (the units never left the roof)"))
                    break                          # no fight here: camp not there yet, try the next one
                if el > float(cfg.get("camp_max", 40.0)) and not (free_spot and label_alive and el < 180.0):
                    log(f"{farm_name()}: {camp_name(i)}: no 'done' sign after {el:.0f}s (fight never ended / camp "
                        f"not there?): next camp")
                    break
        # "Every N minutes" in Tune also for the gem farm (before: only raids, at their results screen); v45: with
        # "Every N raids" picked the gem farm posts every 30 minutes by itself (farm_post_every)
        every = farm_post_every(cfg)
        if not farm.get("wh_last"):
            farm["wh_last"] = mono()
        elif mono() - farm["wh_last"] >= every:
            farm["wh_last"] = mono()
            farm_webhook(cfg, hwnd, farm, f"Gem farm · {farm.get('done', 0) * 4} kills so far")
        reset_at = int(cfg.get("street_reset_kills", 0) or 0)
        if (reset_at > 0 and cfg.get("farm_mode") == "camps3" and farm.get("round_camps", 0) * 4 >= reset_at):
            farm["resets"] = farm.get("resets", 0) + 1
            log(f"{farm_name()}: {farm['round_camps'] * 4} kills: resetting (Champion City > Curse City > gem spot)")
            # (finish the fight first: wait until the "In combat" pill is gone or counting down, max 15s)
            t_w = mono()
            log(f"{farm_name()}: waiting for the fight to end first (max 15s)")
            with mss.MSS() as s6:
                while mono() - t_w < 15.0:
                    fighting_now, leaving_now = combat_strip(s6, rect)
                    if not fighting_now or leaving_now:
                        break
                    pause(0.5)
            if mono() - t_w > 1.0:
                log(f"{farm_name()}: waited {mono() - t_w:.0f}s for the fight to end before the reset")
            farm_webhook(cfg, hwnd, farm, f"Gem farm · {farm['round_camps'] * 4} kills · reset #{farm['resets']}")
            trip_or_rejoin(hwnd, rect)
            farm.update(round_camps=0, round_t=mono(), round_gems=GEMS["last"], ci=0)
            return
        if farm.get("n", 0) and farm["n"] % 20 == 0 and farm["fast"] and farm.get("told_n") != farm["n"]:
            farm["told_n"] = farm["n"]
            avg = sum(farm["fast"][-20:]) / len(farm["fast"][-20:])
            log(f"{farm_name()}: {farm['n']} camps, about {avg:.1f}s each lately")

    def farm_cycle():
        """One round: A for `hold`, wait, D for exactly as long as A really lasted (plus any leftover from earlier
        rounds, so the character never drifts), wait."""
        hwnd = runner.window()
        if hwnd is None:
            if mono() - farm["told"] > 30:
                farm["told"] = mono()
                log("!! Can't see the Roblox window (closed or minimized)")
            time.sleep(1)
            return
        check_stop()
        if not focus(hwnd):
            log("!! Couldn't bring the Roblox window to the front")
            time.sleep(1)
            return
        hold, wait = float(cfg.get("farm_hold", 1.0)), float(cfg.get("farm_wait", 3.0))
        rect_g = client_rect(hwnd)
        if rect_g is not None:
            with mss.MSS() as sg:
                gems_tick(sg, rect_g)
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
            say(f"  The macro is {'ON' if ENABLED else 'OFF'}: {where}.",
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
                session_clock()         # (v42: session time runs while anything runs, see session_clock)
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
                if PAUSE["on"]:              # paused: nothing is read, pressed or started (F7 / F6 above still stop)
                    if STOP.is_set() and (ENABLED or FARMING):
                        raise Stopped()      # (stopped while paused: the queue's Stop, the window's Stop button)
                    time.sleep(0.05)
                    continue
                if REJOIN.get("pending") and not AUTORAID["on"]:
                    job = REJOIN.pop("pending")
                    if isinstance(job, dict):           # (the stuck watchdog: rejoin, then back to what it was doing)
                        if ENABLED or FARMING:
                            rejoin_now(job["watchdog"], find_roblox_window(), planned=True)
                    elif isinstance(job, tuple):        # (the queue: rejoin, then it carries on by itself)
                        REJOIN["last_ok"] = False
                        rejoin_now(job[0], find_roblox_window(), planned=job[1] == "planned", queue=True)
                    else:
                        rejoin_now(job, find_roblox_window(), raid=True)   # (F4 got disconnected)
                    continue
                session_clock()         # (v42: a gem farm started on this turn counts from its first cycle on)
                if FARMING:
                    if cfg.get("farm_mode") == "afk":
                        afk_cycle()
                    elif cfg.get("farm_mode", "sway") in ("camps3", "camps4", "points"):
                        camps_cycle()
                    else:
                        farm_cycle()
                    continue
                if not ENABLED:
                    if not SGEMS["idle"] and not running_now():
                        session_gems_idle()          # (everything is stopped: the gem count is over)
                    time.sleep(0.05)
                    continue
                if mono() < next_tick:
                    time.sleep(0.03)
                    continue
                # (v28: 0.03, was 0.1: while a part waits for its area, the top bar is looked at as often as the
                #  reading allows, so the skull's 0 is caught as early as possible)
                next_tick = mono() + (0.03 if getattr(brain, "fast_gate", None) or starting_soon(brain)
                                      or PICS.get("live") else cfg["tick"])

                obs, rect, img, both = look(sct, runner, brain, cfg)
                if rejoin_on():
                    rw = find_roblox_window()
                    if rejoin_check(rw, sct, rect if obs is not None else (client_rect(rw) if rw else None)):
                        continue
                if obs is None:
                    if mono() - runner.told_missing > 30:
                        runner.told_missing = mono()
                        log("!! Can't see the Roblox window (closed, minimized or can't be brought to the front)")
                    continue
                if obs.hud.get("title") or not PICS.get("live"):
                    # (v32: the picture looks don't read the top bar: the window keeps showing the last one read)
                    SHARED["hud"], SHARED["hud_t"] = obs.hud, mono()
                raid_gems_tick(obs.lines, brain, obs.size, img)
                before = brain.runs
                actions = brain.tick(obs)
                for note in brain.take_notes():
                    log(note)
                stage_wait_told(brain)          # (v33: one line on how the change to stage 2 / 3 went)
                if getattr(brain, "out_at", None) is not None:
                    brain.out_at = None
                    if not QUEUE["on"]:       # (in the queue the raid step just ends and the next step goes on)
                        # the raid macro on its own (F7): from here on it is Auto raid's loop: the gem farm until
                        # xx:00, then into a raid by itself, the hour's raids, the gem farm again...
                        back = time.strftime("%H:%M", time.localtime(brain.raids_back or logic.next_hour()))
                        log(f"The hour's {logic.RAID_WINS} raid wins are used up: Return, then the gem farm until "
                            f"{back}, then raids again by itself (like Auto raid). F7 or F4 stops it.")
                        p, page = played_raid(brain), raid_choice()
                        if p and p[:2] != page[:2]:
                            log(f"Auto raid's raids will go into {p[2]} Tier {p[1]}, the one you were playing "
                                f"(Raids & Paths is set to {page[2]} Tier {page[1]})")
                        elif not p:
                            log(f"(the tier you were playing couldn't be read: Auto raid uses Raids & Paths: "
                                f"{page[2]} Tier {page[1]})")
                        leave_results(sct, rect, who="Raid macro")
                        switch(False)
                        start_auto_raid_test(played=p[:2] if p else None)
                        continue
                if getattr(brain, "chests_switched", False):
                    brain.chests_switched = False
                    save_user_config({"chests": "small"})     # (out of raid keys: Small chest, kept after a restart)
                    try:                                      # (v36: and a Discord note, so a phone sees why)
                        rejoin_webhook(cfg, "Chests: switched to Small chest", "Out of raid keys: the big chest asked "
                                       "for Robux. Both chests is off until you turn it back on (Raids & Paths, or "
                                       "the Discord panel's chest list). Untick \"switch to Small chest by itself\" "
                                       "there if you'd rather keep Both chests on and use a key the moment you get one.",
                                       0xFFB020, runner.hwnd or find_roblox_window())
                    except Stopped:
                        raise
                    except Exception as exc:
                        log(f"(the chest note couldn't be posted: {type(exc).__name__})")
                if brain.seen_cards:
                    seen, brain.seen_cards = brain.seen_cards, []
                    try:
                        record_cards(seen)
                    except Exception as e:
                        log(f"(couldn't check the cards for new ones: {e})")
                if DEBUG[0]:
                    log("   " + describe(obs) + f"; {len(obs.lines)} lines; action: {actions[0][2] if actions else 'none'}")
                if brain.runs > before:   # (the Reset button can set it back to 0)
                    auto_verify_after_loss(brain.last_result)     # (v40: lost? the Auto button is looked at in the next raid)
                    speed = speed_note()
                    if speed:
                        log(speed)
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
                    KEY_CHECK.update(until=mono() + 15, done=False, used=True)   # (keys used: from the chest popup)
                    key_check(img, obs.lines, stats, brain)   # (before the webhook, so its count has it)
                    key_fresh(sct, rect, obs.lines, stats, brain)     # (v35: and on a picture taken now)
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
                if (brain.known_at is not None and mono() - brain.known_at > 90
                        and mono() - last_unknown > 300):
                    last_unknown = mono()
                    log("No raid screen seen for 90s (a loading screen, the lobby or a menu?). Waiting. "
                        "'shot' saves what it sees.")
                if (any(a[0] == "click" and a[2] == "card" for a in actions) and not obs.hud.get("cards_pic")
                        and getattr(brain, "card_clicks", 0) == 1):
                    card_learn(img, obs.lines, obs.size, cfg)       # (v32: a card screen that was read: remember it)
                    keep_shot("cards", img)
                if shots_dir() is not None:      # (test builds, and "Save reference pictures": see keep_shot)
                    if (SHARED.get("cfg") or {}).get("ref_pics"):
                        ref_moments(img, obs, brain, actions)     # (v37: the raid's many moments: only when asked for)
                    if brain.runs > before:
                        keep_shot(f"results_window_{brain.last_result or 'unknown'}", img)
                    if any(a[0] == "click" and a[2] == "Results" for a in actions):
                        keep_shot("results_button", img)
                    if (brain.stage == "boss" and brain.victory_at is not None
                            and 3.0 <= obs.now - brain.victory_at <= 9.0):
                        keep_shot("after_victory", img)
                    if getattr(brain, "banner_now", False):
                        keep_shot("countdown", img)
                runner.execute(actions, rect)
                auto_verify_due(sct, rect, brain, actions)      # (the Auto button, looked at again after part 1)
            except Stopped:
                AUTO_VERIFY["at"] = None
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
    # v37: one copy of the macro at a time, also when champions.py is started on its own (see gui.one_copy_only)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateMutexW.restype = ctypes.c_void_p
    _ONE_COPY = _k32.CreateMutexW(None, False, "Local\\XinRosaMacroRunning")
    if _ONE_COPY and ctypes.get_last_error() == 183 and "--look" not in sys.argv:    # (--look only looks once)
        print("XinRosa Macro is already running: close it first to start it again.")
        sys.exit(0)
    try:
        main()
    except KeyboardInterrupt:
        pass
