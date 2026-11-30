"""Follow IDPS worker output directories and copy complete JSONL lines into SQLite.

Read-only toward the IDPS: files are opened for reading only, and the worker is
never signalled or waited on. If this process stops, the worker keeps writing to
its own files and the next start resumes from the stored byte offsets, so no
line is skipped or counted twice.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from .store import FILES, open_writer

INT_FIELDS = ("session", "sequence", "source_timestamp_ns", "worker_received_ns", "can_id", "dlc", "validation_status")
STR_FIELDS = ("experiment_id", "interface", "raw_data_8_bytes", "policy_file_sha256", "kind", "rule_id", "action")
SIMULATED_MARKER = "SIMULATED.json"


def now_wall() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")


def parse_line(raw: bytes, expected_kind: str) -> dict:
    """Validate one worker line. Raises ValueError with a readable reason."""
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"invalid JSON: {exc}") from None
    if not isinstance(value, dict):
        raise ValueError("JSON root is not an object")
    if value.get("schema_version") != 1:
        raise ValueError(f"unsupported schema_version {value.get('schema_version')!r}")
    if value.get("timestamp_domain") != "gateway_monotonic_ns":
        raise ValueError("unexpected timestamp_domain")
    for key in INT_FIELDS:
        if type(value.get(key)) is not int or value[key] < 0:
            raise ValueError(f"field {key} is not a non-negative integer")
    for key in STR_FIELDS:
        if not isinstance(value.get(key), str):
            raise ValueError(f"field {key} is not a string")
    if type(value.get("bypassed")) is not bool:
        raise ValueError("field bypassed is not a boolean")
    if value["kind"] != expected_kind:
        raise ValueError(f"kind {value['kind']!r} does not belong in this file")
    # can_id is the raw SocketCAN can_id: EFF/RTR/ERR flag bits may be set on frames the Gateway rejected.
    if value["can_id"] > 0xFFFFFFFF or value["dlc"] > 15 or len(value["raw_data_8_bytes"]) != 16:
        raise ValueError("CAN id, dlc or data out of range")
    return value


class Ingestor:
    def __init__(self, db: Path, roots: list[Path], batch_lines: int = 20000):
        self.con = open_writer(db)
        self.roots = [r.resolve() for r in roots]
        self.batch_lines = batch_lines

    # -- discovery -----------------------------------------------------------------
    def discover(self) -> list[Path]:
        found = set()
        for root in self.roots:
            if not root.is_dir():
                continue
            for path in root.rglob("observations.jsonl"):
                if path.is_file() and not path.is_symlink():
                    found.add(path.parent)
        return sorted(found)

    def run_id(self, run_dir: Path) -> int:
        row = self.con.execute("SELECT id FROM runs WHERE path=?", (str(run_dir),)).fetchone()
        if row:
            return row[0]
        label = str(run_dir)
        for root in self.roots:
            try:
                label = str(run_dir.relative_to(root))
                break
            except ValueError:
                continue
        simulated = int((run_dir / SIMULATED_MARKER).is_file())
        cur = self.con.execute(
            "INSERT INTO runs(path,label,simulated,first_seen_wall) VALUES (?,?,?,?)",
            (str(run_dir), label, simulated, now_wall()),
        )
        return cur.lastrowid

    # -- one pass ------------------------------------------------------------------
    def scan_once(self) -> int:
        """Ingest everything currently complete. Returns the number of new records."""
        added = 0
        for run_dir in self.discover():
            with self.con:
                rid = self.run_id(run_dir)
                self._manifest(rid, run_dir)
            for name, kind in FILES.items():
                path = run_dir / name
                try:
                    if path.is_file():
                        added += self._follow(rid, path, kind)
                except OSError as exc:
                    # A run folder removed or made unreadable must not stop the other runs.
                    self._error_once(path, -1, f"cannot read file: {type(exc).__name__}")
        with self.con:
            self.con.execute("INSERT OR REPLACE INTO meta VALUES ('ingest_heartbeat_wall', ?)", (now_wall(),))
            self.con.execute("INSERT OR REPLACE INTO meta VALUES ('ingest_heartbeat_unix', ?)", (f"{time.time():.3f}",))
        return added

    def _manifest(self, rid: int, run_dir: Path) -> None:
        path = run_dir / "manifest.json"
        try:
            if not path.is_file():
                return
            mtime = path.stat().st_mtime_ns
        except OSError:
            return  # folder removed meanwhile; the file loop records it
        row = self.con.execute("SELECT manifest_mtime_ns FROM runs WHERE id=?", (rid,)).fetchone()
        if row and row[0] == mtime:
            return
        try:
            manifest = json.loads(path.read_text())
            text = json.dumps(manifest, sort_keys=True)
            exp = manifest.get("experiment_id") if isinstance(manifest, dict) else None
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return  # worker writes it once at exit; retry next pass
        self.con.execute(
            "UPDATE runs SET manifest=?, manifest_mtime_ns=?, experiment_id=COALESCE(experiment_id, ?) WHERE id=?",
            (text, mtime, exp, rid),
        )

    def _follow(self, rid: int, path: Path, kind: str) -> int:
        st = path.stat()
        row = self.con.execute("SELECT inode, offset FROM files WHERE path=?", (str(path),)).fetchone()
        if row is None:
            with self.con:
                self.con.execute("INSERT INTO files(path,run_id,kind,inode) VALUES (?,?,?,?)", (str(path), rid, kind, st.st_ino))
            inode, offset = st.st_ino, 0
        else:
            inode, offset = row
        if inode != st.st_ino or st.st_size < offset:
            # The worker opens its files with O_EXCL and only appends, so this means
            # someone replaced the evidence. Record it and stop following the file.
            self._error_once(path, offset, "file replaced or truncated; stopped following")
            return 0
        if st.st_size == offset:
            return 0
        rows, errors, new_offset = [], [], offset
        with open(path, "rb") as fh:
            fh.seek(offset)
            for raw in fh:
                if not raw.endswith(b"\n"):
                    break  # partial line still being written
                start = new_offset
                new_offset += len(raw)
                try:
                    v = parse_line(raw, kind)
                except ValueError as exc:
                    errors.append((str(path), start, str(exc), now_wall()))
                    continue
                rows.append((
                    rid, kind, start, v["experiment_id"], v["session"], v["sequence"], v["source_timestamp_ns"],
                    v["worker_received_ns"], v["interface"], v["can_id"], v["dlc"], v["raw_data_8_bytes"],
                    v["validation_status"], v["rule_id"], v["action"], int(v["bypassed"]), v["policy_file_sha256"], now_wall(),
                ))
                if len(rows) + len(errors) >= self.batch_lines:
                    break
        with self.con:
            self.con.executemany(
                "INSERT OR IGNORE INTO records(run_id,kind,src_offset,experiment_id,session,sequence,source_timestamp_ns,"
                "worker_received_ns,interface,can_id,dlc,data,validation_status,rule_id,action,bypassed,policy_sha256,ingested_wall)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
            self.con.executemany("INSERT INTO ingest_errors(path,offset,reason,at_wall) VALUES (?,?,?,?)", errors)
            self.con.execute(
                "UPDATE files SET offset=?, lines=lines+? WHERE path=?", (new_offset, len(rows) + len(errors), str(path))
            )
            self._aggregate(rid, kind, rows)
            if rows:
                self.con.execute("UPDATE runs SET experiment_id=COALESCE(experiment_id, ?) WHERE id=?", (rows[0][3], rid))
        return len(rows)

    def _aggregate(self, rid: int, kind: str, rows: list[tuple]) -> None:
        """Keep running totals in the same transaction as the rows they count."""
        counts: dict[tuple, int] = {}
        ids: dict[int, list] = {}
        for r in rows:
            key = (r[14], r[13], r[15])  # action, rule_id, bypassed
            counts[key] = counts.get(key, 0) + 1
            if kind == "observation":
                s = ids.setdefault(r[9], [0, 0, 0, 0, ""])
                s[0] += 1
                s[1] += int(r[12] != 0 and r[12] != 4294967295)
                s[2], s[3], s[4] = r[12], r[6], r[17]
        self.con.executemany(
            "INSERT INTO run_counts VALUES (?,?,?,?,?,?) ON CONFLICT(run_id,kind,action,rule_id,bypassed) DO UPDATE SET n=n+excluded.n",
            [(rid, kind, a, rule, b, n) for (a, rule, b), n in counts.items()],
        )
        self.con.executemany(
            "INSERT INTO id_stats VALUES (?,?,?,?,?,?,?) ON CONFLICT(run_id,can_id) DO UPDATE SET frames=frames+excluded.frames,"
            " rejected=rejected+excluded.rejected, last_status=excluded.last_status, last_source_ns=excluded.last_source_ns,"
            " last_ingested_wall=excluded.last_ingested_wall",
            [(rid, cid, *v) for cid, v in ids.items()],
        )

    def _error_once(self, path: Path, offset: int, reason: str) -> None:
        exists = self.con.execute(
            "SELECT 1 FROM ingest_errors WHERE path=? AND offset=? AND reason=?", (str(path), offset, reason)
        ).fetchone()
        if not exists:
            with self.con:
                self.con.execute("INSERT INTO ingest_errors(path,offset,reason,at_wall) VALUES (?,?,?,?)",
                                 (str(path), offset, reason, now_wall()))

    def run_forever(self, interval_s: float) -> None:
        while True:
            added = self.scan_once()
            if not added:
                time.sleep(interval_s)


def main(db: Path, roots: list[Path], interval_s: float) -> None:
    ing = Ingestor(db, roots)
    print(f"[dashboard-ingest] db={db} roots={[str(r) for r in ing.roots]} pid={os.getpid()}", flush=True)
    try:
        ing.run_forever(interval_s)
    except KeyboardInterrupt:
        pass
    except sqlite3.Error as exc:
        raise SystemExit(f"[dashboard-ingest] SQLite error: {exc}")
