package org.kunyu.paperscroll;

import android.content.Intent;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.text.style.StyleSpan;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.CapConfig;
import com.getcapacitor.WebViewListener;

import org.json.JSONObject;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorCompletionService;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

public class MainActivity extends BridgeActivity {

    /** The interface comes from the computer (not the bundled setup page), so a page load can take seconds. */
    private boolean remote;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(ServerConfigPlugin.class);
        takePairLink(getIntent());
        useSavedServer();
        super.onCreate(savedInstanceState);
        lockTextZoom();
        fitKeyboard();
        if (remote) addLoadingCover();
    }

    // ---------------------------------------------------------------- loading cover
    // Until the computer's page arrives the WebView has nothing to draw, and over a Tailscale relay that takes
    // seconds: a blank screen at every start, reload and retry. A native cover in the page's own start-up look
    // stays on top from the start of each page load until the page says it is drawn (ServerConfig.ready(), from
    // the first lines of index.html), or the load finished or failed.

    private final Handler ui = new Handler(Looper.getMainLooper());
    private View cover;
    private TextView coverMsg, coverHelp, coverRetry;
    private int coverSerial;

    private int dp(float v) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    private void addLoadingCover() {
        if (bridge == null || bridge.getWebView() == null) return;
        boolean night = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        int paper = night ? 0xFF15130F : 0xFFF3EEE4, ink = night ? 0xFFEFE8DA : 0xFF1C1A16;
        int muted = night ? 0xFFCFC6B5 : 0xFF5B554B, faint = night ? 0xFF8E8677 : 0xFF857D70, red = 0xFFC23B22;

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(paper);
        box.setPadding(dp(24), dp(24), dp(24), dp(24));
        box.setClickable(true);   // the half-loaded page underneath gets no taps

        TextView title = new TextView(this);
        SpannableString t = new SpannableString("PaperScroll");
        t.setSpan(new StyleSpan(Typeface.BOLD), 0, 5, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        t.setSpan(new ForegroundColorSpan(red), 5, 11, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        t.setSpan(new StyleSpan(Typeface.ITALIC), 5, 11, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        title.setText(t);
        title.setTypeface(Typeface.SERIF);
        title.setTextColor(ink);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 36);
        // WRAP_CONTENT: a vertical LinearLayout's default child is MATCH_PARENT wide, which left-aligned the name
        box.addView(title, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        ProgressBar bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setIndeterminate(true);
        bar.setIndeterminateTintList(ColorStateList.valueOf(red));
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(dp(140), dp(4));
        blp.topMargin = dp(16);
        box.addView(bar, blp);

        coverMsg = new TextView(this);
        coverMsg.setTextColor(muted);
        coverMsg.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        coverMsg.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams mlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        mlp.topMargin = dp(16);
        box.addView(coverMsg, mlp);

        coverHelp = new TextView(this);
        coverHelp.setTextColor(faint);
        coverHelp.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        coverHelp.setGravity(Gravity.CENTER);
        coverHelp.setLineSpacing(0, 1.3f);
        coverHelp.setMaxWidth(dp(320));
        LinearLayout.LayoutParams hlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        hlp.topMargin = dp(10);
        box.addView(coverHelp, hlp);

        coverRetry = new TextView(this);
        coverRetry.setText("重试");
        coverRetry.setTextColor(ink);
        coverRetry.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        coverRetry.setTypeface(Typeface.DEFAULT_BOLD);
        coverRetry.setPadding(dp(26), dp(11), dp(26), dp(11));
        GradientDrawable border = new GradientDrawable();
        border.setColor(Color.TRANSPARENT);
        border.setStroke(dp(1), ink);
        border.setCornerRadius(dp(3));
        coverRetry.setBackground(border);
        coverRetry.setOnClickListener(v -> recreate());   // probe the saved addresses again
        LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        rlp.topMargin = dp(18);
        box.addView(coverRetry, rlp);

        cover = box;
        addContentView(cover, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        showCover("正在连接电脑…");

        bridge.addWebViewListener(new WebViewListener() {
            @Override public void onPageStarted(WebView webView) { showCover("正在载入…"); }
            @Override public void onPageLoaded(WebView webView) { hideCover(); }
            @Override public void onReceivedError(WebView webView) { hideCover(); }   // the offline page follows
        });
    }

    private void showCover(String text) {
        if (cover == null) return;
        final int serial = ++coverSerial;
        coverMsg.setText(text);
        coverHelp.setVisibility(View.GONE);
        coverRetry.setVisibility(View.GONE);
        cover.animate().cancel();
        cover.setAlpha(1f);
        cover.setVisibility(View.VISIBLE);
        ui.postDelayed(() -> {
            if (serial != coverSerial || cover.getVisibility() != View.VISIBLE) return;
            coverHelp.setText("连接较慢（经 Tailscale 中转时常见），请稍候。");
            coverHelp.setVisibility(View.VISIBLE);
        }, 5000);
        ui.postDelayed(() -> {
            if (serial != coverSerial || cover.getVisibility() != View.VISIBLE) return;
            coverMsg.setText("电脑还没有响应");
            coverHelp.setText("请确认电脑上的 PaperScroll 在运行；不在同一个 Wi-Fi 时，手机上的 Tailscale 要显示已连接。");
            coverRetry.setVisibility(View.VISIBLE);
        }, 20000);
    }

    /** Also called from the page (ServerConfig.ready()) once its own start-up screen is drawn. */
    void hideCover() {
        ui.post(() -> {
            if (cover == null || cover.getVisibility() != View.VISIBLE) return;
            coverSerial++;
            cover.animate().alpha(0f).setDuration(200).withEndAction(() -> cover.setVisibility(View.GONE)).start();
        });
    }

    /**
     * Android 15 draws apps edge to edge, and then the keyboard no longer shrinks the window: it covered the text
     * box being typed in. Give the WebView a bottom margin as tall as the keyboard, so the page gets shorter and its
     * focused field stays in view, as on a normal resizing window. Insets still reach the WebView unchanged (the
     * page keeps its safe areas); the listener sits on its parent.
     */
    private void fitKeyboard() {
        if (bridge == null || bridge.getWebView() == null) return;
        final WebView wv = bridge.getWebView();
        final View host = (View) wv.getParent();
        ViewCompat.setOnApplyWindowInsetsListener(host, (v, insets) -> {
            Insets ime = insets.getInsets(WindowInsetsCompat.Type.ime());
            ViewGroup.LayoutParams lp = wv.getLayoutParams();
            if (lp instanceof ViewGroup.MarginLayoutParams) {
                ViewGroup.MarginLayoutParams m = (ViewGroup.MarginLayoutParams) lp;
                if (m.bottomMargin != ime.bottom) {
                    m.bottomMargin = ime.bottom;
                    wv.setLayoutParams(m);
                }
            }
            return ViewCompat.onApplyWindowInsets(v, insets);
        });
        ViewCompat.requestApplyInsets(host);
    }

    /** Opened from the pairing page in a browser (paperscroll://pair?…): pair, then start over with it. */
    @Override
    protected void onNewIntent(Intent intent) {
        if (takePairLink(intent)) {
            setIntent(new Intent());
            recreate();
            return;
        }
        super.onNewIntent(intent);
    }

    private boolean takePairLink(Intent intent) {
        Uri u = intent == null ? null : intent.getData();
        if (u == null || !"paperscroll".equals(u.getScheme()) || !"pair".equals(u.getHost())) return false;
        boolean ok = ServerConfigPlugin.savePair(this, u);
        intent.setData(null);
        return ok;
    }

    /**
     * One APK for everyone: no server is built in. Without a pairing the bundled setup page opens; with one, the
     * interface is loaded from the first saved address that answers (LAN at home, Tailscale elsewhere), so UI
     * updates need no reinstall.
     */
    private void useSavedServer() {
        List<String> servers = ServerConfigPlugin.servers(this);
        if (servers.isEmpty()) return;
        String server = pickReachable(servers);
        ServerConfigPlugin.applyCookies(this);
        try (InputStream in = getAssets().open("capacitor.config.json")) {
            java.io.ByteArrayOutputStream buf = new java.io.ByteArrayOutputStream();
            byte[] chunk = new byte[8192];
            for (int n; (n = in.read(chunk)) > 0; ) buf.write(chunk, 0, n);   // readAllBytes() needs API 33
            JSONObject json = new JSONObject(new String(buf.toByteArray(), StandardCharsets.UTF_8));
            JSONObject srv = json.optJSONObject("server");
            if (srv == null) { srv = new JSONObject(); json.put("server", srv); }
            srv.put("url", server);
            config = new CapConfig(getAssets(), json);
            remote = true;
        } catch (Exception e) {
            config = null;   // fall back to the setup page
        }
    }

    /**
     * Probe all addresses at once; take the first in saved order that answers within ~1.5 s (the LAN at home), else
     * whichever answers in the next 1.5 s. This runs before the window shows, so it stops there: when nothing has
     * answered, take the Tailscale address rather than the LAN one. Off home Wi-Fi the LAN address can never work, and
     * Tailscale relayed through a distant DERP server may simply need more than 3 s; the page load itself waits longer.
     */
    private static String pickReachable(List<String> servers) {
        if (servers.size() == 1) return servers.get(0);
        ExecutorService pool = Executors.newFixedThreadPool(servers.size());
        try {
            ExecutorCompletionService<String> done = new ExecutorCompletionService<>(pool);
            List<Future<String>> probes = new ArrayList<>();
            for (String s : servers) probes.add(done.submit(() -> answers(s) ? s : null));
            long fast = System.currentTimeMillis() + 1500;
            for (int i = 0; i < servers.size(); i++) {
                try {
                    long left = Math.max(1, fast - System.currentTimeMillis());
                    if (probes.get(i).get(left, TimeUnit.MILLISECONDS) != null) return servers.get(i);
                } catch (Exception ignored) { }
            }
            long slow = System.currentTimeMillis() + 1500;
            for (int seen = 0; seen < servers.size(); ) {
                long left = slow - System.currentTimeMillis();
                if (left <= 0) break;
                try {
                    Future<String> f = done.poll(left, TimeUnit.MILLISECONDS);
                    if (f == null) break;
                    seen++;
                    if (f.get() != null) return f.get();
                } catch (Exception ignored) { seen++; }
            }
            for (String sv : servers) if (!isLan(sv)) return sv;
            return servers.get(0);   // none answered: the offline page offers a retry
        } finally {
            pool.shutdownNow();
        }
    }

    /** A private home / campus network address (not Tailscale's 100.64.0.0/10, not a name). */
    private static boolean isLan(String server) {
        String h = Uri.parse(server).getHost();
        if (h == null) return false;
        return h.startsWith("10.") || h.startsWith("192.168.") || h.matches("172\\.(1[6-9]|2\\d|3[01])\\..*")
            || h.endsWith(".local");
    }

    private static boolean answers(String server) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(server + "/api/ping").openConnection();
            c.setConnectTimeout(2800);
            c.setReadTimeout(2800);
            return c.getResponseCode() == 200;
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    @Override
    public void onResume() {
        super.onResume();
        lockTextZoom();   // the system font size may have changed while we were in the background
    }

    /** The WebView scales all text by the system font size, which breaks the card layout; the app has its own 字号 setting. */
    private void lockTextZoom() {
        if (bridge == null) return;
        WebView wv = bridge.getWebView();
        if (wv != null) wv.getSettings().setTextZoom(100);
    }
}
