package org.navstore.android;

import android.content.Context;
import android.content.ContextWrapper;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import java.io.File;
import java.io.IOException;
import java.nio.file.Files;

import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public final class OfflineJourneyTest {
    @Test public void queryAndUpdateSurviveReopen() throws Exception {
        Context context = isolatedContext();
        OfflineData atlas = new OfflineData(context);
        JSONObject status = atlas.status();
        assertEquals("2026.11.23-r1", status.getString("version"));
        JSONObject result = atlas.query(new JSONObject().put("box", new JSONArray("[114.359,30.534,114.366,30.541]")));
        assertTrue("Target phone must support R*Tree", result.getBoolean("indexed"));
        assertFalse(result.getBoolean("truncated"));
        assertEquals(61, result.getJSONArray("rows").length());
        JSONObject report = atlas.update();
        assertEquals(4, report.getJSONObject("update").getInt("changes"));
        assertEquals("2026.11.23-r2", new OfflineData(context).status().getString("version"));
    }

    @Test public void sqlcipherWrongKeyDoesNotReplaceVault() throws Exception {
        File root = isolatedContext().getFilesDir();
        JSONObject credential = new JSONObject().put("password","instrumentation-only-test-key");
        Vault first = new Vault(root);
        assertTrue(first.unlock(credential).getString("version").startsWith("4."));
        first.save(new JSONObject().put("title","离线记录").put("note","可重开"));
        first.lock();

        Vault second = new Vault(root);
        try {
            second.unlock(new JSONObject().put("password","incorrect-instrumentation-key"));
            fail("Incorrect password must fail");
        } catch (IOException expected) { assertFalse(second.state().getBoolean("unlocked")); }
        try {
            second.unlock(credential);
            assertEquals("可重开", second.list().getJSONArray("rows").getJSONObject(0).getString("note"));
        } finally { second.lock(); }
    }

    private static Context isolatedContext() throws Exception {
        Context app = InstrumentationRegistry.getInstrumentation().getTargetContext();
        File temporary = Files.createTempDirectory(app.getCacheDir().toPath(), "journey-").toFile();
        return new ContextWrapper(app) {
            @Override public File getFilesDir() { return temporary; }
        };
    }
}
