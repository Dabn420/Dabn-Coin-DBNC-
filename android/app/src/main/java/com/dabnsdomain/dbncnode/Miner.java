package com.dabnsdomain.dbncnode;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.os.BatteryManager;
import android.os.Build;
import android.os.PowerManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * "Mine DBNC on this phone": solo mining against the phone's own node. Runs inside NodeService.
 *
 * Every second it checks the settings and the phone's state; when mining is on it keeps a
 * dbncminer process (libdbncminer.so) fed with work from getblocktemplate, and submits a block
 * when the miner finds one. It pauses when the phone is too warm, or unplugged if the user chose
 * to mine only while charging.
 */
final class Miner {
    /** Default battery temperatures (°C): pause mining above the first, start again below the second. */
    static final int DEFAULT_HOT_C = 37, DEFAULT_RESUME_C = 31;
    private static final long REFRESH_MS = 30_000;

    // What the screen and the notification show.
    static volatile String status = "Off";
    static volatile boolean good = false;
    static volatile double rate = 0;           // H/s
    static volatile double networkRate = 0;    // H/s
    static volatile double difficulty = 0;     // expected hashes per block
    static volatile double batteryC = 0;
    static volatile String lastEvent = null;

    private final Context ctx;
    private Thread loop;
    private volatile boolean running;
    private Process process;
    private Writer toMiner;
    private String procSettings;              // "threads/mode" the process was started with
    private boolean tooHot;
    private String currentKey;
    private volatile String tip;
    private long lastNetCheck;
    private long lastTemplate;
    private int jobCounter;
    private byte[] extraBase = new byte[4];
    private String spkFor, spkHex;
    private final Map<String, BlockMaker.Work> jobs = new LinkedHashMap<String, BlockMaker.Work>() {
        @Override protected boolean removeEldestEntry(Map.Entry<String, BlockMaker.Work> e) { return size() > 8; }
    };

    Miner(Context ctx) {
        this.ctx = ctx;
        new SecureRandom().nextBytes(extraBase);
    }

    // ---- settings ---------------------------------------------------------------------------------

    static SharedPreferences prefs(Context ctx) {
        return Node.prefs(ctx);
    }

    /** Mining runs only when it is switched on AND the damage warning was accepted on this phone. */
    static boolean enabled(Context ctx) { return BuildConfig.MINING && prefs(ctx).getBoolean("mine", false) && riskAccepted(ctx); }

    static boolean riskAccepted(Context ctx) { return prefs(ctx).getBoolean("mine_risk_ok", false); }

    static String address(Context ctx) { return prefs(ctx).getString("mine_address", ""); }

    static int threads(Context ctx, PhoneProfile p) { return prefs(ctx).getInt("mine_threads", p.suggestedThreads); }

    static boolean fast(Context ctx, PhoneProfile p) {
        return p.fastAllowed && prefs(ctx).getBoolean("mine_fast", p.suggestFast);
    }

    static boolean onlyCharging(Context ctx) { return prefs(ctx).getBoolean("mine_charging", true); }

    static int blocksFound(Context ctx) { return prefs(ctx).getInt("mine_blocks", 0); }

    /** Mining pauses when the battery is warmer than this (°C). */
    static int hotC(Context ctx) { return prefs(ctx).getInt("mine_hot_c", DEFAULT_HOT_C); }

    /** ...and starts again once it has cooled below this (°C). */
    static int resumeC(Context ctx) { return Math.min(prefs(ctx).getInt("mine_resume_c", DEFAULT_RESUME_C), hotC(ctx) - 2); }

    /** Checks and saves the two temperatures. Returns null when saved, or what is wrong. */
    static String saveTemps(Context ctx, int hot, int resume) {
        if (hot < 30 || hot > 50) return "Pick a pause temperature between 30 and 50°C.";
        if (resume < 20 || resume > hot - 2) return "Resume at least 2°C below the pause temperature.";
        prefs(ctx).edit().putInt("mine_hot_c", hot).putInt("mine_resume_c", resume).apply();
        return null;
    }

    static String recentBlocks(Context ctx) { return prefs(ctx).getString("mine_recent", ""); }

    // ---- run --------------------------------------------------------------------------------------

    synchronized void start() {
        if (running) return;
        running = true;
        loop = new Thread(this::run, "dbnc-miner-control");
        loop.start();
    }

    synchronized void stop() {
        running = false;
        if (loop != null) loop.interrupt();
        stopProcess();
        status = "Off";
        good = false;
        rate = 0;
    }

    private void run() {
        PhoneProfile phone = PhoneProfile.detect(ctx);
        while (running) {
            try {
                step(phone);
            } catch (Exception e) {
                // Usually the node restarting: hold the miner until it answers again.
                try { if (process != null && process.isAlive()) send("PAUSE"); } catch (Exception ignored) { }
                tip = null;
                status = "Waiting for the node (" + e.getMessage() + ")";
                good = false;
                rate = 0;
            }
            try { Thread.sleep(1000); } catch (InterruptedException e) { break; }
        }
        stopProcess();
    }

    private void step(PhoneProfile phone) throws Exception {
        if (!enabled(ctx)) {
            stopProcess();
            status = "Off";
            good = false;
            rate = 0;
            return;
        }
        String address = address(ctx);
        if (address.isEmpty()) {
            pause("Set a rewards address to start");
            return;
        }
        // Battery and heat.
        Intent battery = ctx.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        boolean plugged = battery != null && battery.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0;
        batteryC = battery == null ? 0 : battery.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10.0;
        if (batteryC > hotC(ctx)) tooHot = true;
        else if (batteryC < resumeC(ctx)) tooHot = false;
        boolean thermalSevere = false;
        if (Build.VERSION.SDK_INT >= 29) {
            PowerManager pm = ctx.getSystemService(PowerManager.class);
            thermalSevere = pm.getCurrentThermalStatus() >= PowerManager.THERMAL_STATUS_SEVERE;
        }
        if (onlyCharging(ctx) && !plugged) {
            pause("Paused: plug the phone in (mining only while charging)");
            return;
        }
        if (tooHot || thermalSevere) {
            pause(String.format(java.util.Locale.US, "Paused: %.1f°C, starting again below %d°C", batteryC, resumeC(ctx)));
            return;
        }

        // The node must be up to date and connected.
        JSONObject chain = (JSONObject) Node.rpc(ctx, "getblockchaininfo", null);
        int peers = (Integer) Node.rpc(ctx, "getconnectioncount", null);
        if (chain.optBoolean("initialblockdownload") || chain.optLong("headers") > chain.optLong("blocks")) {
            pause("Waiting for the node to catch up (block " + chain.optLong("blocks") + ")");
            return;
        }
        if (peers == 0) {
            pause("Waiting for the node to connect to the network");
            return;
        }

        // Where the rewards go.
        if (!address.equals(spkFor)) {
            JSONObject v = (JSONObject) Node.rpc(ctx, "validateaddress", new JSONArray().put(address));
            if (!v.optBoolean("isvalid")) {
                pause("The rewards address isn't a valid DBNC address");
                return;
            }
            spkHex = v.getString("scriptPubKey");
            spkFor = address;
            tip = null; // new work for the new address
        }

        // The miner process, with the current settings.
        String settings = threads(ctx, phone) + "/" + (fast(ctx, phone) ? "fast" : "light");
        if (process == null || !process.isAlive() || !settings.equals(procSettings)) {
            stopProcess();
            startProcess(phone);
            tip = null;
        }

        // New work when the chain moves, and every 30 seconds for new transactions.
        String best = (String) Node.rpc(ctx, "getbestblockhash", null);
        if (!best.equals(tip) || System.currentTimeMillis() - lastTemplate > REFRESH_MS) {
            newWork();
            tip = best;
        }
        if (System.currentTimeMillis() - lastNetCheck > REFRESH_MS) {
            lastNetCheck = System.currentTimeMillis();
            try {
                // Estimated from the last 20 blocks, so it follows who is mining right now.
                Object r = Node.rpc(ctx, "getnetworkhashps", new JSONArray().put(20));
                networkRate = r instanceof Number ? ((Number) r).doubleValue() : 0;
            } catch (Exception ignored) { }
        }
    }

    private void pause(String why) throws Exception {
        if (process != null && process.isAlive() && toMiner != null) {
            send("PAUSE");
        }
        // Light pauses keep the process (and its 2 GB dataset) ready; long ones free the memory.
        if (!why.startsWith("Waiting") || !enabled(ctx)) stopProcess();
        tip = null; // fresh work as soon as mining resumes
        status = why;
        good = false;
        rate = 0;
    }

    private void startProcess(PhoneProfile phone) throws Exception {
        boolean useFast = fast(ctx, phone);
        int n = Math.max(1, Math.min(threads(ctx, phone), phone.cores));
        List<String> cmd = new ArrayList<>();
        cmd.add(ctx.getApplicationInfo().nativeLibraryDir + "/libdbncminer.so");
        cmd.add("--threads");
        cmd.add(String.valueOf(n));
        cmd.add("--mode");
        cmd.add(useFast ? "fast" : "light");
        cmd.add("--init-threads");
        cmd.add(String.valueOf(phone.cores));
        ProcessBuilder pb = new ProcessBuilder(cmd);
        pb.directory(new File(ctx.getFilesDir().getAbsolutePath()));
        pb.redirectErrorStream(true);
        process = pb.start();
        procSettings = n + "/" + (useFast ? "fast" : "light");
        toMiner = new OutputStreamWriter(process.getOutputStream(), StandardCharsets.UTF_8);
        currentKey = null;
        status = useFast ? "Preparing fast mode (building the 2 GB dataset, about a minute)…" : "Starting…";
        good = false;
        final Process p = process;
        Thread reader = new Thread(() -> readMiner(p), "dbnc-miner-output");
        reader.setDaemon(true);
        reader.start();
    }

    private synchronized void stopProcess() {
        Process p = process;
        process = null;
        procSettings = null;
        currentKey = null;
        if (p == null) return;
        try {
            toMiner.write("QUIT\n");
            toMiner.flush();
        } catch (Exception ignored) { }
        try { p.getOutputStream().close(); } catch (Exception ignored) { }
        long end = System.currentTimeMillis() + 3000;
        while (p.isAlive() && System.currentTimeMillis() < end) {
            try { Thread.sleep(50); } catch (InterruptedException e) { break; }
        }
        if (p.isAlive()) p.destroyForcibly();
        rate = 0;
    }

    private synchronized void send(String line) throws Exception {
        toMiner.write(line + "\n");
        toMiner.flush();
    }

    private void newWork() throws Exception {
        JSONObject gbt = (JSONObject) Node.rpc(ctx, "getblocktemplate",
                new JSONArray().put(new JSONObject().put("rules", new JSONArray().put("segwit"))));
        int n = ++jobCounter;
        byte[] extra = {extraBase[0], extraBase[1], extraBase[2], extraBase[3],
                (byte) n, (byte) (n >> 8), (byte) (n >> 16), (byte) (n >> 24)};
        BlockMaker.Work w = BlockMaker.make(gbt, BlockMaker.unhex(spkHex), extra, System.currentTimeMillis() / 1000);
        String id = "j" + n;
        synchronized (jobs) {
            jobs.put(id, w);
        }
        String key = BlockMaker.hex(w.key);
        if (!key.equals(currentKey)) {
            send("KEY " + key);
            currentKey = key;
        }
        send("JOB " + id + " " + BlockMaker.hex(w.blob) + " " + w.targetHex);
        difficulty = w.difficulty();
        lastTemplate = System.currentTimeMillis();
    }

    private void readMiner(Process p) {
        try (BufferedReader r = new BufferedReader(new InputStreamReader(p.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = r.readLine()) != null) {
                if (line.startsWith("READY")) {
                    status = "Mining";
                    good = true;
                } else if (line.startsWith("RATE ")) {
                    if (process != p) continue;
                    try { rate = Double.parseDouble(line.substring(5)); } catch (NumberFormatException ignored) { }
                    if (rate > 0) { status = "Mining"; good = true; }
                } else if (line.startsWith("FOUND ")) {
                    String[] f = line.split(" ");
                    BlockMaker.Work w;
                    synchronized (jobs) {
                        w = jobs.get(f[1]);
                    }
                    if (w != null) submit(w, Long.parseLong(f[2]));
                } else if (line.startsWith("ERR")) {
                    String msg = line.substring(3).trim();
                    lastEvent = "Miner: " + msg;
                    if (msg.contains("fast mode")) {
                        // Not enough memory for the dataset: switch this phone to light mode.
                        prefs(ctx).edit().putBoolean("mine_fast", false).apply();
                        lastEvent = "Not enough free memory for fast mode, so mining switched to light mode.";
                    }
                }
            }
        } catch (Exception ignored) {
        }
        if (process == p) {
            status = "The miner stopped; starting it again…";
            good = false;
            rate = 0;
        }
    }

    private void submit(BlockMaker.Work w, long nonce) {
        String hash = w.blockHash(nonce);
        try {
            Object result = Node.rpc(ctx, "submitblock", new JSONArray().put(w.blockHex(nonce)));
            String r = result == null || JSONObject.NULL.equals(result) ? null : String.valueOf(result);
            if ("inconclusive".equals(r)) {
                lastEvent = "Block " + w.height + " came second, so it pays nothing.";
            } else if (r == null || "duplicate".equals(r)) {
                SharedPreferences p = prefs(ctx);
                String line = w.height + " " + (System.currentTimeMillis() / 1000) + " " + w.reward + " " + hash;
                String recent = p.getString("mine_recent", "");
                recent = (line + "\n" + recent).trim();
                String[] lines = recent.split("\n");
                if (lines.length > 20) recent = String.join("\n", java.util.Arrays.copyOf(lines, 20));
                p.edit().putInt("mine_blocks", p.getInt("mine_blocks", 0) + 1).putString("mine_recent", recent).apply();
                lastEvent = "Found block " + w.height + "! +" + (w.reward / 100_000_000.0) + " DBNC";
            } else {
                lastEvent = "Block " + w.height + " was not accepted: " + r;
            }
        } catch (Exception e) {
            lastEvent = "Could not submit block " + w.height + ": " + e.getMessage();
        }
        tip = null; // fresh work right away
    }
}
