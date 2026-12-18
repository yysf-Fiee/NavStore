"""Measure indexed NavStore queries against a real, non-sparse SQLite file over 1 GiB."""

import argparse
import json
import math
import platform
import sqlite3
import statistics
import struct
import tempfile
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

import query_optimizer
import storage

POIS = 240_000
TILES = 22_000
REPEATS = 40
ONE_GIB = 1024 ** 3


def sample_png():
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    # Uncompressed RGB samples represent large tiles without an external image dependency.
    stripe = bytes(range(256)) + bytes(range(164))
    pixels = b"".join(b"\0" + stripe for _ in range(140))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 140, 140, 8, 2, 0, 0, 0)) + (
        chunk(b"IDAT", zlib.compress(pixels, level=0)) + chunk(b"IEND", b""))


def seed(path):
    start = time.perf_counter()
    storage.initialize(path)
    png = sample_png()
    with storage.connection(path) as db:
        db.execute("PRAGMA synchronous = NORMAL")
        with storage.transaction(db):
            db.executemany(
                "INSERT INTO pois (name, category, lon, lat) VALUES (?, ?, ?, ?)",
                ((f"POI-{i:07d}", ["零售", "档案", "校园服务"][i % 3],
                  113.6 + (i % 600) / 600, 29.8 + (i // 600) / 400) for i in range(POIS)))
        for start_id in range(0, TILES, 500):
            with storage.transaction(db):
                db.executemany("INSERT INTO tiles (layer,z,x,y,format,tile_data) VALUES ('city',14,?,?,'png',?)",
                               ((i % 512, i // 512, png) for i in range(start_id, min(TILES, start_id + 500))))
        query_optimizer.refresh(db)
    return time.perf_counter() - start, len(png)


def measure(fn, repeats=REPEATS):
    samples = []
    result_count = None
    for i in range(repeats):
        start = time.perf_counter()
        count = fn(i)
        samples.append((time.perf_counter() - start) * 1000)
        if result_count is None:
            result_count = count
        if not count:
            raise AssertionError("benchmark query returned no rows")
    ordered = sorted(samples)
    return {"samples": repeats, "first_ms": round(samples[0], 3), "p50_ms": round(statistics.median(samples), 3),
            "p95_ms": round(ordered[math.ceil(.95 * repeats) - 1], 3),
            "max_ms": round(ordered[-1], 3), "first_result_rows": result_count}


def benchmark(path):
    seconds, png_size = seed(path)
    size = path.stat().st_size
    if size <= ONE_GIB:
        raise AssertionError(f"Database must exceed 1 GiB, actual bytes: {size}")
    measurements = {}
    with storage.connection(path, readonly=True) as db:
        tile_sql = "SELECT tile_data FROM tiles WHERE layer='city' AND z=14 AND x=? AND y=?"
        poi_sql = "SELECT id, name FROM pois WHERE name=?"
        jump_sql = "SELECT id, name FROM pois WHERE id > ? ORDER BY id LIMIT 15"
        for label, statement, params in (
            ("tile_xyz", tile_sql, lambda i: (i * 431 % 512, i * 431 // 512)),
            ("poi_exact", poi_sql, lambda i: (f"POI-{i * 4001:07d}",)),
            ("poi_keyset", jump_sql, lambda i: (i * 4001,)),
        ):
            measured = measure(lambda i: len(db.execute(statement, params(i)).fetchall()))
            measured["plan"] = [row[-1] for row in db.execute("EXPLAIN QUERY PLAN " + statement, params(0))]
            measurements[label] = measured
        box = [113.8, 30.0, 113.82, 30.015]
        measurements["rtree_bbox"] = measure(lambda _: len(storage.spatial(db, "pois", box)["rows"]))
        measurements["browse_first_page"] = measure(lambda _: len(storage.browse(db, "tiles", 1, 15, "")["rows"]))
        measurements["catalog"] = measure(lambda _: len(storage.catalog_counts(db)))
        rtree_rows = storage.spatial(db, "pois", box)["rows"]
        params = (box[0], box[2], box[1], box[3])
        scan = storage.point_query("pois", False)
        assert {r["id"] for r in rtree_rows} == {r["id"] for r in db.execute(scan, params)}
        measurements["bbox_full_scan_control"] = measure(lambda _: len(db.execute(scan, params).fetchall()), 10)

    tested = [data for name, data in measurements.items() if name != "bbox_full_scan_control"]
    return {"created_utc": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(),
            "sqlite": sqlite3.sqlite_version, "database_bytes": size, "seed_seconds": round(seconds, 2),
            "poi_rows": POIS, "tile_rows": TILES, "tile_png_bytes": png_size,
            "all_indexed_samples_under_1s": all(data["max_ms"] < 1000 for data in tested), "measurements": measurements}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scratch", type=Path, default=storage.ROOT / "data")
    parser.add_argument("--report", type=Path, default=storage.ROOT / "docs" / "final-benchmark-results.json")
    args = parser.parse_args()
    args.scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nav-large-", dir=args.scratch) as directory:
        result = benchmark(Path(directory) / "city-large.sqlite")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["all_indexed_samples_under_1s"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
