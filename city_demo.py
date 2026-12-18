"""Offline Wuhan scenario with real OSM POIs and explicitly simulated roads."""

import argparse
import json
from pathlib import Path

import migration
import storage
from offline_sources import ATTRIBUTION, CITY

NAME = "武汉 · 城区演示"

# Demonstration topology; these are not authoritative turn-by-turn directions.
PLACES = [
    ("长江北岸", 114.303, 30.589), ("汉口中心", 114.288, 30.578),
    ("汉阳临江", 114.308, 30.553), ("武昌北", 114.342, 30.590),
    ("武昌中心", 114.330, 30.555), ("水果湖", 114.352, 30.552),
    ("珞珈山西", 114.348, 30.538), ("珞珈山东", 114.368, 30.539),
    ("东湖西南", 114.385, 30.546), ("东湖东侧", 114.420, 30.567),
    ("珞喻路西", 114.352, 30.526), ("珞喻路东", 114.389, 30.523),
    ("南湖片区", 114.359, 30.503), ("光谷片区", 114.404, 30.505),
]
CORRIDORS = [
    ("过江示例线", "primary", (1, 0, 3, 4, 2)),
    ("武昌北段示例线", "secondary", (3, 5, 4, 6)),
    ("珞珈山步行示例线", "path", (6, 7, 8, 9)),
    ("城区环线示例", "secondary", (5, 8, 11, 13, 12, 10, 6)),
    ("珞喻路横向示例线", "primary", (10, 7, 11)),
]


def seed(db):
    pois = json.loads((storage.ROOT / "examples" / "osm-wuhan-pois.json").read_text(encoding="utf-8"))
    with storage.transaction(db):
        if db.execute("SELECT 1 FROM app_meta WHERE key='wuhan_city_seeded'").fetchone():
            return

        def insert(table, **data):
            return storage.write_row(db, table, "insert", data=data)

        nodes = [insert("nodes", name=name, lon=lon, lat=lat) for name, lon, lat in PLACES]
        for name, road_class, stops in CORRIDORS:
            road = insert("roads", name=name, road_class=road_class, speed_kmh=6 if road_class == "path" else 30)
            for left, right in zip(stops, stops[1:]):
                for start, end in ((left, right), (right, left)):
                    insert("edges", road_id=road, from_node_id=nodes[start], to_node_id=nodes[end],
                           access="foot" if road_class == "path" else "all")
        for data in pois:
            row = insert("pois", **data)
            if data["name"] == "武汉大学档案馆":
                insert("user_data", kind="favorite", label=data["name"], poi_id=row, payload={"source": "OSM"})
        db.executemany("INSERT INTO app_meta VALUES (?, ?)", [
            ("wuhan_city_seeded", "true"), ("data_attribution", ATTRIBUTION),
            ("scenario", NAME), ("road_provenance", "课堂模拟路网"),
        ])


def overview():
    return {"name": NAME, "bounds": CITY, "attribution": ATTRIBUTION,
            "coverage": "真实 OSM 兴趣点与模拟路网，覆盖武汉局部城区的离线管理流程。"}


def legacy_fixture(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb"):
        pass
    try:
        with storage.connection(path) as db:
            with storage.transaction(db):
                migration.install_v1(db)
            seed(db)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def real_legacy_fixture(path, source):
    """Generate a v1 compatibility fixture with the real OSM records."""
    with storage.connection(source, readonly=True) as db:
        if not db.execute("SELECT 1 FROM app_meta WHERE key='osm_snapshot'").fetchone():
            raise storage.InputError("请指定已导入的真实 OSM 数据库。")
        migration.backup(db, path)
    try:
        with storage.connection(path) as db, storage.transaction(db):
            for table in storage.TABLES:
                for event in ("insert", "delete"):
                    db.execute(f"DROP TRIGGER nav_count_{table}_{event}")
            db.execute("DROP TABLE nav_counts")
            db.execute("DROP INDEX idx_pois_name")
            db.execute("PRAGMA user_version = 1")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="用真实武汉 OSM 数据生成 v1→v2 迁移源库")
    parser.add_argument("--legacy", type=Path,
                        default=storage.ROOT / "data" / "migrations" / "inbox" / "wuhan-v1.sqlite")
    parser.add_argument("--source", type=Path, default=storage.ROOT / "data" / "wuhan-osm.sqlite")
    options = parser.parse_args()
    try:
        real_legacy_fixture(options.legacy, options.source)
    except FileExistsError:
        raise SystemExit("演示源已存在，可用 --legacy 选择另一个文件名。")
    print(options.legacy.resolve())
