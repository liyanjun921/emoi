package app.emoi.reality;

import android.annotation.SuppressLint;
import android.net.Uri;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Consumer;

/** A single room's packaged controller. The API and relay secret stay on the native side. */
final class WhisperPanel {
    private static final String ORIGIN = "https://controls.emoi.invalid/";
    private final MessagesActivity activity;
    private final String room;
    private final OwnerApi owner;
    private final WebView view;
    private final BleBridge bridge;
    private final Runnable dismiss;
    private final ExecutorService stream = Executors.newSingleThreadExecutor();
    private volatile HttpURLConnection connection;
    private volatile boolean closed;
    private boolean started;
    private Consumer<JSONObject> waiting;
    private final Runnable deadline = () -> complete(null);

    private void complete(JSONObject grant) {
        activity.main.removeCallbacks(deadline);
        Consumer<JSONObject> callback = waiting;
        waiting = null;
        if (callback != null) callback.accept(grant);
    }
    private String mode = "";

    @SuppressLint("SetJavaScriptEnabled")
    WhisperPanel(MessagesActivity activity, OwnerApi owner, String id, Runnable dismiss) {
        this.activity = activity;
        this.owner = owner;
        this.room = OwnerApi.id(id);
        this.dismiss = dismiss;
        view = new WebView(activity);
        bridge = new BleBridge(view, activity);
        var settings = view.getSettings();
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setBlockNetworkLoads(true);
        settings.setDomStorageEnabled(true);
        settings.setJavaScriptEnabled(true);
        settings.setUserAgentString(settings.getUserAgentString() + " AionChatApp/1.28 Emoi/1.2");
        view.addJavascriptInterface(bridge, "AionBle");
        view.addJavascriptInterface(new Object() {
            @JavascriptInterface public void resize(String value) {
                activity.main.post(() -> layout(value));
            }
        }, "EmoiPanel");
        view.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest request) {
                return request.isForMainFrame() || !allowed(request.getUrl());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView w, WebResourceRequest r) {
                Uri url = r.getUrl();
                if (allowed(url) && "GET".equals(r.getMethod())) {
                    String path = url.getPath().substring(1);
                    String mime = path.endsWith(".js") ? "application/javascript" :
                            path.endsWith(".css") ? "text/css" : "text/html";
                    try {
                        return new WebResourceResponse(mime, "UTF-8", activity.getAssets().open(path));
                    } catch (IOException ignored) {}
                }
                return new WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden", null,
                        new ByteArrayInputStream(new byte[0]));
            }
            @Override public void onPageFinished(WebView w, String url) {
                if (closed || started || !url.startsWith(ORIGIN + "controls.html?room=")) return;
                started = true;
                stream.execute(WhisperPanel.this::subscribe);
            }
            @Override public boolean onRenderProcessGone(WebView w, android.webkit.RenderProcessGoneDetail detail) {
                if (!closed) dismiss.run();
                return true;
            }
        });
        activity.page.addView(view, 2);
        layout("open");
        view.loadUrl(ORIGIN + "controls.html?room=" + room);
    }

    private static boolean allowed(Uri uri) {
        return "https".equals(uri.getScheme()) && "controls.emoi.invalid".equals(uri.getAuthority())
                && uri.getEncodedPath() != null && uri.getEncodedPath().matches(
                "/(controls[.](html|js)|emoi-whisper-device[.]js|emoi-imessage[.]css|aionshome/(toy-[a-z-]+[.](js|html|css)|emoi-bridge[.]js))");
    }

    private void layout(String value) {
        if (closed || mode.equals(value)) return;
        if ("close".equals(value)) { dismiss.run(); return; }
        mode = value;
        boolean expanded = "open".equals(mode);
        for (int i = 3; i < activity.page.getChildCount(); i++)
            activity.page.getChildAt(i).setVisibility(expanded ? View.GONE : View.VISIBLE);
        view.setLayoutParams(expanded ? new LinearLayout.LayoutParams(-1, 0, 1) :
                new LinearLayout.LayoutParams(-1, activity.dp(64)));
    }

    void open() {
        if (!closed) view.evaluateJavascript("window.EmoiWhisperDevice?.open('" + room + "')", null);
    }

    void prepare(Consumer<JSONObject> next) {
        if (closed || !started) { next.accept(null); return; }
        waiting = next;
        activity.main.postDelayed(deadline, 1500);
        view.evaluateJavascript("window.EmoiWhisperDevice?.prepare('" + room + "') || null", value -> {
            JSONObject grant = null;
            if (!closed && value != null && value.startsWith("{")) {
                try { grant = new JSONObject(value); } catch (org.json.JSONException ignored) {}
            }
            if (waiting == next) complete(grant);
        });
    }

    private void subscribe() {
        while (!closed) {
            HttpURLConnection current = null;
            try {
                current = owner.replyEvents(room);
                connection = current;
                if (closed) return;
                int response = current.getResponseCode();
                if (response == 401 || response == 403 || response == 404) return;
                if (response != 200) throw new IOException();
                try (var input = new BufferedReader(new InputStreamReader(current.getInputStream(), StandardCharsets.UTF_8))) {
                    String line;
                    while (!closed && (line = input.readLine()) != null) {
                        if (!line.startsWith("data: ")) continue;
                        JSONObject original = new JSONObject(line.substring(6));
                        JSONObject event = new JSONObject().put("device_stream", original.getString("device_stream"))
                                .put("device", original.optJSONObject("device"));
                        String encoded = android.util.Base64.encodeToString(
                                event.toString().getBytes(StandardCharsets.UTF_8), android.util.Base64.NO_WRAP);
                        script("event('" + room + "',JSON.parse(new TextDecoder().decode(Uint8Array.from(atob('"
                                + encoded + "'),c=>c.charCodeAt(0)))))");
                    }
                }
            } catch (IOException | org.json.JSONException unavailable) {
                // Reconnect with a fresh stream, never replay a prior authorization.
            } finally {
                script("offline('" + room + "')");
                if (current != null) current.disconnect();
                connection = null;
            }
            try { Thread.sleep(3000); } catch (InterruptedException stopped) { return; }
        }
    }

    private void script(String call) {
        activity.main.post(() -> {
            if (!closed) view.evaluateJavascript("window.EmoiWhisperDevice?." + call, null);
        });
    }

    void close() {
        if (closed) return;
        closed = true;
        bridge.release();
        complete(null);
        stream.shutdownNow();
        var pending = connection;
        if (pending != null) new Thread(pending::disconnect, "Emoi-stop-stream").start();
        activity.page.removeView(view);
        view.destroy();
        for (int i = 2; i < activity.page.getChildCount(); i++)
            activity.page.getChildAt(i).setVisibility(View.VISIBLE);
    }
}
