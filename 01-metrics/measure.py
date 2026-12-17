"""RED сервиса и занятость его обработчиков в одном окне."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from client import (
    all_ok,
    cli,
    finish,
    metrics,
    percentile,
    query,
    require,
    run,
    setup,
    wave,
)


def cpu_ticks(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[11]) + int(fields[12])


def window(port, clients):
    a = metrics(port)
    ticks = cpu_ticks(a["pid"])
    rows = []
    for i in range(5):
        for row in wave(port, clients, 32):
            rows.append({"wave": i + 1, **row})
    dticks = cpu_ticks(a["pid"]) - ticks
    b = metrics(port)
    require(a["instance"] == b["instance"], "Процесс сменился внутри окна.")
    dt = b["uptime_ns"] - a["uptime_ns"]
    ok = [r["client_ms"] for r in rows if r["status"] == 200]
    errors = len(rows) - len(ok)
    require(
        ok
        and b["completed"] - a["completed"] == len(ok)
        and b["refused"] - a["refused"] == errors,
        "Счётчики клиента и процесса расходятся. Повторите окно без соседнего клиента.",
    )
    return {
        "clients": clients,
        "waves": 5,
        "attempts": len(rows),
        "errors": errors,
        "ok_rps": len(ok) * 1e9 / dt,
        "p95_ok_ms": percentile(ok, 0.95),
        "elapsed_s": dt / 1e9,
        "cpu_ms": 1000 * dticks / os.sysconf("SC_CLK_TCK"),
        "utilization": (b["busy_ns"] - a["busy_ns"]) / (dt * a["config"]["workers"]),
        "server_before": a,
        "server_after": b,
        "samples": rows,
    }


def main():
    args = cli(__doc__)
    m, doc, _, base = setup(args, 1, "workers")
    warm = query(args.port, 32)
    all_ok([warm])
    doc["reference"] = {"side": 32, "passes": 1, "sum": warm["sum"]}
    doc["low"] = window(args.port, 1)
    doc["burst"] = window(args.port, 4)
    if base:
        doc["accepted"] = (
            base["burst"]["errors"] > 0
            and doc["burst"]["errors"] == 0
            and doc["low"]["errors"] == 0
            and doc["reference"] == base["reference"]
        )
    w = doc["burst"]
    finish(
        args,
        doc,
        f"PID {m['pid']}, четыре клиента: {w['attempts']} попыток, {w['errors']} отказов, "
        f"{w['ok_rps']:.1f} успехов/с, p95 успехов {w['p95_ok_ms']:.1f} мс.",
    )


if __name__ == "__main__":
    run(main)
