package org.navstore.android;

import android.app.Activity;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.TextView;

import androidx.webkit.WebViewAssetLoader;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final String ORIGIN = "https://" + HOST;
    private static final String HOME = ORIGIN + "/assets/index.html";
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private Vault vault;
    private OfflineData data;
    private WebView browser;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            TextView text = new TextView(this);
            text.setText("NavStore 需要支持本地消息的 Android System WebView。请更新系统 WebView 后重试。");
            text.setPadding(32, 32, 32, 32);
            setContentView(text);
            return;
        }
        vault = new Vault(getFilesDir());
        WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this)).build();
        browser = new WebView(this);
        browser.getSettings().setJavaScriptEnabled(true);
        browser.getSettings().setAllowFileAccess(false);
        browser.getSettings().setAllowContentAccess(false);
        browser.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri address = request.getUrl();
                if (!localOrigin(address)) return missing();
                WebResourceResponse result = loader.shouldInterceptRequest(address);
                if (result == null) return missing();
                Map<String, String> headers = new HashMap<>();
                if (result.getResponseHeaders() != null) headers.putAll(result.getResponseHeaders());
                headers.put("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
                        + "font-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
                result.setResponseHeaders(headers);
                return result;
            }

            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !HOME.equals(request.getUrl().toString());
            }
        });
        WebViewCompat.addWebMessageListener(browser, "NavStoreNative", Collections.singleton(ORIGIN),
                (view, message, source, mainFrame, reply) -> {
                    if (!mainFrame || !localOrigin(source)) return;
                    String payload = message.getData();
                    if (payload == null || payload.length() > 16000 || worker.isShutdown()) return;
                    worker.execute(() -> {
                        JSONObject response = new JSONObject();
                        try {
                            JSONObject request = new JSONObject(payload);
                            response.put("id", request.getLong("id"));
                            response.put("data", dispatch(request));
                        } catch (Exception error) {
                            try { response.put("error", error.getMessage() == null ? "本地操作失败。" : error.getMessage()); }
                            catch (Exception ignored) { return; }
                        }
                        String encoded = response.toString();
                        runOnUiThread(() -> { if (!isDestroyed()) reply.postMessage(encoded); });
                    });
                });
        setContentView(browser);
        browser.loadUrl(HOME);
    }

    private static boolean localOrigin(Uri address) {
        return "https".equals(address.getScheme()) && HOST.equals(address.getHost())
                && (address.getPort() == -1 || address.getPort() == 443);
    }

    private static WebResourceResponse missing() {
        return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found",
                Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
    }

    private JSONObject dispatch(JSONObject request) throws Exception {
        String action = request.getString("action");
        switch (action) {
            case "vault": return vault.state();
            case "unlock": return vault.unlock(request);
            case "lock": vault.lock(); return vault.state();
            case "records": return vault.list();
            case "save": return vault.save(request);
            default:
                if (data == null) data = new OfflineData(this);
                switch (action) {
                    case "map": return data.status();
                    case "tile": return data.tile(request);
                    case "query": return data.query(request);
                    case "update": return data.update();
                    default: throw new IllegalArgumentException("未知本地操作。");
                }
        }
    }

    @Override public void onStop() {
        if (browser != null) browser.evaluateJavascript("forgetVault()", null);
        if (vault != null) worker.execute(vault::lock);
        super.onStop();
    }

    @Override public void onDestroy() {
        if (vault != null) worker.execute(vault::lock);
        worker.shutdown();
        if (browser != null) browser.destroy();
        super.onDestroy();
    }
}
