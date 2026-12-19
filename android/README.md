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

To let nodes outside your home find the network through this phone, forward TCP port 24200 on the
router to the phone (give the phone a fixed address on the router first). Your home's internet
address then becomes public to everyone who connects. See doc/dbnc/LAUNCH.md.
