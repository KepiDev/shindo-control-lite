"""Fail-closed dashboard projection of validated local observed-agent receipts."""
from sc import iso, moment, now

GROUPS = ("running", "waiting", "completed", "stale", "unknown")
MAX_AGE = 30 * 60
KNOWN_BASIS = {"MEASURED", "REPORTED"}
PROVENANCE_FIELDS = (
    "project", "task", "title", "status", "at", "source", "basis", "owner", "model",
    "stage", "last", "next", "activity_last", "activity_source", "activity_basis", "activity_at",
    "work_project", "work_task",
)


def project(tasks, current=None):
    """Only explicit observations; a source for an action is not a newer status signal."""
    current = current or now()
    counts = dict.fromkeys(GROUPS, 0)
    rows = []
    for record in tasks:
        if record.get("project") != "observed-agents":
            continue
        r = {key: record.get(key) for key in PROVENANCE_FIELDS}
        try:
            age = (current - moment(r["at"])).total_seconds()
        except (ValueError, TypeError):
            age = None
        r["age_s"] = int(age) if age is not None and age >= 0 else None
        known = r["basis"] in KNOWN_BASIS and bool(r["source"]) and r["age_s"] is not None
        current_signal = known and age <= MAX_AGE and record.get("freshness", "FRESH") == "FRESH"
        status = r["status"]
        if not known:
            group = "unknown"
        elif status in {"DONE", "COMPLETED"}:
            group = "completed"
        elif status in {"RUNNING", "WAITING", "BLOCKED"} and not current_signal:
            group = "stale"
        elif status == "RUNNING":
            group = "running"
        elif status in {"WAITING", "BLOCKED"}:
            group = "waiting"
        else:
            group = "unknown"
        r["group"] = group
        r["freshness"] = "UNKNOWN" if not known else "FRESH" if current_signal else "STALE"
        counts[group] += 1
        rows.append(r)
    rows.sort(key=lambda t: (t["age_s"] is None, t["age_s"] or 0, t["task"] or ""))
    latest = next((r["at"] for r in rows if r["freshness"] != "UNKNOWN"), None)
    return dict(rows=rows, counts=counts, at=latest, as_of=iso(current),
                coverage="UNKNOWN", max_age_s=MAX_AGE)
