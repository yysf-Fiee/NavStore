"""Preview, import and export the local POI table."""

import base64
import csv
import hashlib
import io
import json
import re
from collections import defaultdict
from pathlib import PurePath

import storage
from storage import InputError

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
DUPLICATE_DISTANCE = 0.00001
FIELDS = {
    "name": ("name", "名称", "兴趣点名称", "地点名称", "地名"),
    "category": ("category", "类别", "分类", "类型", "type"),
    "address": ("address", "地址"),
    "lon": ("lon", "lng", "longitude", "经度", "x"),
    "lat": ("lat", "latitude", "纬度", "y"),
}
REQUIRED = ("name", "category", "lon", "lat")


def load_rows(filename, content):
    if not isinstance(filename, str) or not isinstance(content, str):
        raise InputError("请选择 CSV 或点 GeoJSON 文件。")
    try:
        raw = base64.b64decode(content, validate=True)
    except ValueError as exc:
        raise InputError("文件内容无法读取。") from exc
    if not 0 < len(raw) <= MAX_BYTES:
        raise InputError("文件大小须大于 0 且不超过 5 MiB。")
    suffix = PurePath(filename).suffix.lower()
    if suffix == ".csv":
        return load_csv(raw)
    if suffix in (".geojson", ".json"):
        return load_geojson(raw)
    raise InputError("请选择 CSV 或点 GeoJSON 文件。")


def load_csv(raw):
    try:
        source = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            source = raw.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise InputError("CSV 须使用 UTF-8 或 GB18030 编码。") from exc
    try:
        reader = csv.reader(io.StringIO(source, newline=""), strict=True)
        columns = [header.strip() for header in next(reader, [])]
        if not columns or not all(columns) or len(set(columns)) != len(columns) or len(columns) > 200:
            raise InputError("CSV 首行须包含 1 至 200 个非空且不重复的列名。")
        rows = []
        while True:
            line = reader.line_num + 1
            cells = next(reader, None)
            if cells is None:
                break
            if any(cell.strip() for cell in cells):
                data = dict(zip(columns, cells)) if len(cells) == len(columns) else None
                rows.append((line, data, None, "列数与表头不一致" if data is None else ""))
                if len(rows) > MAX_ROWS:
                    raise InputError("单次最多导入 2,000 条兴趣点。")
    except csv.Error as exc:
        raise InputError("CSV 格式有误，请检查分隔符或引号。") from exc
    return columns, rows, False


def load_geojson(raw):
    try:
        source = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise InputError("GeoJSON 须为有效的 UTF-8 JSON 文件。") from exc
    if not isinstance(source, dict) or source.get("type") not in ("FeatureCollection", "Feature"):
        raise InputError("GeoJSON 须为 FeatureCollection 或单个 Feature。")
    if (crs := source.get("crs")) is not None:
        properties = crs.get("properties") if isinstance(crs, dict) and crs.get("type") == "name" else None
        name = properties.get("name") if isinstance(properties, dict) else None
        if not isinstance(name, str) or not re.fullmatch(
            r"(?:EPSG:4326|urn:ogc:def:crs:EPSG:[^:]*:4326|https?://www\.opengis\.net/def/crs/EPSG/0/4326|"
            r"CRS84|urn:ogc:def:crs:OGC:[^:]*:CRS84|https?://www\.opengis\.net/def/crs/OGC/[^/]+/CRS84)",
            name, re.IGNORECASE
        ):
            raise InputError("请先将 GeoJSON 转为采用 WGS 84 经纬度的标准 GeoJSON。")
    features = source.get("features") if source["type"] == "FeatureCollection" else [source]
    if not isinstance(features, list) or not 1 <= len(features) <= MAX_ROWS:
        raise InputError("单次可导入 1 至 2,000 条 GeoJSON 要素。")
    columns = set()
    rows = []
    for index, feature in enumerate(features, 1):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            rows.append((index, None, None, "要素格式不正确"))
            continue
        properties = feature.get("properties")
        properties = {} if properties is None else properties
        if not isinstance(properties, dict):
            rows.append((index, None, None, "properties 须为对象"))
            continue
        columns.update(properties)
        geometry = feature.get("geometry")
        coords = geometry.get("coordinates") if isinstance(geometry, dict) and geometry.get("type") == "Point" else None
        issue = "" if isinstance(coords, list) and len(coords) in (2, 3) else "须为带有效坐标的 Point"
        rows.append((index, properties, coords, issue))
    if len(columns) > 200:
        raise InputError("GeoJSON 最多支持 200 个属性列。")
    return sorted(columns), rows, True


def field_mapping(columns, requested, from_geometry):
    fields = {name: aliases for name, aliases in FIELDS.items() if not from_geometry or name not in ("lon", "lat")}
    if requested is None:
        by_name = {column.casefold(): column for column in columns}
        return {name: next((by_name[alias] for alias in aliases if alias in by_name), "")
                for name, aliases in fields.items()}
    if not isinstance(requested, dict) or set(requested) != set(fields):
        raise InputError("字段映射不完整，请重新选择文件。")
    if any(value != "" and value not in columns for value in requested.values()):
        raise InputError("字段映射包含未知的列。")
    return requested


def mapped_values(db, properties, coords, mapping):
    values = {name: properties.get(column) for name, column in mapping.items() if column}
    if coords is None:
        try:
            values.update(lon=float(values["lon"]), lat=float(values["lat"]))
        except (TypeError, ValueError) as exc:
            raise InputError("经度、纬度须为有效的数字。") from exc
    else:
        values.update(lon=coords[0], lat=coords[1])
    for name in ("name", "category"):
        if not isinstance(values.get(name), str) or not values[name].strip():
            raise InputError(f"{'名称' if name == 'name' else '类别'}不能为空且须为文本。")
    if values.get("address") is None:
        values.pop("address", None)
    return storage.prepare_values(db, "pois", values)


def analyze(db, filename, content, requested, expected=None, *, write=False):
    columns, rows, from_geometry = load_rows(filename, content)
    if not rows:
        raise InputError("文件中没有可读取的数据行。")
    mapping = field_mapping(columns, requested, from_geometry)
    ready = all(mapping.get(field) for field in REQUIRED if field in mapping)
    required_columns = [column for field, column in mapping.items() if field in REQUIRED]
    ready = ready and len(set(required_columns)) == len(required_columns)
    accepted, skipped, preview = [], [], []
    seen = defaultdict(list)
    tolerance = DUPLICATE_DISTANCE
    for index, properties, coords, issue in rows:
        item = {"line": index, "status": "未检查"}
        if ready:
            try:
                if issue:
                    raise InputError(issue)
                values = mapped_values(db, properties, coords, mapping)
            except InputError as exc:
                issue = str(exc)
                item.update(status="无效", issue=issue)
            else:
                name, lon, lat = (values[key] for key in ("name", "lon", "lat"))
                item.update(values, status="可导入")
                box = [max(-180, lon - tolerance), max(-90, lat - tolerance),
                       min(180, lon + tolerance), min(90, lat + tolerance)]
                existing = next((row["id"] for row in storage.poi_matches(db, box)
                                 if row["name"].casefold() == name.casefold()), None)
                earlier = next((line for line, x, y in seen[name.casefold()]
                                if abs(lon - x) <= tolerance and abs(lat - y) <= tolerance), None)
                if existing is not None or earlier is not None:
                    detail = f"库中记录 #{existing}" if existing is not None else f"文件中第 {earlier} 项"
                    item.update(status="疑似重复", issue=detail)
                else:
                    accepted.append(values)
                    seen[name.casefold()].append((index, lon, lat))
        preview.append(item)
        if item["status"] in ("无效", "疑似重复"):
            skipped.append(item)
    token = hashlib.sha256(storage.encode_json(preview).encode("utf-8")).hexdigest() if ready else None
    if write:
        if not ready or not accepted or token != expected:
            raise InputError("导入内容或库中重复项已变化，请重新预览后确认。")
        ids = [storage.write_row(db, "pois", "insert", data=values) for values in accepted]
        return {"count": len(ids), "skipped": len(skipped)}
    return {"columns": columns, "mapping": mapping, "from_geometry": from_geometry, "token": token,
            "total": len(rows), "accepted": len(accepted),
            "invalid": sum(item["status"] == "无效" for item in skipped),
            "duplicates": sum(item["status"] == "疑似重复" for item in skipped),
            "preview": preview[:12], "issues": skipped}


def criteria(body):
    return {"keyword": body.get("keyword", ""), "category": body.get("category", ""),
            "poi_id": body.get("poi_id")}


def export(db, body):
    kind = body.get("format")
    cursor = storage.poi_matches(db, body.get("bbox"), **criteria(body))
    if kind == "csv":
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        columns = ["id", "name", "category", "address", "lon", "lat", "node_id"]
        writer.writerow(columns)
        for row in cursor:
            values = [row[column] for column in columns]
            # A formula-looking label should remain text when opened in a spreadsheet.
            for index in (1, 2, 3):
                value = values[index]
                if value and value.lstrip().startswith(("=", "+", "-", "@")):
                    values[index] = "'" + value
            writer.writerow(values)
        return output.getvalue().encode("utf-8-sig"), "navstore-pois.csv", "text/csv; charset=utf-8"
    if kind == "geojson":
        output = io.StringIO()
        output.write('{"type":"FeatureCollection","features":[')
        for index, row in enumerate(cursor):
            properties = dict(row)
            point = [properties.pop("lon"), properties.pop("lat")]
            feature = {"type": "Feature", "id": row["id"], "geometry": {"type": "Point", "coordinates": point},
                       "properties": properties}
            if index:
                output.write(",")
            output.write(storage.encode_json(feature))
        output.write("]}")
        return output.getvalue().encode("utf-8"), "navstore-pois.geojson", "application/geo+json"
    raise InputError("导出格式须为 CSV 或 GeoJSON。")
