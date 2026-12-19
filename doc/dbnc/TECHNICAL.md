# Dabn Coin technical details

Dabn Coin is Bitcoin Core v32.1 with the changes below. Everything not listed (transactions,
scripts, SegWit, Taproot, the wallet, the P2P protocol, RPC) works as in Bitcoin Core.

## Chain parameters

| | Main | Testnet | Regtest |
|---|---|---|---|
| P2P port | 24200 | 34200 | 44200 |
| RPC port | 24199 | 34199 | 44199 |
| Message start (magic) | `db e5 c0 b4` | `db 7e a4 91` | `db fe b5 da` |
| Bech32 prefix | `dbnc` | `tdbnc` | `rdbnc` |
| Base58 prefixes (P2PKH / P2SH / WIF) | 90 `d` / 85 `b` / 218 | 111 / 196 / 239 | 111 / 196 / 239 |
| BIP44 coin type (SLIP-0044) | 4200 | 1 | 1 |
| Key derivation for new wallets | `m/84'/4200'/0'` (also 44', 49', 86') | `m/84'/1'/0'` | `m/84'/1'/0'` |
| Data folder (Windows) | `%LOCALAPPDATA%\DabnCoin` | `…\DabnCoin\testnet` | `…\DabnCoin\regtest` |
| Genesis hash | `8949d801…668e5145` | `c12381c8…788f2a4c` | `bb2b4211…e215662b` |

- Block spacing 120 seconds; reward 4.2 DBNC per block with no halvings, for blocks 0 to 99,999,999
  (`nInitialSubsidy`, `nSubsidyEndHeight` = 100,100,000); `MAX_MONEY` 420,420,000 DBNC. The schedule pays
  out exactly 420,420,000 DBNC over about 381 years, of which the 4.2 DBNC genesis reward is unspendable.
- Regtest keeps Bitcoin's 50 DBNC reward halving every 150 blocks, because the unit and functional tests
  inherited from Bitcoin Core rely on it.
- Coinbase maturity 100 blocks; maximum block weight 4,000,000 (as in Bitcoin).
- BIP34, BIP65, BIP66, CSV, SegWit and Taproot are active from the start.
- A block's timestamp may be at most 6 minutes in the future (Bitcoin: 2 hours).
- The genesis blocks are dated 2026-12-19 00:00:00 UTC. The main network's will be mined again at launch ([LAUNCH.md](LAUNCH.md)).
- Bitcoin's `-testnet4` and `-signet` are refused at startup.
- New main-network wallets derive keys at coin type 4200 (`DBNC_BIP44_COIN_TYPE` in `src/wallet/walletutil.h`), so the
  same seed never gives the same keys as Bitcoin. Wallets made before this change keep their stored paths (coin type 0).
- The data folder is `~/.dabncoin` on Linux and `~/Library/Application Support/DabnCoin` on macOS.

## Proof of work: RandomX

A block's ID is still the double-SHA256 of its 80-byte header. Proof of work is checked separately
(`src/pow_randomx.cpp`): the RandomX hash of an 87-byte "hashing blob" must be at or below the
target encoded in `nBits`, comparing both as little-endian 256-bit numbers.

```
offset size field
     0    7 "DBNCPOW" (ASCII)
     7   32 hashPrevBlock   (as serialized in the header)
    39    4 nNonce          (little endian)  <- where XMRig writes its nonce
    43   32 hashMerkleRoot  (as serialized)
    75    4 nTime           (little endian)
    79    4 nBits           (little endian)
    83    4 nVersion        (little endian)
```

The RandomX key changes every 7 days of block time:

```
epoch = nTime / 604800
key   = SHA256("Dabn Coin DBNC RandomX epoch " + decimal(epoch))   (32 raw bytes)
```

The key depends only on the header's own timestamp, so any header's proof of work can be checked on
its own. RandomX is v1.2.3 with the default `rx/0` configuration, so stock XMRig mines DBNC without
changes: a pool job sends `blob` (the 87 bytes, hex), `seed_hash` (the key, hex), `target` and
`algo: "rx/0"`.

The node verifies RandomX in light mode (256 MiB per key, two keys kept) and remembers recent
results by block hash. Block data read back from disk is not re-hashed.

The minimum difficulty (`powLimit`, nBits `0x1f00ffff`) is about 65,536 hashes per block. The
`difficulty` RPC field is the expected number of hashes per block.

## Difficulty: LWMA

`GetNextWorkRequiredLWMA` in `src/pow.cpp` is zawy12's LWMA-1, run on every block:

```
N = min(90, height)                    averaging window
k = N * (N + 1) * T / 2                T = 120 seconds
for the last N blocks j = 1..N (newest last):
    solvetime_j = clamp(time_j - time_(j-1), 1, 6T)   (timestamps forced to increase)
next_target = (sum of targets / (k * N)) * (sum of j * solvetime_j)
next_target = min(next_target, powLimit)
```

A one-block-old chain already adjusts, so the first miners do not have to grind at the minimum
difficulty for long. Because the target can move every block, the header checks
(`PermittedDifficultyTransition`) only require a valid target at or below `powLimit`.

## Mining gateway

`mining/gateway/dbnc-gateway.py` (Python standard library only) speaks the XMRig stratum protocol
(`login`, `getjob`, `submit`, `keepalived`). Each miner logs in as `ADDRESS[.worker][+difficulty]`.
For each miner the gateway builds a coinbase that pays the block reward to that miner's address, so
a found block pays the finder directly. Shares are checked with RandomX when `librandomx` or
`randomx.dll` can be loaded; blocks are always checked by the node. Difficulty per miner aims at one
share every 15 seconds.

The dashboard (`mining/gateway/web/`) reads `/api/stats` every 5 seconds.

## Source changes from Bitcoin Core v32.1

| Area | Files |
|---|---|
| Proof of work | `src/pow_randomx.{h,cpp}` (new), `src/pow.{h,cpp}`, `src/validation.cpp`, `src/node/blockstorage.cpp`, `src/rpc/mining.cpp`, `src/bitcoin-util.cpp` |
| RandomX library | `src/randomx/` (v1.2.3), `cmake/randomx.cmake` |
| Chain parameters | `src/kernel/chainparams.cpp`, `src/chainparamsbase.cpp`, `src/consensus/{amount,params}.h`, `src/chain.h` |
| Names and branding | program names (`dabncoind`, …), data folder, `dabncoin.conf`, `DBNC` unit, `dabncoin:` URIs, wallet texts, RPC help and errors, program `-help`, icons, Windows resources and installer |
| Wallet | `src/wallet/walletutil.{h,cpp}` (BIP44 coin type 4200) |
| Tests | `src/test/dbnc_tests.cpp` (new), `wallet_tests/dbnc_bip44_coin_type`; pow, blockchain, miner, validation and other unit tests updated for DBNC values |
| Tools | `contrib/dbnc/genesis.py`, `mining/`; test data: `contrib/dbnc/convert_vectors.py`, `gen_bip324_vectors.py`, `gen_max_money_vectors.py` |

## Test status

`ctest` in a Linux build (December 2026): 375 of 376 unit test suites pass, including `dbnc_tests`
and the GUI tests (`script_assets_tests` is skipped without its external data, as in Bitcoin Core).
`net_tests` fails only in the first 24 hours after a genesis block's time, because a node is not
"still syncing" then. It passes on any later date.

Test data taken from Bitcoin Core was converted for DBNC:

- Addresses and private keys in the key, key_io, bloom, descriptor, script_standard, util and rpc
  tests and in `src/test/data/bip341_wallet_vectors.json` are re-encoded with DBNC prefixes by
  `contrib/dbnc/convert_vectors.py`. The keys and scripts are the same; descriptor checksums are
  recomputed.
- `contrib/testgen/gen_key_io_test_vectors.py` makes DBNC vectors. With its fixed seed it
  reproduces the converted `key_io_valid.json` exactly. Its invalid set includes Bitcoin mainnet
  and regtest addresses and keys, which DBNC must reject.
- The BIP324 packet vectors keep the BIP's inputs. Their outputs were recomputed for DBNC's network
  magic by `contrib/dbnc/gen_bip324_vectors.py`, which reproduces the BIP's own outputs when given
  Bitcoin's magic (`--check f9beb4d9`).
- The MAX_MONEY transaction vectors in `tx_valid.json` and `tx_invalid.json` sit at DBNC's
  420,420,000 DBNC limit (`contrib/dbnc/gen_max_money_vectors.py`).
- `testnet4_miner_tests` became `regtest_miner_tests`: DBNC has no testnet4, and regtest is its only
  chain that allows minimum-difficulty blocks.

Bitcoin Core's functional tests (`test/functional`) have not been converted.
