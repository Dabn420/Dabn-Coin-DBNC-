# Mining Dabn Coin

Dabn Coin is mined with [XMRig](https://github.com/xmrig/xmrig) using RandomX (`rx/0`). CPUs do it
best; AMD and NVIDIA graphics cards can join in. ASICs have no real advantage.

- **Mining on a Windows PC?** Follow the [Windows guide](../doc/dbnc/WINDOWS.md#mining-dbnc-with-xmrig)
  and use [`windows/start-mining.bat`](windows/start-mining.bat).
- **Running a gateway** for other miners? Read on.

## How it fits together

```
 XMRig (each miner's PC) --stratum, port 3333--> dbnc-gateway.py --RPC--> dabncoind --> the DBNC network
                                                        |
                                    dashboard, port 8420 (Dabns Domain style)
```

The gateway is a **solo** gateway. Miners log in with their own DBNC address, and every job a miner
receives pays the whole block reward, plus fees, straight to that address. Whoever finds a block
keeps all of it, and the gateway never holds anyone's coins, so there are no payouts to run.

Miners connect with:

```
xmrig -o <gateway host>:3333 -u <DBNC address>[.<worker name>][+<fixed difficulty>] -p x -a rx/0
```

## Running a gateway

You need a Dabn Coin node (`dabncoind` or the wallet) with its RPC server on, and Python 3.9 or
newer. The gateway uses only Python's standard library. It runs on Linux and Windows.

1. **Start the node** with the RPC server, on the same machine:

   ```
   dabncoind -daemon -server=1
   ```

   The gateway logs in with the node's `.cookie` file in its data folder. To use a username and
   password instead, pass `--rpc-user` and `--rpc-password`. Never open the RPC port (24199) to the internet.

2. **Optional, recommended: build the RandomX library** so the gateway can check every share
   itself. Without it the gateway trusts miners' hashes for its statistics, and only the blocks
   they find are checked (by the node).

   ```
   cmake -S src/randomx -B mining/gateway/randomx-build -DBUILD_SHARED_LIBS=ON
   cmake --build mining/gateway/randomx-build -j
   ```

   The gateway finds `mining/gateway/randomx-build/librandomx.so` by itself. On Windows, put
   `randomx.dll` (included in the Windows download) in `mining\gateway`. Or pass `--randomx-lib`.

3. **Start the gateway:**

   ```
   python3 mining/gateway/dbnc-gateway.py                 # main network
   python3 mining/gateway/dbnc-gateway.py --network test  # testnet
   ```

   Open the firewall for port **3333** (miners) and, if you want the dashboard public, **8420**.

4. **Open the dashboard** at `http://<gateway host>:8420/`. It shows the network, the supply mined so far,
   the "Start mining" instructions with each visitor's own address filled in, every connected
   miner, and the blocks found through this gateway.

On the main network the node only hands out work once it is connected to other nodes and up to
date. On a brand-new chain see the `-maxtipage` note in [LAUNCH.md](../doc/dbnc/LAUNCH.md).

### Options

| Option | Default | Meaning |
|---|---|---|
| `--network` | `main` | `main`, `test` or `regtest` |
| `--datadir` | the node's default data folder | where to find the node's `.cookie` |
| `--rpc-url` | `http://127.0.0.1:<RPC port>/` | the node's RPC address |
| `--stratum-host`, `--stratum-port` | `0.0.0.0`, `3333` | where miners connect |
| `--web-host`, `--web-port` | `0.0.0.0`, `8420` | the dashboard (`--web-port 0` turns it off) |
| `--start-diff`, `--min-diff` | `5000`, `500` | share difficulty for new miners, and the lowest it goes |
| `--share-time` | `15` | seconds between shares the per-miner difficulty aims for |
| `--refresh` | `30` | seconds between fresh block templates (a new block on the network is picked up within a second) |
| `--randomx-lib` | found automatically | path to `librandomx.so` or `randomx.dll` |
| `--no-verify` | off | don't check shares with RandomX |
| `--state-file` | `mining/gateway/gateway-<network>.json` | where found blocks are remembered |

### Keeping it running on Linux

A systemd service, for example `/etc/systemd/system/dbnc-gateway.service`:

```
[Unit]
Description=Dabn Coin mining gateway
After=network-online.target

[Service]
User=dabncoin
ExecStart=/usr/bin/python3 /home/dabncoin/Dabn-Coin-DBNC-/mining/gateway/dbnc-gateway.py
Restart=always

[Install]
WantedBy=multi-user.target
```

then `sudo systemctl enable --now dbnc-gateway`. Run `dabncoind` as a service the same way, or from the same user's crontab with `@reboot dabncoind -daemon -server=1`.

## Graphics cards

RandomX is designed for CPUs: a graphics card mines it several times slower than a modern
processor. Use cards alongside the CPU, not instead of it.

- **AMD:** add `--opencl` to the XMRig command.
- **NVIDIA:** download the CUDA plugin from <https://github.com/xmrig/xmrig-cuda/releases>, put
  `xmrig-cuda.dll` (Windows) or `libxmrig-cuda.so` (Linux) next to XMRig, and add `--cuda`.

## Why ASICs don't help

RandomX runs random programs that use a CPU's integer and floating-point units, branch prediction
and about 2 GB of fast memory (256 MB in light mode). A chip built for it would end up being a
CPU, so ordinary PCs stay competitive. Dabn Coin also changes the RandomX key every week.
