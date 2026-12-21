"""
0013_flows — schema 14 → schema 15.

Adds the two keys the Canvas view reads (docs/canon.md § Flows):

    flow.flows[]  = [{ id, name, jobs?, roles?, entry, screens[], decisions?, ends[], exits? }]
    flow.canvas   = { "layout": "auto" }

up(reg, base_dir):
  - flow.canvas  → {"layout": "auto"} when absent (an existing value is the user's and is kept)
  - flow.flows   → [] when absent; when it is missing or empty AND ia.jobs[].screens[] exist, one flow is
                   SEEDED per job that still has screens: id = the job id, name = the job's `want`
                   (the id if there is none), jobs = [the job id], entry = the first screen,
                   screens = that job's screens in order, one end {id:"done", label:"Done",
                   from:<last screen>}. A screen already placed by an earlier flow is skipped, so a
                   screen is in at most one flow; a job left with no screen seeds nothing.
                   A NON-empty flow.flows is never touched (it is authored: /pb:plan --flow).
  - stamp meta.schemaVersion = 15
  Idempotent: the second run finds a non-empty list (or an empty one with nothing to seed) and changes
  nothing. Nothing is read from or written to disk (base_dir is ignored).

down(reg, base_dir):
  - removes flow.flows and flow.canvas (BOTH, authored flows included — the older contract has no home
    for them; back up first, the runner does), stamp meta.schemaVersion = 14

The seeding rule is the same one `explore.py promote` (IA mode) applies when it writes the grouping.
"""

FROM = 14
TO = 15


def _seed(reg):
    """One flow per ia.jobs[] job that has screens; a screen goes to the first job that claims it."""
    ia = reg.get("ia")
    jobs = ia.get("jobs") if isinstance(ia, dict) and isinstance(ia.get("jobs"), list) else []
    flows, placed, used = [], set(), set()
    for job in jobs:
        if not isinstance(job, dict):
            continue
        jid = job.get("id")
        if not isinstance(jid, str) or not jid or jid in used:
            continue
        raw = job.get("screens")
        screens = []
        for sid in raw if isinstance(raw, list) else []:
            if isinstance(sid, str) and sid and sid not in placed and sid not in screens:
                screens.append(sid)
        if not screens:
            continue
        placed.update(screens)
        used.add(jid)
        want = job.get("want")
        flows.append({
            "id": jid,
            "name": want if isinstance(want, str) and want else jid,
            "jobs": [jid],
            "entry": screens[0],
            "screens": screens,
            "ends": [{"id": "done", "label": "Done", "from": screens[-1]}],
        })
    return flows


def up(reg, base_dir=None):
    flow = reg.get("flow")
    if flow is None:
        flow = reg["flow"] = {}
    if isinstance(flow, dict):
        if not isinstance(flow.get("flows"), list) or not flow["flows"]:
            flow["flows"] = _seed(reg)
        if "canvas" not in flow:
            flow["canvas"] = {"layout": "auto"}
    meta = reg.setdefault("meta", {})
    meta["schemaVersion"] = TO
    return reg


def down(reg, base_dir=None):
    flow = reg.get("flow")
    if isinstance(flow, dict):
        flow.pop("flows", None)
        flow.pop("canvas", None)
    reg.setdefault("meta", {})["schemaVersion"] = FROM
    return reg


def describe():
    return ("v1 schema 14 → 15: adds flow.flows[] (seeded one per ia.jobs[] job that has screens, a screen "
            "in at most one flow) and flow.canvas {layout:auto} for the Canvas view; rollback removes both.")
