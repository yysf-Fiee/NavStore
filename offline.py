"""Persistent offline download jobs, package lifecycle, and cached tile reads."""

import http.client
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from itertools import groupby
from pathlib import Path

import offline_tiles as tiles
import incremental
from offline_cache import TileCache
from offline_sources import FEATURED_ID, POINTS, Sources, read_release_delta
from storage import InputError, MissingRow, transaction


class Offline:
    def __init__(self, directory, sources=None, **cache_limits):
        self.root = directory.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.sources = sources if sources is not None else Sources()
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.stopping = False
        self.workspace_lock = sqlite3.connect(self.root / "owner.sqlite", timeout=0, isolation_level=None)
        try:
            self.workspace_lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            self.workspace_lock.close()
            raise InputError("此离线包目录已被另一个 NavStore 实例占用。") from exc
        try:
            self.db = sqlite3.connect(self.root / "downloads.sqlite", isolation_level=None, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS packs (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, source_id TEXT NOT NULL,
                    bounds TEXT NOT NULL, minzoom INTEGER NOT NULL, maxzoom INTEGER NOT NULL,
                    source TEXT NOT NULL, download TEXT NOT NULL, installed_source TEXT,
                    state TEXT NOT NULL CHECK (state IN
                        ('queued','downloading','paused','failed','ready','deleting')),
                    done INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL,
                    received INTEGER NOT NULL DEFAULT 0, active_ms REAL NOT NULL DEFAULT 0,
                    error TEXT, created REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS update_log (
                    id TEXT PRIMARY KEY, pack TEXT NOT NULL, name TEXT NOT NULL,
                    base TEXT NOT NULL, target TEXT NOT NULL, phase TEXT NOT NULL,
                    received INTEGER NOT NULL DEFAULT 0, transfer_total INTEGER NOT NULL DEFAULT 0,
                    result TEXT, detail TEXT, updated REAL NOT NULL, tile_map TEXT
                );
            """)
            if "tile_map" not in {row["name"] for row in self.db.execute("PRAGMA table_info(update_log)")}:
                self.db.execute("ALTER TABLE update_log ADD COLUMN tile_map TEXT")
            self.cache = TileCache(self.root / "cache.sqlite", **cache_limits)
            try:
                self._restore()
            except BaseException:
                self.cache.close()
                raise
        except BaseException:
            if hasattr(self, "db"):
                self.db.close()
            self.workspace_lock.close()
            raise
        self.loader = ThreadPoolExecutor(1, thread_name_prefix="tile-prefetch")
        self.prefetched = None
        self.worker = threading.Thread(target=self._loop, name="offline-download", daemon=True)
        self.worker.start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        with self.changed:
            self.stopping = True
            self.db.execute("UPDATE packs SET state='paused' WHERE state IN ('queued','downloading')")
            self.changed.notify_all()
        self.worker.join()
        self.loader.shutdown(wait=True, cancel_futures=True)
        with self.lock:
            self.cache.close()
            self.db.close()
            self.workspace_lock.close()

    def paths(self, pack_id):
        return self.root / f"{pack_id}.mbtiles", self.root / f"{pack_id}.part"

    def _record(self, pack_id):
        row = self.db.execute("SELECT * FROM packs WHERE id = ?", (pack_id,)).fetchone()
        if row is None:
            raise MissingRow("未找到此离线包。")
        return row

    def _restore(self):
        for row in self.db.execute("SELECT * FROM packs").fetchall():
            ready, partial = self.paths(row["id"])
            if row["state"] == "deleting":
                self._remove(row["id"])
                continue
            try:
                if row["state"] != "ready" and tiles.completed(ready, row["download"]):
                    self._publish_record(row)
                    self._delta_progress(row["download"], "done")
                    continue
                if row["installed_source"] and not ready.is_file():
                    self.db.execute("UPDATE packs SET installed_source=NULL, state='paused', done=0, received=0, error=? WHERE id=?",
                                    ("已安装文件缺失，可继续下载。", row["id"]))
                if row["state"] != "ready" and partial.exists():
                    with closing(tiles.connect(partial)) as db:
                        if tiles.metadata(db).get("navstore_download") == row["download"]:
                            done, received = tiles.progress(db)
                            self.db.execute("UPDATE packs SET done=?, received=? WHERE id=?",
                                            (done, received, row["id"]))
            except sqlite3.Error as exc:
                self.db.execute("UPDATE packs SET state='failed', error=? WHERE id=?",
                                (f"离线包文件无法读取。{exc}", row["id"]))
        self.db.execute("UPDATE packs SET state='paused' WHERE state IN ('queued','downloading')")
        self.db.execute("""
            UPDATE update_log SET phase='paused', updated=?
            WHERE id IN (SELECT download FROM packs WHERE state='paused')
              AND phase IN ('queued','preparing','receiving','applying')
        """, (time.time(),))

    def _snapshot(self, row):
        source = json.loads(row["source"])
        installed = json.loads(row["installed_source"]) if row["installed_source"] else None
        ready, partial = self.paths(row["id"])
        return {
            "id": row["id"], "name": row["name"], "state": row["state"], "error": row["error"],
            "bounds": json.loads(row["bounds"]), "minzoom": row["minzoom"], "maxzoom": row["maxzoom"],
            "source": row["source_id"], "format": source["format"], "version": source["version"],
            "installed_version": installed["version"] if installed else None,
            "installed_format": installed["format"] if installed else None,
            "installed_attribution": installed["attribution"] if installed else None,
            "strategy": source.get("navstore_strategy", "full"),
            "attribution": source["attribution"], "total": row["total"], "done": row["done"],
            "received": row["received"], "speed": row["received"] * 1000 / row["active_ms"] if row["active_ms"] else 0,
            "installed_bytes": tiles.file_size(ready), "partial_bytes": tiles.file_size(partial),
        }

    def status(self):
        with self.lock:
            packs = [self._snapshot(row) for row in self.db.execute(
                "SELECT * FROM packs WHERE state <> 'deleting' ORDER BY created DESC, id").fetchall()]
            disk = shutil.disk_usage(self.root)
            return {"packs": packs, "installed_bytes": sum(p["installed_bytes"] for p in packs),
                    "partial_bytes": sum(p["partial_bytes"] for p in packs),
                    "disk_free": disk.free, "disk_total": disk.total,
                    "cache_file_bytes": tiles.file_size(self.root / "cache.sqlite"),
                    "cache": self.cache.stats()}

    def selection(self, source, raw, low, high):
        w, s, e, n = bounds = tiles.bbox(raw)
        sw, ss, se, sn = source["bounds"]
        if not (sw <= w < e <= se and ss <= s < n <= sn):
            raise InputError("选择区域须在瓦片源覆盖范围内。")
        if source.get("fixed_selection") and (bounds != tuple(source["bounds"])
                or low != source["minzoom"] or high != source["maxzoom"]):
            raise InputError("此双版本源使用固定选区与缩放级别。")
        plan = tiles.tile_plan(bounds, low, high)
        if low < source["minzoom"] or high > source["maxzoom"]:
            raise InputError("所选缩放范围超出瓦片源覆盖。")
        return bounds, plan

    def create(self, body):
        source = self.sources.get(body.get("source"), body.get("version"))
        low, high = body.get("minzoom"), body.get("maxzoom")
        bounds, plan = self.selection(source, body.get("bounds"), low, high)
        name = body.get("name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
            raise InputError("离线包名称须为 1 至 100 个字符。")
        pack_id = uuid.uuid4().hex
        with self.changed:
            if self.stopping:
                raise InputError("下载服务正在退出。")
            self.db.execute("""
                INSERT INTO packs (id, name, source_id, bounds, minzoom, maxzoom, source, download,
                                   state, total, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
            """, (pack_id, name.strip(), source["id"], json.dumps(bounds), low, high, json.dumps(source),
                  uuid.uuid4().hex, len(plan), time.time()))
            self.changed.notify()
            return self._snapshot(self._record(pack_id))

    def estimate(self, body):
        source = self.sources.get(body.get("source"), body.get("version"))
        _, plan = self.selection(source, body.get("bounds"), body.get("minzoom"), body.get("maxzoom"))
        total = len(plan)
        if source["provider"] == "bundled":
            with closing(tiles.connect(self.sources.release_path(source["version"]), True)) as db:
                count, size = tiles.progress(db)
            if count != total:
                raise InputError("本机发布包的瓦片数和清单不一致。")
            return {"tile_count": total, "payload_bytes": size, "basis": "exact", "sample_count": count}

        levels = {z: list(items) for z, items in groupby(plan, key=lambda item: item[0])}
        if source["provider"] == "http":
            sizes = self._installed_sample_sizes(source, levels.keys())
            if len(sizes) != len(levels):
                return {"tile_count": total, "payload_bytes": None, "basis": "unavailable", "sample_count": 0}
            size = sum(round(len(levels[z]) * payload / count) for z, (count, payload) in sizes.items())
            return {"tile_count": total, "payload_bytes": size, "basis": "history",
                    "sample_count": sum(count for count, _ in sizes.values())}

        size = count = 0
        for items in levels.values():
            samples = min(3, len(items))
            indices = [(2 * i + 1) * len(items) // (2 * samples) for i in range(samples)]
            payload = sum(len(tiles.normalize_tile(self.sources.fetch(source, *items[i]), source["format"]))
                          for i in indices)
            size += round(payload * len(items) / samples)
            count += samples
        return {"tile_count": total, "payload_bytes": size,
                "basis": "exact" if count == total else "sampled", "sample_count": count}

    def _installed_sample_sizes(self, source, zooms):
        samples = {}
        with self.lock:
            rows = self.db.execute("""
                SELECT id, installed_source FROM packs
                WHERE source_id=? AND installed_source IS NOT NULL AND state<>'deleting'
                ORDER BY created DESC
            """, (source["id"],)).fetchall()
            for row in rows:
                installed = json.loads(row["installed_source"])
                path = self.paths(row["id"])[0]
                if (installed["version"], installed["format"]) != (source["version"], source["format"]) or not path.is_file():
                    continue
                with closing(tiles.connect(path, True)) as db:
                    for zoom, count, size in db.execute("SELECT zoom_level,count(*),sum(length(tile_data)) FROM tiles GROUP BY zoom_level"):
                        if zoom in zooms:
                            samples.setdefault(zoom, (count, size))
                if len(samples) == len(zooms):
                    break
        return samples

    def pause(self, pack_id):
        with self.changed:
            row = self._record(pack_id)
            if row["state"] in ("queued", "downloading"):
                self.db.execute("UPDATE packs SET state='paused' WHERE id=?", (pack_id,))
                self._delta_progress(row["download"], "paused")
            elif row["state"] != "paused":
                raise InputError("只有等待中或下载中的任务可以暂停。")
            return self._snapshot(self._record(pack_id))

    def resume(self, pack_id):
        with self.changed:
            row = self._record(pack_id)
            if row["state"] not in ("paused", "failed", "queued", "downloading"):
                raise InputError("此离线包当前没有可继续的下载。")
            if row["state"] in ("paused", "failed"):
                self.db.execute("UPDATE packs SET state='queued', error=NULL WHERE id=?", (pack_id,))
                self._delta_progress(row["download"], "queued", received=0, transfer_total=0, detail=None)
                self.changed.notify()
            return self._snapshot(self._record(pack_id))

    def check_update(self, pack_id, *, install=False, delta=False):
        with self.lock:
            row = self._record(pack_id)
            installed_json = row["installed_source"]
            if not installed_json:
                raise InputError("请先完成首次下载。")
        latest = self.sources.get(row["source_id"])
        installed = json.loads(installed_json)
        available = latest["version"] != installed["version"]
        supports_delta = available and latest["format"] == installed["format"] and (
            latest["provider"] == "local"
            or any(entry["from"] == installed["version"] for entry in latest.get("deltas", []))
        )
        if delta and supports_delta and latest["provider"] in ("http", "bundled"):
            with self.installed_file(pack_id) as path, closing(tiles.connect(path, True)) as db:
                expected = incremental.fingerprint(incremental.index(db))
            supports_delta = any((entry["from"], entry["base_hash"]) == (installed["version"], expected)
                                 for entry in latest["deltas"])
        if install and available:
            if delta and not supports_delta:
                raise InputError("瓦片源未发布适用于该版本的差量包。")
            bounds = json.loads(row["bounds"])
            _, plan = self.selection(latest, bounds, row["minzoom"], row["maxzoom"])
            with self.changed:
                current = self._record(pack_id)
                if current["state"] != "ready" or current["installed_source"] != installed_json:
                    raise InputError("离线包状态已变化，请重新检查版本。")
                download_id = uuid.uuid4().hex
                with transaction(self.db):
                    if delta:
                        latest = {**latest, "navstore_strategy": "delta"}
                        self.db.execute("""
                            INSERT INTO update_log(id,pack,name,base,target,phase,updated)
                            VALUES (?,?,?,?,?,'queued',?)
                        """, (download_id, pack_id, row["name"], installed["version"], latest["version"], time.time()))
                    self.db.execute("""
                        UPDATE packs SET source=?, download=?, state='queued', done=0, total=?, received=0,
                                         active_ms=0, error=NULL WHERE id=?
                    """, (json.dumps(latest), download_id, len(plan), pack_id))
                self.changed.notify()
        result = {"available": available, "current": installed["version"], "latest": latest["version"],
                  "queued": bool(install and available)}
        return {**result, "delta_available": supports_delta} if delta else result

    def updates(self):
        with self.lock:
            rows = self.db.execute("""
                SELECT id,pack,name,base,target,phase,received,transfer_total,result,detail,updated,
                       phase='done' AND tile_map IS NOT NULL AS has_map
                FROM update_log ORDER BY updated DESC LIMIT 60
            """).fetchall()
            return [{**row, "result": json.loads(row["result"]) if row["result"] else None,
                     "has_map": bool(row["has_map"])} for row in rows]

    def update_map(self, task_id):
        with self.lock:
            row = self.db.execute("""
                SELECT name,base,target,tile_map FROM update_log WHERE id=? AND phase='done' AND tile_map IS NOT NULL
            """, (task_id,)).fetchone()
        if row is None:
            raise MissingRow("这次更新没有可查看的瓦片位置。")
        return {key: row[key] for key in ("name", "base", "target")} | json.loads(row["tile_map"])

    def _delta_progress(self, download_id, phase, **extra):
        fields = {"phase": phase, "updated": time.time(), **extra}
        values = ", ".join(f"{key}=?" for key in fields)
        self.db.execute(f"UPDATE update_log SET {values} WHERE id=?", (*fields.values(), download_id))

    def delete(self, pack_id):
        with self.lock:
            self._record(pack_id)
            self.db.execute("UPDATE packs SET state='deleting' WHERE id=?", (pack_id,))
            self.db.execute("""
                UPDATE update_log SET phase='cancelled', updated=? WHERE pack=?
                AND phase NOT IN ('done','failed','cancelled')
            """, (time.time(), pack_id))
            self._remove(pack_id)

    def _remove(self, pack_id):
        for path in self.paths(pack_id):
            path.unlink(missing_ok=True)
            path.with_name(path.name + "-journal").unlink(missing_ok=True)
        self.cache.clear(pack_id + ":")
        self.db.execute("DELETE FROM packs WHERE id=?", (pack_id,))

    def _publish_record(self, row):
        self.cache.clear(row["id"] + ":")
        self.db.execute("UPDATE packs SET state='ready', installed_source=source, done=total, error=NULL WHERE id=?",
                        (row["id"],))

    def _loop(self):
        while True:
            with self.changed:
                row = None
                while not self.stopping:
                    row = self.db.execute("SELECT * FROM packs WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
                    if row:
                        break
                    self.changed.wait()
                if self.stopping:
                    return
                self.db.execute("UPDATE packs SET state='downloading' WHERE id=?", (row["id"],))
            try:
                if json.loads(row["source"]).get("navstore_strategy") == "delta":
                    self._download_delta(row)
                else:
                    self._download(row)
            except (InputError, OSError, sqlite3.Error, http.client.HTTPException, ValueError, KeyError, TypeError) as exc:
                with self.lock:
                    if self._running(row):
                        self._delta_progress(row["download"], "failed", detail=str(exc)[:400])
                    self.db.execute(
                        "UPDATE packs SET state='failed', error=? WHERE id=? AND state='downloading' AND download=?",
                        (str(exc)[:400], row["id"], row["download"]))

    def _download_delta(self, row):
        """Read a stable base, apply in staging, then publish through the existing registry."""
        source = json.loads(row["source"])
        installed = json.loads(row["installed_source"])
        ready, _ = self.paths(row["id"])
        task = row["download"]
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="delta-", dir=self.root) as directory:
            stage = Path(directory) / "stage.mbtiles"
            with self.lock:
                if not self._running(row):
                    return
                if tiles.completed(ready, task):
                    self._publish_record(row)
                    self._delta_progress(task, "done")
                    return
                self._delta_progress(task, "preparing", received=0, transfer_total=0, detail=None)
                before_bytes = tiles.file_size(ready)
                with closing(tiles.connect(ready, True)) as old, closing(tiles.connect(stage)) as copy:
                    old.backup(copy)
            with closing(tiles.connect(stage)) as copy:
                base_meta = tiles.metadata(copy)
                base_index = incremental.index(copy)

                def progress(received, total):
                    with self.lock:
                        if not self._running(row):
                            raise InputError("差量任务已暂停或取消。")
                        self._delta_progress(task, "receiving", received=received, transfer_total=total)

                if source["provider"] == "local":
                    plan = tiles.tile_plan(json.loads(row["bounds"]), row["minzoom"], row["maxzoom"])
                    if installed["version"] == "2.0" and source["version"] == "3.0":
                        poi = POINTS[FEATURED_ID - 1]
                        plan = [(z, x, y) for z, x, y in plan if (x, y) == tuple(
                            int(value) for value in tiles.mercator(poi["lon"], poi["lat"], z))]
                    updates = {}
                    for z, x, y in plan:
                        key = tiles.slippy(z, x, y)
                        payload = self.sources.fetch(source, z, x, y)
                        if incremental.payload_at(copy, key) != payload:
                            updates[key] = payload
                    target_meta = tiles.package_metadata(row, source)
                    bundle = incremental.produce(base_meta, target_meta, base_index, updates, [])
                    received_bundle = bytearray()
                    for offset in range(0, len(bundle), 256):
                        received_bundle.extend(bundle[offset:offset + 256])
                        progress(len(received_bundle), len(bundle))
                    bundle = bytes(received_bundle)
                else:
                    base_hash = incremental.fingerprint(base_index)
                    entry = next((item for item in source.get("deltas", [])
                                  if (item["from"], item["base_hash"]) == (installed["version"], base_hash)), None)
                    if entry is None:
                        raise InputError("瓦片源尚未发布覆盖当前区域的差量包。")
                    if source["provider"] == "bundled":
                        bundle = read_release_delta(entry, progress)
                    else:
                        bundle = incremental.download(entry["url"], entry["sha256"], progress)
                with self.lock:
                    if not self._running(row):
                        return
                    self._delta_progress(task, "applying", received=len(bundle), transfer_total=len(bundle))
                apply_started = time.perf_counter()
                result = incremental.apply(copy, bundle, installed["version"], source["version"])
                copy.execute("INSERT OR REPLACE INTO metadata VALUES ('navstore_download',?)", (task,))
                copy.execute("INSERT OR REPLACE INTO metadata VALUES ('navstore_complete','1')")
                copy.execute("VACUUM")
                if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise InputError("新版 MBTiles 完整性检查失败。")
            result.update(before_bytes=before_bytes, after_bytes=tiles.file_size(stage),
                          patch_bytes=len(bundle), apply_ms=(time.perf_counter() - apply_started) * 1000,
                          elapsed_ms=(time.perf_counter() - started) * 1000)
            tile_map = {"tile_changes": result.pop("tile_changes"), "bounds": json.loads(row["bounds"]),
                        "attribution": source["attribution"], "tile_count": result["tile_count"],
                        "patch_bytes": result["patch_bytes"]}
            with self.lock:
                if not self._running(row):
                    return
                self._delta_progress(task, "applying", result=json.dumps(result), tile_map=json.dumps(tile_map))
                self.db.execute("UPDATE packs SET total=?, received=? WHERE id=?",
                                (result["tile_count"], len(bundle), row["id"]))
                os.replace(stage, ready)
                self._publish_record(row)
                self._delta_progress(task, "done")

    def _running(self, row):
        return self.db.execute("""
            SELECT 1 FROM packs WHERE id=? AND state='downloading' AND download=?
        """, (row["id"], row["download"])).fetchone() is not None

    def _download(self, row):
        source = json.loads(row["source"])
        plan = tiles.tile_plan(json.loads(row["bounds"]), row["minzoom"], row["maxzoom"])
        ready, partial = self.paths(row["id"])
        with self.lock:
            if not self._running(row):
                return
            if tiles.completed(ready, row["download"]):
                self._publish_record(row)
                return
            with closing(tiles.open_partial(partial, row, source)) as db:
                existing = set(db.execute("SELECT zoom_level, tile_column, tile_row FROM tiles"))
                done, received = tiles.progress(db)
            self.db.execute("UPDATE packs SET done=?, received=? WHERE id=?", (done, received, row["id"]))
        for z, x, y in plan:
            address = tiles.slippy(z, x, y)
            if address in existing:
                continue
            with self.lock:
                if not self._running(row):
                    return
            start = time.perf_counter_ns()
            payload = tiles.normalize_tile(self.sources.fetch(source, z, x, y), source["format"])
            with self.lock:
                if not self._running(row):
                    return
                if received + len(payload) > tiles.MAX_PACK_DATA:
                    raise InputError("离线包瓦片内容超过 256 MiB。")
                with closing(tiles.connect(partial)) as db:
                    db.execute("INSERT INTO tiles VALUES (?, ?, ?, ?)", (*address, payload))
                done += 1
                received += len(payload)
                elapsed = (time.perf_counter_ns() - start) / 1_000_000
                self.db.execute("UPDATE packs SET done=?, received=?, active_ms=active_ms+? WHERE id=?",
                                (done, received, elapsed, row["id"]))
        with self.lock:
            if not self._running(row):
                return
            with closing(tiles.connect(partial)) as db:
                if tiles.progress(db)[0] != len(plan) or db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise InputError("离线包校验失败。")
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('navstore_complete', '1')")
            os.replace(partial, ready)
            self._publish_record(row)

    @contextmanager
    def installed_file(self, pack_id):
        with self.lock:
            row = self._record(pack_id)
            if not row["installed_source"] or row["state"] == "deleting":
                raise MissingRow("离线包尚未下载完成。")
            ready, _ = self.paths(pack_id)
            if not ready.is_file():
                raise MissingRow("已安装的离线包文件已移除。")
            yield ready

    def tile(self, pack_id, z, x, y, *, prefetch=False):
        tiles.slippy(z, x, y)
        with self.installed_file(pack_id) as path:
            installed = json.loads(self._record(pack_id)["installed_source"])
            key = f"{pack_id}:{installed['version']}:{z}/{x}/{y}"
            data, tier = self.cache.load(key, lambda: tiles.read_tile(path, z, x, y), prefetch=prefetch)
            if data is None:
                raise MissingRow("这张瓦片不在离线包范围内。")
            return data, installed["format"], tier

    def prefetch(self, pack_id, z, x, y):
        tiles.slippy(z, x, y)
        with self.lock:
            self._record(pack_id)
            if self.prefetched and not self.prefetched.done():
                return 0
            side = 1 << z
            nearby = [(i, j) for j in range(max(0, y - 1), min(side, y + 2))
                      for i in range(max(0, x - 1), min(side, x + 2)) if (i, j) != (x, y)]
            self.prefetched = self.loader.submit(self._warm_neighbors, pack_id, z, nearby)
            return len(nearby)

    def _warm_neighbors(self, pack_id, z, nearby):
        for x, y in nearby:
            with self.lock:
                if self.stopping:
                    return
                try:
                    self.tile(pack_id, z, x, y, prefetch=True)
                except (MissingRow, sqlite3.Error, OSError):
                    continue
