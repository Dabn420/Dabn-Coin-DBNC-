package com.dabnsdomain.dbncnode;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assume.assumeTrue;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import java.io.BufferedReader;
import java.io.File;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Base64;

/**
 * Mines real blocks on a local regtest node with BlockMaker and the dbncminer engine, and checks
 * the node accepts them (including a block with a SegWit payment, so the witness commitment is
 * exercised). Runs only when DBNC_DAEMON (a desktop dabncoind) and DBNC_MINER (a desktop build of
 * android/miner) are set, e.g.
 *   DBNC_DAEMON=build/bin/dabncoind DBNC_MINER=build-miner-host/dbncminer gradle :app:testReleaseUnitTest
 */
public class BlockMakerTest {
    private File dir;
    private int port;

    private Object rpc(String wallet, String method, Object params) throws Exception {
        String cookie = new String(Files.readAllBytes(new File(dir, "regtest/.cookie").toPath()), StandardCharsets.UTF_8).trim();
        HttpURLConnection http = (HttpURLConnection) new URL("http://127.0.0.1:" + port + (wallet == null ? "/" : "/wallet/" + wallet)).openConnection();
        http.setRequestMethod("POST");
        http.setDoOutput(true);
        http.setReadTimeout(300_000);
        http.setRequestProperty("Authorization", "Basic " + Base64.getEncoder().encodeToString(cookie.getBytes(StandardCharsets.UTF_8)));
        JSONObject body = new JSONObject().put("jsonrpc", "1.0").put("id", "t").put("method", method)
                .put("params", params == null ? new JSONArray() : params);
        try (OutputStream out = http.getOutputStream()) {
            out.write(body.toString().getBytes(StandardCharsets.UTF_8));
        }
        InputStream in = http.getResponseCode() < 400 ? http.getInputStream() : http.getErrorStream();
        JSONObject reply = new JSONObject(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        if (!reply.isNull("error")) throw new Exception(method + ": " + reply.get("error"));
        return reply.get("result");
    }

    @Test public void minesBlocksTheNodeAccepts() throws Exception {
        String daemon = System.getenv("DBNC_DAEMON"), miner = System.getenv("DBNC_MINER");
        assumeTrue("set DBNC_DAEMON and DBNC_MINER to run", daemon != null && miner != null);
        dir = Files.createTempDirectory("dbnc-blockmaker").toFile();
        port = 24400 + (int) (Math.random() * 500);
        Process node = new ProcessBuilder(new File(daemon).getAbsolutePath(), "-regtest", "-datadir=" + dir, "-rpcport=" + port,
                "-listen=0", "-printtoconsole=0", "-fallbackfee=0.0001").start();
        Process mp = null;
        try {
            for (int i = 0; ; i++) {
                try { rpc(null, "getblockchaininfo", null); break; } catch (Exception e) { if (i > 120) throw e; Thread.sleep(500); }
            }
            rpc(null, "createwallet", new JSONArray().put("w"));
            String addr = (String) rpc("w", "getnewaddress", null);
            rpc(null, "generatetoaddress", new JSONArray().put(101).put(addr));
            // A SegWit payment in the mempool, so the template carries a witness commitment.
            String other = (String) rpc("w", "getnewaddress", null);
            String paid = (String) rpc("w", "sendtoaddress", new JSONArray().put(other).put(1.25));

            JSONObject info = (JSONObject) rpc(null, "validateaddress", new JSONArray().put(addr));
            byte[] spk = BlockMaker.unhex(info.getString("scriptPubKey"));

            mp = new ProcessBuilder(new File(miner).getAbsolutePath(), "--threads", "2", "--mode", "light").start();
            BufferedReader out = new BufferedReader(new InputStreamReader(mp.getInputStream(), StandardCharsets.UTF_8));
            Writer in = new OutputStreamWriter(mp.getOutputStream(), StandardCharsets.UTF_8);
            assertTrue(out.readLine().startsWith("INFO"));

            for (int round = 0; round < 3; round++) {
                JSONObject gbt = (JSONObject) rpc(null, "getblocktemplate",
                        new JSONArray().put(new JSONObject().put("rules", new JSONArray().put("segwit"))));
                byte[] extra = {(byte) round, 0, 0, 0, 0, 0, 0, 1};
                BlockMaker.Work w = BlockMaker.make(gbt, spk, extra, System.currentTimeMillis() / 1000);
                if (round == 0) {
                    assertEquals("the payment is in the template", 1, w.txCount);
                    assertTrue(gbt.has("default_witness_commitment"));
                }
                in.write("KEY " + BlockMaker.hex(w.key) + "\n");
                in.flush();
                String ready;
                do { ready = out.readLine(); } while (ready != null && !ready.startsWith("READY"));
                assertNotNull(ready);
                in.write("JOB r" + round + " " + BlockMaker.hex(w.blob) + " " + w.targetHex + "\n");
                in.flush();
                String line;
                do { line = out.readLine(); } while (line != null && !line.startsWith("FOUND r" + round));
                assertNotNull("miner found a nonce", line);
                long nonce = Long.parseLong(line.split(" ")[2]);
                Object result = rpc(null, "submitblock", new JSONArray().put(w.blockHex(nonce)));
                assertTrue("node accepted block " + round + ": " + result, JSONObject.NULL.equals(result) || result == null);
                assertEquals(w.blockHash(nonce), rpc(null, "getbestblockhash", null));
                in.write("PAUSE\n");
                in.flush();
            }
            JSONObject tx = (JSONObject) rpc("w", "gettransaction", new JSONArray().put(paid));
            assertTrue("the SegWit payment was mined", tx.getInt("confirmations") >= 3);
            assertEquals(104, ((Number) rpc(null, "getblockcount", null)).intValue());
        } finally {
            if (mp != null) mp.destroy();
            try { rpc(null, "stop", null); } catch (Exception ignored) { }
            node.waitFor();
        }
    }

    @Test public void heightEncodingMatchesBip34() {
        assertEquals("51", BlockMaker.hex(BlockMaker.bip34Height(1)));
        assertEquals("0111", BlockMaker.hex(BlockMaker.bip34Height(17)));
        assertEquals("028000", BlockMaker.hex(BlockMaker.bip34Height(128)));
        assertEquals("03a08601", BlockMaker.hex(BlockMaker.bip34Height(100000)));
    }
}
