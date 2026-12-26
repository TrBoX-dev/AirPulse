# <img src="docs/images/icon.png" width="40"> AirPulse

An unofficial Windows controller for the **DeepCool AK400 DIGITAL SE** cooler display (USB `3633:0001`). Not affiliated with DeepCool.

![AirPulse](docs/images/app.png)

## Features
- Numbers: CPU temperature, CPU or RAM usage, Windows volume, or off
- Bar: music beat, CPU, RAM, temperature, volume
- °C / °F, rotation, temperature alarm, night off, TEMP word options
- Steam and Epic download mode, shutdown timer, shutdown after a download completes
- Tray icon and automatic start

## Requirements
- Windows 11 (64-bit) with an administrator account
- [Python](https://www.python.org/downloads/windows/) 3.14 with **Add python.exe to PATH** enabled (tested with 3.14.11)
- `winget` (built into Windows 11) and an internet connection during setup

The installer downloads everything else: the Python libraries in `requirements.txt`, PawnIO, and LibreHardwareMonitor 0.9.6.

## Install
1. On this page: **Code > Download ZIP**
2. Right-click the ZIP > **Properties > Unblock > OK**
3. **Extract All**
4. Close the DeepCool app and stop it from starting with Windows
5. Run **Install.bat**, accept the administrator prompt, and wait for `Finished`

## Uninstall
Use **Installed apps**, Revo Uninstaller, or `Uninstall.bat`. PawnIO and Python stay installed.

## Status
Store window reading, Epic downloads and automatic shutdown are not fully tested on real hardware. Use at your own risk.

Full guide: [docs/AirPulse-Guide.pdf](docs/AirPulse-Guide.pdf)
