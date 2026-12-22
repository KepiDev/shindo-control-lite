"""Direction mapping and quota evidence contracts."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
from workspace_data import validate_groups, project_board, validate_quota, quota_view, save_quota, load_quota
from sc import iso, validate, InputError

N=datetime.now(timezone.utc)
Q={"v":1,"scope":"work-codex-shared","source":"codex-usage","basis":"REPORTED",
   "at":iso(N-timedelta(minutes=2)),
   "windows":{"five_hour":{"remaining_pct":47,"reset_at":iso(N+timedelta(hours=1))},
              "weekly":{"remaining_pct":71,"reset_at":None}}}
G={"v":1,"groups":[
   {"id":"server","title":"Сервер","match":["sample-project/*"]},
   {"id":"boss","title":"Босс","match":["sample-project/guardian"]},
   {"id":"tool","title":"Панель","match":["shindo-control-lite/*"]}]}
def task(project, key, **data):
    return {"project":project,"task":key,"status":"RUNNING","basis":"REPORTED",
            "at":iso(N),"freshness":"FRESH",**data}

class WorkspaceDataTests(TestCase):
    def test_exact_selectors_inherit_parent_then_wildcard_else_other(self):
        rows=[task("sample-project","guardian"),task("sample-project","visual",parent_task="guardian"),
              task("sample-project","server"),task("other-project","todo"),
              task("sample-project","cycle-a",parent_task="cycle-b"),task("sample-project","cycle-b",parent_task="cycle-a")]
        agents=[{"task":"a","work_project":"sample-project","work_task":"visual"},{"task":"b","work_project":"sample-project"},{"task":"c"}]
        out={g["id"]:g for g in project_board(rows,agents,validate_groups(G))}
        self.assertEqual(len(out),4)
        self.assertEqual(out["boss"]["tasks"],[
            {"project":"sample-project","task":"guardian","parent":None},
            {"project":"sample-project","task":"visual","parent":"guardian"}])
        self.assertEqual(out["boss"]["agents"],["a"])
        self.assertEqual(out["server"]["agents"],["b"])
        self.assertEqual(out["other"]["agents"],["c"])
        self.assertTrue(all(x["parent"] is None for x in out["server"]["tasks"]))
        self.assertEqual(out["other"]["tasks"][0]["task"],"todo")

    def test_bad_groups_fail_closed(self):
        for cfg in [G|{"groups":G["groups"][:2]},
                    G|{"groups":G["groups"]+[G["groups"][0]]},
                    G|{"groups":G["groups"]+[{"id":"dupe","title":"Dupe","match":["sample-project/guardian"]}]},
                    G|{"groups":G["groups"]+[{"id":"other","title":"Reserved","match":["observed-agents/*"]}]}]:
            with self.assertRaises((ValueError,TypeError)):
                validate_groups(cfg)

    def test_quota_two_independent_resets_no_fake_expiration_replenishment(self):
        q=validate_quota(Q,N)
        fresh=quota_view(q,N)
        self.assertEqual((fresh["windows"]["five_hour"]["remaining_pct"],fresh["windows"]["weekly"]["remaining_pct"]),(47,71))
        self.assertEqual(fresh["windows"]["weekly"]["state"],"FRESH")
        old=quota_view(q,N+timedelta(hours=2))
        self.assertEqual(old["windows"]["five_hour"]["state"],"RESET_UNVERIFIED")
        self.assertEqual(old["windows"]["weekly"]["state"],"STALE")
        self.assertEqual(old["windows"]["five_hour"]["remaining_pct"],47)
        self.assertEqual(quota_view(None,N)["state"],"UNKNOWN")

    def test_quota_rejects_bad_fields_percentage_estimate_and_future(self):
        for r in [Q|{"token":"not accepted"},Q|{"basis":"ESTIMATED"},Q|{"at":iso(N+timedelta(minutes=1))},
                  Q|{"windows":Q["windows"]|{"five_hour":{"remaining_pct":True,"reset_at":None}}}]:
            with self.assertRaises((ValueError,TypeError)):
                validate_quota(r,N)

    def test_parent_task_receipts_optional_and_not_meta(self):
        r=dict(v=1,source="qa",event_id="child",at=iso(N),project="sample-project",task="visual",
               kind="task",basis="REPORTED",data={"title":"Child","status":"WAITING","parent_task":"guardian"})
        self.assertEqual(validate(r.copy())["data"]["parent_task"],"guardian")
        for bad in (r|{"project":"observed-agents"},r|{"data":r["data"]|{"parent_task":"visual"}}):
            with self.assertRaises(InputError):
                validate(bad)

    def test_quota_writer_cannot_replace_newer_evidence(self):
        with TemporaryDirectory() as d:
            root=Path(d).resolve()
            first=save_quota(Q,root,N)
            before=first.read_bytes()
            self.assertEqual(save_quota(Q,root,N),first)
            with self.assertRaises(ValueError):
                save_quota(Q|{"at":iso(N-timedelta(minutes=4))},root,N)
            self.assertEqual(first.read_bytes(),before)
            self.assertEqual(load_quota(root,N)["windows"]["five_hour"]["remaining_pct"],47)
