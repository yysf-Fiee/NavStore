"""Check the actual mobile assets against the retained NavStore OSM source."""
import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
ROOT = PROJECT.parent
sys.path.insert(0, str(ROOT))
import incremental

data = PROJECT / "app/src/main/assets/navdata"
release = ROOT / "releases/luojiashan"


def check():
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    base, target = manifest["versions"]
    patch = (data / "r1-r2.delta.gz").read_bytes()
    assert hashlib.sha256(patch).hexdigest() == manifest["delta"]["sha256"]
    document = json.loads(gzip.decompress(patch))
    west, south, east, north = manifest["bounds"]
    ranges = [(west, east, south, north), (114.359, 114.366, 30.534, 30.541)]
    query = "SELECT p.id,p.name,p.category,p.lon,p.lat FROM pois p"
    exact = " WHERE p.lon BETWEEN ? AND ? AND p.lat BETWEEN ? AND ?"
    indexed = " AND r.max_lon>=? AND r.min_lon<=? AND r.max_lat>=? AND r.min_lat<=?"
    with closing(sqlite3.connect(data / "luojiashan-pois.sqlite")) as phone, \
            closing(sqlite3.connect((ROOT / "data/wuhan-osm.sqlite").as_uri()+"?mode=ro", uri=True)) as desktop:
        for box in ranges:
            reference = desktop.execute(query + exact + " ORDER BY p.id", box).fetchall()
            actual = phone.execute(query + " JOIN pois_rtree r ON r.id=p.id" + exact + indexed + " ORDER BY p.id",
                                   (*box,*box)).fetchall()
            assert actual == reference and actual
            print("Desktop/mobile asset POI match:", len(actual))
    with tempfile.TemporaryDirectory(dir=PROJECT) as temporary:
        local = Path(temporary) / "phone.mbtiles"
        shutil.copy2(data / (base + ".mbtiles"), local)
        with closing(sqlite3.connect(local)) as db:
            report = incremental.apply(db, patch, base, target)
            assert report["changes"] == 4 and report["tile_count"] == 39
            assert incremental.fingerprint(incremental.index(db)) == document["after"]
        with closing(sqlite3.connect(local)) as db, closing(sqlite3.connect(release / (target+".mbtiles"))) as reference:
            assert incremental.index(db) == incremental.index(reference)
            assert db.execute("SELECT value FROM metadata WHERE name='version'").fetchone()[0] == target
    print("Embedded delta passed with 4 operations and all 39 final tiles matching the Android reference assets.")


if __name__ == "__main__":
    check()
