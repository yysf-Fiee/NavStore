"""Reproducible, isolated benchmark. Produces raw JSON and a self-contained report."""

import argparse
import html
import json
import math
import os
import platform
import random
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import storage

SEED = 7308
WINDOW_COUNT = 200


def elapsed(start):
    return (time.perf_counter_ns() - start) / 1_000_000


def summary(samples):
    ordered = sorted(samples)
    return {"n": len(ordered), "median_ms": statistics.median(ordered),
            "p95_ms": ordered[math.ceil(len(ordered) * .95) - 1], "samples_ms": samples}


def rows(count):
    rng = random.Random(SEED)
    return [(f"基准 POI {i}", "基准", rng.uniform(113.8, 115.0), rng.uniform(30.0, 31.1))
            for i in range(count)]


def windows():
    rng = random.Random(SEED + 1)
    for _ in range(WINDOW_COUNT):
        lon, lat = rng.uniform(113.81, 114.97), rng.uniform(30.01, 31.07)
        yield lon, lon + 0.02, lat, lat + 0.02


def timed(factory):
    start = time.perf_counter_ns()
    result = factory()
    return elapsed(start), result


def scenario(path, count, journal):
    storage.initialize(path, journal)
    dataset = rows(count)
    with storage.connection(path) as db:
        start = time.perf_counter_ns()
        with storage.transaction(db):
            db.executemany("INSERT INTO pois(name, category, lon, lat) VALUES (?, ?, ?, ?)", dataset)
        bulk_ms = elapsed(start)
        idx, scan = storage.point_query("pois"), storage.point_query("pois", indexed=False)
        params = list(windows())
        for box in params[:12]:
            db.execute(idx, box * 2).fetchall()
            db.execute(scan, box).fetchall()
        indexed_times, scan_times, counts = [], [], []
        for i, box in enumerate(params):
            calls = [(idx, box * 2), (scan, box)]
            order = [0, 1] if i % 2 == 0 else [1, 0]
            result = [None, None]
            for slot in order:
                sql, arguments = calls[slot]
                result[slot] = timed(lambda: db.execute(sql, arguments).fetchall())
            (index_ms, index_rows), (scan_ms, scan_rows) = result
            if sorted(row["id"] for row in index_rows) != sorted(row["id"] for row in scan_rows):
                raise RuntimeError("R*Tree 和扫描结果不一致。")
            indexed_times.append(index_ms)
            scan_times.append(scan_ms)
            counts.append(len(index_rows))
        plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + idx, params[0] * 2)]
        scan_plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + scan, params[0])]
        integrity = db.execute("PRAGMA quick_check").fetchone()[0]
        rtree = db.execute("SELECT rtreecheck('pois_rtree')").fetchone()[0]
        if (integrity, rtree) != ("ok", "ok"):
            raise RuntimeError("数据库完整性检查失败。")
    return {"rows": count, "bulk_ms": bulk_ms, "rows_per_second": count * 1000 / bulk_ms,
            "indexed": summary(indexed_times), "scan": summary(scan_times),
            "avg_matches": statistics.mean(counts), "plan": plan, "scan_plan": scan_plan,
            "matches_per_window": counts, "db_bytes": path.stat().st_size, "checks": [integrity, rtree]}


def transaction_scenario(path, journal, count, repeats):
    data = [{"name": name, "category": category, "lon": lon, "lat": lat}
            for name, category, lon, lat in rows(count)]
    operations = [{"table": "pois", "action": "insert", "data": row} for row in data]
    samples = {"single": [], "batch": [], "rollback": []}
    for repeat in range(repeats):
        for kind in (("single", "batch") if repeat % 2 == 0 else ("batch", "single")):
            file = path / f"tx-{repeat}-{kind}.sqlite"
            storage.initialize(file, journal)
            with storage.connection(file) as db:
                start = time.perf_counter_ns()
                if kind == "single":
                    for row in data:
                        with storage.transaction(db):
                            storage.write_row(db, "pois", "insert", data=row)
                else:
                    storage.apply_transaction(db, operations)
                samples[kind].append(elapsed(start))
                if db.execute("SELECT COUNT(*) FROM pois").fetchone()[0] != count:
                    raise RuntimeError("事务提交行数错误。")
                if kind == "batch":
                    failed = [*operations, {"table": "pois", "action": "insert", "data": {**data[-1], "category": ""}}]
                    start = time.perf_counter_ns()
                    try:
                        storage.apply_transaction(db, failed)
                    except storage.InputError:
                        samples["rollback"].append(elapsed(start))
                    else:
                        raise RuntimeError("预期失败的事务被提交。")
                    for table in ("pois", "pois_rtree"):
                        if db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] != count:
                            raise RuntimeError("事务回滚后仍有部分记录。")
    return {"rows_per_run": count, "repeats": repeats,
            **{name: summary(values) for name, values in samples.items()}}


def table(headers, records):
    headings = "".join(f"<th scope='col'>{html.escape(str(item))}</th>" for item in headers)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(item))}</td>" for item in record) + "</tr>"
                   for record in records)
    return f"<div class='table-scroll'><table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></div>"


def report(data):
    states = data["sizes"]
    tx = data["transactions"]
    speedups = [s["scan"]["median_ms"] / s["indexed"]["median_ms"] for s in states]
    tx_speedup = tx["single"]["median_ms"] / tx["batch"]["median_ms"]
    largest = states[-1]
    trace = html.escape("\n".join(largest["plan"] + ["", *largest["scan_plan"]]))
    head = ("POI 行数", "批量写入 ms", "行/秒", "主库 MiB", "平均命中",
            "R*Tree P50 / P95 ms", "全表扫描 P50 / P95 ms", "P50 倍数")
    rows_ = [(f"{s['rows']:,}", f"{s['bulk_ms']:.2f}", f"{s['rows_per_second']:,.0f}",
              f"{s['db_bytes']/2**20:.2f}", f"{s['avg_matches']:.1f}",
              f"{s['indexed']['median_ms']:.3f} / {s['indexed']['p95_ms']:.3f}",
              f"{s['scan']['median_ms']:.3f} / {s['scan']['p95_ms']:.3f}", f"{ratio:.1f}×")
             for s, ratio in zip(states, speedups)]
    max_p50 = max(s["scan"]["median_ms"] for s in states)
    bars = "".join(
        f"<div class='bar-group'><strong>{s['rows']:,} 行</strong>"
        + "".join(f"<div class='bar-row'><span>{name}</span><div class='track'><b class='{style}' style='width:{value/max_p50*100:.3f}%'></b></div><span>{value:.3f}</span></div>"
                  for name, style, value in (("R*Tree", "index", s["indexed"]["median_ms"]),
                                             ("全表扫描", "scan", s["scan"]["median_ms"])))
        + "</div>" for s in states
    )
    tx_rows = [(label, runs["n"], f"{runs['median_ms']:.3f}", f"{runs['p95_ms']:.3f}") for label, runs in
               [("每条单独提交", tx["single"]), ("整批事务提交", tx["batch"]), ("末条触发约束失败并回滚", tx["rollback"])]]
    env = data["environment"]
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>NavStore · SQLite 性能测试报告</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f2f6f2;color:#1f3630;font:15px/1.65 "Microsoft YaHei","Segoe UI",sans-serif}}
main{{max-width:1060px;margin:auto;padding:28px 20px 50px}} header{{background:#193b34;color:#f5fff9;border-radius:16px;padding:24px 27px}}
h1,h2,p{{margin:0}} h1{{font-size:clamp(22px,4vw,35px)}} h2{{font-size:21px;margin-bottom:12px}}
header p{{color:#c4e2cf}} section{{margin-top:16px;background:#fff;border:1px solid #dfe8e1;border-radius:12px;padding:17px 20px}}
.table-scroll{{overflow-x:auto}} table{{width:100%;border-collapse:collapse;text-align:left;font-size:13px}}
th,td{{border-bottom:1px solid #e1eae3;padding:8px 9px;white-space:nowrap}} th{{background:#edf5ee}}
.bars{{margin:13px 0 0}} .bar-group{{margin-bottom:12px}} .bar-row{{display:grid;grid-template-columns:75px 1fr 57px;gap:7px;align-items:center}}
.track{{height:11px;background:#eef3ef;border-radius:4px}} .track b{{display:block;min-width:2px;height:11px;border-radius:4px}}
.index{{background:#25805d}} .scan{{background:#718d80}} pre{{background:#eef5ef;padding:12px;overflow:auto;font-size:13px}}
.note{{color:#4d6860;margin-top:9px}} a{{color:#215b45}}
@media print{{body{{background:#fff}} main{{padding:0}} section,header{{break-inside:avoid}}}}
</style>
<main><header><p>NavStore · 阶段一验收</p><h1>SQLite 性能测试报告</h1><p>{html.escape(env['time'])} · Python {env['python']} · SQLite {env['sqlite']}</p></header>
<section><h2>实测摘要</h2><p>在 {largest['rows']:,} 条合成兴趣点中，R*Tree 范围查询的 P50 为 {largest['indexed']['median_ms']:.3f} ms，扫描为 {largest['scan']['median_ms']:.3f} ms，约 {speedups[-1]:.1f} 倍提速。两种方法在全部窗口返回了相同的 ID 集合。每批 {tx['rows_per_run']:,} 条的事务提交用时中位数约为逐条提交的 1/{tx_speedup:.1f}。</p></section>
<section><h2>批量插入与范围检索</h2>{table(head, rows_)}<div class="bars" aria-label="范围查询中位耗时对比，单位毫秒">{bars}</div>
<p class="note">每个规模使用 {WINDOW_COUNT} 个固定窗口，按查询耗时计算 P50 和 P95。批量写入每个规模测量一次，包含触发器索引维护和提交耗时。</p></section>
<section><h2>事务提交与回滚</h2>{table(("模式", "重复次数", "P50 ms", "P95 ms"), tx_rows)}
<p class="note">三种模式使用相同的应用写入逻辑。回滚模式在 {tx['rows_per_run']:,} 条有效操作之后加入一条违反 CHECK 的记录，并检查业务表和 R*Tree 的行数均恢复。P95 使用最近秩法，小样本时对应最慢一次。</p></section>
<section><h2>执行计划</h2><pre>{trace}</pre><p class="note">R*Tree 计划中的 VIRTUAL TABLE INDEX 表示使用了虚拟表范围约束，其后通过主键访问业务记录。扫描基线直接遍历 POI 表。</p></section>
<section><h2>环境与复现</h2><p>{html.escape(env['platform'])} · {html.escape(env['cpu'])} · {env['logical_cores']} 个逻辑处理器。日志 {env['journal'].upper()}，synchronous=FULL，SQLite 页缓存配置保持默认。</p>
<p class="note">记录为均匀分布的合成 POI。范围大小为 0.02° × 0.02°，预热 12 个窗口，交替执行索引和扫描以减小顺序影响。计时包括查询参数绑定、执行和完整读取，排除数据生成及 HTTP 开销。结果适用于本次 Windows 测试环境，移动端表现需在目标设备重新测量。</p>
<pre>py -3.11 benchmark.py</pre><p><a href="benchmark-results.json">原始测量数据与执行计划</a></p></section>
</main></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[10000, 50000, 100000])
    parser.add_argument("--tx-rows", type=int, default=600)
    parser.add_argument("--tx-repeats", type=int, default=5)
    parser.add_argument("--journal", choices=("delete", "wal"), default="delete")
    parser.add_argument("--out-dir", type=Path, default=storage.ROOT / "docs")
    args = parser.parse_args()
    if any(size <= 0 for size in args.sizes) or not 1 <= args.tx_rows <= 1999 or args.tx_repeats < 1:
        parser.error("数据规模和重复次数必须为正；--tx-rows 介于 1 和 1999。")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="benchmark-", dir=args.out_dir) as temp:
        path = Path(temp)
        sizes = []
        for size in sorted(set(args.sizes)):
            item = scenario(path / f"size-{size}.sqlite", size, args.journal)
            sizes.append(item)
            print(f"{size:>8,} POI · bulk {item['bulk_ms']:.1f} ms · "
                  f"R*Tree P50 {item['indexed']['median_ms']:.3f} ms · "
                  f"scan P50 {item['scan']['median_ms']:.3f} ms", flush=True)
        transactions = transaction_scenario(path, args.journal, args.tx_rows, args.tx_repeats)
    result = {
        "environment": {"time": datetime.now().astimezone().isoformat(timespec="seconds"),
                        "platform": platform.platform(), "cpu": platform.processor(),
                        "logical_cores": os.cpu_count(), "python": sys.version.split()[0],
                        "sqlite": sqlite3.sqlite_version, "journal": args.journal},
        "parameters": {"seed": SEED, "query_windows": WINDOW_COUNT, "window_degrees": [0.02, 0.02]},
        "sizes": sizes, "transactions": transactions,
    }
    (args.out_dir / "benchmark-results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.out_dir / "performance-report.html").write_text(report(result), encoding="utf-8")
    print(f"Report: {args.out_dir / 'performance-report.html'}", flush=True)


if __name__ == "__main__":
    main()
