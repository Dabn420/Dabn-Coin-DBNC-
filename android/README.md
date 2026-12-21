# DBNC Node for Android

A small app that runs a Dabn Coin node (no wallet) on a 64-bit Android phone, so PCs on the same
Wi-Fi always have a peer to connect to. Made for a spare, always-on phone such as a Galaxy A20.

The screen shows whether the node is running, its block count and peers, and the line to add to
the PC's `dabncoin.conf` (for example `addnode=192.168.1.23:24200`). The node starts again by itself
when the phone turns on. Keep the phone on Wi-Fi and plugged in, and allow the app to run in the
background (the button on its screen).

## Build

```
ANDROID_NDK=/path/to/android-ndk-r28c android/build-node.sh    # node -> app/src/main/jniLibs
cd android && gradle assembleRelease                              # -> app/build/outputs/apk/release/
```

Needs the Android NDK and SDK (platform 35), CMake, Gradle 8.14 and the Boost headers. The APK is
signed with `android/dbnc-node.keystore` (not in Git; a copy is kept with the APK backups), alias
`dbncnode`, password `android`. Use the same keystore for every build so updates install over the
installed app.

## As a public seed node

Several phones can share one home internet address. Each listens on its own port and the router
forwards that port to it:

| Phone | Port |
|---|---|
| Galaxy A20 | 24200 |
| Note 9 #1 | 24201 |
| Note 9 #2 | 24202 |

Port 24203 is taken too: the Acer laptop runs the main DBNC node there (see `doc/dbnc/LAUNCH.md`).

On the app's screen, **Public node → Change settings** sets the port, the home internet address to
announce (optional) and the **linked nodes**: the other DBNC phones on the same Wi-Fi (`ip:port`). The
node keeps a connection to each linked node, so the phones back each other up. The settings can also be
given over USB from a PC:

    adb shell am start -n com.dabnsdomain.dbncnode/.MainActivity --es port 24201 --es public_ip 76.1.2.3 --es links 10.0.0.44:24200

Give each phone a fixed address first (on Samsung phones set the Wi-Fi network's MAC address type to
*Phone MAC*; on an Xfinity gateway, creating the port forward in the Xfinity app reserves the address).
Your home's internet address becomes public to everyone who connects. See doc/dbnc/LAUNCH.md.

## Mining on the phone (DBNC Node 1.4)

The Mining panel (off by default) solo-mines DBNC with the phone's own node, like DBNC Miner on a PC:
`BlockMaker` turns `getblocktemplate` into a coinbase paying the chosen address, the merkle root and
the 87-byte DBNC proof-of-work blob, and `libdbncminer.so` (`android/miner`, built from `src/randomx`
by `android/build-miner.sh`) hashes it with RandomX on the chosen number of threads. A found block
goes back to the node with `submitblock`.

- **Suggestion**: `PhoneProfile` groups the CPU cores by top speed and suggests one thread per fast
  core (the slowest cluster is left for the node and Android), and fast mode (2 GB dataset, about
  5× faster) from about 5 GB of memory; light mode below. You can change both.
- **Warning**: mining stays off on a phone until someone accepts the damage warning there ("I accept
  the risk"), however it was switched on. Dabn Coin (DBNC) is not liable for any damage.
- **Safety**: only while charging (default), pauses above 37 °C battery temperature (adjustable,
  30–50 °C) or when Android reports severe heat, and starts again below 31 °C (adjustable, at
  least 2 °C under the pause). Mining threads run at low priority.
- **Over USB**: `adb shell am start -n com.dabnsdomain.dbncnode/.MainActivity --es mine on
  --es mine_address dbnc1q... [--es mine_threads 4] [--es mine_mode fast|light] [--es mine_charging yes|no]
  [--es mine_max_temp 37] [--es mine_resume_temp 31]`
- **Test**: `DBNC_DAEMON=build/bin/dabncoind DBNC_MINER=build-miner-host/dbncminer gradle :app:testReleaseUnitTest`
  mines three blocks on a regtest node (one with a SegWit payment) and checks they're accepted.
  Build the PC miner with `cmake -S android/miner -B build-miner-host && cmake --build build-miner-host`.

# DBNC Wallet for Android

`wallet/` is a separate app, **DBNC Wallet** (`com.dabnsdomain.dbncwallet`): a Dabn Coin wallet
that runs its own node on the phone (the same program, built with the wallet), so it needs no
server and trusts no one. The node runs while the wallet is open and for 3 minutes after; it only
connects out (`-listen=0`) and uses RPC port 24198, so it can sit next to DBNC Node on one phone.

- **Recovery phrase**: 12 BIP39 words made on the phone. The app turns them into a BIP32 master
  key and gives the node's descriptor wallet `wpkh(xprv/84h/4200h/0h/0/*)` and `.../1/*`, so the
  same words give the same `dbnc1q…` addresses in any wallet that follows BIP84 with coin type 4200.
- **Storage**: the node's wallet is encrypted with a random passphrase. That passphrase and the
  phrase are kept encrypted with a key in the Android Keystore. Screenshots of the phrase are blocked.
- **Lock**: a PIN (only a salted PBKDF2 hash is stored) or fingerprint opens the app, approves
  payments and shows the phrase. After 5 wrong PINs it makes you wait, longer each time.
- **Extras**: QR codes (show, and scan with the camera), address book, links to the block explorer.
- **Extra nodes**: at home most routers don't let a phone reach the public nodes through the home's
  own internet address, so Settings takes the Wi-Fi addresses of DBNC Node phones (also settable
  over USB: `adb shell am start -n com.dabnsdomain.dbncwallet/.MainActivity --es nodes 10.0.0.44:24200`).

Build:

```
# the node program with the wallet (needs the SQLite amalgamation: sqlite3.c + sqlite3.h)
ANDROID_NDK=/path/to/android-ndk SQLITE_SRC=/path/to/sqlite WALLET=1 android/build-node.sh
cd android && gradle :wallet:testReleaseUnitTest :wallet:assembleRelease
```

`SeedTest` checks the phrase and master-key code against the official BIP39 test vectors.
`contrib/dbnc/wallet_flow_test.py` runs the wallet's RPC steps against a desktop `dabncoind`
(create, address check against an independent BIP32 derivation, fee preview, send, send all, restore).

## DBNC Node Only (no mining)

`gradle :app:assembleRelease -PnodeOnly` builds **DBNC Node Only**: the same node, with no Mining panel
and no miner program inside (package `com.dabnsdomain.dbncnode.only`, label "DBNC Node Only"). It is
for phones that should only ever run the node. It uses the same ports as DBNC Node, so a phone runs
one or the other. On mobile data a phone node can connect out but cannot be reached from outside
(carriers block incoming connections), so it is not a public node there.
