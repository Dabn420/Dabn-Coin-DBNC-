package com.dabnsdomain.dbncwallet;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Base64;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;

/**
 * The PIN that opens the wallet and approves sends. Only a salted, slow hash of it is stored.
 * After 5 wrong tries the wallet makes you wait, a little longer after each further miss.
 */
final class Pin {
    private static final String PREFS = "dbnc_lock";
    private static final int ROUNDS = 50_000;

    private Pin() {}

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static boolean isSet(Context ctx) {
        return prefs(ctx).contains("hash");
    }

    /** Returns null if the PIN is acceptable, or what is wrong with it. */
    static String problem(String pin) {
        if (pin == null || !pin.matches("\\d{4,8}")) return "Use 4 to 8 digits.";
        if (pin.chars().distinct().count() == 1) return "Pick a PIN that isn't the same digit repeated.";
        if ("0123456789".contains(pin) || "9876543210".contains(pin)) return "Pick a PIN that isn't a simple run of digits.";
        return null;
    }

    static void set(Context ctx, String pin) {
        byte[] salt = new byte[16];
        new SecureRandom().nextBytes(salt);
        prefs(ctx).edit()
                .putString("salt", Base64.encodeToString(salt, Base64.NO_WRAP))
                .putString("hash", Base64.encodeToString(hash(pin, salt), Base64.NO_WRAP))
                .putInt("fails", 0)
                .putLong("wait_until", 0)
                .commit();
    }

    private static byte[] hash(String pin, byte[] salt) {
        return Seed.pbkdf2("HmacSHA256", pin.getBytes(StandardCharsets.UTF_8), salt, ROUNDS, 32);
    }

    /** Milliseconds to wait before the next try is allowed (0 when a try is allowed now). */
    static long waitMs(Context ctx) {
        return Math.max(0, prefs(ctx).getLong("wait_until", 0) - System.currentTimeMillis());
    }

    /** Checks a PIN. Call from a background thread (it is deliberately slow). */
    static boolean check(Context ctx, String pin) {
        if (waitMs(ctx) > 0) return false;
        SharedPreferences p = prefs(ctx);
        byte[] salt = Base64.decode(p.getString("salt", ""), Base64.NO_WRAP);
        byte[] want = Base64.decode(p.getString("hash", ""), Base64.NO_WRAP);
        boolean ok = MessageDigest.isEqual(want, hash(pin, salt));
        if (ok) {
            p.edit().putInt("fails", 0).putLong("wait_until", 0).apply();
        } else {
            int fails = p.getInt("fails", 0) + 1;
            long wait = fails < 5 ? 0 : Math.min(30_000L << Math.min(fails - 5, 7), 3_600_000L);
            p.edit().putInt("fails", fails).putLong("wait_until", System.currentTimeMillis() + wait).apply();
        }
        return ok;
    }

    static boolean fingerprint(Context ctx) {
        return prefs(ctx).getBoolean("fingerprint", false);
    }

    static void setFingerprint(Context ctx, boolean on) {
        prefs(ctx).edit().putBoolean("fingerprint", on).apply();
    }
}
