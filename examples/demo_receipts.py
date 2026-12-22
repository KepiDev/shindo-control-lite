"""Generate explicitly fictional receipts in a fresh workspace; no real user data."""
import argparse
import datetime as dt
import json
from pathlib import Path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    arg=parser.parse_args()
    stamp=dt.datetime.now(dt.timezone.utc).isoformat()
    def row(id,task,kind,data):
        return dict(v=1,source="fictional-demo",event_id=id,at=stamp,project="demo-local",task=task,kind=kind,basis="REPORTED",data=data)
    rows=[
        row("demo-build","build","task",dict(title="[DEMO] Compile sample",status="RUNNING",owner="demo-agent",next="Run tests")),
        row("demo-review","review","task",dict(title="[DEMO] Review build",status="WAITING",owner="operator",next="Review fictional summary")),
        row("demo-decision","review","inbox",dict(id="review-request",reason="[DEMO] Fictional review request",owner="operator",next="Inspect sample update")),
        row("demo-plan","pack","task",dict(title="[DEMO] Prepare sample release",status="PLANNED",dependencies=["review"])),
        row("demo-done","docs","task",dict(title="[DEMO] Write sample docs",status="DONE",owner="demo-agent")),
        row("demo-estimate","build","estimate",dict(estimate_pct=60,reason="[DEMO] Compilation complete, review pending")) | {"basis":"ESTIMATED"},
        row("demo-error","build","error",dict(simple="[DEMO] Sample lint failure",severity="WARN")),
        row("demo-resolved","build","error_resolution",dict(error_source="fictional-demo",error_event_id="demo-error",reason="[DEMO] Fictional lint fix reviewed")),
        row("demo-milestone","docs","milestone",dict(message="[DEMO] Fictional documentation drafted")),
    ]
    arg.output.parent.mkdir(parents=True,exist_ok=True)
    with arg.output.open("x",encoding="utf-8") as f:
        for record in rows: f.write(json.dumps(record)+"\n")
    print("Created fictional demo data only:",arg.output)

if __name__=="__main__":
    main()
