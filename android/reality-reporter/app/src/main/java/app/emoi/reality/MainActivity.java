package app.emoi.reality;

import android.Manifest;
import android.app.Activity;
import android.app.AppOpsManager;
import android.app.NotificationManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

public final class MainActivity extends Activity {
    private TextView status;
    private EditText setup;
    private CheckBox shareApps, shareEnvironment;

    static SharedPreferences config(Context context) {
        return context.getSharedPreferences("reporter", MODE_PRIVATE);
    }

    static boolean usageAllowed(Context context) {
        var ops = context.getSystemService(AppOpsManager.class);
        return ops != null && ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS,
                android.os.Process.myUid(), context.getPackageName()) == AppOpsManager.MODE_ALLOWED;
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        int padding = (int) (20 * getResources().getDisplayMetrics().density);
        var page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(padding, padding, padding, padding);
        var scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.addView(page);
        setContentView(scroll);
        if (Build.VERSION.SDK_INT >= 30) {
            scroll.setOnApplyWindowInsetsListener((view, insets) -> {
                var safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                        | WindowInsets.Type.ime());
                view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                return insets;
            });
        }

        var title = new TextView(this);
        title.setText("Émoi 现实桥");
        title.setTextSize(24);
        page.addView(title);
        var help = new TextView(this);
        help.setText("从 Émoi 的设备活动页复制 Android 配对码。开始上报后会显示常驻通知，可从通知或此页随时停止。");
        page.addView(help);
        setup = new EditText(this);
        setup.setHint("粘贴 Android 配对码");
        setup.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        setup.setSaveEnabled(false);
        if (Build.VERSION.SDK_INT >= 26) setup.setImportantForAutofill(EditText.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        page.addView(setup);
        shareApps = new CheckBox(this);
        shareApps.setText("同时上报亮屏状态与前台应用包名");
        shareApps.setChecked(config(this).getBoolean("apps", false));
        page.addView(shareApps);
        shareEnvironment = new CheckBox(this);
        shareEnvironment.setText("亮屏时感知手机姿态、运动和环境明暗");
        shareEnvironment.setChecked(config(this).getBoolean("environment", false));
        page.addView(shareEnvironment);
        var note = new TextView(this);
        note.setText("只发送分类结果。请在网页开启这台设备的活动记录，再按联系人授权。取消勾选会立即停止本机环境采集。");
        page.addView(note);
        shareEnvironment.setOnCheckedChangeListener((view, checked) -> {
            if (!checked && config(this).getBoolean("environment", false)) {
                config(this).edit().putBoolean("environment", false).apply();
                stopService(new Intent(this, ReporterService.class));
                show("已停止上报。仅需其他项目时，可重新点开始上报。");
            }
        });
        addButton(page, "打开 Android 使用情况访问权限", () -> {
            var intent = new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS);
            try {
                startActivity(intent);
            } catch (android.content.ActivityNotFoundException ex) {
                show("请在系统设置里手动打开使用情况访问权限。");
            }
        });
        addButton(page, "开始上报", this::startReporting);
        addButton(page, "停止上报", () -> {
            stopService(new Intent(this, ReporterService.class));
            show("已请求停止。");
        });
        addButton(page, "清除本机配对", () -> {
            stopService(new Intent(this, ReporterService.class));
            config(this).edit().clear().apply();
            setup.setText("");
            shareApps.setChecked(false);
            shareEnvironment.setChecked(false);
            show("已清除本机配对。");
        });
        status = new TextView(this);
        page.addView(status);
    }

    @Override protected void onResume() {
        super.onResume();
        show(config(this).contains("endpoint") ? "已保存配对。再次点开始可更新上报选项。" : "等待配对。");
    }

    private void addButton(LinearLayout parent, String title, Runnable onClick) {
        var button = new Button(this);
        button.setText(title);
        button.setOnClickListener(view -> onClick.run());
        parent.addView(button);
    }

    private void show(String message) {
        status.setText(message);
    }

    private void startReporting() {
        SharedPreferences prefs = config(this);
        if (shareApps.isChecked() && !usageAllowed(this)) {
            show("请先授予使用情况访问权限，或关闭应用包名上报。");
            return;
        }
        String value = setup.getText().toString().trim();
        String endpoint = prefs.getString("endpoint", "");
        String token = prefs.getString("token", "");
        try {
            if (!value.isEmpty()) {
                JSONObject code = new JSONObject(value);
                endpoint = code.getString("endpoint");
                token = code.getString("token");
            }
            new Pairing(endpoint, token);
        } catch (IllegalArgumentException | org.json.JSONException ex) {
            show("请粘贴 Émoi 生成的 HTTPS 配对码。");
            return;
        }
        var notifications = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
            show("请允许通知，再点一次开始上报。");
            return;
        }
        if (notifications == null || !notifications.areNotificationsEnabled()
                || (notifications.getNotificationChannel(ReporterService.CHANNEL) != null
                && notifications.getNotificationChannel(ReporterService.CHANNEL).getImportance()
                    == NotificationManager.IMPORTANCE_NONE)) {
            show("请在系统设置里启用现实桥通知。");
            return;
        }
        prefs.edit().putString("endpoint", endpoint).putString("token", token)
                .putBoolean("apps", shareApps.isChecked())
                .putBoolean("environment", shareEnvironment.isChecked()).apply();
        try {
            startForegroundService(new Intent(this, ReporterService.class));
            setup.setText("");
            show("已启动。上报结果会更新在通知里。");
        } catch (IllegalStateException | SecurityException ex) {
            show("Android 未能启动上报服务。请保持本页在前台后重试。");
        }
    }
}
