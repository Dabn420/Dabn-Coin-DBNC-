// Dabn Coin miner dashboard. Everything shown comes from /api/stats on the gateway.
"use strict";

const $ = (id) => document.getElementById(id);
const ADDR_KEY = "dbnc.address";
let lastStats = null;

function fmtHashrate(h) {
  if (h == null || !isFinite(h)) return "–";
  const units = ["H/s", "kH/s", "MH/s", "GH/s", "TH/s"];
  let i = 0;
  while (h >= 1000 && i < units.length - 1) { h /= 1000; i++; }
  return (h >= 100 || i === 0 ? h.toFixed(0) : h.toFixed(2)) + " " + units[i];
}

function fmtBig(n) {
  if (n == null || !isFinite(n)) return "–";
  const units = ["", "K", "M", "G", "T", "P"];
  let i = 0;
  while (n >= 1000 && i < units.length - 1) { n /= 1000; i++; }
  return (i === 0 ? Math.round(n).toString() : n.toFixed(2)) + units[i];
}

function fmtCoins(n, digits = 2) {
  return n == null ? "–" : n.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits }) + " DBNC";
}

function ago(ts, now) {
  if (!ts) return "never";
  const s = Math.max(0, Math.round(now - ts));
  if (s < 60) return s + "s ago";
  if (s < 3600) return Math.round(s / 60) + "m ago";
  if (s < 86400) return Math.round(s / 3600) + "h ago";
  return Math.round(s / 86400) + "d ago";
}

function shortAddr(a) {
  return a.length > 22 ? a.slice(0, 12) + "…" + a.slice(-6) : a;
}

function cell(text, cls) {
  const td = document.createElement("td");
  td.textContent = text;
  if (cls) td.className = cls;
  return td;
}

function fillRows(tbody, rows, emptyText, cols) {
  tbody.replaceChildren();
  if (!rows.length) {
    const tr = document.createElement("tr");
    const td = cell(emptyText, "empty");
    td.colSpan = cols;
    tr.appendChild(td);
    tbody.appendChild(tr);
    return;
  }
  for (const r of rows) tbody.appendChild(r);
}

function updateCommands() {
  const addr = $("addr").value.trim() || "YOUR_DBNC_ADDRESS";
  const port = lastStats ? lastStats.gateway.stratum_port : 3333;
  const host = (location.hostname || "127.0.0.1") + ":" + port;
  const base = `xmrig.exe -o ${host} -u ${addr} -p x -a rx/0`;
  $("cmd-cpu").textContent = base;
  $("cmd-amd").textContent = base + " --opencl";
  $("cmd-nvidia").textContent = base + " --cuda";
}

function render(s) {
  lastStats = s;
  const n = s.network, g = s.gateway, now = s.now;
  // The node's estimate lags on a young chain; the network is at least as fast as this gateway.
  const netHash = Math.max(n.hashrate || 0, g.hashrate || 0);
  $("chain").textContent = { main: "mainnet", test: "testnet", regtest: "regtest" }[s.chain] || s.chain;
  $("height").textContent = n.height.toLocaleString();
  $("nethash").textContent = fmtHashrate(netHash);
  $("difficulty").textContent = fmtBig(n.difficulty);
  $("reward").textContent = fmtCoins(n.reward, n.reward < 1 ? 8 : 2);
  $("fees").textContent = n.fees > 0 ? "+ " + n.fees.toFixed(8) + " DBNC fees" : "";
  $("miners").textContent = g.miners.toString();
  $("workers").textContent = g.workers + (g.workers === 1 ? " worker" : " workers");
  $("gwhash").textContent = fmtHashrate(g.hashrate);
  $("found").textContent = g.blocks_found + (g.blocks_found === 1 ? " block found here" : " blocks found here");

  $("supplyfill").style.width = Math.max(0.5, 100 * n.supply / n.max_supply).toFixed(2) + "%";
  $("supplytext").textContent = `Mined so far: ${fmtCoins(n.supply, 2)} of ${fmtCoins(n.max_supply, 0)} ever ` +
    `(${(100 * n.supply / n.max_supply).toFixed(6)}%).`;
  if (n.next_change) {
    const days = n.blocks_to_change * 2 / 60 / 24;
    const when = days >= 730 ? Math.round(days / 365) + " years" : days >= 2 ? Math.round(days) + " days" : Math.round(days * 24) + " hours";
    const what = n.next_reward > 0 ? `the reward halves to ${n.next_reward.toLocaleString()} DBNC` : "the block reward ends (no new DBNC after that)";
    $("scheduletext").textContent = `Every block pays ${n.reward.toLocaleString()} DBNC. At block ${n.next_change.toLocaleString()} ${what}, ` +
      `in ${n.blocks_to_change.toLocaleString()} blocks (about ${when}).`;
  } else {
    $("scheduletext").textContent = "Every DBNC has been mined; miners now earn the fees.";
  }

  const mine = $("addr").value.trim();
  const minerRows = s.miners.map((m) => {
    const tr = document.createElement("tr");
    if (m.address === mine) tr.className = "mine";
    tr.append(cell(shortAddr(m.address), "mono"), cell(m.workers.length.toString()), cell(fmtHashrate(m.hashrate)),
      cell(`${m.accepted} / ${m.rejected} bad`), cell(m.blocks.toString()), cell(ago(m.last_share, now)));
    tr.title = m.address;
    return tr;
  });
  fillRows($("minerrows"), minerRows, "No miners yet. Be the first!", 6);

  const blockRows = s.blocks.map((b) => {
    const tr = document.createElement("tr");
    if (b.address === mine) tr.className = "mine";
    tr.append(cell(b.height.toLocaleString()), cell(b.hash.slice(0, 16) + "…", "mono"),
      cell(shortAddr(b.address) + (b.worker && b.worker !== "default" ? " · " + b.worker : ""), "mono"),
      cell(fmtCoins(b.reward)), cell(ago(b.time, now)));
    tr.title = b.hash;
    return tr;
  });
  fillRows($("blockrows"), blockRows, "No blocks found through this gateway yet.", 5);

  const me = s.miners.find((m) => m.address === mine);
  $("you").hidden = !me;
  if (me) {
    const myBlocks = s.blocks.filter((b) => b.address === mine).length;
    const fraction = netHash > 0 ? Math.min(1, me.hashrate / netHash) : 0;
    const share = (100 * fraction).toFixed(1);
    // Difficulty keeps blocks at about 720 a day, so your expected share of them is your share of the hashrate.
    const perDay = 720 * fraction;
    $("yousummary").textContent = `${fmtHashrate(me.hashrate)} on ${me.workers.length} ` +
      `${me.workers.length === 1 ? "computer" : "computers"}, about ${share}% of the network. ` +
      `At this speed you'd find about ${perDay.toFixed(1)} blocks a day (${(perDay * n.reward).toFixed(1)} DBNC); ` +
      `${myBlocks} found here so far.`;
    fillRows($("youworkers"), me.workers.map((w) => {
      const tr = document.createElement("tr");
      tr.append(cell(w.name), cell(fmtHashrate(w.hashrate)), cell(fmtBig(w.difficulty)),
        cell(`${w.accepted} / ${w.rejected} bad`), cell(ago(w.last_share, now)));
      return tr;
    }), "", 5);
  }
  updateCommands();
}

async function poll() {
  try {
    const r = await fetch("/api/stats", { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    render(await r.json());
    $("live").textContent = "live";
    $("live").className = "live on";
  } catch (e) {
    $("live").textContent = "offline";
    $("live").className = "live off";
  }
}

try { $("addr").value = localStorage.getItem(ADDR_KEY) || ""; } catch (e) {}
$("addr").addEventListener("input", () => {
  try { localStorage.setItem(ADDR_KEY, $("addr").value.trim()); } catch (e) {}
  if (lastStats) render(lastStats); else updateCommands();
});
$("copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("cmd-cpu").textContent);
    $("copy").textContent = "Copied!";
  } catch (e) {
    $("copy").textContent = "Select the command above and copy it";
  }
  setTimeout(() => { $("copy").textContent = "Copy CPU command"; }, 2000);
});
updateCommands();
poll();
setInterval(poll, 5000);
