import json
import tempfile
import unittest
from pathlib import Path

import app
import storage
from http_transport import request


class SavedQueriesTest(unittest.TestCase):
    def test_workspace_persistence_validation_and_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.sqlite"
            other = Path(directory) / "other.sqlite"
            storage.initialize(first)
            storage.initialize(other)
            with storage.connection(first) as db:
                db.execute("DROP TABLE nav_saved_queries")
            storage.initialize(first)

            def call(server, method, suffix="", data=None, expected=200):
                path = "/api/spatial/queries" + suffix
                headers = {"Content-Type": "application/json", "X-NavStore-Token": server.token}
                status, _, content = request(server, path, method, headers, json.dumps(data).encode() if data else b"")
                self.assertEqual(status, expected, content)
                return json.loads(content)

            criteria = {"name": "珞珈山图书馆", "table": "pois", "keyword": "图书馆", "category": "education",
                        "bbox": [114.35, 30.53, 114.38, 30.55], "viewport": [114.34, 30.52, 114.4, 30.56]}
            with app.NavServer(first, 0) as server:
                call(server, "POST", data={**criteria, "viewport": [0, 0, 0, 1]}, expected=400)
                saved = call(server, "POST", data=criteria)
                saved.pop("elapsed_ms")
                self.assertEqual({key: saved[key] for key in criteria}, criteria)
                call(server, "POST", data=criteria, expected=400)
            with app.NavServer(other, 0) as server:
                self.assertEqual(call(server, "GET")["queries"], [])
            with app.NavServer(first, 0) as server:
                self.assertEqual(call(server, "GET")["queries"], [saved])
                call(server, "DELETE", "/" + str(saved["id"]))
                self.assertEqual(call(server, "GET")["queries"], [])
