"""Local game picker. A running game owns a process and all of its listeners."""
import json
import os
import subprocess
import sys
import tempfile
import secrets
import time
import threading
from pathlib import Path

ROOT=Path(__file__).resolve().parent
STORAGE=ROOT/'local-games'
import game_catalog
import hub_runtime
RETURN=86
NO_GAME='(No Game Yet)'

def read(path):
    try:
        data=json.loads(path.read_text(encoding='utf-8-sig'))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError,RecursionError):return {}

ENTRIES=game_catalog.entries(ROOT,read(STORAGE/'hub.json'))
GAMES={k:v[:3] for k,v in ENTRIES.items()}

def atomic(path,data):
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile('w',dir=path.parent,encoding='utf-8',delete=False) as f:
        json.dump(data,f)
    os.replace(f.name,path)

_selected=None
def selected():
    global _selected
    if _selected:return _selected
    # Windows venv redirectors may be an intermediate process. Bind this specific
    # launch to a matching argument and environment value, then consume both.
    game=os.environ.get('XR_GAME')
    claim=os.environ.get('XR_CLAIM','')
    marker='--xr-child='+claim
    if claim and game in GAMES and marker in sys.argv:
        if not hub_runtime.retain(os.environ.pop('XR_KEEP_LOCK','')):raise SystemExit(2)
        sys.argv.remove(marker)
        os.environ.pop('XR_CLAIM',None)
        _selected=game
    return _selected

# Clients are loaded only inside the selected game. The picker registers no hotkeys.
DEFAULT=next(iter(GAMES))
CLIENTS={k:v[3] for k,v in ENTRIES.items()}

def choice(x,y):
    if 169<=y<=350:
        if 33<=x<=337:return DEFAULT
        if 355<=x<=660 and len(GAMES)>1:return tuple(GAMES)[1]
    return None

def remembered():
    key=read(STORAGE/'choice.json').get('game')
    return key if isinstance(key,str) and key in GAMES else None

def remember(key, checked):
    if key not in GAMES:raise ValueError("Unknown game")
    atomic(STORAGE/'choice.json',dict(game=key if checked else None))


def pick(root=None):
    import tkinter as tk
    win=root or tk.Tk()
    win.title('XinRosa Macro')
    try:win.iconbitmap(default=str(ROOT/'icons/icon.ico'))
    except Exception:pass
    win.configure(bg='#10111b')
    w,h=694,424
    win.resizable(False,False)
    win.geometry(f'{w}x{h}+{max(0,(win.winfo_screenwidth()-w)//2)}+{max(0,(win.winfo_screenheight()-h)//2)}')
    panel=tk.Canvas(win,width=w,height=h,bg='#10111b',highlightthickness=0)
    panel.pack()
    answer=[None]
    saved=tk.BooleanVar(master=win,value=remembered() is not None)
    def choose(key=None):
        if key is not None and key not in GAMES:return
        if key:
            try:remember(key, saved.get())
            except OSError:
                from tkinter import messagebox
                messagebox.showwarning("Select a Game","Could not save your choice. Check folder access.",parent=win)
        answer[0]=key
        win.destroy()
    def txt(x,y,v,size=11,col='#f5f5fc',bold=False):
        return panel.create_text(x,y,text=v,anchor='nw',fill=col,font=('Segoe UI',-size,'bold' if bold else 'normal'))
    def card(x,y,a,b,fill,edge):
        r=18
        return panel.create_polygon(x+r,y,a-r,y,a,y,a,y+r,a,b-r,a,b,a-r,b,x+r,b,x,b,x,b-r,x,y+r,x,y,
                                    fill=fill,outline=edge,width=1,smooth=True,splinesteps=25)
    for x,dy,colour in ((34,0,'#ff6297'),(34,1,'#9b8dff')):
        shift=14*dy
        panel.create_line(x+shift,32,x+15-shift,49,fill=colour,width=5)
    txt(61,28,'XinRosa',17,bold=True)
    txt(143,32,'/    GAME HUB',11,'#9496ab',True)
    txt(32,74,'Select a Game',33,bold=True)
    txt(34,125,'Choose a game to load its settings, stats and hotkeys.',15,'#abaec5')
    on=card(33,169,337,350,'#231e38','#66548d')
    alt=choice(400,220)
    other=card(355,169,660,350,'#163230' if alt else '#171823','#398679' if alt else '#2c2e40')
    panel.create_oval(55,193,109,247,fill='#382b58',outline='#584374')
    panel.create_polygon(81,199,88,213,100,218,88,223,81,239,75,223,63,218,75,213,fill='#f699d0')
    panel.create_polygon(94,197,96,202,101,204,96,206,94,211,92,206,87,204,92,202,fill='#fff1fe')
    txt(54,265,GAMES[DEFAULT][0],21,bold=True)
    txt(55,307,'Open macro',14,'#e1bffa',True)
    panel.create_line(282,318,307,318,fill='#e1bffa',arrow='last',width=2)
    panel.create_oval(378,193,432,247,outline='#72dac4' if alt else '#3e4156',width=2,dash=(4,5))
    txt(391,195,'+' if not alt else 'o',32,'#72dac4' if alt else '#595d73')
    txt(377,265,GAMES[alt][0] if alt else NO_GAME,21,'#f1fff9' if alt else '#787c90',True)
    txt(378,307,'Open macro' if alt else 'Unavailable',14,'#72dac4' if alt else '#777b91')
    txt(34,377,'Macro hotkeys are off while you choose.',13,'#a4a7bf')
    tk.Checkbutton(win,variable=saved,text="Remember my game",bg='#10111b',fg='#f5f5fc',
                   activebackground='#10111b',activeforeground='#e1bffa',selectcolor='#382b58',
                   font=('Segoe UI',-14),cursor='hand2').place(x=470,y=369)
    hit=panel.create_rectangle(33,169,337,350,outline='',fill='')
    def hover(e):
        live=choice(e.x,e.y)
        panel.itemconfig(on,fill='#332950' if live==DEFAULT else '#231e38')
        if alt:panel.itemconfig(other,fill='#24524b' if live==alt else '#163230')
        panel.configure(cursor='hand2' if live else '')
    def click(e):
        k=choice(e.x,e.y)
        if k:choose(k)
    panel.bind('<Motion>',hover)
    panel.bind('<ButtonRelease-1>',click)
    win.bind('<Return>',lambda e:choose(DEFAULT))
    win.bind('<Escape>',lambda e:choose())
    win.protocol('WM_DELETE_WINDOW',choose)
    win.mainloop()
    return answer[0]


def enabled():
    return read(ROOT/'config.json').get('use_hub') is True

def crash_enabled():
    return read(ROOT/'config.json').get('crash_resume') is True

def run_file(game):
    # A process can only request one of its own registered actions. No command line, arguments or URLs.
    if game not in ENTRIES:raise ValueError("Unknown game")
    return hub_runtime.paths(STORAGE,game)/'last-run.json'

def allowed_job(game,item):
    if not isinstance(item,(list,tuple)) or len(item)!=2 or game not in ENTRIES:return None
    task,index=item
    if type(task)!=str or task not in ENTRIES[game][4] or type(index)!=int or index<0:return None
    return (task,index)

def checkpoint(game,claim,job):
    """What runs right now: (name, step, the game window's process), or None: nothing should come back."""
    if not claim or game!=selected():return
    # First delete the run permission when stopping. A locked or stale file
    # from an earlier launch cannot match another process.
    path=run_file(game)
    if job is None:
        path.unlink(missing_ok=True)
        return
    if allowed_job(game,job[:2]):
        atomic(path,{'session':claim,'mode':list(job[:2]),'client':int(job[2]) if len(job)>2 and job[2] else 0})

def last_job(game,claim):
    rec=read(run_file(game))
    if not claim or rec.get("session")!=claim:return None
    job=allowed_job(game,rec.get('mode'))
    if not job:return None
    pid=rec.get('client')
    return (*job,pid if type(pid)==int and pid>0 else 0)

def crash_note():
    """What Python itself wrote about a crash of this run (crash.txt is emptied at every start and every normal close)."""
    try:return (ROOT/'crash.txt').read_text(encoding='utf-8',errors='replace')
    except OSError:return ''

def crashed(code,note=None):
    """A real crash, not someone ending the macro. Task Manager and Windows shutting down never bring it back."""
    code&=0xffffffff
    if code in (0xC000013A,0xC0000142,0x40010004):return False       # Ctrl+C / signing out / Windows shutting down
    if code>=0xC0000000:return True                                  # an access violation, a stack overflow, ...
    return code!=0 and 'Fatal Python error' in (crash_note() if note is None else note)

def supervise(picker=pick,spawn=subprocess.call):
    # Without the Game Hub this process is only here to bring the macro back after a crash. No picker then.
    hidden=crash_enabled() and not enabled()
    game=DEFAULT if hidden else remembered()
    retry=None
    misses=[]
    while True:
        if game is None:
            game=picker()
            if game is None:return 0
        if game not in ENTRIES:raise ValueError("Unknown game")
        _,script,cwd,_,_,options=ENTRIES[game]
        claim=secrets.token_hex(12)
        env=dict(os.environ,XR_GAME=game,XR_CLAIM=claim,XR_KEEP_LOCK='1')
        env.update(options)
        for name in ('XR_RECOVER','XR_ATTEMPT','XR_PICKER_HIDDEN','XR_RECOVERY_NOTICE'):env.pop(name,None)
        if hidden:env['XR_PICKER_HIDDEN']='1'
        opted=crash_enabled()
        if opted:
            env['XR_ATTEMPT']=claim
            if retry:env['XR_RECOVER']=json.dumps(retry)
        command=lambda mark:[sys.executable,'-W','ignore','-u',str(script),'--xr-child='+mark,*sys.argv[1:]]
        code=spawn(command(claim),cwd=str(cwd),env=env)
        if code==RETURN:
            if hidden:return 0
            game,retry=None,None
            misses.clear()
            continue
        if not opted or not crash_enabled() or not crashed(code):return code
        try:retry=last_job(game,claim)
        except (ValueError,OSError):retry=None
        if not retry:return code
        now=time.monotonic()
        misses=[t for t in misses if now-t<300]
        if len(misses)>=3:
            # The run itself keeps crashing it. Open the window once more, without starting anything.
            env.pop('XR_RECOVER',None)
            env.pop('XR_ATTEMPT',None)
            env['XR_RECOVERY_NOTICE']='1'
            env['XR_CLAIM']=claim=secrets.token_hex(12)
            return spawn(command(claim),cwd=str(cwd),env=env)
        time.sleep((1,4,12)[len(misses)])
        if not crash_enabled():return code
        misses.append(now)
