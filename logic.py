"""The thinking part of the Anime Champions raid bot: reads what's on the screen (as text lines + a few numbers)
and says what to do next. No Windows, no screen, no mouse in here, so it can be tested on its own.

A screen is described by an Observation:
    lines   the text found on the whole window: [(text, (x0, y0, x1, y1)), ...]
    hud     what the top bar says (see parse_hud): title, enemies left, area counter
    size    (width, height) of the window's picture
    green() / yellow()   find the green "Next Stage" / yellow "Retry" button by its colour: (x, y) or None

The Brain answers each look with a list of actions:
    ("click", (x, y), "what")      click there
    ("walk", [("w", 2.9), ...], "what")   hold each key for that many seconds, one after the other
    ("press", "e", "what")         tap a key
"""
import copy
import random
import re
import time
from difflib import SequenceMatcher

DEFAULT_CONFIG = {
    "tick": 0.7,                  # seconds between looks at the screen
    # Discord webhook (your own channel): stats + a screenshot every N raids or every N minutes, and alerts
    "webhook_url": "",
    "webhook_mode": "raids",      # "raids": every webhook_raids raids, "minutes": every webhook_minutes minutes
    "webhook_raids": 5,
    "webhook_minutes": 30,
    "webhook_shot": True,         # a screenshot of the Roblox window with each message
    "webhook_alerts": True,       # 3 losses in a row / no raid finished for 15 minutes
    "walk_scale": 1.0,            # 1.1 = walk 10% longer everywhere (a slower character), 0.9 = shorter
    "stage_settle": 1.5,          # seconds after a stage shows up before the first walk
    "spawn_grace": 8,             # an area with no enemies seen counts as clear after this many seconds
    "zero_hold": 4,               # enemy count must stay 0 this many seconds (reinforcements) before moving on
    "min_fight": 3,               # least seconds in an area before moving on
    "area_timeout": 150,          # an area that still has enemies after this long: move on anyway (the next area only opens when this one is clear)
    "last_area_timeout": 150,     # the last area of a stage: warn after this long
    "fallback_waits": [45, 50, 50, 50],   # if the enemy count can't be read: seconds to wait in each area (the area counter normally ends the wait sooner)
    "boss_timeout": 240,          # no VICTORY seen this long after the boss stage began: try the chest anyway
    "chest_wait": 6,              # seconds after VICTORY before pressing E (the chest takes a few seconds to appear)
    "stuck_after": 15,            # enemy count unchanged this long: take a small step sideways
    "boss_nudge_after": 12,       # boss stage: enemy count unchanged this long -> one small step forward
    "boss_nudges": 0,             # ...at most this many steps (your units chase the mini boss anyway: keep it low)
    "unit_names": ["Soulbreaker", "Lightning Assassin", "Medical Ninja", "Water Goddess", "Cursed Vessel"],  # your team: the chests spawn by them
    "red_limit": 0.15,            # share of the arena floor tinted red = enemies still left in the area (never move on)
    "heal_wait": 0,               # retired, ignored even when an older file still contains it
    "chests": "small",            # "small" (default): no E at all, straight to Retry; "both": E for both chests
                                  # after the boss (no raid key: the Robux popup switches it to "small" by itself)
    "big_chest_wait": 45,         # seconds to try for the big chest (it needs a key) before retrying anyway
    "max_e": 60,                  # stop pressing E after this many tries
    "revive_first": False,        # (v39) Cards page: Second Wind first while a champion of yours is KNOCKED
    "cards": [                    # first match wins; none of these: a random card
        {"name": "Elemental Fury (super effective x4)", "words": ["elemental fury", "super effective"]},
        {"name": "Killer Instinct (crit x6)", "words": ["killer instinct", "critical hits"]},
        {"name": "Giant Slayer (+50% boss damage)", "words": ["giant slayer", "damage to bosses"]},
        {"name": "Mend (healing doubled)", "words": ["mend", "healing on your", "is doubled"]},
    ],
    # one walk per area, as [key, seconds] steps (from a recorded run: W/A/S/D only, the camera never turns)
    "routes": {
        # recorded run (W/A/S/D only). Area 3 is walked right in three pieces with a short pause in between.
        "1": [[["w", 2.5]], [["w", 0.85], ["a", 0.75], ["w", 3.67]], [["d", 1.28]], [["w", 4.8]]],
        "2": [[["w", 2.5]], [["w", 0.85], ["a", 0.75], ["w", 3.67]], [["d", 1.28]], [["w", 4.8]]],
        "3": [[["w", 2.5]], [["w", 0.85], ["a", 0.75], ["w", 3.67]], [["d", 1.28]], [["w", 4.8]]],
        # after walking into area N (key = N), more pieces: [seconds to wait after the previous piece, steps]
        "extra": {"3": [[7.0, [["d", 4.7]]], [7.0, [["d", 1.0]]]]},
        "boss": [["w", 2.86], ["d", 0.1]],
        "boss_chest": [],
    },
    "scripts": {},                # (the old Marines recording: replaced by "marines" below)
    # MARINES (area counter x/4). Random spawn at every stage: right-click between the two castle banners (Click to
    # Move walks the party up the stairs to the castle), wait to arrive, then your W/D push into the corner by the door,
    # then your recorded stage. "push" and "scripts" stay empty until those are recorded.
    "marines": {
        "prep_wait": 1.0,         # seconds after the stage shows up before the castle click (clicks work through the countdown)
        "arrive_wait": 10,        # seconds to let Click to Move walk up to the castle (your recording: 6.6, far spawns take longer)
        "retries": 4,             # banners not found: look again this many times (a few seconds apart), never click blind
        # your W then D into the corner (recorded W 0.73s, a 1s pause, D 0.96s; held twice as long so it always ends
        # pressed into the corner: the walls stop it), as [wait after the previous group, steps]
        "push": [[0, [["w", 1.46]]], [1.0, [["d", 1.92]]]],
        # your recorded stage from the corner (the same for stages 1-3; your card/Next Stage clicks left out)
        "scripts": {
            "1": [[1.58, [["s", 2.31], ["a", 0.56], ["w", 1.06], ["a", 0.38], ["w", 3.8]]],
                  [2.58, [["d", 0.86]]], [9.4, [["d", 5.43]]], [6.15, [["d", 0.6]]], [3.9, [["d", 0.12]]],
                  [2.89, [["w", 4.36]]], [6.08, [["w", 0.61]]], [2.2, [["a", 0.5]]], [3.5, [["s", 0.55]]]],
            "2": [[1.58, [["s", 2.31], ["a", 0.56], ["w", 1.06], ["a", 0.38], ["w", 3.8]]],
                  [2.58, [["d", 0.86]]], [9.4, [["d", 5.43]]], [6.15, [["d", 0.6]]], [3.9, [["d", 0.12]]],
                  [2.89, [["w", 4.36]]], [6.08, [["w", 0.61]]], [2.2, [["a", 0.5]]], [3.5, [["s", 0.55]]]],
            "3": [[1.58, [["s", 2.31], ["a", 0.56], ["w", 1.06], ["a", 0.38], ["w", 3.8]]],
                  [2.58, [["d", 0.86]]], [9.4, [["d", 5.43]]], [6.15, [["d", 0.6]]], [3.9, [["d", 0.12]]],
                  [2.89, [["w", 4.36]]], [6.08, [["w", 0.61]]], [2.2, [["a", 0.5]]], [3.5, [["s", 0.55]]]],
        },
        # boss: random spawn. Right-click the middle ball of the big cannon, wait to walk there, then your boss
        # recording (moves around so the bosses stay in range, ends at the chests' spot and taps E)
        "boss_prep_wait": 0.0,    # seconds after the boss stage shows before your A/W step + the cannon click
        "boss_pre": [["a", 0.54], ["w", 0.38]],   # your recording right as the boss area loads: out from behind
                                                   # your character, so the cannon is in view before the click
        "boss_arrive_wait": 12,   # longest it watches you walk to the cannon (normally it sees you arrive sooner)
        "boss": [[0, [["s", 1.18], ["d", 2.64]]], [2.21, [["w", 1.69]]], [1.43, [["a", 0.97], ["s", 0.8]]],
                 [1.49, [["d", 0.09]]], [2.33, "eeee"]],
        # after VICTORY wait this long, then tap E to open both chests (you end at the chests' spot)
        "chest_wait": 5,
        # sections: piece N of the stage (1 = the W push) only plays once the area counter shows that area open
        # (measured on your run: area 2 opens before piece 3, area 3 before piece 5, area 4 before piece 8)
        "gates": {"3": 2, "5": 3, "8": 4},
    },
    # CURSE CITY (area counter x/3). The party spawns at a random spot at the start of every stage, so the bot first
    # walks itself into the back corner (hold S into the back wall while jumping and swaying, then D along it, then S),
    # then walks from there to the corner your recording starts in, then your recorded movements (minus the corner part).
    "curse": {
        "prep_wait": 4.5,         # seconds after the stage shows up before it starts walking (the 3-2-1 countdown)
        "back_s": 4.0,            # hold S (jumping, swaying left/right) this long: into the back wall
        "side_d": 2.0,            # hold D (with S) this long: along the back wall (it catches on the shutter)
        "up_w": 0.3,              # then a slight W: a step off the wall, past the shutter
        "side_d2": 3.0,           # then D this long: into the corner
        "flat_s": 1.2,            # hold S this long: flat against the corner
        "jump_every": 0.8,        # a jump this often while holding (gets over small obstacles)
        "sway_every": 0.4,        # during the S hold: D for this long, then A, then D...
        # stages 1 and 2 use the stage 1 recording, stage 3 its own (from the back corner: to the old corner, into it, then the moves)
        "scripts": {
            "1": [[0, [["a", 0.65], ["w", 1.09], ["a", 1.22], ["w", 1.35]]],
                  [1.0, [["d", 0.79], ["w", 2.59], ["a", 2.6]]],
                  [10.56, [["a", 0.94], ["w", 4.3]]],
                  [8.54, [["a", 0.14], ["w", 1.95], ["d", 1.87], ["w", 1.07], ["a", 0.95], ["w", 1.62]]]],
            "2": [[0, [["a", 0.65], ["w", 1.09], ["a", 1.22], ["w", 1.35]]],
                  [1.0, [["d", 0.79], ["w", 2.59], ["a", 2.6]]],
                  [10.56, [["a", 0.94], ["w", 4.3]]],
                  [8.54, [["a", 0.14], ["w", 1.95], ["d", 1.87], ["w", 1.07], ["a", 0.95], ["w", 1.62]]]],
            "3": [[0, [["a", 0.65], ["w", 1.09], ["a", 1.22], ["w", 1.35]]],
                  [1.0, [["d", 0.73], ["w", 2.62], ["a", 2.52]]],
                  [15.39, [["a", 0.98], ["w", 3.35]]],
                  [12.54, [["a", 0.36], ["w", 2.78], ["d", 1.94], ["w", 1.06], ["a", 0.91], ["w", 1.65]]]],
        },
        # the boss stage spawns randomly too: S into the back (swaying), A into the left wall, then your recorded moves
        # (D to line up with the boss/chests, W up the road). Then it waits for VICTORY and taps E.
        "boss_prep": {"s": 7.5, "sway_every": 0.55, "jump_every": 99},
        "boss": [["a", 4.3], ["d", 0.96], ["w", 2.64], ["d", 0.15], ["w", 1.7]],
        "boss_chest": [],
        # sections: piece N only plays once the area counter shows that area open. Unlike Marines, your recorded
        # wait before the piece still plays out (measured: area 2 opens ~1s after piece 3, before piece 4 is due)
        "gates": {"4": 2},
    },
}


# SPEEDRUN: the routes the bot plays (the old "Consistent" ones above are no longer used). Curse City has two
# paths to pick from in the window ("path": "1" or "2"); Marines is the same for both. Nothing here is
# shared with the Consistent routes above: these are separate copies, changed only on purpose.
DEFAULT_CONFIG["route"] = "speedrun"   # (always: the Consistent / Speedrun switch is gone)
DEFAULT_CONFIG["path"] = "1"           # Curse City: "1" = Default (the only built-in path since v39), "my:<name>" =
                                       # one of your own. (The keys "fixed" = Default (Stairs Stage 3) and "new" =
                                       # Default (Fast - if it works it works) were removed in v39: they play Default.)
DEFAULT_CONFIG["speedrun"] = {
    # Marines: the same castle-banner click, then your speedrun recording right away (no walk-up wait: your Qs are
    # in the recording). The boss part is an exact copy of the Consistent one (its own copy, changed separately).
    "marines": dict(copy.deepcopy(DEFAULT_CONFIG["marines"]), arrive_wait=0, push=[], gates={},
                    # right after the castle click: your 3 Qs, as [seconds after the click, held]
                    click_qs=[[0.793, 0.136], [1.304, 0.156], [1.735, 0.126]],
                    after_click=3.745,    # seconds from the click to your first recorded movement...
                    arrive_check=True,    # ...but never before you're up at the castle (banners still, high up),
                    arrive_settle=0.4,    # plus this (your recording: seen arriving ~0.4s before the first W)
                    arrive_y=0.20, arrive_max=5.5,   # (not seen arriving by 5.5s after the click: go anyway)
                    scripts={},
                    # stages 1-3 (the same recording each), played as exact timelines: each part is
                    # {"gate": wait for this area to open first, "gap": at least this long after the part before,
                    #  "keys": [[seconds from the part's start, key, held], ...]}
                    timeline={str(n): [
                        # area 1: from the castle click (+after_click) up through the gate to area 2's spot
                        {"gate": None, "gap": 0, "keys": [
                            [0.0, "w", 0.463], [0.539, "d", 0.471], [1.378, "s", 0.279], [2.109, "a", 0.695],
                            [3.967, "a", 0.161], [4.457, "w", 2.714], [7.358, "d", 0.399]]},
                        # 5s after part 1: the single D step (closer to area 3)
                        {"gate": None, "gap": 5.0, "keys": [
                            [0.0, "d", 0.868]]},
                        # area 2 cleared (3/4): into area 3 (D held, 4 dashes), then two small D steps
                        {"gate": 3, "gap": 0, "keys": [
                            [0.0, "d", 2.236], [0.139, "q", 0.116], [0.649, "q", 0.118], [1.139, "q", 0.112],
                            [1.653, "q", 0.127], [8.402, "d", 0.585], [11.966, "d", 0.128],
                            [12.194, "a", 0.25]]},   # (added: a slight A, 0.1s after the last D)
                        # area 3 cleared (4/4): into area 4 (W held, 4 dashes), then the cards come
                        {"gate": 4, "gap": 0, "keys": [
                            [0.0, "w", 2.205], [0.203, "q", 0.194], [0.662, "q", 0.163], [1.165, "q", 0.159],
                            [1.696, "q", 0.146], [7.973, "a", 0.565], [12.533, "w", 0.77], [13.889, "d", 0.589]]},
                    ] for n in (1, 2, 3)}),
    # Curse City: the whole route is re-recorded (stages and boss); the back-corner walk is kept until then
    "curse": dict(copy.deepcopy(DEFAULT_CONFIG["curse"]), scripts={}, boss=[], gates={},
                  # no back-corner walk: part 1 starts as soon as the stage shows (you move during the countdown)
                  start_delay=0.0,
                  # stages 1-3: the same recording each
                  timeline={str(n): [
                          # part 1: from the spawn, right at the start
                          {"gate": None, "gap": 0, "keys": [
                              [0.0, "space", 0.118], [0.19, "d", 1.043], [0.446, "q", 0.087], [0.674, "q", 0.093],
                              [0.832, "q", 0.094], [1.001, "q", 0.087], [1.157, "q", 0.052], [1.571, "a", 0.237],
                              [2.753, "a", 0.074], [3.463, "space", 0.13], [3.585, "s", 1.142], [3.747, "q", 0.132],
                              [4.297, "q", 0.187], [4.926, "w", 0.212], [5.32, "d", 0.942], [7.076, "s", 0.794]]},
                          # part 2: after part 1, into area 1's fight spot (then it stands while they die: 2/3 next)
                          {"gate": None, "gap": 1.0, "keys": [
                              [0.0, "a", 0.631], [1.703, "w", 1.852], [2.001, "q", 0.135], [4.046, "a", 0.28],
                              [4.68, "w", 1.609], [6.774, "a", 2.444]]},
                          # area 1 cleared (2/3): into area 2 (then it fights there; small D + W step)
                          {"gate": 2, "gap": 0, "keys": [
                              [0.0, "a", 0.952], [1.693, "w", 3.13], [5.779, "a", 0.5], [6.777, "w", 1.053],
                              [14.737, "d", 0.217], [15.779, "w", 0.381]]},
                          # area 2 cleared (3/3): right-click the red lantern (Click to Move), then your keys
                          # timed from that click; then the cards come
                          {"gate": 3, "gap": 0, "click": "lantern", "click_fx": 0.511, "click_fy": 0.393, "keys": [
                              [4.01, "s", 0.785], [5.416, "d", 1.739], [7.457, "w", 0.849], [8.428, "a", 0.85],
                              [9.575, "w", 1.82]]},
                      ] for n in (1, 2, 3)},
                  # boss: from the start of the boss stage; it ends at the chests (then E after VICTORY)
                  boss_timeline=[[0.0, "a", 0.264], [0.428, "s", 0.843], [0.553, "q", 0.13], [1.913, "a", 1.074],
                                [2.226, "q", 0.119], [4.003, "s", 0.403], [4.584, "d", 0.988], [6.135, "w", 1.807],
                                [6.55, "q", 0.122], [7.126, "q", 0.115], [7.783, "q", 0.087], [11.564, "d", 0.054]]),
}
# Curse City PATH 1: the classic speedrun path (v10, 50 wins / 0 losses at 4:34 for a player): same part 1 and
# boss as path 2, then your 3:19 recording (no lantern click)
DEFAULT_CONFIG["speedrun"]["curse_path1"] = dict(
    copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse"]),
    timeline={str(n): [
                          # part 1: from the spawn, right at the start
                          {"gate": None, "gap": 0, "keys": [
                              [0.0, "space", 0.118], [0.19, "d", 1.043], [0.446, "q", 0.087], [0.674, "q", 0.093],
                              [0.832, "q", 0.094], [1.001, "q", 0.087], [1.157, "q", 0.052], [1.571, "a", 0.237],
                              [2.753, "a", 0.074], [3.463, "space", 0.13], [3.585, "s", 1.142], [3.747, "q", 0.132],
                              [4.297, "q", 0.187], [4.926, "w", 0.212], [5.32, "d", 0.942], [7.076, "s", 0.794]]},
                          # part 2: right after part 1
                          {"gate": None, "gap": 0.3, "keys": [
                              [0.0, "a", 0.77], [1.608, "w", 2.7], [1.727, "q", 0.11], [3.405, "q", 0.115],
                              [4.302, "a", 1.862], [4.964, "q", 0.141]]},
                          # area 1 cleared (2/3): on to area 2
                          {"gate": 2, "gap": 0, "keys": [
                              [0.0, "a", 0.969], [1.971, "w", 2.474], [2.153, "q", 0.146], [3.411, "q", 0.136]]},
                          # area 2 cleared (3/3): on to area 3, then the cards come
                          {"gate": 3, "gap": 0, "keys": [
                              [0.0, "a", 0.383], [0.994, "w", 1.674], [1.341, "q", 0.092], [2.934, "d", 1.93],
                              [5.163, "w", 0.475], [5.358, "q", 0.155], [6.722, "a", 0.92], [8.479, "s", 0.11],
                              [8.674, "a", 0.082], [9.036, "w", 1.178]]},
                      ] for n in (1, 2, 3)},
)


# DEFAULT (NEW) path (was "Curse part 1"): part 1 = XinRosa's "thisssssss" recording, then his "frfrfr2" recording,
# cut at the jump:
# stages 1 and 2: up to the jump right after part 1, the rest once area 2 opens; stage 3: up to the jump, then the
# "After_jump" recording once area 2 opens. The boss: the Default one.
_NEW_P1 = [[0.0, "a", 0.17], [0.181, "s", 0.506], [0.614, "d", 1.083], [0.923, "space", 0.156], [1.112, "q", 0.154], [1.698, "a", 0.462], [2.245, "s", 1.367], [2.397, "space", 0.159], [2.546, "q", 0.174], [3.695, "w", 0.166], [3.825, "d", 1.229], [5.17, "s", 1.163]]   # (part 1: from the stage's start)
_CP1_A = [[0.0, "a", 0.694], [1.0, "w", 1.811], [1.38, "q", 0.135], [2.871, "a", 0.293], [3.251, "w", 1.047], [3.389, "q", 0.152], [4.31, "a", 2.63], [4.801, "q", 0.149], [6.968, "w", 2.473], [7.181, "q", 0.162], [8.117, "q", 0.147], [9.727, "space", 0.167]]
_CP1_B = [[0.0, "a", 0.246], [0.547, "w", 2.846], [3.576, "d", 0.708], [4.472, "w", 1.243]]
_CP1_B2 = [[0.0, "d", 0.592], [0.037, "w", 0.735], [0.253, "q", 0.126], [1.346, "a", 0.916], [1.449, "w", 0.792], [1.728, "q", 0.113], [2.694, "d", 0.809], [2.82, "w", 0.74], [2.993, "q", 0.164], [4.514, "w", 0.692], [4.551, "a", 0.644], [4.771, "q", 0.149], [5.757, "d", 0.548], [5.831, "w", 0.553], [5.951, "q", 0.148]]   # (stages 1 and 2: once area 3 opens)
_CP1_C = [[0.0, "a", 0.33], [0.846, "w", 1.471], [1.387, "q", 0.123], [2.702, "d", 1.706], [4.551, "w", 0.799], [5.475, "a", 0.819], [6.425, "w", 1.048], [6.64, "q", 0.133], [10.01, "w", 0.355]]   # (stage 3, after the jump: "After_jump", once area 2 opens)
# v23 (Dec 5, the game's auto attack reaches further now): stages 1, 2 and 3 all have the same 3 parts. Part 4 (the
# dashes into area 3, _CP1_B2) is gone: after part 3 the champions clear area 3 from where they stand, then the card
# comes. Stage 3 has stage 1 and 2's part 3 (_CP1_B) now instead of its own (_CP1_C). The boss is as it was.
# (_NEW_TL_V22 is the layout up to v22: Default (Stage 3 fixed) below is built on it and stays exactly as it was.)
_NEW_TL_V22 = {n: [{"gate": None, "gap": 0, "keys": _NEW_P1}, {"gate": None, "gap": 0.452, "keys": _CP1_A}]
               + ([{"gate": 2, "gap": 0, "keys": _CP1_B}, {"gate": 3, "gap": 0, "keys": _CP1_B2}] if n != "3"
                  else [{"gate": 2, "gap": 0, "keys": _CP1_C}])
               for n in ("1", "2", "3")}
DEFAULT_CONFIG["speedrun"]["curse_new"] = dict(
    copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse_path1"]),
    timeline={n: [{"gate": None, "gap": 0, "keys": _NEW_P1}, {"gate": None, "gap": 0.452, "keys": _CP1_A},
                  {"gate": 2, "gap": 0, "keys": _CP1_B}]
              for n in ("1", "2", "3")},
    # boss: XinRosa's "Curse Raid boss path" recording (Dec 5, v24: it replaces the "bsssss" one in every built-in
    # Curse City path), from the boss stage's start (it ends at the chests: the bot does the E)
    boss_timeline=[[0.0, "a", 0.366], [0.336, "w", 1.472], [0.574, "q", 0.143], [1.107, "q", 0.127], [1.603, "q", 0.13],
                   [2.12, "s", 1.844], [2.534, "q", 0.105], [3.083, "q", 0.13], [3.603, "q", 0.1], [4.156, "s", 1.392],
                   [4.284, "d", 1.198], [4.52, "q", 0.105], [4.95, "q", 0.113], [5.138, "q", 0.07], [5.512, "a", 1.614],
                   [5.713, "q", 0.167], [6.235, "s", 0.404], [6.316, "q", 0.353], [7.008, "s", 0.476],
                   [7.402, "d", 1.057], [8.484, "w", 4.145]],
)

# Default (Stage 3 fixed): Default (New) with XinRosa's "after_jump_y" recording as stage 3's part after the jump
# (once area 2 opens). Made a built-in path on Dec 4 (she: "it wins raids").
_FIX_S3 = [[0.0, "a", 0.235], [1.073, "w", 2.105], [4.055, "d", 0.455], [5.147, "d", 1.409], [6.931, "w", 0.965], [8.111, "a", 0.967], [9.465, "w", 1.831], [12.535, "w", 0.254]]
DEFAULT_CONFIG["speedrun"]["curse_fixed"] = copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse_new"])
DEFAULT_CONFIG["speedrun"]["curse_fixed"]["timeline"] = copy.deepcopy(_NEW_TL_V22)
DEFAULT_CONFIG["speedrun"]["curse_fixed"]["timeline"]["3"][2]["keys"] = _FIX_S3

# DEFAULT (IMPROVED) [key "1", was Default (Stable)], v24: XinRosa's "Stable fixing after part 1" recording (Dec 5)
# replaces the classic path. Part 1 is Default (Fast)'s; then his recording: part 2 up to and with the first jump,
# part 3 (when area 2 opens) the rest in one go: up to the second jump and straight on after it (no waiting for
# area 3: his order of Dec 5 08:15). Stages 1, 2 and 3 alike. The boss and everything else: Default (Fast)'s.
# (Made last, from a copy of Default (Fast) = curse_new: the two paths above stay as they are.)
_STB_P2 = [[0.0, "a", 0.702], [0.853, "w", 2.023], [1.04, "q", 0.127], [2.972, "a", 0.233], [3.307, "w", 1.48],
           [4.932, "a", 2.806], [7.866, "space", 0.164]]
_STB_P3 = [[0.0, "a", 0.554], [0.678, "w", 3.429], [4.172, "a", 0.348], [4.543, "w", 0.762], [6.765, "space", 0.143]]
_STB_P4 = [[0.0, "w", 2.206], [2.242, "d", 0.62], [2.901, "w", 1.102], [4.041, "d", 0.502], [4.546, "w", 1.381],
           [5.072, "q", 0.132]]
_STB_GO = 7.05      # (part 4 starts here in part 3: right after the second jump, which ends at 6.908)
_STB_P34 = _STB_P3 + [[round(_STB_GO + at, 3), key, held] for at, key, held in _STB_P4]
DEFAULT_CONFIG["speedrun"]["curse_path1"] = dict(
    copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse_new"]),
    timeline={n: [{"gate": None, "gap": 0, "keys": copy.deepcopy(_NEW_P1)},
                  {"gate": None, "gap": 0.452, "keys": copy.deepcopy(_STB_P2)},
                  {"gate": 2, "gap": 0, "keys": copy.deepcopy(_STB_P34)}]
              for n in ("1", "2", "3")})

# DEFAULT, v39 (XinRosa, Dec 9 05:00: "delete all paths of curse raid, make XinRosa2 > Default, and it's gonna be the
# default", "for everyone, new users and existing users"). Curse City has ONE built-in path now. Part 1 is the one
# every built-in path had. Parts 2, 3 and 4 are her "xinrsao 2" recording of Dec 9 04:55, cut after its first and
# second jump (her three pieces; the jumps are played, as in the path "XinRosa 2" she tested), each part's keys
# timed from its first key: part 2 right after part 1 (no gap), part 3 when area 1's enemies are cleared (the skull
# at 0), part 4 when area 2's are. The same parts in stages 1, 2 and 3. The boss and everything else as before.
# Default (Stable) Improved (above, the Default of v28 to v38), Default (Stairs Stage 3) and Default (Fast - if it
# works it works) are no longer choices; whoever had one of them picked plays this one (champions.BUILTIN_PATHS).
_X2_P2 = [[0.0, "a", 0.7], [0.68, "w", 0.788], [0.883, "q", 0.128], [1.429, "a", 0.258], [1.635, "w", 2.033],
          [2.575, "q", 0.125], [3.626, "a", 1.964], [3.791, "q", 0.134], [4.418, "q", 0.137], [5.541, "w", 0.529],
          [6.079, "space", 0.308]]
_X2_P3 = [[0.0, "q", 0.136], [0.432, "w", 1.676], [0.578, "a", 0.567], [1.616, "d", 0.057], [2.222, "space", 0.123]]
_X2_P4 = [[0.0, "q", 0.153], [0.424, "q", 0.155], [0.654, "w", 4.594], [1.538, "d", 0.145], [1.814, "d", 0.401],
          [2.27, "d", 0.227], [2.551, "d", 2.212], [4.239, "space", 0.309]]
DEFAULT_CONFIG["speedrun"]["curse_path1"] = dict(
    copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse_new"]),
    timeline={n: [{"gate": None, "gap": 0, "keys": copy.deepcopy(_NEW_P1)},
                  {"gate": None, "gap": 0, "keys": copy.deepcopy(_X2_P2)},
                  {"gate": 2, "by": "skull", "gap": 0, "keys": copy.deepcopy(_X2_P3)},
                  {"gate": 3, "by": "skull", "gap": 0, "keys": copy.deepcopy(_X2_P4)}]
              for n in ("1", "2", "3")})

CURSE_PATHS = {"1": ("Default (7/7)", "curse_path1")}


# FIRE CLAN (a second raid, v24; its one built-in path, "Default").
# v33 (XinRosa, Dec 7 17:12): her "Fire camp entire raid excluding boss" recording replaces the path of Dec 5 (W
# 5.55 s from the stage's start, then W 3.71 s when area 2 opened). Three parts, cut at her three jumps (the jumps
# are her marks, not played; Ctrl and R, her record keys, left out), each part's keys timed from its first key, the
# same parts for stages 1, 2 and 3: part 1 the moment the stage starts (two dashes), part 2 when area 2 opens (W
# 2.113 s and a dash), part 3 when area 3 opens (three dashes). Areas open by the skull at 0, as in every raid but
# Marines. The boss recording is untouched. Everything else as Default (Fast). After the boss: see CHESTS_BY_SIGHT.
DEFAULT_CONFIG["speedrun"]["fire"] = dict(
    copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse_new"]),
    timeline={n: [{"gate": None, "gap": 0, "keys": [[0.0, "q", 0.113], [0.379, "q", 0.082]]},
                  {"gate": 2, "gap": 0, "keys": [[0.0, "w", 2.113], [2.084, "q", 0.135]]},
                  {"gate": 3, "gap": 0, "keys": [[0.0, "q", 0.13], [0.326, "q", 0.195], [0.818, "q", 0.117]]}]
              for n in ("1", "2", "3")},
    # boss: his "new fire clan boss path" recording (Dec 5 09:12): six dashes, nothing else.
    # v71 (XinRosa, Dec 19 13:11, the game's new boss room: "Make it 5 dashes. instead of 6"): the last one is left out.
    boss_timeline=[[0.0, "q", 0.13], [0.462, "q", 0.132], [0.905, "q", 0.142], [1.344, "q", 0.124],
                   [1.837, "q", 0.141]])
# ANT HIVE and MARINES (v28, the game rotates its raids now): XinRosa's recordings of Dec 6 (18:06-18:38), one path
# each, "Default", the same parts for every stage. Ctrl and R (her record key) and the T (auto attack: the macro
# does that itself for F4 / F5) are left out; so is the A pressed while Ctrl was already down at the end of Ant
# Hive's part 1. Each part after the first starts when its area opens (the skull at 0, see Brain.skull_look).
# Both raids work with Both chests (Ant Hive with its chest part, below; Marines' boss part ends at the chests).
# Everything else as Default (Fast).
DEFAULT_CONFIG["speedrun"]["ant"] = dict(
    copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse_new"]),
    timeline={n: [{"gate": None, "gap": 0, "keys": [[0.0, "w", 3.516]]},
                  {"gate": 2, "gap": 0, "keys": [[0.0, "a", 0.469], [0.969, "w", 2.297], [3.422, "a", 0.625],
                                                 [4.235, "w", 1.875]]},
                  {"gate": 3, "gap": 0, "keys": [[0.0, "w", 4.375], [2.36, "d", 0.796]]}]
              for n in ("1", "2", "3")},
    boss_timeline=[[0.0, "a", 0.564], [0.109, "q", 0.063], [0.266, "q", 0.062], [0.547, "w", 0.672],
                   [0.75, "q", 0.109], [1.234, "d", 1.125], [2.469, "w", 2.344]])
# Ant Hive's first path (above) is now "Default - Untested" (XinRosa, Dec 6 20:28; it won her first Ant Hive raid).
# Ant Hive's "Default" is her "ant raid full (split please)" recording of 20:26: three parts, cut at her three jumps
# (the jumps are her marks, not played; T left out). Each part's keys are timed from its first key. The boss: the
# same recording as before.
DEFAULT_CONFIG["speedrun"]["ant_old"] = DEFAULT_CONFIG["speedrun"]["ant"]
DEFAULT_CONFIG["speedrun"]["ant"] = dict(
    copy.deepcopy(DEFAULT_CONFIG["speedrun"]["ant_old"]),
    timeline={n: [{"gate": None, "gap": 0, "keys": [[0.0, "q", 0.121], [0.4, "q", 0.159], [0.994, "a", 0.297],
                                                    [1.373, "w", 0.642]]},
                  {"gate": 2, "gap": 0, "keys": [[0.0, "a", 0.309], [0.345, "w", 1.31], [0.765, "q", 0.122],
                                                 [1.692, "a", 0.62], [2.346, "w", 2.156], [2.839, "q", 0.129]]},
                  {"gate": 3, "gap": 0, "keys": [[0.0, "q", 0.14], [0.6, "d", 0.368], [1.181, "w", 1.73],
                                                 [1.634, "q", 0.104], [2.46, "q", 0.107], [4.804, "d", 0.181],
                                                 [5.175, "w", 0.273]]}]
              for n in ("1", "2", "3")})
# Ant Hive's "chest part" (XinRosa, Dec 6 20:41, her "ant raid after victory" recording; both Ant Hive paths, only
# with Both chests): when VICTORY shows, W for 1.307 s to the chest, with E pressed all the way so the chest opens
# the moment it is in reach. (Her click on Results at the end is the macro's own job.)
ANT_CHEST = sorted([[0.0, "w", 1.307]] + [[round(0.1 * i, 2), "e", 0.05] for i in range(15)])
DEFAULT_CONFIG["speedrun"]["ant"]["chest_timeline"] = ANT_CHEST
DEFAULT_CONFIG["speedrun"]["ant_old"]["chest_timeline"] = ANT_CHEST
BANNER_DELAY = 0.1     # v32: the first key of stage 1 goes this long after the "Starting in" banner is read. (XinRosa's
ENTRY_SPAWN_FOR = 180.0    # v43: seconds after the macro's own way in during which stage 1 is played from the spawn (see start_stage)
# v43: the words "Next Stage" read in the middle of a stage, with no card screen before them (see Brain.next_real):
NEXT_DOUBT_GAP = 3.0       # not read for longer than this: the earlier readings don't count any more
NEXT_DOUBT_SHORT = 2.5     # read without a break for this long at the button's own place: it is the button after all
NEXT_DOUBT_LONG = 8.0      # ...the same somewhere else on the screen
NEXT_DOUBT_GOING = 12.0    # ...and while the top bar says the stage is still on an earlier area
#                        video, Dec 7: "Starting in 3" is readable 0.27 s before she moves. Reading it takes the
#                        macro about 0.2 s, so with this its first key is never earlier than hers.)
STAGE_DELAY = 0.3      # v32: the first key of stages 2 and 3 goes this long after their top bar is first read. (XinRosa, Dec 7:
#                        "they don't have a landing, only a loading screen, so part 1 here could be faster". In her
#                        clip the first key came 1.0 s after the stage showed. It isn't known how soon the game takes
#                        keys there, so not at once: a first dash that is swallowed would spoil the path.)
RAID_NO_SKULL = ("marines",)    # raids where the skull's 0 doesn't start the next part (the area counter does)


def part_by_skull(part, raid):
    """v36 (XinRosa, Dec 8: "people can choose if they want a specific part to play when the next area opens OR when
    enemies are cleared"): does this part start on the skull's 0 (True: the area counter is the backup) or only on
    the area counter (False)? A part's own "by" ("skull" / "area") decides; a part without one goes by its raid:
    the skull everywhere but Marines (RAID_NO_SKULL)."""
    by = part.get("by") if isinstance(part, dict) else None
    if by in ("skull", "area"):
        return by == "skull"
    return raid not in RAID_NO_SKULL
RAID_NO_FAST = ("marines",)     # v33 (XinRosa, Dec 7): raids where Fast Cards Pick is never used, whatever is ticked
# v33 (XinRosa, Dec 7: "to pick up both chests you need at least 6 fast Es in less than 0.5 seconds"; her test of
# 16:57: the fast Es of the chest part came before the chests were there, and the chest opened 9 s after VICTORY
# as before, at the one burst of 8 Es. The Es before that burst came 4 at a look, the ones after it 2 at a look:
# never 6 within half a second, which is why 6 of her 104 raids opened no chest when that one burst missed).
# In these raids every E press after the boss is a burst of ten Es in 0.57 s:
RAID_FAST_E = ("marines", "fire", "deadman")     # (v63: fire: "then spam EEEEEeeeeeee", see CHESTS_BY_SIGHT)
E_BURST = [[round(0.06 * i, 2), "e", 0.03] for i in range(10)]
RAID_SMALL_ONLY = ()     # raids where no chest is opened whatever the Chests setting says (Fire Clan until v63)
# v63 (XinRosa, Dec 16 02:50, with her video of a Fire Clan boss: "I need you to make it Both chests and Small chest
# available with Loot team ... If Both Chests is selected, make it go between the two chests similar to holiday raid,
# and then make it switch to loot team then spam EEEEE"): in these raids the macro looks from above once the boss is
# dead, finds the chests by their look and walks to them (champions.chests_by_sight, the action ("chests", job, ..)):
# Both chests: between the two; Small chest with a Loot team: to the small one, on its side away from the big one.
# Small chest without a Loot team goes straight to the results, as in every raid (the small chest comes by itself).
# v78 (XinRosa, Dec 24 20:18: "I dont think spam e or one E will work. Its like fire clan. Chests needs detection for
# this one"): Dead Man's Run as well. Also after a boss part of your own there: only the walk to the boss is recorded.
CHESTS_BY_SIGHT = ("fire", "deadman")
# (v28, XinRosa Dec 6 22:11: Marines works with Both chests too: its boss part ends in reach of both chests, so the
#  usual E from VICTORY on opens them; no chest part needed)
ANT_PATHS = {"new": ("Default (7/7)", "ant")}    # key: (name, its section)
# v71 (XinRosa, Dec 19 12:03: "for ant show Default (7/7) and for marines as well, and fire clan after I test it. They
# also become default since the old paths are changed now, might as well remove them from there so ppl dont get
# confused"): on the game's new raid layout the 7 rooms always play the built-in 7/7 path (champions.SEG_PATHS);
# of the picked path only the boss part is played (the same in both of Ant Hive's old paths). "Default - Untested"
# ("ant_old") is gone from the list: a saved pick of it plays "new" (raid_path_pick).
NEW_LAYOUT_PATH_NAMES = {"curse": CURSE_PATHS["1"][0], "ant": "Default (7/7)", "marines": "Default (7/7)", "fire": "Default (7/7)",
                         "deadman": "Default (7/7)"}
DEFAULT_CONFIG["ant_path"] = "new"
DEFAULT_CONFIG["holiday_path"] = "1"     # v51: the Holiday Raid's built-in path: "1" Default, "2" Default (2), "3" Default (3) (champions.HOLIDAY_PATHS)
DEFAULT_CONFIG["speedrun"]["marines_tl"] = dict(      # ("marines" is the old castle-click route of November: retired)
    copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse_new"]),
    # v30 (XinRosa, Dec 6 22:59): her "marine path fixed" recording replaces the first one: four parts, cut at her
    # four jumps (the jumps are her marks, not played; T left out). The boss recording is untouched.
    # v33 (XinRosa, Dec 7 15:54): part 1 gets "a 0.1 W+D between w1.62 and d1.99" (that path is gone since v36).
    # v36 (XinRosa, Dec 8 05:02, "Marine_new_path_v36.txt"): a new recording replaces the whole stage path: four
    # parts, cut at her four jumps (the jumps are her marks, not played; Ctrl+R left out), each timed from its first
    # key. Part 1 at the stage's start; parts 2, 3 and 4 when areas 2, 3 and 4 open (the area counter, as in every
    # Marines part unless a part of your own says "when the enemies are cleared", v36). Boss and chest untouched.
    timeline={n: [{"gate": None, "gap": 0, "keys": [[0.0, "q", 0.111], [0.37, "q", 0.118], [0.691, "w", 5.654],
                                                    [2.691, "d", 3.673], [6.883, "a", 0.16]]},
                  {"gate": 2, "gap": 0, "keys": [[0.0, "w", 1.001], [1.083, "d", 0.552], [1.665, "s", 0.923],
                                                 [2.724, "a", 0.15], [3.051, "w", 1.972]]},
                  {"gate": 3, "gap": 0, "keys": [[0.0, "d", 2.929], [0.924, "q", 0.104], [1.405, "q", 0.104],
                                                 [1.912, "q", 0.117]]},
                  {"gate": 4, "gap": 0, "keys": [[0.0, "w", 3.581], [0.325, "q", 0.122], [2.284, "q", 0.139]]}]
              for n in ("1", "2", "3")},
    # (the boss recording ends with the Left arrow held 0.563 s: the camera turns left)
    boss_timeline=[[0.0, "s", 0.892], [0.078, "q", 0.079], [0.438, "q", 0.109], [1.0, "d", 0.766],
                   [1.798, "a", 0.265], [2.188, "w", 2.109], [2.329, "q", 0.093], [2.797, "q", 0.11],
                   [3.25, "q", 0.094], [4.376, "left", 0.563]])
# Marines' chest part (XinRosa, Dec 6 23:10, only with Both chests): the boss part ends a little short of the chests:
# when VICTORY shows, D for 0.3 s, then E (five quick ones here; the usual E from VICTORY on follows).
# v33 (XinRosa, Dec 7 15:54; in her 8 hours on v32, 6 of 104 raids opened no chest): "to pick up both chests you
# need at least 6 fast Es in less than 0.5 seconds, so spam E as fast as you can, before and even after it stops
# holding D". E every 0.06 s (16 a second) for 2.4 s, from VICTORY on; D for 0.3 s after the first 0.3 s of it.
# (It was: D 0.3 s, then five Es 0.1 s apart.)
MARINES_CHEST = sorted([[0.3, "d", 0.3]] + [[round(0.06 * i, 2), "e", 0.03] for i in range(41)])
DEFAULT_CONFIG["speedrun"]["marines_tl"]["chest_timeline"] = MARINES_CHEST
# DEAD MAN'S RUN (v78, the new raid of the game's update 3, Dec 24). Its seven rooms are in champions.DEADMAN_SEG_PARTS.
DEFAULT_CONFIG["speedrun"]["deadman"] = dict(copy.deepcopy(DEFAULT_CONFIG["speedrun"]["curse_new"]),
                                             timeline={}, boss=[], boss_timeline=[])
# The built-in boss parts that were recorded with "Record the boss too" (seven_paths.Fight), in the shape it saves:
# {"wait": seconds before the first step, "keys": the walk to the boss, "chest": the walk to the chest after the win,
# "mode": the Chests setting it was recorded with}. One for "small", one for "both", or only one of them. None yet
# for Dead Man's Run: the macro stands still at its boss and leaves the chests alone.
RAID_FIGHTS = {"deadman": {
    "small": {"wait": 0.644, "mode": "small",
              "keys": [[0.0, "q", 0.162], [0.681, "q", 0.14], [1.302, "q", 0.193], [1.983, "w", 0.138]],
              "chest": []}}}
# F4 / F7 once the hour's wins are used, until xx:00: "gems" / "geto" (v28), or "stay": stay on the results screen
# and click Retry when the wins are back (v28: that keeps a raid that has rotated out of the raid menu)
DEFAULT_CONFIG["wins_out"] = "gems"
DEFAULT_CONFIG["team_swap"] = 0      # v42: the team (1 to 5) to switch to when a raid keeps the team out; 0 = the next raid instead
DEFAULT_CONFIG["ability_off"] = []   # v44: unit slots (1 to 5) whose auto ability the macro turns off after its own team switch
DEFAULT_CONFIG["keys_small"] = True     # v36: Both chests and out of raid keys: switch to Small chest by itself (see Brain.on_boss)
DEFAULT_CONFIG["fast_cards"] = False     # "Fast Cards Pick" (Raids page): see Brain.fast_cards
DEFAULT_CONFIG["defense_idle"] = False
DEFAULT_CONFIG["dungeon_redgate"] = True     # v84: Dungeons, Red Gate only: on for everybody (XinRosa: "it should be default honestly! red gate, if off it uses keys")
DEFAULT_CONFIG["plan_dungeons"] = False      # v84, My plan: today's dungeons with full rewards, before anything else
DEFAULT_CONFIG["plan_gates"] = False         # v84, My plan: more dungeons when nothing else is left to do: only Red Gates, never a key
DEFAULT_CONFIG["plan_gates_rank"] = ""       # ...and their own rank ("": the Dungeons page's)
DEFAULT_CONFIG["plan_captain"] = False       # v88, My plan: Soul Captain, Soul City's boss, after the raids and Defense
DEFAULT_CONFIG["captain_kills"] = 20         # ...so many a day, 0 = no limit
DEFAULT_CONFIG["plan_prince"] = False        # v88: Hollow Prince, White Desert's boss, the same
DEFAULT_CONFIG["prince_kills"] = 20
DEFAULT_CONFIG["plan_pace"] = {}             # ...how long each thing took here, for the times in Up next: {"raids fire 14": 205}
DEFAULT_CONFIG["holiday_game"] = None         # v85: who plays the Holiday Raid: the game's Auto Raid (True) or the macro (False); None: as "auto_raid_game"
DEFAULT_CONFIG["reset_do"] = ""              # v86: what My plan does from the daily refill on that is kept in reset_at: "" as usual, "stop", "dungeon", "gems", "gems_pres"
DEFAULT_CONFIG["reset_at"] = None
DEFAULT_CONFIG["reset_team"] = 0             # its team, 0: the usual one
DEFAULT_CONFIG["defense_team"] = 0            # v85: the team Defense is played with (1 to 10), 0: the Main team
DEFAULT_CONFIG["dungeon_team"] = 0            # v85: the team Dungeons are played with (1 to 10), 0: the Main team
DEFAULT_CONFIG["keep_big"] = False            # v85: Both chests: the day's Small Chests are used up: the raids go on as long as there are raid keys
BIG_MISSES = 3               # ... this many won raids in a row without a big chest (and no word about a key): a rest until xx:00, then one more try
BIG_RETRIES = 6              # ... and Retry that doesn't work this often in a row, with no Small Chests left: the same
DEFAULT_CONFIG["discord_open"] = False       # v85: a small helper stays on while the macro is closed: Open on the panel starts it (hub_runtime.Opener)
DEFENSE_CARDS = ("Frenzy", "Might", "Fortitude", "Finisher", "Quickcast", "Reinforcements")
DEFAULT_CONFIG["defense_priority_on"] = False
DEFAULT_CONFIG["defense_card_order"] = list(DEFENSE_CARDS)
DEFAULT_CONFIG["defense_path"] = "default"


def defense_card_order(cfg):
    order = cfg.get("defense_card_order")
    if isinstance(order, list) and len(order) == len(DEFENSE_CARDS) and all(name in order for name in DEFENSE_CARDS):
        return list(order)
    return list(DEFENSE_CARDS)


def defense_options(cfg):
    return {"defense_path": "spawn25" if cfg.get("defense_path") == "spawn25" else "default",
            "defense_priority_on": cfg.get("defense_priority_on") is True,
            "defense_card_order": defense_card_order(cfg)}


DEFAULT_CONFIG["holiday_first"] = False  # v46 "Holiday Raid first" (Raids & Paths): see champions.holiday_due
# v62 (XinRosa, Dec 14 23:36: "have an arrow when Holiday Raid is selected, and have two options After 25 wins are used:
# Farm gems / Continue with raids in priority 15 wins > gems"): what Auto raid (F4) does with the Holiday Raid picked
# once its 25 wins are used, until they refill: "raids" (the first raid of the priority list, the hour's 15 wins, then
# the gem farm until xx:00) or "gems" (the gem farm until the refill, as before V62). See champions.holiday_picked_auto.
DEFAULT_CONFIG["holiday_after"] = "raids"
HOLIDAY_AFTER = ("raids", "gems")
# v46 "Loot team" (XinRosa, Dec 12: units can carry traits that give extra loot from the chests, and the game lets
# you switch teams once the boss is dead: "before picking chests, people switch to their Loot team then open chests
# for extra Rewards", then back to the team they fight with before Retry). Two teams of the Teams window, 1 to 5:
# the Loot team (0 = off, which is how everybody starts) and the Main team (team 1 unless picked, as in her
# reference picture: "Raid team 1 2 3 4 5 / Chest team Off 1 2 3 4 5"); they must be different.
DEFAULT_CONFIG["loot_team"] = 0
DEFAULT_CONFIG["main_team"] = 1
# v46 (XinRosa, Dec 12 14:03: "if you put both chests for Holiday raid, then after 25 wins you'll go back to ... the
# regular raids 15 wins loop, it will still pick both chests, and thats scary, people wanna save their keys for holiday
# raid only. Make it so people can choose and be in control of their Key"). With Both chests picked: the raids whose
# big chest (it takes a raid key) is opened. All of them unless unticked, as it always was. In a raid that isn't
# ticked the macro does what Small chest does.
# v63: Fire Clan's big chest can be opened too now. It is the one raid that starts unticked: with Both chests on, it
# never took a key before, so an update must not start to spend keys there by itself.
BIG_CHEST_RAIDS = ("curse", "fire", "marines", "ant", "deadman", "holiday")
BIG_CHEST_START = ("curse", "marines", "ant", "holiday")        # ticked until you change it
DEFAULT_CONFIG["big_chest_raids"] = list(BIG_CHEST_START)


def big_chest_raids(cfg):
    """The raids ticked for the big chest (in BIG_CHEST_RAIDS' order). Never saved, or not a list: all of them but
    Fire Clan (BIG_CHEST_START)."""
    picked = (cfg or {}).get("big_chest_raids")
    if not isinstance(picked, (list, tuple)):
        return list(BIG_CHEST_START)
    return [r for r in BIG_CHEST_RAIDS if r in picked]


def built_fight(cfg, raid):
    """v78: the raid's built-in boss part from RAID_FIGHTS: the one for your Chests setting, else the other. Or None."""
    fights = RAID_FIGHTS.get(raid) or {}
    want = chests_for(cfg, raid, True)
    part = fights.get(want) or fights.get("both" if want == "small" else "small")
    return dict(part, built=True) if part else None


def chests_for(cfg, raid, own=False):
    """ "both" / "small" for this raid: Both chests is picked on Raids & Paths AND this raid is ticked for the big
    chest. A raid the macro has no name for counts as ticked only while every raid is ticked (Fire Clan aside:
    it starts unticked); keys are never spent where you didn't say so."""
    cfg = cfg or {}
    if raid in RAID_SMALL_ONLY and not own or cfg.get("chests", "small") != "both":
        return "small"                      # (v78: own = the boss part you recorded yourself is played: any raid)
    picked = big_chest_raids(cfg)
    if raid in BIG_CHEST_RAIDS:
        return "both" if raid in picked else "small"
    return "both" if all(r in picked for r in BIG_CHEST_START) else "small"
LOOT_AFTER = 3.5        # seconds after VICTORY before the team is switched: its banner covers the Teams window's title
LOOT_TRIES = 3          # tries at putting the Main team back on, per results screen
# v50 (XinRosa, Dec 13 03:14, with her recording "Chest part for small chest if loot is enabled"): Small chest AND a
# Loot team. "Should play only after boss part finishes, it will sit next to small chest. Then thats where the Loot
# team switch comes, it switches to loot team, then macro should pick up the chest by pressing E, or Eeeeees, then
# switch back, then retry (the usual loot team switch, works same as both chests)." ... "Only Curse Raid Small chest +
# Loot team works. Other raids remains the same, until I make chest part for them."
# Her recording, from its first key: S 0.163 s, then D 0.267 s starting 0.926 s after S went down. It starts where
# Curse City's built-in boss part ends (one of your own paths
# with its own boss recording ends somewhere else: there it stays Results > Retry, as before).
# E opens the chest that is nearest, and the big one takes a raid key at once (seen Dec 12): so E is pressed ONE at
# a time, and never again once a chest has opened (its Items Obtained window). That window comes about 2 s after
# the E that opened the chest (her Watch runs: the Holiday Raid's chests, E at 34.3 to 35.0 s, the window at 37 s;
# Geto's chest, E at 14.1 s, the window at 16.1 s): the next E waits SMALL_E_EVERY seconds, so the window of the
# first has been seen by then. (Her first three raids on the test build, Dec 13 04:04 to 04:10: the first E opened
# the chest every time, and its window was counted 3 to 4 s after that E: 4 s between presses was too close. 8 now.)
SMALL_CHEST_PARTS = {"curse": [],    # (v50: S 0.163, then D 0.267 at 0.926, from the built-in boss part's end. v51:
                     #                 its Small chest boss part ends in front of the small chest: no walk)
                     "ant": [],     # (v51: the same for Ant Hive)
                     # v60 (XinRosa, Dec 14 15:13 to 15:18, with her recording "marines_small_chest": "now I wanna make
                     # a chest part for small chest for loot team"; Marines' boss part stays as it is and "stops at"
                     # its Left arrow, the D 0.3 s + E of Both chests isn't played; "marines small chest mode, stops
                     # right infront of the small chest, shud work with loot team then 1 e"). Her keys from the
                     # first one: S 0.611 s, D 0.417 s (0.804 s in), W 0.307 s (1.720 s in). They start where
                     # Marines' built-in boss part ends (builtin_boss).
                     "marines": [[0.0, "s", 0.611], [0.804, "d", 0.417], [1.72, "w", 0.307]],
                     "fire": [],    # (v63: no recording: it walks there by sight, CHESTS_BY_SIGHT)
                     "deadman": []}    # (v78: the same)
# v51 (XinRosa, Dec 13 20:29, with her recording "Ant small chest path boss part": "for ant raid, if someone picks
# Small chest mode make this the boss part okay? It lands exactly infront of the small chest. with this we can do Loot
# team ;D so before it picks it up, it switches to loot team then back to main team like curse raid the usual loot
# team strat"): the boss part a raid plays in Small chest mode in place of its built-in one. Her keys, timed from the
# first one (A 1.046 with two dashes, W 1.114 with two short A, D 1.372, W 3.444); her own E at the chest, 19 s after
# the last key, is the macro's job. Only where the raid's boss part is the built-in one (Brain.small_boss): a boss
# part you recorded yourself stays yours.
SMALL_BOSS_PARTS = {"ant": [[0.0, "a", 1.046], [0.132, "q", 0.128], [0.586, "q", 0.104], [1.268, "w", 1.114],
                            [1.678, "a", 0.14], [1.848, "a", 0.282], [2.302, "d", 1.372], [3.846, "w", 3.444]],
                    # Curse City (XinRosa, Dec 13 20:55, her recording "curse boss part for smalll chest": "change
                    # this to curse raid boss part only when small chest is selected. It stands exactly infront of
                    # the small chest. should also work with loot team enabled"): her keys from the first one; her
                    # own E at the chest, 7 s after the last key, is the macro's job. It takes the place of v50's way
                    # (the built-in boss part, then a chest part to the small chest).
                    "curse": [[0.0, "w", 1.032], [1.705, "s", 0.668], [2.386, "a", 0.13], [2.51, "s", 1.303],
                              [2.878, "d", 0.502], [3.098, "q", 0.101], [3.664, "d", 1.584], [4.419, "s", 0.898],
                              [4.507, "q", 0.095], [5.371, "a", 0.71], [6.645, "w", 3.99], [10.856, "d", 0.125]]}
SMALL_BOSS_BUILTIN = {"curse": "curse_path1"}    # (the section that holds a raid's built-in boss part, where RAID_SECTIONS has none)
# v51 (XinRosa, Dec 13 21:26, after her Ant Hive raids on the test build: "the small path you just added on Ant Raid
# for boss part it goes right infront of small chest, but its also in range of Big Chest, so becareful spamming E.
# Just one E is enough. and make this boss part the same for Both Chests, but in Both chests you spam Eeeeeee ...
# Loot team should be available on both."):
BOSS_PARTS_BOTH = ("ant",)      # raids whose Small chest boss part is played with Both chests as well (E is spammed there)
SMALL_E_ONCE = ("ant", "marines", "fire", "deadman")   # raids where Small chest presses E once and never again (ant: the big chest is
#                                     in reach too; marines, v60: "then 1 e")
SMALL_E_EVERY = 8.0     # seconds between two single E presses at the small chest
SMALL_E_MOST = 3        # E presses without a chest opening: then on to the Results window, as Small chest always did


def loot_team(cfg):
    """(Loot team, Main team) as picked on Raids & Paths, or None when the Loot team is off or not fully set."""
    try:
        loot, main = int((cfg or {}).get("loot_team", 0) or 0), int((cfg or {}).get("main_team", 1) or 1)
    except (TypeError, ValueError):
        return None
    # (v71, XinRosa Dec 19 12:04: "my main team is number 6 now": teams 1 to 10, the game saves up to 10)
    return (loot, main) if 1 <= loot <= 10 and 1 <= main <= 10 and loot != main else None
# where it clicks, as shares of the window (XinRosa's two marks, Dec 5; measured in his videos): the top left corner
# of the right card (his second mark, 10:16: the first one, the card's middle, lay on an enemy while the champions
# still fought, and every click sent them at that enemy and back), and the Next Stage button
FAST_CARD_SPOT = (0.528, 0.28)
FAST_NEXT_SPOT = (0.5005, 0.268)
CONFIRM_SPOT = (0.549, 0.598)             # the green Retry of the "Retry Raid?" question (same videos)
# v41 (XinRosa, Dec 10: "It shud never hit next tier, ever"). The yellow Retry found neither by its word nor by its
# colour: the place clicked as a last resort was (0.664, 0.764) of the window. That is Retry in a lost raid's window
# (two buttons), but in a won raid's window (three buttons) it is the green Next Tier button (her picture: green
# there). The two windows' Retry buttons overlap in a strip 27 pixels wide (won: 463-682, lost: 655-1066 across, in
# the 1280x720 window; both 548-583 down): the last resort is the middle of that strip now. On her three pictures of
# those windows it is yellow; Next Tier starts 36 pixels to its right, a lost raid's Return ends 39 to its left.
RETRY_SPOT = (0.5234, 0.786)
# v51 (a member's log and screenshots, Dec 13, V50, Fast reader, Curse City, Both chests, Loot team, no raid key: "the macro
# is getting confused ... its just alternating clicking on the units", "Retry did not take: clicking it again" 103
# times, six minutes the first time). The Results window had not opened, so Retry was to be clicked on the RAID
# COMPLETED banner at the top. Its buttons are Return (red), Retry (yellow, in the MIDDLE) and Next Tier > (green, on
# the right). His reader reads the title and "Return" there, not the white word on the yellow button, and the place
# clicked instead (RETRY_SPOT) is the Retry of the big Results window: with only the banner up that is the floor his
# units stand on. So: the banner's Retry is placed from the two things that are read. In his screenshot (1280 wide:
# Return's middle at 468, the title's at 643, the yellow button from 555 to 704, Next Tier from 717 on) its middle
# is 0.92 of the way from Return to the title; the title's own middle is on it too. Never to the right of the title.
BANNER_RETRY = 0.92
BANNER_SAYS = ("Retry on the banner: its word wasn't read, so its yellow button is clicked where it is on the banner "
               "(placed from 'Return' and the title)")
RETRY_MISSES = 3        # "Retry did not take" this often with no Results window: the Results button again (see on_results)


def banner_retry(lines, size):
    """v51: where the yellow Retry is on the RAID COMPLETED banner (Return | Retry | Next Tier >), worked out from its
    title and its "Return", which every reader reads. None: this is not that banner (or one of the two wasn't read)."""
    w, h = size
    title = back = None
    for text, rect in lines:
        norm = normalize(text)
        cx, cy = center(rect)
        if cy > 0.4 * h:
            continue                # (the banner is at the top; the Results window's own Return is at the bottom)
        if phrase_score("raidcompleted", norm) >= 0.8:
            title = (cx, cy)
        elif len(norm) <= 10 and phrase_score("return", norm) >= 0.8:
            back = (cx, cy)
    if title is None or back is None:
        return None
    if not (back[0] < title[0] - 0.05 * w and 0.02 * h < back[1] - title[1] < 0.2 * h):
        return None                 # (Return is left of the title's middle and just under it, or it is something else)
    return int(round(back[0] + BANNER_RETRY * (title[0] - back[0]))), int(back[1])
# v40 (a member's logs, Dec 9: "Retry did not take: clicking it again" after every raid on his slow PC, although
# the question's green Retry had been clicked: his results screen is simply still up 4 s later, while the raid
# loads). Once the green Retry was clicked, the raid IS being restarted: the yellow Retry is left alone for this
# long. Still on the results screen after that: it is clicked again, as it always was.
CONFIRM_TOOK = 12.0
DEFAULT_CONFIG["auto_raid"] = "curse"      # the raid Auto raid goes into (and whose path the raid macro plays):
DEFAULT_CONFIG["fire_tier"] = 1            # "curse" (tier: auto_tier), "fire" (fire_tier), "ant" (ant_tier),
DEFAULT_CONFIG["ant_tier"] = 1             # "marines" (marines_tier)
DEFAULT_CONFIG["marines_tier"] = 1
DEFAULT_CONFIG["deadman_tier"] = 1         # v78 (game update 3, Dec 24): "deadman", the new raid Dead Man's Run
DEFAULT_CONFIG["holiday_tier"] = 1         # v46: "holiday" (the Holiday Raid, an event raid with its own gate)
# v64: the Elemental Tower (its own tab; champions.tower_session): off until switched on; up to 3 teams in your order;
# Forfeit at this floor (50: each run until it is lost); which goes first when the Holiday Raid has wins too; the team
# that goes on after the last run (0: the Main team of Raids & Paths)
DEFAULT_CONFIG["tower_on"] = False
DEFAULT_CONFIG["tower_teams"] = []
DEFAULT_CONFIG["tower_floor"] = 41
DEFAULT_CONFIG["tower_order"] = "holiday"
DEFAULT_CONFIG["tower_after"] = 0
DEFAULT_CONFIG["holiday_coin"] = False     # v50 "Coin Farm": the Holiday Raid is left with Forfeit when its boss stage
#                                            is there, and entered again: the raid is farmed and no win is ever used
# v28: the game rotates its raids. When the picked raid isn't in the raid menu, Auto raid goes into the first raid
# of this list that is (XinRosa's default order; people put it in their own order on Raids & Paths)
RAID_ORDER = ["curse", "fire", "marines", "ant", "deadman"]
DEFAULT_CONFIG["raid_priority"] = list(RAID_ORDER)
# v46: the Holiday Raid (XinRosa, Dec 12) is a raid of its own kind: it has its own gate in Champion City and is not
# in the raid menu, so it is never one of the rotation's raids (RAID_ORDER, the priority list). Its top bar counts
# 1/9 to 9/9 over two segments.
# v78: Dead Man's Run ("deadman"), new with the game's update 3 (Dec 24).
RAID_NAMES = {"curse": "Curse City", "fire": "Fire Clan", "marines": "Marines", "ant": "Ant Hive",
              "deadman": "Dead Man's Run", "holiday": "Holiday Raid"}
RAID_AREAS = {"curse": 3, "fire": 3, "ant": 3, "deadman": 3, "marines": 4, "holiday": 9}   # areas a stage (the top bar's x/3, x/4)
RAID_SECTIONS = {"fire": "fire", "ant": "ant", "marines": "marines_tl", "deadman": "deadman"}   # the raids with one path of their own
RAID_TIER_KEYS = {"curse": "auto_tier", "fire": "fire_tier", "ant": "ant_tier", "marines": "marines_tier",
                  "deadman": "deadman_tier", "holiday": "holiday_tier"}
# v81 (XinRosa, Dec 25: "each raid has its own team? if off it picks main team"): the team a raid is played with, 0 = off, the Main team
RAID_TEAM_KEYS = {"curse": "curse_team", "fire": "fire_team", "ant": "ant_team", "marines": "marines_team",
                  "deadman": "deadman_team", "holiday": "holiday_team"}
DEFAULT_CONFIG.update({key: 0 for key in RAID_TEAM_KEYS.values()})


def raid_team(cfg, raid):
    """The team picked for this raid on My plan (1 to 10), or 0: off."""
    raw = str((cfg or {}).get(RAID_TEAM_KEYS.get(raid), 0))
    return int(raw) if raw in {str(n) for n in range(1, 11)} else 0


def whose(name):
    """Ant Hive's, Marines'."""
    return name + ("'" if name.endswith("s") else "'s")


RAID_PATH_KEYS = {"curse": "path", "fire": "fire_path", "marines": "marines_path", "ant": "ant_path",
                  "deadman": "deadman_path"}

# v70 (game v2.0 of Dec 18/19: every regular raid is now one path of 7 rooms: "Raid - Segment 1" (rooms 1-4), a card,
# "Raid - Segment 2" (rooms 5-7), a card, the "Fight Boss" button, "Raid - Boss"). The raids that have a path for that
# layout (champions.SEG_PATHS): their segments are played by champions (the "segments" action), the boss stage and
# everything after it by the brain, as before.
class SegRaids(set):
    """The raids the macro can walk itself: a built-in path for the 7 rooms (champions.SEG_PATHS), or (v78) your own
    recorded one, picked on Raids & Paths, in a raid that has no built-in path yet."""
    own = None          # (set by champions: raid -> your own path is picked and fits)

    def __contains__(self, raid):
        if set.__contains__(self, raid):
            return True
        try:
            return bool(self.own is not None and self.own(raid))
        except Exception:
            return False


SEG_RAIDS = SegRaids()
# XinRosa, Dec 19 (08:08 "just make it stop auto raid at 1/60 until we update it later after we figured out what it
# shows at 0/60"): every raid, the macro's own and the game's Auto Raid, stops with this many Small Chests left today.
# v86: 0, was 1. The results window at 0/60 is like the others (Retry, Return), and the game's Auto Raid ends by itself
# ("Daily limit reached", Back to Raids: XinRosa's picture of Dec 29).
CHESTS_KEEP = 0
# v70: after a raid the left buttons are Items / Champions (top) and Mounts / Results (bottom): the Results button
# stands at the right of the lower row now (her Run Over and Marines pictures of Dec 19: its name at 95-152, 417-431).
# Until V69 its place was (0.036, 0.53): on game v2.0 that is another button (in Champion City: Index, Dec 18 22:18).
RESULTS_SPOT = (0.097, 0.556)


def results_spot(lines, size):
    """Where to click the Results button: its word where it is read; else its place in the new left buttons, but only
    when the screen is a raid's end (no Travel button: in Champion City that place is another button). None: no
    click."""
    res = has_phrase(lines, "results", 0.85)
    if res:
        return center(res[1])
    if has_phrase(lines, "travel", 0.85) or not (has_phrase(lines, "mounts", 0.85) or has_phrase(lines, "champions", 0.8)
                                                 or has_phrase(lines, "raid completed", 0.8)):
        return None
    w, h = size
    return int(RESULTS_SPOT[0] * w), int(RESULTS_SPOT[1] * h)


def raid_builtin_paths(raid):
    """The built-in paths of a raid with paths of its own: {key: (name, its section)}. (Curse City's are in
    champions.BUILTIN_PATHS.)"""
    if raid == "ant":
        return dict(ANT_PATHS)
    return ({"new": (NEW_LAYOUT_PATH_NAMES.get(raid, "Default"), RAID_SECTIONS[raid])} if raid in RAID_SECTIONS
            else {})


def raid_path_pick(cfg, raid):
    """Resolve only current built-ins. Preserve saved selections for the old layout."""
    return "1" if raid == "curse" else "new"


def raid_priority(cfg):
    """The priority list as saved, made whole: every raid once, unknown names dropped, missing ones at the end in
    the default order."""
    saved = (cfg or {}).get("raid_priority")
    out = [r for r in (saved if isinstance(saved, list) else []) if r in RAID_ORDER]   # (v46: the menu's raids only)
    out = list(dict.fromkeys(out))
    return out + [r for r in RAID_ORDER if r not in out]


def raid_named(lines, size=None):
    """The one raid whose name is on the screen ("Marines - Raid - Starting in 3", the VICTORY banner, the results
    window's "Ant Hive (Tier 13)"), or None when none or more than one is (the raid menu shows two).
    size (the window's width, height): texts in the right-hand fifth of the window don't count (the quest list is
    there; the banners are in the middle, the results window's title on the left).
    v30 (a user's log, Dec 6 21:11-21:27: three Marines raids played with CURSE CITY's path: a text at the side of
    his screen, most likely a quest line, named Curse City, and that was taken for the raid he was in)."""
    # Check the whole Travel screen before excluding the quest list. A town can appear twice.
    lines = list(lines)
    screen = "".join(normalize(text) for text, _ in lines)
    towns = ("blueplanet", "piratetown", "landofninjas", "antinvasion", "desertrace")
    if sum(town in screen for town in towns) >= 2:
        return None
    if size:
        w, h = size
        lines = [(t, r) for t, r in lines if (r[0] + r[2]) / 2 <= 0.78 * w]
    found = [r for r, words, need in (("curse", "curse city", 0.8), ("fire", "fire clan", 0.85),
                                      ("ant", "ant hive", 0.85), ("marines", "marines", 0.95),
                                      ("deadman", "dead man's run", 0.88))
             if has_phrase(lines, words, need)]
    return found[0] if len(found) == 1 else None


V77_SWITCHES = ("verify_window", "raid_entry", "walk_on_foot", "room_progress",
                "gem_check", "retry_trips", "search_travel")


DEFAULT_CONFIG.update(dict.fromkeys(V77_SWITCHES, True))


def release_switches(user):
    if user.get("v77_safety_defaults") is True:
        return {k: True for k in V77_SWITCHES if k not in user}
    upgraded = dict.fromkeys(V77_SWITCHES, True)
    upgraded["v77_safety_defaults"] = True
    profiles = user.get("profiles")
    if isinstance(profiles, dict) and any(isinstance(v, dict) and any(k in v for k in V77_SWITCHES)
                                          for v in profiles.values()):
        upgraded["profiles"] = {
            name: {**vals, **{k: True for k in V77_SWITCHES if k in vals}}
            if isinstance(vals, dict) else vals for name, vals in profiles.items()}
    return upgraded


# Raids now return to the same server. This flag controls only the optional
# post-raid detour, including the two settings windows and old profiles.
QUEUE_PRIVATE_AVAILABLE = False


def queue_private_enabled(cfg):
    return QUEUE_PRIVATE_AVAILABLE and bool(cfg.get("queue_private"))


def deadman_start_tier(saved):
    """Use the raw saved settings before the per-raid defaults fill every missing tier with 1."""
    def tier(key):
        value = saved.get(key)
        if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit() and len(value.strip()) <= 2:
            value = int(value)
        return value if type(value) is int and 1 <= value <= 30 else None

    own = tier("deadman_tier")
    if own is not None:
        return own
    regular = {raid: tier(key) for raid, key in RAID_TIER_KEYS.items() if raid not in ("holiday", "deadman")}
    picked = saved.get("auto_raid")
    if isinstance(picked, str) and regular.get(picked):
        return regular[picked]
    return max((value for value in regular.values() if value is not None), default=1)


def merged_config(user):
    """DEFAULT_CONFIG with the user's config.json on top (a section they leave out keeps its default)."""
    cfg = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in DEFAULT_CONFIG.items()}
    for key, value in (user or {}).items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    cfg["deadman_tier"] = deadman_start_tier(user or {})
    if "queue_private" in cfg:
        cfg["queue_private"] = queue_private_enabled(cfg)
    cfg["heal_wait"] = 0  # Ignore legacy delays in memory without rewriting saved settings.
    cfg["walk_scale"] = 1.0   # (the Walking speed setting is gone: everyone walks at the same speed, as recorded)
    return cfg


# ---- text helpers -----------------------------------------------------------------------------------------------


def normalize(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def phrase_score(phrase, text):
    """Best fuzzy similarity (0..1) between `phrase` and any same-length stretch of `text` (both normalized)."""
    n = len(phrase)
    if not phrase or not text:
        return 0.0
    if len(text) <= n:
        return SequenceMatcher(None, phrase, text).ratio()
    return max(SequenceMatcher(None, phrase, text[i:i + n]).ratio() for i in range(len(text) - n + 1))


def has_phrase(lines, phrase, threshold=0.8):
    """The line (text, rect) that best shows `phrase`, if any is good enough."""
    want = normalize(phrase)
    best, best_score = None, 0.0
    for text, rect in lines:
        score = phrase_score(want, normalize(text))
        if score > best_score:
            best, best_score = (text, rect), score
    return best if best_score >= threshold else None


def center(rect):
    x0, y0, x1, y1 = rect
    return ((x0 + x1) // 2, (y0 + y1) // 2)


def next_button(lines):
    """The green button that leads on after a card, read by its words: (text, rect) or None. It says "Next Stage"
    between the stages and, since the game's update of Dec 12, "Fight Boss" before the boss stage of EVERY raid
    (XinRosa, Dec 12 16:24: "when going to boss stage on every raid its Fight Boss now ... Next Stage is for
    non-bosses stages"; a member's log of 14:20, Curse City: after stage 3's card the macro's quick click came too
    early, and the usual way then waited for the words "Next Stage", which never came: it stood in front of the
    button until the raid was lost). Same button, same place, same green: only its words differ."""
    # (0.77: the Fast reader gave "Fight Boss >", "FightOoss >" and once "Rightooss" for it in her Watch only runs;
    #  in the 66,818 pieces of text of those eleven runs nothing else comes above 0.71)
    return has_phrase(lines, "next stage", 0.8) or has_phrase(lines, "fight boss", 0.77)


def tier_of(text):
    """The N of "(Tier N)" in a piece of text read off the results window, 1 to 30, or None. The "Next Tier"
    button is not a tier (v40, see on_results)."""
    if "nexttier" in normalize(text):
        return None
    m = re.search(r"tier\W*([0-9oO]{1,2})\b", text, re.I)
    if not m:
        return None
    digits = m.group(1).replace("o", "0").replace("O", "0")
    return int(digits) if digits.isdigit() and 1 <= int(digits) <= 30 else None


# v40 (XinRosa's own log, Dec 9 20:32: her first lost raid on the Fast reader. The "Out of Time" window stood there
# for 8 minutes and Retry was never clicked). A lost raid's window has no "Raid Completed" title: it was known only
# by the words on its two buttons, and Windows' reader doesn't read white letters on the yellow Retry button (her
# reader comparison: "Retry" not read on any picture at any zoom; "Return" only at the biggest). What it does read,
# at every zoom, is what the window is made of: these headings. "Obtained Rewards" and two more of them = the
# results window, whatever its title and buttons came out as.
RESULTS_BODY = ("your stats", "current party", "your mvps", "damage dealt", "enemies defeated")


def results_body(lines):
    """True when the text read shows the results window by its headings (see RESULTS_BODY)."""
    if not has_phrase(lines, "obtained rewards", 0.8):
        return False
    return sum(1 for p in RESULTS_BODY if has_phrase(lines, p, 0.8)) >= 2


STAY_JUMP = 540     # "Stay and Retry": seconds between two jumps while it waits on the results screen (9 min)
RAID_WINS = 15      # raid wins the game allows per hour ("Wins left 14/15" on the results window); back at xx:00


def wins_value(text):
    """The N of "N/15" in a piece of text ("Wins left 14/15", "l4/15", "1 4/15", "4/15"), 0 to 15, or None. The
    game's 1 is thin and stands close to the next digit: OCR reads it as l, I or |, sets it apart with a space,
    or (worst) drops it: that last case can't be seen here, see wins_decide."""
    t = re.sub(r"^.*?(?:left|lef[tl1]|eft)", "", text, flags=re.I)      # (only what comes after "Wins left")
    m = re.search(r"([0-9oOlI|!i\s]{0,4}?[0-9oOlI|!i])\s*[/|]\s*[1lI|!i]\s?[5sS](?![0-9])", t)
    if not m:
        return None
    digits = re.sub(r"\s", "", m.group(1))
    digits = re.sub(r"[lI|!i]", "1", digits).replace("o", "0").replace("O", "0")[-2:]
    if not digits.isdigit() or not 0 <= int(digits) <= RAID_WINS:
        digits = digits[-1:]                                 # ("7 4/15": the 7 isn't part of it)
    return int(digits) if digits.isdigit() and 0 <= int(digits) <= RAID_WINS else None


def wins_row(lines):
    """("Wins left 14/15" as one text, the words' rect) from a results window's lines: the words and whatever stands
    right of them on the same row (the number can be a line of its own). (None, None) when it isn't there."""
    words = None
    for text, rect in lines:
        head = re.sub(r"[0-9oOlI|!i\s]*[/]\s*[1lI|!i]\s?[5sS].*", "", text)
        if re.search(r"wins?\s*le", text, re.I) or phrase_score("winsleft", normalize(head)) >= 0.8:
            words = (text, rect)
            break
    if words is None:
        return None, None
    x0, y0, x1, y1 = words[1]
    row = [words]
    for text, rect in lines:
        cy = (rect[1] + rect[3]) / 2
        if rect != words[1] and rect[0] >= x1 - 4 and y0 - (y1 - y0) <= cy <= y1 + (y1 - y0) \
                and rect[0] - x1 < 8 * (y1 - y0):
            row.append((text, rect))
    row.sort(key=lambda p: p[1][0])
    return " ".join(t for t, _ in row), words[1]


def wins_left_in(lines):
    """"Wins left 14/15" on a raid's results window: how many raid wins are left this hour (0 to 15), or None when
    it isn't there / can't be read."""
    text, _ = wins_row(lines)
    return wins_value(text) if text else None


def daily_left_in(lines):
    """v70 (game v2.0: "Small Chests left today 57/60" on the raid menu and the results window; no hourly wins any
    more): (left, of) or None when it isn't there / can't be read. The numbers can be in the same piece of text or
    in one right of it on the same line.
    v83: "4 1/60" is 41 (a gap the reader put into the number). A first digit that isn't read at all can't be seen
    here: see chests_decide."""
    hit = has_phrase(lines, "small chests left today", 0.7) or has_phrase(lines, "left today", 0.8)
    if not hit:
        return None
    _t, (x0, y0, x1, y1) = hit
    mid = (y0 + y1) / 2
    for text, r in [hit] + sorted(lines, key=lambda tr: tr[1][0]):
        if text is not hit[0] and not (abs((r[1] + r[3]) / 2 - mid) <= max(10, y1 - y0) and r[0] >= x0):
            continue
        m = re.search(r"(?<!\d)(\d(?:\s?\d){0,2})\s*[/|]\s*(\d\s?\d\d?)", str(text))
        if m:
            left, of = re.sub(r"\s", "", m.group(1)), int(re.sub(r"\s", "", m.group(2)))
            while len(left) > 1 and int(left) > of:         # ("2 41/60": the 2 isn't part of it)
                left = left[1:]
            if 20 <= of <= 200 and 0 <= int(left) <= of:
                return int(left), of
        m = re.search(r"(?<![0-9A-Za-z])[Oo]\s*[/|]\s*(\d\s?\d\d?)(?!\d)", str(text))      # (v86: a lone 0 can be read as the letter O)
        if m and 20 <= int(re.sub(r"\s", "", m.group(1))) <= 200:
            return 0, int(re.sub(r"\s", "", m.group(1)))
    return None


def daily_row(lines):
    """v83: where the words "Small Chests left today" stand (left, top, right, bottom), or None."""
    hit = has_phrase(lines, "small chests left today", 0.7) or has_phrase(lines, "left today", 0.8)
    return hit[1] if hit else None


def chest_day(now):
    """The number of the raids' day: the Small Chests refill at 08:00 UTC."""
    return int((now - 8 * 3600) // 86400)


def chest_refill(now):
    """v86: the next refill of the Small Chests (08:00 UTC) and a minute: the game needs a moment for it."""
    return (chest_day(now) + 1) * 86400 + 8 * 3600 + 60


def chests_decide(reads, of=60, bar=None, known=None, played=1, bar_ok=False):
    """v83 (a member's pictures of Dec 26 18:09: 41 of 60 Small Chests left, and the macro was "done for today" after 19 raids; in
    another member's log 57, then 6, then 55): how many are left, from everything there is. reads: the numbers that were read (None:
    not read), bar: how many the orange bar next to the number shows, about (None: not looked at), bar_ok: the bar was right before on
    this PC (then an empty one counts too), known: the last sure number of today, played: the raids since then. The ONE mistake the
    reader makes is losing a digit (41 read as 1, or as 4). So a number of one digit is put right with the bar, or with the number
    before it: a raid takes one chest at most. (number, sure)."""
    nums = [int(n) for n in reads if n is not None and 0 <= int(n) <= of]
    if not nums:
        return None, False
    n = max(nums)                               # (a lost digit only makes a number smaller)
    might = [n] if n >= 10 else sorted({c for c in [n + 10 * i for i in range(10)] + [10 * n + 1] if c <= of})
    if bar is not None and (bar >= 5 or bar_ok):
        near = min(might, key=lambda c: (abs(c - bar), 0 if known is None else abs(c - known)))
        return (near, True) if abs(near - bar) <= 4 else (n, False)
    if known is not None:
        fits = [c for c in might if known - max(0, played) - 2 <= c <= known]
        if fits:
            return n if n in fits else min(fits, key=lambda c: abs(c - (known - played))), True
        return n, False
    return n, bar is not None or len(nums) > 1


def wins_decide(close, whole, boxes=None, expected=None, boxes_ok=False):
    """The wins left, from everything there is: `close` = the number read from the close-up, `whole` = from the
    whole screen (None = not read), `boxes` = how many of the small boxes next to it look lit (None = not counted),
    `expected` = what the macro's own count says (the last confirmed number this hour minus the wins since; None =
    no such count), `boxes_ok` = the box count was right before on this PC.
    The ONE mistake the reading makes is losing the thin 1 (14 read as 4, 10 read as 0). So a number is only ever
    corrected UPWARDS by 10, never downwards (v24's first try let "0 boxes lit" turn a correctly read 12 into 2 and
    10 into 0: the box count had failed, and the raids stopped at 10 wins left). The readings come first; the
    boxes and the count can only put a lost 1 back, or confirm a low number. Returns (number or None, confirmed)."""
    reads = [r for r in (close, whole) if r is not None]
    if not reads:
        return None, False
    if len(reads) == 2 and abs(close - whole) == 10:
        base, sure = max(reads), True            # (one of the two lost the 1: the one that has it is right)
    else:
        base, sure = reads[0], len(reads) == 2 and close == whole     # (they differ otherwise: the close-up)
    if base > RAID_WINS - 10:                    # 6 to 15: no lost 1 is possible here
        return base, True
    # 0 to 5: it could be 10 to 15 with the 1 lost in every reading
    if expected is not None and expected == base + 10:
        return base + 10, True
    if boxes is not None and boxes >= 6 and abs(boxes - (base + 10)) <= 2:
        return base + 10, True
    low = ((expected is not None and expected == base)
           or (boxes is not None and boxes >= 1 and abs(boxes - base) <= 1)
           or (boxes == 0 and base == 0 and boxes_ok))
    return base, bool(low)


def next_hour(now=None):
    """The next full hour (xx:00) as a time.time() value: when the raid wins come back."""
    now = time.time() if now is None else now
    t = time.localtime(now)
    return now - (t.tm_min * 60 + t.tm_sec) - (now % 1) + 3600


# ---- the top bar ------------------------------------------------------------------------------------------------

LOOKALIKE = {"S": 5, "s": 5, "Z": 2, "z": 2, "l": 1, "I": 1, "i": 1, "G": 6, "b": 6, "T": 7, "q": 4}


def parse_hud(lines):
    """From the text lines of the top-centre band: {"title": ("stage", n) | ("boss",) | None,
    "area": (current, total) | None, "enemies": int | None, "timer": "4:53" | None}.
    The bar shows "Raid - Stage 1", then three pills: skull + enemies left, stopwatch + time, pin + area x/4."""
    hud = {"title": None, "area": None, "enemies": None, "timer": None}
    timer_x = None
    for text, rect in lines:
        norm = normalize(text)
        if hud["title"] is None and len(norm) <= 14:
            if phrase_score("raidstage", norm) >= 0.78 and "boss" not in norm and "segment" not in norm:
                digits = re.findall(r"\d", text)
                hud["title"] = ("stage", int(digits[-1])) if digits else ("stage", None)
            elif phrase_score("raidboss", norm) >= 0.78 or (norm.endswith("boss") and "raid" in norm):
                hud["title"] = ("boss",)
            elif "segment" in norm or phrase_score("raidsegment", re.sub(r"\d", "", norm)) >= 0.8:
                # v70 (game v2.0, Dec 19): regular raids are "Raid - Segment 1", "Raid - Segment 2", then "Raid - Boss"
                digits = re.findall(r"\d", text)
                hud["title"] = ("segment", int(digits[-1]) if digits else None)
        m = re.search(r"(\d):(\d\d)", text)
        if m and hud["timer"] is None:
            hud["timer"] = f"{m.group(1)}:{m.group(2)}"
            timer_x = center(rect)[0]
        m = re.search(r"(\d)\s*[/\\|]\s*(\d)\b", text)
        if m and ":" not in text and hud["area"] is None:
            hud["area"] = (int(m.group(1)), int(m.group(2)))
        if hud["area"] is None and ":" not in text:
            # v70 (XinRosa's first Marines test, Dec 19 07:42: after the card the macro waited for room 5/7 and the
            # bar's room was "not told" for 40 s: the reader gives the pill's 5 as the letter S, as it gave "Adds S
            # minutes" on the Overtime card; her Watch only run read 4/7 as "q/7"). A lone letter that is a digit's
            # look-alike before "/7" or "/9" is taken as that digit (q as 4 only before 7: a 9 could look like it too).
            m = re.search(r"(?:^|[\s(])([SsZzlIiGbTq])\s*[/\\|]\s*([79])\b", text)
            if m and len(text.strip()) <= 8:
                total = int(m.group(2))
                now = LOOKALIKE.get(m.group(1)) if m.group(1) != "q" or total == 7 else None
                if now is not None and 1 <= now <= total:
                    hud["area"] = (now, total)
    # the enemies pill: a short text that is just a number (the skull may read as a stray letter), left of the timer
    for text, rect in lines:
        if ":" in text or "/" in text:
            continue
        m = re.fullmatch(r"\W{0,3}[A-Za-z]{0,2}\W{0,3}(\d{1,2})\W{0,2}", text.strip())
        if not m:
            continue
        x = center(rect)[0]
        if timer_x is not None and x >= timer_x:
            continue
        hud["enemies"] = int(m.group(1))
        break
    if hud["enemies"] is None:
        # v28 (XinRosa's log, Dec 6: the skull was unreadable ("-") for a second or more right before nearly every
        # 0): a lone 0 can come out as the letter O / o / Q / D. Taken as 0, marked "weak" (see Brain.skull_look:
        # a weak 0 counts only when read twice in a row)
        for text, rect in lines:
            if timer_x is not None and center(rect)[0] >= timer_x:
                continue
            if skull_zero_text(text):
                hud["enemies"], hud["enemies_weak"], hud["skull_raw"] = 0, True, text.strip()[:8]
                break
    return hud


def skull_zero_text(text):
    """A short text that is a 0 read as a letter ("O", "o", "Q", "D", with at most one stray mark for the skull)."""
    t = text.strip()
    return bool(len(t) <= 4 and re.fullmatch(r"\W{0,2}[A-Za-z]?\W{0,2}[OoQD]\W{0,2}", t)) and not t.isalpha() or t in ("O", "o", "Q", "D")


def enemies_from_lines(lines, weak=None):
    """A second, looser try at the enemy number: from a read of just the skull pill (any short text with digits).
    weak (a list): a 0 that was read as a letter (see skull_zero_text) gives 0 and appends True to it."""
    for text, rect in lines:
        if ":" in text or "/" in text:
            continue
        runs = re.findall(r"\d+", text)
        if runs and len(text.strip()) <= 6:
            return int(runs[-1][-2:])
    for text, rect in lines:
        if skull_zero_text(text):
            if weak is not None:
                weak.append(True)
            return 0
    return None


# ---- the card screen --------------------------------------------------------------------------------------------

def card_like(lines):
    """True when a column of text reads like a card: one of its lines is part of a description (a sentence: two
    or more plain lower-case words, or a %). What else stands in that band of the screen doesn't: your champions'
    name tags ("Shadow Soldier", "Water Goddess Lv150 29,819") and damage numbers. (Tried on the 2,005 'cards'
    in XinRosa's log: every real card kept, 349 name tags dropped.)"""
    for text, _ in lines:
        low = [w for w in (re.sub(r"[^A-Za-z]", "", x) for x in text.split() if x[:1].islower())
               if len(w) >= 3 and w.islower()]
        if "%" in text or len(low) >= 2:
            return True
    return False


def find_cards(lines, size):
    """The columns of text on a 'Choose a card' screen, as [{"text": all its words, "point": (x, y) of its title,
    "card": does it read like a card (card_like)}], left to right. Cards are columns of centred text, so lines are
    grouped by how far apart they are sideways."""
    w, h = size
    body = [(t, r) for t, r in lines if 0.38 * h <= center(r)[1] <= 0.88 * h and t.strip()]
    body.sort(key=lambda tr: center(tr[1])[0])
    groups = []
    for text, rect in body:
        x = center(rect)[0]
        if groups and abs(x - groups[-1]["x"]) <= 0.11 * w:
            g = groups[-1]
            g["lines"].append((text, rect))
            g["x"] = sum(center(r)[0] for _, r in g["lines"]) / len(g["lines"])
        else:
            groups.append({"x": x, "lines": [(text, rect)]})
    cards = []
    for g in groups:
        ordered = sorted(g["lines"], key=lambda tr: center(tr[1])[1])
        title_rect = ordered[0][1]
        cards.append({"text": " ".join(t for t, _ in ordered), "point": (int(g["x"]), center(title_rect)[1]),
                      "card": card_like(ordered),
                      "lines": ordered, "title": title_rect})     # (v32: for the card pictures, see champions.card_learn)
    return cards


def card_rank(card, priorities):
    """Index in the priority list of the first entry that this card matches, or None."""
    text = normalize(card["text"])
    for index, entry in enumerate(priorities):
        for word in entry["words"]:
            want = normalize(word)
            if want and phrase_score(want, text) >= (0.9 if len(want) <= 5 else 0.82):
                return index
    return None


# v39 (XinRosa, Dec 9, a user's idea: "when there's a KNOCKED unit in your team, make the priority for picking card
# Second Wind - the revive one"). The game writes KNOCKED on a champion that is down. While one was read in the stage
# just played (or on its card screen), Second Wind goes to the top of the card list for that pick. It is a switch on
# the Cards page ("revive_first"), off unless switched on (her: "This is a TOGGLE btw! Not on by default").
SECOND_WIND = {"name": "Second Wind (revive)", "words": ["second wind"]}
KNOCKED_WORDS = ("knocked", "knockedout")


def knocked_line(lines):
    """The piece of text (text, rect) that says a champion is knocked: the word on its own (a countdown after it is
    fine: "KNOCKED 12s"), read well enough. Not the word inside a sentence: Steady Footing's card says "Cannot be
    knocked back or stunned", and "Locked" / "Blocked" are other words."""
    for text, rect in lines:
        word = re.sub(r"[\d:.]+s?$", "", re.sub(r"[^a-z0-9:.]", "", str(text).lower()))
        word = normalize(word)
        if 6 <= len(word) <= 11 and any(abs(len(word) - len(w)) <= 1 and SequenceMatcher(None, w, word).ratio() >= 0.85
                                        for w in KNOCKED_WORDS):
            return text, rect
    return None


def cards_with_revive(priorities):
    """The card list with Second Wind first (the user's own entry for it if the list has one)."""
    own = [e for e in priorities if any(normalize(w) == "secondwind" for w in e.get("words", []))]
    return (own[:1] or [SECOND_WIND]) + [e for e in priorities if e not in own]


def choose_card(cards, priorities, rng=random):
    """(card, why): the best card by priority, else a random one."""
    ranked = [(card_rank(c, priorities), i, c) for i, c in enumerate(cards)]
    wanted = [r for r in ranked if r[0] is not None]
    if wanted:
        rank, _, card = min(wanted, key=lambda r: (r[0], r[1]))
        return card, f"#{rank + 1} on the list: {priorities[rank]['name']}"
    return rng.choice(cards), "none of the wanted cards: random"


# ---- the brain --------------------------------------------------------------------------------------------------

class Observation:
    def __init__(self, lines, hud, size, now, green=None, yellow=None, red=None, wins=None, tier=None):
        self.lines, self.hud, self.size, self.now = lines, hud, size, now
        self._green, self._yellow, self._red, self._wins, self._tier = green, yellow, red, wins, tier

    def tier(self):
        """v40: a closer look at the raid's line on the results window ("Curse City (Tier 13)"): the text lines read
        there by the Standard reader, or None when that look wasn't taken (the Standard reader is the one in use and
        has read the line already, or it isn't the results window)."""
        try:
            return self._tier() if self._tier else None
        except Exception:
            return None

    def wins(self):
        """A closer look at "Wins left N/15" on the results window: {"texts": [...], "boxes": lit boxes or None},
        or None."""
        try:
            return self._wins() if self._wins else None
        except Exception:
            return None

    def red(self):
        """Share (0..1) of the arena floor that is tinted red: the area still has enemies to kill."""
        return self._red() if self._red else 0.0

    def green(self):
        return self._green() if self._green else None

    def yellow(self):
        return self._yellow() if self._yellow else None


class Brain:
    """Follows a raid: four stages of four areas, a card after each of the first three stages, then the boss, the
    chest, and Retry. `cfg` is the config dict (routes, waits, cards)."""

    def __init__(self, cfg, rng=random):
        self.cfg, self.rng = cfg, rng
        self.runs = 0
        self.run_started = None
        self.last_run_seconds = None
        self.last_result = None    # how the last counted raid ended: "win", "lost", "timeout" (None: unknown)
        self.session = {"wins": 0, "losses": 0, "timeouts": 0, "raid_secs": 0.0, "timed": 0,
                        "cycle_secs": 0.0, "cycles": 0, "keys": 0, "keys_used": 0}   # since the window opened (the WIN / LOSS panel)
        self.keys_used_new = 0     # keys used not yet added to the all-time stats (the window does that)
        # the hour's raid wins ("Wins left N/15", back at xx:00): what was last read and when, the wins counted this
        # hour, and until when raids are used up (a time.time() value; None: not used up as far as it knows)
        self.wins_left = None
        self.wins_read = None      # (the hour it was read in, the wins counted in that hour at that moment)
        self.wins_sure = False     # (that reading was confirmed: by the boxes next to it, or by the count)
        self.boxes_ok = False      # (the box count next to the number was right once: it can be believed on this PC)
        self.zero_doubt = 0        # (results in a row that read 0 wins left with nothing to confirm it)
        self.next_spot = None      # where the Next Stage button was last clicked, as shares of the window (x, y)
        self.raid_seen = None      # "curse" / "fire" / "ant" / "marines": the raid's name as last read off the screen
        self.raid_seen_at = None   # (when that was, on the looks' clock: a name read long ago may be an earlier raid's)
        self.raid_entered = None   # the raid Auto raid went into (set by the macro; None: you started the raid yourself)
        self.entered_at = None     # v43: when the macro's own way into a raid ended ("in the raid"), on the looks' clock
        self.now_last = None
        self.hour_wins = [None, 0]
        self.raids_back = None
        self.done_looks = (None, 0, 0.0)            # v86: (the day, how often it was found used up, when the last time)
        self.daily_known = None    # v83: (the last sure number of Small Chests left, its day, the raids counted until then)
        self.daily_doubt = 0       # v83: (results in a row that said "used up" with nothing else saying so)
        # v85, Keep raiding for Big Chests (big_goes_on): the day it was over, and the day it was said; the won raids in a row without a big chest,
        # and the keys counted until then; the next raid is one of them; a key was missing before the day's number was read
        self.big_over = self.big_told = None
        self.big_miss = self.big_used = 0
        self.big_now = self.big_wait = False
        self.daily_raw = None      # v83: (the number as it was read on the results window before)
        self.bar_ok = False        # v83: (the orange bar next to it was right once: an empty one can be believed)
        self.clock = time.time     # (a stand-in clock can be put here to try the hour rules)
        self.last_raid = None      # the last counted raid: "Curse City" / "Marines" (None: unknown)
        self.last_path = None      # its Curse City path: "Default" / "Path 2" (None: Marines or unknown)
        self.last_tier = None      # its tier, read off the Results window ("Curse City (Tier 10)")
        self.last_results_at = None  # when the previous raid was counted (raids per hour: time between two)
        self.full_run = False      # this raid was followed from its first stage (its time counts for the average)
        self.last_cycle = None     # seconds since the raid before (None: not a back-to-back raid)
        self.last_timed = False    # the last counted raid was followed from its first stage
        self.log = []  # notes for the window: what it decided and why
        self.known_at = None  # when a raid screen was last recognized
        self.loot_on = False  # v46 Loot team: it was put on (or tried) and the Main team hasn't been put back yet
        self.knocked_at = None  # (v39) when a KNOCKED champion was last read in this stage (see card_list)
        self.cont_spot = None
        self.reset_run()

    # -- which routes: Consistent or Speedrun --
    def section(self, name):
        """v78: with a boss part of your own (recorded with your path, Raids & Paths > My own paths) that one takes the
        place of the raid's built-in boss and chest parts."""
        sec, mine = self.built_section(name), self.own_boss
        if name != "curse" or not mine:
            return sec
        return dict(sec, boss=[], boss_timeline=mine["keys"], start_delay=mine["wait"],
                    chest_timeline=None if self.by_sight() else mine["chest"] or None)

    def by_sight(self):
        """The chests are walked to by sight in this raid (after a boss part of your own too)."""
        return self.raid_kind in CHESTS_BY_SIGHT

    def built_section(self, name):
        """The "marines" / "curse" settings of the route this raid uses. The choice is taken when a raid starts, so
        switching while a raid runs only changes the next raid."""
        if self.route_mode is None:
            self.route_mode = "speedrun"          # (always now: the Consistent routes aren't used any more)
            self.path_mode = raid_path_pick(self.cfg, "curse")
            # which raid: what the screen said last (a results window, a "Starting in" banner), else the raid
            # picked for Auto raid. Curse City and Fire Clan both have 3 areas a stage: the counter can't tell.
            picked = page = str(self.cfg.get("auto_raid", "curse"))
            if picked not in RAID_ORDER:          # (v46: the Holiday Raid isn't one the raid macro plays: as before it)
                picked = "curse"
            kind = self.raid_seen or picked
            fresh = (self.raid_seen and self.raid_seen_at is not None and self.now_last is not None
                     and self.now_last - self.raid_seen_at < 90)
            entered = getattr(self, "raid_entered", None)
            if entered in RAID_NAMES and self.raid_total in (None, RAID_AREAS[entered]):
                # v30 (two users' logs, Dec 6: Auto raid went into Marines / Ant Hive, and the raid was then played
                # with CURSE CITY's path: something on their screen named Curse City and that was believed). The
                # raid Auto raid itself went into is the raid, as long as the top bar's x/3 or x/4 fits it.
                kind = entered
            elif self.raid_total == 4:
                kind = "marines"                  # (v30: x/4 is Marines, whatever name was read: no other raid has 4)
            elif not fresh and self.raid_total in (3, 4) and RAID_AREAS.get(kind) != self.raid_total:
                # (v28: the top bar's counter says otherwise, and the raid's name wasn't read just now (it is the
                #  picked raid, or a name from an earlier raid): x/4 can only be Marines; x/3 can't be Marines: the
                #  picked raid if that fits, else Curse City, the old guess)
                kind = "marines" if self.raid_total == 4 else (
                    picked if RAID_AREAS.get(picked) == 3 else "curse")
            self.raid_kind = kind
            if not self.raid_seen and entered not in RAID_NAMES and self.raid_total != 4:
                # v46 (a member's log and video, Dec 12: a Fire Clan raid started by hand, F7, and Curse City's path
                # was walked, three times: the raid's name was never read, Raids & Paths said Curse City, and both
                # count x/3). Nothing on the screen told the raid: the log says what is played, and why.
                self.note(f"The raid's name wasn't seen (it shows on the banner when a raid starts): playing "
                          f"{RAID_NAMES[kind]}'s path, "
                          + ("the raid picked on Raids & Paths" if page == kind else
                             f"as Raids & Paths has {RAID_NAMES.get(page, 'no raid')} picked" if page not in RAID_ORDER
                             else "which fits its area counter")
                          + ". In another raid? Turn the macro off, pick that raid on Raids & Paths, and turn it on again.")
        if name == "marines":
            return {}                             # (v28: the old castle-click Marines route is retired)
        if self.route_mode == "speedrun":
            sp = self.cfg.get("speedrun") or {}
            own = RAID_SECTIONS.get(self.raid_kind)
            if name == "curse" and own:
                # Fire Clan / Ant Hive / Marines: the path picked for that raid, in Curse City's place: a built-in
                # one, or (v30) one of your own made for that raid: the raid's Default with your parts and boss
                pick = raid_path_pick(self.cfg, self.raid_kind)
                own = raid_builtin_paths(self.raid_kind)[pick][1]
                if sp.get(own):
                    return sp[own]
            if name == "curse" and self.path_mode in CURSE_PATHS:
                # Default
                built = CURSE_PATHS[self.path_mode][1]
                if sp.get(built) or DEFAULT_CONFIG["speedrun"].get(built):
                    return sp.get(built) or DEFAULT_CONFIG["speedrun"][built]
            if name == "curse" and (sp.get("curse_path1") or sp.get("curse_new")):
                # (any old, removed path choice plays the default path, Default. v39: also "new" = Default (Fast - if
                # it works it works) and "fixed" = Default (Stairs Stage 3), which were removed.)
                return sp.get("curse_path1") or sp["curse_new"]
            return sp.get(name) or {}
        return self.cfg.get(name) or {}

    def raid_path_name(self, raid):
        """The name of the path picked for Fire Clan / Marines / Ant Hive: "Default", "Default (7/7)", or the name
        of your own path."""
        pick = raid_path_pick(self.cfg, raid)
        return pick[3:] if pick.startswith("my:") else raid_builtin_paths(raid).get(pick, ("Default",))[0]

    def raid_label(self):
        """ "Curse City" / "Fire Clan" / "Ant Hive" / "Marines": the raid being played, for the log and the webhook."""
        return RAID_NAMES.get(self.raid_kind, "Curse City")

    def chests(self):
        """ "both" / "small" for the raid being played (v63: Fire Clan too: until then it was always "small")."""
        return chests_for(self.cfg, self.raid_kind, bool(self.own_boss))   # (v37: Small chest when unset, always; v46: per raid)

    def small_why(self):
        """Why no chest is opened in this raid, for the log."""
        if self.raid_kind in RAID_SMALL_ONLY and not self.own_boss:
            return self.raid_label()
        if self.cfg.get("chests", "small") == "both":
            return f"the big chest isn't ticked for {self.raid_label()} (Raids & Paths), so Small chest here"
        return "Small chest chosen"

    def unrecorded(self, kind):
        """Speedrun only: this stage has no recording yet (then the bot doesn't move: never half a route)."""
        if self.route_mode != "speedrun" or self.raid_total not in (3, 4) or (kind == "boss" and self.own_boss):
            return False
        sec = self.section("curse")
        if kind == "boss":
            return not (sec.get("boss") or sec.get("boss_timeline"))
        return not (sec.get("scripts", {}).get(str(kind)) or sec.get("timeline", {}).get(str(kind)))

    # -- bookkeeping --
    def note(self, text):
        self.log.append(text)

    def take_notes(self):
        notes, self.log = self.log, []
        return notes

    def reset_run(self):
        self.stage = None          # 1, 2, 3, "boss"
        self.raid_total = None     # areas per stage from the HUD counter: 3 = Curse City, 4 = Marines
        self.prep_pending = False
        self.castle = None
        self.total_wait = None
        self.area_seen = None
        self.gate_wait = self.gate_open = self.gate_seen = None
        self.gate_held = False
        self.timeline = None       # Speedrun: this stage's parts (exact timelines), see on_timeline
        self.tl_i, self.tl_end = 0, None
        self.tl_tries, self.stuck_rule = 0, None   # "If this part gets stuck" (Paths page), see tl_stuck
        self.seen_cards = []
        self.boss_steps = []
        self.boss_next = 0.0
        self.script_steps = []
        self.expect = 1            # the stage we are waiting to see next (None: any)
        self.expect_since = None
        self.expect_for = 25       # ...for this many seconds (then any bar is believed)
        self.walks = 0
        self.late_spawn = False    # (v37: a stage read late, after the macro's own Next Stage / Retry: played from the spawn)
        self.last_walk = None
        self.seen_enemies = False
        self.zero_ticks = 0
        self.stage_since = None
        self.warned = set()
        self.victory_at = None
        self.chest_walked = False
        self.small_walked, self.small_e = False, 0      # (v50: Small chest with the Loot team, see small_loot)
        self.sight_job = None          # (v63: the walk to the chests by sight, and how it ended: sight_walk)
        self.small_played = False       # (v51: the Small chest boss part was played in this raid: small_boss)
        self.chest_stepped = False
        self.e_presses = 0
        self.last_e = 0.0
        self.boss_walked = False
        self.cards_seen_at = None
        self.card_clicks = 0
        self.fast_job = None       # Fast Cards Pick: the clicking handed out last (the macro writes how it ended)
        self.fast_stage = None     # ...the stage it is clicking in (None: not yet in this stage)
        self.fast_next_at = None   # ...and when Next Stage was first read while it clicked
        self.pick_first = None     # (when this card screen's first card click was: for the log)
        self.picked_at = None
        self.next_doubt = None     # (v43: "Next Stage" read mid-stage with no card screen before it: see next_real)
        self.last_click = {}
        self.retry_at = None
        self.confirm_job = None    # the quick click on the question's green Retry handed out last (the macro writes how it ended)
        self.confirmed_at = None   # when that green Retry was clicked for this results screen (see CONFIRM_TOOK)
        # v46 Loot team: this raid's switch to it was handed out; the tries at the Main team on this results screen
        # (loot_on, whether the Loot team may still be on, is kept from raid to raid: see __init__)
        self.loot_asked, self.loot_tries, self.loot_skip, self.team_job = False, 0, False, None
        self.left_at = None        # the queue's raid step is over: it left this results screen to Return (no Retry)
        self.out_at = None         # this raid used the hour's last win: Return, no Retry (see on_results)
        # v28 "Stay on the results screen, then Retry": the time.time() the wins are back (None: not staying), when
        # Retry was last clicked after that, how often, and when it last said so / pressed a key to stay awake
        self.stay_until = self.stay_clicked = self.stay_awake = None
        self.stay_clicks, self.stay_told = 0, -1e9
        self.results_seen = None
        self.res_open_at = None    # when it first tried to open the Results window (from the RAID COMPLETED banner)
        self.key_used_seen = False  # this raid's big chest took a key ("Key used" on its Items Obtained popup)
        self.win_seen = None       # when the Results window first showed (its rewards and numbers fill in after)
        self.res_clicks = 0
        self.res_seen, self.res_looks, self.res_wrong = None, 0, 0      # v84: see results_still, results_again
        self.retry_miss = 0        # v51: how often "Retry did not take" was said at this raid's end
        self.route_mode = None     # "consistent" / "speedrun": taken from the config when the raid starts
        self.own_boss = None       # v78: {"keys", "chest", "wait", "mode"}: the boss part of your own path, see seg_done
        self.raid_kind = "curse"   # "curse" / "fire": taken with it (see section)
        self.path_mode = "1"       # Curse City path ("1" / "2"): taken from the config when the raid starts
        self.count_seen = None     # last enemy count and when it last changed (to spot a stuck character)
        self.count_at = None
        self.nudges = 0
        self.search_i = 0          # how far the chest search has got
        self.claims = 0            # chests opened (one items screen each)
        self.no_keys = None        # when the "Buy Robux and item" (raid keys) popup was closed: no key this raid
        self.chests_switched = getattr(self, "chests_switched", False)   # (set when the Robux popup switched to small)
        self.big_since = None
        self.drift = 0.0
        self.sub_i = 0
        self.approaches = 0
        self.joined_area = None    # started mid-stage in this area: check that enemies are really being fought
        self.join_count = None
        self.burst_done = False
        self.cont_seen = None
        self.last_near = -1e9
        self.last_search = 0.0

    def _cool(self, key, now, seconds):
        """True (and starts the cooldown) if `key` hasn't been done in the last `seconds`."""
        if now - self.last_click.get(key, -1e9) < seconds:
            return False
        self.last_click[key] = now
        return True

    def results_still(self, spot, size, now):
        """v84 (XinRosa, Dec 27 15:23: "it clicked on Mounts instead of results"): does the Results button stand still where it was read? The
        buttons on the left slide in for 0.3 s after a window was closed, and Mounts stands where Results was read on its way. Yes at its
        usual place, anywhere else once two looks in a row say the same, and after four looks in any case (never waiting for ever)."""
        last, self.res_seen = self.res_seen, (spot[0], now)
        if (abs(spot[0] - RESULTS_SPOT[0] * size[0]) <= 0.012 * size[0] or self.res_looks >= 3
                or last is not None and now - last[1] <= 10.0 and abs(last[0] - spot[0]) <= 0.005 * size[0]):
            self.res_looks = 0
            return True
        self.res_looks += 1
        return False

    def results_again(self):
        """v84: the last click on Results brought up another window, which is closed again: that click doesn't count (twice a raid at most:
        then Retry on the banner, as when the Results window doesn't open)."""
        self.res_wrong += 1
        if self.res_wrong <= 2:
            self.res_clicks = max(0, self.res_clicks - 1)
            self.res_open_at = None
            self.last_click.pop("results", None)
            self.last_click.pop("results-open", None)

    def _warn_once(self, key, text):
        if key not in self.warned:
            self.warned.add(key)
            self.note(text)

    # -- the screens --
    def tick(self, obs):
        """What to do now: a list of actions (maybe empty)."""
        lines, now = obs.lines, obs.now
        self.now_last = now
        self.fast_gate = None   # (set while a Speedrun part waits for the area counter: then it's watched quickly)
        self.banner_now = False  # (v32: this look read the "Starting in" banner: stage 1 starts off it, see start_stage)
        job, self.fast_job = self.fast_job, None
        if job and job.get("how") == "loading":
            # Fast Cards Pick clicked until the screen went dark: the card is picked and Next Stage clicked
            self.note(f"Fast Cards Pick: {job.get('clicks', 0)} clicks, the next stage is loading")
            self.next_expected(now)
        if lines:               # (the raid's name is on the "Starting in" banner, the VICTORY banner and the results)
            named = raid_named(lines, obs.size)
            if named:
                self.raid_seen, self.raid_seen_at = named, now
        if self.known_at is None:
            self.known_at = now
        if obs.hud.get("title") or has_phrase(lines, "choose a card", 0.75) or has_phrase(lines, "raid completed", 0.8):
            self.known_at = now
        if self.cfg.get("revive_first"):       # (v39, a switch on the Cards page, off unless switched on)
            plate = obs.hud.get("knocked")     # (the red KNOCKED label, found by its picture: champions.knocked_pic)
            down = knocked_line(lines) if lines and not plate else None
            if plate or down:
                if self.knocked_at is None:
                    self.note("A champion is knocked (" + ("its red KNOCKED label is on the screen" if plate else
                                                           f"read {down[0]!r}")
                              + "): Second Wind is picked first if this stage's cards offer it")
                self.knocked_at = now
        popup = self.buy_popup(lines, obs.size)
        if popup:
            # no raid key for the big chest: close the Robux popup (its X only) and stop pressing E this raid,
            # since every E at the big chest opens it again. Nothing else is clicked while it is up.
            if self.no_keys is None:
                self.note("No raid key: the big chest asks for Robux. Closing that popup (X), skipping the big chest")
                if self.big_phase():
                    # v85: only Big Chests were left to get today, and there is no key: Both chests stays on for tomorrow
                    self.big_over = chest_day(self.clock())
                    self.note("Keep raiding for Big Chests: no raid key left. The raids are over for today")
                elif self.big_on() and self.big_over == chest_day(self.clock()):
                    pass                    # (it was over already)
                elif self.big_on() and self.chests_known()[0] is None and self.cfg.get("keys_small", True):
                    self.big_wait = True    # (the first raid since the start: the results window says how many Small Chests are left: count_wins)
                elif self.cfg.get("chests") == "both" and self.cfg.get("keys_small", True):
                    self.keys_to_small()
                elif self.cfg.get("chests") == "both":
                    # v36 (XinRosa, Dec 8: "some people wanna use their keys right away"): the switch under Both
                    # chests is off: Both chests stays on, only this raid's big chest is skipped; a key obtained
                    # later is used at the next boss, as Both chests always does
                    self.note("Chests: Both chests stays on (your choice on Raids & Paths): a raid key you get is used "
                              "at the next boss")
            self.no_keys = now
            if popup[0] == "x" and self._cool("popup-x", now, 1.5):
                return [("click", popup[1], "close the Robux popup (X)")]
            return []
        if (has_phrase(lines, "retry raid", 0.85) or has_phrase(lines, "restart from the first stage", 0.8)):
            return self.on_confirm(obs)  # the "Retry Raid?" question: the results screen is still behind it
        if has_phrase(lines, "choose a card", 0.75):
            fast = self.fast_cards(obs, "cards")
            return fast if fast is not None else self.on_cards(obs)
        nxt = next_button(lines)         # ("Next Stage", or "Fight Boss" before the boss: v48)
        if nxt and not self.next_real(obs, nxt):
            nxt = None                   # (v43: read in the middle of a stage: not the button, see next_real)
        if nxt:
            fast = self.fast_cards(obs, "next", center(nxt[1]))
            return fast if fast is not None else self.on_next(obs, center(nxt[1]))
        cont = has_phrase(lines, "click to continue", 0.8)
        items = has_phrase(lines, "items obtained", 0.85)
        if cont:
            self.cont_spot = center(cont[1])
        if not cont and items and self.cont_seen is not None and now - self.cont_seen < 6.0:
            # the pulsing "Click to continue..." text was not read this time, but the Items Obtained popup is still up
            cont = ("Click to continue", (0, 0, 0, 0))
        if cont:
            if items and not self.key_used_seen:
                # the big chest opened with a raid key: "Key used" right under the "Items Obtained" title (not the
                # Results window's own "Key used" label, which sits low on the right behind the popup)
                ix0, iy0, ix1, iy1 = items[1]
                th = max(iy1 - iy0, 8)
                for text, rect in lines:
                    cx = (rect[0] + rect[2]) // 2
                    if (phrase_score("keyused", normalize(text)) >= 0.85 and iy1 - 0.3 * th <= rect[1] <= iy1 + 2.5 * th
                            and ix0 - th <= cx <= ix1 + th):
                        self.key_used_seen = True
                        self.session["keys_used"] = self.session.get("keys_used", 0) + 1
                        self.keys_used_new += 1
                        self.note("Big chest opened with a raid key (Key used)")
                        break
            if self.stage == "boss" and (self.cont_seen is None or now - self.cont_seen > 2.5):
                self.claims += 1  # a new items screen = one more chest opened
                self.note(f"Chest {self.claims} opened")
                self.search_i, self.last_search, self.e_presses, self.last_near = 0, now, 0, -1e9
            self.cont_seen = now
            if self._cool("continue", now, 1.2):
                self.note("Items screen: clicking to continue")
                spot = self.cont_spot if cont[1] == (0, 0, 0, 0) and self.cont_spot else center(cont[1])
                return [("click", spot, "Click to continue")]
            return []
        # v38 (XinRosa's log, Dec 9 01:19, the Fast reader: in the middle of stage 1 the results screen was "seen" and
        # Retry clicked where it usually is. The Retreat button, bottom right in every fight, had come out as
        # "Return"): what stands in that corner is never the results screen's Return or Retry.
        mid = [(t, r) for t, r in lines if not (center(r)[0] >= 0.86 * obs.size[0] and center(r)[1] >= 0.84 * obs.size[1])]
        known = has_phrase(lines, "raid completed", 0.8) or (has_phrase(mid, "return", 0.9) and has_phrase(mid, "retry", 0.8))
        if not known and results_body(lines):
            # (v40: a lost raid's window on the Fast reader, see RESULTS_BODY; Retry is then found by its colour)
            known = True
            self._warn_once(f"results-body-{self.runs}", "Results window: known by its headings (the words on its "
                            "buttons weren't read)")
        if known:
            # "RAID COMPLETED - Your Big Chest is waiting": Retry now would throw the big chest away. Go and open it
            # first (it takes a key); once it is open the banner says "Retry, or regroup in Champion City".
            waiting = has_phrase(lines, "your big chest is waiting", 0.8) or has_phrase(lines, "chest is waiting", 0.85)
            if waiting and self.chests() != "small" and self.stage == "boss" and self.victory_at is not None and self.no_keys is None:
                if self.big_since is None:
                    self.big_since = now
                    self.note("The big chest is still waiting: going to open it before Retry")
                if now - self.big_since < self.cfg.get("big_chest_wait", 45):
                    return self.on_boss(obs)
                self._warn_once("big-gave-up", "The big chest did not open in time (no key?): retrying anyway")
            return self.on_results(obs)
        left = self.quick_left(obs)
        if left is not None:
            return left
        if has_phrase(lines, "stage completed", 0.85):
            return []
        # after picking a card the Next Stage button can be there without its text being read
        if self.picked_at is not None and now - self.picked_at < 20:
            spot = obs.green()
            if spot and self._cool("next", now, 2.0):
                self.note("Next Stage button (found by its colour): clicking it")
                return self.after_next(obs, spot)
        chest = self.stage == "boss" and bool(self.chest_prompt(lines))  # "E  Chest / Open" appears next to you
        if (has_phrase(lines, "victory", 0.85) or chest) and self.victory_at is None and self.stage == "boss":
            self.victory_at = now - (self.cfg.get("chest_wait", 6) if chest else 0)  # chest is there: no waiting
            self.note("Chest is there: the boss is down" if chest else "VICTORY: the boss is down, the chest comes next")
        elif (chest and self.victory_at is not None and self.stage == "boss" and self.chests() != "small"
              and self.claims == 0 and not self.burst_done
              and now - self.victory_at < self.cfg.get("chest_wait", 6)):
            # v25 (XinRosa: "the E prompt was there and it just stood there"): VICTORY was seen first and the chest's
            # "E Open" is up before the 6 s wait is over: no more waiting, E now
            self.victory_at = now - self.cfg.get("chest_wait", 6)
            self.note("The chest's E prompt is up: opening it now (not waiting the rest of the 6s)")
        elif (chest and self.victory_at is not None and self.claims == 0 and not self.burst_done
              and now - self.victory_at < self.cfg.get("chest_wait", 6)):
            # v25: VICTORY was seen first and the 6 s for the chest were running, but its "E Open" prompt is up
            # already: no more waiting (XinRosa: "the chest was in front of me with the E prompt and the Es came late")
            self.victory_at = now - self.cfg.get("chest_wait", 6)
            self.note("The chest's E prompt is up already: opening now")
        title = obs.hud.get("title")
        area = obs.hud.get("area")
        seg = self.seg_check(obs, lines, title, area)
        if seg is not None:
            return seg
        if not title and self.stage is None and has_phrase(lines, "starting in", 0.8):
            # the "Curse City - Raid - Starting in 3" banner covers the top bar, but you can already move:
            # Speedrun Curse City starts its first part right away
            named = raid_named(lines, obs.size)
            total = RAID_AREAS[named] if named else self.raid_total
            coming = self.expect if self.expect in (1, 2, 3, "boss") else (1 if self.expect is None else None)
            if total in (3, 4) and self.raid_total is None and self.route_mode is None:
                self.raid_total = total           # (before section() below picks the raid's path)
            sc = self.section("curse")
            if total in (3, 4) and coming and (sc.get("boss_timeline") if coming == "boss"
                                               else sc.get("timeline", {}).get(str(coming))):
                self.raid_total = total
                self.note(f"'Starting in' banner: {self.raid_label()} {'boss' if coming == 'boss' else f'stage {coming}'}, "
                          "starting your speedrun recording")
                title = ("boss",) if coming == "boss" else ("stage", coming)
                self.banner_now = True
        if (self.expect in (1, 2, 3) and self.stage is None and self.expect_since is not None
                and now - self.expect_since >= (20.0 if self.expect == 1 else 8.0)):   # (after Retry: loading)
            hud = obs.hud
            self._warn_once(f"slow-{self.expect}", f"Stage {self.expect} isn't recognised yet: the top bar reads "
                            f"title {hud.get('title')}, area {hud.get('area')}, enemies {hud.get('enemies')}")
            if not title and area and area[0] == 1 and area[1] > 1:
                # the "Raid - Stage N" title can't be read, but the area counter is back at 1: the new stage is on
                self._warn_once(f"notitle-{self.expect}", f"Can't read the stage title, but the area counter "
                                f"restarted: this is stage {self.expect}")
                title = ("stage", self.expect)
        if title:
            return self.on_raid(obs, title)
        if self.stage == "boss" and self.victory_at is not None:
            return self.on_boss(obs)  # the top bar may be gone after VICTORY: the chest part goes on anyway
        return self.on_other(obs)

    # -- v70: the new raid layout (game v2.0): the segments are played by champions --
    def seg_raid(self, lines, size):
        """Which raid this is, for the segment paths: the name on the screen, else the raid the macro went into,
        else the one last read, else the one picked."""
        named = raid_named(lines, size)
        if named:
            return named
        entered = getattr(self, "raid_entered", None)
        if entered in RAID_NAMES:
            return entered
        if self.raid_seen in RAID_NAMES:
            return self.raid_seen
        picked = str((self.cfg or {}).get("auto_raid", "curse"))
        return picked if picked in RAID_NAMES else None

    def seg_check(self, obs, lines, title, area):
        """v70: a raid of the new layout is starting (its "Starting in" banner, or the "Raid - Segment 1" bar): the
        segment path is played (the "segments" action); the brain takes over again at "Raid - Boss". None: not
        such a moment (the brain goes on as before). [] : nothing to do now."""
        if self.stage == "seg":
            return []
        banner = not title and self.stage is None and has_phrase(lines, "starting in", 0.8)
        segt = bool(title and title[0] == "segment")
        if not (banner or segt):
            return None
        if self.expect == "boss" and self.expect_since is not None and 0.0 <= obs.now - self.expect_since < 180:
            # (Fight Boss was just clicked: the old segment bar for a moment, or the boss's own "Starting in"
            # banner, which the brain handles as before: never the segments again)
            return None if banner else []
        if segt and self.stage is not None:
            return []                       # (a segment bar while the brain is in another stage: not ours to play)
        raid = self.seg_raid(lines, obs.size)
        if raid not in SEG_RAIDS:
            self._warn_once(f"seg-none-{raid}", f"{RAID_NAMES.get(raid, 'This raid')} has no path for the game's new "
                            "raid layout (Segment 1 and 2, 7 rooms) yet: the macro doesn't move in it")
            return []
        # Time since the click cannot prove that the character is still in the first room.
        # Only a managed run can re-enter the known raid and tier after leaving it.
        guarded = self.cfg.get("raid_entry") is True
        if area and area[0] >= 2:
            if (guarded and segt and area[1] == 7 and area[0] <= 7
                    and getattr(self, "leave_fn", None) is not None):
                self.stage, self.stage_since = "seg", obs.now
                self.seg_job = {"raid": raid, "late_room": area[0]}
                return [("segments", self.seg_job, "segments")]
            self._warn_once("seg-joined", f"{RAID_NAMES[raid]}: the raid is already in room {area[0]}/{area[1]}: the "
                            "segment path can't be played from here (start the macro before the raid starts)")
            return []
        if segt and title[1] == 2:
            return []
        if guarded and segt and (not area or tuple(area) != (1, 7) or title[1] not in (None, 1)):
            self._warn_once("seg-room", "Reading the raid room before starting the path.")
            return []
        return self.seg_start(obs, raid)

    def seg_start(self, obs, raid):
        now = obs.now
        self.own_boss = None                        # (v78: this raid's own boss part comes with seg_done)
        if self.route_mode is not None and self.raid_kind != raid:
            self.route_mode = None                  # (the path is taken again at the boss, for this raid)
        self.stage, self.stage_since = "seg", now
        self.expect = None
        self.raid_seen, self.raid_seen_at = raid, now
        self.raid_total = RAID_AREAS.get(raid)      # (the boss stage after it: that raid's boss part, as before)
        if self.run_started is None:
            self.run_started = now
            self.full_run = True
        self.entered_at = None
        self.seg_job = {"raid": raid}
        self.note(f"{RAID_NAMES[raid]}: the game's new raid layout: your segment path (7 rooms), then the boss as before")
        return [("segments", self.seg_job, "segments")]

    def seg_done(self, job, now):
        """The segments are over (champions.seg_raid_run): job["got"] True = Fight Boss was clicked: the boss stage
        is expected next. False: it stopped (a lost raid: its results window; else the log says why)."""
        self.seg_job = None
        self.stage = None
        # v78: your own path's boss part, else the raid's built-in one of the same shape (RAID_FIGHTS), else None
        self.own_boss = (job.get("boss") or built_fight(self.cfg, job.get("raid"))) if job.get("got") else None
        if job.get("got"):
            # The segment worker can run for minutes between two brain ticks.
            # Fight Boss is fresh evidence. Genuine missing screens still time out.
            self.known_at = now
            self.expect, self.expect_since, self.expect_for = "boss", now, 60
        else:
            self.expect = None

    # -- results / retry --
    def leaving(self):
        """The queue (F5) wants out after this raid: Return instead of Retry (leave_fn is set by the queue)."""
        fn = getattr(self, "leave_fn", None)
        try:
            return bool(fn and fn())
        except Exception:
            return False

    def staying(self):
        """v28, "When the hour's 15 wins are used": the choice is "Stay on the results screen, then Retry" and it
        applies to this run (stay_fn is set by the macro: F4 and F7, never the Queue or its presets)."""
        fn = getattr(self, "stay_fn", None)
        try:
            return bool(fn and fn())
        except Exception:
            return False

    def stay_tick(self, obs):
        """The hour's wins are used and the choice is to stay: nothing until the wins are back (a jump every 9
        minutes, XinRosa's number: you can jump on the results screen, and Roblox disconnects after 20 minutes
        without input), then Retry: every 6 s until the raid loads, 5 times at most; after that it gives up and
        leaves the usual way (Return)."""
        now, clock = obs.now, self.clock()
        back = time.strftime("%H:%M", time.localtime(self.stay_until))
        if clock < self.stay_until + 3:
            if now - self.stay_told >= 600:
                self.stay_told = now
                left = max(0, int(self.stay_until - clock))
                self.note(f"Staying on the results screen: the wins are back at {back} (in {left // 60} min), then "
                          "Retry")
            if self.stay_awake is None:
                self.stay_awake = now
            if now - self.stay_awake >= STAY_JUMP:
                self.stay_awake = now
                self.note(f"Staying on the results screen: a jump (every {STAY_JUMP // 60} minutes, so Roblox "
                          "doesn't disconnect you for standing still)")
                return [("press", "space", "a jump, so Roblox doesn't disconnect")]
            return []
        for text, _rect in obs.lines:
            m = re.search(r"retry\W*([0-9]{1,2})\s*[:.;]\s*([0-9]{2})", text, re.I)
            if m and clock < self.stay_until + 120:
                if self._cool("stay-cd", now, 15.0):
                    self.note(f"It is past {back}, but Retry still shows a timer ({m.group(1)}:{m.group(2)}): waiting")
                return []
        if self.stay_clicked is not None and now - self.stay_clicked < 6.0:
            return []
        if self.stay_clicks >= 5:
            self.note("!! Retry didn't start a raid after 5 clicks: leaving the usual way (Return)")
            self.stay_until = None
            self.stay_failed = True
            self.left_at = self.out_at = now
            return []
        retry = None
        for text, rect in obs.lines:
            norm = normalize(text)
            if 0 < len(norm) <= 8 and phrase_score("retry", norm) >= 0.85:
                retry = (text, rect)
        spot = center(retry[1]) if retry else obs.yellow()
        if spot is None:
            w, h = obs.size
            spot = (int(RETRY_SPOT[0] * w), int(RETRY_SPOT[1] * h))
        self.stay_clicks += 1
        self.stay_clicked = now
        self.raids_back = None
        self.expect, self.expect_since, self.expect_for = 1, now, 90
        self.note(f"The wins are back ({back}): clicking Retry" + (f" again ({self.stay_clicks}/5)"
                                                                   if self.stay_clicks > 1 else ""))
        return [("click", spot, "Retry")] + self.quick_confirm(obs)

    def day_done(self, now=None):
        """v86 (XinRosa, Dec 27 20:00: "the xx:00 hourly raid was so old. It was when game had it reset hourly. Now its daily"): the day's Small Chests are used
        up. When to look again: once more at the next full hour (a number can be read wrong: a member's 41 was a 1 once), and when that look says the same, not
        before the daily refill."""
        now = self.clock() if now is None else now
        if self.cfg.get("wins_out") == "stay":      # (it waits on the results window and tries Retry there)
            return next_hour(now)
        day, looks, last = self.done_looks
        looks = 1 if day != chest_day(now) else looks + 1 if now - last > 120 else looks
        self.done_looks = (chest_day(now), looks, now)
        return next_hour(now) if looks < 2 else max(next_hour(now), chest_refill(now))

    def raids_out(self):
        """True while the hour's raid wins are used up (until xx:00)."""
        if self.raids_back is not None and self.clock() >= self.raids_back:
            self.raids_back = None
        return self.raids_back is not None

    def chests_now(self):
        """v70: "Small Chests left today" as last read on a results window: (left, of), or None. v89: after the daily refill (08:00 UTC) all of them
        again: the number read before it isn't today's (XinRosa's messages of Jan 2 said 27/60 for an hour)."""
        seen, known = getattr(self, "daily_left", None), getattr(self, "daily_known", None)
        return (seen[1], seen[1]) if seen and known and known[1] != chest_day(self.clock()) else seen

    def chests_set(self, left, of=60):
        """v83: a sure number of Small Chests left today, wherever it was read."""
        self.daily_mode, self.daily_left = True, (int(left), int(of))
        self.daily_known, self.daily_doubt = (int(left), chest_day(self.clock()), self.runs), 0

    def chests_known(self):
        """v83: (the last sure number of today, or None; the raids counted since then)."""
        k = self.daily_known
        return (k[0], max(0, self.runs - k[2])) if k and k[1] == chest_day(self.clock()) else (None, 0)

    def chests_sure(self, seen, bar):
        """v83: a results window's number, put right when a digit was lost (chests_decide). None: it says the day's chests are used up
        and nothing else says so: one raid more first, then it is believed."""
        read, of = seen[0]
        raw, before = max(d[0] for d in seen), self.daily_raw
        self.daily_raw = raw
        known, played = self.chests_known()
        left, sure = chests_decide([d[0] for d in seen], of, bar, known, max(1, played), self.bar_ok)
        if raw <= CHESTS_KEEP and left != raw and raw == before and not (bar is not None and bar >= 5):
            left, sure = raw, True              # (a raid later it says the very same: then it is that. A lost digit would have moved on)
        if bar is not None and left >= 8 and sure and abs(bar - left) <= 3:
            self.bar_ok = True
        if left != read:
            self.note(f"Small Chests left today was read as {read}/{of}. It is {left}/{of}")
        if left <= CHESTS_KEEP and not sure:
            self.daily_doubt += 1
            if self.daily_doubt < 2:
                self.note(f"Small Chests left today reads {left}/{of}, but nothing else says so"
                          + (f" (it was {known} before)" if known is not None else "") + ": one raid more, then it counts")
                return None
        self.chests_set(left, of)
        return left, of

    def big_on(self):
        """v85: Keep raiding for Big Chests is switched on, and this raid's big chest is opened (Both chests, and the raid ticked)."""
        return bool(self.cfg.get("keep_big")) and self.chests() == "both"

    def big_phase(self):
        """v85: the day's Small Chests are used up and the raids go on for Big Chests: until a raid key is missing."""
        known = self.chests_known()[0]
        return self.big_on() and self.big_over != chest_day(self.clock()) and known is not None and known <= CHESTS_KEEP

    def big_goes_on(self, lines, won):
        """v85, "Keep raiding for Big Chests" (XinRosa, Dec 27: "Yes please, it'd be "Both chests""): asked on the results window of a raid when the
        day's Small Chests are used up. True: the next raid all the same, its big chest takes a raid key. The game asks for Robux (no key left):
        over for today. Never for ever without a big chest: a few won raids in a row, then a rest until xx:00 and one more try."""
        used = self.session.get("keys_used", 0)
        opened = used != self.big_used or self.claims >= 1 or has_phrase(lines, "key used", 0.85) is not None
        self.big_used = used
        if not self.big_phase():
            return False
        if won:
            self.big_miss = 0 if opened else self.big_miss + 1
        if self.big_miss >= BIG_MISSES:
            self.big_miss = BIG_MISSES - 1
            self.note("!! Keep raiding for Big Chests: no Big Chest in the last raids. A rest until xx:00, then one more try")
            return False
        if self.big_told != chest_day(self.clock()):
            self.big_told = chest_day(self.clock())
            self.note("Keep raiding for Big Chests: today's Small Chests are used up. The raids go on as long as you have raid keys")
        return True

    def keys_to_small(self):
        """Out of raid keys: Small chest from now on (saved by the macro: chests_switched)."""
        self.cfg["chests"] = "small"
        self.chests_switched = True
        self.note("Chests: out of raid keys, switched to Small chest (change it back on the Raids page "
                  "when you have keys again)")

    def wins_now(self):
        """The raid wins left this hour, as far as it knows: (number, read from the screen?) or None when nothing
        was read or counted in this hour yet."""
        hour = time.strftime("%Y%m%d%H", time.localtime(self.clock()))
        won = self.hour_wins[1] if self.hour_wins[0] == hour else 0
        if self.wins_read and self.wins_read[0] == hour:
            return max(0, self.wins_left - (won - self.wins_read[1])), True
        if won:
            return max(0, RAID_WINS - won), False
        return None

    def count_wins(self, lines, won, fine=None):
        """A raid just ended (its results window is up): keep count of the hour's wins. True when none are left.
        The number comes from the screen ("Wins left N/15", top right): the whole-screen reading, a close-up
        reading and the lit boxes next to it (fine = Observation.wins()), put together by wins_decide. Raids only
        stop on a 0 that is confirmed (both readings say 0, or the count / the boxes agree); a single unconfirmed
        0 gets one more raid first (it could be a 10 whose 1 wasn't read). Only when nothing can be read: the
        macro's own count (the last number read this hour minus the wins since; nothing read this hour: 15 minus
        the wins counted)."""
        now = self.clock()
        hour = time.strftime("%Y%m%d%H", time.localtime(now))
        if self.hour_wins[0] != hour:
            self.hour_wins = [hour, 0]
        if won:
            self.hour_wins[1] += 1
        # v70 (game v2.0, Dec 18: "The hourly cap is gone! Regular raids and Auto Raid share a daily limit on repeat
        # Small Chests"): the results window says "Small Chests left today 57/60". Where that is read, the hour's 15
        # wins don't count any more: the raids go on until it says 0 (and never stop by the macro's own count).
        seen = [d for d in (daily_left_in(lines), daily_left_in((fine or {}).get("lines") or [])) if d is not None]
        daily = seen[0] if seen else None
        if daily is not None or has_phrase(lines, "left today", 0.8):
            self.daily_mode = True
        if getattr(self, "daily_mode", False):
            if daily is None:
                return False
            daily = self.chests_sure(seen, (fine or {}).get("chests"))
            if daily is None:
                return False
            if daily[0] != getattr(self, "daily_told", None):
                self.daily_told = daily[0]
                self.note(f"Small Chests left today: {daily[0]}/{daily[1]}")
            if self.big_wait:                           # (v85: no raid key in this raid, and only now it is known what is left)
                self.big_wait = False
                if daily[0] > CHESTS_KEEP:
                    self.keys_to_small()
                else:
                    self.big_over = chest_day(self.clock())
            if daily[0] > CHESTS_KEEP:
                self.big_miss, self.big_now, self.big_used = 0, False, self.session.get("keys_used", 0)
                return False
            self.big_now = self.big_goes_on(lines, won)       # (v85)
            if self.big_now:
                return False
            self.raids_back = next_hour(now) if self.big_phase() else self.day_done(now)       # (big_phase: a rest for the Big Chests only)
            self.note(f"{daily[0]} Small Chest{'s' if daily[0] != 1 else ''} left today: the day's raids are done; looked at again at "
                      + time.strftime("%H:%M", time.localtime(self.raids_back)))
            return True
        fine = fine or {}
        whole = wins_left_in(lines)
        close = wins_left_in(fine.get("lines") or [])
        if close is None:
            close = next((v for v in (wins_value(t) for t, _ in fine.get("lines") or [] if "/" in t or "|" in t)
                          if v is not None), None)
        boxes = fine.get("boxes")
        expected = None
        if self.wins_read and self.wins_read[0] == hour and self.wins_sure:
            expected = max(0, self.wins_left - (self.hour_wins[1] - self.wins_read[1]))
        left, sure = wins_decide(close, whole, boxes, expected, self.boxes_ok)
        if left is not None:
            if boxes is not None and left >= 6 and abs(boxes - left) <= 1:
                self.boxes_ok = True
            if close != whole or left not in (close, whole):
                self.note(f"Wins left: read {whole if whole is not None else '-'} on the whole screen, "
                          f"{close if close is not None else '-'} close up, "
                          f"{boxes if boxes is not None else '-'} boxes lit: it is {left}/{RAID_WINS}")
            if left == 0 and not sure and not (close == 0 and whole == 0):
                self.zero_doubt += 1
                if self.zero_doubt < 2:
                    self.note(f"Wins left reads 0/{RAID_WINS}, but only one reading says so and nothing confirms "
                              "it (a 10 whose 1 wasn't read looks the same): one more raid, then it is sure")
                    return False
            else:
                self.zero_doubt = 0
            self.wins_left, self.wins_read, self.wins_sure = left, (hour, self.hour_wins[1]), sure
        elif self.wins_read and self.wins_read[0] == hour:
            left = self.wins_left - (self.hour_wins[1] - self.wins_read[1])
        else:
            left = RAID_WINS - self.hour_wins[1]
        if left > 0:
            return False
        self.raids_back = next_hour(now)
        return True

    def on_results(self, obs):
        now = obs.now
        if getattr(self, "left_at", None) is not None:
            return []          # (done: the queue clicks Return and goes on)
        if self.stay_until is not None:
            return self.stay_tick(obs)
        if self.retry_at is not None and now - self.retry_at < 4.0:
            return []       # (v25: was 2 s. The question's green Retry is clicked within a second of the yellow one
            #                  now, and the results window is still up for a moment after that: in XinRosa's run the
            #                  yellow Retry was clicked a second time into the loading, for nothing)
        job = self.confirm_job
        if job is not None and job.get("how") == "gone":
            self.confirm_job = None
            if self.retry_at is not None and 0 <= now - job.get("at", -1e9) < 20.0:
                self.confirmed_at = job["at"]      # (the quick click got the green Retry, right after the yellow one)
        if self.confirmed_at is not None:
            if now - self.confirmed_at < CONFIRM_TOOK:
                return []   # (v40: the green Retry was clicked: the raid is loading, see CONFIRM_TOOK)
            self.confirmed_at = None
        if self.cont_seen is not None and now - self.cont_seen < 1.0 and self.cont_spot and self._cool("continue", now, 1.2):
            self.note("Items screen still up: clicking to continue before Retry")
            return [("click", self.cont_spot, "Click to continue")]
        if self.cont_seen is not None and now - self.cont_seen < 1.0:
            return []
        back = self.loot_back(obs)          # (v46 Loot team: the Main team first, then Retry / Return as always)
        if back is not None:
            return back
        # raid cooldown: the Retry button is grey with a timer ("Retry 0:42", a lock): wait until it's plain Retry
        for text, rect in obs.lines:
            m = re.search(r"retry\W*([0-9]{1,2})\s*[:.;]\s*([0-9]{2})", text, re.I)
            if m and not self.leaving() and wins_left_in(obs.lines) != 0:
                left = int(m.group(1)) * 60 + int(m.group(2))
                if self._cool("raid-cd", now, 15.0):
                    self.note(f"Raid cooldown: Retry unlocks in {left // 60}:{left % 60:02d}, waiting")
                self.retry_at = None
                return []
        again = self.retry_at is not None and now - self.retry_at < 20  # the first Retry click did not take
        retry = None
        for text, rect in obs.lines:  # the button says just "Retry"; the banner under it is longer
            norm = normalize(text)
            if 0 < len(norm) <= 8 and phrase_score("retry", norm) >= 0.85:
                retry = (text, rect)
        # (v51: is the Results window up? Asked here already: the banner's Retry and the big window's are elsewhere)
        lines = obs.lines
        window = any(has_phrase(lines, p, 0.8) for p in ("obtained rewards", "your stats", "current party",
                                                         "damage dealt", "enemies defeated"))
        banner = None if retry or window else banner_retry(lines, obs.size)     # (v51: see BANNER_RETRY)
        spot = center(retry[1]) if retry else banner if banner else obs.yellow()
        guess = None
        if spot is None:
            w, h = obs.size
            spot = (int(RETRY_SPOT[0] * w), int(RETRY_SPOT[1] * h))
            seen = [f"{t.strip()[:20]!r} at {center(r)[0]},{center(r)[1]}" for t, r in obs.lines
                    if phrase_score("return", normalize(t)) >= 0.8 or phrase_score("raidcompleted", normalize(t)) >= 0.8][:3]
            # v40 (members' logs, Dec 8-9, Fast reader): this used to be written the moment the RAID
            # COMPLETED banner showed without a readable Retry, although the macro went on to open the Results
            # window and clicked the real Retry there. It is written only when this spot is really clicked now.
            guess = ("Retry button not found by text or colour: clicking where it normally is"
                     + (f" (read: {'; '.join(seen)})" if seen else ""))
        if again:
            self.retry_at = now
            self.retry_miss = getattr(self, "retry_miss", 0) + 1
            if self.big_now and self.retry_miss >= BIG_RETRIES:
                # v85: nobody has seen Retry with no Small Chests left yet: if it doesn't work then, it isn't clicked for ever
                self.big_now = False
                self.note("!! Keep raiding for Big Chests: Retry doesn't work with no Small Chests left. A rest until xx:00, then into the raid again")
                self.raids_back = next_hour(self.clock())
                self.left_at = self.out_at = now
                return []
            if not window and self.retry_miss % RETRY_MISSES == 0:
                # v51 (a member's log: the same click every 4 s for six minutes): it is not repeated for ever. Every
                # third time, with no Results window up, the Results button (left) instead: from the big window
                # Retry is found by its word or its colour.
                rspot = results_spot(lines, obs.size)
                if rspot is not None:
                    self.note(f"Retry did not take {self.retry_miss} times and the Results window is not open: clicking "
                              "Results to open it, then Retry there")
                    return [("click", rspot, "Results")]
            if guess:
                self._warn_once("retry-guess", guess)
            if banner:
                self._warn_once("banner-retry", BANNER_SAYS)
            self.note("Retry did not take: clicking it again")
            return [("click", spot, "Retry")] + self.quick_confirm(obs)
        # Retry from the Results window (Obtained Rewards, Your Stats), not from the RAID COMPLETED banner: the
        # webhook screenshot and the key count are taken there. After the chests it pops up by itself: give it a
        # few seconds, then open it with the Results button (left); still nothing: Retry on the banner anyway.
        if not window:
            if self.res_open_at is None:
                self.res_open_at = now
            if now - self.res_open_at >= 10.0 and self.res_clicks == 0:
                # v51 (a member's log, 14:20: "The Results window didn't open: clicking Retry on the banner instead"
                # without one click on Results before it: the ten seconds had started earlier in the raid and were
                # over). It never gives up on the Results window before it has clicked its button: the ten seconds
                # start again, with the wait before the first click already done.
                self.res_open_at = now - 4.0
            if now - self.res_open_at < 10.0:
                # with both chests opened the window pops up by itself (give it 4s); no raid key (the Robux popup was
                # closed): it never will, so open it right away (v84: nor after the small chest alone: the big one is left)
                grace = 0.0 if self.no_keys is not None or self.small_e else 4.0
                rspot = results_spot(lines, obs.size)
                still = rspot is None or self.results_still(rspot, obs.size, now)       # (v84)
                if (now - self.res_open_at >= grace and self.res_clicks < 2 and still
                        and now - self.last_click.get("results", -1e9) >= 3.0 and self._cool("results-open", now, 3.0)):
                    self.res_clicks += 1
                    if rspot is not None:
                        self.note("The big chest is left: the Results window with its button, then Retry" if self.small_e and self.no_keys is None else
                                  "Results window didn't pop up: opening it (rewards) before Retry")
                        return [("click", rspot, "Results")]
                return []
            self._warn_once("results-window", "The Results window didn't open: clicking Retry on the banner instead")
        else:
            # the window opens empty (rewards blank, numbers at 0) and fills in over about a second: wait for that,
            # so the webhook screenshot and the key check see the rewards
            if self.win_seen is None:
                # (v32: when the macro saw the window come up by its picture, the second counts from then)
                since = obs.hud.get("results_since")
                self.win_seen = since if since is not None and 0.0 <= now - since <= 10.0 else now
            if now - self.win_seen < 1.0:        # (v24: was 2 s; in XinRosa's video it is filled in after 1 s)
                return []
        # how did it end? The results panel's title: "Raid Completed", "Raid Lost" (DEFEAT) or "Out of Time"
        lines = obs.lines
        result = ("timeout" if has_phrase(lines, "out of time", 0.8) else
                  "lost" if has_phrase(lines, "raid lost", 0.85) else
                  "win" if has_phrase(lines, "raid completed", 0.8) else None)
        if self.results_seen is None:
            self.results_seen = now
        if result is None and now - self.results_seen < 3.0:
            return []  # the title wasn't read yet: look again before clicking Retry
        if result is None:  # still not read: go by what the raid showed
            result = "win" if self.victory_at is not None else "lost" if self.stage is not None else None
        self.retry_at = now
        seen = self.stage is not None   # the bot followed this raid (not just started on its results screen)
        timed = self.run_started is not None and self.full_run
        if self.run_started is not None:
            self.last_run_seconds = now - self.run_started
        self.run_started = None   # the next raid's clock starts at its first stage
        self.runs += 1
        self.last_result = result if seen else None   # (only raids it saw count as a win or a loss)
        result = self.last_result
        ses = self.session
        if result == "win":
            ses["wins"] += 1
        elif result in ("lost", "timeout"):
            ses["losses"] += 1
            ses["timeouts"] += result == "timeout"
        if timed:
            ses["raid_secs"] += self.last_run_seconds
            ses["timed"] += 1
        self.last_cycle = None
        if timed and self.last_results_at is not None and now - self.last_results_at < 1800:
            self.last_cycle = now - self.last_results_at
            ses["cycle_secs"] += self.last_cycle
            ses["cycles"] += 1
        self.last_results_at = now
        self.last_timed = timed
        took = f" ({int(self.last_run_seconds // 60)}m{int(self.last_run_seconds % 60):02d}s)" if self.last_run_seconds else ""
        how = {"win": "won", "lost": "lost (defeat)", "timeout": "lost (out of time)"}.get(result, "done")
        out = self.count_wins(lines, result == "win", obs.wins())
        queue_out = self.leaving()
        stay = out and not queue_out and self.staying()
        leave = queue_out or (out and not stay)
        self.note(f"Raid #{self.runs} {how}{took}: "
                  + (f"wins left 0/{RAID_WINS}: staying on this results screen until "
                     f"{time.strftime('%H:%M', time.localtime(self.raids_back))}, then Retry (your choice on Raids "
                     "& Paths; no Return, so the raid stays yours even if it leaves the raid menu)" if stay
                     else f"wins left 0/{RAID_WINS}: no more raids until "
                     f"{time.strftime('%H:%M', time.localtime(self.raids_back))} (Return, no Retry)" if out
                     else "queue: this raid step is done (Return, no Retry)" if leave
                     else "clicking Retry" + (f" (wins left {self.wins_left}/{RAID_WINS})"
                                              if self.wins_read and self.wins_read[0] == self.hour_wins[0] else "")))
        named = raid_named(lines)             # ("Marines (Tier 13)" on the Results window)
        if self.raid_total in (3, 4) and self.route_mode is not None:
            named = self.raid_kind            # (v30: a raid the macro followed: the raid it played, not a name on the screen)
        total = self.raid_total if self.raid_total in (3, 4) else (RAID_AREAS[named] if named else None)
        raid = (RAID_NAMES[named] if named else self.raid_label()) if total else None
        own_path = (named or self.raid_kind) in RAID_SECTIONS      # (a raid with one path of its own: "Default")
        tier = None   # "Curse City (Tier 10)" on the Results window (OCR may read a 0 as O)
        # v40 (a member's and XinRosa's Discord updates, Dec 9: "Curse City Tier 8" over a picture saying Tier 14,
        # "Tier 6" over Tier 13, both on the Fast reader). Windows' reader gives that line as "Curse" and "13)": it
        # never reads "(Tier" there (her reader comparison, every zoom). The number came from the green button
        # under it, "Next Tier >", with the arrow read as a digit. So: that button never counts, and on the Fast
        # reader the raid's line is read by the Standard reader (obs.tier, a small piece) and only that is believed.
        close = obs.tier() if hasattr(obs, "tier") else None
        for text, _rect in (lines if close is None else close):
            tier = tier_of(text)
            if tier is not None:
                break
        if tier is None and raid == self.last_raid:
            tier = self.last_tier   # (not read this time: same raid, most likely the same tier)
        self.last_raid, self.last_tier = raid, tier
        path = raid_path_pick(self.cfg, "curse")
        self.last_path = (path[3:] if path.startswith("my:") else CURSE_PATHS.get(path, CURSE_PATHS["1"])[0]
                          ) if total == 3 and not own_path else (
            self.raid_path_name(named or self.raid_kind) if total else None)
        self.reset_run()
        if stay:
            self.stay_until, self.stay_told, self.stay_awake = self.raids_back, now, now
            return []
        if leave:
            self.left_at = now
            self.out_at = now if out else None
            return []
        self.retry_at = now
        self.expect, self.expect_since, self.expect_for = 1, now, 90  # loading + the countdown: ignore old bars
        if guess:
            self._warn_once("retry-guess", guess)
        if banner:
            self._warn_once("banner-retry", BANNER_SAYS)
        return [("click", spot, "Retry")] + self.quick_confirm(obs)

    def quick_confirm(self, obs):
        """Straight after the yellow Retry: the "Retry Raid?" question's green Retry, clicked the moment it shows
        at its place (the macro waits there up to 2.5 s, watching only the colour). If it doesn't show, the next
        look reads the question and on_confirm clicks it, as before."""
        w, h = obs.size
        self.confirm_job = {"at": obs.now}     # (v40: the macro writes "how": "gone" into it when it clicked the green Retry)
        return [("click", (int(CONFIRM_SPOT[0] * w), int(CONFIRM_SPOT[1] * h)), "Confirm Retry now", self.confirm_job)]

    def on_confirm(self, obs):
        """"Retry Raid? You will restart from the first stage." with Cancel and a green Retry: click the green one."""
        now = obs.now
        if not self._cool("confirm", now, 2.5):
            return []
        w, h = obs.size
        spot = None
        for text, rect in obs.lines:  # the short "Retry" text above the middle of the screen (not the yellow one below)
            norm = normalize(text)
            if 0 < len(norm) <= 7 and phrase_score("retry", norm) >= 0.85 and center(rect)[1] < 0.62 * h:
                spot = center(rect)
        if spot is None:
            spot = (int(0.454 * w), int(0.455 * h))
            self._warn_once("confirm-guess", "Green Retry not found by text: clicking where it normally is")
        self.retry_at = now  # (don't count this raid twice or click the yellow Retry again)
        self.confirmed_at = now    # (v40: and the yellow Retry is left alone while the raid loads, see CONFIRM_TOOK)
        self.note("Retry Raid? question: clicking the green Retry to confirm")
        return [("click", spot, "Confirm Retry")]

    # -- cards --
    def card_list(self):
        """The card list for this pick: yours, with Second Wind first while a champion is knocked (v39)."""
        on = self.cfg.get("revive_first") and self.knocked_at is not None
        return cards_with_revive(self.cfg["cards"]) if on else self.cfg["cards"]

    def on_cards(self, obs):
        now = obs.now
        prio = self.card_list()
        if self.cards_seen_at is None:
            self.cards_seen_at = now
        # a card is already chosen (it says CHOSEN) or the Next Stage button is up: the pick is done, go on
        nxt = next_button(obs.lines)
        if nxt:
            return self.on_next(obs, center(nxt[1]))
        cards = find_cards(obs.lines, obs.size)
        if any("chosen" in normalize(c["text"]) for c in cards):
            self.picked_at = self.picked_at or now
            spot = obs.green()
            if spot and self._cool("next", now, 2.0):
                self.note("Card chosen: clicking Next Stage (found by its colour)" + self.pick_took(now))
                if self.next_spot is None:
                    self.next_spot = (spot[0] / obs.size[0], spot[1] / obs.size[1])
                return self.after_next(obs, spot)
            return []
        # after a pick the game takes 3 to 4 seconds to show Next Stage: clicking the card again before that is
        # wasted (v24: it used to click again after 1.6 s, in two of three card screens). Only when Next Stage
        # still isn't there after card_again seconds did the click not take: then the card again.
        if not self._cool("card", now, float(self.cfg.get("card_again", 5.0)) if self.card_clicks else 1.6):
            return []
        w, h = obs.size
        elapsed = now - self.cards_seen_at
        # only what reads like a card, or is on your list: your champions' name tags stand in the same band of the
        # screen, and a "random card" used to land on one of those (a click on nothing, then again, and again)
        cards = [c for c in cards if c["card"] or card_rank(c, prio) is not None]
        noisy = len(cards) < 2 or any(re.search(r"\d\s*xp", c["text"].lower()) for c in cards)
        best = choose_card(cards, prio, self.rng) if len(cards) >= 2 else None
        wanted = best is not None and card_rank(best[0], prio) is not None
        # let the cards finish appearing (and the floating "+XP" text go away) before choosing
        # (v32: not when the cards were recognised by their pictures: those only match once a card has landed in
        #  its place, and what is "read" then is what was read off that very card before)
        sure = bool(obs.hud.get("cards_pic")) and len(cards) >= 2
        if not sure and (elapsed < 0.6 or (noisy and elapsed < 3.0) or (not wanted and elapsed < 1.2)):
            self._warn_once("cards-wait", "Card screen: waiting for the cards to be fully readable")
            self.last_click.pop("card", None)
            return []
        self.card_clicks += 1
        if len(cards) == 1 and self.card_clicks <= 2:
            point, why = cards[0]["point"], "only one card could be read: that one"
            self.note("Cards: " + cards[0]["text"][:60])
        elif len(cards) < 2:
            x = self.rng.choice([0.24, 0.5, 0.75])
            point, why = (int(x * w), int(0.54 * h)), "couldn't read the cards: picking one at random"
        else:
            ranked = sorted(cards, key=lambda c: (card_rank(c, prio) is None,
                                                  card_rank(c, prio) or 0))
            if self.card_clicks > 1:  # the click did not take: the same card again first, then the next best
                idx = min((self.card_clicks - 1) // 2, len(ranked) - 1)
                card, why = ranked[idx], f"click {self.card_clicks}: again"
            else:
                card, why = best
                if prio is not self.cfg["cards"]:
                    mine = card_rank(card, self.cfg["cards"])     # (the log counts in YOUR list, not the shifted one)
                    why = ("Second Wind: a champion is knocked" if card_rank(card, prio) == 0 else
                           f"#{mine + 1} on the list: {self.cfg['cards'][mine]['name']}" if mine is not None else why)
            point = card["point"]
            self.seen_cards = [c["text"] for c in cards]   # (champions.py writes unknown ones to new_cards.txt)
            self.note("Cards: " + " | ".join(c["text"][:60] for c in cards))
        self.note(f"Card picked: {why}")
        self.picked_at = now
        self.pick_first = self.pick_first if self.card_clicks > 1 and self.pick_first is not None else now
        return [("click", point, "card")] + self.quick_next(obs)

    def quick_next(self, obs):
        """Right after the card click: Next Stage at once, where it was clicked last time (the button is always in
        the same place), without waiting for the next look at the screen. A few quick clicks; if they come too
        early or the card didn't take, nothing is there to click and the usual way goes on (it sees the button and
        clicks it). Not before the button was seen once since the macro started."""
        if self.next_spot is None or not self.cfg.get("quick_next", True):
            return []
        now, (w, h) = obs.now, obs.size
        if isinstance(self.stage, int):          # (as after any Next Stage click: the next stage is expected now)
            self.expect, self.expect_since, self.expect_for = (self.stage + 1 if self.stage < 3 else "boss"), now, 25
            self.stage = None
            self.walks = 0
            self.seen_enemies = False
        self.picked_at = None
        self.quick_at = now                      # (v48: see quick_left)
        self.last_click["next"] = now            # (the usual click only if the button is still there after the spam)
        self.note("Next Stage: waiting on its place to click it the moment it shows")
        return [("click", (int(self.next_spot[0] * w), int(self.next_spot[1] * h)), "Next Stage now")]

    def quick_left(self, obs):
        """v48: the quick click right after the card (quick_next) is over, no stage has come, and the green button
        is still at its place: it is clicked, whatever its words are and whether they can be read. (The member's
        log of Dec 12 14:20: the quick click took something green for the button 1.3 s after the card, a second
        before the real button came, and counted the stage as left.) Only within 25 s of that quick click, only
        while no stage has started since, and only where the button was clicked before. None: nothing to do."""
        at = getattr(self, "quick_at", None)
        if at is None or self.stage is not None or self.next_spot is None or not 0 <= obs.now - at < 25.0:
            return None
        try:
            spot = obs.green()
        except Exception:
            spot = None
        if not spot:
            return None
        (w, h), (bx, by) = obs.size, self.next_spot
        if abs(spot[0] / w - bx) > 0.12 or abs(spot[1] / h - by) > 0.10:
            return None
        if not self._cool("next", obs.now, 2.0):
            return []
        self.note(("Fight Boss" if self.expect == "boss" else "Next Stage") + " is still on the screen after the quick "
                  "click (found by its colour): clicking it")
        return self.after_next(obs, spot)

    def e_taps(self, n, what="open the chest"):
        """E after the boss: n single presses, or (RAID_FAST_E) one burst of ten fast ones."""
        if self.raid_kind in RAID_FAST_E or self.own_boss:
            return [("timed", E_BURST, what)]
        return [("press", "e", what)] * n

    def fast_on(self):
        """Fast Cards Pick is ticked AND the raid being played allows it (v33: never in Marines)."""
        return bool(self.cfg.get("fast_cards")) and self.raid_kind not in RAID_NO_FAST

    def fast_cards(self, obs, where, next_at=None):
        """Fast Cards Pick (Raids page, off unless ticked; XinRosa, Dec 5): once a stage's path is played to its
        end, click very fast on two fixed places, the right card and the Next Stage button, three clicks each, again
        and again, even before the cards are up, until the next stage loads. No reading, no card list: whichever
        card is under the click is taken. The macro does the clicking in stretches of a few seconds (action
        "fastpick") and looks at the screen in between; it stops by itself the moment the screen goes dark.
        where: "fight" (path done, the champions still fight), "cards" (the card screen is up), "next" (Next Stage
        is up). Returns the actions, or None when the usual way should do it: the setting is off, or the fast clicks
        don't seem to land (cards still up after 6 s, Next Stage still up after 3 s)."""
        if not self.fast_on():
            return None
        now, (w, h) = obs.now, obs.size
        if where == "cards":
            if self.cards_seen_at is None:
                self.cards_seen_at = now
            if now - self.cards_seen_at > 6.0:
                self._warn_once(f"fast-cards-{self.stage}", "Fast Cards Pick: the cards are still up after 6s: "
                                "picking the usual way this time")
                return None
        elif where == "next":
            self.next_spot = (next_at[0] / w, next_at[1] / h)        # (read by its words: the real place)
            if self.fast_next_at is None:
                self.fast_next_at = now
            if now - self.fast_next_at > 3.0:
                self._warn_once(f"fast-next-{self.stage}", "Fast Cards Pick: Next Stage is still up after 3s: "
                                "clicking it the usual way this time")
                return None
        self.fast_stage = self.stage
        self._warn_once(f"fast-on-{self.stage}", "Fast Cards Pick: clicking the card's place and Next Stage's place "
                        "until the next stage loads")
        nx = self.next_spot or FAST_NEXT_SPOT
        self.fast_job = {"card": (int(FAST_CARD_SPOT[0] * w), int(FAST_CARD_SPOT[1] * h)),
                         "next": (int(nx[0] * w), int(nx[1] * h))}
        return [("fastpick", self.fast_job, "Fast Cards Pick")]

    # -- next stage --
    def next_real(self, obs, nxt):
        """The words "Next Stage" were read: is that the button? nxt = (text, rect) as has_phrase gives it.
        v43 (a member's log, Dec 10 17:22:50, Marines, the Fast reader, the game inside the macro window: in the
        middle of stage 1, standing at the end of part 2 with the counter at 2/4, one look read "Next Stage"
        somewhere on the screen. The macro clicked there and took the stage for over; 25 s later it found
        "Stage 1, area 3" again, took THAT for a stage joined mid-way, "the speedrun recording can't be played from
        here", and stood still until "lost (out of time)".) The button only comes after the stage's card, and the
        card only after the stage's last area. So while a stage is being played and its card screen hasn't been
        seen, those words are not believed at once: they have to stay on the screen without a break, 2.5 s at the
        button's own place with the button's green under them, 8 s anywhere else, 12 s while the top bar says the
        stage is still on an earlier area (a real button stays until it is clicked; a misread is gone at the next
        look). What was read, and where, goes into the log. Everything else is as
        before: between stages, at the boss, with the macro just switched on, after this stage's card screen, and
        while Fast Cards Pick is clicking, the words are believed at once."""
        if not isinstance(self.stage, int):
            return True
        since = self.stage_since
        if (self.cards_seen_at is not None or self.card_clicks
                or (self.picked_at is not None and (since is None or self.picked_at >= since))
                or (self.fast_stage is not None and self.fast_stage == self.stage)):
            return True
        now, (w, h) = obs.now, obs.size
        text, rect = nxt
        cx, cy = center(rect)
        bx, by = self.next_spot or FAST_NEXT_SPOT
        at_place = abs(cx / w - bx) <= 0.12 and abs(cy / h - by) <= 0.10 and len(normalize(text)) <= 14
        if at_place:
            try:
                at_place = obs.green() is not None        # (the wide, flat green of the button is there too)
            except Exception:
                at_place = False
        title, area = obs.hud.get("title"), obs.hud.get("area")
        going = bool(title and title[0] == "stage" and title[1] == self.stage
                     and area and area[1] > 1 and area[0] < area[1])
        d = self.next_doubt
        if d is None or d["stage"] != self.stage or now - d["last"] > NEXT_DOUBT_GAP:
            d = self.next_doubt = {"stage": self.stage, "since": now, "last": now, "n": 0}
        d["last"], d["n"] = now, d["n"] + 1
        need, looks = ((NEXT_DOUBT_GOING, 6) if going else (NEXT_DOUBT_SHORT, 3) if at_place else (NEXT_DOUBT_LONG, 4))
        where = f"'{text.strip()[:40]}' at {100 * cx / w:.0f}%, {100 * cy / h:.0f}% of the window"
        if now - d["since"] >= need and d["n"] >= looks:
            self.next_doubt = None
            self.note(f"(Next Stage has stayed on the screen for {now - d['since']:.0f}s in stage {self.stage} with "
                      f"no card screen seen before it: it is the button after all. Read: {where})")
            return True
        if d["n"] == 1:                                    # (said when such a reading starts, three times a stage at most)
            told = f"next-doubt-{self.runs}-{self.stage}-"
            k = sum(1 for key in self.warned if key.startswith(told))
            if k < 3:
                self._warn_once(f"{told}{k}", f"(the words 'Next Stage' were read in the middle of stage {self.stage}"
                                + (f", area {area[0]}/{area[1]}" if area else "") + ", with no card screen before "
                                f"them: not clicked unless they stay. Read: {where})")
        return False

    def on_next(self, obs, spot):
        if not self._cool("next", obs.now, 2.0):
            return []
        to_boss = self.stage == 3 or (self.stage is None and self.expect == "boss")     # (v48: its words before the boss)
        self.note(("Fight Boss" if to_boss else "Next Stage") + ": clicking it" + self.pick_took(obs.now))
        self.next_spot = (spot[0] / obs.size[0], spot[1] / obs.size[1])     # (found by its words: remembered)
        return self.after_next(obs, spot)

    def pick_took(self, now):
        """For the log: how long the card screen took (" (3.4s after the card pick, 1 card click)"), once."""
        first, clicks = self.pick_first, self.card_clicks
        self.pick_first = None
        if first is None or not clicks:
            return ""
        return f" ({now - first:.1f}s after the card pick, {clicks} card click{'s' if clicks != 1 else ''})"

    def after_next(self, obs, spot):
        self.next_expected(obs.now)
        return [("click", spot, "Next Stage")]

    def next_expected(self, now):
        """Next Stage was clicked: this stage is over, the next one is waited for."""
        # v38 (a user's log, Dec 9 00:20: after Next Stage the game showed a dark screen for 20 s and the top bar
        # already said "Stage 2", so stage 2 was started; but the Next Stage button was still up, for two minutes
        # more. Each click on it then counted one stage further: the real stage 2 was played as "stage 3".) A stage
        # that "started" after the macro's own Next Stage click, a moment ago and without a card picked in it, never
        # began: the button on the screen is still the old one, and the same stage is still the one waited for.
        same = None
        if (self.stage in (2, 3, "boss") and getattr(self, "from_next", None) == self.stage and self.picked_at is None
                and self.cards_seen_at is None and self.stage_since is not None and 0 <= now - self.stage_since < 20.0):
            same = self.stage
            self.note(("(the boss stage" if same == "boss" else f"(stage {same}") + " hadn't begun: the Next Stage "
                      "button is still on the screen. Still waiting for it)")
        self.picked_at = None
        self.cards_seen_at = None
        self.card_clicks = 0
        self.next_doubt = None
        self.fast_stage = self.fast_next_at = None
        coming = None
        if same is not None:
            coming = same
        elif isinstance(self.stage, int):
            coming = self.stage + 1 if self.stage < 3 else "boss"
        elif self.stage is None and self.expect in (2, 3, "boss"):
            coming = self.expect      # (Next Stage clicked a second time: still waiting for the same stage)
        self.expect, self.expect_since, self.expect_for = coming, now, 25
        self.stage = None
        self.walks = 0
        self.seen_enemies = False

    # -- inside a raid --
    def on_raid(self, obs, title):
        now = obs.now
        if obs.hud.get("area") and obs.hud["area"][1] > 1 and title[0] != "boss":
            self.raid_total = obs.hud["area"][1]   # (the boss stage says 1/1: that must not replace the raid's 3 or 4)
        kind = "boss" if title[0] == "boss" else title[1]
        if kind not in (1, 2, 3, "boss"):
            # the stage number was not readable this time ("Stage ?"): carry on with the stage we are in
            if self.stage is None:
                # just clicked Next Stage / Retry and the new bar's number can't be read: after the loading time
                # it can only be the stage we are waiting for
                if (self.expect in (1, 2, 3) and self.expect_since is not None and now - self.expect_since >= 6.0
                        and title[0] == "stage"):
                    kind = self.expect
                    self._warn_once(f"infer-{kind}", f"Can't read the stage number: going by the order, this is stage {kind}")
                else:
                    return []
            else:
                kind = self.stage
        elif (self.stage is not None and kind != self.stage and self.expect is None
              and self.fast_stage is not None and self.fast_stage == self.stage
              and kind == (self.stage + 1 if isinstance(self.stage, int) and self.stage < 3 else "boss")):
            self.kind_seen = None     # (Fast Cards Pick was clicking in this stage and its dark screen was missed:
            #                            the next stage's number is no misread)
        elif (self.stage is not None and kind != self.stage and self.expect is None):
            # a different stage number out of nowhere is most likely a misread: wait until it is seen a few times
            self.kind_seen = (kind, (self.kind_seen[1] + 1) if self.kind_seen and self.kind_seen[0] == kind else 1)
            if self.kind_seen[1] < 4:
                kind = self.stage
        else:
            self.kind_seen = None
        if (self.expect in (2, 3) and kind == self.expect and self.stage != kind and obs.hud.get("loaded") is False):
            # v33 (XinRosa, Dec 7: "stage 3 part 1 started waay too early"): the next stage's number was read
            # while the old stage is still on the screen, or on the loading screen: a misread of the old bar. The
            # number only counts once the loading screen has been seen and is gone (champions.stage_loaded).
            if getattr(self, "early_told", None) != self.expect_since:
                self.early_told = self.expect_since
                self.note(f"(the top bar read 'Stage {kind}' before the loading screen was over: not believed yet)")
            return []
        if self.expect is not None and kind != self.expect:
            area = obs.hud.get("area")
            if (self.expect in (1, 2, 3) and title[0] == "stage" and self.expect_since is not None
                    and now - self.expect_since >= 4.0 and area and area[0] == 1 and area[1] > 1):
                # the number reads wrong, but the area counter is back at 1: that's the new stage (the old stage's
                # bar ended on its last area)
                self._warn_once(f"misread-{self.expect}", f"Stage number read as {kind}, but the area counter "
                                f"restarted: this is stage {self.expect}")
                kind = self.expect
            elif self.expect_since is not None and now - self.expect_since < self.expect_for:
                return []  # still the old stage's bar while the next one loads
            self.expect = None
        if self.stage != kind:
            if kind != "boss" and self.raid_total is None:
                # which raid is it (x/3 Curse City, x/4 Marines)? The counter can be unreadable for a moment (the
                # countdown, effects): wait for it, or the wrong (old) route would be walked
                if self.total_wait is None:
                    self.total_wait = now
                if now - self.total_wait < self.cfg.get("total_wait", 12):
                    return []
                self._warn_once("no-total", "Can't read the area counter (x/3 or x/4): starting without knowing the raid")
            self.total_wait = None
            self.start_stage(obs, kind)
            self.area_seen = None
        area = obs.hud.get("area")
        if kind != "boss" and area and area[1] > 1 and area != self.area_seen:
            # (for splitting the recordings into areas later: when each area opened, and how far the recording was)
            if self.area_seen is not None and area[0] == self.area_seen[0] + 1:
                self.note(f"Area {area[0]}/{area[1]} opened {now - self.stage_since:.1f}s into stage {kind}, "
                          f"after recorded piece {getattr(self, 'script_i', 0)}/{len(getattr(self, 'script_steps', []) or [])}")
            self.area_seen = area
        if self.unrecorded(kind):
            name = "the boss" if kind == "boss" else f"stage {kind}"
            self._warn_once(f"speed-none-{kind}", f"Speedrun: {name} of this raid isn't recorded yet, so the macro "
                            "doesn't move")
            if kind != "boss":
                return []
            self.boss_walked, self.nudges = True, 99    # (v78: no step, but after the win the results and Retry go on)
        if kind == "boss":
            return self.on_boss(obs)
        return self.on_area(obs, kind)

    def waiting_start(self, now):
        """v32: True while a stage is about to show (Retry, Next Stage or a card was clicked and it is loading): the
        macro then looks at the top of the window many times a second (stage 1: the "Starting in" banner; stages 2
        and 3: their "Raid - Stage N" bar) instead of reading the whole window every time, so the stage's part 1
        starts with no wait. The whole window is still read every 2.5 s. (Not the boss: its start is fast enough,
        and it has an intro.)"""
        return (self.expect in (1, 2, 3) and self.expect_since is not None
                and 0.0 <= now - self.expect_since < self.expect_for and self.stage != self.expect)

    def start_stage(self, obs, kind):
        quick = kind in (2, 3) and self.waiting_start(obs.now)     # (seen on a quick look: see STAGE_DELAY)
        expected = self.expect                                       # (v37: the stage the macro's own click asked for)
        self.from_next = kind if expected == kind and kind in (2, 3, "boss") else None    # (v38: see next_expected)
        self.stage, self.stage_since = kind, obs.now
        self.expect = None
        if kind == "boss" and not self.own_boss and RAID_FIGHTS.get(self.raid_seen or self.cfg.get("auto_raid")) is not None:
            self.section("curse")                   # (v78: started at the boss itself, F7: which raid is it?)
            self.own_boss = built_fight(self.cfg, self.raid_kind)
        self.walks = 0
        self.last_walk = None
        self.joined_area = None
        self.seen_enemies = False
        self.zero_ticks = 0
        self.victory_at = None
        self.chest_stepped = False
        self.chest_walked = False      # (the raid's "chest part" was played: once per boss)
        self.small_walked, self.small_e = False, 0
        self.sight_job = None
        self.small_played = False
        self.e_presses = 0
        self.search_i = 0
        self.last_search = 0.0
        self.claims = 0
        self.big_since = None
        self.approaches = 0
        self.burst_done = False
        self.cont_seen = None
        self.last_near = -1e9
        self.boss_walked = False
        self.count_seen, self.count_at, self.nudges = None, obs.now, 0
        self.cards_seen_at = None
        self.card_clicks, self.pick_first = 0, None      # (a new stage: the card screen before it is over)
        self.next_doubt = None
        self.fast_stage = self.fast_next_at = None
        self.script_i, self.script_next, self.script_on = 0, None, False
        self.gate_wait = self.gate_open = self.gate_seen = None
        self.gate_held = False
        self.kind_seen = None
        self.timeline = None
        area = obs.hud.get("area")
        # v37 (a member's log, Dec 8 04:09: a slow laptop read stage 2 only 82 s after the macro's own Next Stage
        # click; by then its champions had cleared area 1 from the spawn, the counter said area 2, and the macro
        # took it for a stage joined mid-way: "the speedrun recording can't be played from here", standing at the
        # spawn for 10 minutes). When the macro itself clicked Next Stage or Retry for THIS stage and it came, the
        # character is still at the spawn (nothing was pressed in between): the recording plays from its start,
        # whatever the counter says. A stage first seen with the macro just switched on is still a joined one.
        at_spawn = (kind != "boss" and expected == kind and self.expect_since is not None
                    and 0.0 <= obs.now - self.expect_since < 600.0)
        # v43 (a member's log, Dec 10 23:49: the macro went into Marines Tier 10 by itself, noticed the raid a few
        # seconds late, and its first look said "Stage 1 started, already in area 2": his champions had cleared
        # area 1 from the spawn. It took that for a stage joined mid-way and stood at the spawn for the whole raid:
        # "lost (out of time)", twice in 30 minutes, both times the first raid after the way in.) The same reasoning
        # as above holds for the first stage after the macro's OWN way in (Auto raid, the queue): nothing but T was
        # pressed since it walked in, so the character is at the spawn and the recording plays from its start.
        # Only for stage 1, only for the first stage seen after that way in, and only for a few minutes.
        own_entry = (kind == 1 and self.entered_at is not None
                     and 0.0 <= obs.now - self.entered_at < ENTRY_SPAWN_FOR)
        self.entered_at = None
        at_spawn = at_spawn or own_entry
        self.late_spawn = bool(at_spawn and area and area[0] >= 2)
        if self.run_started is None:
            self.run_started = obs.now
            self.full_run = kind == 1 and (at_spawn or not (area and area[0] >= 2))
        if kind != "boss" and area and area[0] >= 2 and not at_spawn:  # joined mid-stage: carry on from the area we're in
            self.walks = area[0]
            self.last_walk = obs.now
            self.joined_area, self.join_count = area[0], None
        curse = self.section("curse")
        self.prep_pending = False
        self.castle = None
        self.boss_steps = []
        self.boss_next = 0.0
        self.script_steps = self.cfg.get("scripts", {}).get(str(kind), [])
        self.script_on = kind != "boss" and not self.walks and str(kind) in self.cfg.get("scripts", {})
        ctl = curse.get("timeline", {}).get(str(kind)) if kind != "boss" and self.raid_total in (3, 4) else None
        self.skull_pos = self.skull_zero = self.skull_last = None   # (the skull rule, see skull_look)
        self.knocked_at = None                                      # (v39: a new stage: nobody is known to be knocked)
        self.stay_until = self.stay_clicked = None                  # (a raid is on: the wait for the wins is over)
        self.stay_clicks = 0
        self.gate_fired = obs.now
        self.skull_seen, self.skull_n = [], 0                       # (what the skull read, for the log: skull_said)
        self.skull_weak = 0
        if ctl and not self.walks:
            # Speedrun: your parts as exact timelines, the first right as the stage shows
            self.timeline, self.tl_i, self.tl_end = ctl, 0, None
            self.tl_tries, self.stuck_rule = 0, curse.get("stuck") or self.cfg.get("stuck")
            self.tl_first = obs.now + curse.get("start_delay", 0.0)
            self.tl_shift = (BANNER_DELAY if getattr(self, "banner_now", False) and kind == 1 else
                             STAGE_DELAY if quick else 0.0)
            self.start_shift = self.tl_shift       # (kept for the log: tl_shift is used up by part 1)
            self.script_on = True
            self.note(f"{self.raid_label()}: your speedrun recording")
        elif kind != "boss" and not self.walks and self.raid_total == 3 and str(kind) in curse.get("scripts", {}):
            self.script_steps = curse["scripts"][str(kind)]
            self.script_on = True
            self.prep_pending = True
            self.note("Curse City: first walking into the back corner, then your recorded movements")
        marines = None      # (v28: the old castle-click Marines route is retired; Marines has parts like the rest)
        if kind != "boss" and not self.walks and self.raid_total == 4 and marines:
            stage_moves = marines.get("scripts", {}).get(str(kind), [])
            self.script_steps = list(marines.get("push", [])) + list(stage_moves)
            self.timeline = marines.get("timeline", {}).get(str(kind)) or None
            self.tl_i, self.tl_end = 0, None
            self.script_on = True
            self.prep_pending = "marines"
            self.note("Marines: right-clicking the castle, then " + ("your W/D push and recorded stage"
                      if self.script_steps or self.timeline else "waiting (the push and stage recordings aren't in yet)"))
        self.note(f"Stage {'4 (boss)' if kind == 'boss' else kind} started"
                  + (f", already in area {area[0]}" if self.walks else "")
                  + (f" (the counter already says area {area[0]}: the stage was read late, but the macro started it "
                     "and nothing moved since, so the recording plays from the spawn)" if self.late_spawn else ""))

    def tl_stuck(self, obs, stage, parts):
        """"If this part gets stuck" (Paths page; off unless you set it): the part that was played last is done
        for `after` seconds and the counter still shows the same area (the next one didn't open / the stage didn't
        end). First two times: what "then" says (replay the part, replay it from its checkpoint, or reset the
        character and play the stage's parts again); the third time: what "then2" says; after that it waits."""
        rule = self.stuck_rule
        if not isinstance(rule, dict) or rule.get("then", "off") == "off" or not self.tl_i or self.tl_end is None:
            return []
        now = obs.now
        area = obs.hud.get("area")
        if now < self.tl_end + float(rule.get("after", 45)) or not (area and area[1] == self.raid_total):
            return []                            # (not long enough yet, or the counter can't be read: never guess)
        if self.tl_tries >= 3:
            return []
        do = rule.get("then") if self.tl_tries < 2 else rule.get("then2", "off")
        self.tl_tries += 1
        if do == "reset":
            self.tl_i, self.tl_end = 0, None
            self.tl_first = now + float(rule.get("respawn", 6.0))
            self.gate_wait = self.gate_open = self.gate_seen = None
            self.note(f"Stage {stage}: stuck at area {area[0]}/{area[1]} (try {self.tl_tries}): respawning, "
                      "then the stage's parts again")
            return [("reset_char", None, "stuck: respawn")]
        if do not in ("replay", "checkpoint"):
            return []
        part = parts[self.tl_i - 1]
        keys, cp = part["keys"], part.get("checkpoint")
        if do == "checkpoint" and cp:
            later = [[round(t - cp, 3), k, held] for t, k, held in keys if t >= cp]
            keys = later or keys
        self.tl_end = now + max(t + held for t, _, held in keys)
        self.gate_wait = self.gate_open = self.gate_seen = None
        self.last_walk = now
        self.note(f"Stage {stage}: stuck at area {area[0]}/{area[1]} (try {self.tl_tries}): playing part "
                  f"{self.tl_i} again" + (" from its checkpoint" if keys is not part["keys"] else ""))
        return [("timed", keys, f"stuck: part {self.tl_i} again")]

    def on_timeline(self, obs, stage):
        """Speedrun: play the stage's parts as exact timelines (every key timed from the part's start, no looking
        in between). A part with a gate first waits for that area to open; the first starts from the castle click."""
        now = obs.now
        parts = self.timeline
        if self.tl_i >= len(parts):
            again = self.tl_stuck(obs, stage, parts)  # all played: the units fight, the cards come
            if again or self.raid_total not in (3, 4) or self.tl_end is None or now < self.tl_end:
                return again
            return self.fast_cards(obs, "fight") or []
        part = parts[self.tl_i]
        first = self.script_next if self.script_next is not None else getattr(self, "tl_first", None)
        ready = first if self.tl_i == 0 else self.tl_end + part.get("gap", 0)
        if ready is None:
            return []
        need = part.get("gate")
        area = obs.hud.get("area")
        have = area[0] if area and area[1] == self.raid_total else None
        skull = self.skull_look(obs, have == need - 1 if need else False)
        if not part_by_skull(part, self.raid_kind):
            # v31 (XinRosa, Dec 7): Marines sends reinforcements after the skull has gone down to 0, so there a 0
            # doesn't mean the area is cleared: only the area counter opens the next part (as before v28).
            # v36: a part of your own can say which: "when area N opens" (the counter) or "when the enemies are
            # cleared" (the skull, the counter as its backup), see part_by_skull
            skull = False
        if need and self.cfg.get("sections", True):
            if self.gate_wait is None:
                self.gate_wait = now
            if have is not None:
                self.gate_seen = now
            if (have is None or have == need - 1) and skull:
                # v28 (XinRosa): the skull at 0 = this area is cleared and the next one is open. The area counter
                # only moves on 1 to 3 seconds later: it is the backup now (the lines below).
                self._warn_once(f"skull-{stage}-{need}", f"Stage {stage}: the skull is at 0: area {need} is open. "
                                + self.skull_said())
                have = need
                self.gate_seen = now
            elif have is not None and have >= need:
                # (which sign it was goes in the log: it shows how well the skull is read on this PC)
                self._warn_once(f"skull-{stage}-{need}",
                                f"Stage {stage}: area {need} is open by the area counter ({have}/{self.raid_total}), "
                                "not by the skull. " + self.skull_said())
            if have is None or have < need:
                again = self.tl_stuck(obs, stage, parts) if have is not None else []
                if again:
                    return again
                blind = now - (self.gate_seen or self.gate_wait) >= self.cfg.get("gate_blind", 15)
                if not blind and now - self.gate_wait < self.cfg.get("area_timeout", 150):
                    self._warn_once(f"tl-gate-{stage}-{need}", f"Stage {stage}: waiting for area {need} to open")
                    self.fast_gate = need
                    return []
                self._warn_once(f"tl-late-{stage}-{need}", f"Stage {stage}: can't see area {need} opening: going on"
                                + self.gate_said(obs, blind))
        if now < ready:
            return []
        keys = part["keys"]
        shift = getattr(self, "tl_shift", 0.0) if self.tl_i == 0 else 0.0
        self.tl_shift = 0.0
        if shift and not part.get("click"):
            # v32: started off the "Starting in" banner (or, stages 2 and 3, their bar on a quick look): the keys
            # go BANNER_DELAY (STAGE_DELAY) later, timed inside the part
            keys = [[round(t + shift, 3), k, held] for t, k, held in keys]
        self.tl_end = now + max(t + held for t, _, held in keys) + (1.5 if part.get("click") else 0)
        self.tl_i += 1
        self.gate_wait = self.gate_open = self.gate_seen = None
        self.gate_fired, self.skull_zero, self.skull_weak = now, 0, 0   # (the skull's 0 of the area just cleared must not count twice)
        self.skull_seen, self.skull_n = [], 0
        self.last_walk = now
        self.note(f"Stage {stage}: speedrun part {self.tl_i}/{len(parts)} ("
                  + " ".join(f"{k}{held:g}" for _, k, held in keys) + ")")
        if part.get("click") == "lantern":
            self.note(f"Stage {stage}: right-clicking the red lantern, then your keys")
            return [("lantern", part, f"speedrun part {self.tl_i}")]
        return [("timed", keys, f"speedrun part {self.tl_i}")]

    def skull_look(self, obs, counter_here=False):
        """The skull pill (enemies left in this area), kept track of at every look. True when it says this area is
        cleared. It reads 0, and:
         - it has shown a count above 0 since the last part started: counting down to it (the count before was 3
           or less) the first 0 is believed; a 0 out of a bigger count (it could be a 10 whose 1 wasn't read) when
           it is read twice in a row;
         - or no count above 0 was seen since the last part started (the area was cleared while the part was still
           walking: XinRosa's fast teams, Dec 6) and the area counter reads this very area (counter_here: so the 0
           is not the one left over from the area before, which shows while the counter is still one behind): when
           it is read twice in a row.
        Every reading that differs from the one before is kept for the log (skull_said)."""
        enemies = obs.hud.get("enemies")
        weak = bool(obs.hud.get("enemies_weak"))
        self.skull_n += 1
        shown = ("0?" if weak else enemies) if enemies is not None else None
        if not self.skull_seen or self.skull_seen[-1][1] != shown:
            if len(self.skull_seen) < 24:
                raw = obs.hud.get("skull_raw")
                self.skull_seen.append((obs.now, shown, raw if (enemies is None or weak) and raw else None))
        if enemies is None:
            return False
        if self.skull_zero is None:
            self.skull_zero = 0
        if enemies > 0:
            self.skull_pos, self.skull_last, self.skull_zero, self.skull_weak = obs.now, enemies, 0, 0
            return False
        self.skull_zero += 1
        self.skull_weak = self.skull_weak + 1 if weak else 0
        if weak:
            # v30 (a second look at v29): a 0 that was read as a LETTER could also be the skull icon itself with
            # the number next to it unread. So it only counts counting down (the count before was 1 to 3) and read
            # three times in a row; never as the only sign right after a part.
            return (self.skull_pos is not None and self.skull_pos >= self.gate_fired and self.skull_last <= 3
                    and self.skull_weak >= 3)
        if self.skull_pos is None or self.skull_pos < self.gate_fired:
            return counter_here and self.skull_zero >= 2
        return self.skull_last <= 3 or self.skull_zero >= 2

    def gate_said(self, obs, blind):
        """v40, for the log line "can't see area N opening: going on": why the wait ended, what the area counter
        reads now, and what the skull read meanwhile (so a log shows whether the top bar wasn't read on that PC, or
        the area really never opened)."""
        now = obs.now
        area = obs.hud.get("area")
        if blind:
            last = self.gate_seen if self.gate_seen is not None else self.gate_wait
            why = f"the area counter wasn't read for {now - last:.0f}s"
        else:
            why = f"waited {now - (self.gate_wait if self.gate_wait is not None else now):.0f}s"
        counter = f"{area[0]}/{area[1]}" if area else "not read"
        try:
            skull = " " + self.skull_said()
        except Exception:
            skull = ""
        return f" ({why}; area counter now: {counter}).{skull}"

    def skull_said(self):
        """For the log, when an area opens: what the skull read since the last part started, in order, with the
        seconds since then ("-" = couldn't be read), and how many looks that was."""
        t0 = self.gate_fired
        seen = " ".join(f"{'-' if v is None else v}" + (f"({raw})" if raw else "") + f"@{t - t0:.1f}s"
                        for t, v, raw in self.skull_seen)
        return f"Skull read since the last part started ({self.skull_n} looks): {seen or 'nothing'}"

    def route(self, stage):
        return self.cfg["routes"][str(stage)]

    def scaled(self, segments):
        k = float(self.cfg.get("walk_scale", 1.0))
        return [(key, round(sec * k, 3)) for key, sec in segments]

    # what the recording did after a wait in the last area: small corrections (a = left)
    NUDGES = [[("a", 0.6)], [("s", 0.75), ("a", 0.6), ("w", 0.65)], [("w", 0.5), ("a", 0.6), ("s", 0.55)]]

    def nudge(self, enemies, stuck_after):
        """The enemy count has not moved: do one of the recorded small corrections, in case the character is
        stuck on something or stopped short of the enemies (units only hit what is inside their circle)."""
        steps = self.NUDGES[self.nudges % len(self.NUDGES)]
        self.nudges += 1
        self.note(f"Enemy count stuck at {enemies} for {int(stuck_after)}s: small correction ({'+'.join(k for k, _ in steps)})")
        return [("walk", self.scaled(steps), "unstick")]

    def on_area(self, obs, stage):
        now = obs.now
        route = self.route(stage)
        enemies = obs.hud.get("enemies")
        if self.route_mode == "speedrun" and not self.script_on and self.timeline is None:
            # (e.g. the bot was started in the middle of a stage: no recording fits here, the old walks don't belong
            # to Speedrun) stand still, the units fight; the next stage starts the recording again
            self._warn_once(f"speed-idle-{stage}", f"Stage {stage}: started mid-stage, so the speedrun recording "
                            "can't be played from here: waiting for the next stage")
            return []
        if self.script_on:
            steps = self.script_steps
            if self.castle is not None and self.castle.get("found") is False:
                # the last look didn't find the banners (nothing was clicked): try again, the recording waits
                if self.castle["tries"] >= self.section("marines").get("retries", 4):
                    self._warn_once(f"castle-{stage}", f"Stage {stage}: never found the castle banners: not playing "
                                    "the recording from a wrong spot, just letting the units fight")
                    self.castle = None
                    steps = self.script_steps = []
                    self.timeline = None
                    self.script_i = 0
                else:
                    self.castle["found"] = None
                    self.castle["tries"] += 1
                    self.script_next = now + self.section("marines").get("arrive_wait", 12)
                    return [("castle", self.castle, "castle click again")]
            if (self.castle is not None and self.castle.get("found") and self.castle.get("clicked_at")
                    and "after_click" in self.castle and not self.castle.get("synced")):
                # Speedrun: your recording is timed from the castle click itself
                self.castle["synced"] = True
                self.script_next = self.castle["clicked_at"] + self.castle["after_click"]
                if self.castle.get("arrive_check"):
                    # not before you're up at the castle (something on the way can slow you down)
                    arrived = self.castle.get("arrived_at")
                    self.script_next = max(self.script_next, (arrived or now) + self.castle.get("arrive_settle", 0.7))
            if self.prep_pending == "marines":
                mv = self.section("marines")
                if now - self.stage_since < mv.get("prep_wait", 4.5):
                    return []
                self.prep_pending = False
                self.script_next = now + mv.get("arrive_wait", 12)
                self.castle = dict(mv, found=None, tries=0)
                self.note(f"Stage {stage}: right-clicking the castle, then " + ("your Qs and speedrun recording"
                          if "after_click" in mv else f"{mv.get('arrive_wait', 12)}s to walk up"))
                return [("castle", self.castle, "castle click")]
            if self.timeline is not None:
                return self.on_timeline(obs, stage)
            if self.prep_pending:
                cv = self.section("curse")
                if now - self.stage_since < cv.get("prep_wait", 4.5):
                    return []
                self.prep_pending = False
                self.script_next = now + cv.get("back_s", 4.0) + cv.get("side_d", 2.0) + cv.get("up_w", 0.3) + cv.get("side_d2", 3.0) + cv.get("flat_s", 1.2)
                self.note(f"Stage {stage}: walking into the back corner (S, D, S)")
                return [("prep", dict(cv), "back corner")]
            if self.script_i < len(steps):
                if self.script_next is None:
                    self.script_next = self.stage_since + self.cfg.get("stage_settle", 1.5)
                gates = (self.section("marines").get("gates", {}) if self.raid_total == 4 else
                         self.section("curse").get("gates", {}) if self.raid_total == 3 else {})
                need = gates.get(str(self.script_i + 1))
                area = obs.hud.get("area")
                if need and self.cfg.get("sections", True) and (self.raid_total != 3 or now >= self.script_next):
                    # this piece walks into area `need`: only once the counter says that area is open
                    # (Curse City: checked once your recorded wait is over, so that wait plays out as recorded)
                    if self.gate_wait is None:
                        self.gate_wait = now
                    have = area[0] if area and area[1] == self.raid_total else None
                    if have is not None:
                        self.gate_seen = now
                    if have is None or have < need:
                        # counter readable and still lower: the area is still being fought, keep waiting. Counter
                        # not readable for a while (covered by effects?): don't hang on it, go on
                        blind = now - (self.gate_seen or self.gate_wait) >= self.cfg.get("gate_blind", 15)
                        if not blind and now - self.gate_wait < self.cfg.get("area_timeout", 150):
                            if now >= self.script_next:
                                self._warn_once(f"gate-{stage}-{need}", f"Stage {stage}: waiting for area {need} to open "
                                                f"before the next recorded movement")
                            self.gate_held = True
                            return []
                        self._warn_once(f"gate-late-{stage}-{need}", f"Stage {stage}: can't see area {need} opening: going on"
                                        + self.gate_said(obs, blind))
                    elif self.gate_open is None:
                        # (Curse City: already open when the piece was due, nothing to let settle: go now)
                        self.gate_open = now if self.raid_total != 3 or self.gate_held else now - 99
                    if have is not None and have >= need:
                        if now - self.gate_open < self.cfg.get("gate_delay", 0.5):
                            return []
                    if self.raid_total == 4:
                        self.script_next = now  # Marines (open: go now, no need to sit out the recorded wait)
                    self.gate_wait = self.gate_open = self.gate_seen = None
                    self.gate_held = False
                if now < self.script_next:
                    return []
                wait_s, segs = steps[self.script_i]
                self.script_i += 1
                hold = sum(s for _, s in segs) * float(self.cfg.get("walk_scale", 1.0))
                nxt = steps[self.script_i][0] if self.script_i < len(steps) else 0
                self.script_next = now + hold + nxt
                self.note(f"Stage {stage}: your recorded movement {self.script_i}/{len(steps)} "
                          f"({' '.join(k + str(s) for k, s in segs)})")
                return [("walk", self.scaled(segs), f"recorded {self.script_i}")]
            # all recorded movements done: now just wait for the stage to finish (the last-area nudges are the fallback)
            self.script_on = False
            self.walks = len(route)
            self.last_walk = now
            self.count_seen, self.count_at, self.nudges = None, now, 0
        if self.walks == 0:
            if now - self.stage_since < self.cfg.get("stage_settle", 1.5):
                return []
            return self.walk(obs, route, f"stage {stage}, area 1")
        # started the bot in the middle of a stage: the character may be nowhere near the enemies. If the count is
        # not dropping a few seconds after joining, do the walk into this area once.
        if self.joined_area:
            if enemies is None or enemies == 0:
                if enemies == 0:
                    self.joined_area = None
            else:
                if self.join_count is None:
                    self.join_count, self.count_seen, self.count_at = enemies, enemies, now
                elif enemies != self.join_count:
                    self.joined_area = None  # the count is moving: the fight is going fine
                elif now - self.count_at >= self.cfg.get("join_check", 8):
                    k = self.joined_area
                    self.joined_area = None
                    self.note(f"Started mid-stage and nothing is dying: walking into area {k}")
                    self.count_seen, self.count_at, self.nudges = None, now, 0
                    self.last_walk = now
                    return [("walk", self.scaled(route[k - 1]), f"into area {k}")]
        if self.walks >= len(route):
            waited = now - (self.last_walk or now)
            if enemies != self.count_seen:
                self.count_seen, self.count_at = enemies, now
            stuck_after = self.cfg.get("stuck_after", 20)
            # the last area: the enemy count not moving for a while means the character is probably stuck
            if (enemies and enemies > 0 and now - self.count_at >= stuck_after and self.nudges < 8
                    and waited >= stuck_after):
                self.count_at = now
                return self.nudge(enemies, stuck_after)
            if waited > self.cfg.get("last_area_timeout", 150):
                self._warn_once(f"last-{stage}", f"Stage {stage}: still no 'stage completed' after {int(waited)}s: waiting on")
            return []
        # recorded extra pieces of this area (area 3: three hops to the right, a pause after each)
        extras = self.cfg["routes"].get("extra", {}).get(str(self.walks), [])
        if self.sub_i < len(extras):
            wait_s, segs = extras[self.sub_i]
            if now - self.last_walk >= wait_s:
                self.sub_i += 1
                self.last_walk = now
                self.count_seen, self.count_at = None, now
                self.note(f"Stage {stage}, area {self.walks}: next step of the walk (piece {self.sub_i + 1})")
                return [("walk", self.scaled(segs), "area walk")]
            return []
        # in an area: wait for its enemies to be gone, then go on to the next
        if enemies is not None and enemies > 0:
            self.seen_enemies = True
            self.zero_ticks = 0
        waited = now - self.last_walk
        if enemies != self.count_seen:
            self.count_seen, self.count_at = enemies, now
        cleared = False
        # the count has not moved for a long while with enemies left: the character may be stuck on something
        # (a pillar, a wall): a small step sideways, alternating right and left
        stuck_after = self.cfg.get("stuck_after", 20)
        area = obs.hud.get("area")
        moved_on = bool(area and area[1] == 4 and self.walks < area[0] <= 4)
        # (in areas 1-3 a step FORWARD would walk into the next area while enemies are still alive here, so only
        # small sideways steps, and none at all while the arena is tinted red = enemies are left right here)
        if (((enemies and enemies > 0) or (enemies is None and self.red_wall(obs))) and not moved_on
                and now - self.count_at >= max(stuck_after, 25) and self.nudges < 4 and waited >= stuck_after):
            self.count_at = now
            # the leftover enemies are sometimes far left, sometimes far right (outside your units' circle): sweep
            # left then back, right then back. Every sweep ends where it started, so the stairs pillar is still missed.
            sweep = [[["a", 3.0], ["d", 3.0]], [["d", 3.0], ["a", 3.0]]][self.nudges % 2]
            self.nudges += 1
            self.note(f"Enemy count stuck at {enemies} for {int(max(stuck_after, 25))}s: sweeping "
                      f"{'left then back' if sweep[0][0] == 'a' else 'right then back'} to reach them")
            return [("walk", self.scaled(sweep), "sweep")]
        if moved_on:
            # the game moved its area counter on (and the next wave is already there): this area is done
            self._warn_once(f"moved-{stage}-{self.walks}", f"Area counter says area {area[0]}: stage {stage}, area {self.walks} is cleared")
            cleared = True
        elif self.red_wall(obs):
            self._warn_once(f"red-{stage}-{self.walks}", "The arena is tinted red: enemies are left in this area, waiting")
            self.zero_ticks = 0
        elif enemies == 0:
            self.zero_ticks += 1
            hold = max(2, int(self.cfg.get("zero_hold", 4) / max(self.cfg.get("tick", 0.7), 0.1)) + 1)
            if self.zero_ticks >= hold and (self.seen_enemies or waited >= self.cfg.get("spawn_grace", 8)):
                cleared = True
        elif enemies is None:
            fallback = self.cfg["fallback_waits"][min(self.walks - 1, len(self.cfg["fallback_waits"]) - 1)]
            if waited >= fallback and not self.red_wall(obs):
                self._warn_once(f"noread-{stage}-{self.walks}", "Can't read the enemy count: using the timed wait instead")
                cleared = True
        if cleared is False and enemies is None and self.red_wall(obs):
            pass  # (count unreadable but the red tint says enemies are left: the timed wait must not end it)
        if waited >= self.cfg.get("area_timeout", 75) and not cleared:
            self.note(f"Stage {stage}, area {self.walks}: {int(waited)}s and still not clear: moving on anyway")
            cleared = True
        if cleared and waited >= self.cfg.get("min_fight", 3):
            return self.walk(obs, route, f"stage {stage}, area {self.walks + 1}")
        return []

    @staticmethod
    def buy_popup(lines, size):
        """The Roblox "Buy Robux and item" popup (E at the big chest without a raid key). Returns where its X
        (close) is, or None if the popup isn't up. Only ever the X: never anywhere near the Buy button."""
        title = has_phrase(lines, "buy robux and item", 0.8)
        if not title and has_phrase(lines, "raid keys", 0.8):
            title = has_phrase(lines, "buy item", 0.85)   # (the newer Roblox popup: "Buy item  141 X / 3 Raid Keys / Buy")
        charged = has_phrase(lines, "your payment method will be charged", 0.8)
        if not title and not (charged and has_phrase(lines, "raid keys", 0.8)):
            return None
        if not title:
            return ("blind", None)   # popup is up but its title wasn't read: wait for a clearer look
        x0, y0, x1, y1 = title[1]
        th = max(y1 - y0, 8)
        cy = (y0 + y1) // 2
        # the price line ("29,99zl" / "$4.99"...) ends near the panel's right edge, the X sits just right of it
        right = None
        for text, rect in lines:
            if rect[1] > y1 and rect[1] < y1 + 12 * th and rect[0] > x1 and re.search(r"\d[.,]\d\d", text):
                right = max(right or 0, rect[2])
        if right is not None:
            x = right + int(0.4 * th)
        else:
            # else: the Robux balance on the title row ("23"), the X is a little right of it
            row = [r for t, r in lines if abs((r[1] + r[3]) // 2 - cy) < th and r[0] > x1 + th]
            x = (max(r[2] for r in row) + int(1.3 * th)) if row else x0 + int(2.07 * (x1 - x0))
        w, h = size
        return ("x", (min(x, w - 5), cy))

    @staticmethod
    def chest_prompt(lines):
        """The short "Chest" line of the "E  Chest / Open" prompt (not the long banner "Your Big Chest is waiting")."""
        for text, rect in lines:
            norm = normalize(text)
            if 0 < len(norm) <= 14 and "waiting" not in norm and phrase_score("chest", norm) >= 0.9:
                return (text, rect)
        return None

    def red_wall(self, obs):
        return obs.red() >= self.cfg.get("red_limit", 0.15)

    def walk(self, obs, route, what):
        segments = self.scaled(route[self.walks])
        if self.drift > 0.05:  # undo the sideways steps taken while fighting, so the stairs pillar is still missed
            segments = self.scaled([["a", round(self.drift, 2)]]) + segments
        self.drift = 0.0
        self.sub_i = 0
        self.walks += 1
        self.last_walk = obs.now
        self.seen_enemies = False
        self.zero_ticks = 0
        self.count_seen, self.count_at, self.nudges = None, obs.now, 0
        self.note(f"Walking to {what}")
        return [("walk", segments, what)]

    # -- the boss --
    def on_boss(self, obs):
        now = obs.now
        marines = None      # (v28: the old Marines boss route is retired)
        if not self.boss_walked:
            cv = (self.section("curse") or None) if self.raid_total in (3, 4) else None
            if cv and self.own_boss:
                if now - self.stage_since < cv["start_delay"]:
                    return []
                self.boss_walked = True
                self.last_walk = now
                keys = cv["boss_timeline"]
                self.note(f"{self.raid_label()} boss: " + ("the boss part (" if self.own_boss.get("built") else
                                                           "your own boss part (") + (" ".join(
                    f"{k}{held:g}" for _, k, held in keys) or "no steps") + ")")
                return [("timed", keys, "own boss part")] if keys else []
            if cv and cv.get("boss_timeline"):
                # Speedrun Curse City: your boss recording as an exact timeline, right as the boss stage shows
                if now - self.stage_since < cv.get("start_delay", 0.0):
                    return []
                self.boss_walked = True
                self.last_walk = now
                small = self.small_boss()       # (v51: Small chest: the boss part that ends at the small chest)
                self.small_played = bool(small)
                keys = small or cv["boss_timeline"]
                self.note(f"{self.raid_label()} boss: " + ("the boss part that ends in front of the small chest ("
                                                            if small else "your speedrun recording (") +
                          " ".join(f"{k}{held:g}" for _, k, held in keys) + ")")
                return [("timed", keys, "speedrun boss")]
            bp = (cv or {}).get("boss_prep")
            if now - self.stage_since < (cv.get("prep_wait", 4.5) if bp else self.cfg.get("stage_settle", 1.5)):
                return []
            self.boss_walked = True
            self.last_walk = now
            self.note("Boss stage: walking to the fight spot")
            boss = cv.get("boss") if cv else None
            walk = ("walk", self.scaled(boss or self.cfg["routes"]["boss"]), "boss spot")
            if bp:
                self.note("Boss stage: first S into the back and A into the left wall, then your recorded walk")
                return [("prep", dict(bp, mode="boss"), "boss back"), walk]
            return [walk]
        start = self.victory_at
        # the (ranged) mini boss can wander out of your units' circle: the count stops dropping, so step forward
        enemies = obs.hud.get("enemies")
        if start is None:
            # always take the one small step forward, a while after arriving at the fight spot (it kept the
            # character close to where the boss falls, so the chests end up near)
            after = self.cfg.get("boss_nudge_after", 12)
            own = self.raid_total in (3, 4) and (self.own_boss or self.section("curse").get("boss_timeline"))   # (Speedrun: you end at the chests)
            if (not own and now - (self.last_walk or now) >= after and self.nudges < self.cfg.get("boss_nudges", 1)):
                self.nudges += 1
                self.count_at = now
                self.last_walk = now
                self.note("Boss: taking the usual small step forward to stay in range")
                key = ("w", "d", "w", "a")[(self.nudges - 1) % 4]
                return [("walk", self.scaled([[key, 0.6]]), "step toward the boss")]
        if start is None and now - self.stage_since > self.cfg.get("boss_timeout", 240):
            self._warn_once("boss-timeout", "Boss: no VICTORY seen: trying the chest anyway")
            start = now - self.cfg.get("chest_wait", 6)
        chest_wait = marines.get("chest_wait", 5) if marines else self.cfg.get("chest_wait", 6)
        chest_tl = (self.section("curse").get("chest_timeline") if self.raid_total in (3, 4) else None)
        if start is not None and self.no_keys is None and self.small_loot():
            first = self.small_loot_step(obs, start)    # (v50: Small chest, opened by hand with the Loot team on)
            if first is not None:
                return first
        if (start is not None and self.by_sight() and not self.chest_walked
                and self.chests() != "small" and self.no_keys is None and self.claims == 0):
            # v63, Fire Clan with Both chests: first between the two chests, by sight; then the Loot team, then the Es
            self.chest_walked = self.chest_stepped = True       # (no other step towards the chests after it)
            return self.sight_walk(now, "both")
        if start is not None:
            first = self.loot_first(obs, start)     # (v46: the Loot team goes on before any E at the chests)
            if first is not None:
                return first
        if (start is not None and chest_tl and not self.chest_walked and self.chests() != "small"
                and self.no_keys is None and self.claims == 0):
            # v28 (XinRosa, Ant Hive): the "chest part": the moment VICTORY shows, her recorded walk to the chest
            # with E pressed all the way. Once; after it the Es below go on from where it stands.
            self.chest_walked = True
            self.last_walk = now
            if getattr(self, "small_played", False):
                # (v51: the boss part that was played ends at the chests: the chest part's walk started from the
                #  built-in boss part's end and would lead away: only its E presses, "in Both chests you spam E")
                chest_tl = [k for k in chest_tl if k[1] == "e"]
                self.note(f"{self.raid_label()} chest part: E from where the boss part ended (it stands at the chests: "
                          "no walk)")
                if not chest_tl:
                    return self.e_taps(4)
                return [("timed", chest_tl, "chest part")]
            self.note(f"{self.raid_label()} chest part: to the chest, with E ("
                      + " ".join(f"{k}{held:g}" for _, k, held in chest_tl if k != "e") + " + E)")
            return [("timed", chest_tl, "chest part")]
        if (start is not None and now - start < chest_wait and self.chests() != "small" and self.no_keys is None
                and self.claims == 0 and not marines and self.raid_total in (3, 4)
                and (self.own_boss or self.section("curse").get("boss_timeline"))):
            # v25 (XinRosa: "spam more E's at the chest"): the boss path ends where the chests appear, and an E
            # with no chest there does nothing: E at every look from VICTORY on, so the chest is opened the moment
            # it is there (it used to wait 6 s, or for its prompt to be read)
            self._warn_once("early-e", "Chests: tapping E from VICTORY on, so the chest opens the moment it is there")
            return self.e_taps(4)
        if (start is not None and now - start < chest_wait and self.chests() == "small" and self.no_keys is None
                and not marines):
            # no chest to open (Small chest): the Results button comes up on the left about 2.5 s
            # after VICTORY. The moment it is read: click it (v24; it used to wait the chest's 6 s first)
            w, h = obs.size
            res = next(((t, r) for t, r in obs.lines if phrase_score("results", normalize(t)) >= 0.85
                        and len(normalize(t)) <= 9 and center(r)[0] < 0.12 * w and 0.3 * h < center(r)[1] < 0.7 * h),
                       None)
            if res and self.results_still(center(res[1]), obs.size, now) and self._cool("results", now, 8.0):
                self.no_keys = now - 4
                self.note("Chests: " + self.small_why() + ", no E: Results is there, opening it to Retry")
                return [("click", center(res[1]), "Results")]
        if start is None or now - start < chest_wait:
            return []
        actions = []
        if not self.chest_stepped:
            self.chest_stepped = True
            step = self.cfg["routes"].get("boss_chest") or []
            if self.raid_total == 3 and "boss_chest" in self.section("curse"):
                step = self.section("curse")["boss_chest"]
            if step:
                actions.append(("walk", self.scaled(step), "towards the chest"))
        # two chests (a big and a small one): "E  Chest / Open" shows when you stand next to one of them.
        # Press E while it shows; otherwise take SHORT steps (looking after each) to find the next one.
        if self.claims >= 2:
            return actions  # both opened: the raid-completed screen follows
        if self.chests() == "small" and self.no_keys is None:
            # "Small chest" chosen in Tune: no E at all, on to Retry (same way as when there's
            # no raid key)
            self.no_keys = now - 4
            self.note("Chests: " + self.small_why() + ", no E: going to Retry")
        if self.no_keys is not None:
            # no key: no more E (it only brings the Robux popup back). If the Raid Completed window doesn't show
            # by itself, the "Results" button (bottom-left) opens it, then Retry.
            spot = results_spot(obs.lines, obs.size)
            still = spot is None or self.results_still(spot, obs.size, now)     # (v84)
            if (now - self.no_keys > 4 and still and now - self.last_click.get("results-open", -1e9) >= 3.0
                    and self._cool("results", now, 8.0)):
                if spot is None:
                    self._warn_once("results-none", "The Results button isn't on the screen (no raid's end there?): "
                                    "not clicking where it used to be")
                    return actions
                self.note(("Small chest: " if self.chests() == "small" else "No key: ")
                          + "opening the Results window to Retry")
                return actions + [("click", spot, "Results")]
            return actions
        near = self.chest_prompt(obs.lines)
        if near:
            self.last_near = now
        if self.claims == 0 and not self.burst_done:
            # like your recording: stand where the boss walk ended and tap E four times (both chests are in reach)
            self.burst_done = True
            self.last_e = now
            self.e_presses += 8
            self.note("At the chests' spot: tapping E several times to open both")
            return self.e_taps(8, "open chest")
        # the chests are always in the same place and the recorded walk ends right next to them: no searching,
        # just keep tapping E from this spot (each opened chest brings its own "Click to continue" popup)
        boss_done_at = self.victory_at if self.victory_at is not None else now
        if self.claims == 0 and now - boss_done_at > 45 and self._cool("results", now, 8.0):
            # still nothing opened long after the boss died: don't hang. The "Results" button (bottom-left) opens
            # the Raid Completed window, from where Retry works.
            spot = results_spot(obs.lines, obs.size)
            if spot is not None:
                self.note("No chest opened: opening the Results window to carry on (the chests are skipped this raid)")
                return [("click", spot, "Results")]
        if now - self.last_e >= 0.8:
            if self.e_presses >= self.cfg.get("max_e", 60) * 2:
                self._warn_once("e-max", "Pressed E many times and the chest never opened: check the position")
                return actions
            self.last_e = now
            self.e_presses += 2
            if self.e_presses <= 10:
                self.note("Chests: tapping E from the boss spot")
            actions += self.e_taps(2)
        return actions

    def small_loot(self):
        """v50: this raid's small chest is opened by hand, with the Loot team on (see SMALL_CHEST_PARTS): Small chest
        is what this raid does (picked on Raids & Paths, or Both chests with this raid's big chest unticked), a Loot
        team is set, the raid has a chest part for it, and the boss part that was played is the one that chest part
        starts from."""
        if self.own_boss and not self.by_sight():
            # (v78: only when it was recorded with Small chest: then it ends at the small chest)
            return self.own_boss["mode"] == "small" and self.chests() == "small" and bool(loot_team(self.cfg))
        if (self.raid_kind not in SMALL_CHEST_PARTS or self.raid_kind in RAID_SMALL_ONLY or self.chests() != "small"
                or not loot_team(self.cfg)):
            return False
        if self.by_sight():
            return True                 # (v63: the chests are looked for: wherever the boss part ended)
        if SMALL_CHEST_PARTS[self.raid_kind]:
            # (v60, Marines: its chest part starts where the raid's built-in boss part ends: only when that boss
            #  part is what this raid plays; after a boss part you recorded yourself it stays Results > Retry)
            return self.builtin_boss()
        # (v51, Curse City and Ant Hive: only when the raid's Small chest boss part is what was played in this raid:
        #  from anywhere else the macro doesn't know which chest an E would open)
        return bool(getattr(self, "small_played", False)) and self.small_boss() is not None

    def builtin_boss(self):
        """v60: the boss part this raid plays is the raid's built-in one, as a timeline (not a boss part you
        recorded yourself, and not a Small chest boss part: small_boss)."""
        if self.raid_total not in (3, 4) or getattr(self, "small_played", False):
            return False
        where = RAID_SECTIONS.get(self.raid_kind) or SMALL_BOSS_BUILTIN.get(self.raid_kind)
        builtin = DEFAULT_CONFIG["speedrun"].get(where, {}).get("boss_timeline")
        return bool(builtin) and self.section("curse").get("boss_timeline") == builtin

    def small_boss(self):
        """v51 (SMALL_BOSS_PARTS): the boss part this raid plays in Small chest mode, or None: Small chest is what
        this raid does, and its boss part is the raid's built-in one (your own boss recording is never replaced)."""
        keys = SMALL_BOSS_PARTS.get(self.raid_kind)
        if not keys or self.own_boss or self.raid_kind in RAID_SMALL_ONLY or self.raid_total not in (3, 4):
            return None
        if self.chests() != "small" and self.raid_kind not in BOSS_PARTS_BOTH:
            return None                 # (Both chests: only where she said so: BOSS_PARTS_BOTH)
        if self.raid_kind == "curse" and self.raid_total != 3:
            return None
        where = RAID_SECTIONS.get(self.raid_kind) or SMALL_BOSS_BUILTIN.get(self.raid_kind)
        builtin = DEFAULT_CONFIG["speedrun"].get(where, {}).get("boss_timeline")
        return keys if builtin and self.section("curse").get("boss_timeline") == builtin else None

    def small_loot_step(self, obs, start):
        """The boss is dead (VICTORY at `start`), Small chest with the Loot team: the chest part to the small chest,
        the Loot team on, E one at a time until a chest opens, then the Results window (the Main team goes back on
        there before Retry, as after Both chests: loot_back). None: go on with what Small chest always does (the
        Results button). [] or actions: not yet."""
        now = obs.now
        if self.claims:
            # (its Items Obtained window was seen and clicked away: no E any more, whatever stands near)
            self.no_keys = now - 4
            self.note("Small chest opened with the Loot team on: on to the Results window, then your own team and Retry")
            return None
        if not self.small_walked:
            self.small_walked = True
            self.last_walk = now
            if self.by_sight():
                return self.sight_walk(now, "small")
            part = self.own_boss["chest"] if self.own_boss else SMALL_CHEST_PARTS[self.raid_kind]
            if part:
                self.note(f"{self.raid_label()}, Small chest with the Loot team: your chest part to the small chest ("
                          + " ".join(f"{k.upper()} {held:g}" for _, k, held in part) + ")")
                return [("timed", part, "small chest part")]
            # (v51, Ant Hive: no walk)
            self.note(f"{self.raid_label()}, Small chest with the Loot team: the boss part ended in front of the small "
                      "chest: no walk")
        if self.by_sight() and not (self.sight_job or {}).get("ok"):
            # (v63: it doesn't stand at the small chest for sure: no E, it could open the big one, which takes a key)
            self.no_keys = now - 4
            self.note("Small chest: no E, and no Loot team this time: on to the Results window (the game gives the "
                      "small chest by itself after Retry)")
            return None
        teams = loot_team(self.cfg)
        if not self.loot_asked:
            if now - start < LOOT_AFTER:
                return []               # (the VICTORY banner lies over the Teams window's title for a moment)
            self.loot_asked = True
            self.loot_on = True         # (from here on the Main team is put back before Retry, whatever happens)
            self.team_job = {"team": teams[0], "what": "loot", "raid": self.raid_kind}
            self.note(f"Loot team: the boss is dead: switching to team {teams[0]} (Champions > Teams) before the small chest")
            return [("team", self.team_job, "Loot team")]
        job = self.team_job
        if job is not None and job.get("what") == "loot":
            self.team_job = None        # (how it went is in the log already: champions.loot_switch)
            if job.get("untouched"):
                self.loot_on = False    # (no team's row was clicked: the Main team is still on)
            if (self.by_sight() or self.own_boss) and not job.get("got"):
                # v71 (the review of Dec 19): the Loot team didn't go on: no E (opened without it the small chest
                # gives what the game gives by itself after the raid)
                self.no_keys = now - 4
                self.note("Small chest: the Loot team didn't go on: no E, on to the Results window (the game gives "
                          "the small chest by itself)")
                return None
        if has_phrase(obs.lines, "items obtained", 0.85):
            return []                   # (a chest's window is coming up: no E over it)
        if self.small_e and now - self.last_e < SMALL_E_EVERY:
            return []                   # (v51: also after the last E: its chest window gets its time to be counted)
        most = 1 if self.raid_kind in SMALL_E_ONCE or self.own_boss else SMALL_E_MOST
        if self.small_e >= most:
            self.no_keys = now - 4
            # (her raid of Dec 13 21:48: "small chest got picked yes": the E had opened it, only its window wasn't
            #  counted: a plain line, not a !! one)
            self.note(("Small chest: E was pressed once; its chest window wasn't seen (no second E here: the big "
                       "chest is in reach too): on to the Results window." if self.raid_kind == "ant" else
                       "Small chest: E was pressed once; its chest window wasn't seen (no second E: it could open "
                       "the big chest, which takes a key): on to the Results window.") if most == 1 else
                      f"!! Small chest: E was pressed {SMALL_E_MOST} times and no chest opened (the chest part ended "
                      "away from it?): on to the Results window. The game gives the small chest by itself after Retry.")
            return None
        self.last_e = now
        self.small_e += 1
        if self.small_e == 1:
            self.note(("Small chest: E, once (the big chest, which takes a key, is in reach here too: no second E)"
                       if self.raid_kind == "ant" else
                       "Small chest: E, once (no second E: it could open the big chest, which takes a key)")
                      if most == 1 else
                      "Small chest: E, one press at a time (so the big chest, which takes a key, is never opened)")
        return [("press", "e", "open the small chest")]

    def sight_walk(self, now, mode):
        """v63 (CHESTS_BY_SIGHT): the walk to the chests by sight, once a boss: the action the macro carries out
        (champions.chests_by_sight). mode: "both" (between the chests) or "small" (to the small one). The macro
        writes job["ok"]: True when the character stands there."""
        self.last_walk = now
        self.sight_job = {"mode": mode, "ok": False}
        self.note(f"{self.raid_label()}, " + ("Both chests: looking from above and walking between the two chests"
                                              if mode == "both" else
                                              "Small chest with the Loot team: looking from above and walking to the "
                                              "small chest"))
        return [("chests", self.sight_job, "to the chests")]

    def loot_first(self, obs, start):
        """v46 Loot team, the boss is dead: before any E at the chests, the Loot team is put on (Champions > Teams >
        its row > X: champions.team_switch, as the action ("team", job, ...)). None: go on with the chests (the
        Loot team is off, no chest is opened in this raid, or the switch is done). [] or the action: not yet."""
        teams = loot_team(self.cfg)
        if not teams or self.chests() == "small" or self.no_keys is not None or self.claims:
            return None
        if self.loot_asked:
            job = self.team_job
            if job is not None and job.get("what") == "loot":
                self.team_job = None        # (how it went is in the log already: champions.loot_switch)
                if job.get("untouched"):
                    self.loot_on = False    # (v47: no team's row was clicked: the Main team is still on)
            return None
        if obs.now - start < LOOT_AFTER:
            return []                   # (the VICTORY banner lies over the Teams window's title for a moment)
        self.loot_asked = True
        self.loot_on = True             # (from here on the Main team is put back before Retry, whatever happens)
        self.team_job = {"team": teams[0], "what": "loot", "raid": self.raid_kind}
        self.note(f"Loot team: the boss is dead: switching to team {teams[0]} (Champions > Teams) before the chests")
        return [("team", self.team_job, "Loot team")]

    def loot_back(self, obs):
        """v46 Loot team, on the results screen (the Items window is clicked away): the Main team goes back on
        before anything else is clicked there (the Champions button works with the results window open). None: go
        on (nothing to do, or done, or it didn't work LOOT_TRIES times: said, and tried again at the next raid's
        results). [] or the action: not yet."""
        if not self.loot_on or self.loot_skip:
            return None
        teams = loot_team(self.cfg)
        if not teams:
            self.loot_on = False        # (switched off on the page meanwhile: nothing to put back)
            return None
        job = self.team_job
        if job is not None and job.get("what") == "main":
            self.team_job = None
            if job.get("got"):
                self.loot_on = False
                return None
            self.loot_tries += 1
            if self.loot_tries >= LOOT_TRIES:
                self.loot_skip = True
                self.note(f"!! Loot team: {LOOT_TRIES} tries: the next raid is played with the team that is on. It is "
                          "tried again after it. If your raids start losing, put your Main team on by hand.")
                return None
        if not self._cool("team-main", obs.now, 1.5):
            return []
        own = raid_team(self.cfg, self.raid_kind)       # (v81)
        self.team_job = {"team": own or teams[1], "what": "main", "raid": self.raid_kind}
        self.note(f"Loot team: putting {whose(self.raid_label())} team back on before Retry" if own and own != teams[1] else
                  "Loot team: putting the Main team back on before Retry")
        return [("team", self.team_job, "Main team")]

    def marines_boss(self, obs, mv):
        """Marines boss start: right-click the cannon's middle ball (wherever it is: random spawn), wait to walk
        there, then play your boss recording piece by piece. Never plays it from a wrong spot."""
        now = obs.now
        if not self.boss_walked:
            if now - self.stage_since < mv.get("boss_prep_wait", 1.0):
                return []
            self.boss_walked = True
            self.last_walk = now
            self.castle = dict(found=None, tries=0, armed=False)
            self.boss_steps = list(mv.get("boss", []))
            self.boss_next = float("inf")   # (the walk-there time starts when the click has actually happened)
            self.note("Marines boss: your A/W step, then right-clicking the cannon's middle ball, then your boss recording")
            pre = mv.get("boss_pre") or []
            return ([("walk", self.scaled(pre), "boss step out")] if pre else []) + [("cannon", self.castle, "cannon click")]
        if (self.castle is not None and self.castle.get("found") is False and self.castle.get("clicked")
                and self.castle.get("lost")):
            # it clicked the cannon earlier (but didn't see you walk), and now the cannon can't be seen at all: you
            # walked there and stand right at it (too close to recognise). Play the boss recording from here.
            self.note("Marines boss: clicked the cannon before and now it's too close to see: you're at it, "
                      "playing the boss recording")
            self.castle["found"], self.castle["arrived"] = True, False
            return []
        if self.castle is not None and self.castle.get("found") is False:
            if self.castle["tries"] >= mv.get("retries", 4):
                self._warn_once("cannon", "Marines boss: never found the cannon: not playing the boss recording "
                                "from a wrong spot (the units still fight; E for the chests after VICTORY)")
                self.castle = None
                self.boss_steps = []
                return []
            self.castle["found"] = None
            self.castle["tries"] += 1
            if self.castle["tries"] == 1 and not self.castle.get("clicked"):
                # your units can stand in front of the cannon: step forward once so it shows, then look again
                self.note("Marines boss: cannon hidden: holding W for half a second, then looking again")
                return [("walk", [["w", 0.5]], "uncover the cannon"), ("cannon", self.castle, "cannon click again")]
            return [("cannon", self.castle, "cannon click again")]
        if self.castle is not None and self.castle.get("found") is True and not self.castle.get("armed"):
            # the click just happened (the look itself can take a few seconds): give the full time to walk there
            self.castle["armed"] = True
            # it watched you walk there: arrived = go on at once; couldn't tell = a few seconds more to be safe
            extra = 0.3 if self.castle.get("arrived") else mv.get("boss_unsure_wait", 4)
            self.boss_next = now + extra
            if not self.castle.get("arrived"):
                self.note(f"Marines boss: couldn't see you arrive, waiting {extra}s more")
            return []
        if not self.boss_steps or now < self.boss_next or self.castle is None or self.castle.get("found") is not True:
            return []
        wait, steps = self.boss_steps[0]
        self.boss_steps = self.boss_steps[1:]
        n = len(mv.get("boss", [])) - len(self.boss_steps)
        if self.boss_steps:
            self.boss_next = now + (0 if isinstance(steps, str) else sum(s[1] for s in steps)) + self.boss_steps[0][0]
        self.last_walk = now
        if isinstance(steps, str):  # key taps, e.g. "eeee"
            self.note(f"Marines boss: your recording {n}: tapping {steps.upper()}")
            return [("press", k, "boss recording") for k in steps]
        self.note(f"Marines boss: your recording {n}/{len(mv.get('boss', []))} (" +
                  " ".join(f"{k}{t:g}" for k, t in steps) + ")")
        return [("walk", self.scaled(steps), f"boss recording {n}")]

    def toward_units(self, obs):
        """(key, seconds) to walk toward the team's name tags, or None if they are not seen / already close."""
        names = [normalize(n) for n in self.cfg.get("unit_names", []) if n]
        w, h = obs.size
        pts = []
        for text, rect in obs.lines:
            norm = normalize(text)
            if len(norm) >= 5 and any(phrase_score(n, norm) >= 0.85 or phrase_score(norm, n) >= 0.9 for n in names):
                pts.append(center(rect))
        if not pts:
            return None
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        dx, dy = (cx - 0.5 * w) / w, (cy - 0.58 * h) / h   # your character is about here on screen
        if abs(dx) < 0.13 and abs(dy) < 0.15:
            return None  # the units are right here: the chests should be within a few small steps
        if abs(dx) >= abs(dy) * 1.2:
            if dx > 0:
                return None  # the chests were always to the LEFT of the units: never walk right after them
            return ("a", round(min(1.5, max(0.3, 2.5 * abs(dx))), 2))
        return ("w" if dy < 0 else "s", round(min(1.0, max(0.3, 3.0 * abs(dy))), 2))

    # first chest: it is wherever the boss fell; short steps left, then right past the start, then wider, up/down
    SEARCH = [("a", 0.6), ("a", 0.6), ("a", 0.6), ("d", 1.8), ("d", 0.6), ("d", 0.6), ("w", 0.5), ("s", 1.0),
              ("a", 1.8), ("a", 0.6), ("a", 0.6), ("d", 3.6), ("s", 0.5), ("w", 1.5)]
    # second chest: right next to the first one: small shuffles around that spot, pressing E at each
    LOCAL = [("a", 0.6), ("a", 0.6), ("a", 0.6), ("a", 0.6), ("a", 0.6), ("a", 0.6), ("w", 0.4), ("s", 0.8),
             ("a", 0.8), ("d", 3.6), ("w", 0.4), ("s", 0.8)]

    # -- anything else (loading screens, the lobby, menus) --
    def on_other(self, obs):
        return []
