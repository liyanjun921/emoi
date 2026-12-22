package app.emoi.reality;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Looper;
import android.os.SystemClock;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.text.DateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

public final class LocationActivity extends NativeScreen {
    private static final String DEVICES = "/emoi/reality/devices";
    private static final int LOCATION_PERMISSION = 11;
    private OwnerApi api;
    private String deviceId;
    private JSONObject location;
    private LocationListener listener;
    private LocationManager manager;
    private Spinner duration;
    private Button share, stop, map;
    private TextView detail;
    private boolean busy;
    private final Runnable timeout = () -> {
        cancelReading();
        setBusy(false);
        status.setText("暂时取不到位置，请检查 Android 定位设置。");
    };

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        showPage("Émoi · 现实桥");
        var controls = scroll(new ScrollView(this));
        controls.addView(label("共享本机的大致位置，读数到期自动清除。每次共享保存当时的位置。", 15));
        detail = label("", 15);
        controls.addView(detail);
        duration = new Spinner(this);
        var durations = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item,
                new String[]{"15 分钟", "30 分钟", "60 分钟"});
        durations.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        duration.setAdapter(durations);
        controls.addView(duration);
        share = button(controls, "共享当前位置", this::requestPosition);
        stop = button(controls, "停止位置共享", this::stopSharing);
        map = button(controls, "在高德地图查看", this::openMap);
        button(controls, "刷新共享状态", () -> { if (!busy && api != null) refresh(); });
        button(controls, "Android 活动上报与配对", () -> startActivity(new Intent(this, MainActivity.class)));
        button(controls, "返回信息", this::finish);
        manager = getSystemService(LocationManager.class);
        setBusy(true);
        run(() -> OwnerApi.restore(this), owner -> {
            if (owner == null) {
                setBusy(false);
                status.setText("请先在信息页连接自己的 Émoi。");
                return;
            }
            api = owner;
            String paired = MainActivity.config(this).getString("endpoint", "");
            String prefix = api.base + "/emoi/reality/report/";
            String suffix = paired.startsWith(prefix) ? paired.substring(prefix.length()) : "";
            if (suffix.matches("[0-9a-fA-F-]{36}")) {
                deviceId = UUID.fromString(suffix).toString();
            } else {
                var local = getSharedPreferences("location-device", MODE_PRIVATE);
                String installation = local.getString("id", "");
                if (installation.isEmpty()) {
                    installation = UUID.randomUUID().toString();
                    local.edit().putString("id", installation).apply();
                }
                deviceId = UUID.nameUUIDFromBytes((installation + " " + api.base).getBytes(StandardCharsets.UTF_8)).toString();
            }
            refresh();
        }, failure -> {
            setBusy(false);
            error(failure);
        });
    }

    @Override protected void onStop() {
        if (listener != null) {
            cancelReading();
            setBusy(false);
        }
        super.onStop();
    }

    private String endpoint() { return DEVICES + "/" + deviceId + "/location"; }

    private void refresh() {
        setBusy(true);
        status.setText("");
        run(() -> api.request("GET", endpoint(), null), response -> {
            location = response.optJSONObject("location");
            setBusy(false);
        }, this::failed);
    }

    private boolean active() {
        return location != null && location.optLong("expires_at") > System.currentTimeMillis() / 1000;
    }

    private void setBusy(boolean value) {
        busy = value;
        boolean shared = active();
        share.setEnabled(api != null && !busy && !shared);
        stop.setEnabled(api != null && !busy && shared);
        map.setEnabled(!busy && shared);
        duration.setEnabled(!busy && !shared);
        if (shared) {
            String expiry = DateFormat.getTimeInstance(DateFormat.SHORT)
                    .format(new Date(location.optLong("expires_at") * 1000));
            detail.setText(String.format(Locale.ROOT, "大致位置 %.2f°, %.2f° · %s 到期",
                    location.optDouble("latitude"), location.optDouble("longitude"), expiry));
        } else {
            detail.setText("没有进行中的位置共享");
        }
    }

    private void failed(Exception failure) {
        setBusy(false);
        error(failure);
    }

    private void requestPosition() {
        if (busy || !visible || api == null || active()) return;
        if (checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.ACCESS_COARSE_LOCATION}, LOCATION_PERMISSION);
            return;
        }
        readPosition();
    }

    @Override public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != LOCATION_PERMISSION) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            if (visible && !busy) readPosition();
        } else {
            status.setText("位置权限未开启。");
        }
    }

    private void readPosition() {
        if (manager == null) {
            status.setText("此设备无法使用系统定位。");
            return;
        }
        setBusy(true);
        status.setText("正在读取当前位置…");
        listener = new LocationListener() {
            @Override public void onLocationChanged(Location reading) {
                if (!visible || listener != this) return;
                long age = SystemClock.elapsedRealtimeNanos() - reading.getElapsedRealtimeNanos();
                if (age >= 0 && age <= 120_000_000_000L) publish(reading);
            }
            @Override public void onProviderEnabled(String provider) {}
            @Override public void onProviderDisabled(String provider) {}
            @Override public void onStatusChanged(String provider, int state, Bundle data) {}
        };
        try {
            List<String> providers = manager.getProviders(true);
            boolean started = false;
            for (String provider : new String[]{"network", "fused"}) {
                if (!providers.contains(provider)) continue;
                try {
                    manager.requestLocationUpdates(provider, 0, 0, listener, Looper.getMainLooper());
                    started = true;
                } catch (IllegalArgumentException | SecurityException ignored) {
                    // A provider can disappear or need an additional permission.
                }
            }
            if (started) main.postDelayed(timeout, 15_000); else timeout.run();
        } catch (SecurityException denied) {
            timeout.run();
        }
    }

    private void cancelReading() {
        main.removeCallbacks(timeout);
        LocationListener pending = listener;
        listener = null;
        if (pending != null) {
            try { manager.removeUpdates(pending); } catch (SecurityException ignored) {}
        }
    }

    private void publish(Location measured) {
        cancelReading();
        int minutes = new int[]{15, 30, 60}[duration.getSelectedItemPosition()];
        double latitude = Math.round(measured.getLatitude() * 100d) / 100d;
        double longitude = Math.round(measured.getLongitude() * 100d) / 100d;
        run(() -> {
            boolean exists = false;
            var devices = api.request("GET", DEVICES, null).getJSONArray("devices");
            for (int i = 0; i < devices.length(); i++) {
                if (deviceId.equals(devices.getJSONObject(i).optString("id"))) { exists = true; break; }
            }
            if (!exists) {
                api.request("POST", DEVICES, new JSONObject().put("id", deviceId).put("label", "Émoi Android"));
            }
            return api.request("POST", endpoint(), new JSONObject()
                    .put("latitude", latitude).put("longitude", longitude).put("minutes", minutes));
        }, response -> {
            location = response.optJSONObject("location");
            setBusy(false);
            status.setText("已共享本次位置。");
        }, failure -> {
            if (failure instanceof OwnerApi.HttpError http && http.status == 409) refresh();
            else failed(failure);
        });
    }

    private void stopSharing() {
        if (busy || !active()) return;
        setBusy(true);
        String session = OwnerApi.id(location.optString("session_id"));
        run(() -> api.request("DELETE", endpoint() + "/" + session, null), response -> {
            location = null;
            setBusy(false);
            status.setText("已停止位置共享。");
        }, this::failed);
    }

    private void openMap() {
        if (!active()) { refresh(); return; }
        new android.app.AlertDialog.Builder(this).setMessage("将这次共享的近似坐标发送给高德地图？")
                .setNegativeButton("取消", null).setPositiveButton("打开高德", (dialog, choice) -> {
                    if (!active()) { refresh(); return; }
                    Uri uri = Uri.parse("https://uri.amap.com/marker").buildUpon()
                            .appendQueryParameter("position", location.optDouble("longitude") + "," + location.optDouble("latitude"))
                            .appendQueryParameter("name", "Émoi 共享位置").appendQueryParameter("coordinate", "wgs84")
                            .appendQueryParameter("src", "emoi").appendQueryParameter("callnative", "1").build();
                    try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
                    catch (android.content.ActivityNotFoundException ex) { status.setText("手机没有可打开地图的应用。"); }
                }).show();
    }
}
