# Troubleshooting

[Documentation index](README.md)

| Problem | What to do |
|---|---|
| Chata refuses to start on this computer | See the supported systems in [Installation](installation.md#what-you-need). |
| macOS says the app cannot be opened | See [macOS installation](installation.md#macos). |
| The window does not open on Linux (xcb error) | `sudo apt install libxcb-cursor0` |
| No GPU under **Run on** | On macOS and ARM64 only the CPU is used. On x86 Linux install the Intel compute runtime (`intel-opencl-icd`) and restart Chata. |
| No tray icon on GNOME | Enable an AppIndicator extension. |
| The server turns red | Read the output on the dashboard. Run **Verify / repair** on the model; try a smaller one. |
| The port is already in use | In [Settings](configuration.md#settings-page) pick another fixed port, or the random one. |
| The first answer takes long | A long conversation or a big picture has to be read first; this is slow on small GPUs. |
| Answers are slow | Choose a smaller or `int4` model and close memory-hungry programs. |
| The model never searches | Small models often do not. Ask for it explicitly, and check the tools menu. |
| A download stopped | Download the model again, or use **Verify / repair**. |
| No notification | The window must be out of focus, and the tray icon must be available. |

If none of this helps, run `uv run chata` from a terminal and attach its output to a
[GitHub issue](https://github.com/marverix/chata/issues). Remove keys and private text first.
