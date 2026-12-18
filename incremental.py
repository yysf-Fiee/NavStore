"""Versioned, content-addressed MBTiles patches. XYZ input is stored as TMS."""

import argparse
import base64
import gzip
import hashlib
import http.client
import io
import json
import re
import struct
import urllib.request
from contextlib import closing
from pathlib import Path

import offline_tiles as tiles
from storage import InputError, transaction

MAX_TRANSFER = 32 * 1024 * 1024
MAX_EXPANDED = 48 * 1024 * 1024
SHA256 = re.compile(r"[0-9a-f]{64}")
LAYOUT = ("format", "bounds", "minzoom", "maxzoom")
EDITABLE_METADATA = ("attribution", "description", "json")
SELECT_TILES = "SELECT zoom_level,tile_column,tile_row,tile_data FROM tiles"
BY_ADDRESS = " WHERE zoom_level=? AND tile_column=? AND tile_row=?"


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True,
                      allow_nan=False).encode("utf-8")


def unpack(data, limit=MAX_EXPANDED):
    if not data or len(data) > MAX_TRANSFER:
        raise InputError("压缩包大小超出范围。")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise InputError("压缩包展开后超过限制。")
        return json.loads(raw)
    except (OSError, EOFError, ValueError, RecursionError) as exc:
        raise InputError("压缩包内容损坏或超出限制。") from exc


def index(db):
    found = {}
    total = 0
    for z, x, y, payload in db.execute(SELECT_TILES):
        address((z, x, y))
        total += len(payload)
        if len(found) >= tiles.MAX_TILES or total > tiles.MAX_PACK_DATA:
            raise InputError("MBTiles 超出单包范围。")
        if (z, x, y) in found:
            raise InputError("MBTiles 包含重复瓦片地址。")
        found[(z, x, y)] = (hashlib.sha256(payload).digest(), len(payload))
    return found


def fingerprint(entries):
    digest = hashlib.sha256()
    for key, (payload_hash, _) in sorted(entries.items()):
        digest.update(struct.pack(">III", *key))
        digest.update(payload_hash)
    return digest.hexdigest()


def address(value):
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        raise InputError("差量地址须为三元组。")
    # XYZ and TMS use the same integer domain even though the Y direction differs.
    tiles.slippy(*value)
    return tuple(value)


def payload_at(db, key):
    row = db.execute(SELECT_TILES + BY_ADDRESS, key).fetchone()
    return row[3] if row else None


def produce(before_meta, after_meta, old, put, remove):
    if any(before_meta.get(key) != after_meta.get(key) for key in LAYOUT):
        raise InputError("差量的格式、范围与缩放级别必须一致。")
    if not before_meta.get("version") or not after_meta.get("version") or before_meta["version"] == after_meta["version"]:
        raise InputError("差量起始与目标须为不同版本。")
    new = dict(old)
    for key in remove:
        new.pop(key)
    operations = []
    for key, payload in sorted(put.items()):
        payload = tiles.normalize_tile(payload, after_meta["format"])
        new[key] = (hashlib.sha256(payload).digest(), len(payload))
        operations.append([*key, base64.b64encode(payload).decode("ascii")])
    doc = {
        "schema": 1, "base": before_meta["version"], "target": after_meta["version"],
        "layout": {key: after_meta[key] for key in LAYOUT}, "before": fingerprint(old),
        "after": fingerprint(new), "delete": sorted(remove), "put": operations,
        "metadata": {key: after_meta[key] for key in EDITABLE_METADATA if key in after_meta},
        "full_payload_bytes": sum(size for _, size in new.values()),
    }
    raw = encode(doc)
    if len(raw) > MAX_EXPANDED:
        raise InputError("差量更新大小超过限制。")
    bundle = gzip.compress(raw, mtime=0)
    if len(bundle) > MAX_TRANSFER:
        raise InputError("差量更新压缩后超过限制。")
    return bundle


def compare_files(base, target):
    """Publisher-side diff. Devices only receive this archive."""
    with closing(tiles.connect(base, True)) as old_db, closing(tiles.connect(target, True)) as new_db:
        old, new = index(old_db), index(new_db)
        changes = {key: payload_at(new_db, key) for key, record in new.items() if old.get(key) != record}
        return produce(tiles.metadata(old_db), tiles.metadata(new_db), old, changes, old.keys() - new.keys())


def apply(db, bundle, expected_version, target_version):
    doc = unpack(bundle)
    if not isinstance(doc, dict) or doc.get("schema") != 1 or (
        (doc.get("base"), doc.get("target")) != (expected_version, target_version)
    ):
        raise InputError("差量包的版本或格式与请求不一致。")
    before = tiles.metadata(db)
    if before.get("version") != expected_version or doc.get("layout") != {key: before.get(key) for key in LAYOUT}:
        raise InputError("差量包的基准版本或瓦片范围不匹配。")
    removed, updated, metadata = doc.get("delete"), doc.get("put"), doc.get("metadata")
    if not isinstance(removed, list) or not isinstance(updated, list) or len(removed) + len(updated) > tiles.MAX_TILES * 2:
        raise InputError("差量包的操作列表无效。")
    if not isinstance(metadata, dict) or any(
        key not in EDITABLE_METADATA or not isinstance(value, str) or len(value) > 65536
        for key, value in metadata.items()
    ):
        raise InputError("差量元数据无效。")
    if before["format"] == "pbf":
        try:
            layers = json.loads(metadata.get("json", "")).get("vector_layers")
            if not isinstance(layers, list):
                raise ValueError()
        except (ValueError, AttributeError) as exc:
            raise InputError("PBF 差量须包含合法的矢量图层元数据。") from exc
    for key in ("before", "after"):
        if not isinstance(doc.get(key), str) or not SHA256.fullmatch(doc[key]):
            raise InputError("差量包的校验摘要无效。")
    with transaction(db):
        old = index(db)
        if fingerprint(old) != doc["before"]:
            raise InputError("基准瓦片校验失败。")
        touched = set()
        for item in removed:
            key = address(item)
            if key not in old or key in touched:
                raise InputError("差量包包含无效或重复的删除操作。")
            touched.add(key)
            db.execute("DELETE FROM tiles" + BY_ADDRESS, key)
        for item in updated:
            if not isinstance(item, list) or len(item) != 4 or not isinstance(item[3], str):
                raise InputError("差量包包含无效的写入操作。")
            key = address(item[:3])
            if key in touched:
                raise InputError("差量包包含重复的瓦片地址。")
            touched.add(key)
            payload = tiles.normalize_tile(base64.b64decode(item[3], validate=True), before["format"])
            db.execute("INSERT OR REPLACE INTO tiles VALUES (?,?,?,?)", (*key, payload))
        after = index(db)
        if not after or fingerprint(after) != doc["after"] or sum(size for _, size in after.values()) != doc["full_payload_bytes"]:
            raise InputError("目标瓦片校验失败，已回滚。")
        db.execute("UPDATE metadata SET value=? WHERE name='version'", (target_version,))
        db.executemany("DELETE FROM metadata WHERE name=?", ((key,) for key in EDITABLE_METADATA))
        db.executemany("INSERT INTO metadata VALUES (?,?)", metadata.items())
    tile_changes = []
    for key in touched:
        if old.get(key) == after.get(key):
            continue
        # MBTiles and the patch store TMS rows; the map consumes north-down XYZ.
        z, x, y = tiles.slippy(*key)
        kind = "delete" if key not in after else "replace" if key in old else "add"
        tile_changes.append({"z": z, "x": x, "y": y, "kind": kind})
    tile_changes.sort(key=lambda tile: (tile["z"], tile["x"], tile["y"]))
    return {"changes": len(tile_changes), "tile_changes": tile_changes,
            "tile_count": len(after), "full_payload_bytes": doc["full_payload_bytes"]}


def download(url, expected_hash, progress):
    # Use the same source rules and safe redirect policy as full tile acquisition.
    from offline_sources import SafeRedirect, validate_url

    validate_url(url)
    request = urllib.request.Request(url, headers={"Accept-Encoding": "identity", "User-Agent": "NavStore/3.0"})
    try:
        with urllib.request.build_opener(SafeRedirect()).open(request, timeout=8) as response:
            validate_url(response.geturl())
            declared = int(response.headers.get("Content-Length") or 0)
            if response.status != 200 or not 0 <= declared <= MAX_TRANSFER:
                raise InputError("差量源响应状态或长度无效。")
            output = bytearray()
            while chunk := response.read(64 * 1024):
                output.extend(chunk)
                if len(output) > MAX_TRANSFER:
                    raise InputError("差量包超过传输限制。")
                progress(len(output), declared)
            if declared and declared != len(output):
                raise InputError("差量下载中断。")
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise InputError(f"获取差量失败。{exc}") from exc
    if hashlib.sha256(output).hexdigest() != expected_hash:
        raise InputError("下载的差量包 SHA-256 校验失败。")
    return bytes(output)


def main():
    parser = argparse.ArgumentParser(description="从同范围的两个 MBTiles 文件生成差量包。")
    parser.add_argument("base", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bundle = compare_files(args.base, args.target)
    with args.output.open("xb") as file:
        file.write(bundle)
    doc = unpack(bundle)
    print(json.dumps({"bytes": len(bundle), "sha256": hashlib.sha256(bundle).hexdigest(),
                      "from": doc["base"], "base_hash": doc["before"], "to": doc["target"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
