package org.kunyu.paperscroll;

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebView;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.CapConfig;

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

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(ServerConfigPlugin.class);
        takePairLink(getIntent());
        useSavedServer();
        super.onCreate(savedInstanceState);
        lockTextZoom();
        fitKeyboard();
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
