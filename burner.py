"""Optical drive discovery and wodim/cdrecord/growisofs burn integration."""

from __future__ import annotations

from dataclasses import dataclass
import glob
import os
import re
import shutil
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class BurnTools:
    wodim: Optional[str]
    cdrecord: Optional[str]
    growisofs: Optional[str]

    @property
    def cd_burner(self) -> Optional[str]:
        return self.wodim or self.cdrecord

    @property
    def dvd_bd_burner(self) -> Optional[str]:
        return self.growisofs or self.cd_burner

    @property
    def any_available(self) -> bool:
        return bool(self.wodim or self.cdrecord or self.growisofs)


def detect_burn_tools() -> BurnTools:
    return BurnTools(
        wodim=shutil.which("wodim"),
        cdrecord=shutil.which("cdrecord"),
        growisofs=shutil.which("growisofs"),
    )


def detect_optical_drives() -> List[str]:
    """Return sorted list of detected optical drive device paths."""
    drives = sorted(glob.glob("/dev/sr[0-9]*"))
    if not drives and os.path.exists("/dev/cdrom"):
        drives.append("/dev/cdrom")
    return drives


def build_burn_command(
    tools: BurnTools,
    mode: str,  # "cd-audio", "cd-data", "dvd", "bd"
    output_path: str,
    device: str,
    speed: int = 0,
    simulate: bool = False,
) -> Tuple[Optional[List[str]], Optional[str]]:
    """
    Build burn argv for the generated artifact.
    Returns (argv, error_message).
    """
    if not device.strip():
        return None, "No optical drive device selected."
    if not output_path or not os.path.exists(output_path):
        return None, f"Generated file does not exist yet: {output_path}"

    ext = os.path.splitext(output_path)[1].lower()

    if mode == "cd-audio":
        cd_bin = tools.cd_burner
        if not cd_bin:
            return None, (
                "Burning CD-DA audio requires 'wodim' or 'cdrecord', which is not installed.\n"
                "Install it on Linux Mint with: sudo apt install wodim"
            )
        cmd = [cd_bin, f"dev={device}", "-v", "-dao"]
        if speed > 0:
            cmd.append(f"speed={speed}")
        if simulate:
            cmd.append("-dummy")

        cue_path = os.path.splitext(output_path)[0] + ".cue"
        if ext == ".wav" and os.path.exists(cue_path):
            cmd.append(f"cuefile={cue_path}")
        elif ext == ".wav":
            cmd.extend(["-audio", output_path])
        elif ext == ".raw":
            cmd.extend(["-audio", output_path])
        else:
            return None, f"Unsupported CD audio output extension: {ext}"
        return cmd, None

    if mode == "cd-data":
        cd_bin = tools.cd_burner
        if cd_bin:
            cmd = [cd_bin, f"dev={device}", "-v", "-dao"]
            if speed > 0:
                cmd.append(f"speed={speed}")
            if simulate:
                cmd.append("-dummy")
            cmd.append(output_path)
            return cmd, None
        return None, (
            "Burning Mode 1 CD ISO requires 'wodim' or 'cdrecord', which is not installed.\n"
            "Install it on Linux Mint with: sudo apt install wodim"
        )

    # DVD or Blu-ray ISO
    if tools.growisofs:
        cmd = [tools.growisofs, "-dvd-compat"]
        if speed > 0:
            cmd.append(f"-speed={speed}")
        if simulate:
            cmd.append("-use-the-force-luke=dummy")
        cmd.extend(["-Z", f"{device}={output_path}"])
        return cmd, None

    cd_bin = tools.cd_burner
    if cd_bin:
        cmd = [cd_bin, f"dev={device}", "-v", "-sao"]
        if speed > 0:
            cmd.append(f"speed={speed}")
        if simulate:
            cmd.append("-dummy")
        cmd.append(output_path)
        return cmd, None

    return None, (
        "No DVD/Blu-ray burn tool found. Install growisofs (dvd+rw-tools) or wodim:\n"
        "sudo apt install dvd+rw-tools wodim"
    )


_RE_GROWISOFS_PCT = re.compile(r"([0-9]+(?:\.[0-9]+)?)%\s+done")
_RE_WODIM_MB = re.compile(r"Track\s+\d+:\s+(\d+)\s+of\s+(\d+)\s+MB")


def parse_burn_progress(line: str) -> Optional[Tuple[float, str]]:
    """Extract burn progress fraction (0..1) from growisofs or wodim output."""
    m1 = _RE_GROWISOFS_PCT.search(line)
    if m1:
        pct = max(0.0, min(100.0, float(m1.group(1))))
        return pct / 100.0, f"Burning… {pct:.1f}%"

    m2 = _RE_WODIM_MB.search(line)
    if m2:
        done = int(m2.group(1))
        total = max(1, int(m2.group(2)))
        frac = max(0.0, min(1.0, done / total))
        return frac, f"Burning… {done} / {total} MB ({frac * 100:.1f}%)"

    return None
