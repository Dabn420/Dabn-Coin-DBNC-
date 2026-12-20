# Android apps for the next release

`DBNC-Node.apk` and `DBNC-Wallet.apk` here are the signed apps that **Actions → Publish release**
attaches to the release, next to the Windows files. To ship a new app version, build it, replace
the file here (same name), put its SHA-256 in the release notes, and commit. An APK that isn't
here is carried over from the newest release that has it.

Both must be signed with the Dabns Domain key (certificate SHA-256
`a9974844629f65c4569c3c443405157218311d72e100c16459c050d7d70ca3e4`); the workflow refuses
anything else.

| File | App | SHA-256 |
|---|---|---|
| DBNC-Node.apk | DBNC Node 1.5 | `2ac1381ca61aea35f2ed6b097d4f98e5cb0404a8f5787eeb9f247341944661c5` |
| DBNC-Wallet.apk | DBNC Wallet 1.1 | `35f8692e74c4f9986130bf75b5d0d93f38a9672e7cf3228771bc725d95f689ec` |
