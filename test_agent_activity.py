"""Regression tests for the observed-agent Dashboard data projection."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from sc import InputError, iso, validate
from agent_activity import project


NOW = datetime.now(timezone.utc)
def t(name, status, age=0, basis="REPORTED", **extra):
    return dict(project="observed-agents", task=name, title=name, status=status,
                basis=basis, source="shindo-verified", at=iso(NOW-timedelta(seconds=age)), **extra)


class ObservedDashboardTest(TestCase):
    def test_only_fresh_observed_running_and_waiting_count(self):
        results = project([
            t("live", "RUNNING", 1799), t("aged", "RUNNING",1801), t("wait","WAITING",20),
            t("blocked","BLOCKED",1801), t("old-done","COMPLETED",90000),
            t("estimate","RUNNING",0,"ESTIMATED"), t("future","RUNNING",-10),
            t("unknown","UNKNOWN",10), t("product","RUNNING") | {"project":"sample-project"},
        ], NOW)
        counts=results["counts"]
        self.assertEqual(counts, {"running":1,"waiting":1,"completed":1,"stale":2,"unknown":3})
        self.assertEqual(results["coverage"],"UNKNOWN")
        self.assertEqual({a["task"] for a in results["rows"] if a["group"]=="running"},{"live"})

    def test_details_are_explicit_and_never_guessed(self):
        r=project([t("root","RUNNING",15,work_project="sample-project",work_task="guardian",
                     stage="Review",last="Verified work",next="Check render",model="example-model"),
                   t("legacy","WAITING",16,stage="Just reported")],NOW)
        x,y=r["rows"]
        self.assertEqual((x["work_project"],x["work_task"],x["stage"],x["last"],x["next"]),
                         ("sample-project","guardian","Review","Verified work","Check render"))
        self.assertEqual((x["age_s"],x["basis"],x["source"]),(15,"REPORTED","shindo-verified"))
        self.assertIsNone(y["work_project"])
        self.assertIsNone(y["work_task"])

    def test_input_accepts_optional_only_on_observed_tasks(self):
        envelope = dict(v=1, source="review",event_id="check",at=iso(NOW),
                        project="observed-agents",task="root",kind="task",basis="REPORTED")
        fields=dict(title="Root",status="RUNNING",work_project="sample-project",work_task="guardian")
        self.assertEqual("guardian",validate(envelope|{"data":fields.copy()})["data"]["work_task"])
        for bad in (envelope|{"project":"sample-project","data":fields.copy()},
                    envelope|{"data":fields|{"work_project":"x/y"}},
                    envelope|{"data":{k:v for k,v in fields.items() if k!="work_project"}}):
            with self.assertRaises(InputError):
                validate(bad)

    def test_http_and_initial_payload_share_projection(self):
        from shell import payload, shell_html
        record=t("reported","RUNNING",2)
        snapshot={"tasks":[record],"timeline":[]}
        self.assertEqual(payload(snapshot)["agent_activity"]["counts"]["running"],1)
        self.assertIn('"agent_activity"', shell_html(snapshot))
