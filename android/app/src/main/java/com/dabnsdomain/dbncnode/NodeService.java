package com.dabnsdomain.dbncnode;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;

import org.json.JSONObject;

import java.io.File;
import java.io.InputStream;

/**
 * Keeps the node program running in the background, with a notification, a wake lock and a
 * Wi-Fi lock so the PCs on the same network can always reach it. Restarts it if it stops.
 */
public class NodeService extends Service {
    static final String ACTION_STOP = "com.dabnsdomain.dbncnode.STOP";
    static final String ACTION_RESTART = "com.dabnsdomain.dbncnode.RESTART";
    private static final String CHANNEL = "node";
    private static final int NOTE_ID = 1;

    /** What the screen shows: "stopped", "starting", "running" or "restarting". */
    static volatile String state = "stopped";
    static volatile String lastExit = null;
    /** When the current node process started (ms), for the screen's status. */
    static volatile long startedAt = 0;

    private volatile Process process;
    private volatile boolean stopping;
    private Thread runner;
    private PowerManager.WakeLock wakeLock;
    private WifiManager.WifiLock wifiLock;
    private Miner miner;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            new Thread(NodeService.this::updateNotification).start();
            handler.postDelayed(this, 30_000);
        }
    };

    static void start(Context ctx) {
        Intent i = new Intent(ctx, NodeService.class);
        if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i); else ctx.startService(i);
    }

    static void stop(Context ctx) {
        Intent i = new Intent(ctx, NodeService.class).setAction(ACTION_STOP);
        ctx.startService(i);
    }

    /** Stops the node cleanly and starts it again, so new settings take effect. */
    static void restart(Context ctx) {
        Intent i = new Intent(ctx, NodeService.class).setAction(ACTION_RESTART);
        if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i); else ctx.startService(i);
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onCreate() {
        super.onCreate();
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL, "DBNC node", NotificationManager.IMPORTANCE_LOW));
        Notification n = note("Starting the Dabn Coin node…");
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTE_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTE_ID, n);
        }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            new Thread(() -> {
                shutdownNode();
                handler.post(() -> {
                    stopForeground(STOP_FOREGROUND_REMOVE);
                    stopSelf();
                });
            }).start();
            return START_NOT_STICKY;
        }
        if (intent != null && ACTION_RESTART.equals(intent.getAction())) {
            new Thread(() -> {
                Thread old = runner;
                shutdownNode();
                if (old != null) {
                    try { old.join(10_000); } catch (InterruptedException ignored) { }
                }
                handler.post(this::startNode);
            }).start();
            return START_STICKY;
        }
        startNode();
        return START_STICKY;
    }

    private synchronized void startNode() {
        if (runner != null && runner.isAlive()) return;
        stopping = false;
        PowerManager pm = getSystemService(PowerManager.class);
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "dbncnode:node");
        wakeLock.acquire();
        WifiManager wm = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
        int mode = Build.VERSION.SDK_INT >= 29 ? WifiManager.WIFI_MODE_FULL_LOW_LATENCY : WifiManager.WIFI_MODE_FULL_HIGH_PERF;
        wifiLock = wm.createWifiLock(mode, "dbncnode:wifi");
        wifiLock.acquire();
        runner = new Thread(this::runLoop, "dbnc-node");
        runner.start();
        // Optional phone mining (off unless turned on in the app); it waits for the node itself.
        if (BuildConfig.MINING) {
            if (miner == null) miner = new Miner(this);
            miner.start();
        }
        handler.removeCallbacks(refresh);
        handler.postDelayed(refresh, 10_000);
    }

    /** Runs the node, and starts it again (after a pause) if it ever stops by itself. */
    private void runLoop() {
        long pause = 5_000;
        while (!stopping) {
            long started = System.currentTimeMillis();
            state = "starting";
            try {
                Node.writeConfIfMissing(this);
                File dir = Node.dataDir(this);
                ProcessBuilder pb = new ProcessBuilder(Node.command(this));
                pb.directory(dir);
                pb.redirectErrorStream(true);
                process = pb.start();
                state = "running";
                startedAt = System.currentTimeMillis();
                lastExit = null;
                drain(process.getInputStream());
                int code = process.waitFor();
                lastExit = "The node stopped (exit code " + code + ").";
            } catch (Exception e) {
                lastExit = "Could not run the node: " + e.getMessage();
            }
            process = null;
            if (stopping) break;
            state = "restarting";
            // Back off if it keeps stopping quickly, up to 5 minutes.
            pause = System.currentTimeMillis() - started > 600_000 ? 5_000 : Math.min(pause * 2, 300_000);
            try { Thread.sleep(pause); } catch (InterruptedException ignored) { }
        }
        state = "stopped";
    }

    private static void drain(InputStream in) {
        Thread t = new Thread(() -> {
            byte[] buf = new byte[4096];
            try { while (in.read(buf) > 0) { /* output also goes to debug.log */ } } catch (Exception ignored) { }
        }, "dbnc-node-output");
        t.setDaemon(true);
        t.start();
    }

    /** Asks the node to shut down cleanly, and ends it after 30 seconds if it hasn't. */
    private void shutdownNode() {
        stopping = true;
        handler.removeCallbacks(refresh);
        if (miner != null) miner.stop();
        Process p = process;
        if (p != null) {
            try { Node.rpc(this, "stop", null); } catch (Exception ignored) { p.destroy(); }
            long deadline = System.currentTimeMillis() + 30_000;
            while (p.isAlive() && System.currentTimeMillis() < deadline) {
                try { Thread.sleep(250); } catch (InterruptedException ignored) { }
            }
            if (p.isAlive()) p.destroyForcibly();
        }
        if (runner != null) runner.interrupt();
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        if (wifiLock != null && wifiLock.isHeld()) wifiLock.release();
        state = "stopped";
    }

    private void updateNotification() {
        String text;
        try {
            JSONObject chain = (JSONObject) Node.rpc(this, "getblockchaininfo", null);
            JSONObject net = (JSONObject) Node.rpc(this, "getnetworkinfo", null);
            text = "Block " + chain.getLong("blocks") + " · " + net.getInt("connections") + " peers";
            if (Miner.enabled(this)) text += Miner.good ? " · mining " + MainActivity.speed(Miner.rate) : " · mining paused";
        } catch (Exception e) {
            text = "running".equals(state) ? "Node starting up…" : "Node " + state;
        }
        getSystemService(NotificationManager.class).notify(NOTE_ID, note(text));
    }

    private Notification note(String text) {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.ic_stat_dbnc)
                .setContentTitle("Dabn Coin node")
                .setContentText(text)
                .setContentIntent(open)
                .setOngoing(true)
                .setColor(0xffffcf3f)
                .build();
    }

    @Override public void onDestroy() {
        if (!stopping) shutdownNode();
        super.onDestroy();
    }
}
