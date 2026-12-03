"""A small window for the Anime Champions raid bot: Start / Stop, live status, the log and the walking speed.

Opens next to the console window; the bot itself is champions.py (F7 and the typed commands still work).
Start it with run_gui.bat."""

import os
import json
import queue
import sys
import threading
import time

for _name in ("stdout", "stderr"):   # started without a console (pythonw / the .exe): nothing to print to
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))
if sys.stdin is None:
    sys.stdin = open(os.devnull, "r")

try:
    import tkinter as tk
    from tkinter import font as tkfont
except ImportError:  # Python without Tcl/Tk
    print("This Python has no tkinter (the window toolkit). Run run_champions.bat instead, or reinstall Python "
          "from python.org with 'tcl/tk and IDLE' ticked.")
    input("Press Enter to close.")
    sys.exit(1)

import subprocess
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
    except Exception as exc:  # never stop the window from opening because of the updater
        print(f"Update check skipped ({type(exc).__name__}).")

import champions as C

try:
    import updater as _updater
    VERSION = _updater.local_version()
except Exception:
    VERSION = 0

# charcoal with amber and rose
BG, PANEL, EDGE, TEXT, MUTED = "#0f0e0d", "#1a1816", "#2e2a26", "#f5efe6", "#9a9086"
ACCENT, ACCENT2, GREEN, RED, CYAN = "#ffb020", "#ff4d6d", "#7ee081", "#ff6b6b", "#ffd27a"
FONT = "Segoe UI"
W, H = 660, 690
CARD_EDGE = "#3d3731"   # (the rounded cards' outline: a little lighter, so the corners show)


def rounded(cv, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
           x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


LOG_BG = "#0b0a09"


class RPill(tk.Canvas):
    """A rounded button / badge (drawn on a small canvas). set(text=, fg=, fill=, edge=) changes it."""

    def __init__(self, parent, text, font, command=None, fg=TEXT, fill=PANEL, edge=CARD_EDGE, hover=EDGE, bg=BG,
                 padx=14, pady=5, r=10):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, cursor="hand2" if command else "")
        self.font, self.padx, self.pady, self.r = font, padx, pady, r
        self.text, self.fg, self.fill, self.edge, self.hover_fill = text, fg, fill, edge, hover
        self.over = False
        if command:
            self.bind("<Button-1>", lambda _e: command())
            self.bind("<Enter>", lambda _e: self._hover(True))
            self.bind("<Leave>", lambda _e: self._hover(False))
        self.draw()

    def _hover(self, on):
        self.over = on
        self.draw()

    def set(self, **kw):
        if all(getattr(self, k) == v for k, v in kw.items()):
            return
        for k, v in kw.items():
            setattr(self, k, v)
        self.draw()

    def draw(self):
        w = self.font.measure(self.text) + 2 * self.padx
        h = self.font.metrics("linespace") + 2 * self.pady
        self.configure(width=w, height=h)
        self.delete("all")
        rounded(self, 1, 1, w - 2, h - 2, self.r, fill=self.hover_fill if self.over else self.fill, outline=self.edge)
        self.create_text(w / 2, h / 2 - 1, text=self.text, fill=self.fg, font=self.font)


BOX_FITS = []   # every rounded card's "size yourself to your contents" (run again by the window's refresh)


def round_box(parent, fill=PANEL, edge=CARD_EDGE, stripe=None, padx=(12, 10), pady=6, r=14, grow=False, bg=BG):
    """A rounded card: (canvas, inner frame). The canvas sizes itself to the frame (or, grow=True, the frame to it)."""
    cv = tk.Canvas(parent, bg=bg, highlightthickness=0, bd=0, width=1, height=1)   # (grows with its place)
    inner = tk.Frame(cv, bg=fill)
    left = padx[0] + (6 if stripe else 0)
    win = cv.create_window(left, pady, window=inner, anchor="nw")

    def redraw(_e=None):
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 10 or h < 10:
            return
        cv.delete("shape")
        rounded(cv, 1, 1, w - 2, h - 2, r, fill=fill, outline=edge, tags="shape")
        if stripe:
            cv.create_line(5, r, 5, h - r, fill=stripe, width=4, capstyle="round", tags="shape")
        cv.tag_lower("shape")
        cv.itemconfigure(win, width=max(1, w - left - padx[1]))
        if grow:
            cv.itemconfigure(win, height=max(1, h - 2 * pady))

    def fit(_e=None):
        if not cv.winfo_exists():   # (a closed Tune / Cards / Guide window)
            return False
        if not grow:
            want = inner.winfo_reqheight() + 2 * pady
            if want > 2 * pady and int(cv.cget("height")) != want:
                cv.configure(height=want)
        return True

    cv.bind("<Configure>", redraw)
    inner.bind("<Configure>", fit)
    BOX_FITS.append(fit)
    cv.after_idle(fit)
    return cv, inner


def main():
    sys.argv = [sys.argv[0]]  # (the bot reads its own command line)
    threading.Thread(target=C.main, daemon=True, name="bot").start()
    here = Path(__file__).resolve().parent

    try:  # own taskbar entry and icon (otherwise Windows shows it as Python)
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("XinRosa.ChampionsRaidBot")
    except Exception:
        pass
    root = tk.Tk()
    root.title("Champions Raid Bot  -  by XinRosa")
    root.geometry(f"{W}x{max(610, min(H, root.winfo_screenheight() - 90))}")
    root.minsize(W, 610)
    root.configure(bg=BG)
    try:
        root.iconbitmap(default=str(here / "icons" / "icon.ico"))
    except Exception:
        pass
    try:
        # every size drawn separately (sharp in the taskbar and title bar at any display scaling)
        icons = here / "icons"
        root._icons = [tk.PhotoImage(file=str(icons / n)) for n in ("icon.png", "icon64.png", "icon48.png",
                                                                    "icon32.png", "icon16.png") if (icons / n).exists()]
        if root._icons:
            root.iconphoto(True, *root._icons)
    except Exception:
        pass
    f_base = tkfont.Font(family=FONT, size=10)
    f_bold = tkfont.Font(family=FONT, size=10, weight="bold")
    f_title = tkfont.Font(family=FONT, size=15, weight="bold")
    f_credit = tkfont.Font(family=FONT, size=8, weight="bold")
    f_big = tkfont.Font(family=FONT, size=20, weight="bold")
    f_small = tkfont.Font(family=FONT, size=8, weight="bold")
    f_mono = tkfont.Font(family="Consolas", size=9)

    # --- top: credit line, then the name ---
    top = tk.Frame(root, bg=BG)
    top.pack(fill="x")
    tk.Label(top, text="M A D E   B Y   X I N R O S A", bg=ACCENT, fg=BG, font=f_credit, pady=3).pack(fill="x")
    head = tk.Frame(root, bg=BG)
    head.pack(fill="x", padx=18, pady=(8, 0))
    tk.Label(head, text="XinRosa Bot", bg=BG, fg=TEXT, font=f_title).pack(side="left")
    RPill(head, f"v{VERSION}", f_small, fg=MUTED, padx=7, pady=1, r=6).pack(side="left", padx=(8, 0), pady=(3, 0))
    state_pill = RPill(head, "LOADING", f_small, fg=MUTED, padx=10, pady=2, r=9)
    state_pill.pack(side="right", pady=(3, 0))
    raid_label = tk.Label(head, text="Curse City / Marines", bg=BG, fg=MUTED, font=f_base)
    raid_label.pack(side="right", padx=(0, 10), pady=(3, 0))
    tk.Frame(root, bg=EDGE, height=1).pack(fill="x", pady=(8, 0))
    RAIDS = {3: "Curse City", 4: "Marines"}  # (told apart by the area counter: 1/3 or 1/4)

    def pill(parent, text, command, fg=TEXT):
        """A rounded button (Tune / Cards windows)."""
        return RPill(parent, text, f_bold, command, fg=fg, bg=parent.cget("bg"), padx=14, pady=4)

    def accent_btn(parent, text, command, padx=14):
        """The filled amber button (Apply / Save)."""
        return RPill(parent, text, f_bold, command, fg=BG, fill=ACCENT, edge=ACCENT, hover="#ffc451",
                     bg=parent.cget("bg"), padx=padx, pady=4)

    def section(parent, title, wide=False):
        """A rounded, outlined box with an amber title (Tune / Cards / Guide). Returns the frame to fill."""
        cv, inner = round_box(parent, fill=BG, padx=(2, 2), pady=8, r=12)
        cv.pack(fill="x", padx=10, pady=(10, 0))
        tk.Label(inner, text=title, bg=BG, fg=ACCENT, font=f_bold).pack(anchor="w", padx=12, pady=(2, 4))
        return inner

    # --- middle: power button on the left, numbers on the right ---
    mid = tk.Frame(root, bg=BG)
    mid.pack(fill="x", padx=18, pady=(12, 0))

    left = tk.Frame(mid, bg=BG)
    left.pack(side="left", padx=(0, 18))
    power = tk.Canvas(left, width=190, height=190, bg=BG, highlightthickness=0, cursor="hand2")
    power.pack()
    ring = power.create_oval(10, 10, 180, 180, outline=EDGE, width=6)
    disc = power.create_oval(28, 28, 162, 162, fill=PANEL, outline="")
    arc = power.create_arc(62, 62, 128, 128, start=120, extent=300, style="arc", outline=ACCENT, width=6)
    bar = power.create_line(95, 56, 95, 92, fill=ACCENT, width=6, capstyle="round")
    caption = tk.Label(left, text="Loading the screen reader...", bg=BG, fg=MUTED, font=f_bold)
    caption.pack(pady=(2, 0))
    tk.Label(left, text="F7 start / stop", bg=BG, fg=MUTED, font=f_small).pack()

    right = tk.Frame(mid, bg=BG)
    right.pack(side="left", fill="both", expand=True)

    # stage tracker: 1 - 2 - 3 - boss
    track = tk.Canvas(right, height=64, bg=BG, highlightthickness=0)
    track.pack(fill="x")
    labels = ["1", "2", "3", "B"]

    def draw_track(current, now_text):
        track.delete("all")
        wid = max(track.winfo_width(), 300)
        xs = [30 + i * (wid - 60) / 3 for i in range(4)]
        track.create_line(xs[0], 22, xs[-1], 22, fill=EDGE, width=3)
        if current is not None:
            track.create_line(xs[0], 22, xs[current], 22, fill=ACCENT, width=3)
        for i, x in enumerate(xs):
            done = current is not None and i < current
            here_ = current == i
            track.create_oval(x - 14, 8, x + 14, 36, fill=ACCENT if here_ else (ACCENT2 if done else PANEL),
                              outline=ACCENT if here_ else EDGE, width=2)
            track.create_text(x, 22, text=labels[i], fill=BG if here_ or done else MUTED, font=f_bold)
        track.create_text(wid / 2, 52, text=now_text, fill=TEXT, font=f_base)

    tiles = tk.Frame(right, bg=BG)
    tiles.pack(fill="x", pady=(6, 0))
    tiles.columnconfigure((0, 1), weight=1, uniform="t")
    values = {}

    tile_boxes = {}

    def tile(r, c, title, accent):
        cv, inner = round_box(tiles, stripe=accent, padx=(8, 6), pady=9)
        cv.grid(row=r, column=c, sticky="nsew", padx=4, pady=4)
        tk.Label(inner, text=title, bg=PANEL, fg=MUTED, font=f_small).pack(anchor="w")
        v = tk.Label(inner, text="-", bg=PANEL, fg=TEXT, font=f_big)
        v.pack(anchor="w")
        values[title] = v
        tile_boxes[title] = inner

    tile(0, 0, "RAIDS DONE", ACCENT)
    tile(0, 1, "ALL TIME", ACCENT2)
    tile(1, 0, "RUNTIME", ACCENT2)
    tile(1, 1, "LAST RAID", ACCENT)
    run_since = [None]

    # --- win / loss: this session (big) and all time (small, under it) ---
    wl_cv, wl = round_box(root, stripe=GREEN, padx=(2, 8), pady=4)
    wl_cv.pack(fill="x", padx=18, pady=(10, 0))
    f_mid = tkfont.Font(family=FONT, size=15, weight="bold")
    wl_vals = {}
    # under the cells (full width): how the losses ended, then the keys, each with its all-time number
    extra = tk.Frame(wl, bg=PANEL)
    extra.pack(side="bottom", fill="x", padx=(10, 10), pady=(0, 6))
    tk.Frame(extra, bg=EDGE, height=1).pack(fill="x", pady=(0, 5))
    xrow = tk.Frame(extra, bg=PANEL)
    xrow.pack(fill="x")
    mini = {}

    def mini_cell(name, col):
        c = tk.Frame(xrow, bg=PANEL)
        c.pack(side="left", padx=(0, 18))
        tk.Label(c, text=name, bg=PANEL, fg=MUTED, font=f_small).pack(anchor="w")
        line = tk.Frame(c, bg=PANEL)
        line.pack(anchor="w")
        v = tk.Label(line, text="0", bg=PANEL, fg=col, font=f_bold)
        v.pack(side="left")
        a = tk.Label(line, text="all time 0", bg=PANEL, fg=MUTED, font=f_small)
        a.pack(side="left", padx=(6, 0), pady=(2, 0))
        mini[name] = (v, a)

    mini_cell("DEFEATED", RED)
    mini_cell("OUT OF TIME/BROKE", ACCENT)
    tk.Frame(xrow, bg=EDGE, width=1).pack(side="left", fill="y", padx=(0, 18))
    mini_cell("KEYS OBTAINED", CYAN)
    mini_cell("KEYS USED", TEXT)
    tk.Frame(xrow, bg=EDGE, width=1).pack(side="left", fill="y", padx=(0, 18))
    mini_cell("GEMS / HOUR", "#7fb2ff")
    reset_lbl = tk.Label(wl, text="↺ Reset", bg=PANEL, fg=MUTED, font=f_small, cursor="hand2", padx=10)
    reset_lbl.pack(side="right", anchor="n", pady=6)  # (packed first so the five cells leave room for it)
    for i, (name, col) in enumerate((("WINS", GREEN), ("LOSSES", RED), ("WIN %", TEXT),
                                     ("RAIDS / HOUR", TEXT), ("AVG RAID", TEXT))):
        cell = tk.Frame(wl, bg=PANEL)
        cell.pack(side="left", fill="x", expand=True, padx=(10, 4), pady=6, anchor="n")
        tk.Label(cell, text=name, bg=PANEL, fg=MUTED, font=f_small).pack(anchor="w")
        big = tk.Label(cell, text="-", bg=PANEL, fg=col, font=f_mid)
        big.pack(anchor="w")
        small = tk.Label(cell, text="all time -", bg=PANEL, fg=MUTED, font=f_small)
        small.pack(anchor="w")
        wl_vals[name] = (big, small)
        if name == "WIN %":   # a thin green / red bar: wins against losses (this session)
            ratio = tk.Canvas(cell, width=78, height=5, bg=PANEL, highlightthickness=0, bd=0)
            ratio.pack(anchor="w", pady=(3, 0))

    WL_KEYS = ("wins", "losses", "timeouts", "raid_secs", "timed", "cycle_secs", "cycles", "keys", "keys_used")
    reset_armed = [0.0]

    def reset_wl(_e=None):
        """Clears every number in the window except the ALL TIME raid count. Two clicks: the first asks."""
        if time.time() - reset_armed[0] > 4:
            reset_armed[0] = time.time()
            reset_lbl.config(text="Click again to clear", fg=RED)
            root.after(4000, lambda: reset_lbl.config(text="↺ Reset", fg=MUTED))
            return
        reset_armed[0] = 0.0
        brain, stats = C.SHARED.get("brain"), C.SHARED.get("stats")
        if brain is not None:
            for k in brain.session:
                brain.session[k] = 0
            brain.last_results_at = None
            brain.runs = 0
            brain.last_run_seconds = None
        run_since[0] = time.time() if C.ENABLED else None
        C.session_reset()   # (the webhook's session time too)
        C.raid_gems_reset()
        if stats is not None:
            for k in WL_KEYS:
                stats.pop(k, None)
            try:
                C.STATS_FILE.write_text(json.dumps(stats), encoding="utf-8")
            except OSError:
                pass
        reset_lbl.config(text="Cleared", fg=GREEN)
        root.after(2000, lambda: reset_lbl.config(text="↺ Reset", fg=MUTED))
        C.log("Stats cleared (the ALL TIME raid count is kept).")

    reset_lbl.bind("<Button-1>", reset_wl)

    # a small clear button of its own on the ALL TIME tile (top right): the total raid count
    all_box = tile_boxes["ALL TIME"]
    all_lbl = tk.Label(all_box, text="↺", bg=PANEL, fg=MUTED, font=f_small, cursor="hand2", padx=8)
    all_lbl.place(relx=1.0, x=-2, y=0, anchor="ne")
    all_armed = [0.0]

    def reset_all(_e=None):
        """Sets the ALL TIME raid count back to 0. Two clicks: the first asks."""
        if time.time() - all_armed[0] > 4:
            all_armed[0] = time.time()
            all_lbl.config(text="Click again", fg=RED)
            root.after(4000, lambda: all_lbl.config(text="↺", fg=MUTED))
            return
        all_armed[0] = 0.0
        stats = C.SHARED.get("stats")
        if stats is not None:
            stats["raids"] = 0
            try:
                C.STATS_FILE.write_text(json.dumps(stats), encoding="utf-8")
            except OSError:
                pass
        all_lbl.config(text="Cleared", fg=GREEN)
        root.after(2000, lambda: all_lbl.config(text="↺", fg=MUTED))
        C.log("ALL TIME raid count set back to 0.")

    all_lbl.bind("<Button-1>", reset_all)

    def wl_numbers(d):
        """(wins, losses, win %, raids per hour, average raid) as text, from session or all-time counts."""
        wins, losses = d.get("wins", 0), d.get("losses", 0)
        pct = f"{round(100 * wins / (wins + losses))}%" if wins + losses else "-"
        rph = f"{3600 * d['cycles'] / d['cycle_secs']:.1f}" if d.get("cycles") and d.get("cycle_secs") else "-"
        avg = d.get("raid_secs", 0) / d["timed"] if d.get("timed") else None
        avg = f"{int(avg // 60)}:{int(avg % 60):02d}" if avg else "-"
        return str(wins), str(losses), pct, rph, avg

    def extra_numbers(d):
        """The row under WINS / LOSSES: defeated, out of time/broke, keys obtained, keys used."""
        losses, late = d.get("losses", 0), d.get("timeouts", 0)
        return {"DEFEATED": max(0, losses - late), "OUT OF TIME/BROKE": late,
                "KEYS OBTAINED": d.get("keys", 0), "KEYS USED": d.get("keys_used", 0)}

    # --- chips row: gem farm, settings, guide ---
    chips = tk.Frame(root, bg=BG)
    chips.pack(fill="x", padx=18, pady=(8, 0))
    farm_chip = RPill(chips, "◇ Gem farm  F6", f_bold, fg=TEXT)
    farm_chip.pack(side="left")

    # --- log ---
    lg_cv, lg = round_box(root, fill=LOG_BG, padx=(6, 6), pady=6, grow=True)
    lg_cv.configure(height=120)
    lg_cv.pack(fill="both", expand=True, padx=18, pady=(10, 16))
    box = tk.Text(lg, bg=LOG_BG, fg=TEXT, font=f_mono, relief="flat", wrap="word", state="disabled", padx=6, pady=2,
                  height=6, highlightthickness=0)
    scroll = tk.Scrollbar(lg, command=box.yview)
    box.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    box.pack(side="left", fill="both", expand=True)
    box.tag_configure("time", foreground=MUTED)
    box.tag_configure("err", foreground=RED)
    box.tag_configure("good", foreground=GREEN)
    box.tag_configure("card", foreground=CYAN)

    def add_line(stamp, msg):
        msg = msg.replace("press F7 (or type on)", "click the power button or press F7")
        raid = msg.startswith("Raid #")
        tag = ("err" if msg.startswith("!!") or (raid and " lost" in msg) else
               "good" if (raid and (" won" in msg or " done" in msg)) or msg.startswith(("Bot is ON", "Key dropped"))
               else "card" if msg.startswith(("Card picked", "Cards:")) else "")
        box.config(state="normal")
        box.insert("end", stamp + " ", "time")
        box.insert("end", msg + "\n", tag)
        lines = int(box.index("end-1c").split(".")[0])
        if lines > 600:
            box.delete("1.0", f"{lines - 500}.0")
        box.config(state="disabled")
        box.see("end")

    # --- controls ---
    def toggle(_e=None):
        if not C.SHARED.get("ready"):
            return
        if C.ENABLED:
            C.STOP.set()
            C.F7_PRESSED.set()
        else:
            root.after(300, C.F7_PRESSED.set)

    for item in (power,):
        item.bind("<Button-1>", toggle)

    # --- settings / guide windows ---
    def popup(title, height):
        win = tk.Toplevel(root)
        win.title(title)
        win.geometry(f"360x{height}")
        win.configure(bg=BG)
        win.transient(root)
        return win

    def open_settings():
        top_win = popup("Tune", 890)
        top_win.geometry(f"360x{min(890, top_win.winfo_screenheight() - 90)}")
        # everything sits in a scrollable area (small screens / display scaling: nothing gets cut off)
        canvas = tk.Canvas(top_win, bg=BG, highlightthickness=0)
        bar_ = tk.Scrollbar(top_win, command=canvas.yview)
        canvas.configure(yscrollcommand=bar_.set)
        bar_.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        win = tk.Frame(canvas, bg=BG)
        win_id = canvas.create_window((0, 0), window=win, anchor="nw")
        win.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))

        def wheel(e):
            canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")
        top_win.bind_all("<MouseWheel>", lambda e: wheel(e) if str(e.widget).startswith(str(top_win)) else None)
        body = win

        # auto raid (test): from anywhere into a Curse City raid on your tier, then the raid bot goes on
        win = section(body, "AUTO RAID (TEST)")
        ar_tier = tk.StringVar(value=str(int((C.SHARED.get("cfg") or {}).get("auto_tier", 1) or 1)))
        arow_ = tk.Frame(win, bg=BG)
        arow_.pack(fill="x", padx=16)
        tk.Label(arow_, text="Curse City  Tier", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Entry(arow_, textvariable=ar_tier, width=4, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base, justify="right").pack(side="left",
                                                                                               padx=6)
        ar_note = tk.Label(win, text="", bg=BG, fg=MUTED, font=f_base)

        def save_tier():
            try:
                t_ = int(float(ar_tier.get() or 0))
                assert 1 <= t_ <= 30
            except (ValueError, AssertionError):
                ar_note.config(text="tier: a number", fg=RED)
                return
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is not None:
                cfg_["auto_tier"] = t_
            C.save_user_config({"auto_tier": t_})
            ar_note.config(text="saved - F4 in Roblox to go", fg=GREEN)

        accent_btn(arow_, "Save", save_tier).pack(side="left")
        ar_note.pack(anchor="w", padx=16)
        tk.Label(win, text="From anywhere: Blue Planet > Champion City, turns to the Raids sign, warps, walks to the "
                 "gate, picks Curse City + your tier, Start, T for auto attack, then turns the raid bot on (F7). "
                 "F4 starts it, F4 again stops it.", bg=BG, fg=MUTED, font=f_base, wraplength=280, justify="left").pack(
                 anchor="w", padx=16, pady=(4, 0))

        # the queue (F5): Geto / raid / gem farm steps in your order, round and round
        win = section(body, "QUEUE (F5)")
        tk.Label(win, text="F5 runs these steps top to bottom, then starts again at step 1. It loops until you "
                 "stop it (F5, or F4 / F6 / F7 / End).", bg=BG, fg=MUTED, font=f_base, wraplength=280,
                 justify="left").pack(anchor="w", padx=16, pady=(0, 4))
        cfgq = C.SHARED.get("cfg") or {}
        steps = [dict(x) for x in C.queue_list(cfgq)]
        qbox = tk.Listbox(win, height=6, bg=PANEL, fg=TEXT, selectbackground=ACCENT, selectforeground=BG,
                          relief="flat", highlightthickness=1, highlightbackground=EDGE, font=f_base,
                          activestyle="none", exportselection=False)
        qbox.pack(fill="x", padx=16)
        qnote = tk.Label(win, text="", bg=BG, fg=MUTED, font=f_base, wraplength=280, justify="left")

        def q_refresh(sel=None):
            qbox.delete(0, "end")
            for n_, st in enumerate(steps):
                qbox.insert("end", f"{n_ + 1}. {C.step_name(st)}")
            if sel is not None and steps:
                qbox.selection_set(max(0, min(sel, len(steps) - 1)))

        def q_save(msg="saved"):
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is not None:
                cfg_["queue"] = [dict(x) for x in steps]
            C.save_user_config({"queue": [dict(x) for x in steps]})
            qnote.config(text=msg, fg=GREEN)

        def q_sel():
            cur = qbox.curselection()
            return cur[0] if cur else None

        q_rmode = tk.StringVar(value="geto")
        q_rn = tk.StringVar(value="2")
        q_rmin = tk.StringVar(value="10")
        q_kills = tk.StringVar(value="800")

        def q_num(var, lo, hi, what):
            try:
                v = int(float(var.get() or 0))
                assert lo <= v <= hi
                return v
            except (ValueError, AssertionError):
                qnote.config(text=f"{what}: {lo} to {hi}", fg=RED)
                return None

        def q_add(kind):
            if len(steps) >= 20:
                qnote.config(text="20 steps at most", fg=RED)
                return
            if kind == "geto":
                st = {"type": "geto"}
            elif kind == "gem":
                k = q_num(q_kills, 4, 100000, "gem kills")
                if k is None:
                    return
                st = {"type": "gem", "kills": k}
            else:
                mode = q_rmode.get()
                st = {"type": "raid", "until": mode}
                if mode == "raids":
                    v = q_num(q_rn, 1, 999, "raids")
                    if v is None:
                        return
                    st["n"] = v
                elif mode == "minutes":
                    v = q_num(q_rmin, 1, 1440, "minutes")
                    if v is None:
                        return
                    st["n"] = v
            at = q_sel()
            at = len(steps) if at is None else at + 1      # (after the selected step, else at the end)
            steps.insert(at, st)
            q_refresh(at)
            q_save(f"added: {C.step_name(st)}")

        def q_move(d):
            i_ = q_sel()
            if i_ is None or not (0 <= i_ + d < len(steps)):
                return
            steps[i_], steps[i_ + d] = steps[i_ + d], steps[i_]
            q_refresh(i_ + d)
            q_save()

        def q_remove():
            i_ = q_sel()
            if i_ is None:
                qnote.config(text="click a step in the list first", fg=RED)
                return
            if len(steps) == 1:
                qnote.config(text="the queue needs at least 1 step", fg=RED)
                return
            steps.pop(i_)
            q_refresh(i_)
            q_save()

        q_refresh()
        erow_ = tk.Frame(win, bg=BG)
        erow_.pack(fill="x", padx=16, pady=(4, 0))
        pill(erow_, "Up", lambda: q_move(-1)).pack(side="left")
        pill(erow_, "Down", lambda: q_move(1)).pack(side="left", padx=6)
        pill(erow_, "Remove", q_remove).pack(side="left")
        tk.Label(win, text="Add a step (goes after the one you clicked):", bg=BG, fg=TEXT, font=f_base).pack(
            anchor="w", padx=16, pady=(8, 0))
        addrow = tk.Frame(win, bg=BG)
        addrow.pack(fill="x", padx=16, pady=(2, 0))
        pill(addrow, "+ Geto", lambda: q_add("geto"), ACCENT).pack(side="left")
        pill(addrow, "+ Raid", lambda: q_add("raid"), ACCENT).pack(side="left", padx=6)
        pill(addrow, "+ Gem", lambda: q_add("gem"), ACCENT).pack(side="left")
        tk.Label(win, text="New raid step lasts (pick this, then + Raid; every step keeps its own):", bg=BG,
                 fg=TEXT, font=f_base, wraplength=280, justify="left").pack(anchor="w", padx=16, pady=(6, 0))

        def q_radio(value, text, var=None, unit=""):
            row = tk.Frame(win, bg=BG)
            row.pack(fill="x", padx=12)
            tk.Radiobutton(row, text=text, variable=q_rmode, value=value, bg=BG, fg=TEXT, selectcolor=PANEL,
                           activebackground=BG, activeforeground=TEXT, font=f_base).pack(side="left")
            if var is not None:
                tk.Entry(row, textvariable=var, width=5, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                         highlightbackground=EDGE, highlightthickness=1, font=f_base, justify="right").pack(
                    side="left", padx=4)
                tk.Label(row, text=unit, bg=BG, fg=TEXT, font=f_base).pack(side="left")

        q_radio("geto", "until Geto is back")
        q_radio("raids", "", q_rn, "raids")
        q_radio("minutes", "", q_rmin, "minutes")
        tk.Label(win, text="A raid step never leaves in the middle of a raid: it decides on the results screen, "
                 "Retry (one more) or Return (step done).\n"
                 "• Until Geto is back: after each raid, Geto back (or back within 45s)? Return and go to him; "
                 "if not, Retry.\n"
                 "• Raids: exactly that many raids, whether Geto is back or not.\n"
                 "• Minutes: keeps starting raids until the time is up; the last raid is always finished (10 min "
                 "with 8 min raids = 2 raids).", bg=BG, fg=MUTED, font=f_base, wraplength=280,
                 justify="left").pack(anchor="w", padx=16, pady=(2, 0))
        grow_ = tk.Frame(win, bg=BG)
        grow_.pack(fill="x", padx=16, pady=(6, 0))
        tk.Label(grow_, text="New gem step:", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Entry(grow_, textvariable=q_kills, width=6, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base, justify="right").pack(side="left",
                                                                                               padx=4)
        tk.Label(grow_, text="kills (then the next step)", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        q_wait = tk.StringVar(value=str(int(float(cfgq.get("geto_wait", 60) or 0))))
        q_priv = tk.BooleanVar(value=bool(cfgq.get("queue_private")))
        wrow_ = tk.Frame(win, bg=BG)
        wrow_.pack(fill="x", padx=16, pady=(8, 0))
        tk.Label(wrow_, text="Geto dead: wait if he's back within", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Entry(wrow_, textvariable=q_wait, width=4, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base, justify="right").pack(side="left",
                                                                                               padx=4)
        tk.Label(wrow_, text="s", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Checkbutton(win, text="After a raid, rejoin my private server before Geto / gem farm (uses Auto "
                       "rejoin's link and way)", variable=q_priv, bg=BG, fg=TEXT, selectcolor=PANEL,
                       activebackground=BG, activeforeground=TEXT, font=f_base, wraplength=270, justify="left",
                       anchor="w").pack(anchor="w", padx=12, pady=(4, 0))
        srow_ = tk.Frame(win, bg=BG)
        srow_.pack(fill="x", padx=16, pady=(6, 0))

        def q_opts():
            w_ = q_num(q_wait, 0, 300, "Geto wait (seconds)")
            if w_ is None:
                return
            if q_priv.get() and not (C.SHARED.get("cfg") or {}).get("rejoin_link"):
                qnote.config(text="set your server link in Auto rejoin first", fg=RED)
                return
            changes = {"geto_wait": w_, "queue_private": bool(q_priv.get())}
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is not None:
                cfg_.update(changes)
            C.save_user_config(changes)
            qnote.config(text="saved", fg=GREEN)

        accent_btn(srow_, "Apply", q_opts).pack(side="left")
        qnote.pack(anchor="w", padx=16, pady=(4, 0))
        tk.Label(win, text="Raids: Curse City on your Auto raid tier. Geto: kills him, opens the chest, claims the "
                 "rewards; if he's dead and back later than your wait, it skips him and goes on (it remembers when "
                 "he's back). Gem: the '3 Camps (Roof/Street)' farm. After a raid you land in a public server: "
                 "tick the box to go back to your private one first. After a disconnect it rejoins and carries on "
                 "(Auto rejoin on).",
                 bg=BG, fg=MUTED, font=f_base, wraplength=280, justify="left").pack(anchor="w", padx=16, pady=(4, 0))

        # heal wait before Next Stage
        win = section(body, "HEAL WAIT (before the boss)")
        cfgh = C.SHARED.get("cfg") or {}
        heal_var = tk.StringVar(value=f"{float(cfgh.get('heal_wait', 0) or 0):g}")
        hrow = tk.Frame(win, bg=BG)
        hrow.pack(fill="x", padx=16)
        tk.Entry(hrow, textvariable=heal_var, width=5, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base).pack(side="left")
        tk.Label(hrow, text="seconds", bg=BG, fg=TEXT, font=f_base).pack(side="left", padx=(4, 8))
        hnote = tk.Label(hrow, text="", bg=BG, fg=MUTED, font=f_base)

        def apply_heal():
            try:
                value = float(heal_var.get().replace(",", ".") or 0)
                assert 0 <= value <= 60
            except (ValueError, AssertionError):
                hnote.config(text="0 to 60", fg=RED)
                return
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is not None:
                cfg_["heal_wait"] = value
            C.save_user_config({"heal_wait": value})
            C.log("Heal wait: " + ("off" if value <= 0 else f"{value:g}s before the boss"))
            hnote.config(text="saved", fg=GREEN)

        accent_btn(hrow, "Apply", apply_heal).pack(side="left")
        hnote.pack(side="left", padx=8)
        tk.Label(win, text="After stage 3's card, waits this long before Next Stage so a healer can heal the team "
                 "(any number, 0 to 60; e.g. 8 = one 8s skill). 0 = off.", bg=BG, fg=MUTED,
                 font=f_base, wraplength=280, justify="left").pack(anchor="w", padx=16)

        # chests after the boss
        win = section(body, "CHESTS (after the boss)")
        chests = tk.StringVar(value=(C.SHARED.get("cfg") or {}).get("chests", "both"))

        def set_chests():
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is None:
                return
            cfg_["chests"] = chests.get()
            C.save_user_config({"chests": chests.get()})
            C.log("Chests: " + ("both chests (E after the boss)" if chests.get() == "both"
                                else "small chest only"))

        for value, text in (("both", "Both chests"), ("small", "Small chest")):
            tk.Radiobutton(win, text=text, variable=chests, value=value, command=set_chests, bg=BG, fg=TEXT,
                           selectcolor=PANEL, activebackground=BG, activeforeground=TEXT, font=f_base,
                           anchor="w").pack(anchor="w", padx=12)

        # which gem farm F6 runs
        win = section(body, "GEM FARM (F6)")
        mode = tk.StringVar(value=(C.SHARED.get("cfg") or {}).get("farm_mode", "sway"))

        def set_mode():
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is None:
                return
            if C.FARMING:
                mode.set(cfg_.get("farm_mode", "sway"))
                C.log("Stop the farm (F6) before changing the farm mode")
                return
            cfg_["farm_mode"] = mode.get()
            C.save_user_config({"farm_mode": mode.get()})
            C.log("F6 now runs: " + {"sway": "the sway farm", "camps3": "3 Camps (Roof/Street)",
                                     "camps4": "the rooftop farm, all 4 camps"}[mode.get()])

        for value, text in (("sway", "Sway (A / D side to side)"), ("camps3", "3 Camps (Roof/Street)"),
                            ("camps4", "Rooftop: all 4 camps")):
            tk.Radiobutton(win, text=text, variable=mode, value=value, command=set_mode, bg=BG, fg=TEXT,
                           selectcolor=PANEL, activebackground=BG, activeforeground=TEXT, font=f_base,
                           anchor="w").pack(anchor="w", padx=12)
        camprow = tk.Frame(win, bg=BG)
        camprow.pack(fill="x", padx=16, pady=(6, 0))
        pill(camprow, "Set camp spots", C.start_camp_setup, ACCENT).pack(side="left")
        tk.Label(win, text="Choose the farm above first. Then click it, and in Roblox put the mouse on each camp "
                 "the log asks for and press F8. Stand on the roof with the camera all the way out first.",
                 bg=BG, fg=MUTED, font=f_base, wraplength=280, justify="left").pack(anchor="w", padx=16, pady=(4, 0))
        # street spot: every N kills, End's trip (Champion City > Curse City > gem spot) resets the gem cap
        cfgr = C.SHARED.get("cfg") or {}
        rk0 = int(cfgr.get("street_reset_kills", 0) or 0)
        reset_on = tk.BooleanVar(value=rk0 > 0)
        reset_n = tk.StringVar(value=str(rk0 or 800))
        rrow = tk.Frame(win, bg=BG)
        rrow.pack(fill="x", padx=12, pady=(8, 0))
        tk.Checkbutton(rrow, text="Street: reset every", variable=reset_on, bg=BG, fg=TEXT, selectcolor=PANEL,
                       activebackground=BG, activeforeground=TEXT, font=f_base).pack(side="left")
        tk.Entry(rrow, textvariable=reset_n, width=5, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base, justify="right").pack(side="left", padx=4)
        tk.Label(rrow, text="kills (0 = nonstop)", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        rrow2 = tk.Frame(win, bg=BG)
        rrow2.pack(fill="x", padx=16, pady=(6, 0))
        rnote = tk.Label(rrow2, text="", bg=BG, fg=MUTED, font=f_base)

        def apply_reset():
            try:
                n = int(float(reset_n.get() or 0))
                assert n == 0 or n >= 4
            except (ValueError, AssertionError):
                rnote.config(text="a number of kills (4 per camp), or 0 = nonstop", fg=RED)
                return
            value = n if reset_on.get() else 0
            if n == 0:
                reset_on.set(False)
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is not None:
                cfg_["street_reset_kills"] = value
            C.save_user_config({"street_reset_kills": value})
            C.log(f"Street reset: every {n} kills ({n // 4} camps)" if value else "Street reset: off (farms nonstop)")
            rnote.config(text="saved", fg=GREEN)

        accent_btn(rrow2, "Apply", apply_reset).pack(side="left")
        rnote.pack(side="left", padx=8)
        tk.Label(win, text="3 Camps at the street spot only. Every N kills (4 per camp) it travels Champion City > "
                 "Curse City and walks back (same as the End key), which resets the gem cap, then farms on. 0 or "
                 "unticked: it farms nonstop with no reset trip (gems per hour drop after about 800 kills: the gem cap).",
                 bg=BG, fg=MUTED, font=f_base, wraplength=280, justify="left").pack(anchor="w", padx=16, pady=(4, 0))

        # auto rejoin: Roblox disconnected / closed -> wait, open your server again, carry on
        win = section(body, "AUTO REJOIN")
        cfgj = C.SHARED.get("cfg") or {}
        rj_on = tk.BooleanVar(value=bool(cfgj.get("rejoin_on")))
        rj_wait = tk.StringVar(value=str(int(float(cfgj.get("rejoin_wait", 120) or 120))))
        rj_link = tk.StringVar(value=str(cfgj.get("rejoin_link", "")))
        rj_then = tk.StringVar(value=str(cfgj.get("rejoin_then", "same")))
        rj_every = tk.StringVar(value=str(int(float(cfgj.get("rejoin_every_min", 0) or 0))))
        rj_via = tk.StringVar(value=str(cfgj.get("rejoin_via", "browser")))
        rj_ram = tk.StringVar(value=str(cfgj.get("rejoin_ram_account", "")))
        rj_ramp = tk.StringVar(value=str(cfgj.get("rejoin_ram_password", "")))
        jrow = tk.Frame(win, bg=BG)
        jrow.pack(fill="x", padx=12)
        tk.Checkbutton(jrow, text="Rejoin after", variable=rj_on, bg=BG, fg=TEXT, selectcolor=PANEL,
                       activebackground=BG, activeforeground=TEXT, font=f_base).pack(side="left")
        tk.Entry(jrow, textvariable=rj_wait, width=5, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base, justify="right").pack(side="left", padx=4)
        tk.Label(jrow, text="seconds", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        lrow = tk.Frame(win, bg=BG)
        lrow.pack(fill="x", padx=16, pady=(6, 0))
        tk.Label(lrow, text="Server link:", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Entry(lrow, textvariable=rj_link, width=26, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base, show="•").pack(side="left", padx=6)
        tk.Label(win, text="Rejoin through:", bg=BG, fg=TEXT, font=f_base).pack(anchor="w", padx=16, pady=(6, 0))
        for value, text in (("browser", "Your browser (be signed in on roblox.com; the first time, tick "
                                        "'Always allow' when it asks to open Roblox)"),
                            ("app", "The Roblox app (only if the app itself is signed in)"),
                            ("ram", "Roblox Account Manager (its Web Server + Allow LaunchAccount Method on; "
                                    "needs the long privateServerLinkCode link)"),
                            ("login", "Saved login (advanced: for Roblox Account Manager users)")):
            tk.Radiobutton(win, text=text, variable=rj_via, value=value, bg=BG, fg=TEXT, selectcolor=PANEL,
                           activebackground=BG, activeforeground=TEXT, font=f_base, anchor="w", wraplength=270,
                           justify="left").pack(anchor="w", padx=12)
        mrow = tk.Frame(win, bg=BG)
        mrow.pack(fill="x", padx=16, pady=(4, 0))
        tk.Label(mrow, text="Account Manager account:", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Entry(mrow, textvariable=rj_ram, width=14, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base).pack(side="left", padx=6)
        prow = tk.Frame(win, bg=BG)
        prow.pack(fill="x", padx=16, pady=(4, 0))
        tk.Label(prow, text="Account Manager Webserver Password:", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Entry(prow, textvariable=rj_ramp, width=10, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base, show="•").pack(side="left", padx=6)
        srow = tk.Frame(win, bg=BG)
        srow.pack(fill="x", padx=16, pady=(4, 0))
        login_lbl = tk.Label(srow, text="", bg=BG, fg=MUTED, font=f_base)

        def show_login():
            name = C.login_name()
            login_lbl.config(text=f"Saved login: {name}" if name and name != "?" else
                             "Saved login: can't be opened on this PC" if name == "?" else "Saved login: none",
                             fg=GREEN if name and name != "?" else MUTED)

        def save_login():
            dlg = popup("Save login", 330)
            tk.Label(dlg, text="SAVED LOGIN", bg=BG, fg=ACCENT, font=f_bold).pack(anchor="w", padx=14, pady=(12, 4))
            tk.Label(dlg, text="Paste your .ROBLOSECURITY cookie. It IS your account: never send it to anyone, "
                     "not even XinRosa. The bot locks it to this PC and this Windows user (a copied file is useless "
                     "anywhere else), keeps it out of config.json, and only sends it to roblox.com.\n\n"
                     "Roblox Account Manager: right-click your account > Copy Cookie (or similar).",
                     bg=BG, fg=MUTED, font=f_base, wraplength=320, justify="left").pack(anchor="w", padx=14)
            val = tk.StringVar()
            tk.Entry(dlg, textvariable=val, width=36, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                     highlightbackground=EDGE, highlightthickness=1, font=f_base, show="•").pack(
                anchor="w", padx=14, pady=(10, 0))
            brow = tk.Frame(dlg, bg=BG)
            brow.pack(fill="x", padx=14, pady=(10, 0))
            note = tk.Label(dlg, text="", bg=BG, fg=MUTED, font=f_base, wraplength=320, justify="left")

            def go():
                text = val.get()
                val.set("")
                note.config(text="checking with Roblox...", fg=MUTED)

                def work():
                    try:
                        name = C.login_save(text)
                        msg, ok = f"saved: {name}", True
                    except Exception as exc:
                        msg, ok = f"not saved: {exc}", False

                    def done():
                        if not dlg.winfo_exists():
                            return
                        note.config(text=msg, fg=GREEN if ok else RED)
                        show_login()
                        if ok:
                            C.log(f"Auto rejoin: saved login for {msg[7:]} (locked to this PC)")
                    root.after(0, done)
                threading.Thread(target=work, daemon=True).start()

            accent_btn(brow, "Save", go).pack(side="left")
            pill(brow, "Close", dlg.destroy).pack(side="left", padx=8)
            note.pack(anchor="w", padx=14, pady=(8, 0))

        def remove_login():
            C.login_clear()
            show_login()
            C.log("Auto rejoin: saved login removed")

        login_lbl.pack(side="left")
        srow2 = tk.Frame(win, bg=BG)
        srow2.pack(fill="x", padx=16, pady=(4, 0))
        pill(srow2, "Save login", save_login, ACCENT).pack(side="left")
        pill(srow2, "Remove", remove_login).pack(side="left", padx=8)
        show_login()
        erow = tk.Frame(win, bg=BG)
        erow.pack(fill="x", padx=16, pady=(6, 0))
        tk.Label(erow, text="Also reconnect every", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Entry(erow, textvariable=rj_every, width=5, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base, justify="right").pack(side="left", padx=4)
        tk.Label(erow, text="min (0 = off)", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Label(win, text="After rejoining:", bg=BG, fg=TEXT, font=f_base).pack(anchor="w", padx=16, pady=(6, 0))
        for value, text in (("same", "Carry on (gem farm: back to the spot and farm; raid bot: back into "
                                     "Curse City on your Auto raid tier)"),
                            ("farm", "Gem farm at the street spot (also if the raid bot was on)")):
            tk.Radiobutton(win, text=text, variable=rj_then, value=value, bg=BG, fg=TEXT, selectcolor=PANEL,
                           activebackground=BG, activeforeground=TEXT, font=f_base, anchor="w", wraplength=270,
                           justify="left").pack(anchor="w", padx=12)
        arow = tk.Frame(win, bg=BG)
        arow.pack(fill="x", padx=16, pady=(6, 0))
        jnote = tk.Label(arow, text="", bg=BG, fg=MUTED, font=f_base)

        def apply_rejoin():
            try:
                wsec = int(float(rj_wait.get() or 0))
                assert 5 <= wsec <= 3600
            except (ValueError, AssertionError):
                jnote.config(text="seconds: 5 to 3600", fg=RED)
                return
            try:
                every = int(float(rj_every.get() or 0))
                assert every == 0 or 10 <= every <= 1440
            except (ValueError, AssertionError):
                jnote.config(text="reconnect every: 0, or 10 to 1440 min", fg=RED)
                return
            link = rj_link.get().strip()
            if rj_on.get() and not C.rejoin_uri(link):
                jnote.config(text="paste your private server link", fg=RED)
                return
            if rj_on.get() and rj_via.get() == "login" and not C.login_name():
                jnote.config(text="save your login first (Save login)", fg=RED)
                return
            if rj_on.get() and rj_via.get() == "ram":
                if not rj_ram.get().strip():
                    jnote.config(text="type your account name (as in Account Manager)", fg=RED)
                    return
                if "/games/" not in link:
                    jnote.config(text="Account Manager needs the long link (privateServerLinkCode=)", fg=RED)
                    return
            changes = {"rejoin_on": bool(rj_on.get()), "rejoin_wait": wsec, "rejoin_link": link,
                       "rejoin_then": rj_then.get(), "rejoin_every_min": every, "rejoin_via": rj_via.get(),
                       "rejoin_ram_account": rj_ram.get().strip(), "rejoin_ram_password": rj_ramp.get().strip()}
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is not None:
                cfg_.update(changes)
            C.save_user_config(changes)
            C.log(f"Auto rejoin: on, {wsec}s after a disconnect, {C.REJOIN_VIA.get(rj_via.get(), '')}"
                  if rj_on.get() else "Auto rejoin: off")
            jnote.config(text="saved", fg=GREEN)

        accent_btn(arow, "Apply", apply_rejoin).pack(side="left")
        jnote.pack(side="left", padx=8)
        tk.Label(win, text="When Roblox disconnects (its Disconnected / Error Code box) or closes, the bot waits this "
                 "long, closes that Roblox, opens your server link again and carries on. 3 tries. Reconnect every X "
                 "min: a fresh join now and then (Roblox uses more memory the longer it runs; gem farm for now). "
                 "Best link: open your private server's share link in the browser once and copy the long link it "
                 "turns into (it has privateServerLinkCode= in it). Your link stays on this PC only.",
                 bg=BG, fg=MUTED, font=f_base, wraplength=280, justify="left").pack(anchor="w", padx=16, pady=(4, 0))

        # auto clicker key
        win = section(body, "AUTO CLICKER")
        keyrow = tk.Frame(win, bg=BG)
        keyrow.pack(fill="x", padx=16)
        key_lbl = tk.Label(keyrow, text="Key: " + C.key_name(C.click_key()), bg=BG, fg=TEXT, font=f_bold)
        key_lbl.pack(side="left")

        def change_key():
            key_lbl.config(text="Press the new key now (Esc = cancel)...", fg=ACCENT)

            def done(name):
                root.after(0, lambda: key_lbl.config(text="Key: " + C.key_name(C.click_key()), fg=TEXT))
            C.capture_click_key(done)

        pill(keyrow, "Change", change_key, ACCENT).pack(side="left", padx=10)
        cfg0 = C.SHARED.get("cfg") or {}
        times0 = int(cfg0.get("autoclick_times", 0) or 0)
        ms0 = int(round(float(cfg0.get("autoclick_ms", 100))))
        rep = tk.StringVar(value="times" if times0 > 0 else "until")
        times = tk.StringVar(value=str(times0 or 1))
        r1 = tk.Frame(win, bg=BG)
        r1.pack(fill="x", padx=12, pady=(8, 0))
        radio_kw = dict(variable=rep, bg=BG, fg=TEXT, selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
                        font=f_base)
        tk.Radiobutton(r1, text="Repeat", value="times", **radio_kw).pack(side="left")
        entry_kw = dict(bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat", highlightbackground=EDGE,
                        highlightthickness=1, font=f_base, justify="right")
        tk.Entry(r1, textvariable=times, width=6, **entry_kw).pack(side="left", padx=4)
        tk.Label(r1, text="times", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        tk.Radiobutton(win, text="Repeat until stopped", value="until", **radio_kw).pack(anchor="w", padx=12)
        r3 = tk.Frame(win, bg=BG)
        r3.pack(fill="x", padx=16, pady=(6, 0))
        tk.Label(r3, text="Interval:", bg=BG, fg=TEXT, font=f_base).pack(side="left", padx=(0, 6))
        parts = [tk.StringVar(value=str(v)) for v in (ms0 // 3600000, ms0 // 60000 % 60, ms0 // 1000 % 60, ms0 % 1000)]
        for var, unit, wdt in zip(parts, ("h", "m", "s", "ms"), (3, 3, 3, 5)):
            tk.Entry(r3, textvariable=var, width=wdt, **entry_kw).pack(side="left")
            tk.Label(r3, text=unit, bg=BG, fg=MUTED, font=f_base).pack(side="left", padx=(2, 6))
        r4 = tk.Frame(win, bg=BG)
        r4.pack(fill="x", padx=16, pady=(8, 0))
        cps_note = tk.Label(r4, text="", bg=BG, fg=MUTED, font=f_base)

        def apply_clicker():
            try:
                h, m, sec, ms = (int(float(v.get() or 0)) for v in parts)
                total = ((h * 60 + m) * 60 + sec) * 1000 + ms
                assert total >= 20 and min(h, m, sec, ms) >= 0
                n = int(times.get() or 0) if rep.get() == "times" else 0
                assert rep.get() == "until" or n >= 1
            except (ValueError, AssertionError):
                cps_note.config(text="interval at least 20 ms, times at least 1", fg=RED)
                return
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is not None:
                cfg_["autoclick_ms"], cfg_["autoclick_times"] = total, n
            C.save_user_config({"autoclick_ms": total, "autoclick_times": n})
            C.log(f"Auto clicker: every {total} ms, " + (f"{n} clicks" if n else "until stopped"))
            cps_note.config(text="saved", fg=GREEN)

        accent_btn(r4, "Apply", apply_clicker).pack(side="left")
        cps_note.pack(side="left", padx=8)
        tk.Label(win, text="Clicks where your mouse is, only while Roblox is in front. Press the key again to stop. "
                 "Hold Ctrl / Alt / Shift with it for a combo.", bg=BG, fg=MUTED, font=f_base, wraplength=280,
                 justify="left").pack(anchor="w", padx=16, pady=(4, 0))

        # Discord webhook: updates (stats + screenshot) to your own channel
        win = section(body, "DISCORD WEBHOOK")
        cfgw = C.SHARED.get("cfg") or {}
        url_var = tk.StringVar(value=cfgw.get("webhook_url", ""))
        wrow = tk.Frame(win, bg=BG)
        wrow.pack(fill="x", padx=16)
        tk.Entry(wrow, textvariable=url_var, width=30, show="•", bg=PANEL, fg=TEXT, insertbackground=TEXT,
                 relief="flat", highlightbackground=EDGE, highlightthickness=1, font=f_base).pack(side="left", ipady=2)
        wmode = tk.StringVar(value=cfgw.get("webhook_mode", "raids"))
        wraids = tk.StringVar(value=str(cfgw.get("webhook_raids", 5)))
        wmins = tk.StringVar(value=str(cfgw.get("webhook_minutes", 30)))
        wshot = tk.BooleanVar(value=bool(cfgw.get("webhook_shot", True)))
        walert = tk.BooleanVar(value=bool(cfgw.get("webhook_alerts", True)))
        wr1 = tk.Frame(win, bg=BG)
        wr1.pack(fill="x", padx=12, pady=(6, 0))
        wkw = dict(variable=wmode, bg=BG, fg=TEXT, selectcolor=PANEL, activebackground=BG, activeforeground=TEXT,
                   font=f_base)
        tk.Radiobutton(wr1, text="Every", value="raids", **wkw).pack(side="left")
        tk.Entry(wr1, textvariable=wraids, width=4, **entry_kw).pack(side="left", padx=4)
        tk.Label(wr1, text="raids", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        wr2 = tk.Frame(win, bg=BG)
        wr2.pack(fill="x", padx=12)
        tk.Radiobutton(wr2, text="Every", value="minutes", **wkw).pack(side="left")
        tk.Entry(wr2, textvariable=wmins, width=4, **entry_kw).pack(side="left", padx=4)
        tk.Label(wr2, text="minutes", bg=BG, fg=TEXT, font=f_base).pack(side="left")
        ckw = dict(bg=BG, fg=TEXT, selectcolor=PANEL, activebackground=BG, activeforeground=TEXT, font=f_base)
        tk.Checkbutton(win, text="Include a screenshot", variable=wshot, **ckw).pack(anchor="w", padx=12)
        tk.Checkbutton(win, text="Alert: 3 losses in a row / stuck 15 min", variable=walert, **ckw).pack(anchor="w",
                                                                                                         padx=12)
        wr3 = tk.Frame(win, bg=BG)
        wr3.pack(fill="x", padx=16, pady=(6, 0))
        wnote = tk.Label(wr3, text="", bg=BG, fg=MUTED, font=f_base)

        def apply_webhook(test=False):
            url = url_var.get().strip()
            if url and not C.webhook_ok(url):
                wnote.config(text="not a Discord webhook URL", fg=RED)
                return
            try:
                n_r = max(1, int(float(wraids.get() or 5)))
                n_m = max(1, int(float(wmins.get() or 30)))
            except ValueError:
                wnote.config(text="raids / minutes: numbers", fg=RED)
                return
            changes = {"webhook_url": url, "webhook_mode": wmode.get(), "webhook_raids": n_r,
                       "webhook_minutes": n_m, "webhook_shot": bool(wshot.get()),
                       "webhook_alerts": bool(walert.get())}
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is not None:
                cfg_.update(changes)
            C.save_user_config(changes)
            if test:
                threading.Thread(target=C.webhook_test, daemon=True).start()
                wnote.config(text="saved - test sent", fg=GREEN)
            else:
                C.log("Webhook: " + ("off (no URL)" if not url else f"every {n_r} raids" if wmode.get() == "raids"
                                     else f"every {n_m} minutes"))
                wnote.config(text="saved", fg=GREEN)

        accent_btn(wr3, "Apply", apply_webhook).pack(side="left")
        pill(wr3, "Test", lambda: apply_webhook(test=True)).pack(side="left", padx=8)
        wnote.pack(side="left")
        tk.Label(win, text="Discord: your channel > Edit Channel > Integrations > Webhooks > New Webhook > Copy URL, "
                 "paste it here. Keep the URL private (anyone with it can post there).", bg=BG, fg=MUTED,
                 font=f_base, wraplength=280, justify="left").pack(anchor="w", padx=16, pady=(4, 0))
        tk.Frame(body, bg=BG, height=14).pack()

    def open_cards():
        body = popup("Card priority", 600)
        body.geometry(f"440x{min(700, body.winfo_screenheight() - 90)}")
        win = section(body, "CARD PRIORITY")
        tk.Label(win, text="The bot picks the highest card on this list. If none of them is offered, it picks a random one.",
                 bg=BG, fg=MUTED, font=f_base, wraplength=370, justify="left").pack(anchor="w", padx=16, pady=(0, 8))
        cfg = C.SHARED.get("cfg")
        words = {k[0]: list(k[1]) for k in C.KNOWN_CARDS}
        info = {k[0]: k[2] for k in C.KNOWN_CARDS}
        try:  # the text the game really shows (saved by the bot when it saw the card) beats the list's own
            for n, t in json.loads(C.CARD_TEXTS_FILE.read_text(encoding="utf-8")).items():
                if n in info:
                    info[n] = "From the game: " + t
        except Exception:
            pass
        user = C.load_user_config() or {}
        custom = [n for n in user.get("custom_cards", []) if isinstance(n, str) and n.strip()]
        for c in (cfg["cards"] if cfg else []):  # cards already on the list that the built-in list doesn't know
            if c["name"] not in words and c["name"] not in custom:
                custom.append(c["name"])
        for n in custom:
            if n not in words:
                words[n] = [n.lower()]
                info[n] = "Added by name: picked when its name shows on the card."
        names = list(words)
        chosen = [c["name"] for c in cfg["cards"] if c["name"] in words] if cfg else []

        def make_list(parent, title):
            tk.Label(parent, text=title, bg=BG, fg=TEXT, font=f_bold).pack(anchor="w")
            lb = tk.Listbox(parent, height=6, bg=PANEL, fg=TEXT, selectbackground=ACCENT, selectforeground=BG,
                            relief="flat", highlightbackground=EDGE, highlightthickness=1, activestyle="none",
                            font=f_base, exportselection=False)
            lb.pack(fill="x", pady=(2, 8))
            return lb

        top_lb = make_list(win, "Priority  (best first)")
        low_lb = make_list(win, "Not used  (random)")
        for w in (top_lb, low_lb):
            w.pack_configure(padx=16)
        desc = tk.Label(win, text="", bg=BG, fg=MUTED, font=f_base, wraplength=370, justify="left", height=2, anchor="nw")
        desc.pack(fill="x", padx=16)
        note = tk.Label(win, text="", bg=BG, fg=MUTED, font=f_base)

        def fill():
            top_lb.delete(0, "end")
            low_lb.delete(0, "end")
            for n in chosen:
                top_lb.insert("end", f"{chosen.index(n) + 1}.  {n}")
            for n in names:
                if n not in chosen:
                    low_lb.insert("end", n)

        def picked(lb, from_top):
            sel = lb.curselection()
            if not sel:
                return None
            return chosen[sel[0]] if from_top else [n for n in names if n not in chosen][sel[0]]

        def show_info(from_top):
            def handler(_e):
                n = picked(top_lb if from_top else low_lb, from_top)
                if n:
                    desc.config(text=info.get(n, ""))
            return handler

        top_lb.bind("<<ListboxSelect>>", show_info(True))
        low_lb.bind("<<ListboxSelect>>", show_info(False))

        def move(delta):
            sel = top_lb.curselection()
            if not sel:
                return
            i = sel[0]
            j = i + delta
            if 0 <= j < len(chosen):
                chosen[i], chosen[j] = chosen[j], chosen[i]
                fill()
                top_lb.selection_set(j)
                note.config(text="not saved yet", fg=ACCENT)

        def remove():
            n = picked(top_lb, True)
            if n:
                chosen.remove(n)
                fill()
                note.config(text="not saved yet", fg=ACCENT)

        def add():
            n = picked(low_lb, False)
            if n:
                chosen.append(n)
                fill()
                note.config(text="not saved yet", fg=ACCENT)

        def save():
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is None:
                return
            new = [{"name": n, "words": list(words[n])} for n in chosen]
            cfg_["cards"] = new
            C.save_user_config({"cards": new})
            C.log("Card priority is now: " + (" > ".join(n.split(" (")[0] for n in chosen) or "(empty)") + " > random")
            note.config(text="saved", fg=GREEN)

        def reset():
            chosen[:] = [c["name"] for c in C.logic.DEFAULT_CONFIG["cards"] if c["name"] in names]
            fill()
            note.config(text="not saved yet", fg=ACCENT)

        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=16, pady=(6, 0))
        for text, cmd in (("▲ Up", lambda: move(-1)), ("▼ Down", lambda: move(1)), ("Remove ↓", remove), ("Add ↑", add)):
            pill(bar, text, cmd).pack(side="left", padx=(0, 6))
        bar2 = tk.Frame(win, bg=BG)
        bar2.pack(fill="x", padx=16, pady=(10, 0))
        accent_btn(bar2, "Save", save, padx=18).pack(side="left")
        pill(bar2, "Reset", reset).pack(side="left", padx=8)
        note.pack(in_=bar2, side="left", padx=6)

        # add a card that isn't in the lists yet, by its name as the game shows it
        win = section(body, "ADD A CARD")
        addrow = tk.Frame(win, bg=BG)
        addrow.pack(fill="x", padx=16)
        new_name = tk.StringVar()
        entry = tk.Entry(addrow, textvariable=new_name, width=24, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                         relief="flat", highlightbackground=EDGE, highlightthickness=1, font=f_base)
        entry.pack(side="left", ipady=3)

        def save_custom():
            C.save_user_config({"custom_cards": [n for n in names if n not in info or
                                                 info[n].startswith("Added by name")]})

        def add_by_name(_e=None):
            n = " ".join(new_name.get().split()).title()
            if len(n) < 3:
                note.config(text="type the card's name", fg=RED)
                return
            if any(n.lower() == x.lower() for x in names):
                note.config(text="that card is already there", fg=RED)
                return
            words[n] = [n.lower()]
            info[n] = "Added by name: picked when its name shows on the card."
            names.append(n)
            chosen.append(n)
            save_custom()
            new_name.set("")
            fill()
            note.config(text="added - press Save", fg=ACCENT)

        def delete_custom():
            n = picked(low_lb, False) or picked(top_lb, True)
            if not n or not info.get(n, "").startswith("Added by name"):
                note.config(text="only cards you added can be deleted", fg=RED)
                return
            names.remove(n)
            if n in chosen:
                chosen.remove(n)
            save_custom()
            fill()
            note.config(text="deleted - press Save", fg=ACCENT)

        entry.bind("<Return>", add_by_name)
        pill(addrow, "Add", add_by_name, ACCENT).pack(side="left", padx=8)
        pill(addrow, "Delete", delete_custom).pack(side="left")
        tk.Label(win, text="Type it exactly like the card shows it, e.g. Giant Slayer. Added cards go to the bottom "
                 "of the priority list.", bg=BG, fg=MUTED, font=f_base, wraplength=370, justify="left").pack(
                 anchor="w", padx=16, pady=(4, 0))
        fill()

    def open_guide():
        body = popup("Guide", 460)
        win = section(body, "GUIDE")
        steps = ("1.  Open Roblox (1920x1080 works best), join Anime Champions X and start the raid yourself.\n\n"
                 "2.  Press the big power button (or F7 from any window). The bot takes over.\n\n"
                 "3.  Press it again, or F7, to stop at once. While it is ON it uses your keyboard and mouse: leave the PC alone.\n\n"
                 "4.  F6 starts and stops the gem farm (Tune picks which one).\n\n"
                 "5.  Ctrl+K (change it in Tune) turns the auto clicker on/off (clicks where your mouse is, only in Roblox).\n\n"
                 "6.  Path (the button with the arrow): Default (New), or Default (Old) if New doesn't work well for you "
                 "(Curse City). It applies from the next raid. Marines is the same for both.\n\n"
                 "If something goes wrong, send the lines in the log (or champions.log) to XinRosa.")
        tk.Label(win, text=steps, bg=BG, fg=TEXT, font=f_base, wraplength=300, justify="left").pack(anchor="w", padx=14,
                                                                                                   pady=(0, 4))

    # Path: which Curse City path the bot plays (Marines is the same for both). Click it: a list opens.
    PATHS = (("new", "Default (New)", "Default (New)"), ("1", "Default (Old)", "Default (Old)"))

    def route_text():
        cfg = C.SHARED.get("cfg") or {}
        cur = "1" if str(cfg.get("path", "new")) == "1" else "new"
        return next(short for key, short, _ in PATHS if key == cur) + "  ▾"

    def set_path(key):
        cfg = C.SHARED.get("cfg")
        if cfg is None:
            return
        cfg["path"] = key
        C.save_user_config({"path": key})
        route_chip.set(text=route_text())
        C.log("Curse City: " + ("Default (Old)" if key == "1" else "Default (New)")
              + (": from the next raid" if C.ENABLED else ""))

    path_menu = tk.Menu(root, tearoff=0, bg=PANEL, fg=TEXT, activebackground=ACCENT, activeforeground=BG,
                        font=f_base, bd=0)
    for key, _short, long_ in PATHS:
        path_menu.add_command(label=long_, command=lambda k=key: set_path(k))

    def open_paths():
        path_menu.tk_popup(route_chip.winfo_rootx(), route_chip.winfo_rooty() + route_chip.winfo_height())

    route_chip = RPill(chips, route_text(), f_bold, open_paths, fg=ACCENT)
    route_chip.pack(side="left", padx=(8, 0))

    RPill(chips, "⚙ Tune", f_bold, open_settings, fg=ACCENT).pack(side="right")
    RPill(chips, "★ Cards", f_bold, open_cards, fg=ACCENT2).pack(side="right", padx=(0, 8))
    RPill(chips, "? Guide", f_bold, open_guide).pack(side="right", padx=(0, 8))

    def refresh():
        try:
            refresh_now()
        except Exception as exc:   # (never let one bad update stop the window from updating)
            try:
                C.log(f"!! window update: {type(exc).__name__}: {exc}")
            except Exception:
                pass
        root.after(400, refresh)

    def refresh_now():
        for fit in list(BOX_FITS):   # (rounded cards: follow their contents' height; drop closed windows' ones)
            try:
                if fit() is False:
                    BOX_FITS.remove(fit)
            except tk.TclError:
                BOX_FITS.remove(fit)
        try:
            while True:
                add_line(*C.GUI_LOG.get_nowait())
        except queue.Empty:
            pass
        brain, cfg, stats = C.SHARED.get("brain"), C.SHARED.get("cfg"), C.SHARED.get("stats") or {}
        ready = bool(C.SHARED.get("ready"))
        on = bool(C.ENABLED)
        col = GREEN if on else ACCENT
        power.itemconfig(arc, outline=col)
        power.itemconfig(bar, fill=col)
        power.itemconfig(ring, outline=col if on else EDGE)
        if not ready:
            caption.config(text="Loading the screen reader...", fg=MUTED)
        else:
            caption.config(text="RUNNING  -  click to stop" if on else "READY  -  click to start", fg=GREEN if on else TEXT)
        farm_chip.set(fg=GREEN if getattr(C, "FARMING", False) else TEXT)
        route_chip.set(text=route_text())
        if not ready:
            state_pill.set(text="LOADING", fg=MUTED, fill=PANEL, edge=CARD_EDGE)
        elif on:
            state_pill.set(text="RUNNING", fg=GREEN, fill="#11301F", edge="#1F6B47")
        else:
            state_pill.set(text="READY", fg=ACCENT, fill="#33270F", edge="#5A4215")
        current, now_text = None, "off"
        if brain is not None:
            stage = brain.stage
            hud = C.SHARED.get("hud") or {}
            area = hud.get("area")
            if on:
                now_text = "waiting for the raid" if stage is None else "Boss" if stage == "boss" else f"Stage {stage}"
                if isinstance(stage, int) and area:
                    now_text += f"  ·  area {area[0]}/{area[1]}"
                current = 3 if stage == "boss" else (min(stage, 3) - 1 if isinstance(stage, int) and stage >= 1 else None)
            values["RAIDS DONE"].config(text=str(brain.runs))
            values["ALL TIME"].config(text=str(stats.get("raids", 0)))
            if on:
                if run_since[0] is None:
                    run_since[0] = time.time()
                secs = int(time.time() - run_since[0])
                values["RUNTIME"].config(text=f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}")
            else:
                run_since[0] = None
            last = brain.last_run_seconds
            values["LAST RAID"].config(text=f"{int(last // 60)}m{int(last % 60):02d}s" if last else "-")
            now_v, all_v = wl_numbers(brain.session), wl_numbers(stats)
            for name, a, b in zip(("WINS", "LOSSES", "WIN %", "RAIDS / HOUR", "AVG RAID"), now_v, all_v):
                wl_vals[name][0].config(text=a)
                wl_vals[name][1].config(text=f"all time {b}")
            sw, sl = brain.session.get("wins", 0), brain.session.get("losses", 0)
            ratio.delete("all")
            ratio.create_line(3, 3, 75, 3, fill=EDGE, width=5, capstyle="round")
            if sw + sl:
                split = 3 + 72 * sw / (sw + sl)
                if sl:
                    ratio.create_line(max(3, split), 3, 75, 3, fill=RED, width=5, capstyle="round")
                if sw:
                    ratio.create_line(3, 3, split, 3, fill=GREEN, width=5, capstyle="round")
            now_x, all_x = extra_numbers(brain.session), extra_numbers(stats)
            for name, (v, a) in mini.items():
                if name == "GEMS / HOUR":
                    rate, sub = C.gems_display()
                    v.config(text=rate)
                    a.config(text=sub)
                    continue
                v.config(text=str(now_x[name]))
                a.config(text=f"all time {all_x[name]}")
        total = getattr(brain, "raid_total", None) if brain is not None else None
        raid_label.config(text=RAIDS.get(total, "Curse City / Marines") if on else "Curse City / Marines")
        draw_track(current, now_text)

    def close():
        if C.ENABLED:
            C.STOP.set()
            time.sleep(0.3)
        root.destroy()
        os._exit(0)

    root.protocol("WM_DELETE_WINDOW", close)
    refresh()
    root.mainloop()


if __name__ == "__main__":
    main()
