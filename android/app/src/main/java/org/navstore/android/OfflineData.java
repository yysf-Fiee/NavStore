package org.navstore.android;

import android.content.Context;
import android.content.res.AssetManager;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteException;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.Base64;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Set;
import java.util.zip.GZIPInputStream;

final class OfflineData {
    private static final String PREFIX = "navdata/";
    private static final String TILE_COLUMNS = "zoom_level, tile_column, tile_row, tile_data";
    private static final String TILE_KEY = "zoom_level=? AND tile_column=? AND tile_row=?";
    private final AssetManager assets;
    private final File directory;
    private final JSONObject release;
    private final File tiles;
    private final File places;

    OfflineData(Context context) throws Exception {
        assets = context.getAssets();
        directory = new File(context.getFilesDir(), "luojiashan");
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("无法创建应用存储目录。");
        try (InputStream stream = assets.open(PREFIX + "manifest.json")) {
            release = new JSONObject(new String(Binary.read(stream, 65536), StandardCharsets.UTF_8));
        }
        tiles = seed(base() + ".mbtiles", "luojiashan.mbtiles");
        places = seed("luojiashan-pois.sqlite", "places.sqlite");
    }

    private File seed(String asset, String name) throws IOException {
        File file = new File(directory, name);
        if (file.exists()) return file;
        File pending = File.createTempFile("seed-", ".part", directory);
        try (InputStream stream = assets.open(PREFIX + asset)) {
            Files.copy(stream, pending.toPath(), StandardCopyOption.REPLACE_EXISTING);
            Files.move(pending.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(pending.toPath());
        }
        return file;
    }

    private String base() throws Exception { return release.getJSONArray("versions").getString(0); }
    private String target() throws Exception { return release.getJSONArray("versions").getString(1); }
    private SQLiteDatabase open(File file, int mode) {
        return SQLiteDatabase.openDatabase(file.getAbsolutePath(), null, mode | SQLiteDatabase.NO_LOCALIZED_COLLATORS);
    }

    JSONObject status() throws Exception {
        try (SQLiteDatabase db = open(tiles, SQLiteDatabase.OPEN_READONLY)) {
            String version = metadata(db, "version");
            JSONObject state = new JSONObject().put("version", version).put("target", target())
                    .put("bounds", release.getJSONArray("bounds")).put("minzoom", release.getInt("minzoom"))
                    .put("maxzoom", release.getInt("maxzoom")).put("attribution", release.getString("attribution"));
            try (Cursor logs = db.rawQuery("SELECT name FROM sqlite_master WHERE type='table' AND name='navstore_update'", null)) {
                if (logs.moveToFirst()) {
                    try (Cursor log = db.rawQuery("SELECT changes, bytes, applied FROM navstore_update ORDER BY id DESC LIMIT 1", null)) {
                        if (log.moveToFirst()) state.put("update", new JSONObject().put("changes", log.getInt(0))
                                .put("bytes", log.getInt(1)).put("applied", log.getLong(2)));
                    }
                }
            }
            return state;
        }
    }

    JSONObject tile(JSONObject request) throws Exception {
        int z = request.getInt("z"), x = request.getInt("x"), y = request.getInt("y");
        checkAddress(z, x, y);
        try (SQLiteDatabase db = open(tiles, SQLiteDatabase.OPEN_READONLY);
                Cursor row = db.rawQuery("SELECT tile_data FROM tiles WHERE " + TILE_KEY,
                        strings(z, x, (1 << z) - y - 1))) {
            if (!row.moveToFirst()) return new JSONObject().put("pbf", JSONObject.NULL);
            byte[] payload = row.getBlob(0);
            if (payload.length >= 2 && payload[0] == 31 && (payload[1] & 255) == 139) {
                try (InputStream stream = new GZIPInputStream(new ByteArrayInputStream(payload))) {
                    payload = Binary.read(stream, 5 * 1024 * 1024);
                }
            }
            return new JSONObject().put("pbf", Base64.getEncoder().encodeToString(payload));
        }
    }

    JSONObject query(JSONObject request) throws Exception {
        JSONArray box = request.getJSONArray("box");
        if (box.length() != 4) throw new IllegalArgumentException("查询范围需要四个边界。");
        double west = box.getDouble(0), south = box.getDouble(1), east = box.getDouble(2), north = box.getDouble(3);
        if (!(west >= -180 && east <= 180 && west <= east && south >= -90 && north <= 90 && south <= north))
            throw new IllegalArgumentException("查询范围无效。");
        String[] exact = strings(west, east, south, north);
        String check = " WHERE p.lon BETWEEN ? AND ? AND p.lat BETWEEN ? AND ?";
        String indexed = " AND r.max_lon>=? AND r.min_lon<=? AND r.max_lat>=? AND r.min_lat<=?";
        String fields = "SELECT p.id,p.name,p.category,p.lon,p.lat FROM pois p";
        String limit = " ORDER BY p.id LIMIT 301";
        String[] arguments = {exact[0], exact[1], exact[2], exact[3], exact[0], exact[1], exact[2], exact[3]};
        try (SQLiteDatabase db = open(places, SQLiteDatabase.OPEN_READONLY)) {
            try {
                return rows(db, fields + " JOIN pois_rtree r ON r.id=p.id" + check + indexed + limit, arguments, true);
            } catch (SQLiteException error) {
                if (error.getMessage() == null || !error.getMessage().contains("no such module: rtree")) throw error;
                return rows(db, fields + check + limit, exact, false);
            }
        }
    }

    private static JSONObject rows(SQLiteDatabase db, String sql, String[] arguments, boolean indexed) throws Exception {
        JSONArray list = new JSONArray();
        boolean truncated = false;
        try (Cursor row = db.rawQuery(sql, arguments)) {
            while (row.moveToNext()) {
                if (list.length() == 300) { truncated = true; break; }
                list.put(new JSONObject().put("id", row.getLong(0)).put("name", row.getString(1))
                        .put("category", row.getString(2)).put("lon", row.getDouble(3)).put("lat", row.getDouble(4)));
            }
        }
        return new JSONObject().put("rows", list).put("indexed", indexed).put("truncated", truncated);
    }

    JSONObject update() throws Exception {
        byte[] compressed;
        try (InputStream stream = assets.open(PREFIX + "r1-r2.delta.gz")) {
            compressed = Binary.read(stream, 2 * 1024 * 1024);
        }
        JSONObject expected = release.getJSONObject("delta");
        if (!Binary.hex(Binary.sha256().digest(compressed)).equals(expected.getString("sha256")))
            throw new IOException("内置差量的校验值不匹配。");
        JSONObject patch;
        try (InputStream stream = new GZIPInputStream(new ByteArrayInputStream(compressed))) {
            patch = new JSONObject(new String(Binary.read(stream, 8 * 1024 * 1024), StandardCharsets.UTF_8));
        }
        if (patch.getInt("schema") != 1 || !base().equals(patch.getString("base")) ||
                !target().equals(patch.getString("target")) || !expected.getString("base_hash").equals(patch.getString("before")))
            throw new IOException("差量版本与珞珈山清单不一致。");
        int changes = 0;
        try (SQLiteDatabase db = open(tiles, SQLiteDatabase.OPEN_READWRITE)) {
            db.beginTransaction();
            try {
                String current = metadata(db, "version");
                if (!base().equals(current)) throw new IOException("已安装版本与差量起始版本不符。");
                if (!fingerprint(db).equals(patch.getString("before"))) throw new IOException("旧版瓦片校验失败。");
                JSONObject layout = patch.getJSONObject("layout");
                for (String field : new String[]{"format", "bounds", "minzoom", "maxzoom"})
                    if (!metadata(db, field).equals(layout.getString(field))) throw new IOException("瓦片布局不匹配。");
                Set<String> touched = new HashSet<>();
                for (String operation : new String[]{"delete", "put"}) {
                    JSONArray entries = patch.getJSONArray(operation);
                    for (int i = 0; i < entries.length(); i++) {
                        JSONArray entry = entries.getJSONArray(i);
                        boolean put = operation.equals("put");
                        if (entry.length() != (put ? 4 : 3)) throw new IOException("差量操作格式无效。");
                        int z = entry.getInt(0), x = entry.getInt(1), y = entry.getInt(2);
                        checkAddress(z, x, y);
                        if (!touched.add(z + "/" + x + "/" + y)) throw new IOException("重复瓦片操作。");
                        if (put) {
                            byte[] payload = Base64.getDecoder().decode(entry.getString(3));
                            if (payload.length == 0 || payload.length > 5 * 1024 * 1024) throw new IOException("瓦片大小无效。");
                            db.execSQL("INSERT OR REPLACE INTO tiles (" + TILE_COLUMNS + ") VALUES (?,?,?,?)",
                                    new Object[]{z, x, y, payload});
                        } else if (db.delete("tiles", TILE_KEY, strings(z, x, y)) != 1)
                            throw new IOException("差量删除位置在旧版瓦片中不存在。");
                    }
                }
                if (!fingerprint(db).equals(patch.getString("after"))) throw new IOException("新版瓦片校验失败，已回滚。");
                JSONObject meta = patch.getJSONObject("metadata");
                db.execSQL("UPDATE metadata SET value=? WHERE name='version'", new Object[]{target()});
                for (String key : new String[]{"attribution","description","json"}) {
                    db.delete("metadata", "name=?", new String[]{key});
                    if (meta.has(key)) db.execSQL("INSERT INTO metadata VALUES (?,?)", new Object[]{key, meta.getString(key)});
                }
                changes = touched.size();
                db.execSQL("CREATE TABLE IF NOT EXISTS navstore_update "
                        + "(id INTEGER PRIMARY KEY, changes INTEGER, bytes INTEGER, applied INTEGER)");
                db.execSQL("INSERT INTO navstore_update(changes,bytes,applied) VALUES (?,?,?)",
                        new Object[]{changes, compressed.length, System.currentTimeMillis()});
                db.setTransactionSuccessful();
            } finally { db.endTransaction(); }
        }
        return status();
    }

    private static String metadata(SQLiteDatabase db, String name) throws IOException {
        try (Cursor row = db.rawQuery("SELECT value FROM metadata WHERE name=?", new String[]{name})) {
            if (row.moveToFirst()) return row.getString(0);
            throw new IOException("缺少瓦片元数据 " + name);
        }
    }

    private static String fingerprint(SQLiteDatabase db) {
        MessageDigest digest = Binary.sha256();
        try (Cursor row = db.rawQuery("SELECT " + TILE_COLUMNS + " FROM tiles ORDER BY zoom_level,tile_column,tile_row", null)) {
            while (row.moveToNext()) Binary.addTile(digest, row.getInt(0), row.getInt(1), row.getInt(2), row.getBlob(3));
        }
        return Binary.hex(digest.digest());
    }

    private void checkAddress(int z, int x, int y) throws Exception {
        if (z < release.getInt("minzoom") || z > release.getInt("maxzoom") || x < 0 || y < 0 || x >= (1 << z) || y >= (1 << z))
            throw new IllegalArgumentException("瓦片坐标超出范围。");
    }

    private static String[] strings(Object... values) {
        String[] output = new String[values.length];
        for (int i = 0; i < values.length; i++) output[i] = values[i].toString();
        return output;
    }
}
