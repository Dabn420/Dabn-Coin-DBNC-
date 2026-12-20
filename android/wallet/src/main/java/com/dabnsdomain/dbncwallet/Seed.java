package com.dabnsdomain.dbncwallet;

import java.io.ByteArrayOutputStream;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/**
 * The 12-word recovery phrase (BIP39) and the wallet's master key (BIP32).
 *
 * The phrase is turned into a master private key ("xprv"). The node's wallet derives every
 * address from it along DBNC's own path, m/84'/4200'/0' (native SegWit, dbnc1q... addresses),
 * so the same 12 words always bring back the same addresses. Plain Java, no Android classes,
 * so it can be tested on a PC.
 */
final class Seed {
    /** DBNC's registered BIP44 coin type (SLIP-0044). */
    static final int COIN_TYPE = 4200;
    private static final BigInteger CURVE_ORDER =
            new BigInteger("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141", 16);
    /** Mainnet extended private key version, the same as Bitcoin's (base58Prefixes[EXT_SECRET_KEY]). */
    private static final byte[] XPRV_VERSION = {0x04, (byte) 0x88, (byte) 0xAD, (byte) 0xE4};

    private Seed() {}

    /** A new random 12-word phrase. */
    static List<String> generate(String[] wordlist) {
        byte[] entropy = new byte[16];
        new SecureRandom().nextBytes(entropy);
        return fromEntropy(entropy, wordlist);
    }

    static List<String> fromEntropy(byte[] entropy, String[] wordlist) {
        if (entropy.length % 4 != 0 || entropy.length < 16 || entropy.length > 32) {
            throw new IllegalArgumentException("entropy must be 16 to 32 bytes, a multiple of 4");
        }
        byte[] hash = sha256(entropy);
        int entBits = entropy.length * 8, csBits = entBits / 32, total = entBits + csBits;
        List<String> words = new ArrayList<>();
        for (int i = 0; i < total / 11; i++) {
            int index = 0;
            for (int b = 0; b < 11; b++) {
                int bit = i * 11 + b;
                int v = bit < entBits ? bitAt(entropy, bit) : bitAt(hash, bit - entBits);
                index = (index << 1) | v;
            }
            words.add(wordlist[index]);
        }
        return words;
    }

    private static int bitAt(byte[] data, int bit) {
        return (data[bit / 8] >> (7 - bit % 8)) & 1;
    }

    /** Splits typed text into lower-case words. */
    static List<String> words(String text) {
        List<String> out = new ArrayList<>();
        for (String w : text.trim().toLowerCase(Locale.ROOT).split("[\\s,.;]+")) {
            if (!w.isEmpty()) out.add(w);
        }
        return out;
    }

    /** Returns null when the phrase is a valid BIP39 phrase, or a message saying what is wrong. */
    static String check(List<String> words, String[] wordlist) {
        int n = words.size();
        if (n != 12 && n != 15 && n != 18 && n != 21 && n != 24) {
            return "A recovery phrase has 12 words (or 24). You entered " + n + ".";
        }
        int[] idx = new int[n];
        for (int i = 0; i < n; i++) {
            idx[i] = Arrays.binarySearch(wordlist, words.get(i));
            if (idx[i] < 0) return "Word " + (i + 1) + " (\"" + words.get(i) + "\") is not a recovery-phrase word. Check the spelling.";
        }
        int total = n * 11, csBits = total / 33, entBits = total - csBits;
        byte[] entropy = new byte[entBits / 8];
        int cs = 0;
        for (int bit = 0; bit < total; bit++) {
            int v = (idx[bit / 11] >> (10 - bit % 11)) & 1;
            if (bit < entBits) {
                if (v == 1) entropy[bit / 8] |= (byte) (1 << (7 - bit % 8));
            } else {
                cs = (cs << 1) | v;
            }
        }
        byte[] hash = sha256(entropy);
        int expected = (hash[0] & 0xff) >> (8 - csBits);
        if (cs != expected) return "These words don't form a valid recovery phrase. Check that every word is right and in the right order.";
        return null;
    }

    /** The 64-byte BIP39 seed: PBKDF2-HMAC-SHA512, 2048 rounds, salt "mnemonic" + passphrase. */
    static byte[] toSeed(List<String> words, String passphrase) {
        String phrase = Normalizer.normalize(String.join(" ", words), Normalizer.Form.NFKD);
        String salt = "mnemonic" + Normalizer.normalize(passphrase == null ? "" : passphrase, Normalizer.Form.NFKD);
        return pbkdf2("HmacSHA512", phrase.getBytes(StandardCharsets.UTF_8),
                salt.getBytes(StandardCharsets.UTF_8), 2048, 64);
    }

    /** The BIP32 master private key for a seed, written as an xprv string. */
    static String masterXprv(byte[] seed) {
        byte[] i = hmac("HmacSHA512", "Bitcoin seed".getBytes(StandardCharsets.US_ASCII), seed);
        byte[] key = Arrays.copyOfRange(i, 0, 32), chain = Arrays.copyOfRange(i, 32, 64);
        BigInteger k = new BigInteger(1, key);
        if (k.signum() == 0 || k.compareTo(CURVE_ORDER) >= 0) {
            throw new IllegalStateException("invalid master key (probability below 1 in 2^127)");
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        out.write(XPRV_VERSION, 0, 4);
        out.write(0);                       // depth
        out.write(new byte[4], 0, 4);       // parent fingerprint
        out.write(new byte[4], 0, 4);       // child number
        out.write(chain, 0, 32);
        out.write(0);
        out.write(key, 0, 32);
        Arrays.fill(i, (byte) 0);
        return base58check(out.toByteArray());
    }

    /** The wallet's two descriptors (receiving and change addresses) for a master key. */
    static String[] descriptors(String xprv) {
        String base = xprv + "/84h/" + COIN_TYPE + "h/0h/";
        return new String[]{"wpkh(" + base + "0/*)", "wpkh(" + base + "1/*)"};
    }

    // ---- helpers --------------------------------------------------------------------------------

    static byte[] sha256(byte[] data) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(data);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    static byte[] hmac(String alg, byte[] key, byte[] data) {
        try {
            Mac mac = Mac.getInstance(alg);
            mac.init(new SecretKeySpec(key, alg));
            return mac.doFinal(data);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    /** PBKDF2 with the given HMAC, written out so it behaves the same on every Android version. */
    static byte[] pbkdf2(String alg, byte[] password, byte[] salt, int rounds, int length) {
        try {
            Mac mac = Mac.getInstance(alg);
            mac.init(new SecretKeySpec(password, alg));
            int hLen = mac.getMacLength();
            byte[] out = new byte[length];
            int blocks = (length + hLen - 1) / hLen;
            for (int b = 1; b <= blocks; b++) {
                mac.update(salt);
                mac.update(new byte[]{(byte) (b >>> 24), (byte) (b >>> 16), (byte) (b >>> 8), (byte) b});
                byte[] u = mac.doFinal();
                byte[] t = u.clone();
                for (int r = 1; r < rounds; r++) {
                    u = mac.doFinal(u);
                    for (int j = 0; j < t.length; j++) t[j] ^= u[j];
                }
                System.arraycopy(t, 0, out, (b - 1) * hLen, Math.min(hLen, length - (b - 1) * hLen));
            }
            return out;
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    private static final String B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";

    static String base58check(byte[] payload) {
        byte[] check = sha256(sha256(payload));
        byte[] data = Arrays.copyOf(payload, payload.length + 4);
        System.arraycopy(check, 0, data, payload.length, 4);
        BigInteger n = new BigInteger(1, data);
        StringBuilder sb = new StringBuilder();
        BigInteger base = BigInteger.valueOf(58);
        while (n.signum() > 0) {
            BigInteger[] qr = n.divideAndRemainder(base);
            sb.append(B58.charAt(qr[1].intValue()));
            n = qr[0];
        }
        for (byte b : data) {
            if (b != 0) break;
            sb.append('1');
        }
        return sb.reverse().toString();
    }
}
