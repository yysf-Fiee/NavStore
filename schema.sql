-- NavStore v1. EPSG:4326 coordinates (longitude, latitude); XYZ tiles.
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS app_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS roads (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL CHECK (length(trim(name)) > 0),
  road_class TEXT NOT NULL DEFAULT 'local'
    CHECK (road_class IN ('motorway','trunk','primary','secondary','local','path')),
  speed_kmh REAL NOT NULL DEFAULT 30 CHECK (speed_kmh > 0 AND speed_kmh <= 200)
) STRICT;

CREATE TABLE IF NOT EXISTS nodes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL DEFAULT '',
  lon REAL NOT NULL CHECK (lon BETWEEN -180 AND 180),
  lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
  elevation_m REAL
) STRICT;

CREATE TABLE IF NOT EXISTS edges (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  road_id INTEGER NOT NULL REFERENCES roads(id) ON DELETE RESTRICT,
  from_node_id INTEGER NOT NULL REFERENCES nodes(id) ON DELETE RESTRICT,
  to_node_id INTEGER NOT NULL REFERENCES nodes(id) ON DELETE RESTRICT,
  geometry TEXT NOT NULL CHECK (json_valid(geometry) AND json_type(geometry) = 'array'
    AND json_array_length(geometry) BETWEEN 2 AND 4096),
  length_m REAL NOT NULL CHECK (length_m > 0),
  access TEXT NOT NULL DEFAULT 'all' CHECK (access IN ('all','motor_vehicle','foot','bicycle')),
  CHECK (from_node_id <> to_node_id)
) STRICT;

CREATE TABLE IF NOT EXISTS pois (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL CHECK (length(trim(name)) > 0),
  category TEXT NOT NULL CHECK (length(trim(category)) > 0),
  address TEXT NOT NULL DEFAULT '',
  lon REAL NOT NULL CHECK (lon BETWEEN -180 AND 180),
  lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
  node_id INTEGER REFERENCES nodes(id) ON DELETE SET NULL
) STRICT;

CREATE TABLE IF NOT EXISTS tiles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  layer TEXT NOT NULL CHECK (length(trim(layer)) > 0),
  z INTEGER NOT NULL CHECK (z BETWEEN 0 AND 22),
  x INTEGER NOT NULL CHECK (x >= 0 AND x < (1 << z)),
  y INTEGER NOT NULL CHECK (y >= 0 AND y < (1 << z)),
  format TEXT NOT NULL CHECK (format IN ('pbf','png','jpg','webp')),
  tile_data BLOB NOT NULL CHECK (length(tile_data) BETWEEN 1 AND 5242880),
  UNIQUE (layer, z, x, y)
) STRICT;

CREATE TABLE IF NOT EXISTS user_data (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('favorite','history','search')),
  label TEXT NOT NULL CHECK (length(trim(label)) > 0),
  poi_id INTEGER REFERENCES pois(id) ON DELETE SET NULL,
  payload TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload) AND json_type(payload) = 'object'),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
) STRICT;

CREATE INDEX IF NOT EXISTS idx_roads_name ON roads(name);
CREATE INDEX IF NOT EXISTS idx_edges_road_id ON edges(road_id);
CREATE INDEX IF NOT EXISTS idx_edges_from_node ON edges(from_node_id);
CREATE INDEX IF NOT EXISTS idx_edges_to_node ON edges(to_node_id);
CREATE INDEX IF NOT EXISTS idx_pois_category_name ON pois(category, name);
CREATE INDEX IF NOT EXISTS idx_pois_node_id ON pois(node_id);
CREATE INDEX IF NOT EXISTS idx_user_kind_created_at ON user_data(kind, created_at);
CREATE INDEX IF NOT EXISTS idx_user_poi_id ON user_data(poi_id);

CREATE VIRTUAL TABLE IF NOT EXISTS nodes_rtree USING rtree(id, min_lon, max_lon, min_lat, max_lat);
CREATE VIRTUAL TABLE IF NOT EXISTS pois_rtree USING rtree(id, min_lon, max_lon, min_lat, max_lat);
CREATE VIRTUAL TABLE IF NOT EXISTS edges_rtree USING rtree(id, min_lon, max_lon, min_lat, max_lat);

CREATE TRIGGER IF NOT EXISTS nodes_ai AFTER INSERT ON nodes BEGIN
  INSERT INTO nodes_rtree VALUES (new.id, new.lon, new.lon, new.lat, new.lat);
END;
CREATE TRIGGER IF NOT EXISTS nodes_au AFTER UPDATE OF id, lon, lat ON nodes BEGIN
  DELETE FROM nodes_rtree WHERE id = old.id;
  INSERT INTO nodes_rtree VALUES (new.id, new.lon, new.lon, new.lat, new.lat);
END;
CREATE TRIGGER IF NOT EXISTS nodes_ad AFTER DELETE ON nodes BEGIN
  DELETE FROM nodes_rtree WHERE id = old.id;
END;
CREATE TRIGGER IF NOT EXISTS nodes_guard_coordinates BEFORE UPDATE OF lon, lat ON nodes
WHEN (new.lon <> old.lon OR new.lat <> old.lat)
  AND (EXISTS (SELECT 1 FROM edges WHERE from_node_id = old.id)
    OR EXISTS (SELECT 1 FROM edges WHERE to_node_id = old.id))
BEGIN
  SELECT RAISE(ABORT, 'node coordinates are referenced by an edge');
END;

CREATE TRIGGER IF NOT EXISTS pois_ai AFTER INSERT ON pois BEGIN
  INSERT INTO pois_rtree VALUES (new.id, new.lon, new.lon, new.lat, new.lat);
END;
CREATE TRIGGER IF NOT EXISTS pois_au AFTER UPDATE OF id, lon, lat ON pois BEGIN
  DELETE FROM pois_rtree WHERE id = old.id;
  INSERT INTO pois_rtree VALUES (new.id, new.lon, new.lon, new.lat, new.lat);
END;
CREATE TRIGGER IF NOT EXISTS pois_ad AFTER DELETE ON pois BEGIN
  DELETE FROM pois_rtree WHERE id = old.id;
END;

-- SQLite views share the geometry checks and MBR calculation between triggers.
CREATE VIEW IF NOT EXISTS edge_geometry_bounds AS
SELECT e.id,
       min(CASE WHEN p.type = 'array' THEN json_extract(p.value, '$[0]') END) AS min_lon,
       max(CASE WHEN p.type = 'array' THEN json_extract(p.value, '$[0]') END) AS max_lon,
       min(CASE WHEN p.type = 'array' THEN json_extract(p.value, '$[1]') END) AS min_lat,
       max(CASE WHEN p.type = 'array' THEN json_extract(p.value, '$[1]') END) AS max_lat,
       sum(CASE WHEN p.type = 'array' AND json_array_length(p.value) = 2
           AND json_type(p.value, '$[0]') IN ('integer','real')
           AND json_type(p.value, '$[1]') IN ('integer','real')
           AND json_extract(p.value, '$[0]') BETWEEN -180 AND 180
           AND json_extract(p.value, '$[1]') BETWEEN -90 AND 90
           THEN 0 ELSE 1 END) AS invalid_points,
       a.lon = json_extract(e.geometry, '$[0][0]')
         AND a.lat = json_extract(e.geometry, '$[0][1]')
         AND b.lon = json_extract(e.geometry, '$[#-1][0]')
         AND b.lat = json_extract(e.geometry, '$[#-1][1]') AS endpoints_match
FROM edges AS e
JOIN nodes AS a ON a.id = e.from_node_id
JOIN nodes AS b ON b.id = e.to_node_id
JOIN json_each(e.geometry) AS p
GROUP BY e.id;

CREATE TRIGGER IF NOT EXISTS edges_ai AFTER INSERT ON edges BEGIN
  INSERT INTO edges_rtree
    SELECT id, min_lon, max_lon, min_lat, max_lat FROM edge_geometry_bounds
    WHERE id = new.id AND invalid_points = 0 AND endpoints_match;
  SELECT CASE WHEN changes() <> 1 THEN RAISE(ABORT, 'invalid edge geometry or endpoints') END;
END;
CREATE TRIGGER IF NOT EXISTS edges_au AFTER UPDATE OF id, from_node_id, to_node_id, geometry ON edges BEGIN
  DELETE FROM edges_rtree WHERE id = old.id;
  INSERT INTO edges_rtree
    SELECT id, min_lon, max_lon, min_lat, max_lat FROM edge_geometry_bounds
    WHERE id = new.id AND invalid_points = 0 AND endpoints_match;
  SELECT CASE WHEN changes() <> 1 THEN RAISE(ABORT, 'invalid edge geometry or endpoints') END;
END;
CREATE TRIGGER IF NOT EXISTS edges_ad AFTER DELETE ON edges BEGIN
  DELETE FROM edges_rtree WHERE id = old.id;
END;

PRAGMA application_id = 1312904787;
PRAGMA user_version = 1;
COMMIT;
