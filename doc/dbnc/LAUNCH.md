# Launching the Dabn Coin main network

A checklist for the person launching DBNC. Work through it in order. The rules in step 1 can never
be changed once people are mining, without every node upgrading at the same time (a hard fork).

## 1. Settle the rules

These are set now (see [TECHNICAL.md](TECHNICAL.md)):

- 2-minute blocks, 4.2 DBNC for every block found, no halvings, at most 420,420,000 DBNC
  (the reward ends at block 100,100,000, about 381 years after launch). Decided December 2026.
- RandomX (`rx/0`) proof of work, LWMA difficulty over 90 blocks.
- No premine: the genesis reward is unspendable.

Changing any of these after people start mining is a hard fork.

## 2. Run a public testnet first

Give the community a week or two on the testnet (`-testnet`, ports 34200 and 34199): install the
Windows wallet, mine with XMRig through a gateway, send coins around, restart nodes. Fix anything
that comes up before step 3.

## 3. Mine the real genesis block

The genesis block in the code is a placeholder dated 19 December 2026. On launch day, mine a new
one with that day's date and a headline from that day's news, which proves nobody mined in secret
before then:

```
cmake -S src/randomx -B mining/gateway/randomx-build -DBUILD_SHARED_LIBS=ON
cmake --build mining/gateway/randomx-build -j
python3 contrib/dbnc/genesis.py --network main --time <launch time, unix seconds> \
    --message "<a headline from that day, at most 75 characters>" --write
```

It rewrites the genesis constants in `src/kernel/chainparams.cpp`. Then update the expected main
genesis values in `src/test/dbnc_tests.cpp` (and, when the message changes, the genesis coinbase
txid in `src/qt/test/rpcnestedtests.cpp`), rebuild, and run `build/bin/test_bitcoin --run_test=dbnc_tests`.

**Use a launch time close to when mining starts.** A node treats itself as "still syncing" while
its newest block is more than 24 hours old, and on the main network it will not hand out mining
work while syncing or while it has no connections. If the genesis time is more than a day before
the first block is mined, start the gateway's node once with `-maxtipage=999999999` until the
first block is found, then restart it without that option.

## 4. Seed nodes

New nodes need to find each other. The client has four **fixed seed nodes** built in, all on one home
connection, each with its own forwarded port: the main node, an always-on Acer laptop running the
plain node (`dabncoind`, no wallet, no mining; added in v1.0.4), and three phones running the DBNC
Node app (`android/`, since v1.0.1). Nodes pick among the seeds at random; the order of the list does
not matter.

| Seed | Device |
|---|---|
| `76.135.37.18:24203` | Acer Swift 1 laptop (main node) |
| `76.135.37.18:24200` | Galaxy A20 |
| `76.135.37.18:24201` | Note 9 #1 |
| `76.135.37.18:24202` | Note 9 #2 |

The list lives in `contrib/seeds/nodes_main.txt`; after changing it, regenerate the C++ file with
`cd contrib/seeds && python3 generate-seeds.py . > ../../src/chainparamsseeds.h` and make a new
release. The main network has no DNS seeds, so the client uses the fixed seeds right away
(`-dnsseed` is turned off automatically).

The home address is dynamic: if the internet provider changes it, update the list and release
again, or add a DNS name (a dynamic DNS service such as Duck DNS) under `CMainParams` with
`vSeeds.emplace_back("<name>.");`. More seeds in other places (any always-on computer or small
server with port 24200 open) make the network sturdier. To check from outside that the seeds
answer, run the **Check public nodes** workflow in GitHub Actions.

The Acer runs `dabncoind` from `C:\DBNC Node` with `-datadir="C:\DBNC Node\data"` (settings:
`listen=1`, `port=24203`, `disablewallet=1`, `natpmp=0`, plus `addnode=` lines for the phones on the
home Wi-Fi). A Windows scheduled task named "DBNC Node" starts it at boot as SYSTEM and starts it
again within 5 minutes if it stops; Windows Firewall allows TCP 24203 for that program only; and the
laptop never sleeps while plugged in. A computer at home cannot reach the seeds through the home
internet address (the router has no hairpin NAT), so home machines list the nodes' Wi-Fi addresses
with `addnode=` (Acer `10.0.0.190:24203`, A20 `10.0.0.44:24200`, Note 9s `10.0.0.3:24201` and
`10.0.0.142:24202`).

An off-site node keeps the network up when the home connection or power is out: a Google Cloud
e2-micro in Oregon running the Linux node (`linux/release/`), set up with one command in Cloud
Shell; see `contrib/dbnc/cloud/README.md`. Once it has its address, add it to the seed list.

## 5. The mining gateway

Run at least one public gateway on a server next to a node (see [mining/README.md](../../mining/README.md)).
Open port **3333** for miners and **8420** for the dashboard (or put the dashboard behind a web
server with HTTPS). The gateway's node needs at least one connection, which is why the seed nodes
come first.

## 6. Release the Windows programs

1. Push a tag, for example `git tag v1.0.0 && git push origin v1.0.0`. The **Windows build**
   workflow builds the installer and programs (see the Actions tab).
2. Make a GitHub Release from the tag and attach `dabncoin-win64-setup.exe`, the zipped
   `dabncoin-windows-x64` folder and `SHA256SUMS.txt`.
3. The repository is private at the moment. People can only download the release once it is public.

## 7. Launch

Announce the launch time, the genesis block hash, the gateway address (`host:3333`), the dashboard
link and the release download, all at once. Start your own miners at the same moment as everyone
else: a fair launch means nobody, including you, mines before the announcement.

## After launch

- Ask people to wait for about 10 confirmations (20 minutes) before treating a large payment as
  final. A young network can be overpowered by someone renting more hashing power than everyone
  else together, so the more independent miners, the safer it is.
- In later releases, set `consensus.nMinimumChainWork` and `consensus.defaultAssumeValid` in
  `CMainParams` to a recent block (`dabncoin-cli getblockchaininfo` shows the chain work). This
  protects new nodes from being fed a fake low-work chain.
- Keep a copy of every release you publish, and announce upgrades well before they are needed.
- Check with someone who knows the rules where you live before selling DBNC or presenting it as
  an investment.

## Publishing a release

1. Raise the version in `CMakeLists.txt` (`CLIENT_VERSION_*`) and write the notes in
   `doc/dbnc/release-notes/v<version>.md`. If an Android app changed, replace it in
   `android/release/` (same file name) and put its SHA-256 in the notes. DBNC Miner needs no
   version of its own: the build writes the Dabn Coin version into it, so its window always shows
   the same number as the release (and the version of the node it is using, in gold if different).
2. Run **Actions → Windows build → Run workflow** and wait for it to finish (about 20 minutes).
3. Run **Actions → Publish release → Run workflow**. That's the only click. It takes the newest
   successful Windows build, reads its version, and creates the release `v<version>` at the commit
   that was built, with the installer, the zip, `DBNC-Node.apk`, `DBNC-Node-Only.apk`,
   `DBNC-Wallet.apk` and `SHA256SUMS.txt` for all of them. The APKs come from `android/release/` (an app that isn't
   there is carried over from the last release), must be signed with the Dabns Domain key, and
   must match any checksum written in the notes; otherwise nothing is published. The website's
   download buttons point at the newest release.

