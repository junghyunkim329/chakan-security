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

from .store import STATUS_NAMES, open_reader

STATIC = Path(__file__).with_name("static")

# Rows worth an alarm or an IPS line: every security event, and every
# application result that is not a plain forward (or that bypassed the worker).
# A Gateway bypass (worker error/late reply) reaches the worker as an *observation*
# with bypassed=1, not as an application record (IDPS/src/idps_client.c).
NOTABLE = ("(kind='security' OR (kind='application' AND (action!='forwarded' OR bypassed=1))"
           " OR (kind='observation' AND bypassed=1))")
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
        last_obs = con.execute(f"SELECT MAX(id) m FROM records WHERE kind='observation'{where}", args).fetchone()["m"]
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
            "ingest_errors": errors,
        }

    def prevention(con, run: int | None) -> dict:
        """Classify each drop candidate by the Gateway's actual application record."""
        where, args = run_filter(run, "s.")
        row = con.execute(
            "SELECT"
            " SUM(CASE WHEN a.action='idps_drop' THEN 1 ELSE 0 END) applied,"
            " SUM(CASE WHEN a.id IS NULL AND b.bypassed=1 OR a.bypassed=1 THEN 1 ELSE 0 END) bypassed,"
            " SUM(CASE WHEN a.id IS NULL AND b.bypassed IS NULL AND s.settled THEN 1 ELSE 0 END) unconfirmed,"
            " SUM(CASE WHEN a.id IS NULL AND b.bypassed IS NULL AND NOT s.settled THEN 1 ELSE 0 END) in_flight,"
            " SUM(CASE WHEN a.id IS NOT NULL AND a.action!='idps_drop' AND a.bypassed=0 THEN 1 ELSE 0 END) other,"
            " COUNT(*) candidates"
            # A candidate is "settled" once the worker finished (manifest) or the Gateway already
            # applied a later frame of the same run; before that its result may simply not be ingested yet.
            " FROM (SELECT c.*, (r.manifest IS NOT NULL OR EXISTS (SELECT 1 FROM records x WHERE x.run_id=c.run_id"
            "   AND x.kind='application' AND (x.session>c.session OR (x.session=c.session AND x.sequence>c.sequence)))) settled"
            "   FROM records c JOIN runs r ON r.id=c.run_id WHERE c.kind='security' AND c.action='drop_candidate') s"
            " LEFT JOIN records a ON a.run_id=s.run_id AND a.kind='application'"
            "  AND a.session=s.session AND a.sequence=s.sequence"
            # The bypass record may come in a later session of the same worker run (after reconnect).
            " LEFT JOIN (SELECT run_id, sequence, MAX(bypassed) bypassed FROM records WHERE kind='observation' AND bypassed=1"
            "  GROUP BY run_id, sequence) b ON b.run_id=s.run_id AND b.sequence=s.sequence"
            f" WHERE 1=1{where}", args).fetchone()
        observe = con.execute(f"SELECT COUNT(*) c FROM records WHERE kind='security' AND action='observe_candidate'"
                              f"{run_filter(run)[0]}", run_filter(run)[1]).fetchone()["c"]
        return {k: (row[k] or 0) for k in ("candidates", "applied", "bypassed", "unconfirmed", "in_flight", "other")} | {"observe_only": observe}

    def notable(con, after: int, run: int | None, limit: int) -> list[dict]:
        where, args = run_filter(run)
        rows = con.execute(f"SELECT {COLUMNS} FROM records WHERE id>? AND {NOTABLE}{where} ORDER BY id LIMIT ?",
                           (after, *args, limit)).fetchall()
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
    def events(after: int = 0, run: int | None = None, limit: int = Query(200, ge=1, le=2000), latest: bool = False):
        """Security events and non-forward application results. latest=1 returns the newest `limit` rows."""
        with conn() as con:
            if latest:
                where, args = run_filter(run)
                rows = con.execute(f"SELECT {COLUMNS} FROM records WHERE {NOTABLE}{where} ORDER BY id DESC LIMIT ?",
                                   (*args, limit)).fetchall()
                return [row_dict(r) for r in reversed(rows)]
            return notable(con, after, run, limit)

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

        async def gen():
            cursor = start
            tail_cursor = None
            next_status = 0.0
            yield "retry: 2000\n\n"
            while True:
                if await request.is_disconnected():
                    return
                with conn() as con:
                    rows = await asyncio.to_thread(notable, con, cursor, run, 500)
                    for r in rows:
                        cursor = r["id"]
                        yield f"id: {r['id']}\nevent: record\ndata: {json.dumps(r)}\n\n"
                    if time.monotonic() >= next_status:
                        next_status = time.monotonic() + status_every_s
                        st = await asyncio.to_thread(status, con, run)
                        if tail_cursor is None:
                            tail_cursor = max((st["last_observation_id"] or 0) - 1, 0)
                        live = await asyncio.to_thread(tail, con, tail_cursor, run, 15)
                        if live:
                            tail_cursor = live[-1]["id"]
                        yield f"event: status\ndata: {json.dumps(st | {'tail': live})}\n\n"
                if once and len(rows) < 500:
                    return
                await asyncio.sleep(poll_s)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
