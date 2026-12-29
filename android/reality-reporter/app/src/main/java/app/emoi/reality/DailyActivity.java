package app.emoi.reality;

import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.text.InputFilter;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import java.util.UUID;
import org.json.JSONArray;
import org.json.JSONObject;

/** Read the same server projection and edit the same grants as the web client. */
public final class DailyActivity extends NativeScreen {
    private static final String NOTES = "/emoi/workspace/family/notes";
    private final int[] seconds = {3600, 86400, 604800, 0};
    private String room, lastNote, pendingText, pendingId;
    private LinearLayout cards;
    private EditText note;
    private Spinner duration;
    private OwnerApi owner;
    private boolean busy;

    private record Preview(JSONObject context, String path, JSONArray grants, boolean family) {}

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        room = "/emoi/v2/conversations/" + OwnerApi.id(getIntent().getStringExtra("room"));
        showPage(getIntent().getStringExtra("name") + " · 日常与现实感知");
        button(page, "返回私聊", this::finish);
        LinearLayout body = scroll(new ScrollView(this));
        body.addView(label("开启后，普通私聊会把已同步设备的最新摘要发给该联系人的模型。应用、环境和位置还需设备端单独开启。", 14));
        button(body, "现实桥与设备配对", () -> startActivity(new Intent(this, LocationActivity.class)));
        duration = new Spinner(this);
        duration.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item,
                new String[]{"允许 1 小时", "允许 1 天", "允许 7 天", "持续至撤销"}));
        body.addView(duration);
        button(body, "刷新共享预览", this::refresh);
        cards = new LinearLayout(this);
        cards.setOrientation(LinearLayout.VERTICAL);
        body.addView(cards);
        body.addView(label("记下此刻 · 加入共享家庭动态后，其他已授权会话和生活工具也可读取。", 15));
        note = new EditText(this);
        note.setHint("例如，刚到家，准备做饭");
        note.setFilters(new InputFilter[]{new InputFilter.LengthFilter(80)});
        body.addView(note);
        button(body, "加入家庭动态", this::save);
    }

    @Override protected void onStart() {
        super.onStart();
        refresh();
    }

    private void refresh() {
        if (busy) return;
        busy = true;
        status.setText("正在核对共享范围…");
        cards.removeAllViews();
        run(() -> {
            owner = OwnerApi.restore(this);
            if (owner == null) throw new IllegalArgumentException("请先连接 Émoi。");
            var data = owner.request("GET", room + "/daily-context", null);
            var path = "/emoi/v2/contacts/" + OwnerApi.id(data.getString("contact")) + "/capabilities";
            return new Preview(data, path, owner.request("GET", path, null).getJSONArray("entries"),
                    owner.request("GET", room + "/family-context", null).getBoolean("enabled"));
        }, preview -> {
            busy = false;
            render(preview);
            status.setText("以下为当前可参考的内容。撤销后，之后的对话将不再附带相应资料。");
        }, this::failed);
    }

    private void render(Preview preview) {
        JSONArray rows = preview.grants();
        for (int i = 0; i < rows.length(); i++) {
            var entry = rows.optJSONObject(i);
            if (entry == null || !"reality".equals(entry.optString("feature"))) continue;
            boolean allowed = "allow".equals(entry.optString("effect")) && !entry.optBoolean("expired");
            String action = (allowed ? "撤销 · " : "允许 · ") + entry.optString("action");
            button(cards, action, () -> {
                int lease = seconds[duration.getSelectedItemPosition()];
                mutate(() -> {
                    var payload = new JSONObject().put("revision", entry.getInt("revision"))
                            .put("effect", allowed ? "deny" : "allow");
                    if (!allowed && lease > 0) payload.put("valid_for", lease);
                    return owner.request("PUT", preview.path() + "/reality/" +
                            OwnerApi.id(entry.getString("operation")), payload);
                }, () -> {});
            });
        }
        button(cards, preview.family() ? "关闭家庭动态参考" : "开启家庭动态参考", () ->
                mutate(() -> owner.request("PUT", room + "/family-context",
                        new JSONObject().put("enabled", !preview.family())), () -> {}));
        cards.addView(label("本次预览", 18));
        var text = new StringBuilder();
        var data = preview.context();
        var devices = data.optJSONArray("reality");
        for (int i = 0; devices != null && i < devices.length(); i++)
            text.append(devices.optString(i)).append('\n');
        var schedule = data.optJSONObject("schedule");
        if (schedule != null) for (String key : new String[]{"active", "upcoming"}) {
            JSONArray events = schedule.optJSONArray(key);
            for (int i = 0; events != null && i < events.length(); i++) {
                var row = events.optJSONObject(i);
                if (row != null) text.append(row.optString("start")).append(" · ").append(row.optString("title")).append('\n');
            }
        }
        var notes = data.optJSONArray("family");
        for (int i = 0; notes != null && i < notes.length(); i++) {
            var row = notes.optJSONObject(i);
            if (row != null) text.append(row.optString("date")).append(" · ").append(row.optString("title"))
                    .append(" ").append(row.optString("detail")).append('\n');
        }
        cards.addView(label(text.length() == 0 ? "目前没有可共享的内容。" : text.toString().trim(), 15));
        if (lastNote != null) button(cards, "移除刚刚添加的动态", () ->
                new AlertDialog.Builder(this).setMessage("从共享家庭动态中移除？已经发出的内容不受影响。")
                        .setNegativeButton("取消", null).setPositiveButton("移除", (d, i) ->
                                mutate(() -> owner.request("DELETE", NOTES + "/" + OwnerApi.id(lastNote), null),
                                        () -> lastNote = null)).show());
    }

    private void save() {
        if (busy || owner == null) return;
        String value = note.getText().toString().trim();
        if (value.isEmpty()) { note.setError("请写下此刻"); return; }
        if (!value.equals(pendingText)) {
            pendingId = UUID.randomUUID().toString();
            pendingText = value;
        }
        mutate(() -> owner.request("POST", NOTES, new JSONObject().put("id", pendingId).put("title", value)),
                () -> { lastNote = pendingId; pendingText = null; note.setText(""); });
    }

    private void mutate(Work<JSONObject> change, Runnable done) {
        if (busy) return;
        busy = true;
        note.setEnabled(false);
        status.setText("正在保存…");
        run(change, ignored -> {
            busy = false;
            note.setEnabled(true);
            done.run();
            refresh();
        }, this::failed);
    }

    private void failed(Exception problem) {
        busy = false;
        note.setEnabled(true);
        error(problem);
    }
}
