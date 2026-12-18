"""MBTiles format, durable downloads, source updates and LRU acceptance checks."""

import gzip
import json
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import app
import offline
import offline_sources as sources
import offline_tiles as tiles
import storage
from http_transport import request
from offline_cache import TileCache


def selection(fmt="png", version="1.0"):
    return {**sources.PRESETS[0], "source": "wuhan-" + fmt, "version": version}


def wait_for(manager, pack, state):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        row = next(item for item in manager.status()["packs"] if item["id"] == pack)
        if row["state"] == state:
            return row
        if row["state"] == "failed":
            raise AssertionError(row["error"])
        time.sleep(.015)
    raise AssertionError(f"Expected {state}, got {row}")


class SpySources(sources.Sources):
    def __init__(self, gate_at=None, fail_at=None):
        super().__init__()
        self.gate_at, self.fail_at = gate_at, fail_at
        self.reached = threading.Event()
        self.release = threading.Event()
        self.calls = []

    def fetch(self, source, z, x, y):
        self.calls.append((source["version"], z, x, y))
        if len(self.calls) == self.gate_at:
            self.reached.set()
            if not self.release.wait(5):
                raise OSError("test source timed out")
        if len(self.calls) == self.fail_at:
            raise OSError("test source disconnected")
        return super().fetch(source, z, x, y)


class OfflineTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=storage.ROOT)
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def test_tile_coordinates_half_open_bounds_and_limits(self):
        self.assertEqual(tiles.slippy(11, 327, 791), (11, 327, 1256))
        self.assertEqual(tiles.tile_plan([-180, 0, 0, tiles.MAX_LAT], 1, 1), [(1, 0, 0)])
        self.assertEqual(tiles.tile_plan([0, -tiles.MAX_LAT, 180, 0], 1, 1), [(1, 1, 1)])
        for box in ([10, 0, -10, 5], [0, 0, 0, 1], [0, float("nan"), 1, 3]):
            with self.assertRaises(storage.InputError):
                tiles.tile_plan(box, 0, 1)
        with self.assertRaises(storage.InputError):
            tiles.tile_plan([-180, -80, 180, 80], 0, 16)

    def test_capacity_estimate_uses_bounded_samples_and_remote_history(self):
        source_catalog = SpySources()
        args = selection()
        with offline.Offline(self.directory, source_catalog) as manager:
            local = manager.estimate(args)
            self.assertEqual(local["basis"], "sampled")
            self.assertEqual(local["tile_count"], 39)
            self.assertEqual(local["sample_count"], len(source_catalog.calls))
            self.assertLessEqual(local["sample_count"], 12)
            self.assertGreater(local["payload_bytes"], 0)
            local_source = source_catalog.get(args["source"], args["version"])
            with patch.object(source_catalog, "get", return_value={**local_source, "provider": "http"}):
                with patch.object(source_catalog, "fetch", side_effect=AssertionError("估算不应请求远程瓦片")):
                    self.assertIsNone(manager.estimate(args)["payload_bytes"])
            pack = manager.create(args)
            installed = wait_for(manager, pack["id"], "ready")
            with patch.object(source_catalog, "get", return_value={**local_source, "provider": "http"}):
                with patch.object(source_catalog, "fetch", side_effect=AssertionError("估算不应请求远程瓦片")):
                    from_installed = manager.estimate(args)
                    self.assertEqual(from_installed["basis"], "history")
                    self.assertEqual(from_installed["payload_bytes"], installed["received"])

    def test_png_pbf_metadata_tms_and_real_payloads(self):
        for fmt in ("png", "pbf"):
            with self.subTest(fmt=fmt), offline.Offline(self.directory / fmt) as manager:
                args = selection(fmt, "2.0")
                job = manager.create(args)
                finished = wait_for(manager, job["id"], "ready")
                plan = tiles.tile_plan(args["bounds"], args["minzoom"], args["maxzoom"])
                self.assertEqual(finished["done"], len(plan))
                z, x, y = plan[-1]
                data, stored_fmt, tier = manager.tile(job["id"], z, x, y)
                self.assertEqual((stored_fmt, tier), (fmt, "mbtiles"))
                self.assertEqual(tiles.normalize_tile(data, fmt), data)
                with manager.installed_file(job["id"]) as path, closing(tiles.connect(path, True)) as db:
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertEqual(set(db.execute("SELECT zoom_level,tile_column,tile_row FROM tiles")),
                                     {tiles.slippy(*address) for address in plan})
                    metadata = tiles.metadata(db)
                    self.assertEqual((metadata["format"], metadata["version"], metadata["navstore_complete"]),
                                     (fmt, "2.0", "1"))
                    if fmt == "pbf":
                        layer = json.loads(metadata["json"])["vector_layers"][0]
                        self.assertEqual(layer["minzoom"], 13)
                        self.assertEqual(layer["maxzoom"], 16)
                        self.assertIn("release", layer["fields"])
                        self.assertEqual(gzip.decompress(data)[:1], b"\x1a")
                    else:
                        self.assertTrue(data.startswith(tiles.PNG_SIGNATURE))
        with self.assertRaises(storage.InputError):
            tiles.normalize_tile(gzip.compress(b"invalid"), "pbf")

    def test_pause_persists_across_relaunch_and_skips_committed_tiles(self):
        spy = SpySources(gate_at=4)
        with offline.Offline(self.directory, spy) as manager:
            job = manager.create(selection())
            self.assertTrue(spy.reached.wait(4))
            paused = manager.pause(job["id"])
            self.assertEqual((paused["state"], paused["done"]), ("paused", 3))
            self.assertGreater(paused["partial_bytes"], 0)
            spy.release.set()
            with self.assertRaisesRegex(storage.InputError, "另一个 NavStore"):
                offline.Offline(self.directory)
        second = SpySources()
        with offline.Offline(self.directory, second) as manager:
            self.assertEqual(manager.status()["packs"][0]["done"], 3)
            manager.resume(job["id"])
            restored = wait_for(manager, job["id"], "ready")
            self.assertEqual(len(second.calls), restored["total"] - 3)
            self.assertTrue(set(spy.calls[:3]).isdisjoint(second.calls))

    def test_failed_download_continues_and_update_keeps_old_package_readable(self):
        spy = SpySources(fail_at=3)
        with offline.Offline(self.directory, spy) as manager:
            job = manager.create(selection())
            pack = job["id"]
            self.assertEqual(wait_for(manager, pack, "failed")["done"], 2)
            manager.resume(pack)
            wait_for(manager, pack, "ready")
            address = tiles.tile_plan(selection()["bounds"], 13, 13)[0]
            old = manager.tile(pack, *address)[0]
            self.assertEqual(manager.check_update(pack), {"available": True, "current": "1.0",
                                                          "latest": "3.0", "queued": False})
            spy.gate_at = len(spy.calls) + 1
            self.assertTrue(manager.check_update(pack, install=True)["queued"])
            self.assertTrue(spy.reached.wait(4))
            self.assertEqual(manager.tile(pack, *address)[0], old)
            spy.release.set()
            self.assertEqual(wait_for(manager, pack, "ready")["installed_version"], "3.0")
            new, _, tier = manager.tile(pack, *address)
            self.assertNotEqual(new, old)
            self.assertEqual(tier, "mbtiles")
            manager.delete(pack)
            self.assertEqual(manager.status()["packs"], [])
            self.assertFalse(any(path.exists() for path in manager.paths(pack)))
            self.assertEqual(manager.status()["cache"]["disk_bytes"], 0)

    def test_two_lru_tiers_eviction_reopen_and_hit_counts(self):
        path = self.directory / "cache.sqlite"
        with closing(TileCache(path, memory_limit=3, disk_limit=6)) as cache:
            for item in ("a", "b"):
                self.assertEqual(cache.load(item, lambda: b"123")[1], "mbtiles")
            self.assertEqual(cache.load("a", lambda: None)[1], "disk")
            self.assertEqual(cache.load("a", lambda: None)[1], "memory")
            self.assertEqual(cache.load("c", lambda: b"123")[1], "mbtiles")
            self.assertEqual(cache.load("b", lambda: None)[1], "missing")
            self.assertEqual(cache.stats()["disk_evictions"], 1)
            self.assertEqual(cache.stats()["memory_evictions"], 3)
            self.assertAlmostEqual(cache.stats()["hit_rate"], 2 / 6)
        with closing(TileCache(path, memory_limit=3, disk_limit=6)) as cache:
            self.assertEqual(cache.load("a", lambda: None)[1], "disk")
            self.assertEqual(cache.load("c", lambda: None)[1], "disk")

    def test_versioned_remote_manifest_opens_snapshot_and_forbidden_public_endpoint(self):
        config = self.directory / "sources.json"
        config.write_text('{"sources":[{"id":"my-city","manifest":"https://maps.example.org/manifest.json"}]}',
                          encoding="utf-8")
        manifest = {"name": "city", "version": "r1", "tiles": "https://maps.example.org/{version}/{z}/{x}/{y}.png",
                    "attribution": "city survey", "format": "png", "bounds": sources.CITY, "minzoom": 12, "maxzoom": 16}
        endpoint = sources.Sources(config)
        calls = []

        def response(url, limit):
            calls.append(url)
            if url.endswith("/manifest.json"):
                return json.dumps(manifest).encode()
            return sources.raster_tile(13, 6698, 3365, "1.0")

        with patch("offline_sources.fetch_bytes", side_effect=response):
            snapshot = endpoint.get("my-city")
            manifest["version"] = "r2"
            endpoint.fetch(snapshot, 13, 6698, 3365)
            self.assertTrue(calls[-1].endswith("/r1/13/6698/3365.png"))
            self.assertEqual(endpoint.get("my-city")["version"], "r2")
        with self.assertRaises(storage.InputError):
            sources.validate_url("https://tile.openstreetmap.org/1/0/0.png")

    def test_http_catalog_download_prefetch_cache_export_and_delete(self):
        db = self.directory / "demo.sqlite"
        storage.initialize(db)
        with offline.Offline(self.directory / "packs") as manager, app.NavServer(db, 0, packages=manager) as server:
            def send(path, method="GET", value=None, expected=200):
                headers = {"X-NavStore-Token": server.token, "Content-Type": "application/json"}
                body = b"" if value is None else json.dumps(value).encode("utf-8")
                status, headers, data = request(server, path, method, headers, body)
                self.assertEqual(status, expected, data)
                return dict(headers), data

            root = "/api/offline"
            self.assertIn(b"wuhan-pbf", send(root + "/catalog")[1])
            raw = send(root + "/packs", "POST", selection("pbf"))[1]
            pack_id = json.loads(raw)["id"]
            wait_for(manager, pack_id, "ready")
            base = f"{root}/packs/{pack_id}"
            z = 16
            addresses = tiles.tile_plan(selection()["bounds"], z, z)
            _, x, y = addresses[len(addresses) // 2]
            route = f"{base}/tiles/{z}/{x}/{y}"
            headers, pbf = send(route)
            self.assertEqual(headers["Content-Encoding"], "gzip")
            self.assertEqual(headers["X-NavStore-Cache"], "mbtiles")
            self.assertEqual(gzip.decompress(pbf)[0], 0x1a)
            self.assertEqual(send(route)[0]["X-NavStore-Cache"], "memory")
            send(base + "/prefetch", "POST", {"z": z, "x": x, "y": y})
            manager.prefetched.result(timeout=3)
            stats = json.loads(send(root + "/status")[1])
            self.assertEqual(stats["cache"]["requests"], 2)
            self.assertGreater(stats["cache"]["prefetched"], 0)
            exported, binary = send(base + "/file")
            self.assertTrue(exported["Content-Disposition"].endswith('.mbtiles"'))
            self.assertTrue(binary.startswith(b"SQLite format 3"))
            send(base, "DELETE")
            send(route, expected=404)


if __name__ == "__main__":
    unittest.main()
