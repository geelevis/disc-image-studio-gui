# Disc Image Studio GUI

A Linux desktop GUI wrapper for **[Disc Image Studio](https://github.com/JiaFeiMiao-K-Cat/DiscImageStudio)** to design, preview, and burn optical disc artwork (CD-R, DVD+R/DVD-R, and BD-R).

## Upstream Project
This repository is an unofficial PyQt5 Linux frontend for the upstream CLI tool by **JiaFeiMiao-K-Cat**:
- **Original repository:** https://github.com/JiaFeiMiao-K-Cat/DiscImageStudio
- **Official CLI releases:** https://github.com/JiaFeiMiao-K-Cat/DiscImageStudio/releases

## Features
- Interactive disc layout preview with pan, zoom, rotation, contrast, gamma, and dither controls
- Built-in media geometry presets, including a drive-timing calibrated **Verbatim MCC/004 DVD+R** preset
- Direct optical disc burning via `growisofs` (DVD/BD) and `wodim`/`cdrecord` (CD)

## Requirements (Linux Mint / Ubuntu / Debian)
~~~bash
sudo apt install python3 python3-pyqt5 python3-pil dvd+rw-tools wodim
~~~

## Setup & Usage
1. Download the Linux CLI binary (`disc-image-studio`) from the [official upstream releases](https://github.com/JiaFeiMiao-K-Cat/DiscImageStudio/releases) and place it in this folder—or download the pre-packaged tarball from this repo's **Releases** sidebar.
2. Launch the GUI:
~~~bash
./run.sh
~~~

> **Burning tip:** Set write speed to `4` in the **Burn Disc** tab for DVD+R artwork burns to avoid high-speed tracking write errors.

## License
GPL-3.0 — see `LICENSE` and `THIRD-PARTY-NOTICES.txt`.
