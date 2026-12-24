# Linux node for the next release

`dabncoin-linux-x64.tar.gz` here is the Linux node (dabncoind and the tools, x86_64, Ubuntu 22.04+
or Debian 12+) that **Actions → Publish release** attaches to the release when its `VERSION`
matches the release's version. The Google Cloud node (`contrib/dbnc/cloud`) installs it from here
too, checked against the SHA-256 written in `dbnc-server-setup.sh`.

To ship a new version: run **Actions → Linux build**, download its `dabncoin-linux-x64`
artifact, replace the file here (same name), update the table below and the version/SHA-256 in
`contrib/dbnc/cloud/dbnc-server-setup.sh`, and commit.

| File | Version | Built by | SHA-256 |
|---|---|---|---|
| dabncoin-linux-x64.tar.gz | 1.0.5 | Linux build run 51470523573 | `ced1514e8b8e81525c3d63cfb15ba85d49600c6ae93695209c7aa5216604a781` |
