package com.dabnsdomain.dbncwallet;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Arrays;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Keeps the recovery phrase and the wallet's passphrase, encrypted with a key that lives in the
 * phone's Android Keystore (hardware-backed on most phones) and never leaves it.
 */
final class Vault {
    private static final String KEY_ALIAS = "dbnc_wallet_vault";
    private static final String PREFS = "dbnc_vault";

    private Vault() {}

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** True once a wallet has been created or restored on this phone. */
    static boolean hasWallet(Context ctx) {
        return prefs(ctx).contains("phrase") && prefs(ctx).contains("pass");
    }

    static void save(Context ctx, String phrase, String passphrase) throws Exception {
        prefs(ctx).edit()
                .putString("phrase", encrypt(phrase))
                .putString("pass", encrypt(passphrase))
                .commit();
    }

    static String phrase(Context ctx) throws Exception {
        return decrypt(prefs(ctx).getString("phrase", null));
    }

    static String passphrase(Context ctx) throws Exception {
        return decrypt(prefs(ctx).getString("pass", null));
    }

    private static SecretKey key() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (ks.containsAlias(KEY_ALIAS)) return ((KeyStore.SecretKeyEntry) ks.getEntry(KEY_ALIAS, null)).getSecretKey();
        KeyGenerator gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build());
        return gen.generateKey();
    }

    private static String encrypt(String text) throws Exception {
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.ENCRYPT_MODE, key());
        byte[] iv = c.getIV();
        byte[] body = c.doFinal(text.getBytes(StandardCharsets.UTF_8));
        byte[] all = new byte[1 + iv.length + body.length];
        all[0] = (byte) iv.length;
        System.arraycopy(iv, 0, all, 1, iv.length);
        System.arraycopy(body, 0, all, 1 + iv.length, body.length);
        return Base64.encodeToString(all, Base64.NO_WRAP);
    }

    private static String decrypt(String stored) throws Exception {
        if (stored == null) throw new Exception("No wallet on this phone yet");
        byte[] all = Base64.decode(stored, Base64.NO_WRAP);
        int ivLen = all[0];
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Arrays.copyOfRange(all, 1, 1 + ivLen)));
        return new String(c.doFinal(all, 1 + ivLen, all.length - 1 - ivLen), StandardCharsets.UTF_8);
    }
}
