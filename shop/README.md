# DBNC Shop

Sell Dabns Domain games and apps for Dabn Coin, with no server and no accounts: the website
(GitHub Pages) lists the items, buyers pay from their own wallet with the **DBNC Shop** Windows app,
and the explorer update on GitHub unlocks each paid order for that buyer only.

| File | What it is |
|---|---|
| `dbnc_shop.py` | the Windows app (`DBNC Shop.exe`); `--seller` opens the seller tools |
| `dbnc_shop_core.py` | order format and encryption, shared by everything here |
| `fulfill.py` | runs in `pages.yml` after the explorer data: finds orders, publishes unlocks |
| `test_shop_core.py`, `test_shop_e2e.py` | unit tests; a full purchase on regtest (`python3 shop/test_shop_e2e.py path/to/dabncoind`) |
| `../site/shop/` | the shop page, `catalog.json`, `orders.json`, `files/`, `download/DBNC-Shop-win64.zip` |
| `../.github/workflows/dbnc-shop.yml` | builds `DBNC-Shop-win64.zip` (tests, then a self-test of the .exe) |

## How a purchase works

1. Each item's file is encrypted with its own random key. That key is **sealed** to the shop's
   public key and published in `catalog.json` with the encrypted file.
2. The app makes a one-time key pair for the purchase and sends one transaction from the buyer's
   wallet: the price to the shop address, plus an OP_RETURN order
   `"DBNS" | 0x01 | item id (2 bytes) | one-time public key (33 bytes)`.
3. With every explorer update (~10 minutes) `fulfill.py` scans new blocks, checks each order paid
   at least the price, opens the item's sealed key with the shop's private key (GitHub secret
   `DBNC_SHOP_KEY`) and publishes it in `orders.json`, encrypted to the buyer's one-time key
   (secp256k1 ECDH, HKDF-SHA256, AES-256-GCM).
4. The app opens its unlock, downloads the encrypted file and decrypts it.

Underpaid orders and unknown items are listed but never unlocked. Orders that pay nothing to the
shop address are ignored. If an item's file is replaced, buyers get the new key automatically.

## Running the shop (seller)

1. **Set up once:** open `DBNC Shop.exe --seller` with the Dabn Coin wallet open and press
   **Set up the shop**. It makes the shop key (copy it into the GitHub secret `DBNC_SHOP_KEY`:
   Settings → Secrets and variables → Actions → New repository secret), takes a new receiving
   address from your wallet for the shop's payments, and writes `catalog.json` in the shop folder
   (`D:\Dabn Coin (DBNC)\Shop` on the main PC, else `Documents\DBNC Shop Seller`).
2. **Add an item:** name, description, price in DBNC, and the file people get. The tool encrypts
   the file into `files/` and adds it to `catalog.json`. Tick *Hidden* for a test item that only
   shows with `DBNC Shop.exe --show-hidden`.
3. **Publish:** copy `catalog.json` and `files/` into `site/shop/` in this repo and push (or ask
   Claude to). The next explorer update puts them live. Files over 100 MB go into a GitHub
   release instead; put the full download URL in the item's `file.url`.

The shop folder's **Keep private** subfolder has the shop key and each item's file key. Never
upload it.
