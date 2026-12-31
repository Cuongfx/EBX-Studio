# EBX Studio

A desktop app that controls **ZKETECH EBC-X** battery testers: charge, discharge and cycle up to
8 cells at once, build test programs without a step limit, and keep every result.

Written in Python with PySide6. The interface is in English and Vietnamese.

![Overview: eight channels at a glance](docs/images/overview.png)

> **Unofficial project, not affiliated with ZKETECH.** It has been used only with an
> EBC-X0510A. Read [Safety](#safety) before connecting a cell.

## Features

- **Programs without a step limit:** charge (CC-CV or CC), discharge, rest and loop steps, with
  currents in A or C, extra end conditions, and a sampling period per step (0.5 s at the fastest).
- **Ready-made test blocks:** OCV, HPPC with every pulse editable, and Pulse, which follows a
  current profile from a `.txt` or `.csv` file. There are templates for capacity, cycle life, rate, OCV and HPPC tests.
- **Live view of a channel:** charts, step results and a battery picture.
- **Change a running test:** pause, edit, add or remove steps, then resume where it was or at
  another step.
- **Many channels at once:** drag over channels to select them, then start or stop them together.
- **Protection per cell type:** voltage, current, time and capacity limits, with a clear reason
  for every fault.
- **Recovery:** a separate watchdog process stops the tester if the app dies or hangs. Interrupted
  runs can be restored and resumed.
- **History:** search, compare runs, capacity per cycle, CSV export.
- **Simulated tester** to try everything without hardware.
- Imports and exports `.tf` test files (experimental).

| | |
|---|---|
| ![One channel while charging](docs/images/channel.png) | ![HPPC editor](docs/images/hppc.png) |
| One channel, live | The HPPC block and its expected current |

![Comparing three runs](docs/images/compare.png)

The pictures show the simulated tester.

## Install

You need Windows and Python 3.13 or newer. In PowerShell:

```powershell
git clone https://github.com/Cuongfx/EBX-Studio.git
cd EBX-Studio
py -m venv .venv
.venv\Scripts\python -m pip install pyserial PySide6-Essentials pyqtgraph
.\EBX-Studio.bat
```

No tester at hand? Click **Use a simulated tester** on the first screen.

With a real tester, close the ZKETECH software first (two programs cannot share a COM port), then
click **Add tester** and choose its port, usually marked CH340. On connecting, the app stops any
channel that is running without having been started by it.

Settings, programs and results are kept in `%USERPROFILE%\EBX-Studio-Data`.

## User guide

- [User guide (English, PDF)](docs/guide/EBX_Studio_User_Guide.pdf)
- [Hướng dẫn sử dụng (tiếng Việt, PDF)](docs/guide/Huong_dan_EBX_Studio.pdf)

## Safety

- **Unplugging USB does not stop the output at once.** The tester keeps running for about
  20–30 seconds. In an emergency, remove the cell or switch the tester off.
- The tester has **no temperature sensor**, so the app cannot notice a hot cell. Stay nearby.
- Set the limits from the datasheet of your own cell, and connect one cell per channel.
- Current and voltage are the tester's own readings. Check them with a separate meter.
- You use this software at your own risk.

## Status

Tried on a real EBC-X0510A with 4 Ah LiFePO4 cells:

| | |
|---|---|
| Full CC-CV charge at 8 A, full discharge at 10 A, one channel | works |
| All 8 channels at 10 A, charge and discharge, 1 to 3 minutes at a time | works |
| Pause, edit, resume; app killed during a charge, then restored | works |
| Short Pulse and HPPC runs up to 2 A | works |
| Pulse with a constant-voltage end | partly tried |
| OCV block, HPPC reaching its voltage limits, exported `.tf` files opened in other software | simulator or tests only |
| Long unattended cycling | **not tried yet** |

Other EBC-X models are not supported yet.

## Development

```powershell
.venv\Scripts\python -m pip install pytest ruff
.venv\Scripts\python -m pytest
.venv\Scripts\ruff check .
```

The code has three layers, `ui → app → core`; `core` knows nothing about the screen, the port or
the database. The serial protocol is described in [docs/PROTOCOL.md](docs/PROTOCOL.md) (Vietnamese).
