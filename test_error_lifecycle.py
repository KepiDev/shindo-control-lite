"""Only explicit, verified same-task receipts resolve immutable errors."""
from unittest import TestCase
from sc import InputError, validate
from test_estimate_receipts import row, projection

def original(minutes=65):
    return row("sample-error","error","REPORTED",{"simple":"Historical launcher error","severity":"ERROR"},minutes)

def close(minutes=3,**fields):
    data={"error_source":"owner-review","error_event_id":"sample-error","reason":"New reviewed evidence."}
    return row("fix","error_resolution","REPORTED",data|fields,minutes)

class ErrorLifecycleTest(TestCase):
    def test_exact_resolution_retains_original_immutable_history(self):
        err, done=original(),close()
        m=projection([done,err])
        item=m["errors"][0]
        self.assertEqual(item["state"],"RESOLVED")
        self.assertEqual(item["data"],err["data"])
        self.assertEqual(item["at"],err["at"])
        self.assertEqual(item["resolution"]["source"],done["source"])
        self.assertEqual(item["resolution"]["reason"],done["data"]["reason"])
        untouched=next(x for x in m["timeline"] if x['kind']=='error')
        self.assertNotIn("state",untouched)
        self.assertNotIn("resolution",untouched)

    def test_old_error_is_still_open_and_mismatches_cannot_resolve(self):
        e=original()
        for r in (close(error_source="other-source"),close(error_event_id="other"),close(minutes=66),
                  close()|{"task":"other-task"},close()|{"project":"other-project"}):
            self.assertEqual(projection([r,e])["errors"][0]["state"],"OPEN")
        self.assertIsNone(projection([e])["errors"][0]["resolution"])

    def test_missing_reason_bad_reference_or_unverified_cannot_import(self):
        a=close()
        for e in (a|{"basis":"ESTIMATED"},a|{"basis":"UNKNOWN"},a|{"data":a["data"]|{"reason":" "}},
                  a|{"data":a["data"]|{"error_source":"a/b"}},a|{"data":{"error_event_id":"x"}}):
            with self.assertRaises(InputError):
                validate(e)

    def test_equal_event_ids_in_different_sources_are_independent(self):
        first=original()
        second=first|{"source":"different-source"}
        m=projection([first,second,close()])
        states={r['source']:r['state'] for r in m['errors']}
        self.assertEqual(states,{"owner-review":"RESOLVED","different-source":"OPEN"})
