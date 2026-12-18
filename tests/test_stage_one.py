"""Assignment acceptance checks using a disposable database and a real HTTP server."""

import base64
import concurrent.futures
import json
import random
import sqlite3
import tempfile
import unittest
from pathlib import Path

import app
import demo_data
import storage
from http_transport import request as parsed_request


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=storage.ROOT)
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "导航 & test.sqlite"
        storage.initialize(self.path)
        self.db = storage.open_db(self.path)
        self.addCleanup(self.db.close)
        demo_data.seed(self.db)

    def test_database_lifecycle_seed_and_foreign_keys(self):
        demo_data.seed(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM pois").fetchone()[0], 8)
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(list(self.db.execute("PRAGMA foreign_key_check")), [])
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], storage.VERSION)
        with storage.connection(self.path, readonly=True) as query:
            self.assertEqual(query.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                query.execute("DELETE FROM pois")
        other = Path(self.temp.name) / "other.sqlite"
        with storage.connection(other) as db:
            db.execute("CREATE TABLE foreign_data (a)")
        with self.assertRaises(storage.InputError):
            storage.initialize(other)

    def test_atomic_multi_table_operations_and_index_rollback(self):
        before = {name: list(self.db.execute(f"SELECT * FROM {name} ORDER BY id"))
                  for name in ("pois", "pois_rtree", "roads")}
        with self.assertRaisesRegex(storage.InputError, "第 3 项"):
            storage.apply_transaction(self.db, [
                {"table": "pois", "action": "update", "id": 1, "data": {"lon": 118.5}},
                {"table": "roads", "action": "insert", "data": {"name": "应回滚"}},
                {"table": "nodes", "action": "delete", "id": 1},
            ])
        self.assertEqual({name: list(self.db.execute(f"SELECT * FROM {name} ORDER BY id"))
                          for name in before}, before)
        ids = storage.apply_transaction(self.db, [
            {"table": "roads", "action": "insert", "data": {"name": "已提交"}},
            {"table": "pois", "action": "delete", "id": 1},
        ])
        self.assertEqual(len(ids), 2)
        self.assertIsNone(self.db.execute("SELECT poi_id FROM user_data WHERE id = 1").fetchone()[0])
        self.assertIsNone(self.db.execute("SELECT id FROM pois_rtree WHERE id = 1").fetchone())

    def test_point_index_rechecks_original_coordinates_and_syncs_updates(self):
        r = storage.write_row(self.db, "pois", "insert", data={
            "name": "边界测试", "category": "QA", "lon": 114.34000005, "lat": 30.54000005})
        narrow = [114.339999, 30.539, 114.34, 30.541]
        self.assertEqual(storage.spatial(self.db, "pois", narrow)["rows"], [])
        storage.write_row(self.db, "pois", "update", row_id=r, data={"lon": 114.34})
        self.assertEqual([row["id"] for row in storage.spatial(self.db, "pois", narrow)["rows"]], [r])
        storage.write_row(self.db, "pois", "delete", row_id=r)
        self.assertEqual(storage.spatial(self.db, "pois", narrow)["rows"], [])

    def test_edges_use_geometry_not_only_mbr(self):
        a = storage.write_row(self.db, "nodes", "insert", data={"lon": 0, "lat": 0})
        b = storage.write_row(self.db, "nodes", "insert", data={"lon": 2, "lat": 2})
        edge = storage.write_row(self.db, "edges", "insert", data={
            "road_id": 1, "from_node_id": a, "to_node_id": b})
        self.assertEqual(storage.spatial(self.db, "edges", [0, 1, .5, 2])["rows"], [])
        self.assertEqual(storage.spatial(self.db, "edges", [1, 1, 1, 1])["rows"][0]["id"], edge)
        with self.assertRaises(sqlite3.IntegrityError):
            storage.write_row(self.db, "nodes", "update", row_id=a, data={"lat": 1})
        with self.assertRaises(storage.InputError):
            storage.write_row(self.db, "edges", "update", row_id=edge,
                              data={"geometry": [[1, 0], [2, 2]]})
        storage.write_row(self.db, "edges", "update", row_id=edge,
                          data={"geometry": [[0, 0], [0, 2], [2, 2]]})
        self.assertEqual(storage.spatial(self.db, "edges", [0, 1, .5, 2])["rows"][0]["id"], edge)

    def test_node_sync_and_index_integrity(self):
        r = storage.write_row(self.db, "nodes", "insert", data={"lon": 0, "lat": 0})
        self.assertEqual(storage.spatial(self.db, "nodes", [0, 0, 0, 0])["rows"][0]["id"], r)
        storage.write_row(self.db, "nodes", "update", row_id=r, data={"lon": 1, "lat": 1})
        self.assertFalse(storage.spatial(self.db, "nodes", [0, 0, 0, 0])["rows"])
        storage.write_row(self.db, "nodes", "delete", row_id=r)
        for name in storage.INDEXED:
            self.assertEqual(self.db.execute("SELECT rtreecheck(?)", (name + "_rtree",)).fetchone()[0], "ok")

    def test_sql_query_plan_bounds_and_policy(self):
        with storage.connection(self.path, readonly=True) as db:
            result = storage.run_sql(db, "SELECT id, name FROM pois ORDER BY id")
            self.assertEqual(len(result["rows"]), 8)
            plan = storage.run_sql(db, "SELECT id FROM pois_rtree WHERE min_lon < 115", True)
            self.assertIn("VIRTUAL TABLE INDEX", str(plan["rows"]))
            for command in (("UPDATE pois SET name='other'"), "ATTACH ':memory:' AS other",
                            "PRAGMA user_version", "SELECT 1; SELECT 2"):
                with self.assertRaises(sqlite3.Error):
                    storage.run_sql(db, command)
            result = storage.run_sql(db, """
                WITH RECURSIVE seq(x) AS (VALUES(1) UNION ALL SELECT x+1 FROM seq WHERE x<250)
                SELECT x FROM seq
            """)
            self.assertEqual(len(result["rows"]), 200)
            self.assertTrue(result["truncated"])

    def test_random_point_queries_match_scan(self):
        rng = random.Random(6)
        data = [("test", "test", rng.uniform(-2, 2), rng.uniform(-2, 2)) for _ in range(250)]
        self.db.executemany("INSERT INTO pois(name,category,lon,lat) VALUES (?,?,?,?)", data)
        for _ in range(50):
            lon, lat = rng.uniform(-2, 1), rng.uniform(-2, 1)
            box = (lon, lon + 1, lat, lat + 1)
            index = {r["id"] for r in self.db.execute(storage.point_query("pois"), box * 2)}
            scan = {r["id"] for r in self.db.execute(storage.point_query("pois", False), box)}
            self.assertEqual(index, scan)


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=storage.ROOT)
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "api.sqlite"
        storage.initialize(self.path)
        with storage.connection(self.path) as db:
            demo_data.seed(db)
        self.server = app.NavServer(self.path, 0, demo=True)
        self.addCleanup(self.server.server_close)
        self.token = self.request("/api/catalog")["token"]

    def request(self, path, method="GET", value=None, expected=200, *, token=True, headers=None):
        options = dict(headers or {})
        if token and method != "GET":
            options["X-NavStore-Token"] = self.token
        if value is not None:
            options["Content-Type"] = "application/json"
        body = b"" if value is None else json.dumps(value).encode("utf-8")
        status, response_headers, content = parsed_request(self.server, path, method, options, body)
        self.assertEqual(status, expected, content.decode("utf-8", errors="replace"))
        if dict(response_headers)["Content-Type"].startswith("application/json"):
            return json.loads(content)
        return content

    def test_all_business_tables_create_update_delete_and_schema(self):
        tile = base64.b64encode(demo_data.sample_tile()).decode("ascii")
        records = [
            ("roads", {"name": "测试路"}, {"speed_kmh": 18}, "speed_kmh"),
            ("nodes", {"lon": 37.1, "lat": 15.2}, {"name": "节点"}, "name"),
            ("edges", {"road_id": 1, "from_node_id": 1, "to_node_id": 2}, {"access": "foot"}, "access"),
            ("pois", {"name": "测试点", "category": "服务", "lon": 2, "lat": 2}, {"address": "地址"}, "address"),
            ("tiles", {"layer": "qa", "z": 1, "x": 0, "y": 1, "format": "png", "tile_data": tile},
             {"layer": "qa-updated"}, "layer"),
            ("user_data", {"kind": "search", "label": "测试"}, {"payload": {"pos": [1, 2]}}, "payload"),
        ]
        self.assertIn(b"NavStore", self.request("/"))
        for table, data, changes, field in records:
            path = f"/api/tables/{table}"
            schema = self.request(path + "/schema")
            self.assertEqual(schema["columns"][0]["name"], "id")
            row_id = self.request(path, "POST", data)["id"]
            row = f"{path}/{row_id}"
            self.assertEqual(self.request(row)["id"], row_id)
            self.request(row, "PATCH", changes)
            self.assertEqual(self.request(row)[field], changes[field])
            if table == "tiles":
                self.assertEqual(self.request(row + "/content"), demo_data.sample_tile())
            self.request(row, "DELETE")
            self.request(row, expected=404)

    def test_batch_security_schema_spatial_monitor_and_paging(self):
        self.request("/api/sql", "POST", {"sql": "SELECT 1"}, expected=403, token=False)
        self.request("/api/catalog", expected=403, headers={"Origin": "https://example.invalid"})
        query = self.request("/api/plan", "POST", {"sql": "SELECT * FROM pois_rtree WHERE max_lon > 114"})
        self.assertIn("VIRTUAL TABLE INDEX", str(query["rows"]))
        self.request("/api/sql", "POST", {"sql": "DELETE FROM pois"}, expected=400)
        result = self.request("/api/spatial", "POST", {"table": "pois", "bbox": [114.354, 30.537, 114.362, 30.543]})
        self.assertEqual(len(result["rows"]), 8)
        ops = [{"table": "pois", "action": "insert",
                "data": {"name": "批导样本", "category": "教育", "lon": 0, "lat": 0}} for _ in range(20)]
        self.assertEqual(self.request("/api/transaction", "POST", ops)["count"], 20)
        data = self.request("/api/tables/pois?page=2&size=15")
        self.assertEqual((data["page"], data["total"], len(data["rows"])), (2, 28, 13))
        self.assertEqual(self.request("/api/tables/pois?q=%E5%9B%BE%E4%B9%A6%E9%A6%86")["total"], 1)
        ops.append({"table": "pois", "action": "delete", "id": 991})
        self.request("/api/transaction", "POST", ops, expected=400)
        self.assertEqual(self.request("/api/tables/pois_rtree")["total"], 28)
        stat = self.request("/api/stats")
        self.assertGreater(stat["db_bytes"], 0)
        self.assertTrue(any(item["status"] == 400 for item in stat["samples"]))

    def test_simultaneous_writes_keep_index_consistent(self):
        def insert(i):
            result = self.request("/api/tables/pois", "POST",
                                  {"name": f"同时写入 {i}", "category": "测试", "lon": i, "lat": 5})
            return result["id"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            ids = list(pool.map(insert, range(12)))
        self.assertEqual(len(set(ids)), 12)
        self.assertEqual(self.request("/api/tables/pois_rtree")["total"], 20)


if __name__ == "__main__":
    unittest.main()
