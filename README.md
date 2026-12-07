# Kick the Boss 3.0.0 - Android Port

An unofficial compatibility port of Kick the Boss 2.64
for modern ARM64 Android devices, powered by ZettaBridge.

## Specifications

- Minimum Android version: 8.0 (API 26)
- Architecture: ARM64-v8a
- Original game engine: Unity 4.0.1f2
- Tested on Samsung Galaxy Z Flip6 with Android 17

## Features

- Compatibility with modern ARM64-only Android devices
- Original gameplay, physics and accelerometer controls
- Unity and Mono compatibility fixes
- English and Russian in-game languages
- Lossless APK size optimization
- Standalone Windows APK patcher
- Offline play and local progress saving

## Installation

The Windows patcher requires an original Kick the Boss
2.64 APK and generates an Android-compatible APK.

## Building

The repository contains compatibility patches, localization
scripts and Windows patcher source code.

The Windows patcher build requires Python 3.12 and the
corresponding runtime template, binary patches and build tools.

The Android runtime was developed using WSL, Android NDK,
Java 17, CMake, Ninja and Gradle.

See the windows-patcher directory for additional information.

## Credits

- Original game: Game Hive
- Compatibility layer: [ZettaBridge](https://github.com/ZailoxTT/ZettaBridge)
- CPU emulation: Dynarmic

## Disclaimer

This is an unofficial, noncommercial compatibility project.
It is not affiliated with the original game developers.

Original game files, trademarks and third-party dependencies
belong to their respective rights holders.

The original game APK is not distributed in this repository.
