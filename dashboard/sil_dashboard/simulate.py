"""Write SIMULATED worker output for showing the dashboard without root.

This does NOT run the Gateway, the IDPS worker or any CAN interface. It appends
lines in the same JSONL format as `IDPS/src/idps_main.c` into a new directory and
drops a SIMULATED.json marker, which the dashboard shows as a "시뮬레이션" badge.
Detection claims must come from real `canidpsd` runs, not from this output.
"""
from __future__ import annotations

import json
import random
import secrets
import signal
import time
from pathlib import Path

# Periodic PDUs from config/signals/can.yaml (id -> period ms).
PDUS = {0x100: 10, 0x110: 20, 0x180: 10, 0x200: 10}
PATTERN = ("TEST_ONLY_RPM_7000", 0x100, "1b58")  # same test pattern as ECU/tests/integration/idps_can.py


def main(out: Path, mode: str, seconds: float, attack_every_s: float, seed: int | None) -> None:
    out.mkdir(parents=True, exist_ok=False)
    (out / "SIMULATED.json").write_text(json.dumps({
        "simulated": True,
        "note": "Synthetic dashboard demo data. Not produced by vehicle_gateway or canidpsd.",
    }, indent=2))
    rng = random.Random(seed)
    run = "SIM" + secrets.token_hex(13)
    policy = "0" * 64
    files = {n: open(out / n, "x", buffering=1) for n in ("observations.jsonl", "ids-events.jsonl", "applications.jsonl")}
    stop = False

    def on_signal(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    seq = 0
    counters = {i: 0 for i in PDUS}
    next_due = {i: 0.0 for i in PDUS}
    next_attack = attack_every_s
    attack_cycle = 0
    t0 = time.monotonic()
    stats = {"frames": 0, "candidates": 0, "applied_drops": 0}

    def write(name: str, can_id: int, data: str, status: int, kind: str, rule: str, action: str, bypassed: bool):
        files[name].write(json.dumps({
            "schema_version": 1, "experiment_id": run, "session": 1, "sequence": seq,
            "timestamp_domain": "gateway_monotonic_ns", "source_timestamp_ns": time.monotonic_ns(),
            "worker_received_ns": time.monotonic_ns(), "interface": "vxcan_gw", "can_id": can_id, "dlc": 8,
            "raw_data_8_bytes": data, "validation_status": status, "policy_file_sha256": policy, "kind": kind,
            "rule_id": rule, "action": action, "bypassed": bypassed,
        }, separators=(",", ":")) + "\n")

    def frame(can_id: int, data: str, status: int, pattern: str | None = None, bypass: bool = False):
        nonlocal seq
        seq += 1
        stats["frames"] += 1
        enforce = mode == "enforce"
        if status:
            write("observations.jsonl", can_id, data, status, "observation", "", "baseline_rejected", False)
            write("ids-events.jsonl", can_id, data, status, "security", "GATEWAY_INPUT_REJECTED", "baseline_reject", False)
            return
        write("observations.jsonl", can_id, data, 0, "observation", "", "pending" if enforce else "forwarded", False)
        if pattern:
            stats["candidates"] += 1
            write("ids-events.jsonl", can_id, data, 0, "security", pattern, "drop_candidate" if enforce else "observe_candidate", False)
        if enforce and bypass:
            # Late worker reply: the Gateway forwards with only baseline checks and reports the
            # bypass as an observation on a new connection (canidps_client_applied, kind OBSERVATION).
            write("observations.jsonl", can_id, data, 0, "observation", "", "forwarded", True)
        elif enforce:
            dropped = bool(pattern)
            stats["applied_drops"] += int(dropped)
            write("applications.jsonl", can_id, data, 0, "application", "", "idps_drop" if dropped else "forwarded", False)

    print(f"[simulate] SIMULATED data -> {out} (mode={mode})", flush=True)
    while not stop and (seconds <= 0 or time.monotonic() - t0 < seconds):
        now = time.monotonic() - t0
        for can_id, period in PDUS.items():
            if now >= next_due[can_id]:
                next_due[can_id] += period / 1000
                counters[can_id] = (counters[can_id] + 1) % 16
                body = "".join(f"{rng.randrange(0, 60):02x}" for _ in range(6))
                frame(can_id, f"{body}{counters[can_id] << 4 | 8:02x}{rng.randrange(256):02x}", 0)
        if now >= next_attack:
            next_attack += attack_every_s
            kind = attack_cycle % 4
            attack_cycle += 1
            if kind == 0:  # ID not in config/signals/can.yaml
                frame(0x123, "deadbeef00000000", 1)
            elif kind == 1:  # bad CRC on a real PDU
                frame(0x100, "0fa0500320010800", 3)
            elif kind == 2:  # registered test pattern (RPM 7000) burst
                for _ in range(5):
                    frame(PATTERN[1], PATTERN[2] + "00000000a000", 0, PATTERN[0])
            else:  # registered pattern while the worker answer is late -> Gateway bypass
                frame(PATTERN[1], PATTERN[2] + "00000000b000", 0, PATTERN[0], bypass=mode == "enforce")
        time.sleep(0.002)
    for f in files.values():
        f.close()
    (out / "manifest.json").write_text(json.dumps({
        "schema_version": 1, "experiment_id": run, "status": "interrupted" if stop else "complete", "mode": mode,
        "prevention_enabled": mode == "enforce", "frames": stats["frames"], "candidates": stats["candidates"],
        "applied_drops": stats["applied_drops"], "simulated": True,
        "claim_boundary": "SIMULATED dashboard demo data; not a canidpsd run",
    }, indent=2))
    print(f"[simulate] done: {stats}", flush=True)
