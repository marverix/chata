# Getting started

[Documentation index](README.md)

## 1. Look at the dashboard

On start Chata checks your hardware. The dashboard shows the processor, memory, the estimated memory
bandwidth and the devices a model can run on.

![Dashboard before the server is started](images/dashboard-stopped.png)

- **Run on** picks the device. An integrated GPU is normally faster than the CPU.
- **Estimate** says how large a model is reasonable here. It is a rough guide, not a benchmark.

## 2. Get a model

Open **Models** (the cube icon), search or just browse, and press **Download** on a model marked
*Comfortable*. A small 4-bit (`int4`) model is a good first choice. See [Models](models.md).

## 3. Start it

Press **Use** on the installed model. Chata switches to the dashboard and starts the server. Loading takes
a while; the first start on a GPU is the slowest because kernels are compiled and cached.

![Dashboard with a running server](images/dashboard.png)

The house icon in the top left corner and the tray icon show the server state:

| Mark | Meaning |
|---|---|
| Empty | Stopped |
| Amber, pulsing | Starting |
| Green | Running |
| Red | Failed (the dashboard shows the last output) |

## 4. Chat

Press **Open chat**, type and press Enter. Shift+Enter adds a line. See [Chat](chat.md).

## Closing and quitting

Closing the window hides Chata in the tray; the server keeps running. Use **Quit** in the tray menu to stop
everything.
