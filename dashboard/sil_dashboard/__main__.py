"""python -m sil_dashboard {ingest|serve|simulate} ..."""
from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser(prog="sil_dashboard", description="Read-only IDS/IPS dashboard for the vehicle SIL")
    sub = p.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("ingest", help="follow canidpsd output directories into SQLite")
    i.add_argument("--db", type=Path, required=True)
    i.add_argument("--results", type=Path, action="append", required=True,
                   help="directory searched recursively for observations.jsonl (repeatable)")
    i.add_argument("--interval-s", type=float, default=0.25)

    s = sub.add_parser("serve", help="serve the dashboard on 127.0.0.1 only")
    s.add_argument("--db", type=Path, required=True)
    s.add_argument("--port", type=int, required=True, help="no default: choose a free port on the shared server")

    m = sub.add_parser("simulate", help="write SIMULATED worker output (no Gateway, no CAN, no root)")
    m.add_argument("--out", type=Path, required=True, help="new directory to create")
    m.add_argument("--mode", choices=["observe", "enforce"], default="enforce")
    m.add_argument("--seconds", type=float, default=0, help="0 = until Ctrl+C")
    m.add_argument("--attack-every-s", type=float, default=3.0)
    m.add_argument("--seed", type=int)

    a = p.parse_args()
    if a.cmd == "ingest":
        from .ingest import main as ingest
        ingest(a.db, a.results, a.interval_s)
    elif a.cmd == "serve":
        import uvicorn
        from .app import create_app
        if not 1024 <= a.port <= 65535:
            p.error("--port must be 1024-65535")
        # Loopback only: teammates reach it through their own SSH login (ssh -L / VS Code port forwarding).
        uvicorn.run(create_app(a.db), host="127.0.0.1", port=a.port, log_level="warning")
    else:
        from .simulate import main as simulate
        simulate(a.out, a.mode, a.seconds, a.attack_every_s, a.seed)


if __name__ == "__main__":
    main()
