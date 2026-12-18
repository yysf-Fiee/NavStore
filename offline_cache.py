"""Byte-bounded independent LRU tiers for offline tile reads."""

import sqlite3
from collections import OrderedDict

from storage import transaction

MiB = 1024 * 1024


class TileCache:
    """One manager lock serializes access to both tiers."""

    def __init__(self, path, memory_limit=8 * MiB, disk_limit=48 * MiB):
        self.memory = OrderedDict()
        self.memory_bytes = 0
        self.memory_limit = memory_limit
        self.disk_limit = disk_limit
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        try:
            self.db.execute("PRAGMA auto_vacuum=INCREMENTAL")
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS cache_tiles (
                    key TEXT PRIMARY KEY, payload BLOB NOT NULL, used INTEGER NOT NULL
                ) WITHOUT ROWID
            """)
            self.db.execute("CREATE INDEX IF NOT EXISTS cache_lru ON cache_tiles(used)")
            self.disk_bytes, self.tick = self.db.execute(
                "SELECT coalesce(sum(length(payload)), 0), coalesce(max(used), 0) FROM cache_tiles").fetchone()
            self.counters = dict(memory=0, disk=0, mbtiles=0, missing=0, prefetched=0,
                                 memory_evictions=0, disk_evictions=0)
            if self.disk_bytes > self.disk_limit:
                with transaction(self.db):
                    self.disk_bytes, _ = self._trim_disk(self.disk_bytes)
        except BaseException:
            self.db.close()
            raise

    def _remember(self, key, payload):
        if len(payload) > self.memory_limit:
            return
        previous = self.memory.pop(key, None)
        if previous is not None:
            self.memory_bytes -= len(previous)
        self.memory[key] = payload
        self.memory_bytes += len(payload)
        while self.memory_bytes > self.memory_limit:
            _, item = self.memory.popitem(last=False)
            self.memory_bytes -= len(item)
            self.counters["memory_evictions"] += 1

    def _trim_disk(self, available):
        rows = self.db.execute("SELECT key, length(payload) FROM cache_tiles ORDER BY used")
        victims = []
        for key, size in rows:
            if available <= self.disk_limit:
                break
            victims.append((key,))
            available -= size
        rows.close()
        if victims:
            self.db.executemany("DELETE FROM cache_tiles WHERE key = ?", victims)
            self.db.execute("PRAGMA incremental_vacuum(64)")
        return available, len(victims)

    def _persist(self, key, payload):
        if len(payload) > self.disk_limit:
            return
        self.tick += 1
        with transaction(self.db):
            self.db.execute("INSERT INTO cache_tiles VALUES (?, ?, ?)", (key, payload, self.tick))
            used, evicted = self._trim_disk(self.disk_bytes + len(payload))
        self.disk_bytes = used
        self.counters["disk_evictions"] += evicted

    def load(self, key, read, *, prefetch=False):
        if key in self.memory:
            self.memory.move_to_end(key)
            payload, tier = self.memory[key], "memory"
        else:
            cached = self.db.execute("SELECT payload FROM cache_tiles WHERE key = ?", (key,)).fetchone()
            if cached:
                self.tick += 1
                self.db.execute("UPDATE cache_tiles SET used = ? WHERE key = ?", (self.tick, key))
                payload, tier = cached[0], "disk"
            else:
                payload = read()
                tier = "mbtiles" if payload is not None else "missing"
                if payload is not None:
                    self._persist(key, payload)
            if payload is not None:
                self._remember(key, payload)
        if not prefetch:
            self.counters[tier] += 1
        elif tier == "mbtiles":
            self.counters["prefetched"] += 1
        return payload, tier

    def clear(self, prefix=None):
        if prefix is None:
            self.db.execute("DELETE FROM cache_tiles")
            self.memory.clear()
            self.memory_bytes = self.disk_bytes = 0
            self.db.execute("VACUUM")
        else:
            keys = [key for key in self.memory if key.startswith(prefix)]
            for key in keys:
                self.memory_bytes -= len(self.memory.pop(key))
            with transaction(self.db):
                self.db.execute("DELETE FROM cache_tiles WHERE key >= ? AND key < ?", (prefix, prefix[:-1] + ";"))
                remaining = self.db.execute("SELECT coalesce(sum(length(payload)), 0) FROM cache_tiles").fetchone()[0]
                self.db.execute("PRAGMA incremental_vacuum(64)")
            self.disk_bytes = remaining

    def stats(self):
        total = sum(self.counters[key] for key in ("memory", "disk", "mbtiles", "missing"))
        hits = self.counters["memory"] + self.counters["disk"]
        return {**self.counters, "requests": total, "hit_rate": hits / total if total else 0,
                "memory_bytes": self.memory_bytes, "memory_limit": self.memory_limit,
                "disk_bytes": self.disk_bytes, "disk_limit": self.disk_limit}

    def close(self):
        self.db.close()
