"""Local map layers and deterministic MVT rendering for a real OSM database."""

import gzip
import json
import math

import storage
from offline_tiles import bbox, mercator

LAYER_FIELDS = {"name": "String", "kind": "String"}
LAYERS = ["water", "buildings", "roads", "pois"]
EXTENT = 4096
MAJOR = ("motorway", "trunk", "primary", "secondary")
INTERSECTS = "i.max_lon>=? AND i.min_lon<=? AND i.max_lat>=? AND i.min_lat<=?"
OPPOSITE = """NOT EXISTS (SELECT 1 FROM edges opposite
    WHERE opposite.from_node_id=e.to_node_id AND opposite.to_node_id=e.from_node_id
      AND opposite.road_id=e.road_id AND opposite.length_m=e.length_m AND opposite.id<e.id)"""


def install_indexes(db):
    db.execute("CREATE INDEX IF NOT EXISTS idx_roads_map_class ON roads(road_class)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_edges_map_reverse ON edges(from_node_id,to_node_id,road_id,length_m)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_osm_map_kind ON osm_city_features(kind)")


def overview(db):
    info = dict(db.execute("SELECT key,value FROM app_meta WHERE key IN "
                           "('osm_bounds','osm_snapshot','data_attribution','scenario','osm_region')"))
    if "osm_snapshot" not in info:
        return None
    region = info.get("osm_region", "wuhan")
    coverage = "湖北省" if region == "hubei" else "武汉部分城区"
    return {"name": info["scenario"], "region": region, "bounds": json.loads(info["osm_bounds"]),
            "attribution": info["data_attribution"], "snapshot": info["osm_snapshot"], "real": True,
            "coverage": f"{coverage} · OSM 快照 {info['osm_snapshot']} · 道路、兴趣点、建筑和水系。"}


def layer_rows(db, bounds, *, zoom=12):
    west, south, east, north = bbox(bounds)
    params = (west, east, south, north)
    broad = zoom < 14 and max(east - west, north - south) >= 0.5
    if broad:
        # Province views are dense, so narrow the candidate set to water before entering the spatial index.
        city_rows = db.execute(f"""SELECT f.id, f.kind, f.name, json(f.geometry) AS geometry
            FROM osm_city_features f CROSS JOIN osm_city_rtree i ON i.id=f.id
            WHERE f.kind='water' AND {INTERSECTS}
              AND (i.max_lon-i.min_lon)*(i.max_lat-i.min_lat)>0.000001
            ORDER BY (i.max_lon-i.min_lon)*(i.max_lat-i.min_lat) DESC, f.id LIMIT 1500""", params)
    else:
        city_rows = db.execute("""SELECT f.id, f.kind, f.name, json(f.geometry) AS geometry
        FROM osm_city_rtree i JOIN osm_city_features f ON f.id=i.id
        WHERE i.max_lon>=? AND i.min_lon<=? AND i.max_lat>=? AND i.min_lat<=?
          AND (f.kind='water' OR ?>=14) AND (?>=14 OR
            (i.max_lon-i.min_lon)*(i.max_lat-i.min_lat)>0.000001)
        ORDER BY f.kind DESC, (i.max_lon-i.min_lon)*(i.max_lat-i.min_lat) DESC, f.id LIMIT 1500""",
                           (*params, zoom, zoom))
    for row in city_rows:
        layer = "water" if row["kind"] == "water" else "buildings"
        yield layer, row["id"], row["name"], row["kind"], row["geometry"]
    road_rows = broad_roads(db, params) if broad else db.execute("""SELECT e.id, r.name, r.road_class, json(e.geometry) AS geometry
        FROM edges_rtree i JOIN edges e ON e.id=i.id JOIN roads r ON r.id=e.road_id
        WHERE i.max_lon>=? AND i.min_lon<=? AND i.max_lat>=? AND i.min_lat<=?
          AND (?>=16 OR r.road_class!='path')
          AND (?>=14 OR r.road_class IN ('motorway','trunk','primary','secondary'))
          AND NOT EXISTS (SELECT 1 FROM edges opposite
            WHERE opposite.from_node_id=e.to_node_id AND opposite.to_node_id=e.from_node_id
              AND opposite.road_id=e.road_id AND opposite.length_m=e.length_m AND opposite.id<e.id)
        ORDER BY CASE r.road_class WHEN 'motorway' THEN 0 WHEN 'trunk' THEN 1 WHEN 'primary' THEN 2
                     WHEN 'secondary' THEN 3 WHEN 'local' THEN 4 ELSE 5 END, e.length_m DESC, e.id LIMIT 4800""",
                            (*params, zoom, zoom))
    for row in road_rows:
        yield "roads", row["id"], row["name"], row["road_class"], (
            '{"type":"LineString","coordinates":' + row["geometry"] + "}")
    if zoom >= 13:
        result = storage.spatial(db, "pois", [west, south, east, north], limit=600)
        for row in result["rows"]:
            yield "pois", row["id"], row["name"], row["category"], storage.encode_json(
                {"type": "Point", "coordinates": [row["lon"], row["lat"]]})


def feature_array(db, bounds, *, zoom):
    # SQLite has validated the geometry JSON. Preserve its coordinates without a Python round trip.
    return ("[" + ",".join(
        '{"kind":"' + layer + '","name":' + storage.encode_json(name) + ',"geometry":' + geometry + "}"
        for layer, _, name, _, geometry in layer_rows(db, bounds, zoom=zoom)) + "]").encode("utf-8")


def broad_roads(db, params):
    """Keep the existing rank using indexed classes before a broad spatial join."""
    remaining = 4800
    for road_class in MAJOR:
        rows = db.execute(f"""SELECT e.id, r.name, r.road_class, json(e.geometry) AS geometry
            FROM roads r CROSS JOIN edges e ON e.road_id=r.id
            CROSS JOIN edges_rtree i ON i.id=e.id
            WHERE r.road_class=? AND {INTERSECTS} AND {OPPOSITE}
            ORDER BY e.length_m DESC, e.id LIMIT ?""", (road_class, *params, remaining))
        for row in rows:
            yield row
            remaining -= 1
        if not remaining:
            return


def tile_bounds(z, x, y):
    n = 2 ** z
    lon = lambda col: col / n * 360 - 180
    lat = lambda row: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / n))))
    return [lon(x), lat(y + 1), lon(x + 1), lat(y)]


def clip_segment(a, b):
    x, y = a
    dx, dy = b[0] - x, b[1] - y
    start, end = 0.0, 1.0
    for slope, side in ((-dx, x), (dx, EXTENT - x), (-dy, y), (dy, EXTENT - y)):
        if slope < 0:
            start = max(start, side / slope)
        elif slope > 0:
            end = min(end, side / slope)
        elif side < 0:
            return None
        if start > end:
            return None
    return (round(x + start * dx), round(y + start * dy)), (round(x + end * dx), round(y + end * dy))


def clip_line(points):
    lines = []
    for a, b in zip(points, points[1:]):
        pair = clip_segment(a, b)
        if pair is None or pair[0] == pair[1]:
            continue
        if lines and lines[-1][-1] == pair[0]:
            lines[-1].append(pair[1])
        else:
            lines.append(list(pair))
    return lines


def clip_ring(points, exterior):
    result = points[:-1]
    for axis, boundary, sign in ((0, 0, 1), (0, EXTENT, -1), (1, 0, 1), (1, EXTENT, -1)):
        if not result:
            break
        old, result = result, []
        previous = old[-1]
        for point in old:
            inside = (point[axis] - boundary) * sign >= 0
            if inside != ((previous[axis] - boundary) * sign >= 0):
                other = 1 - axis
                ratio = (boundary - previous[axis]) / (point[axis] - previous[axis])
                cross = [0, 0]
                cross[axis] = boundary
                cross[other] = previous[other] + ratio * (point[other] - previous[other])
                result.append(tuple(cross))
            if inside:
                result.append(point)
            previous = point
    cleaned = []
    for point in result:
        pixel = tuple(map(round, point))
        if not cleaned or pixel != cleaned[-1]:
            cleaned.append(pixel)
    if len(cleaned) > 1 and cleaned[0] == cleaned[-1]:
        cleaned.pop()
    area = sum(a * d - c * b for (a, b), (c, d) in zip(cleaned, cleaned[1:] + cleaned[:1]))
    if len(cleaned) < 3 or not area:
        return None
    return cleaned if (area > 0) == exterior else list(reversed(cleaned))


def project(geometry, z, x, y):
    def xy(point):
        lon, lat = point
        col, row = mercator(lon, lat, z)
        return (col - x) * EXTENT, (row - y) * EXTENT

    coords = geometry["coordinates"]
    kind = geometry["type"]
    if kind == "Point":
        point = xy(coords)
        return 1, [[tuple(map(round, point))]] if all(0 <= value < EXTENT for value in point) else []
    if kind == "LineString":
        return 2, clip_line([xy(point) for point in coords])
    polygons = [coords] if kind == "Polygon" else coords
    paths = []
    for polygon in polygons:
        outer = clip_ring([xy(point) for point in polygon[0]], True)
        if outer:
            paths.append(outer)
            for ring in polygon[1:]:
                hole = clip_ring([xy(point) for point in ring], False)
                if hole:
                    paths.append(hole)
    return 3, paths


def pbf(features, z, x, y):
    from offline_sources import field, varint

    layers_out = {layer: bytearray() for layer in LAYERS}
    values = {layer: {} for layer in LAYERS}
    for layer, identifier, name, label, geometry in features:
        kind, paths = project(geometry, z, x, y)
        if not paths:
            continue
        px, py = 0, 0
        commands = []
        for path in paths:
            commands.append(9)
            for index, (tx, ty) in enumerate(path):
                if index == 1:
                    commands.append((len(path) - 1) * 8 + 2)
                commands.extend(((tx - px) * 2 if tx >= px else (px - tx) * 2 - 1,
                                 (ty - py) * 2 if ty >= py else (py - ty) * 2 - 1))
                px, py = tx, ty
            if kind == 3:
                commands.append(15)
        attrs = []
        for index, value in enumerate((name, label)):
            if value:
                attrs.extend((index, values[layer].setdefault(value, len(values[layer]))))
        item = (field(1, identifier) + field(2, b"".join(map(varint, attrs))) + field(3, kind)
                + field(4, b"".join(map(varint, commands))))
        layers_out[layer].extend(field(2, item))
    return gzip.compress(b"".join(field(3, field(15, 2) + field(1, layer) + field(5, EXTENT)
                         + layers_out[layer] + field(3, "name") + field(3, "kind")
                         + b"".join(field(4, field(1, value)) for value in values[layer]))
                        for layer in LAYERS if layers_out[layer]), mtime=0)


def render(path, z, x, y):
    bounds = tile_bounds(z, x, y)
    with storage.connection(path, readonly=True) as db:
        features = [(layer, ident, name, label, json.loads(geometry))
                    for layer, ident, name, label, geometry in layer_rows(db, bounds, zoom=z)]
        return pbf(features, z, x, y)
