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
| DBNC-Node.apk | DBNC Node 1.4 | `d9376dfdf039428ce3de2442e1e26445849a66a83e38a99d85431cd383986c81` |
| DBNC-Wallet.apk | DBNC Wallet 1.0 | `e82f20280e479b6f6111e7db39de4a1cb7ac24eddd5a0d71d2c87960a0555cd0` |
