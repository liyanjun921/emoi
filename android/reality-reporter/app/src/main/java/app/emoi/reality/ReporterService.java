package app.emoi.reality;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.app.KeyguardManager;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.BatteryManager;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

public final class ReporterService extends Service {
    static final String CHANNEL = "emoi-reality-reporting";
    private static final String STOP = "app.emoi.reality.STOP";
    private static final long INTERVAL = 60_000L;
    private static final int NOTICE = 1;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Runnable tick = this::report;
    private volatile int generation;
    private Future<?> request;
    private String foreground = "";
    private long readThrough;
    private int sampledGeneration = -1;
    private PhoneContextCollector sensors;
    private boolean listening;
    private final BroadcastReceiver screenReceiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            if (!listening) return;
            if (Intent.ACTION_SCREEN_OFF.equals(intent.getAction())) closeSensors();
            else startSensors();
        }
    };

    private void startSensors() {
        if (sensors != null || !getSystemService(PowerManager.class).isInteractive()) return;
        // Keep the original classifier local. Only the regular paired heartbeat uploads data.
        sensors = new PhoneContextCollector(this, null);
        sensors.startForScreenOn();
    }

    private void closeSensors() {
        if (sensors != null) sensors.close();
        sensors = null;
    }

    @Override public void onCreate() {
        super.onCreate();
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(CHANNEL, "设备状态上报", NotificationManager.IMPORTANCE_LOW));
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || STOP.equals(intent.getAction())) {
            cancelRequest();
            stopSelf();
            return START_NOT_STICKY;
        }
        cancelRequest();
        startForeground(NOTICE, notification("正在连接 Émoi…"));
        if (MainActivity.config(this).getBoolean("environment", false)) {
            var filter = new IntentFilter(Intent.ACTION_SCREEN_ON);
            filter.addAction(Intent.ACTION_SCREEN_OFF);
            if (android.os.Build.VERSION.SDK_INT >= 33)
                registerReceiver(screenReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
            else registerReceiver(screenReceiver, filter);
            listening = true;
            startSensors();
        }
        main.post(tick);
        return START_NOT_STICKY;
    }

    private Notification notification(String status) {
        var open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE);
        var stop = PendingIntent.getService(this, 1, new Intent(this, ReporterService.class).setAction(STOP),
                PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, CHANNEL)
                .setSmallIcon(android.R.drawable.ic_menu_upload)
                .setContentTitle("Émoi 现实桥 · 设备状态上报")
                .setContentText(status)
                .setContentIntent(open)
                .setOngoing(true)
                .addAction(new Notification.Action.Builder(null, "停止", stop).build())
                .build();
    }

    private void report() {
        final int current = generation;
        var prefs = MainActivity.config(this);
        final JSONObject snapshot = sensors == null ? null : sensors.currentSnapshot();
        request = io.submit(() -> {
            String status;
            boolean revoked = false;
            try {
                var pairing = new Pairing(prefs.getString("endpoint", ""), prefs.getString("token", ""));
                if (sampledGeneration != current) {
                    sampledGeneration = current;
                    foreground = "";
                    readThrough = 0;
                }
                JSONObject reading = sample(prefs.getBoolean("apps", false));
                if (prefs.getBoolean("environment", false) && getSystemService(PowerManager.class).isInteractive())
                    EnvironmentReport.append(reading, snapshot, System.currentTimeMillis());
                String data = reading.toString();
                if (current != generation || Thread.currentThread().isInterrupted()) return;
                int code = pairing.report(data);
                revoked = code == 401 || code == 404;
                status = code == 200 ? "上报成功 · " + java.time.LocalTime.now().withSecond(0).withNano(0)
                        : "服务器返回 HTTP " + code + "，稍后重试";
            } catch (IllegalArgumentException ex) {
                revoked = true;
                status = "配对需要更新";
            } catch (IOException | JSONException ex) {
                status = "本次上报失败，稍后重试";
            }
            final boolean needsPairing = revoked;
            final String message = status;
            main.post(() -> {
                if (current != generation) return;
                if (needsPairing) {
                    stopForeground(STOP_FOREGROUND_REMOVE);
                    getSystemService(NotificationManager.class)
                            .notify(NOTICE, new Notification.Builder(this, CHANNEL)
                                    .setSmallIcon(android.R.drawable.ic_dialog_info)
                                    .setContentTitle("Émoi 现实桥已停止").setContentText("请重新配对设备。")
                                    .setAutoCancel(true)
                                    .setContentIntent(PendingIntent.getActivity(this, 0,
                                            new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE)).build());
                    stopSelf();
                } else {
                    getSystemService(NotificationManager.class).notify(NOTICE, notification(message));
                    main.postDelayed(tick, INTERVAL);
                }
            });
        });
    }

    private JSONObject sample(boolean shareApps) throws JSONException {
        var data = new JSONObject();
        var battery = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (battery != null) {
            int level = battery.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
            int scale = battery.getIntExtra(BatteryManager.EXTRA_SCALE, -1);
            if (level >= 0 && scale > 0 && level <= scale) data.put("battery", Math.round(100f * level / scale));
            int status = battery.getIntExtra(BatteryManager.EXTRA_STATUS, BatteryManager.BATTERY_STATUS_UNKNOWN);
            if (status != BatteryManager.BATTERY_STATUS_UNKNOWN) {
                data.put("charging", status == BatteryManager.BATTERY_STATUS_CHARGING
                        || status == BatteryManager.BATTERY_STATUS_FULL);
            }
        }
        if (!shareApps || !MainActivity.usageAllowed(this)) {
            foreground = "";
            readThrough = 0;
            return data;
        }
        boolean interactive = getSystemService(PowerManager.class).isInteractive()
                && !getSystemService(KeyguardManager.class).isKeyguardLocked();
        data.put("screen_on", interactive);
        String pkg = activeApp(interactive);
        if (!pkg.isEmpty()) data.put("foreground_app", pkg);
        return data;
    }

    private String activeApp(boolean interactive) {
        long now = System.currentTimeMillis();
        if (!interactive) {
            foreground = "";
            readThrough = now;
            return foreground;
        }
        if (readThrough == 0 || readThrough > now) readThrough = now - INTERVAL;
        var usage = getSystemService(UsageStatsManager.class);
        if (usage == null) return "";
        UsageEvents events;
        try {
            events = usage.queryEvents(readThrough + 1, now);
        } catch (SecurityException ex) {
            foreground = "";
            return foreground;
        }
        readThrough = now;
        if (events == null) return "";
        var event = new UsageEvents.Event();
        while (events.hasNextEvent() && events.getNextEvent(event)) {
            String pkg = event.getPackageName();
            if (pkg == null) continue;
            if (event.getEventType() == UsageEvents.Event.ACTIVITY_RESUMED) {
                foreground = pkg;
            } else if (event.getEventType() == UsageEvents.Event.ACTIVITY_PAUSED && foreground.equals(pkg)) {
                foreground = "";
            }
        }
        return foreground.matches("[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+") ? foreground : "";
    }

    private void cancelRequest() {
        ++generation;
        if (listening) {
            listening = false;
            unregisterReceiver(screenReceiver);
        }
        closeSensors();
        main.removeCallbacks(tick);
        if (request != null) request.cancel(true);
    }

    @Override public void onDestroy() {
        cancelRequest();
        io.shutdownNow();
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) {
        return null;
    }
}
