package com.dabnsdomain.dbncnode;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** Everything about the node program that the screen and the service share. */
final class Node {
    static final int P2P_PORT = 24200;
    static final int RPC_PORT = 24199;
    private static final String PREFS = "dbnc_node";

    private Node() {}

    /** Where the node keeps the block chain and its settings, inside the app's private storage. */
    static File dataDir(Context ctx) {
        File dir = new File(ctx.getFilesDir(), "dbnc");
        //noinspection ResultOfMethodCallIgnored
        dir.mkdirs();
        return dir;
    }

    /** The node program, unpacked by Android from the app's native libraries. */
    static String program(Context ctx) {
        return ctx.getApplicationInfo().nativeLibraryDir + "/libdabncoind.so";
    }

    /**
     * Gets the node's files ready. A power cut can leave a file empty, and the node refuses to start
     * with a damaged settings.json. This node keeps nothing in it, so a damaged
     * one is put aside and the node makes a new one.
     */
    static void prepare(Context ctx) throws Exception {
        File settings = new File(dataDir(ctx), "settings.json");
        if (settings.exists()) {
            try {
                new JSONObject(new String(Files.readAllBytes(settings.toPath()), StandardCharsets.UTF_8));
            } catch (org.json.JSONException e) {
                //noinspection ResultOfMethodCallIgnored
                settings.renameTo(new File(dataDir(ctx), "settings.json.damaged"));
            }
        }
        File conf = new File(dataDir(ctx), "dabncoin.conf");
        if (conf.length() > 0) return;
        String text = "# DBNC Node on Android. Edit with care; the app restarts the node to apply changes.\n"
                + "listen=1\n"
                + "server=1\n"
                + "rpcbind=127.0.0.1\n"
                + "rpcallowip=127.0.0.1\n"
                + "dbcache=50\n"
                + "maxmempool=50\n"
                + "maxconnections=40\n"
                + "printtoconsole=0\n"
                + "listenonion=0\n";
        try (FileOutputStream out = new FileOutputStream(conf)) {
            out.write(text.getBytes(StandardCharsets.UTF_8));
            out.getFD().sync(); // on the disk, also when the power goes right after
        }
    }

    static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    // ---- public-node settings -----------------------------------------------------------------
    // Several phones can share one home internet address: each listens on its own port
    // (24200, 24201, 24202 ...) and the router forwards that port to it. "Linked nodes" are the
    // other phones on the same Wi-Fi; the node keeps a connection to each so they back each other up.

    /** The port this node listens on (and that the router forwards to it). */
    static int port(Context ctx) {
        return prefs(ctx).getInt("port", P2P_PORT);
    }

    /** The other DBNC nodes on this Wi-Fi, as "ip:port" separated by spaces. */
    static String links(Context ctx) {
        return prefs(ctx).getString("links", "");
    }

    /** The home internet address to announce to the network, or "" to leave it to the node. */
    static String publicIp(Context ctx) {
        return prefs(ctx).getString("public_ip", "");
    }

    private static final java.util.regex.Pattern IPV4 =
            java.util.regex.Pattern.compile("^(25[0-5]|2[0-4]\\d|1?\\d?\\d)(\\.(25[0-5]|2[0-4]\\d|1?\\d?\\d)){3}$");

    /** Checks and saves new settings. Returns null when saved, or a message saying what is wrong. */
    static String saveSettings(Context ctx, String portText, String linksText, String ipText) {
        int port;
        try {
            port = Integer.parseInt(portText.trim());
        } catch (NumberFormatException e) {
            return "The port must be a number.";
        }
        if (port < 1024 || port > 65535 || port == RPC_PORT) return "Pick a port between 1024 and 65535 (not " + RPC_PORT + ").";
        List<String> links = new ArrayList<>();
        for (String part : linksText.trim().split("[\\s,;]+")) {
            if (part.isEmpty()) continue;
            int colon = part.lastIndexOf(':');
            String host = colon > 0 ? part.substring(0, colon) : part;
            String p = colon > 0 ? part.substring(colon + 1) : String.valueOf(P2P_PORT);
            if (!IPV4.matcher(host).matches()) return "Linked node \"" + part + "\" should look like 10.0.0.55:24200.";
            try {
                int lp = Integer.parseInt(p);
                if (lp < 1 || lp > 65535) throw new NumberFormatException();
            } catch (NumberFormatException e) {
                return "Linked node \"" + part + "\" has a bad port.";
            }
            links.add(host + ":" + p);
        }
        String ip = ipText.trim();
        if (!ip.isEmpty() && !IPV4.matcher(ip).matches()) return "The public address should look like 76.1.2.3 (or be left empty).";
        prefs(ctx).edit()
                .putInt("port", port)
                .putString("links", android.text.TextUtils.join(" ", links))
                .putString("public_ip", ip)
                .apply();
        return null;
    }

    /** The node program and its command-line settings (these override dabncoin.conf). */
    static List<String> command(Context ctx) {
        List<String> cmd = new ArrayList<>();
        cmd.add(program(ctx));
        cmd.add("-datadir=" + dataDir(ctx).getAbsolutePath());
        cmd.add("-port=" + port(ctx));
        cmd.add("-maxconnections=64");
        for (String link : links(ctx).split(" ")) {
            if (!link.isEmpty()) cmd.add("-addnode=" + link);
        }
        String ip = publicIp(ctx);
        if (!ip.isEmpty()) cmd.add("-externalip=" + ip);
        return cmd;
    }

    /** Start the node again when the phone turns on (on unless switched off on the screen). */
    static boolean autostart(Context ctx) {
        return prefs(ctx).getBoolean("autostart", true);
    }

    /** Whether the user last asked for the node to be running. */
    static boolean wanted(Context ctx) {
        return prefs(ctx).getBoolean("wanted", true);
    }

    static void setWanted(Context ctx, boolean on) {
        prefs(ctx).edit().putBoolean("wanted", on).apply();
    }

    /** Calls the node's RPC interface on this phone and returns "result" (a JSONObject, JSONArray, number or string). */
    static Object rpc(Context ctx, String method, JSONArray params) throws Exception {
        File cookie = new File(dataDir(ctx), ".cookie");
        String auth = new String(Files.readAllBytes(cookie.toPath()), StandardCharsets.UTF_8).trim();
        JSONObject body = new JSONObject();
        body.put("jsonrpc", "1.0");
        body.put("id", "app");
        body.put("method", method);
        body.put("params", params == null ? new JSONArray() : params);

        HttpURLConnection http = (HttpURLConnection) new URL("http://127.0.0.1:" + RPC_PORT + "/").openConnection();
        http.setConnectTimeout(3000);
        http.setReadTimeout(15000);
        http.setRequestMethod("POST");
        http.setDoOutput(true);
        http.setRequestProperty("Content-Type", "application/json");
        http.setRequestProperty("Authorization",
                "Basic " + Base64.encodeToString(auth.getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP));
        try (OutputStream out = http.getOutputStream()) {
            out.write(body.toString().getBytes(StandardCharsets.UTF_8));
        }
        int code = http.getResponseCode();
        InputStream in = code < 400 ? http.getInputStream() : http.getErrorStream();
        String text = readAll(in);
        http.disconnect();
        JSONObject reply = new JSONObject(text);
        if (!reply.isNull("error")) {
            throw new Exception(reply.getJSONObject("error").optString("message", "RPC error"));
        }
        return reply.get("result");
    }

    private static String readAll(InputStream in) throws Exception {
        if (in == null) return "{}";
        ByteArrayOutputStream buf = new ByteArrayOutputStream();
        byte[] chunk = new byte[8192];
        int n;
        while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
        in.close();
        return buf.toString("UTF-8");
    }

    /** This phone's address on the Wi-Fi network (for example 192.168.1.23), or null when not on Wi-Fi. */
    static String wifiAddress() {
        try {
            for (NetworkInterface nif : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!nif.isUp() || nif.isLoopback()) continue;
                String name = nif.getName();
                if (!name.startsWith("wlan") && !name.startsWith("eth")) continue;
                for (InetAddress a : Collections.list(nif.getInetAddresses())) {
                    if (a instanceof Inet4Address && a.isSiteLocalAddress()) return a.getHostAddress();
                }
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    /** The last few lines of the node's log, newest last. */
    static List<String> logTail(Context ctx, int lines) {
        List<String> out = new ArrayList<>();
        File log = new File(dataDir(ctx), "debug.log");
        if (!log.exists()) return out;
        try (RandomAccessFile f = new RandomAccessFile(log, "r")) {
            long len = f.length();
            long start = Math.max(0, len - 16 * 1024);
            f.seek(start);
            byte[] data = new byte[(int) (len - start)];
            f.readFully(data);
            String[] all = new String(data, StandardCharsets.UTF_8).split("\n");
            for (int i = Math.max(start > 0 ? 1 : 0, all.length - lines); i < all.length; i++) {
                if (!all[i].trim().isEmpty()) out.add(all[i]);
            }
        } catch (Exception ignored) {
        }
        return out;
    }
}
