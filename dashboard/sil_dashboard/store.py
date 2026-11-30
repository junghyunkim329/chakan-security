"""SQLite store shared by the ingest process (only writer) and the API (read-only).

The IDPS worker (`IDPS/src/idps_main.c`) writes three append-only JSONL files per
run directory. This module mirrors them into one table so the dashboard can
query and stream them without touching the worker or its output files.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

# sil_status_t in ECU/src/common/include/sil/pdu_codec.h (names shared with tools/sil_can/codec.py).
STATUS_NAMES = {
    0: "OK",
    1: "UNKNOWN_ID",
    2: "DLC",
    3: "CRC",
    4: "RESERVED",
    5: "NOT_VALID",
    6: "RANGE",
    7: "COUNTER_DUPLICATE",
    8: "COUNTER_JUMP",
    9: "ARG",
    10: "FRAME_FORMAT",
    4294967295: "DIAGNOSTIC",  # CANIDPS_DIAGNOSTIC_STATUS (UINT32_MAX)
}

# File name -> value of the "kind" field the worker writes into that file.
FILES = {
    "observations.jsonl": "observation",
    "ids-events.jsonl": "security",
    "applications.jsonl": "application",
}

# Rows worth an alarm or an IPS line: every security event, and every
# application result that is not a plain forward (or that bypassed the worker).
# A Gateway bypass (worker error/late reply) reaches the worker as an *observation*
# with bypassed=1, not as an application record (IDPS/src/idps_client.c).
NOTABLE = ("(kind='security' OR (kind='application' AND (action!='forwarded' OR bypassed=1))"
           " OR (kind='observation' AND bypassed=1))")
# meta keys the ingest keeps current so the status poll never searches the whole table for them.
LAST_NOTABLE = "last_notable_id"
LAST_OBSERVATION = "last_observation_id"


def last_key(name: str, run: int | None) -> str:
    return name if run is None else f"{name}:{run}"


DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    experiment_id TEXT,
    simulated INTEGER NOT NULL DEFAULT 0,
    manifest TEXT,
    manifest_mtime_ns INTEGER,
    first_seen_wall TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    kind TEXT NOT NULL,
    inode INTEGER NOT NULL,
    offset INTEGER NOT NULL DEFAULT 0,
    lines INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    kind TEXT NOT NULL,
    src_offset INTEGER NOT NULL,
    experiment_id TEXT NOT NULL,
    session INTEGER NOT NULL,
    sequence INTEGER NOT NULL,
    source_timestamp_ns INTEGER NOT NULL,
    worker_received_ns INTEGER NOT NULL,
    interface TEXT NOT NULL,
    can_id INTEGER NOT NULL,
    dlc INTEGER NOT NULL,
    data TEXT NOT NULL,
    validation_status INTEGER NOT NULL,
    rule_id TEXT NOT NULL,
    action TEXT NOT NULL,
    bypassed INTEGER NOT NULL,
    policy_sha256 TEXT NOT NULL,
    ingested_wall TEXT NOT NULL,
    UNIQUE (run_id, kind, src_offset)
);
CREATE INDEX IF NOT EXISTS records_kind_id ON records(kind, id);
CREATE INDEX IF NOT EXISTS records_match ON records(run_id, kind, session, sequence);
-- Bypass re-reports, matched to drop candidates by (run_id, sequence) on every status poll.
CREATE INDEX IF NOT EXISTS records_bypass ON records(run_id, kind, bypassed, sequence);
CREATE TABLE IF NOT EXISTS run_counts (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    kind TEXT NOT NULL,
    action TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    bypassed INTEGER NOT NULL,
    n INTEGER NOT NULL,
    PRIMARY KEY (run_id, kind, action, rule_id, bypassed)
);
CREATE TABLE IF NOT EXISTS id_stats (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    can_id INTEGER NOT NULL,
    frames INTEGER NOT NULL,
    rejected INTEGER NOT NULL,
    last_status INTEGER NOT NULL,
    last_source_ns INTEGER NOT NULL,
    last_ingested_wall TEXT NOT NULL,
    PRIMARY KEY (run_id, can_id)
);
-- Post-hoc results, shown apart from live detection (IDPS/IDS_제작_기준.md §6.1, §7.2).
-- SIL integration test: verdict.json of ECU/tests/integration/idps_can.py plus label counts per case.
CREATE TABLE IF NOT EXISTS sil_tests (
    path TEXT PRIMARY KEY,
    mtime_ns INTEGER NOT NULL,
    verdict TEXT NOT NULL,
    run_manifest TEXT,
    labels TEXT NOT NULL
);
-- AutoHack file IDS: report.json of `python3 -m IDPS.canids evaluate` (the project's frame-level evaluator).
CREATE TABLE IF NOT EXISTS eval_reports (
    path TEXT PRIMARY KEY,
    mtime_ns INTEGER NOT NULL,
    manifest TEXT NOT NULL,
    report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ingest_errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL,
    offset INTEGER NOT NULL,
    reason TEXT NOT NULL,
    at_wall TEXT NOT NULL
);
"""


def open_writer(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.executescript(DDL)
    con.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    con.commit()
    return con


def open_reader(db: Path) -> sqlite3.Connection:
    """Read-only connection: the API can never change stored evidence."""
    if not db.is_file():
        raise FileNotFoundError(f"dashboard DB not found (start the ingest first): {db}")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con
