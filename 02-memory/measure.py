"""Изменение памяти Linux при первом и повторном обращении к данным."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from client import WIDTH, all_ok, cli, finish, metrics, query, require, run, setup, wave


def snapshot(pid):
    location = Path("/proc") / str(pid)
    status = (location / "status").read_text().splitlines()
    fields = {"VmSize", "VmRSS", "RssAnon"}
    result = {
        k: int(v.split()[0])
        for line in status
        for k, _, v in [line.partition(":")]
        if k in fields
    }
    rollup = (location / "smaps_rollup").read_text().splitlines()
    for line in rollup:
        name, _, rest = line.partition(":")
        if name in {"Rss", "Pss", "Private_Dirty"}:
            result[name] = int(rest.split()[0])
    stat = (location / "stat").read_text().rsplit(")", 1)[1].split()
    result.update(minflt=int(stat[7]), majflt=int(stat[9]))
    return result


def main():
    args = cli(__doc__, previous=True)
    m, doc, prev, base = setup(args, 2, "matrix_storage")
    require(
        not m["ready"],
        "Нужен снимок до первого /sum. Перезапустите сервис с той же конфигурацией.",
    )
    clients = prev["burst"]["clients"]
    ref = prev["reference"]
    cold = snapshot(m["pid"])
    rows = wave(args.port, clients, ref["side"], ref["passes"])
    all_ok(rows)
    require(
        all(r["sum"] == ref["sum"] for r in rows), "Сумма изменилась после первого задания."
    )
    touched = snapshot(m["pid"])
    repeated = wave(args.port, clients, ref["side"], ref["passes"])
    all_ok(repeated)
    warm = snapshot(m["pid"])
    full = query(args.port, WIDTH)
    all_ok([full])
    require(
        metrics(args.port)["instance"] == m["instance"],
        "Процесс сменился в ходе измерения.",
    )
    doc.update(
        cold=cold,
        touched=touched,
        warm=warm,
        clients=clients,
        first_wave=rows,
        second_wave=repeated,
        rss_gain_kib=touched["Rss"] - cold["Rss"],
        budget_kib=24576,
        reference={"side": WIDTH, "passes": 1, "sum": full["sum"]},
    )
    if base:
        doc["accepted"] = (
            0 < doc["rss_gain_kib"] <= doc["budget_kib"] < base["rss_gain_kib"]
            and doc["reference"] == base["reference"]
            and doc["clients"] == base["clients"]
        )
    finish(
        args,
        doc,
        f"Первое обращение: ΔRSS {doc['rss_gain_kib']} КиБ, "
        f"Δminor faults {touched['minflt'] - cold['minflt']}; "
        f"повтор: ΔRSS {warm['Rss'] - touched['Rss']} КиБ.",
    )


if __name__ == "__main__":
    run(main)
