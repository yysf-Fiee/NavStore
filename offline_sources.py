"""Versioned tile sources. The bundled dataset needs no network service."""

import gzip
import hashlib
import http.client
import json
import re
import string
import struct
import zlib
from contextlib import closing
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from offline_tiles import MAX_PAYLOAD, PNG_SIGNATURE, bbox, mercator
import offline_tiles as tiles
import osm_map
from storage import ROOT, InputError, connection

CITY = [114.285, 30.492, 114.438, 30.621]
PRESETS = [
    {"name": "武汉 · 珞珈山周边", "bounds": [114.35, 30.528, 114.373, 30.547], "minzoom": 13, "maxzoom": 16},
    {"name": "武汉 · 城区", "bounds": CITY, "minzoom": 12, "maxzoom": 15},
    {"name": "武汉 · 东湖西南", "bounds": [114.355, 30.534, 114.402, 30.578], "minzoom": 13, "maxzoom": 15},
]
HUBEI_PRESETS = [
    {"name": "湖北省 · 全省概览", "minzoom": 6, "maxzoom": 9},
    {"name": "武汉 · 珞珈山周边", "bounds": PRESETS[0]["bounds"], "minzoom": 13, "maxzoom": 16},
    {"name": "宜昌 · 城区", "bounds": [111.25, 30.66, 111.4, 30.76], "minzoom": 12, "maxzoom": 15},
    {"name": "襄阳 · 城区", "bounds": [112.08, 31.98, 112.22, 32.13], "minzoom": 12, "maxzoom": 15},
]
ATTRIBUTION = "© OpenStreetMap contributors · ODbL 1.0"
LAYERS = [{"id": "wuhan_pois", "fields": {"name": "String", "category": "String"}, "minzoom": 12, "maxzoom": 17}]
DEMO_VERSIONS = ["1.0", "2.0", "3.0"]
VERSION_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")
POINTS = json.loads((ROOT / "examples" / "osm-wuhan-pois.json").read_text(encoding="utf-8"))
FEATURED_ID = next(i for i, point in enumerate(POINTS, 1) if point["name"] == "武汉大学档案馆")


def validate_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise InputError("瓦片源 URL 无效。")
    url = urlsplit(value)
    if not url.hostname or url.username is not None or url.fragment:
        raise InputError("瓦片源 URL 须包含主机名，且不得含凭据或片段。")
    host = url.hostname.lower().rstrip(".")
    if url.scheme != "https" and not (url.scheme == "http" and host in {"127.0.0.1", "localhost", "::1"}):
        raise InputError("远程瓦片源使用 HTTPS，本机测试可使用 HTTP。")
    if host in {"openstreetmap.org", "tile.openstreetmap.org", "vector.openstreetmap.org"} or host.endswith(
        (".tile.openstreetmap.org", ".vector.openstreetmap.org")
    ):
        raise InputError("OpenStreetMap 公共瓦片端点不支持离线批量下载。请选择有下载授权的源。")
    return value


class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_bytes(url, limit):
    validate_url(url)
    req = Request(url, headers={"User-Agent": "NavStore/2.0 (offline package manager)",
                                "Accept-Encoding": "identity"})
    with build_opener(SafeRedirect()).open(req, timeout=8) as response:
        validate_url(response.geturl())
        if response.status != 200:
            raise InputError(f"瓦片源返回 HTTP {response.status}。")
        payload = response.read(limit + 1)
        if len(payload) > limit:
            raise InputError("瓦片源响应超出单次大小限制。")
        size = response.headers.get("Content-Length")
        if size is not None and len(payload) != int(size):
            raise InputError("源响应中断，已下载的瓦片保留。")
        return payload


def template_url(template, version, z, x, y):
    if not isinstance(template, str):
        raise InputError("清单需要 tiles URL 模板。")
    parts = list(string.Formatter().parse(template))
    names = {name for _, name, _, _ in parts if name is not None}
    if names != {"version", "z", "x", "y"} or any(spec or conversion for _, _, spec, conversion in parts):
        raise InputError("瓦片 URL 模板须包含 {version}、{z}、{x}、{y}。")
    return validate_url(template.format(version=version, z=z, x=x, y=y))


def validate_source(source, source_id):
    if not isinstance(source, dict):
        raise InputError("瓦片源清单须为 JSON 对象。")
    if source.get("format") not in ("png", "pbf"):
        raise InputError("瓦片源须声明 png 或 pbf 格式。")
    if not isinstance(source.get("version"), str) or not VERSION_PATTERN.fullmatch(source["version"]):
        raise InputError("瓦片源 version 须为字母、数字、点、下划线或短横线。")
    if type(source.get("minzoom")) is not int or type(source.get("maxzoom")) is not int or not (
        0 <= source["minzoom"] <= source["maxzoom"] <= 22
    ):
        raise InputError("瓦片源缩放范围无效。")
    for name in ("name", "attribution"):
        if not isinstance(source.get(name), str) or not 1 <= len(source[name].strip()) <= 500:
            raise InputError(f"瓦片源须声明 {name}。")
    visual_bounds = list(bbox(source.get("bounds")))
    template_url(source.get("tiles"), source["version"], 0, 0, 0)
    layers = source.get("vector_layers", [])
    if source["format"] == "pbf" and (not isinstance(layers, list) or not layers or any(
        not isinstance(layer, dict) or not isinstance(layer.get("id"), str) or not layer.get("id")
        or not isinstance(layer.get("fields"), dict)
        or type(layer.get("minzoom", 0)) is not int or type(layer.get("maxzoom", 22)) is not int
        or not 0 <= layer.get("minzoom", 0) <= layer.get("maxzoom", 22) <= 22 for layer in layers
    )):
        raise InputError("PBF 源须提供 vector_layers，每层包含 id 和 fields。")
    deltas = source.get("deltas", [])
    if not isinstance(deltas, list) or len(deltas) > 64:
        raise InputError("差量清单无效。")
    for entry in deltas:
        if not isinstance(entry, dict) or any(not isinstance(entry.get(key), str) for key in ("from", "base_hash", "sha256", "url")):
            raise InputError("差量描述须包含 from、base_hash、sha256 和 url。")
        if not VERSION_PATTERN.fullmatch(entry["from"]) or any(
            not re.fullmatch(r"[0-9a-f]{64}", entry[key]) for key in ("base_hash", "sha256")
        ):
            raise InputError("差量版本或 SHA-256 不正确。")
        validate_url(entry["url"])
    return {**{key: source[key] for key in ("name", "attribution", "version", "format", "minzoom", "maxzoom", "tiles")},
            "provider": "http", "id": source_id, "bounds": visual_bounds,
            "vector_layers": layers if source["format"] == "pbf" else [], "presets": [], "points": [],
            "versions": [source["version"]], "deltas": deltas}


RELEASE_DIR = ROOT / "releases" / "luojiashan"
LUOJIASHAN = "wuhan-osm-luojiashan"


def read_release_delta(entry, progress):
    path = RELEASE_DIR / "r1-r2.delta.gz"
    total = path.stat().st_size
    data = bytearray()
    with path.open("rb") as stream:
        while chunk := stream.read(64 * 1024):
            data.extend(chunk)
            progress(len(data), total)
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise InputError("珞珈山差量文件校验失败。")
    return bytes(data)


class Sources:
    def __init__(self, config=None, *, osm_path=None, fixtures=True):
        self.remote = {}
        self.fixtures = fixtures
        self.osm_path = osm_path
        self.osm = None
        if osm_path and osm_path.is_file():
            with connection(osm_path, readonly=True) as db:
                self.osm = osm_map.overview(db)
        self.province = self.osm is not None and self.osm.get("region") == "hubei"
        self.osm_id = "hubei-osm-pbf" if self.province else "wuhan-osm-pbf"
        self.osm_label = "湖北省 OpenStreetMap · 矢量" if self.province else "武汉 OpenStreetMap · 矢量"
        # The desktop bundle ships only the Hubei database and intentionally
        # omits the small Luojiashan sample fixtures.  Hubei never lists that
        # sample source, so its missing manifest must not prevent startup.
        self.release = None
        if self.osm and not self.province:
            manifest = RELEASE_DIR / "manifest.json"
            if manifest.is_file():
                self.release = json.loads(manifest.read_text(encoding="utf-8"))
        if config is not None:
            raw = json.loads(config.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict) or not isinstance(raw.get("sources"), list) or len(raw["sources"]) > 8:
                raise InputError("源配置需包含 sources 列表，最多 8 个远程源。")
            for item in raw["sources"]:
                if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not re.fullmatch(
                    r"[a-z0-9_-]{1,40}", item["id"]
                ) or item["id"] in self.remote or item["id"].startswith(("wuhan-", "hubei-")):
                    raise InputError("瓦片源配置包含无效或重复的 id。")
                self.remote[item["id"]] = validate_url(item.get("manifest"))

    def catalog(self):
        local = []
        if self.osm:
            local = [{"id": self.osm_id, "name": self.osm_label, "local": True}]
            if self.release and not self.province:
                local.append({"id": LUOJIASHAN, "name": self.release["name"], "local": True})
        elif self.fixtures:
            local = [{"id": f"wuhan-{fmt}", "name": f"武汉兴趣点 · {fmt.upper()}", "local": True}
                     for fmt in ("png", "pbf")]
        return local + [
            {"id": sid, "name": sid, "local": False} for sid in self.remote
        ]

    def get(self, source_id, version=None):
        if self.release and source_id == LUOJIASHAN:
            release = self.release
            first, latest = release["versions"]
            if version is not None and version not in release["versions"]:
                raise InputError("未知的珞珈山发布版本。")
            preset = {key: release[key] for key in ("name", "bounds", "minzoom", "maxzoom")}
            return {**preset, "id": LUOJIASHAN, "provider": "bundled", "format": "pbf", "real": True,
                    "version": version or latest, "versions": [first, latest], "initial_version": first,
                    "presets": [preset], "fixed_selection": True, "points": [],
                    "attribution": release["attribution"], "vector_layers": release["vector_layers"],
                    "deltas": [release["delta"]] if version != first else []}
        if self.osm and source_id == self.osm_id:
            latest = self.osm["snapshot"]
            if version is not None and version != latest:
                raise InputError("本机仅保留该数据集的当前 OSM 快照。")
            bounds = self.osm["bounds"]
            minzoom = 6 if self.province else 12
            presets = ([{**HUBEI_PRESETS[0], "bounds": bounds}, *HUBEI_PRESETS[1:]] if self.province else
                       [{**preset, "bounds": bounds} if preset["bounds"] == CITY else preset for preset in PRESETS])
            w, s, e, n = bounds
            return {"id": source_id, "provider": "local", "real": True,
                    "name": self.osm_label, "version": latest, "versions": [latest],
                    "format": "pbf", "bounds": bounds, "minzoom": minzoom, "maxzoom": 17,
                    "presets": [p for p in presets if w <= p["bounds"][0] < p["bounds"][2] <= e
                                and s <= p["bounds"][1] < p["bounds"][3] <= n],
                    "attribution": self.osm["attribution"], "points": [], "vector_layers": [
                        {"id": layer, "fields": osm_map.LAYER_FIELDS, "minzoom": minzoom, "maxzoom": 17}
                        for layer in osm_map.LAYERS]}
        if self.fixtures and source_id in ("wuhan-png", "wuhan-pbf"):
            version = version or DEMO_VERSIONS[-1]
            if version not in DEMO_VERSIONS:
                raise InputError("未知的本地源版本。")
            fmt = source_id.split("-")[1]
            return {"id": source_id, "provider": "local", "name": f"武汉兴趣点 · {fmt.upper()}",
                    "version": version, "versions": DEMO_VERSIONS, "format": fmt, "bounds": CITY,
                    "minzoom": 12, "maxzoom": 17, "presets": PRESETS, "attribution": ATTRIBUTION,
                    "points": POINTS, "vector_layers": [
                        {**layer, "fields": {**layer["fields"], **({"release": "String"} if version != "1.0" else {})}}
                        for layer in LAYERS
                    ] if fmt == "pbf" else []}
        if not isinstance(source_id, str) or source_id not in self.remote:
            raise InputError("配置中没有此瓦片源。")
        try:
            source = validate_source(json.loads(fetch_bytes(self.remote[source_id], 256 * 1024)), source_id)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise InputError(f"读取远程源清单失败。{exc}") from exc
        if version is not None and version != source["version"]:
            raise InputError("远程清单已发布新版本，请刷新瓦片源。")
        return source

    def release_path(self, version):
        if not self.release or version not in self.release["versions"]:
            raise InputError("珞珈山发布版本不可用。")
        return RELEASE_DIR / (version + ".mbtiles")

    def fetch(self, source, z, x, y):
        if source["id"] == LUOJIASHAN:
            with closing(tiles.connect(self.release_path(source["version"]), readonly=True)) as db:
                row = db.execute("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                                 tiles.slippy(z, x, y)).fetchone()
            if row is None:
                raise InputError("该瓦片超出珞珈山发布范围。")
            return row[0]
        if source.get("real"):
            if self.osm is None or source["version"] != self.osm["snapshot"]:
                raise InputError("这个离线任务对应的 OSM 快照已不在本机。")
            return osm_map.render(self.osm_path, z, x, y)
        if source["provider"] == "local":
            return (raster_tile if source["format"] == "png" else vector_tile)(z, x, y, source["version"])
        url = source["tiles"].format(version=source["version"], z=z, x=x, y=y)
        return fetch_bytes(url, MAX_PAYLOAD)


def tile_points(z, x, y, extent):
    for index, point in enumerate(POINTS, 1):
        tx, ty = mercator(point["lon"], point["lat"], z)
        if x <= tx < x + 1 and y <= ty < y + 1:
            yield index, int((tx - x) * extent), int((ty - y) * extent), point


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def raster_tile(z, x, y, version):
    side = 256
    background = b"\xe9\xef\xdf" if version == "1.0" else b"\xe0\xed\xe9"
    grid = b"\xc5\xd5\xc2" if version == "1.0" else b"\xbd\xd7\xce"
    stripe = (grid + background * 63) * 4
    pixels = bytearray(b"".join(b"\x00" + (grid * side if j % 64 == 0 else stripe) for j in range(side)))
    for index, px, py, _ in tile_points(z, x, y, side):
        inside = b"\x9b\x46\x17" if version == "3.0" and index == FEATURED_ID else b"\x22\x69\x57"
        for row in range(max(0, py - 7), min(side, py + 8)):
            for col in range(max(0, px - 7), min(side, px + 8)):
                distance = (px - col) ** 2 + (py - row) ** 2
                if distance <= 49:
                    offset = row * (side * 3 + 1) + 1 + col * 3
                    pixels[offset:offset + 3] = inside if distance <= 32 else b"\xf9\xff\xf7"
    return (PNG_SIGNATURE + png_chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(pixels, 4)) + png_chunk(b"IEND", b""))


def varint(value):
    output = bytearray()
    while value >= 128:
        output.append((value & 127) | 128)
        value >>= 7
    output.append(value)
    return bytes(output)


def field(number, value):
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    if isinstance(value, str):
        value = value.encode("utf-8")
    return varint((number << 3) | 2) + varint(len(value)) + value


def vector_tile(z, x, y, version):
    layer = field(15, 2) + field(1, "wuhan_pois") + field(5, 4096)
    keys = ["name", "category"]
    if version != "1.0":
        keys.append("release")
    layer += b"".join(field(3, key) for key in keys)
    values = []
    for index, px, py, poi in tile_points(z, x, y, 4096):
        released = "3.0" if version == "3.0" and index == FEATURED_ID else "2.0"
        attrs = [poi["name"], poi["category"]] + ([released] if version != "1.0" else [])
        tags = b"".join(varint(key) + varint(len(values) + key) for key in range(len(attrs)))
        values.extend(attrs)
        geometry = varint(9) + varint(px << 1) + varint(py << 1)
        layer += field(2, field(1, index) + field(2, tags) + field(3, 1) + field(4, geometry))
    layer += b"".join(field(4, field(1, value)) for value in values)
    return gzip.compress(field(3, layer), mtime=0)
