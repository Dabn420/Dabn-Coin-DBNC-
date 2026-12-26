#!/usr/bin/env python3
"""Writes a release's SHA256SUMS.txt again with the checksums of new phone apps.

phone_app_sums.py <folder with the APKs> <release notes> <old SHA256SUMS.txt>   (prints the new one)

Every other line stays as it is. Stops if the notes give a different checksum for an app."""
import hashlib
import pathlib
import sys

APPS = ["DBNC-Wallet.apk", "DBNC-Node.apk", "DBNC-Node-Only.apk"]


def main(folder, notes, old):
    notes = pathlib.Path(notes).read_text(encoding="utf-8").splitlines()
    sums = {}
    for app in APPS:
        sums[app] = hashlib.sha256((pathlib.Path(folder) / app).read_bytes()).hexdigest()
        if f"{app} SHA-256: `{sums[app]}`" not in notes:
            sys.exit(f"::error::The release notes don't give the checksum of this {app} ({sums[app]}).")
    top, sep, rest = pathlib.Path(old).read_text(encoding="utf-8").partition("\n\n")
    lines = []
    for line in top.splitlines():
        name = line.split()[-1]
        lines.append(f"{sums.pop(name)}  {name}" if name in sums else line)
    lines += [f"{s}  {name}" for name, s in sums.items()]
    sys.stdout.write("\n".join(lines) + (sep + rest if sep else "\n"))


if __name__ == "__main__":
    main(*sys.argv[1:])
