"""Portable E7 coordinate delta coding for a road network snapshot."""

import base64
import gzip
import io
import json
import math
import shutil
import subprocess
from pathlib import Path

import incremental
import storage
from offline_sources import varint
from storage import InputError

SCALE = 10_000_000
MAX_VERTICES = 1_000_000


def integer(value):
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 180:
        raise InputError("路网坐标无效。")
    return round(value * SCALE)


def zigzag(value):
    return 2 * value if value >= 0 else -2 * value - 1


def pack_points(points):
    raw = bytearray()
    x = y = 0
    for lon, lat in points:
        next_x, next_y = integer(lon), integer(lat)
        if abs(next_y) > 90 * SCALE:
            raise InputError("路网纬度无效。")
        raw += varint(zigzag(next_x - x))
        raw += varint(zigzag(next_y - y))
        x, y = next_x, next_y
    return bytes(raw)


def signed_integers(raw):
    value = shift = 0
    for byte in raw:
        value |= (byte & 127) << shift
        if byte < 128:
            yield -(value // 2) - 1 if value & 1 else value // 2
            value = shift = 0
        else:
            shift += 7
            if shift > 35:
                raise InputError("路网差分编码超出范围。")
    if shift:
        raise InputError("路网差分编码被截断。")


def unpack_points(raw):
    x = y = 0
    values = iter(signed_integers(raw))
    points = []
    for dx in values:
        dy = next(values, None)
        if dy is None:
            raise InputError("路网差分坐标缺少纬度。")
        x, y = x + dx, y + dy
        if abs(x) > 180 * SCALE or abs(y) > 90 * SCALE or len(points) >= MAX_VERTICES:
            raise InputError("路网差分坐标超出范围。")
        points.append([x / SCALE, y / SCALE])
    return points


def encode_points(points):
    return base64.b64encode(pack_points(points)).decode("ascii")


def _read_refs(db, table, ids):
    ids = sorted(ids)
    rows = []
    for start in range(0, len(ids), 500):
        args = ids[start:start + 500]
        params = ",".join("?" for _ in args)
        rows.extend(dict(row) for row in db.execute(f"SELECT * FROM {table} WHERE id IN ({params}) ORDER BY id", args))
    return rows


def read_snapshot(path, bounds=None):
    with storage.connection(path, readonly=True) as db:
        db.execute("BEGIN")
        if bounds is None:
            counts = storage.catalog_counts(db)
            if counts["nodes"] + 2 * counts["edges"] > MAX_VERTICES:
                raise InputError("全库路网超过单个归档容量。请先在空间检索框选区域，再按该范围压缩。")
            cursor = db.execute("SELECT * FROM edges ORDER BY id")
        else:
            params = storage.spatial_bounds(bounds)
            cursor = storage.edge_candidates(db, params)
        edges, road_ids, node_ids = [], set(), set()
        vertex_count = 0
        for row in cursor:
            points = json.loads(row["geometry"])
            if bounds is not None and not storage.intersects_line(points, bounds):
                continue
            vertex_count += len(points)
            road_ids.add(row["road_id"])
            node_ids.update((row["from_node_id"], row["to_node_id"]))
            if vertex_count + len(node_ids) > MAX_VERTICES:
                raise InputError("所选路网超过单个归档容量，请缩小范围。")
            edges.append({**row, "geometry": points})
        if bounds is None:
            roads = [dict(row) for row in db.execute("SELECT * FROM roads ORDER BY id")]
            nodes = [dict(row) for row in db.execute("SELECT * FROM nodes ORDER BY id")]
        else:
            roads = _read_refs(db, "roads", road_ids)
            nodes = _read_refs(db, "nodes", node_ids)
            edges.sort(key=lambda row: row["id"])
        return {"roads": roads, "nodes": nodes, "edges": edges}


def make_archive(snapshot):
    before = incremental.encode(snapshot)
    if len(before) > incremental.MAX_EXPANDED:
        raise InputError("路网快照超过归档容量。")
    node_props, positions = [], []
    for row in snapshot["nodes"]:
        node_props.append({key: value for key, value in row.items() if key not in ("lon", "lat")})
        positions.append((row["lon"], row["lat"]))
    compressed_edges = []
    vertex_count = len(positions)
    delta_size = len(pack_points(positions))
    raw_positions_size = len(incremental.encode(positions))
    for edge in snapshot["edges"]:
        points = edge["geometry"]
        vertex_count += len(points)
        if vertex_count > MAX_VERTICES:
            raise InputError("路网快照最多编码 100 万个坐标点。")
        difference = pack_points(points)
        delta_size += len(difference)
        raw_positions_size += len(incremental.encode(points))
        compressed_edges.append({**edge, "geometry": base64.b64encode(difference).decode("ascii")})
    packed = {"schema": 1, "coordinates": "wgs84-e7-delta-zigzag", "node_positions": encode_points(positions),
              "nodes": node_props, "edges": compressed_edges, "roads": snapshot["roads"]}
    bundle = gzip.compress(incremental.encode(packed), mtime=0)
    return bundle, {"original_bytes": len(before), "compressed_bytes": len(bundle),
                    "coordinate_json_bytes": raw_positions_size, "coordinate_delta_bytes": delta_size,
                    "roads": len(snapshot["roads"]), "nodes": len(positions), "edges": len(compressed_edges),
                    "vertices": vertex_count, "ordinary_gzip_bytes": len(gzip.compress(before, mtime=0))}


def restore_archive(bundle):
    payload = incremental.unpack(bundle)
    if not isinstance(payload, dict) or payload.get("schema") != 1 or payload.get("coordinates") != "wgs84-e7-delta-zigzag":
        raise InputError("路网归档格式无效。")
    positions = unpack_points(base64.b64decode(payload["node_positions"], validate=True))
    nodes = payload["nodes"]
    if len(nodes) != len(positions):
        raise InputError("路网归档节点数量不一致。")
    for vertex, (lon, lat) in zip(nodes, positions):
        vertex.update(lon=lon, lat=lat)
    count = len(nodes)
    for edge in payload["edges"]:
        edge["geometry"] = unpack_points(base64.b64decode(edge["geometry"], validate=True))
        count += len(edge["geometry"])
        if count > MAX_VERTICES:
            raise InputError("路网归档坐标点超出范围。")
    return {key: payload[key] for key in ("roads", "nodes", "edges")}


def tile_archive(path: Path, *, buffer=True, codec="gzip"):
    """Compress the standard MBTiles for transfer without changing its contents."""
    if codec == "zstd":
        executable = shutil.which("zstd")
        if not executable:
            raise InputError("未找到 zstd 命令。可使用 gzip。")
        try:
            packed = subprocess.run([executable, "-q", "-3", "-c", "--", str(path.resolve())],
                                    capture_output=True, check=True, timeout=40,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (subprocess.SubprocessError, OSError) as exc:
            raise InputError("zstd 瓦片包压缩失败。") from exc
        return packed if buffer else len(packed)
    if codec != "gzip":
        raise InputError("压缩格式须为 gzip 或 zstd。")
    with path.open("rb") as source:
        if buffer:
            target = io.BytesIO()
        else:
            target = ByteCounter()
        with gzip.GzipFile(fileobj=target, mode="wb", mtime=0) as zipped:
            shutil.copyfileobj(source, zipped)
        return target.getvalue() if buffer else target.size


class ByteCounter:
    def __init__(self):
        self.size = 0

    def write(self, chunk):
        self.size += len(chunk)
        return len(chunk)
