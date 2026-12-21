#!/bin/bash
# Dabn Coin (DBNC) public node for a small Linux server: the Google Cloud e2-micro made by
# google-cloud.sh, or any Debian/Ubuntu x86_64 server ("curl -fsSL <this file> | sudo bash").
#
# Safe to run again. On Google Cloud it is the server's startup script and runs at every boot:
# it installs the node once, rewrites the settings, and makes sure the node is running.
#
# What it sets up:
#   /opt/dabncoin            the programs (checked against the SHA-256 below)
#   /var/lib/dabncoin        the chain data and settings (dabncoin.conf; your own in extra.conf)
#   dabncoind.service        starts the node at boot and restarts it if it stops
#   dbnc                     shortcut: "dbnc" shows the status, "dbnc getpeerinfo" etc.
#   /swapfile                1 GB of swap (the e2-micro has 1 GB of memory)
set -euo pipefail

DBNC_VERSION="1.0.4"
DBNC_URL="https://raw.githubusercontent.com/Dabn420/Dabn-Coin-DBNC-/4511b35d4cbb48817d95929c11064bb4e49d05c3/linux/release/dabncoin-linux-x64.tar.gz"
DBNC_SHA256="deee99bd6bc9ba6657260ba1d3603d0ecceba1818f0d62ee7c4de1f294278e36"
PORT=24200
# Dabn Coin's home nodes (the node finds the rest of the network through them and the built-in seeds).
HOME_NODES="76.135.37.18:24203 76.135.37.18:24200 76.135.37.18:24201 76.135.37.18:24202"

DATA=/var/lib/dabncoin
log() { echo "[dbnc-setup] $*"; }

[ "$(id -u)" -eq 0 ] || { echo "Run this as root (sudo bash $0)."; exit 1; }
[ "$(uname -m)" = x86_64 ] || { echo "This server is $(uname -m); the Dabn Coin Linux node is for x86_64."; exit 1; }

# 1. Swap, so the node never runs out of memory on a 1 GB server.
if ! grep -qx /swapfile <<< "$(swapon --show=NAME --noheadings 2>/dev/null)"; then
  if [ ! -f /swapfile ]; then
    log "Making a 1 GB swap file"
    fallocate -l 1G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=1024 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
  fi
  swapon /swapfile || log "Could not turn on swap (carrying on)"
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# 2. A user of its own for the node.
if ! id dabncoin >/dev/null 2>&1; then
  log "Adding the dabncoin user"
  useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin dabncoin
fi
install -d -o dabncoin -g dabncoin -m 0750 "$DATA"

# 3. The programs.
inst="/opt/dabncoin-$DBNC_VERSION"
changed=no
if [ ! -x "$inst/bin/dabncoind" ]; then
  log "Downloading Dabn Coin $DBNC_VERSION"
  tmp=$(mktemp -d)
  curl -fsSL --retry 5 --retry-delay 5 -o "$tmp/dabncoin.tar.gz" "$DBNC_URL"
  echo "$DBNC_SHA256  $tmp/dabncoin.tar.gz" | sha256sum -c --quiet - \
    || { echo "The download doesn't match its SHA-256; not installing it."; rm -rf "$tmp"; exit 1; }
  tar -xzf "$tmp/dabncoin.tar.gz" -C "$tmp"
  [ "$(cat "$tmp/dabncoin-linux-x64/VERSION")" = "$DBNC_VERSION" ] \
    || { echo "The download is not version $DBNC_VERSION; not installing it."; rm -rf "$tmp"; exit 1; }
  rm -rf "$inst"
  mv "$tmp/dabncoin-linux-x64" "$inst"
  chown -R root:root "$inst"
  rm -rf "$tmp"
  changed=yes
fi
if [ "$(readlink /opt/dabncoin 2>/dev/null)" != "$inst" ]; then
  ln -sfn "$inst" /opt/dabncoin
  changed=yes
fi

# 4. Settings. dabncoin.conf is rewritten each time; put your own settings in extra.conf.
external_ip=""
if curl -fs -m 2 -H 'Metadata-Flavor: Google' http://metadata.google.internal/ >/dev/null 2>&1; then
  external_ip=$(curl -fs -m 3 -H 'Metadata-Flavor: Google' \
    http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip || true)
fi
conf="$DATA/dabncoin.conf"
new_conf=$(mktemp)
{
  echo "# Made by dbnc-server-setup.sh (rewritten at every boot). Your own settings go in extra.conf."
  echo "server=1"
  echo "listen=1"
  echo "port=$PORT"
  echo "disablewallet=1"
  echo "rpcbind=127.0.0.1"
  echo "rpcallowip=127.0.0.1"
  echo "dbcache=64"
  echo "maxmempool=50"
  echo "maxconnections=60"
  echo "natpmp=0"
  [ -n "$external_ip" ] && echo "externalip=$external_ip"
  for n in $HOME_NODES; do echo "addnode=$n"; done
  echo "includeconf=extra.conf"
} > "$new_conf"
if ! cmp -s "$new_conf" "$conf"; then
  install -o dabncoin -g dabncoin -m 0640 "$new_conf" "$conf"
  changed=yes
fi
rm -f "$new_conf"
[ -f "$DATA/extra.conf" ] || install -o dabncoin -g dabncoin -m 0640 /dev/null "$DATA/extra.conf"

# 5. The service that keeps the node running.
unit=/etc/systemd/system/dabncoind.service
new_unit=$(mktemp)
cat > "$new_unit" <<EOF
[Unit]
Description=Dabn Coin (DBNC) node
After=network-online.target
Wants=network-online.target

[Service]
User=dabncoin
Group=dabncoin
ExecStart=/opt/dabncoin/bin/dabncoind -datadir=$DATA -conf=$conf -printtoconsole=0
Restart=always
RestartSec=15
TimeoutStopSec=120
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF
if ! cmp -s "$new_unit" "$unit"; then
  install -m 0644 "$new_unit" "$unit"
  changed=yes
fi
rm -f "$new_unit"

# 6. The "dbnc" shortcut.
cat > /usr/local/bin/dbnc <<EOF
#!/bin/sh
# dbnc            status of the Dabn Coin node
# dbnc <command>  any dabncoin-cli command, e.g. dbnc getpeerinfo
cli() { sudo -u dabncoin /opt/dabncoin/bin/dabncoin-cli -datadir=$DATA "\$@"; }
if [ \$# -eq 0 ] || [ "\$1" = status ]; then
  echo "Dabn Coin node: \$(systemctl is-active dabncoind)"
  echo "Version:  \$(cli getnetworkinfo 2>/dev/null | grep -m1 subversion | cut -d'"' -f4)"
  echo "Block:    \$(cli getblockcount 2>/dev/null)"
  echo "Peers:    \$(cli getconnectioncount 2>/dev/null)"
  exit 0
fi
cli "\$@"
EOF
chmod 0755 /usr/local/bin/dbnc

# 7. Security updates install themselves (Debian/Ubuntu).
if command -v apt-get >/dev/null && ! dpkg -s unattended-upgrades >/dev/null 2>&1; then
  log "Turning on automatic security updates"
  DEBIAN_FRONTEND=noninteractive apt-get -qq update || true
  DEBIAN_FRONTEND=noninteractive apt-get -qq install -y unattended-upgrades >/dev/null || log "Could not install unattended-upgrades (carrying on)"
fi

systemctl daemon-reload
systemctl enable dabncoind >/dev/null 2>&1
if [ "$changed" = yes ] && systemctl is-active --quiet dabncoind; then
  log "Restarting the node with the new version/settings"
  systemctl restart dabncoind
else
  systemctl start dabncoind
fi
log "Dabn Coin $DBNC_VERSION node is running on port $PORT${external_ip:+ (public address $external_ip:$PORT)}."
log "Type \"dbnc\" for its status."
