"""Image loading, non-destructive disc-canvas transforms, and tone preview."""

from __future__ import annotations

from dataclasses import dataclass
import os
import tempfile
from typing import Optional, Tuple

import numpy as np
from PIL import Image

from cli_builder import JobConfig

# 4x4 Bayer matrix normalized to [-0.5, +0.5)
_BAYER_4X4 = (
    np.array(
        [
            [0, 8, 2, 10],
            [12, 4, 14, 6],
            [3, 11, 1, 9],
            [15, 7, 13, 5],
        ],
        dtype=np.float32,
    )
    / 16.0
    - 0.5
)

_CLI_NATIVE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif"}


@dataclass
class LoadedImageInfo:
    path: str
    width: int
    height: int
    mode: str
    has_alpha: bool


def load_source_image(path: str) -> Tuple[Image.Image, LoadedImageInfo]:
    """Load an image file into RGBA mode and return it with metadata."""
    with Image.open(path) as img:
        has_alpha = img.mode in ("RGBA", "LA", "PA") or (
            img.mode == "P" and "transparency" in img.info
        )
        info = LoadedImageInfo(
            path=path,
            width=img.width,
            height=img.height,
            mode=img.mode,
            has_alpha=has_alpha,
        )
        rgba = img.convert("RGBA")
    return rgba, info


def _apply_tonal_adjustments(
    rgba: Image.Image,
    contrast: float,
    gamma_exp: float,
    invert: bool,
) -> Image.Image:
    """Apply contrast, gamma exponent, and optional inversion preserving alpha."""
    if (
        abs(contrast - 1.0) < 1e-4
        and abs(gamma_exp - 1.0) < 1e-4
        and not invert
    ):
        return rgba

    arr = np.asarray(rgba, dtype=np.float32)
    rgb = arr[..., :3] / 255.0
    alpha = arr[..., 3:4]

    if abs(gamma_exp - 1.0) >= 1e-4:
        inv_g = 1.0 / max(0.05, gamma_exp)
        rgb = np.power(np.clip(rgb, 0.0, 1.0), inv_g)

    if abs(contrast - 1.0) >= 1e-4:
        rgb = (rgb - 0.5) * contrast + 0.5

    if invert:
        rgb = 1.0 - rgb

    rgb_u8 = np.clip(np.rint(rgb * 255.0), 0, 255).astype(np.uint8)
    out = np.concatenate([rgb_u8, alpha.astype(np.uint8)], axis=-1)
    return Image.fromarray(out, mode="RGBA")


def render_disc_canvas(
    source_rgba: Image.Image,
    canvas_size: int,
    rotation_deg: float = 0.0,
    scale_pct: float = 100.0,
    pan_x_pct: float = 0.0,
    pan_y_pct: float = 0.0,
    contrast: float = 1.0,
    gamma_exp: float = 1.0,
    visual_invert: bool = False,
) -> Image.Image:
    """Render transformed artwork onto a transparent square disc canvas."""
    adjusted = _apply_tonal_adjustments(source_rgba, contrast, gamma_exp, visual_invert)

    src_w, src_h = adjusted.size
    base_fit = canvas_size / float(max(1, max(src_w, src_h)))
    total_scale = base_fit * max(0.05, scale_pct / 100.0)

    scaled_w = max(1, int(round(src_w * total_scale)))
    scaled_h = max(1, int(round(src_h * total_scale)))
    resample = Image.Resampling.BILINEAR if canvas_size <= 900 else Image.Resampling.LANCZOS
    transformed = adjusted.resize((scaled_w, scaled_h), resample=resample)

    if abs(rotation_deg) > 1e-3:
        # Negative angle so positive slider rotates clockwise visually on screen
        transformed = transformed.rotate(
            -rotation_deg,
            resample=Image.Resampling.BICUBIC,
            expand=True,
        )

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    cx = canvas_size / 2.0 + (pan_x_pct / 100.0) * (canvas_size / 2.0)
    cy = canvas_size / 2.0 + (pan_y_pct / 100.0) * (canvas_size / 2.0)
    paste_x = int(round(cx - transformed.width / 2.0))
    paste_y = int(round(cy - transformed.height / 2.0))
    canvas.paste(transformed, (paste_x, paste_y), transformed)
    return canvas


def simulate_tone_preview(
    canvas_rgba: Image.Image,
    dither_strength: float,
    levels: int,
    brightness: int,
    srgb_linear: bool,
    invert_bd: bool = False,
) -> Image.Image:
    """Approximate disc luminance quantization + ordered dither for live preview."""
    arr = np.asarray(canvas_rgba, dtype=np.float32)
    alpha = arr[..., 3]
    rgb = arr[..., :3] / 255.0

    # Rec.709 luminance
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    if srgb_linear:
        luma = np.where(
            luma <= 0.04045,
            luma / 12.92,
            np.power((luma + 0.055) / 1.055, 2.4),
        )

    luma = np.clip(luma + (brightness / 255.0), 0.0, 1.0)
    if invert_bd:
        luma = 1.0 - luma

    h, w = luma.shape
    bayer = np.tile(_BAYER_4X4, ((h + 3) // 4, (w + 3) // 4))[:h, :w]

    n_levels = 4 if levels == 4 else 2
    step = 1.0 / (n_levels - 1)
    dithered = np.clip(luma + dither_strength * step * bayer, 0.0, 1.0)
    quantized = np.rint(dithered * (n_levels - 1)) / (n_levels - 1)
    gray_u8 = np.clip(np.rint(quantized * 255.0), 0, 255).astype(np.uint8)

    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., 0] = gray_u8
    out[..., 1] = gray_u8
    out[..., 2] = gray_u8
    out[..., 3] = alpha.astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def prepare_cli_input_image(
    source_rgba: Image.Image,
    cfg: JobConfig,
) -> Tuple[str, Optional[str]]:
    """
    Return (image_path_for_cli, temp_file_to_cleanup).

    If no spatial/tonal Canvas transforms are active and the source image is
    already a square file in a CLI-supported format, return the original path
    directly so pixel-exact dithered artwork isn't resampled.
    """
    ext = os.path.splitext(cfg.source_image)[1].lower()
    identity_transform = (
        abs(cfg.rotation_deg) < 1e-3
        and abs(cfg.scale_pct - 100.0) < 1e-3
        and abs(cfg.pan_x_pct) < 1e-3
        and abs(cfg.pan_y_pct) < 1e-3
        and abs(cfg.contrast - 1.0) < 1e-3
        and abs(cfg.gamma_exp - 1.0) < 1e-3
        and not cfg.visual_invert
    )
    is_square = source_rgba.width == source_rgba.height

    if identity_transform and is_square and ext in _CLI_NATIVE_EXTS:
        return cfg.source_image, None

    # Render transformed composite onto a crisp square PNG
    target_size = min(2048, max(1024, max(source_rgba.width, source_rgba.height)))
    canvas = render_disc_canvas(
        source_rgba=source_rgba,
        canvas_size=target_size,
        rotation_deg=cfg.rotation_deg,
        scale_pct=cfg.scale_pct,
        pan_x_pct=cfg.pan_x_pct,
        pan_y_pct=cfg.pan_y_pct,
        contrast=cfg.contrast,
        gamma_exp=cfg.gamma_exp,
        visual_invert=cfg.visual_invert,
    )
    fd, tmp_path = tempfile.mkstemp(prefix="disc_studio_art_", suffix=".png")
    os.close(fd)
    canvas.save(tmp_path, format="PNG")
    return tmp_path, tmp_path
