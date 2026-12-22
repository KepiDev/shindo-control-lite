"""Explicit estimates never mutate a task's measured evidence or execution state."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json

from sc import InputError, iso, model, open_db, sync, validate
from dashboard import progress

NOW=datetime.now(timezone.utc)

def row(event,kind,basis,data,minutes=1,task="launcher"):
    return dict(v=1,source="owner-review",event_id=event,project="sample-app",task=task,
                at=iso(NOW-timedelta(minutes=minutes)),kind=kind,basis=basis,data=data)

def projection(rows):
    with TemporaryDirectory() as d:
        path=Path(d)/"in.jsonl"
        path.write_text("\n".join(map(json.dumps,rows))+"\n",encoding="utf-8")
        c=open_db(Path(d)/"local.sqlite")
        try:
            sync(c,path)
            return model(c,NOW)
        finally:
            c.close()

class EstimateReceiptTest(TestCase):
    def test_explicit_newer_estimate_is_visible_without_static_fallback(self):
        t=row("basic","task","REPORTED",{"title":"Launcher","status":"WAITING"},20)
        early=row("old","estimate","ESTIMATED",{"estimate_pct":72,"reason":"old"},6)
        later=row("recent","estimate","ESTIMATED",{"estimate_pct":85,"reason":"MVP pass"},2)
        m=projection([later,t,early])
        item=m["tasks"][0]
        self.assertEqual(progress(item),(85,"ESTIMATED"))
        self.assertEqual(item["status"],"WAITING")
        self.assertEqual(item["at"],t["at"])
        self.assertEqual(item["basis"],"REPORTED")
        self.assertEqual(item["estimate"]["at"],later["at"])
        self.assertEqual(item["estimate"]["source"],later["source"])
        self.assertEqual(item["estimate"]["reason"],"MVP pass")
        self.assertEqual(item["counters"],{})

    def test_percentages_do_not_override_actual_measurement_or_create_tasks(self):
        t=row("real","task","MEASURED",{"title":"Launcher","status":"RUNNING","pct":63,"progress_verified":True},10)
        estimate=row("latest","estimate","ESTIMATED",{"estimate_pct":85,"reason":"separate"},2)
        orphan=row("orphan","estimate","ESTIMATED",{"estimate_pct":90,"reason":"standalone"},2,task="other")
        metric=row("metrics","activity","MEASURED",{"metric":"tests_passed","count":8,"message":"8 passed"},2)
        m=projection([t,estimate,orphan,metric])
        self.assertEqual(len(m["tasks"]),1)
        self.assertEqual(progress(m["tasks"][0]),(63,"MEASURED"))
        self.assertEqual(m["tasks"][0]["estimate"]["pct"],85)
        self.assertEqual(m["tasks"][0]["counters"],{"tests_passed":8})

    def test_fail_closed_and_legacy_backward_compatible(self):
        t=row("estimate","estimate","ESTIMATED",{"estimate_pct":85,"reason":"reason"})
        for bad in (t|{"basis":"MEASURED"},t|{"project":"observed-agents"},
                    t|{"data":{"estimate_pct":True,"reason":"reason"}},
                    t|{"data":{"estimate_pct":85}},t|{"data":{"estimate_pct":85,"reason":" "}}):
            with self.assertRaises(InputError):
                validate(bad)
        self.assertEqual(progress({"project":"sample-app","task":"launcher"}),(None,"UNKNOWN"))
        throwaway=row("legacy","task","ESTIMATED",{"title":"Launcher","status":"WAITING","pct":99})
        self.assertNotIn("pct",validate(throwaway)["data"])
