package com.dabnsdomain.dbncnode;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.util.List;

/** One screen: is the node running, how many peers, and the line to paste into the PC's dabncoin.conf. */
public class MainActivity extends Activity {
    private static final int BG = 0xff1e1a14, PANEL = 0xff2b251c, EDGE = 0xff6b5e4a, TEXT = 0xffd8c8a8,
            BRIGHT = 0xfff3e6c8, MUTED = 0xff9a8d75, GOLD = 0xffffcf3f, BAD = 0xffff9a7a, GOOD = 0xffb5d98a;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private TextView status, network, blocks, peers, lastBlock, wifi, addnode, log, note;
    private Button startStop, battery;
    private Switch autostart;
    private String addnodeLine;

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            new Thread(MainActivity.this::poll).start();
            handler.postDelayed(this, 3000);
        }
    };

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        buildScreen();
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        // The node runs unless it was switched off on this screen.
        if (Node.wanted(this)) NodeService.start(this);
    }

    @Override protected void onResume() {
        super.onResume();
        handler.post(tick);
        updateBatteryButton();
    }

    @Override protected void onPause() {
        handler.removeCallbacks(tick);
        super.onPause();
    }

    // ---- screen -------------------------------------------------------------------------------

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private TextView text(String s, float sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setTypeface(Typeface.SERIF, bold ? Typeface.BOLD : Typeface.NORMAL);
        return t;
    }

    private LinearLayout panel(LinearLayout parent, String title) {
        LinearLayout p = new LinearLayout(this);
        p.setOrientation(LinearLayout.VERTICAL);
        p.setPadding(dp(16), dp(12), dp(16), dp(14));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(PANEL);
        bg.setCornerRadius(dp(14));
        bg.setStroke(dp(2), EDGE);
        p.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(14);
        parent.addView(p, lp);
        TextView h = text(title, 18, GOLD, true);
        h.setPadding(0, 0, 0, dp(6));
        p.addView(h);
        return p;
    }

    private TextView row(LinearLayout panel, String label) {
        LinearLayout r = new LinearLayout(this);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setPadding(0, dp(3), 0, dp(3));
        TextView l = text(label, 15, MUTED, false);
        r.addView(l, new LinearLayout.LayoutParams(0, -2, 1));
        TextView v = text("–", 15, BRIGHT, true);
        v.setGravity(Gravity.END);
        r.addView(v, new LinearLayout.LayoutParams(0, -2, 1.3f));
        panel.addView(r);
        return v;
    }

    private Button button(String label) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(16);
        b.setTypeface(Typeface.SERIF, Typeface.BOLD);
        b.setTextColor(BG);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(GOLD);
        bg.setCornerRadius(dp(12));
        b.setBackground(bg);
        b.setPadding(dp(14), dp(10), dp(14), dp(10));
        return b;
    }

    private void buildScreen() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(18), dp(22), dp(18), dp(28));
        scroll.addView(root);

        LinearLayout top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.mipmap.ic_launcher);
        top.addView(logo, new LinearLayout.LayoutParams(dp(60), dp(60)));
        LinearLayout brand = new LinearLayout(this);
        brand.setOrientation(LinearLayout.VERTICAL);
        brand.setPadding(dp(14), 0, 0, 0);
        TextView h1 = text("DBNC NODE", 30, GOLD, true);
        h1.setLetterSpacing(0.06f);
        h1.setShadowLayer(0, 0, dp(2), Color.BLACK);
        brand.addView(h1);
        brand.addView(text("Dabn Coin network node · Dabns Domain", 14, TEXT, false));
        top.addView(brand);
        root.addView(top);

        LinearLayout node = panel(root, "Node");
        status = row(node, "Status");
        network = row(node, "Network");
        blocks = row(node, "Blocks");
        peers = row(node, "Peers");
        lastBlock = row(node, "Newest block");
        note = text("", 13, MUTED, false);
        note.setPadding(0, dp(6), 0, 0);
        node.addView(note);

        LinearLayout lan = panel(root, "Connect your PC");
        wifi = text("–", 15, BRIGHT, false);
        lan.addView(wifi);
        TextView how = text("Add this line to dabncoin.conf in your PC's Dabn Coin data folder, then restart the wallet:", 14, TEXT, false);
        how.setPadding(0, dp(8), 0, dp(6));
        lan.addView(how);
        addnode = text("–", 17, GOLD, true);
        addnode.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        addnode.setTextIsSelectable(true);
        lan.addView(addnode);
        Button copy = button("Copy line");
        LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(-2, -2);
        cp.topMargin = dp(10);
        lan.addView(copy, cp);
        copy.setOnClickListener(v -> {
            if (addnodeLine == null) return;
            ClipboardManager cm = getSystemService(ClipboardManager.class);
            cm.setPrimaryClip(ClipData.newPlainText("addnode", addnodeLine));
            Toast.makeText(this, "Copied: " + addnodeLine, Toast.LENGTH_SHORT).show();
        });

        LinearLayout ctl = panel(root, "Controls");
        startStop = button("Stop node");
        ctl.addView(startStop, new LinearLayout.LayoutParams(-1, -2));
        startStop.setOnClickListener(v -> {
            boolean on = !Node.wanted(this);
            Node.setWanted(this, on);
            if (on) NodeService.start(this); else NodeService.stop(this);
            startStop.setText(on ? "Stop node" : "Start node");
        });
        autostart = new Switch(this);
        autostart.setText("Start the node when the phone turns on");
        autostart.setTextColor(TEXT);
        autostart.setTypeface(Typeface.SERIF);
        autostart.setTextSize(15);
        autostart.setChecked(Node.autostart(this));
        autostart.setPadding(0, dp(12), 0, dp(4));
        autostart.setOnCheckedChangeListener((b, on) -> Node.prefs(this).edit().putBoolean("autostart", on).apply());
        ctl.addView(autostart);
        battery = button("Let it run in the background");
        LinearLayout.LayoutParams bp = new LinearLayout.LayoutParams(-1, -2);
        bp.topMargin = dp(10);
        ctl.addView(battery, bp);
        battery.setOnClickListener(v -> {
            try {
                startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + getPackageName())));
            } catch (Exception e) {
                startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
            }
        });

        LinearLayout logPanel = panel(root, "Node log");
        log = text("", 11, MUTED, false);
        log.setTypeface(Typeface.MONOSPACE);
        logPanel.addView(log);

        TextView foot = text("Dabn Coin v1.0.0 · port " + Node.P2P_PORT + " · keep the phone on Wi-Fi and plugged in", 12, MUTED, false);
        foot.setPadding(0, dp(16), 0, 0);
        foot.setGravity(Gravity.CENTER);
        root.addView(foot);

        setContentView(scroll);
        startStop.setText(Node.wanted(this) ? "Stop node" : "Start node");
    }

    private void updateBatteryButton() {
        PowerManager pm = getSystemService(PowerManager.class);
        boolean free = pm.isIgnoringBatteryOptimizations(getPackageName());
        battery.setVisibility(free ? View.GONE : View.VISIBLE);
    }

    // ---- status ---------------------------------------------------------------------------------

    private void poll() {
        JSONObject chain = null, net = null;
        try {
            chain = (JSONObject) Node.rpc(this, "getblockchaininfo", null);
            net = (JSONObject) Node.rpc(this, "getnetworkinfo", null);
        } catch (Exception ignored) {
        }
        String ip = Node.wifiAddress();
        List<String> tail = Node.logTail(this, 8);
        final JSONObject c = chain, n = net;
        runOnUiThread(() -> show(c, n, ip, tail));
    }

    private void show(JSONObject chain, JSONObject net, String ip, List<String> tail) {
        String st = NodeService.state;
        if (chain != null) {
            status.setText("Running");
            status.setTextColor(GOOD);
            String c = chain.optString("chain");
            network.setText("main".equals(c) ? "Main network" : "test".equals(c) ? "Testnet" : c);
            long b = chain.optLong("blocks"), h = chain.optLong("headers");
            blocks.setText(h > b ? b + " of " + h : String.valueOf(b));
            long t = chain.optLong("time", chain.optLong("mediantime"));
            lastBlock.setText(ago(System.currentTimeMillis() / 1000 - t));
        } else {
            boolean on = Node.wanted(this);
            status.setText(!on ? "Stopped" : "starting".equals(st) || "running".equals(st) ? "Starting…" : "Restarting…");
            status.setTextColor(on ? GOLD : BAD);
            network.setText("–");
            blocks.setText("–");
            lastBlock.setText("–");
        }
        if (net != null) {
            int in = net.optInt("connections_in"), out = net.optInt("connections_out");
            peers.setText((in + out) + "  (" + in + " in, " + out + " out)");
            peers.setTextColor(in + out > 0 ? GOOD : BAD);
        } else {
            peers.setText("–");
            peers.setTextColor(BRIGHT);
        }
        String last = NodeService.lastExit;
        note.setText(chain == null && last != null && Node.wanted(this) ? last : "");

        if (ip != null) {
            wifi.setText("This phone on Wi-Fi: " + ip + "  (port " + Node.P2P_PORT + ")");
            addnodeLine = "addnode=" + ip + ":" + Node.P2P_PORT;
            addnode.setText(addnodeLine);
        } else {
            wifi.setText("Not on Wi-Fi. Connect the phone to the same Wi-Fi as your PC.");
            addnodeLine = null;
            addnode.setText("–");
        }
        log.setText(tail.isEmpty() ? "(no log yet)" : TextUtils.join("\n", tail));
    }

    private static String ago(long s) {
        if (s < 0) s = 0;
        if (s < 120) return s + " seconds ago";
        if (s < 7200) return (s / 60) + " minutes ago";
        if (s < 172800) return (s / 3600) + " hours ago";
        return (s / 86400) + " days ago";
    }
}
