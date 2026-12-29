package app.emoi.reality;

import android.content.Intent;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.speech.RecognizerIntent;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

public final class MessagesActivity extends NativeScreen {
    private static final String CHAT = "/emoi/v2/conversations";
    private static final int DICTATION = 12;
    private OwnerApi api;
    private WhisperPanel panel;
    private static final int BLUETOOTH_REQUEST = 97;
    private String permissionRoom;

    private void closePanel() {
        if (panel != null) panel.close();
        panel = null;
    }

    private void controls() {
        if (!visible || conversation == null) return;
        if (panel != null) { panel.open(); return; }
        String[] permissions = android.os.Build.VERSION.SDK_INT >= 31
                ? new String[]{android.Manifest.permission.BLUETOOTH_CONNECT, android.Manifest.permission.BLUETOOTH_SCAN}
                : new String[]{android.Manifest.permission.ACCESS_FINE_LOCATION};
        for (String permission : permissions) {
            if (checkSelfPermission(permission) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                permissionRoom = conversation;
                requestPermissions(permissions, BLUETOOTH_REQUEST);
                return;
            }
        }
        panel = new WhisperPanel(this, api, conversation, this::closePanel);
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code != BLUETOOTH_REQUEST || conversation == null || !conversation.equals(permissionRoom)) return;
        permissionRoom = null;
        if (results.length > 0 && java.util.Arrays.stream(results).allMatch(v -> v == 0)) controls();
        else status.setText("未授权蓝牙扫描。旧版 Android 扫描需要定位权限。");
    }
    private final Map<String, String> names = new HashMap<>();
    private final Map<String, Draft> drafts = new HashMap<>();
    private final Map<String, JSONObject> timeline = new LinkedHashMap<>();
    private String conversation;
    private ScrollView history;
    private LinearLayout items;
    private EditText composer;
    private Button send;
    private Button older;
    private String oldest, rendered, lastLatest, dictationRoom;
    private boolean paged;
    private boolean polling, sending;
    private final Runnable poll = this::poll;

    private record Draft(String text, String nonce) {}
    private record Inbox(JSONArray conversations, JSONArray contacts) {}
    private record Session(OwnerApi api, Inbox inbox) {}

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        showPage("Émoi");
        status.setText("正在打开信息…");
        run(() -> OwnerApi.restore(this), owner -> {
            api = owner;
            if (api == null) login(""); else inbox();
        }, failure -> login("请重新输入连接信息。"));
    }

    @Override protected void onStart() {
        super.onStart();
        if (conversation != null) main.post(poll);
    }

    @Override protected void onStop() {
        closePanel();
        main.removeCallbacks(poll);
        super.onStop();
    }

    @Override public void onBackPressed() {
        if (panel != null) { closePanel(); return; }
        if (conversation != null) leaveRoom(); else super.onBackPressed();
    }

    private void login(String reason) {
        conversation = null;
        showPage("Émoi");
        status.setText(reason);
        LinearLayout form = scroll(new ScrollView(this));
        var address = new EditText(this);
        address.setSingleLine(true);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setHint("服务器 HTTPS 地址");
        form.addView(address);
        var key = new EditText(this);
        key.setSingleLine(true);
        key.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        key.setHint("网页 Émoi 的连接密钥");
        key.setSaveEnabled(false);
        key.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        form.addView(key);
        var connect = button(form, "连接 Émoi", () -> {});
        connect.setOnClickListener(view -> {
            String base = address.getText().toString();
            String token = key.getText().toString().trim();
            connect.setEnabled(false);
            status.setText("正在连接…");
            run(() -> {
                var owner = new OwnerApi(base, token);
                Inbox result = loadInbox(owner);
                owner.save(this);
                return new Session(owner, result);
            }, result -> {
                api = result.api();
                key.setText("");
                showInbox(result.inbox());
            }, failure -> {
                connect.setEnabled(true);
                error(failure);
            });
        });
        button(form, "设备上报与配对", () -> startActivity(new Intent(this, MainActivity.class)));
    }

    private Inbox loadInbox(OwnerApi owner) throws Exception {
        JSONArray conversations = owner.request("GET", CHAT, null).getJSONArray("conversations");
        JSONArray contacts = owner.request("GET", "/emoi/v2/contacts", null).getJSONArray("contacts");
        return new Inbox(conversations, contacts);
    }

    private void inbox() {
        conversation = null;
        main.removeCallbacks(poll);
        OwnerApi owner = api;
        showInbox(null);
        status.setText("正在同步会话…");
        run(() -> loadInbox(owner), this::showInbox, this::error);
    }

    private void showInbox(Inbox data) {
        conversation = null;
        showPage("Émoi · 信息");
        var controls = new LinearLayout(this);
        page.addView(controls);
        button(controls, "刷新", this::inbox);
        button(controls, "现实桥", () -> startActivity(new Intent(this, LocationActivity.class)));
        button(controls, "退出连接", () -> {
            OwnerApi.forget(this);
            api = null;
            names.clear();
            drafts.clear();
            login("");
        });
        LinearLayout rows = scroll(new ScrollView(this));
        if (data == null) return;
        names.clear();
        for (int i = 0; i < data.contacts().length(); i++) {
            var row = data.contacts().optJSONObject(i);
            if (row != null) names.put(row.optString("id"), row.optString("name"));
        }
        for (int i = data.conversations().length() - 1; i >= 0; i--) {
            var row = data.conversations().optJSONObject(i);
            if (row == null) continue;
            String id = row.optString("id");
            if (!id.matches("[A-Za-z0-9_-]{1,80}")) continue;
            String title = row.optString("title", "会话");
            if ("direct".equals(row.optString("kind")) && row.optJSONArray("members") != null) {
                title = names.getOrDefault(row.optJSONArray("members").optString(0), title);
            }
            String heading = title;
            button(rows, ("group".equals(row.optString("kind")) ? "群聊 · " : "") + heading,
                    () -> room(id, heading, "direct".equals(row.optString("kind"))));
        }
        status.setText(rows.getChildCount() == 0 ? "请先在 Émoi 创建联系人或群聊。" : "已同步私聊和群聊");
    }

    private void room(String id, String title, boolean direct) {
        conversation = id;
        polling = sending = paged = false;
        rendered = oldest = lastLatest = null;
        timeline.clear();
        showPage(title);
        var controls = new LinearLayout(this);
        page.addView(controls);
        button(controls, "返回信息", this::leaveRoom);
        older = button(controls, "加载更早消息", () -> load(true));
        if (direct) button(controls, "日常", () -> {
            closePanel();
            startActivity(new Intent(this, DailyActivity.class).putExtra("room", id).putExtra("name", title));
        });
        older.setEnabled(false);
        history = new ScrollView(this);
        items = scroll(history);
        composer = new EditText(this);
        composer.setHint("输入消息");
        composer.setFilters(new InputFilter[]{new InputFilter.LengthFilter(10000)});
        composer.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        composer.setMaxLines(4);
        Draft draft = drafts.get(id);
        if (draft != null) composer.setText(draft.text());
        page.addView(composer);
        var actions = new LinearLayout(this);
        page.addView(actions);
        button(actions, "语音输入", this::startDictation);
        send = button(actions, "发送", this::sendMessage);
        button(actions, "密语时刻", this::controls);
        main.removeCallbacks(poll);
        main.post(poll);
    }

    private void leaveRoom() {
        if (sending) return;
        closePanel();
        String text = composer.getText().toString().trim();
        Draft previous = drafts.get(conversation);
        if (text.isEmpty()) drafts.remove(conversation);
        else if (previous == null || !previous.text().equals(text)) {
            drafts.put(conversation, new Draft(text, UUID.randomUUID().toString()));
        }
        inbox();
    }

    private void startDictation() {
        if (sending || conversation == null) return;
        var intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "zh-CN")
                .putExtra(RecognizerIntent.EXTRA_PROMPT, "识别完成后加入输入框");
        dictationRoom = conversation;
        try {
            startActivityForResult(intent, DICTATION);
        } catch (android.content.ActivityNotFoundException unavailable) {
            dictationRoom = null;
            status.setText("系统语音识别服务不可用。");
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != DICTATION) return;
        String id = dictationRoom;
        dictationRoom = null;
        if (id == null || !id.equals(conversation) || result != RESULT_OK || data == null) return;
        var phrases = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
        if (phrases != null && !phrases.isEmpty() && phrases.get(0) != null) {
            if (composer.length() > 0) composer.append("\n");
            composer.append(phrases.get(0));
        }
    }

    private void poll() {
        if (visible && conversation != null) {
            if (!sending) load(false);
            main.postDelayed(poll, 5_000);
        }
    }

    private String messagesUrl(String id) {
        return CHAT + "/" + OwnerApi.id(id) + "/messages";
    }

    private void load(boolean earlier) {
        if (polling || conversation == null || earlier && oldest == null) return;
        polling = true;
        older.setEnabled(false);
        String path = messagesUrl(conversation) + "?limit=50" + (earlier ? "&before=" + oldest : "");
        OwnerApi owner = api;
        run(() -> owner.request("GET", path, null), result -> {
            polling = false;
            render(result, earlier);
        }, failure -> {
            polling = false;
            older.setEnabled(oldest != null);
            error(failure);
        });
    }

    private void render(JSONObject result, boolean earlier) {
        var messages = result.optJSONArray("messages");
        if (messages == null) return;
        String snapshot = messages.toString();
        if (!earlier && snapshot.equals(lastLatest)) {
            older.setEnabled(oldest != null);
        } else {
            int anchor = history.getScrollY();
            int priorHeight = items.getHeight();
            boolean nearEnd = priorHeight - anchor - history.getHeight() < dp(90);
            boolean first = rendered == null;
            var range = new LinkedHashMap<String, JSONObject>();
            for (int i = 0; i < messages.length(); i++) {
                var row = messages.optJSONObject(i);
                if (row != null) range.put(row.optString("id"), row);
            }
            if (earlier) {
                range.putAll(timeline);
                paged = true;
            } else {
                lastLatest = snapshot;
                if (paged) {
                    for (var entry : range.entrySet()) timeline.put(entry.getKey(), entry.getValue());
                    range = new LinkedHashMap<>(timeline);
                }
            }
            timeline.clear();
            timeline.putAll(range);
            items.removeAllViews();
            for (var row : timeline.values()) bubble(row);
            rendered = snapshot;
            var firstRow = messages.optJSONObject(0);
            String id = firstRow == null ? "" : firstRow.optString("id");
            if (earlier || !paged) {
                oldest = result.optBoolean("has_more") && id.matches("[A-Za-z0-9_-]{1,80}") ? id : null;
            }
            older.setEnabled(oldest != null);
            var feed = history;
            var bubbles = items;
            feed.post(() -> {
                if (earlier) feed.scrollTo(0, anchor + bubbles.getHeight() - priorHeight);
                else if (first || nearEnd) feed.fullScroll(View.FOCUS_DOWN);
            });
        }
        status.setText(result.optBoolean("replying") ? "AI 正在回复…" : result.optBoolean("queued")
                ? "消息已保存，等待回复" : "");
    }

    private void bubble(JSONObject message) {
        boolean human = "human".equals(message.optString("author"));
        String speaker = human ? "我" : names.getOrDefault(message.optString("contact_id"), "AI");
        String text = message.optString("text");
        if (text.trim().isEmpty() && message.optJSONObject("attachment") != null) text = "［附件］";
        var view = label(speaker + "\n" + text, 16);
        var background = new GradientDrawable();
        background.setCornerRadius(dp(17));
        background.setColor(human ? 0xffcfe4e6 : 0xfff9fbfc);
        view.setBackground(background);
        view.setPadding(dp(12), dp(8), dp(12), dp(8));
        var layout = new LinearLayout.LayoutParams(-2, -2);
        layout.gravity = human ? Gravity.END : Gravity.START;
        layout.bottomMargin = dp(7);
        items.addView(view, layout);
    }

    private void sendMessage() {
        String text = composer.getText().toString().trim();
        if (sending || text.isEmpty()) return;
        String id = conversation;
        Draft previous = drafts.get(id);
        Draft draft = previous != null && text.equals(previous.text()) ? previous : new Draft(text, UUID.randomUUID().toString());
        drafts.put(id, draft);
        sending = true;
        send.setEnabled(false);
        composer.setEnabled(false);
        status.setText("正在发送…");
        if (panel != null) panel.prepare(grant -> submit(id, draft, grant));
        else submit(id, draft, null);
    }

    private void submit(String id, Draft draft, JSONObject grant) {
        if (!id.equals(conversation) || isDestroyed()) return;
        OwnerApi owner = api;
        run(() -> owner.request("POST", messagesUrl(id), new JSONObject().put("device_request", grant)
                .put("text", draft.text()).put("nonce", draft.nonce()).put("delay_reply", true)), result -> {
            drafts.remove(id, draft);
            sending = false;
            composer.setText("");
            composer.setEnabled(true);
            send.setEnabled(true);
            status.setText("已保存，正在同步…");
            load(false);
        }, failure -> {
            sending = false;
            composer.setEnabled(true);
            send.setEnabled(true);
            error(failure);
        });
    }
}
