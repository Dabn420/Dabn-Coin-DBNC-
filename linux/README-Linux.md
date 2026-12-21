# Dabn Coin (DBNC) for Linux (64-bit x86)

The Dabn Coin node without a window, for servers and always-on computers.
Works on Ubuntu 22.04 or newer and Debian 12 or newer. Nothing else needs installing.

| File | What it is |
|---|---|
| `bin/dabncoind` | the node (keeps a copy of the chain and shares it with other nodes) |
| `bin/dabncoin-cli` | talks to a running node (`getblockchaininfo`, `getpeerinfo`, ...) |
| `bin/dabncoin-wallet`, `bin/dabncoin-tx`, `bin/dabncoin-util` | wallet-file, transaction and utility tools |
| `dabncoin.conf` | an example settings file with every option explained |
| `SHA256SUMS.txt` | checksums of the programs |

## Run a public node

```sh
tar -xzf dabncoin-linux-x64.tar.gz
cd dabncoin-linux-x64
./bin/dabncoind -daemon -listen=1 -disablewallet
./bin/dabncoin-cli getblockchaininfo
./bin/dabncoin-cli getpeerinfo | grep '"addr"'
./bin/dabncoin-cli stop
```

The node uses port **24200** (open it in your firewall for others to connect) and keeps its data
in `~/.dabncoin`. The RPC port 24199 only answers on the same computer.

## Google Cloud

To run a node on Google Cloud's free small server (e2-micro), see
`contrib/dbnc/cloud/README.md` in the source: one command in Cloud Shell sets it all up.

Website and explorer: https://dabn420.github.io/Dabn-Coin-DBNC-/
