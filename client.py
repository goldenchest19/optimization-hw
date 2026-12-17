"""Common protocol for the local matrix service and the three measurements."""

import argparse
import hashlib
import http.client
import json
import math
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

DATASET = "matrix-2048-mod251-v1"
WIDTH = 2048


def require(condition, message):
    if not condition:
        raise ValueError(message)


def cli(description, previous=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--port", type=int, default=8096)
    parser.add_argument(
        "--out", type=Path, required=True, help="новый JSON с измерениями"
    )
    parser.add_argument("--compare", type=Path, help="замер A этого задания")
    if previous:
        parser.add_argument(
            "--previous",
            type=Path,
            required=True,
            help="принятый результат предыдущего задания",
        )
    return parser.parse_args()


def get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=40)
    try:
        start = time.monotonic_ns()
        conn.request("GET", path)
        response = conn.getresponse()
        body = response.read()
        elapsed = (time.monotonic_ns() - start) / 1e6
        return response.status, json.loads(body), elapsed
    finally:
        conn.close()


def metrics(port):
    status, data, _ = get(port, "/metrics")
    require(
        status == 200 and data.get("dataset") == DATASET and data.get("width") == WIDTH,
        "Проверьте порт и версию учебного сервиса.",
    )
    return data


def expected_sum(side, passes):
    def prefix(n):
        cycles, rest = divmod(n, 251)
        return cycles * 31375 + rest * (rest - 1) // 2

    return passes * sum(
        prefix(r * WIDTH + side) - prefix(r * WIDTH) for r in range(side)
    )


def query(port, side, passes=1):
    status, body, ms = get(port, f"/sum?side={side}&passes={passes}")
    row = {"status": status, "client_ms": round(ms, 3)}
    if status == 503 and body == {"error": "busy"}:
        return row
    require(
        status == 200
        and body.get("dataset") == DATASET
        and body.get("side") == side
        and body.get("passes") == passes
        and body.get("sum") == expected_sum(side, passes),
        f"Неверный ответ на /sum: HTTP {status}, {body}",
    )
    row.update(sum=body["sum"], scan_ns=body["scan_ns"])
    return row


def wave(port, clients, side, passes=1):
    barrier = Barrier(clients)

    def one(_):
        barrier.wait(timeout=10)
        return query(port, side, passes)

    with ThreadPoolExecutor(max_workers=clients) as workers:
        return list(workers.map(one, range(clients)))


def all_ok(rows):
    require(
        all(row["status"] == 200 for row in rows),
        "Часть запросов получила отказ. Проверьте конфигурацию и постороннюю нагрузку.",
    )


def percentile(values, p):
    return sorted(values)[math.ceil(len(values) * p) - 1]


def digest(doc):
    return hashlib.sha256(
        json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def read_doc(path, stage):
    doc = json.loads(path.read_text())
    # Earlier releases used different stage IDs. The measurement field distinguishes
    # their first assignment from the current third without editing a saved protocol.
    field = {1: "burst", 2: "rss_gain_kib", 3: "series"}[stage]
    require(
        isinstance(doc, dict)
        and field in doc
        and doc.get("stage") in (stage, stage + 2)
        and doc.get("dataset") == DATASET,
        f"Требуется протокол этой версии сервиса для задания {stage}.",
    )
    return doc


def setup(args, stage, field):
    current = metrics(args.port)
    doc = {
        "stage": stage,
        "dataset": DATASET,
        "instance": current["instance"],
        "pid": current["pid"],
        "config": current["config"],
        "accepted": False,
    }
    prev = None
    if stage > 1:
        prev = read_doc(args.previous, stage - 1)
        require(
            prev.get("accepted") is True,
            "Передайте успешный замер B предыдущего задания.",
        )
        doc["previous_sha256"] = digest(prev)
        for k, v in prev["config"].items():
            if k != field or not args.compare:
                require(
                    doc["config"][k] == v,
                    f"Восстановите {k} из конфигурации предыдущего задания.",
                )
    base = None
    if args.compare:
        base = read_doc(args.compare, stage)
        require(
            "baseline_sha256" not in base and base["instance"] != doc["instance"],
            "Для B нужны замер A этого этапа и перезапуск с новой конфигурацией.",
        )
        require(
            base.get("previous_sha256") == doc.get("previous_sha256"),
            "У замеров A и B разные исходные протоколы.",
        )
        changed = {k for k in doc["config"] if doc["config"][k] != base["config"][k]}
        require(changed == {field}, f"В паре A/B меняется только {field}.")
        doc["baseline_sha256"] = digest(base)
    return current, doc, prev, base


def finish(args, doc, summary):
    require(
        all(
            args.out.resolve() != p.resolve()
            for p in (args.compare, getattr(args, "previous", None))
            if p
        ),
        "Для результата нужен отдельный файл.",
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=args.out.parent, encoding="utf-8", delete=False
    ) as f:
        name = f.name
        try:
            json.dump(doc, f, indent=2, ensure_ascii=False)
            f.write("\n")
        except BaseException:
            os.unlink(name)
            raise
    try:
        os.replace(name, args.out)
    finally:
        Path(name).unlink(missing_ok=True)
    print(summary)
    if args.compare:
        print(
            "Критерий B выполнен."
            if doc["accepted"]
            else "Критерий B не выполнен. Измерения сохранены."
        )
    print(args.out)
    if args.compare and not doc["accepted"]:
        sys.exit(1)


def run(fn):
    try:
        fn()
    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        sys.exit(f"Проверка прервана: {exc}")
