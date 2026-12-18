"""Reproduce stage-three patch and compression measurements against disposable data."""

import argparse
import html
import json
import platform
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import incremental
import offline_tiles as tiles
import private_data
import road_compression as roads
from benchmark_offline import table, until_ready
from offline import Offline
from offline_sources import PRESETS
from storage import ROOT


def milliseconds(start):
    return (time.perf_counter() - start) * 1000


def compare(service, source, region):
    options = {**PRESETS[region], "source": "wuhan-" + source}
    base = service.create({**options, "version": "2.0"})["id"]
    until_ready(service, base)
    start = time.perf_counter()
    service.check_update(base, delta=True, install=True)
    until_ready(service, base)
    elapsed = milliseconds(start)
    result = next(item["result"] for item in service.updates() if item["pack"] == base)
    print(f"{source.upper()} · {result['changes']}/{result['tile_count']} · {result['patch_bytes']} bytes", flush=True)
    start = time.perf_counter()
    full = service.create({**options, "version": "3.0"})["id"]
    full_status = until_ready(service, full)
    full_ms = milliseconds(start)
    with (
        service.installed_file(base) as a, service.installed_file(full) as b,
        closing(tiles.connect(a, True)) as left, closing(tiles.connect(b, True)) as right,
    ):
        assert incremental.fingerprint(incremental.index(left)) == incremental.fingerprint(incremental.index(right))
        assert tiles.metadata(left)["version"] == tiles.metadata(right)["version"] == "3.0"
        assert full_status["received"] == result["full_payload_bytes"]
        gzip_size = roads.tile_archive(b, buffer=False)
        zstd_size = roads.tile_archive(b, codec="zstd", buffer=False) if shutil.which("zstd") else None
    service.delete(base)
    service.delete(full)
    return {**result, "format": source, "region": options["name"], "full_ms": full_ms, "delta_wall_ms": elapsed,
            "full_gzip_bytes": gzip_size, "full_zstd_bytes": zstd_size}


def road_survey():
    """Fixed synthetic route lines with 16 vertices and shared endpoints."""
    edges, nodes = [], []
    for i in range(2049):
        x, y = (i % 128) * .00035, (i // 128) * .00031
        nodes.append({"id": i + 1, "lon": 114.35 + x, "lat": 30.54 + y})
    for i, (a, b) in enumerate(zip(nodes, nodes[1:]), 1):
        points = [[a["lon"] + (b["lon"] - a["lon"]) * j/15,
                   a["lat"] + (b["lat"] - a["lat"]) * j/15] for j in range(16)]
        edges.append({"id": i, "road_id": 1+(i-1)//32, "from_node_id": i, "to_node_id": i+1, "geometry": points})
    return {"nodes": nodes, "edges": edges, "roads": [{"id": i, "name": f"测线 {i}"} for i in range(1, 65)]}


def road_measure():
    snapshot = road_survey()
    start = time.perf_counter()
    archive, stats = roads.make_archive(snapshot)
    encode_ms = milliseconds(start)
    start = time.perf_counter()
    restored = roads.restore_archive(archive)
    decode_ms = milliseconds(start)
    max_error = max(abs(x-y) for before, after in zip(snapshot["edges"], restored["edges"])
                    for a, b in zip(before["geometry"], after["geometry"]) for x,y in zip(a,b))
    assert max_error <= 0.00000005001
    return {**stats, "encode_ms": encode_ms, "decode_ms": decode_ms, "max_degrees_error": max_error}


def validation(path):
    a, b = private_data.Vault(path / "a"), private_data.Vault(path / "b")
    pwd = "benchmark-private-password"
    engine = a.unlock(pwd)["engine"]
    b.unlock(pwd)
    marker = "benchmark-sensitive-marker"
    a.write({"title": marker, "value": marker})
    sync = "benchmark-sync-password"
    incoming = a.export(sync)["bundle"]
    accepted = b.import_bundle(sync, incoming)
    assert accepted["applied"] == 1
    assert b.state()["entries"][0]["value"] == marker
    assert marker.encode() not in a._path(engine).read_bytes()
    assert b.import_bundle(sync, incoming)["replayed"]
    return {"vault_engine": engine, "cipher_version": a.summary()["cipher_version"],
            "sync_devices": 2, "sync_applied": accepted["applied"], "replay_rejected": True}


def kib(value):
    return f"{value / 1024:.2f}" if value is not None else "—"


def render(data):
    patch_rows = []
    bars = []
    archive_rows = []
    for row in data["updates"]:
        saved = 100 * (1 - row["patch_bytes"] / row["full_payload_bytes"])
        patch_rows.append((row["region"], row["format"].upper(), f"{row['changes']}/{row['tile_count']}",
                           kib(row["patch_bytes"]), kib(row["full_payload_bytes"]), f"{saved:.1f}%",
                           f"{row['apply_ms']:.1f}", f"{row['delta_wall_ms']:.1f}", f"{row['full_ms']:.1f}"))
        bars.append(f"<div class='bar'><span>{html.escape(row['region'])} · {row['format'].upper()}</span>"
                    f"<div class='track'><b style='width:{100-saved:.2f}%'></b></div><strong>{100-saved:.1f}%</strong></div>")
        archive_rows.append((row["region"], row["format"].upper(), kib(row["before_bytes"]),
                             kib(row["after_bytes"]), kib(row["full_gzip_bytes"]), kib(row["full_zstd_bytes"])))
    road = data["road"]
    checks = data["checks"]
    env = data["environment"]
    engine = "SQLCipher " + checks["cipher_version"] if checks["cipher_version"] else "SQLite + AES-256-GCM 字段加密"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>NavStore · 增量更新效果评估报告</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#F6F8F7;color:#1A2B26;font:15px/1.6 "Microsoft YaHei",sans-serif}}
main{{max-width:1080px;margin:auto;padding:24px 16px 40px}}header{{background:#15342D;color:white;padding:20px 24px;border-radius:10px}}
header p{{color:#D4E2DC}}h1,h2,p{{margin:0}}h1{{font-size:clamp(24px,4vw,34px)}}h2{{font-size:19px;margin-bottom:8px}}
section{{margin-top:14px;background:white;padding:14px 16px;border:1px solid #E3E8E5;border-radius:10px}}
.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;font-size:13px;text-align:left;font-variant-numeric:tabular-nums}}
th,td{{padding:7px;border-bottom:1px solid #E3E8E5;white-space:nowrap}}th{{background:#F6F8F7}}
.note{{margin-top:8px;color:#5B6B64}}a{{color:#0E5F4C}}pre{{background:#F6F8F7;padding:8px;overflow:auto}}
.bar{{display:grid;grid-template-columns:minmax(145px,1fr) 2fr 60px;gap:8px;align-items:center;margin-top:7px}}
.track{{height:10px;border-radius:8px;background:#EAF3EF}}.track b{{display:block;height:100%;background:#0E5F4C;border-radius:8px;min-width:2px}}
@media print{{body{{background:white}}main{{padding:0}}section{{break-inside:avoid}}}}
</style></head><body><main>
<header><p>NavStore · 阶段三验收</p><h1>增量更新效果评估报告</h1><p>{env['time']} · Python {env['python']} · SQLite {env['sqlite']}</p></header>
<section><h2>差量传输与更新时间</h2>
{table(("区域","格式","变更/总瓦片","差量 KiB","全量载荷 KiB","节省","应用 ms","更新总用时 ms","全量用时 ms"), patch_rows)}
<p class="note">条形表示差量包占完整瓦片载荷的比例。背景轨道为 100%。</p>{''.join(bars)}
<p class="note">对每个区域和格式运行一次 2.0 → 3.0。本机发布者生成更新，计时含复制基准、差量包接收、校验、应用和发布。全量载荷按瓦片二进制求和，含实际 PNG 或 gzip PBF 压缩。全量用时含正常逐瓦片写入。所测为本机路径，网络时延不计在内。更新后与独立全量构建的瓦片摘要一致。</p></section>
<section><h2>磁盘文件与可逆瓦片压缩</h2>
{table(("区域","格式","原文件 KiB","更新后 KiB","全量 gzip KiB","全量 zstd KiB"), archive_rows)}
<p class="note">MBTiles 已保存编码后的瓦片并按 SQLite 页分配。磁盘文件大小、瓦片载荷与压缩文件大小是三个不同的指标。</p></section>
<section><h2>路网整数化与差分</h2>
{table(("路段","坐标点","原始 JSON KiB","普通 gzip KiB","差分 + gzip KiB","坐标 JSON KiB","坐标差分 KiB"),
[(road['edges'],road['vertices'],kib(road['original_bytes']),kib(road['ordinary_gzip_bytes']),kib(road['compressed_bytes']),
kib(road['coordinate_json_bytes']),kib(road['coordinate_delta_bytes']))])}
<p class="note">固定合成折线集，编码 {road['encode_ms']:.1f} ms，解码 {road['decode_ms']:.1f} ms。E7 整数化后最大单轴误差为 {road['max_degrees_error']:.3g}°。</p></section>
<section><h2>加密和设备同步</h2><p>实测加密模式为 {html.escape(engine)}。两个独立库以加密同步文件传输一条记录，接收端成功合并，重放未产生额外变更。库文件中未出现测试敏感文本。</p></section>
<section><h2>复现</h2><p>{html.escape(env['platform'])}。测试创建独立临时目录。</p><pre>py -3.11 benchmark_stage3.py</pre>
<p><a href="stage3-benchmark-results.json">实测原始记录</a></p><p class="note">瓦片样例数据 © OpenStreetMap contributors · <a href="https://www.openstreetmap.org/copyright">ODbL</a></p></section>
</main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "docs")
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out_dir, prefix="stage3-bench-") as name:
        path = Path(name)
        with Offline(path / "packages") as manager:
            updates = [compare(manager, kind, region) for kind in ("png", "pbf") for region in (0, 1)]
        data = {"updates": updates, "road": road_measure(), "checks": validation(path / "private"),
                "environment": {"time": datetime.now().astimezone().isoformat(timespec="seconds"),
                                "platform": platform.platform(), "python": platform.python_version(),
                                "sqlite": sqlite3.sqlite_version}}
    (args.out_dir / "stage3-benchmark-results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = args.out_dir / "stage3-evaluation.html"
    result.write_text(render(data), encoding="utf-8")
    print(result, flush=True)


if __name__ == "__main__":
    main()
