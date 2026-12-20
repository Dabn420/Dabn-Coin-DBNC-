package com.dabnsdomain.dbncwallet;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Checks the phrase and master-key code against the official BIP39 test vectors (Trezor's). */
public class SeedTest {
    private static String read(String name) throws Exception {
        try (InputStream in = SeedTest.class.getClassLoader().getResourceAsStream(name)) {
            assertNotNull(name, in);
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private static String[] wordlist() throws Exception {
        try (InputStream in = SeedTest.class.getClassLoader().getResourceAsStream("bip39-english.txt")) {
            if (in != null) return new String(in.readAllBytes(), StandardCharsets.UTF_8).trim().split("\n");
        }
        return new String(java.nio.file.Files.readAllBytes(
                java.nio.file.Paths.get("src/main/assets/bip39-english.txt")), StandardCharsets.UTF_8).trim().split("\n");
    }

    private static byte[] hex(String s) {
        byte[] out = new byte[s.length() / 2];
        for (int i = 0; i < out.length; i++) out[i] = (byte) Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return out;
    }

    private static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder();
        for (byte x : b) sb.append(String.format("%02x", x & 0xff));
        return sb.toString();
    }

    @Test public void officialVectors() throws Exception {
        String[] list = wordlist();
        assertEquals(2048, list.length);
        List<String> strings = new ArrayList<>();
        Matcher m = Pattern.compile("\"([^\"]*)\"").matcher(read("bip39-vectors.json"));
        while (m.find()) strings.add(m.group(1));
        strings.remove(0); // "english"
        assertEquals(0, strings.size() % 4);
        int n = 0;
        for (int i = 0; i < strings.size(); i += 4, n++) {
            byte[] entropy = hex(strings.get(i));
            String phrase = strings.get(i + 1), seedHex = strings.get(i + 2), xprv = strings.get(i + 3);
            List<String> words = Seed.fromEntropy(entropy, list);
            assertEquals(phrase, String.join(" ", words));
            assertNull(Seed.check(Seed.words(phrase), list));
            byte[] seed = Seed.toSeed(words, "TREZOR");
            assertEquals(seedHex, hex(seed));
            assertEquals(xprv, Seed.masterXprv(seed));
        }
        assertEquals(24, n);
    }

    @Test public void catchesMistakes() throws Exception {
        String[] list = wordlist();
        String good = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about";
        assertNull(Seed.check(Seed.words("  Abandon, abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon ABOUT "), list));
        assertNotNull(Seed.check(Seed.words(good.replace("about", "abandon")), list));   // bad checksum
        assertNotNull(Seed.check(Seed.words(good.replace("about", "abuot")), list));     // not a word
        assertNotNull(Seed.check(Seed.words(good.substring(8)), list));                 // 11 words
    }

    @Test public void newPhrasesAreValidAndDifferent() throws Exception {
        String[] list = wordlist();
        List<String> a = Seed.generate(list), b = Seed.generate(list);
        assertEquals(12, a.size());
        assertNull(Seed.check(a, list));
        assertTrue(!a.equals(b));
    }

    @Test public void descriptorsUseDbncCoinType() {
        String[] d = Seed.descriptors("xprvTEST");
        assertEquals("wpkh(xprvTEST/84h/4200h/0h/0/*)", d[0]);
        assertEquals("wpkh(xprvTEST/84h/4200h/0h/1/*)", d[1]);
    }
}
