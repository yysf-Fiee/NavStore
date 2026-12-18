package org.navstore.android;

import android.database.Cursor;
import net.zetetic.database.sqlcipher.SQLiteDatabase;
import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.Arrays;

final class Vault {
    private final File file;
    private SQLiteDatabase connection;
    private String version;

    Vault(File directory) { file = new File(directory, "navstore-private.sqlcipher"); }

    JSONObject state() throws Exception {
        return new JSONObject().put("initialized", file.exists()).put("unlocked", connection != null)
                .put("version", version == null ? JSONObject.NULL : version);
    }

    JSONObject unlock(JSONObject request) throws Exception {
        if (connection != null) throw new IllegalStateException("加密库已解锁。");
        String password = request.getString("password");
        if (password.length() < 12 || password.length() > 256)
            throw new IllegalArgumentException("口令长度须在 12 至 256 个字符之间。");
        try { System.loadLibrary("sqlcipher"); }
        catch (UnsatisfiedLinkError error) { throw new IOException("此设备无法加载 SQLCipher。", error); }
        byte[] secret = password.getBytes(StandardCharsets.UTF_8);
        try {
            if (!file.exists()) create(secret);
            connection = SQLiteDatabase.openDatabase(file.getAbsolutePath(), secret, null,
                    SQLiteDatabase.OPEN_READWRITE, database -> {}, null);
            version = checkKey(connection);
            return state();
        } catch (RuntimeException error) {
            lock();
            throw new IOException("口令不正确，或加密库无法打开。", error);
        } catch (IOException error) {
            lock();
            throw error;
        } finally { Arrays.fill(secret, (byte) 0); }
    }

    private void create(byte[] secret) throws IOException {
        File pending = File.createTempFile("vault-", ".part", file.getParentFile());
        try {
            try (SQLiteDatabase db = SQLiteDatabase.openOrCreateDatabase(pending, secret, null, database -> {}, null)) {
                checkKey(db);
                db.execSQL("CREATE TABLE records(id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
                        + "note TEXT NOT NULL, saved INTEGER NOT NULL)");
            }
            Files.move(pending.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(pending.toPath());
        }
    }

    private static String checkKey(SQLiteDatabase database) throws IOException {
        try (Cursor cipher = database.rawQuery("PRAGMA cipher_version", (String[]) null);
                Cursor schema = database.rawQuery("SELECT count(*) FROM sqlite_master", (String[]) null)) {
            if (!cipher.moveToFirst() || cipher.isNull(0) || !schema.moveToFirst())
                throw new IOException("无法验证 SQLCipher 加密库。");
            return cipher.getString(0);
        }
    }

    private SQLiteDatabase unlocked() {
        if (connection == null) throw new IllegalStateException("请先解锁加密库。");
        return connection;
    }

    JSONObject list() throws Exception {
        JSONArray records = new JSONArray();
        try (Cursor row = unlocked().rawQuery("SELECT id,title,note,saved FROM records ORDER BY id DESC LIMIT 100",
                (String[]) null)) {
            while (row.moveToNext()) records.put(new JSONObject().put("id", row.getLong(0))
                    .put("title", row.getString(1)).put("note", row.getString(2)).put("saved", row.getLong(3)));
        }
        return new JSONObject().put("rows", records);
    }

    JSONObject save(JSONObject request) throws Exception {
        String title = request.getString("title").trim(), note = request.getString("note");
        if (title.isEmpty() || title.length() > 80 || note.length() > 2000)
            throw new IllegalArgumentException("标题需要 1 至 80 个字符，备注最长 2000 字。");
        unlocked().execSQL("INSERT INTO records(title,note,saved) VALUES(?,?,?)",
                new Object[]{title, note, System.currentTimeMillis()});
        return list();
    }

    void lock() {
        SQLiteDatabase db = connection;
        connection = null;
        version = null;
        if (db != null) db.close();
    }
}
