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


def test_event_type_filter(tmp_path, run_dir):
    client = TestClient(create_app(populate(tmp_path, run_dir)))
    assert {r["kind"] for r in client.get("/api/events?latest=1&type=ids").json()} == {"security"}
    ips = client.get("/api/events?latest=1&type=ips").json()
    assert [(r["kind"], r["action"]) for r in ips] == [("application", "idps_drop")]
    byp = client.get("/api/events?latest=1&type=bypass").json()
    assert len(byp) == 1 and byp[0]["bypassed"] is True
    assert client.get("/api/events?type=drop table").status_code == 422


def test_record_detail_links_the_same_frame(tmp_path, run_dir):
    client = TestClient(create_app(populate(tmp_path, run_dir)))
    cand = [r for r in client.get("/api/events?latest=1&type=ids").json() if r["sequence"] == 3][0]
    d = client.get(f"/api/records/{cand['id']}").json()
    assert d["record"]["rule_id"] == "TEST_ONLY_RPM_7000" and d["record"]["worker_delay_ns"] == 1000
    assert [(c["kind"], c["action"]) for c in d["chain"]] == [
        ("observation", "pending"), ("security", "drop_candidate"), ("application", "idps_drop")]
    # seq 4 was bypassed: the re-report from the later session belongs to the same frame
    cand4 = [r for r in client.get("/api/events?latest=1&type=ids").json() if r["sequence"] == 4][0]
    chain4 = client.get(f"/api/records/{cand4['id']}").json()["chain"]
    assert any(c["bypassed"] and c["session"] == 2 for c in chain4)
    # and from the bypass re-report (session 2) back to the IDS event of session 1
    byp = client.get("/api/events?latest=1&type=bypass").json()[0]
    back = client.get(f"/api/records/{byp['id']}").json()["chain"]
    assert ("security", 1) in [(c["kind"], c["session"]) for c in back]
    assert client.get("/api/records/999999").status_code == 404


def test_timeline_counts_match_totals(tmp_path, run_dir):
    client = TestClient(create_app(populate(tmp_path, run_dir)))
    for q in ("/api/timeline?run=1&buckets=10", "/api/timeline?buckets=10"):
        t = client.get(q).json()
        assert len(t["points"]) == 10
        assert sum(p["ids"] for p in t["points"]) == 4
        assert sum(p["ips"] for p in t["points"]) == 1
        assert sum(p["bypass"] for p in t["points"]) == 1
    assert client.get("/api/timeline?run=1").json()["basis"] == "run"


def test_compare_lists_sil_test_and_evaluator_report(tmp_path, run_dir):
    db = populate(tmp_path, run_dir)  # run_dir = <test>/enforce/worker with 1 idps_drop
    test_dir = run_dir.parent.parent
    (test_dir / "run-manifest.json").write_text(json.dumps({"started": "2026-11-30T00:00:00Z", "commit": "abc1234"}))
    (test_dir / "verdict.json").write_text(json.dumps({"passed": True, "fixture": "synthetic", "cases": [
        {"case": "enforce", "passed": True, "gateway_report": {"frames_read": 6, "lost_frames": 0,
         "idps": {"observations": 6, "blocked_frames": 1, "bypasses": 1, "queue_drops": 0}}}]}))
    (run_dir.parent / "pattern-labels.jsonl").write_text(
        json.dumps({"monotonic_ns": 1, "can_id": 256, "data": "00", "test_rpm": 7000}) + "\n")
    analysis = tmp_path / "results" / "autohack" / "analysis"
    analysis.mkdir(parents=True)
    binary = {"tp": 9, "fp": 1, "tn": 80, "fn": 10, "precision": 0.9, "recall": 0.47, "f1": 0.62,
              "false_positive_rate": 0.012, "accuracy": 0.89}
    (analysis / "report.json").write_text(json.dumps({"frames": 100, "events": 12, "alerted_frames": 10,
        "evaluation_kind": "provided_evaluation_input", "metrics": {"binary": binary, "per_rule": {},
        "per_class": {"Normal": {"frames": 81, "alerted_frames": 1, "alert_rate": 1 / 81}}},
        "native_runtime": {"big": True}}))
    (analysis / "manifest.json").write_text(json.dumps({"mode": "external_evaluate", "status": "complete"}))
    stray = tmp_path / "results" / "other"
    stray.mkdir()
    (stray / "report.json").write_text("{}")  # not the evaluator's: ignored, not an error
    (stray / "manifest.json").write_text(json.dumps({"mode": "detect", "status": "complete"}))
    ing = Ingestor(db, [tmp_path / "results"])
    ing.scan_once()
    assert ing.con.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0] == 0
    d = TestClient(create_app(db)).get("/api/compare").json()
    case = d["sil"][0]["cases"][0]
    assert case["gateway"]["frames_read"] == 6 and case["idps"]["observations"] == 5  # bypass re-report excluded
    assert case["idps"]["ips"] == 1 and case["idps"]["bypass"] == 1
    assert case["phases"] == ["pattern"] and case["by_can_id"][0]["sent"] == {"pattern": 1}
    assert len(d["autohack"]) == 1
    rep = d["autohack"][0]["report"]
    assert rep["metrics"]["binary"] == binary and "native_runtime" not in rep


def worker_with(d, n_obs, session=1):
    d.mkdir(parents=True)
    for n in ("ids-events.jsonl", "applications.jsonl"):
        (d / n).touch()
    (d / "observations.jsonl").write_text("".join(line(i, "observation", session=session) for i in range(1, n_obs + 1)))


def label(path, n, rpm):
    path.write_text("".join(json.dumps({"monotonic_ns": i, "can_id": 256, "data": "00", "test_rpm": rpm}) + "\n"
                            for i in range(n)))


def extended_run(tmp_path, final="verdict"):
    """Layout of an --extended run: case folders with their own verdict.json, a reconnect case with
    worker/ and worker-restarted/, and fault-phase label files."""
    test_dir = tmp_path / "results" / "20261130-010000_idps_can_ext"
    case = test_dir / "worker_reconnect-r1"
    worker_with(case / "worker", 3)
    worker_with(case / "worker-restarted", 4, session=2)
    label(case / "normal-labels.jsonl", 2, 1000)
    label(case / "unavailable-labels.jsonl", 1, 7000)
    label(case / "recovered-normal-labels.jsonl", 3, 1000)
    result = {"case": "worker_reconnect-r1", "passed": True, "gateway_report": {"frames_read": 7, "idps": {}}}
    (case / "verdict.json").write_text(json.dumps(result))
    (test_dir / "run-manifest.json").write_text(json.dumps({"started": "2026-11-30T01:00:00Z"}))
    if final == "verdict":
        (test_dir / "verdict.json").write_text(json.dumps({"passed": True, "cases": [result]}))
    else:
        (test_dir / "failure.json").write_text(json.dumps({"status": "failed_or_interrupted", "error": "RuntimeError('x')"}))
    return test_dir


def test_extended_run_case_verdicts_restart_and_fault_phases(tmp_path):
    extended_run(tmp_path)
    db = tmp_path / "d.sqlite3"
    ing = Ingestor(db, [tmp_path / "results"])
    ing.scan_once()
    assert ing.con.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0] == 0  # case verdict.json is not an error
    d = TestClient(create_app(db)).get("/api/compare").json()
    assert len(d["sil"]) == 1
    case = d["sil"][0]["cases"][0]
    assert len(case["run_ids"]) == 2 and case["idps"]["observations"] == 7  # worker + worker-restarted
    assert case["phases"] == ["normal", "unavailable", "recovered-normal"]
    assert case["by_can_id"][0]["sent"] == {"normal": 2, "unavailable": 1, "recovered-normal": 3}


def test_interrupted_run_is_shown_with_its_finished_cases(tmp_path):
    extended_run(tmp_path, final="failure")
    db = tmp_path / "d.sqlite3"
    Ingestor(db, [tmp_path / "results"]).scan_once()
    t = TestClient(create_app(db)).get("/api/compare").json()["sil"][0]
    assert t["passed"] is False and "RuntimeError" in t["failure"]["error"]
    assert [c["case"] for c in t["cases"]] == ["worker_reconnect-r1"]


def test_half_written_verdict_error_is_cleared_once_readable(tmp_path):
    test_dir = extended_run(tmp_path)
    good = (test_dir / "verdict.json").read_text()
    (test_dir / "verdict.json").write_text(good[:10])
    db = tmp_path / "d.sqlite3"
    ing = Ingestor(db, [tmp_path / "results"])
    ing.scan_once()
    assert ing.con.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0] == 1
    (test_dir / "verdict.json").write_text(good)
    ing._next_post_hoc = 0
    ing.scan_once()
    assert ing.con.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0] == 0


def test_damaged_compare_row_does_not_break_the_tab(tmp_path):
    extended_run(tmp_path)
    db = tmp_path / "d.sqlite3"
    ing = Ingestor(db, [tmp_path / "results"])
    ing.scan_once()
    with ing.con:
        ing.con.execute("INSERT INTO sil_tests VALUES ('x/verdict.json', 1, 'not json', '{', '{}')")
    r = TestClient(create_app(db)).get("/api/compare")
    assert r.status_code == 200 and len(r.json()["sil"]) == 1


def test_stored_newest_ids_match_a_full_search(tmp_path, run_dir):
    """Issue #17: the ingest keeps the newest notable/observation ids so the 1 s status poll does not search the table."""
    import sqlite3
    from sil_dashboard.store import NOTABLE
    db = populate(tmp_path, run_dir)
    client = TestClient(create_app(db))
    con = sqlite3.connect(db)
    want = {"last_notable_id": con.execute(f"SELECT MAX(id) FROM records WHERE {NOTABLE}").fetchone()[0],
            "last_observation_id": con.execute("SELECT MAX(id) FROM records WHERE kind='observation'").fetchone()[0]}
    for q in ("/api/status", "/api/status?run=1"):
        st = client.get(q).json()
        assert {k: st[k] for k in want} == want
    assert con.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'last_%'").fetchone()[0] == 4  # global + run 1, two names
    stored = client.get("/api/status").json()
    with con:  # a DB from before this change has no stored ids: the search fallback gives the same answer
        con.execute("DELETE FROM meta WHERE key LIKE 'last_%'")
    old = client.get("/api/status").json()
    assert {k: old[k] for k in want} == want and old["prevention"] == stored["prevention"]
    assert con.execute("SELECT 1 FROM sqlite_master WHERE name='records_bypass'").fetchone()
