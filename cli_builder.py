"""CLI command builder, validation, and progress parser for ./disc-image-studio."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import re
import shlex
from typing import List, Optional, Tuple


@dataclass
class JobConfig:
    """Complete parameter bundle for generating an optical disc image or track."""

    binary_path: str
    mode: str  # "cd-audio", "cd-data", "dvd", "bd"
    source_image: str
    output_path: str
    preset_id: str = "cd-80"

    # Geometry
    inner_radius_mm: float = 24.5
    outer_radius_mm: float = 56.8
    image_outer_radius_mm: float = 57.5
    total_sectors: int = 359849
    usable_sectors: int = 359847
    linear_velocity_mm_s: float = 1200.0
    channel_bit_nm: float = 133.3
    start_angle_deg: float = 0.0
    pitch_linear: float = 0.0
    pitch_quadratic: float = 0.0
    pitch_cubic: float = 0.0

    # Artwork transform (handled in image_pipeline before passing image to CLI)
    rotation_deg: float = 0.0
    scale_pct: float = 100.0
    pan_x_pct: float = 0.0
    pan_y_pct: float = 0.0
    contrast: float = 1.0
    gamma_exp: float = 1.0
    visual_invert: bool = False

    # Tone & dithering (CLI flags)
    tone_dither: float = 0.5
    tone_levels: int = 2
    tone_brightness: int = 0
    tone_gamma: bool = False  # sRGB linearization
    alpha_threshold: int = 1

    # CD options
    cd_interleave: bool = True
    cd_write_cue: bool = True

    # DVD options
    dvd_lba: int = 0
    dvd_fill_sectors: int = 2295104
    dvd_psn_offset: str = "0x30000"
    dvd_fast_output: bool = True
    dvd_fast_parallelism: int = 0
    dvd_read_compatibility: bool = False
    dvd_read_compatibility_mode: int = 1
    dvd_drawing_start_lba: Optional[int] = None

    # Blu-ray options
    bd_invert: bool = False

    # Hybrid filesystem options (--data-dir)
    data_dir: str = ""
    file_position: str = "inner"  # "inner" | "outer"
    volume_label: str = "DISC_IMAGE"


_RE_CD_PROGRESS = re.compile(r"^CD(?: data)? progress\s+([0-9]+(?:\.[0-9]+)?)\s*%")
_RE_DVD_BLOCK = re.compile(
    r"^block\s+(\d+)/(\d+),\s+LBA=(\d+).*?(?:rate=([^,]+),\s+elapsed=(.+))?$"
)
_RE_BD_BYTES = re.compile(r"^BD\s+(\d+)/(\d+)\s+bytes$")


def _bool_str(val: bool) -> str:
    return "true" if val else "false"


def _fmt_float(val: float) -> str:
    if abs(val) < 1e-15:
        return "0"
    return f"{val:.12g}"


def validate_config(cfg: JobConfig) -> List[str]:
    """Return human-readable validation errors, or an empty list if valid."""
    errors: List[str] = []

    if not cfg.binary_path or not os.path.isfile(cfg.binary_path):
        errors.append(f"CLI binary not found: {cfg.binary_path}")
    if not cfg.source_image or not os.path.isfile(cfg.source_image):
        errors.append("Please choose a valid source image file.")
    if not cfg.output_path.strip():
        errors.append("Please choose an output file path.")

    if cfg.inner_radius_mm <= 0 or cfg.outer_radius_mm <= cfg.inner_radius_mm:
        errors.append("Outer radius (mm) must be greater than positive inner radius (mm).")

    if cfg.mode == "cd-audio":
        ext = os.path.splitext(cfg.output_path)[1].lower()
        if ext not in (".wav", ".raw"):
            errors.append("CD Audio output must end in .wav or .raw.")
        if cfg.total_sectors <= 0:
            errors.append("CD sector count must be positive.")
    elif cfg.mode == "cd-data":
        if not cfg.output_path.lower().endswith(".iso"):
            errors.append("CD Data output must end in .iso.")
        if not cfg.data_dir or not os.path.isdir(cfg.data_dir):
            errors.append("CD Data mode requires an existing --data-dir folder.")
    elif cfg.mode == "dvd":
        if not cfg.output_path.lower().endswith(".iso"):
            errors.append("DVD output must end in .iso.")
        if cfg.total_sectors < 16:
            errors.append("DVD total sectors must be at least 16.")
        if not cfg.data_dir.strip():
            if cfg.dvd_fill_sectors <= 0 or cfg.dvd_fill_sectors % 16 != 0:
                errors.append("DVD fill sectors must be a positive multiple of 16.")
            if cfg.dvd_lba + cfg.dvd_fill_sectors > cfg.total_sectors:
                errors.append("DVD LBA + fill sectors exceeds total sectors.")
        elif not os.path.isdir(cfg.data_dir):
            errors.append("DVD hybrid data directory does not exist.")
    elif cfg.mode == "bd":
        if not cfg.output_path.lower().endswith(".iso"):
            errors.append("Blu-ray output must end in .iso.")
        if cfg.total_sectors <= 0 or cfg.total_sectors % 32 != 0:
            errors.append("Blu-ray total sectors must be a positive multiple of 32.")
        if cfg.usable_sectors <= 0 or cfg.usable_sectors % 32 != 0:
            errors.append("Blu-ray usable sectors must be a positive multiple of 32.")
        if cfg.usable_sectors > cfg.total_sectors:
            errors.append("Blu-ray usable sectors cannot exceed total sectors.")
        if cfg.data_dir.strip() and not os.path.isdir(cfg.data_dir):
            errors.append("Blu-ray data directory does not exist.")

    if cfg.data_dir.strip() and cfg.output_path.strip():
        out_abs = os.path.abspath(cfg.output_path)
        data_abs = os.path.abspath(cfg.data_dir)
        try:
            if os.path.commonpath([out_abs, data_abs]) == data_abs:
                errors.append("Output file must be placed outside the data directory.")
        except ValueError:
            pass

    return errors


def build_cli_args(cfg: JobConfig, effective_image_path: Optional[str] = None) -> List[str]:
    """Build the full argument vector for ./disc-image-studio."""
    img_path = effective_image_path or cfg.source_image
    args: List[str] = [cfg.binary_path]

    if cfg.mode in ("cd-audio", "cd-data"):
        args.extend([
            "cd-generate",
            "--input", img_path,
            "--output", cfg.output_path,
            "--r0", _fmt_float(cfg.inner_radius_mm),
            "--r1", _fmt_float(cfg.outer_radius_mm),
            "--outer", _fmt_float(cfg.image_outer_radius_mm),
            "--sectors", str(cfg.total_sectors),
            "--usable-sectors", str(cfg.usable_sectors),
            "--velocity", _fmt_float(cfg.linear_velocity_mm_s),
            "--theta0", _fmt_float(cfg.start_angle_deg),
            "--pitch-linear", _fmt_float(cfg.pitch_linear),
            "--pitch-quadratic", _fmt_float(cfg.pitch_quadratic),
            "--pitch-cubic", _fmt_float(cfg.pitch_cubic),
            "--tone-dither", _fmt_float(cfg.tone_dither),
            "--tone-levels", str(cfg.tone_levels if cfg.tone_levels in (2, 4) else 2),
            "--tone-brightness", str(int(cfg.tone_brightness)),
            "--tone-gamma", _bool_str(cfg.tone_gamma),
        ])
        if cfg.mode == "cd-audio":
            args.extend([
                "--interleave", _bool_str(cfg.cd_interleave),
                "--cue", _bool_str(cfg.cd_write_cue),
            ])
        else:
            args.extend([
                "--data-dir", cfg.data_dir,
                "--file-position", cfg.file_position,
                "--volume-label", cfg.volume_label.strip() or "CD_IMAGE",
            ])

    elif cfg.mode == "dvd":
        args.extend([
            "solve",
            "--image", img_path,
            "--iso-output", cfg.output_path,
            "--total-sectors", str(cfg.total_sectors),
            "--inner-radius-mm", _fmt_float(cfg.inner_radius_mm),
            "--outer-radius-mm", _fmt_float(cfg.outer_radius_mm),
            "--channel-bit-nm", _fmt_float(cfg.channel_bit_nm),
            "--start-angle-deg", _fmt_float(cfg.start_angle_deg),
            "--pitch-linear", _fmt_float(cfg.pitch_linear),
            "--pitch-quadratic", _fmt_float(cfg.pitch_quadratic),
            "--pitch-cubic", _fmt_float(cfg.pitch_cubic),
            "--psn-offset", cfg.dvd_psn_offset.strip() or "0x30000",
            "--tone-dither", _fmt_float(cfg.tone_dither),
            "--tone-levels", "2",
            "--tone-brightness", str(int(cfg.tone_brightness)),
            "--tone-gamma", _bool_str(cfg.tone_gamma),
            "--alpha-threshold", str(int(cfg.alpha_threshold)),
            "--fast-output", _bool_str(cfg.dvd_fast_output or bool(cfg.data_dir.strip())),
            "--fast-parallelism", str(int(cfg.dvd_fast_parallelism)),
            "--volume-label", cfg.volume_label.strip() or "DVD_IMAGE",
        ])
        if cfg.dvd_read_compatibility:
            args.extend([
                "--read-compatibility", "true",
                "--read-compatibility-mode", str(cfg.dvd_read_compatibility_mode),
            ])
        if cfg.data_dir.strip():
            args.extend([
                "--data-dir", cfg.data_dir,
                "--file-position", cfg.file_position,
            ])
            if cfg.dvd_drawing_start_lba is not None and cfg.dvd_drawing_start_lba > 0:
                args.extend(["--drawing-start-lba", str(cfg.dvd_drawing_start_lba)])
        else:
            args.extend([
                "--lba", str(cfg.dvd_lba),
                "--fill-sectors", str(cfg.dvd_fill_sectors),
            ])

    elif cfg.mode == "bd":
        bd_preset = "bd-r-sl-25gb" if cfg.preset_id == "custom-bd" else cfg.preset_id
        args.extend([
            "bd-generate",
            "--input", img_path,
            "--output", cfg.output_path,
            "--preset", bd_preset,
            "--total-sectors", str(cfg.total_sectors),
            "--usable-sectors", str(cfg.usable_sectors),
            "--start-angle", _fmt_float(cfg.start_angle_deg),
            "--pitch-linear", _fmt_float(cfg.pitch_linear),
            "--pitch-quadratic", _fmt_float(cfg.pitch_quadratic),
            "--pitch-cubic", _fmt_float(cfg.pitch_cubic),
            "--invert", _bool_str(cfg.bd_invert),
            "--tone-dither", _fmt_float(cfg.tone_dither),
            "--tone-levels", "2",
            "--tone-brightness", str(int(cfg.tone_brightness)),
            "--tone-gamma", _bool_str(cfg.tone_gamma),
        ])
        if cfg.data_dir.strip():
            args.extend([
                "--data-dir", cfg.data_dir,
                "--file-position", cfg.file_position,
                "--volume-label", cfg.volume_label.strip() or "BD_IMAGE",
            ])

    return args


def format_cli_command(args: List[str]) -> str:
    """Format an argv list as a shell-safe display string."""
    return " ".join(shlex.quote(a) for a in args)


def parse_progress_line(line: str) -> Optional[Tuple[float, str]]:
    """Parse progress fraction (0..1) and short status string from CLI stdout."""
    text = line.strip()
    if not text:
        return None

    m_cd = _RE_CD_PROGRESS.match(text)
    if m_cd:
        pct = max(0.0, min(100.0, float(m_cd.group(1))))
        return (pct / 100.0, f"Generating CD… {pct:.1f}%")

    m_dvd = _RE_DVD_BLOCK.match(text)
    if m_dvd:
        done = int(m_dvd.group(1))
        total = max(1, int(m_dvd.group(2)))
        lba = m_dvd.group(3)
        rate = m_dvd.group(4) or ""
        frac = max(0.0, min(1.0, done / total))
        extra = f" · {rate}" if rate else ""
        return (frac, f"Block {done}/{total} (LBA {lba}){extra}")

    m_bd = _RE_BD_BYTES.match(text)
    if m_bd:
        done = int(m_bd.group(1))
        total = max(1, int(m_bd.group(2)))
        frac = max(0.0, min(1.0, done / total))
        done_mb = done / (1024 * 1024)
        total_mb = total / (1024 * 1024)
        return (frac, f"Blu-ray {done_mb:.0f} / {total_mb:.0f} MiB ({frac * 100:.1f}%)")

    return None
