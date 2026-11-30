import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sil_dashboard.app import create_app  # noqa: E402
from sil_dashboard.ingest import Ingestor, parse_line  # noqa: E402

POLICY = "a" * 64


def line(seq, kind, *, can_id=0x100, status=0, rule="", action="forwarded", bypassed=False, session=1, data="0011223344556677"):
    """Exactly the field set written by IDPS/src/idps_main.c record()."""
    return json.dumps({
        "schema_version": 1, "experiment_id": "e" * 32, "session": session, "sequence": seq,
        "timestamp_domain": "gateway_monotonic_ns", "source_timestamp_ns": 1000 + seq, "worker_received_ns": 2000 + seq,
        "interface": "vxcan_gw", "can_id": can_id, "dlc": 8, "raw_data_8_bytes": data, "validation_status": status,
        "policy_file_sha256": POLICY, "kind": kind, "rule_id": rule, "action": action, "bypassed": bypassed,
    }) + "\n"


@pytest.fixture
def run_dir(tmp_path):
    d = tmp_path / "results" / "20261130-000000_idps_can_test" / "enforce" / "worker"
    d.mkdir(parents=True)
    for n in ("observations.jsonl", "ids-events.jsonl", "applications.jsonl"):
        (d / n).touch()
    return d


def append(path, text):
    with open(path, "a") as f:
        f.write(text)


def test_parse_rejects_wrong_kind_and_types():
    with pytest.raises(ValueError):
        parse_line(line(1, "security").encode(), "observation")
    bad = json.loads(line(1, "observation"))
    bad["can_id"] = "0x100"
    with pytest.raises(ValueError):
        parse_line(json.dumps(bad).encode(), "observation")
    with pytest.raises(ValueError):
        parse_line(b"[1,2]", "observation")


def test_partial_line_waits_and_resume_has_no_duplicates(tmp_path, run_dir):
    db = tmp_path / "d.sqlite3"
    obs = run_dir / "observations.jsonl"
    full = line(1, "observation")
    append(obs, full + line(2, "observation")[:20])  # second line still being written
    ing = Ingestor(db, [tmp_path / "results"])
    assert ing.scan_once() == 1
    append(obs, line(2, "observation")[20:])
    assert ing.scan_once() == 1
    ing.con.close()
    # A restarted ingest continues from the stored offset.
    ing2 = Ingestor(db, [tmp_path / "results"])
    assert ing2.scan_once() == 0
    assert ing2.con.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 2
    assert ing2.con.execute("SELECT SUM(n) FROM run_counts WHERE kind='observation'").fetchone()[0] == 2


def test_malformed_line_recorded_and_skipped(tmp_path, run_dir):
    append(run_dir / "observations.jsonl", "not json\n" + line(1, "observation"))
    ing = Ingestor(tmp_path / "d.sqlite3", [tmp_path / "results"])
    assert ing.scan_once() == 1
    assert ing.con.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0] == 1


def test_truncated_file_is_flagged_not_reread(tmp_path, run_dir):
    obs = run_dir / "observations.jsonl"
    append(obs, line(1, "observation") + line(2, "observation"))
    ing = Ingestor(tmp_path / "d.sqlite3", [tmp_path / "results"])
    ing.scan_once()
    obs.write_text(line(9, "observation"))
    assert ing.scan_once() == 0
    assert ing.con.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 2
    assert ing.con.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0] == 1


def populate(tmp_path, run_dir):
    obs, ev, app = (run_dir / n for n in ("observations.jsonl", "ids-events.jsonl", "applications.jsonl"))
    # 1: normal forwarded, 2: CRC reject, 3: candidate applied, 4: candidate bypassed, 5: candidate w/o application
    append(obs, line(1, "observation", action="pending"))
    append(app, line(1, "application", action="forwarded"))
    append(obs, line(2, "observation", status=3, action="baseline_rejected"))
    append(ev, line(2, "security", status=3, rule="GATEWAY_INPUT_REJECTED", action="baseline_reject"))
    append(obs, line(3, "observation", action="pending"))
    append(ev, line(3, "security", rule="TEST_ONLY_RPM_7000", action="drop_candidate"))
    append(app, line(3, "application", action="idps_drop"))
    # Late reply: worker saw the query, Gateway bypassed and re-reported it as an observation on a new session.
    append(obs, line(4, "observation", action="pending"))
    append(ev, line(4, "security", rule="TEST_ONLY_RPM_7000", action="drop_candidate"))
    append(obs, line(4, "observation", action="forwarded", bypassed=True, session=2))
    append(obs, line(5, "observation", action="pending"))
    append(ev, line(5, "security", rule="TEST_ONLY_RPM_7000", action="drop_candidate"))
    db = tmp_path / "d.sqlite3"
    Ingestor(db, [tmp_path / "results"]).scan_once()
    return db


def test_status_classifies_candidates_by_actual_application(tmp_path, run_dir):
    client = TestClient(create_app(populate(tmp_path, run_dir)))
    s = client.get("/api/status").json()
    assert s["totals"] == {"observation": 6, "security": 4, "application": 2}
    assert s["rules"] == {"GATEWAY_INPUT_REJECTED": 1, "TEST_ONLY_RPM_7000": 3}
    # seq 5 has no application yet and nothing later was applied: still in flight, not an evidence gap.
    assert s["prevention"] == {"candidates": 3, "applied": 1, "bypassed": 1, "unconfirmed": 0, "in_flight": 1,
                               "other": 0, "observe_only": 0}
    assert s["bypassed"] == 1
    assert s["reject_reasons"] == {"CRC": 1}
    ids = client.get("/api/can-ids").json()
    assert ids == [ids[0]] and ids[0]["frames"] == 6 and ids[0]["rejected"] == 1


def test_api_is_get_only(tmp_path, run_dir):
    client = TestClient(create_app(populate(tmp_path, run_dir)))
    for path in ("/api/status", "/api/events", "/api/runs", "/api/stream"):
        assert client.post(path).status_code == 405


def sse_records(text):
    out = []
    for block in text.split("\n\n"):
        fields = dict(l.split(": ", 1) for l in block.splitlines() if ": " in l)
        if fields.get("event") == "record":
            out.append((int(fields["id"]), json.loads(fields["data"])))
    return out


def test_sse_resumes_after_last_event_id(tmp_path, run_dir):
    client = TestClient(create_app(populate(tmp_path, run_dir), poll_s=0.01))
    first = sse_records(client.get("/api/stream?once=1&after=0").text)
    # 4 security events + idps_drop + the bypass observation; plain forwards are not notable
    assert len(first) == 6
    kinds = [r["kind"] for _, r in first]
    assert kinds.count("security") == 4 and kinds.count("application") == 1 and kinds.count("observation") == 1
    mid = first[2][0]
    resumed = sse_records(client.get("/api/stream?once=1&after=0", headers={"Last-Event-ID": str(mid)}).text)
    assert [i for i, _ in resumed] == [i for i, _ in first[3:]]


def test_missing_db_is_503(tmp_path):
    client = TestClient(create_app(tmp_path / "none.sqlite3"))
    assert client.get("/api/status").status_code == 503


def test_flagged_can_id_is_ingested_and_labelled(tmp_path, run_dir):
    append(run_dir / "observations.jsonl", line(1, "observation", can_id=0x80000123, status=10, action="baseline_rejected"))
    append(run_dir / "ids-events.jsonl", line(1, "security", can_id=0x80000123, status=10,
                                              rule="GATEWAY_INPUT_REJECTED", action="baseline_reject"))
    db = tmp_path / "d.sqlite3"
    ing = Ingestor(db, [tmp_path / "results"])
    assert ing.scan_once() == 2
    assert ing.con.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0] == 0
    ev = TestClient(create_app(db)).get("/api/events").json()
    assert ev[0]["can_id_hex"] == "0x00000123 [EFF]" and ev[0]["status_name"] == "FRAME_FORMAT"


def test_candidate_becomes_unconfirmed_once_run_is_settled(tmp_path, run_dir):
    db = populate(tmp_path, run_dir)
    (run_dir / "manifest.json").write_text('{"status": "complete"}')
    Ingestor(db, [tmp_path / "results"]).scan_once()
    p = TestClient(create_app(db)).get("/api/status").json()["prevention"]
    assert p["unconfirmed"] == 1 and p["in_flight"] == 0


def test_later_application_settles_candidate(tmp_path, run_dir):
    db = populate(tmp_path, run_dir)
    append(run_dir / "observations.jsonl", line(6, "observation", action="pending"))
    append(run_dir / "applications.jsonl", line(6, "application", action="forwarded"))
    Ingestor(db, [tmp_path / "results"]).scan_once()
    p = TestClient(create_app(db)).get("/api/status").json()["prevention"]
    assert p["unconfirmed"] == 1 and p["in_flight"] == 0


def test_stream_without_position_starts_now(tmp_path, run_dir):
    client = TestClient(create_app(populate(tmp_path, run_dir), poll_s=0.01))
    assert sse_records(client.get("/api/stream?once=1").text) == []
    bad = client.get("/api/stream?once=1&after=0", headers={"Last-Event-ID": b"\xb2"})
    assert bad.status_code == 200 and len(sse_records(bad.text)) == 6


def test_removed_run_folder_does_not_stop_ingest(tmp_path, run_dir, monkeypatch):
    append(run_dir / "observations.jsonl", line(1, "observation"))
    other = tmp_path / "results" / "20261130-000001_idps_can_other" / "enforce" / "worker"
    other.mkdir(parents=True)
    append(other / "observations.jsonl", line(1, "observation"))
    ing = Ingestor(tmp_path / "d.sqlite3", [tmp_path / "results"])
    real_open = open

    def flaky_open(path, *a, **k):
        if str(path).startswith(str(run_dir)):
            raise FileNotFoundError(path)
        return real_open(path, *a, **k)

    monkeypatch.setattr("builtins.open", flaky_open)
    assert ing.scan_once() == 1  # the other run is still ingested
    assert ing.scan_once() == 0
    assert ing.con.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0] == 1


def test_ingest_error_count_follows_selected_run(tmp_path, run_dir):
    append(run_dir / "observations.jsonl", "not json\n" + line(1, "observation"))
    other = tmp_path / "results" / "20261130-000001_idps_can_other" / "enforce" / "worker"
    other.mkdir(parents=True)
    append(other / "observations.jsonl", line(1, "observation"))
    db = tmp_path / "d.sqlite3"
    Ingestor(db, [tmp_path / "results"]).scan_once()
    client = TestClient(create_app(db))
    runs = {r["label"].split("/")[0]: r["id"] for r in client.get("/api/runs").json()}
    assert client.get("/api/status").json()["ingest_errors"] == 1
    assert client.get(f"/api/status?run={runs['20261130-000000_idps_can_test']}").json()["ingest_errors"] == 1
    assert client.get(f"/api/status?run={runs['20261130-000001_idps_can_other']}").json()["ingest_errors"] == 0
