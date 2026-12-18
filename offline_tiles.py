"""MBTiles 1.3 storage and Web Mercator tile geometry."""

import gzip
import json
import math
import sqlite3
import struct
import zlib
from contextlib import closing
from pathlib import Path

from storage import InputError, transaction

MAX_LAT = 85.0511287798066
MAX_TILES = 4096
MAX_PAYLOAD = 5 * 1024 * 1024
MAX_PACK_DATA = 256 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def bbox(raw):
    if not isinstance(raw, (tuple, list)) or len(raw) != 4:
        raise InputError("选择区域需要西、南、东、北四个坐标。")
    if any(type(item) not in (float, int) or not -180 <= item <= 180 for item in raw):
        raise InputError("请输入有效的经纬度。")
    w, s, e, n = raw
    if not (w < e and -MAX_LAT <= s < n <= MAX_LAT):
        raise InputError("区域必须具有面积，纬度限于 ±85.05112878°。跨日界线的范围请分开选择。")
    return tuple(float(x) for x in raw)


def mercator(lon, lat, z):
    scale = 1 << z
    return ((lon + 180) / 360 * scale,
            (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * scale)


def slippy(z, x, y):
    if type(z) is not int or not 0 <= z <= 22 or any(
        type(value) is not int or not 0 <= value < (1 << z) for value in (x, y)
    ):
        raise InputError("XYZ 瓦片坐标超出范围。")
    return z, x, (1 << z) - 1 - y


def tile_plan(bounds, low, high):
    if type(low) is not int or type(high) is not int or not 0 <= low <= high <= 22:
        raise InputError("缩放范围须为 0 至 22 的整数。")
    w, s, e, n = bbox(bounds)
    ranges, count = [], 0
    for z in range(low, high + 1):
        x0, y0 = mercator(w, n, z)
        x1, y1 = mercator(e, s, z)
        limit = (1 << z) - 1
        start_x, start_y = max(0, min(limit, math.floor(x0))), max(0, min(limit, math.floor(y0)))
        end_x = max(start_x, min(limit, math.ceil(x1) - 1))
        end_y = max(start_y, min(limit, math.ceil(y1) - 1))
        count += (end_x - start_x + 1) * (end_y - start_y + 1)
        if count > MAX_TILES:
            raise InputError(f"单包最多 {MAX_TILES:,} 张瓦片。请缩小选区或降低最高缩放级别。")
        ranges.append((z, start_x, start_y, end_x, end_y))
    return [(z, x, y) for z, x0, y0, x1, y1 in ranges
            for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]


def normalize_tile(payload, tile_format):
    if not payload or len(payload) > MAX_PAYLOAD:
        raise InputError("瓦片为空或超过 5 MiB。")
    if tile_format == "png":
        if not (len(payload) >= 45 and payload.startswith(PNG_SIGNATURE) and payload[12:16] == b"IHDR"
                and payload.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
            raise InputError("瓦片源返回的内容不是完整 PNG。")
        width, height = struct.unpack_from(">II", payload, 16)
        if not 1 <= width <= 4096 or not 1 <= height <= 4096:
            raise InputError("PNG 瓦片尺寸超出范围。")
        return payload
    if tile_format != "pbf":
        raise InputError("瓦片格式须为 PNG 或 PBF。")
    if not payload.startswith(b"\x1f\x8b"):
        if payload[:1] != b"\x1a":
            raise InputError("瓦片源返回的内容无法识别为 MVT。")
        normalized = gzip.compress(payload, mtime=0)
        if len(normalized) > MAX_PAYLOAD:
            raise InputError("压缩后的瓦片超过 5 MiB。")
        return normalized
    try:
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        decoded = decoder.decompress(payload, MAX_PAYLOAD + 1)
        if (len(decoded) > MAX_PAYLOAD or not decoder.eof or decoder.unused_data
                or (decoded and decoded[:1] != b"\x1a")):
            raise InputError("PBF 瓦片压缩内容不完整或超出限制。")
    except zlib.error as exc:
        raise InputError("PBF 瓦片的 gzip 数据损坏。") from exc
    return payload


def connect(path, readonly=False):
    mode = "ro" if readonly else "rwc"
    return sqlite3.connect(path.resolve().as_uri() + f"?mode={mode}",
                           uri=True, isolation_level=None, timeout=3)


def package_metadata(job, source):
    bounds = json.loads(job["bounds"])
    w, s, e, n = bounds
    low, high = job["minzoom"], job["maxzoom"]
    values = {
        "name": job["name"], "format": source["format"], "version": source["version"],
        "description": source["name"], "attribution": source["attribution"], "type": "baselayer",
        "bounds": ",".join(map(str, bounds)), "center": f"{(w + e) / 2},{(s + n) / 2},{high}",
        "minzoom": str(low), "maxzoom": str(high), "navstore_download": job["download"],
    }
    if source["format"] == "pbf":
        layers = []
        for layer in source["vector_layers"]:
            start, end = max(low, layer.get("minzoom", low)), min(high, layer.get("maxzoom", high))
            if start <= end:
                layers.append({**layer, "minzoom": start, "maxzoom": end})
        values["json"] = json.dumps({"vector_layers": layers}, ensure_ascii=False)
    return values


def open_partial(path, job, source):
    db = connect(path)
    try:
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='metadata'").fetchone():
            if metadata(db).get("navstore_download") != job["download"]:
                raise InputError("未完成文件与下载任务不匹配。")
            return db
        values = package_metadata(job, source)
        with transaction(db):
            db.execute("CREATE TABLE metadata (name TEXT NOT NULL PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("""
                CREATE TABLE tiles (
                    zoom_level INTEGER NOT NULL, tile_column INTEGER NOT NULL,
                    tile_row INTEGER NOT NULL, tile_data BLOB NOT NULL,
                    PRIMARY KEY (zoom_level, tile_column, tile_row)
                ) WITHOUT ROWID
            """)
            db.executemany("INSERT INTO metadata VALUES (?, ?)", values.items())
        return db
    except BaseException:
        db.close()
        raise


def metadata(db):
    return dict(db.execute("SELECT name, value FROM metadata"))


def progress(db):
    return db.execute("SELECT count(*), coalesce(sum(length(tile_data)), 0) FROM tiles").fetchone()


def completed(path, download):
    if not path.is_file():
        return False
    with closing(connect(path, readonly=True)) as db:
        data = metadata(db)
        return data.get("navstore_download") == download and data.get("navstore_complete") == "1"


def read_tile(path, z, x, y):
    with closing(connect(path, readonly=True)) as db:
        row = db.execute("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                         slippy(z, x, y)).fetchone()
    return row[0] if row else None


def file_size(path: Path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0
