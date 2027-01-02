"""The bot's window (new look): a page (ui.html) shown in its own app window, talking to the bot through a tiny server
that only this PC can reach (127.0.0.1, with a key made fresh on every start).

Nothing to install: the window is Microsoft Edge (on every Windows 10 / 11 PC) opened as an app window, with its own
empty profile in the bot folder (.window). If it can't open, gui.py shows the old window instead.

gui.py starts it:   webui.run()   (it never comes back while the window is open; closing the window closes the bot,
like before). `"classic_window": true` in config.json, or  gui.py --classic , keeps the old window.
"""
import collections
import json
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import champions as C

ROOT = Path(__file__).resolve().parent
PAGE = ROOT / "ui.html"
PROFILE = ROOT / ".window"           # the app window's own browser profile (window size and place are kept there)
TOKEN = secrets.token_urlsafe(18)
WL_KEYS = ("wins", "losses", "timeouts", "raid_secs", "timed", "cycle_secs", "cycles", "keys", "keys_used")
GEM_SPOTS = C.GEM_SPOT_NAMES       # what Auto gem farm (F6) and the queue's gem step do (more to come)
FARM_NAMES = {"sway": "the sway farm", "points": "Camp points (your own 2 to 6 camps)"}

# What's new, shown once after an update (short: the full notes are on Discord).
NOTES = {89: ["6 champion slots: Defense works with them now. (The sixth card pushes the Auto button to the right, and Defense looked for it at the old place: it reset again and again.) Dungeons, raids, the Tower and the bosses find the button too, with any number of slots.",
              "Two boosts at once: an event's box can lie over the Auto button then. The macro still knows whether auto attack is on, and presses T when your team does no damage. (A dungeon could stand still until it rejoined.)",
              "Discord: the Small Chests in the messages are back at 60/60 after the daily reset. (They kept the old number until the next raid.)"],
         88: ["New: Soul Captain (Soul City) and Hollow Prince (White Desert). Switch them on in My plan and pick how often a day (0 = no limit), add them to the Queue, or start one or both on their own tabs. Both: they take turns. The macro fights, opens the chest and goes again, for the gear Petal Guard (1%) or Black Rain (0.5%). When it drops, you get an extra message on Discord.",
              "Travel: when the game shows a message across the top of the screen with a town's name in it, the macro doesn't go to the wrong town any more."],
         87: ["My plan has a new box at the bottom: At the next reset. Pick what happens when the new day starts while you are away: go on as normal, stop, dungeon farm, gem farm, or gem farm + The President. You can pick a team for it too.",
              "It shows the reset in your own time. It counts for the next reset only. After that, Start plays your plan as normal again.",
              "My plan: Defense Mode plays all its runs of the day first. The President and Geto come after that, together with More dungeons and the gem farm. Before, the macro went to them between two Defense runs.",
              "Defense Mode: the macro finds the Gem Chests faster and misses fewer of them.",
              "Stuck in a raid: when nobody goes down, the game shows 0 DPS and nothing moves, the macro leaves after about a minute and goes in again. Before, it took almost two minutes. While your team still does damage, it waits. It also turns auto attack back on when it is off.",
              "Pause (F2) works in Defense Mode now, also when you started it with F3. The game opens its own console with F2 too: the macro closes it.",
              "Elemental Tower: a new Discord message when a team is skipped because one of its champions was already used today. The picture shows the team.",
              "Dungeons: right before the daily reset no small dungeon is started any more. Before, a small one could use up one of the new day's 10 full rewards.",
              "Dungeons: when the macro doesn't see the Forfeit button at first, it looks again right away. Before, it could give up and rejoin for nothing.",
              "The game's Auto Raid: when another window is over the game, the macro waits, because the raid goes on by itself. Before, it could think that the raid was gone and start over.",
              "After the day's last raid with the game's Auto Raid: the macro makes sure that the results are closed. Before, it could wait up to 10 minutes behind them.",
              "Roblox partly off your screen: the macro moves it back. Before, it couldn't click there and nothing happened.",
              "F3, F4, F5 and F6 also work while the raid macro is only paused. It turns the raid macro off and starts what you picked.",
              "If your game hides the names under its buttons (UI style), the Dashboard shows a big warning and how to fix it. The macro also doesn't click in the Store by accident any more.",
              "Defense Mode: when it takes over a run with both guards out, it doesn't get stuck in the guards' window any more.",
              "Raids: when one isn't in the menu or doesn't let your team in, the macro goes straight to the next one. Before, it lost about half a minute on a team swap every time.",
              "Marines: the macro stays near the start until room 1 is empty, then it walks on. Before, some enemies could stay behind and the raid was left.",
              "Raids: when another window comes in front while the macro walks, Roblox is back at once and the path goes on from the same spot.",
              "Mouse blocked: when League of Legends or Valorant keeps the macro from clicking, it now tells you and waits. Close the game and it goes on. Before, it just looked broken."],
         86: ["Gem farm: on fast PCs the macro could stay at the raid gate after its look at the raids, and got no gems for hours. Now it always goes back to the boss.",
              "When no gems come in for 5 to 10 minutes, the gem farm goes back to the boss by itself. If that doesn't help, it rejoins your server (with Auto rejoin on).",
              "Raids: the macro uses all 60 Small Chests of the day now. Before, it stopped with 1 left.",
              "When the raids of the day are done, the macro looks only one more time and then waits for the daily reset. Before, it stopped farming every hour to look.",
              "Fire Clan: the macro finds the chests after the boss on low graphics too. Before, it didn't see them there and didn't walk to them.",
              "Fire Clan path: after room 2 it walks to the front right for longer (3.5 seconds, before 2.4).",
              "A big warning when your Windows scaling is too high (125% or more). Roblox gets the wrong size then, and the macro can't read raids and dungeons. Set it to 100%.",
              "Save reference pictures works in every folder now, also when a folder name has letters like ã or é."],
         85: ["New Dashboard: what runs now and how far it is, what is done today, and what comes next. Start at the top starts My plan (F4).",
              "NEW page: Teams. All your teams in one place. Dungeons and Defense can have a team of their own now. Off = your Main team.",
              "Holiday Raid: its own \"Played by\" on My plan. You can use the game's Auto Raid only for Holiday, and the macro for your other raids.",
              "Queue: + Dungeons. Pick the rank and how many, or until your 10 full rewards are used.",
              "Keep raiding for Big Chests: when the Small Chests of the day are used up, the raids go on as long as you have raid keys. Off until you switch it on: Raids & Paths, Both chests.",
              "Open from Discord: start the macro from your phone while it is closed. Off until you switch it on: Discord & Webhook. Your PC has to be on.",
              "Defense Mode works with a boost on now. With 2 or more boosts at once it waits, and starts by itself when they are over.",
              "The live log starts with short lines now. Press Everything to see all of it.",
              "Fixed: with a bigger Text Size in Roblox, the macro got stuck when it switched teams.",
              "Fixed: with Holiday Raid picked as your raid, Start skipped the Dungeons on My plan."],
         84: ["Dungeons are much faster: the way in, the countdown, the horse's Dash (Q), cleared rooms, chests and Retry. A B-Rank Red Gate takes about 2:20 now, before 3:38.",
              "Dungeons are in My plan now (F4). First the 10 with full rewards, then your other stuff. \"More dungeons\" keeps looking for Red Gates when nothing else is left to do. Both are off until you switch them on.",
              "Red Gate only is ON for everybody now. A dungeon without a Red Gate is left right away, that costs nothing. You want every dungeon? Switch it off on the Dungeons page.",
              "Your last 2 keys are never used, and no key is used when the full rewards of the day are gone.",
              "Switching teams takes about 2 seconds now, before 8: the Loot team, raid teams, the gem farm team. Only The President keeps the slow way, because his last minions can block a switch.",
              "After the small chest with the Loot team, the macro gets to Retry faster.",
              "Fire Clan: part 3 of the built-in path is fixed.",
              "My plan, Up next: the gem farm always shows, with its time as soon as the macro knows your speed.",
              "Discord panel: start Dungeons, pick the rank, switch Red Gate only. Restart Roblox works right away, also while the macro waits to join again.",
              "The game's Store sometimes opens by itself. The macro closes it now."],
         83: ["NEW: Dungeons, with a page of its own (All settings > Dungeons). Pick your rank and press Start. The macro opens every chest first, then it beats the boss and goes on with the next one.",
              "Dungeons, Red Gate only: a dungeon without a Red Gate is left right away, that costs nothing. With only 1 key left it does this by itself, because a Red Gate takes no key.",
              "Fire Clan has a new built-in path for all 7 rooms. The boss part is the same.",
              "Small chest with the Loot team: right after walking to the chest the macro sometimes gave up too early, without the team switch and without E. It looks longer now.",
              "Holiday Raid: one small problem doesn't stop it for 30 minutes any more. The macro goes right back in.",
              "Holiday Raid with the game's Auto Raid: when the game reconnects by itself, the macro waits and then goes on.",
              "Raids: 41 chests left could be read as 1, and the raids stopped for the day. Fixed.",
              "Record a path: some keys you pressed in the last room were not saved. Fixed. Does your own path stop too early there? Record part 7 again."],
         82: ['King Yeti is gone. His event is over, so everything about him is out of the macro: his tab, his line in My plan and his settings.'],
         81: ['Simple view: only 3 pages: My plan, Setup and Help. The rest is behind All settings. You can switch at any time.', 'My plan (F4): everything the macro can do in a day is on one page. Switch on what you want, click a line to change it, press F4. Your settings stay as they are.', 'Up next: see what comes next, and at what time. Also on the Discord panel.', 'Raid teams: every raid can have its own team now, the Holiday Raid too. My plan: click Raids, pick a Team. Off is your Main team.', 'Geto and The President can both be on. The raids can be switched off.', "Boosts: the macro now knows if you are on your mount, even when a boost's timer covers the word. (Defense Mode still waits until the boost is over.)", "Pictures only show Roblox, no other window. Overlays like Discord's can still show.", "Fixed: a raid room that doesn't move on, the Tower's Claim window that stayed open, the camera stuck in first person, and Defense that hangs. The macro gets out of these by itself.", 'Discord panel: the buttons answer at once, and Start can run My plan or Defense Mode.'],
         80: ['Desert Race (gem farm and The President): the macro now clicks the middle of the Boss icon and only rides on when the teleport really worked. If it did not, it lands again and retries.', 'Boosts: when a boost timer covers the Mount and Auto buttons, the macro remembers what they showed. Defense starts as soon as the boost is over.', 'New raid: Dead Man’s Run. Pick it in Raids & Paths. The macro walks all 7 rooms, goes to the boss and finds the chests. If you recorded it under Fire Clan, set Fire Clan back to Built-in (7/7).', 'Each part of Dead Man’s Run starts as soon as the skull is 0 and always plays to its end, in your own paths too. Recording a path is more exact now.', 'New boss: The President, in Desert Race. The macro rides to him, kills him and opens his chest with your Loot team. He is back every 5 minutes, and it farms gems in between. See his own tab.', 'Dead Man’s Run starts at your selected raid’s tier or the highest saved regular raid tier. You can change it at any time.', 'Turn on Record the boss too to save the boss walk with your path. You can redo just the boss. Shared paths with a boss need V78 or newer. Fire Clan and Dead Man’s Run find the chests automatically.', 'Team switching works with the new Inventory, even with fewer than five saved teams. If a team won’t load, raids and gem farming continue and the macro tries again later.', 'Defense counts the blue gems you actually earn, including late rewards. It checks the side roads before going back to an empty middle road.', 'Add Defense to the Queue for a set number of runs each loop or a daily goal. Only Run Over counts. F3 runs count too. The day resets at 08:00 UTC.', 'F4 can play Defense before farming gems. Set a daily limit or use 0 for unlimited runs. The new default is 20. If you already had this option on, it stays unlimited.'],
         77: ['My own paths: play a raid once and the macro copies your walk. Save it, use it, share it. (Raids & Paths)', 'Gem farm team: one team for gems. Your Main team goes back on before the next raid. (Gem Farm)', 'Restart after a crash: the macro opens again and goes on. Off until you turn it on. (Customize)', 'Stuck raids now recover by themselves.', 'Slow PCs: the macro notices when the raid has started.', 'No more random Forfeit at the start of a new raid.', 'Roblox goes back to the right size after a rejoin. Works with 125% and 150% scaling too.', 'When a gem boost ends, the macro stays at the boss.', 'Defense goes on after a disconnect or a trip back to the lobby.', 'The macro gets off your mount before walking and keeps your PC awake while it runs.'], 76: ["Defense Mode checks the timer, name and blue smoke to find Middle chests. It keeps checking for nearby chests while riding and on the way back.",
              "On Waves 20 and 25, Defense checks Auto Attack when it stops at a chest and tries again if it is off.",
              "On the Possibly 25 path, after the Wave 20 hunt you now ride back for four seconds, reset and defend spawn until Wave 21. Wave 25 stays the same.",
              "Curse City takes a longer first step in Part 8. If Room 7 stalls for 20 seconds, it tries one short move forward.",
              "If Forfeit fails three times, the macro tries Reset Character and rejoins your server. Auto Raid and Queue keep retrying after repeated failures. Set your server link in Rejoin and a Discord webhook for alerts."],
    75: ["Defense Mode has a new optional path, Possibly 25. After the Wave 20 and 25 chest hunts, it defends spawn with Auto Attack until the next wave.",
              "Turn on Defense card priority to rank all six cards. Reinforcements still comes first for the Center guard. Your usual path and card choices stay the same until you change them.",
              "F3 can now take over a run inside Defense. Improved recovery when Roblox loses focus or a reset fails on either Roblox menu.",
              "Defense looks for free guards in any slot and closes Deploy if none are available. Improved nearby chest detection, Auto Attack checks and recovery after picking a card.",
              "The log now shows how long each chest took and how soon movement resumed."],
    74: ["Fixed Defense Mode stalls at spawn and after a chest reset on low graphics. Defense now rechecks guards and can reset your character to continue the same run."],
    73: ["Fixed a crash that left the character standing still when starting Defense Mode or taking over a run."],
    72: ["Defense Mode has its own tab in Classic, Anime and Anime Clean. Equip Horse Race and turn on Auto Sprint in the game.",
             "Press F3 in Champion City to enter Endless, or F7 inside Defense to take over a run. Press the same key again to stop.",
             "Defense places guards, looks for Gem Chests every fifth wave and picks Reinforcements when offered. It retries after a loss. Turn on Auto Rejoin to resume after a disconnect.",
             "The Defense tab tracks runs, Gem Chests, gems earned, gems per hour and highest wave. Chest counts use actual gem gains. With Discord alerts on, you get a summary at Run Over.",
             "You can choose Defense instead of gem farming when idle. When work refills, the macro finishes the current Defense run first. This option starts off.",
             "Holiday Raid now supports the game's Auto Raid. It keeps one Holiday win, then follows your usual order. Loot team and Coin Farm are unavailable for Holiday with this option on.",
             "Curse City now uses Default (7/7) for all seven rooms, both card picks and Fight Boss. Old paths stay saved and hidden in seven-room raids. Holiday keeps its own paths.",
             "If Auto Raid needs a solo clear in Holiday or Curse City, the macro plays the tier, clicks Return after a win and tries Auto Raid again on that tier."],
         71: ["Fire Clan works on the new raid layout (7 rooms, cards, Fight Boss): path Default (7/7).",
             "Fire Clan: Small chest with your Loot team works in the new boss room. The macro walks to the small chest and presses E only when the game's prompt says Chest, never on the Big Chest.",
             "Teams 1 to 10 can be picked everywhere: Loot team, Main team, Tower teams and the team swap.",
             "Hotkeys: F6 is now Auto gem farm (Desert Race) and End is Gem farm here. They switched places.",
             "The gem farm is set to Desert Race - Boss camps once for everyone. Ant Invasion can still be picked on the Gem Farm page.",
             "A team that may not enter a raid (No Vanguards): the team swap now also works with the game's Auto Raid.",
             "Fixed: the wrong tier was sometimes picked in the raid menu.",
             "Fixed: after a team swap the macro kept clicking Auto Raid while the game said \"Leave your party first\".",
             "Fixed: teams 6 to 10 were missed in the Teams list.",
             "Fixed: Fire Clan and Ant Hive path parts could start too early.",
             "Fixed: Queue raid steps with \"N raids\" and the game's Auto Raid.",
             "Ant Hive, Marines and Fire Clan show one path: Default (7/7).",
             "The Holiday Raid is not updated for the new game version yet."],
         70: ["Updated for the game's Update 2 (Desert Race).",
             "Marines and Ant Hive: new paths for the new raid layout (7 rooms, cards, Fight Boss). Fire Clan and Curse City come when they are back in the rotation.",
             "New switch on Raids & Paths: Auto Raid (the game's). With F4 or the Queue, the macro starts the game's Auto Raid on your tier. If that tier isn't cleared solo yet, the macro clears it once first (3 losses in a row: one tier lower).",
             "Auto raid (F4) gets to the raids again on the new map: Travel > Champion City > Raids.",
             "New gem farm: Desert Race - Boss camps. It is the farm from now on; Ant Invasion can still be picked on the Gem Farm page.",
             "Team switches (Loot team, team swap) work with the new Teams window.",
             "Raids now go by the daily Small Chests (60 a day) instead of the old 15 wins an hour. For now every raid stops at 1 Small Chest left.",
             "Queue: the steps you can add are Geto, Tower, Raid (N raids, or until 1 Small Chest is left) and Gem farm minutes. \"Raid at xx:00\" and \"Gem until xx:00\" are gone from the list; steps you saved keep working.",
             "A raid that has no new path yet is not gone into: the next raid on your priority list that has one is played, or the gem farm.",
             "The Holiday Raid is not updated for the new game version yet.",
             "After a raid, the macro no longer clicks where the old Results button was."],
         69: ["Elemental Tower: when the rewards window doesn't open by itself after a run, the macro now opens it with the Results button, then claims and returns."],
         68: ["Slow PC? Try the new Fastest reader in Customize > Screen reader. In the middle of a fight the macro knows the screen by pictures and reads far less text, so the game gets more of your PC.",
              "Holiday Raid now recognizes more small chest colours so it can switch to your Loot team.",
              "For best results, turn off Automatic in Roblox graphics settings and set graphics quality to 1."],
         67: ["Choose Anime or Anime Clean in Customize. Classic stays on by default.",
             "Recorded paths hold up better on slow or busy PCs: a key that goes out late is still held for its full time.",
             "Heal wait is gone. The macro always goes into the boss right away."],
         66: [
    "Holiday Raid: picking a tier on the Discord panel now works while the Holiday Raid is running. The macro finishes the raid it is in, clicks Return, and goes back in on the new tier, like it does for the other raids.",
], 65: [
    "Team switching: when a click on a team's row doesn't take, the next try clicks a little higher in the row. On some PCs the click landed on the row's lower edge and the game ignored it, so the Main team didn't go back on.",
], 64: [
    "New tab: Elemental Tower (under Cards). The macro plays your 3 daily runs by itself: Champion City, the Tower sign, the portal, your team, Start, W and auto attack, then Forfeit at the floor you set (41 by default: the rewards go up every 10 floors), Claim, Return, and the next team. Pick up to 3 of your 5 teams in the order you want; only those are used, and a team whose champions are tired today is skipped. After the last run the team you pick goes on (your Main team by default), and it goes back to what it was doing.",
    "Elemental Tower: switch on \"Play it whenever its claims are left\" and Auto raid (F4) and the Queue (F5) go there when you start and right after the refill (08:00 UTC, with the Holiday Raid's wins). A raid or a Geto walk is finished first; from the gem farm it goes right away. You pick which goes first when the Holiday Raid has wins too. There is also a Queue step \"Elemental Tower\" and a button \"Run Elemental Tower now\" on its tab.",
    "Holiday Raid, Small chest with the Loot team: when the game's E bubble (\"Chest / Open\") covered the small chest one step from it, the macro lost sight of the chests and skipped the Loot team. Now it reads the bubble: on the small chest it puts your Loot team on and opens it; it never presses E when the bubble is the Big Chest's.",
    "Team switching (Loot team and Main team): it now waits until the Teams window has stopped moving, finds the team's row by its number, and tries again with a fresh look when a click doesn't take. Before, switching back to the Main team could fail on some PCs.",
    "The macro now notices when Windows won't let it see the screen (PC locked, screen off or asleep): the log says so once instead of every second, Discord gets one message after a minute, and it carries on by itself when the screen is back.",
], 63: [
    "Fire Clan: Both chests and Small chest now work there with the Loot team. Once the boss is dead the macro looks from above, finds the chests and walks to them: between the two with Both chests, to the small one with Small chest. Then it switches to your Loot team, opens, and puts your Main team back on before Retry. To open the big chest there, pick Both chests and tick Fire Clan under \"Open the big chest in\" (Raids & Paths > Chests): it starts unticked, so no raid key is used there before you say so. Small chest without a Loot team goes straight to the results, as before.",
    "Holiday Raid boss: most of the boss part's last W now comes once the boss is down. Walking that far while he was up put the character under him, and his body pulled the camera in on the character, so the Blizzard's crystals couldn't be seen (once for 3 minutes).",
    "Holiday Raid, the boss's Blizzard is faster: the macro now finds the crystals by how they look, wherever they stand, and tells ATTACK and RETREAT by their shape instead of reading them. Before, it could miss a word that was right under the mouse. The next crystal is clicked right after one breaks, and it stops looking as soon as none is left (it could go on for half a minute after the win). It still never clicks a crystal your team is already on. When the top crystal is cut off by the edge of the window, the macro presses W for a moment so it can be clicked, and walks that much less after the boss.",
    "F7 inside a Holiday Raid you joined yourself: the macro now reads the top bar (the Holiday Raid counts areas x/9) and plays its path, also when it didn't see the raid start. Press F7 right after you spawn: further in, the path can't be played from there, and the macro says so and stays off.",
    "Gem farm: two gem steps in a row (still standing at the boss, no trip) used your F6 farm (for example Farm sway) instead of standing at the Ant Invasion boss, and the \"Macro stuck?\" message came after 10 minutes though gems were coming in. Fixed.",
    "Holiday Raid: on PCs where the top bar is read as text, a team that kills fast made the macro miss part 3's moment and leave the raid (\"part 3's moment has passed\"). The enemy count is now told while it counts down fast.",
    "Gem count: a wrong reading of the gem number (like 117,498 for 17,498: the gem icon in front read as a 1, or the number of the currency next to the gems) could start the gem farm's own count, and the log and the webhook's \"gems this round\" showed numbers like \"+15,472 in 0m\". Now the 1 is left out, and the farm's count only starts from a number that fits your gem total.",
    "Geto during the gem farm: the macro now times its trip from the farm to him (travel + walk, about 30 s) and leaves the farm that long + 10 s before he is back, so it gets there about 10 s before he spawns (it always left 45 s before, and could get there 15 s early or late). The log says it after each trip: \"the trip took 30s: it leaves the farm 40s before he is back\". When his chest can't be reached, it waits for the rewards up to 2 min 10 s after he died (it was 3 min), then goes back to the gem farm.",
    "Geto: the setting \"wait for him if he's back within ... seconds\" (Queue page) is gone. Once the macro knows his timer, it goes to him just before he is back, from a Geto step in the Queue too: before, it could get there over a minute early, leave again (\"not waiting\") and come straight back. When it doesn't know his timer yet (the first trip), the log says \"going to Geto to check if he's alive and remember his spawn time\", and it waits for him if he is back within a minute.",
    "Geto's rewards window is seen by its look now. Its \"Click to continue\" blinks, and when it wasn't read, the macro walked around the chest for 15 seconds with the rewards already on the screen.",
    "Geto's \"Respawns in\" timer: when only his name could be read, the macro walked to him again, up to 3 times. Now it reads the timer once more, enlarged, and goes to the gem farm while he is respawning. A wrong reading over 5:00 (like 8:56 for 4:56) isn't believed any more.",
    "Holiday Raid chests: if you ever turned on \"Save reference pictures\", the macro also kept about 13 pictures of every chest step (5 MB a raid). It doesn't any more. You can delete the folders that start with holiday_chests_ in macro\\shots.",
    "Discord panel: the Tier list can show any raid now. At its top are the other raids (\"Show Holiday Raid tiers \u203a\"): picking one switches the list to that raid, and nothing else changes. Then pick its tier as before. Below them it shows 21 tiers around the tier that is set (Tier 15: Tiers 5 to 25). When the macro goes into a raid, the list shows the raid it is playing again.",
], 62: [
    "Raids & Paths: with the Holiday Raid picked there is a new choice under it, \"After its 25 wins\": Continue with raids (the first raid on your priority list, 15 wins, then gems), or Farm gems. Continue with raids is the default: before, Auto raid (F4) only farmed gems until the next day. When the Holiday Raid's wins refill, it finishes the raid that is running and goes back to it. Your own queue (F5) still skips the Holiday Raid step until the refill.",
], 61: [
    "Holiday Raid, Default path: the walk into area 4 is now two parts. Part 5 walks 3.3 s when area 3 is cleared, and your team fights from there. The new part 6 walks the last 2.3 s when 5 enemies are left in area 4. The walk is as long as before (5.623 s), only cut in two. The parts after it are the same and count one higher (the climb after the cards is part 7 now), so Default has 11 parts. Default (2), Default (3) and paths of your own are unchanged.",
], 60: [
    "Discord panel: a new list, Tier. It changes the tier of the raid the macro is playing; when it isn't in a raid, the tier of the raid picked on Raids & Paths. It is the same setting as that raid's tier on Raids & Paths. While Auto raid or a queue is in that raid, the raid that is running is finished, then the macro clicks Return and goes in again on the new tier. Otherwise the new tier is used the next time the macro goes into that raid. The panel also shows the tier now.",
    "Keys used are counted now. Until now the Discord raid update said \"0 used\" however many keys the big chest took, when the Loot team was on: the macro never got a look at the big chest's window before it was closed. Now a used key is also counted from the words \"Key used\" on the results window, which only stand there when the big chest took a key. The Holiday Raid's big chest is counted too. A line in the log says it: \"Big chest opened with a raid key\".",
    "Marines, Small chest with a Loot team: now works. Once the boss is dead the macro takes a few steps to the small chest, puts your Loot team on, opens the small chest with a single E, puts your Main team back on, and clicks Retry. Only on the built-in path: after a boss part you recorded yourself it stays as before. Both chests in Marines is unchanged.",
], 59: [
    "Every raid with a Loot team: on a slow PC the Inventory window (the one a team switch opens) could stay open after your Main team was put back. The macro didn't recognise the raid under it and clicked the Results button's place over and over (\"Small chest: opening the Results window to Retry\", for hours). When no raid screen is seen for 20 seconds and the Inventory's red X is on the screen, the macro now closes it with that X and carries on.",
], 58: [
    "Holiday Raid, Small chest with a Loot team: after the small chest was opened the macro stood there (\"waiting for the results window\", up to 4 minutes). The game doesn't open the results window by itself then: it shows the bar at the top (RAID COMPLETED, Your Big Chest is waiting, Return / Retry / Next Tier). The macro took that bar for the results window and never clicked the Results button. It now knows the bar, clicks Results at once, puts your Main team back on, and retries. Both chests was not affected.",
], 57: [
    "Holiday Raid, Record: K is new. L ends a part, as before. K ends a part too and says the cards come next. After L the next part is set to start when the skull is at 0; after K the cards are picked first, and the next part starts as the next area shows. K at the very end means the walk ends there (the cards, Fight Boss and the boss part follow), and parts left over after it are taken out. A walk recorded with L and K needs no setting by hand, except a part that should start before the skull is at 0 (set that under \"This part starts\").",
    "Holiday Raid, your own paths: where the first cards are picked is now kept with the path and shown under Parts (\"First cards are picked after part ...\"). You can move it there. A wrong area on a part no longer moves the cards. Paths made in V56 work as before.",
    "Holiday Raid, Import of a recording file (.txt): K works there too, and the macro now fills the parts in and sets when each one starts.",
], 56: [
    "Holiday Raid, paths of your own (new): on Raids & Paths, with the Holiday Raid picked, New (copy) makes your own copy of Default, Default (2) or Default (3), and the macro plays it. Under Parts you can change every key press (move it, hold it longer or shorter, add one, delete one) and the moment each part starts (the area, and the number its skull has to be down to). Rename, Delete, Share path and Import work as for the other raids. The three built-in paths can't be changed, and the boss part is Default's in every path: it stays locked.",
    "Holiday Raid, Record (new): in a path of your own, press Record under Parts, play the raid yourself, and press L where a part ends. The next part starts with your next key. One recording fills the parts from the one that is shown on; a part that was there keeps the moment it starts. Recorded: W A S D, Q, Space and the Left / Right arrows. L only marks the end of a part and is not played.",
    "Holiday Raid, Import path or recording: an InformaalTask recording (.txt) of a Holiday Raid walk, with L pressed where each part ends, is cut into parts at the L presses and goes into your own path.",
    "Coin Farm: its line in the log (\"Coin Farm: on ...\") came when the Holiday Raid path was changed instead of when the switch was flipped. The switch itself always worked.",
], 55: [
    "Holiday Raid, Default path: V53's longer walk before the first card was a little too much. It is 0.1 second shorter again (and the first W of the climb after the card 0.1 second longer). Default (2) and Default (3) are unchanged.",
], 54: [
    "Holiday Raid with a Loot team, the last win of the day: the macro left with Return while the Loot team was still on, and the raids after it were played with the Loot team. With no wins left the Retry button is grey and locked, and the macro did not take that window for the results window. It does now: your Main team goes back on first, then Return, within seconds.",
    "Every raid: wherever the macro leaves a results screen with Return, it now checks first whether the Loot team is still on, and puts your Main team back on if it is.",
    "Holiday Raid, slow Retry after the chests (\"waits 111 seconds\", and before V51 \"the results window didn't come within 90s\"): on some PCs the word Return on the results window isn't read, and the macro waited for it. It now also knows the Return button by its picture, and goes on after 3 seconds when the window is plainly up.",
    "Holiday Raid, leaving a stuck raid with Forfeit: on some PCs the word Forfeit on the left wasn't read, the log said \"can't tell what this screen is ... Nothing was clicked\", and the macro stood in the raid. The left buttons are now read a second time by the Standard reader before it gives up.",
], 53: [
    "Holiday Raid, Default path: the walk before the first card is another 0.2 second longer, and the first W of the climb after the card is 0.2 second shorter. On some PCs enemies still stayed out of reach before the first card. Default (2) and Default (3) are unchanged.",
], 52: [
    "Holiday Raid, Default path: the walk before the first card is another 0.1 second longer, and the first W of the climb after the card is 0.1 second shorter. On some PCs a few enemies stayed one step out of reach before the first card (the raid then waited, and left with Forfeit after 3 minutes). Default (2) and Default (3) are unchanged.",
], 51: [
    "Holiday Raid: two new built-in paths, Default (2) and Default (3). Pick one on Raids & Paths, in the Path card at the top right, while the Holiday Raid is picked. Default stays the one that is picked until you change it. Coin Farm plays the path you picked too, and still leaves before the boss.",
    "Holiday Raid, Small chest with a Loot team: once the boss is dead the macro now walks to the small chest (not to the middle between the two), puts your Loot team on, opens only the small chest (one E at a time, so the big chest and your keys are never touched), puts your Main team back on, and clicks Retry. With no Loot team set, Small chest goes straight to the results, as before.",
    "Ant Hive: a new boss part that ends right at the chests. With it, Small chest with a Loot team now works in Ant Hive too (the Loot team opens the small chest with a single E). Both chests plays the same boss part and opens both. Your own recorded boss part is never replaced.",
    "Curse City, Small chest: a new boss part that ends right in front of the small chest, so the Loot team opens it from there. It takes the place of the few steps V50 took after the boss. Only with Small chest picked, and only on the built-in path: your own recorded boss part is never replaced.",
    "Holiday Raid, the results after the chests: the macro waited 90 seconds for the results window and then stopped (\"the results window didn't come within 90s after the chests\"). It is quicker and more patient now: it asks for the results itself 5 seconds after the last chest window, clicks away an Items Obtained window that stays up, and waits up to 4 minutes before it gives up.",
    "Holiday Raid started by yourself (F4 with it picked, or F7 inside it): when its wins are used up, or a run goes wrong, the macro no longer switches off and stands there. It goes on like Auto raid does: the gem farm, and the Holiday Raid again once its wins are back. Coin Farm is the exception: it stops, as before.",
    "Holiday Raid, \"lost 3 times: not again today\": pressing F4 yourself now clears that, so a lower tier you picked is tried right away. Before, you had to close and reopen the macro.",
    "Holiday Raid, Default path: a small timing change in parts 5 and 6, for an enemy that could be left behind there.",
    "Every raid, Retry: when the Results window did not open, the macro could click the same wrong place for minutes (\"Retry did not take: clicking it again\", the clicks landing on your units), mostly with the Fast reader. It now always clicks the Results button first, clicks the yellow Retry on the top banner at its real place when it has to, and after three tries that do not take it opens the Results window again.",
    "Raids & Paths, Loot team: the text now says where Small chest uses it: Curse City, Ant Hive and the Holiday Raid.",
], 50: [
    "Curse City, Small chest with a Loot team: once the boss is dead the macro now takes a few steps to the small chest, puts your Loot team on, opens the small chest with E (one press at a time, so the big chest and your keys are never touched), puts your Main team back on, and clicks Retry. With the Loot team off, Small chest is as it was: straight to the results. The other raids follow when their steps to the small chest are recorded. The Loot team rows show with Small chest again.",
    "Holiday Raid, Coin Farm (new switch on Raids & Paths, off unless you switch it on): the macro plays the Holiday Raid up to its boss stage, leaves with Forfeit, and goes in again. The boss is never killed, so no win is used, and it goes on until you stop it. It only works when you start it yourself: F4 with the Holiday Raid picked, or F7 right after you spawn in a Holiday Raid. A queue and Holiday Raid first play the Holiday Raid the normal way.",
    "Queue: a raid step with the Holiday Raid picked now plays it, until its wins are used. While no wins are left the step is skipped, and the queue goes on with its next step.",
    "Raids & Paths: the setting \"After the switch, turn auto ability off for slot\" is gone. The game keeps a champion's auto ability off by itself now.",
    "Holiday Raid, the way in: on some PCs the macro clicked between Upgrades and Leaderboards on the travel map and landed at the Leaderboards (then: \"the Holiday Raid window never opened\"). The two labels touch there and were read as one word. The macro now takes the place of the word Upgrades itself and checks it against the Tower and Summon icons above it.",
    "Holiday Raid, stuck after part 1 (\"still waiting for part 2 ... area not told\"): on a few PCs the top bar's area counter couldn't be told, so no part after the first one ever started. On such a PC the macro now reads the bar another way (a little slower). If your Holiday Raid still stops after part 1, send your log in the Discord server.",
    "Holiday Raid, Fight Boss: after the second card the macro sometimes took over ten seconds to click Fight Boss (it waited until the button's words could be read). It now finds the button by its green and clicks it the moment it shows.",
    "Auto attack check: with an event's box and a potions box at the bottom right, the event's box lies over the lower half of the Auto button and the macro said \"can't see the Auto button\". It now tells the button by its upper half as well.",
    "Cards: Deadeye is on the list.",
    "Dashboard: the Gem farm here card is gone. Its key (F6) and the Gem Farm page work as before.",
], 49: [
    'Windows scaling above 100% (125% or 150%, usual on laptops and 4K screens): V48, out for an hour, set the Roblox window to 1280x720 in a new way on those PCs. That was a mistake: Roblox then didn\'t take the macro\'s clicks properly, and cards weren\'t picked. It is taken out, and a window it left that way is put right when you start the macro. On those PCs the Roblox window is 1280x750 or 1280x900 again, as before, and some clicks can miss (the team switch, the Travel menu, the Holiday Raid). The fix is on your PC: Settings > System > Display > Scale: 100%. If the Scale box is greyed out, click "Turn off custom scaling and sign out" there first. Then close Roblox and the macro and open both again. On a PC with Scale at 100% nothing changed.',
    "Small chest, keys: the game no longer shows the small chest's rewards on the results window. They now show in an Items Obtained window for about a second after Retry (or Return), so a key you got there was no longer counted. The macro now watches for that window after every raid won on Small chest. When a key is among its items, the key is counted and a picture of that window goes to your Discord webhook (\"Key dropped\"). Without a key nothing is sent; the log names the items. This was built without a picture of a key in that window: if you get a key and no post comes, send your log in the Discord server.",
    "Geto: when the fight starts, his health bar comes up empty (0/48,513) and fills a moment later. V48 could take that empty bar for a dead Geto and go for his chest while he was still alive. Now an empty bar as it comes up is the start of the fight, and he only counts as dead once his bar has shown health and then gone. A red bar (BROKEN!) is not the end of the fight either.",
    "Raids & Paths, Chests: the Loot team and Main team rows now only show with Both chests picked. Raids only use the Loot team with Both chests. Geto still uses the Loot team you set, also with Small chest picked.",
    "Every raid: the button before the boss stage now says Fight Boss instead of Next Stage (the game changed it). When the macro's quick click after the card came a moment too early, it then waited for the words Next Stage, which never came, and it stood in front of the button until the raid was lost. Now Fight Boss is read as the same button. And when its words can't be read at all, the macro clicks the green button by its colour.",
    "Geto: auto attack now goes on 2 seconds after the walk's last dash, when your character stands still (it used to go on during that dash). A team that kills him in a second had him dead before the macro looked: it thought it stood at the wrong place, left his chest and walked there again. From the moment auto attack goes on, the macro now watches his health bar ten times a second, so it sees him die, puts the Loot team on before his chest is opened, and claims the rewards. And when the rewards are already on the screen, it no longer opens Champions over them (that closed the rewards).",
    'Holiday Raid, auto attack: the macro told whether auto attack was on by how blue it is around the Auto button. In the Holiday Raid the ice behind the button is blue, so it often got that wrong: at the start of the raid after Retry it pressed T and switched auto attack OFF. Now it looks at the button itself (its sword and its disc). And after Retry it never presses T without seeing the button.',
    'Holiday Raid, F7 inside a Holiday Raid: when you start a Holiday Raid yourself and press F7 right after you spawn (before you move), the macro now plays it from its start, Retry after Retry, until no wins are left. F7 or F4 stops it. Before, F7 stayed off there and you had to use F4 or a queue.',
    "Holiday Raid, the boss's Blizzard: the crystals don't stand at the same places every time. V47 went to three fixed places first, so it missed them. Now the macro finds the crystals by their dark blue colour, wherever they stand, puts the mouse on each one, and clicks one that says ATTACK. When that one is broken it clicks the next, until none is left. A crystal that says RETREAT is left alone, and the boss is never clicked.",
    "Blizzard, crystals behind the HUD: a crystal can stand behind your champion slots or behind the top bar, where the mouse can't reach it. While it looks for the crystals the macro now presses F1 (the game's key that hides the HUD) and presses F1 again right after. So during a Blizzard the HUD goes away and comes back every few seconds: that is meant. The macro looks at the screen to make sure the HUD is back, also when you stop it in that moment. If F1 is one of your macro hotkeys, or F1 does nothing in your game, it goes on without it. If the HUD ever stays hidden, press F1.",
    'Holiday Raid, the boss part: the last W is held 0.2 seconds longer, so the top crystal is on the screen.',
    "The Blizzard part was built from two recordings of real Blizzards. If it doesn't break the crystals for you, send your log in the Discord server.",
], 48: [
    "Every raid: the button before the boss stage now says Fight Boss instead of Next Stage (the game changed it). When the macro's quick click after the card came a moment too early, it then waited for the words Next Stage, which never came, and it stood in front of the button until the raid was lost. Now Fight Boss is read as the same button. And when its words can't be read at all, the macro clicks the green button by its colour.",
    "Geto: auto attack now goes on 2 seconds after the walk's last dash, when your character stands still (it used to go on during that dash). A team that kills him in a second had him dead before the macro looked: it thought it stood at the wrong place, left his chest and walked there again. From the moment auto attack goes on, the macro now watches his health bar ten times a second, so it sees him die, puts the Loot team on before his chest is opened, and claims the rewards. And when the rewards are already on the screen, it no longer opens Champions over them (that closed the rewards).",
    'Holiday Raid, auto attack: the macro told whether auto attack was on by how blue it is around the Auto button. In the Holiday Raid the ice behind the button is blue, so it often got that wrong: at the start of the raid after Retry it pressed T and switched auto attack OFF. Now it looks at the button itself (its sword and its disc). And after Retry it never presses T without seeing the button.',
    'Holiday Raid, F7 inside a Holiday Raid: when you start a Holiday Raid yourself and press F7 right after you spawn (before you move), the macro now plays it from its start, Retry after Retry, until no wins are left. F7 or F4 stops it. Before, F7 stayed off there and you had to use F4 or a queue.',
    "Windows scaling above 100% (125% or 150%, usual on laptops and 4K screens): Roblox didn't let its window be 1280x720 there (it stopped at 1280x750 or 1280x900), so clicks at fixed places missed: the team switch, the Travel menu, the Holiday Raid. The macro now sets the size a second way. If Roblox still doesn't take it, the log and the Health card tell you what to do: Scale 100% in Settings > System > Display, then close Roblox and the macro and open both again.",
    "Holiday Raid, the boss's Blizzard: the crystals don't stand at the same places every time. V47 went to three fixed places first, so it missed them. Now the macro finds the crystals by their dark blue colour, wherever they stand, puts the mouse on each one, and clicks one that says ATTACK. When that one is broken it clicks the next, until none is left. A crystal that says RETREAT is left alone, and the boss is never clicked.",
    "Blizzard, crystals behind the HUD: a crystal can stand behind your champion slots or behind the top bar, where the mouse can't reach it. While it looks for the crystals the macro now presses F1 (the game's key that hides the HUD) and presses F1 again right after. So during a Blizzard the HUD goes away and comes back every few seconds: that is meant. The macro looks at the screen to make sure the HUD is back, also when you stop it in that moment. If F1 is one of your macro hotkeys, or F1 does nothing in your game, it goes on without it. If the HUD ever stays hidden, press F1.",
    'Holiday Raid, the boss part: the last W is held 0.2 seconds longer, so the top crystal is on the screen.',
    "The Blizzard part was built from two recordings of real Blizzards. If it doesn't break the crystals for you, send your log in the Discord server.",
], 47: [
    "Loot team: on some accounts the macro opened Champions > Teams, picked no team, closed the window again, and after the raid tried three times to put the Main team back. It looked for the Teams window's title in one small spot. Now it looks in a much larger part of the window, and when the title can't be read it knows the window by its red X. The click on the Champions button now lands on the button's picture (after the boss the game shows other buttons there, and the click could land on the edge). And when the Loot team couldn't be put on, there is nothing to put back: it goes straight to Retry.",
    "Holiday Raid, the boss's Blizzard, built again from a recording of the real thing. V46 went over the whole arena first (half a minute) and clicked afterwards, and on a member's PC it read almost nothing under the mouse. Now the macro starts as soon as the boss's bar says BLIZZARD, goes straight to the three places the crystals stand at, gives the game a moment to show ATTACK or RETREAT, and clicks a crystal that says ATTACK. When that one is broken it clicks the next, until none is left. The boss is never clicked. This part is still new: if it doesn't break the crystals for you, send your log in the Discord server.",
    'Holiday Raid, part 10: W+D for one second at its end, before the card.',
], 46: [
    "New raid: the Holiday Raid. Pick it on Raids & Paths (it has its own tier) and press F4. The macro walks to its gate in Champion City, plays the whole raid (both cards from your Cards list, Fight Boss, the boss) and clicks Retry until its 25 wins of the day are used. A lost raid is retried. With no wins left it clicks Return and stops. Its path is built in and can't be edited yet.",
    "Holiday Raid first, a new switch on Raids & Paths (off unless you turn it on). With Auto raid (F4), the Queue and the presets: whenever the Holiday Raid has wins, the macro finishes the raid it is in, clicks Return, plays the Holiday Raid until none are left, and then goes on with what it was doing. A gem farm step is left for it too. Started with F7 inside a raid, it looks when the hour's 15 wins are used. The switch shows when the wins refill, in your PC's time.",
    'Chests, new: you pick the raids whose big chest is opened. Under Both chests there is a row of boxes: Curse City, Marines, Ant Hive, Holiday Raid. Untick a raid and the macro does there what Small chest does, so no raid key is spent in it. Example: tick only Holiday Raid to keep your keys for it. All four start ticked, so nothing changes until you untick one.',
    'Loot team, new in the Chests box (off unless you pick a team). It is for teams with extra-loot traits: once the boss is dead the macro opens Champions > Teams, puts your Loot team on, opens the chests, and puts your Main team back on before Retry. It does this in the raids where the big chest is opened, in the Holiday Raid and at Geto.',
    "F7 in a raid you started yourself now plays that raid. The macro used to walk the path of the raid picked on Raids & Paths, so a Fire Clan raid started by hand could get Curse City's path. While the macro is open and off, it now reads the raid's name on the banner a raid starts with and remembers it for two minutes.",
    '"No Vanguards": after you change your team, the raid is tried again. The macro remembered that a raid had kept your team out and skipped it while its card still showed the rule, also after you had taken the Vanguard out. Every new start (F4, the Queue, a preset) now forgets that and tries each raid once more.',
    'The question about the English reading pack has to be answered before F7 or F4 start anything. A PC without the pack reads the screen several times slower, and the macro used to start anyway while the question was still on the page.',
    "Holiday Raid, two helpers. Stuck: when nothing changes on the top bar for 3 minutes, the macro clicks Forfeit, confirms it, and walks in again (three times in a row at most). Blizzard: in a long fight the boss casts Blizzard, and his Blizzard Crystals have to be broken before he can be hurt again, but the units stay on the boss. When the crystals aren't being broken for 8 seconds, the macro moves the mouse over the arena, reads ATTACK or RETREAT under it, and clicks a crystal only when none of them says RETREAT. When that one is broken it clicks the next, until they are gone. This part is brand new and was built from a video, without a test run of its own.",
    "Discord: raid messages count Holiday Raid runs, and a new line shows the Holiday Raid's wins left today (\U0001f36c 12/25).",
    'The Holiday Raid, the Loot team and the chest boxes are new. If one of them does something odd, send your log in the Discord server.',
], 45: [
    "The Ant Invasion gem farm could stand in the wrong place for hours. When the game is updated it moves you to a new server without the \"Disconnected\" box: you wake up in a town, and the macro kept \"farming\" there and counted the few gems that still come in by themselves. Now the farm watches its own gems: when they come in far slower than before for 10 minutes, it makes the trip to the boss again and tells you in Discord. It needs about 15 minutes at the boss first, to know what is usual. If the gems stay slow after two trips back, it takes that as the normal rate.",
    "Reset Character (the Discord panel) could say \"can't tell what this screen is\" out in a town, with the Travel button right there: the Fast reader hadn't read the word Travel. It now looks for the Travel button the way the trips do, with the Standard reader as its backup.",
    "Gem farm messages in Discord: with \"Every ... raids\" picked there are no raids to count during a gem farm, so nothing was posted. The gem farm now posts every 30 minutes by itself, with its screenshot. With \"Every ... minutes\" picked it is your number, as before. Raid messages are unchanged.",
    "The preset \"1 Raid and Geto\" is now \"2 Raid and Geto\": two raids, then Geto, again and again (Queue page and the Discord panel). A queue you built yourself stays as it is.",
    "New on the Customize page: Watch only, for a raid the macro doesn't know yet. You play by hand and the macro presses and clicks nothing. It keeps a picture of the game window every second, what it can read in it, and your key presses and clicks in Roblox, and packs it all into zip files in the macro folder (\"watch\"). Nothing is sent anywhere. It is how new raids get added without sending videos.",
], 44: [
    "The chat: the macro now tells that the game's chat is on by its button at the top (the white, filled bubble), not only by reading the chat's words. An open chat covers the Travel button, and when its words couldn't be read the macro didn't close it: the trip found nothing of the Travel menu and could end with \"3 steps in a row did not work\". Now it closes the chat with a click on that lit button before a trip, also when the chat's window has faded away (it still blocks the Travel button then). A top bar with a microphone works too.",
    "New on Raids & Paths, under \"When a raid doesn't allow your team\": auto ability off, slot by slot. The round arrows on a champion's card are green when it uses its ability by itself; the game turns them green again for champions a team switch brings in. Tick the slots (1 to 5) that should have it off: right after the macro's own team switch it right-clicks that champion, clicks the green arrows on its info card (they turn red) and right-clicks it again. Arrows that are red already are left alone, and every step is checked on the screen: before it clicks, the card at the slot's place must show the slot's own number (so for now it needs five champions on the bar; with fewer, nothing is touched). \"Try it now\" next to the boxes does it right away, so you can see it work. Nothing is ticked unless you tick it.",
], 43: [
    "A raid could stand still until \"lost (out of time)\": in the middle of a stage, one look at the screen read the words \"Next Stage\" where no button was. The macro clicked there, took the stage for over, and when it found the same stage again it took it for one joined half-way and waited. Now those words are only believed when the stage's card screen came first; without it they have to stay on the screen (a real button does, a misread is gone at the next look). The log says what was read and where.",
    "The first raid after the macro goes in by itself (Auto raid, the queue) could also stand at the spawn for the whole raid: the raid was noticed a few seconds late, your champions had already cleared area 1, and the macro took \"area 2\" for a stage joined half-way. After its own way in it now plays the recording from the start.",
    "\"Game inside the macro window\" is gone. The game is never put inside the macro's window any more: Roblox stays an ordinary window, so nothing of the macro can get in its way. If you had it on, it is off now and the two windows are on their own.",
    "New on Customize > Window: \"Macro window next to the game\". Off unless you pick a side: the game on the left with the macro to its right, or the other way round. Roblox is moved to a top corner of the screen and the macro's window is put right next to it, when you pick it, each time you start something (F4, F5, F7...) and after each rejoin. Nothing is moved while the macro plays. It needs a screen about 1770 wide (1920x1080 at 100% scaling is fine).",
    "Holiday Theme, for a limited time: a seventh theme on the Customize page, with lights along the top and Snow as its effect. Like every effect, the snow is off unless you turn \"Theme effect\" on. The theme you have now stays as it is.",
    "Dashboard, the Raids box: under \"won\" and \"lost\" it now says how the lost raids were lost (defeated, or out of time).",
    "The top strip of the macro's window (the one with its name and the x) is asked to take the theme's colour. Whether it does depends on your browser and Windows; if it stays as it was, nothing else changes.",
    "New Copy buttons for what the macro keeps hidden: your webhook URL and your bot token (Discord & Webhook), and your private server link (Rejoin). They stay hidden on the page; the macro puts them on your clipboard itself, ready to paste. Keep them private: anyone with them can post in your channel, use your bot or join your server.",
], 42: [
    "\"No Vanguards\": a raid can carry a rule, written under its name in the raid menu. With a Vanguard champion in your team, Start does nothing there. The macro didn't notice: it wrote \"started, loading\", waited 90 seconds and walked the whole way in again, three times. Now it reads the game's \"No Vanguards\" banner right after Start (and the red \"No Vanguards\" under your name in the party panel a few seconds later, in case the banner was missed) and goes into the next raid on your raid priority list at once: E opens the raid menu again from where it stands.",
    "Team swap, a new choice on Raids & Paths (\"When a raid doesn't allow your team\"): play the next raid on the list (as it comes), or switch to one of your teams 1 to 5 and start the same raid again. The macro does it the way you would: Champions, Teams, the team's row, close the Inventory. The team stays on afterwards. If that team isn't allowed either, or it is the team that was on already, the next raid on the list is played.",
    "A raid that kept your team out, with nothing left to try, isn't clicked through again while its card in the raid menu still says \"No Vanguards\": the macro goes straight to the next raid. When the rule is gone from the menu, the raid is played again. Discord gets one message when it happens (what kept the team out, and what is played instead), not one every hour.",
    "Gems: the gem number in the bottom bar is found by the blue gem icon in front of it. It used to be \"the number right of the coins\", so with a bar that doesn't show the coins (the game lets you choose what the bar shows), or with fewer than 1,000,000 coins, it was never found: no gems line in the Discord messages, an empty Gems tile. The old way is still used when the icon can't be seen.",
    "Session time in the Discord messages counts while anything runs: raids, Geto, a gem farm, the queue, a trip. It used to count only while the raid macro was on, so a queue of Geto and gem farm said \"Session: 0m 00s\" after hours.",
    "A new first-time guide: six short screens, in English or Portuguese (only the guide; the macro's pages stay in English). It starts with the three game settings most problems come from, on a picture of the game's Settings window: Interface, UI style Normal, Auto sprint ON. Then the game in English, Roblox in a window and Windows' scale with the macro's own checks, the keys, your first run, and what to do when something goes wrong. The Discord webhook step is no longer part of it (it has its own page). \"Show the first-time setup again\" on the Guide page opens it.",
    "The old line \"make the window as big as you can (1920x1080 works best)\" is gone from the first-time guide and from the Guide page: the macro sets the window's size itself. The Guide page's Auto raid line no longer says \"a Curse City raid\": it is the raid picked on Raids & Paths.",
], 41: [
    "Marines on the Fast reader: the top bar is told by its shapes now, as in the other raids. V40 had the Standard reader read it on every look there, which is the slow way (on a slow PC, seconds each time). The Standard reader is only a net now: it reads the area counter when the Fast reader couldn't tell it for a whole second while the macro waits for an area to open. In testing that never happened.",
    "Fast reader, all raids: an 8 or a 9 on the skull (enemies left) is told now. Before, the macro took those two numbers as \"not read\".",
    "Fast reader, all raids: the area counter is told when its first number touches the slash (\"2/4\", \"2/3\" drawn tight). It used to come out as \"not read\" there, for seconds at a time in Marines and on some PCs in every raid.",
    "PCs that draw the game's text a little differently (a member's 24 pictures): V40 handed the whole top bar back to the Standard reader there, which is slow on exactly those PCs. The Fast reader's shapes now fit them too: the boss bar is known, a 6 on the skull is told, and the stage's number is told from the end of the title alone, where Stage 1, 2 and 3 really differ. Only a PC that fits worse than his still gets the Standard reader for the bar.",
    "Retry can never land on Next Tier. When the yellow Retry is found neither by its word nor by its colour, the macro clicks one fixed place as a last resort; in a won raid's window that place was the green Next Tier button. It is now a place that is on Retry in both windows (after a win and after a loss).",
    "Slow PCs on the Fast reader: no Standard backup look while the stage the macro asked for is loading (after Next Stage, after Retry). On a slow PC the loading takes longer than the backup's 12 seconds, so the Standard reader was called right when the stage began and the stage's first keys waited for it (16 to 40 seconds in members' logs).",
    "Geto: his health bar is known by its look when its name and numbers can't be read. On two members' PCs the macro wrote \"no health bar yet\" on every visit and gave up while it was still fighting him. Read as text first, as always; when that gives nothing, the bar's colours tell whether he is there and how much health he has left.",
    "Game interface with icons only (the buttons without their names): the macro reads those names to find Travel, Auto and the Boss marker, so trips, the gem farm and rejoin don't work with that interface. The macro now notices it (the Travel button's planet is there, no name under it) and says so on the Health card and in the log: switch the game's interface back to the normal one.",
    "Updates: when Windows wouldn't let the macro save its new files (\"version 40 couldn't be installed (PermissionError)\"), the update was given up at once. Something else on the PC was holding a file for a moment. The updater now tries again for a few seconds, and if it still can't, the message says what clears it: close the macro, restart your PC, open the macro again.",
    "Quick trips (the remembered Travel click): the macro waits until the buttons on the left stand still before it clicks. After a landing they slide in from the side for a fraction of a second, and the Summon button passes the place where Travel ends up. It costs 0.06 seconds a trip.",
    "Closing the Travel menu: the click on its red X lay just beside the X (measured on three pictures of the menu), so a menu the macro wanted closed could stay open. It is on the X now. The macro only closes that menu itself when a trip can't be made, which is rare.",
    "\"What's new\" shows this version's notes only. A folder that had missed a few versions used to get all of them in one long list.",
], 22: [
    "A whole new window: dashboard, pages on the left, search (Ctrl+F), themes in Customize. Every change saves by itself.",
    "Pause: stops on the spot and carries on from exactly there.",
    "Paths: make your own copy of a path, record a part, test it, edit it on a timeline, share it as a code.",
    "Gem farm here (F6): Sway or Camp points, your own 2 to 6 camps anywhere on the screen, in named sets. Saved 3 camps / rooftop spots became a set by themselves.",
    "Every key can be changed on the Hotkeys page.",
    "Send log: one button makes a file with only the log, private things taken out.",
    "Camp points find the camps by their health bars, the yellow outline and the ATTACK / RETREAT word, for any number of camps.",
    "Free recorder (Hotkeys page): record your own movement anywhere and save it as a file.",
    "Recordings keep camera moves too: press a Test key (look from above, pan left / right / down) while you record and it is played back with the keys.",
    "Small chest is the first choice now; with Both chests, running out of raid keys switches to Small chest by itself.",
], 23: [
    "The game's raid limit: 15 wins an hour (\"Wins left\" on the results window). At 0 the macro clicks Return and farms gems until xx:00, then raids again by itself (Raid macro F7 and Auto raid F4); in the queue it goes on to the next step.",
    "New Auto gem farm: Ant Invasion - Boss camps (Travel > Ant Invasion, the Boss marker, W + A for 1 second, auto attack on, and it stands there). Curse City - Street 3 Camps and Cursed Street 30 minutes farm are gone.",
    "Default (New) path: stages 1, 2 and 3 all have the same 3 parts now (the dashes into area 3 are gone: auto attack reaches it from where you stand). Boss unchanged.",
    "Queue: \"Raid at xx:00\" (raids until the hour's 15 wins are used, skipped until the next full hour once they are), \"Gem farm until xx:00\", and gem minutes 0 = non-stop. \"Raid until Geto is back\" and \"Raid N minutes\" are gone from the list.",
    "Queue: a step that can't run right now is skipped, and when nothing can, the gem farm fills the time. A queue of only Raid, only Geto or only Gem works.",
    "An open chat window is closed first (it covers the Travel button). Geto in the queue goes straight to Curse City.",
    "Gem Farm page: \"During the gem farm, go to Geto when he is back\" (for the queue's gem steps). Geto is back after 4 minutes now.",
    "Gems this session: one count for raids, Geto and the gem farm together, read from your gem total, with gems per hour (the GEMS tile, the top card, the webhook and Discord status).",
    "Discord panel: your own bot posts buttons in your channel: Start, Pause / Resume, Stop, Status, Screenshot, Send log (the last 30 minutes), Restart Roblox, and a list to pick what Start runs (Queue, Auto raid, Auto gem farm). Only you can press them. Set it up under Discord & Webhook > Discord commands.",
    "Starting from Discord is possible now (the panel's Start, or !start).",
], 24: [
    "Speed fix: since V22, Windows ran the macro as background work on many PCs, which made reading the screen about 3 times slower (cards, Next Stage and Retry all waited on it). The macro now asks Windows for full speed.",
    "Cards: your champions' name tags are no longer mistaken for cards (a random pick could click one, and nothing happened). The picked card gets 3 clicks, and the macro waits for Next Stage instead of clicking the card again too early.",
    "Wins left: the number is read more carefully (14/15 could be read as 4/15).",
    "Auto attack: on some PCs the macro took a switched-on Auto button for off, pressed T again and so turned it off for the raid. Fixed.",
    "After every raid the log has a \"Speed:\" line: how long a look at the screen takes on your PC.",
    "New raid: Fire Clan. Pick it on Raids & Paths > Auto raid (Curse City or Fire Clan, each with its own tier). It plays Default (Fast), the one path it has, and no chests are opened there: after the boss it goes to Results and Retry. The raid picked there is also the one F7 plays.",
    "Curse City: a new boss path in all three Default paths.",
    "New option: Fast Cards Pick (Raids & Paths > Auto raid). Once a stage's path is played, the macro clicks very fast on the right card's corner and on Next Stage's place, about 15 clicks a second, until the next stage loads. It takes whichever card is there, so the card list isn't used with it. Off unless you tick it.",
    "After the boss with no chest to open (Small chest, Fire Clan): Results is clicked the moment its button shows, Retry and its question are clicked faster. About 7 seconds less between two raids.",
    "Paths renamed: Default (New) is now Default (Fast), Default (Stable) is now Default (Stable) Improved.",
    "Default (Stable) Improved is a new path: part 1 as in Default (Fast), then a new recording: up to a jump, and when area 2 opens the rest in one go. Boss as in Default (Fast).",
    "Auto raid: the tier list is scrolled to the bottom first and then upwards (faster for high tiers). A trip that didn't happen (the game froze after Travel) is tried again, up to 3 times.",
    "After a card pick, Next Stage is clicked the moment it shows.",
    "Rejoin page: the two Account Manager boxes only show while Roblox Account Manager is picked.",
], 25: [
    "Much faster on the way into a raid and to the gem spots. The macro now remembers where the Travel menu's buttons and Select Raid are on your PC: after the first trip it clicks them straight away instead of reading the screen first, and only reads again if a click didn't do its job.",
    "Auto raid: quicker turn to the Raids sign, the warp is noticed the moment it happens, E is pressed several times right after the dash to the gate, and the tier list is scrolled faster.",
    "Dashboard: the tier shows from the start of an Auto raid (it used to show only after the first raid).",
    "Gems: the count starts at 0 whenever you start something (F4, F5, F6, F7) and is back at 0 when you stop, and per hour is worked out from that run only. A misread digit can no longer add tens of thousands (a higher total only counts once the next reading agrees). The total is read every 6 to 10 seconds instead of every 20 to 30.",
    "Both chests: E is tapped from VICTORY on, so the chest opens the moment it appears.",
], 26: [
    "New: Presets on the Queue page. One click sets the steps up for you: Gem farm only, Geto and Gem farm, 1 Raid and Geto, Raids and Gem farm. If you already have steps it asks before replacing them, and you can still change the steps by hand afterwards.",
    "Geto fix: when the macro got to Geto after he was already back, it stood next to him for 5.5 minutes and left without fighting (auto attack was off, so nobody started the fight). It now turns auto attack on after 6 seconds, so your champions attack him. In a long run this was about one Geto trip in three.",
    "Queue, Geto then Gem farm: the trip to Geto in the middle of a Gem farm step no longer uses up that step's minutes, and a Gem farm step that follows another one stays at the boss instead of travelling to Ant Invasion again.",
    "Already in the town it should travel to (F5 pressed in Curse City, for example): it now goes through Champion City so it lands fresh, instead of the menu's Return, which kept the old camera and made the Geto walk and the Boss marker go wrong.",
    "Geto is back every 5 minutes (the macro assumed 4 when it couldn't read his timer).",
    "The switch \"In a Gem farm step, go to Geto every time he is back\" moved from the Gem Farm page to the Queue page: it only ever worked in the queue, never for the End key.",
], 27: [
    "Discord panel: the Queue page's presets are in its list now. Pick Gem farm only, Geto and Gem farm, 1 Raid and Geto, or 15 Raids then gem farm until Raid reset, and press Start. A preset started from the panel runs by itself: the steps saved on your Queue page are not changed.",
    "Names: on the panel \"Auto raid\" is now \"15 Raids then gem farm until Raid reset\" and \"Auto gem farm\" is \"Gem farm only\". The Queue page's preset \"Raids and Gem farm\" has the same new name. What they do is unchanged.",
    "Discord & Webhook page: the set-up steps open from a big button now, so it is easy to find.",
    "Pause now has a key: F2 (it shows on the Pause button). It freezes everything exactly where it is — a 5-second walk paused at 2.6s finishes the last 2.4s on resume — and the area-reset, stuck and reconnect timers don't count the paused time. Change or clear F2 on the Hotkeys page.",
    "Discord panel: new \"Reset Character\" button (also !reset). It stops whatever is running and takes your character to Champion City — Forfeit if you're in a raid, Return on a results screen, or Travel there if you're already out in a town.",
], 40: [
    "The Fast reader is the default now. Once, the first time you open V40, the macro switches to it, whatever you had before. It is Windows' own text reader and much lighter than Standard. To go back: Customize > Screen reader > Undo (or pick Standard there); the macro won't switch you again.",
    "On a PC where Windows has no English reading pack (the Fast reader needs it), the macro asks whether to install it every time it is opened, until the pack is there. Install does it all (Windows asks for permission once), and Fast is switched on as soon as it is ready. Until then the macro uses Standard. If Windows can't install the pack on that PC, the macro stops asking and the Customize page says why.",
    "After a won raid, the log's warning \"Retry button not found by text or colour\" was written every time the RAID COMPLETED banner showed, although the macro went on to open Results and click the real Retry there. It is written only when the macro really clicks the place where Retry normally is.",
    "Curse City gained an alternate route for the original layout. Since V72, saved picks for that retired route use Default (7/7).",
    "A lost raid on the Fast reader: the macro stood on the \"Out of Time\" (or defeat) window and never clicked Retry, until the \"Nothing happened for 10 min\" warning. A lost raid's window was only known by the words on its two buttons, and Windows' reader can't read the white \"Retry\" on yellow (won raids were fine: they are known by their title). Now it is known without reading, by its red Return and yellow Retry buttons side by side (in the macro's 1280x720 window), and in any window size by the window's headings (Obtained Rewards, Your Stats...). Retry is clicked about a second after the window comes up, and the raid is counted as lost. The queue's Return, trips and Reset Character know that window too. This was in V38 and V39 as well, for anyone on Fast.",
    "Discord raid update on the Fast reader: the title showed a wrong tier (\"Curse City Tier 8\" over a picture of Tier 14, \"Tier 6\" over Tier 13). Windows' reader doesn't read the word Tier on the raid's line, so the number was taken from the green \"Next Tier >\" button under it, its arrow read as a digit. The same wrong tier is the one the raid macro (F7) would have gone back into after the hour's wins. Now that button never counts, and the raid's line is read by the Standard reader (a small piece of the window, once per raid). If it can't be read, the tier read before is kept, or none is shown.",
    "Marines on the Fast reader: in every stage the macro stood about 20 seconds at area 2 (\"can't see area 2 opening: going on\"), and the boss stage started up to half a minute late. Marines is the one raid with four areas, and the Fast reader's way of telling the top bar doesn't know its x/4 counter or its boss bar yet. Until it does, the top bar is read by the Standard reader in Marines, as it was before V38. Everything else there is still read by Fast.",
    "Fast reader on a PC that draws the game's text a little differently (a member's pictures showed it): the top bar's shapes fit worse there, so the boss stage started up to 25 seconds late in every raid, the area counter couldn't be told at 2/3 or 2/4, and the skull's number was unreadable at times. The macro now measures how well the bar's title fits in the first 20 looks of a run; where it never fits well, the top bar is read by the Standard reader for that run (as before V38) and the log says so. On PCs where the shapes fit, nothing changes.",
    "Rejoin page, \"Rejoin through\" has two choices now: Automatic and Roblox Account Manager. Automatic asks the Roblox app first; if that doesn't bring the game (Roblox doesn't open within 15 seconds, or the app shows its sign-in page), it opens your server through your browser, and it remembers which of the two worked. If you had Your browser or The Roblox app picked, you are on Automatic now and the one you had is tried first, so a rejoin that worked goes on as it did. Roblox Account Manager is unchanged.",
    "Discord panel, Restart Roblox with nothing running, on Automatic: it opened the Roblox app and stopped there, so an app that isn't signed in showed its sign-in page every time. It is watched like a real rejoin now: the sign-in page, or no Roblox window after 15 seconds, and your server is opened through the browser. The way that got in is remembered and asked first the next time.",
    "Discord panel, Restart Roblox pressed again while it is still waiting for the game (for example after closing Roblox by hand): it used to answer \"a restart is already going\" for up to four minutes and do nothing. Now it starts over at once. And on Automatic, the moment the Roblox app shows its sign-in page the browser is remembered as the way that works on this PC, so the next restart or rejoin goes straight through the browser.",
    "Queue page, \"After a raid, rejoin my private server\": switched on without a server link saved, the switch used to look on while nothing was saved, so the macro just pressed Return after a raid. Now it goes back to off and says to paste the link on the Rejoin page first.",
    "After Retry: once the question's green Retry was clicked, the macro leaves the yellow Retry alone for 12 seconds while the raid loads. On a slow PC it used to write \"Retry did not take: clicking it again\" and click again after every raid, because the results screen was still up 4 seconds later. If the question never showed, it clicks again after 4 seconds as before.",
    "Auto raid, when your raid isn't one of today's: the macro sees that the raid menu is open and goes to the next raid on your priority list after about 2 to 3 seconds. Before, it took the missing raid for \"not at the gate yet\": small steps closer, E again, more looks, about 10 seconds.",
    "Auto attack check: the place of the word Auto under the button is remembered on your PC after the first time it is read. From then on the macro looks whether those letters are still exactly there and measures the button's blue without reading. On a slow PC that read took 5 to 26 seconds at every start of a raid. If the button moved (another number of units) or something bright covers the word, it is read as before.",
    "Raids & Paths, Import (now \"Import path or recording\"): a recording never replaces a part that has key presses. It becomes a new part at the end of the stage that is shown, or fills the shown part if that one is empty. Only the boss, which has a single part, is replaced (Undo brings the old one back).",
    "Log: \"can't see area N opening: going on\" now says why (the area counter not read for 15 seconds, or the long wait), what the counter shows and what the skull read meanwhile.",
    "Auto attack when the macro goes into a raid (from town, or back from the gem farm at xx:00): the Auto button was looked at once, the moment the raid came up, and that one look was trusted. In a member's log it read \"on\" there when auto attack was off (something blue was where the button is looked for), so nothing was pressed and that raid and every Retry after it were lost. Now: a reading far bluer than the button ever is doesn't count as the button; whatever was read or pressed on the way in, the button is looked at again after part 1 (up to three times) and T is pressed if auto attack is off; and a T pressed there is no longer followed by a second one that switches it off again on a PC where the switched-on button reads faint. And after any lost raid, the button is looked at in the next raid (after part 1) and switched on if it is off, so one wrong look can cost one raid, not a night of them.",
    "Trips through the Travel menu (Auto raid, gem farm, Geto): the quick way clicked the place where the town was in the list the last time, without looking. When the list sat differently, that click hit the town next to it: the log said \"in Ant Invasion\" while you stood in Curse City, and the gem farm farmed nothing. Now the macro reads that one spot first and only clicks when the town's name is there; if not, it reads the whole menu and finds the town, as it did before the quick way existed.",
    "Travel menu on the Fast reader: whatever the Fast reader doesn't find there (a town in the list, the Return / Travel button of its panel, that the menu is open) is now looked for once by the Standard reader before the macro gives up or clicks blind. In testing, Fast missed Blue Planet's name at its place and the word Travel now and then; the Standard reader found them. Only a small piece of the window is read, and only when Fast missed. The log says so when it happens.",
    "Fast reader: the macro sometimes clicked Summon instead of Travel. The two words under those buttons stand close together and the Fast reader can hand them over as one piece, \"Travel Summon\"; the click went to the middle of it, which is the edge of the Summon button. The Summon window then covered everything and every click after it went wrong (this is what stopped a member's queue with \"3 steps in a row didn't work\"). The click now goes to the word Travel itself, wherever it stands in what was read.",
    "Fast reader, after a trip: the macro sometimes stood at the landing for 12 seconds before going on (\"in Ant Invasion, landed after 14.5s\" in the log, where every other town took 5). It knows it has landed by reading the word Travel on the left, and the Fast reader doesn't always read it there. When Fast hasn't read it a second into the wait, the Standard reader looks at that small piece. The same after a rejoin and after Return from a raid.",
    "Trips to the town you are already in (End or the gem farm started in Champion City, Geto started in Curse City): the quick way clicked the town's button without looking, and in your own town that button is Return. You were put back at the spawn, the macro waited for a trip that never came, opened the Travel menu again and pressed Return a second time. It looks at the button first now: in Champion City, Return is pressed once and it goes on (about 5 seconds sooner); in another town it doesn't press Return and goes through Champion City right away, as it always did, for a fresh landing.",
    "Fast reader: after a raid that gave five rewards, Retry was clicked on the Gold coin instead, over and over (\"Retry did not take: clicking it again\"), and the macro stayed on the results. The Fast reader can't read the white word Retry on yellow, so the button is found by its colour, and the Gold coin in the fifth box is yellow too: the click went between the two. The button's own yellow is clicked now.",
    "Auto raid, the tier list: the tiers are told by their shapes instead of being read as text, so finding your tier takes no time on any PC (on a slow one each look at the list took 4 to 6 seconds, and up to 99 seconds to scroll to a tier the first time). It only answers when it is sure: every row in view found, the numbers going up by one, open and locked rows looking as they should. Otherwise the list is read as before.",
    "With \"Save reference pictures\" on: a picture of each view of the tier list is kept, a 9 on the skull gets a name of its own, and a few pictures are kept when the skull's number couldn't be told (for the 8 and 9 on the top bar in a later update). Nothing is sent anywhere.",
], 39: [
    "Curse City has one built-in path now: a new Default. Four parts a stage: part 2 follows part 1 at once, and parts 3 and 4 each wait until the enemies of the area before are cleared (the skull at 0), so it doesn't run ahead of your team. Default (Stairs Stage 3) and Default (Fast - if it works it works) are gone, and so is the old Default: whoever had one of them picked plays the new Default. Paths you made yourself are untouched.",
    "Cards page, new switch \"Second Wind first when a champion is knocked\" (off unless you turn it on): while one of your champions is KNOCKED, Second Wind is picked ahead of everything on your card list, if the cards offer it. The macro spots the red KNOCKED label by its picture. Not with Fast Cards Pick, which never looks at the cards.",
    "Fast reader: the Standard backup no longer steps in right after a long walk. It counted the walk as time with nothing recognised, and on a slow PC that one needless look cost 3 to 7 seconds. Now only the time the macro was really looking counts.",
    "Fast reader, Windows' English reading pack: Install now does all of it. Windows asks for permission once (answer Yes), the macro waits for Windows, looks for itself and says on the Customize page when Fast is ready. No window to read, and no restart unless Windows asks for one. When Windows refuses, the page and the log say why.",
    "Picking Fast on a PC without that pack now asks right away whether to install it, and picks Fast for you once it is ready. \"Check again\" says what it found.",
    "Discord & Webhook page: in the set-up steps the Developer Portal's address is a link (it opens in your own browser), and the webhook guide is bigger.",
], 38: [
    "Customize page, \"Screen reader\": a second reader, Fast. It is Windows' own text reader, much lighter on a slow PC than the Standard one the macro has always had (about 8 times less work for the processor each look). With it the top bar (stage, area, enemies left) is told by its shapes instead of being read. What it needs is downloaded once, by itself (a few MB). Tested in Curse City, Fire Clan, Geto and the gem farm; Marines and Ant Hive not yet.",
    "\"Let the macro pick the reader for this PC\" (on): the macro starts with Standard, and on a PC where reading the screen takes over 2 seconds, five looks in a row, it switches to Fast by itself. It says so in the log, on the Customize page (with Undo) and on Discord. After Undo, or once you pick a reader yourself, it never switches by itself again.",
    "\"Use Standard as a backup\" (on): with Fast in use, when no raid screen has been recognised for 12 seconds the Standard reader has a look too. The tier list, \"Wins left\", the gem total and the Auto button are always read by Standard: Windows' reader mixes digits up with letters there.",
    "If Windows has no English reading pack (the Fast reader needs it), the Customize page offers to install it.",
    "Game inside the macro window: closing the macro with the settings side's own X left Roblox without its title bar (it couldn't be moved or minimized, and stayed like that). Fixed, and a Roblox window that was left like that gets its title bar back the next time the macro starts.",
    "Game inside the macro window, \"Windows apart\": the macro is back on the taskbar afterwards (it had no button there, as if it were closed).",
    "The button pictures (Results, the results window) no longer switch themselves off after two or three raids. A look that caught the Results button dimmed behind the results window was counted as \"the pictures don't fit this PC\"; from then on every raid took about twice the looks.",
    "When the Next Stage button stays on the screen after it was clicked (the game slow to move on), the macro no longer counts a stage too many: it keeps waiting for the same stage, and plays it as that stage when it comes.",
    "The Retreat button (bottom right in every fight) can no longer be taken for the results screen's Return button.",
], 37: [
    "Customize page, \"Game inside the macro window\" (off unless you turn it on): the Roblox window and this settings page become one window of the macro's, with the macro's status, its last log lines and the Raid / Stop / Auto raid / Queue / Pause buttons in a strip under the game. Three layouts: settings on the right, on the left, or on the right with nothing under the game. The game keeps its 1280x720 inside, so nothing the macro reads or clicks moves. It needs a screen with about 1900x930 free (a 1920x1080 monitor at 100% scaling); on a smaller screen the page says so and leaves it off. Turning it off, the strip's \"Windows apart\" button, or closing the macro puts both windows back on their own. Close the macro the normal way while it is on: a force-close (Task Manager) takes the Roblox window down with the macro's.",
    "A stage read late (slow PCs: the top bar was read a minute after the macro's own Next Stage or Retry click, and the counter already said area 2) is played from the spawn now, where the character still is, instead of \"started mid-stage: waiting for the next stage\". A stage the macro was switched on in the middle of is still waited out, as before.",
    "Only one copy of the macro runs at a time: opening it a second time brings the open window to the front instead of starting a second macro (two at once pressed keys over each other).",
    "When the Roblox window can't be set to 1280x720, the Health card turns red with what to do (scaling 100%, no fullscreen, enough free screen), and Discord is told once if a webhook is set.",
    "Crashes are written down now: an error nothing caught goes into the log, and a hard crash (Python ending at once) is put into the log at the next start. When the macro's program ends while \"Loading OCR\", the \"macro has stopped\" message now says what fixes that (Microsoft's Visual C++ package, then setup.ps1 -Fresh), and so does the log at the next start.",
    "Customize page, \"Save reference pictures\" (off unless you turn it on): keeps one picture of the game window at each moment the coming faster reading needs (stage bar, skull, buttons, Auto button, Geto), in the macro folder's shots\\v38. Nothing is sent anywhere.",
    "Chests: if the setting is ever missing, it's Small chest (it was Both chests there).",
    "Raid keys you get are counted in Fire Clan now, and on any results screen without a \"Key used\" slot: the key was only looked for when that slot was on the screen (Discord said 0 keys obtained though one dropped).",
    "Reset Character (page and Discord panel) works on the card screen too: it clicks Leave Run there (that screen has no Forfeit), then goes to Champion City.",
], 36: [
    "Marines has a new Default path (XinRosa's recording of Dec 8): four parts a stage, cut at her four jumps. Part 1 plays when the stage starts, parts 2, 3 and 4 when areas 2, 3 and 4 open. The boss and the chest part are unchanged.",
    "Path editor, \"This part starts\": a part can now start \"when area N opens\" (the area counter at the top) or \"when area N-1's enemies are cleared\" (the skull reaching 0, 1 to 3 seconds sooner, with the counter as its backup). Parts of the built-in paths keep their raid's usual way: the skull everywhere but Marines.",
    "Chests, Both chests: a new switch under it, \"When I'm out of raid keys, switch to Small chest by itself\" (ticked: what the macro did before, and now with a Discord note when it switches). Unticked: Both chests stays on, that raid's big chest is skipped, and a key you get later is used at the next boss.",
    "Discord (webhook): a post the moment the hour's raid wins are used up: when they refill and what the macro runs until then.",
    "Gems this session: a look that misses the gem number no longer takes the currency next to it for the gems (the bar's layout is remembered from the looks that read both), so the count can't blip at all.",
    "Rejoin through your browser: when Roblox hasn't opened 15 seconds after the link, the macro asks the Roblox app directly instead of trying the same link again (browsers only let a page start Roblox once without a click in them). The game's page link (roblox.com/games/...) is accepted as the server link for people without a private server; the error text says so now.",
], 35: [
    "Raid keys obtained (window, Discord, webhook): with Small chest, and in Fire Clan, a key in the rewards was never counted. The macro looked for it in a picture taken the moment the results window opened, before the rewards had appeared. It now looks once more in a fresh picture before Retry. Keys with Both chests were counted before and still are.",
], 34: [
    "Auto raid, first raid after walking in (Fire Clan, sometimes Ant Hive): the check of the Auto button after part 1 took the button for off although it was on, pressed T (which switched auto attack off) and T again about a second later. The check now compares the button with how it looked before T was pressed on the way in, and leaves it alone when that T took.",
    "Rejoin page: \"Remove\" on the server link did nothing while \"Rejoin after a disconnect\" was on (it only said: paste your private server link). It now removes the link and switches off what needs it: Rejoin after a disconnect, and the queue's \"rejoin my private server\" switch.",
    "Way into a raid: when the raid's loading screen hung for more than 90 seconds, the macro gave up and started the whole way in again while the raid was loading, and ended up clicking the Store button inside the raid. Now it keeps waiting while the loading screen is up (up to 5 minutes), and before it tries the way in again it checks whether a raid is already running: if so, it plays it.",
    "Trips (Travel menu): the macro never starts a trip from inside a raid any more. When the left buttons show Forfeit and no Travel, nothing is clicked (Store sits where Travel is in a town).",
    "Queue page: the switch \"In a Gem farm step, go to Geto every time he is back\" now follows your steps. It switches on when you add a Geto step and off when your queue has none; you can still change it by hand. It used to stay on after the \"Geto and Gem farm\" preset, so a queue of only raids and gem farm kept leaving for Geto. With this update it is switched off once for every queue that has no Geto step.",
    "Settings rows: after a search (Ctrl+F) or a jump to a setting, that setting's row turned into a tall, centred box (the big Options box on the Queue page). Fixed.",
    "Gems this session (window, Discord, webhook) could show far too many gems during raids: the gem total was picked out of everything read off the screen, and in a fight other long numbers are up. During raids it is now read only from the currency bar at the bottom, only in stages 1 to 3, and not during the Geto fight. A rise that turns out to be a misread is taken out of the count again, and the log says so.",
], 33: [
    "Auto raid's way into the raid is quicker again. The Raids sign, your raid's card and your tier's row are each remembered where they were the last time, and only that small piece of the window is read (a large part of the window used to be read for each of them: up to a second each). They are still read there before anything is clicked. If one of them isn't where it was, that step is done the old way. The first way in after this update is as before: that's when the places are learned.",
    "The raid menu: after the dash to the gate the macro presses E and looks at your raid's remembered place straight away, so the card is clicked as soon as the menu is open (it used to press E five times, wait, and then read the whole menu).",
    "The tier list is scrolled the moment the tier page shows (it used to wait a fixed 0.3 s first).",
    "Cards: the game draws the card under the mouse pointer a little bigger, and a card in that size wasn't known by its picture (it was read instead, which is slower). Now a card is known in both sizes from the first time it is kept, and the macro moves the pointer off to the side before the cards come (nothing is clicked).",
    "Rejoin page: 'Carry on' said the raid macro goes back into Curse City. It goes back into the raid it was playing, on its tier (since V28); the text says so now.",
    "Log: 'Raids sign found (3 taps)' said three taps although the turn has been one hold since V32. It now says how the sign was found.",
    "Stages 2 and 3: part 1 could start much too early (into the loading screen) when the old stage's top bar was misread for a moment right after Next Stage. The next stage's number now only counts once the loading screen has been seen and is gone again. The log has one line per stage change with the times.",
    "Fire Clan has a new Default path (the old one is gone): three parts a stage, played when the stage starts and when areas 2 and 3 open (the skull at 0). The boss part is the same.",
    "Marines, part 1 of every stage: W and D are held together for 0.1 s between the W hold and the D hold.",
    "Marines with Both chests: every E press after the boss is now a fast burst (ten in about half a second), from VICTORY until the chests are open; the chest part itself presses E 16 times a second for 2.4 s around its 0.3 s step to the right. Before, E came two to four presses at a time with a single burst of eight, and now and then no chest opened.",
    "Fast Cards Pick is switched off once for everyone with this update, also inside saved profiles. You can tick it again on Raids & Paths. It is never used in Marines: there the switch is greyed out and cards are always picked from your list.",
    "Discord panel: a new list under the mode list switches between Small chest and Both chests (the same setting as Chests on Raids & Paths). A raid that is running takes it from its next boss on.",
    "Gem farm in Ant Invasion: on some PCs a click on the Boss marker often doesn't warp. The macro gave up after three clicks and made the whole trip again, or took an unread marker for a warp and farmed at the landing spot. Now it keeps clicking for up to 90 seconds, a little lower on the marker and on its word in turn, remembers the place that worked, and only counts it as warped when the picture really changed.",
], 32: [
    "Roblox window: the macro now sets it to one size, 1280x720, when it starts working (F4, F5, F6, F7). It leaves fullscreen or maximized by itself. Only the Roblox window changes, never your screen's resolution. With one size every button is at the same place for everyone.",
    "Part 1 of a raid now starts the moment the countdown shows (Starting in 3), also on the first raid after Auto raid or the queue goes in. Before, that first raid waited for the Auto button check and started after GO.",
    "While a raid loads after Retry, the macro watches only the countdown many times a second instead of reading the whole window, so part 1 starts sooner on slower PCs too.",
    "Stages 2 and 3: part 1 now starts about 0.3 s after the stage shows. Before, it waited for a whole read of the window (about a second, more on slower PCs).",
    "Small chest (and Fire Clan): after VICTORY the Results button and the results window are now found by their picture instead of by reading. Results is clicked the moment it shows, and Retry about a second after the window opens (the numbers on it count up for that long). If the pictures don't match on a PC, the macro notices and reads the text as before.",
    "Cards from your list: the macro now remembers each card by its picture. The first time a card shows it is read as before; after that a screen of known cards is picked the moment the cards land, without reading. The pictures are kept in the card_pics folder on your PC. Fast Cards Pick is unchanged.",
    "Card picks click sooner: the first click lands 0.2 s after the mouse moves to the card (it used to rest on the card for almost a second first). Still three clicks.",
    "Auto raid's way into the raid is a few seconds quicker: the M key opens the Travel menu, the turn to the Raids sign is one hold instead of three taps, the dashes to the gate start as soon as the warp has loaded, and Start is clicked at its remembered place.",
    "Updates: the log and the Health card now say what the update check did when the macro started (up to date, updated, or why it failed). Before, a failed update was silent and people stayed on an old version without knowing.",
], 31: [
    "Marines: the next part now waits for the area counter again, not for the skull. Marines sends reinforcements after the skull has reached 0, so the part could start too early there. The other raids still go by the skull.",
], 30: [
    "Marines could be played with Curse City's path (the character walked the wrong way): a text at the side of the screen that named Curse City, like a quest line, was taken for the raid you were in. Fixed: the side of the screen no longer counts, and a top bar that says x/4 is always Marines.",
    "Marines has a new Default path (the old one is gone). The boss part is the same. With Both chests, after the boss it steps D for 0.3 s and then presses E, so it is in reach of the chests.",
    "Your own paths for every raid: New (copy), Rename, Delete, Import and Share path now work for Fire Clan, Marines and Ant Hive too. Each raid has its own list and keeps its own pick. A shared path carries its raid with it.",
    "Path recorder, easier: record a whole stage in one go and jump where a part should end, then press Split at jumps: it cuts the recording into parts there (the jumps are taken out). The green line can be dragged, and Split at the green line cuts the part there. Same for all stages copies a stage's parts to the other two.",
    "Auto raid said \"your raid isn't in the raid menu today\" and went into another raid although it was there: the raid menu hadn't opened yet and a quest line was mistaken for it. It now waits for the real raid menu and looks twice more before it calls a raid missing.",
    "The skull's 0: a 0 read as a letter is only believed when the count was going down to it and it is read three times in a row.",
], 29: [
    "Marines works with Both chests now: its boss part already ends next to both chests, so after the boss the macro presses E to open them. Small chest works as before.",
    "The skull (enemies left) is read more reliably: a 0 that came out as a letter now counts (read twice to be sure), and when it can't be read the macro tries once more in black and white before falling back to the area counter. The log shows what was read, so it can be tuned further.",
], 28: [
    "Two new raids: Ant Hive and Marines (the game rotates its raids now). Pick them on Raids & Paths > Auto raid, each with its own tier. Marines has one path, Default (Small chest only); Ant Hive has two, Default and Default - Untested, and works with Both chests: after the boss it walks to the chest pressing E all the way. F7 plays them too when you start the raid yourself.",
    "Faster stages in every raid: the next part of a path now starts the moment the skull (enemies left) hits 0, instead of waiting for the area counter, which changes 1 to 3 seconds later. The area counter is still the backup when the skull can't be read.",
    "Raid priority (Raids & Paths): when your picked raid isn't in the raid menu, the macro goes into the next raid on this list that is, on that raid's own tier. Default order: Curse City, Fire Clan, Marines, Ant Hive. Drag or use the arrows to change it.",
    "New choice for when the hour's 15 wins are used: Stay and Retry. No Return: the macro waits on the results screen for the timer (a jump every 9 minutes so Roblox doesn't kick you), then clicks Retry. That keeps your raid going even after it has left the raid menu. For F4 and F7, next to Gem farm only and Geto + Gem farm.",
    "Geto: about 3 trips in 10 ended with \"no health bar after 5.5 min\": the walk had ended away from him, and the macro stood there for 5.5 minutes for nothing. Now, if nothing of him shows 30 seconds after the walk (no health bar, no timer), it lands fresh and walks again, up to 3 walks. It also waits a moment for the Auto button to show after landing, so auto attack is really off for the walk.",
    "Auto raid, when your raid isn't on today's list: it pressed E six more times at the open raid menu (17 seconds) before saying so. It sees it at the second look now.",
    "Discord: when your raid isn't in the raid menu (the game rotates its raids), you get one message with a picture of the menu saying which raid is played instead, and another when yours is back. A raid menu left open after a failed way in is now closed, so the next trip isn't slowed down.",
    "No Edge or Chrome on the PC: the macro used to open its old window without a word, and people used that outdated one without knowing. Now a pop-up says XinRosa needs Edge or Chrome, with a button to the Edge download page. The old window is still there behind a second button, marked as outdated.",
    "Auto raid / queue: if the way into the raid failed once (for example the raid menu didn't open at the Raids sign), the raids were skipped until the next xx:00: a whole hour of gem farm instead. Now the way in is tried up to 3 times, and if it still fails the gem farm only runs 10 minutes before the raid is tried again. If none of your raids is on the game's list that day, the log says so and it looks again at the next xx:00.",
    "Raids & Paths: with Default (Stage 3 fixed) picked, the path list showed Default (Fast) as the one in use (the raids did play Stage 3 fixed). It shows the right one now.",
    "Curse City paths, in this order now: Default (was Default (Stable) Improved, and now the default), Default (Stairs Stage 3) (was Default (Stage 3 fixed)), Default (Fast - if it works it works) (was Default (Fast)). If you never picked a path you are on Default now; a path you picked yourself stays. The built-in paths still can't be changed: New (copy) makes one of your own to edit.",
    "New choice on Raids & Paths: \"When the hour's 15 wins are used, until xx:00\": Gem farm only (the default) or Geto + Gem farm. It is for F4, and for F7 once the wins run out. Before, F4 went to Geto whenever the Queue page's Geto switch was on, which that switch never said. The Queue (F5) and its presets keep their own switch on the Queue page.",
    "Gem farm until xx:00 with Geto on: the hour's raids could start minutes late. A Geto trip started just before xx:00 and, when he never showed, stood there 5.5 minutes, then travelled back to the farm only to leave it at once. Now: no Geto trip in the last minute before xx:00, the wait for him ends at xx:00 if he hasn't shown, and it goes straight to the raid from there.",
    "Queue, Gem farm with \"go to Geto every time he is back\" on (and the Geto and Gem farm preset): Geto now always comes first when he is back or almost back. Before, it went to the farm first and left for Geto a second after it got there.",
    "Raid macro (F7) with a tier you picked yourself in the game: when the hour's 15 wins ran out and it went on by itself (gem farm, then raids again at xx:00), it went into the tier set on Raids & Paths (Tier 1 if you never set it). It now goes back into the raid and tier you were playing, and so does its rejoin after a disconnect. F4 and the queue still use Raids & Paths.",
    "Auto raid: it sometimes said \"Tier 12 is locked\" when only Tier 13 was. The \"Clear Tier 12 to open\" line under Tier 13 could be counted for the row above it. Each of those lines now only locks its own tier, and if it ever says locked again the log shows the exact line it read.",
    "Ant Invasion gem farm: sometimes the game lands you there with the camera turned away, so the Boss marker isn't in view. The macro said \"can't see the Boss marker\" and tried the trip again and again. It now turns the camera (like it does for the Raids sign) until the marker shows, then clicks it.",
    "Reset Character (Discord panel) pressed while the macro is running: the button now answers at once. Before, Discord could show \"This interaction failed\" although the reset went ahead.",
    "The window's Stop button now ends a Reset Character too, and the bar at the top says so while it is on its way to Champion City. Stop pressed while it still waits for the macro to let go cancels it.",
]}
# (the same in Portuguese, for the versions somebody can still be told about)
NOTES_PT = {89: ["6 slots de campeões: o Defense funciona com eles agora. (A sexta carta empurra o botão Auto para a direita, e o Defense procurava no lugar antigo: ele reiniciava sem parar.) Dungeons, raids, a Tower e os bosses também acham o botão, com qualquer número de slots.",
                 "Dois boosts ao mesmo tempo: a caixa de um evento pode ficar em cima do botão Auto. O macro continua sabendo se o auto attack está ligado, e aperta T quando seu time não causa dano. (Um dungeon podia ficar parado até reconectar.)",
                 "Discord: os Small Chests nas mensagens voltam para 60/60 depois do reset diário. (Eles ficavam no número antigo até a próxima raid.)"],
            88: ["Novo: Soul Captain (Soul City) e Hollow Prince (White Desert). Ligue os dois no My plan e escolha quantas vezes por dia (0 = sem limite), adicione à Queue, ou comece um ou os dois na aba de cada um. Os dois: eles se revezam. O macro luta, abre o baú e começa de novo, pelo gear Petal Guard (1%) ou Black Rain (0.5%). Quando ele cai, você recebe uma mensagem extra no Discord.",
                 "Travel: quando o jogo mostra uma mensagem no topo da tela com o nome de uma cidade, o macro não vai mais para a cidade errada."],
            87: ["Meu plano tem uma caixa nova embaixo: No próximo reset. Escolha o que acontece quando o novo dia começa e você não está no PC: continuar normal, parar, farm de dungeon, farm de gemas, ou farm de gemas + The President. Dá para escolher um time também.",
                 "Ela mostra o reset no seu horário. Vale só para o próximo reset. Depois disso, o Start joga o seu plano normal de novo.",
                 "Meu plano: o Defense Mode joga primeiro todas as partidas do dia. The President e Geto vêm depois, junto com More dungeons e o farm de gemas. Antes, o macro ia até eles entre duas partidas de Defense.",
                 "Defense Mode: o macro encontra os Gem Chests mais rápido e perde menos deles.",
                 "Travado em uma raid: quando ninguém morre, o jogo mostra 0 DPS e nada se mexe, o macro sai depois de mais ou menos um minuto e entra de novo. Antes levava quase dois minutos. Enquanto o seu time ainda dá dano, ele espera. Ele também liga o ataque automático de novo quando está desligado.",
                 "Pausar (F2) agora funciona no Defense Mode, também quando você começou com F3. O jogo também abre um console com F2: o macro fecha.",
                 "Elemental Tower: uma mensagem nova no Discord quando um time é pulado porque um dos campeões já foi usado hoje. A imagem mostra o time.",
                 "Dungeons: logo antes do reset diário o macro não começa mais uma dungeon pequena. Antes, ela podia gastar uma das 10 recompensas completas do novo dia.",
                 "Dungeons: quando o macro não vê o botão Forfeit de primeira, ele olha de novo na hora. Antes, ele podia desistir e entrar de novo no jogo à toa.",
                 "Auto Raid do jogo: quando outra janela está na frente do jogo, o macro espera, porque a raid continua sozinha. Antes, ele podia achar que a raid tinha acabado e começar de novo.",
                 "Depois da última raid do dia com o Auto Raid do jogo: o macro confere se os resultados fecharam. Antes, ele podia esperar até 10 minutos atrás deles.",
                 "Roblox com uma parte fora da tela: o macro traz a janela de volta. Antes, ele não conseguia clicar ali e nada acontecia.",
                 "F3, F4, F5 e F6 também funcionam quando o macro de raid está só pausado. Ele desliga o macro de raid e começa o que você escolheu.",
                 "Se o seu jogo esconde os nomes embaixo dos botões (UI style), o Dashboard mostra um aviso grande e como arrumar. E o macro não clica mais na Store sem querer.",
                 "Defense Mode: quando ele assume uma partida com os dois guardas já colocados, não fica mais preso na janela dos guardas.",
                 "Raids: quando uma não está no menu ou não deixa seu time entrar, o macro vai direto para a próxima. Antes, ele perdia uns 30 segundos numa troca de time toda vez.",
                 "Marines: o macro fica perto do começo até a sala 1 ficar vazia, depois continua. Antes, alguns inimigos podiam ficar para trás e a raid era abandonada.",
                 "Raids: quando outra janela aparece na frente enquanto o macro anda, o Roblox volta na hora e o caminho continua do mesmo lugar.",
                 "Mouse bloqueado: quando o League of Legends ou o Valorant não deixa o macro clicar, agora ele avisa e espera. Feche o jogo e ele continua. Antes, parecia que o macro estava quebrado."],
            86: ["Farm de gemas: em PCs rápidos o macro podia ficar no portão das raids depois de olhar as raids, sem ganhar gemas por horas. Agora ele sempre volta para o boss.",
                 "Quando não entra nenhuma gema por 5 a 10 minutos, o farm volta para o boss sozinho. Se isso não ajudar, ele entra de novo no seu servidor (com Auto rejoin ligado).",
                 "Raids: agora o macro usa todos os 60 Small Chests do dia. Antes, ele parava com 1 sobrando.",
                 "Quando as raids do dia acabam, o macro olha só mais uma vez e depois espera o reset diário. Antes, ele parava o farm a cada hora para olhar.",
                 "Fire Clan: o macro acha os baús depois do boss também com gráficos baixos. Antes ele não via os baús e não ia até eles.",
                 "Caminho do Fire Clan: depois da sala 2 ele anda para a frente e para a direita por mais tempo (3,5 segundos, antes 2,4).",
                 "Um aviso grande quando a escala do Windows está alta demais (125% ou mais). Aí o Roblox fica no tamanho errado, e o macro não consegue ler raids e dungeons. Coloque em 100%.",
                 "Save reference pictures agora funciona em qualquer pasta, também quando o nome da pasta tem letras como ã ou é."],
            85: ["Novo Dashboard: o que está rodando e quanto falta, o que já foi feito hoje e o que vem depois. O Start lá em cima inicia o Meu plano (F4).",
                 "NOVA página: Teams. Todos os seus times em um só lugar. Dungeons e Defense agora podem ter um time próprio. Desligado = seu time principal.",
                 "Holiday Raid: agora tem o seu próprio \"Quem joga\" no Meu plano. Dá para usar o Auto Raid do jogo só na Holiday, e o macro nas outras raids.",
                 "Queue: + Dungeons. Escolha o rank e quantas, ou até acabarem as suas 10 recompensas completas.",
                 "Continuar pelos Big Chests: quando os Small Chests do dia acabam, as raids continuam enquanto você tiver raid keys. Fica desligado até você ligar: Raids & Paths, Both chests.",
                 "Abrir pelo Discord: inicie o macro pelo celular quando ele está fechado. Fica desligado até você ligar: Discord & Webhook. O PC precisa estar ligado.",
                 "O Defense Mode agora funciona com um boost ligado. Com 2 ou mais ao mesmo tempo, ele espera e começa sozinho quando acabarem.",
                 "O log ao vivo agora começa com linhas curtas. Clique em Everything para ver tudo.",
                 "Corrigido: com o Text Size do Roblox maior, o macro travava ao trocar de time.",
                 "Corrigido: com a Holiday Raid escolhida como sua raid, o Start pulava as Dungeons do Meu plano."],
            84: ["Dungeons muito mais rápidas: a entrada, a contagem, o Dash do cavalo (Q), as salas limpas, os baús e o Retry. Uma Red Gate B-Rank leva cerca de 2:20 agora, antes 3:38.",
                 "Dungeons agora estão no Meu plano (F4). Primeiro as 10 com recompensa completa, depois o resto. \"Mais dungeons\" continua procurando Red Gates quando não há mais nada para fazer. As duas ficam desligadas até você ligar.",
                 "Red Gate only agora fica LIGADO para todo mundo. A macro sai na hora de uma dungeon sem Red Gate, e isso não custa nada. Quer todas as dungeons? Desligue na página Dungeons.",
                 "Suas últimas 2 chaves nunca são usadas, e nenhuma chave é gasta quando as recompensas completas do dia acabaram.",
                 "Trocar de time leva cerca de 2 segundos agora, antes 8: a equipe de Loot, os times por raid, o time do farm de gemas. Só The President continua do jeito lento, porque os últimos minions dele podem travar a troca.",
                 "Depois do baú pequeno com a equipe de Loot, a macro chega mais rápido no Retry.",
                 "Fire Clan: a parte 3 do caminho padrão foi corrigida.",
                 "Meu plano, A seguir: o farm de gemas sempre aparece, com o horário assim que a macro conhece a sua velocidade.",
                 "Painel do Discord: inicie Dungeons, escolha o rank, ligue ou desligue Red Gate only. Restart Roblox funciona na hora, também enquanto a macro espera para entrar de novo.",
                 "Às vezes a Store do jogo abre sozinha. Agora a macro fecha."],
            83: ["NOVO: Dungeons, com uma página própria (All settings > Dungeons). Escolha seu rank e clique em Start. A macro abre todos os baús primeiro, depois vence o chefe e segue para a próxima.",
                 "Dungeons, Red Gate only: uma dungeon sem Red Gate é deixada na hora, isso não custa nada. Com só 1 chave ela faz isso sozinha, porque um Red Gate não gasta chave.",
                 "Fire Clan tem um novo caminho padrão para as 7 salas. A parte do chefe é a mesma.",
                 "Baú pequeno com a equipe de Loot: logo depois de andar até o baú, a macro às vezes desistia cedo demais, sem trocar a equipe e sem apertar E. Agora ela olha por mais tempo.",
                 "Holiday Raid: um pequeno problema não para mais ela por 30 minutos. A macro volta direto.",
                 "Holiday Raid com o Auto Raid do jogo: quando o jogo reconecta sozinho, a macro espera e depois continua.",
                 "Raids: 41 baús restantes podiam ser lidos como 1, e as raids paravam pelo dia. Corrigido.",
                 "Gravar caminho: algumas teclas da última sala não eram salvas. Corrigido. Seu caminho para cedo demais ali? Grave a parte 7 de novo."],
            82: ['O King Yeti foi embora. O evento dele acabou, então tudo sobre ele saiu da macro: a aba, a linha no My plan e as configurações.'],
            81: ['Simple view: só 3 páginas: My plan, Setup e Help. O resto fica em All settings. Você pode trocar quando quiser.', 'My plan (F4): tudo o que a macro pode fazer no dia está em uma página. Ligue o que você quer, clique na linha para mudar, aperte F4. Suas configurações continuam as mesmas.', 'Up next: veja o que vem depois, e a que horas. Também no painel do Discord.', 'Times por raid: cada raid pode ter o seu próprio time, a Holiday Raid também. My plan: clique em Raids e escolha um Time. Desligado é o seu time principal.', 'O Geto e The President podem ficar ligados juntos. As raids podem ser desligadas.', 'Boosts: agora a macro sabe se você está na montaria, mesmo quando o tempo do boost cobre a palavra. (O Defense Mode ainda espera o boost acabar.)', 'As imagens só mostram o Roblox, nenhuma outra janela. Overlays como o do Discord ainda podem aparecer.', 'Corrigido: uma sala da raid que não avança, a janela do Claim da Tower que ficava aberta, a câmera presa em primeira pessoa e a Defesa travada. A macro sai disso sozinha.', 'Painel do Discord: os botões respondem na hora, e o Start pode iniciar o My plan ou o Defense Mode.']}
CHECKS = {"at": 0.0, "list": [], "scale": None}      # (v86: "scale": Windows' scaling when it is too high)
HIST = {"w": 0, "l": 0, "raids": "", "gems": [], "gt": 0.0}     # for the dashboard's small charts
LOG = collections.deque(maxlen=800)   # (seq, "[12:01:02]", text) for the page's live log
STATE = {"seq": 0, "seen": 0.0, "hits": 0, "run_since": None, "capture": None, "capture_note": "", "bot": False,
         "live": 0, "live_t": 0.0, "bye": 0.0, "started": time.time()}
LOCK = threading.Lock()


def version():
    try:
        import updater
        return updater.local_version()
    except Exception:
        return 0


def wanted():
    """False when the old window is asked for ("classic_window": true in config.json)."""
    try:
        return not (C.load_user_config() or {}).get("classic_window")
    except Exception:
        return True


# --- what the page shows -----------------------------------------------------------------------------------------

def drain_log():
    with LOCK:
        try:
            while True:
                stamp, msg = C.GUI_LOG.get_nowait()
                STATE["seq"] += 1
                LOG.append((STATE["seq"], stamp, msg.replace("press F7 (or type on)", "press Start or F7")))
        except queue.Empty:
            pass


def wl_numbers(d):
    """(wins, losses, win %, raids per hour, average raid) as text, from session or all-time counts."""
    wins, losses = d.get("wins", 0), d.get("losses", 0)
    pct = f"{round(100 * wins / (wins + losses))}%" if wins + losses else "-"
    rph = f"{3600 * d['cycles'] / d['cycle_secs']:.1f}" if d.get("cycles") and d.get("cycle_secs") else "-"
    avg = d.get("raid_secs", 0) / d["timed"] if d.get("timed") else None
    avg = f"{int(avg // 60)}:{int(avg % 60):02d}" if avg else "-"
    return {"wins": wins, "losses": losses, "pct": pct, "rph": rph, "avg": avg,
            "defeated": max(0, losses - d.get("timeouts", 0)), "late": d.get("timeouts", 0),
            "keys": d.get("keys", 0), "keys_used": d.get("keys_used", 0)}


def status():
    """One line for the pill at the top: what the bot is doing right now."""
    brain = C.SHARED.get("brain")
    if not C.SHARED.get("ready"):
        return "loading", "Loading the screen reader"
    progress = C.defense_queue_status()
    if progress:
        return ("paused","Paused · "+progress) if C.PAUSE["on"] else ("queue","Queue · "+progress)
    if C.DEFENSE["on"]:
        return ("paused", "Paused · Defense Endless") if C.PAUSE["on"] else ("run", "Defense Endless")      # (v87)
    if C.PAUSE["on"]:
        return "paused", "Paused"
    if C.REJOINING["on"]:
        return "rejoin", "Rejoining your server"
    stage_text = ""
    if brain is not None and C.ENABLED:
        stage = brain.stage
        hud = C.SHARED.get("hud") or {}
        area = hud.get("area")
        stage_text = ("waiting for the raid" if stage is None else "boss" if stage == "boss" else f"stage {stage}")
        if isinstance(stage, int) and area:
            stage_text += f", area {area[0]}/{area[1]}"
    if C.QUEUE["on"]:
        step = C.QUEUE.get("step") or "starting"
        short = step.split(" (")[0]          # (for the bar at the top: the long names cut to their start)
        short = ("Raid at xx:00" if short.startswith("Raid at xx:00") else
                 "Gem farm: filling the wait" if short.startswith("Gem farm: until the queue") else
                 C.dun_short() if C.QUEUE.get("label") == "Dungeons" else C.dun_doing() if step == "Dungeons" else short)
        return "queue", ((C.queue_name() + " · ") + short
                         + (f" · {stage_text}" if stage_text else ""))
    if C.GETO["on"]:
        return "run", C.BOSS_NOW["name"]
    if C.AUTORAID["on"]:
        return "run", "Going into a raid"
    if C.GOTO["on"]:
        return "run", "Going to the gem spot"
    if C.RESET["on"]:
        return "run", "Reset Character: going to Champion City"
    if C.ENABLED:
        return "run", "Running · Raid, " + stage_text
    if C.FARMING:
        return "run", "Gem farm"
    return "ready", "Ready"


def clean_cfg(cfg):
    """The settings the page shows. Secrets never leave the bot: the page only learns whether they are set."""
    ms = int(round(float(cfg.get("autoclick_ms", 100) or 100)))
    return {
        "ui_simple": cfg.get("ui_simple") if isinstance(cfg.get("ui_simple"), bool) else None,     # (v81; None: not picked yet)
        "auto_tier": int(cfg.get("auto_tier", 1) or 1),
        "fire_tier": int(cfg.get("fire_tier", 1) or 1),
        "ant_tier": int(cfg.get("ant_tier", 1) or 1),
        "marines_tier": int(cfg.get("marines_tier", 1) or 1),
        "deadman_tier": int(cfg.get("deadman_tier", 1) or 1),
        "holiday_tier": int(cfg.get("holiday_tier", 1) or 1),      # (v46: the Holiday Raid)
        "raid_priority": C.logic.raid_priority(cfg),
        "auto_raid": C.raid_choice(cfg)[0],
        "fast_cards": bool(cfg.get("fast_cards")),
        "defense_idle": bool(cfg.get("defense_idle")),
        "defense_idle_max": C.defense_idle_most(cfg),
        **C.logic.defense_options(cfg),
        "holiday_first": bool(cfg.get("holiday_first")),        # (v46)
        "auto_raid_game": bool(cfg.get("auto_raid_game")),      # (v70: the game's Auto Raid)
        "holiday_game": C.game_auto_on(cfg, "holiday"),         # (v85: ... and who plays the Holiday Raid)
        "holiday_coin": bool(cfg.get("holiday_coin")),          # (v50: Coin Farm)
        "holiday_path": C.holiday_path(cfg),                    # (v51: Default / Default (2))
        "holiday_after": C.holiday_after_wins(cfg),                  # (v62: after its 25 wins: raids / gems)
        "tower_on": bool(cfg.get("tower_on")),                  # (v64: the Elemental Tower tab)
        **{f"tower_team{n}": (lambda ts: ts[n - 1] if len(ts) >= n else 0)(C.tower_cfg(cfg)[0]) for n in (1, 2, 3)},
        "tower_floor": C.tower_cfg(cfg)[1],
        "tower_order": C.tower_first(cfg),
        "dungeon_rank": cfg.get("dungeon_rank") if cfg.get("dungeon_rank") in C.DUN_RANKS else "E",     # (v83: the Dungeons tab)
        "dungeon_runs": C.dun_cfg(cfg)[1],
        "dungeon_team": C.dungeon_team(cfg),       # v85
        "defense_team": C.defense_team(cfg),
        "dungeon_redgate": bool(cfg.get("dungeon_redgate")),
        "tower_after": int(cfg.get("tower_after", 0) or 0) if 1 <= int(cfg.get("tower_after", 0) or 0) <= C.TEAM_MOST else 0,
        "revive_first": bool(cfg.get("revive_first")),      # (v39) Cards page: Second Wind first when a champion is knocked
        "queue_private_available": C.logic.QUEUE_PRIVATE_AVAILABLE,
        "queue_private": C.logic.queue_private_enabled(cfg),
        "chests": cfg.get("chests", "small"),
        **{f"big_{r}": (r in C.logic.big_chest_raids(cfg)) for r in C.logic.BIG_CHEST_RAIDS},      # v46: the big chest, raid by raid
        "keys_small": bool(cfg.get("keys_small", True)),
        "keep_big": bool(cfg.get("keep_big")),        # v85
        "farm_mode": (C.STREET.get("prev") or cfg.get("farm_mode", "sway")),   # (the one picked, not End's street mode)
        "street_reset_kills": int(cfg.get("street_reset_kills", 0) or 0),
        "farm_team": loot_num(cfg, "farm_team"),
        "gem_spot": C.gem_spot(),
        "gem_geto": bool(cfg.get("gem_geto")),
        "gem_president": bool(cfg.get("gem_president")),
        **{"plan_" + k: bool(cfg.get("plan_" + k)) for k in C.CAP_BOSSES}, **{k + "_kills": C.captain_most(k, cfg) for k in C.CAP_BOSSES},        # v88
        "wins_out": C.wins_out(cfg),
        "team_swap": C.team_swap_no(cfg),
        "loot_team": loot_num(cfg, "loot_team"), "main_team": loot_num(cfg, "main_team") or 1,      # (v46 Loot team)
        **{f"ability_off_{n}": (n in C.ability_slots(cfg)) for n in range(1, C.ABILITY_SLOTS + 1)},      # v44
        "rejoin_on": bool(cfg.get("rejoin_on")),
        "rejoin_wait": int(float(cfg.get("rejoin_wait", 120) or 120)),
        "rejoin_link_set": bool(str(cfg.get("rejoin_link", "")).strip()),
        "rejoin_then": cfg.get("rejoin_then", "same"),
        "rejoin_every_min": int(float(cfg.get("rejoin_every_min", 0) or 0)),
        "rejoin_via": C.rejoin_via(cfg),      # (v40: "auto" or "ram"; a saved "browser" / "app" is Automatic now)
        "rejoin_ram_account": str(cfg.get("rejoin_ram_account", "")),
        "rejoin_ram_password_set": bool(str(cfg.get("rejoin_ram_password", "")).strip()),
        "autoclick_h": ms // 3600000, "autoclick_m": ms // 60000 % 60, "autoclick_s": ms // 1000 % 60,
        "autoclick_msec": ms % 1000,
        "autoclick_times": int(cfg.get("autoclick_times", 0) or 0),
        "webhook_url_set": bool(str(cfg.get("webhook_url", "")).strip()),
        "showcase": cfg.get("showcase") is True,       # (v84: the Showcase webhook's box)
        "showcase_url_set": bool(str(cfg.get("showcase_url") or "").strip()),
        "webhook_mode": cfg.get("webhook_mode", "raids"),
        "webhook_raids": int(cfg.get("webhook_raids", 5) or 5),
        "webhook_minutes": int(cfg.get("webhook_minutes", 30) or 30),
        "webhook_shot": bool(cfg.get("webhook_shot", True)),
        "webhook_alerts": bool(cfg.get("webhook_alerts", True)),
        "path": path_key(cfg),
        "ant_path": C.logic.raid_path_pick(cfg, "ant"),
        "fire_path": C.logic.raid_path_pick(cfg, "fire"),
        "marines_path": C.logic.raid_path_pick(cfg, "marines"),
        "deadman_path": C.logic.raid_path_pick(cfg, "deadman"),
        "watchdog_min": int(float(cfg.get("watchdog_min", 15) or 0)),
        "discord_on": bool(cfg.get("discord_on")),
        "discord_token_set": bool(str(cfg.get("discord_token", "")).strip()),
        "discord_open": bool(cfg.get("discord_open")),        # v85
        "discord_channel": str(cfg.get("discord_channel", "") or ""),
        "discord_owner": str(cfg.get("discord_owner", "") or ""),
        "ui_style": cfg.get("ui_style") if cfg.get("ui_style") in ("anime", "anime_clean") else "classic",
        "ui_theme": cfg.get("ui_theme", "space"),
        "ui_accent": cfg.get("ui_accent", ""),
        "ui_effect": bool(cfg.get("ui_effect", False)),
        "ui_reduce": bool(cfg.get("ui_reduce", False)),
        "ref_pics": bool(cfg.get("ref_pics", False)),        # v37: "Save reference pictures"
        **{k:cfg.get(k, k in C.logic.V77_SWITCHES) is True for k in CHOICES},
        "hub_child": os.environ.get("XR_GAME")=="acx" and not os.environ.get("XR_PICKER_HIDDEN"),
        "use_hub": cfg.get("use_hub") is True,
        "window_snap": snap_selected(cfg),
        "side": side_of(cfg),                                # v43: the macro's window next to the game (off / right / left)
        "reader": cfg.get("reader") if cfg.get("reader") in ("fast", "fastest") else "standard",     # v38 (v68: Fastest)
        "reader_auto": bool(cfg.get("reader_auto", True)),                   # "Let the macro pick the reader for this PC"
        "reader_backup": bool(cfg.get("reader_backup", True)),               # "Use Standard as a backup"
    }


def path_key(cfg):
    return C.logic.raid_path_pick(cfg, "curse")


# A profile = one whole setup (queue, tier, path, farm, rejoin choices, report timing, cards...). Things that belong
# to the PC or the person stay shared by all profiles: keys, links, passwords, tokens, camp spots, paths, the look.
PROFILE_KEYS = (*C.logic.RAID_TEAM_KEYS.values(), "farm_team", "defense_team", "plan_raids", "plan_dungeons", "plan_gates", "plan_gates_rank", "plan_captain", "captain_kills", "plan_prince", "prince_kills", "gem_president", "segment_pick", "defense_path", "defense_priority_on", "defense_card_order", "defense_idle", "defense_idle_max", "queue", "queue_private", "tower_on", "tower_teams", "tower_floor", "tower_order", "tower_after", "dungeon_rank", "dungeon_runs", "dungeon_redgate", "dungeon_team", "auto_tier", "auto_raid", "fire_tier", "ant_tier", "marines_tier", "deadman_tier", "holiday_tier", "holiday_first", "auto_raid_game", "holiday_game", "holiday_coin", "holiday_path", "holiday_after", "raid_priority", "ant_path", "fire_path", "marines_path", "deadman_path", "fast_cards", "revive_first", "path", "chests", "keys_small", "keep_big", "big_chest_raids", "farm_mode", "gem_spot", "gem_spot_picked", "gem_spot_v71", "gem_geto", "wins_out", "team_swap", "loot_team", "main_team", "ability_off",
                "camp_set", "street_reset_kills", "rejoin_on", "rejoin_wait", "rejoin_then", "rejoin_every_min",
                "rejoin_via", "watchdog_min", "webhook_mode", "webhook_raids", "webhook_minutes", "webhook_shot",
                "webhook_alerts", "cards", "autoclick_ms", "autoclick_times")
USER = {"at": 0.0, "cfg": {}}


def profile_now():
    cfg = C.SHARED.get("cfg") or {}
    snap = {k: cfg[k] for k in PROFILE_KEYS if k in cfg}
    if "queue_private" in snap:
        snap["queue_private"] = C.logic.queue_private_enabled(cfg)
    snap["farm_mode"] = C.STREET.get("prev") or snap.get("farm_mode", "sway")
    return json.loads(json.dumps(snap))


def profile_values(saved):
    """A profile's settings, ready to be put in use. (v44: a profile saved before v44 has no word on "auto ability off
    after a team switch": it gets "no slot", not the slots ticked in the profile that was in use before.)"""
    vals = json.loads(json.dumps(saved))
    if "queue_private" in vals:
        vals["queue_private"] = C.logic.queue_private_enabled(vals)
    vals.pop("heal_wait", None)  # A retired preference must never become active on a profile change.
    vals.setdefault("ability_off", [])
    vals.setdefault("defense_idle", False)
    vals.setdefault("defense_idle_max", 0 if vals["defense_idle"] else 20)
    vals.setdefault("gem_president", False)  # (v79: a profile saved before v78 kept the last profile's switch)
    for key in C.CAP_BOSSES:                 # (v88)
        vals.setdefault("plan_" + key, False)
        vals.setdefault(key + "_kills", 20)
    vals.setdefault("plan_raids", True)     # (v81: My plan's raids: on in a profile from before)
    for key, was in (("plan_dungeons", False), ("plan_gates", False), ("plan_gates_rank", ""), ("dungeon_redgate", True)):
        vals.setdefault(key, was)           # (v84: no dungeons on My plan there; Red Gate only is on for everybody)
    vals.setdefault("farm_team", 0)         # (a profile saved before these two: no farm team, the built-in paths)
    vals.setdefault("dungeon_team", 0)      # (v85)
    vals.setdefault("defense_team", 0)
    vals.setdefault("keep_big", False)
    vals.setdefault("holiday_game", None)
    for key in C.logic.RAID_TEAM_KEYS.values():
        vals.setdefault(key, 0)             # (v81: and no team of its own for a raid)
    vals.setdefault("segment_pick", {})
    vals["deadman_tier"] = C.logic.deadman_start_tier(vals)
    return vals


def apply_profile_options(saved):
    # A profile saved before these controls always starts with the original strategy.
    vals = profile_values(saved)
    vals.update(C.logic.defense_options(vals))
    return vals


def profiles():
    """(name in use, {name: settings}): there is always at least the one in use."""
    user = user_cfg()
    all_ = {str(n): p for n, p in (user.get("profiles") or {}).items() if isinstance(p, dict)}
    name = str(user.get("profile") or "Default")
    all_.setdefault(name, {})
    return name, all_


def profile_name_ok(name, taken):
    name = " ".join(str(name or "").split())[:24]
    if len(name) < 2:
        raise ValueError("a name of 2 to 24 letters")
    if any(name.lower() == n.lower() for n in taken):
        raise ValueError("there is already a profile with that name")
    return name


def old_farm():
    """A profile saved before v22 can still say "3 camps" / "rooftop": it becomes Camp points (see farm_mode_upgrade)."""
    up = C.farm_mode_upgrade(C.load_user_config() or {})
    if up:
        cfg_set(up)


def profile_do(what, name=None, new=None):
    if C.running_now():
        raise ValueError("stop the macro before changing the profile")
    if C.REC.get("armed"):
        raise ValueError("finish the recording first")
    cur, all_ = profiles()
    current = profile_now()
    if "heal_wait" in all_[cur]:
        current["heal_wait"] = all_[cur]["heal_wait"]  # Keep the old value only in the saved profile.
    all_[cur] = current
    if what == "new":
        name = profile_name_ok(name, all_)
        if len(all_) >= 12:
            raise ValueError("12 profiles at most")
        all_[name] = profile_now()
        cfg_set({"profiles": all_, "profile": name})
        say(f"Profile '{name}' made (a copy of '{cur}'). It is the one in use now.")
    elif what == "use":
        if name not in all_:
            raise ValueError("no such profile")
        if name != cur:
            cfg_set(dict(apply_profile_options(all_[name]), profiles=all_, profile=name))
            old_farm()
            say(f"Profile: '{name}'.")
    elif what == "rename":
        new = profile_name_ok(new, [n for n in all_ if n != cur])
        all_ = {(new if n == cur else n): p for n, p in all_.items()}
        cfg_set({"profiles": all_, "profile": new})
    elif what == "delete":
        if len(all_) < 2:
            raise ValueError("this is the only profile")
        all_.pop(cur)
        nxt = next(iter(all_))
        cfg_set(dict(apply_profile_options(all_[nxt]), profiles=all_, profile=nxt))
        old_farm()
        say(f"Profile '{cur}' deleted. Now on '{nxt}'.")
    else:
        raise ValueError("unknown")


def health_rows(cfg):
    h, d = C.HEALTH, C.DISCORD
    dog = int(float(cfg.get("watchdog_min", 15) or 0))
    rows = [{"name": "Stuck watchdog", "state": "ok" if dog and cfg.get("rejoin_on") else "off",
             "text": (f"on · {dog} min" + (f" · fixed {h['watchdog']}" if h["watchdog"] else "")) if dog and cfg.get("rejoin_on")
             else "off" if not dog else "needs Auto rejoin"},
            {"name": "Discord commands", "state": {"ok": "info", "off": "off"}.get(d["state"], d["state"]),
             "text": (d["text"] + (f" · {d['last_cmd']} {int((time.time() - d['last']) // 60)} min ago" if d["last"] else ""))}]
    if h["rejoins"] or h["queue_rescues"]:
        rows.append({"name": "Rejoined", "state": "ok", "text": f"{h['rejoins']}x this session"
                     + (f" · {h['queue_rescues']} fresh starts of the queue" if h["queue_rescues"] else "")})
    if C.TEXT_BIG["row"] >= 2:                  # (v85)
        rows.append({"name": "Roblox text size", "state": "warn", "text": "bigger than normal. In Roblox: Esc > Settings > Text Size > the smallest"})
    if C.LATE["count"]:
        rows.append({"name": "Keys fired late", "state": "warn", "text": f"{C.LATE['count']}x: the PC was busy"})
    return rows


def user_cfg():
    """config.json as saved (not merged with the built-in settings), read at most every 2 s."""
    if time.time() - USER["at"] > 2:
        USER["cfg"], USER["at"] = (C.load_user_config() or {}), time.time()
    return USER["cfg"]


def checks():
    """The startup checks, looked at again every 15 s (Roblox may have been opened or resized since)."""
    if time.time() - CHECKS["at"] > 15:
        try:
            CHECKS["list"] = [{"name": n, "state": st, "text": t} for n, st, t in C.startup_checks()]
        except Exception as exc:
            CHECKS["list"] = [{"name": "Checks", "state": "warn", "text": f"couldn't run ({type(exc).__name__})"}]
        try:
            CHECKS["scale"] = C.scale_wrong()
        except Exception:
            CHECKS["scale"] = None
        CHECKS["at"] = time.time()
    return CHECKS["list"]


# A thank-you at the top of "What's new" (XinRosa, Dec 9): version -> (the big line, the line under it)
THANKS = {}
# v43 (XinRosa, Dec 11: "on the next update on whats new ... have a big, I mean very big, JOIN THE NEW SERVER
# https://discord.gg/kCBY9p6Y9z. Link is clickable", and right after: "one in english and one in portgues"):
# version -> (the very big lines, English then Portuguese; the link under them; its name in OPEN_LINKS). Shown at
# the very top of "What's new", once, like the thank-you.
NEW_SERVER = (["JOIN THE NEW SERVER", "ENTRE NO NOVO SERVIDOR"], "https://discord.gg/kCBY9p6Y9z", "server")
JOIN = {43: NEW_SERVER, 44: NEW_SERVER, 45: NEW_SERVER, 46: NEW_SERVER, 47: NEW_SERVER, 48: NEW_SERVER, 49: NEW_SERVER, 50: NEW_SERVER, 51: NEW_SERVER, 52: NEW_SERVER, 53: NEW_SERVER, 54: NEW_SERVER, 55: NEW_SERVER, 56: NEW_SERVER, 57: NEW_SERVER, 58: NEW_SERVER, 59: NEW_SERVER, 60: NEW_SERVER, 61: NEW_SERVER, 62: NEW_SERVER, 63: NEW_SERVER, 64: NEW_SERVER, 65: NEW_SERVER, 66: NEW_SERVER, 67: NEW_SERVER, 68: NEW_SERVER, 69: NEW_SERVER, 70: NEW_SERVER, 71: NEW_SERVER, 72: NEW_SERVER, 75: NEW_SERVER, 76: NEW_SERVER}
# v44 (XinRosa, Dec 11: "I want the JOIN NEW SERVER ... for the next few updates. I'll tell you when to remove it. Not
# everyone joined"): the big box is on EVERY "What's new" from now on, whatever the version, until she says to take it
# off. To take it off: set this to None (the versions listed in JOIN above then decide again).
JOIN_EVERY_UPDATE = NEW_SERVER


def first_look():
    """Which welcome the page shows: "wizard" for a brand-new folder, "new" (What's new) once after an update."""
    user = user_cfg()
    v = version()
    if STATE.get("wizard") and not user.get("setup_done"):
        return {"kind": "wizard", "v": v}      # (asked for again on the Guide page)
    if not user.get("setup_done") and not (set(user) - {"walk_scale", "auto_update", "update_url", "seen_version"}):
        STATE["wizard"] = True                 # (it stays up until finished, also once a setting is saved in it)
        return {"kind": "wizard", "v": v}
    seen = int(user.get("seen_version", 0) or 0)
    if seen < v and v in NOTES:
        # v41 (XinRosa, Dec 10, a folder last opened on V36 showing 51 lines: "feels like it repeated some old
        # stuff"): only this version's notes, not everything since the version last seen (the window's title
        # always said "What's new in version N").
        thanks = next((THANKS[ver] for ver in sorted(THANKS, reverse=True) if seen < ver <= v), None)
        join = JOIN_EVERY_UPDATE or next((JOIN[ver] for ver in sorted(JOIN, reverse=True) if seen < ver <= v), None)
        # v82 to v89: V81 to V88 were out for a day or two at most: who never saw their notes gets them under these
        vers = [v] + [n for n in (88, 87, 86, 85, 84, 83, 82, 81) if v == 89 and seen < n]
        return {"kind": "new", "v": v, "thanks": thanks, "join": join, "notes": [x for n in vers for x in NOTES[n]],
                "notes_pt": [x for n in vers for x in NOTES_PT.get(n, NOTES[n])]}
    return None


def history(brain):
    """This session's raids as a row of w / l (the last 24) and the gems gained, sampled once a minute."""
    if brain is not None:
        w, l = brain.session.get("wins", 0), brain.session.get("losses", 0)
        if w < HIST["w"] or l < HIST["l"]:
            HIST["raids"] = ""                                    # (the stats were reset)
        else:
            HIST["raids"] = (HIST["raids"] + "w" * (w - HIST["w"]) + "l" * (l - HIST["l"]))[-24:]
        HIST["w"], HIST["l"] = w, l
    if C.SGEMS.get("last") is not None:            # (this session's gems: raids, Geto and the gem farm together)
        gained = max(0, C.SGEMS["gained"])
        if HIST["gems"] and gained < HIST["gems"][-1]:
            HIST["gems"] = []                                     # (a new count started)
        if not HIST["gems"] or time.time() - HIST["gt"] >= 60:
            HIST["gems"], HIST["gt"] = (HIST["gems"] + [gained])[-40:], time.time()
    return {"raids": HIST["raids"], "gems": HIST["gems"]}


def playing(brain, cfg, stage):
    """Curse City, for the dashboard: the path in use and where its parts are (read only, nothing is changed)."""
    key = path_key(cfg)
    name = key[3:] if key.startswith("my:") else (C.BUILTIN_PATHS.get(key) or C.BUILTIN_PATHS[C.DEFAULT_PATH])[0]
    if getattr(brain, "raid_kind", "curse") in C.logic.RAID_SECTIONS:
        # (a raid with paths of its own: the Curse City choice doesn't apply)
        name = brain.raid_label() + " · " + brain.raid_path_name(brain.raid_kind)
    out = {"path": name, "part": None, "of": None, "state": None}
    parts, i, end = getattr(brain, "timeline", None), getattr(brain, "tl_i", 0), getattr(brain, "tl_end", None)
    if stage == "boss":
        out["state"] = "boss"
    elif isinstance(stage, int) and parts:
        n = len(parts)
        if i and end is not None and C.mono() < end:
            out.update(part=i, of=n, state="playing")
        elif i < n:
            out.update(part=i + 1, of=n, state="next", gate=parts[i].get("gate"),
                       skull=C.logic.part_by_skull(parts[i], getattr(brain, "raid_kind", "curse")))
        else:
            out.update(part=n, of=n, state="done")
    return out


def snapshot(since):
    drain_log()
    brain = C.SHARED.get("brain")
    cfg = C.SHARED.get("cfg") or {}
    stats = C.SHARED.get("stats") or {}
    on = bool(C.ENABLED)
    if on and STATE["run_since"] is None:
        STATE["run_since"] = time.time()
    elif not on:
        STATE["run_since"] = None
    kind, text = status()
    out = {
        "v": version(), "ready": bool(C.SHARED.get("ready")), "enabled": on, "farming": bool(C.FARMING),
        "defense": bool(C.DEFENSE["on"]), "defense_step": C.DEFENSE["step"],
        "defense_progress": C.defense_queue_status(), "defense_today": C.defense_today(),
        "defense_stats": C.DEFENSE_STATS.snapshot(),
        "busy": bool(C.DEFENSE["on"] or C.REJOINING["on"] or C.GETO["on"] or C.QUEUE["on"] or C.AUTORAID["on"] or C.GOTO["on"]
                     or C.RESET["on"]),
        "status": kind, "status_text": text,
        "queue": {"on": bool(C.QUEUE["on"]), "i": C.QUEUE.get("i"),
                  "steps": [dict(s, name=C.step_name(s)) for s in C.queue_list(cfg)],
                  # (Auto raid runs its own two steps on the queue's loop: "steps" stays your queue)
                  "auto": bool(C.QUEUE["on"] and C.QUEUE.get("auto")),
                  # (F4 itself has no name of its own: "Auto raid" + what it does until xx:00, for the dashboard)
                  "label": ((C.QUEUE.get("label") or ("My plan \u00b7 " + C.WINS_OUT_NAMES[C.wins_out(cfg)]
                                                      if C.QUEUE.get("auto") else None)) if C.QUEUE["on"] else None),
                  "run": [dict(s, name=C.step_name(s)) for s in (C.QUEUE.get("steps") or [])]},
        "runs": 0, "all_raids": stats.get("raids", 0), "runtime": int(time.time() - STATE["run_since"]) if on else None,
        "last": None, "stage": None, "session": wl_numbers({}), "all": wl_numbers(stats),
        "clock": {"raid": None, "avg": None}, "area": None, "tier": None, "raid": None, "playing": None,
        "paused": bool(C.PAUSE["on"]), "autoraid": bool(C.AUTORAID["on"]), "gemtrip": bool(C.GOTO["on"]),
        "keys": dict({name: C.hotkey_name(name) for name in C.HOTKEYS}, capture=STATE["capture"],
                     note=STATE["capture_note"]),
        "key_labels": {name: v[0] for name, v in C.HOTKEYS.items()},
        "ant_paths": [{"key": k, "name": v[0]} for k, v in C.logic.ANT_PATHS.items()],
        # (v30: every raid's list: its built-in paths, then your own made for that raid)
        "raid_paths": {r: [{"key": k, "name": v[0], "mine": False} for k, v in C.logic.raid_builtin_paths(r).items()]
                       for r in C.logic.RAID_SECTIONS},
        # (v55: the Holiday Raid's list: its three built-in paths, then your own made for it)
        "holiday_paths": [{"key": k, "name": v[0], "mine": False} for k, v in C.HOLIDAY_PATHS.items()]
                         + [{"key": "my:" + n, "name": n, "mine": True} for n, p in C.my_paths().items()
                            if isinstance(p, dict) and p.get("raid") == "holiday"],
        "paths": [{"key": k, "name": v[0], "mine": False} for k, v in C.BUILTIN_PATHS.items()],
        "segments": own_paths(cfg),
        "rec": {"armed": list(C.REC["armed"]) if C.REC["armed"] else None, "on": bool(C.REC["on"]),
                "secs": round(time.perf_counter() - C.REC["t0"], 1) if C.REC["on"] else 0, "count": C.REC["count"],
                "last": C.REC["last"]},
        # (v45: Watch only runs as a job of its own, like a path test, but isn't one for the path editor)
        "ptest": bool(C.PTEST["on"]) and not C.WATCH["on"], "checks": checks(), "scale_wrong": CHECKS["scale"], "ui_icons": C.ui_icons_wrong(), "mouse_off": C.mouse_wrong(), "first": first_look(),
        "watch": {"on": bool(C.WATCH["on"]), "n": C.WATCH["n"], "keys": C.WATCH["keys"], "last": C.WATCH["last"],
                  "secs": round(time.perf_counter() - C.WATCH["t0"]) if C.WATCH["on"] else 0},
        "free": {"on": bool(C.FREE_REC["on"]), "count": C.FREE_REC["count"], "last": C.FREE_REC["last"],
                 "secs": round(time.perf_counter() - C.FREE_REC["t0"], 1) if C.FREE_REC["on"] else 0,
                 "text": C.FREE_REC["text"], "file": C.FREE_REC["file"]},
        "health": health_rows(cfg), "profile": profiles()[0], "profiles": list(profiles()[1]),
        "reader": {"use": C.READER["use"], "state": C.READER["state"], "note": reader_note(),
                   "pictures": bool(C.picture_first()),       # (v68: Fastest: Fast + pictures)
                   "comparing": bool(C.READER["comparing"]),
                   "lang_ask": reader_lang_ask(),
                   "lang_job": dict(C.READER["lang_job"]), "check": dict(C.READER["check"]),
                   "switched": (cfg.get("reader_switched") if isinstance(cfg.get("reader_switched"), dict)
                                and cfg.get("reader") in ("fast", "fastest") else None)},
        "camps": {"sets": {n: len(p) for n, p in C.camp_sets().items()}, "use": cfg.get("camp_set"),
                  "old": bool(user_cfg().get("camps")) if not C.camp_sets() else False,
                  "setup": None if C.CAMP_SETUP.get("i") is None else
                  {"i": C.CAMP_SETUP["i"], "n": len(C.CAMP_SETUP.get("order") or []), "set": C.CAMP_SETUP.get("set")}},
        "cfg": clean_cfg(cfg), "log_seq": STATE["seq"],
        "log": [list(x) for x in LOG if x[0] > since][-400:],
    }
    if brain is not None:
        stage = brain.stage
        out["stage"] = 3 if stage == "boss" else (min(stage, 3) - 1 if isinstance(stage, int) and stage >= 1 else None)
        out["stage"] = out["stage"] if on else None
        out.update(runs=brain.runs, last=brain.last_run_seconds, session=wl_numbers(brain.session))
        total = getattr(brain, "raid_total", None)
        out["raid"] = brain.raid_label() if on and total in (3, 4) else None
        started, d = getattr(brain, "run_started", None), brain.session
        avg = d["raid_secs"] / d["timed"] if d.get("timed") else (
            stats["raid_secs"] / stats["timed"] if stats.get("timed") and stats.get("raid_secs") else None)
        out["clock"] = {"raid": max(0, int(C.mono() - started)) if on and started is not None else None,
                        "avg": int(avg) if avg else None}
        area = (C.SHARED.get("hud") or {}).get("area") if on else None
        out["area"] = list(area[:2]) if area else None
        out["tier"] = getattr(brain, "last_tier", None) if on and total in (3, 4) else None
        if on and total in (3, 4) and not out["tier"] and C.ENTERED["raid"] == out["raid"]:
            out["tier"] = C.ENTERED["tier"]      # (Auto raid went in: known before the first results screen)
        out["playing"] = playing(brain, cfg, stage) if on and total in (3, 4) else None
    out["hist"] = history(brain)
    rate, gained = C.gems_display()
    out["gems"] = {"rate": rate, "gained": gained, "total": C.SGEMS.get("last")}
    due = C.GETO_INFO.get("due")
    out["geto"] = {"kills": C.GETO_INFO.get("kills", 0), "back_in": max(0, int(due - C.mono())) if due else None}
    due = C.PRES_INFO.get("due")
    try:
        out["plan"] = C.plan_view(cfg)              # (v81: My plan: what is on, what comes next)
        out["plan_queue"] = C.plan_view(cfg, queue=True)["next"] if not out["plan"]["on"] else None
    except Exception as exc:
        out["plan"] = out["plan_queue"] = None
        if not STATE.get("plan_told"):
            STATE["plan_told"] = True
            C.log(f"!! My plan can't be shown ({type(exc).__name__}: {exc})")
    out["president"] = {"kills": C.PRES_INFO.get("kills", 0), "back_in": max(0, int(due - C.mono())) if due else None}
    out["souls"] = {}                               # (v88: Soul Captain, Hollow Prince)
    for key in C.CAP_BOSSES:
        secs = C.CAP_INFO[key]["secs"]
        out["souls"][key] = dict(C.captain_total(key), today=C.captain_today(key), avg=round(sum(secs) / len(secs)) if secs else None)
    st = C.tower_today()        # (v64: the Elemental Tower tab's line: today's claims and tired teams)
    out["tower"] = {"left": st["left"], "tired": list(st["tired"]), "off": C.tower_off_now()}
    out["dungeon"] = C.dun_state()
    if any((on, C.FARMING, out["busy"])):          # (v85: how long it has been running, whatever it plays)
        STATE["since"], STATE["since_seen"] = STATE.get("since") or time.time(), time.time()
    elif time.time() - (STATE.get("since_seen") or 0) > 5:
        STATE["since"] = None
    out["since"] = int(time.time() - STATE["since"]) if STATE.get("since") else None
    try:
        out["now"] = C.now_card(cfg)                # (v85: how far it is, for the Dashboard)
    except Exception:
        out["now"] = None
    out["opener"] = C.opener_state() if cfg.get("discord_open") else None       # (v85)
    farm = C.SHARED.get("farm") or {}
    out["farm"] = {"camps": farm.get("done", 0), "resets": farm.get("resets", 0),
                   "afk": C.afk_mode(), "boss": C.active_boss_name() if C.afk_mode() else None} if C.FARMING else None
    return out


# --- what the page asks the bot to do -----------------------------------------------------------------------------

def say(msg):
    C.log(msg)


def cfg_set(changes):
    cfg = C.SHARED.get("cfg")
    if cfg is not None:
        cfg.update(changes)
    C.save_user_config(changes)
    USER["at"] = 0.0


def num(value, lo, hi, what, kind=int):
    try:
        v = kind(float(str(value).replace(",", ".") or 0))
    except (TypeError, ValueError):
        raise ValueError(f"{what}: a number, {lo} to {hi}") from None
    if not lo <= v <= hi:
        raise ValueError(f"{what}: {lo} to {hi}")
    return v


def stop_all():
    """The Stop button: whatever runs (like its own key would)."""
    if C.DEFENSE["on"]:
        if C.DEFENSE.get("queued"):
            C.QUEUE["stop"] = True
        C.STOP.set()
        return
    if C.RESET["on"]:
        C.RESET["cancel"] = True             # (also while Reset Character still waits for the macro to let go)
    if C.REJOINING["on"] or C.GETO["on"] or C.QUEUE["on"]:
        say("Stop pressed: stopping the " + ((C.QUEUE.get("label") or "auto raid") if C.QUEUE["on"] and C.QUEUE.get("auto") else
                                            "queue" if C.QUEUE["on"] else "rejoin" if C.REJOINING["on"]
                                            else C.BOSS_NOW["name"] + " trip") + ".")
        C.QUEUE["stop"] = C.QUEUE["on"]
        C.STOP.set()
    elif C.AUTORAID["on"] or C.GOTO["on"] or C.RESET["on"]:
        C.STOP.set()
    elif C.ENABLED:
        C.STOP.set()
        C.F7_PRESSED.set()
    elif C.FARMING:
        C.STOP.set()
        C.FARM_PRESSED.set()
    elif C.WATCH["on"]:                  # (v45: Watch only: Stop ends and saves it, like its own button)
        C.watch_stop()


def later(fn, secs=0.3):
    """(a moment after the click, so the mouse is off the button and the window isn't mid-click)"""
    threading.Timer(secs, lambda: None if C.DEFENSE["on"] else fn()).start()


def roblox_front():
    """Started from the window: bring Roblox to the front, so the bot's keys land there. (You are not locked in:
    click the bot's window again any time, e.g. to press Stop.)"""
    def go():
        try:
            hwnd = C.find_roblox_window()
            if hwnd:
                C.focus(hwnd)
        except BaseException:       # (Stopped, or Windows saying no: never a reason to break the start)
            pass
    threading.Timer(0.15, go).start()


def act_start(what):
    if not C.SHARED.get("ready"):
        raise ValueError("still loading the screen reader")
    if C.REJOINING["on"] or C.GETO["on"] or C.QUEUE["on"] or C.AUTORAID["on"] or C.GOTO["on"]:
        raise ValueError("something is running: press Stop first")
    if C.DEFENSE["on"]:
        raise ValueError("Stop Defense first.")
    if what == "defense":
        C.start_defense()
        return
    if what in ("raid", "autoraid") and not C.ENABLED and C.reader_question_open():
        # (v46: as F7 / F4 themselves: not while the question about Windows' English reading pack is open)
        raise ValueError("answer the question about Windows' English reading pack first (Install, or Not now)")
    if what == "raid":            # F7: the raid bot (you start the raid yourself)
        if C.FARMING:
            raise ValueError("the gem farm is on: press Stop first")
        if not C.ENABLED:
            C.reset_again()         # (v86: the raid macro goes on with My plan when its raids are done)
            later(C.F7_PRESSED.set)
    elif what in ("queue", "autoraid"):      # F5 / F4
        if (C.ENABLED or C.FARMING) and not C.raid_macro_paused():        # (v87: only paused: it is turned off by itself)
            raise ValueError("stop the raid macro / gem farm first")
        if what == "queue" and not C.queue_list(C.SHARED.get("cfg") or {}):
            raise ValueError("the queue has no steps yet: add one on the Queue page")
        later(C.start_queue if what == "queue" else C.start_auto_raid_test)
    elif what == "gemtrip":       # F6 (v71; it was End)
        if (C.ENABLED or C.FARMING) and not C.raid_macro_paused():
            raise ValueError("stop the raid macro / gem farm first")
        later(C.start_gem_trip)
    elif what == "farm":          # F6
        if C.ENABLED:
            raise ValueError("the raid macro is on: press Stop first")
        if not C.FARMING:
            later(C.FARM_PRESSED.set)
    else:
        raise ValueError("unknown start")
    if not C.running_now():
        # Clear the old account choice before the delayed focus callback.
        C.manual_client()
    roblox_front()


def loot_num(cfg, key):
    """The Loot team's / the Main team's number as saved: 1 to 10, or 0."""
    try:
        n = int((cfg or {}).get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0
    return n if 1 <= n <= C.TEAM_MOST else 0


def save_group(name, v):
    """One group of settings from the page, checked like the old window's Apply did. Raises ValueError(reason)."""
    cfg = C.SHARED.get("cfg") or {}
    if name == "defense_path":
        if v.get("defense_path") not in ("default", "spawn25"):
            raise ValueError("Choose a Defense path.")
        cfg_set({"defense_path": v["defense_path"]})
        return
    if name == "defense_cards":
        if isinstance(v.get("defense_card_order"), str):
            v = dict(v, defense_card_order=v["defense_card_order"].split(","))
        order = C.logic.defense_card_order(v)
        if v.get("defense_card_order") != order or type(v.get("defense_priority_on")) is not bool:
            raise ValueError("Use each Defense card once.")
        cfg_set({"defense_priority_on": v["defense_priority_on"], "defense_card_order": order})
        return
    if name == "defense":
        most = str(v.get("defense_idle_max", C.defense_idle_most(cfg))).strip()
        if not most.isdecimal() or int(most) > 999:
            raise ValueError("Defense runs a day: a number from 0 to 999.")
        team = str(v.get("defense_team", C.defense_team(cfg))).strip() or "0"          # (v85)
        if not team.isdecimal() or int(team) > C.TEAM_MOST:
            raise ValueError(f"Team: Off, or a team from 1 to {C.TEAM_MOST}")
        if int(team) != C.defense_team(cfg):
            C.OWN_TEAM.pop(int(team), None)     # (picked by hand: tried at once)
            say("Defense: " + (f"team {int(team)}, your Main team comes back after it" if int(team) else "your Main team"))
        cfg_set({"defense_idle": v.get("defense_idle") is True, "defense_idle_max": int(most), "defense_team": int(team)})
        return
    if name in C.CAP_BOSSES:            # v88: Soul Captain, Hollow Prince on My plan
        most = str(v.get(name + "_kills", C.captain_most(name, cfg))).strip()
        if not most.isdecimal() or int(most) > 999:
            raise ValueError("Kills a day: a number from 0 to 999.")
        on = v.get("plan_" + name) is True
        cfg_set({"plan_" + name: on, name + "_kills": int(most)})
        if on:
            C.captain_later_off()                   # (switched by hand: tried at once, whatever went wrong before)
            if cfg.get("wins_out") == "stay":       # (waiting on the results screen would leave no time for him)
                save_group("wins_out", {"wins_out": "gems"})
        return
    if name == "tier":
        raid = v.get("auto_raid", cfg.get("auto_raid", "curse"))
        if raid not in C.logic.RAID_NAMES:
            raise ValueError("no such raid")
        was, changes, problem = C.raid_choice(cfg), {"auto_raid": raid}, None
        fast = bool(v.get("fast_cards", cfg.get("fast_cards")))
        if fast != bool(cfg.get("fast_cards")):
            changes["fast_cards"] = fast
            say("Fast Cards Pick: " + ("on: once a stage's path is played, it clicks the right card's place and "
                                       "Next Stage's place very fast until the next stage loads (a random card)"
                                       if fast else "off: cards are picked from your list again"))
        game_auto = bool(v.get("auto_raid_game", cfg.get("auto_raid_game")))
        if game_auto != bool(cfg.get("auto_raid_game")):        # (v70)
            changes["auto_raid_game"] = game_auto
            say("Auto Raid (the game's): " + ("on: Auto raid and the Queue start the game's Auto Raid on your raid's tier "
                                              "(played once first when that tier isn't cleared solo yet)"
                                              if game_auto else "off: the macro plays your raids itself and clicks Retry"))
        h_was = C.game_auto_on(cfg, "holiday")                  # (v85: the Holiday Raid has a switch of its own; once one of the two is changed, both are kept as they are)
        h_game = v["holiday_game"] if isinstance(v.get("holiday_game"), bool) else h_was
        if "auto_raid_game" in changes or h_game != h_was:
            changes["holiday_game"] = h_game
        if h_game != h_was:
            say("Holiday Raid: " + ("played by the game's Auto Raid: one win is kept, only Small Chests, no Loot team (played once by the macro first when that tier "
                                    "isn't cleared solo yet)" if h_game else "played by the macro, all its wins"))
        first = bool(v.get("holiday_first", cfg.get("holiday_first")))
        if first != bool(cfg.get("holiday_first")):             # (v46)
            changes["holiday_first"] = first
            say("Holiday Raid first: " + ("on: with Auto raid, whenever its wins are available (25 a day) the Holiday Raid is "
                                          "played until none are left, then your raids and gem farm go on"
                                          if first else "off"))
        coin = bool(v.get("holiday_coin", cfg.get("holiday_coin")))
        if coin != bool(cfg.get("holiday_coin")):               # (v50)
            changes["holiday_coin"] = coin
            say("Coin Farm: " + ("on: started with the Auto raid key (Holiday Raid picked) or the raid macro's key inside "
                                 "a Holiday Raid, the macro leaves with Forfeit when the boss stage is there and goes in "
                                 "again. The boss is never killed, so no win is used, and it goes on until you stop it. "
                                 "A queue and Holiday Raid first play the Holiday Raid the normal way" if coin else
                                 "off: the Holiday Raid's boss is fought again"))
        # (v55: the line above stood under the path's "if" since v51: Coin Farm was saved as always, but its line in
        #  the log came when the path was changed instead of when the switch was)
        after = str(v.get("holiday_after", C.holiday_after_wins(cfg)) or "")
        if after in C.logic.HOLIDAY_AFTER and after != C.holiday_after_wins(cfg):     # (v62)
            changes["holiday_after"] = after
            say("Holiday Raid, after its 25 wins: " + ("your raids: the first raid of your priority list, 15 wins, "
                                                        "then the gem farm until xx:00, until its wins refill"
                                                        if after == "raids" else "the gem farm until its wins refill"))
        hpath = str(v.get("holiday_path", C.holiday_path(cfg)) or "1")
        if hpath != C.holiday_path(cfg) and (hpath in C.HOLIDAY_PATHS or C.holiday_mine(cfg, hpath) is not None):
            changes["holiday_path"] = hpath     # (v51: the Holiday Raid's path; v55: one of your own too)
            say(f"Holiday Raid path: {C.holiday_path_name(dict(cfg, holiday_path=hpath))} (played from the next Holiday Raid on)")
        for kind, key in C.logic.RAID_TIER_KEYS.items():        # (v28: every raid's tier box is on the page)
            try:
                changes[key] = num(v.get(key, cfg.get(key, 1)), 1, 30, C.logic.RAID_NAMES[kind] + " tier")
            except ValueError as exc:
                problem = problem or exc
        cfg_set(changes)                  # the raid picked is always saved: the page shows that raid's rows at once
        now = C.raid_choice(C.SHARED.get("cfg") or {})
        if now[:2] != was[:2]:
            say(f"Auto raid: {now[2]} Tier {now[1]}" + (": from the next raid" if C.ENABLED else ""))
        if problem:
            raise problem
    elif name == "raid_priority":
        want = v.get("raid_priority")
        # (v46: the raid menu's raids, RAID_ORDER: the Holiday Raid has its own gate and is never on this list)
        if not isinstance(want, list) or sorted(want) != sorted(C.logic.RAID_ORDER):
            raise ValueError("the list needs every raid once")
        if want != C.logic.raid_priority(cfg):
            cfg_set({"raid_priority": list(want)})
            say("Raid priority (when your raid isn't in the raid menu): "
                + " > ".join(C.logic.RAID_NAMES[r] for r in want))
    elif name == "queue_opts":
        # (v63: the Geto wait setting is gone: the macro goes by his timer, see champions.geto_soon)
        requested = C.logic.queue_private_enabled(v)
        if requested and not cfg.get("rejoin_link"):
            # v40 (a user's screenshot, Dec 9: the switch looked on with a small red line under it, the macro just
            # pressed Return after his raids): the page puts the switch back to off, and the line says what to do.
            cfg_set({"queue_private": False})
            raise ValueError("Not switched on: there is no server link yet. Paste your private server's link on the "
                             "Rejoin page first, then turn this on again.")
        cfg_set({"queue_private": requested})
    elif name == "chests":
        if v.get("chests") not in ("both", "small"):
            raise ValueError("chests: both or small")
        small = bool(v.get("keys_small", cfg.get("keys_small", True)))     # (v36: the switch under Both chests)
        was = C.logic.big_chest_raids(cfg)                                       # (v46: the raids ticked for the big chest)
        big = [r for r in C.logic.BIG_CHEST_RAIDS if bool(v.get(f"big_{r}", r in was))]
        keep = bool(v.get("keep_big", cfg.get("keep_big")))        # (v85)
        if keep and v["chests"] == "both" and not (cfg.get("keep_big") and cfg.get("chests") == "both"):
            C.big_fresh()
        cfg_set({"chests": v["chests"], "keys_small": small, "keep_big": keep, "big_chest_raids": big})
        where = ("" if len(big) == len(C.logic.BIG_CHEST_RAIDS) else
                 " The big chest only in: " + ", ".join(C.logic.RAID_NAMES[r] for r in big) + " (Small chest in the other raids)."
                 if big else " But no raid is ticked for the big chest: no chest is opened anywhere.")
        say("Chests: " + ("both chests (E after the boss)" + (", Small chest by itself when out of raid keys" if small
                                                             else ", stays on Both chests when out of raid keys")
                          + (". Keep raiding for Big Chests is on" if keep else "") + "." + where if v["chests"] == "both" else "small chest only"))
    elif name == "farm_mode":
        if v.get("farm_mode") not in FARM_NAMES:
            raise ValueError("unknown farm")
        if C.FARMING:
            raise ValueError(f"stop the farm ({C.hotkey_name('farm')}) before changing the farm")
        cfg_set({"farm_mode": v["farm_mode"]})
        say(f"{C.hotkey_name('farm')} now runs: " + FARM_NAMES[v["farm_mode"]])
    elif name == "farm_team":
        if C.running_now():
            raise ValueError("stop the macro before changing teams")
        raw = str(v.get("farm_team", ""))
        if raw not in {str(k) for k in range(11)}:
            raise ValueError("Off, or team 1 to 10")
        cfg_set({"farm_team": int(raw)})
        say("Gem farm team: " + (f"team {raw}. The Main team goes back on before raids." if raw != "0" else "off"))
    elif name == "gem_spot":
        if v.get("gem_spot") not in GEM_SPOTS:
            raise ValueError("unknown farm")
        if v["gem_spot"] != C.gem_spot() or cfg.get("gem_spot") != v["gem_spot"] or not cfg.get("gem_spot_v71"):
            if C.running_now():
                raise ValueError("stop the macro before changing the farm")
            cfg_set({"gem_spot": v["gem_spot"], "gem_spot_v71": True})     # (v71: a choice from V71 on: kept)
            say(f"Auto gem farm ({C.gem_key_name()} and the queue) now does: " + GEM_SPOTS[v["gem_spot"]])
    elif name == "gem_geto":
        cfg_set({"gem_geto": bool(v.get("gem_geto"))})
        say("During the queue's gem farm, Geto " + ("goes first when he is back" if v.get("gem_geto") else "is left alone"))
    elif name == "gem_president":
        cfg_set({"gem_president": bool(v.get("gem_president"))})
        say("During the queue's gem farm, The President " + ("goes first when he is back" if v.get("gem_president")
                                                               else "is left alone"))
    elif name == "ability_off":     # v44: auto ability off for these unit slots, after the macro's own team switch
        want = [n for n in range(1, C.ABILITY_SLOTS + 1) if v.get(f"ability_off_{n}") is True]
        if want != C.ability_slots(cfg):
            cfg_set({"ability_off": want})
            say("After the macro's own team switch, auto ability is " + (
                f"turned off for slot{'s' if len(want) > 1 else ''} {', '.join(str(n) for n in want)}" if want
                else "left as the game sets it"))
    elif name == "tower":         # (v64: the Elemental Tower tab)
        teams = []
        for n in (1, 2, 3):
            try:
                tm = int(v.get(f"tower_team{n}", 0) or 0)
            except (TypeError, ValueError):
                tm = -1
            if not 0 <= tm <= C.TEAM_MOST:
                raise ValueError(f"pick Off or a team from 1 to {C.TEAM_MOST}")
            if tm:
                if tm in teams:
                    raise ValueError(f"team {tm} is picked twice")
                teams.append(tm)
        floor = num(v.get("tower_floor", 41), 2, 50, "the floor to Forfeit at")
        order = v.get("tower_order", "holiday")
        if order not in ("holiday", "tower"):
            raise ValueError("Holiday Raid first or Elemental Tower first")
        try:
            after = int(v.get("tower_after", 0) or 0)
        except (TypeError, ValueError):
            after = -1
        if not 0 <= after <= C.TEAM_MOST:
            raise ValueError(f"pick your Main team or a team from 1 to {C.TEAM_MOST}")
        on = bool(v.get("tower_on"))
        if on and not teams:
            raise ValueError("pick at least one team first")
        cfg_set({"tower_on": on, "tower_teams": teams, "tower_floor": floor, "tower_order": order, "tower_after": after})
        say("Elemental Tower: " + ("on" if on else "off") + (f", teams {', '.join(str(x) for x in teams)}" if teams else
                                                               ", no team picked")
            + (f", Forfeit at floor {floor}" if floor < 50 else ", each run until it is lost")
            + (", before the Holiday Raid" if order == "tower" else ", after the Holiday Raid")
            + f", then team {after if after else C.tower_cfg()[2]} goes on")
    elif name == "dungeon":         # (v83: the Dungeons tab)
        rank = v.get("dungeon_rank", "E")
        try:
            runs = int(str(v.get("dungeon_runs", C.DUN_FULL)).strip())
        except ValueError:
            runs = -1
        if rank not in C.DUN_RANKS:
            raise ValueError("pick a rank")
        if not 0 <= runs <= 99:
            raise ValueError("Runs a day: a number from 0 to 99 (0 = no limit)")
        if rank != cfg.get("dungeon_rank", "E"):
            C.DUNGEON.update(row=0, drop=0, other=(0, 0))
        only = v.get("dungeon_redgate") is True
        try:
            team = int(str(v.get("dungeon_team", C.dungeon_team(cfg))).strip() or 0)          # (v85)
        except ValueError:
            team = -1
        if not 0 <= team <= C.TEAM_MOST:
            raise ValueError(f"Team: Off, or a team from 1 to {C.TEAM_MOST}")
        if team != C.dungeon_team(cfg):
            C.OWN_TEAM.pop(team, None)          # (picked by hand: tried at once)
        cfg_set({"dungeon_rank": rank, "dungeon_runs": runs, "dungeon_redgate": only, "dungeon_team": team})
        say(f"Dungeons: {rank}-Rank" + (f", {runs} runs a day" if runs else ", no limit of runs") + (", Red Gate only" if only else "")
            + (f", team {team}" if team else ""))
    elif name == "loot":          # (v46: the Loot team for the chests, and the Main team that goes back on)
        was = (loot_num(cfg, "loot_team"), loot_num(cfg, "main_team") or 1)
        try:
            loot, main = int(v.get("loot_team", was[0]) or 0), int(v.get("main_team", was[1]) or 0)
        except (TypeError, ValueError):
            loot = main = -1
        if not (0 <= loot <= C.TEAM_MOST and 1 <= main <= C.TEAM_MOST):
            raise ValueError(f"pick Off or a team from 1 to {C.TEAM_MOST} for the Loot team, and 1 to {C.TEAM_MOST} for the Main team")
        if loot and loot == main:
            raise ValueError("the Loot team and the Main team must be two different teams")
        if (loot, main) != was:
            cfg_set({"loot_team": loot, "main_team": main})
            say("Loot team: " + (f"team {loot} goes on after the boss, before the chests are opened, "
                                 f"and team {main}, your Main team, goes back on before Retry. Both chests: all "
                                 "raids and the Holiday Raid. Small chest: Curse City, Fire Clan, Ant Hive, Marines, Dead Man's Run and the Holiday Raid. Geto and The President: always."
                                 if loot else "off"))
    elif name == "team_swap":
        try:
            want = int(v.get("team_swap", 0) or 0)
        except (TypeError, ValueError):
            want = -1
        if not 0 <= want <= C.TEAM_MOST:
            raise ValueError(f"pick the next raid, or a team from 1 to {C.TEAM_MOST}")
        if want != C.team_swap_no(cfg):
            cfg_set({"team_swap": want})
            say("When a raid doesn't allow your team (No Vanguards): " + (
                f"the macro switches to team {want} and starts that raid again" if want
                else "the next raid on your raid priority list is played"))
    elif name == "wins_out":
        want = v.get("wins_out")
        if want not in C.WINS_OUT_NAMES:
            raise ValueError("pick Gem farm only, Geto + Gem farm, The President + Gem farm, both or Stay and Retry")
        if want != C.wins_out(cfg):
            cfg_set({"wins_out": want})
            say("F4 / F7, when the hour's wins are used: " + (
                "it stays on the results screen and clicks Retry when the wins are back" if want == "stay"
                else f"{C.WINS_OUT_NAMES[want]} until xx:00"))
    elif name == "street_reset":
        n = num(v.get("street_reset_kills") or 0, 0, 10 ** 6, "kills")
        if n and n < 4:
            raise ValueError("a number of kills (4 per camp), or 0 = nonstop")
        value = n if v.get("on") else 0
        cfg_set({"street_reset_kills": value})
        say(f"Street reset: every {n} kills ({n // 4} camps)" if value else "Street reset: off (farms nonstop)")
    elif name == "rejoin":
        wsec = num(v.get("rejoin_wait"), 5, 3600, "seconds")
        every = num(v.get("rejoin_every_min") or 0, 0, 1440, "reconnect every")
        dog = num(v.get("watchdog_min") or 0, 0, 240, "watchdog minutes")
        if dog and dog < 10:
            raise ValueError("watchdog: 0 (off), or 10 to 240 minutes")
        if every and every < 10:
            raise ValueError("reconnect every: 0, or 10 to 1440 min")
        link = v.get("rejoin_link")
        link = str(cfg.get("rejoin_link", "")) if link is None else str(link).strip()      # (None = not retyped)
        pw = v.get("rejoin_ram_password")
        pw = str(cfg.get("rejoin_ram_password", "")) if pw is None else str(pw).strip()
        on, via = bool(v.get("rejoin_on")), v.get("rejoin_via", "auto")
        account = str(v.get("rejoin_ram_account", "")).strip()
        if via not in ("auto", "ram") or v.get("rejoin_then", "same") not in ("same", "farm"):
            raise ValueError("unknown choice")
        removed = v.get("rejoin_link") == "" and bool(cfg.get("rejoin_link"))
        if removed:
            # v34 (XinRosa: "Remove" on the server link didn't remove it while "Rejoin after a disconnect" was on, it
            # only said "paste your private server link"): the link goes, and what needs it is switched off with it
            on = False
        if on and not C.rejoin_uri(link):
            raise ValueError("paste your server link (your private server's, or the game's page link roblox.com/games/...)")
        if on and via == "ram":
            if not account:
                raise ValueError("type your account name (as in Account Manager)")
            if "/games/" not in link:
                raise ValueError("Account Manager needs the long link (privateServerLinkCode=)")
        cfg_set({"rejoin_on": on, "rejoin_wait": wsec, "rejoin_link": link, "rejoin_then": v.get("rejoin_then", "same"),
                 "rejoin_every_min": every, "rejoin_via": via, "rejoin_ram_account": account,
                 "rejoin_ram_password": pw, "watchdog_min": dog})
        if removed:
            if cfg.get("queue_private"):
                cfg_set({"queue_private": False})
            say("Server link removed. Auto rejoin is off.")
            return
        say(f"Auto rejoin: on, {wsec}s after a disconnect, {C.REJOIN_VIA.get(via, '')}" if on else "Auto rejoin: off")
    elif name == "clicker":
        h, m, sec, ms = (num(v.get(k) or 0, 0, 10 ** 6, "interval") for k in
                         ("autoclick_h", "autoclick_m", "autoclick_s", "autoclick_msec"))
        total = ((h * 60 + m) * 60 + sec) * 1000 + ms
        n = num(v.get("autoclick_times") or 0, 0, 10 ** 9, "times") if v.get("repeat") == "times" else 0
        if total < 20 or (v.get("repeat") == "times" and n < 1):
            raise ValueError("interval at least 20 ms, times at least 1")
        cfg_set({"autoclick_ms": total, "autoclick_times": n})
        say(f"Auto clicker: every {total} ms, " + (f"{n} clicks" if n else "until stopped"))
    elif name == "webhook":
        url = v.get("webhook_url")
        url = str(cfg.get("webhook_url", "")) if url is None else str(url).strip()          # (None = not retyped)
        if url and not C.webhook_ok(url):
            raise ValueError("not a Discord webhook URL")
        n_r = max(1, num(v.get("webhook_raids") or 5, 1, 10 ** 6, "raids"))
        n_m = max(1, num(v.get("webhook_minutes") or 30, 1, 10 ** 6, "minutes"))
        mode = v.get("webhook_mode", "raids")
        if mode not in ("raids", "minutes"):
            raise ValueError("unknown choice")
        cfg_set({"webhook_url": url, "webhook_mode": mode, "webhook_raids": n_r, "webhook_minutes": n_m,
                 "webhook_shot": bool(v.get("webhook_shot")), "webhook_alerts": bool(v.get("webhook_alerts"))})
        say("Webhook: " + ("off (no URL)" if not url else f"every {n_r} raids" if mode == "raids"
                           else f"every {n_m} minutes"))
    elif name == "showcase":             # v84: the Showcase webhook: every message goes there too (C.showcase_hook)
        url = v.get("showcase_url")
        url = str(cfg.get("showcase_url") or "") if url is None else str(url).strip()       # (None = not retyped)
        if url and not C.webhook_ok(url):
            raise ValueError("not a Discord webhook URL")
        if url and C.webhook_same(url, cfg.get("webhook_url", "")):
            raise ValueError("this is your own webhook from above: make a new one in the showcase channel")
        cfg_set({"showcase_url": url})
        say("Showcase webhook: " + ("on: every message goes there too" if url else "off (no URL)"))
    elif name == "discord":
        token = v.get("discord_token")
        token = str(cfg.get("discord_token", "")) if token is None else str(token).strip()   # (None = not retyped)
        chan, owner = str(v.get("discord_channel") or "").strip(), str(v.get("discord_owner") or "").strip()
        on = bool(v.get("discord_on"))
        if token and (token.count(".") != 2 or len(token) < 50 or " " in token):
            raise ValueError("that doesn't look like a bot token (Developer Portal > your bot > Bot > Reset Token)")
        for label, value in (("channel ID", chan), ("your user ID", owner)):
            if value and not (value.isdigit() and 15 <= len(value) <= 21):
                raise ValueError(f"{label}: the long number (right-click > Copy ID, with Developer Mode on)")
        if on and not (token and chan and owner):
            raise ValueError("fill in the bot token, the channel ID and your user ID first")
        had = bool(cfg.get("discord_open"))
        helper = bool(v.get("discord_open")) if "discord_open" in v else had        # (v85)
        if helper and not on and not had:
            raise ValueError("Open from Discord works over your bot: switch on Answer my commands first")
        cfg_set({"discord_on": on, "discord_token": token, "discord_channel": chan, "discord_owner": owner, "discord_open": helper})
        say("Discord commands: " + ("on" if on else "off"))
        if helper != had:
            wrong = C.opener_sync(helper)
            if wrong:
                cfg_set({"discord_open": False})
                raise ValueError(wrong)
            say("Open from Discord: " + ("on. While the macro is closed, your panel has an Open button" if helper else "off"))
    elif name == "path" and v.get("raid") in C.logic.RAID_SECTIONS:
        # (v30: Fire Clan / Marines / Ant Hive each keep their own pick: a built-in path or one of your own)
        raid, key = v["raid"], str(v.get("path"))
        if key not in C.logic.raid_builtin_paths(raid):
            raise ValueError("no such path")
        cfg_set({C.logic.RAID_PATH_KEYS[raid]: key})
        say(C.logic.RAID_NAMES[raid] + ": " + C.path_label(key, raid) + (": from the next raid" if C.ENABLED else ""))
    elif name == "path":
        key = str(v.get("path"))
        if key not in C.BUILTIN_PATHS:
            raise ValueError("no such path")
        cfg_set({"path": key})
        say("Curse City: " + (C.BUILTIN_PATHS[key][0] if key in C.BUILTIN_PATHS else key[3:])
            + (": from the next raid" if C.ENABLED else ""))
    elif name == "style":
        style = v.get("ui_style") if isinstance(v, dict) else None
        if style not in ("classic", "anime", "anime_clean"):
            raise ValueError("unknown style")
        # Save just this preference. Leave the live style alone if the write fails.
        C.save_user_config({"ui_style": style})
        if C.SHARED.get("cfg") is not None:
            C.SHARED["cfg"]["ui_style"] = style
        USER["at"] = 0.0
    elif name == "looks":
        theme = v.get("ui_theme", "space")
        if theme not in ("space", "sakura", "ocean", "gold", "blood", "mint", "holiday"):     # (v43: "holiday" = the Holiday Theme, there for a limited time)
            raise ValueError("unknown theme")
        accent = str(v.get("ui_accent", "") or "")
        if accent and not (len(accent) == 7 and accent[0] == "#"
                           and all(c in "0123456789abcdefABCDEF" for c in accent[1:])):
            raise ValueError("colour: like #f472b6")
        cfg_set({"ui_theme": theme, "ui_accent": accent, "ui_effect": bool(v.get("ui_effect")),
                 "ui_reduce": bool(v.get("ui_reduce"))})
    elif name == "refpics":         # v37: "Save reference pictures" (shots\v38, for the faster reading)
        cfg_set({"ref_pics": bool(v.get("ref_pics"))})
    elif name in CHOICES:
        cfg_set({name:v.get(name) is True})
        say("Preference saved.")
    elif name == "use_hub":
        cfg_set({"use_hub": v.get("use_hub") is True})
        say("Game Hub preference saved for next start.")
    elif name == "window_snap":
        on = v.get("window_snap")
        if type(on) is not bool:
            raise ValueError("Choose On or Off.")
        cfg_set({"window_snap": on} if on else {"window_snap": False, "side": "off"})
        say("Window layout saved. Applies next time you start." if on else "Automatic window layout is off.")
    elif name == "side":            # v43: the macro's window next to the game (v37's "game inside the macro window" is gone)
        side = v.get("side", "off")
        if side not in SIDES:
            raise ValueError("pick Off, or a side for the game")
        if side != "off" and not C.macro_running() and not C.SIDE.get("layout"):
            # (picked while nothing runs: lined up right away, so you see it; a screen that is too small says so here
            #  and the choice stays off. While the macro plays nothing is moved: it happens at the next start.)
            hwnd = C.find_roblox_window()
            why_not = side_place(hwnd, "picked", side=side) if hwnd else None
            if isinstance(why_not, str) and why_not != "wait":
                cfg_set({"side": "off"})
                raise ValueError("Macro window next to the game: " + why_not + ". Left off.")
        cfg_set({"side": side, "window_snap": False})
        say("Macro window next to the game: " + ("off: the windows stay where you put them" if side == "off" else
                                                 SIDES[side] + ". Lined up when you start")
            + (" (something is running now: the windows move the next time you start something)"
               if side != "off" and C.macro_running() else ""))
    elif name == "revive":          # v39 (XinRosa, Dec 9: "This is a TOGGLE btw! Not on by default", Cards page)
        on = bool(v.get("revive_first"))
        if on != bool(cfg.get("revive_first")):
            cfg_set({"revive_first": on})
            say("Second Wind first when a champion is knocked: " + (
                "on: while one of your champions is KNOCKED, Second Wind is picked ahead of your card list, if the "
                "cards offer it" if on else "off: your card list decides, always"))
    elif name == "reader":          # v38: Standard (the one it always had) or Fast (Windows' own reader)
        want = v.get("reader", "standard")
        if want not in ("standard", "fast", "fastest"):
            raise ValueError("unknown reader")
        both = {"reader_auto": bool(v.get("reader_auto", True)), "reader_backup": bool(v.get("reader_backup", True))}
        if want in ("fast", "fastest") and C.READER["state"] != "ready":
            cfg_set(dict(both, reader="standard"))
            C.reader_apply({"reader": "standard"}, quiet=True)
            if C.READER["state"] == "no_language":
                # v39 (XinRosa's call with a user, Dec 9): Fast picked on a PC without Windows' English reading
                # pack: the page asks right away whether to install it, and Fast is picked once it is ready.
                if C.READER["lang_job"]["state"] in C.LANG_RUNNING:
                    C.READER["lang_job"]["fast"] = True
                    raise ValueError("Windows' English reading pack is being installed: Fast is picked for you the "
                                     "moment it is ready")
                C.READER["lang_ask"] = "pick"
                raise ValueError("Fast needs Windows' English reading pack, which this PC doesn't have: Install "
                                 "adds it (one click)")
            raise ValueError("Fast isn't ready on this PC: " + reader_note())
        if want != cfg.get("reader", "standard"):
            both["reader_switched"] = None       # (picked by hand: the note about the macro's own switch goes)
        cfg_set(dict(both, reader=want))
        C.reader_apply({"reader": want})
    else:
        raise ValueError("unknown settings group")


def plan_chests(cfg, raid, want):
    """Chests in one line of My plan: for that raid only (the ticks of Raids & Paths > Chests). "more" (v85): both, and Keep raiding for Big Chests."""
    if want not in ("both", "small", "more"):
        raise ValueError("chests: both or small")
    keep, want = want == "more" if raid != "holiday" and want != "small" else bool(cfg.get("keep_big")), "both" if want == "more" else want
    picked = set(C.logic.big_chest_raids(cfg)) if cfg.get("chests") == "both" else set()
    picked = picked | {raid} if want == "both" else picked - {raid}
    save_group("chests", dict({"chests": "both", "keep_big": keep}, **{f"big_{r}": r in picked for r in C.logic.BIG_CHEST_RAIDS}) if picked
               else {"chests": "small"})


def plan_team(raid, want):
    """v81: the team a raid is played with, 0 = off, the Main team."""
    team, name = num(want, 0, C.TEAM_MOST, "team"), C.logic.RAID_NAMES[raid]
    cfg_set({C.logic.RAID_TEAM_KEYS[raid]: team})
    say(f"My plan: {name} is played with " + (f"team {team}" if team else "your Main team")
        + (", after the raid that is running" if C.plan_team_swap(raid) else ""))


def plan_set(req):
    """v81, the page My plan: one change there. Everything is kept where its own page keeps it (the same settings), so both pages
    always show the same; only "raids off" is a setting of its own."""
    cfg = C.SHARED.get("cfg") or {}
    key = req.get("key")
    on = req.get("on") if isinstance(req.get("on"), bool) else None
    if key == "tower":
        teams, floor, _after = C.tower_cfg(cfg)
        v = {"tower_on": bool(cfg.get("tower_on")), "tower_floor": floor, "tower_order": C.tower_first(cfg),
             "tower_after": cfg.get("tower_after", 0) or 0}
        if on is not None:
            v["tower_on"] = on
        if isinstance(req.get("teams"), list):
            teams = [t for t in req["teams"] if t]
            if not teams:
                v["tower_on"] = False
        if "floor" in req:
            v["tower_floor"] = req["floor"]
        if req.get("first") in ("tower", "holiday"):
            v["tower_order"] = req["first"]
        v.update({f"tower_team{n + 1}": (teams[n] if n < len(teams) else 0) for n in range(3)})
        save_group("tower", v)
    elif key == "holiday":
        v = {}
        if on is not None:
            v["holiday_first"] = on
            if not on and cfg.get("auto_raid") == "holiday":     # (picked as the raid on Raids & Paths: the raids go on without it)
                v["auto_raid"] = C.logic.raid_priority(cfg)[0]
        if "tier" in req:
            v["holiday_tier"] = req["tier"]
        if isinstance(req.get("game"), bool):
            v["holiday_game"] = req["game"]       # (v85)
        if v:
            save_group("tier", v)
        if "chests" in req:
            plan_chests(cfg, "holiday", req["chests"])
        if "team" in req:
            plan_team("holiday", req["team"])
        if "tier" in req:
            C.plan_swap("holiday", int(C.raid_tier("holiday")))
    elif key == "raids":
        v = {}
        picked = cfg.get("auto_raid") == "holiday"
        if on is not None and on != (C.plan_raid(cfg)[0]):
            if on and picked:
                cfg_set({"holiday_after": "raids"})
            cfg_set({"plan_raids": on})
            say("My plan: the raids are " + ("on" if on else "off: Auto raid (F4) does everything else on the plan"))
        if "raid" in req:
            if req["raid"] not in C.logic.RAID_ORDER:
                raise ValueError("no such raid")
            v["auto_raid"] = req["raid"]
            if picked:
                v["holiday_first"] = True           # (it stays on the plan)
        other = req.get("of") in C.logic.RAID_ORDER     # (the raids that are played when the picked one can't be: a tier,
        if "tier" in req:                               #  the picked raid's tier for all of them, their order)
            v[C.logic.RAID_TIER_KEYS[req["of"] if other else C.plan_raid(cfg)[1]]] = req["tier"]
        if "team" in req:
            plan_team(req["of"] if other else C.plan_raid(cfg)[1], req["team"])
        if req.get("same") is True:
            v.update({C.logic.RAID_TIER_KEYS[r]: C.plan_raid(cfg)[2] for r in C.logic.RAID_ORDER})
        if isinstance(req.get("rest"), list):
            full, raid = C.logic.raid_priority(cfg), C.plan_raid(cfg)[1]
            if sorted(map(str, req["rest"])) != sorted(r for r in full if r != raid):
                raise ValueError("the list needs every raid once")
            rest = iter(req["rest"])
            save_group("raid_priority", {"raid_priority": [r if r == raid else next(rest) for r in full]})
        if isinstance(req.get("game"), bool):
            v["auto_raid_game"] = req["game"]
        if "chests" in req:
            plan_chests(cfg, C.plan_raid(cfg)[1], req["chests"])
        if v:
            save_group("tier", v)
            if ("tier" in req and not other) or "raid" in req:
                raid = C.plan_raid(C.SHARED.get("cfg") or {})[1]
                if C.plan_swap(raid, C.raid_tier(raid)) and C.QUEUE.get("auto"):
                    say(f"My plan: {C.logic.RAID_NAMES[raid]} Tier {C.raid_tier(raid)} after the raid that is running")
    elif key == "defense":
        most = C.defense_idle_most(cfg)
        save_group("defense", {"defense_idle": bool(cfg.get("defense_idle")) if on is None else on,
                               "defense_team": req.get("team", C.defense_team(cfg)), "defense_idle_max": req.get("n", most)})
        if on is not None or "n" in req:
            say("My plan: Defense Mode is " + ("on" + (f", up to {C.defense_idle_most()} runs a day" if C.defense_idle_most() else ", without a limit")
                                           if (C.SHARED.get("cfg") or {}).get("defense_idle") else "off"))
    elif key in C.CAP_BOSSES:           # (v88)
        save_group(key, {"plan_" + key: bool(cfg.get("plan_" + key)) if on is None else on, key + "_kills": req.get("n", C.captain_most(key, cfg))})
        if on is not None or "n" in req:
            most = C.captain_most(key)
            say(f"My plan: {C.CAP_BOSSES[key]['name']} is " + ("on" + (f", {most} kills a day" if most else ", without a limit")
                                                              if (C.SHARED.get("cfg") or {}).get("plan_" + key) else "off"))
    elif key == "dungeon":              # (v84: its rank and Red Gate only stay the Dungeons page's own settings)
        if "rank" in req or "team" in req or isinstance(req.get("red"), bool):
            save_group("dungeon", {"dungeon_rank": req.get("rank", cfg.get("dungeon_rank") or "E"), "dungeon_runs": C.dun_cfg(cfg)[1],
                                   "dungeon_team": req.get("team", C.dungeon_team(cfg)),
                                   "dungeon_redgate": req["red"] if isinstance(req.get("red"), bool) else bool(cfg.get("dungeon_redgate"))})
        if on is not None:
            cfg_set({"plan_dungeons": on})
            say("My plan: Dungeons " + ("is on: the day's full rewards first, then the rest of the plan" if on else "is off"))
            C.DUN_LATER.update(day=None)        # (switched by hand: tried at once, whatever went wrong before)
    elif key == "gates":                # (v84: More dungeons: when nothing else is left to do)
        if "rank" in req:
            if req["rank"] not in C.DUN_RANKS:
                raise ValueError("pick a rank")
            cfg_set({"plan_gates_rank": req["rank"]})
            C.DUNGEON.update(row=0, drop=0, other=(0, 0))
            say(f"My plan: More dungeons: {req['rank']}-Rank")
        if on is not None:
            cfg_set({"plan_gates": on})
            say("My plan: More dungeons " + ("is on: only Red Gates, whenever nothing else is left to do" if on else "is off"))
            C.DUN_LATER.update(day=None)
            if on and cfg.get("wins_out") == "stay":        # (waiting on the results screen would leave no time for them)
                save_group("wins_out", {"wins_out": "gems"})
    elif key == "reset":                # (v86: what happens from the next daily refill on)
        C.reset_set(req.get("do"), req.get("team"))
    elif key in ("president", "geto") and on is not None:
        have = {k for k in ("president", "geto") if cfg.get("wins_out") in (k, "both")}
        have = have | {key} if on else have - {key}
        save_group("wins_out", {"wins_out": "both" if len(have) == 2 else next(iter(have), "gems")})
    elif key == "gems" and "spot" in req:
        save_group("gem_spot", {"gem_spot": req["spot"]})
    elif key == "gems" and "team" in req:
        save_group("farm_team", {"farm_team": str(req["team"])})
    elif key == "teams":
        if "team_swap" in req:                      # (a raid with the rule "No Vanguards")
            save_group("team_swap", {"team_swap": req["team_swap"]})
        else:
            save_group("loot", {k: req[k] for k in ("loot_team", "main_team") if k in req})
    elif key == "stay":
        save_group("wins_out", {"wins_out": "gems"})
    else:
        raise ValueError("unknown")
    C.QUEUE["replan"] = C.mono()                    # (the gem farm looks at the plan again)
    return {"plan": C.plan_view()}


def reader_note():
    """The Fast reader's state in a sentence, for the page."""
    r = C.READER
    return {"off": "it is still being looked at: try again in a moment",
            "installing": "its helper is being downloaded (once): try again in a minute",
            "ready": f"ready ({r['note']})",
            "no_package": r["note"],
            "no_language": "Windows has no English reading pack on this PC: press Install above",
            }.get(r["state"], r["note"] or r["state"])


OPEN_LINKS = {"discord_dev": "https://discord.com/developers/applications",     # (v39: see "open_link")
              "server": JOIN[43][1]}                                            # (v43: the new server, on "What's new")
COPY_SECRETS = {"webhook_url": "webhook URL", "discord_token": "bot token",       # (v43: see "copy_secret")
                "showcase_url": "Showcase webhook URL",
                "rejoin_link": "server link"}


def clip_put(text):
    """Puts text on Windows' clipboard with Windows' own clip.exe (by its full path), fed through a pipe: the
    text is never on a command line, in the log or on the page. True when it worked. Says nothing about the text."""
    try:
        exe = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "clip.exe")
        data = text.encode("ascii") if text.isascii() else b"\xff\xfe" + text.encode("utf-16-le")
        done = subprocess.run([exe], input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=5, creationflags=0x08000000)                       # CREATE_NO_WINDOW
        return done.returncode == 0
    except Exception:
        return False


def reader_lang_ask():
    """Which question about Windows' English reading pack the page should ask now: "slow" (the macro wanted to
    switch this slow PC to Fast), "pick" (v39: Fast was picked), "default" (v40: Fast is the default and this PC
    can't use it yet), or False (none, or it is being installed)."""
    if C.READER["lang_job"]["state"] in C.LANG_RUNNING:
        return False
    ask = C.READER.get("lang_ask")
    return ask if ask in ("pick", "default") else "slow" if ask else False


def reader_lang_answered():
    """The page's question about Windows' English reading pack was answered (Install, or not now). v40: the one
    asked because Fast is the default isn't put again in this run; it comes back the next time the macro is opened,
    until the pack is there (see champions.READER_ASKED_KEY)."""
    if C.READER.get("lang_ask") == "default":
        C.READER["lang_default_done"] = True
    C.READER["lang_ask"] = False


def reader_lang_ready():
    """v39: Windows' English reading pack was just installed and the Fast reader is ready. When Fast had been
    picked (that is what started the install), it is picked now."""
    if not C.READER["lang_job"].get("fast"):
        return
    cfg = C.SHARED.get("cfg") or {}
    if cfg.get("reader", "standard") not in ("fast", "fastest"):
        cfg_set({"reader": "fast", "reader_auto": False, "reader_switched": None})
    C.reader_apply({"reader": "fast"})


def reader_compare_run():
    try:
        C.reader_compare()
    except ValueError as exc:
        say(f"Compare readers: {exc}")
    except Exception as exc:
        say(f"Compare readers: stopped ({type(exc).__name__}: {exc})")


def queue_save(steps):
    if not isinstance(steps, list):
        raise ValueError("not a list of steps")
    if len(steps) > 20:
        raise ValueError("20 steps at most")
    clean = []
    for s in steps:
        t = (s or {}).get("type")
        if t == "geto":
            clean.append({"type": "geto"})
        elif t == "president":                  # (v78: The President, Desert Race's boss)
            clean.append({"type": "president"})
        elif t in C.CAP_BOSSES:                 # (v88: Soul Captain, Hollow Prince)
            if type(s.get("n")) is not int or not 1 <= s["n"] <= 999:
                raise ValueError("Choose 1 to 999 kills.")
            clean.append({"type": t, "n": s["n"]})
        elif t == "tower":                      # (v64: the Elemental Tower)
            clean.append({"type": "tower"})
        elif t == "dungeon":                    # (v85: Dungeons: how many, or until the day's full rewards are used; the rank, "" is the Dungeons page's)
            rank = s.get("rank") or ""
            if rank and rank not in C.DUN_RANKS:
                raise ValueError("pick a rank")
            if s.get("until") == "full":
                clean.append({"type": "dungeon", "until": "full", "rank": rank})
            elif type(s.get("n")) is int and 1 <= s["n"] <= 99:
                clean.append({"type": "dungeon", "until": "runs", "n": s["n"], "rank": rank})
            else:
                raise ValueError("Choose 1 to 99 dungeons.")
        elif t == "gem":
            if s.get("until") == "hour":        # (until the next xx:00: the hour's raid wins are back then)
                clean.append({"type": "gem", "until": "hour"})
            elif "minutes" in s and s.get("spot") != "roof":      # (0 = non-stop)
                clean.append({"type": "gem", "minutes": num(s["minutes"], 0, 1440, "gem minutes")})
            elif s.get("minutes"):                # (a saved Cursed Street step: an ordinary gem step now)
                clean.append({"type": "gem", "minutes": num(s["minutes"], 1, 1440, "gem minutes")})
            else:
                clean.append({"type": "gem", "kills": num(s.get("kills", 800), 4, 100000, "gem kills")})
        elif t == "defense":
            kind = s.get("until")
            if kind not in ("runs","today") or type(s.get("n")) is not int or not 1<=s["n"]<=999:
                raise ValueError("Choose 1 to 999 Defense runs.")
            clean.append({"type":"defense","until":kind,"n":s["n"]})
        elif t == "raid":
            until = s.get("until", "geto")
            st = {"type": "raid", "until": until}
            if until == "raids":
                st["n"] = num(s.get("n", 1), 1, 999, "raids")
            elif until == "minutes":
                st["n"] = num(s.get("n", 10), 1, 1440, "minutes")
            elif until not in ("geto", "wins"):   # ("wins": until the hour's 15 raid wins are used)
                raise ValueError("unknown raid step")
            clean.append(st)
        else:
            raise ValueError("unknown step")
    cfg_set({"queue": clean})
    return clean


def cards_info():
    cfg = C.SHARED.get("cfg") or {}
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
    for c in cfg.get("cards", []):          # cards already on the list that the built-in list doesn't know
        if c["name"] not in words and c["name"] not in custom:
            custom.append(c["name"])
    for n in custom:
        if n not in words:
            words[n] = [n.lower()]
            info[n] = "Added by name: picked when its name shows on the card."
    chosen = [c["name"] for c in cfg.get("cards", []) if c["name"] in words]
    return words, info, custom, chosen


def cards_payload():
    words, info, custom, chosen = cards_info()
    return {"cards": [{"name": n, "info": info.get(n, ""), "custom": info.get(n, "").startswith("Added by name")}
                      for n in words],
            "chosen": chosen,
            "defaults": [c["name"] for c in C.logic.DEFAULT_CONFIG["cards"] if c["name"] in words]}


def cards_save(chosen):
    words, _, _, _ = cards_info()
    if not isinstance(chosen, list) or any(n not in words for n in chosen) or len(set(chosen)) != len(chosen):
        raise ValueError("unknown card in the list")
    new = [{"name": n, "words": list(words[n])} for n in chosen]
    cfg_set({"cards": new})
    say("Card priority is now: " + (" > ".join(n.split(" (")[0] for n in chosen) or "(empty)") + " > random")


def card_add(name):
    words, info, custom, chosen = cards_info()
    n = " ".join(str(name or "").split()).title()
    if len(n) < 3:
        raise ValueError("type the card's name")
    if any(n.lower() == x.lower() for x in words):
        raise ValueError("that card is already there")
    C.save_user_config({"custom_cards": custom + [n]})
    words[n] = [n.lower()]
    new = [{"name": c, "words": list(words[c])} for c in chosen + [n]]
    cfg_set({"cards": new})
    say(f"Card added to the priority list: {n}")


def card_delete(name):
    words, info, custom, chosen = cards_info()
    if name not in words or not info.get(name, "").startswith("Added by name"):
        raise ValueError("only cards you added can be deleted")
    C.save_user_config({"custom_cards": [c for c in custom if c != name]})
    new = [{"name": c, "words": list(words[c])} for c in chosen if c != name]
    cfg_set({"cards": new})
    say(f"Card deleted: {name}")


def reset_session():
    """Clears every number except the ALL TIME raid count (like the old Reset)."""
    brain, stats = C.SHARED.get("brain"), C.SHARED.get("stats")
    if brain is not None:
        for k in brain.session:
            brain.session[k] = 0
        brain.last_results_at = None
        brain.runs = 0
        brain.last_run_seconds = None
    STATE["run_since"] = time.time() if C.ENABLED else None
    C.session_reset()
    C.raid_gems_reset()
    C.session_gems_reset()
    if stats is not None:
        for k in WL_KEYS:
            stats.pop(k, None)
        try:
            C.STATS_FILE.write_text(json.dumps(stats), encoding="utf-8")
        except OSError:
            pass
    say("Stats cleared (the ALL TIME raid count is kept).")


def reset_alltime():
    stats = C.SHARED.get("stats")
    if stats is not None:
        stats["raids"] = 0
        try:
            C.STATS_FILE.write_text(json.dumps(stats), encoding="utf-8")
        except OSError:
            pass
    say("ALL TIME raid count set back to 0.")


def capture(which):
    if STATE["capture"]:
        raise ValueError("already waiting for a key")
    if C.running_now():
        raise ValueError("stop the macro before changing a key")
    STATE["capture"], STATE["capture_note"] = which, ""

    def done(name):
        STATE["capture_note"] = f"Key is now {name}" if name else "Not changed"
        STATE["capture"] = None

    C.capture_hotkey(which, done)


def path_raid(req):
    """The raid a path request is about: a raid with paths of its own (Fire Clan, Marines, Ant Hive), the Holiday
    Raid (v55), else Curse City."""
    r = req.get("raid")
    return r if r in C.logic.RAID_SECTIONS or r == "holiday" else "curse"


_OWN = {"lib": None, "pick": None, "bad": -1, "out": {}}


def own_paths(cfg):
    """{raid: {"on": your own path that is played there, "all": your paths that fit}} for the page (Raids & Paths)."""
    lib, pick = cfg.get("segment_library"), cfg.get("segment_pick")
    if not isinstance(lib, dict) or not lib:
        return {}
    try:
        import seven_paths
    except ImportError:
        return {}
    bad = len(seven_paths.FAILURES)
    if _OWN["lib"] is not lib or _OWN["pick"] is not pick or _OWN["bad"] != bad:
        out = {}
        for raid, recipe in C.SEG_PATHS.items():
            got = seven_paths.available(cfg, raid, recipe, C.SEG_AREAS)
            if got["paths"]:
                out[raid] = {"on": got["active"], "all": [p["name"] for p in got["paths"] if p["fits"]]}
        _OWN.update(lib=lib, pick=pick, bad=bad, out=out)
    return _OWN["out"]


def do(req):
    """One action from the page. Returns a dict for the page; raises ValueError(reason) when it can't."""
    a = req.get("a")
    if a in ("path_new", "path_export") and path_raid(req) in C.SEG_PATHS:
        raise ValueError("Seven-room raids use Default (7/7).")
    if a in ("path_save", "path_delete", "path_rename", "rec_arm"):
        path = C.my_paths().get(str(req.get("name")))
        if path and path.get("raid") != "holiday":
            raise ValueError("This saved path belongs to an old layout.")
    if C.DEFENSE["on"] and a in ("tower_now", "dungeon_now", "watch_start", "ability_test", "path_test",
                                 "points_setup", "rec_arm", "free_rec_start", "camp_setup", "capture"):
        raise ValueError("Stop Defense first.")
    if (C.REC.get("armed") or (None, None))[1] == "seven":       # a raid path is being recorded
        if a in ("stop", "rec_cancel", "rec_stop"):
            C.rec_cancel()
            return None
        if a != "seven_status":
            raise ValueError("finish the recording first (Esc in Roblox cancels it)")
    if a == "start":
        act_start(req.get("what"))
    elif a == "stop":
        stop_all()
    elif a == "pick_game":
        if os.environ.get("XR_GAME")!="acx" or C.running_now() or C.WATCH.get("on") or C.REC.get("armed") or C.FREE_REC.get("on"):
            raise ValueError("Stop the current run or recording first.")
        STATE["picker"]=True
        STATE["close"]=True
    elif a == "save":
        save_group(req.get("group"), req.get("values") or {})
    elif a == "plan":
        return plan_set(req)
    elif a == "view":                   # (v81: Simple view: three pages; or all of them)
        cfg_set({"ui_simple": req.get("simple") is True})
    elif a == "queue":
        return {"steps": [dict(s, name=C.step_name(s)) for s in queue_save(req.get("steps"))]}
    elif a == "cards":
        return cards_payload()
    elif a == "cards_save":
        cards_save(req.get("chosen"))
    elif a == "card_add":
        card_add(req.get("name"))
        return cards_payload()
    elif a == "card_delete":
        card_delete(req.get("name"))
        return cards_payload()
    elif a == "reset_session":
        reset_session()
    elif a == "reset_alltime":
        reset_alltime()
    elif a == "capture":
        if req.get("which") not in C.HOTKEYS:
            raise ValueError("unknown key")
        capture(req["which"])
    elif a == "path_get":
        key = str(req.get("key"))
        raid = path_raid(req)   # (a raid with one path of its own)
        if raid in C.SEG_PATHS and key != C.logic.raid_path_pick({}, raid):
            raise ValueError("This raid uses Default (7/7).")
        path = C.path_get(key, raid)
        if path is None:
            raise ValueError("no such path")
        if raid in C.SEG_PATHS:
            path["stages"] = {"segments": C.room_slots(raid)}
        return {"key": key, "path": path, "mine": key.startswith("my:"), "raid": raid,
                "name": (key[3:] if key.startswith("my:") else
                         C.path_label(key, raid) + ", " + C.logic.RAID_NAMES[raid] if raid != "curse" else
                         C.path_label(key))}
    elif a == "path_new":
        raid = path_raid(req)
        return {"key": "my:" + C.path_new(req.get("name"), str(req.get("copy_of") or (C.DEFAULT_PATH if raid == "curse" else "1" if raid == "holiday" else "new")), raid)}
    elif a == "path_rename":
        return {"key": "my:" + C.path_rename(str(req.get("name")), req.get("new"))}
    elif a == "path_delete":
        C.path_delete(str(req.get("name")))
    elif a == "path_save":
        C.path_save(str(req.get("name")), req.get("path"))
        mine = C.my_paths().get(str(req.get("name"))) or {}
        return {"path": C.path_get("my:" + str(req.get("name")), mine.get("raid", "curse"))}
    elif a == "path_export":
        return {"code": C.path_export(str(req.get("key")), path_raid(req))}
    elif a == "path_import":
        name = C.path_import(req.get("code"))
        return {"key": "my:" + name, "raid": C.PATH_IMPORTED["raid"], "raid_name": C.logic.RAID_NAMES[C.PATH_IMPORTED["raid"]]}
    elif a == "holiday_recording":       # v55: an InformaalTask recording with L at the end of each part -> the parts' keys
        return {"parts": C.holiday_recording_parts(req.get("text"))}
    elif a == "holiday_recording_into":  # v57: ... put into your Holiday path from a part on (L and K: holiday_fill)
        return C.holiday_record_into(str(req.get("name")), req.get("index") or 0, C.holiday_recording_cut(req.get("text")))
    elif a == "recording_keys":          # an old recorder's .rec / .txt text -> a part's key presses
        return {"keys": C.recording_keys(req.get("text"))}
    elif isinstance(a, str) and a.startswith("seven_"):       # My raid paths (seven_paths.py)
        try:
            import seven_paths
        except ImportError:
            raise ValueError("a file of this version is missing. Close the macro and open it again with the internet on")
        try:
            out = seven_paths.library(C, req)
        except seven_paths.Problem as exc:
            raise ValueError(exc.tell(bool(req.get("pt")))) from None
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            raise ValueError("Caminho indisponível. Confira o arquivo." if req.get("pt") else
                             "Path unavailable. Check the file.") from None
        if a == "seven_record":
            C.manual_client()  # The user picked a fresh recording, as with a manual raid start.
            roblox_front()
        elif a == "seven_status":
            out.update(rooms=C.SEG_AREAS, using=own_paths(C.SHARED.get("cfg") or {}))
        else:
            USER["at"] = 0.0
        return out
    elif a == "rec_arm":
        C.rec_arm(str(req.get("name")), str(req.get("stage")), req.get("index") or 0)
        roblox_front()
    elif a == "rec_cancel":
        C.rec_cancel()
    elif a == "rec_stop":
        C.rec_stop()
    elif a == "free_rec_start":
        C.free_rec_start()
        roblox_front()
    elif a == "free_rec_stop":
        C.free_rec_stop(save=bool(req.get("save", True)))
    elif a == "tower_now":              # v64: the Elemental Tower tab's "Run Elemental Tower now"
        if not C.SHARED.get("ready"):
            raise ValueError("still loading the screen reader")
        if C.REJOINING["on"] or C.GETO["on"] or C.QUEUE["on"] or C.AUTORAID["on"] or C.GOTO["on"] or C.ENABLED or C.FARMING:
            raise ValueError("something is running: press Stop first")
        if not C.tower_cfg()[0]:
            raise ValueError("pick at least one team first")
        later(C.start_tower_now)
        roblox_front()
    elif a == "dungeon_now":            # v83: the Dungeons tab's button
        if not C.SHARED.get("ready"):
            raise ValueError("still loading the screen reader")
        if C.REJOINING["on"] or C.GETO["on"] or C.QUEUE["on"] or C.AUTORAID["on"] or C.GOTO["on"] or C.ENABLED or C.FARMING:
            raise ValueError("something is running: press Stop first")
        later(C.start_dungeon_now)
        roblox_front()
    elif a in ("captain_now", "prince_now", "souls_now"):       # v88: Soul Captain's and Hollow Prince's tab, "Only ...", "Both bosses"
        if not C.SHARED.get("ready"):
            raise ValueError("still loading the screen reader")
        if (C.REJOINING["on"] or C.GETO["on"] or C.QUEUE["on"] or C.AUTORAID["on"] or C.GOTO["on"] or C.ENABLED or C.FARMING
                or C.DEFENSE["on"]):
            raise ValueError("something is running: press Stop first")
        later(lambda: C.start_captain_now(a[:-4], req.get("first")))
        roblox_front()
    elif a == "president_now":          # v78: The President's tab, "Go to him now"
        if not C.SHARED.get("ready"):
            raise ValueError("still loading the screen reader")
        if (C.REJOINING["on"] or C.GETO["on"] or C.QUEUE["on"] or C.AUTORAID["on"] or C.GOTO["on"] or C.ENABLED or C.FARMING
                or C.DEFENSE["on"]):
            raise ValueError("something is running: press Stop first")
        later(C.start_president_now)
        roblox_front()
    elif a == "watch_start":            # v45: Watch only (Customize page)
        C.watch_start()
    elif a == "watch_stop":
        C.watch_stop()
    elif a == "path_test_stop":
        C.path_test_stop()
    elif a == "ability_test":            # v44: the Raids & Paths page's "Try it now" (auto ability off for the ticked slots)
        if not C.SHARED.get("ready"):
            raise ValueError("still loading the screen reader")
        C.ability_test()
    elif a == "path_test":
        C.path_test(req.get("keys"), str(req.get("what") or "the part")[:60], float(req.get("start") or 0),
                    curse_part=req.get("curse_part"), raid=path_raid(req))
    elif a == "key_clear":
        if C.running_now():
            raise ValueError("stop the macro before changing a key")
        C.hotkey_clear(str(req.get("which")))
    elif a == "keys_reset":
        if C.running_now():
            raise ValueError("stop the macro before changing a key")
        C.hotkeys_reset()
    elif a == "pause":
        if bool(req.get("on")) != bool(C.PAUSE["on"]):
            if req.get("on") and not C.running_now():
                raise ValueError("nothing is running")
            if C.DEFENSE["on"]:
                C.toggle_pause()
            else:
                later(C.toggle_pause, 0.25 if req.get("on") else 0.05)
    elif a == "camp_setup":
        if C.running_now():
            raise ValueError("stop the macro first")
        C.start_camp_setup()
    elif a == "points_setup":
        C.start_point_setup(req.get("name"), int(req.get("count") or 3))
        roblox_front()
    elif a == "points_use":
        if str(req.get("name")) not in C.camp_sets():
            raise ValueError("no such set")
        cfg_set({"camp_set": str(req["name"])})
    elif a == "points_delete":
        sets = C.camp_sets()
        if sets.pop(str(req.get("name")), None) is None:
            raise ValueError("no such set")
        C.save_camp_sets(sets, use=next(iter(sets), ""))
        say(f"Camp points '{req.get('name')}' deleted.")
    elif a == "points_from_old":         # the classic 3 camp spots (Set camp spots + F8) copied into a set
        camps = (C.load_user_config() or {}).get("camps")
        if not camps or len(camps) < 4:
            raise ValueError("no camp spots are saved yet")
        C.save_camp_sets(dict(C.camp_sets(), **{"My 3 camps": [camps[0], camps[1], camps[3]]}), use="My 3 camps")
        say("Camp points 'My 3 camps' made from your camp spots.")
    elif a == "profile":
        profile_do(str(req.get("what")), req.get("name"), req.get("new"))
    elif a == "welcome_done":            # the wizard was finished / skipped, or What's new was read
        cfg_set({"setup_done": True, "seen_version": version()})
    elif a == "wizard_again":
        if C.save_user_config({}, remove=("setup_done",)) is not False:
            STATE["wizard"], USER["at"] = True, 0.0
    elif a == "send_log":
        path = C.make_report()
        try:
            subprocess.Popen(["explorer", "/select,", path])      # (shows the file, ready to drag into Discord)
        except OSError:
            pass
        return {"file": os.path.basename(path)}
    elif a == "setup_cancel":
        C.CAMP_SETUP.update(i=None, set=None, points=[], street=False)
        say("Camp setup cancelled.")
    elif a == "open_link":               # v39: a link on the page, opened in the PC's own browser (only these)
        link = OPEN_LINKS.get(str(req.get("which")))
        if not link:
            raise ValueError("unknown link")
        C.os.startfile(link)
    elif a == "open_display":            # v86: the scaling warning's button: Windows' own page for it
        C.os.startfile("ms-settings:display")
    elif a == "copy_secret":             # v43: the page's Copy buttons. The saved value goes straight to the clipboard;
        which = str(req.get("which"))    #      the page never gets it, and nothing about it is logged
        if which not in COPY_SECRETS:
            raise ValueError("that can't be copied")
        value = str((C.SHARED.get("cfg") or {}).get(which, "") or "").strip()
        if not value:
            raise ValueError(f"no {COPY_SECRETS[which]} is saved yet")
        if not clip_put(value):
            raise ValueError("couldn't put it on the clipboard: try again")
    elif a == "discord_panel":           # the Discord & Webhook page's button: post the panel of buttons again
        if not C.discord_set():
            raise ValueError("fill in the bot token, the channel ID and your user ID, and switch it on first")
        if C.PANEL["state"] != "on":
            raise ValueError("the buttons aren't connected yet: try again in a moment")
        C.PANEL["ask"] = True
    elif a == "webhook_test":
        threading.Thread(target=C.webhook_test, daemon=True).start()
    elif a == "reader_undo":             # v38: the macro switched this PC to Fast by itself: back, and never again
        cfg_set({"reader": "standard", "reader_auto": False, "reader_switched": None})
        C.reader_apply({"reader": "standard"})
        say("Reader: back to Standard. \"Let the macro pick\" is off now, so it won't switch by itself again.")
    elif a == "reader_lang_install":     # v38: Windows' English reading pack (the Fast reader needs it)
        reader_lang_answered()               # (v39: the macro runs the install, waits for it and looks itself)
        if not C.fast_lang_install(fast=bool(req.get("fast")), on_ready=reader_lang_ready):
            raise ValueError("it is being installed already: watch this card")
    elif a == "reader_lang_later":       # (the question was answered "not now": not asked again this run)
        reader_lang_answered()
    elif a == "reader_check":            # v38: look again whether the Fast reader is ready (after an install)
        threading.Thread(target=C.fast_recheck, daemon=True, name="fast-prepare").start()     # (v39: and say so)
    elif a == "reader_compare":          # v38, Customize page: the saved reference pictures read by both readers
        if C.ENABLED:
            raise ValueError("stop the macro first")
        if C.READER["state"] != "ready":
            raise ValueError("the Fast reader isn't ready: " + reader_note())
        if C.READER["comparing"]:
            raise ValueError("it is comparing already: watch the log")
        if not any(C.REF_DIR.glob("*.png")):
            raise ValueError("no reference pictures yet: turn on \"Save reference pictures\" and play a raid")
        threading.Thread(target=reader_compare_run, daemon=True, name="compare").start()
    else:
        raise ValueError("unknown action")
    return {}


# --- the tiny server ----------------------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "XinRosaBot"
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):      # (quiet: nothing in the console for every request)
        pass

    def _send(self, code, body, kind="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _ok(self):
        """Only this PC, only our own page: the right host, and the key in the address or in the header."""
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        path, _, query = self.path.partition("?")
        if path in ("/", "/api/bye", "/api/live"):
            return ("k=" + TOKEN) in query.split("&")
        return secrets.compare_digest(self.headers.get("X-Key") or "", TOKEN)

    def do_GET(self):
        if not self._ok():
            return self._send(403, {"error": "no"})
        path, _, query = self.path.partition("?")
        if path == "/":
            try:
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            except OSError:
                return self._send(500, b"ui.html is missing next to webui.py", "text/plain; charset=utf-8")
        if path == "/api/bye":                # (the page is going away: closed, or reloading)
            STATE["bye"] = time.time()
            return self._send(200, {})
        if path == "/api/live":
            return self._live()
        if path == "/api/state":
            STATE["seen"] = time.time()
            C.PAGE_SEEN["t"] = C.mono()              # (v46: the window is open: see champions.reader_question_open)
            STATE["hits"] += 1
            since = 0
            for part in query.split("&"):
                if part.startswith("since="):
                    try:
                        since = int(part[6:])
                    except ValueError:
                        since = 0
            try:
                return self._send(200, snapshot(since))
            except Exception as exc:            # (never a dead page because one number couldn't be read)
                return self._send(200, {"error": f"{type(exc).__name__}: {exc}"})
        return self._send(404, {"error": "not found"})

    def _live(self):
        """A line the page keeps open for as long as it exists: when the window closes (or its program ends) the
        line drops at once, however slowly a hidden page is allowed to ask for news."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        with LOCK:
            STATE["live"] += 1
        try:
            while True:
                self.wfile.write(b": still here\n\n")
                self.wfile.flush()
                STATE["live_t"] = time.time()
                C.PAGE_SEEN["t"] = C.mono()          # (v46: the window is there, also while it is hidden)
                time.sleep(0.5)
        except OSError:
            pass
        finally:
            with LOCK:
                STATE["live"] -= 1

    def do_POST(self):
        if self._ok() and self.path.partition("?")[0] == "/api/bye":      # (the page is closing or reloading)
            STATE["bye"] = time.time()
            return self._send(200, {})
        if not self._ok() or self.path != "/api/do":
            return self._send(403, {"error": "no"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(size).decode("utf-8")) if 0 < size < 200000 else {}
        except (ValueError, UnicodeDecodeError):
            return self._send(400, {"ok": False, "error": "bad request"})
        try:
            out = do(req) or {}
            return self._send(200, dict(out, ok=True))
        except ValueError as exc:
            return self._send(200, {"ok": False, "error": str(exc)})
        except Exception as exc:
            C.log(f"!! Window: {type(exc).__name__}: {exc}")
            return self._send(200, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def serve():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True, name="window-server").start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/?k={TOKEN}"


# --- the app window -----------------------------------------------------------------------------------------------

def find_browser():
    """Edge (on every Windows 10 / 11), else Chrome: the program that shows the page as an app window."""
    found = []
    try:
        import winreg
        for exe in ("msedge.exe", "chrome.exe"):
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe) as k:
                        found.append(winreg.QueryValue(k, None))
                except OSError:
                    pass
    except ImportError:
        pass
    for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            found.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            found.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    edge = [p for p in found if p and "edge" in p.lower() and os.path.isfile(p)]
    other = [p for p in found if p and "edge" not in p.lower() and os.path.isfile(p)]
    return (edge + other or [None])[0]


def open_window(url):
    exe = find_browser()
    if not exe:
        return None
    args = [exe, f"--app={url}", f"--user-data-dir={PROFILE}", "--window-size=1280,840", "--no-first-run",
            "--no-default-browser-check", "--disable-background-mode", "--disable-sync", "--disk-cache-size=1048576",
            "--disable-features=Translate,msEdgeSidebarV2"]
    try:
        return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None


def busy():
    return C.running_now()


# --- v43: the macro's window next to the game -----------------------------------------------------------------------
SIDES = {"off": "off", "right": "the game on the left, the macro's window on the right",
         "left": "the game on the right, the macro's window on the left"}


CHOICES=('crash_resume', 'rotation_skip', 'gem_check', 'room_progress', 'room_picture', 'raid_hint', 'panel_hours', 'search_travel', 'retry_trips', 'late_results', 'mouse_help', 'verify_window', 'walk_on_foot', 'raid_entry')

def snap_selected(cfg):
    # Keep an existing window choice, including an explicit Off.
    cfg = cfg or {}
    return cfg.get("window_snap") is True


def _inside(rect, bounds):
    x, y, w, h = rect
    l, t, r, b = bounds
    return w > 0 and h > 0 and l <= x and t <= y and x+w <= r and y+h <= b


def _overlap(a, b, gap=0):
    x, y, w, h = a
    u, v, p, q = b
    return max(0, min(x+w+gap, u+p) - max(x-gap, u)) * max(0, min(y+h+gap, v+q) - max(y-gap, v))


def _game_corner(outer, client, work, gap, size, offset):
    # Work areas exclude taskbars. Fit the whole frame if possible, then the client.
    l,t,r,b = work
    dx,dy = offset
    w,h = size
    dw,dh = outer[2]-client[0], outer[3]-client[1]
    if min(client) <= 0 or not (0 <= dx <= dw and 0 <= dy <= dh) or r-l < w or b-t < h:
        return None
    def edge(lo, hi, inside, frame, origin):
        free = hi-lo-inside-frame
        if free >= 0:
            return lo+min(gap, free//2)
        return lo-origin+min(gap,(hi-lo-inside)//2)
    return edge(l,r,w,dw,dx), edge(t,b,h,dh,dy), w+dw, h+dh


def _panel_corner(game, work, alternatives, scale):
    # Physical coordinates throughout, even for a screen to the left of the primary one.
    gap = max(6,round(8*scale/100))
    minw, minh = max(460,round(370*scale/100)), max(380,round(330*scale/100))
    wantw = round(660*scale/100)
    l,t,r,b = work
    x,y,w,h = game
    def usable(rect):
        return rect[2] >= minw and rect[3] >= minh and not _overlap(game, rect, gap)
    left,top = x+w+gap,max(y,t+gap)
    right = (left,top,min(wantw,r-gap-left),b-gap-top)
    if usable(right) and _inside(right,work):
        return right,work,False
    below = (l+gap,y+h+gap,min(r-l-2*gap,max(wantw,w)),b-y-h-2*gap)
    if usable(below) and _inside(below,work):
        return below,work,False
    for bounds in alternatives:
        a,c,d,e = bounds
        if bounds == work:
            continue
        # The top or side of a frame can extend a few pixels onto the adjacent monitor.
        for left,top,right,bottom in ((a,c,d,e), (a,c,d,min(e,y)), (a,max(c,y+h),d,e),
                                       (a,c,min(d,x),e), (max(a,x+w),c,d,e)):
            alt = (left+gap,top+gap,min(wantw,right-left-2*gap),bottom-top-2*gap)
            if usable(alt) and _inside(alt,bounds):
                return alt,bounds,False
    # The dashboard needs an accessible title bar while idle.
    width,height = min(minw,r-l-2*gap), min(max(minh,round(520*scale/100)),b-t-2*gap)
    if min(width,height) <= 0:
        return None,work,True
    corners = [(a,c,width,height) for a in (r-width-gap,l+gap) for c in (b-height-gap,t+gap)]
    best = min(corners, key=lambda v:_overlap(game,v))
    return best,work,bool(_overlap(game,best,gap))


def _other_work_areas(panel, work):
    areas = []
    def add(a):
        if a != work and a not in areas and a[2]>a[0] and a[3]>a[1]:
            areas.append(a)
    current = C._window_frame(panel)
    if current:
        add(current[2])
    try:
        ct, wt, u = C.ctypes, C.wintypes, C.user32
        signature = ct.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ct.POINTER(wt.RECT), wt.LPARAM)
        @signature
        def collect(mon, dc, rect, data):
            info = C.MONITORINFO()
            info.cbSize = ct.sizeof(info)
            if u.GetMonitorInfoW(mon, ct.byref(info)):
                a = info.rcWork
                add((a.left,a.top,a.right,a.bottom))
            return True
        u.EnumDisplayMonitors(None,None,collect,0)
    except (AttributeError, OSError, TypeError, ValueError):
        pass
    return areas


class WindowSnap:
    """One opening and one placement per user run. No background position enforcement."""
    def __init__(self):
        self.lock = threading.RLock()
        self.closed = self.started = False
        self.opening = True
        self.remaining = 32
        self.minimized = None

    @staticmethod
    def config():
        cfg = C.SHARED.get("cfg")
        return cfg if cfg is not None else user_cfg()

    def close(self):
        with self.lock:
            self.closed = True

    def tick(self):
        # Only the lifetime flags are sampled during play. A missing window is never chased.
        with self.lock:
            if self.closed or STATE.get("close"):
                return
            if C.running_now() or C.WATCH.get("on"):
                self.opening = False
                return
            self.started = False
            if not self.opening:
                return
            try:
                self.remaining -= 1
                cfg = self.config()
                if not snap_selected(cfg) or self.remaining < 0:
                    self.opening = False
                    return
                panel = find_panel_window()
                if not panel:
                    return
                self.opening = False
                hwnd = C.find_roblox_window()
                if hwnd and not C.running_now() and not C.WATCH.get("on"):
                    self.place(hwnd,panel,False)
            except Exception:
                self.opening = False
                C.log("Window layout unavailable. Check the windows before starting.")

    def start(self, hwnd):
        with self.lock:
            if self.closed or STATE.get("close") or self.started or not hwnd:
                return
            self.started = True
            self.opening = False
            try:
                cfg = self.config()
                if not snap_selected(cfg):
                    C.fixed_window(hwnd, force=True, starting=True)
                    if side_of(cfg) != "off":
                        side_place(hwnd,"start",side=side_of(cfg))
                    return
                self.place(hwnd, find_panel_window(skip=hwnd), True)
            except Exception:
                C.log("Window layout unavailable. Check the windows before the next run.")

    def rejoined(self, hwnd):
        """The new player has no window placement yet, even within an existing run."""
        with self.lock:
            if self.closed or STATE.get("close") or not hwnd:
                return
            try:
                cfg = self.config()
                if snap_selected(cfg):
                    self.place(hwnd, find_panel_window(skip=hwnd), True)
                elif side_of(cfg) != "off":
                    side_place(hwnd, "rejoin", side=side_of(cfg))
            except Exception:
                C.log("Could not arrange both windows. Checking Roblox size again.")

    def place(self, hwnd, panel, running):
        u = C.user32
        flags = SWP_NOZORDER | SWP_NOACTIVATE
        if not hwnd or hwnd==panel:
            return
        if u.IsIconic(hwnd) or (_style(hwnd,GWL_STYLE)&WS_CAPTION) != WS_CAPTION:
            C.log("Restore Roblox in windowed mode before starting.")
            return
        if u.IsZoomed(hwnd):
            u.ShowWindow(hwnd,4)
        frame = C._window_frame(hwnd)
        client = C.client_rect(hwnd)
        if not frame or not client or u.IsZoomed(hwnd):
            C.log("Couldn't measure Roblox. Check the game window.")
            return
        outer, inside, work, _ = frame
        scale = C.window_scale(hwnd)
        gap = max(6,round(8*scale/100))
        offset = client["left"]-outer[0],client["top"]-outer[1]
        goal = _game_corner(outer,inside,work,gap,C.FIXED_SIZE,offset)
        if self.closed or STATE.get("close"):
            return
        if goal and outer!=goal:
            u.SetWindowPos(hwnd,0,*goal,flags)
        # Respect the actual game limits, including the minimum size at high scaling.
        actual = C._window_frame(hwnd)
        area = C.client_rect(hwnd)
        if not actual or not area:
            C.log("Couldn't check the game window. Check Roblox.")
            return
        game,size,work,_ = actual
        rect = area["left"],area["top"],area["width"],area["height"]
        if size != C.FIXED_SIZE or not _inside(rect,work):
            C.log("Roblox needs 1280 x 720 free. Check display scaling and the taskbar.")
        else:
            C.FIXED.update(own=hwnd,told=None,alarm=None)
        if not panel or self.closed or STATE.get("close"):
            return
        target,bounds,tight = _panel_corner(game,work,_other_work_areas(panel,work),scale)
        def minimize():
            if not u.IsIconic(panel):
                u.ShowWindow(panel,7)  # SW_SHOWMINNOACTIVE
                self.minimized = panel
                C.log("Small screen. The dashboard is minimized. Open it from the taskbar.")
        if not target or (tight and running):
            minimize()
            return
        if u.IsIconic(panel) and self.minimized!=panel:
            return
        if u.IsZoomed(panel) or u.IsIconic(panel):
            u.ShowWindow(panel,4)
        self.minimized = None
        current = C._window_frame(panel)
        if not current or current[0]!=target:
            u.SetWindowPos(panel,0,*target,flags)
        got = C._window_frame(panel)
        if not got or not _inside(got[0],bounds) or (_overlap(game,got[0],gap) and (running or not tight)):
            minimize()
        elif tight:
            C.log("Small screen. The dashboard will minimize when you start.")



def side_of(cfg):
    side = (cfg or {}).get("side", "off")
    return side if side in SIDES else "off"


def side_place(hwnd, why="", side=None):
    """Put the Roblox window `hwnd` in a top corner of its screen and the macro's own window right next to it
    (champions.side_plan says where). Roblox stays an ordinary window: it is moved, nothing else; its size is not
    touched. Returns None when it is off or done, "wait" when the game's window can't be moved now (minimized,
    fullscreen, maximized), or the reason (a text) why the screen is too small. Called when something is started,
    after a rejoin, and when the choice is made on the Customize page."""
    side = side or side_of(C.SHARED.get("cfg") or {})
    if side == "off" or not hwnd:
        return None
    u = C.user32
    if u.IsIconic(hwnd) or u.IsZoomed(hwnd) or not (_style(hwnd, GWL_STYLE) & WS_CAPTION):
        return "wait"                    # (minimized, maximized, fullscreen or without a frame: left alone)
    fr = C._window_frame(hwnd)
    if fr is None:
        return "wait"
    outer, client, work, _screen = fr
    plan = C.side_plan(side, outer, client, work)
    if isinstance(plan, str):
        if C.SIDE.get("told") != plan:
            C.SIDE["told"] = plan
            C.log("Macro window next to the game: " + plan + ". The windows are left where they are.")
        return plan
    (gx, gy), (px, py, pw, ph) = plan
    moved = []
    flags = SWP_NOZORDER | SWP_NOACTIVATE
    if (outer[0], outer[1]) != (gx, gy):
        u.SetWindowPos(hwnd, 0, gx, gy, 0, 0, flags | SWP_NOSIZE)
        moved.append("the game")
    panel = find_panel_window()
    if panel:
        if u.IsIconic(panel) or u.IsZoomed(panel):
            u.ShowWindow(panel, 4)                           # SW_SHOWNOACTIVATE: out of minimized / maximized
        r = C.wintypes.RECT()
        got = u.GetWindowRect(panel, C.ctypes.byref(r))
        if not got or (r.left, r.top, r.right - r.left, r.bottom - r.top) != (px, py, pw, ph):
            u.SetWindowPos(panel, 0, px, py, pw, ph, flags)
            moved.append("the macro's window")
        # (XinRosa's test, Dec 11: "my Roblox got focused on top of everything ... but my macro didnt show up, my google
        #  chrome was on top of it". The macro's window is lifted above other programs' windows: made "always on top"
        #  and at once ordinary again, which leaves it in front. It is not given the keyboard, and it sits next to the
        #  game, not over it.)
        lift = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        u.SetWindowPos(panel, C.wintypes.HWND(-1), 0, 0, 0, 0, lift)             # HWND_TOPMOST
        u.SetWindowPos(panel, C.wintypes.HWND(-2), 0, 0, 0, 0, lift)             # HWND_NOTOPMOST
    if moved and C.SIDE.get("told") != (side, gx, gy, px, py, pw, ph):
        C.SIDE["told"] = (side, gx, gy, px, py, pw, ph)
        C.log("Windows: " + SIDES[side] + " (Customize > Window). Roblox is only moved, not changed.")
    return None


# --- v37: the game inside the macro window ("dock"). Gone from the Customize page since v43 (XinRosa, Dec 11: "we are
# gonna remove window option next update ... not attached to it. So it doesnt interfere with rblx at all"): nothing
# switches it on any more (see dock_boot). What is still used of it: dock_heal (a Roblox window an old macro left
# without its title bar gets it back) and the window helpers above it. --------------------------------------------
# (a member, Dec 8: a paid macro he saw had "his screen inside the macro and the macro settings on the side and
#  bottom"; XinRosa: yes, as a setting, off by default, with a choice of layouts.) When it is on, the Roblox window
#  and this settings window sit in one window of the macro's (a plain window with a strip of status, log lines and
#  buttons), each at its place for the chosen layout. The game keeps the macro's one size (FIXED_SIZE), so nothing
#  the macro reads or clicks moves. Turning it off, or closing the macro, puts both windows back as they were.
#  Build 2 (XinRosa's test, Dec 8 23:06: as CHILD windows of the macro's, the game took no mouse and no keys:
#  Roblox only listens as a window of its own): both stay windows of their own. The macro takes their title bar
#  and frame off, makes its own window their owner (Windows then keeps them in front of it, hides them with it and
#  gives them no taskbar button) and holds each over its place, following when the macro's window moves.

DOCK_PANEL_W, DOCK_STRIP_H, DOCK_GAP = 600, 150, 6
DOCK_LAYOUTS = {"right": "settings on the right, the strip (status, log, buttons) under the game",
                "left": "settings on the left, the strip under the game",
                "tall": "settings on the right, no strip"}
DOCK_BG, DOCK_PANEL_BG, DOCK_TEXT, DOCK_MUTED, DOCK_ACCENT = "#0d0f24", "#171a3a", "#eceaf7", "#9aa0d0", "#ffb020"
DOCK = {"thread": None}
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CHILD, WS_POPUP, WS_VISIBLE = 0x40000000, 0x80000000, 0x10000000
WS_CAPTION, WS_THICKFRAME, WS_SYSMENU, WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0x00C00000, 0x00040000, 0x00080000, 0x00020000, 0x00010000
WS_EX_APPWINDOW = 0x00040000
SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED, SWP_SHOWWINDOW = 0x0004, 0x0010, 0x0020, 0x0040
SWP_NOSIZE, SWP_NOMOVE = 0x0001, 0x0002
GWLP_HWNDPARENT = -8          # a top-level window's owner
DOCK_FRAME = WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX     # title bar, frame, its buttons


def dock_layout(cfg):
    lay = (cfg or {}).get("dock_layout", "right")
    return lay if lay in DOCK_LAYOUTS else "right"


def dock_rects(layout):
    """Where everything goes inside the macro's window, as (x, y, w, h): the game, the settings page, the strip
    (None for the "tall" layout), and the window's inside size."""
    gw, gh = C.FIXED_SIZE
    strip = layout != "tall"
    ph = gh + (DOCK_GAP + DOCK_STRIP_H if strip else 0)
    if layout == "left":
        panel, gx = (0, 0, DOCK_PANEL_W, ph), DOCK_PANEL_W + DOCK_GAP
    else:
        panel, gx = (gw + DOCK_GAP, 0, DOCK_PANEL_W, ph), 0
    game = (gx, 0, gw, gh)
    strip_r = (gx, gh + DOCK_GAP, gw, DOCK_STRIP_H) if strip else None
    return game, panel, strip_r, (gw + DOCK_GAP + DOCK_PANEL_W, ph)


def dock_work_area():
    """(left, top, right, bottom) of the screen's free part (no taskbar): the Roblox window's screen, else the main one."""
    try:
        hwnd = C.find_roblox_window()
        fr = C._window_frame(hwnd) if hwnd else None
        if fr:
            return tuple(fr[2])
    except Exception:
        pass
    r = C.wintypes.RECT()
    if C.user32.SystemParametersInfoW(0x30, 0, C.ctypes.byref(r), 0):      # SPI_GETWORKAREA
        return r.left, r.top, r.right, r.bottom
    return 0, 0, C.user32.GetSystemMetrics(0), C.user32.GetSystemMetrics(1)


def dock_fits(layout):
    """None when the macro's window for this layout fits on the screen, else why not (for the Customize page)."""
    _, _, _, (w, h) = dock_rects(layout)
    gsm = C.user32.GetSystemMetrics
    extra_w = 2 * (gsm(32) + gsm(92))                 # SM_CXFRAME + SM_CXPADDEDBORDER, both sides
    extra_h = gsm(4) + 2 * (gsm(33) + gsm(92))       # SM_CYCAPTION + frame
    left, top, right, bottom = dock_work_area()
    free_w, free_h = right - left, bottom - top
    if free_w < w + extra_w or free_h < h + extra_h:
        return (f"this layout needs {w + extra_w}x{h + extra_h} of free screen and this screen has {free_w}x{free_h} "
                "(a 1920x1080 monitor at 100% scaling fits; hiding the taskbar helps a little)")
    return None


def anime_fit_rect(outer, work):
    """Clamp an off-screen app frame in monitor pixels, including the caption and close button."""
    x, y, width, height = outer
    left, top, right, bottom = work
    if width <= 0 or height <= 0 or right <= left or bottom <= top:
        return None
    width, height = min(width, right - left), min(height, bottom - top)
    rect = (max(left, min(x, right - width)), max(top, min(y, bottom - height)), width, height)
    return None if rect == outer else rect


def fit_anime_window(previous=None):
    """Wait for a stable frame. Never resize the game, a snapped maximized window or Classic."""
    if (C.SHARED.get("cfg") or {}).get("ui_style") not in ("anime", "anime_clean"):
        return None
    try:
        hwnd = find_panel_window()
        if not hwnd or C.user32.IsIconic(hwnd) or C.user32.IsZoomed(hwnd):
            return None
        frame = C._window_frame(hwnd)
        if not frame:
            return None
        outer, _, work, _ = frame
        target = anime_fit_rect(outer, work)
        if not target:
            return None
        stable = (hwnd, outer, work)
        if previous == stable and not (C.user32.GetAsyncKeyState(1) & 0x8000):
            C.user32.SetWindowPos(hwnd, 0, *target, SWP_NOZORDER | SWP_NOACTIVATE)
            return (hwnd, outer, work, "tried")
        if previous and previous[:3] == stable:
            return previous
        return stable
    except (AttributeError, OSError, ValueError, TypeError, C.ctypes.ArgumentError):
        return None


def find_panel_window(skip=None):
    """This settings page's app window (Edge / Chrome), or None."""
    found = []

    def on_window(hwnd, _):
        if hwnd != skip and C.user32.IsWindowVisible(hwnd) and not C.user32.GetParent(hwnd):
            cls = C.ctypes.create_unicode_buffer(64)
            C.user32.GetClassNameW(hwnd, cls, 64)
            if cls.value == "Chrome_WidgetWin_1":
                title = C.ctypes.create_unicode_buffer(256)
                C.user32.GetWindowTextW(hwnd, title, 256)
                if title.value.strip() == "XinRosa Macro":
                    found.append(hwnd)
        return True

    C.user32.EnumWindows(C.WNDENUMPROC(on_window), 0)
    return found[0] if found else None


def _style(hwnd, which):
    return int(C.user32.GetWindowLongW(hwnd, which)) & 0xFFFFFFFF


def _set_style(hwnd, which, value):
    C.user32.SetWindowLongW(hwnd, which, C.ctypes.c_long(value & 0xFFFFFFFF).value)    # (the same 32 bits, signed)


def _owner(hwnd):
    """The window that owns this top-level window (0 for none)."""
    get = getattr(C.user32, "GetWindowLongPtrW", None) or C.user32.GetWindowLongW
    return int(get(hwnd, GWLP_HWNDPARENT) or 0)


def _set_owner(hwnd, owner):
    put = getattr(C.user32, "SetWindowLongPtrW", None) or C.user32.SetWindowLongW
    put(hwnd, GWLP_HWNDPARENT, owner or 0)


def _is_host(hwnd):
    """True for a macro's own window with the game inside (this one's or an earlier macro's)."""
    cls, title = C.ctypes.create_unicode_buffer(64), C.ctypes.create_unicode_buffer(64)
    C.user32.GetClassNameW(hwnd, cls, 64)
    C.user32.GetWindowTextW(hwnd, title, 64)
    return cls.value == "TkTopLevel" and title.value.strip() == "XinRosa Macro"


def _lost_frame(hwnd, style):
    """For a window without a title bar that isn't fullscreen: its screen's free area (left, top, right, bottom);
    None for every other window. Roblox is only ever like that when a macro that had the game inside its window
    ended without putting it back (V37 did when it was closed with the settings window's own x: XinRosa, Dec 9)."""
    if style & WS_CAPTION:
        return None
    try:
        fr = C._window_frame(hwnd)
    except Exception:
        fr = None
    if fr is None:
        return None                                  # (can't tell: left alone)
    outer, _client, work, screen = fr
    full = (outer[0] <= screen[0] and outer[1] <= screen[1]
            and outer[0] + outer[2] >= screen[2] and outer[1] + outer[3] >= screen[3])
    return None if full else work


def _frame_back(style, exstyle, rect, work):
    """What a window that lost its title bar and frame (_lost_frame) is given back: (style, exstyle, (x, y, w, h)).
    Its inside stays where it is on the screen, the frame goes around it; the title bar never above the screen."""
    style = (style & ~WS_POPUP) | DOCK_FRAME
    exstyle |= WS_EX_APPWINDOW
    x, y, w, h = rect
    out = C.wintypes.RECT(x, y, x + w, y + h)
    try:
        grow = C.user32.AdjustWindowRectEx
        grow.argtypes = [C.ctypes.POINTER(C.wintypes.RECT), C.wintypes.DWORD, C.wintypes.BOOL, C.wintypes.DWORD]
        grow.restype = C.wintypes.BOOL
        if grow(C.ctypes.byref(out), style & 0xFFFFFFFF, False, exstyle & 0xFFFFFFFF):
            x, y, w, h = out.left, out.top, out.right - out.left, out.bottom - out.top
    except Exception:
        pass
    return style, exstyle, (x, max(y, work[1]), w, h)


class Dock(threading.Thread):
    """The macro's window with the game and the settings page inside. Its own thread owns the window (Tk) and
    looks every half second: a Roblox window that isn't inside yet is taken in (also the new one after a rejoin),
    the game is kept at its size and place, the strip is kept fresh. stop() asks it to put the windows back and
    close; release_all() puts them back from any thread (the bot's exit does that before it ends)."""

    def __init__(self, layout):
        super().__init__(daemon=True, name="dock")
        self.layout = layout
        self.game_r, self.panel_r, self.strip_r, self.size = dock_rects(layout)
        self.saved = {}            # "game" / "panel": (hwnd, (x, y, w, h), style, exstyle) from before they came in
        self.frames = {}           # "game" / "panel": the window handle of the place inside the macro's window
        self.host = None
        self.root = None
        self.stop_asked = False
        self.lock = threading.Lock()
        self.last_try = {"game": 0.0, "panel": 0.0}
        self.tries = {}            # the Roblox window being looked at -> how many looks couldn't size it
        self.ticks = 4             # (the first poll is a full look)
        self.behind = {}           # "game" / "panel": looks in a row that found it behind the macro's own window
        self.said = ""
        self.said_at = 0.0
        self.widgets = {}
        self.log_shown = -1

    # --- taking windows in and putting them back (plain Windows calls: any thread) ---
    def place(self, which):
        """Where this window goes on the screen: (x, y, w, h) of its place in the macro's window."""
        x, y, w, h = self.game_r if which == "game" else self.panel_r
        origin = C.wintypes.POINT(0, 0)
        C.user32.ClientToScreen(self.frames[which], C.ctypes.byref(origin))
        return origin.x, origin.y, w, h

    def adopt(self, which, hwnd):
        with self.lock:
            if self.stop_asked or which in self.saved or not C.user32.IsWindow(hwnd):
                return False               # (stop_asked: the windows are being put back: none is taken in again)
            r = C.wintypes.RECT()
            C.user32.GetWindowRect(hwnd, C.ctypes.byref(r))
            style, exstyle, owner = _style(hwnd, GWL_STYLE), _style(hwnd, GWL_EXSTYLE), _owner(hwnd)
            back, back_style, back_ex = (r.left, r.top, r.right - r.left, r.bottom - r.top), style, exstyle
            # V37 could leave Roblox without its title bar (see dock_release); taken in like that, "as it was" would
            # be without one for good. So: what is put back later is always a whole window on its own.
            if owner and (owner == self.host or not C.user32.IsWindow(owner) or _is_host(owner)):
                owner = 0
            work = _lost_frame(hwnd, style) if which == "game" else None
            if work is not None:
                back_style, back_ex, back = _frame_back(style, exstyle, back, work)
            self.saved[which] = (hwnd, back, back_style, back_ex, owner)
            # a window of its own still (Roblox takes no mouse or keys otherwise), without its title bar and frame,
            # owned by the macro's window: in front of it always, hidden with it, no taskbar button of its own
            _set_style(hwnd, GWL_STYLE, (style & ~(DOCK_FRAME | WS_CHILD)) | WS_POPUP | WS_VISIBLE)
            _set_style(hwnd, GWL_EXSTYLE, exstyle & ~WS_EX_APPWINDOW)
            _set_owner(hwnd, self.host)
            C.DOCK[which] = hwnd
            self.fit(which, hwnd, front=True)
            return True

    def fit(self, which, hwnd, front=False):
        """The window over its place, its inside exactly the size of its place (a frame of its own is allowed for).
        front: also in front of the other windows (when it is taken in: it may have been behind the macro's)."""
        x, y, w, h = self.place(which)
        rect = C.wintypes.RECT()
        order = 0 if front else SWP_NOZORDER
        for _ in range(2):
            C.user32.SetWindowPos(hwnd, 0, x, y, w, h, order | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW)
            if not C.user32.GetClientRect(hwnd, C.ctypes.byref(rect)):
                return
            cw, ch = rect.right - rect.left, rect.bottom - rect.top
            if (cw, ch) == (w, h) or cw <= 0 or ch <= 0:
                return
            w, h = w + (w - cw), h + (h - ch)      # (its own frame takes some: give that much more)

    def release(self, which):
        with self.lock:
            saved = self.saved.pop(which, None)
            if C.DOCK.get(which):
                C.DOCK[which] = None
        if not saved:
            return
        hwnd, (x, y, w, h), style, exstyle, owner = saved
        if not C.user32.IsWindow(hwnd):
            return
        try:
            shown = WS_VISIBLE
            if which == "panel":
                # the settings window back on the taskbar (XinRosa, Dec 9: after "Windows apart" the macro had no
                # button there, as if it were closed). Windows only gives a window its taskbar button when the
                # window is shown: so it is hidden for the moment its owner and styles change, and shown again below.
                C.user32.ShowWindow(hwnd, 0)                  # SW_HIDE
                exstyle |= WS_EX_APPWINDOW
                shown = 0
            _set_owner(hwnd, owner)                           # (on its own again: first of all, see run())
            _set_style(hwnd, GWL_STYLE, (style & ~WS_VISIBLE) | shown)   # (its title bar and frame back)
            _set_style(hwnd, GWL_EXSTYLE, exstyle)
            C.user32.SetWindowPos(hwnd, 0, x, y, w, h, SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)
        except Exception as exc:
            C.log(f"(Game inside the macro window: couldn't put the {'game' if which == 'game' else 'settings'} "
                  f"window back: {type(exc).__name__}: {exc})")

    def release_all(self):
        for which in ("game", "panel"):
            self.release(which)

    def stop(self):
        self.stop_asked = True

    # --- the window (Tk, this thread only) ---
    def run(self):
        try:
            self.show()
        except Exception as exc:
            C.log(f"!! Game inside the macro window: it couldn't be shown ({type(exc).__name__}: {exc}): the "
                  "windows stay as they are")
        finally:
            try:
                self.release_all()
            finally:
                C.DOCK.update(on=False, host=None, game=None, panel=None, release=None)
                self.forget_tk()
                if DOCK.get("thread") is self:
                    DOCK["thread"] = None

    def forget_tk(self):
        """Tk's window and widgets must be let go of in THIS thread, the one that made them: if the last hold on
        them fell in another thread later (the page's, when it is done waiting for this one), Tcl would stop the
        whole program ("Tcl_AsyncDelete: async handler deleted by the wrong thread"). So: every hold dropped
        here, and Python's tidying run here at once, with the automatic one held off for that moment."""
        import gc
        was = gc.isenabled()
        gc.disable()
        try:
            try:
                if self.root is not None:
                    self.root.destroy()            # (if it wasn't yet: a window that failed half-made)
            except Exception:
                pass
            self.root = None
            self.widgets = {}
            gc.collect()
        finally:
            if was:
                gc.enable()

    def show(self):
        import tkinter as tk
        from tkinter import font as tkfont
        root = self.root = tk.Tk()
        root.title("XinRosa Macro")
        root.configure(bg=DOCK_BG)
        root.resizable(False, False)
        w, h = self.size
        left, top, _, _ = dock_work_area()
        root.geometry(f"{w}x{h}+{left}+{top}")
        for which, (x, y, fw, fh) in (("game", self.game_r), ("panel", self.panel_r)):
            f = tk.Frame(root, bg="#000000" if which == "game" else DOCK_PANEL_BG, width=fw, height=fh, bd=0,
                         highlightthickness=0)
            f.place(x=x, y=y, width=fw, height=fh)
            f.pack_propagate(False)
            tk.Label(f, text=("Waiting for the Roblox window..." if which == "game" else "Waiting for the settings page..."),
                     bg=f["bg"], fg=DOCK_MUTED, font=(FONT_NAME, 11)).place(relx=0.5, rely=0.5, anchor="center")
            self.frames[which] = f.winfo_id()
        if self.strip_r:
            self.strip(tk, tkfont)
        root.update_idletasks()
        self.host = int(C.user32.GetAncestor(self.frames["game"], 2))   # GA_ROOT: the window itself
        C.DOCK.update(on=True, host=self.host, game=None, panel=None, release=self.release_all, mode="glue")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<Configure>", self.follow)      # (moved: the game and the settings go with it at once)
        C.log(f"Game inside the macro window: on ({DOCK_LAYOUTS[self.layout]})")
        root.after(300, self.poll)
        root.mainloop()

    def strip(self, tk, tkfont):
        x, y, w, h = self.strip_r
        bar = tk.Frame(self.root, bg=DOCK_PANEL_BG, bd=0, highlightthickness=0)
        bar.place(x=x, y=y, width=w, height=h)
        bar.pack_propagate(False)
        top = tk.Frame(bar, bg=DOCK_PANEL_BG)
        top.pack(fill="x", padx=14, pady=(10, 2))
        self.widgets["status"] = tk.Label(top, text="Ready", bg=DOCK_PANEL_BG, fg=DOCK_TEXT, anchor="w",
                                          font=(FONT_NAME, 11, "bold"))
        self.widgets["status"].pack(side="left", fill="x", expand=True)
        tk.Label(top, text=f"XinRosa Macro V{version()}", bg=DOCK_PANEL_BG, fg=DOCK_MUTED,
                 font=(FONT_NAME, 9)).pack(side="right")
        lines = tk.Frame(bar, bg=DOCK_PANEL_BG)
        lines.pack(fill="x", padx=14)
        self.widgets["lines"] = []
        for _ in range(3):
            lab = tk.Label(lines, text="", bg=DOCK_PANEL_BG, fg=DOCK_MUTED, anchor="w", font=(FONT_NAME, 9))
            lab.pack(fill="x")
            self.widgets["lines"].append(lab)
        row = tk.Frame(bar, bg=DOCK_PANEL_BG)
        row.pack(fill="x", padx=14, pady=(6, 8))
        buttons = [("▶ Raid macro (F7)", lambda: self.press({"a": "start", "what": "raid"})),
                   ("■ Stop", lambda: self.press({"a": "stop"})),
                   ("My plan (F4)", lambda: self.press({"a": "start", "what": "autoraid"})),
                   ("Queue (F5)", lambda: self.press({"a": "start", "what": "queue"})),
                   ("Pause (F2)", lambda: self.press({"a": "pause", "on": not C.PAUSE["on"]})),
                   ("Windows apart", self.on_apart)]
        for text, cmd in buttons:
            tk.Button(row, text=text, command=cmd, bg="#2c3066", fg=DOCK_TEXT, activebackground="#3b3f7a",
                      activeforeground=DOCK_TEXT, relief="flat", bd=0, padx=10, pady=4, cursor="hand2",
                      font=(FONT_NAME, 9)).pack(side="left", padx=(0, 6))
        self.widgets["said"] = tk.Label(row, text="", bg=DOCK_PANEL_BG, fg=DOCK_ACCENT, anchor="w", font=(FONT_NAME, 9))
        self.widgets["said"].pack(side="left", fill="x", expand=True, padx=(6, 0))

    def press(self, req):
        try:
            do(req)
        except ValueError as exc:
            self.say(str(exc))
        except Exception as exc:
            self.say(f"{type(exc).__name__}: {exc}")

    def say(self, text):
        self.said, self.said_at = text, time.time()

    def on_apart(self):
        """The strip's "Windows apart" button: the setting off, the windows back (the macro keeps running)."""
        try:
            cfg_set({"dock": False})
        except Exception:
            pass
        self.stop()

    def on_close(self):
        """The window's X: the windows back, then the macro ends (closing its window has always closed it)."""
        self.stop()                # (first: nothing is taken in again from here on)
        self.release_all()
        STATE["close"] = True

    def poll(self):
        if self.stop_asked:
            self.release_all()
            try:
                self.root.destroy()
            except Exception:
                pass
            return
        self.ticks += 1
        try:
            if self.ticks % 5 == 0:
                self.look()                # (every half second: a window to take in, the strip)
            else:
                self.follow()              # (ten times a second: both windows over their places)
        except Exception as exc:
            if self.said_at < time.time() - 30:
                self.say(f"{type(exc).__name__}: {exc}")
        self.root.after(100, self.poll)

    def look(self):
        if self.stop_asked:
            return
        now = time.time()
        for which in ("game", "panel"):
            hwnd = C.DOCK.get(which)
            if hwnd and not C.user32.IsWindow(hwnd):          # (gone: Roblox closed, or the page's window did)
                with self.lock:
                    self.saved.pop(which, None)
                    C.DOCK[which] = None
                hwnd = None
            if hwnd:
                self.keep(which, hwnd)
                self.in_front(which, hwnd)
            elif now - self.last_try[which] >= 1.5:
                self.last_try[which] = now
                cand = None
                if which == "game":
                    cand = next((h for h in C.find_roblox_windows() if not C.user32.GetParent(h)), None)
                    if cand and C.user32.IsIconic(cand):
                        C.user32.ShowWindow(cand, C.SW_RESTORE)
                        cand = None                            # (next look, once it is up)
                    elif cand:
                        sized = False
                        C.FIXED["no_alarm"] = True             # (these tries are the dock's own: no red card, no Discord)
                        try:
                            sized = bool(C.fixed_window(cand, force=True))   # (leaves fullscreen first, like the macro does)
                        except BaseException:                  # (Stopped, or Windows saying no)
                            pass
                        finally:
                            C.FIXED["no_alarm"] = False
                        tries = 0 if sized else self.tries.get(cand, 0) + 1
                        self.tries = {cand: tries} if 0 < tries < 4 else {}
                        if 0 < tries < 4 and C.fixed_wanted():
                            cand = None                        # (Roblox's little loading window can't be sized: it is
                                                               #  left alone; a real one that won't size goes in at the 4th look)
                else:
                    cand = find_panel_window()
                if cand and self.adopt(which, cand):
                    C.log("Game inside the macro window: the " + ("game" if which == "game" else "settings page")
                          + " is inside now")
        if self.strip_r:
            self.fresh()

    def keep(self, which, hwnd):
        """The window stays over its place, at its size, without its frame: the macro's window was moved, Roblox
        sized itself again while loading, or it put its title bar back on."""
        if C.user32.IsIconic(self.host):
            return                                             # (minimized: Windows hides the two with it)
        # (the settings window keeps the title bar the browser draws inside it, with its own - [] x: build 3 hid it
        #  by cutting it out of the window, and Windows then showed a dark strip over the macro's own title bar and
        #  its x (XinRosa's screenshot, 23:39). So it stays; its - and [] are undone here, its x closes the macro.)
        if C.user32.IsIconic(hwnd) or C.user32.IsZoomed(hwnd):
            C.user32.ShowWindow(hwnd, 4)                       # SW_SHOWNOACTIVATE: minimized or maximized alone: back
        x, y, w, h = self.place(which)
        r, outer = C.wintypes.RECT(), C.wintypes.RECT()
        if not C.user32.GetClientRect(hwnd, C.ctypes.byref(r)) or not C.user32.GetWindowRect(hwnd, C.ctypes.byref(outer)):
            return
        style = _style(hwnd, GWL_STYLE)
        if style & (WS_CAPTION | WS_THICKFRAME):
            _set_style(hwnd, GWL_STYLE, (style & ~DOCK_FRAME) | WS_POPUP | WS_VISIBLE)
            self.fit(which, hwnd)
        elif (r.right - r.left, r.bottom - r.top) != (w, h) or (outer.left, outer.top) != (x, y):
            self.fit(which, hwnd)

    def in_front(self, which, hwnd):
        """Windows keeps a window in front of its owner by itself, but only from the next time their order
        changes: if the macro's own window is what shows at the middle of this window's place, the window is
        still behind it, and is brought in front (without taking the keyboard). Another program's window over the
        place is the user's business: nothing is done then."""
        if C.user32.IsIconic(self.host):
            return
        x, y, w, h = self.place(which)
        shown = C.user32.GetAncestor(C.user32.WindowFromPoint(C.wintypes.POINT(x + w // 2, y + h // 2)), 2)   # GA_ROOT
        if shown != self.host:
            self.behind[which] = 0
            return
        self.behind[which] = self.behind.get(which, 0) + 1
        C.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)        # (to the front)
        if self.behind[which] >= 3:        # (Windows wouldn't have it: the macro's own window goes right behind it)
            C.user32.SetWindowPos(self.host, hwnd, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            if self.behind[which] == 3:
                C.log("(Game inside the macro window: the " + ("game" if which == "game" else "settings page")
                      + " stayed behind the macro's window: put in front the other way)")

    def follow(self, event=None):
        """The macro's window moved (Tk says so at once): the two windows go with it."""
        for which in ("game", "panel"):
            hwnd = C.DOCK.get(which)
            if hwnd and which in self.saved and C.user32.IsWindow(hwnd):
                try:
                    self.keep(which, hwnd)
                except Exception:
                    pass

    def fresh(self):
        """The strip: what the macro does, the last log lines, a word from a button."""
        try:
            kind, text = status()
        except Exception:
            kind, text = "ready", "Ready"
        self.widgets["status"].config(text=text, fg=DOCK_ACCENT if kind in ("run", "queue", "rejoin") else
                                      "#ffd27a" if kind == "paused" else DOCK_TEXT)
        drain_log()
        with LOCK:
            last = list(LOG)[-3:]
        if last and last[-1][0] != self.log_shown:
            self.log_shown = last[-1][0]
            for lab, item in zip(self.widgets["lines"], last + [None] * (3 - len(last))):
                lab.config(text=f"{item[1]} {item[2]}"[:150] if item else "")
        said = self.said if time.time() - self.said_at < 6 else ""
        if self.widgets["said"]["text"] != said:
            self.widgets["said"].config(text=said)


FONT_NAME = "Segoe UI"


def dock_apply(cfg, why=""):
    """The setting as saved: the dock on (started) or off (stopped). Raises ValueError when it can't be on."""
    want = bool(cfg.get("dock"))
    layout = dock_layout(cfg)
    thread = DOCK.get("thread")
    if thread is not None and thread.is_alive() and thread.stop_asked:
        thread.join(5.0)                                     # (one on its way out: let it finish first)
    running = thread is not None and thread.is_alive()
    if running and (not want or thread.layout != layout):
        thread.stop()
        thread.join(5.0)
        running = thread.is_alive()
        if running and want:
            raise ValueError("Game inside the macro window: the window is still closing: try again in a moment")
    if want and not running:
        try:
            import tkinter  # noqa: F401 (the window toolkit that comes with Python: the macro's window is made with it)
        except ImportError:
            raise ValueError("Game inside the macro window: this Python has no tkinter (the window toolkit), so the "
                             "window can't be made here") from None
        why_not = dock_fits(layout)
        if why_not:
            raise ValueError("Game inside the macro window: " + why_not)
        thread = Dock(layout)
        DOCK["thread"] = thread
        thread.start()


def dock_heal():
    """On start: a Roblox window an earlier macro left without its title bar and frame (V37, see dock_release; or
    a macro that was force-closed with the game inside) gets them back. A fullscreen Roblox is left alone."""
    try:
        for hwnd in C.find_roblox_windows():
            style = _style(hwnd, GWL_STYLE)
            work = _lost_frame(hwnd, style)
            if work is None:
                continue
            owner = _owner(hwnd)
            if owner and C.user32.IsWindow(owner) and not _is_host(owner):
                continue                                     # (another program's owned window: not the macro's doing)
            r = C.wintypes.RECT()
            if not C.user32.GetWindowRect(hwnd, C.ctypes.byref(r)):
                continue
            style, exstyle, (x, y, w, h) = _frame_back(style, _style(hwnd, GWL_EXSTYLE),
                                                       (r.left, r.top, r.right - r.left, r.bottom - r.top), work)
            small = bool(C.user32.IsIconic(hwnd))            # (minimized: only its frame, its place is not known now)
            _set_owner(hwnd, 0)
            _set_style(hwnd, GWL_STYLE, style | WS_VISIBLE)
            _set_style(hwnd, GWL_EXSTYLE, exstyle)
            C.user32.SetWindowPos(hwnd, 0, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
                                  | ((SWP_NOMOVE | SWP_NOSIZE) if small else 0))
            C.log("Roblox window: its title bar was missing (a macro ended while the game was inside its window): "
                  "put back.")
    except Exception as exc:
        C.log(f"(Roblox window, title bar check: {type(exc).__name__}: {exc})")


def dock_boot():
    """On start. v43: "Game inside the macro window" is gone. Where it was on, it is switched off in the saved
    settings and the log says so once; the game and the macro are two ordinary windows."""
    try:
        cfg = C.load_user_config() or {}
        if cfg.get("dock"):
            cfg_set({"dock": False})
            C.log("\"Game inside the macro window\" was removed in version 43: the game and the macro are two "
                  "ordinary windows now. New on the Customize page: \"Macro window next to the game\" (it puts the "
                  "two side by side without touching Roblox).")
    except Exception as exc:
        C.log(f"(the old \"Game inside the macro window\" setting: {type(exc).__name__}: {exc})")


def dock_release():
    """Before the macro ends: the game and settings windows back on their own (from any thread).
    The dock is told to stop first. V37 didn't: closed with the settings window's own x (the page gone, so the
    macro ends by this way), the dock's next look, a moment after the game was put back here, took the game in
    again, and the macro ended holding it: Roblox was left without its title bar (XinRosa's log, Dec 8 23:45:42,
    "the game is inside now" three seconds before the next start)."""
    thread = DOCK.get("thread")
    if thread is not None and thread.is_alive():
        try:
            thread.stop()
            thread.release_all()
            time.sleep(0.5)      # (a moment for the browser to note its window's own place again before it is ended)
        except Exception:
            pass


def window_closed(program_ended, ended_at):
    """True when the window is really gone. Closing the window closes the bot (like the old window), but a page
    that only went quiet must never stop a running bot: a hidden page is slowed down, and can even be unloaded,
    by the browser while Roblox is in front.

    Signs of life: the open line (/api/live), the page asking for news, and its goodbye (sent when it closes)."""
    now = time.time()
    if STATE["live"] > 0:
        if program_ended and ended_at and now - ended_at > 4:
            STATE["handed"] = True       # (the window lives in another browser process: watch the page instead)
        return False
    bye, seen = STATE["bye"], max(STATE["seen"], STATE["live_t"])
    if bye and bye >= seen - 2.5:        # it said goodbye and nothing came after (the open line notices a moment later)
        if program_ended and not STATE.get("handed"):
            return True
        return now - bye > 4             # (a reload says goodbye too, and is back within a second or two)
    if not program_ended:
        return False                     # no goodbye and the browser still runs: asleep or unloaded, not closed
    if not STATE.get("handed"):
        return now - seen > 5            # the browser ended without a goodbye (ended by Windows, crashed)
    return now - seen > 20 and not busy()  # other browser process, page silent: only when nothing is running


def run():
    """Start the bot and show the new window. Comes back only if the window could NOT be shown: then it returns
    True (the bot is already started: the caller shows the old window with start_bot=False)."""
    if not PAGE.exists():
        raise FileNotFoundError("ui.html is missing")
    sys.argv = [sys.argv[0]]  # (the bot reads its own command line)
    layout = WindowSnap()
    C.SIDE["layout"] = layout
    threading.Thread(target=C.main, daemon=True, name="bot").start()
    STATE["bot"] = True       # (gui.py reads this: the bot must never be started twice)
    httpd, url = serve()
    proc = open_window(url)
    if proc is None:
        C.SIDE.pop("layout", None)
        httpd.shutdown()
        STATE["why"] = "browser"     # (v28: gui.py shows a pop-up saying so, instead of opening the old window quietly)
        print("The new window needs Microsoft Edge or Chrome: neither was found.")
        return True
    t0 = time.time()
    while time.time() - t0 < 25 and STATE["hits"] == 0:      # (the page asks for /api/state as soon as it's up)
        if proc.poll() is not None and time.time() - t0 > 4:
            break
        time.sleep(0.2)
    if STATE["hits"] == 0:
        try:
            proc.terminate()
        except OSError:
            pass
        C.SIDE.pop("layout", None)
        httpd.shutdown()
        STATE["why"] = "open"
        print("The new window didn't open.")
        return True
    C.log("Window: open (" + ("Edge" if "edge" in os.path.basename(proc.args[0]).lower() else "Chrome") + ").")
    C.SIDE["fn"] = side_place                                # (v43: the macro's window next to the game, at each start)
    dock_heal()                                              # (a Roblox window left without its title bar: back)
    dock_boot()                                              # (v43: "game inside the macro window" is gone: saved as off)
    ended = None
    fit_state = None
    while not (STATE.get("close") or window_closed(proc.poll() is not None, ended)):
        layout.tick()
        fit_state = None if busy() or C.WATCH.get("on") else fit_anime_window(fit_state)
        if proc.poll() is not None and ended is None:
            ended = time.time()
        time.sleep(0.25)
    layout.close()
    dock_release()                                           # (v37: the game window on its own again, first of all)
    if proc.poll() is None:                                  # (the page is gone but its program lingers: end it)
        try:
            proc.terminate()
        except OSError:
            pass
    if busy():
        C.QUEUE["stop"] = C.QUEUE["on"]
        C.STOP.set()
        time.sleep(0.3)
    C.crash_clean()                                          # (v37: a normal close: nothing to report at the next start)
    os._exit(86 if STATE.get("picker") else 0)
