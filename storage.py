"""SQLite connections, transactions, CRUD and spatial queries for NavStore."""

import base64
import json
import math
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_ID = 0x4E415653  # NAVS
VERSION = 2
MAX_ID = 2**53 - 1  # IDs can also travel through a browser's JSON parser.

TABLES = {
    "roads": {"label": "路网", "description": "道路名称、等级和默认速度",
              "fields": "name road_class speed_kmh", "search": "name"},
    "nodes": {"label": "节点", "description": "路口和路段端点",
              "fields": "name lon lat elevation_m", "search": "name"},
    "edges": {"label": "有向边", "description": "路段方向、通行类型和折线几何",
              "fields": "road_id from_node_id to_node_id geometry access", "search": None},
    "pois": {"label": "兴趣点", "description": "供搜索与导航使用的地点",
             "fields": "name category address lon lat node_id", "search": "name"},
    "tiles": {"label": "地图瓦片", "description": "按图层和 XYZ 地址存储的二进制数据",
              "fields": "layer z x y format tile_data", "search": "layer"},
    "user_data": {"label": "用户数据", "description": "收藏、最近访问与搜索记录",
                  "fields": "kind label poi_id payload", "search": "label"},
}
INDEXED = ("nodes", "edges", "pois")
READABLE = (*TABLES, *(f"{name}_rtree" for name in INDEXED))


class InputError(ValueError):
    pass


class MissingRow(InputError):
    pass


def open_db(path, *, readonly=False):
    mode = "ro" if readonly else "rwc"
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True,
                         isolation_level=None, timeout=3.0)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA recursive_triggers = ON")
        db.execute("PRAGMA synchronous = FULL")
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def connection(path, *, readonly=False):
    db = open_db(path, readonly=readonly)
    try:
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, *, write=True):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield db
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise


def initialize(path, journal="delete"):
    import migration

    if sqlite3.sqlite_version_info < (3, 37, 0):
        raise InputError("需要 SQLite 3.37 或更高版本。")
    version = sqlite3.sqlite_version_info
    fixed_wal = version >= (3, 51, 3) or (
        version[:2] in {(3, 44), (3, 50)} and version[2] >= ({44: 6, 50: 7}[version[1]])
    )
    if journal not in {"delete", "wal"} or (journal == "wal" and not fixed_wal):
        raise InputError(f"当前 SQLite {sqlite3.sqlite_version} 请使用 DELETE 日志模式。")
    path.parent.mkdir(parents=True, exist_ok=True)
    with connection(path) as db:
        current = db.execute("PRAGMA user_version").fetchone()[0]
        app_id = db.execute("PRAGMA application_id").fetchone()[0]
        if current == 0 and app_id == 0:
            with transaction(db):
                if migration.identity(db) == (0, 0):
                    if db.execute("SELECT 1 FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'").fetchone():
                        raise InputError("请选择空库或已有的 NavStore 数据库。")
                    migration.install_v1(db)
                    migration.install_v2(db)
        migration.upgrade(db, path, backup_first=True)
        db.execute("""
            CREATE TABLE IF NOT EXISTS nav_saved_queries (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                criteria TEXT NOT NULL CHECK(json_valid(criteria))
            ) STRICT
        """)
        if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='osm_city_features'").fetchone():
            from osm_map import install_indexes
            install_indexes(db)
        actual = db.execute(f"PRAGMA journal_mode = {journal}").fetchone()[0]
        if actual.lower() != journal:
            raise InputError(f"无法切换到 {journal.upper()} 日志模式。")


def catalog_counts(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version < 2:
        return {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in READABLE}
    counts = {row["name"]: row["total"] for row in db.execute("SELECT name, total FROM nav_counts")}
    return {**counts, **{f"{name}_rtree": counts[name] for name in INDEXED}}


def id_value(value, label="ID"):
    if type(value) is not int or not 1 <= value <= MAX_ID:
        raise InputError(f"{label} 必须是安全范围内的正整数。")
    return value


def number(value, lower, upper, label):
    if type(value) not in (float, int) or not lower <= value <= upper:
        raise InputError(f"{label} 应介于 {lower} 和 {upper}。")
    return float(value)


def encode_json(value):
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (ValueError, RecursionError) as exc:
        raise InputError("JSON 包含无效值或嵌套过深。") from exc


def point(value):
    if not isinstance(value, list) or len(value) != 2:
        raise InputError("折线坐标格式为 [经度, 纬度]。")
    return [number(value[0], -180, 180, "经度"), number(value[1], -90, 90, "纬度")]


def length_m(points):
    distance = 0.0
    for a, b in zip(points, points[1:]):
        lon_delta = b[0] - a[0]
        if abs(lon_delta) > 180:
            raise InputError("跨 180° 经线的折线请先分段。")
        a_lat, b_lat = math.radians(a[1]), math.radians(b[1])
        h = (math.sin((b_lat - a_lat) / 2) ** 2
             + math.cos(a_lat) * math.cos(b_lat) * math.sin(math.radians(lon_delta) / 2) ** 2)
        distance += 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(h)))
    if distance <= 0:
        raise InputError("折线长度必须大于 0。")
    return distance


def check_table(name, choices=TABLES):
    if not isinstance(name, str) or name not in choices:
        raise InputError("未知的表。")


def prepare_values(db, table, supplied, previous=None):
    check_table(table)
    if not isinstance(supplied, dict) or not supplied:
        raise InputError("请提供要写入的字段。")
    if unknown := set(supplied) - set(TABLES[table]["fields"].split()):
        raise InputError(f"以下字段不可写入：{', '.join(sorted(unknown))}。")
    values = dict(supplied)
    required = {
        "roads": ("name",), "nodes": ("lon", "lat"), "edges": ("road_id", "from_node_id", "to_node_id"),
        "pois": ("name", "category", "lon", "lat"),
        "tiles": ("layer", "z", "x", "y", "format", "tile_data"), "user_data": ("kind", "label"),
    }
    if previous is None and (missing := set(required[table]) - values.keys()):
        raise InputError(f"缺少必填字段：{', '.join(sorted(missing))}。")
    for column, value in values.items():
        if column in {"name", "road_class", "category", "address", "access", "layer", "format", "kind", "label"}:
            if not isinstance(value, str) or len(value) > 1000:
                raise InputError(f"{column} 应为最多 1000 个字符的文本。")
            values[column] = value.strip()
        elif column in {"lon", "lat", "speed_kmh", "elevation_m"}:
            if value is None and column == "elevation_m":
                continue
            low, high = {"lon": (-180, 180), "lat": (-90, 90), "speed_kmh": (0, 200),
                         "elevation_m": (-12000, 100000)}[column]
            values[column] = number(value, low, high, column)
        elif column.endswith("_id"):
            if value is not None or column not in {"node_id", "poi_id"}:
                id_value(value, column)
        elif column in {"z", "x", "y"} and (type(value) is not int or not 0 <= value < (1 << 22)):
            raise InputError(f"{column} 应为非负瓦片整数。")
    if "payload" in values:
        if not isinstance(values["payload"], dict):
            raise InputError("payload 应为 JSON 对象。")
        values["payload"] = encode_json(values["payload"])
    if "tile_data" in values:
        try:
            values["tile_data"] = base64.b64decode(values["tile_data"], validate=True)
        except (ValueError, TypeError) as exc:
            raise InputError("瓦片内容应为 Base64 字符串。") from exc
    if table == "edges" and (previous is None or values.keys() & {"geometry", "from_node_id", "to_node_id"}):
        endpoints = []
        for column in ("from_node_id", "to_node_id"):
            node_id = values[column] if column in values else previous[column]
            node = db.execute("SELECT lon, lat FROM nodes WHERE id = ?", (node_id,)).fetchone()
            if node is None:
                raise InputError(f"节点 {node_id} 不存在。")
            endpoints.append(list(node))
        raw = values.get("geometry")
        if "geometry" not in values and previous is not None:
            raw = previous["geometry"]
        if raw is None:
            raw = endpoints
        if not isinstance(raw, list) or not 2 <= len(raw) <= 4096:
            raise InputError("折线应包含 2 至 4096 个坐标。")
        points = [point(p) for p in raw]
        if [points[0], points[-1]] != endpoints:
            raise InputError("折线首尾必须分别等于起点和终点坐标。可清空 geometry 以生成直线。")
        values.update(geometry=encode_json(points), length_m=length_m(points))
    return values


def display_expr(table):
    return ("id, layer, z, x, y, format, length(tile_data) AS tile_bytes"
            if table == "tiles" else "*")


def json_cell(value):
    if isinstance(value, bytes):
        return {"bytes": len(value), "hex_prefix": value[:16].hex()}
    if isinstance(value, str) and len(value) > 4096:
        return value[:4096] + "…"
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


def packed_rows(cursor, limit):
    rows = []
    truncated = False
    for row in cursor:
        if len(rows) >= limit:
            truncated = True
            break
        rows.append([json_cell(value) for value in row])
    return {"columns": [c[0] for c in cursor.description], "rows": rows, "truncated": truncated}


def read_row(db, table, row_id):
    check_table(table)
    row = db.execute(f"SELECT {display_expr(table)} FROM {table} WHERE id = ?", (id_value(row_id),)).fetchone()
    if row is None:
        raise MissingRow(f"在 {table} 中没有找到记录 {row_id}。")
    result = dict(row)
    for field in {"geometry", "payload"} & result.keys():
        result[field] = json.loads(result[field])
    return result


def inspect_table(db, table):
    check_table(table, READABLE)
    columns = [dict(row) for row in db.execute(f'PRAGMA table_info("{table}")')]
    foreign_keys = [dict(row) for row in db.execute(f'PRAGMA foreign_key_list("{table}")')]
    indexes = []
    for row in db.execute(f'PRAGMA index_list("{table}")'):
        name = row["name"]
        fields = [item[0] for item in db.execute("SELECT name FROM pragma_index_info(?)", (name,))]
        indexes.append({"name": name, "unique": bool(row["unique"]), "fields": fields})
    ddl = db.execute("SELECT sql FROM sqlite_schema WHERE name = ?", (table,)).fetchone()[0]
    triggers = [row[0] for row in db.execute(
        "SELECT name FROM sqlite_schema WHERE type = 'trigger' AND tbl_name = ? ORDER BY name", (table,))]
    return {"columns": columns, "foreign_keys": foreign_keys, "indexes": indexes,
            "ddl": ddl, "triggers": triggers}


def browse(db, table, page, page_size, search):
    check_table(table, READABLE)
    name = TABLES.get(table, {}).get("search")
    clause, params = "", ()
    if name and search:
        clause = f"WHERE instr({name}, ?) > 0"
        params = (search,)
    with transaction(db, write=False):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version >= 2 and not clause:
            total = db.execute("SELECT total FROM nav_counts WHERE name = ?", (table.removesuffix("_rtree"),)).fetchone()[0]
        else:
            total = db.execute(f"SELECT count(*) FROM {table} {clause}", params).fetchone()[0]
        page = min(page, max(1, (total + page_size - 1) // page_size))
        data = packed_rows(db.execute(f"""
            SELECT {display_expr(table)} FROM {table} {clause}
            ORDER BY id LIMIT ? OFFSET ?
        """, (*params, page_size, (page - 1) * page_size)), page_size)
    return {**data, "total": total, "page": page, "page_size": page_size}


def write_row(db, table, action, *, row_id=None, data=None):
    """Run one change on the caller's connection and transaction."""
    check_table(table)
    if action == "insert":
        values = prepare_values(db, table, data)
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        return db.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",
                          tuple(values.values())).lastrowid
    if action == "update":
        previous = read_row(db, table, row_id)
        values = prepare_values(db, table, data, previous)
        assignments = ", ".join(f"{name} = ?" for name in values)
        db.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", (*values.values(), row_id))
        return row_id
    if action == "delete":
        cursor = db.execute(f"DELETE FROM {table} WHERE id = ?", (id_value(row_id),))
        if cursor.rowcount != 1:
            raise MissingRow(f"在 {table} 中没有找到记录 {row_id}。")
        return row_id
    raise InputError("事务操作须为 insert、update 或 delete。")


def apply_transaction(db, operations):
    if not isinstance(operations, list) or not 1 <= len(operations) <= 2000:
        raise InputError("每次事务支持 1 至 2000 项操作。")
    result = []
    with transaction(db):
        for i, item in enumerate(operations, 1):
            if not isinstance(item, dict):
                raise InputError(f"第 {i} 项须为对象。")
            try:
                result.append(write_row(db, item.get("table"), item.get("action"),
                                        row_id=item.get("id"), data=item.get("data")))
            except (InputError, sqlite3.IntegrityError) as exc:
                raise InputError(f"第 {i} 项失败，整批已回滚。{format_error(exc)}") from exc
    return result


def format_error(exc):
    text = str(exc)
    if "FOREIGN KEY constraint failed" in text:
        return "外键校验失败。请检查被引用记录是否存在，或先解除依赖。"
    if "node coordinates are referenced by an edge" in text:
        return "节点已被路段引用。请在同一事务内先移除受影响的边，再修改坐标并重建。"
    if "UNIQUE constraint failed" in text:
        return f"唯一键重复。{text}"
    if "CHECK constraint failed" in text:
        return f"字段不满足约束。{text}"
    if "database is locked" in text:
        return "数据库正在被其他操作占用，请稍后重试。"
    if "not authorized" in text or "authorization denied" in text:
        return "SQL 编辑器支持只读查询。通过表格操作或事务面板写入。"
    if "interrupted" in text:
        return "查询超过计算时间限制，请缩小数据范围。"
    return text


def run_sql(db, statement, explain=False):
    if not isinstance(statement, str) or not statement.strip() or len(statement) > 20000:
        raise InputError("请提供一条 20,000 字符以内的 SQL。")
    # Resolve virtual tables before installing the restricted authorizer.
    for table in INDEXED:
        db.execute(f"SELECT id FROM {table}_rtree LIMIT 1").fetchall()
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
    db.set_authorizer(lambda event, first, second, database, source:
                      sqlite3.SQLITE_OK if event in allowed and second != "load_extension" else sqlite3.SQLITE_DENY)
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 8 * 1024 * 1024)
    db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 96)
    deadline = time.monotonic() + 2
    db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    try:
        cursor = db.execute(("EXPLAIN QUERY PLAN " if explain else "") + statement)
        if cursor.description is None:
            raise InputError("请执行一条有结果集的只读 SQL。")
        return packed_rows(cursor, 200)
    finally:
        db.set_progress_handler(None, 0)
        db.set_authorizer(None)


def intersects_line(points, box):
    """Clip each segment against the four sides of the query rectangle."""
    west, south, east, north = box
    for (x, y), (end_x, end_y) in zip(points, points[1:]):
        dx, dy = end_x - x, end_y - y
        start, end = 0.0, 1.0
        for p, q in ((-dx, x - west), (dx, east - x), (-dy, y - south), (dy, north - y)):
            if p < 0:
                start = max(start, q / p)
            elif p > 0:
                end = min(end, q / p)
            elif q < 0:
                break
            if start > end:
                break
        else:
            return True
    return False


def point_query(table, indexed=True):
    exact = "t.lon BETWEEN ? AND ? AND t.lat BETWEEN ? AND ?"
    if not indexed:
        return f"SELECT t.* FROM {table} AS t NOT INDEXED WHERE {exact}"
    return f"""SELECT t.* FROM {table}_rtree AS r JOIN {table} AS t ON t.id = r.id
               WHERE r.max_lon >= ? AND r.min_lon <= ?
                 AND r.max_lat >= ? AND r.min_lat <= ? AND {exact}"""


def spatial_bounds(box):
    if not isinstance(box, list) or len(box) != 4:
        raise InputError("请输入西、南、东、北四个边界。")
    west, south = point(box[:2])
    east, north = point(box[2:])
    if west > east or south > north:
        raise InputError("西界不能大于东界，南界不能大于北界。跨 180° 经线请拆成两个范围。")
    return west, east, south, north


def saved_queries(db):
    return [{**json.loads(row["criteria"]), "id": row["id"], "name": row["name"]}
            for row in db.execute("SELECT id,name,criteria FROM nav_saved_queries ORDER BY id DESC")]


def save_query(db, body):
    name = body.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 48:
        raise InputError("查询名称须为 1 至 48 个字符。")
    table = body.get("table")
    check_table(table, INDEXED)
    box, view = body.get("bbox"), body.get("viewport")
    spatial_bounds(box)
    west, east, south, north = spatial_bounds(view)
    if west >= east or south >= north:
        raise InputError("地图视野必须具有面积。")
    keyword, category = body.get("keyword", ""), body.get("category", "")
    if not isinstance(keyword, str) or not isinstance(category, str) or len(keyword) > 200 or len(category) > 1000:
        raise InputError("兴趣点筛选条件无效。")
    criteria = {"table": table, "bbox": box, "viewport": view, "keyword": keyword.strip() if table == "pois" else "",
                "category": category if table == "pois" else ""}
    if db.execute("SELECT 1 FROM nav_saved_queries WHERE name=?", (name.strip(),)).fetchone():
        raise InputError("常用查询中已存在此名称，请换一个名称。")
    if db.execute("SELECT count(*) FROM nav_saved_queries").fetchone()[0] >= 100:
        raise InputError("最多可保存 100 个常用查询，请先删除不再使用的查询。")
    cursor = db.execute("INSERT INTO nav_saved_queries(name,criteria) VALUES (?,?)",
                        (name.strip(), encode_json(criteria)))
    return {**criteria, "id": cursor.lastrowid, "name": name.strip()}


def delete_query(db, query_id):
    if db.execute("DELETE FROM nav_saved_queries WHERE id=?", (id_value(query_id),)).rowcount != 1:
        raise MissingRow("此常用查询已不存在。")


def poi_matches(db, box, *, keyword="", category="", poi_id=None, limit=None):
    params = spatial_bounds(box)
    for text in (keyword, category):
        if not isinstance(text, str) or len(text) > 1000:
            raise InputError("检索条件应为最多 1000 个字符的文本。")
    west, east, south, north = params
    broad = limit is not None and east - west >= 1 and north - south >= .5 and not keyword.strip() and not category
    query = point_query("pois", indexed=not broad)
    values = list(params if broad else (*params, *params))
    if keyword.strip():
        query += " AND instr(lower(t.name), lower(?)) > 0"
        values.append(keyword.strip())
    if category:
        query += " AND t.category = ?"
        values.append(category)
    if poi_id is not None:
        query += " AND t.id = ?"
        values.append(id_value(poi_id))
    query += " ORDER BY t.id"
    if limit is not None:
        query += " LIMIT ?"
        values.append(limit)
    return db.execute(query, values)


def edge_candidates(db, params):
    return db.execute("""
        SELECT t.* FROM edges_rtree AS r JOIN edges AS t ON t.id = r.id
        WHERE r.max_lon >= ? AND r.min_lon <= ? AND r.max_lat >= ? AND r.min_lat <= ?
    """, params)


def spatial(db, table, box, limit=200, *, keyword="", category="", poi_id=None):
    check_table(table, INDEXED)
    params = spatial_bounds(box)
    if table == "edges":
        cursor = edge_candidates(db, params)
        matches = ((row, json.loads(row["geometry"])) for row in cursor)
        matches = ({**row, "geometry": points} for row, points in matches if intersects_line(points, box))
    elif table == "pois":
        cursor = poi_matches(db, box, keyword=keyword, category=category, poi_id=poi_id, limit=limit + 1)
        matches = iter(cursor)
    else:
        cursor = db.execute(point_query(table) + " LIMIT ?", (*params, *params, limit + 1))
        matches = iter(cursor)
    results = []
    truncated = False
    for row in matches:
        if len(results) == limit:
            truncated = True
            break
        results.append(dict(row))
    return {"columns": [c[0] for c in cursor.description], "rows": results, "truncated": truncated}
