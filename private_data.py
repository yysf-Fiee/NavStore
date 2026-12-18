"""Encrypted private-data vault and peer-to-peer incremental sync envelopes."""

import base64
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import uuid
from contextlib import closing, contextmanager
from importlib.machinery import EXTENSION_SUFFIXES
from pathlib import Path

import vault_crypto
from incremental import encode
from storage import ROOT, InputError, MissingRow, transaction

BUNDLE_MAGIC = b"NSYNC1"
MAX_BUNDLE = 3 * 1024**2
MAX_DATA = 2048
MAX_CLOCK = 2**53 - 1
IDENTIFIER = re.compile(r"[0-9a-f]{32}")
VERIFIER = b"NavStore private data v1"
DEPENDENCIES = ROOT / ".stage3-runtime"
if any((DEPENDENCIES / "sqlcipher3" / f"_sqlite3{suffix}").is_file() for suffix in EXTENSION_SUFFIXES):
    sys.path.insert(0, str(DEPENDENCIES))


def _load_sqlcipher():
    try:
        from sqlcipher3 import dbapi2 as driver
    except (ImportError, OSError):
        return None, None
    try:
        with closing(driver.connect(":memory:")) as db:
            version = db.execute("PRAGMA cipher_version").fetchone()
    except (driver.Error, OSError):
        return None, None
    if not version or not version[0]:
        return None, None
    return driver, version[0]


cipher_driver, CIPHER_VERSION = _load_sqlcipher()

SCHEMA = """
CREATE TABLE IF NOT EXISTS info (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entries (
    id TEXT PRIMARY KEY, rev INTEGER NOT NULL, actor TEXT NOT NULL,
    prev_rev INTEGER NOT NULL, prev_actor TEXT NOT NULL, seq INTEGER UNIQUE NOT NULL,
    deleted INTEGER NOT NULL CHECK(deleted IN (0, 1)), data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS peers (
    device TEXT PRIMARY KEY, seen INTEGER NOT NULL, ack INTEGER NOT NULL,
    conflicts INTEGER NOT NULL, at REAL NOT NULL
);
"""


def atomic_json(path, data):
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as file:
        stage = Path(file.name)
        try:
            file.write(encode(data))
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            file.close()
            stage.unlink(missing_ok=True)
            raise
    try:
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)


def identity(value, label="设备或记录 ID"):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise InputError(f"{label} 无效。")
    return value


def counter(value, lower=0):
    if type(value) is not int or not lower <= value < MAX_CLOCK:
        raise InputError("同步计数器超出范围。")
    return value


def content(title, value):
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
        raise InputError("标题须为 1 至 80 个字符。")
    if not isinstance(value, str) or len(value) > 4096:
        raise InputError("内容不得超过 4096 个字符。")
    return {"title": title.strip(), "value": value}


def decode_bundle(password, data):
    if not isinstance(data, str) or len(data) > MAX_BUNDLE * 4 // 3 + 8:
        raise InputError("同步文件大小超过 3 MiB。")
    try:
        raw = base64.b64decode(data, validate=True)
    except ValueError as exc:
        raise InputError("同步文件编码无效。") from exc
    if not raw.startswith(BUNDLE_MAGIC) or len(raw) > MAX_BUNDLE:
        raise InputError("不是有效的 NavStore 同步文件。")
    header = len(BUNDLE_MAGIC) + vault_crypto.SALT_BYTES
    salt = raw[len(BUNDLE_MAGIC):header]
    key = vault_crypto.derive(password, salt)
    try:
        return json.loads(vault_crypto.unseal(key, raw[header:], raw[:header]))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise InputError("同步文件无法解密。请确认同步口令及文件完整性。") from exc


def pack_bundle(password, document):
    salt = os.urandom(vault_crypto.SALT_BYTES)
    header = BUNDLE_MAGIC + salt
    raw = encode(document)
    if len(raw) + len(header) + vault_crypto.NONCE_BYTES + vault_crypto.TAG_BYTES > MAX_BUNDLE:
        raise InputError("本次同步文件超过 3 MiB。请先同步较小的记录集。")
    return base64.b64encode(header + vault_crypto.seal(vault_crypto.derive(password, salt), raw, header)).decode("ascii")


class Vault:
    def __init__(self, root):
        self.root = root
        self.profile_path = root / "profile.json"
        self.lock = threading.RLock()
        self.keys = None
        self.cipher_version = None

    def _profile(self):
        if not self.profile_path.is_file():
            return None
        profile = json.loads(self.profile_path.read_text(encoding="utf-8"))
        if not isinstance(profile, dict) or profile.get("engine") not in ("sqlcipher", "aes-gcm") or profile.get("version") != 1:
            raise InputError("加密库密钥配置无效。")
        return profile

    def _path(self, engine):
        return self.root / ("private.sqlcipher" if engine == "sqlcipher" else "private-aes.sqlite")

    @contextmanager
    def _connect(self, engine, keys, path=None, create=False):
        driver = cipher_driver if engine == "sqlcipher" else sqlite3
        if driver is None:
            raise InputError("该库需要 SQLCipher。请先安装阶段三依赖。")
        filename = self._path(engine) if path is None else path
        target = filename.resolve().as_uri() + ("?mode=rwc" if create else "?mode=rw")
        try:
            db = driver.connect(target, uri=True, timeout=3, isolation_level=None)
            try:
                if engine == "sqlcipher":
                    # The key is a 256-bit value in hexadecimal generated by scrypt.
                    db.execute(f'''PRAGMA key = "x'{keys[0].hex()}'"''')
                    version = db.execute("PRAGMA cipher_version").fetchone()
                    if not version or not version[0]:
                        raise InputError("当前驱动未启用 SQLCipher。")
                    self.cipher_version = version[0]
                    db.execute("SELECT count(*) FROM sqlite_master").fetchone()
                db.row_factory = driver.Row
                yield db
            finally:
                db.close()
        except driver.Error as exc:
            raise InputError("加密库无法打开或写入。请核对库文件和运行环境。") from exc

    def unlock(self, password):
        with self.lock:
            profile = self._profile()
            if not profile:
                self.root.mkdir(parents=True, exist_ok=True)
                if any(self._path(engine).exists() for engine in ("aes-gcm", "sqlcipher")):
                    raise InputError("找到了加密库，但缺少其密钥配置。")
                salt = os.urandom(vault_crypto.SALT_BYTES)
                secret = vault_crypto.derive(password, salt, 64)
                keys = (secret[:32], secret[32:])
                engine = "sqlcipher" if cipher_driver is not None else "aes-gcm"
                profile = {"version": 1, "engine": engine, "salt": salt.hex(), "initialized": False,
                           "verify": base64.b64encode(vault_crypto.seal(keys[1], VERIFIER, b"vault-profile")).decode()}
                atomic_json(self.profile_path, profile)
            else:
                secret = vault_crypto.derive(password, bytes.fromhex(profile["salt"]), 64)
                keys = (secret[:32], secret[32:])
                if vault_crypto.unseal(keys[1], base64.b64decode(profile["verify"], validate=True),
                                      b"vault-profile") != VERIFIER:
                    raise InputError("加密库口令验证失败。")
            engine = profile["engine"]
            if profile["initialized"] and not self._path(engine).is_file():
                raise InputError("加密库文件缺失。请恢复与密钥配置对应的备份。")
            with self._connect(engine, keys, create=not profile["initialized"]) as db:
                if not profile["initialized"]:
                    db.executescript(SCHEMA)
                    with transaction(db):
                        db.executemany("INSERT OR IGNORE INTO info VALUES (?,?)",
                                       (("device", uuid.uuid4().hex), ("clock", "0"), ("seq", "0")))
            if not profile["initialized"]:
                atomic_json(self.profile_path, {**profile, "initialized": True})
            self.keys = keys
            return self.summary()

    def lock_now(self):
        with self.lock:
            self.keys = None
            return self.summary()

    def summary(self):
        with self.lock:
            profile = self._profile()
            return {"initialized": bool(profile and profile["initialized"]), "unlocked": self.keys is not None,
                    "engine": profile["engine"] if profile else None, "sqlcipher_ready": cipher_driver is not None,
                    "cipher_version": self.cipher_version if self.keys else None}

    @contextmanager
    def _session(self):
        with self.lock:
            if not self.keys:
                raise InputError("请先解锁加密库。")
            with self._connect(self._profile()["engine"], self.keys) as db:
                yield db

    def enable_sqlcipher(self):
        with self._session() as source:
            profile = self._profile()
            if profile["engine"] == "sqlcipher":
                return self.summary()
            if cipher_driver is None:
                raise InputError("请先安装 SQLCipher 驱动并重启。")
            with tempfile.TemporaryDirectory(prefix="cipher-", dir=self.root) as temp:
                converted = Path(temp) / "vault.db"
                with self._connect("sqlcipher", self.keys, converted, create=True) as target:
                    target.executescript(SCHEMA)
                    with transaction(target):
                        for name, count in (("info", 2), ("entries", 8), ("peers", 5)):
                            slots = ", ".join("?" for _ in range(count))
                            target.executemany(f"INSERT INTO {name} VALUES ({slots})",
                                               (tuple(row) for row in source.execute(f"SELECT * FROM {name}")))
                    if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise InputError("SQLCipher 加密库完整性验证失败。")
                os.replace(converted, self._path("sqlcipher"))
                atomic_json(self.profile_path, {**profile, "engine": "sqlcipher"})
        # Old rows are already encrypted and can serve as the previous local backup.
        return self.summary()

    def _info(self, db):
        return dict(db.execute("SELECT name,value FROM info"))

    def _read(self, row):
        result = {key: row[key] for key in ("id", "rev", "actor", "prev_rev", "prev_actor", "seq", "deleted")}
        result["deleted"] = bool(result["deleted"])
        payload = json.loads(vault_crypto.unseal(self.keys[1], row["data"], self._aad(result)))
        return {**result, **payload}

    def _aad(self, row):
        return b"NavStore/private/record/" + encode(
            [row[key] for key in ("id", "rev", "actor", "prev_rev", "prev_actor", "deleted")])

    def _put(self, db, record):
        blob = vault_crypto.seal(self.keys[1], encode({"title": record["title"], "value": record["value"]}),
                                 self._aad(record))
        db.execute("INSERT OR REPLACE INTO entries VALUES (?,?,?,?,?,?,?,?)",
                   (*(record[key] for key in ("id", "rev", "actor", "prev_rev", "prev_actor", "seq", "deleted")), blob))

    def state(self):
        with self._session() as db:
            info = self._info(db)
            entries = [self._read(row) for row in db.execute("SELECT * FROM entries WHERE NOT deleted ORDER BY seq DESC")]
            peers = [dict(row) for row in db.execute("SELECT * FROM peers ORDER BY at DESC LIMIT 50")]
            return {"device": info["device"], "sequence": int(info["seq"]), "entries": entries, "peers": peers}

    def write(self, body, delete=False):
        with self._session() as db, transaction(db):
            record_id = body.get("id")
            if record_id:
                identity(record_id)
                old = db.execute("SELECT rev, actor, deleted FROM entries WHERE id=?", (record_id,)).fetchone()
                if not old or old["deleted"]:
                    raise MissingRow("该条加密记录已删除或不存在。")
            else:
                if delete:
                    raise InputError("删除记录需要 ID。")
                if db.execute("SELECT count(*) FROM entries").fetchone()[0] >= MAX_DATA:
                    raise InputError("加密库记录数达到上限。")
                record_id, old = uuid.uuid4().hex, None
            props = {"title": "", "value": ""} if delete else content(body.get("title"), body.get("value"))
            info = self._info(db)
            revision, sequence = counter(int(info["clock"]) + 1), counter(int(info["seq"]) + 1)
            record = {**props, "id": record_id, "rev": revision, "actor": info["device"], "seq": sequence, "deleted": delete,
                      "prev_rev": old["rev"] if old else 0, "prev_actor": old["actor"] if old else ""}
            self._put(db, record)
            db.executemany("UPDATE info SET value=? WHERE name=?", ((str(revision), "clock"), (str(sequence), "seq")))
            return {"id": record_id, "rev": revision}

    def export(self, password, peer=None):
        if peer:
            identity(peer)
        with self._session() as db:
            info = self._info(db)
            if peer == info["device"]:
                raise InputError("请选择其他设备。")
            previous = db.execute("SELECT seen,ack FROM peers WHERE device=?", (peer,)).fetchone() if peer else None
            base, ack = (previous["ack"], previous["seen"]) if previous else (0, 0)
            records = [self._read(row) for row in db.execute("SELECT * FROM entries WHERE seq>? ORDER BY seq", (base,))]
            document = {"version": 1, "from": info["device"], "to": peer or "", "base": base,
                        "head": int(info["seq"]), "ack": ack, "records": records}
            return {"bundle": pack_bundle(password, document), "count": len(records), "base": base, "head": document["head"]}

    def import_bundle(self, password, data):
        doc = decode_bundle(password, data)
        if not isinstance(doc, dict) or doc.get("version") != 1:
            raise InputError("同步协议版本不匹配。")
        peer = identity(doc.get("from"))
        base, head, ack = (counter(doc.get(key)) for key in ("base", "head", "ack"))
        records = doc.get("records")
        if head < base or not isinstance(records, list) or len(records) > MAX_DATA:
            raise InputError("同步包记录或范围不正确。")
        with self._session() as db, transaction(db):
            info = self._info(db)
            if doc.get("to") not in ("", info["device"]) or peer == info["device"]:
                raise InputError("同步包的发送或接收设备不匹配。")
            previous = db.execute("SELECT seen,ack,conflicts FROM peers WHERE device=?", (peer,)).fetchone()
            old_seen, old_ack, old_conflicts = tuple(previous) if previous else (0, 0, 0)
            if base > old_seen or ack > int(info["seq"]):
                raise InputError("同步包起点有缺口或确认超过本机进度。请从已确认的设备重新导出。")
            if head <= old_seen and ack <= old_ack and previous:
                return {"applied": 0, "conflicts": 0, "seen": old_seen, "replayed": True}
            seq, clock = int(info["seq"]), int(info["clock"])
            applied = conflicts = 0
            processed = set()
            last = base
            for record in records:
                if not isinstance(record, dict):
                    raise InputError("同步记录格式无效。")
                record_id = identity(record.get("id"))
                actor = identity(record.get("actor"))
                rev = counter(record.get("rev"), 1)
                previous_rev = counter(record.get("prev_rev"))
                previous_actor = identity(record.get("prev_actor")) if previous_rev else ""
                position, deleted = counter(record.get("seq"), 1), record.get("deleted")
                if not last < position <= head or previous_rev >= rev or record_id in processed or type(deleted) is not bool:
                    raise InputError("同步记录的顺序或版本不正确。")
                props = {"title": "", "value": ""} if deleted else content(record.get("title"), record.get("value"))
                processed.add(record_id)
                last = position
                clock = max(clock, rev)
                old = db.execute("SELECT * FROM entries WHERE id=?", (record_id,)).fetchone()
                if old:
                    old_stamp = (old["rev"], bool(old["deleted"]), old["actor"])
                    incoming_stamp = (rev, deleted, actor)
                    if incoming_stamp == old_stamp:
                        if any(self._read(old)[key] != props[key] for key in ("title", "value")):
                            raise InputError("同一版本出现不同内容，已取消导入。")
                        continue
                    concurrent = actor != old["actor"] and (previous_rev, previous_actor) != (old["rev"], old["actor"]) and (
                        old["prev_rev"], old["prev_actor"]) != (rev, actor)
                    if concurrent and position > old_seen:
                        conflicts += 1
                    if incoming_stamp < old_stamp:
                        continue
                seq = counter(seq + 1)
                self._put(db, {**props, "id": record_id, "actor": actor, "rev": rev, "seq": seq,
                               "prev_rev": previous_rev, "prev_actor": previous_actor, "deleted": deleted})
                applied += 1
            if db.execute("SELECT count(*) FROM entries").fetchone()[0] > MAX_DATA:
                raise InputError("同步后记录数超出加密库容量。")
            db.executemany("UPDATE info SET value=? WHERE name=?", ((str(clock), "clock"), (str(seq), "seq")))
            seen = max(head, old_seen)
            db.execute("INSERT OR REPLACE INTO peers VALUES (?,?,?,?,?)",
                       (peer, seen, max(ack, old_ack), old_conflicts + conflicts, time.time()))
            return {"applied": applied, "conflicts": conflicts, "seen": seen, "replayed": False}
