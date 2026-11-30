"""Read-only FastAPI server: REST queries plus a Server-Sent Events live feed.

The API opens SQLite with mode=ro and exposes only GET routes. It has no path
back to the Gateway, the IDPS worker or the CAN bus (project.md §10).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .store import LAST_NOTABLE, LAST_OBSERVATION, NOTABLE, STATUS_NAMES, last_key, open_reader

STATIC = Path(__file__).with_name("static")

# Event-list filters offered to the screen (fixed set, never user SQL).
EVENT_TYPES = {
    "all": "1=1",
    "ids": "kind='security'",
    "ips": "kind='application' AND action='idps_drop'",
    "bypass": "bypassed=1",
}
# Label phases written by ECU/tests/integration/idps_can.py and idps_validation.py, in test order.
PHASE_ORDER = ("normal", "pattern", "unavailable", "delayed", "pressure", "after-pressure",
               "recovered-normal", "recovered-pattern")
COLUMNS = ("id, run_id, kind, experiment_id, session, sequence, source_timestamp_ns, interface, can_id, dlc, data,"
           " validation_status, rule_id, action, bypassed, ingested_wall")


def can_id_text(raw: int) -> str:
    """Render a raw SocketCAN can_id, keeping EFF/RTR/ERR flag bits visible."""
    flags = [n for bit, n in ((0x80000000, "EFF"), (0x40000000, "RTR"), (0x20000000, "ERR")) if raw & bit]
    if not flags:
        return f"0x{raw:03X}"
    ident = raw & 0x1FFFFFFF
    return (f"0x{ident:08X}" if raw & 0x80000000 else f"0x{ident & 0x7FF:03X}") + f" [{'+'.join(flags)}]"


def row_dict(row) -> dict:
    d = dict(row)
    d["can_id_hex"] = can_id_text(d["can_id"])
    d["status_name"] = STATUS_NAMES.get(d["validation_status"], f"UNKNOWN_{d['validation_status']}")
    d["bypassed"] = bool(d["bypassed"])
    return d


def create_app(db: Path, poll_s: float = 0.5, status_every_s: float = 1.0) -> FastAPI:
    app = FastAPI(title="SIL IDPS Dashboard", docs_url=None, redoc_url=None, openapi_url=None)

    @contextlib.contextmanager
    def conn():
        try:
            con = open_reader(db)
        except FileNotFoundError as exc:
            raise HTTPException(503, str(exc)) from None
        try:
            yield con
        finally:
            con.close()

    def run_filter(run: int | None, alias: str = "") -> tuple[str, tuple]:
        col = f"{alias}run_id" if alias else "run_id"
        return (f" AND {col}=?", (run,)) if run is not None else ("", ())

    # -- queries shared by REST and SSE ------------------------------------------
    def status(con, run: int | None) -> dict:
        where, args = run_filter(run)
        counts = con.execute(f"SELECT kind, action, rule_id, bypassed, SUM(n) n FROM run_counts WHERE 1=1{where}"
                             " GROUP BY kind, action, rule_id, bypassed", args).fetchall()
        total = {"observation": 0, "security": 0, "application": 0}
        rules: dict[str, int] = {}
        actions: dict[str, int] = {}
        bypassed = 0
        for r in counts:
            total[r["kind"]] = total.get(r["kind"], 0) + r["n"]
            if r["kind"] == "security":
                rules[r["rule_id"]] = rules.get(r["rule_id"], 0) + r["n"]
                actions[r["action"]] = actions.get(r["action"], 0) + r["n"]
            if r["kind"] == "application":
                actions["applied:" + r["action"]] = actions.get("applied:" + r["action"], 0) + r["n"]
            if r["kind"] in ("application", "observation") and r["bypassed"]:
                bypassed += r["n"]
        meta = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM meta")}
        heartbeat = float(meta.get("ingest_heartbeat_unix", "0") or 0)
        def newest(name: str, cond: str) -> int | None:
            stored = meta.get(last_key(name, run))
            if stored is not None:
                return int(stored)
            # DB written before the ingest kept this value: search as before
            return con.execute(f"SELECT MAX(id) m FROM records WHERE {cond}{where}", args).fetchone()["m"]
        last_obs = newest(LAST_OBSERVATION, "kind='observation'")
        last_notable = newest(LAST_NOTABLE, NOTABLE)
        if run is None:
            errors = con.execute("SELECT COUNT(*) c FROM ingest_errors").fetchone()["c"]
        else:
            errors = con.execute("SELECT COUNT(*) c FROM ingest_errors WHERE path IN (SELECT path FROM files WHERE run_id=?)",
                                 (run,)).fetchone()["c"]
        reasons = {STATUS_NAMES.get(r["validation_status"], str(r["validation_status"])): r["c"] for r in con.execute(
            "SELECT validation_status, COUNT(*) c FROM records WHERE kind='security' AND rule_id='GATEWAY_INPUT_REJECTED'"
            f"{where} GROUP BY validation_status", args)}
        return {
            "server_unix": time.time(),
            "ingest_heartbeat_unix": heartbeat or None,
            "ingest_heartbeat_wall": meta.get("ingest_heartbeat_wall"),
            "totals": total,
            "rules": rules,
            "reject_reasons": reasons,
            "actions": actions,
            "bypassed": bypassed,
            "prevention": prevention(con, run),
            "last_observation_id": last_obs,
            "last_notable_id": last_notable,
            "ingest_errors": errors,
        }

    def prevention(con, run: int | None) -> dict:
        """Classify each drop candidate by the Gateway's actual application record."""
        # The selected run filters the candidates; every other lookup is per candidate through an index.
        cand_where, cand_args = run_filter(run, "c.")
        row = con.execute(
            "SELECT"
            " SUM(CASE WHEN a.action='idps_drop' THEN 1 ELSE 0 END) applied,"
            " SUM(CASE WHEN a.id IS NULL AND s.byp OR a.bypassed=1 THEN 1 ELSE 0 END) bypassed,"
            " SUM(CASE WHEN a.id IS NULL AND NOT s.byp AND s.settled THEN 1 ELSE 0 END) unconfirmed,"
            " SUM(CASE WHEN a.id IS NULL AND NOT s.byp AND NOT s.settled THEN 1 ELSE 0 END) in_flight,"
            " SUM(CASE WHEN a.id IS NOT NULL AND a.action!='idps_drop' AND a.bypassed=0 THEN 1 ELSE 0 END) other,"
            " COUNT(*) candidates"
            # A candidate is "settled" once the worker finished (manifest) or the Gateway already
            # applied a later frame of the same run; before that its result may simply not be ingested yet.
            # CASE stops at the manifest; the two EXISTS are separate so each is one index range lookup
            # (an OR inside one EXISTS made SQLite scan every application of the run per candidate).
            " FROM (SELECT c.*, CASE WHEN r.manifest IS NOT NULL THEN 1"
            "   WHEN EXISTS (SELECT 1 FROM records x WHERE x.run_id=c.run_id AND x.kind='application' AND x.session>c.session) THEN 1"
            "   WHEN EXISTS (SELECT 1 FROM records x WHERE x.run_id=c.run_id AND x.kind='application'"
            "     AND x.session=c.session AND x.sequence>c.sequence) THEN 1 ELSE 0 END settled,"
            # The bypass record may come in a later session of the same worker run (after reconnect);
            # matched by (run_id, sequence) through the records_bypass index.
            "   EXISTS (SELECT 1 FROM records y WHERE y.run_id=c.run_id AND y.kind='observation' AND y.bypassed=1"
            "     AND y.sequence=c.sequence) byp"
            f"   FROM records c JOIN runs r ON r.id=c.run_id WHERE c.kind='security' AND c.action='drop_candidate'{cand_where}) s"
            " LEFT JOIN records a ON a.run_id=s.run_id AND a.kind='application'"
            "  AND a.session=s.session AND a.sequence=s.sequence", cand_args).fetchone()
        where, args = run_filter(run)
        observe = con.execute("SELECT COALESCE(SUM(n), 0) c FROM run_counts WHERE kind='security'"
                              f" AND action='observe_candidate'{where}", args).fetchone()["c"]
        return {k: (row[k] or 0) for k in ("candidates", "applied", "bypassed", "unconfirmed", "in_flight", "other")} | {"observe_only": observe}

    def notable(con, after: int, run: int | None, limit: int, kind: str = "all") -> list[dict]:
        where, args = run_filter(run)
        rows = con.execute(f"SELECT {COLUMNS} FROM records WHERE id>? AND {NOTABLE} AND ({EVENT_TYPES[kind]}){where}"
                           " ORDER BY id LIMIT ?", (after, *args, limit)).fetchall()
        return [row_dict(r) for r in rows]

    def tail(con, after: int, run: int | None, limit: int) -> list[dict]:
        where, args = run_filter(run)
        rows = con.execute(f"SELECT {COLUMNS} FROM records WHERE kind='observation' AND id>?{where} ORDER BY id DESC LIMIT ?",
                           (after, *args, limit)).fetchall()
        return [row_dict(r) for r in reversed(rows)]

    # -- routes ------------------------------------------------------------------
    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/runs")
    def runs():
        with conn() as con:
            rows = con.execute("SELECT id, label, experiment_id, simulated, manifest, first_seen_wall FROM runs ORDER BY id").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["simulated"] = bool(d["simulated"])
                d["manifest"] = json.loads(d["manifest"]) if d["manifest"] else None
                out.append(d)
            return out

    @app.get("/api/status")
    def get_status(run: int | None = None):
        with conn() as con:
            return status(con, run)

    @app.get("/api/events")
    def events(after: int = 0, run: int | None = None, limit: int = Query(200, ge=1, le=2000), latest: bool = False,
               type: str = Query("all", pattern="^(all|ids|ips|bypass)$")):
        """Security events and non-forward application results. latest=1 returns the newest `limit` rows."""
        with conn() as con:
            if latest:
                where, args = run_filter(run)
                rows = con.execute(f"SELECT {COLUMNS} FROM records WHERE {NOTABLE} AND ({EVENT_TYPES[type]}){where}"
                                   " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
                return [row_dict(r) for r in reversed(rows)]
            return notable(con, after, run, limit, type)

    @app.get("/api/records/{rid}")
    def record_detail(rid: int):
        """One record with every stored field, plus the other records of the same frame:
        its observation, IDS event and Gateway application (same run, session, sequence),
        and a bypass re-report of the same sequence after a reconnect."""
        with conn() as con:
            row = con.execute("SELECT r.*, u.label run_label, u.simulated FROM records r JOIN runs u ON u.id=r.run_id"
                              " WHERE r.id=?", (rid,)).fetchone()
            if row is None:
                raise HTTPException(404, "record not found")
            # A bypass is re-reported in a later session after a reconnect, so from a bypass
            # record the chain reaches back to every session's record of that sequence.
            chain = con.execute(
                f"SELECT {COLUMNS} FROM records WHERE run_id=? AND sequence=?"
                " AND (session=? OR (kind='observation' AND bypassed=1) OR ?) ORDER BY id",
                (row["run_id"], row["sequence"], row["session"], int(row["bypassed"]))).fetchall()
            d = row_dict(row)
            d["simulated"] = bool(d["simulated"])
            d["worker_delay_ns"] = d["worker_received_ns"] - d["source_timestamp_ns"]
            return {"record": d, "chain": [row_dict(r) for r in chain]}

    @app.get("/api/timeline")
    def timeline(run: int | None = None, buckets: int = Query(60, ge=10, le=240)):
        """Detections per time bucket. With a run: seconds since that run's first frame on the
        Gateway monotonic clock. Without one: ingest wall time, since runs do not share a clock."""
        series = ("SUM(kind='security') ids, SUM(kind='application' AND action='idps_drop') ips,"
                  " SUM(bypassed=1) bypass")
        with conn() as con:
            if run is not None:
                # First and last frame by (session, sequence): an index lookup, not a scan of the run.
                edge = ("SELECT source_timestamp_ns t FROM records WHERE run_id=? AND kind='observation'"
                        " ORDER BY session {0}, sequence {0} LIMIT 1")
                first = con.execute(edge.format("ASC"), (run,)).fetchone()
                if first is None:
                    return {"basis": "run", "bucket_s": None, "points": []}
                last = con.execute(edge.format("DESC"), (run,)).fetchone()
                t0 = first["t"]
                width = max(1, (max(last["t"], t0) - t0) // buckets + 1)
                rows = con.execute(f"SELECT (source_timestamp_ns-?)/? b, {series} FROM records"
                                   f" WHERE run_id=? AND {NOTABLE} GROUP BY b ORDER BY b", (t0, width, run)).fetchall()
                points = {r["b"]: r for r in rows}
                return {"basis": "run", "bucket_s": width / 1e9,
                        "points": [{"t": b * width / 1e9, **{k: (points[b][k] if b in points else 0) for k in
                                    ("ids", "ips", "bypass")}} for b in range(buckets)]}
            span = con.execute(f"SELECT MIN(julianday(ingested_wall)) t0, MAX(julianday(ingested_wall)) t1 FROM records"
                               f" WHERE {NOTABLE}").fetchone()
            if span["t0"] is None:
                return {"basis": "wall", "bucket_s": None, "points": []}
            t0, width = span["t0"], max((span["t1"] - span["t0"]) / buckets, 1 / 86400)
            rows = con.execute(f"SELECT CAST((julianday(ingested_wall)-?)/? AS INTEGER) b, {series} FROM records"
                               f" WHERE {NOTABLE} GROUP BY b ORDER BY b", (t0, width)).fetchall()
            points: dict[int, dict] = {}
            for r in rows:  # the newest row falls exactly on the end edge; fold it into the last bucket
                acc = points.setdefault(min(r["b"], buckets - 1), {"ids": 0, "ips": 0, "bypass": 0})
                for k in acc:
                    acc[k] += r[k]
            return {"basis": "wall", "bucket_s": width * 86400, "start_unix": (t0 - 2440587.5) * 86400,
                    "points": [{"t": b * width * 86400, **{k: (points[b][k] if b in points else 0) for k in
                                ("ids", "ips", "bypass")}} for b in range(buckets)]}

    @app.get("/api/observations")
    def observations(run: int | None = None, limit: int = Query(50, ge=1, le=500)):
        with conn() as con:
            return tail(con, 0, run, limit)

    @app.get("/api/can-ids")
    def can_ids(run: int | None = None):
        where, args = run_filter(run)
        with conn() as con:
            rows = con.execute(
                "SELECT can_id, SUM(frames) frames, SUM(rejected) rejected, MAX(last_source_ns) last_source_ns,"
                f" MAX(last_ingested_wall) last_ingested_wall FROM id_stats WHERE 1=1{where} GROUP BY can_id ORDER BY can_id",
                args).fetchall()
            return [dict(r) | {"can_id_hex": can_id_text(r["can_id"])} for r in rows]

    def worker_runs(con, case_dir: str) -> list[int]:
        """Every IDPS worker folder of one case: `worker`, and `worker-restarted` after a reconnect test."""
        prefix = case_dir + "/"
        return [r["id"] for r in con.execute("SELECT id, path FROM runs WHERE substr(path, 1, ?)=?",
                                             (len(prefix), prefix)) if "/" not in r["path"][len(prefix):]]

    def sil_test(con, t) -> dict:
        verdict, labels = json.loads(t["verdict"]), json.loads(t["labels"])
        base = str(Path(t["path"]).parent)
        cases = []
        for c in verdict.get("cases", []):
            name = c.get("case")
            gw = c.get("gateway_report") or {}
            idps = gw.get("idps") or {}
            rids = worker_runs(con, f"{base}/{name}")
            rec = {"observations": None, "ids": None, "ips": None, "bypass": None}
            rec_by_id: dict[int, dict] = {}
            if rids:
                marks = ",".join("?" * len(rids))
                r = con.execute(
                    "SELECT SUM(kind='observation' AND bypassed=0) observations, SUM(kind='security') ids,"
                    " SUM(kind='application' AND action='idps_drop') ips, SUM(kind='observation' AND bypassed=1) bypass"
                    f" FROM records WHERE run_id IN ({marks})", rids).fetchone()
                rec = {k: r[k] or 0 for k in rec}
                for r in con.execute(
                        "SELECT can_id, SUM(kind='security') ids, SUM(kind='application' AND action='idps_drop') ips"
                        f" FROM records WHERE run_id IN ({marks}) GROUP BY can_id", rids):
                    rec_by_id[r["can_id"]] = {"ids": r["ids"], "ips": r["ips"]}
            case_labels = labels.get(name) or {}
            phases = sorted(case_labels, key=lambda p: (PHASE_ORDER.index(p) if p in PHASE_ORDER else len(PHASE_ORDER), p))
            by_id: dict[int, dict] = {}
            def entry(cid: int) -> dict:
                return by_id.setdefault(cid, {"can_id": cid, "can_id_hex": can_id_text(cid), "sent": {}, "ids": 0, "ips": 0})
            for phase, counts in case_labels.items():
                for key, n in counts.items():
                    cid = int(key.split(":")[0])
                    e = entry(cid)
                    e["sent"][phase] = e["sent"].get(phase, 0) + n
            for cid, v in rec_by_id.items():
                entry(cid).update(v)
            cases.append({
                "case": name, "passed": c.get("passed"), "run_ids": rids, "phases": phases,
                "gateway": {"frames_read": gw.get("frames_read"), "observations": idps.get("observations"),
                            "blocked": idps.get("blocked_frames"), "bypasses": idps.get("bypasses"),
                            "queue_drops": idps.get("queue_drops"), "lost_frames": gw.get("lost_frames")},
                "idps": rec,
                "by_can_id": [v for _, v in sorted(by_id.items())],
            })
        rm = json.loads(t["run_manifest"]) if t["run_manifest"] else {}
        if not isinstance(rm, dict):
            rm = {}
        return {"path": t["path"], "label": Path(base).name, "passed": verdict.get("passed"),
                "failure": verdict.get("failure"), "fixture": verdict.get("fixture"),
                "physical_can_tested": verdict.get("physical_can_tested"),
                "started": rm.get("started"), "commit": rm.get("commit"), "cases": cases}

    @app.get("/api/compare")
    def compare():
        """Post-hoc comparison, kept apart from live detection. SIL tests put the test runner's
        own records (labels sent, Gateway report) next to what the IDPS worker recorded, as plain
        counts. AutoHack shows the project's evaluator report as written; no TP/FP is computed here."""
        with conn() as con:
            sil = []
            for t in con.execute("SELECT * FROM sil_tests ORDER BY path DESC").fetchall():
                try:
                    sil.append(sil_test(con, t))
                except (ValueError, TypeError, AttributeError, KeyError):
                    continue  # one damaged row must not hide the others
            reports = []
            for r in con.execute("SELECT * FROM eval_reports ORDER BY path DESC"):
                try:
                    reports.append({"path": r["path"], "manifest": json.loads(r["manifest"]), "report": json.loads(r["report"])})
                except ValueError:
                    continue
            return {"sil": sil, "autohack": reports}

    @app.get("/api/ingest-errors")
    def ingest_errors(limit: int = Query(50, ge=1, le=500)):
        with conn() as con:
            return [dict(r) for r in con.execute("SELECT * FROM ingest_errors ORDER BY id DESC LIMIT ?", (limit,))]

    @app.get("/api/stream")
    async def stream(request: Request, after: int | None = None, run: int | None = None, once: bool = False,
                     last_event_id: str | None = Header(None)):
        """SSE. Each notable row carries `id:` so a reconnecting browser resumes
        after the last row it saw (Last-Event-ID) without gaps or duplicates."""
        start = after
        if last_event_id and last_event_id.isascii() and last_event_id.isdecimal():
            start = int(last_event_id)
        if start is None:
            # No position given: stream only what arrives from now on, so history is never
            # replayed as fresh alarms.
            with conn() as con:
                where, args = run_filter(run)
                start = con.execute(f"SELECT COALESCE(MAX(id), 0) m FROM records WHERE {NOTABLE}{where}", args).fetchone()["m"]

        def poll(cursor: int, want_status: bool, tail_cursor: int | None):
            # One worker thread owns the connection from open to close. If the browser
            # disconnects, the awaiting coroutine is cancelled but this thread still finishes
            # and closes its own connection, so a query is never cut off by another thread
            # closing the connection under it (that crashed the process with SIGSEGV).
            with conn() as con:
                rows = notable(con, cursor, run, 500)
                if not want_status:
                    return rows, None, None
                st = status(con, run)
                if tail_cursor is None:
                    tail_cursor = max((st["last_observation_id"] or 0) - 1, 0)
                return rows, st, tail(con, tail_cursor, run, 15)

        async def gen():
            cursor = start
            tail_cursor = None
            next_status = 0.0
            yield "retry: 2000\n\n"
            while True:
                if await request.is_disconnected():
                    return
                want_status = time.monotonic() >= next_status
                if want_status:
                    next_status = time.monotonic() + status_every_s
                rows, st, live = await asyncio.to_thread(poll, cursor, want_status, tail_cursor)
                for r in rows:
                    cursor = r["id"]
                    yield f"id: {r['id']}\nevent: record\ndata: {json.dumps(r)}\n\n"
                if st is not None:
                    if live:
                        tail_cursor = live[-1]["id"]
                    elif tail_cursor is None:
                        tail_cursor = max((st["last_observation_id"] or 0) - 1, 0)
                    yield f"event: status\ndata: {json.dumps(st | {'tail': live})}\n\n"
                if once and len(rows) < 500:
                    return
                await asyncio.sleep(poll_s)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
