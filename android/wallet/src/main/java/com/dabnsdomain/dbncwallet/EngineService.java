package com.dabnsdomain.dbncwallet;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;

import org.json.JSONObject;

import java.io.File;
import java.io.InputStream;

/**
 * Runs the wallet's node while the wallet is open, and for a few minutes after it is closed so
 * a payment that was just sent reaches the network. Then it shuts the node down to save battery.
 */
public class EngineService extends Service {
    static final String ACTION_HOLD = "com.dabnsdomain.dbncwallet.HOLD";
    static final String ACTION_RELEASE = "com.dabnsdomain.dbncwallet.RELEASE";
    private static final String CHANNEL = "wallet";
    private static final int NOTE_ID = 1;
    /** How long the node keeps running after the wallet is closed. */
    private static final long LINGER_MS = 3 * 60_000;

    static volatile String state = "stopped";
    static volatile String lastExit = null;
    static volatile long startedAt = 0;

    private volatile Process process;
    private volatile boolean stopping;
    private Thread runner;
    private PowerManager.WakeLock wakeLock;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable shutdown = () -> new Thread(() -> {
        shutdownNode();
        handler.post(() -> {
            if (!stopping) return; // the wallet was opened again meanwhile
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
        });
    }).start();
    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            new Thread(EngineService.this::updateNotification).start();
            handler.postDelayed(this, 20_000);
        }
    };

    /** The wallet is on screen: keep the node running. */
    static void hold(Context ctx) {
        Intent i = new Intent(ctx, EngineService.class).setAction(ACTION_HOLD);
        if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i); else ctx.startService(i);
    }

    /** The wallet left the screen: stop the node after a few minutes. */
    static void release(Context ctx) {
        if ("stopped".equals(state)) return;
        try {
            ctx.startService(new Intent(ctx, EngineService.class).setAction(ACTION_RELEASE));
        } catch (Exception ignored) {
            // Not allowed to start services from the background on some phones; the node then
            // keeps running until Android ends it.
        }
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onCreate() {
        super.onCreate();
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL, "DBNC wallet", NotificationManager.IMPORTANCE_LOW));
        Notification n = note("Starting…");
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTE_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTE_ID, n);
        }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? ACTION_HOLD : intent.getAction();
        if (ACTION_RELEASE.equals(action)) {
            handler.removeCallbacks(shutdown);
            handler.postDelayed(shutdown, LINGER_MS);
            return START_NOT_STICKY;
        }
        handler.removeCallbacks(shutdown);
        if (stopping && runner != null && runner.isAlive()) {
            // Still shutting down from the last time: start again once it has stopped.
            Thread old = runner;
            new Thread(() -> {
                try { old.join(40_000); } catch (InterruptedException ignored) { }
                handler.post(this::startNode);
            }).start();
        } else {
            startNode();
        }
        return START_NOT_STICKY;
    }

    private synchronized void startNode() {
        if (runner != null && runner.isAlive()) return;
        stopping = false;
        PowerManager pm = getSystemService(PowerManager.class);
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "dbncwallet:node");
        wakeLock.acquire(60 * 60_000L);
        runner = new Thread(this::runLoop, "dbnc-wallet-node");
        runner.start();
        handler.removeCallbacks(refresh);
        handler.postDelayed(refresh, 8_000);
    }

    private void runLoop() {
        long pause = 3_000;
        while (!stopping) {
            long started = System.currentTimeMillis();
            state = "starting";
            try {
                Engine.writeConfIfMissing(this);
                File dir = Engine.dataDir(this);
                ProcessBuilder pb = new ProcessBuilder(Engine.command(this));
                pb.directory(dir);
                pb.redirectErrorStream(true);
                process = pb.start();
                state = "running";
                startedAt = System.currentTimeMillis();
                lastExit = null;
                drain(process.getInputStream());
                int code = process.waitFor();
                lastExit = "The wallet's node stopped (exit code " + code + ").";
            } catch (Exception e) {
                lastExit = "Could not run the wallet's node: " + e.getMessage();
            }
            process = null;
            if (stopping) break;
            state = "restarting";
            pause = System.currentTimeMillis() - started > 300_000 ? 3_000 : Math.min(pause * 2, 120_000);
            try { Thread.sleep(pause); } catch (InterruptedException ignored) { }
        }
        state = "stopped";
    }

    private static void drain(InputStream in) {
        Thread t = new Thread(() -> {
            byte[] buf = new byte[4096];
            try { while (in.read(buf) > 0) { /* also in debug.log */ } } catch (Exception ignored) { }
        }, "dbnc-wallet-output");
        t.setDaemon(true);
        t.start();
    }

    private void shutdownNode() {
        stopping = true;
        handler.removeCallbacks(refresh);
        Process p = process;
        if (p != null) {
            try { Engine.rpc(this, "stop", null); } catch (Exception ignored) { p.destroy(); }
            long deadline = System.currentTimeMillis() + 30_000;
            while (p.isAlive() && System.currentTimeMillis() < deadline) {
                try { Thread.sleep(250); } catch (InterruptedException ignored) { }
            }
            if (p.isAlive()) p.destroyForcibly();
        }
        if (runner != null) runner.interrupt();
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        state = "stopped";
    }

    private void updateNotification() {
        String text;
        try {
            JSONObject chain = (JSONObject) Engine.rpc(this, "getblockchaininfo", null);
            int peers = (Integer) Engine.rpc(this, "getconnectioncount", null);
            long b = chain.getLong("blocks"), h = chain.getLong("headers");
            text = (h > b ? "Catching up: block " + b + " of " + h : "Up to date at block " + b) + " · " + peers + " peers";
        } catch (Exception e) {
            text = "Starting…";
        }
        getSystemService(NotificationManager.class).notify(NOTE_ID, note(text));
    }

    private Notification note(String text) {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.ic_stat_dbnc)
                .setContentTitle("DBNC Wallet is connected")
                .setContentText(text)
                .setContentIntent(open)
                .setOngoing(true)
                .setColor(0xffffcf3f)
                .build();
    }

    @Override public void onDestroy() {
        handler.removeCallbacks(shutdown);
        if (!stopping) shutdownNode();
        super.onDestroy();
    }
}
