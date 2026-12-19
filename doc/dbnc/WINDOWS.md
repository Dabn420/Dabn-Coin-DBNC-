# Dabn Coin on Windows

Dabn Coin (DBNC) is made for Windows PCs: 64-bit Windows 10 or 11. An Android app is planned for
later. This guide covers installing the wallet, keeping your coins safe and mining DBNC with XMRig.

## Getting the programs

The **Windows build** workflow in this repository makes the Windows programs:

1. On GitHub, open the repository's **Actions** tab and choose **Windows build**.
2. Open the newest run with a green tick (the owner starts one with **Run workflow**).
3. Under **Artifacts** at the bottom, download **dabncoin-windows-x64**. It contains:
   - `dabncoin-win64-setup.exe`: the installer (the easiest way to get started)
   - `dabncoin-windows-x64\`: the same programs without installing, plus `mining\start-mining.bat` and the mining gateway (`mining\gateway`, with `randomx.dll`)
   - `SHA256SUMS.txt`: fingerprints to check the files against

When Dabn Coin goes public, the owner attaches these files to a **Release** on the repository
page, and that is where everyone else downloads them.

The programs are not signed with a paid Microsoft certificate, so Windows may say
**"Windows protected your PC"**. If the file came from this repository, choose **More info**
and then **Run anyway**. To check a file has not been changed, open Command Prompt in its folder,
run `certutil -hashfile dabncoin-win64-setup.exe SHA256` and compare the result with `SHA256SUMS.txt`.

## Installing the wallet

1. Run `dabncoin-win64-setup.exe` and follow the steps.
2. Start **Dabn Coin** from the Start menu.
3. The first time, it asks where to keep its data. The default, `%LOCALAPPDATA%\DabnCoin`, is fine.
4. If Windows Firewall asks, allow Dabn Coin on **private networks**. This lets other nodes connect to you, which helps the network.
5. The wallet connects to the network and downloads the block chain. The progress bar at the bottom shows how far it is.

The programs in the installer:

| Program | What it does |
|---|---|
| `dabncoin-qt.exe` | The wallet, with a window. This is what most people use. |
| `dabncoind.exe` | The node without a window, for running in the background or on a server. |
| `dabncoin-cli.exe` | Sends commands to a running node or wallet, e.g. `dabncoin-cli getblockcount`. |
| `dabncoin-wallet.exe`, `dabncoin-tx.exe`, `dabncoin-util.exe` | Tools for advanced users. |

## Your wallet and address

1. **File > Create Wallet**. Give it a name, tick **Encrypt Wallet**, and choose a strong passphrase.
2. **Receive > Create new receiving address**. Your address starts with `dbnc1`. This is what you give
   people who pay you, and what you put in the miner.
3. **Back up now: File > Backup Wallet**, and save the file somewhere other than this PC, for example a USB stick.
   Write the passphrase down and keep it apart from the backup.

If the PC breaks and you have no backup, or you forget the passphrase, the coins are gone for good.
Nobody, including the Dabn Coin developers, can get them back.

## Mining DBNC the easy way: DBNC Miner

**DBNC Miner** is one program that runs everything mining needs: the Dabn Coin node, the mining
gateway and XMRig. It comes with the Dabn Coin installer (the **DBNC Miner** box, ticked by default)
and puts a **DBNC Miner** shortcut on the desktop.

1. Paste your `dbnc1…` address under **Rewards go to** (wallet: **Receive > Create new receiving address**).
2. Press **Start mining**. The first time, DBNC Miner offers to download the official XMRig from
   github.com/xmrig and checks its files against known checksums before using it. It uses the wallet's
   node if the wallet is open with `server=1` in `dabncoin.conf`, and otherwise starts the node
   itself, hidden. Press **Stop mining** or close the window to stop everything.
3. Other PCs on your network can mine through this one: tick **Let other PCs on my network mine
   here** and point their XMRig at this PC's address, port 3333. The installer's **Windows Firewall
   rules** box (ticked by default) or the **Allow in Windows Firewall** button opens the ports for that.

Windows Security blocks or removes `xmrig.exe` as "potentially unwanted" on most PCs, which is why
XMRig is not inside the installer. Allow it in **Windows Security > Virus & threat protection >
Protection history**, or press **Choose xmrig.exe…** and pick an XMRig that Windows already allows.
Settings and the log (`DBNC Miner.log`) are kept next to the program, or in
`%LOCALAPPDATA%\DabnCoin` when it is installed in Program Files.

The rest of this section explains how to run the same parts by hand.

## Mining DBNC with XMRig

DBNC uses RandomX, the same algorithm as XMRig's `rx/0`. Processors (CPUs) mine it best. Graphics
cards work too but are much slower at it, so use them alongside the CPU, not instead of it.

1. **Download XMRig** from the official page, <https://github.com/xmrig/xmrig/releases>. Pick the file
   ending in `windows-x64.zip`, check its SHA256 against the list on that page, and unzip it.
2. **Allow it in Windows Security.** Microsoft Defender and most antivirus programs block every
   cryptocurrency miner as "potentially unwanted", because malware often hides miners on other
   people's PCs. If you downloaded XMRig from the official page, open **Windows Security > Virus &
   threat protection > Protection history**, choose the XMRig entry and click **Allow**. You can
   also add the XMRig folder under **Manage settings > Exclusions**. Only do this for that one folder.
3. **Set up the starter.** Copy [`mining/windows/start-mining.bat`](../../mining/windows/start-mining.bat)
   next to `xmrig.exe`. Right-click it, choose **Edit**, and fill in:
   - `ADDRESS`: your `dbnc1…` address.
   - `POOL`: the mining gateway, as `host:port`. Use the one published by the Dabn Coin community,
     or `127.0.0.1:3333` if you run your own gateway on this PC (see below).
   - `GPU`: leave it empty for CPU only, `--opencl` for an AMD card, or `--cuda` for an NVIDIA card.
     NVIDIA also needs the plugin from <https://github.com/xmrig/xmrig-cuda/releases>:
     put `xmrig-cuda.dll` next to `xmrig.exe`.
4. **Double-click `start-mining.bat`.** Lines that say `accepted` mean the gateway is receiving your work.
   Close the window to stop.

Tips:

- **Run XMRig as administrator once.** It can then turn on "huge pages" (after a restart), which
  makes RandomX noticeably faster.
- **On a laptop**, or to keep the PC usable, add `--cpu-max-threads-hint=50` after `%GPU%` in the
  batch file to use about half of the processor.
- If you prefer XMRig's own settings file, edit [`mining/windows/config.json`](../../mining/windows/config.json)
  the same way, put it next to `xmrig.exe` and start `xmrig.exe` directly.

### What to expect

The gateway is a *solo* gateway: when your PC finds a block, the whole reward, 4.2 DBNC plus the
fees, goes straight to your address. Rewards come as whole blocks, not a trickle, so the faster your
PC is compared with everyone else's, the more often you win one. The gateway's dashboard shows your
speed and how many blocks a day you can expect.

A new reward shows as **Immature** in the wallet and can be spent after 100 more blocks
(about 3 hours and 20 minutes). That rule stops coins from blocks that later drop out of the chain
from being spent.

## Running your own gateway on Windows

To mine on your own node instead of someone else's gateway:

1. Install **Python 3** from <https://www.python.org/downloads/windows/>.
2. In the wallet, open **Settings > Options**, tick **Enable RPC server** and restart the wallet.
   (Or add `server=1` to `dabncoin.conf`: **Settings > Options > Open Configuration File**.)
3. From the `dabncoin-windows-x64` download, open the `mining\gateway` folder, type `cmd` in
   Explorer's address bar and press Enter, then run:

   ```
   py dbnc-gateway.py
   ```

   Add `--network test` for the testnet.
4. Point XMRig at `127.0.0.1:3333` (other PCs on your network use this PC's address instead of 127.0.0.1).
5. Open <http://127.0.0.1:8420/> for the dashboard.

`randomx.dll` in the gateway folder lets the gateway check each piece of work itself. Without it
the gateway still works, and the node still checks every block. On the main network the node only
hands out work once it is connected to other nodes and up to date.

## Files and settings

- The data folder is `%LOCALAPPDATA%\DabnCoin` (paste that into Explorer's address bar). It holds
  the block chain, your wallets (`wallets\`) and `dabncoin.conf`.
- Example settings: [`share/examples/dabncoin.conf`](../../share/examples/dabncoin.conf).
- The **Dabn Coin (testnet)** shortcut in the Start menu runs the test network, where coins have
  no value. Use it to practise.
- Uninstalling (Settings > Apps) leaves the data folder and your wallets in place. Only delete the
  data folder once you have a backup of your wallet.
