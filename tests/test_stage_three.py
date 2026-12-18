"""Test patch integrity, round-trip compression, vault encryption and peer sync."""

import gzip
import hashlib
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import app
import demo_data
import incremental
import offline
import offline_sources as sources
import offline_tiles as tiles
import private_data
import road_compression
import storage
import vault_crypto
from http_transport import request
from test_stage_two import SpySources, wait_for

VAULT_A = "test-vault-a-2026"
VAULT_B = "test-vault-b-2026"
SYNC = "test-sync-secret-2026"


class StageThree(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=storage.ROOT)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_mbtile_increment_only_fetches_published_changes(self):
        for kind in ("png", "pbf"):
            with self.subTest(kind=kind), offline.Offline(self.root / kind, SpySources()) as manager:
                args = {**sources.PRESETS[0], "source": "wuhan-" + kind, "version": "2.0"}
                pack = manager.create(args)["id"]
                wait_for(manager, pack, "ready")
                manager.sources.calls.clear()
                self.assertTrue(manager.check_update(pack, delta=True)["delta_available"])
                manager.check_update(pack, install=True, delta=True)
                final = wait_for(manager, pack, "ready")
                self.assertEqual(final["installed_version"], "3.0")
                log = manager.updates()[0]
                self.assertEqual(log["phase"], "done")
                self.assertEqual(log["result"]["changes"], 4)
                self.assertEqual(len(manager.sources.calls), 4)
                self.assertLess(log["result"]["patch_bytes"], log["result"]["full_payload_bytes"])
                source = manager.sources.get(args["source"], "3.0")
                with manager.installed_file(pack) as path, closing(tiles.connect(path, True)) as db:
                    self.assertEqual(tiles.metadata(db)["version"], "3.0")
                    self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
                    plan = tiles.tile_plan(args["bounds"], args["minzoom"], args["maxzoom"])
                    for z, x, y in plan:
                        self.assertEqual(incremental.payload_at(db, tiles.slippy(z,x,y)),
                                         sources.Sources().fetch(source,z,x,y))

    def test_hubei_sources_do_not_require_luojiashan_fixtures(self):
        osm_path = self.root / "hubei-source.sqlite"
        storage.initialize(osm_path)
        with storage.connection(osm_path) as db:
            db.executemany(
                "INSERT OR REPLACE INTO app_meta(key,value) VALUES(?,?)",
                [
                    ("osm_bounds", json.dumps(sources.CITY)),
                    ("osm_snapshot", "test-snapshot"),
                    ("data_attribution", sources.ATTRIBUTION),
                    ("scenario", "Hubei desktop test"),
                    ("osm_region", "hubei"),
                ],
            )
            db.commit()
        missing_release = self.root / "no-bundled-releases"
        with patch.object(sources, "RELEASE_DIR", missing_release):
            catalog = sources.Sources(osm_path=osm_path, fixtures=False)
        self.assertIsNone(catalog.release)
        self.assertEqual([item["id"] for item in catalog.catalog()], ["hubei-osm-pbf"])
        self.assertEqual(catalog.get("hubei-osm-pbf")["version"], "test-snapshot")
        with self.assertRaises(storage.InputError):
            catalog.get(sources.LUOJIASHAN)

    def test_luojiashan_bundled_release_updates_without_fetching_full_tiles(self):
        osm_path = self.root / "release-source.sqlite"
        storage.initialize(osm_path)
        with storage.connection(osm_path) as db:
            db.executemany(
                "INSERT OR REPLACE INTO app_meta(key,value) VALUES(?,?)",
                [
                    ("osm_bounds", json.dumps(sources.CITY)),
                    ("osm_snapshot", "test-snapshot"),
                    ("data_attribution", sources.ATTRIBUTION),
                    ("scenario", "Test OSM source"),
                    ("osm_region", "wuhan"),
                ],
            )
            db.commit()
        catalog = sources.Sources(osm_path=osm_path, fixtures=False)
        source = catalog.get(sources.LUOJIASHAN)
        base, target = source["versions"]
        args = {**source["presets"][0], "source": source["id"], "version": base}
        directory = self.root / "luojiashan"
        with offline.Offline(directory, catalog) as manager:
            estimate = manager.estimate(args)
            self.assertEqual((estimate["tile_count"], estimate["basis"]), (39, "exact"))
            with self.assertRaises(storage.InputError):
                manager.create({**args, "minzoom": args["minzoom"] + 1})
            pack = manager.create(args)["id"]
            initial = wait_for(manager, pack, "ready")
            self.assertEqual(estimate["payload_bytes"], initial["received"])
            self.assertTrue(manager.check_update(pack, delta=True)["delta_available"])
            with patch.object(catalog, "fetch", side_effect=AssertionError("整包瓦片不应被请求")):
                manager.check_update(pack, install=True, delta=True)
                result = wait_for(manager, pack, "ready")
            self.assertEqual(result["installed_version"], target)
            self.assertFalse(manager.check_update(pack, delta=True)["available"])
            summary = manager.updates()[0]
            self.assertTrue(summary["has_map"])
            report = summary["result"]
            self.assertNotIn("tile_changes", report)
            self.assertEqual((report["changes"], report["tile_count"]), (4, 39))
            self.assertLess(report["patch_bytes"], report["full_payload_bytes"])
            with manager.installed_file(pack) as path, closing(tiles.connect(path, True)) as actual:
                with closing(tiles.connect(sources.RELEASE_DIR / (target + ".mbtiles"), True)) as expected:
                    self.assertEqual(incremental.index(actual), incremental.index(expected))
        with offline.Offline(directory, catalog) as restored:
            detail = restored.update_map(summary["id"])
            self.assertEqual((detail["base"], detail["target"], detail["bounds"]), (base, target, args["bounds"]))
            self.assertEqual(detail["patch_bytes"], report["patch_bytes"])
            self.assertEqual({(item["z"], item["x"], item["y"], item["kind"]) for item in detail["tile_changes"]},
                             {(14, 13396, 6731, "replace"), (15, 26793, 13462, "replace"),
                              (16, 53586, 26924, "replace"), (16, 53586, 26925, "replace")})

    def test_legacy_update_log_keeps_summary_without_inventing_tile_locations(self):
        with offline.Offline(self.root) as manager:
            manager.db.execute("ALTER TABLE update_log DROP COLUMN tile_map")
            manager.db.execute("""
                INSERT INTO update_log(id,pack,name,base,target,phase,result,updated)
                VALUES('old','pack','旧地图包','1.0','2.0','done','{"changes":4}',0)
            """)
        with offline.Offline(self.root) as manager:
            summary = manager.updates()[0]
            self.assertEqual(summary["result"]["changes"], 4)
            self.assertFalse(summary["has_map"])
            with self.assertRaises(storage.MissingRow):
                manager.update_map("old")

    def test_publisher_patch_supports_insert_delete_and_atomic_reject(self):
        low = {**sources.PRESETS[0], "source": "wuhan-png", "minzoom": 14, "maxzoom": 15}
        with offline.Offline(self.root) as manager:
            base = manager.create({**low, "version": "2.0"})["id"]
            target = manager.create({**low, "version": "3.0"})["id"]
            wait_for(manager, base, "ready")
            wait_for(manager, target, "ready")
            before, after = (manager.paths(key)[0] for key in (base, target))
            rows = tiles.tile_plan(low["bounds"], 14, 15)
            with closing(tiles.connect(before)) as db:
                db.execute("DELETE FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                           tiles.slippy(*rows[0]))
            with closing(tiles.connect(after)) as db:
                db.execute("DELETE FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                           tiles.slippy(*rows[-1]))
            bundle = incremental.compare_files(before, after)
            document = incremental.unpack(bundle)
            self.assertTrue(document["delete"])
            self.assertTrue(document["put"])
            bad = gzip.compress(incremental.encode({**document, "after": "0" * 64}))
            with closing(tiles.connect(before)) as db:
                prior = incremental.fingerprint(incremental.index(db))
                with self.assertRaisesRegex(storage.InputError, "目标瓦片"):
                    incremental.apply(db, bad, "2.0", "3.0")
                self.assertEqual(incremental.fingerprint(incremental.index(db)), prior)
                result = incremental.apply(db, bundle, "2.0", "3.0")
                changes = {(tile["z"], tile["x"], tile["y"]): tile["kind"] for tile in result["tile_changes"]}
                self.assertEqual(changes[rows[0]], "add")
                self.assertEqual(changes[rows[-1]], "delete")
                self.assertIn("replace", changes.values())
                self.assertEqual(incremental.fingerprint(incremental.index(db)), document["after"])
                self.assertEqual(tiles.metadata(db)["version"], "3.0")

    def test_remote_bundle_progress_and_digest(self):
        payload = b"a" * 93000
        url = "https://maps.example.org/release.delta.gz"

        class Response(io.BytesIO):
            status = 200
            headers = {"Content-Length": str(len(payload))}

            def geturl(self):
                return url

        seen = []
        with patch("incremental.urllib.request.build_opener") as builder:
            builder.return_value.open.side_effect = lambda *_args, **_kwargs: Response(payload)
            digest = hashlib.sha256(payload).hexdigest()
            self.assertEqual(incremental.download(url, digest, lambda received, total: seen.append((received, total))), payload)
            self.assertEqual(seen, [(65536, len(payload)), (len(payload), len(payload))])
            with self.assertRaisesRegex(storage.InputError, "SHA-256"):
                incremental.download(url, "0" * 64, lambda *_: None)

    def test_road_archive_e7_roundtrip_and_gzip_mbtile_file(self):
        path = self.root / "roads.db"
        storage.initialize(path)
        with storage.connection(path) as db:
            demo_data.seed(db)
        snapshot = road_compression.read_snapshot(path)
        bundle, stats = road_compression.make_archive(snapshot)
        self.assertEqual(road_compression.restore_archive(bundle), snapshot)
        self.assertLess(stats["coordinate_delta_bytes"], stats["coordinate_json_bytes"])
        points = [[114.123456789, 30.123456789], [-114.456789123, -30.987654321], [0, 0]]
        for expected, actual in zip(points, road_compression.unpack_points(road_compression.pack_points(points))):
            for a, b in zip(expected, actual):
                self.assertLessEqual(abs(a-b), 0.00000005001)
        packed = road_compression.tile_archive(path)
        self.assertEqual(gzip.decompress(packed), path.read_bytes())
        self.assertEqual(len(packed), road_compression.tile_archive(path, buffer=False))
        if shutil.which("zstd"):
            zstd = road_compression.tile_archive(path, codec="zstd")
            decoded = subprocess.run([shutil.which("zstd"), "-q", "-d", "-c"], input=zstd,
                                     capture_output=True, check=True, timeout=8).stdout
            self.assertEqual(decoded, path.read_bytes())

    def test_aead_known_vector_and_encrypted_records_after_restart(self):
        expected = "cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919"
        self.assertEqual(vault_crypto.transform(bytes(32), bytes(12), bytes(16), b"").hex(), expected)
        vault = private_data.Vault(self.root / "vault")
        profile = vault.unlock(VAULT_A)
        vault.write({"title": "private-marker-title", "value": "private-marker-value"})
        file = vault._path(profile["engine"])
        self.assertNotIn(b"private-marker", file.read_bytes())
        self.assertNotIn(VAULT_A.encode(), vault.profile_path.read_bytes())
        vault.lock_now()
        with self.assertRaises(storage.InputError):
            vault.state()
        restored = private_data.Vault(vault.root)
        with self.assertRaises(storage.InputError):
            restored.unlock(VAULT_B)
        restored.unlock(VAULT_A)
        self.assertEqual(restored.state()["entries"][0]["value"], "private-marker-value")

    def test_device_sync_ack_conflict_idempotence_and_tombstone(self):
        a, b = (private_data.Vault(self.root / name) for name in ("A", "B"))
        a.unlock(VAULT_A)
        b.unlock(VAULT_B)
        a_id, b_id = a.state()["device"], b.state()["device"]
        row = a.write({"title": "shared", "value": "first"})["id"]
        bundle = a.export(SYNC)["bundle"]
        with self.assertRaises(storage.InputError):
            b.import_bundle("incorrect-sync-password", bundle)
        self.assertEqual(b.import_bundle(SYNC, bundle)["applied"], 1)
        self.assertTrue(b.import_bundle(SYNC, bundle)["replayed"])
        a.import_bundle(SYNC, b.export(SYNC, a_id)["bundle"])
        self.assertEqual(a.export(SYNC, b_id)["count"], 0)
        a.write({"id": row, "title": "shared", "value": "A"})
        b.write({"id": row, "title": "shared", "value": "B"})
        left, right = a.export(SYNC, b_id)["bundle"], b.export(SYNC, a_id)["bundle"]
        self.assertEqual(a.import_bundle(SYNC, right)["conflicts"], 1)
        self.assertEqual(b.import_bundle(SYNC, left)["conflicts"], 1)
        expected = "A" if a_id > b_id else "B"
        self.assertEqual(a.state()["entries"][0]["value"], expected)
        self.assertEqual(b.state()["entries"][0]["value"], expected)
        a.write({"id": row}, delete=True)
        b.import_bundle(SYNC, a.export(SYNC, b_id)["bundle"])
        self.assertEqual(b.state()["entries"], [])
        b.import_bundle(SYNC, bundle)
        self.assertEqual(b.state()["entries"], [])

    @unittest.skipUnless(private_data.cipher_driver, "SQLCipher wheel unavailable")
    def test_sqlcipher_pages_and_upgrade(self):
        vault = private_data.Vault(self.root / "cipher")
        with patch("private_data.cipher_driver", None):
            self.assertEqual(vault.unlock(VAULT_A)["engine"], "aes-gcm")
            vault.write({"title": "secret", "value": "encrypted"})
        self.assertEqual(vault.enable_sqlcipher()["engine"], "sqlcipher")
        path = vault._path("sqlcipher")
        self.assertNotEqual(path.read_bytes()[:16], b"SQLite format 3\x00")
        with closing(sqlite3.connect(path)) as db, self.assertRaises(sqlite3.DatabaseError):
            db.execute("SELECT * FROM entries").fetchall()
        with self.assertRaises(storage.InputError), vault._connect("sqlcipher", (bytes(32), bytes(32))):
            pass
        vault.lock_now()
        self.assertEqual(vault.unlock(VAULT_A)["engine"], "sqlcipher")
        self.assertEqual(vault.state()["entries"][0]["value"], "encrypted")

    def test_http_measure_unlock_and_sync(self):
        main = self.root / "nav.sqlite"
        storage.initialize(main)
        with storage.connection(main) as db:
            demo_data.seed(db)
        with offline.Offline(self.root / "offline") as manager, app.NavServer(main, 0, packages=manager) as server:
            def call(path, body=None, *, method="POST", expected=200):
                headers = {"X-NavStore-Token": server.token, "Content-Type": "application/json"}
                status, _, data = request(server, "/api/stage3/" + path, method, headers,
                                          json.dumps(body).encode() if body is not None else b"")
                self.assertEqual(status, expected, data)
                return json.loads(data)
            self.assertFalse(call("status", method="GET")["vault"]["initialized"])
            self.assertGreater(call("roads/measure")["vertices"], 0)
            call("vault/state", expected=400)
            self.assertTrue(call("vault/unlock", {"password": VAULT_A})["unlocked"])
            call("vault/save", {"title": "test", "value": "secret"})
            self.assertEqual(call("sync/export", {"password": SYNC})["count"], 1)
            call("vault/lock")
            call("vault/state", expected=400)
