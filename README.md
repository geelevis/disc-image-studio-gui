# Disc Image Studio GUI

A Linux desktop GUI wrapper for `disc-image-studio` to design, preview, and burn optical disc artwork (CD-R, DVD+R/DVD-R, and BD-R).

## Features
- Interactive disc layout preview with pan, zoom, rotation, contrast, gamma, and dither controls
- Built-in media geometry presets, including a drive-timing calibrated **Verbatim MCC/004 DVD+R** preset
- Direct optical disc burning via `growisofs` (DVD/BD) and `wodim`/`cdrecord` (CD)

## Requirements (Linux Mint / Ubuntu / Debian)
~~~bash
sudo apt install python3 python3-pyqt5 python3-pil dvd+rw-tools wodim
~~~

## Setup & Usage
1. Place the `disc-image-studio` Linux binary in this folder (or download the pre-packaged tarball from **Releases**).
2. Launch the GUI:
~~~bash
./run.sh
~~~

> **Burning tip:** Set write speed to `4` in the **Burn Disc** tab for DVD+R artwork burns to avoid high-speed tracking write errors.
