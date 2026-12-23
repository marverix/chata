# Installation

[Documentation index](README.md)

## What you need

| System | Processor | Runs models on |
|---|---|---|
| Linux x86-64 | Intel | CPU, Intel GPU (integrated or Arc) |
| Windows x86-64 | Intel | CPU, Intel GPU |
| macOS 14 (Sonoma) or newer | Apple silicon | CPU only |
| Linux ARM64 with glibc 2.39+ (Ubuntu 24.04 or newer) | any 64-bit ARM | CPU only |

Not supported: Intel Macs, Windows on ARM (no OpenVINO for it) and other x86 processors. Only Linux x86-64
has been tried on a real computer.

- 4 GB of RAM at the very least; 16 GB or more recommended.

## Ready-made builds

Every [release](https://github.com/marverix/chata/releases) has an archive per system:

| System | File |
|---|---|
| Linux x86-64 | `chata-<version>-linux-x86_64.tar.gz` |
| Linux ARM64 | `chata-<version>-linux-aarch64.tar.gz` |
| macOS | `chata-<version>-macos-arm64.zip` |
| Windows | `chata-<version>-windows-x86_64.zip` |

```bash
tar -xzf chata-<version>-linux-x86_64.tar.gz
./chata/chata
```

On Windows, unpack the zip and start `chata.exe`. The builds are not code signed, so Windows may warn you.
There is no installer; keep the whole folder together.

### macOS

Unpack the zip and move `Chata.app` to Applications. The app is not signed by an identified developer, so
macOS refuses to open it at first. Either allow it under **System Settings → Privacy & Security**, or remove
the download mark:

```bash
xattr -dr com.apple.quarantine /Applications/Chata.app
```

Chata lives in the menu bar. After closing the window, click its Dock icon or use the menu to get it back.
Notifications may need to be allowed in **System Settings → Notifications**.

## From source

You need [uv](https://docs.astral.sh/uv/); it also provides Python 3.14 if you do not have it.

```bash
git clone https://github.com/marverix/chata.git
cd chata
uv sync
uv run chata
```

## Linux packages

```bash
sudo apt install libxcb-cursor0        # needed by the Qt interface
sudo apt install intel-opencl-icd      # x86-64 only: needed to run models on an Intel GPU
```

Package names are those of Ubuntu and Debian. Without the Intel compute runtime only the CPU is offered.

On GNOME the tray icon (and the notifications sent through it) needs an AppIndicator extension, which Ubuntu
ships enabled.

Next: [Getting started](getting-started.md)
