#!/bin/bash
# Sets up a public Dabn Coin (DBNC) node on Google Cloud, using the free e2-micro server.
# Run it in Cloud Shell (the ">_" button at the top of console.cloud.google.com):
#
#   curl -fsSLO https://raw.githubusercontent.com/Dabn420/Dabn-Coin-DBNC-/main/contrib/dbnc/cloud/google-cloud.sh && bash google-cloud.sh
#
# What it makes (safe to run again; it skips what already exists):
#   firewall rule  dbnc-p2p      lets other nodes reach port 24200
#   address        dbnc-node-ip  a fixed public IPv4 address in Oregon (us-west1)
#   server         dbnc-node     e2-micro, 10 GB standard disk, Debian; its startup script
#                                (dbnc-server-setup.sh) installs and runs the node
#   budget         Dabn Coin node  emails you if the month's bill passes $4.50 or $5
# Running it again on an existing server updates the server's startup script and restarts it.
set -euo pipefail

NAME=dbnc-node
REGION=us-west1          # Oregon: one of the three free e2-micro regions
ZONES="us-west1-b us-west1-a us-west1-c"
TAG=dbnc-node
PORT=24200
BUDGET_USD=5
RAW="https://raw.githubusercontent.com/Dabn420/Dabn-Coin-DBNC-/main"

say() { printf '\n\033[1;33m== %s\033[0m\n' "$*"; }
gc() { gcloud --quiet "$@"; }

say "Project"
project=$(gcloud config get-value project 2>/dev/null || true)
if [ -z "$project" ]; then
  echo "No project is selected. Your projects:"
  gcloud projects list --format="table(projectId,name)"
  read -rp "Type the PROJECT_ID to use: " project
  gcloud config set project "$project" >/dev/null
fi
echo "Using project: $project"
if [ "$(gcloud billing projects describe "$project" --format='value(billingEnabled)' 2>/dev/null)" != "True" ]; then
  echo
  echo "Billing isn't turned on for this project yet. Open https://console.cloud.google.com/billing,"
  echo "link a billing account to \"$project\", then run this again."
  exit 1
fi

say "Turning on Compute Engine (can take a minute the first time)"
gc services enable compute.googleapis.com

say "Firewall rule for port $PORT"
if gcloud compute firewall-rules describe dbnc-p2p >/dev/null 2>&1; then
  echo "Already there."
else
  gc compute firewall-rules create dbnc-p2p --network=default --direction=INGRESS \
    --allow="tcp:$PORT" --target-tags="$TAG" --source-ranges=0.0.0.0/0 \
    --description="Dabn Coin node (P2P port $PORT)"
fi

say "Fixed public address"
if ! gcloud compute addresses describe dbnc-node-ip --region="$REGION" >/dev/null 2>&1; then
  gc compute addresses create dbnc-node-ip --region="$REGION" --description="Dabn Coin node"
fi
ip=$(gcloud compute addresses describe dbnc-node-ip --region="$REGION" --format='value(address)')
echo "Address: $ip"

say "Node setup script"
curl -fsSL -o /tmp/dbnc-server-setup.sh "$RAW/contrib/dbnc/cloud/dbnc-server-setup.sh"
curl -fsSL -o /tmp/p2pcheck.py "$RAW/contrib/dbnc/p2pcheck.py"
grep -q '^DBNC_VERSION=' /tmp/dbnc-server-setup.sh || { echo "The setup script didn't download properly."; exit 1; }
grep '^DBNC_VERSION=' /tmp/dbnc-server-setup.sh

say "Server"
zone=$(gcloud compute instances list --filter="name=$NAME" --format='value(zone.basename())' 2>/dev/null | head -n 1 || true)
if [ -n "$zone" ]; then
  echo "$NAME already exists in $zone: updating its startup script and restarting it."
  gc compute instances add-metadata "$NAME" --zone="$zone" --metadata-from-file=startup-script=/tmp/dbnc-server-setup.sh
  gc compute instances stop "$NAME" --zone="$zone"
  gc compute instances start "$NAME" --zone="$zone"
else
  image=debian-13
  gcloud compute images describe-from-family "$image" --project=debian-cloud >/dev/null 2>&1 || image=debian-12
  for z in $ZONES; do
    echo "Making $NAME in $z (e2-micro, $image, 10 GB standard disk)..."
    if gc compute instances create "$NAME" --zone="$z" --machine-type=e2-micro \
        --image-family="$image" --image-project=debian-cloud \
        --boot-disk-size=10GB --boot-disk-type=pd-standard \
        --address="$ip" --tags="$TAG" \
        --metadata-from-file=startup-script=/tmp/dbnc-server-setup.sh; then
      zone=$z
      break
    fi
    echo "That zone didn't work; trying the next one."
  done
  [ -n "$zone" ] || { echo "Couldn't make the server in $REGION."; exit 1; }
fi

say "Budget alert (emails you if the month's bill gets near \$$BUDGET_USD)"
account=$(gcloud billing projects describe "$project" --format='value(billingAccountName)' 2>/dev/null | sed 's#billingAccounts/##' || true)
number=$(gcloud projects describe "$project" --format='value(projectNumber)' 2>/dev/null || true)
if [ -n "$account" ] && [ -n "$number" ] && gc services enable billingbudgets.googleapis.com 2>/dev/null &&
   ! grep -qx "Dabn Coin node" <<< "$(gcloud billing budgets list --billing-account="$account" --format='value(displayName)' 2>/dev/null)"; then
  gc billing budgets create --billing-account="$account" --display-name="Dabn Coin node" \
    --budget-amount="${BUDGET_USD}USD" --filter-projects="projects/$number" \
    --threshold-rule=percent=0.9 --threshold-rule=percent=1.0 \
    >/dev/null && echo "Budget made." || echo "Couldn't make the budget here; you can add one under Billing > Budgets & alerts."
else
  echo "Budget already there (or budgets aren't available; you can add one under Billing > Budgets & alerts)."
fi

say "Waiting for the node to start (usually 1-3 minutes)"
ok=no
for i in $(seq 1 30); do
  sleep 10
  if python3 /tmp/p2pcheck.py "$ip:$PORT" >/tmp/dbnc-check.txt 2>&1; then ok=yes; break; fi
  echo "  ...not answering yet ($((i * 10))s)"
done
cat /tmp/dbnc-check.txt

if [ "$ok" = yes ]; then
  say "Done! Your Dabn Coin node is public at $ip:$PORT"
else
  say "The server is made but the node isn't answering yet."
  echo "Give it a few minutes, then run:  python3 /tmp/p2pcheck.py $ip:$PORT"
  echo "Its setup log:  gcloud compute instances get-serial-port-output $NAME --zone=$zone | grep -a dbnc"
fi
echo
echo "Send Claude this address: $ip:$PORT"
echo "To look inside the server: gcloud compute ssh $NAME --zone=$zone   then type: dbnc"
