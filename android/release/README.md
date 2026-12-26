# Android apps for the next release

`DBNC-Node.apk`, `DBNC-Node-Only.apk` and `DBNC-Wallet.apk` here are the signed apps that **Actions → Publish release**
attaches to the release, next to the Windows files. To ship a new app version, build it, replace
the file here (same name), put its SHA-256 in the release notes, and commit. An APK that isn't
here is carried over from the newest release that has it.

When only the phone apps changed, run **Actions → Publish phone apps** instead: it replaces just the
APKs, their checksums and the notes on the newest release.

All must be signed with the Dabns Domain key (certificate SHA-256
`a9974844629f65c4569c3c443405157218311d72e100c16459c050d7d70ca3e4`); the workflow refuses
anything else.

| File | App | SHA-256 |
|---|---|---|
| DBNC-Node.apk | DBNC Node 1.6 | `871fd68f67f1a4af16fcb97786c67abcdd0b0cfe19f76bdd41e667528ed2fd17` |
| DBNC-Node-Only.apk | DBNC Node Only 1.6 | `bc9ff83c8aad84227f93815b551f7bc4b6259d42fe96ef8eda3a06a56bb87497` |
| DBNC-Wallet.apk | DBNC Wallet 1.2 | `80ee2897d663ec35b1a50c98f045c7c4c57c2c9a603ec11a995f034a68b4eb37` |
