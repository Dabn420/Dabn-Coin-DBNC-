#!/usr/bin/env bash
# Puts DBNC-Node.apk, DBNC-Node-Only.apk and DBNC-Wallet.apk into a release folder and checks them.
# Used by the "Publish release" workflow; can also be run by hand.
#
#   contrib/dbnc/release-android.sh <commit> <out-dir> <owner/repo>
#
# Each APK comes from android/release/ at <commit>. If it isn't there, the copy attached to the
# newest published release that has one is carried over, so the website's download buttons keep
# working. Every APK must be signed with the Dabns Domain key (DBNC_SIGNER below); Android refuses
# to update an app signed with a different key, so a wrong file is stopped here.
set -euo pipefail

commit="$1"
out="$2"
repo="$3"
apps=(DBNC-Node.apk DBNC-Node-Only.apk DBNC-Wallet.apk)

# SHA-256 of the signing certificate "CN=Dabns Domain DBNC Node, O=Dabns Domain".
DBNC_SIGNER=a9974844629f65c4569c3c443405157218311d72e100c16459c050d7d70ca3e4

mkdir -p "$out"

find_apksigner() {
  if command -v apksigner >/dev/null 2>&1; then command -v apksigner; return; fi
  local sdk
  for sdk in "${ANDROID_HOME:-}" "${ANDROID_SDK_ROOT:-}" /usr/local/lib/android/sdk; do
    [ -n "$sdk" ] && [ -d "$sdk/build-tools" ] || continue
    ls -d "$sdk"/build-tools/*/apksigner 2>/dev/null | sort -V | tail -1
    return
  done
}

carry_over() {
  local apk="$1" tag
  for tag in $(gh api "repos/$repo/releases?per_page=30" \
                 -q '.[] | select(.draft == false and .prerelease == false) | .tag_name'); do
    if curl -fsSL -o "$out/$apk" "https://github.com/$repo/releases/download/$tag/$apk"; then
      echo "$apk: carried over from release $tag"
      return 0
    fi
  done
  rm -f "$out/$apk"
  return 1
}

for apk in "${apps[@]}"; do
  if git cat-file -e "$commit:android/release/$apk" 2>/dev/null; then
    git show "$commit:android/release/$apk" > "$out/$apk"
    echo "$apk: from android/release/ at ${commit:0:7}"
  elif ! carry_over "$apk"; then
    echo "::error::$apk is not in android/release/ and no earlier release has it."
    exit 1
  fi
done

signer=$(find_apksigner || true)
if [ -z "$signer" ]; then
  echo "::warning::apksigner not found, so the APK signatures were not checked."
fi

for apk in "${apps[@]}"; do
  f="$out/$apk"
  if ! unzip -l "$f" 2>/dev/null | grep -q " AndroidManifest.xml$"; then
    echo "::error::$apk is not an Android app."
    exit 1
  fi
  if [ -n "$signer" ]; then
    certs=$("$signer" verify --print-certs "$f" 2>&1) || {
      echo "$certs"
      echo "::error::$apk has no valid signature."
      exit 1
    }
    got=$(echo "$certs" | sed -n 's/.*certificate SHA-256 digest: //p' | head -1)
    if [ "$got" != "$DBNC_SIGNER" ]; then
      echo "::error::$apk is signed with a different key ($got), not the Dabns Domain key."
      exit 1
    fi
  fi
  echo "$apk: OK, $(stat -c %s "$f") bytes, SHA-256 $(sha256sum "$f" | cut -d' ' -f1)"
done
