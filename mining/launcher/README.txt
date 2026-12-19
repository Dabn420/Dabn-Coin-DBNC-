DBNC Miner - Dabn Coin node, mining gateway and miner in one program
====================================================================

Double-click "DBNC Miner.exe", paste your DBNC address (Dabn Coin wallet > Receive), press
Start mining. Every block you find pays 4.2 DBNC straight to that address.

What it runs
  node\dabncoind.exe   the Dabn Coin node (hidden). If the Dabn Coin wallet is already open with
                       server=1 in its dabncoin.conf, DBNC Miner uses the wallet's node instead.
  (inside the program) the solo mining gateway; dashboard at http://127.0.0.1:8420/
  xmrig\xmrig.exe      XMRig 6.27.0 (official build, GPL-3.0, https://github.com/xmrig/xmrig),
                       mining RandomX on the processor.

Windows Security
  Windows Security treats every cryptocurrency miner as "potentially unwanted" and may remove
  xmrig.exe. If DBNC Miner says xmrig.exe is missing: Windows Security > Virus & threat
  protection > Protection history > the XMRig entry > Allow. Or use "Choose xmrig.exe..." to
  point DBNC Miner at an XMRig you already have.

Windows Firewall
  Only needed for other PCs or for a public node. The "Allow in Windows Firewall" button adds:
    - DBNC Miner: TCP 3333 (miners) and 8420 (dashboard), from your own network only
    - the Dabn Coin node and wallet: TCP 24200, for Dabn Coin peers
  Tick "Let other PCs on my network mine here" so other PCs can use this PC as their gateway
  (they point XMRig at this PC's address, port 3333).

Settings are saved in "DBNC Miner settings.json" next to the program (or in
%LOCALAPPDATA%\DabnCoin when this folder is read-only), along with DBNC Miner.log.
