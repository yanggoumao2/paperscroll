package org.kunyu.paperscroll;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.webkit.CookieManager;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import org.json.JSONArray;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * Remembers which computer this phone is paired with: its addresses (LAN, Tailscale, …; the first one that
 * answers is used) and the access token. Pages switch it with plain links, which also work on local pages
 * without the plugin bridge:
 *   paperscroll://pair?t=TOKEN&a=URL1,URL2&n=NAME   pair (from the QR code, the pairing code, or a browser)
 *   paperscroll://set?url=http://host:port          old servers without pairing
 *   paperscroll://reset                             forget it and show the setup page again
 *   paperscroll://retry                             try the saved addresses again (offline page)
 * The setup page also calls discover() to list computers announcing themselves on this Wi-Fi.
 */
@CapacitorPlugin(name = "ServerConfig")
public class ServerConfigPlugin extends Plugin {

    static final String PREFS = "paperscroll";
    static final String KEY_OLD = "server";
    static final String KEY_SERVERS = "servers";
    static final String KEY_TOKEN = "token";
    static final String KEY_NAME = "name";
    static final String COOKIE = "ps_token";

    static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** Saved addresses in order of preference (empty: not set up). */
    static List<String> servers(Context ctx) {
        List<String> out = new ArrayList<>();
        SharedPreferences p = prefs(ctx);
        try {
            JSONArray a = new JSONArray(p.getString(KEY_SERVERS, "[]"));
            for (int i = 0; i < a.length(); i++) out.add(a.getString(i));
        } catch (Exception ignored) { }
        String old = p.getString(KEY_OLD, null);
        if (out.isEmpty() && old != null) out.add(old);
        return out;
    }

    static String token(Context ctx) {
        return prefs(ctx).getString(KEY_TOKEN, null);
    }

    static boolean validUrl(String u) {
        return u != null && u.matches("^https?://[^\\s/?#]+$");
    }

    /** Store a pairing (paperscroll://pair?t=…&a=…&n=…). Returns false if it is incomplete. */
    static boolean savePair(Context ctx, Uri uri) {
        String t = uri.getQueryParameter("t");
        String a = uri.getQueryParameter("a");
        if (t == null || t.isEmpty() || a == null) return false;
        JSONArray list = new JSONArray();
        for (String s : a.split(",")) {
            s = s.trim().replaceAll("/+$", "");
            if (validUrl(s)) list.put(s);
        }
        if (list.length() == 0) return false;
        String n = uri.getQueryParameter("n");
        prefs(ctx).edit().putString(KEY_SERVERS, list.toString()).putString(KEY_TOKEN, t)
                .putString(KEY_NAME, n == null ? "" : n).remove(KEY_OLD).apply();
        return true;
    }

    /** The server checks this cookie on every request; set it for every saved address before the page loads. */
    static void applyCookies(Context ctx) {
        String t = token(ctx);
        if (t == null) return;
        CookieManager cm = CookieManager.getInstance();
        for (String s : servers(ctx)) cm.setCookie(s, COOKIE + "=" + t + "; Max-Age=315360000; Path=/");
        cm.flush();
    }

    @Override
    public Boolean shouldOverrideLoad(Uri url) {
        if (url == null || !"paperscroll".equals(url.getScheme())) return null;
        Activity act = getActivity();
        String action = url.getHost() == null ? "" : url.getHost();
        if ("pair".equals(action)) {
            savePair(act, url);
        } else if ("set".equals(action)) {
            String u = url.getQueryParameter("url");
            if (u != null) u = u.replaceAll("/+$", "");
            if (validUrl(u)) {
                prefs(act).edit().putString(KEY_SERVERS, new JSONArray().put(u).toString()).remove(KEY_TOKEN).apply();
            }
        } else if ("reset".equals(action)) {
            prefs(act).edit().remove(KEY_OLD).remove(KEY_SERVERS).remove(KEY_TOKEN).remove(KEY_NAME).apply();
        }
        // a new activity instance reads the saved server before the bridge starts (see MainActivity)
        act.runOnUiThread(act::recreate);
        return true;
    }

    /** The page from the computer has drawn its own start-up screen: lift the native loading cover. */
    @PluginMethod
    public void ready(PluginCall call) {
        if (getActivity() instanceof MainActivity) ((MainActivity) getActivity()).hideCover();
        call.resolve();
    }

    /** Computers on this Wi-Fi that announce PaperScroll (mDNS service _paperscroll._tcp), found within ~3 s. */
    @PluginMethod
    public void discover(PluginCall call) {
        final NsdManager nsd = (NsdManager) getContext().getSystemService(Context.NSD_SERVICE);
        if (nsd == null) { call.resolve(result(new JSArray())); return; }
        final List<NsdServiceInfo> seen = Collections.synchronizedList(new ArrayList<>());
        final NsdManager.DiscoveryListener dl = new NsdManager.DiscoveryListener() {
            @Override public void onServiceFound(NsdServiceInfo info) { seen.add(info); }
            @Override public void onServiceLost(NsdServiceInfo info) { }
            @Override public void onDiscoveryStarted(String type) { }
            @Override public void onDiscoveryStopped(String type) { }
            @Override public void onStartDiscoveryFailed(String type, int code) { }
            @Override public void onStopDiscoveryFailed(String type, int code) { }
        };
        try {
            nsd.discoverServices("_paperscroll._tcp", NsdManager.PROTOCOL_DNS_SD, dl);
        } catch (Exception e) {
            call.resolve(result(new JSArray()));
            return;
        }
        new Thread(() -> {
            try { Thread.sleep(3000); } catch (InterruptedException ignored) { }
            try { nsd.stopServiceDiscovery(dl); } catch (Exception ignored) { }
            JSArray out = new JSArray();
            List<String> urls = new ArrayList<>();
            List<NsdServiceInfo> copy;
            synchronized (seen) { copy = new ArrayList<>(seen); }
            for (NsdServiceInfo info : copy) {   // resolve one at a time: older Android allows only one at once
                final NsdServiceInfo[] done = {null};
                final CountDownLatch latch = new CountDownLatch(1);
                try {
                    nsd.resolveService(info, new NsdManager.ResolveListener() {
                        @Override public void onResolveFailed(NsdServiceInfo s, int code) { latch.countDown(); }
                        @Override public void onServiceResolved(NsdServiceInfo s) { done[0] = s; latch.countDown(); }
                    });
                    latch.await(2500, TimeUnit.MILLISECONDS);
                } catch (Exception ignored) { }
                NsdServiceInfo s = done[0];
                if (s == null || s.getHost() == null) continue;
                InetAddress h = s.getHost();
                String host = h instanceof Inet4Address ? h.getHostAddress() : "[" + h.getHostAddress() + "]";
                String u = "http://" + host + ":" + s.getPort();
                if (urls.contains(u)) continue;
                urls.add(u);
                JSObject o = new JSObject();
                o.put("name", s.getServiceName());
                o.put("url", u);
                out.put(o);
            }
            call.resolve(result(out));
        }).start();
    }

    private static JSObject result(JSArray list) {
        JSObject r = new JSObject();
        r.put("computers", list);
        return r;
    }
}
