"""Local-only HTTP and browser UI for NavStore. Run with Python 3.11+."""

import argparse
import errno
import json
import secrets
import shutil
import socket
import sqlite3
import sys
import threading
import time
import webbrowser
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import migration
import offline
import offline_sources
import osm_map
import poi_exchange
import query_optimizer
import road_compression
import storage
from offline_tiles import bbox
from private_data import CIPHER_VERSION, Vault
from storage import InputError, MissingRow

STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/offline.css": ("offline.css", "text/css; charset=utf-8"),
          "/offline.js": ("offline.js", "text/javascript; charset=utf-8"),
          "/updates.js": ("updates.js", "text/javascript; charset=utf-8"),
          "/delta-map.js": ("delta-map.js", "text/javascript; charset=utf-8"),
          "/updates.css": ("updates.css", "text/css; charset=utf-8"),
          "/maintenance.js": ("maintenance.js", "text/javascript; charset=utf-8"),
          "/maintenance.css": ("maintenance.css", "text/css; charset=utf-8")}
MAX_BODY = 12 * 1024 * 1024
DEFAULT_PORT = 8765
FALLBACK_PORT = 8766


class NavServer(ThreadingHTTPServer):
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def __init__(self, path, port, demo=False, packages=None, *, city=False):
        self.path = path
        self.demo = demo
        with storage.connection(path, readonly=True) as db:
            self.city = osm_map.overview(db)
        if self.city is None and city:
            from city_demo import overview
            self.city = overview()
        self.packages = packages
        self.vault = Vault(packages.root / "private") if packages is not None else None
        super().__init__(("127.0.0.1", port), NavHandler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host
        self.token = secrets.token_urlsafe(32)
        self.metrics = deque(maxlen=120)
        self.metrics_lock = threading.Lock()
        self.storage_history = deque(maxlen=120)
        self.migration_lock = threading.Lock()

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows SO_REUSEADDR can bind a second listener to the same port.
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def storage_usage(self):
        total_bytes = 0
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                total_bytes += Path(str(self.path) + suffix).stat().st_size
            except FileNotFoundError:
                continue
        status = self.packages.status() if self.packages is not None else None
        point = {"time": time.time(), "db_bytes": total_bytes,
                 "pack_bytes": status["installed_bytes"] + status["partial_bytes"] if status else 0,
                 "cache_bytes": status["cache_file_bytes"] if status else 0}
        with self.metrics_lock:
            history = self.storage_history
            if not history or point["time"] - history[-1]["time"] >= 4.5:
                history.append(point)
        return point, status["cache"] if status else None

    def serve_forever(self, poll_interval=.5):
        stopped = threading.Event()

        def collect():
            while not stopped.is_set():
                try:
                    self.storage_usage()
                except (OSError, sqlite3.Error):
                    pass  # Request-time status continues to report storage errors to the UI.
                stopped.wait(5)

        sampler = threading.Thread(target=collect, name="NavStore storage sampler", daemon=True)
        sampler.start()
        try:
            super().serve_forever(poll_interval)
        finally:
            stopped.set()
            sampler.join()


class NavHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_PATCH(self):
        self.handle_request("PATCH")

    def do_DELETE(self):
        self.handle_request("DELETE")

    def handle_request(self, method):
        start = time.perf_counter()
        route = urlsplit(self.path)
        status = 200
        try:
            if self.headers.get("Host") != self.server.host or self.headers.get("Origin") not in (None, self.server.origin):
                self.respond(403, {"error": "请通过本地启动地址访问。"})
                return
            if method == "GET" and route.path in STATIC:
                filename, content_type = STATIC[route.path]
                self.send_bytes(200, (storage.ROOT / "web" / filename).read_bytes(), content_type)
                return
            if not route.path.startswith("/api/"):
                raise MissingRow("找不到页面。")
            if method != "GET" and not secrets.compare_digest(
                self.headers.get("X-NavStore-Token", "").encode("utf-8"), self.server.token.encode("utf-8")
            ):
                status = 403
                self.respond(status, {"error": "页面会话已失效，请刷新后重试。"})
                return
            data, label = self.api(method, route)
            if label == "导出 MBTiles":
                with self.server.packages.installed_file(data["pack_id"]) as path, path.open("rb") as file:
                    self.send_content(status, path.stat().st_size, "application/octet-stream", filename=path.name)
                    shutil.copyfileobj(file, self.wfile, 256 * 1024)
            elif label == "离线瓦片读取":
                content, tile_format, tier = data
                kind = "image/png" if tile_format == "png" else "application/vnd.mapbox-vector-tile"
                self.send_bytes(status, content, kind, encoding="gzip" if tile_format == "pbf" else None, tier=tier)
            elif label == "导出兴趣点":
                content, filename, kind = data
                self.send_bytes(status, content, kind, filename=filename)
            elif label == "读取 OSM 底图":
                elapsed = round((time.perf_counter() - start) * 1000, 3)
                self.send_bytes(status, b'{"features":' + data + f',"elapsed_ms":{elapsed}}}'.encode("ascii"),
                                "application/json; charset=utf-8")
            elif isinstance(data, tuple):
                content, filename = data
                self.send_bytes(status, content, "application/octet-stream", filename=filename)
            else:
                self.respond(status, {**data, "elapsed_ms": round((time.perf_counter() - start) * 1000, 3)})
        except (InputError, sqlite3.Error, ValueError, RecursionError) as exc:
            status = 404 if isinstance(exc, MissingRow) else 400
            label = "请求失败"
            self.respond(status, {"error": storage.format_error(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except OSError as exc:
            status, label = 500, "文件操作失败"
            self.respond(status, {"error": str(exc)})
        finally:
            if route.path.startswith("/api/") and route.path not in ("/api/stats", "/api/offline/status", "/api/stage3/status") and "label" in locals():
                item = {"operation": label, "status": status,
                        "ms": round((time.perf_counter() - start) * 1000, 3), "time": time.time()}
                with self.server.metrics_lock:
                    self.server.metrics.append(item)

    def send_content(self, status, size, content_type, *, filename=None, encoding=None, tier=None):
        self.send_response(status, HTTPStatus(status).phrase)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        if encoding:
            self.send_header("Content-Encoding", encoding)
        if tier:
            self.send_header("X-NavStore-Cache", tier)
        self.end_headers()

    def send_bytes(self, status, data, content_type, **options):
        self.send_content(status, len(data), content_type, **options)
        self.wfile.write(data)

    def respond(self, status, data):
        self.send_bytes(status, json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                        "application/json; charset=utf-8")

    def body(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 1 <= size <= MAX_BODY:
            raise InputError("请求大小须介于 1 字节和 12 MiB。")
        if self.headers.get_content_type() != "application/json":
            raise InputError("请求正文须为 JSON。")
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise InputError("请求正文未完整传输。")
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeError) as exc:
            raise InputError("请求正文不是有效的 UTF-8 JSON。") from exc

    def api(self, method, route):
        path = route.path
        params = parse_qs(route.query)
        read = method == "GET"
        if path.startswith("/api/stage3/"):
            return self.stage3_api(method, path.removeprefix("/api/stage3/"), params)
        if path.startswith("/api/offline/"):
            return self.offline_api(method, path)
        if path.startswith("/api/maintenance/"):
            return self.maintenance_api(method, path.removeprefix("/api/maintenance/"))
        if read and path == "/api/catalog":
            with storage.connection(self.server.path, readonly=True) as db:
                counts = storage.catalog_counts(db)
                journal = db.execute("PRAGMA journal_mode").fetchone()[0]
            return {"tables": storage.TABLES, "indexes": storage.INDEXED, "counts": counts,
                    "demo": self.server.demo, "journal": journal, "sqlite": sqlite3.sqlite_version,
                    "token": self.server.token, "database": self.server.path.name,
                    "offline": self.server.packages is not None, "updates": self.server.vault is not None,
                    "city": self.server.city}, "数据库概览"
        if read and path == "/api/stats":
            return self.stats(), "监控采样"
        if path == "/api/spatial/queries" and method in ("GET", "POST"):
            if read:
                with storage.connection(self.server.path, readonly=True) as db:
                    return {"queries": storage.saved_queries(db)}, "读取常用查询"
            body = self.object_body()
            with storage.connection(self.server.path) as db, storage.transaction(db):
                return storage.save_query(db, body), "保存常用查询"
        if method == "DELETE" and path.startswith("/api/spatial/queries/"):
            query_id = int(path.removeprefix("/api/spatial/queries/"))
            with storage.connection(self.server.path) as db, storage.transaction(db):
                storage.delete_query(db, query_id)
            return {}, "删除常用查询"
        if read and path == "/api/pois/categories":
            with storage.connection(self.server.path, readonly=True) as db:
                categories = [row[0] for row in db.execute("SELECT DISTINCT category FROM pois ORDER BY category")]
            return {"categories": categories}, "兴趣点类别"
        if method == "POST" and path in ("/api/pois/import/preview", "/api/pois/import"):
            body = self.object_body()
            write = path == "/api/pois/import"
            with storage.connection(self.server.path, readonly=not write) as db, storage.transaction(db, write=write):
                data = poi_exchange.analyze(db, body.get("filename"), body.get("content"), body.get("mapping"),
                                            body.get("token"), write=write)
            return data, "导入兴趣点" if write else "预览兴趣点导入"
        if read and path == "/api/pois/export":
            try:
                body = json.loads(params.get("query", [""])[0])
            except ValueError as exc:
                raise InputError("缺少有效的导出查询条件。") from exc
            if not isinstance(body, dict):
                raise InputError("缺少有效的导出查询条件。")
            with storage.connection(self.server.path, readonly=True) as db:
                return poi_exchange.export(db, body), "导出兴趣点"
        if method == "POST" and path == "/api/spatial":
            body = self.object_body()
            with storage.connection(self.server.path, readonly=True) as db:
                data = storage.spatial(db, body.get("table"), body.get("bbox"), **poi_exchange.criteria(body))
            return data, "空间检索"
        if method == "POST" and path == "/api/osm/map":
            body = self.object_body()
            bounds = body.get("bbox")
            path = self.server.path
            if not (self.server.city and self.server.city.get("real")):
                source = self.server.packages and self.server.packages.sources
                path = getattr(source, "osm_path", None)
            if path is None or not path.is_file():
                raise MissingRow("当前没有已导入的 OSM 底图。")
            with storage.connection(path, readonly=True) as db:
                if not osm_map.overview(db):
                    raise MissingRow("当前没有已导入的 OSM 底图。")
                west, south, east, north = bbox(bounds)
                span = max(east - west, north - south)
                zoom = 12 if span > .06 else 14 if span > .015 else 16
                features = osm_map.feature_array(db, bounds, zoom=zoom)
            return features, "读取 OSM 底图"
        if method == "POST" and path in ("/api/sql", "/api/plan"):
            body = self.object_body()
            with storage.connection(self.server.path, readonly=True) as db:
                data = storage.run_sql(db, body.get("sql"), explain=path.endswith("/plan"))
            return data, "执行计划" if path.endswith("/plan") else "SQL 查询"
        if method == "POST" and path == "/api/optimizer/analyze":
            body = self.object_body()
            with storage.connection(self.server.path, readonly=True) as db, storage.transaction(db, write=False):
                return query_optimizer.analyze(db, body.get("sql")), "SQL 性能分析"
        if method == "POST" and path == "/api/optimizer/refresh":
            with storage.connection(self.server.path) as db:
                return query_optimizer.refresh(db), "刷新优化器统计"
        if method == "POST" and path == "/api/transaction":
            with storage.connection(self.server.path) as db:
                ids = storage.apply_transaction(db, self.body())
            return {"ids": ids, "count": len(ids)}, "事务提交"
        parts = path.strip("/").split("/")
        if len(parts) < 3 or parts[:2] != ["api", "tables"]:
            raise MissingRow("找不到接口。")
        table = parts[2]
        storage.check_table(table, storage.READABLE)
        if read:
            with storage.connection(self.server.path, readonly=True) as db:
                if table == "tiles" and len(parts) == 5 and parts[4] == "content":
                    row_id = storage.id_value(int(parts[3]))
                    tile = db.execute("SELECT format, tile_data FROM tiles WHERE id = ?", (row_id,)).fetchone()
                    if tile is None:
                        raise MissingRow(f"没有找到瓦片 {row_id}。")
                    return (tile["tile_data"], f"tile-{row_id}.{tile['format']}"), "瓦片下载"
                if len(parts) == 3:
                    page = max(1, int(params.get("page", ["1"])[0]))
                    size = max(1, min(100, int(params.get("size", ["15"])[0])))
                    keyword = params.get("q", [""])[0][:200]
                    return storage.browse(db, table, page, size, keyword), "表数据查询"
                if len(parts) == 4 and parts[3] == "schema":
                    return storage.inspect_table(db, table), "表结构查看"
                if len(parts) == 4:
                    return storage.read_row(db, table, int(parts[3])), "单条记录查询"
        else:
            if len(parts) == 3 and method == "POST":
                action, row_id = "insert", None
            elif len(parts) == 4 and method in ("PATCH", "DELETE"):
                action, row_id = ("update" if method == "PATCH" else "delete"), int(parts[3])
            else:
                raise MissingRow("找不到接口。")
            body = None if action == "delete" else self.object_body()
            with storage.connection(self.server.path) as db, storage.transaction(db):
                result = storage.write_row(db, table, action, row_id=row_id, data=body)
            return {"id": result}, {"insert": "新增记录", "update": "更新记录", "delete": "删除记录"}[action]
        raise MissingRow("找不到接口。")

    def offline_api(self, method, path):
        manager = self.server.packages
        if manager is None:
            raise MissingRow("离线包管理未启用。")
        if method == "GET" and path == "/api/offline/catalog":
            return {"sources": manager.sources.catalog()}, "离线瓦片源"
        if method == "GET" and path == "/api/offline/status":
            return manager.status(), "离线包监控"
        if method == "POST" and path == "/api/offline/cache/clear":
            with manager.lock:
                manager.cache.clear()
            return {}, "清空瓦片缓存"
        if method == "POST" and path == "/api/offline/packs":
            return manager.create(self.object_body()), "新建离线下载"
        if method == "POST" and path == "/api/offline/estimate":
            return manager.estimate(self.object_body()), "估算离线包容量"
        parts = path.split("/")[3:]
        if len(parts) == 2 and parts[0] == "sources" and method == "GET":
            source = manager.sources.get(parts[1])
            return {key: value for key, value in source.items() if key != "tiles"}, "读取源清单"
        if len(parts) < 2 or parts[0] != "packs":
            raise MissingRow("找不到离线包接口。")
        pack_id = parts[1]
        if len(parts) == 2 and method == "DELETE":
            manager.delete(pack_id)
            return {}, "删除离线包"
        if len(parts) == 3:
            action = parts[2]
            if method == "GET" and action == "file":
                return {"pack_id": pack_id}, "导出 MBTiles"
            if method == "POST" and action == "pause":
                return manager.pause(pack_id), "暂停瓦片下载"
            if method == "POST" and action == "resume":
                return manager.resume(pack_id), "继续瓦片下载"
            if method == "POST" and action in ("check", "update"):
                return manager.check_update(pack_id, install=action == "update"), "检查离线包版本"
            if method == "POST" and action == "prefetch":
                body = self.object_body()
                count = manager.prefetch(pack_id, body.get("z"), body.get("x"), body.get("y"))
                return {"queued": count}, "预加载相邻瓦片"
        if len(parts) == 6 and parts[2] == "tiles" and method == "GET":
            return manager.tile(pack_id, *map(int, parts[3:])), "离线瓦片读取"
        raise MissingRow("找不到离线包接口。")

    def stage3_api(self, method, action, params):
        manager, vault = self.server.packages, self.server.vault
        if manager is None:
            raise MissingRow("更新与同步未启用。")
        if method == "GET" and action == "status":
            return {"packs": manager.status()["packs"], "updates": manager.updates(), "vault": vault.summary(),
                    "zstd": shutil.which("zstd") is not None}, "阶段三概览"
        if method == "GET" and action.startswith("delta-map/"):
            return manager.update_map(action.removeprefix("delta-map/")), "读取差量瓦片位置"
        if method == "GET" and action == "roads/archive":
            extent = params.get("bbox", [None])[0]
            bounds = [float(item) for item in extent.split(",")] if extent is not None else None
            bundle, _ = road_compression.make_archive(road_compression.read_snapshot(self.server.path, bounds))
            return (bundle, "navstore-roads.json.gz"), "导出压缩路网"
        if method == "GET" and action.startswith("tiles/archive/"):
            parts = action.split("/")
            if len(parts) != 4 or parts[2] not in ("gzip", "zstd"):
                raise MissingRow("找不到瓦片归档接口。")
            codec, pack_id = parts[2:]
            with manager.installed_file(pack_id) as path:
                suffix = ".zst" if codec == "zstd" else ".gz"
                return (road_compression.tile_archive(path, codec=codec), path.name + suffix), "导出压缩瓦片包"
        if method != "POST":
            raise MissingRow("找不到更新与同步接口。")
        if action in ("check", "apply"):
            pack_id = self.object_body().get("id")
            if not isinstance(pack_id, str):
                raise InputError("请选择已安装的地图包。")
            return manager.check_update(pack_id, install=action == "apply", delta=True), "差量检查或排队"
        if action == "roads/measure":
            bounds = self.object_body().get("bbox") if self.headers.get("Content-Length", "0") != "0" else None
            _, report = road_compression.make_archive(road_compression.read_snapshot(self.server.path, bounds))
            return report, "测量路网压缩"
        if action == "tiles/measure":
            request = self.object_body()
            pack_id, codec = request.get("id"), request.get("codec", "gzip")
            if not isinstance(pack_id, str):
                raise InputError("请选择已安装的地图包。")
            with manager.installed_file(pack_id) as path:
                return {"original_bytes": path.stat().st_size,
                        "compressed_bytes": road_compression.tile_archive(path, buffer=False, codec=codec)}, "测量瓦片压缩"
        if action == "vault/unlock":
            return vault.unlock(self.object_body().get("password")), "解锁加密库"
        if action == "vault/lock":
            return vault.lock_now(), "锁定加密库"
        if action == "vault/enable":
            return vault.enable_sqlcipher(), "启用 SQLCipher"
        if action == "vault/state":
            return vault.state(), "查看加密记录"
        if action in ("vault/save", "vault/delete"):
            return vault.write(self.object_body(), delete=action == "vault/delete"), "保存加密记录"
        if action in ("sync/export", "sync/import"):
            request = self.object_body()
            if action == "sync/export":
                return vault.export(request.get("password"), request.get("peer")), "导出设备同步"
            return vault.import_bundle(request.get("password"), request.get("bundle")), "导入设备同步"
        raise MissingRow("找不到更新与同步接口。")

    def object_body(self):
        body = self.body()
        if not isinstance(body, dict):
            raise InputError("请求正文须为 JSON 对象。")
        return body

    def maintenance_api(self, method, action):
        root = self.server.path.parent / "migrations"
        inbox = root / "inbox"
        suffixes = {".sqlite", ".sqlite3", ".db"}
        if method == "GET" and action == "status":
            with storage.connection(self.server.path, readonly=True) as db:
                version = migration.supported(db)
            items = []
            if inbox.is_dir():
                for path in sorted(inbox.iterdir())[:100]:
                    if path.suffix.lower() not in suffixes or path.is_symlink() or not path.is_file():
                        continue
                    try:
                        items.append(migration.inspect(path))
                    except (InputError, sqlite3.Error, OSError) as error:
                        items.append({"name": path.name, "error": storage.format_error(error)})
            backups = root / "backups"
            return {"active": self.server.path.name, "schema": version, "target": storage.VERSION,
                    "inbox": str(inbox), "converted": str(root / "converted"), "sources": items,
                    "backups": sorted(p.name for p in backups.glob("*.sqlite"))[-10:],
                    "city": self.server.city}, "迁移信息"
        if method == "POST" and action == "migrate":
            name = self.object_body().get("name")
            if not isinstance(name, str) or not name or name != Path(name).name or Path(name).suffix.lower() not in suffixes:
                raise InputError("请选择迁移收件目录中的 SQLite 文件。")
            path = inbox / name
            if not path.is_file() or path.is_symlink() or path.resolve().parent != inbox.resolve():
                raise MissingRow("迁移源文件不存在。")
            if not self.server.migration_lock.acquire(blocking=False):
                raise InputError("另一个迁移任务正在运行。")
            try:
                target = migration.unique_file(root / "converted", name, f"v{storage.VERSION}")
                return {**migration.migrate_copy(path, target), "location": str(target)}, "复制并迁移"
            finally:
                self.server.migration_lock.release()
        raise MissingRow("找不到数据库维护接口。")

    def stats(self):
        path = self.server.path
        with storage.connection(path, readonly=True) as db, storage.transaction(db, write=False):
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            pages = db.execute("PRAGMA page_count").fetchone()[0]
            free_pages = db.execute("PRAGMA freelist_count").fetchone()[0]
        point, cache = self.server.storage_usage()
        with self.server.metrics_lock:
            samples = list(self.server.metrics)
            snapshots = list(self.server.storage_history)
        queries = [item for item in samples if item["operation"] in ("SQL 查询", "SQL 性能分析", "空间检索", "表数据查询")]
        return {**point, "samples": samples, "query_samples": queries, "page_size": page_size,
                "pages": pages, "free_pages": free_pages, "disk_free": shutil.disk_usage(path.parent).free, "cache": cache,
                "storage_history": snapshots}

    def log_message(self, *_):
        pass


def listen(path, port, packages):
    ports = (DEFAULT_PORT, FALLBACK_PORT, 0) if port is None else (port,)
    for candidate in ports:
        try:
            return NavServer(path, candidate, packages=packages)
        except OSError as exc:
            if candidate == 0 or (exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", None) != 10013):
                raise
            if port is not None:
                raise InputError(f"端口 {port} 不可用。请更换端口，或用 --port 0 自动分配。") from exc


def describe_vault(vault):
    driver = f"SQLCipher {CIPHER_VERSION} 可用" if CIPHER_VERSION else "SQLCipher 不可用"
    try:
        status = vault.summary()
    except (ValueError, OSError):
        return f"加密库：配置无法读取。驱动：{driver}。"
    if status["engine"] is None:
        mode = "SQLCipher 页级加密" if CIPHER_VERSION else "AES-256-GCM 字段加密"
        return f"加密库：尚未创建，新建时使用 {mode}。驱动：{driver}。"
    state = "已锁定" if status["initialized"] else "待完成创建"
    mode = "SQLCipher 页级加密" if status["engine"] == "sqlcipher" else "AES-256-GCM 字段加密"
    detail = ""
    if status["engine"] == "sqlcipher" and not CIPHER_VERSION:
        detail = "请恢复 SQLCipher 驱动后再解锁。"
    elif status["engine"] == "aes-gcm" and CIPHER_VERSION:
        detail = "解锁后可在页面选择启用 SQLCipher。"
    return f"加密库：{mode}（{state}）。驱动：{driver}。{detail}"


def main():
    parser = argparse.ArgumentParser(description="NavStore GIS 数据存储管理工作台")
    parser.add_argument("--db", type=Path, help="数据库文件路径")
    parser.add_argument("--port", type=int, help="本机 HTTP 端口，默认优先 8765，0 为自动分配")
    parser.add_argument("--journal", choices=("delete", "wal"), default="delete")
    parser.add_argument("--empty", action="store_true", help="打开独立空库，默认不导入演示数据")
    parser.add_argument("--city-demo", action="store_true", help="打开真实武汉 OSM 数据库和离线包目录")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--offline-dir", type=Path, help="离线包与缓存目录")
    parser.add_argument("--offline-sources", type=Path, help="可选的远程瓦片源配置 JSON")
    args = parser.parse_args()
    if args.city_demo and (args.empty or args.db is not None):
        parser.error("--city-demo 使用独立数据库，不与 --db 或 --empty 同时指定")
    filename = "navstore.sqlite" if args.empty else "wuhan-osm.sqlite"
    path = (args.db or storage.ROOT / "data" / filename).resolve()
    try:
        if not (args.db or args.empty) and not path.is_file():
            raise InputError("武汉 OSM 数据库尚未导入，请先运行 osm_import.py。")
        storage.initialize(path, args.journal)
        (path.parent / "migrations" / "inbox").mkdir(parents=True, exist_ok=True)
        package_path = args.offline_dir or path.with_name(path.stem + "-offline")
        with storage.connection(path, readonly=True) as db:
            osm_path = path if osm_map.overview(db) else storage.ROOT / "data" / "wuhan-osm.sqlite"
        sources = offline_sources.Sources(args.offline_sources, osm_path=osm_path, fixtures=False)
        with offline.Offline(package_path, sources) as packages, listen(path, args.port, packages) as server:
            if args.port is None and server.server_port != DEFAULT_PORT:
                print(f"端口 {DEFAULT_PORT} 不可用，已切换到 {server.server_port}。", flush=True)
            print(f"NavStore · {server.origin}", flush=True)
            print(f"Python {sys.version.split()[0]} · {sys.executable}", flush=True)
            print(f"SQLite {sqlite3.sqlite_version} · {path}", flush=True)
            print(describe_vault(server.vault), flush=True)
            if not args.no_browser:
                threading.Timer(0.25, webbrowser.open, args=(server.origin,)).start()
            server.serve_forever()
    except (sqlite3.Error, InputError, OSError) as exc:
        raise SystemExit(f"启动失败：{storage.format_error(exc)}") from exc
    except KeyboardInterrupt:
        print("\nNavStore 已停止。")


if __name__ == "__main__":
    main()
