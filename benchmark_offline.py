"""Measure downloads and cache reads against real, locally generated tile bytes."""

import argparse
import html
import json
import math
import platform
import statistics
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

from offline import Offline
from offline_sources import PRESETS, Sources
from offline_tiles import tile_plan
from storage import ROOT


def clock():
    return time.perf_counter_ns()


def ms(start):
    return (clock() - start) / 1_000_000


def summary(series):
    ordered = sorted(series)
    return {"n": len(series), "p50_ms": statistics.median(series),
            "p95_ms": ordered[math.ceil(len(series) * .95)-1], "samples_ms": series}


def until_ready(service, pack):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        status = next(item for item in service.status()["packs"] if item["id"] == pack)
        if status["state"] == "ready":
            return status
        if status["state"] == "failed":
            raise RuntimeError(status["error"])
        time.sleep(.01)
    raise TimeoutError("离线包下载超时。")


def options(kind, place):
    return {**PRESETS[place], "source": "wuhan-" + kind, "version": "2.0"}


def download_trial(service, kind, place):
    params = options(kind, place)
    start = clock()
    pack = service.create(params)["id"]
    result = until_ready(service, pack)
    wall = ms(start)
    return pack, {
        "region": params["name"], "format": kind, "tiles": result["done"], "duration_ms": wall,
        "tiles_per_second": result["done"] * 1000 / wall,
        "source_kib_per_second": result["received"] * 1000 / wall / 1024,
        "payload_bytes": result["received"], "mbtiles_bytes": result["installed_bytes"],
    }


def read_series(service, pack, addresses, tier):
    delays = []
    for address in addresses:
        start = clock()
        data, _, actual = service.tile(pack, *address)
        delays.append(ms(start))
        if actual != tier or not data:
            raise RuntimeError(f"预期 {tier}，实际 {actual}。")
    return summary(delays)


def neighborhood_test(service, pack, addresses, use_prefetch):
    with service.lock:
        service.cache.clear()
    before = service.status()["cache"]
    tile_set, centers = set(addresses), []
    for z, x, y in addresses:
        if all((z, x+i, y+j) in tile_set for j in (-1,0,1) for i in (-1,0,1)) and all(
            max(abs(x-a), abs(y-b)) > 2 for _, a, b in centers
        ):
            centers.append((z,x,y))
        if len(centers) == 8:
            break
    delays, warmup = [], []
    for z,x,y in centers:
        start = clock()
        service.tile(pack,z,x,y)
        delays.append(ms(start))
        if use_prefetch:
            start = clock()
            service.prefetch(pack,z,x,y)
            service.prefetched.result(timeout=10)
            warmup.append(ms(start))
        for i,j in ((1,0), (0,1), (-1,0), (0,-1)):
            start = clock()
            service.tile(pack,z,x+i,y+j)
            delays.append(ms(start))
    after = service.status()["cache"]
    total = after["requests"]-before["requests"]
    hits = sum(after[tier]-before[tier] for tier in ("memory", "disk"))
    return {"requests": total, "hits": hits, "hit_rate": hits/total,
            "latency": summary(delays), "prefetch_cost": summary(warmup) if warmup else None,
            "prefetched": after["prefetched"]-before["prefetched"]}


class StopAfterTiles(Sources):
    def __init__(self, limit=None):
        super().__init__()
        self.limit = limit
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def fetch(self, source, z, x, y):
        self.calls += 1
        if self.limit is not None and self.calls == self.limit + 1:
            self.started.set()
            if not self.release.wait(5):
                raise OSError("基准等待暂停超时。")
        return super().fetch(source,z,x,y)


def recovery_trial(path):
    source = StopAfterTiles(12)
    with Offline(path, source) as service:
        pack = service.create(options("png", 0))["id"]
        if not source.started.wait(5):
            raise RuntimeError("没有到达暂停检查点。")
        saved = service.pause(pack)
        source.release.set()
    source = StopAfterTiles()
    with Offline(path, source) as service:
        start = clock()
        resumed = service.resume(pack)
        final = until_ready(service, pack)
        duration = ms(start)
        if resumed["done"] != saved["done"] or final["total"] != source.calls + saved["done"]:
            raise RuntimeError("续传进度与获取记录不一致。")
    return {"before_restart": saved["done"], "total": final["total"],
            "remaining_fetches": source.calls, "resumed_ms": duration}


def run(path):
    result = {"downloads": [], "reads": {}, "prefetch": {}}
    directory = path / "packages"
    pack_ids = {}
    high = PRESETS[1]["maxzoom"]
    addresses = tile_plan(PRESETS[1]["bounds"], high, high)
    sample = addresses[::max(1, len(addresses)//72)][:72]
    with Offline(directory) as service:
        for kind in ("png", "pbf"):
            for area in (0, 1):
                pack, record = download_trial(service, kind, area)
                result["downloads"].append(record)
                if area == 1:
                    pack_ids[kind] = pack
                print(f"{kind.upper()} · {record['tiles']} tiles · {record['duration_ms']:.1f} ms", flush=True)
        for kind, pack in pack_ids.items():
            result["reads"][kind] = {"cold": read_series(service, pack, sample, "mbtiles")}
    with Offline(directory) as service:
        for kind, pack in pack_ids.items():
            result["reads"][kind]["disk"] = read_series(service, pack, sample, "disk")
            result["reads"][kind]["memory"] = read_series(service, pack, sample, "memory")
        png = pack_ids["png"]
        result["prefetch"]["disabled"] = neighborhood_test(service, png, addresses, False)
        result["prefetch"]["enabled"] = neighborhood_test(service, png, addresses, True)
    result["resume"] = recovery_trial(path / "resume")
    return result


def table(titles, rows):
    head = "".join(f"<th scope='col'>{html.escape(str(title))}</th>" for title in titles)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(value))}</td>" for value in row) + "</tr>" for row in rows)
    return f"<div class='scroll'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render(data):
    downloads = [(item["region"], item["format"].upper(), item["tiles"], f"{item['duration_ms']/1000:.3f}",
                  f"{item['tiles_per_second']:.1f}", f"{item['source_kib_per_second']:.1f}",
                  f"{item['mbtiles_bytes']/1024:.1f}") for item in data["downloads"]]
    levels = {"cold": "冷读 MBTiles 并填充", "disk": "重启后磁盘 LRU", "memory": "热读内存 LRU"}
    reads = [(kind.upper(), levels[key], series["n"], f"{series['p50_ms']:.3f}", f"{series['p95_ms']:.3f}")
             for kind, entry in data["reads"].items() for key, series in entry.items()]
    prefetch = []
    chart = []
    for key, title in (("disabled","关闭预加载"), ("enabled","启用预加载")):
        p = data["prefetch"][key]
        rate = p["hit_rate"]*100
        chart.append(f"<div class='bar'><b>{title}</b><div class='track'><span style='width:{rate:.2f}%'></span></div><strong>{rate:.1f}%</strong></div>")
        prefetch.append((title, p["requests"], p["hits"], f"{rate:.1f}%", p["prefetched"],
                         f"{p['latency']['p50_ms']:.3f}", f"{p['latency']['p95_ms']:.3f}",
                         f"{p['prefetch_cost']['p50_ms']:.3f}" if p["prefetch_cost"] else "—"))
    restart, env = data["resume"], data["environment"]
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>NavStore · 离线包性能测试报告</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f1f6f1;color:#1f3630;font:15px/1.65 "Microsoft YaHei","Segoe UI",sans-serif}}
main{{max-width:995px;margin:auto;padding:25px 16px 42px}} header{{background:#1b3b34;color:#f4fff7;padding:22px 25px;border-radius:14px}}
h1,h2,p{{margin:0}} h1{{font-size:clamp(24px,5vw,34px)}} h2{{margin-bottom:8px;font-size:20px}}
header p{{color:#c4e2cf}} section{{margin-top:14px;background:white;padding:14px 17px;border:1px solid #dbe7dd;border-radius:11px}}
.scroll{{overflow:auto}} table{{border-collapse:collapse;width:100%;text-align:left;font-size:13px}} th,td{{white-space:nowrap;border-bottom:1px solid #e1ebe3;padding:7px 9px}} th{{background:#edf5ef}}
.note{{margin-top:8px;color:#4b655a}} .bar{{display:grid;grid-template-columns:auto 1fr 58px;gap:10px;align-items:center;margin:7px 0}}
.track{{height:10px;background:#e9f2e9;border-radius:7px}} .track span{{background:#307e5b;height:100%;display:block;border-radius:7px}}
pre{{margin:9px 0;padding:9px;background:#edf5ef;overflow:auto}} a{{color:#205b44}}
@media print{{body{{background:#fff}}main{{padding:0}}section{{break-inside:avoid}}}}
</style></head>
<body><main><header><p>NavStore · 阶段二验收</p><h1>离线包性能测试报告</h1>
<p>{html.escape(env['time'])} · Python {env['python']} · SQLite {env['sqlite']}</p></header>
<section><h2>下载速度</h2>{table(("区域","格式","瓦片数","完成耗时 秒","瓦片/秒","载荷 KiB/秒","文件 KiB"), downloads)}
<p class="note">内置瓦片源使用武汉真实 OSM POI，运行时生成并写入 PNG 或 gzip PBF。从创建任务到发布完整文件计时，含瓦片生成、两次 SQLite 持久化写入与轮询检测。数据反映本机路径吞吐，公网下载速度取决于实际瓦片源和网络。</p></section>
<section><h2>瓦片加载时间</h2>{table(("格式","读取路径","样本","P50 ms","P95 ms"), reads)}
<p class="note">相同区域和瓦片顺序。冷读包含读取原包和填充两级缓存，磁盘读在服务重启后测量且更新 LRU，内存读紧接磁盘轮次。计时覆盖服务内读取，浏览器解码和绘制有独立耗时。</p></section>
<section><h2>相邻瓦片预加载</h2>{''.join(chart)}{table(("模式","请求","命中","命中率","预加载","读取 P50 ms","读取 P95 ms","预加载等待 P50 ms"), prefetch)}
<p class="note">同一组城市瓦片，访问分离的中心及其四个相邻位置。预加载模式在中心读完后等待异步任务填充八邻域再读取。后台预加载不计入请求命中率，等待成本另列。</p></section>
<section><h2>重启续传</h2><p>首轮提交 {restart['before_restart']} 张后暂停并退出。重新打开目录继续下载，只获取剩余 {restart['remaining_fetches']} 张，最后共发布 {restart['total']} 张瓦片。续传用时 {restart['resumed_ms']:.1f} ms。</p></section>
<section><h2>环境与复现</h2><p>{html.escape(env['platform'])}。全部测试在独立临时目录运行，使用默认 8 MiB 内存和 48 MiB 磁盘缓存容量。</p>
<pre>py -3.11 benchmark_offline.py</pre><p><a href="offline-benchmark-results.json">下载与读取的实测记录</a></p>
<p class="note">© OpenStreetMap contributors · <a href="https://www.openstreetmap.org/copyright">开放数据库许可</a></p></section>
</main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "docs")
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out_dir, prefix="offline-bench-") as directory:
        data = run(Path(directory))
    import sqlite3

    data["environment"] = {"time": datetime.now().astimezone().isoformat(timespec="seconds"),
                           "platform": platform.platform(), "python": platform.python_version(),
                           "sqlite": sqlite3.sqlite_version}
    result = args.out_dir / "offline-benchmark-results.json"
    result.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = args.out_dir / "offline-performance.html"
    report.write_text(render(data), encoding="utf-8")
    print(report, flush=True)


if __name__ == "__main__":
    main()
