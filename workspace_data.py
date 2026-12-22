"""Local configuration for a small project board and one observed Work/Codex quota."""
from __future__ import annotations

import argparse
from datetime import timedelta
import json
import os
from pathlib import Path
import tempfile

from sc import KEY, ROOT, InputError, clean, iso, moment, now, unique

MAX = 32768
WINDOWS = ("five_hour", "weekly")
FALLBACK = {"id":"other","title":"Остальные задачи","match":[]}
SCOPE = "work-codex-shared"
MAX_AGE = 30 * 60


def short_id(v):
    return isinstance(v, str) and KEY.fullmatch(v) is not None


def exact(value, fields):
    if not isinstance(value,dict) or set(value)!=set(fields):
        raise ValueError("unexpected local data fields")


def validate_groups(c):
    exact(c,("v","groups"))
    if type(c["v"]) is not int or c["v"]!=1 or not isinstance(c["groups"],list) or not 3<=len(c["groups"])<=5:
        raise ValueError("version 1 and 3–5 directions required; fallback added automatically")
    g=[]; ids={"other","observed-agents"}; selectors=set()
    for r in c["groups"]:
        exact(r,("id","title","match"))
        k=r["id"]
        if not short_id(k) or k in ids: raise ValueError("duplicate or reserved direction")
        ids.add(k)
        label=clean(r["title"],64).strip()
        if not label or not isinstance(r["match"],list) or len(r["match"])>64:
            raise ValueError("invalid title or selectors")
        for value in r["match"]:
            if not isinstance(value,str): raise ValueError("invalid selector")
            p,sep,t=value.partition("/")
            if not sep or not short_id(p) or p=="observed-agents" or (t!="*" and not short_id(t)) or value in selectors:
                raise ValueError("invalid, duplicate or reserved selector")
            selectors.add(value)
        g.append({"id":k,"title":label,"match":list(r["match"])})
    return g+[FALLBACK.copy()]


def read_local(path, parent):
    if parent.resolve()!=parent or path.parent!=parent or path.resolve()!=path:
        raise ValueError("unsafe local metadata path")
    with path.open("rb") as f: content=f.read(MAX+1)
    if len(content)>MAX: raise ValueError("local metadata size limit")
    return json.loads(content.decode("utf-8-sig"), object_pairs_hook=unique)


def directions(root=ROOT):
    folder=root/"config"
    chosen=folder/"directions.local.json"
    try:
        return validate_groups(read_local(chosen,folder)), "LOCAL"
    except FileNotFoundError:
        health="DEFAULT"
    except (OSError,ValueError,TypeError):
        health="INVALID_LOCAL_DEFAULT"
    try:
        return validate_groups(read_local(folder/"directions.json",folder)),health
    except (OSError,ValueError,TypeError):
        return [FALLBACK.copy()],"INVALID_CONFIG"


def project_board(tasks, agent_rows, groups):
    by_key={(t["project"],t["task"]):t for t in tasks
            if t.get("project") not in (None,"observed-agents") and t.get("task")}
    idx={r["id"]:{"id":r["id"],"title":r["title"],"tasks":[],"agents":[]} for r in groups}
    rules={tuple(k.split("/",1)):g["id"] for g in groups for k in g["match"]}
    accounts={}
    def parents(key):
        p,t=key; visited={t}; chain=[]
        while (parent:=by_key.get((p,t),{}).get("parent_task")):
            if parent in visited or (p,parent) not in by_key: return []
            chain.append(parent); visited.add(parent); t=parent
            if len(chain)>32: return []
        return chain

    for p,t in by_key:
        chain=parents((p,t))
        group=next((rules[p,k] for k in [t,*chain] if (p,k) in rules),rules.get((p,"*"),"other"))
        accounts[p,t]=(group,chain)
    for p,t in by_key:
        group,chain=accounts[p,t]
        parent=next((k for k in reversed(chain) if accounts[p,k][0]==group),None)
        idx[group]["tasks"].append({"project":p,"task":t,"parent":parent})

    for a in agent_rows:
        p,t=a.get("work_project"),a.get("work_task")
        group=(accounts[p,t][0] if (p,t) in accounts else rules.get((p,t),rules.get((p,"*"),"other")))
        idx[group]["agents"].append(a["task"])
    return list(idx.values())


def validate_quota(q, current=None):
    current=current or now()
    exact(q,("v","scope","source","basis","at","windows"))
    if type(q["v"]) is not int or q["v"]!=1 or q["scope"]!=SCOPE or not short_id(q["source"]) or q["basis"] not in ("REPORTED","MEASURED"):
        raise ValueError("invalid shared quota evidence")
    stamp=moment(q["at"])
    if stamp>current: raise ValueError("quota observation is in the future")
    exact(q["windows"],WINDOWS)
    periods={}
    for name in WINDOWS:
        row=q["windows"][name]
        exact(row,("remaining_pct","reset_at"))
        pct=row["remaining_pct"]
        if pct is not None and (type(pct) is not int or not 0<=pct<=100): raise ValueError("invalid remaining percent")
        raw_reset=row["reset_at"]
        reset=moment(raw_reset) if raw_reset is not None else None
        if reset is not None and not stamp<reset<=stamp+timedelta(days=32):
            raise ValueError("unreasonable quota reset")
        periods[name]={"remaining_pct":pct,"reset_at":iso(reset) if reset else None}
    return {"v":1,"scope":SCOPE,"source":q["source"],"basis":q["basis"],"at":iso(stamp),"windows":periods}


def quota_view(q, current=None):
    current=current or now()
    if q is None:
        return {"state":"UNKNOWN","scope":SCOPE,"at":None,
                "windows":{k:{"state":"UNKNOWN","remaining_pct":None,"reset_at":None} for k in WINDOWS}}
    age=(current-moment(q["at"])).total_seconds()
    health="FRESH" if 0<=age<=MAX_AGE else "STALE"
    periods={}
    for name,r in q["windows"].items():
        has_reset=r["reset_at"] and current>=moment(r["reset_at"])
        state="UNKNOWN" if r["remaining_pct"] is None else "RESET_UNVERIFIED" if has_reset else health
        periods[name]={**r,"state":state}
    return {**q,"state":health,"windows":periods}


def load_quota(root=ROOT, current=None):
    current=current or now()
    folder=root/"state"
    try:
        q=validate_quota(read_local(folder/"work-quota.json",folder),current)
    except FileNotFoundError:
        return quota_view(None,current)
    except (OSError,ValueError,TypeError):
        return {**quota_view(None,current),"state":"INVALID_FILE"}
    return quota_view(q,current)


def save_quota(q, root=ROOT, current=None):
    q=validate_quota(q,current)
    folder=root/"state"; file=folder/"work-quota.json"
    if root.resolve()!=root or folder.resolve()!=folder or file.resolve()!=file:
        raise ValueError("unsafe quota path")
    folder.mkdir(exist_ok=True)
    try:
        previous=validate_quota(read_local(file,folder),current)
    except (OSError,ValueError,TypeError):
        previous=None
    if previous:
        new_at, old_at=moment(q["at"]),moment(previous["at"])
        if new_at<old_at or (new_at==old_at and previous!=q):
            raise ValueError("will not replace newer or conflicting shared quota evidence")
        if previous==q:
            return file
    name=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=folder,prefix=".work-quota-",delete=False,newline="\n") as f:
            name=f.name
            json.dump(q,f,ensure_ascii=True,indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
        os.replace(name,file)
    finally:
        if name and os.path.exists(name): os.unlink(name)
    return file


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="action",required=True)
    quo=subs.add_parser("quota",help="record one actually observed shared usage snapshot")
    quo.add_argument("--at",required=True)
    quo.add_argument("--source",default="codex-usage")
    quo.add_argument("--basis",choices=("REPORTED","MEASURED"),default="REPORTED")
    quo.add_argument("--five-hour",type=int)
    quo.add_argument("--weekly",type=int)
    quo.add_argument("--five-reset")
    quo.add_argument("--weekly-reset")
    subs.add_parser("validate-directions",help="inspect only local validated direction shape")
    args=parser.parse_args()
    if args.action=="validate-directions":
        rows,state=directions()
        print(f"{state}: {len(rows)} directions")
        return 2 if state.startswith("INVALID") else 0
    q={"v":1,"scope":SCOPE,"basis":args.basis,"source":args.source,"at":args.at,
       "windows":{"five_hour":{"remaining_pct":args.five_hour,"reset_at":args.five_reset},
                  "weekly":{"remaining_pct":args.weekly,"reset_at":args.weekly_reset}}}
    try:
        save_quota(q)
    except (ValueError,TypeError,OSError):
        # Fixed format; do not print the user's JSON or paths.
        print("Shared quota not saved. Check percent, observation and reset times.")
        return 2
    print("Shared Work/Codex quota receipt saved locally. No external API used.")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
