# DBNC Node for Android

A small app that runs a Dabn Coin node (no wallet) on a 64-bit Android phone, so PCs on the same
Wi-Fi always have a peer to connect to. Made for a spare, always-on phone such as a Galaxy A20.

The screen shows whether the node is running, its block count and peers, and the line to add to
the PC's `dabncoin.conf` (for example `addnode=192.168.1.23:24200`). The node starts again by itself
when the phone turns on. Keep the phone on Wi-Fi and plugged in, and allow the app to run in the
background (the button on its screen).

## Build

```
ANDROID_NDK=/path/to/android-ndk-r28c android/build-node.sh    # node -> app/src/main/jniLibs
cd android && gradle assembleRelease                              # -> app/build/outputs/apk/release/
```

Needs the Android NDK and SDK (platform 35), CMake, Gradle 8.14 and the Boost headers. The APK is
signed with `android/dbnc-node.keystore` (not in Git; a copy is kept with the APK backups), alias
`dbncnode`, password `android`. Use the same keystore for every build so updates install over the
installed app.

## As a public seed node

Several phones can share one home internet address. Each listens on its own port and the router
forwards that port to it:

| Phone | Port |
|---|---|
| Galaxy A20 | 24200 |
| Note 9 #1 | 24201 |
| Note 9 #2 | 24202 |

On the app's screen, **Public node → Change settings** sets the port, the home internet address to
announce (optional) and the **linked nodes**: the other DBNC phones on the same Wi-Fi (`ip:port`). The
node keeps a connection to each linked node, so the phones back each other up. The settings can also be
given over USB from a PC:

    adb shell am start -n com.dabnsdomain.dbncnode/.MainActivity --es port 24201 --es public_ip 76.1.2.3 --es links 10.0.0.44:24200

Give each phone a fixed address first (on Samsung phones set the Wi-Fi network's MAC address type to
*Phone MAC*; on an Xfinity gateway, creating the port forward in the Xfinity app reserves the address).
Your home's internet address becomes public to everyone who connects. See doc/dbnc/LAUNCH.md.
