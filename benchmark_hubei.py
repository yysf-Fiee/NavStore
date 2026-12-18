"""Run reproducible NavStore checks on a private copy of an imported OSM database."""

import argparse
import base64
from collections import Counter
import hashlib
import json
import math
import platform
import shutil
import sqlite3
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CAMPUS = [114.35, 30.528, 114.373, 30.547]
WUHAN = [114.285, 30.492, 114.438, 30.621]
YICHANG = [111.25, 30.66, 111.4, 30.76]


class Client:
    def __init__(self, server):
        self.origin = server.origin
        self.token = server.token

    def request(self, path, body=None, *, method=None, expected=200, raw=False):
        payload = None if body is None else json.dumps(body).encode()
        req = Request(self.origin + path, data=payload, method=method,
                      headers={"Content-Type": "application/json", "X-NavStore-Token": self.token})
        try:
            response = urlopen(req, timeout=180)
        except HTTPError as error:
            response = error
        with response:
            data = response.read()
            assert response.status == expected, (path, response.status, data[:500])
        return data if raw else json.loads(data)


def fingerprint(items):
    serial = json.dumps(items, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serial.encode()).hexdigest()


def trial(fn, repeats, verify):
    samples = []
    sample = None
    for i in range(repeats):
        start = time.perf_counter()
        result = fn(i)
        elapsed = (time.perf_counter() - start) * 1000
        samples.append(round(elapsed, 3))
        if i == 0:
            sample = verify(result)
    return {"n": repeats, "first_ms": samples[0], "p50_ms": round(statistics.median(samples), 3),
            "p95_ms": sorted(samples)[math.ceil(.95 * repeats) - 1],
            "samples_ms": samples, "verified": sample}


def wait_ready(client, pack_id):
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        pack = next(item for item in client.request("/api/offline/status")["packs"] if item["id"] == pack_id)
        if pack["state"] == "ready":
            return pack
        assert pack["state"] != "failed", pack
        time.sleep(.03)
    raise RuntimeError("离线任务超时。")


def run(client, secondary, size, suite, repeats, road_bbox, expect_full_archive_limit):
    result = {}
    catalog = client.request("/api/catalog")
    province = catalog["city"]["bounds"]

    def measure(name, fn, n=None, *, verify=lambda value: value):
        result[name] = trial(fn, n or repeats, verify)
        print(name, result[name]["p50_ms"], result[name]["p95_ms"], flush=True)

    def browse(path):
        data = client.request(path)
        return [len(data["rows"]), data["total"]]

    def spatial(box, table="pois", **filters):
        data = client.request("/api/spatial", {"table": table, "bbox": box, **filters})
        return {"count": len(data["rows"]), "truncated": data["truncated"],
                "ids": fingerprint([item["id"] for item in data["rows"]])}

    def basemap(box):
        return client.request("/api/osm/map", {"bbox": box})["features"]

    def verify_basemap(features):
        return {"layers": Counter(item["kind"] for item in features), "sha256": fingerprint(features)}

    def spatial_types():
        measure("spatial_campus_nodes", lambda _: spatial(CAMPUS, "nodes"))
        measure("spatial_province_nodes", lambda _: spatial(province, "nodes"))
        measure("spatial_province_edges", lambda _: spatial(province, "edges"))
        measure("spatial_province_library", lambda _: spatial(province, category="library"))

    if suite == "spatial":
        spatial_types()
        return {"database_bytes": size, "dataset": catalog["city"], "counts": catalog["counts"], "measurements": result}

    measure("catalog", lambda _: client.request("/api/catalog")["counts"])
    measure("roads_page1", lambda _: browse("/api/tables/roads"))
    measure("nodes_deep_page", lambda _: browse("/api/tables/nodes?page=10000"))
    measure("poi_substring", lambda _: browse("/api/tables/pois?q=" + urlencode({"q": "图书馆"})[2:]))
    measure("poi_categories", lambda _: len(client.request("/api/pois/categories")["categories"]))
    measure("sql_lookup", lambda _: len(client.request("/api/sql", {"sql": "SELECT name FROM pois ORDER BY id LIMIT 15"})["rows"]))
    measure("sql_plan", lambda _: len(client.request("/api/plan", {"sql": "SELECT id FROM pois WHERE name='武汉大学图书馆'"})["rows"]))
    measure("sql_diagnose", lambda _: client.request("/api/optimizer/analyze", {"sql": "SELECT id,address FROM pois ORDER BY address LIMIT 15"})["execution"]["rows"])
    measure("spatial_campus_poi", lambda _: spatial(CAMPUS))
    measure("spatial_campus_edges", lambda _: spatial(CAMPUS, "edges"))
    measure("spatial_province_poi", lambda _: spatial(province))
    measure("spatial_province_keyword", lambda _: spatial(province, keyword="图书馆"))
    measure("spatial_yichang_poi", lambda _: spatial(YICHANG))
    spatial_types()
    for name, box in (("province", province), ("wuhan", WUHAN), ("campus", CAMPUS), ("yichang", YICHANG)):
        measure("map_" + name, lambda _: basemap(box), 5, verify=verify_basemap)
    if suite == "core":
        return {"database_bytes": size, "dataset": catalog["city"], "counts": catalog["counts"], "measurements": result}

    def mutate(i):
        ident = client.request("/api/tables/pois", {"name": f"BENCH-{i}", "category": "bench",
                                                    "lon": 114.362, "lat": 30.54})["id"]
        endpoint = f"/api/tables/pois/{ident}"
        assert client.request(endpoint)["name"] == f"BENCH-{i}"
        client.request(endpoint, {"name": "BENCH-updated"}, method="PATCH")
        client.request(endpoint, method="DELETE")
        return 4

    def exchange(i):
        raw = f"name,category,lon,lat\nIMPORT-{i},bench,114.362,30.54\n"
        data = {"filename": "test.csv", "content": base64.b64encode(raw.encode()).decode()}
        preview = client.request("/api/pois/import/preview", data)
        assert preview["accepted"] == 1
        assert client.request("/api/pois/import", {**data, "mapping": preview["mapping"], "token": preview["token"]})["count"] == 1
        return 1

    def saved(i):
        query = client.request("/api/spatial/queries", {"name": f"BENCH-{i}", "table": "pois", "bbox": CAMPUS, "viewport": WUHAN})
        assert any(item["id"] == query["id"] for item in client.request("/api/spatial/queries")["queries"])
        client.request(f"/api/spatial/queries/{query['id']}", method="DELETE")
        return 3

    def export(_):
        args = urlencode({"query": json.dumps({"bbox": province, "keyword": "图书馆", "format": "geojson"})})
        raw = client.request("/api/pois/export?" + args, raw=True)
        return {"count": len(json.loads(raw)["features"]), "bytes": len(raw)}

    measure("poi_crud_cycle", mutate, 7)
    def batch(i):
        operations = [{"table": "user_data", "action": "insert", "data": {"kind": "search", "label": f"BENCH-{i}-{j}"}}
                      for j in range(100)]
        return client.request("/api/transaction", operations)["count"]

    measure("transaction_100", batch, 5)
    measure("poi_preview_and_import", exchange, 7)
    measure("saved_query_cycle", saved, 7)
    measure("poi_export_geojson", export, 7)
    measure("monitor", lambda _: client.request("/api/stats")["page_size"])
    measure("maintenance_list", lambda _: client.request("/api/maintenance/status")["schema"])
    measure("planner_statistics", lambda _: client.request("/api/optimizer/refresh", {})["tables"], 3)
    sources = client.request("/api/offline/catalog")["sources"]
    local = {"source": sources[0]["id"], "bounds": CAMPUS, "minzoom": 14, "maxzoom": 15}
    measure("offline_estimate", lambda _: client.request("/api/offline/estimate", local)["tile_count"], 3)
    local_packs = []

    def install(i):
        task = client.request("/api/offline/packs", {**local, "name": f"BENCH-{i}"})
        pack = wait_ready(client, task["id"])
        local_packs.append(pack)
        return [pack["total"], pack["installed_bytes"]]

    measure("offline_generate_and_install", install, 3)
    pack = local_packs[0]
    local_id = pack["id"]
    import offline_tiles
    z, x, y = offline_tiles.tile_plan(CAMPUS, 14, 15)[0]
    tile_url = f"/api/offline/packs/{local_id}/tiles/{z}/{x}/{y}"
    measure("offline_tile_first_and_cached", lambda _: len(client.request(tile_url, raw=True)))
    measure("offline_mbtile_export", lambda _: len(client.request(f"/api/offline/packs/{local_id}/file", raw=True)))
    measure("offline_gzip_measure", lambda _: client.request("/api/stage3/tiles/measure", {"id": local_id})["compressed_bytes"], 3)
    def resumed(_):
        task = client.request("/api/offline/packs", {**local, "name": "PAUSE"})
        path = "/api/offline/packs/" + task["id"]
        assert client.request(path + "/pause", {})["state"] == "paused"
        client.request(path + "/resume", {})
        return wait_ready(client, task["id"])["done"]

    measure("offline_pause_resume", resumed, 1)
    if catalog["city"].get("region") == "hubei":
        def province_package(_):
            task = client.request("/api/offline/packs", {"source": sources[0]["id"], "bounds": province,
                                                          "minzoom": 6, "maxzoom": 7, "name": "湖北概览"})
            pack = wait_ready(client, task["id"])
            return [pack["total"], pack["installed_bytes"]]
        measure("offline_hubei_overview", province_package, 1)
    release = client.request("/api/offline/sources/wuhan-osm-luojiashan")
    bundled = {key: release[key] for key in ("bounds", "minzoom", "maxzoom")}

    def delta(i):
        task = client.request("/api/offline/packs", {**bundled, "source": release["id"], "version": release["initial_version"],
                                                      "name": f"DELTA-{i}"})
        wait_ready(client, task["id"])
        assert client.request("/api/stage3/check", {"id": task["id"]})["delta_available"]
        start = time.perf_counter()
        client.request("/api/stage3/apply", {"id": task["id"]})
        ready = wait_ready(client, task["id"])
        assert ready["installed_version"] == release["version"]
        log = client.request("/api/stage3/status")["updates"][0]
        detail = client.request("/api/stage3/delta-map/" + log["id"])
        assert len(detail["tile_changes"]) == 4
        return {"apply_and_poll_ms": round((time.perf_counter() - start) * 1000, 3), "bytes": detail["patch_bytes"]}

    measure("fixture_delta_workflow", delta, 3)
    password = "navstore-isolated-benchmark"
    measure("private_unlock", lambda _: client.request("/api/stage3/vault/unlock", {"password": password})["engine"], 3)
    secondary.request("/api/stage3/vault/unlock", {"password": password})
    measure("private_save", lambda i: bool(client.request("/api/stage3/vault/save", {"title": f"TEST-{i}", "value": "sample"})["id"]), 10)

    def sync(_):
        export = client.request("/api/stage3/sync/export", {"password": password})
        return secondary.request("/api/stage3/sync/import", {"password": password, "bundle": export["bundle"]})["applied"]

    measure("private_sync_file_cycle", sync, 5)
    measure("migration_hubei_copy", lambda _: client.request("/api/maintenance/migrate", {"name": "bench-source.sqlite"})["schema"], 1)
    if expect_full_archive_limit:
        measure("full_road_archive_limit", lambda _: client.request("/api/stage3/roads/measure", {}, expected=400)["error"], 1)
    if road_bbox:
        def local_roads(_):
            info = client.request("/api/stage3/roads/measure", {"bbox": road_bbox})
            return {key: info[key] for key in ("nodes", "edges", "original_bytes", "compressed_bytes")}

        measure("bounded_road_archive", local_roads, 3)
        archive = client.request("/api/stage3/roads/archive?" + urlencode({"bbox": ",".join(map(str, road_bbox))}), raw=True)
        import road_compression
        restored = road_compression.restore_archive(archive)
        assert len(restored["edges"]) == result["bounded_road_archive"]["verified"]["edges"]
    return {"database_bytes": size, "dataset": catalog["city"], "counts": catalog["counts"], "measurements": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--code", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=15)
    parser.add_argument("--suite", choices=("all", "core", "spatial"), default="all")
    parser.add_argument("--road-bbox", type=float, nargs=4)
    parser.add_argument("--expect-full-archive-limit", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(args.code.resolve()))
    import app
    import offline
    from offline_sources import Sources
    args.scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.scratch, prefix="navbench-") as directory:
        root = Path(directory)
        path = root / args.db.name
        shutil.copy2(args.db, path)
        if args.suite == "all":
            inbox = root / "migrations" / "inbox"
            inbox.mkdir(parents=True)
            shutil.copy2(path, inbox / "bench-source.sqlite")
        catalog = Sources(osm_path=path, fixtures=False)
        with offline.Offline(root / "offline", catalog) as manager, offline.Offline(root / "peer", catalog) as peer:
            with app.NavServer(path, 0, packages=manager) as server, app.NavServer(path, 0, packages=peer) as other:
                for instance in (server, other):
                    threading.Thread(target=instance.serve_forever, daemon=True).start()
                try:
                    result = run(Client(server), Client(other), path.stat().st_size, args.suite, args.repeats,
                                 args.road_bbox, args.expect_full_archive_limit)
                finally:
                    for instance in (server, other):
                        instance.shutdown()
    result.update(python=platform.python_version(), sqlite=sqlite3.sqlite_version, system=platform.platform(), suite=args.suite)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
