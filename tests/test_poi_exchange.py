import base64
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

import app
import storage
from http_transport import request


class PoiExchangeTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.path = Path(workspace.name) / "poi.sqlite"
        storage.initialize(self.path)
        self.server = app.NavServer(self.path, 0)
        self.addCleanup(self.server.server_close)

    def post(self, path, data, expected=200):
        status, _, content = request(self.server, path, "POST", {
            "Content-Type": "application/json", "X-NavStore-Token": self.server.token,
        }, json.dumps(data).encode())
        self.assertEqual(status, expected, content)
        return json.loads(content)

    def export(self, criteria, kind):
        url = "/api/pois/export?" + urlencode({"query": json.dumps({**criteria, "format": kind})})
        status, headers, content = request(self.server, url)
        self.assertEqual(status, 200, content)
        self.assertIn(("Content-Disposition", f'attachment; filename="navstore-pois.{kind}"'), headers)
        return content

    def test_csv_mapping_preview_and_retry_when_duplicate_status_changes(self):
        text = "站名,分组,横坐标,纵坐标\n校门,采集点,114.36,30.54\n" \
               "校门,采集点,114.360001,30.54\n坏点,采集点,999,30.54\n图书馆,采集点,114.362,30.54\n"
        source = {"filename": "校园.csv", "content": base64.b64encode(text.encode("gb18030")).decode()}
        first = self.post("/api/pois/import/preview", source)
        self.assertIsNone(first["token"])
        source["mapping"] = {"name": "站名", "category": "分组", "lon": "横坐标", "lat": "纵坐标", "address": ""}
        first = self.post("/api/pois/import/preview", source)
        self.assertEqual((first["accepted"], first["duplicates"], first["invalid"]), (2, 1, 1))
        self.assertEqual([row["line"] for row in first["issues"]], [3, 4])
        with storage.connection(self.path) as db, storage.transaction(db):
            self.assertEqual(db.execute("SELECT count(*) FROM pois").fetchone()[0], 0)
            storage.write_row(db, "pois", "insert", data={"name": "图书馆", "category": "采集点", "lon": 114.362, "lat": 30.54})
        self.post("/api/pois/import", {**source, "token": first["token"]}, expected=400)
        second = self.post("/api/pois/import/preview", source)
        self.assertEqual((second["accepted"], second["duplicates"]), (1, 2))
        saved = self.post("/api/pois/import", {**source, "token": second["token"]})
        self.assertEqual((saved["count"], saved["skipped"]), (1, 3))
        self.post("/api/pois/import", {**source, "token": second["token"]}, expected=400)
        with storage.connection(self.path, readonly=True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM pois_rtree").fetchone()[0], 2)

    def test_geojson_point_import_with_invalid_geometry_reported(self):
        properties = {"name": "校园入口", "category": "校门"}
        geojson = {"type": "FeatureCollection", "crs": {"type": "name",
                   "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}}, "features": [
            {"type": "Feature", "properties": properties, "geometry": {"type": "Point", "coordinates": [114.4, 30.54, 15]}},
            {"type": "Feature", "properties": properties, "geometry": {"type": "LineString", "coordinates": [[114.4, 30.54]]}},
        ]}
        source = {"filename": "poi.geojson", "content": base64.b64encode(json.dumps(geojson).encode()).decode()}
        preview = self.post("/api/pois/import/preview", source)
        self.assertTrue(preview["from_geometry"])
        self.assertEqual((preview["accepted"], preview["invalid"]), (1, 1))
        self.post("/api/pois/import", {**source, "mapping": preview["mapping"], "token": preview["token"]})
        result = json.loads(self.export({"bbox": [114, 30, 115, 31]}, "geojson"))
        self.assertEqual(result["features"][0]["geometry"]["coordinates"], [114.4, 30.54])

    def test_query_filters_before_display_limit_and_exports_every_match(self):
        with storage.connection(self.path) as db, storage.transaction(db):
            db.executemany("INSERT INTO pois(name,category,lon,lat) VALUES(?,?,?,?)",
                           [("其他地点", "图书馆", 114.3, 30.5)] * 202 +
                           [("校园Library", "图书馆", 114.3, 30.5)] * 205 +
                           [("校园Library", "非图书馆", 114.3, 30.5), ("校园Library", "图书馆", 115.3, 30.5)])
        criteria = {"table": "pois", "bbox": [114, 30, 115, 31], "keyword": "library", "category": "图书馆"}
        data = self.post("/api/spatial", criteria)
        self.assertTrue(data["truncated"])
        self.assertEqual(len(data["rows"]), 200)
        csv_text = self.export(criteria, "csv").decode("utf-8-sig")
        self.assertEqual(len(list(csv.DictReader(io.StringIO(csv_text)))), 205)
        features = json.loads(self.export(criteria, "geojson"))["features"]
        self.assertEqual(len(features), 205)
        self.assertTrue(all(row["properties"]["name"] == "校园Library" for row in features))
        self.assertTrue(all(row["properties"]["category"] == "图书馆" for row in features))
        selected = json.loads(self.export({**criteria, "poi_id": features[0]["id"]}, "geojson"))["features"]
        self.assertEqual(selected, features[:1])
