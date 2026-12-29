"""Own raid paths: played by hand once, cut into parts, saved, shared as a small .xrpath file.
No input or window access on import."""
import json
import math
import re
import threading
import time
import unicodedata

LIMIT=65536                 # one path file
LONGEST=45                  # seconds in one part
SETTLED=5.0                 # standing still this long at the boss: you are where you want to fight
SUFFIX=".xrpath"
MOVES=frozenset(("w","a","s","d","space","q","g","shift"))          # what the recorder watches
# In a file G is "mount" or "dismount": it is only pressed when the Mount button says so, like the built-in paths.
KEYS=frozenset(("w","a","s","d","space","q","shift","mount","dismount"))
SCANS={"w":0x11,"a":0x1e,"s":0x1f,"d":0x20,"space":0x39,"q":0x10,"g":0x22,"shift":0x2a}
RESERVED={"default","default (7/7)","built-in","use the built-in path","padrão","padrão (7/7)"}
LOCK=threading.RLock()
PENDING={}                  # raid -> a won recording that isn't saved yet (also in DRAFT, so a restart keeps it)
LOADED=set()
FAILURES=set()              # paths that failed STRIKES times in a row: the built-in path until the next start
STRIKES=3
COUNTS={}
PROOF="completed-segments-v3"
DRAFT="path_draft.json"

def language(pt,en,br):
    return br if pt else en

class Problem(ValueError):
    def __init__(self,en,br):
        super().__init__(en)
        self.br=br
    def tell(self,pt):
        return language(pt,str(self),self.br)

def layout(recipe,total):
    # What a saved path really needs: the rooms, the number of parts, and where the cards and the last fight are.
    # The start rules may change in a later version. A saved path stays usable then.
    return str(total)+"|"+"".join("c" if p.get("cards") else "b" if p.get("fight") else "p" for p in recipe)

def gates(recipe):
    return [p for p in recipe if "keys" in p]

def clean(value,chars,empty=False):
    if type(value)!=str or not (0 if empty else 1)<=len(value)<=chars or value!=value.strip() or value!=unicodedata.normalize("NFC",value):
        raise Problem("Check the path name or note length.","Confira o tamanho do nome ou da nota.")
    if any(not(ch.isalnum() or ch in " .,'_()-+!%") for ch in value) or ".." in value or re.search(
            r"(?i)(?:www\.|\.(?:com|net|org|gg|io|me|br)\b|\b(?:token|webhook|password|bearer|senha|cookie)\b|\d{10,}|\b\w{28,}\b)",value):
        raise Problem("Use a short name and note without links or personal details.","Use nome e nota curtos, sem links ou dados pessoais.")
    if not empty and value.casefold() in RESERVED:
        raise Problem("Choose your own name.","Escolha outro nome.")
    return value

def badpart(i):
    return Problem(f"Part {i} has invalid keys or timing.",f"Confira as teclas e os tempos da parte {i}.")

def duration(keys):
    return round(max((t+d for t,k,d in keys),default=0),3)

def check_part(keys,i):
    # An empty part is fine: you stood still until the next room. Only the first one must walk.
    if type(keys)!=list or (not keys and i==1):raise badpart(i)
    last=-1
    until={}
    for row in keys:
        if type(row)!=list or len(row)!=3:raise badpart(i)
        t,k,d=row
        if type(k)!=str or k not in KEYS:raise badpart(i)
        for x in (t,d):
            if type(x) not in (float,int) or not 0<=x<=LONGEST or not math.isfinite(x) or round(x,3)!=x:raise badpart(i)
        if (last==-1 and t!=0) or t<last or t<until.get(k,0)-.00001 or d<.015 or d>(40 if k=="shift" else 20) or t+d>LONGEST:
            raise badpart(i)
        until[k]=t+d
        last=t
    if i==1 and not {"w","a","s","d"}&set(until):raise badpart(i)
    return keys

def triggers(recipe,total):
    # A skull gate in room r and an area gate in r+1 are the two ways
    # to enter the same room. Preserve the opening and any joined leg.
    out=[]
    for i,p in enumerate(gates(recipe)):
        a,b=p["area"],p["skull"]
        target=min(total, (a or 1)+(b==0))
        choices={"area":(target,None),"skull":(max(1,target-1),0)}
        initial="area" if b is None else "skull"
        if a is None:
            initial="start" if i==0 else "continue"
            choices={initial:(None,None)}
        out.append((initial,choices))
    return out

def default_triggers(recipe,total):
    return [mode for mode,_ in triggers(recipe,total)]

# Dead Man's Run: every part starts the moment the skull is 0, in your own and imported paths too. No other choice there.
ONE_RULE=("deadman",)

def offered(raid,recipe,total):
    """The start rules that can be picked for each part of this raid."""
    known=triggers(recipe,total)
    return [(base,{base:ways[base]}) for base,ways in known] if raid in ONE_RULE else known

def fit_triggers(items,raid,recipe,total):
    # A rule this version doesn't know for a part falls back to the built-in rule of that part.
    return [name if name in valid else base for name,(base,valid) in zip(items,offered(raid,recipe,total))]

def check_triggers(items,recipe,total):
    opts=triggers(recipe,total)
    if type(items)!=list or len(items)!=len(opts) or any(x not in ("area","skull","start","continue") for x in items if type(x)==str) or any(type(x)!=str for x in items):
        raise Problem("Check each part’s start rule.","Confira o início de cada parte.")
    return items

def check_parts(parts,recipe):
    count=len(gates(recipe))
    if type(parts)!=list or len(parts)!=count:
        found=len(parts) if type(parts)==list else 0
        n=min(found,count)+1
        raise Problem(f"Check part {n}. Expected {count} parts, found {found}.",f"Confira a parte {n}. Esperava {count} partes, recebi {found}.")
    for i,keys in enumerate(parts,1):check_part(keys,i)
    return parts

def pack(doc):
    data=json.dumps(doc,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf8")
    if not 0<len(data)<=LIMIT:raise Problem("Path file exceeds 64 KiB.","O arquivo excede 64 KiB.")
    return data

def check_fight(fight):
    """The boss part of a path, only there when it was recorded: the walk to the boss, the seconds before its first step,
    the walk to the chest after the win, and the Chests setting it was made for."""
    bad=Problem("Check the boss part of this path.","Confira a parte do chefe deste caminho.")
    if type(fight)!=dict or set(fight)!={"wait","keys","chest","mode"} or fight["mode"] not in ("small","both"):raise bad
    wait=fight["wait"]
    if type(wait) not in (float,int) or not 0<=wait<=10 or round(wait,3)!=wait:raise bad
    for keys in (fight["keys"],fight["chest"]):
        try:check_part(keys,2)              # (it may be empty: you stood still)
        except Problem:raise bad from None
    return fight

def fight_part(doc):
    fight=doc.get("boss") if type(doc)==dict else None
    return {k:fight[k] for k in ("wait","keys","chest","mode")} if fight else None

def validate(doc,raid,recipe,total):
    if type(doc)!=dict or set(doc)-{"boss"}!={"raid","layout","version","name","parts","note","triggers"}:
        raise Problem("Invalid path fields.","Campos inválidos no caminho.")
    if "boss" in doc:check_fight(doc["boss"])
    if doc["raid"]!=raid:raise Problem("This file is for another raid.","Arquivo de outra raid.")
    if type(doc["version"])!=int or not 77<=doc["version"]<=99999:
        raise Problem("Unknown path version.","Versão desconhecida do caminho.")
    if doc["layout"]!=layout(recipe,total):
        raise Problem("This raid has a new layout. Record the path again.","Esta raid tem um mapa novo. Grave o caminho de novo.")
    clean(doc["name"],42)
    clean(doc["note"],128,True)
    check_parts(doc["parts"],recipe)
    check_triggers(doc["triggers"],recipe,total)
    pack(doc)
    return doc

def unpack(raw,raid,recipe,total):
    def unique(items):
        if len(items)!=len(dict(items)):raise ValueError()
        return dict(items)
    def reject(_):raise ValueError()
    try:
        if type(raw)!=str or len(raw)>LIMIT or len(raw.encode("utf8"))>LIMIT:
            raise Problem("Pick a small .xrpath file up to 64 KiB.","Escolha um .xrpath de até 64 KiB.")
        doc=json.loads(raw,object_pairs_hook=unique,parse_constant=reject)
        if type(doc)==dict:
            doc.setdefault("note","")
            for keys in doc["parts"] if type(doc.get("parts"))==list else ():
                for row in keys if type(keys)==list else ():
                    if type(row)==list and len(row)==3 and row[1]=="g":row[1]="mount"
        return validate(doc,raid,recipe,total)
    except Problem:raise
    except (ValueError,TypeError,OverflowError,RecursionError,UnicodeError):
        raise Problem("Unreadable .xrpath file. Nothing changed.","Arquivo .xrpath inválido. Nada foi alterado.") from None

def book(cfg,raid):
    """The saved paths of a raid. They belong to every profile. Only the pick is the profile's own."""
    data=cfg.get("segment_library")
    obj=data.get(raid) if type(data)==dict else None
    paths=obj.get("paths") if type(obj)==dict else None
    pick=cfg.get("segment_pick")
    name=pick.get(raid) if type(pick)==dict else None
    return {"paths":paths if type(paths)==dict else {},"active":name if type(name)==str and name else None}

def item_for(entry,raid,recipe,total):
    if type(entry)!=dict or entry.get("source")!=PROOF:raise Problem("Record this route again.","Grave este caminho de novo.")
    return validate(entry.get("doc"),raid,recipe,total)

def selected(cfg,raid,recipe,total,report=None):
    rack=book(cfg,raid)
    name=rack["active"]
    if not name:return None
    try:
        doc=item_for(rack["paths"].get(name),raid,recipe,total)
        if doc["name"]!=name:raise ValueError()
    except (ValueError,KeyError,TypeError,OverflowError,RecursionError):
        if report:report("layout")
        return None
    if signature(doc) in FAILURES:
        if report:report("failed")
        return None
    return doc

def signature(doc):
    return (doc["raid"],doc["layout"],json.dumps(doc["parts"],separators=(",",":")))

class Fight:
    """The boss played by hand, after the rooms: the walk to it, and the walk to the chest after the win."""
    def __init__(self,seen,mode,mounted=None,sight=False):
        self.seen,self.mode,self.mounted=seen,mode,mounted       # (seen: when the boss bar came up)
        self.sight=sight                # (the macro finds the chests itself in this raid: only the walk to the boss)
        self.events=[]                  # (down, key, up)
        self.down={}
        self.rides=[]
        self.es=[]                      # (every E, and when a chest's own prompt was seen: "small", "big" or None)
        self.prompts=[]
        self.e_down=False
        self.won=None
    def keys(self,t,held):
        for k in list(self.down):
            if k not in held:self.events.append((self.down.pop(k),k,t))
        for k in MOVES:
            if k in held and k not in self.down:
                self.down[k]=t
                if k=="g":
                    self.rides.append((t,"dismount" if self.mounted is True else "mount"))
                    self.mounted=self.mounted is not True
        if "e" in held and not self.e_down:self.es.append(t)
        self.e_down="e" in held
    def victory(self,t):
        if self.won is None:self.won=t
    def look(self,t,prompt):
        if prompt is not None and prompt[2] in ("small","big"):self.prompts.append((t,prompt[2]))
    def chest_e(self):
        """(when, which chest) of the E at a chest: its prompt was up right before it. An E on the way there doesn't
        count. VICTORY can be read a moment late, so the last three seconds before it count too."""
        if self.won is None:return None
        for e in self.es:
            if e>=self.won-3:
                near=[k for t,k in self.prompts if e-1<=t<=e+.15]
                if near:return e,near[-1]
        return None
    def finish(self,t):
        """({"wait","keys","chest","mode"}, notes). The walk to the boss ends where you first stood still for five
        seconds, or at the win. Every step after that is played after the win: a step in the middle of the fight would
        come at the wrong moment in the next raid, and left out it would end somewhere else."""
        self.keys(t,set())
        hit=self.chest_e()
        end=min(t,hit[0]) if hit else t
        if self.sight and self.won is not None:end=min(end,self.won)
        rides=dict(self.rides)
        events=[(a,rides.get(a,"mount") if k=="g" else k,b) for a,k,b in self.events if a<end]
        steps=sorted((a,b) for a,k,b in events if k not in ("shift","mount","dismount"))
        cut=self.won if self.won is not None else end
        until=None
        for a,b in steps:
            if until is not None and a-until>=SETTLED:
                cut=min(cut,(until+a)/2)
                break
            until=max(b,until or b)
        notes=[]
        def piece(a,b,most):
            keys=movement(events,a,b)
            keys=squeeze(quick_mount(keys),most) if keys else []
            if duration(keys)>LONGEST:
                notes.append([f"The boss part was longer than {LONGEST} s. The end was cut.",f"A parte do chefe passou de {LONGEST} s. O final foi cortado."])
                keys=[[x,k,min(d,round(LONGEST-x,3))] for x,k,d in keys if x<LONGEST-.05]
            return keys
        walk=piece(self.seen-1,cut,SETTLED)
        chest=[] if self.sight else piece(cut,end,1.0)
        first=min((a for a,k,b in events if k!="shift" and a<cut),default=self.seen)
        if self.sight and self.won is not None and any(cut<=a<self.won-1 for a,b in steps):
            notes.append(["You moved during the boss fight. Only the walk before you first stood still for 5 seconds is kept.",
                          "Você andou durante a luta. Só fica o caminho antes de você parar por 5 segundos."])
        elif self.won is not None and any(cut<=a<self.won-1 for a,b in steps):
            notes.append(["You moved during the boss fight. Those steps are played after the win. Stand still at the boss for a cleaner path.",
                          "Você andou durante a luta. Esses passos são usados depois da vitória. Fique parado no chefe para um caminho melhor."])
        if self.mode=="small" and hit and hit[1]=="big":
            notes.append(["You pressed E at the big chest. With Small chest the macro only presses E at the small one, so it opens none.",
                          "Você apertou E no baú grande. Com Baú pequeno o macro só aperta E no pequeno, então não abre nenhum."])
        if not walk and not chest:
            notes.append(["Boss: no steps. The macro stays where the boss room starts.","Chefe: sem passos. O macro fica onde a sala começa."])
        return check_fight({"wait":round(min(8.0,max(0.0,first-self.seen-.3)),3) if walk else 0.0,"keys":walk,"chest":chest,"mode":self.mode}),notes

class PlayedParts(list):
    def __init__(self,raid):
        super().__init__()
        self.raid=raid

def merged(recipe,doc,total):
    if not doc:return recipe
    choices=triggers(recipe,total)
    rules=fit_triggers(doc["triggers"],doc["raid"],recipe,total)
    parts=PlayedParts(doc["raid"])
    i=0
    for step in recipe:
        if "keys" not in step:
            parts.append(dict(step))
            continue
        a,b=choices[i][1][rules[i]]
        parts.append(dict(step,area=a,skull=b,keys=doc["parts"][i]))
        i+=1
    return parts

def available(cfg,raid,recipe,total):
    """Every saved path of the raid. One that doesn't fit any more is still listed, with the reason."""
    rack=book(cfg,raid)
    choices=[]
    for name,entry in rack["paths"].items():
        row={"name":name,"imported":type(entry)==dict and entry.get("imported") is True,"fits":True,"version":0,"why":["",""]}
        try:
            doc=item_for(entry,raid,recipe,total)
            row["version"]=doc["version"]
            if doc["name"]!=name:raise ValueError()
            if signature(doc) in FAILURES:
                row["why"]=["Failed 3 times. Built-in path until the next start.","Falhou 3 vezes. Caminho padrão até a próxima abertura."]
        except Problem as exc:row.update(fits=False,why=[str(exc),exc.br])
        except (ValueError,TypeError,KeyError,OverflowError,RecursionError):
            row.update(fits=False,why=["Unreadable. Record it again.","Ilegível. Grave de novo."])
        choices.append(row)
    live=selected(cfg,raid,recipe,total)
    return {"active":live["name"] if live else "","picked":rack["active"] or "","paths":choices}

def draft_file(C):
    return C.CONFIG_FILE.with_name(DRAFT)

def keep_draft(C):
    """The unsaved recordings, on disk: closing the macro or a power cut must not cost a won raid."""
    with LOCK:
        try:
            path=draft_file(C)
            if PENDING:C._write_settings(path,json.dumps(PENDING,ensure_ascii=False).encode("utf-8"))
            else:path.unlink(missing_ok=True)
        except OSError:C.log("The recording isn't on the disk yet. Save your path before you close the macro.")

def load_draft(C):
    with LOCK:
        path=draft_file(C)
        if str(path) in LOADED:return
        LOADED.add(str(path))
        try:data=json.loads(path.read_text(encoding="utf-8"))
        except (OSError,ValueError,RecursionError):return
        for raid,item in (data.items() if type(data)==dict else ()):
            try:
                recipe=C.SEG_PATHS[raid]
                check_parts(item["parts"],recipe)
                check_triggers(item["triggers"],recipe,C.SEG_AREAS)
                PENDING.setdefault(raid,{"parts":item["parts"],"triggers":item["triggers"],
                    "note":clean(item.get("note",""),128,True),"suggest":str(item.get("suggest",""))[:42],
                    **({"boss":check_fight(item["boss"])} if item.get("boss") else {}),
                    "notes":[x for x in item.get("notes",[]) if type(x)==list and len(x)==2 and all(type(y)==str for y in x)][:12]})
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError):continue

def library(C,req):
    # Prepare an isolated replacement for one raid. Do not mutate any loaded
    # settings, drafts or selection before all validation and persistence succeed.
    with LOCK:
        cfg=C.SHARED.get("cfg") or {}
        raid=req.get("raid")
        if type(raid)!=str or raid not in C.SEG_PATHS:raise Problem("Choose a regular raid.","Escolha uma raid normal.")
        recipe,total=C.SEG_PATHS[raid],C.SEG_AREAS
        op=req.get("a")
        name=req.get("path") or ""
        if type(name)!=str:raise ValueError("Invalid selection.")
        load_draft(C)
        rack=book(cfg,raid)
        active=rack["active"]
        paths=dict(rack["paths"])
        pt=bool(req.get("pt"))
        draft=PENDING.get(raid)
        if op=="seven_status":
            status=available(cfg,raid,recipe,total)
            status.update(options=offered(raid,recipe,total),triggers=default_triggers(recipe,total),notes=[],
                          drafts=[r for r in PENDING if r in C.SEG_PATHS],fight=None,
                          chests=C.logic.chests_for(cfg,raid,True),
                          empty=not any(p.get("keys") for p in recipe),
                          sight=raid in C.logic.CHESTS_BY_SIGHT,
                          bossless=C.logic.RAID_FIGHTS.get(raid)=={})
            def fight(doc):
                f=doc.get("boss")
                return {"boss":duration(f["keys"]),"chest":duration(f["chest"]),"mode":f["mode"]} if f else None
            if draft is not None:
                status.update(triggers=fit_triggers(draft["triggers"],raid,recipe,total),draft=True,seconds=list(map(duration,draft["parts"])),
                              note=draft.get("note",""),suggest=draft.get("suggest",""),
                              notes=[language(pt,*n) for n in draft.get("notes",[])],fight=fight(draft))
            elif name in paths:
                try:
                    entry=item_for(paths[name],raid,recipe,total)
                    status.update(triggers=fit_triggers(entry["triggers"],raid,recipe,total),seconds=list(map(duration,entry["parts"])),note=entry["note"],fight=fight(entry))
                except (ValueError,TypeError,KeyError,OverflowError,RecursionError):pass
            status.update(status=C.REC.get("seven_msg",""),busy=bool(C.REC.get("armed") or C.SHARED.get("seven_boss")),boss=bool(C.SHARED.get("seven_boss")))
            return status
        # (all of it counts from the next raid, so it can change while the macro runs. Only recording needs it off)
        if C.running_now() and op=="seven_record" or C.REC.get("armed") or C.FREE_REC.get("on") or C.CAMERA_TEST.get("on") or C.PTEST.get("on") or C.WATCH.get("on"):
            raise Problem("Finish the run or recording first.","Termine a partida ou gravação primeiro.")
        if op=="seven_discard":
            PENDING.pop(raid,None)
            keep_draft(C)
            C.REC["seven_msg"]=""
            return {}
        prior=None
        if name and op!="seven_delete":prior=item_for(paths.get(name),raid,recipe,total)
        if op=="seven_record":
            i=req.get("part",0)
            only=len(gates(recipe))+1           # (the boss alone, for a path you have: the rooms stay as they are)
            if type(i)!=int or not 0<=i<=only:raise Problem("Choose a part.","Escolha uma parte.")
            base=(draft or prior) if i else None
            if i and base is None:raise Problem("Select a finished path first.","Escolha um caminho concluído primeiro.")
            return C.seven_begin(raid,pt,i,base,i==only or req.get("boss") is True and not i)
        if op=="seven_export" and prior:
            return {"file":pack(prior).decode("utf8"),"suffix":SUFFIX,"version":prior["version"]}
        picks=cfg.get("segment_pick")
        picks=dict(picks) if type(picks)==dict else {}
        if op in ("seven_builtin","seven_use"):
            if op=="seven_use" and not prior:raise Problem("Choose your own path.","Escolha um caminho próprio.")
            picks[raid]=active=name if op=="seven_use" else ""
            commit(C,{"segment_pick":picks})
            if prior:
                FAILURES.discard(signature(prior))
                COUNTS.pop(signature(prior),None)
            return {"name":name,"active":active}
        if op=="seven_delete" and name in paths:
            del paths[name]
            if active==name:active=None
        elif op in ("seven_import","seven_save","seven_rename","seven_rules","seven_noboss"):
            incoming=op=="seven_import"
            if incoming:
                doc=unpack(req.get("data"),raid,recipe,total)
            elif op=="seven_save":
                if not draft:raise Problem("Finish the raid first.","Conclua a raid primeiro.")
                doc=dict(raid=raid,layout=layout(recipe,total),version=max(77,C.build_version()),name=req.get("name"),note=req.get("note",""),parts=draft["parts"],triggers=req.get("triggers",draft["triggers"]))
                if draft.get("boss"):doc["boss"]=draft["boss"]
            elif op=="seven_noboss":
                if not prior:raise Problem("Pick your path first.","Escolha seu caminho.")
                doc={k:v for k,v in prior.items() if k!="boss"}
                incoming=paths[name].get("imported",False)
            else:
                if not prior:raise Problem("Pick your path first.","Escolha seu caminho.")
                doc=dict(prior,name=req.get("name")) if op=="seven_rename" else dict(prior,triggers=req.get("triggers"))
                incoming=paths[name].get("imported",False)
            validate(doc,raid,recipe,total)
            doc["triggers"]=fit_triggers(doc["triggers"],raid,recipe,total)
            if any(x.casefold()==doc["name"].casefold() and (op not in ("seven_rename","seven_rules","seven_noboss") or x!=name) for x in paths):
                raise Problem("Name in use. Rename your existing path or choose another name.","Nome em uso. Renomeie seu caminho ou escolha outro nome.")
            if op in ("seven_rename","seven_rules","seven_noboss"):
                # Keep its place in the list.
                paths={(doc["name"] if x==name else x):y for x,y in paths.items()}
                if active==name:active=doc["name"]
            name=doc["name"]
            paths[name]=dict(doc=doc,source=PROOF,imported=incoming)
        else:raise Problem("Choose your own path.","Escolha um caminho próprio.")
        data=cfg.get("segment_library")
        stores=dict(data) if type(data)==dict else {}
        stores[raid]=dict(paths=paths)
        picks[raid]=active or ""
        moved=follow(C,raid,req["path"],name if op=="seven_rename" else "") if op in ("seven_rename","seven_delete") else {}
        commit(C,{"segment_library":stores,"segment_pick":picks},moved)
        if op=="seven_save":
            PENDING.pop(raid,None)
            keep_draft(C)
        return {"name":name,"active":active or ""}

def movement(groups,start,end):
    """The keys between two moments, timed from the first one. (None, []) = nothing was walked."""
    events=[]
    for a,k,b in groups:
        left,right=max(a,start),min(b,end)
        if right>left:events.append((left,k,right))
    # A sprint held between rooms must not record the wait for the enemies.
    walking=[(a,b) for a,k,b in events if k!="shift"]
    if not walking:return []
    begin=min(a for a,b in walking)
    finish=max(b for a,b in walking)
    keys=[]
    for a,k,b in sorted(events,key=lambda v:(v[0],v[1]!="shift")):
        if k=="shift":
            a=max(a,begin-.2,start)
            b=min(b,finish+.1,end)
        if b-a<.015:continue
        keys.append((a,k,b))
    if not keys:return []
    t=min(a for a,k,b in keys)
    return [[round(a-t,3),k,round(round(b-t,3)-round(a-t,3),3)] for a,k,b in sorted(keys,key=lambda v:(v[0],v[1]!="shift"))]


def quick_mount(keys):
    """Mounted, then waited a while before the first step: four seconds are enough."""
    if len(keys)>1 and keys[0][1] in ("mount","dismount") and keys[1][0]>4:
        late=keys[1][0]-4
        return [keys[0]]+[[round(a-late,3),k,d] for a,k,d in keys[1:]]
    return keys

def squeeze(keys,most=2.0):
    """Long stops inside one part, down to two seconds: a door is never waited for inside a part (its room starts the
    next one), so only the fight itself is shortened."""
    gaps=[]
    until=None
    for t,k,d in sorted(r for r in keys if r[1]!="shift"):
        if until is not None and t-until>most:gaps.append((until+most/2,t-most/2))
        until=max(t+d,until or 0)
    def at(x):return x-sum(max(0,min(x,b)-a) for a,b in gaps)
    if not gaps:return keys
    compressed=[[round(at(t),3),k,round(round(at(t+d),3)-round(at(t),3),3)] for t,k,d in keys]
    # A Shift tap entirely inside a removed wait can shrink to zero. It never overlapped a step.
    return [row for row in compressed if row[1]!="shift" or row[2]>=.015]

class Take:
    """One raid played by hand: every movement key with its time, and what the top bar said.
    Nothing has to be marked. The parts are cut at the end: a part starts with your first step
    after its room opened, however long you waited."""
    def __init__(self,raid,recipe,total,pt=False,part=0,base=None):
        self.raid,self.recipe,self.total=raid,recipe,total
        self.pt,self.part,self.base=pt,part,base
        self.n=len(gates(recipe))
        self.options=triggers(recipe,total)
        self.events=[]                  # (down, key, up)
        self.down={}
        self.history=[]                 # (first seen, room, cleared, last clear look before it)
        self.last=None
        self.first_at=self.room_at=self.good=None
        self.area=self.skull=None
        self.last_area=0
        self.end=self.started=self.frozen=None
        self.win=self.block=self.turned=self.boss=False
        self.boss_too=False             # "Record the boss too": after Fight Boss you go on by hand
        self.mounted=None
        self.rides=[]
    # --- what the screen says
    def sample(self,t,skull,area):
        if self.end is not None:return
        if not area or area[1]!=self.total or type(area[0])!=int or not 1<=area[0]<=self.total:
            self.last=None
            return
        v=(area[0],skull==0)
        # Changing skull counts cannot erase a stable room label. Require
        # independent repeat frames for a clear and for a room transition.
        if self.last is None or self.last[0]!=area[0] or t-self.room_at>2.6:
            self.last,self.room_at,self.first_at=v,t,t
            return
        room,zero=v[0],v[1] and self.last[1]
        if v[1]!=self.last[1]:self.first_at=t
        self.last,self.room_at=v,t
        if room<self.last_area:return
        self.last_area=room
        self.area,self.skull=room,0 if zero else None if skull==0 else skull
        if not self.history or self.history[-1][1:3]!=(room,zero):
            self.history.append((self.first_at,room,zero,self.first_at if self.good is None else min(self.good,self.first_at)))
        self.good=t
    def ground(self,mounted):
        """The Mount button: True = it says Dismount. Unreadable looks keep the last one."""
        if mounted is not None:self.mounted=mounted
    def opened(self,i):
        """(when part i's room was first seen open, the last look that still showed it closed), or None: not yet.
        Its room shows, or the room before it is cleared."""
        kind,ways=self.options[i-1]
        if kind=="start":return (-1e9,-1e9)
        if kind=="continue":return None         # (played right behind the part before it: recorded as one)
        target=ways["area"][0]
        return next(((at,shut) for at,room,clear,shut in self.history if room>=target or (clear and room==target-1)),None)
    # --- the keys
    def steps(self):
        return sorted((a,b) for a,k,b in self.events+[(a,k,1e18) for k,a in self.down.items()] if k not in ("shift","g"))
    def keys(self,t,held):
        if self.end is not None:return
        if self.block:held=set()
        for k in list(self.down):
            if k not in held:
                self.events.append((self.down.pop(k),k,t))
        for k in MOVES:
            if k in held and k not in self.down:
                self.down[k]=t
                if k=="g":
                    # On or off the mount. An unread button counts as getting on, as every raid starts on foot.
                    self.rides.append((t,"dismount" if self.mounted is True else "mount"))
                    self.mounted=self.mounted is not True
        if self.started is None and held-{"shift","g"}:self.started=t
    # --- the strip in the game
    def now_part(self):
        return max((i for i in range(1,self.n+1) if self.opened(i) is not None),default=1)
    def prompt(self):
        i=self.now_part()
        begin=language(self.pt,f"Part {i}/{self.n}",f"Parte {i}/{self.n}")
        if self.end is not None:return language(self.pt,"Recording ended. Waiting for the win.","Gravação encerrada. Aguardando vitória.")
        if self.block and self.boss:return begin+language(self.pt," · Room clear. Wait"," · Sala limpa. Espere")
        if self.block:return begin+language(self.pt," · Choosing a card"," · Escolhendo carta")
        if self.part>self.n:return begin+language(self.pt," · Play on. Only the boss is recorded"," · Continue jogando. Só o chefe é gravado")
        if self.part and i>self.part:return language(self.pt,f"Part {self.part} recorded · Finish this raid",f"Parte {self.part} gravada · Termine a raid")
        if self.started is None:return begin+language(self.pt," · Walk when you are ready"," · Ande quando quiser")
        if i>1 and not any(a>=self.opened(i)[0]-.6 for a,b in self.steps()):
            return begin+language(self.pt," · Room open. Walk on, no hurry"," · Sala aberta. Siga, sem pressa")
        if i<self.n:return begin+language(self.pt," · Recording. Clear this room"," · Gravando. Limpe a sala")
        if self.boss_too:return begin+language(self.pt," · Recording. The boss comes next"," · Gravando. O chefe vem depois")
        return begin+language(self.pt," · Recording. Clear this last room"," · Gravando. Limpe esta última sala")
    # --- cutting the parts
    def starts(self):
        """Where each part starts. None: its room was never read, or it plays right behind the part before it."""
        steps=self.steps()
        out=[]
        for i in range(1,self.n+1):
            gate=self.opened(i)
            floor=max((x for x in out if x is not None),default=-1e9)+.02
            if i==1:start=self.started
            elif gate is None:start=None
            else:
                seen,shut=gate
                # Two gates can share their first readable frame after a long gap.
                # A short pause to turn or dash still belongs to the previous walk.
                shared=gate==self.opened(i-1)
                if self.history and self.history[0][1]>1 and seen==self.history[0][0]:
                    shut=min(shut,seen-2.5)
                floor=max(floor,min(seen-.6,shut))
                start=None
                reach=max((b for a,b in steps if a<floor),default=-1e9)
                for a,b in steps:
                    if a<floor:continue
                    # A bar that was unreadable for a while: only a new walk counts before the room was seen open.
                    if a>=seen-.6 or a-reach>=(2.5 if shared else .6):
                        start=a
                        break
                    reach=max(reach,b)
                if start is None:start=max(floor,seen)
                floor=max(floor,seen-.6)
            if start is not None:
                # Getting on the mount right before the first step belongs to this part.
                since=max((b for a,b in steps if a<start),default=-1e9)
                if i>1:since=max(since,floor)
                start=min([a for a,_ in self.rides if since<=a<start],default=start)
            out.append(start)
        return out
    def spawn(self):
        """Record was pressed before the raid: your walk through the city, then the loading screen (a pause in the steps),
        then the raid. Its first step is the first one after the last such pause before the bar was seen."""
        if self.started is None or not self.history:return
        seen,first_room=self.history[0][:2]
        steps=self.steps()
        until=max((b for a,b in steps if a<seen),default=seen)
        if first_room>1:
            # The first readable room was already past spawn. The last pause
            # can be combat. Keep the first walk after the loading gap instead.
            last=None
            gaps=[]
            for a,b in steps:
                if a>=seen:break
                if last is not None and a-last>=4:gaps.append((a-last,a))
                last=max(b,last or b)
            if gaps and self.started<seen-12 and (len(gaps)>=2 or seen-until>=2.5):
                self.started=max(gaps)[1]
            return
        if self.started>seen-12 and seen-until<4:return
        if seen-until>=2.5:                     # you stood still while the bar came up
            start=next((a for a,b in steps if a>=seen),None)
        else:                                   # the bar was read a little after your first steps
            start,last=None,None
            for a,b in steps:
                if a>=seen:break
                if last is None or a-last>=2.5:start=a
                last=max(b,last or b)
        if start is not None:self.started=start
    def finish(self,t):
        if self.end is not None:return
        self.keys(t,set())
        self.end=t
        self.block=True
        if self.started is None:raise Problem("No steps recorded. Start inside the raid before moving.","Nenhum passo gravado. Comece na raid antes de andar.")
        if self.last_area!=self.total:raise Problem("Final room not confirmed. Keep your old path.","Última sala não confirmada. Caminho anterior mantido.")
        self.spawn()
        rides=dict(self.rides)
        events=[(a,rides.get(a,"mount") if k=="g" else k,b) for a,k,b in self.events]
        starts=self.starts()
        parts=list(self.base["parts"]) if self.base else []
        notes=[]
        joined=[kind=="continue" for kind,_ in self.options]
        for i in () if self.part>self.n else [self.part] if self.part else range(1,self.n+1):
            if joined[i-1]:                 # already recorded with the part before it
                if self.part:raise Problem(f"Part {i} plays right behind part {i-1}. Record part {i-1} again.",f"A parte {i} segue a parte {i-1}. Regrave a parte {i-1}.")
                parts.append([])
                continue
            start=starts[i-1]
            end=next((x for x in starts[i:] if x is not None),t)
            piece=quick_mount(movement(events,start,end)) if start is not None else []
            if duration(piece)>LONGEST:piece=squeeze(piece)
            cut=[[a,k,min(d,round(LONGEST-a,3))] for a,k,d in piece if a<LONGEST-.05]
            if cut!=piece:
                piece=cut
                notes.append([f"Part {i} was longer than {LONGEST} s. The end was cut. Stand still while your team fights.",f"A parte {i} passou de {LONGEST} s. O final foi cortado. Fique parado durante a luta."])
            elif duration(piece)>25:
                notes.append([f"Part {i} takes {duration(piece):.0f} s. Stand still while your team fights to make it faster.",f"A parte {i} leva {duration(piece):.0f} s. Fique parado durante a luta para ser mais rápido."])
            if start is None:
                notes.append([f"Part {i}: its start wasn’t found. Record this part again.",f"Parte {i}: início não encontrado. Regrave esta parte."])
            elif not piece:
                notes.append([f"Part {i}: no steps. Record it again if you did walk there.",f"Parte {i}: sem passos. Regrave se você andou ali."])
            check_part(piece,i)
            if self.part:
                parts[i-1]=piece
                for j in range(i,self.n):
                    if not joined[j]:break
                    parts[j]=[]
            else:parts.append(piece)
        if self.turned:
            notes.append(["You turned the camera. The macro can’t turn it, so the walk can end up somewhere else.",
                          "Você girou a câmera. O macro não gira, então o caminho pode sair diferente."])
        self.frozen={"parts":check_parts(parts,self.recipe),
                     "triggers":list(self.base["triggers"]) if self.base else default_triggers(self.recipe,self.total),
                     "note":(self.base or {}).get("note",""),"suggest":(self.base or {}).get("name",(self.base or {}).get("suggest","")),"notes":notes}
        if (self.base or {}).get("boss"):self.frozen["boss"]=self.base["boss"]
    def result(self,won):
        if not self.frozen or self.end is None or won is not True:
            return language(self.pt,"Raid not won or not finished. Previous path kept.","Raid perdida ou incompleta. Caminho anterior mantido.")
        with LOCK:PENDING[self.raid]=self.frozen
        self.win=True
        return language(self.pt,"Raid won. Review the parts and save your path.","Vitória. Confira as partes e salve seu caminho.")


class Keys:
    """The movement keys on this keyboard layout, looked at while Roblox is in front. Nothing is blocked or changed."""
    def __init__(self,C,hwnd):
        from ctypes import wintypes as wt
        import ctypes
        self.C=C
        self.u=ctypes.WinDLL("user32",use_last_error=True)
        self.u.GetKeyboardLayout.restype=wt.HANDLE
        self.u.GetKeyboardLayout.argtypes=[wt.DWORD]
        self.u.MapVirtualKeyExW.argtypes=[wt.UINT,wt.UINT,wt.HANDLE]
        self.u.GetWindowThreadProcessId.argtypes=[wt.HWND,ctypes.c_void_p]
        self.u.GetWindowThreadProcessId.restype=wt.DWORD
        self.hwnd=hwnd
        self.layout=self.current()
        self.moves=self.bindings(lambda sc:self.u.MapVirtualKeyExW(sc,3,self.layout))
    @staticmethod
    def bindings(mapscan):
        moves={k:mapscan(v) for k,v in SCANS.items()}
        moves["shift"]=0x10
        if 0 in moves.values():raise Problem("Your keyboard layout isn’t supported here.","Este teclado não é compatível.")
        return moves
    def current(self):
        return self.u.GetKeyboardLayout(self.u.GetWindowThreadProcessId(self.hwnd,None))
    def poll(self,t,take):
        if self.current()!=self.layout:
            raise Problem("Keyboard layout changed. Start recording again.","Teclado alterado. Grave novamente.")
        take.keys(t,{k for k,v in self.moves.items() if self.C._down(v)})

class Hint:
    """A small, non-activating, click-through status strip. Never focus a window."""
    def __init__(self,rect):
        self.handle=None
        self.last=None
        self.box=None                   # (its place on the screen)
        try:
            import ctypes
            from ctypes import wintypes as wt
            u=self.u=ctypes.WinDLL("user32",use_last_error=True)
            u.CreateWindowExW.restype=wt.HWND
            u.CreateWindowExW.argtypes=[wt.DWORD,wt.LPCWSTR,wt.LPCWSTR,wt.DWORD,ctypes.c_int,ctypes.c_int,
                                        ctypes.c_int,ctypes.c_int,wt.HWND,wt.HMENU,wt.HINSTANCE,ctypes.c_void_p]
            u.SetWindowTextW.argtypes=[wt.HWND,wt.LPCWSTR]
            u.ShowWindow.argtypes=[wt.HWND,ctypes.c_int]
            u.DestroyWindow.argtypes=[wt.HWND]
            u.UpdateWindow.argtypes=[wt.HWND]
            u.SetLayeredWindowAttributes.argtypes=[wt.HWND,wt.DWORD,wt.BYTE,wt.DWORD]
            w=min(610,rect["width"]-10)
            x=rect["left"]+(rect["width"]-w)//2
            y=rect["top"]+rect["height"]-28
            self.box=(x,y,x+w,y+24)
            self.handle=u.CreateWindowExW(0x080800a8,"STATIC","",0x80000201,x,y,w,24,None,None,None,None)
            if self.handle:
                u.SetLayeredWindowAttributes(self.handle,0,225,2)
                u.ShowWindow(self.handle,4)
        except Exception:self.close()
    def pump(self):
        # (a window that never looks at its messages is greyed out by Windows after a few seconds)
        try:
            import ctypes
            from ctypes import wintypes as wt
            msg=wt.MSG()
            for _ in range(20):
                if not self.u.PeekMessageW(ctypes.byref(msg),None,0,0,1):break
                self.u.TranslateMessage(ctypes.byref(msg))
                self.u.DispatchMessageW(ctypes.byref(msg))
        except Exception:pass
    def show(self,text):
        if not self.handle:return
        self.pump()
        if text==self.last:return
        self.last=text
        self.u.SetWindowTextW(self.handle,text+"    ·    Esc ×")
        self.u.UpdateWindow(self.handle)
    def wipe(self,img,rect):
        """The strip lies over the game, so every picture shows it too. It is painted over before anything is read: its own
        words must never be taken for the game's. ("Finish at Fight Boss" was, in the last room: about half of the keys
        pressed there were left out of the path.)"""
        if self.box:
            a,b,c,d=self.box
            x,y=rect["left"],rect["top"]
            img[max(0,b-y-2):max(0,d-y+2),max(0,a-x-2):max(0,c-x+2)]=0
        return img
    def close(self):
        if self.handle:
            self.u.DestroyWindow(self.handle)
            self.handle=None

def read_top(C,img,take):
    skull,area=C.holiday_bar_shapes(img)
    if not area or area[1]!=take.total or area[0]!=take.area or skull is None:
        try:
            hud,_=C.read_hud(img,read=C.standard_lines,fast=False)
            text=tuple(hud["area"]) if hud and hud.get("area") else None
            if text and text[1]==take.total and 1<=text[0]<=take.total:
                if text!=area or skull is None:skull=hud.get("enemies")
                area=text
        except C.Stopped:raise
        except Exception:pass
    return skull,area


def menu(C,img,lines,recipe,seen,room):
    # Two independent signs. Do nothing with an unreadable card or a lone green button.
    has=lambda txt:C.logic.has_phrase(lines,txt,.84)
    if has("raid lost") or has("defeat") and C.logic.results_body(lines):
        return ("loss",None)
    if has("disconnected") or has("leave experience") or (has("travel") and has("summon")):
        return ("away",None)
    if not seen:return None
    h,w=img.shape[:2]
    if has("choose a card"):
        if has("chosen"):return ("wait",None)
        cards=[c for c in C.logic.find_cards(lines,(w,h)) if c.get("card") and c.get("point")]
        if len(cards)<2:return ("wait",None)
        prio=(C.SHARED.get("cfg") or {}).get("cards") or []
        # Stable choice when no preferred card was found.
        card=min(cards,key=lambda c:(C.logic.card_rank(c,prio) is None,C.logic.card_rank(c,prio) or 0))
        x,y=card["point"]
        if .08*w<x<.93*w and .22*h<y<.85*h:return ("card",(int(x),int(y)))
        return ("wait",None)
    if room==C.SEG_AREAS and has("fight boss"):
        hit=C.find_green(img)
        if hit and any(C.logic.has_phrase([(t,box)],"fight boss",.82) and
            abs((box[0]+box[2])/2-hit[0])<.13*w and abs((box[1]+box[3])/2-hit[1])<.07*h for t,box in lines):
            return ("boss",tuple(map(int,hit)))
        return ("wait",None)
    return None

def mount_button(C,lines,rect):
    """True = Dismount, False = Mount, None = unread. The button at the bottom right."""
    words=[C.logic.normalize(text) for text,(a,b,c,d) in lines if (a+c)/2>.84*rect["width"] and (b+d)/2>.82*rect["height"]]
    if any("dismount" in w or "ismount" in w for w in words):return True
    if any(w.startswith("mount") for w in words):return False
    return None

def alert(C,take,text):
    C.REC["seven_msg"]=text
    C.REC["last"]=text
    C.log(text)

def guided_click(C,ok,hwnd,rect,x,y):
    # Re-check ownership immediately before pressing. Always release after a press.
    def live():
        return ok() and not C._down(0x1b) and C.foreground_roblox()==hwnd and C.client_rect(hwnd)==rect
    if not live():return False
    pos=C.wintypes.POINT()
    C.user32.GetCursorPos(C.ctypes.byref(pos))
    C._mouse_to(rect["left"]+x,rect["top"]+y)
    try:
        time.sleep(.09)
        if not live():return False
        C._mouse(0,0,C.MOUSEEVENTF_LEFTDOWN)
        try:time.sleep(.04)
        finally:C._mouse(0,0,C.MOUSEEVENTF_LEFTUP)
    finally:
        if live():C._mouse_to(pos.x,pos.y)
    return True

def boss_by_hand(C,take,hwnd,ok,seen):
    """The boss with "Record the boss too": the macro presses nothing and clicks nothing. It writes down your steps until
    you stand at the chest (your E), or the raid is over. True: recorded. None: cancelled."""
    fg=C.user32.GetForegroundWindow()
    if not fg or C.foreground_roblox()!=hwnd or C.user32.GetForegroundWindow()!=fg:return None
    sight=take.raid in C.logic.CHESTS_BY_SIGHT
    fight=Fight(seen,C.logic.chests_for(C.SHARED.get("cfg") or {},take.raid,True),sight=sight)
    say=lambda en,pt:language(take.pt,en,pt)
    stop=threading.Event()
    fatal=[]
    cancel=[]
    def inputs():
        restore=C.keys_fast(True)
        try:
            board=Keys(C,hwnd)
            board.moves["e"]=board.u.MapVirtualKeyExW(0x12,3,board.layout) or 0x45
            while ok() and not stop.is_set():
                if C.user32.GetForegroundWindow()!=fg:
                    with LOCK:fight.keys(time.perf_counter(),set())
                    time.sleep(.03)
                    continue
                if C._down(0x1b) or C.hk_down("record"):
                    cancel.append(True)
                    return
                with LOCK:board.poll(time.perf_counter(),fight)
                if C._down(2) or C._down(0x25) or C._down(0x27):take.turned=True
                time.sleep(.002)
        except Exception as exc:fatal.append(exc)
        finally:
            C.keys_fast(False,restore)
    worker=threading.Thread(target=inputs,daemon=True,name="route-boss")
    worker.start()
    hint=Hint(C.client_rect(hwnd) or {"left":0,"top":0,"width":1280,"height":720})
    next_text=0
    away=over=None
    try:
        while True:
            if fatal:raise fatal[0]
            if cancel or not ok():return None
            now=time.perf_counter()
            place=C.client_rect(hwnd)
            if hwnd not in C.find_roblox_windows():raise Problem("Roblox was closed. Old path kept.","O Roblox foi fechado. Caminho anterior mantido.")
            if place and (place["width"],place["height"])!=C.FIXED_SIZE:
                raise Problem("The Roblox window changed its size. Old path kept.","A janela do Roblox mudou de tamanho. Caminho anterior mantido.")
            if C.running_now():raise Problem("Recording interrupted. Old path kept.","Gravação interrompida. Caminho anterior mantido.")
            if not place or C.foreground_roblox()!=hwnd:
                away=away or now
                if now-away>90:raise Problem("Roblox wasn’t in front for 90 s. Old path kept.","O Roblox ficou 90 s sem foco. Caminho anterior mantido.")
                C.REC["seven_msg"]=say("Paused. Click Roblox to go on.","Pausado. Clique no Roblox para continuar.")
                hint.show(C.REC["seven_msg"])
                time.sleep(.2)
                continue
            away=None
            with C.mss.MSS() as sct:img=hint.wipe(C.grab(sct,place),place)
            seen_prompt=C.prompt_look(img)
            with LOCK:fight.look(now,seen_prompt)
            if now>=next_text:
                lines=C.read_lines(img)
                has=lambda txt,need=.84:C.logic.has_phrase(lines,txt,need)
                window=C.logic.results_body(lines)
                if has("raid lost") or has("defeat") and window:
                    raise Problem("Raid lost. Old path kept.","Raid perdida. Caminho anterior mantido.")
                left=has("disconnected") or has("leave experience") or has("travel") and has("summon") or has("starting in")
                with LOCK:
                    if has("victory",.85) or has("raid completed",.8):fight.victory(time.perf_counter())
                    state=mount_button(C,lines,place)
                    if state is not None:fight.mounted=state
                if left and fight.won is None:raise Problem("Raid lost or left. Old path kept.","Raid perdida ou abandonada. Caminho anterior mantido.")
                if left:break
                if has("items obtained",.85) and fight.won is not None:break     # (a chest is open)
                if window and fight.won is not None:over=over or now
                next_text=time.perf_counter()+.25
            if fight.won is None:
                if now-seen>660:raise Problem("Recording timed out. Old path kept.","Tempo esgotado. Caminho anterior mantido.")
                text=say("Boss · Recording. Walk to your spot, then stand still","Chefe · Gravando. Vá até o seu lugar e fique parado")
            elif sight:
                hint.show(say("Won · Recorded. The macro finds the chests itself","Vitória · Gravado. O macro acha os baús sozinho"))
                if now-fight.won>=1.5:break
                time.sleep(.06)
                continue
            elif fight.mode=="small":text=say("Won · Walk to the small chest and press E","Vitória · Vá até o baú pequeno e aperte E")
            else:text=say("Won · Stand where you reach both chests and press E","Vitória · Fique onde alcança os dois baús e aperte E")
            C.REC["seven_msg"]=text
            hint.show(text)
            hit=fight.chest_e()
            if hit and now-hit[0]>=1.2:break
            if over and now-over>=8 or fight.won is not None and now-fight.won>60:break
            time.sleep(.06)
    finally:
        stop.set()
        worker.join(.35)
        hint.close()
    if fatal:raise fatal[0]
    if cancel or not ok() or worker.is_alive():return None
    with LOCK:data,notes=fight.finish(time.perf_counter())
    if take.turned and not any("camera" in n[0] for n in take.frozen["notes"]):
        notes.append(["You turned the camera. The macro can’t turn it, so the walk can end up somewhere else.",
                      "Você girou a câmera. O macro não gira, então o caminho pode sair diferente."])
    take.frozen["boss"]=data
    take.frozen["notes"]=take.frozen["notes"]+notes
    return True


def record(C,take,token):
    rec=C.REC
    own=lambda:rec.get("token") is token and rec.get("armed")== (take.raid,"seven",0)
    done=threading.Event()
    fatal=[]
    handoff=alone=False
    boss_bar=False
    hint=None
    worker=None
    def ok():
        return own() and rec["on"] and not done.is_set() and not C.STOP.is_set()
    def fail(en,pt):raise Problem(en,pt)
    def inputs(hwnd,fg):
        restore=C.keys_fast(True)
        try:
            board=Keys(C,hwnd)
            while ok() and take.end is None:
                if C.user32.GetForegroundWindow()!=fg:
                    # What you press in another window is not a part of the path. It goes on when Roblox is in front again.
                    with LOCK:take.keys(time.perf_counter(),set())
                    time.sleep(.03)
                    continue
                if C._down(0x1b) or C.hk_down("record"):
                    done.set()
                    return
                with LOCK:
                    if ok():board.poll(time.perf_counter(),take)
                    # The right mouse button and the arrows turn the camera. The path can't.
                    if take.end is None and (C._down(2) or C._down(0x25) or C._down(0x27)):take.turned=True
                    rec.update(count=len(take.events)+len(take.down))
                time.sleep(.002)
        except Exception as exc:
            fatal.append(exc)
            done.set()
        finally:
            C.keys_fast(False,restore)
    try:
        start=time.perf_counter()
        hwnd=None
        while ok() and time.perf_counter()-start<8:
            hwnd=C.foreground_roblox()
            if hwnd:break
            time.sleep(.04)
        if not ok() or not hwnd:fail("Open the raid in Roblox first.","Abra a raid no Roblox primeiro.")
        rect=C.client_rect(hwnd)
        if rect and (rect["width"],rect["height"])!=C.FIXED_SIZE:
            C.fixed_window(hwnd,force=True)             # (the one size, as every start does)
            time.sleep(.6)
            rect=C.client_rect(hwnd)
        if not rect or (rect["width"],rect["height"])!=C.FIXED_SIZE:
            wrong=C.scale_wrong()
            if wrong:fail(f"Windows scaling is at {wrong}%. Set it to 100% first (Windows Settings > System > Display > Scale), then open Roblox and the macro again.",f"A escala do Windows está em {wrong}%. Coloque em 100% primeiro (Configurações > Sistema > Tela > Escala) e abra o Roblox e o macro de novo.")
            fail("Roblox must be a 1280×720 window. Leave full screen (F11) and try again.","O Roblox precisa ser uma janela de 1280×720. Saia da tela cheia (F11) e tente de novo.")
        fg=C.user32.GetForegroundWindow()
        if C.foreground_roblox()!=hwnd:fail("Keep Roblox in front.","Mantenha o Roblox em primeiro plano.")
        worker=threading.Thread(target=inputs,args=(hwnd,fg),daemon=True,name="route-controls")
        worker.start()
        hint=Hint(rect)
        prev=None
        last_click=next_text=0
        last_bar=start
        click_at=away=None
        while ok():
            if time.perf_counter()-start>1800:fail("Recording timed out. Old path kept.","Tempo esgotado. Caminho anterior mantido.")
            place=C.client_rect(hwnd)
            if hwnd not in C.find_roblox_windows():fail("Roblox was closed. Old path kept.","O Roblox foi fechado. Caminho anterior mantido.")
            if place and (place["width"],place["height"])!=C.FIXED_SIZE:
                fail("The Roblox window changed its size. Old path kept.","A janela do Roblox mudou de tamanho. Caminho anterior mantido.")
            if not place or C.foreground_roblox()!=hwnd:
                # Another window is in front (a message, this macro's page): nothing is lost, it waits for you.
                now=time.perf_counter()
                away=away or now
                if now-away>90:fail("Roblox wasn’t in front for 90 s. Old path kept.","O Roblox ficou 90 s sem foco. Caminho anterior mantido.")
                last_bar,prev=now,None
                rec["seven_msg"]=language(take.pt,"Paused. Click Roblox to go on.","Pausado. Clique no Roblox para continuar.")
                if hint:hint.show(rec["seven_msg"])
                if take.end is not None:C.focus(hwnd)       # (from Fight Boss on the macro plays: it needs the window)
                time.sleep(.2)
                continue
            away=None
            if place!=rect:                                 # (moved: the clicks and the strip go with it)
                rect=place
                if hint:hint.close()
                hint=Hint(rect)
            if C.running_now():fail("Recording interrupted. Old path kept.","Gravação interrompida. Caminho anterior mantido.")
            if hint and take.end is not None:hint.close()
            with C.mss.MSS() as sct:
                img=C.grab(sct,rect)
            if hint:hint.wipe(img,rect)
            now=time.perf_counter()
            skull,area=read_top(C,img,take)
            if area and area[1]==C.SEG_AREAS:last_bar=now
            if take.end is not None and click_at and take.boss_too and (area==(1,1) or boss_bar):
                if not ok():break
                if not take.frozen:raise ValueError("Missing parts.")
                alone=boss_by_hand(C,take,hwnd,ok,now)
                break
            if take.end is not None and click_at and not take.boss_too and (area==(1,1) or (not area and float(img[::4,::4].mean())<25 and now-click_at<10)):
                if not ok():break
                if not take.frozen:raise ValueError("Missing parts.")
                # Hand over to the normal boss code once. No recorder reads boss input.
                C.SHARED["seven_ready"]=(take,hwnd,now,token)
                handoff=True
                break
            if now-last_bar>55 or click_at and now-click_at>20:
                fail("Raid screen missing. Old path kept.","Raid não encontrada. Caminho anterior mantido.")
            with LOCK:
                take.sample(now,skull,area)
                msg=take.prompt()
                rec["seven_msg"]=msg
                hint.show(msg)
            near_cards=take.area is None or area is None or take.skull==0 or take.block or take.area==take.total
            if now>=next_text:
                lines=C.read_lines(img)
                if not ok() or C.foreground_roblox()!=hwnd:break
                with LOCK:take.ground(mount_button(C,lines,rect))
                if take.boss_too and click_at and C.logic.has_phrase(lines,"raid boss",.85):boss_bar=True
                named=C.logic.raid_named(lines,(rect["width"],rect["height"])) if not take.history else None
                if named and named!=take.raid and not take.history:
                    fail("Different raid. Choose the right one.","Outra raid. Escolha a correta.")
                seen=bool(take.history)
                signal=menu(C,img,lines,take.recipe,seen,take.area)
                if signal and signal[0] in ("loss","away"):
                    fail("Raid lost or left. Old path kept.","Raid perdida ou abandonada. Caminho anterior mantido.")
                next_text=now+(.26 if signal or near_cards else 1.65)
                with LOCK:
                    take.block=bool(signal) or take.end is not None
                    take.boss=bool(signal) and signal[0]=="boss" or take.area==take.total and take.skull==0
                    if take.block:take.keys(now,set())
                if (signal and signal[1] and prev and prev[0]==signal[0] and prev[1]
                        and math.dist(prev[1],signal[1])<=12 and now-last_click>2.4):
                    # Ensure the panel is still present after a potentially slow text read.
                    with C.mss.MSS() as sct:latest=C.grab(sct,rect)
                    if hint:hint.wipe(latest,rect)
                    verify=menu(C,latest,C.read_lines(latest),take.recipe,seen,take.area)
                    if verify and verify[0]==signal[0] and verify[1] and math.dist(verify[1],signal[1])<=12:
                        if signal[0]=="boss" and take.end is None:
                            with LOCK:take.finish(now)
                            hint.close()
                        if signal[0]=="card" and take.end is not None:break
                        if not ok() or C.foreground_roblox()!=hwnd or C.client_rect(hwnd)!=rect or C._down(0x1b):break
                        x,y=signal[1]
                        if not guided_click(C,ok,hwnd,rect,x,y):break
                        last_click=time.perf_counter()
                        if signal[0]=="boss" and click_at is None:click_at=last_click
                        signal=None
                prev=signal
            time.sleep(.085)
        if fatal:raise fatal[0]
        if alone:                       # (you won it by hand: VICTORY was on the screen)
            if own():
                msg=take.result(True)
                keep_draft(C)
                alert(C,take,msg)
        elif not handoff:fail("Stopped. Previous path kept.","Gravação cancelada. Caminho anterior mantido.")
    except Exception as exc:
        if not isinstance(exc,Problem):C.log(f"!! Path recording: {type(exc).__name__}: {str(exc)[:120]}")     # (for the log file)
        if own():
            msg=exc.tell(take.pt) if isinstance(exc,Problem) else language(take.pt,"Recording interrupted. Previous path kept.","Gravação interrompida. Caminho anterior mantido.")
            alert(C,take,msg)
    finally:
        done.set()
        if worker:worker.join(.35)
        if hint:hint.close()
        if own() and not handoff:rec.update(on=False,armed=None,token=None)


def follow(C,raid,old,new):
    """Your other saved profiles pick a renamed path under its new name, and no longer pick a deleted one."""
    saved=C.load_user_config().get("profiles")
    out={}
    changed=False
    for name,prof in (saved.items() if type(saved)==dict else ()):
        pick=prof.get("segment_pick") if type(prof)==dict else None
        if type(pick)==dict and pick.get(raid)==old:
            prof=dict(prof,segment_pick=dict(pick,**{raid:new}))
            changed=True
        out[name]=prof
    return {"profiles":out} if changed else {}

def commit(C,delta,also=None):
    """The macro's own safe saving: one lock, a finished file, the last good copy kept."""
    if C.save_user_config(dict(delta,**(also or {}))) is False:
        raise Problem("Your settings could not be saved. Nothing changed.","Não foi possível salvar. Nada foi alterado.")
    C.SHARED["cfg"].update(delta)

def begin(C,raid,pt,part,base,boss=False):
    if (not C.SHARED.get("ready") or C.AUTOCLICK["on"] or C.PAUSE["on"] or C.F7_PRESSED.is_set()
        or C.FARM_PRESSED.is_set() or C.REJOIN.get("pending") or C.running_now()):
        raise Problem("Wait for Ready before recording.","Espere o macro ficar pronto.")
    C.STOP.clear()                  # (left over from the last Stop: nothing is running)
    take=Take(raid,C.SEG_PATHS[raid],C.SEG_AREAS,pt,part,base)
    take.boss_too=bool(boss) and part in (0,take.n+1)
    token=object()
    C.REC.update(token=token,armed=(raid,"seven",0),on=True,count=0,t0=time.perf_counter(),
                 seven_msg=take.prompt(),seven_pt=pt,last="")
    try:threading.Thread(target=record,args=(C,take,token),daemon=True,name="path-rooms").start()
    except Exception:
        C.REC.update(token=None,armed=None,on=False)
        raise
    return {"armed":True}

def halt(C):
    if (C.REC.get("armed") or (None,None))[1]!="seven":return False
    C.REC.update(on=False,armed=None,token=None,seven_msg=language(C.REC.get("seven_pt"),"Recording stopped. Old path kept.","Gravação cancelada. Caminho anterior mantido."))
    C.SHARED.pop("seven_ready",None)
    return True

def handoff(C,brain,switch):
    ready=C.SHARED.pop("seven_ready",None)
    if ready is None:return
    take,hwnd,at,token=ready
    if C.REC.get("token") is not token:return
    C.REC.update(on=False,armed=None,token=None)
    if (C.running_now() or C.STOP.is_set() or C.foreground_roblox()!=hwnd or time.perf_counter()-at>8
            or C.F7_PRESSED.is_set() or C.FARM_PRESSED.is_set()):
        alert(C,take,take.result(False))
        return
    # Use the exact same normal post-Fight-Boss transition. No custom boss commands.
    brain.raid_entered=take.raid
    switch(True)
    if not C.ENABLED:
        alert(C,take,take.result(False))
        return
    brain.raid_seen=take.raid
    brain.raid_seen_at=C.mono()
    brain.raid_total=C.logic.RAID_AREAS[take.raid]
    brain.run_started=C.mono()-max(0,time.perf_counter()-(take.started or at))
    brain.full_run=True
    brain.seg_done({"got":True},C.mono())
    take.hwnd=hwnd
    take.boss_at=take.looked=C.mono()
    C.SHARED["seven_boss"]=take
    alert(C,take,take.prompt())

def watch(C,sct):
    """While the boss of a recorded raid is fought: True when that raid can't be won any more (Roblox closed,
    disconnected, or nothing ended for 11 minutes). Nothing is opened or started again: only the recording ran."""
    take=C.SHARED.get("seven_boss")
    if not take:return False
    now=C.mono()
    rect=C.client_rect(take.hwnd)
    gone=not rect or bool(C.REJOIN.get("pending")) or now-take.boss_at>660
    if not gone and now-take.looked>5:
        take.looked=now
        gone=bool(C.screen_disconnect(sct,rect))
    if not gone:return False
    C.REJOIN.pop("pending",None)
    C.SHARED.pop("seven_boss",None)
    alert(C,take,take.result(False))
    return True

def completed(C,brain):
    take=C.SHARED.pop("seven_boss",None)
    if not take:return False
    brain.out_at=None               # (one small chest left: Auto raid isn't started after a recording)
    won=brain.last_result=="win" and brain.last_raid==C.logic.RAID_NAMES[take.raid]
    alert(C,take,take.result(won))
    if take.win:keep_draft(C)
    return True

def passed(raid,doc):
    COUNTS.pop(signature(doc),None)

def failed(C,raid,doc):
    """Only for a raid the path itself couldn't finish. The pick stays saved. Three in a row: the built-in path for now."""
    sig=signature(doc)
    COUNTS[sig]=COUNTS.get(sig,0)+1
    name=C.logic.RAID_NAMES.get(raid,raid)
    if COUNTS[sig]<STRIKES:
        C.log(f"{name}: your path \"{doc['name']}\" didn't finish ({COUNTS[sig]} of {STRIKES}). Trying it again next raid.")
        return
    FAILURES.add(sig)
    text=f"Your path \"{doc['name']}\" didn't finish {STRIKES} raids in a row. Playing the built-in path until the next start. Your pick is kept."
    C.log(f"!! {name}: {text}")
    try:C.rejoin_webhook(C.SHARED.get("cfg") or {},f"{name}: own path paused",text,0xFFB020)
    except Exception:pass
