"""Final acceptance tests for migration, the optimizer and the Wuhan workflow."""

import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import city_demo
import migration
import offline
import query_optimizer
import storage
from http_transport import request


class FinalStageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=storage.ROOT)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def call(self, server, path, body=None):
        if body is None:
            status, _, payload = request(server, path)
        else:
            status, _, payload = request(server, path, "POST",
                {"X-NavStore-Token": server.token, "Content-Type": "application/json"},
                json.dumps(body).encode("utf-8"))
        return status, json.loads(payload)

    def test_startup_uses_free_port_when_default_ports_are_occupied(self):
        active = self.root / "active.sqlite"
        storage.initialize(active)
        with app.NavServer(active, 0) as primary, app.NavServer(active, 0) as fallback:
            with patch.multiple(app, DEFAULT_PORT=primary.server_port, FALLBACK_PORT=fallback.server_port):
                with app.listen(active, None, None) as server:
                    self.assertNotIn(server.server_port, (primary.server_port, fallback.server_port))
                    status, catalog = self.call(server, "/api/catalog")
                    self.assertEqual(status, 200)
                    self.assertEqual(catalog["database"], active.name)
                with self.assertRaisesRegex(storage.InputError, str(primary.server_port)):
                    app.listen(active, primary.server_port, None)

    def test_startup_upgrades_v1_with_a_consistent_backup(self):
        source = self.root / "legacy.sqlite"
        city_demo.legacy_fixture(source)
        with storage.connection(source, readonly=True) as db:
            before = storage.catalog_counts(db)
            self.assertEqual(migration.identity(db), (storage.APP_ID, 1))
        storage.initialize(source)
        backup, = (self.root / "migrations" / "backups").glob("*.sqlite")
        self.assertEqual(migration.inspect(backup)["schema"], 1)
        self.assertEqual(migration.inspect(source)["schema"], 2)
        with storage.connection(source) as db:
            self.assertEqual(storage.catalog_counts(db), before)
            with self.assertRaises(RuntimeError):
                with storage.transaction(db):
                    storage.write_row(db, "pois", "insert", data={"name": "test", "category": "test", "lon": 1, "lat": 1})
                    raise RuntimeError("rollback counter and index")
            self.assertEqual(storage.catalog_counts(db), before)
            migration.integrity(db)
        storage.initialize(source)
        self.assertEqual(list(backup.parent.glob("*.sqlite")), [backup])

    def test_copy_keeps_source_unchanged_and_never_overwrites(self):
        source = self.root / "legacy.sqlite"
        city_demo.legacy_fixture(source)
        digest = hashlib.sha256(source.read_bytes()).digest()
        output = self.root / "output" / "converted.sqlite"
        self.assertEqual(migration.migrate_copy(source, output)["from"], 1)
        self.assertEqual(migration.inspect(output)["schema"], 2)
        self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), digest)
        with self.assertRaises(storage.InputError):
            migration.migrate_copy(source, output)
        self.assertEqual(len(list(output.parent.glob("*.sqlite"))), 1)

    def test_corrupt_legacy_relationship_rolls_back(self):
        source = self.root / "invalid.sqlite"
        city_demo.legacy_fixture(source)
        with storage.connection(source) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("UPDATE pois SET node_id=9999 WHERE id=1")
        with self.assertRaisesRegex(storage.InputError, "外键"):
            storage.initialize(source)
        self.assertEqual(migration.inspect(source)["schema"], 1)
        with storage.connection(source) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_schema WHERE name='nav_counts'").fetchone())

    def test_optimizer_verifies_candidate_without_modifying_database(self):
        source = self.root / "city.sqlite"
        storage.initialize(source)
        with storage.connection(source) as db:
            city_demo.seed(db)
            query_optimizer.refresh(db)
            self.assertIsNotNone(db.execute("SELECT 1 FROM sqlite_stat1").fetchone())
        with storage.connection(source, readonly=True) as db:
            query = "SELECT id,name FROM pois ORDER BY address LIMIT 3"
            result = query_optimizer.analyze(db, query)
            self.assertEqual(result["execution"]["rows"], 3)
            proposal, = result["recommendations"]
            self.assertEqual(proposal["columns"], ["address"])
            self.assertTrue(any("idx_nav_pois_address" in item for item in proposal["after"]))
            self.assertNotIn("idx_nav_pois_address", result["plan"]["rows"][0][-1])
            self.assertEqual(query_optimizer.analyze(db, "SELECT id FROM pois WHERE id=1")["recommendations"], [])
            with self.assertRaises(sqlite3.Error):
                query_optimizer.analyze(db, "DELETE FROM pois")
            self.assertEqual(storage.catalog_counts(db)["pois"], 7)

    def test_city_monitoring_and_migration_endpoints(self):
        src = self.root / "migrations" / "inbox" / "legacy.sqlite"
        city_demo.legacy_fixture(src)
        wrong = src.with_name("foreign.sqlite")
        with storage.connection(wrong) as db:
            db.execute("CREATE TABLE other (value TEXT)")
        active = self.root / "city.sqlite"
        storage.initialize(active)
        with storage.connection(active) as db:
            city_demo.seed(db)
            city_demo.seed(db)
        with offline.Offline(self.root / "packs") as packs, app.NavServer(active, 0, packages=packs, city=True) as server:
            status, catalog = self.call(server, "/api/catalog")
            self.assertEqual(status, 200)
            self.assertEqual(catalog["counts"]["pois"], 7)
            self.assertGreater(catalog["counts"]["edges"], 20)
            self.assertEqual(catalog["city"]["name"], city_demo.NAME)
            self.assertEqual(self.call(server, "/api/maintenance/migrate", {"name": "../legacy.sqlite"})[0], 400)
            status, preview = self.call(server, "/api/maintenance/status")
            self.assertEqual(status, 200)
            self.assertTrue(preview["sources"][0]["error"])
            status, result = self.call(server, "/api/maintenance/migrate", {"name": "legacy.sqlite"})
            self.assertEqual(status, 200)
            self.assertEqual(result["from"], 1)
            self.assertEqual(result["schema"], 2)
            self.assertTrue(Path(result["location"]).is_file())
            self.assertEqual(migration.inspect(src)["schema"], 1)
            self.assertEqual(self.call(server, "/api/spatial", {"table": "pois", "bbox": city_demo.CITY})[0], 200)
            status, stats = self.call(server, "/api/stats")
            self.assertEqual(status, 200)
            self.assertEqual(stats["cache"]["requests"], 0)
            self.assertEqual(len(stats["storage_history"]), 1)
            server.storage_history[-1]["time"] -= 5
            _, stats = self.call(server, "/api/stats")
            self.assertGreater(stats["db_bytes"], 0)
            self.assertEqual(len(stats["storage_history"]), 2)
            self.assertEqual(stats["query_samples"][-1]["operation"], "空间检索")
