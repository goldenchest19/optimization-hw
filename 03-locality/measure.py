"""Время обхода одного и того же массива и его контрольная сумма."""

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from client import all_ok, cli, finish, metrics, query, require, run, setup


def main():
    args = cli(__doc__, previous=True)
    m, doc, prev, base = setup(args, 3, "scan_order")
    ref = prev["reference"]
    side = ref["side"]
    passes = 4
    warm = query(args.port, side)
    all_ok([warm])
    require(warm["sum"] == ref["sum"], "Полный результат не совпал с результатом задания 2.")
    series = {}
    for n in (32, side):
        all_ok([query(args.port, n, passes)])
        samples = [query(args.port, n, passes) for _ in range(5)]
        all_ok(samples)
        series[str(n)] = {
            "samples": samples,
            "median_ns": statistics.median(r["scan_ns"] for r in samples),
            "sum": samples[0]["sum"],
            "reads": n * n * passes,
        }
    require(
        metrics(args.port)["instance"] == m["instance"],
        "Процесс сменился в ходе измерения.",
    )
    doc.update(series=series, passes=passes, reference=ref)
    large = series[str(side)]
    msg = f"Матрица {side} × {side}, {passes} прохода: медиана {large['median_ns'] / 1e6:.3f} мс."
    if base:
        require(
            base["passes"] == passes
            and base["reference"] == ref
            and all(series[k]["sum"] == base["series"][k]["sum"] for k in series),
            "Объём работы или контрольная сумма изменились.",
        )
        ratio = base["series"][str(side)]["median_ns"] / large["median_ns"]
        doc.update(speedup=ratio, accepted=ratio > 1)
        msg += f" Отношение медиан A/B: {ratio:.2f}."
    finish(args, doc, msg)


if __name__ == "__main__":
    run(main)
