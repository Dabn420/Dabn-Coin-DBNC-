# Launching the Dabn Coin main network

A checklist for the person launching DBNC. Work through it in order. The rules in step 1 can never
be changed once people are mining, without every node upgrading at the same time (a hard fork).

## 1. Settle the rules

These are set now (see [TECHNICAL.md](TECHNICAL.md)):

- 2-minute blocks, 50 DBNC reward, halving every 525,600 blocks, at most 52,560,000 DBNC.
- RandomX (`rx/0`) proof of work, LWMA difficulty over 90 blocks.
- No premine: the genesis reward is unspendable.

Decide now if you want something else, for example a small permanent "tail" reward after the
halvings (like Dogecoin or Monero) instead of a hard cap. It is a small code change before launch
and a hard fork after it.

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

New nodes need to find each other. Rent two or three small always-on servers (any VPS with a
public IP and 2 GB of memory) in different places, and on each run:

```
dabncoind -daemon -listen=1
```

with port **24200** open in the firewall. Then either:

- create DNS names that point at those servers (for example `seed1.example.org`, an ordinary
  A record per server) and add them in `src/kernel/chainparams.cpp` under `CMainParams` with
  `vSeeds.emplace_back("seed1.example.org.");`, or
- publish the addresses and ask people to add `addnode=seed1.example.org:24200` to `dabncoin.conf`.

The first way needs no work from users, so do it before building the release.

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
