<p align="center"><img src="share/pixmaps/dabncoin128.png" width="96" alt="Dabn Coin"></p>

# Dabn Coin (DBNC)

## Start here

| | |
|---|---|
| **1. [Get the Wallet](https://dabn420.github.io/Dabn-Coin-DBNC-/#download)** | Hold, send and receive DBNC. Windows and Android. |
| **2. [Mine DBNC](https://dabn420.github.io/Dabn-Coin-DBNC-/#mine)** | Earn 4.2 DBNC for every block you find. |
| **3. [DBNC Shop](https://dabn420.github.io/Dabn-Coin-DBNC-/shop/)** | Spend your DBNC on Dabns Domain games and apps. |
| [Explorer](https://dabn420.github.io/Dabn-Coin-DBNC-/explorer/) | Look up blocks, payments and addresses. |
| [Run a Node](https://dabn420.github.io/Dabn-Coin-DBNC-/#node) | Help keep the network going. |
| [Website](https://dabn420.github.io/Dabn-Coin-DBNC-/) | Everything in one place. |

## About Dabn Coin

Dabn Coin is a proof-of-work cryptocurrency for the Dabns Domain community. Anyone can mine it
with an ordinary PC using [XMRig](https://github.com/xmrig/xmrig): the CPU does most of the work, and
graphics cards can help. It uses the RandomX algorithm, which is built for normal processors, so
ASICs (dedicated mining machines) have no real advantage.

There is no premine. Every coin, including the first, is mined by the public.

| | |
|---|---|
| Ticker | DBNC |
| Block time | 2 minutes (about 720 blocks a day) |
| Block reward | 4.2 DBNC for every block found, no halvings, until block 100,100,000 (about 381 years) |
| Maximum supply | 420,420,000 DBNC (the 4.2 DBNC in the genesis block can never be spent) |
| New coins a year | 1,103,760 DBNC (262,800 blocks a year) |
| Smallest unit | 0.00000001 DBNC |
| Mining algorithm | RandomX (`rx/0` in XMRig): CPU first, GPU possible, no ASIC advantage |
| Difficulty | LWMA, adjusted every block from the last 90 blocks (3 hours) |
| Addresses | `dbnc1…` (default), `d…` (legacy), `b…` (script) |
| Ports | network 24200, RPC 24199 (testnet: 34200 and 34199) |
| Premine | none |

## For Windows users

- **[Windows guide](doc/dbnc/WINDOWS.md)**: install the wallet, get an address, back up your wallet, and mine with XMRig.
- **[start-mining.bat](mining/windows/start-mining.bat)**: put it next to `xmrig.exe`, fill in your address, double-click.

The Windows programs (`dabncoin-qt.exe` wallet, `dabncoind.exe` node and the
`dabncoin-win64-setup.exe` installer) are built by the **Windows build** workflow in this
repository's Actions tab. See [doc/dbnc/WINDOWS.md](doc/dbnc/WINDOWS.md#getting-the-programs).

## Status

The main network launched on 19 December 2026. Three public seed nodes (phones running the DBNC
Node app) are built into the client from v1.0.1; see [doc/dbnc/LAUNCH.md](doc/dbnc/LAUNCH.md#4-seed-nodes).
DBNC's BIP44 coin type is 4200 (requested in SLIP-0044). Coins mined on the testnet are for testing only.

## What is in this repository

| Folder | What it is |
|---|---|
| `src/` | The node and wallet: Bitcoin Core v32.1 with Dabn Coin's rules (RandomX proof of work, LWMA difficulty, DBNC supply, branding) |
| `src/randomx/` | RandomX v1.2.3 by tevador, the same hashing that XMRig runs |
| `mining/gateway/` | A solo mining gateway: XMRig connects to it, and each block pays the miner who found it straight to their own address |
| `mining/windows/` | `start-mining.bat` and an example XMRig `config.json` for Windows |
| `contrib/dbnc/genesis.py` | Mines new genesis blocks (used once, at launch) |
| `doc/dbnc/` | Dabn Coin guides: [Windows](doc/dbnc/WINDOWS.md), [launch checklist](doc/dbnc/LAUNCH.md), [technical details](doc/dbnc/TECHNICAL.md) |
| `.github/workflows/windows.yml` | Builds the Windows programs and installer |

## How the mining works

Miners run stock XMRig and point it at a **mining gateway** with their DBNC address as the
username. The gateway asks a Dabn Coin node for work, hands it to XMRig, checks the results and
sends any winning block to the network. The reward goes directly to the miner's own address: the
gateway never holds anyone's coins. Its web dashboard, in the Dabns Domain style, shows the
network, the supply mined so far and each miner's speed. See [mining/README.md](mining/README.md).

## What gives DBNC value

Nothing guarantees a coin's value. A coin is worth what people will give for it, and that comes from:

- **Scarcity you can check:** only 420.42 million DBNC can ever exist, on a fixed public schedule: 4.2 DBNC a block, nothing more.
- **Real cost to make:** each coin costs electricity and hardware time to mine.
- **Use:** people accepting DBNC for something they want: in-game items on Dabns Domain, services, trades between members.
- **Trust and fairness:** no premine, open source code, and a network no single person controls.
- **Liquidity:** being easy to buy and sell, for example on an exchange, once there is demand.

A small new proof-of-work coin can be attacked by anyone who rents more hashing power than the
whole network has (a "51% attack"), so encourage many people to mine and wait for several
confirmations (for example 10 blocks, about 20 minutes) before treating a large payment as final.
If DBNC will be sold or promoted as an investment, get advice on the rules where you live.

## Building

The Windows build is automated by the workflow above. To build the node yourself on Linux (for a
seed node or a mining gateway server):

```
sudo apt install build-essential cmake pkgconf python3 libevent-dev libboost-dev libsqlite3-dev libzmq3-dev
cmake -B build -DBUILD_GUI=OFF -DENABLE_IPC=OFF
cmake --build build -j$(nproc)
build/bin/dabncoind -version
```

For the wallet window add `-DBUILD_GUI=ON` (needs `qt6-base-dev qt6-tools-dev qt6-l10n-tools libqrencode-dev`).
The general Bitcoin Core build notes in [doc/](doc/) also apply; the programs are named
`dabncoind`, `dabncoin-qt`, `dabncoin-cli`, `dabncoin-wallet`, `dabncoin-tx` and `dabncoin-util`.

## Credits and license

Dabn Coin is built on [Bitcoin Core](https://github.com/bitcoin/bitcoin) v32.1 and
[RandomX](https://github.com/tevador/RandomX) v1.2.3. Both are open source (MIT and BSD-3-Clause),
and their copyright notices are kept. Dabn Coin is released under the MIT license; see [COPYING](COPYING).

This is experimental software: use it at your own risk, and back up your wallet.

## Support Dabns Domain

Dabns Domain absolutely loves to collect coins and would super duper love to collect more! From my most to least favorite are:

1. (RVN): `RVBoLszbUqKFQsfeCi9EaMPEA2NS8FpNT6`
2. (DGB): `dgb1q5gkm90ak3y2mk4w8329efegck6eyde965ddl8s`
3. (DOGE): `DPjtGambh8aLZy963c327o4QvTXhvDntG7`
4. (Monero): `489M5XUfBK9Lw3f8wCFfyBgU5vwyWjwcSHe8Q5Wdyv2h2LFWcKbMUvQ8mnUXoio9Eu1AotJZFLmntR2CGxTnX6KDJ7UZkSS`
5. (Ethereum): `0xf93E7B18f2413377DEdFcB8dc67edD6bbAd8c90e`
6. (LTC): `ltc1qxvw2pucywexvaevpkvztpns3nhwjcjvu09c9gl`
7. (BTC): `bc1qp3glmczhvm8astl44c9cw8l8y2lwhmvd5znzzx`

Thank you either way for checking out my Repos! Happy Mining & Game Your Way.
