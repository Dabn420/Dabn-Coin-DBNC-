package com.dabnsdomain.dbncnode;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;

/**
 * Turns a getblocktemplate answer into something to mine, the same way the PC's mining gateway
 * does (mining/gateway/dbnc-gateway.py): a coinbase paying the rewards address, the merkle root,
 * the 87-byte DBNC proof-of-work blob (nonce at byte 39), the RandomX key, and the finished block
 * once a nonce is found. Plain Java (plus org.json) so it can be tested on a PC.
 */
final class BlockMaker {
    static final int NONCE_OFFSET = 39;
    private static final byte[] TAG = "DBNCPOW".getBytes(StandardCharsets.US_ASCII);
    private static final byte[] COINBASE_TAG = "/DBNC Node phone/".getBytes(StandardCharsets.US_ASCII);
    private static final long RANDOMX_EPOCH_SECONDS = 7L * 24 * 60 * 60;

    /** One block to work on. */
    static final class Work {
        int height;
        long reward;          // in DBNC's smallest unit
        int version;
        long bits;
        long time;
        String targetHex;     // big-endian, 64 hex digits
        byte[] prevHash;      // internal byte order
        byte[] merkleRoot;
        byte[] coinbase;
        byte[] txData;
        int txCount;
        byte[] key;           // RandomX key
        byte[] blob;          // nonce bytes are zero

        byte[] header(long nonce) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            le32(out, version);
            out.write(prevHash, 0, 32);
            out.write(merkleRoot, 0, 32);
            le32(out, time);
            le32(out, bits);
            le32(out, nonce);
            return out.toByteArray();
        }

        /** The block, as submitblock wants it. */
        String blockHex(long nonce) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] h = header(nonce);
            out.write(h, 0, h.length);
            byte[] n = varint(1 + txCount);
            out.write(n, 0, n.length);
            out.write(coinbase, 0, coinbase.length);
            out.write(txData, 0, txData.length);
            return hex(out.toByteArray());
        }

        /** The block hash (block ID) as shown in explorers. */
        String blockHash(long nonce) {
            return hex(reverse(sha256d(header(nonce))));
        }

        /** Expected number of hashes to find a block. */
        double difficulty() {
            BigInteger t = new BigInteger(targetHex, 16);
            return new java.math.BigDecimal(BigInteger.ONE.shiftLeft(256))
                    .divide(new java.math.BigDecimal(t.add(BigInteger.ONE)), java.math.MathContext.DECIMAL64).doubleValue();
        }
    }

    private BlockMaker() {}

    static Work make(JSONObject gbt, byte[] scriptPubKey, byte[] extranonce, long nowSeconds) throws Exception {
        Work w = new Work();
        w.height = gbt.getInt("height");
        w.prevHash = reverse(unhex(gbt.getString("previousblockhash")));
        w.version = gbt.getInt("version");
        w.bits = Long.parseLong(gbt.getString("bits"), 16);
        w.targetHex = gbt.getString("target");
        w.reward = gbt.getLong("coinbasevalue");
        w.time = Math.max(gbt.getLong("mintime"), nowSeconds);
        byte[] commitment = unhex(gbt.optString("default_witness_commitment", ""));

        JSONArray txs = gbt.getJSONArray("transactions");
        w.txCount = txs.length();
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        List<byte[]> txids = new ArrayList<>();
        for (int i = 0; i < txs.length(); i++) {
            JSONObject t = txs.getJSONObject(i);
            byte[] raw = unhex(t.getString("data"));
            data.write(raw, 0, raw.length);
            txids.add(reverse(unhex(t.getString("txid"))));
        }
        w.txData = data.toByteArray();

        // Coinbase: BIP34 height, extranonce and a tag in the input script; the reward output and
        // (with SegWit transactions) the witness commitment.
        ByteArrayOutputStream ss = new ByteArrayOutputStream();
        write(ss, bip34Height(w.height));
        write(ss, push(extranonce));
        write(ss, push(COINBASE_TAG));
        byte[] scriptSig = ss.toByteArray();

        ByteArrayOutputStream body = new ByteArrayOutputStream();
        body.write(1);                                    // one input
        write(body, new byte[32]);
        write(body, new byte[]{(byte) 0xff, (byte) 0xff, (byte) 0xff, (byte) 0xff});
        write(body, varint(scriptSig.length));
        write(body, scriptSig);
        write(body, new byte[]{(byte) 0xff, (byte) 0xff, (byte) 0xff, (byte) 0xff});
        write(body, varint(commitment.length > 0 ? 2 : 1));
        le64(body, w.reward);
        write(body, varint(scriptPubKey.length));
        write(body, scriptPubKey);
        if (commitment.length > 0) {
            le64(body, 0);
            write(body, varint(commitment.length));
            write(body, commitment);
        }
        byte[] version = {2, 0, 0, 0}, locktime = {0, 0, 0, 0};
        byte[] bodyBytes = body.toByteArray();
        byte[] txid = sha256d(concat(version, bodyBytes, locktime));
        if (commitment.length > 0) {
            byte[] witness = new byte[2 + 32];
            witness[0] = 1;      // one witness item
            witness[1] = 0x20;   // 32 bytes: the witness reserved value (zeros)
            w.coinbase = concat(version, new byte[]{0, 1}, bodyBytes, witness, locktime);
        } else {
            w.coinbase = concat(version, bodyBytes, locktime);
        }

        byte[] root = txid;
        for (byte[] sibling : merkleBranch(txids)) root = sha256d(concat(root, sibling));
        w.merkleRoot = root;
        w.key = randomxKey(w.time);

        ByteArrayOutputStream blob = new ByteArrayOutputStream();
        write(blob, TAG);
        write(blob, w.prevHash);
        le32(blob, 0);                                    // nonce, filled in by the miner
        write(blob, w.merkleRoot);
        le32(blob, w.time);
        le32(blob, w.bits);
        le32(blob, w.version);
        w.blob = blob.toByteArray();
        if (w.blob.length != 87) throw new IllegalStateException("blob is " + w.blob.length + " bytes");
        return w;
    }

    static byte[] randomxKey(long time) {
        return sha256(("Dabn Coin DBNC RandomX epoch " + (time / RANDOMX_EPOCH_SECONDS)).getBytes(StandardCharsets.US_ASCII));
    }

    /** Sibling hashes on the path from the coinbase (position 0) to the merkle root. */
    static List<byte[]> merkleBranch(List<byte[]> txids) {
        List<byte[]> branch = new ArrayList<>();
        List<byte[]> layer = new ArrayList<>();
        layer.add(null);
        layer.addAll(txids);
        while (layer.size() > 1) {
            branch.add(layer.get(1));
            if (layer.size() % 2 == 1) layer.add(layer.get(layer.size() - 1));
            List<byte[]> next = new ArrayList<>();
            next.add(null);
            for (int i = 2; i < layer.size(); i += 2) next.add(sha256d(concat(layer.get(i), layer.get(i + 1))));
            layer = next;
        }
        return branch;
    }

    static byte[] bip34Height(int height) {
        if (height >= 1 && height <= 16) return new byte[]{(byte) (0x50 + height)};
        ByteArrayOutputStream n = new ByteArrayOutputStream();
        long v = height;
        while (v > 0) {
            n.write((int) (v & 0xff));
            v >>= 8;
        }
        byte[] b = n.toByteArray();
        if (b.length > 0 && (b[b.length - 1] & 0x80) != 0) b = concat(b, new byte[]{0});
        return push(b);
    }

    // ---- bytes ----------------------------------------------------------------------------------

    static byte[] push(byte[] data) {
        if (data.length > 75) throw new IllegalArgumentException("push too long");
        return concat(new byte[]{(byte) data.length}, data);
    }

    static byte[] varint(long n) {
        if (n < 0xfd) return new byte[]{(byte) n};
        if (n <= 0xffff) return new byte[]{(byte) 0xfd, (byte) n, (byte) (n >> 8)};
        return new byte[]{(byte) 0xfe, (byte) n, (byte) (n >> 8), (byte) (n >> 16), (byte) (n >> 24)};
    }

    static void le32(ByteArrayOutputStream out, long v) {
        for (int i = 0; i < 4; i++) out.write((int) (v >> (8 * i)) & 0xff);
    }

    static void le64(ByteArrayOutputStream out, long v) {
        for (int i = 0; i < 8; i++) out.write((int) (v >> (8 * i)) & 0xff);
    }

    static void write(ByteArrayOutputStream out, byte[] b) {
        out.write(b, 0, b.length);
    }

    static byte[] concat(byte[]... parts) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (byte[] p : parts) out.write(p, 0, p.length);
        return out.toByteArray();
    }

    static byte[] reverse(byte[] b) {
        byte[] r = new byte[b.length];
        for (int i = 0; i < b.length; i++) r[i] = b[b.length - 1 - i];
        return r;
    }

    static byte[] sha256(byte[] b) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(b);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    static byte[] sha256d(byte[] b) {
        return sha256(sha256(b));
    }

    static byte[] unhex(String s) {
        byte[] out = new byte[s.length() / 2];
        for (int i = 0; i < out.length; i++) out[i] = (byte) Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return out;
    }

    static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder(b.length * 2);
        for (byte x : b) sb.append(Character.forDigit((x >> 4) & 15, 16)).append(Character.forDigit(x & 15, 16));
        return sb.toString();
    }
}
