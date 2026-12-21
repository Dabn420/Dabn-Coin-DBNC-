package com.dabnsdomain.dbncnode;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.text.InputType;
import android.widget.EditText;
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
    private TextView portView, publicView, linksView, foot;
    private Button startStop, battery;
    private Switch autostart;
    private String addnodeLine;
    private volatile String lastRpcError;
    // Mining panel
    private PhoneProfile phone;
    private Switch mineSwitch, chargeSwitch;
    private TextView mineStatus, mineSpeed, mineNet, mineChance, mineFound, mineTemp, mineEvent, mineAddr, threadsView, threadNote;
    private Button fastBtn, lightBtn;
    private TextView hotView, resumeView, heatNote;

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
        applyExtras(getIntent());
        // Mining was switched on before this version had the warning: it stays off until accepted here.
        if (BuildConfig.MINING && Miner.prefs(this).getBoolean("mine", false) && !Miner.riskAccepted(this)) askRisk(this::showMining);
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        applyExtras(intent);
    }

    /**
     * Settings can also be given when the app is opened from a PC over USB, e.g.
     * adb shell am start -n com.dabnsdomain.dbncnode/.MainActivity --es port 24201 --es links "10.0.0.55:24200" --es public_ip 76.1.2.3
     */
    private void applyExtras(Intent intent) {
        if (intent == null || intent.getExtras() == null) return;
        Bundle x = intent.getExtras();
        if (BuildConfig.MINING) applyMiningExtras(x);
        if (!x.containsKey("port") && !x.containsKey("links") && !x.containsKey("public_ip")) {
            intent.replaceExtras((Bundle) null);
            return;
        }
        String port = x.containsKey("port") ? String.valueOf(x.get("port")) : String.valueOf(Node.port(this));
        String links = x.containsKey("links") ? String.valueOf(x.get("links")) : Node.links(this);
        String ip = x.containsKey("public_ip") ? String.valueOf(x.get("public_ip")) : Node.publicIp(this);
        String problem = Node.saveSettings(this, port, links, ip);
        intent.replaceExtras((Bundle) null);
        if (problem != null) {
            Toast.makeText(this, problem, Toast.LENGTH_LONG).show();
            return;
        }
        Toast.makeText(this, "Settings saved. Restarting the node…", Toast.LENGTH_SHORT).show();
        showSettings();
        if (Node.wanted(this)) NodeService.restart(this);
    }

    /**
     * Mining settings from a PC over USB, e.g.
     * adb shell am start -n com.dabnsdomain.dbncnode/.MainActivity --es mine on --es mine_address dbnc1q... --es mine_threads 4
     */
    private void applyMiningExtras(Bundle x) {
        android.content.SharedPreferences.Editor e = Miner.prefs(this).edit();
        boolean any = false;
        if (x.containsKey("mine_address")) { e.putString("mine_address", String.valueOf(x.get("mine_address")).trim()); any = true; }
        if (x.containsKey("mine_threads")) {
            try { e.putInt("mine_threads", Math.max(1, Integer.parseInt(String.valueOf(x.get("mine_threads")).trim()))); any = true; }
            catch (NumberFormatException ignored) { }
        }
        if (x.containsKey("mine_mode")) { e.putBoolean("mine_fast", "fast".equalsIgnoreCase(String.valueOf(x.get("mine_mode")))); any = true; }
        if (x.containsKey("mine_charging")) { e.putBoolean("mine_charging", yes(x.get("mine_charging"))); any = true; }
        if (x.containsKey("mine")) { e.putBoolean("mine", yes(x.get("mine"))); any = true; }
        if (x.containsKey("mine_max_temp") || x.containsKey("mine_resume_temp")) {
            try {
                int hot = x.containsKey("mine_max_temp") ? Integer.parseInt(String.valueOf(x.get("mine_max_temp")).trim()) : Miner.hotC(this);
                int res = x.containsKey("mine_resume_temp") ? Integer.parseInt(String.valueOf(x.get("mine_resume_temp")).trim()) : Miner.resumeC(this);
                String problem = Miner.saveTemps(this, hot, res);
                if (problem != null) Toast.makeText(this, problem, Toast.LENGTH_LONG).show(); else any = true;
            } catch (NumberFormatException ignored) { }
        }
        if (!any) return;
        e.apply();
        Toast.makeText(this, "Mining settings saved", Toast.LENGTH_SHORT).show();
        if (mineSwitch != null) showMining();
        if (x.containsKey("mine") && yes(x.get("mine")) && !Miner.riskAccepted(this)) {
            askRisk(this::showMining);
        }
    }

    private static boolean yes(Object v) {
        String s = String.valueOf(v).trim().toLowerCase(java.util.Locale.ROOT);
        return s.equals("on") || s.equals("yes") || s.equals("true") || s.equals("1");
    }

    private void showSettings() {
        int p = Node.port(this);
        portView.setText(String.valueOf(p));
        String ip = Node.publicIp(this);
        publicView.setText(ip.isEmpty() ? "not set" : ip + ":" + p);
        String links = Node.links(this);
        linksView.setText(links.isEmpty() ? "none" : links.replace(" ", "\n"));
        foot.setText("Dabn Coin v" + BuildConfig.VERSION_NAME + " · port " + p + " · keep the phone on Wi-Fi and plugged in");
    }

    private void editSettings() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(20), dp(8), dp(20), 0);
        EditText port = field(box, "Port (24200, 24201, 24202 …)", String.valueOf(Node.port(this)), true);
        EditText ip = field(box, "Home internet address (optional)", Node.publicIp(this), false);
        EditText links = field(box, "Linked nodes on this Wi-Fi (ip:port, one per line)",
                Node.links(this).replace(" ", "\n"), false);
        links.setSingleLine(false);
        links.setMinLines(3);
        new AlertDialog.Builder(this)
                .setTitle("Public node settings")
                .setView(box)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Save", (d, w) -> {
                    String problem = Node.saveSettings(this, port.getText().toString(),
                            links.getText().toString(), ip.getText().toString());
                    if (problem != null) {
                        Toast.makeText(this, problem, Toast.LENGTH_LONG).show();
                        return;
                    }
                    showSettings();
                    Toast.makeText(this, "Saved. Restarting the node…", Toast.LENGTH_SHORT).show();
                    if (Node.wanted(this)) NodeService.restart(this);
                })
                .show();
    }

    private EditText field(LinearLayout box, String label, String value, boolean number) {
        TextView l = new TextView(this);
        l.setText(label);
        l.setPadding(0, dp(10), 0, 0);
        box.addView(l);
        EditText e = new EditText(this);
        e.setText(value);
        e.setSingleLine(true);
        if (number) e.setInputType(InputType.TYPE_CLASS_NUMBER);
        box.addView(e);
        return e;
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
        fitSystemBars(scroll);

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

        if (BuildConfig.MINING) buildMiningPanel(root);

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

        LinearLayout pub = panel(root, "Public node");
        portView = row(pub, "Port");
        publicView = row(pub, "Internet address");
        linksView = row(pub, "Linked nodes");
        TextView pubHow = text("Your router forwards this port to this phone, so anyone can reach the node. "
                + "Linked nodes are your other DBNC phones on this Wi-Fi.", 13, MUTED, false);
        pubHow.setPadding(0, dp(6), 0, 0);
        pub.addView(pubHow);
        Button change = button("Change settings");
        LinearLayout.LayoutParams chp = new LinearLayout.LayoutParams(-2, -2);
        chp.topMargin = dp(10);
        pub.addView(change, chp);
        change.setOnClickListener(v -> editSettings());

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

        foot = text("", 12, MUTED, false);
        foot.setPadding(0, dp(16), 0, 0);
        foot.setGravity(Gravity.CENTER);
        root.addView(foot);

        setContentView(scroll);
        startStop.setText(Node.wanted(this) ? "Stop node" : "Start node");
        showSettings();
    }

    /** Android 15 and newer draw apps edge to edge: keep the page clear of the status and navigation bars. */
    private static void fitSystemBars(View v) {
        if (Build.VERSION.SDK_INT < 35) return;
        final int l = v.getPaddingLeft(), t = v.getPaddingTop(), r = v.getPaddingRight(), b = v.getPaddingBottom();
        v.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars()
                    | android.view.WindowInsets.Type.displayCutout() | android.view.WindowInsets.Type.ime());
            view.setPadding(l + bars.left, t + bars.top, r + bars.right, b + bars.bottom);
            return insets;
        });
        v.requestApplyInsets();
    }

    // ---- mining panel ------------------------------------------------------------------------------

    private void buildMiningPanel(LinearLayout root) {
        phone = PhoneProfile.detect(this);
        LinearLayout m = panel(root, "Mining");
        mineSwitch = new Switch(this);
        mineSwitch.setText("Mine DBNC on this phone");
        mineSwitch.setTextColor(BRIGHT);
        mineSwitch.setTypeface(Typeface.SERIF, Typeface.BOLD);
        mineSwitch.setTextSize(16);
        mineSwitch.setOnCheckedChangeListener((b, on) -> {
            if (settingSwitch) return;
            if (on && !Miner.riskAccepted(this)) {
                b.setChecked(false);
                askRisk(() -> b.setChecked(true));
                return;
            }
            if (on && Miner.address(this).isEmpty()) {
                b.setChecked(false);
                editMineAddress(true);
                return;
            }
            Miner.prefs(this).edit().putBoolean("mine", on).apply();
        });
        m.addView(mineSwitch);

        TextView risk = text("⚠ WARNING: " + RISK_TEXT, 13, BAD, true);
        risk.setPadding(dp(10), dp(8), dp(10), dp(8));
        GradientDrawable rb = new GradientDrawable();
        rb.setCornerRadius(dp(8));
        rb.setStroke(dp(2), BAD);
        risk.setBackground(rb);
        LinearLayout.LayoutParams rp = new LinearLayout.LayoutParams(-1, -2);
        rp.topMargin = dp(8);
        m.addView(risk, rp);

        TextView ph = text("This phone: " + phone.name + (phone.chip.isEmpty() ? "" : " (" + phone.chip + ")")
                + "\n" + phone.summary(), 14, TEXT, false);
        ph.setPadding(0, dp(8), 0, 0);
        m.addView(ph);
        TextView sug = text("Suggested: " + phone.suggestedThreads + (phone.suggestedThreads == 1 ? " thread" : " threads")
                + ", " + (phone.suggestFast ? "fast" : "light") + " mode", 15, GOLD, true);
        sug.setPadding(0, dp(6), 0, 0);
        m.addView(sug);
        TextView why = text(phone.reason, 12, MUTED, false);
        m.addView(why);

        LinearLayout tr = new LinearLayout(this);
        tr.setGravity(Gravity.CENTER_VERTICAL);
        tr.setPadding(0, dp(10), 0, 0);
        tr.addView(text("Threads", 15, MUTED, false), new LinearLayout.LayoutParams(0, -2, 1));
        Button minus = button("−"), plus = button("+");
        threadsView = text("–", 18, BRIGHT, true);
        threadsView.setGravity(Gravity.CENTER);
        tr.addView(minus, new LinearLayout.LayoutParams(dp(52), dp(44)));
        tr.addView(threadsView, new LinearLayout.LayoutParams(dp(48), -2));
        tr.addView(plus, new LinearLayout.LayoutParams(dp(52), dp(44)));
        m.addView(tr);
        minus.setOnClickListener(v -> setThreads(Miner.threads(this, phone) - 1));
        plus.setOnClickListener(v -> setThreads(Miner.threads(this, phone) + 1));
        threadNote = text("", 12, MUTED, false);
        m.addView(threadNote);

        LinearLayout mr = new LinearLayout(this);
        mr.setGravity(Gravity.CENTER_VERTICAL);
        mr.setPadding(0, dp(8), 0, 0);
        mr.addView(text("Mode", 15, MUTED, false), new LinearLayout.LayoutParams(0, -2, 1));
        fastBtn = button("Fast");
        lightBtn = button("Light");
        LinearLayout.LayoutParams bp = new LinearLayout.LayoutParams(dp(86), dp(44));
        mr.addView(fastBtn, bp);
        LinearLayout.LayoutParams bp2 = new LinearLayout.LayoutParams(dp(86), dp(44));
        bp2.leftMargin = dp(8);
        mr.addView(lightBtn, bp2);
        m.addView(mr);
        fastBtn.setOnClickListener(v -> {
            if (!phone.fastAllowed) {
                Toast.makeText(this, "Fast mode needs about 4 GB of memory; this phone has " + Math.round(phone.ramBytes / 1e9) + " GB.", Toast.LENGTH_LONG).show();
                return;
            }
            Miner.prefs(this).edit().putBoolean("mine_fast", true).apply();
            showMining();
        });
        lightBtn.setOnClickListener(v -> { Miner.prefs(this).edit().putBoolean("mine_fast", false).apply(); showMining(); });
        TextView modeNote = text("Fast uses about 2 GB of memory and mines about 5× faster. Light uses 256 MB.", 12, MUTED, false);
        m.addView(modeNote);

        Button suggested = button("Use suggested settings");
        LinearLayout.LayoutParams sp = new LinearLayout.LayoutParams(-1, -2);
        sp.topMargin = dp(10);
        m.addView(suggested, sp);
        suggested.setOnClickListener(v -> {
            Miner.prefs(this).edit().putInt("mine_threads", phone.suggestedThreads).putBoolean("mine_fast", phone.suggestFast).apply();
            showMining();
        });

        chargeSwitch = new Switch(this);
        chargeSwitch.setText("Only mine while the phone is charging");
        chargeSwitch.setTextColor(TEXT);
        chargeSwitch.setTypeface(Typeface.SERIF);
        chargeSwitch.setTextSize(15);
        chargeSwitch.setPadding(0, dp(12), 0, dp(4));
        chargeSwitch.setOnCheckedChangeListener((b, on) -> Miner.prefs(this).edit().putBoolean("mine_charging", on).apply());
        m.addView(chargeSwitch);

        hotView = tempStepper(m, "Pause above", true);
        resumeView = tempStepper(m, "Start again below", false);

        LinearLayout ar = new LinearLayout(this);
        ar.setOrientation(LinearLayout.VERTICAL);
        ar.setPadding(0, dp(8), 0, 0);
        ar.addView(text("Rewards go to", 15, MUTED, false));
        mineAddr = text("not set", 13, GOLD, true);
        mineAddr.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        mineAddr.setTextIsSelectable(true);
        ar.addView(mineAddr);
        m.addView(ar);
        Button addr = button("Change address");
        LinearLayout.LayoutParams ap = new LinearLayout.LayoutParams(-2, -2);
        ap.topMargin = dp(8);
        m.addView(addr, ap);
        addr.setOnClickListener(v -> editMineAddress(false));

        View line = new View(this);
        line.setBackgroundColor(EDGE);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, 1);
        lp.topMargin = dp(12);
        lp.bottomMargin = dp(6);
        m.addView(line, lp);
        mineStatus = row(m, "Status");
        mineSpeed = row(m, "Speed");
        mineNet = row(m, "Whole network");
        mineChance = row(m, "A block about every");
        mineFound = row(m, "Blocks found here");
        mineTemp = row(m, "Battery temperature");
        mineEvent = text("", 13, GOOD, false);
        mineEvent.setPadding(0, dp(6), 0, 0);
        m.addView(mineEvent);
        heatNote = text("", 12, MUTED, false);
        heatNote.setPadding(0, dp(6), 0, 0);
        m.addView(heatNote);
        showMining();
    }

    /** A "label  [−] 37°C [+]" row for one of the two battery temperatures. */
    private TextView tempStepper(LinearLayout parent, String label, boolean hot) {
        LinearLayout r = new LinearLayout(this);
        r.setGravity(Gravity.CENTER_VERTICAL);
        r.setPadding(0, dp(6), 0, 0);
        r.addView(text(label, 15, MUTED, false), new LinearLayout.LayoutParams(0, -2, 1));
        Button minus = button("−"), plus = button("+");
        TextView v = text("–", 17, BRIGHT, true);
        v.setGravity(Gravity.CENTER);
        r.addView(minus, new LinearLayout.LayoutParams(dp(52), dp(44)));
        r.addView(v, new LinearLayout.LayoutParams(dp(64), -2));
        r.addView(plus, new LinearLayout.LayoutParams(dp(52), dp(44)));
        parent.addView(r);
        minus.setOnClickListener(x -> changeTemp(hot, -1));
        plus.setOnClickListener(x -> changeTemp(hot, +1));
        return v;
    }

    private void changeTemp(boolean hot, int delta) {
        int h = Miner.hotC(this), res = Miner.resumeC(this);
        if (hot) h += delta; else res += delta;
        if (hot && res > h - 2) res = h - 2;   // keep the gap when lowering the pause temperature
        String problem = Miner.saveTemps(this, h, res);
        if (problem != null) Toast.makeText(this, problem, Toast.LENGTH_SHORT).show();
        showMining();
    }

    private boolean settingSwitch;
    private AlertDialog riskDialog;

    /** The damage warning. Mining stays off on this phone until someone taps "I accept the risk". */
    private void askRisk(Runnable accepted) {
        if (riskDialog != null && riskDialog.isShowing()) return;
        riskDialog = new AlertDialog.Builder(this)
                .setTitle("Mining can damage your phone")
                .setMessage(RISK_TEXT + "\n\nTurn mining on anyway?")
                .setCancelable(false)
                .setNegativeButton("Cancel", (d, w) -> {
                    Miner.prefs(this).edit().putBoolean("mine", false).apply();
                    showMining();
                })
                .setPositiveButton("I accept the risk", (d, w) -> {
                    Miner.prefs(this).edit().putBoolean("mine_risk_ok", true).apply();
                    accepted.run();
                })
                .show();
    }

    /** Shown in the Mining panel and when mining is first switched on. */
    static final String RISK_TEXT = "Mining runs your phone's processor flat out for hours. It makes the phone hot, "
            + "wears out the battery faster and can permanently damage the battery and the phone. You use mining "
            + "entirely at your own risk. Dabn Coin (DBNC) and its developers are NOT liable for any damage to your "
            + "phone, its battery or anything else.";

    private void setThreads(int n) {
        n = Math.max(1, Math.min(n, phone.cores));
        Miner.prefs(this).edit().putInt("mine_threads", n).apply();
        showMining();
    }

    private void editMineAddress(boolean thenStart) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(20), dp(8), dp(20), 0);
        TextView how = new TextView(this);
        how.setText("Your DBNC address (dbnc1q…). In DBNC Wallet: Receive → Copy.");
        box.addView(how);
        EditText e = new EditText(this);
        e.setSingleLine(true);
        e.setTypeface(Typeface.MONOSPACE);
        e.setText(Miner.address(this));
        box.addView(e);
        // Paste fills the field without closing the dialog; Save checks the address first.
        AlertDialog real = new AlertDialog.Builder(this)
                .setTitle("Rewards address")
                .setView(box)
                .setNegativeButton("Cancel", null)
                .setNeutralButton("Paste", null)
                .setPositiveButton("Save", null)
                .create();
        real.setOnShowListener(x -> {
            real.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> {
                ClipboardManager cm = getSystemService(ClipboardManager.class);
                ClipData clip = cm.getPrimaryClip();
                if (clip != null && clip.getItemCount() > 0 && clip.getItemAt(0).getText() != null) {
                    e.setText(clip.getItemAt(0).getText().toString().trim());
                }
            });
            real.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                String a = e.getText().toString().trim();
                if (a.toLowerCase(java.util.Locale.ROOT).startsWith("dabncoin:")) a = a.substring(9);
                int q = a.indexOf('?');
                if (q > 0) a = a.substring(0, q);
                if (!a.startsWith("dbnc1") || a.length() < 42) {
                    Toast.makeText(this, "That doesn't look like a DBNC address (dbnc1q…).", Toast.LENGTH_LONG).show();
                    return;
                }
                Miner.prefs(this).edit().putString("mine_address", a).putBoolean("mine", thenStart || Miner.enabled(this)).apply();
                real.dismiss();
                showMining();
            });
        });
        real.show();
    }

    /** Settings part of the Mining panel. */
    private void showMining() {
        if (mineSwitch == null) return;
        settingSwitch = true;
        mineSwitch.setChecked(Miner.enabled(this));
        settingSwitch = false;
        chargeSwitch.setChecked(Miner.onlyCharging(this));
        int t = Miner.threads(this, phone);
        threadsView.setText(String.valueOf(t));
        threadNote.setText(t > phone.suggestedThreads
                ? "More threads than the suggestion usually makes the phone hotter without mining faster."
                : t < phone.suggestedThreads ? "Fewer threads than suggested: cooler and slower." : "");
        threadNote.setTextColor(t > phone.suggestedThreads ? BAD : MUTED);
        boolean fast = Miner.fast(this, phone);
        styleToggle(fastBtn, fast);
        styleToggle(lightBtn, !fast);
        fastBtn.setAlpha(phone.fastAllowed ? 1f : 0.4f);
        String a = Miner.address(this);
        mineAddr.setText(a.isEmpty() ? "not set" : a);
        hotView.setText(Miner.hotC(this) + "°C");
        resumeView.setText(Miner.resumeC(this) + "°C");
        heatNote.setText("Mining pauses by itself when the battery is warmer than " + Miner.hotC(this) + "°C and starts again "
                + "once it has cooled below " + Miner.resumeC(this) + "°C. It's solo mining: each block found pays 4.2 DBNC "
                + "to the address above.");
    }

    private void styleToggle(Button b, boolean on) {
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(12));
        bg.setColor(on ? GOLD : PANEL);
        bg.setStroke(dp(2), GOLD);
        b.setBackground(bg);
        b.setTextColor(on ? BG : GOLD);
    }

    /** Live part of the Mining panel. */
    private void showMiningStatus() {
        if (mineStatus == null) return;
        boolean on = Miner.enabled(this);
        mineStatus.setText(on ? Miner.status : "Off");
        mineStatus.setTextColor(!on ? MUTED : Miner.good ? GOOD : GOLD);
        mineSpeed.setText(on && Miner.rate > 0 ? speed(Miner.rate) : "–");
        double net = Miner.networkRate;
        mineNet.setText(net > 0 ? speed(net) : "–");
        if (on && Miner.rate > 0 && Miner.difficulty > 0) {
            // How long this phone alone would take on average; its share of everyone mining lately.
            String share = net > Miner.rate ? "  (about " + Math.round(100 * Miner.rate / net) + "% of the network)" : "";
            mineChance.setText(duration(Miner.difficulty / Miner.rate) + share);
        } else {
            mineChance.setText("–");
        }
        int found = Miner.blocksFound(this);
        mineFound.setText(found + (found == 1 ? " block · " : " blocks · ") + (Math.round(found * 4.2 * 10) / 10.0) + " DBNC");
        mineTemp.setText(Miner.batteryC > 0 ? String.format(java.util.Locale.US, "%.1f°C", Miner.batteryC) : "–");
        mineTemp.setTextColor(Miner.batteryC > Miner.hotC(this) ? BAD : Miner.batteryC >= Miner.hotC(this) - 2 ? GOLD : BRIGHT);
        String ev = Miner.lastEvent;
        mineEvent.setText(ev == null ? "" : ev);
        mineEvent.setTextColor(ev != null && ev.startsWith("Found") ? GOOD : GOLD);
    }

    static String speed(double hs) {
        if (hs >= 1e6) return String.format(java.util.Locale.US, "%.2f MH/s", hs / 1e6);
        if (hs >= 1e3) return String.format(java.util.Locale.US, "%.2f kH/s", hs / 1e3);
        return String.format(java.util.Locale.US, "%.0f H/s", hs);
    }

    private static String duration(double s) {
        if (s < 120) return Math.round(s) + " seconds";
        if (s < 7200) return Math.round(s / 60) + " minutes";
        if (s < 172800) return String.format(java.util.Locale.US, "%.1f hours", s / 3600);
        return Math.round(s / 86400) + " days";
    }

    private void updateBatteryButton() {
        PowerManager pm = getSystemService(PowerManager.class);
        boolean free = pm.isIgnoringBatteryOptimizations(getPackageName());
        battery.setVisibility(free ? View.GONE : View.VISIBLE);
    }

    // ---- status ---------------------------------------------------------------------------------

    private void poll() {
        JSONObject chain = null, net = null;
        String rpcError = null;
        try {
            chain = (JSONObject) Node.rpc(this, "getblockchaininfo", null);
            net = (JSONObject) Node.rpc(this, "getnetworkinfo", null);
        } catch (Exception e) {
            rpcError = e.getMessage();
        }
        lastRpcError = rpcError;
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
            // The node takes a few seconds to open its status interface; after a minute, say what's wrong.
            boolean slow = "running".equals(st) && System.currentTimeMillis() - NodeService.startedAt > 60_000;
            status.setText(!on ? "Stopped" : slow ? "Running (no status)" : "starting".equals(st) || "running".equals(st) ? "Starting…" : "Restarting…");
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
        boolean slow = "running".equals(st) && System.currentTimeMillis() - NodeService.startedAt > 60_000;
        if (chain == null && Node.wanted(this) && slow && lastRpcError != null) {
            note.setText("The node is running but its status can't be read: " + lastRpcError);
        } else {
            note.setText(chain == null && last != null && Node.wanted(this) ? last : "");
        }

        if (ip != null) {
            int p = Node.port(this);
            wifi.setText("This phone on Wi-Fi: " + ip + "  (port " + p + ")");
            addnodeLine = "addnode=" + ip + ":" + p;
            addnode.setText(addnodeLine);
        } else {
            wifi.setText("Not on Wi-Fi. Connect the phone to the same Wi-Fi as your PC.");
            addnodeLine = null;
            addnode.setText("–");
        }
        log.setText(tail.isEmpty() ? "(no log yet)" : TextUtils.join("\n", tail));
        showMiningStatus();
    }

    private static String ago(long s) {
        if (s < 0) s = 0;
        if (s < 120) return s + " seconds ago";
        if (s < 7200) return (s / 60) + " minutes ago";
        if (s < 172800) return (s / 3600) + " hours ago";
        return (s / 86400) + " days ago";
    }
}
