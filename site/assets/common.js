// Shared helpers for the Dabn Coin website and explorer.
"use strict";

const DBNC = {
  repo: "https://github.com/Dabn420/Dabn-Coin-DBNC-",
  release: "https://github.com/Dabn420/Dabn-Coin-DBNC-/releases/latest/download/",

  async json(path) {
    const r = await fetch(path, { cache: "no-cache" });
    if (!r.ok) throw new Error(r.status === 404 ? "not found" : "HTTP " + r.status);
    return r.json();
  },

  esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  },

  // Satoshis (integer) -> "1,234.5 DBNC" with up to 8 decimals, trailing zeros removed.
  amount(sats, unit = true) {
    const neg = sats < 0;
    let s = Math.abs(sats);
    const whole = Math.floor(s / 1e8);
    let frac = String(s % 1e8).padStart(8, "0").replace(/0+$/, "");
    const txt = whole.toLocaleString("en-US") + (frac ? "." + frac : "");
    return (neg ? "−" : "") + txt + (unit ? " DBNC" : "");
  },

  num(n, digits = 0) {
    return Number(n).toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });
  },

  hashrate(h) {
    const u = ["H/s", "kH/s", "MH/s", "GH/s", "TH/s"];
    let i = 0;
    while (h >= 1000 && i < u.length - 1) { h /= 1000; i++; }
    return (h >= 100 ? h.toFixed(0) : h >= 10 ? h.toFixed(1) : h.toFixed(2)) + " " + u[i];
  },

  ago(t) {
    let s = Math.max(0, Math.round(Date.now() / 1000 - t));
    if (s < 60) return s + " s ago";
    if (s < 3600) return Math.floor(s / 60) + " min ago";
    if (s < 86400) return Math.floor(s / 3600) + " h " + Math.floor((s % 3600) / 60) + " min ago";
    return Math.floor(s / 86400) + " days ago";
  },

  date(t) {
    return new Date(t * 1000).toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric",
      hour: "numeric", minute: "2-digit", second: "2-digit" });
  },
};
