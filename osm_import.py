"""Build a separate NavStore database from a verified OSM PBF snapshot."""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import storage
import osm_map

CLASSES = {
    "motorway": "motorway", "trunk": "trunk", "primary": "primary", "secondary": "secondary",
    "cycleway": "path", "footway": "path", "path": "path", "steps": "path", "bridleway": "path",
}
SPEEDS = {"motorway": 100, "trunk": 80, "primary": 60, "secondary": 40, "local": 30, "path": 5}
POI_KEYS = ("amenity", "shop", "tourism", "leisure", "public_transport", "healthcare")
SKIP_HIGHWAYS = {"proposed", "construction", "abandoned", "razed", "demolished", "platform", "raceway"}
CITY_SCHEMA = (
    "CREATE TABLE osm_road_tags (id INTEGER PRIMARY KEY REFERENCES roads(id) ON DELETE CASCADE, tags TEXT NOT NULL)",
    "CREATE TABLE osm_poi_tags (id INTEGER PRIMARY KEY REFERENCES pois(id) ON DELETE CASCADE, "
    "osm_type TEXT NOT NULL, osm_id INTEGER NOT NULL, tags TEXT NOT NULL, UNIQUE(osm_type, osm_id))",
    "CREATE TABLE osm_city_features (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, "
    "osm_type TEXT NOT NULL, osm_id INTEGER NOT NULL, tags TEXT NOT NULL, geometry TEXT NOT NULL, "
    "UNIQUE(osm_type, osm_id, kind))",
    "CREATE VIRTUAL TABLE osm_city_rtree USING rtree(id, min_lon, max_lon, min_lat, max_lat)",
)


def osm_name(tags):
    return tags.get("name:zh") or tags.get("name") or tags.get("ref") or ""


def poi_category(tags):
    return next((tags[key] for key in POI_KEYS if tags.get(key) not in (None, "", "no")), "")


def is_water(tags):
    return (tags.get("natural") in ("water", "wetland") or tags.get("landuse") in ("reservoir", "basin")
            or tags.get("waterway") not in (None, "no"))


def highway(tags):
    value = tags.get("highway", "")
    return value and value not in SKIP_HIGHWAYS and tags.get("area") != "yes"


def travel(tags):
    kind = tags["highway"].removesuffix("_link")
    road_class = CLASSES.get(kind, "local")
    limit = re.fullmatch(r"(\d+(?:\.\d+)?)(?:\s*(km/h|kph|mph))?", tags.get("maxspeed", "").strip(), re.I)
    speed = float(limit[1]) * (1.609344 if (limit[2] or "").lower() == "mph" else 1) if limit else 0
    if not 0 < speed <= 200:
        speed = SPEEDS[road_class]
    access = {"footway": "foot", "steps": "foot", "pedestrian": "foot", "cycleway": "bicycle",
              "motorway": "motor_vehicle"}.get(kind, "all")
    oneway = tags.get("oneway", "").lower()
    if oneway in ("yes", "1", "true") or (not oneway and (kind == "motorway" or tags.get("junction") == "roundabout")):
        return road_class, speed, access, (1,)
    if oneway in ("-1", "reverse"):
        return road_class, speed, access, (-1,)
    return road_class, speed, access, (1, -1)


def feature(db, kind, osm_type, osm_id, tags, geometry):
    coords = geometry["coordinates"]
    lines = (coords,) if geometry["type"] == "LineString" else (
        coords if geometry["type"] == "Polygon" else [ring for polygon in coords for ring in polygon])
    west = min(lon for line in lines for lon, _ in line)
    east = max(lon for line in lines for lon, _ in line)
    south = min(lat for line in lines for _, lat in line)
    north = max(lat for line in lines for _, lat in line)
    row = db.execute("INSERT INTO osm_city_features(kind,name,osm_type,osm_id,tags,geometry) VALUES (?,?,?,?,?,?)",
                     (kind, osm_name(tags), osm_type, osm_id, json.dumps(tags, ensure_ascii=False),
                      storage.encode_json(geometry)))
    db.execute("INSERT INTO osm_city_rtree VALUES (?,?,?,?,?)", (row.lastrowid, west, east, south, north))


def read_osm(source, osmium):
    coords = {}
    labels = {}
    roads = []
    features = []
    pois = []
    for obj in osmium.FileProcessor(source):
        tags = dict(obj.tags)
        if obj.is_node() and obj.location.valid():
            coords[obj.id] = (obj.lon, obj.lat)
            if osm_name(tags):
                labels[obj.id] = osm_name(tags)
            category = poi_category(tags)
            if category:
                pois.append((obj.id, category, tags))
        elif obj.is_way():
            refs = [ref.ref for ref in obj.nodes]
            if len(refs) < 2 or not all(ref in coords for ref in refs):
                continue
            if highway(tags):
                roads.append((obj.id, refs, tags))
            if (refs[0] == refs[-1] and tags.get("building") not in (None, "no")) or is_water(tags):
                points = [coords[ref] for ref in refs]
                closed = refs[0] == refs[-1] and len(points) >= 4
                features.append(("building" if tags.get("building") not in (None, "no") and closed else "water",
                                 obj.id, tags, {"type": "Polygon" if closed else "LineString",
                                                "coordinates": [points] if closed else points}))
    return coords, labels, roads, features, pois


def edge_segments(refs, shared):
    splits = [0, *(i for i in range(1, len(refs)-1) if shared[refs[i]] > 1), len(refs)-1]
    for start, stop in zip(splits, splits[1:]):
        if refs[start] == refs[stop] and stop - start > 1:
            middle = (start + stop) // 2
            yield refs[start:middle + 1]
            yield refs[middle:stop + 1]
        else:
            yield refs[start:stop + 1]


def fill(db, source, osmium, bounds, timestamp, *, name="武汉 · OpenStreetMap", region="wuhan"):
    coords, labels, roads, features, pois = read_osm(source, osmium)
    print(f"已解析 {len(coords):,} 个节点、{len(roads):,} 条道路，正在写入 SQLite。", file=sys.stderr, flush=True)
    if not roads or not pois:
        raise storage.InputError("OSM 文件未包含可导入的路网和兴趣点。")
    shared = Counter(node for _, refs, _ in roads for node in refs)
    factory = osmium.geom.GeoJSONFactory()
    counts = Counter()
    with storage.transaction(db):
        for sql in CITY_SCHEMA:
            db.execute(sql)
        db.executemany("INSERT INTO nodes (id,name,lon,lat) VALUES (?,?,?,?)",
                       ((i, labels.get(i, ""), *coords[i]) for i in sorted(shared)))
        for road_id, refs, tags in roads:
            road_class, speed, access, directions = travel(tags)
            db.execute("INSERT INTO roads (id,name,road_class,speed_kmh) VALUES (?,?,?,?)",
                       (road_id, osm_name(tags) or f"未命名道路 · OSM {road_id}", road_class, speed))
            db.execute("INSERT INTO osm_road_tags VALUES (?,?)", (road_id, json.dumps(tags, ensure_ascii=False)))
            for segment in edge_segments(refs, shared):
                for start in range(0, len(segment) - 1, 4095):
                    ids = segment[start:start + 4096]
                    points = [coords[node] for node in ids]
                    if ids[0] == ids[-1] or not any(point != points[0] for point in points[1:]):
                        counts["skipped_degenerate_segments"] += 1
                        continue
                    length = storage.length_m(points)
                    for direction in directions:
                        ordered = points[::direction]
                        db.execute("INSERT INTO edges (road_id,from_node_id,to_node_id,geometry,length_m,access) "
                                   "VALUES (?,?,?,?,?,?)", (road_id, ids[::direction][0], ids[::direction][-1],
                                                           storage.encode_json(ordered), length, access))
        for osm_id, category, tags in pois:
            poi = db.execute("INSERT INTO pois (name,category,address,lon,lat,node_id) VALUES (?,?,?,?,?,?)",
                             (osm_name(tags) or category, category, tags.get("addr:full") or
                              " ".join(filter(None, (tags.get("addr:street"), tags.get("addr:housenumber")))),
                              *coords[osm_id], osm_id if osm_id in shared else None))
            db.execute("INSERT INTO osm_poi_tags VALUES (?,?,?,?)",
                       (poi.lastrowid, "node", osm_id, json.dumps(tags, ensure_ascii=False)))
        for kind, osm_id, tags, geometry in features:
            feature(db, kind, "way", osm_id, tags, geometry)
            counts[kind] += 1
        del coords, labels, shared, roads, features, pois
        print("基础路网写入完成，正在组装面要素。", file=sys.stderr, flush=True)
        for area in osmium.FileProcessor(source).with_areas():
            if not area.is_area():
                continue
            tags = dict(area.tags)
            kind = "building" if tags.get("building") not in (None, "no") else "water" if is_water(tags) else None
            category = poi_category(tags)
            if not kind and not category:
                continue
            try:
                geometry = json.loads(factory.create_multipolygon(area))
            except (RuntimeError, ValueError):
                continue
            osm_type, osm_id = ("way" if area.from_way() else "relation"), area.orig_id()
            if kind and osm_type == "relation":
                feature(db, kind, osm_type, osm_id, tags, geometry)
                counts[kind] += 1
            if category:
                largest = max((polygon[0] for polygon in geometry["coordinates"]), key=lambda ring: len(ring))
                lon, lat = [sum(axis) / len(largest) for axis in zip(*largest)]
                poi = db.execute("INSERT INTO pois (name,category,lon,lat) VALUES (?,?,?,?)",
                                 (osm_name(tags) or category, category, lon, lat))
                db.execute("INSERT INTO osm_poi_tags VALUES (?,?,?,?)",
                           (poi.lastrowid, osm_type, osm_id, json.dumps(tags, ensure_ascii=False)))
        metadata = {"osm_source": source.name, "osm_snapshot": timestamp, "osm_bounds": json.dumps(bounds),
                    "data_attribution": "© OpenStreetMap contributors · ODbL 1.0",
                    "scenario": name, "osm_region": region}
        db.executemany("INSERT INTO app_meta VALUES (?,?)", metadata.items())
        osm_map.install_indexes(db)
    print("正在检查数据库和外键。", file=sys.stderr, flush=True)
    assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    assert db.execute("PRAGMA foreign_key_check").fetchone() is None
    return {**storage.catalog_counts(db), **counts, "snapshot": timestamp}


def main():
    data = storage.ROOT / "data"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=data / "osm-raw" / "wuhan-core-261123.osm.pbf")
    parser.add_argument("--output", type=Path, default=data / "wuhan-osm.sqlite")
    parser.add_argument("--snapshot", default="2026.11.23")
    parser.add_argument("--name", help="界面显示的数据集名称")
    parser.add_argument("--region", default="wuhan", choices=("wuhan", "hubei"))
    parser.add_argument("--bounds", type=float, nargs=4, help="西、南、东、北。湖北默认读取 PBF 标头。")
    args = parser.parse_args()
    try:
        import osmium
    except ImportError:
        sys.exit("需要 pyosmium。请安装 osmium 后运行导入。")
    if not args.source.is_file():
        sys.exit("未找到 OSM PBF 文件。")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", args.snapshot):
        sys.exit("快照版本只能包含字母、数字、点、下划线或连字符。")
    bounds = args.bounds
    if bounds is None:
        if args.region == "hubei":
            with osmium.io.Reader(str(args.source)) as reader:
                header_box = reader.header().box()
            if not header_box.valid():
                parser.error("PBF 标头未提供有效范围，请指定 --bounds。")
            bounds = [header_box.bottom_left.lon, header_box.bottom_left.lat,
                      header_box.top_right.lon, header_box.top_right.lat]
        else:
            bounds = [114.285, 30.492, 114.438, 30.621]
    try:
        bounds = osm_map.bbox(bounds)
    except storage.InputError as exc:
        parser.error(str(exc))
    name = args.name or ("湖北省 · OpenStreetMap" if args.region == "hubei" else "武汉 · OpenStreetMap")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open("xb"):
            pass
    except FileExistsError:
        sys.exit("目标数据库已存在。请指定新的 --output。")
    try:
        storage.initialize(args.output)
        with storage.connection(args.output) as db:
            db.execute("PRAGMA cache_size=-196608")
            counts = fill(db, args.source, osmium, bounds, args.snapshot, name=name, region=args.region)
        print(json.dumps(counts, ensure_ascii=False))
    except BaseException:
        args.output.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    main()
