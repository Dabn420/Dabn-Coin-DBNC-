# Dabn Coin node on Google Cloud

A public Dabn Coin node on Google Cloud's free **e2-micro** server in Oregon. It has its own power
and internet, so the network, the explorer and outside miners keep going when the home nodes are
offline, and the home nodes catch up from it when they come back.

Everything is done from a web browser (a phone works). About 10 minutes.

## What it costs

| Part | Cost |
|---|---|
| e2-micro server in us-west1 (Oregon) | free (Google's free tier, 1 per account) |
| 10 GB standard disk | free (free tier covers 30 GB of *standard* disk) |
| Outbound traffic | first 1 GB a month free, then about $0.12 per GB |
| Public IPv4 address | about $0.005 an hour, so about **$3.65 a month** |

New Google Cloud accounts get trial credit for the first 90 days, which covers the address.
The script adds a **$5 budget alert** that emails you if a month's bill gets near $5.

## Steps

1. **Open the console:** go to https://console.cloud.google.com and sign in with your Google
   account. The first time, accept the terms and start the free trial. Google asks for a card
   for identity checks; you type it in yourself.
2. **Open Cloud Shell:** tap the **>_** button ("Activate Cloud Shell") at the top right. A
   terminal opens at the bottom of the page. If it asks to **Authorize**, tap Authorize.
3. **Paste this one line** and press Enter:

   ```sh
   curl -fsSLO https://raw.githubusercontent.com/Dabn420/Dabn-Coin-DBNC-/main/contrib/dbnc/cloud/google-cloud.sh && bash google-cloud.sh
   ```

4. Wait for **"Done! Your Dabn Coin node is public at …"** (3–5 minutes). Send Claude the
   address it shows, so it can be added to the built-in seeds, the outside check and the explorer.

The script makes the firewall rule (port 24200), a fixed address, the server (e2-micro, standard
disk, Debian) and the budget alert. The server's startup script (`dbnc-server-setup.sh`)
downloads the Linux node from this repo, checks its SHA-256, and runs it as a service that
restarts itself and starts at every boot.

## Afterwards

- **Look inside the server:** in Cloud Shell, `gcloud compute ssh dbnc-node --zone=us-west1-b`
  (pick the zone the script printed), then type `dbnc` for the status, or `dbnc getpeerinfo`.
- **Update the node:** run the same one line in Cloud Shell again. It updates the server's
  startup script and restarts it, keeping the same address.
- **Your own settings:** put them in `/var/lib/dabncoin/extra.conf` on the server
  (`dabncoin.conf` is rewritten at every boot).
- **Stop paying for it:** in the console, delete the server `dbnc-node` (Compute Engine → VM
  instances) and **release** the address `dbnc-node-ip` (VPC network → IP addresses). A kept
  address that isn't in use costs more than one that is.

## Any other Linux server

`dbnc-server-setup.sh` works on any Debian or Ubuntu x86_64 server with a public address:

```sh
curl -fsSL https://raw.githubusercontent.com/Dabn420/Dabn-Coin-DBNC-/main/contrib/dbnc/cloud/dbnc-server-setup.sh | sudo bash
```

Open TCP port 24200 in that provider's firewall.
