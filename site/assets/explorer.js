// Dabn Coin explorer: a static single page that reads the JSON written by
// contrib/dbnc/explorer/build_data.py. Routes: #/  #/block/<n|hash>  #/tx/<id>  #/address/<a>  #/rich
"use strict";

const D = "../data/";
const view = document.getElementById("view");
const E = DBNC.esc;
let stats = null;
let refresh = null;

const link = {
  block: (h, text) => `<a href="#/block/${h}">${E(text ?? DBNC.num(h))}</a>`,
  tx: (id, short) => `<a class="hash${short ? " trunc" : ""}" href="#/tx/${id}">${E(id)}</a>`,
  addr: (a, short) => a ? `<a class="hash${short ? " trunc" : ""}" href="#/address/${a}">${E(a)}</a>` : `<span class="muted">no address</span>`,
};

async function getStats() {
  stats = await DBNC.json(D + "stats.json");
  document.getElementById("upd").textContent = "Last update " + DBNC.ago(stats.updated) + ".";
  return stats;
}

function notFound(what) {
  view.innerHTML = `<div class="panel notice"><h2>Not found</h2><p>${E(what)}</p>
    <p class="small">New blocks and transactions appear here within a few minutes.</p><p><a href="#/">Back to the explorer</a></p></div>`;
}

// ---- pages ------------------------------------------------------------------------------------

async function home() {
  const s = await getStats();
  const blocks = s.recent.map(b => `<tr>
      <td>${link.block(b.height)}</td>
      <td>${DBNC.ago(b.time)}</td>
      <td class="r">${b.ntx}</td>
      <td class="hide-sm">${link.addr(b.miner, true)}</td>
      <td class="r hide-sm">${DBNC.num(b.size)} B</td>
    </tr>`).join("");
  const pool = s.mempool.txs.length
    ? `<table><tr><th>Transaction</th><th class="r">Size</th><th class="r">Fee</th><th>Seen</th></tr>${s.mempool.txs.map(t => `<tr>
        <td class="hash"><span class="trunc">${E(t.txid)}</span></td><td class="r">${t.vsize} vB</td>
        <td class="r">${DBNC.amount(t.fee)}</td><td>${DBNC.ago(t.time)}</td></tr>`).join("")}</table>`
    : `<p class="muted">No transactions waiting. New ones go into the next block, usually within 2 minutes.</p>`;
  view.innerHTML = `
    <div class="cards">
      <div class="tile"><div class="k">Blocks</div><div class="v">${DBNC.num(s.height)}</div><div class="s">newest ${DBNC.ago(s.time)}</div></div>
      <div class="tile"><div class="k">Coins mined</div><div class="v">${DBNC.num(Math.floor(s.supply / 1e8))}</div><div class="s">DBNC of 420,420,000</div></div>
      <div class="tile"><div class="k">Network speed</div><div class="v">${DBNC.hashrate(s.hashps)}</div><div class="s">difficulty ${DBNC.num(s.difficulty, s.difficulty < 100 ? 4 : 0)}</div></div>
      <div class="tile"><div class="k">Transactions</div><div class="v">${DBNC.num(s.transactions)}</div><div class="s">${DBNC.num(s.addresses)} addresses</div></div>
    </div>
    <div class="stack">
      <div class="panel"><h2>Latest blocks</h2>
        <table><tr><th>Block</th><th>Found</th><th class="r">Txs</th><th class="hide-sm">Mined by</th><th class="r hide-sm">Size</th></tr>${blocks}</table>
        <div class="pager"><span class="muted small">Average time between blocks lately: ${s.avg_block_seconds ? Math.round(s.avg_block_seconds) + " s" : "–"} (target 120 s)</span>
          ${s.height >= s.recent.length ? link.block(s.height - s.recent.length, "Older blocks →") : ""}</div>
      </div>
      <div class="panel"><h2>Waiting transactions <span class="pill">${s.mempool.count}</span></h2>${pool}</div>
    </div>`;
  refresh = setTimeout(route, 60000);
}

async function block(id) {
  let height = Number(id);
  if (!/^\d+$/.test(id)) {
    height = await heightOfHash(id);
    if (height === null) return notFound("No block with hash " + id);
  }
  let b;
  try { b = await DBNC.json(D + "block/" + height + ".json"); } catch { return notFound("No block " + id + " yet."); }
  const s = stats || await getStats().catch(() => null);
  const conf = s ? s.height - b.height + 1 : b.confirmations;
  const txs = b.txs.map(t => `<tr>
      <td>${link.tx(t.txid, true)} ${t.coinbase ? '<span class="pill gold">reward</span>' : ""}</td>
      <td class="r hide-sm">${t.nin} → ${t.nout}</td>
      <td class="r">${DBNC.amount(t.total)}</td>
      <td class="r hide-sm">${t.coinbase ? "–" : DBNC.amount(t.fee)}</td></tr>`).join("");
  view.innerHTML = `
    <div class="title"><h1>Block ${DBNC.num(b.height)}</h1>${b.height === 0 ? '<span class="pill gold">genesis</span>' : ""}
      <span class="pill">${DBNC.num(conf)} confirmation${conf === 1 ? "" : "s"}</span></div>
    <div class="stack">
      <div class="panel"><div class="kv">
        <div>Hash</div><div class="hash">${E(b.hash)}</div>
        <div>Found</div><div>${DBNC.date(b.time)} <span class="muted">(${DBNC.ago(b.time)})</span></div>
        <div>Mined by</div><div>${link.addr(b.miner)}</div>
        <div>Reward</div><div>${DBNC.amount(b.reward)}${b.fees ? ` <span class="muted">(includes ${DBNC.amount(b.fees)} in fees)</span>` : ""}</div>
        <div>Transactions</div><div>${b.ntx}</div>
        <div>Difficulty</div><div>${DBNC.num(b.difficulty, 6)}</div>
        <div>Size</div><div>${DBNC.num(b.size)} bytes · weight ${DBNC.num(b.weight)}</div>
        <div>Merkle root</div><div class="hash">${E(b.merkleroot)}</div>
        <div>Bits / nonce / version</div><div class="mono">${E(b.bits)} / ${b.nonce} / 0x${(b.version >>> 0).toString(16)}</div>
        <div>Previous block</div><div>${b.prev ? `<a class="hash" href="#/block/${b.height - 1}">${E(b.prev)}</a>` : "–"}</div>
        <div>Next block</div><div>${b.next ? `<a class="hash" href="#/block/${b.height + 1}">${E(b.next)}</a>` : "<span class='muted'>not found yet</span>"}</div>
      </div></div>
      <div class="panel"><h2>Transactions</h2>
        <table><tr><th>Transaction</th><th class="r hide-sm">In → out</th><th class="r">Amount</th><th class="r hide-sm">Fee</th></tr>${txs}</table></div>
      <div class="pager">${b.height > 0 ? link.block(b.height - 1, "← Block " + DBNC.num(b.height - 1)) : "<span></span>"}
        ${b.next ? link.block(b.height + 1, "Block " + DBNC.num(b.height + 1) + " →") : ""}</div>
    </div>`;
}

async function tx(id) {
  let t;
  try { t = await DBNC.json(D + "tx/" + id + ".json"); } catch {
    const s = stats || await getStats().catch(() => null);
    if (s && s.mempool.txs.some(x => x.txid === id)) {
      view.innerHTML = `<div class="panel notice"><h2>Waiting to be mined</h2><p class="hash">${E(id)}</p>
        <p>This transaction is waiting for the next block. Details appear here once it's in a block.</p></div>`;
      return;
    }
    return notFound("No transaction " + id);
  }
  const s = stats || await getStats().catch(() => null);
  const conf = s ? s.height - t.height + 1 : t.confirmations;
  const ins = t.coinbase
    ? `<div class="io"><span class="gold">New coins</span> <span class="muted">(block reward)</span><span class="amt">${DBNC.amount(t.total)}</span></div>`
    : t.in.map(i => `<div class="io">${link.addr(i.addr)}<span class="amt">${DBNC.amount(i.value)}</span>
        <div class="small muted">from ${link.tx(i.txid, true)} #${i.n}</div></div>`).join("");
  const outs = t.out.map(o => `<div class="io">${o.addr ? link.addr(o.addr) : `<span class="muted">${E(o.kind || "no address")}</span>`}
      <span class="amt">${DBNC.amount(o.value)}</span>
      <div class="small muted">${o.spent ? "spent in " + link.tx(o.spent, true) : o.value > 0 && o.addr ? "not spent yet" : ""}</div></div>`).join("");
  const immature = t.coinbase && conf < 101 ? ` <span class="pill">spendable after ${101 - conf} more blocks</span>` : "";
  view.innerHTML = `
    <div class="title"><h1>Transaction</h1>${t.coinbase ? '<span class="pill gold">block reward</span>' : ""}
      <span class="pill">${DBNC.num(conf)} confirmation${conf === 1 ? "" : "s"}</span>${immature}</div>
    <div class="stack">
      <div class="panel"><div class="kv">
        <div>ID</div><div class="hash">${E(t.txid)}</div>
        <div>In block</div><div>${link.block(t.height)} · ${DBNC.date(t.time)}</div>
        <div>Amount</div><div>${DBNC.amount(t.total)}</div>
        <div>Fee</div><div>${t.coinbase ? "–" : DBNC.amount(t.fee) + ` <span class="muted">(${(t.fee / t.vsize).toFixed(1)} sat/vB)</span>`}</div>
        <div>Size</div><div>${t.size} bytes · ${t.vsize} vB</div>
      </div></div>
      <div class="panel"><div class="flow">
        <div><h3>From</h3>${ins}</div><div class="arrow">➜</div><div><h3>To</h3>${outs}</div>
      </div></div>
    </div>`;
}

async function address(a) {
  let d;
  try { d = await DBNC.json(D + "addr/" + encodeURIComponent(a) + ".json"); } catch {
    return notFound("No transactions for address " + a + " yet.");
  }
  const rows = d.txs.map(t => `<tr><td>${link.tx(t.txid, true)}</td><td>${link.block(t.height)}</td>
      <td class="hide-sm">${DBNC.ago(t.time)}</td><td class="r ${t.delta >= 0 ? "pos" : "neg"}">${t.delta >= 0 ? "+" : ""}${DBNC.amount(t.delta)}</td></tr>`).join("");
  view.innerHTML = `
    <div class="title"><h1>Address</h1>${d.mined ? `<span class="pill gold">miner · ${DBNC.num(d.mined)} blocks</span>` : ""}</div>
    <div class="stack">
      <div class="panel"><div class="kv">
        <div>Address</div><div class="hash">${E(d.address)}</div>
        <div>Balance</div><div class="gold" style="font-size:22px;font-weight:700">${DBNC.amount(d.balance)}</div>
        <div>Received</div><div>${DBNC.amount(d.received)}</div>
        <div>Sent</div><div>${DBNC.amount(d.sent)}</div>
        <div>Transactions</div><div>${DBNC.num(d.ntx)}</div>
      </div>
      <p class="small muted">Balance includes new block rewards that can't be spent until 100 blocks later.</p></div>
      <div class="panel"><h2>Transactions</h2>
        <table><tr><th>Transaction</th><th>Block</th><th class="hide-sm">When</th><th class="r">Change</th></tr>${rows}</table>
        ${d.ntx > d.txs.length ? `<p class="small muted">Showing the newest ${d.txs.length} of ${DBNC.num(d.ntx)}.</p>` : ""}</div>
    </div>`;
}

async function rich() {
  const list = await DBNC.json(D + "rich.json");
  const s = stats || await getStats().catch(() => null);
  const total = s ? s.supply : list.reduce((x, r) => x + r.balance, 0);
  view.innerHTML = `<div class="title"><h1>Top addresses</h1></div>
    <div class="panel"><table><tr><th>#</th><th>Address</th><th class="r">Balance</th><th class="r hide-sm">Share</th></tr>
    ${list.map((r, i) => `<tr><td>${i + 1}</td><td>${link.addr(r.address, true)} ${r.mined ? `<span class="pill gold">miner</span>` : ""}</td>
      <td class="r">${DBNC.amount(r.balance)}</td><td class="r hide-sm">${total ? (100 * r.balance / total).toFixed(2) + "%" : ""}</td></tr>`).join("")}
    </table></div>`;
}

// ---- search -----------------------------------------------------------------------------------

async function heightOfHash(hash) {
  hash = hash.toLowerCase();
  try {
    const table = await DBNC.json(D + "hash/" + hash.slice(0, 2) + ".json");
    return hash in table ? table[hash] : null;
  } catch { return null; }
}

async function search(q) {
  q = q.trim();
  if (!q) return;
  if (/^\d+$/.test(q)) return go("#/block/" + q);
  if (/^[0-9a-fA-F]{64}$/.test(q)) {
    const h = await heightOfHash(q);
    return go(h !== null ? "#/block/" + h : "#/tx/" + q.toLowerCase());
  }
  return go("#/address/" + q);
}

function go(hash) {
  if (location.hash === hash) route(); else location.hash = hash;
}

// ---- router -----------------------------------------------------------------------------------

async function route() {
  clearTimeout(refresh);
  const parts = (location.hash.replace(/^#\/?/, "") || "").split("/");
  const [page, arg] = [parts[0], decodeURIComponent(parts.slice(1).join("/"))];
  window.scrollTo(0, 0);
  try {
    if (page === "block" && arg) await block(arg);
    else if (page === "tx" && arg) await tx(arg);
    else if ((page === "address" || page === "addr") && arg) await address(arg);
    else if (page === "rich") await rich();
    else await home();
  } catch (e) {
    view.innerHTML = `<div class="panel notice"><h2>Explorer data unavailable</h2><p>${E(e.message)}</p>
      <p class="small">The explorer updates every few minutes; try again shortly.</p></div>`;
  }
  document.title = (page ? page[0].toUpperCase() + page.slice(1) + " · " : "") + "Explorer · Dabn Coin (DBNC)";
}

document.getElementById("search").addEventListener("submit", e => {
  e.preventDefault();
  search(document.getElementById("q").value);
});
window.addEventListener("hashchange", route);
route();
