package com.dabnsdomain.dbncwallet;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.GridLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.text.DateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.function.Consumer;

/** DBNC Wallet: every screen of the app, built in code in the Dabns Domain look. */
public class MainActivity extends Activity {
    /** Network fee rate for sends, in DBNC's smallest units per virtual byte (about 0.0000028 DBNC a payment). */
    private static final int FEE_RATE = 2;
    private static final int SCAN_REQUEST = 11;
    private static final long RELOCK_MS = 60_000;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private String[] wordlist;
    private boolean unlocked;
    private long leftAt;
    private String screen = "";
    private volatile boolean polling;
    private boolean scanning;
    private TextView availView;

    // Home screen views
    private TextView balanceView, pendingView, syncView, hintView;
    private LinearLayout historyList;
    private String lastHistory = "";
    private long noPeersSince;
    private long trustedSats = -1;

    // Settings screen views
    private TextView setNode, setBlocks, setPeers;

    // Where a scanned QR code goes
    private Consumer<String> scanTarget;

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (("home".equals(screen) || "settings".equals(screen) || "send".equals(screen)) && !polling) {
                polling = true;
                new Thread(() -> {
                    try { poll(); } finally { polling = false; }
                }).start();
            }
            handler.postDelayed(this, 4000);
        }
    };

    // ---- lifecycle ------------------------------------------------------------------------------

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        wordlist = loadWordlist();
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        applyExtras(getIntent());
        route();
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        applyExtras(intent);
    }

    /** Extra nodes can be set from a PC over USB: am start ... --es nodes "10.0.0.44:24200 10.0.0.3:24201" */
    private void applyExtras(Intent intent) {
        if (intent == null || intent.getStringExtra("nodes") == null) return;
        String err = Engine.saveExtraNodes(this, intent.getStringExtra("nodes"));
        intent.removeExtra("nodes");
        toast(err != null ? err : "Extra nodes saved: " + Engine.extraNodes(this));
        if (err == null) new Thread(() -> {
            for (String n : Engine.extraNodes(this).split(" ")) {
                if (n.isEmpty()) continue;
                try { Engine.rpc(this, "addnode", new JSONArray().put(n).put("add")); } catch (Exception ignored) { }
            }
        }).start();
    }

    @Override protected void onStart() {
        super.onStart();
        EngineService.hold(this);
        if (Vault.hasWallet(this) && unlocked && !scanning && leftAt > 0 && System.currentTimeMillis() - leftAt > RELOCK_MS) {
            unlocked = false;
            route();
        }
        handler.removeCallbacks(tick);
        handler.post(tick);
    }

    @Override protected void onStop() {
        leftAt = System.currentTimeMillis();
        handler.removeCallbacks(tick);
        EngineService.release(this);
        super.onStop();
    }

    @Override public void onBackPressed() {
        switch (screen) {
            case "receive": case "send": case "contacts": case "settings": case "sent":
                showHome();
                break;
            case "phrase-view": case "pin-change":
                showSettings();
                break;
            case "creating": case "sending":
                break; // wait for it to finish
            case "phrase-new": case "quiz": case "restore": case "pin-new":
                showWelcome();
                break;
            default:
                super.onBackPressed();
        }
    }

    private void route() {
        if (!Vault.hasWallet(this)) showWelcome();
        else if (!unlocked) showLock();
        else showHome();
    }

    private String[] loadWordlist() {
        List<String> words = new ArrayList<>();
        try (BufferedReader r = new BufferedReader(new InputStreamReader(getAssets().open("bip39-english.txt"), StandardCharsets.UTF_8))) {
            String line;
            while ((line = r.readLine()) != null) if (!line.trim().isEmpty()) words.add(line.trim());
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
        return words.toArray(new String[0]);
    }

    // ---- page frame ---------------------------------------------------------------------------

    private int dp(float v) { return Ui.dp(this, v); }

    private TextView text(String s, float sp, int color, boolean bold) { return Ui.text(this, s, sp, color, bold); }

    private LinearLayout panel(LinearLayout parent, String title) { return Ui.panel(this, parent, title); }

    private Button button(String label, boolean primary) { return Ui.button(this, label, primary); }

    /** A new scrolling page with the DBNC Wallet header. */
    private LinearLayout page(String name, String subtitle) {
        screen = name;
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Ui.BG);
        scroll.setFillViewport(true);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(18), dp(22), dp(18), dp(28));
        scroll.addView(root);
        Ui.fitSystemBars(scroll);

        LinearLayout top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.mipmap.ic_launcher);
        top.addView(logo, new LinearLayout.LayoutParams(dp(56), dp(56)));
        LinearLayout brand = new LinearLayout(this);
        brand.setOrientation(LinearLayout.VERTICAL);
        brand.setPadding(dp(14), 0, 0, 0);
        TextView h1 = text("DBNC WALLET", 28, Ui.GOLD, true);
        h1.setLetterSpacing(0.06f);
        brand.addView(h1);
        brand.addView(text(subtitle, 14, Ui.TEXT, false));
        top.addView(brand);
        root.addView(top);
        setContentView(scroll);
        return root;
    }

    private void spaced(LinearLayout parent, View v, int topDp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(topDp);
        parent.addView(v, lp);
    }

    private LinearLayout buttonRow(LinearLayout parent, Button... buttons) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < buttons.length; i++) {
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1);
            if (i > 0) lp.leftMargin = dp(10);
            row.addView(buttons[i], lp);
        }
        spaced(parent, row, 12);
        return row;
    }

    private void toast(String s) {
        Toast.makeText(this, s, Toast.LENGTH_LONG).show();
    }

    private void copy(String label, String value) {
        getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText(label, value));
        Toast.makeText(this, "Copied", Toast.LENGTH_SHORT).show();
    }

    private void openExplorer(String path) {
        startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(Engine.EXPLORER + path)));
    }

    private static String shortAddr(String a) {
        return a == null ? "" : a.length() > 22 ? a.substring(0, 12) + "…" + a.substring(a.length() - 8) : a;
    }

    // ---- setup: welcome, phrase, quiz, restore ------------------------------------------------

    private void showWelcome() {
        LinearLayout root = page("welcome", "Dabn Coin · Dabns Domain");
        LinearLayout p = panel(root, "Welcome");
        p.addView(text("Hold, send and receive Dabn Coin (DBNC).\n\n"
                + "Your coins stay on this phone. The wallet runs its own small DBNC node and talks straight "
                + "to the network, with no account and no middleman.", 15, Ui.TEXT, false));
        Button create = button("Create a new wallet", true);
        spaced(root, create, 22);
        create.setOnClickListener(v -> showPhrase(Seed.generate(wordlist), true));
        Button restore = button("Restore with my 12 words", false);
        spaced(root, restore, 12);
        restore.setOnClickListener(v -> showRestore());
    }

    private void showPhrase(List<String> words, boolean setup) {
        LinearLayout root = page(setup ? "phrase-new" : "phrase-view", "Your recovery phrase");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE); // no screenshots of the words
        LinearLayout p = panel(root, "Write these 12 words on paper");
        p.addView(text("In this order. They are the only way to get your coins back if this phone is lost, "
                + "broken or reset. Anyone who has them can take your coins: never type them into a website, "
                + "never send them to anyone, and don't keep a photo of them.", 14, Ui.TEXT, false));
        GridLayout grid = new GridLayout(this);
        grid.setColumnCount(2);
        grid.setPadding(0, dp(12), 0, dp(4));
        for (int i = 0; i < words.size(); i++) {
            // Column-major so the numbers read down each column: 1–6 left, 7–12 right.
            int row = i % ((words.size() + 1) / 2), col = i / ((words.size() + 1) / 2);
            TextView w = text((i + 1) + ".  " + words.get(i), 18, Ui.BRIGHT, true);
            w.setPadding(dp(4), dp(6), dp(4), dp(6));
            GridLayout.LayoutParams lp = new GridLayout.LayoutParams(GridLayout.spec(row), GridLayout.spec(col, 1f));
            lp.width = 0;
            grid.addView(w, lp);
        }
        p.addView(grid);
        if (setup) {
            Button done = button("I wrote them down", true);
            spaced(root, done, 18);
            done.setOnClickListener(v -> showQuiz(words));
        } else {
            Button done = button("Done", true);
            spaced(root, done, 18);
            done.setOnClickListener(v -> showSettings());
        }
    }

    private void showQuiz(List<String> words) {
        LinearLayout root = page("quiz", "Check your paper");
        LinearLayout p = panel(root, "Which words are these?");
        p.addView(text("Type these words from your paper, to make sure it's right.", 14, Ui.TEXT, false));
        List<Integer> pick = new ArrayList<>();
        for (int i = 0; i < words.size(); i++) pick.add(i);
        Collections.shuffle(pick, new Random());
        List<Integer> asks = new ArrayList<>(pick.subList(0, 3));
        Collections.sort(asks);
        List<EditText> fields = new ArrayList<>();
        for (int i : asks) {
            TextView l = text("Word #" + (i + 1), 15, Ui.MUTED, false);
            l.setPadding(0, dp(10), 0, dp(4));
            p.addView(l);
            EditText e = Ui.field(this, "word " + (i + 1), InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
            p.addView(e);
            fields.add(e);
        }
        Button check = button("Check", true);
        spaced(root, check, 18);
        check.setOnClickListener(v -> {
            for (int k = 0; k < asks.size(); k++) {
                if (!fields.get(k).getText().toString().trim().equalsIgnoreCase(words.get(asks.get(k)))) {
                    toast("Word #" + (asks.get(k) + 1) + " isn't right. Look at your paper again.");
                    return;
                }
            }
            showNewPin(words, false);
        });
        Button back = button("Show the words again", false);
        spaced(root, back, 12);
        back.setOnClickListener(v -> showPhrase(words, true));
    }

    private void showRestore() {
        LinearLayout root = page("restore", "Restore a wallet");
        LinearLayout p = panel(root, "Enter your 12 words");
        p.addView(text("Type the words from your paper, in order, with spaces between them.", 14, Ui.TEXT, false));
        EditText words = Ui.field(this, "word1 word2 word3 …", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        words.setMinLines(4);
        words.setGravity(Gravity.TOP);
        spaced(p, words, 10);
        TextView problem = text("", 14, Ui.BAD, false);
        problem.setPadding(0, dp(8), 0, 0);
        p.addView(problem);
        Button go = button("Restore", true);
        spaced(root, go, 18);
        go.setOnClickListener(v -> {
            List<String> list = Seed.words(words.getText().toString());
            String err = Seed.check(list, wordlist);
            if (err != null) {
                problem.setText(err);
                return;
            }
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
            showNewPin(list, true);
        });
    }

    // ---- PIN pad, lock screen and approvals ----------------------------------------------------

    /** A full-screen number pad. Calls done with the digits when OK is pressed. */
    private void pinPad(String name, String title, String subtitle, boolean withFingerprint, Consumer<String> done) {
        LinearLayout root = page(name, "Dabn Coin · Dabns Domain");
        LinearLayout p = panel(root, title);
        TextView sub = text(subtitle, 14, Ui.TEXT, false);
        p.addView(sub);
        TextView dots = text("", 30, Ui.GOLD, true);
        dots.setGravity(Gravity.CENTER);
        dots.setLetterSpacing(0.3f);
        dots.setPadding(0, dp(14), 0, dp(6));
        p.addView(dots);
        StringBuilder pin = new StringBuilder();
        Runnable redraw = () -> {
            StringBuilder s = new StringBuilder();
            for (int i = 0; i < pin.length(); i++) s.append('●');
            dots.setText(s.length() == 0 ? " " : s);
        };
        redraw.run();
        GridLayout grid = new GridLayout(this);
        grid.setColumnCount(3);
        String[] keys = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "OK"};
        for (int i = 0; i < keys.length; i++) {
            String k = keys[i];
            Button b = button(k, "OK".equals(k));
            b.setTextSize(22);
            GridLayout.LayoutParams lp = new GridLayout.LayoutParams(GridLayout.spec(i / 3), GridLayout.spec(i % 3, 1f));
            lp.width = 0;
            lp.height = dp(62);
            lp.setMargins(dp(5), dp(5), dp(5), dp(5));
            grid.addView(b, lp);
            b.setOnClickListener(v -> {
                if ("⌫".equals(k)) {
                    if (pin.length() > 0) pin.deleteCharAt(pin.length() - 1);
                } else if ("OK".equals(k)) {
                    String value = pin.toString();
                    pin.setLength(0);
                    done.accept(value);
                } else if (pin.length() < 8) {
                    pin.append(k);
                }
                redraw.run();
            });
        }
        spaced(root, grid, 14);
        if (withFingerprint) {
            Button fp = button("Use fingerprint", false);
            spaced(root, fp, 12);
            fp.setOnClickListener(v -> fingerprint("Open DBNC Wallet", this::unlockedNow, null));
        }
    }

    private void showNewPin(List<String> words, boolean restoring) {
        pinPad("pin-new", "Choose a PIN", "4 to 8 digits. You'll use it to open the wallet and approve payments.", false, first -> {
            String err = Pin.problem(first);
            if (err != null) {
                toast(err);
                return;
            }
            pinPad("pin-new", "Enter the PIN again", "To make sure it's right.", false, second -> {
                if (!second.equals(first)) {
                    toast("The PINs don't match. Start again.");
                    showNewPin(words, restoring);
                    return;
                }
                Pin.set(this, first);
                if (fingerprintAvailable()) {
                    new AlertDialog.Builder(this)
                            .setTitle("Use your fingerprint?")
                            .setMessage("Open the wallet and approve payments with your fingerprint. Your PIN still works too.")
                            .setPositiveButton("Yes", (d, w) -> { Pin.setFingerprint(this, true); showCreating(words, restoring); })
                            .setNegativeButton("Not now", (d, w) -> showCreating(words, restoring))
                            .setCancelable(false)
                            .show();
                } else {
                    showCreating(words, restoring);
                }
            });
        });
    }

    private void showLock() {
        boolean fp = Pin.fingerprint(this) && fingerprintAvailable();
        pinPad("lock", "Enter your PIN", "To open your wallet.", fp, pin -> checkPin(pin, this::unlockedNow, this::showLock));
        if (fp) handler.postDelayed(() -> {
            if ("lock".equals(screen)) fingerprint("Open DBNC Wallet", this::unlockedNow, null);
        }, 400);
    }

    private void unlockedNow() {
        unlocked = true;
        leftAt = 0;
        showHome();
    }

    /** Checks a PIN in the background (it's deliberately slow), then runs ok or wrong. */
    private void checkPin(String pin, Runnable ok, Runnable wrong) {
        long wait = Pin.waitMs(this);
        if (wait > 0) {
            toast("Too many wrong PINs. Try again in " + Math.max(1, (wait + 59_999) / 60_000) + " minute(s).");
            return;
        }
        new Thread(() -> {
            boolean good = Pin.check(this, pin);
            runOnUiThread(() -> {
                if (good) {
                    ok.run();
                } else {
                    long w = Pin.waitMs(this);
                    toast(w > 0 ? "Wrong PIN. Wait " + Math.max(1, (w + 59_999) / 60_000) + " minute(s) before trying again." : "Wrong PIN.");
                    if (wrong != null) wrong.run();
                }
            });
        }).start();
    }

    /** Asks for the fingerprint (if turned on) or the PIN, then runs ok. */
    private void approve(String title, Runnable ok) {
        if (Pin.fingerprint(this) && fingerprintAvailable()) {
            fingerprint(title, ok, () -> pinDialog(title, ok));
        } else {
            pinDialog(title, ok);
        }
    }

    private void pinDialog(String title, Runnable ok) {
        EditText e = new EditText(this);
        e.setHint("PIN");
        e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        LinearLayout box = new LinearLayout(this);
        box.setPadding(dp(22), dp(8), dp(22), 0);
        box.addView(e, new LinearLayout.LayoutParams(-1, -2));
        AlertDialog d = new AlertDialog.Builder(this)
                .setTitle(title)
                .setMessage("Enter your PIN.")
                .setView(box)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("OK", (dlg, w) -> checkPin(e.getText().toString(), ok, null))
                .create();
        d.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        d.show();
    }

    private boolean fingerprintAvailable() {
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                BiometricManager bm = getSystemService(BiometricManager.class);
                return bm != null && bm.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_WEAK) == BiometricManager.BIOMETRIC_SUCCESS;
            }
            if (Build.VERSION.SDK_INT >= 29) {
                BiometricManager bm = getSystemService(BiometricManager.class);
                //noinspection deprecation
                return bm != null && bm.canAuthenticate() == BiometricManager.BIOMETRIC_SUCCESS;
            }
            //noinspection deprecation
            android.hardware.fingerprint.FingerprintManager fm = getSystemService(android.hardware.fingerprint.FingerprintManager.class);
            //noinspection deprecation
            return fm != null && fm.isHardwareDetected() && fm.hasEnrolledFingerprints();
        } catch (Exception e) {
            return false;
        }
    }

    private void fingerprint(String title, Runnable ok, Runnable usePin) {
        BiometricPrompt.Builder b = new BiometricPrompt.Builder(this)
                .setTitle(title)
                .setSubtitle("DBNC Wallet")
                .setNegativeButton("Use PIN", getMainExecutor(), (d, w) -> { if (usePin != null) usePin.run(); });
        if (Build.VERSION.SDK_INT >= 30) b.setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_WEAK);
        try {
            b.build().authenticate(new CancellationSignal(), getMainExecutor(), new BiometricPrompt.AuthenticationCallback() {
                @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                    ok.run();
                }
            });
        } catch (Exception e) {
            if (usePin != null) usePin.run();
        }
    }

    // ---- creating the wallet --------------------------------------------------------------------

    private void showCreating(List<String> words, boolean restoring) {
        LinearLayout root = page("creating", "Setting up");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout p = panel(root, restoring ? "Restoring your wallet…" : "Creating your wallet…");
        TextView status = text("Starting the wallet's node. This takes up to a minute the first time.", 15, Ui.TEXT, false);
        p.addView(status);
        new Thread(() -> {
            try {
                Engine.createWallet(this, words, restoring);
                runOnUiThread(() -> {
                    toast(restoring ? "Wallet restored. Past payments appear as the wallet catches up with the network."
                            : "Your wallet is ready.");
                    unlocked = true;
                    showHome();
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    status.setText("Something went wrong: " + e.getMessage());
                    status.setTextColor(Ui.BAD);
                    Button again = button("Try again", true);
                    spaced(root, again, 18);
                    again.setOnClickListener(v -> showCreating(words, restoring));
                });
            }
        }).start();
    }

    // ---- home -----------------------------------------------------------------------------------

    private void showHome() {
        LinearLayout root = page("home", "Dabn Coin · Dabns Domain");
        LinearLayout bal = panel(root, null);
        bal.addView(text("Balance", 15, Ui.MUTED, false));
        balanceView = text("–", 34, Ui.GOLD, true);
        bal.addView(balanceView);
        pendingView = text("", 14, Ui.TEXT, false);
        pendingView.setVisibility(View.GONE);
        bal.addView(pendingView);
        syncView = text("Connecting…", 14, Ui.MUTED, false);
        syncView.setPadding(0, dp(8), 0, 0);
        bal.addView(syncView);
        hintView = text("", 13, Ui.BAD, false);
        hintView.setVisibility(View.GONE);
        bal.addView(hintView);

        Button receive = button("Receive", true), send = button("Send", true);
        buttonRow(root, receive, send);
        receive.setOnClickListener(v -> showReceive());
        send.setOnClickListener(v -> showSend(null, null));

        LinearLayout act = panel(root, "Activity");
        historyList = new LinearLayout(this);
        historyList.setOrientation(LinearLayout.VERTICAL);
        historyList.addView(text("No payments yet.", 14, Ui.MUTED, false));
        act.addView(historyList);
        lastHistory = "";

        Button book = button("Address book", false), settings = button("Settings", false);
        buttonRow(root, book, settings);
        book.setOnClickListener(v -> showContacts(false));
        settings.setOnClickListener(v -> showSettings());

        TextView foot = text("DBNC Wallet v" + BuildConfig.VERSION_NAME + " · your coins are kept on this phone", 12, Ui.MUTED, false);
        foot.setGravity(Gravity.CENTER);
        spaced(root, foot, 16);
        handler.removeCallbacks(tick);
        handler.post(tick);
    }

    /** Reads the node and wallet in the background and updates whichever screen is showing. */
    private void poll() {
        JSONObject chain = null, balances = null;
        JSONArray txs = null;
        int peers = -1;
        String problem = null;
        try {
            chain = (JSONObject) Engine.rpc(this, "getblockchaininfo", null);
            peers = (Integer) Engine.rpc(this, "getconnectioncount", null);
            if (Vault.hasWallet(this)) {
                try {
                    balances = (JSONObject) Engine.wallet(this, "getbalances", null);
                } catch (Engine.RpcException e) {
                    if (e.code == -18) {
                        Engine.ensureLoaded(this);
                        balances = (JSONObject) Engine.wallet(this, "getbalances", null);
                    } else {
                        throw e;
                    }
                }
                txs = (JSONArray) Engine.wallet(this, "listtransactions", new JSONArray().put("*").put(100));
            }
        } catch (Exception e) {
            problem = e.getMessage();
        }
        final JSONObject c = chain, b = balances;
        final JSONArray t = txs;
        final int p = peers;
        final String prob = problem;
        runOnUiThread(() -> {
            if ("home".equals(screen)) updateHome(c, p, b, t, prob);
            else if ("settings".equals(screen)) updateSettings(c, p, prob);
            else if ("send".equals(screen) && b != null && b.optJSONObject("mine") != null) {
                trustedSats = Ui.sats(b.optJSONObject("mine").optDouble("trusted"));
                if (availView != null) availView.setText("Available: " + Ui.amount(trustedSats) + " DBNC");
            }
        });
    }

    private String syncText(JSONObject chain, int peers, String problem) {
        if (chain == null) {
            String last = EngineService.lastExit;
            if (last != null && !"running".equals(EngineService.state)) return last;
            return "Starting the wallet's node…";
        }
        long b = chain.optLong("blocks"), h = chain.optLong("headers");
        if (peers <= 0) return "Looking for the DBNC network… (block " + b + ")";
        if (h > b || chain.optBoolean("initialblockdownload") && h == 0) return "Catching up: block " + b + " of " + h;
        return "Up to date · block " + b + " · " + peers + (peers == 1 ? " connection" : " connections");
    }

    private void updateHome(JSONObject chain, int peers, JSONObject balances, JSONArray txs, String problem) {
        String sync = syncText(chain, peers, problem);
        syncView.setText(sync);
        syncView.setTextColor(sync.startsWith("Up to date") ? Ui.GOOD : Ui.MUTED);
        if (chain != null && peers <= 0) {
            if (noPeersSince == 0) noPeersSince = System.currentTimeMillis();
        } else {
            noPeersSince = 0;
        }
        if (noPeersSince > 0 && System.currentTimeMillis() - noPeersSince > 45_000) {
            hintView.setText("Can't reach the network yet. At home on the same Wi-Fi as a DBNC Node phone? "
                    + "Add that phone's address under Settings → Extra nodes.");
            hintView.setVisibility(View.VISIBLE);
        } else {
            hintView.setVisibility(View.GONE);
        }
        if (balances != null) {
            JSONObject mine = balances.optJSONObject("mine");
            if (mine != null) {
                trustedSats = Ui.sats(mine.optDouble("trusted"));
                long pending = Ui.sats(mine.optDouble("untrusted_pending")), immature = Ui.sats(mine.optDouble("immature"));
                balanceView.setText(Ui.amount(trustedSats) + " DBNC");
                List<String> parts = new ArrayList<>();
                if (pending > 0) parts.add("+" + Ui.amount(pending) + " DBNC arriving (waiting for a block)");
                if (immature > 0) parts.add(Ui.amount(immature) + " DBNC from mining, usable after 100 blocks");
                pendingView.setText(String.join("\n", parts));
                pendingView.setVisibility(parts.isEmpty() ? View.GONE : View.VISIBLE);
            }
        }
        if (txs != null && !txs.toString().equals(lastHistory)) {
            lastHistory = txs.toString();
            showHistory(txs);
        }
    }

    /** One line of activity: a transaction, with its parts added together. */
    private static final class Entry {
        String txid, kind, address;
        long amount, fee, time;
        int confirmations;
        boolean sent, received;
    }

    private void showHistory(JSONArray txs) {
        Map<String, Entry> byTx = new LinkedHashMap<>();
        for (int i = 0; i < txs.length(); i++) {
            JSONObject e = txs.optJSONObject(i);
            if (e == null) continue;
            String txid = e.optString("txid");
            Entry a = byTx.get(txid);
            if (a == null) {
                a = new Entry();
                a.txid = txid;
                a.time = e.optLong("time");
                a.confirmations = e.optInt("confirmations");
                byTx.put(txid, a);
            }
            String cat = e.optString("category");
            long amt = Ui.sats(e.optDouble("amount"));
            switch (cat) {
                case "send":
                    a.sent = true;
                    a.amount += amt;
                    a.fee = Ui.sats(e.optDouble("fee"));
                    if (a.address == null) a.address = e.optString("address", null);
                    break;
                case "receive":
                    a.received = true;
                    a.amount += amt;
                    if (!a.sent) a.address = e.optString("address", null);
                    break;
                default: // generate, immature, orphan
                    a.kind = cat;
                    a.amount += amt;
                    a.address = e.optString("address", null);
            }
        }
        List<Entry> list = new ArrayList<>(byTx.values());
        Collections.reverse(list);
        historyList.removeAllViews();
        if (list.isEmpty()) {
            historyList.addView(text("No payments yet.", 14, Ui.MUTED, false));
            return;
        }
        DateFormat df = DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT);
        for (Entry a : list) {
            String title;
            long shown;
            int color;
            if (a.kind != null) {
                title = "orphan".equals(a.kind) ? "Mined (not in the chain)" : "Mined";
                shown = a.amount;
                color = "orphan".equals(a.kind) ? Ui.MUTED : Ui.GOOD;
            } else if (a.sent && a.received) {
                title = "Moved within your wallet";
                shown = a.fee;
                color = Ui.BRIGHT;
            } else if (a.sent) {
                String name = Contacts.nameFor(this, a.address);
                title = "Sent to " + (name != null ? name : shortAddr(a.address));
                shown = a.amount + a.fee;
                color = Ui.BRIGHT;
            } else {
                title = "Received";
                shown = a.amount;
                color = Ui.GOOD;
            }
            String when;
            if (a.confirmations <= 0) when = "Waiting for a block";
            else if ("immature".equals(a.kind)) when = df.format(new Date(a.time * 1000)) + " · usable in " + Math.max(1, 100 - a.confirmations) + " blocks";
            else when = df.format(new Date(a.time * 1000)) + (a.confirmations < 6 ? " · " + a.confirmations + " confirmation" + (a.confirmations == 1 ? "" : "s") : "");

            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setPadding(0, dp(9), 0, dp(9));
            LinearLayout left = new LinearLayout(this);
            left.setOrientation(LinearLayout.VERTICAL);
            left.addView(text(title, 15, Ui.BRIGHT, true));
            left.addView(text(when, 12, a.confirmations <= 0 ? Ui.GOLD : Ui.MUTED, false));
            row.addView(left, new LinearLayout.LayoutParams(0, -2, 1));
            TextView amt = text((shown > 0 ? "+" : shown < 0 ? "−" : "") + Ui.amount(Math.abs(shown)), 16, color, true);
            amt.setGravity(Gravity.END);
            row.addView(amt, new LinearLayout.LayoutParams(-2, -2));
            row.setOnClickListener(v -> showActivity(a, title, shown));
            historyList.addView(row);
            View line = new View(this);
            line.setBackgroundColor(Ui.EDGE);
            historyList.addView(line, new LinearLayout.LayoutParams(-1, 1));
        }
    }

    private void showActivity(Entry a, String title, long shown) {
        StringBuilder s = new StringBuilder();
        s.append("Amount: ").append(shown >= 0 ? "+" : "−").append(Ui.amount(Math.abs(shown))).append(" DBNC\n");
        if (a.sent && a.fee != 0) s.append("Network fee: ").append(Ui.amount(Math.abs(a.fee))).append(" DBNC\n");
        if (a.address != null) {
            String name = Contacts.nameFor(this, a.address);
            s.append(a.sent ? "To: " : "Address: ").append(name != null ? name + "\n" : "").append(a.address).append("\n");
        }
        s.append("Confirmations: ").append(Math.max(0, a.confirmations)).append("\n");
        if (a.time > 0) s.append("Date: ").append(DateFormat.getDateTimeInstance().format(new Date(a.time * 1000))).append("\n");
        s.append("\nTransaction ID:\n").append(a.txid);
        AlertDialog.Builder b = new AlertDialog.Builder(this)
                .setTitle(title)
                .setMessage(s.toString())
                .setPositiveButton("Open in explorer", (d, w) -> openExplorer("#/tx/" + a.txid))
                .setNeutralButton("Copy ID", (d, w) -> copy("Transaction ID", a.txid));
        if (a.sent && !a.received && a.address != null && Contacts.nameFor(this, a.address) == null) {
            b.setNegativeButton("Save address", (d, w) -> editContact(null, a.address, null));
        } else {
            b.setNegativeButton("Close", null);
        }
        b.show();
    }

    // ---- receive ----------------------------------------------------------------------------------

    private void showReceive() {
        LinearLayout root = page("receive", "Receive DBNC");
        LinearLayout p = panel(root, "Your address");
        p.addView(text("Share it or let someone scan the code. You get a fresh address after each payment; "
                + "the old ones keep working.", 14, Ui.TEXT, false));
        ImageView qr = new ImageView(this);
        LinearLayout.LayoutParams qp = new LinearLayout.LayoutParams(dp(260), dp(260));
        qp.gravity = Gravity.CENTER_HORIZONTAL;
        qp.topMargin = dp(14);
        p.addView(qr, qp);
        TextView addr = text("Getting your address…", 15, Ui.GOLD, true);
        addr.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        addr.setTextIsSelectable(true);
        addr.setGravity(Gravity.CENTER);
        addr.setPadding(0, dp(12), 0, dp(4));
        p.addView(addr);
        EditText amount = Ui.field(this, "Ask for an amount (optional)", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        spaced(p, amount, 10);
        String[] current = {null};
        Runnable draw = () -> {
            if (current[0] == null) return;
            long sats = Ui.parseAmount(amount.getText().toString());
            String uri = "dabncoin:" + current[0] + (sats > 0 ? "?amount=" + Ui.amount(sats) : "");
            qr.setImageBitmap(Ui.qr(uri, dp(260)));
            addr.setText(current[0]);
        };
        amount.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void afterTextChanged(Editable s) { draw.run(); }
        });
        Button copyB = button("Copy", true), share = button("Share", false), fresh = button("New", false);
        buttonRow(root, copyB, share, fresh);
        copyB.setOnClickListener(v -> { if (current[0] != null) copy("DBNC address", current[0]); });
        share.setOnClickListener(v -> {
            if (current[0] == null) return;
            long sats = Ui.parseAmount(amount.getText().toString());
            String msg = "My Dabn Coin (DBNC) address: " + current[0] + (sats > 0 ? "\nAmount: " + Ui.amount(sats) + " DBNC" : "");
            startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_TEXT, msg), "Share your DBNC address"));
        });
        Consumer<Boolean> load = forceNew -> new Thread(() -> {
            try {
                String a = receiveAddress(forceNew);
                runOnUiThread(() -> { current[0] = a; draw.run(); });
            } catch (Exception e) {
                runOnUiThread(() -> addr.setText("Couldn't get an address yet: " + e.getMessage()));
            }
        }).start();
        fresh.setOnClickListener(v -> load.accept(true));
        load.accept(false);
    }

    /** The address to show: the last one, or a new one once the last has been paid. */
    private String receiveAddress(boolean forceNew) throws Exception {
        Engine.waitReady(this, 60_000);
        Engine.ensureLoaded(this);
        String last = Engine.prefs(this).getString("receive_address", null);
        if (last != null && !forceNew) {
            double got = ((Number) Engine.wallet(this, "getreceivedbyaddress", new JSONArray().put(last).put(0))).doubleValue();
            if (got == 0) return last;
        }
        String a = (String) Engine.wallet(this, "getnewaddress", new JSONObject().put("label", "").put("address_type", "bech32"));
        Engine.prefs(this).edit().putString("receive_address", a).apply();
        return a;
    }

    // ---- send ---------------------------------------------------------------------------------------

    private void showSend(String toAddress, String toAmount) {
        LinearLayout root = page("send", "Send DBNC");
        LinearLayout p = panel(root, "Send DBNC");
        availView = text(trustedSats >= 0 ? "Available: " + Ui.amount(trustedSats) + " DBNC" : "Available: checking…", 14, Ui.MUTED, false);
        p.addView(availView);

        TextView l1 = text("To", 15, Ui.MUTED, false);
        l1.setPadding(0, dp(12), 0, dp(4));
        p.addView(l1);
        EditText to = Ui.field(this, "dbnc1q…", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        to.setTypeface(Typeface.MONOSPACE);
        p.addView(to);
        TextView toNote = text("", 13, Ui.MUTED, false);
        toNote.setPadding(0, dp(4), 0, 0);
        p.addView(toNote);
        Button scan = button("Scan QR", false), book = button("Address book", false), paste = button("Paste", false);
        scan.setTextSize(14);
        book.setTextSize(14);
        paste.setTextSize(14);
        buttonRow(p, scan, book, paste);

        TextView l2 = text("Amount (DBNC)", 15, Ui.MUTED, false);
        l2.setPadding(0, dp(14), 0, dp(4));
        p.addView(l2);
        LinearLayout amtRow = new LinearLayout(this);
        EditText amount = Ui.field(this, "0.0", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        amtRow.addView(amount, new LinearLayout.LayoutParams(0, -2, 1));
        Button all = button("All", false);
        LinearLayout.LayoutParams ap = new LinearLayout.LayoutParams(-2, -2);
        ap.leftMargin = dp(10);
        amtRow.addView(all, ap);
        p.addView(amtRow);
        TextView feeNote = text("Network fee: about 0.000003 DBNC", 13, Ui.MUTED, false);
        feeNote.setPadding(0, dp(6), 0, 0);
        p.addView(feeNote);

        boolean[] sendAll = {false};
        Consumer<String> fillAddress = text -> {
            String[] parts = Ui.parseUri(text);
            to.setText(parts[0]);
            if (parts[1] != null && Ui.parseAmount(parts[1]) > 0) {
                sendAll[0] = false;
                amount.setText(Ui.amount(Ui.parseAmount(parts[1])));
            }
        };
        to.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void afterTextChanged(Editable s) {
                String a = s.toString().trim();
                String name = Contacts.nameFor(MainActivity.this, a);
                if (a.isEmpty()) toNote.setText("");
                else if (name != null) { toNote.setText("✓ " + name); toNote.setTextColor(Ui.GOOD); }
                else if (a.startsWith("dbnc1") && a.length() >= 42) { toNote.setText("DBNC address"); toNote.setTextColor(Ui.MUTED); }
                else if (a.length() > 5 && !a.startsWith("dbnc") && !a.startsWith("d") && !a.startsWith("b")) {
                    toNote.setText("This doesn't look like a DBNC address."); toNote.setTextColor(Ui.BAD);
                } else toNote.setText("");
            }
        });
        amount.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void afterTextChanged(Editable s) {
                if (sendAll[0] && trustedSats >= 0 && Ui.parseAmount(s.toString()) != trustedSats) sendAll[0] = false;
                feeNote.setText(sendAll[0] ? "Sending everything: the network fee comes out of the amount." : "Network fee: about 0.000003 DBNC");
            }
        });
        scan.setOnClickListener(v -> scan(fillAddress));
        book.setOnClickListener(v -> pickContact(c -> to.setText(c)));
        paste.setOnClickListener(v -> {
            ClipData clip = getSystemService(ClipboardManager.class).getPrimaryClip();
            if (clip != null && clip.getItemCount() > 0 && clip.getItemAt(0).getText() != null) {
                fillAddress.accept(clip.getItemAt(0).getText().toString());
            }
        });
        all.setOnClickListener(v -> {
            if (trustedSats <= 0) { toast("There's nothing available to send yet."); return; }
            sendAll[0] = true;
            amount.setText(Ui.amount(trustedSats));
        });
        if (toAddress != null) fillAddress.accept(toAddress);
        if (toAmount != null) amount.setText(toAmount);

        Button review = button("Review payment", true);
        spaced(root, review, 18);
        review.setOnClickListener(v -> {
            String address = Ui.parseUri(to.getText().toString())[0];
            long sats = Ui.parseAmount(amount.getText().toString());
            if (address.isEmpty()) { toast("Enter the address to send to."); return; }
            if (sats <= 0) { toast("Enter an amount, like 1.5"); return; }
            if (trustedSats >= 0 && sats > trustedSats) { toast("That's more than you have available (" + Ui.amount(trustedSats) + " DBNC)."); return; }
            review.setEnabled(false);
            new Thread(() -> {
                try {
                    Engine.ensureLoaded(this);
                    JSONObject check = (JSONObject) Engine.rpc(this, "validateaddress", new JSONArray().put(address));
                    if (!check.optBoolean("isvalid")) throw new Exception("That isn't a valid DBNC address. Check it and try again.");
                    JSONObject options = new JSONObject().put("fee_rate", FEE_RATE);
                    if (sendAll[0]) options.put("subtractFeeFromOutputs", new JSONArray().put(0));
                    JSONObject psbt = (JSONObject) Engine.wallet(this, "walletcreatefundedpsbt", new JSONObject()
                            .put("inputs", new JSONArray())
                            .put("outputs", new JSONArray().put(new JSONObject().put(address, Ui.amount(sats))))
                            .put("options", options));
                    long fee = Ui.sats(psbt.getDouble("fee"));
                    runOnUiThread(() -> { review.setEnabled(true); confirmSend(address, sats, fee, sendAll[0]); });
                } catch (Exception e) {
                    runOnUiThread(() -> { review.setEnabled(true); toast(friendly(e)); });
                }
            }).start();
        });
    }

    private String friendly(Exception e) {
        String m = e.getMessage() == null ? e.toString() : e.getMessage();
        if (m.contains("Insufficient funds")) return "Not enough DBNC for this payment and its network fee.";
        if (m.contains("starting") || m.contains("Loading") || m.contains("Verifying")) return "The wallet's node is still starting. Try again in a moment.";
        return m;
    }

    private void confirmSend(String address, long sats, long fee, boolean all) {
        String name = Contacts.nameFor(this, address);
        long receives = all ? sats - fee : sats;
        long total = all ? sats : sats + fee;
        String msg = "To: " + (name != null ? name + "\n" : "") + address + "\n\n"
                + "They receive: " + Ui.amount(receives) + " DBNC\n"
                + "Network fee: " + Ui.amount(fee) + " DBNC\n"
                + "Total from your wallet: " + Ui.amount(total) + " DBNC\n\n"
                + "Payments can't be undone. Check the address.";
        new AlertDialog.Builder(this)
                .setTitle("Send " + Ui.amount(receives) + " DBNC?")
                .setMessage(msg)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Send", (d, w) -> approve("Approve payment", () -> doSend(address, sats, all)))
                .show();
    }

    private void doSend(String address, long sats, boolean all) {
        LinearLayout root = page("sending", "Send DBNC");
        LinearLayout p = panel(root, "Sending…");
        TextView st = text("Signing the payment and handing it to the network.", 15, Ui.TEXT, false);
        p.addView(st);
        new Thread(() -> {
            try {
                String txid = (String) Engine.withUnlocked(this, () -> Engine.wallet(this, "sendtoaddress", new JSONObject()
                        .put("address", address)
                        .put("amount", Ui.amount(sats))
                        .put("subtractfeefromamount", all)
                        .put("fee_rate", FEE_RATE)));
                runOnUiThread(() -> showSent(txid, address, sats));
            } catch (Exception e) {
                runOnUiThread(() -> {
                    st.setText("The payment was not sent: " + friendly(e));
                    st.setTextColor(Ui.BAD);
                    Button back = button("Back", true);
                    spaced(root, back, 18);
                    back.setOnClickListener(v -> showSend(address, Ui.amount(sats)));
                });
            }
        }).start();
    }

    private void showSent(String txid, String address, long sats) {
        LinearLayout root = page("sent", "Send DBNC");
        LinearLayout p = panel(root, "Payment sent");
        String name = Contacts.nameFor(this, address);
        p.addView(text(Ui.amount(sats) + " DBNC is on its way to " + (name != null ? name : shortAddr(address))
                + ". It counts as done once it's in a block, usually within a few minutes.", 15, Ui.TEXT, false));
        TextView id = text(txid, 12, Ui.MUTED, false);
        id.setTypeface(Typeface.MONOSPACE);
        id.setTextIsSelectable(true);
        id.setPadding(0, dp(10), 0, 0);
        p.addView(id);
        Button explorer = button("Open in explorer", false);
        spaced(root, explorer, 16);
        explorer.setOnClickListener(v -> openExplorer("#/tx/" + txid));
        if (name == null) {
            Button save = button("Save address to address book", false);
            spaced(root, save, 12);
            save.setOnClickListener(v -> editContact(null, address, () -> { save.setVisibility(View.GONE); }));
        }
        Button done = button("Done", true);
        spaced(root, done, 12);
        done.setOnClickListener(v -> showHome());
    }

    // ---- QR scanning ------------------------------------------------------------------------------

    private void scan(Consumer<String> target) {
        scanTarget = target;
        scanning = true;
        startActivityForResult(new Intent(this, ScanActivity.class), SCAN_REQUEST);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == SCAN_REQUEST && result == RESULT_OK && data != null && scanTarget != null) {
            String text = data.getStringExtra(ScanActivity.EXTRA_TEXT);
            if (text != null) scanTarget.accept(text);
        }
        // Coming back from the camera isn't leaving the wallet: don't ask for the PIN again.
        if (request == SCAN_REQUEST) {
            scanning = false;
            leftAt = 0;
        }
    }

    // ---- address book -----------------------------------------------------------------------------

    private void showContacts(boolean unused) {
        LinearLayout root = page("contacts", "Address book");
        LinearLayout p = panel(root, "Address book");
        List<Contacts.Contact> list = Contacts.all(this);
        if (list.isEmpty()) p.addView(text("No saved addresses yet. Add people you send DBNC to often.", 14, Ui.MUTED, false));
        for (Contacts.Contact c : list) {
            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.VERTICAL);
            row.setPadding(0, dp(9), 0, dp(9));
            row.addView(text(c.name, 16, Ui.BRIGHT, true));
            TextView a = text(c.address, 12, Ui.MUTED, false);
            a.setTypeface(Typeface.MONOSPACE);
            row.addView(a);
            row.setOnClickListener(v -> new AlertDialog.Builder(this)
                    .setTitle(c.name)
                    .setItems(new String[]{"Send DBNC", "Copy address", "Edit", "Delete"}, (d, which) -> {
                        if (which == 0) showSend(c.address, null);
                        else if (which == 1) copy("DBNC address", c.address);
                        else if (which == 2) editContact(c.name, c.address, () -> showContacts(false));
                        else new AlertDialog.Builder(this)
                                    .setTitle("Delete " + c.name + "?")
                                    .setMessage("This only removes the name from your address book.")
                                    .setNegativeButton("Cancel", null)
                                    .setPositiveButton("Delete", (d2, w2) -> { Contacts.remove(this, c.address); showContacts(false); })
                                    .show();
                    })
                    .show());
            p.addView(row);
            View line = new View(this);
            line.setBackgroundColor(Ui.EDGE);
            p.addView(line, new LinearLayout.LayoutParams(-1, 1));
        }
        Button add = button("Add an address", true);
        spaced(root, add, 16);
        add.setOnClickListener(v -> editContact(null, null, () -> showContacts(false)));
    }

    private void pickContact(Consumer<String> chosen) {
        List<Contacts.Contact> list = Contacts.all(this);
        if (list.isEmpty()) { toast("Your address book is empty. Add addresses from Home → Address book."); return; }
        String[] names = new String[list.size()];
        for (int i = 0; i < names.length; i++) names[i] = list.get(i).name + "  ·  " + shortAddr(list.get(i).address);
        new AlertDialog.Builder(this)
                .setTitle("Send to")
                .setItems(names, (d, which) -> chosen.accept(list.get(which).address))
                .show();
    }

    private void editContact(String name, String address, Runnable after) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(22), dp(8), dp(22), 0);
        EditText n = new EditText(this);
        n.setHint("Name");
        n.setSingleLine(true);
        if (name != null) n.setText(name);
        box.addView(n);
        EditText a = new EditText(this);
        a.setHint("DBNC address (dbnc1q…)");
        a.setSingleLine(true);
        a.setTypeface(Typeface.MONOSPACE);
        if (address != null) a.setText(address);
        box.addView(a);
        AlertDialog d = new AlertDialog.Builder(this)
                .setTitle(name == null ? "Save an address" : "Edit " + name)
                .setView(box)
                .setNegativeButton("Cancel", null)
                .setNeutralButton("Scan QR", null)
                .setPositiveButton("Save", null)
                .create();
        d.setOnShowListener(x -> {
            d.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> scan(t -> a.setText(Ui.parseUri(t)[0])));
            d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                String nn = n.getText().toString().trim(), aa = Ui.parseUri(a.getText().toString())[0];
                if (nn.isEmpty()) { toast("Enter a name."); return; }
                new Thread(() -> {
                    boolean ok;
                    try {
                        ok = ((JSONObject) Engine.rpc(this, "validateaddress", new JSONArray().put(aa))).optBoolean("isvalid");
                    } catch (Exception e) {
                        ok = aa.startsWith("dbnc1") && aa.length() >= 42; // node not ready: a basic check
                    }
                    boolean valid = ok;
                    runOnUiThread(() -> {
                        if (!valid) { toast("That isn't a valid DBNC address."); return; }
                        if (address != null && !address.equals(aa)) Contacts.remove(this, address);
                        Contacts.put(this, nn, aa);
                        d.dismiss();
                        toast("Saved " + nn);
                        if (after != null) after.run();
                    });
                }).start();
            });
        });
        d.show();
    }

    // ---- settings -----------------------------------------------------------------------------------

    private void showSettings() {
        LinearLayout root = page("settings", "Settings");

        LinearLayout ph = panel(root, "Recovery phrase");
        ph.addView(text("Your 12 words are the only backup of this wallet. Keep them on paper, somewhere safe.", 14, Ui.TEXT, false));
        Button show = button("Show my 12 words", false);
        spaced(ph, show, 10);
        show.setOnClickListener(v -> approve("Show recovery phrase", () -> {
            try {
                showPhrase(Seed.words(Vault.phrase(this)), false);
            } catch (Exception e) {
                toast("Couldn't read the phrase: " + e.getMessage());
            }
        }));

        LinearLayout sec = panel(root, "Security");
        Switch fp = new Switch(this);
        fp.setText("Unlock and approve payments with my fingerprint");
        fp.setTextColor(Ui.TEXT);
        fp.setTypeface(Typeface.SERIF);
        fp.setTextSize(15);
        boolean available = fingerprintAvailable();
        fp.setEnabled(available);
        fp.setChecked(available && Pin.fingerprint(this));
        boolean[] quiet = {false};
        fp.setOnCheckedChangeListener((b, on) -> {
            if (quiet[0]) return;
            if (!on) { Pin.setFingerprint(this, false); return; }
            quiet[0] = true;
            fp.setChecked(false);
            quiet[0] = false;
            // The PIN first, then a fingerprint to show it works.
            pinDialog("Turn on fingerprint", () -> fingerprint("Turn on fingerprint", () -> {
                Pin.setFingerprint(this, true);
                quiet[0] = true;
                fp.setChecked(true);
                quiet[0] = false;
            }, null));
        });
        sec.addView(fp);
        if (!available) sec.addView(text("No fingerprint is set up on this phone.", 13, Ui.MUTED, false));
        Button change = button("Change PIN", false);
        spaced(sec, change, 10);
        change.setOnClickListener(v -> pinDialogThen("Change PIN", () -> changePin()));

        LinearLayout net = panel(root, "Network");
        setNode = Ui.row(this, net, "Wallet's node");
        setBlocks = Ui.row(this, net, "Blocks");
        setPeers = Ui.row(this, net, "Connections");
        TextView how = text("Extra nodes: at home, the wallet may not reach the public DBNC nodes through your own "
                + "internet address. Add your DBNC Node phones here, using the address each phone shows "
                + "(like 10.0.0.44:24200), one per line.", 13, Ui.MUTED, false);
        how.setPadding(0, dp(10), 0, dp(6));
        net.addView(how);
        EditText nodes = Ui.field(this, "10.0.0.44:24200", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        nodes.setText(Engine.extraNodes(this).replace(" ", "\n"));
        nodes.setMinLines(2);
        net.addView(nodes);
        Button saveNodes = button("Save extra nodes", false);
        spaced(net, saveNodes, 10);
        saveNodes.setOnClickListener(v -> {
            String err = Engine.saveExtraNodes(this, nodes.getText().toString());
            if (err != null) { toast(err); return; }
            new Thread(() -> {
                for (String n : Engine.extraNodes(this).split(" ")) {
                    if (n.isEmpty()) continue;
                    try { Engine.rpc(this, "addnode", new JSONArray().put(n).put("add")); } catch (Exception ignored) { }
                }
            }).start();
            toast("Saved. The wallet connects to them now and every time it starts.");
        });

        LinearLayout ex = panel(root, "Block explorer");
        ex.addView(text("See every DBNC block, payment and address on the web.", 14, Ui.TEXT, false));
        Button open = button("Open the DBNC explorer", false);
        spaced(ex, open, 10);
        open.setOnClickListener(v -> openExplorer(""));

        LinearLayout about = panel(root, "About");
        about.addView(text("DBNC Wallet v" + BuildConfig.VERSION_NAME + " · Dabns Domain\n\n"
                + "Your coins are kept on this phone, in the wallet's own DBNC node. Nobody else holds them, "
                + "so nobody can get them back for you: anyone with your 12 words can spend them, and without "
                + "the words a lost phone means lost coins.", 13, Ui.MUTED, false));
        handler.removeCallbacks(tick);
        handler.post(tick);
    }

    private void updateSettings(JSONObject chain, int peers, String problem) {
        if (setNode == null) return;
        setNode.setText(chain != null ? "Running" : "running".equals(EngineService.state) ? "Starting…" : EngineService.state);
        setNode.setTextColor(chain != null ? Ui.GOOD : Ui.GOLD);
        setBlocks.setText(chain == null ? "–" : String.valueOf(chain.optLong("blocks")));
        setPeers.setText(peers < 0 ? "–" : String.valueOf(peers));
        setPeers.setTextColor(peers > 0 ? Ui.GOOD : Ui.BAD);
    }

    /** Always asks for the PIN (not the fingerprint), for changing the PIN itself. */
    private void pinDialogThen(String title, Runnable ok) {
        pinDialog(title, ok);
    }

    private void changePin() {
        pinPad("pin-change", "Choose a new PIN", "4 to 8 digits.", false, first -> {
            String err = Pin.problem(first);
            if (err != null) { toast(err); return; }
            pinPad("pin-change", "Enter the new PIN again", "To make sure it's right.", false, second -> {
                if (!second.equals(first)) { toast("The PINs don't match. Try again."); changePin(); return; }
                Pin.set(this, first);
                toast("PIN changed.");
                showSettings();
            });
        });
    }
}
