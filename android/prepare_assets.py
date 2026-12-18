"""Prepare a clean, read-only POI subset and share the desktop's vector renderer."""
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
ROOT = PROJECT.parent
ASSETS = PROJECT / "app/src/main/assets"
RELEASE = ROOT / "releases/luojiashan"


def main():
    manifest = json.loads((RELEASE / "manifest.json").read_text(encoding="utf-8"))
    data = ASSETS / "navdata"
    data.mkdir(parents=True, exist_ok=True)
    for file in ("manifest.json", manifest["versions"][0] + ".mbtiles", "r1-r2.delta.gz"):
        shutil.copy2(RELEASE / file, data / file)
    database = data / "luojiashan-pois.sqlite"
    database.unlink(missing_ok=True)
    west, south, east, north = manifest["bounds"]
    source = (ROOT / "data/wuhan-osm.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(source, uri=True)) as incoming, closing(sqlite3.connect(database)) as output:
        output.executescript("""
            CREATE TABLE pois (id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
                               lon REAL NOT NULL, lat REAL NOT NULL);
            CREATE VIRTUAL TABLE pois_rtree USING rtree(id,min_lon,max_lon,min_lat,max_lat);
        """)
        rows = incoming.execute("SELECT id,name,category,lon,lat FROM pois WHERE "
                                "lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? ORDER BY id", (west, east, south, north))
        with output:
            output.executemany("INSERT INTO pois VALUES (?,?,?,?,?)", rows)
            output.execute("INSERT INTO pois_rtree SELECT id,lon,lon,lat,lat FROM pois")
        count = output.execute("SELECT count(*) FROM pois").fetchone()[0]
        assert count > 0 and output.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    (ASSETS / "fonts").mkdir(exist_ok=True)
    for name in ("InterVariable.woff2", "Inter-OFL.txt"):
        shutil.copy2(ROOT / "web/fonts" / name, ASSETS / "fonts")
    source_js = (ROOT / "web/offline.js").read_text(encoding="utf-8")
    renderer = source_js[source_js.index("  function* protobuf"):source_js.index("  async function readTile")]
    (ASSETS / "pbf.js").write_text("// Generated from NavStore/web/offline.js.\n" + renderer, encoding="utf-8")
    print(f"Bundled {count} real POIs, R*Tree, base MBTiles, and compressed delta.")


if __name__ == "__main__":
    main()
