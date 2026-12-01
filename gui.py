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
W, H = 660, 610


def rounded(cv, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
           x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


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
    root.geometry(f"{W}x{H}")
    root.minsize(W, H)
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
    head.pack(fill="x", padx=18, pady=(10, 0))
    tk.Label(head, text="Champions Raid Bot", bg=BG, fg=TEXT, font=f_title).pack(side="left")
    raid_label = tk.Label(head, text=f"  v{VERSION}  ·  Curse City / Marines", bg=BG, fg=MUTED, font=f_base)
    raid_label.pack(side="left", pady=(4, 0))
    RAIDS = {3: "Curse City", 4: "Marines"}  # (told apart by the area counter: 1/3 or 1/4)

    def pill(parent, text, command, fg=TEXT):
        b = tk.Label(parent, text=text, bg=PANEL, fg=fg, font=f_bold, padx=14, pady=4, cursor="hand2",
                     highlightbackground=EDGE, highlightthickness=1)
        b.bind("<Button-1>", lambda _e: command())
        b.bind("<Enter>", lambda _e: b.config(bg=EDGE))
        b.bind("<Leave>", lambda _e: b.config(bg=PANEL))
        return b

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

    def tile(r, c, title, accent):
        box = tk.Frame(tiles, bg=PANEL, highlightbackground=EDGE, highlightthickness=1)
        box.grid(row=r, column=c, sticky="nsew", padx=4, pady=4)
        tk.Frame(box, bg=accent, width=4).pack(side="left", fill="y")
        inner = tk.Frame(box, bg=PANEL)
        inner.pack(side="left", padx=10, pady=6)
        tk.Label(inner, text=title, bg=PANEL, fg=MUTED, font=f_small).pack(anchor="w")
        v = tk.Label(inner, text="-", bg=PANEL, fg=TEXT, font=f_big)
        v.pack(anchor="w")
        values[title] = v

    tile(0, 0, "RAIDS DONE", ACCENT)
    tile(0, 1, "ALL TIME", ACCENT2)
    tile(1, 0, "RUNTIME", ACCENT2)
    tile(1, 1, "LAST RAID", ACCENT)
    run_since = [None]

    # --- win / loss: this session (big) and all time (small, under it) ---
    wl = tk.Frame(root, bg=PANEL, highlightbackground=EDGE, highlightthickness=1)
    wl.pack(fill="x", padx=18, pady=(10, 0))
    tk.Frame(wl, bg=GREEN, width=4).pack(side="left", fill="y")
    f_mid = tkfont.Font(family=FONT, size=15, weight="bold")
    wl_vals = {}
    reset_lbl = tk.Label(wl, text="↺ Reset", bg=PANEL, fg=MUTED, font=f_small, cursor="hand2", padx=10)
    reset_lbl.pack(side="right", anchor="n", pady=6)  # (packed first so the five cells leave room for it)
    for i, (name, col) in enumerate((("WINS", GREEN), ("LOSSES", RED), ("WIN %", TEXT),
                                     ("RAIDS / HOUR", TEXT), ("AVG RAID", TEXT))):
        cell = tk.Frame(wl, bg=PANEL)
        cell.pack(side="left", fill="x", expand=True, padx=(10, 4), pady=6)
        tk.Label(cell, text=name, bg=PANEL, fg=MUTED, font=f_small).pack(anchor="w")
        big = tk.Label(cell, text="-", bg=PANEL, fg=col, font=f_mid)
        big.pack(anchor="w")
        small = tk.Label(cell, text="all time -", bg=PANEL, fg=MUTED, font=f_small)
        small.pack(anchor="w")
        wl_vals[name] = (big, small)

    WL_KEYS = ("wins", "losses", "timeouts", "raid_secs", "timed", "cycle_secs", "cycles")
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
    all_box = values["ALL TIME"].master.master
    all_lbl = tk.Label(all_box, text="↺", bg=PANEL, fg=MUTED, font=f_small, cursor="hand2", padx=8)
    all_lbl.pack(side="right", anchor="n", pady=4)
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

    # --- chips row: gem farm, settings, guide ---
    chips = tk.Frame(root, bg=BG)
    chips.pack(fill="x", padx=18, pady=(8, 0))
    farm_chip = tk.Label(chips, text="◇ Gem farm  F6", bg=PANEL, fg=TEXT, font=f_bold, padx=14, pady=4,
                         highlightbackground=EDGE, highlightthickness=1)
    farm_chip.pack(side="left")

    # --- log ---
    edge = tk.Frame(root, bg=EDGE, padx=1, pady=1)
    edge.pack(fill="both", expand=True, padx=18, pady=(10, 16))
    lg = tk.Frame(edge, bg=PANEL)
    lg.pack(fill="both", expand=True)
    box = tk.Text(lg, bg=PANEL, fg=TEXT, font=f_mono, relief="flat", wrap="word", state="disabled", padx=8, pady=6,
                  height=9, highlightthickness=0)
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
        tag = "err" if msg.startswith("!!") else "good" if ("Raid #" in msg and "done" in msg) or msg.startswith("Bot is ON") \
            else "card" if msg.startswith(("Card picked", "Cards:")) else ""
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
        win = popup("Tune", 890)
        tk.Label(win, text="WALKING SPEED", bg=BG, fg=ACCENT, font=f_bold).pack(anchor="w", padx=16, pady=(16, 2))
        tk.Label(win, text="1.0 = as recorded.  1.1 = walks 10% longer (slow character).  0.9 = shorter.",
                 bg=BG, fg=MUTED, font=f_base, wraplength=320, justify="left").pack(anchor="w", padx=16)
        row = tk.Frame(win, bg=BG)
        row.pack(fill="x", padx=16, pady=8)
        speed = tk.StringVar(value="1.0")
        cfg = C.SHARED.get("cfg")
        if cfg:
            speed.set(f"{cfg.get('walk_scale', 1.0):g}")
        tk.Entry(row, textvariable=speed, width=7, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightbackground=EDGE, highlightthickness=1, font=f_base).pack(side="left")
        note = tk.Label(row, text="", bg=BG, fg=MUTED, font=f_base)

        def apply_speed():
            try:
                value = float(speed.get().replace(",", "."))
                assert 0.3 <= value <= 3
            except (ValueError, AssertionError):
                note.config(text="a number from 0.3 to 3", fg=RED)
                return
            cfg_ = C.SHARED.get("cfg")
            if cfg_ is None:
                return
            cfg_["walk_scale"] = value
            C.save_user_config({"walk_scale": value})
            C.log(f"Walking times are now x{value:g}")
            note.config(text="saved", fg=GREEN)

        tk.Button(row, text="Apply", command=apply_speed, bg=ACCENT, fg=BG, relief="flat", bd=0, padx=12,
                  font=f_bold, cursor="hand2").pack(side="left", padx=8)
        note.pack(side="left")

        # which gem farm F6 runs
        tk.Label(win, text="GEM FARM (F6)", bg=BG, fg=ACCENT, font=f_bold).pack(anchor="w", padx=16, pady=(16, 2))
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
            C.log("F6 now runs: " + {"sway": "the sway farm", "camps3": "the rooftop farm, 3 camps",
                                     "camps4": "the rooftop farm, all 4 camps"}[mode.get()])

        for value, text in (("sway", "Sway (A / D side to side)"), ("camps3", "Rooftop: 3 camps (no single mob)"),
                            ("camps4", "Rooftop: all 4 camps")):
            tk.Radiobutton(win, text=text, variable=mode, value=value, command=set_mode, bg=BG, fg=TEXT,
                           selectcolor=PANEL, activebackground=BG, activeforeground=TEXT, font=f_base,
                           anchor="w").pack(anchor="w", padx=12)
        camprow = tk.Frame(win, bg=BG)
        camprow.pack(fill="x", padx=16, pady=(6, 0))
        pill(camprow, "Set camp spots", C.start_camp_setup, ACCENT).pack(side="left")
        tk.Label(win, text="Choose the farm above first. Then click it, and in Roblox put the mouse on each camp "
                 "the log asks for and press F8. Stand on the roof with the camera all the way out first.",
                 bg=BG, fg=MUTED, font=f_base, wraplength=320, justify="left").pack(anchor="w", padx=16, pady=(4, 0))

        # auto clicker key
        tk.Label(win, text="AUTO CLICKER", bg=BG, fg=ACCENT, font=f_bold).pack(anchor="w", padx=16, pady=(16, 2))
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

        tk.Button(r4, text="Apply", command=apply_clicker, bg=ACCENT, fg=BG, relief="flat", bd=0, padx=12,
                  font=f_bold, cursor="hand2").pack(side="left")
        cps_note.pack(side="left", padx=8)
        tk.Label(win, text="Clicks where your mouse is, only while Roblox is in front. Press the key again to stop. "
                 "Hold Ctrl / Alt / Shift with it for a combo.", bg=BG, fg=MUTED, font=f_base, wraplength=320,
                 justify="left").pack(anchor="w", padx=16, pady=(4, 0))

        # Discord webhook: updates (stats + screenshot) to your own channel
        tk.Label(win, text="DISCORD WEBHOOK", bg=BG, fg=ACCENT, font=f_bold).pack(anchor="w", padx=16, pady=(16, 2))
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

        tk.Button(wr3, text="Apply", command=apply_webhook, bg=ACCENT, fg=BG, relief="flat", bd=0, padx=12,
                  font=f_bold, cursor="hand2").pack(side="left")
        pill(wr3, "Test", lambda: apply_webhook(test=True)).pack(side="left", padx=8)
        wnote.pack(side="left")
        tk.Label(win, text="Discord: your channel > Edit Channel > Integrations > Webhooks > New Webhook > Copy URL, "
                 "paste it here. Keep the URL private (anyone with it can post there).", bg=BG, fg=MUTED,
                 font=f_base, wraplength=320, justify="left").pack(anchor="w", padx=16, pady=(4, 0))

    def open_cards():
        win = popup("Card priority", 600)
        win.geometry("440x600")
        tk.Label(win, text="CARD PRIORITY", bg=BG, fg=ACCENT, font=f_bold).pack(anchor="w", padx=16, pady=(14, 0))
        tk.Label(win, text="The bot picks the highest card on this list. If none of them is offered, it picks a random one.",
                 bg=BG, fg=MUTED, font=f_base, wraplength=400, justify="left").pack(anchor="w", padx=16, pady=(2, 8))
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
        desc = tk.Label(win, text="", bg=BG, fg=MUTED, font=f_base, wraplength=400, justify="left", height=2, anchor="nw")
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
        tk.Button(bar2, text="Save", command=save, bg=ACCENT, fg=BG, relief="flat", bd=0, padx=18, pady=4,
                  font=f_bold, cursor="hand2").pack(side="left")
        pill(bar2, "Reset", reset).pack(side="left", padx=8)
        note.pack(in_=bar2, side="left", padx=6)

        # add a card that isn't in the lists yet, by its name as the game shows it
        tk.Label(win, text="ADD A CARD", bg=BG, fg=ACCENT, font=f_bold).pack(anchor="w", padx=16, pady=(14, 2))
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
                 "of the priority list.", bg=BG, fg=MUTED, font=f_base, wraplength=400, justify="left").pack(
                 anchor="w", padx=16, pady=(4, 0))
        fill()

    def open_guide():
        win = popup("Guide", 400)
        steps = ("1.  Open Roblox (1920x1080 works best), join Anime Champions X and start the raid yourself.\n\n"
                 "2.  Press the big power button (or F7 from any window). The bot takes over.\n\n"
                 "3.  Press it again, or F7, to stop at once. While it is ON it uses your keyboard and mouse: leave the PC alone.\n\n"
                 "4.  F6 starts and stops the gem farm (Tune picks which one).\n\n"
                 "5.  Ctrl+K (change it in Tune) turns the auto clicker on/off (clicks where your mouse is, only in Roblox).\n\n"
                 "6.  Path (the button with the arrow): Default, or Path 2 if Default doesn't work well for you (Curse City). "
                 "It applies from the next raid. Marines is the same for both.\n\n"
                 "If something goes wrong, send the lines in the log (or champions.log) to XinRosa.")
        tk.Label(win, text=steps, bg=BG, fg=TEXT, font=f_base, wraplength=320, justify="left").pack(anchor="w", padx=16, pady=16)

    # Path: which Curse City path the bot plays (Marines is the same for both). Click it: a list opens.
    PATHS = (("1", "Default", "Default"), ("2", "Path 2", "Path 2"))

    def route_text():
        cfg = C.SHARED.get("cfg") or {}
        cur = str(cfg.get("path", "1"))
        return next((short for key, short, _ in PATHS if key == cur), "Default") + "  ▾"

    def set_path(key):
        cfg = C.SHARED.get("cfg")
        if cfg is None:
            return
        cfg["path"] = key
        C.save_user_config({"path": key})
        route_chip.config(text=route_text())
        C.log("Curse City: " + ("Default path" if key == "1" else "Path 2")
              + (": from the next raid" if C.ENABLED else ""))

    path_menu = tk.Menu(root, tearoff=0, bg=PANEL, fg=TEXT, activebackground=ACCENT, activeforeground=BG,
                        font=f_base, bd=0)
    for key, _short, long_ in PATHS:
        path_menu.add_command(label=long_, command=lambda k=key: set_path(k))

    def open_paths():
        path_menu.tk_popup(route_chip.winfo_rootx(), route_chip.winfo_rooty() + route_chip.winfo_height())

    route_chip = pill(chips, route_text(), open_paths, ACCENT)
    route_chip.pack(side="left", padx=(8, 0))

    pill(chips, "⚙ Tune", open_settings, ACCENT).pack(side="right")
    pill(chips, "★ Cards", open_cards, ACCENT2).pack(side="right", padx=(8, 0))
    pill(chips, "? Guide", open_guide).pack(side="right", padx=8)

    def refresh():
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
        farm_chip.config(fg=GREEN if getattr(C, "FARMING", False) else TEXT)
        if route_chip.cget("text") != route_text():
            route_chip.config(text=route_text())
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
        total = getattr(brain, "raid_total", None) if brain is not None else None
        raid_label.config(text=f"  v{VERSION}  ·  " + (RAIDS.get(total, "Curse City / Marines") if on else
                                                       "Curse City / Marines"))
        draw_track(current, now_text)
        root.after(400, refresh)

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
