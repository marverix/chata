# Installation

[Documentation index](README.md)

## What you need

- An Intel processor. An Intel GPU (integrated or Arc) is optional but usually the better device.
- Linux or Windows. macOS is not supported. The Windows build has not been tested on a real machine yet.
- 4 GB of RAM at the very least; 16 GB or more recommended.

## Ready-made builds

Every [release](https://github.com/marverix/chata/releases) has two archives:

| System | File |
|---|---|
| Linux | `chata-<version>-linux-x86_64.tar.gz` |
| Windows | `chata-<version>-windows-x86_64.zip` |

```bash
tar -xzf chata-<version>-linux-x86_64.tar.gz
./chata/chata
```

On Windows, unpack the zip and start `chata.exe`. The builds are not code signed, so Windows may warn you.
There is no installer; keep the whole folder together.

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
sudo apt install intel-opencl-icd      # needed to run models on an Intel GPU
```

Package names are those of Ubuntu and Debian. Without the Intel compute runtime only the CPU is offered.

On GNOME the tray icon (and the notifications sent through it) needs an AppIndicator extension, which Ubuntu
ships enabled.

Next: [Getting started](getting-started.md)
