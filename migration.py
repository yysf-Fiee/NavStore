"""NavStore schema upgrades and consistent local SQLite copies."""

import os
import argparse
import json
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import storage


def identity(db):
    app_id = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    return app_id, version


def supported(db):
    app_id, version = identity(db)
    if app_id != storage.APP_ID or not 1 <= version <= storage.VERSION:
        raise storage.InputError(f"此文件不是可迁移的 NavStore 数据库（文件版本 {version}，支持 1–{storage.VERSION}）。")
    return version


def install_v1(db):
    """Execute the historical schema inside the caller's transaction."""
    pending = ""
    for line in (storage.ROOT / "schema.sql").read_text(encoding="utf-8").splitlines(keepends=True):
        if line.strip() in {"BEGIN IMMEDIATE;", "COMMIT;"}:
            continue
        pending += line
        if sqlite3.complete_statement(pending):
            db.execute(pending)
            pending = ""


def install_v2(db):
    """Create exact business totals with transactionally maintained increments."""
    db.execute("CREATE TABLE nav_counts (name TEXT PRIMARY KEY, total INTEGER NOT NULL CHECK(total >= 0)) STRICT")
    for name in storage.TABLES:
        db.execute(f"INSERT INTO nav_counts SELECT ?, count(*) FROM {name}", (name,))
        for event, sign in (("INSERT", "+"), ("DELETE", "-")):
            db.execute(f"""CREATE TRIGGER nav_count_{name}_{event.lower()} AFTER {event} ON {name}
                           BEGIN UPDATE nav_counts SET total = total {sign} 1 WHERE name = '{name}'; END""")
    db.execute("CREATE INDEX idx_pois_name ON pois(name)")
    db.execute("PRAGMA user_version = 2")


def integrity(db):
    if db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
        raise storage.InputError("SQLite 完整性检查失败。")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise storage.InputError("数据库存在悬空外键，无法完成迁移。")
    if storage.catalog_counts(db) != {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
                                      for name in storage.READABLE}:
        raise storage.InputError("业务表或空间索引的计数不一致，无法完成迁移。")


def backup(source, target):
    """Reserve the file exclusively. Publish only after SQLite backup succeeds."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb"):
        pass
    try:
        with storage.connection(target) as dest:
            deadline = time.monotonic() + 300

            def progress(*_):
                if time.monotonic() > deadline:
                    raise storage.InputError("数据库复制超时，请在源库空闲时重试。")

            source.backup(dest, pages=256, progress=progress, sleep=.05)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def unique_file(directory, filename, purpose):
    now = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return directory / f"{Path(filename).stem[:80]}-{purpose}-{now}-{uuid.uuid4().hex[:8]}.sqlite"


def upgrade(db, path, *, backup_first):
    """Run each version step inside an immediate transaction."""
    if supported(db) == storage.VERSION:
        return None
    with storage.transaction(db):
        if supported(db) == storage.VERSION:
            return None
        saved = None
        if backup_first:
            saved = unique_file(path.parent / "migrations" / "backups", path.name, "v1")
            # BEGIN IMMEDIATE prevents writes while the separate source connection snapshots committed data.
            with storage.connection(path, readonly=True) as source:
                backup(source, saved)
        install_v2(db)
        if backup_first:
            integrity(db)
        return saved


def inspect(path):
    with storage.connection(path, readonly=True) as db:
        version = supported(db)
    return {"name": path.name, "schema": version, "target": storage.VERSION, "bytes": path.stat().st_size}


def migrate_copy(source_path, target):
    if source_path.resolve() == target.resolve():
        raise storage.InputError("迁移目标须是不同的新文件。")
    if target.exists():
        raise storage.InputError("迁移目标已存在。请选择新的文件名。")
    temporary = unique_file(target.parent, target.name, "working")
    try:
        with storage.connection(source_path, readonly=True) as source:
            supported(source)
            backup(source, temporary)
        with storage.connection(temporary) as db:
            version = supported(db)
            upgrade(db, temporary, backup_first=False)
            integrity(db)
        # Hard-link insertion in the same directory publishes atomically and never replaces a target.
        if os.name == "nt":
            temporary.rename(target)
        else:
            os.link(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return {"from": version, **inspect(target)}


def main():
    parser = argparse.ArgumentParser(description="检查或复制迁移 NavStore SQLite")
    parser.add_argument("source", type=Path)
    parser.add_argument("--to", type=Path, help="生成迁移副本的完整路径")
    args = parser.parse_args()
    try:
        result = migrate_copy(args.source, args.to) if args.to else inspect(args.source)
    except (storage.InputError, sqlite3.Error, OSError) as error:
        raise SystemExit(storage.format_error(error)) from error
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
