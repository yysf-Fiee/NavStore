"""Run the desktop server until its owning window closes the control pipe."""

import argparse
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path

import app
import offline
import offline_sources
import storage
from private_data import CIPHER_VERSION


def seed_database(target):
    if target.exists():
        return
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as staging:
        temp = Path(staging.name)
    try:
        shutil.copyfile(storage.ROOT / "data" / "hubei-osm.sqlite", temp)
        try:
            temp.rename(target)  # On Windows rename fails rather than replacing a concurrent seed.
        except FileExistsError:
            pass
    finally:
        temp.unlink(missing_ok=True)


class DesktopServer(app.NavServer):
    daemon_threads = False

    def get_request(self):
        client, address = super().get_request()
        client.settimeout(10)
        return client, address


def run(profile):
    if not CIPHER_VERSION:
        raise storage.InputError("随安装包提供的 SQLCipher 驱动无法加载。请重新安装 NavStore。")
    profile.mkdir(parents=True, exist_ok=True)
    database = profile / "hubei-osm.sqlite"
    seed_database(database)
    sources = offline_sources.Sources(osm_path=database, fixtures=False)
    with offline.Offline(profile / "offline", sources) as packages:
        storage.initialize(database)
        (profile / "migrations" / "inbox").mkdir(parents=True, exist_ok=True)
        with DesktopServer(database, 0, packages=packages) as server:
            worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .1})
            worker.start()
            try:
                print(server.origin, flush=True)
                print(app.describe_vault(server.vault), file=sys.stderr, flush=True)
                for line in sys.stdin:
                    if line.strip() == "stop":
                        break
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", type=Path)
    try:
        run(parser.parse_args().profile.resolve())
    except (OSError, ValueError, sqlite3.Error) as error:
        sys.exit(storage.format_error(error))
