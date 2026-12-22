package app.emoi.reality;

import android.app.Activity;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

abstract class NativeScreen extends Activity {
    final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    LinearLayout page;
    TextView status;
    private int screen;
    boolean visible;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
    }

    @Override protected void onStart() {
        super.onStart();
        visible = true;
    }

    @Override protected void onStop() {
        visible = false;
        super.onStop();
    }

    @Override protected void onDestroy() {
        ++screen;
        main.removeCallbacksAndMessages(null);
        io.shutdownNow();
        super.onDestroy();
    }

    void showPage(String title) {
        ++screen;
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(18), dp(12), dp(18), dp(12));
        page.setBackgroundColor(0xffedf4f5);
        setContentView(page);
        if (Build.VERSION.SDK_INT >= 30) {
            page.setOnApplyWindowInsetsListener((view, insets) -> {
                var sides = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                int keyboard = insets.getInsets(WindowInsets.Type.ime()).bottom;
                view.setPadding(dp(18) + sides.left, dp(12) + sides.top, dp(18) + sides.right,
                        dp(12) + Math.max(sides.bottom, keyboard));
                return WindowInsets.CONSUMED;
            });
            page.requestApplyInsets();
        }
        var heading = label(title, 25);
        page.addView(heading);
        status = label("", 14);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        page.addView(status);
    }

    int dp(int pixels) {
        return Math.round(pixels * getResources().getDisplayMetrics().density);
    }

    TextView label(String text, int size) {
        var view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(0xff233b43);
        view.setPadding(dp(2), dp(5), dp(2), dp(5));
        return view;
    }

    Button button(LinearLayout parent, String title, Runnable clicked) {
        var control = new Button(this);
        control.setAllCaps(false);
        control.setText(title);
        control.setTextColor(Color.rgb(32, 67, 75));
        control.setOnClickListener(view -> clicked.run());
        parent.addView(control);
        return control;
    }

    LinearLayout scroll(ScrollView scroll) {
        var contents = new LinearLayout(this);
        contents.setOrientation(LinearLayout.VERTICAL);
        scroll.setFillViewport(true);
        scroll.addView(contents);
        page.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        return contents;
    }

    interface Work<T> { T run() throws Exception; }
    interface Result<T> { void run(T value); }

    <T> void run(Work<T> task, Result<T> done, Result<Exception> failed) {
        int ticket = screen;
        io.execute(() -> {
            try {
                T value = task.run();
                main.post(() -> { if (ticket == screen) done.run(value); });
            } catch (Exception error) {
                main.post(() -> { if (ticket == screen) failed.run(error); });
            }
        });
    }

    void error(Exception error) {
        String message = "暂时无法连接 Émoi，请检查网络后重试。";
        if (error instanceof OwnerApi.HttpError http) {
            message = http.status == 401 ? "连接密钥无效，请重新连接。" : http.getMessage();
        } else if (error instanceof IllegalArgumentException && error.getMessage() != null) {
            message = error.getMessage();
        }
        status.setText(message);
    }
}
