#!/usr/bin/env python3
"""Native Linux Mint GTK 3 desktop GUI wrapper for ./disc-image-studio."""

from __future__ import annotations

import math
import os
import subprocess
import sys
import threading
import urllib.parse
from typing import Dict, List, Optional, Tuple

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402
from PIL import Image  # noqa: E402

from burner import (
    BurnTools,
    build_burn_command,
    detect_burn_tools,
    detect_optical_drives,
    parse_burn_progress,
)
from cli_builder import (
    JobConfig,
    build_cli_args,
    format_cli_command,
    parse_progress_line,
    validate_config,
)
from image_pipeline import (
    LoadedImageInfo,
    load_source_image,
    prepare_cli_input_image,
    render_disc_canvas,
    simulate_tone_preview,
)
from presets import DiscPreset, find_preset, get_presets

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BINARY = os.path.join(APP_DIR, "disc-image-studio")

MODE_ITEMS: List[Tuple[str, str]] = [
    ("cd-audio", "CD Audio (WAV + CUE / RAW)"),
    ("cd-data", "CD Data (Mode 1 ISO)"),
    ("dvd", "DVD Data / Picture (ISO)"),
    ("bd", "Blu-ray BD-R / BD-RE (ISO)"),
]

MODE_TO_FAMILY: Dict[str, str] = {
    "cd-audio": "cd",
    "cd-data": "cd",
    "dvd": "dvd",
    "bd": "bd",
}


def _pil_to_pixbuf(img: Image.Image) -> GdkPixbuf.Pixbuf:
    rgba = img.convert("RGBA")
    data = rgba.tobytes()
    gbytes = GLib.Bytes.new(data)
    return GdkPixbuf.Pixbuf.new_from_bytes(
        gbytes,
        GdkPixbuf.Colorspace.RGB,
        True,
        8,
        rgba.width,
        rgba.height,
        rgba.width * 4,
    )


class DiscStudioWindow(Gtk.ApplicationWindow):
    """Main application window for Disc Image Studio GUI."""

    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title="Disc Image Studio")
        self.set_default_size(1240, 800)
        self.set_position(Gtk.WindowPosition.CENTER)

        self._updating_ui = False
        self._source_rgba: Optional[Image.Image] = None
        self._source_info: Optional[LoadedImageInfo] = None
        self._preview_pixbuf: Optional[GdkPixbuf.Pixbuf] = None
        self._preview_render_key: Optional[Tuple] = None

        self._proc: Optional[subprocess.Popen] = None
        self._proc_cancelled = False
        self._temp_image_path: Optional[str] = None

        self._drag_active = False
        self._drag_start_x = 0.0
        self._drag_start_y = 0.0
        self._drag_orig_pan_x = 0.0
        self._drag_orig_pan_y = 0.0

        self._burn_tools: BurnTools = detect_burn_tools()

        self._init_headerbar()
        self._init_layout()
        self._apply_mode("cd-audio", select_first_preset=True)
        self._refresh_burn_tab()
        self._update_command_preview()

        self.connect("delete-event", self._on_delete_event)

    # ------------------------------------------------------------------ UI setup

    def _init_headerbar(self) -> None:
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.set_title("Disc Image Studio")
        hb.set_subtitle("CD / DVD / Blu-ray Optical Image Generator")
        self._headerbar = hb
        self.set_titlebar(hb)

        open_btn = Gtk.Button.new_with_label("Open Image…")
        open_btn.set_tooltip_text("Pick source artwork (PNG, JPEG, BMP, GIF, WebP)")
        open_btn.connect("clicked", self._on_pick_image)
        hb.pack_start(open_btn)

        self._btn_cancel = Gtk.Button.new_with_label("Cancel")
        self._btn_cancel.get_style_context().add_class("destructive-action")
        self._btn_cancel.set_sensitive(False)
        self._btn_cancel.connect("clicked", self._on_cancel_clicked)
        hb.pack_end(self._btn_cancel)

        self._btn_generate = Gtk.Button.new_with_label("Generate Image")
        self._btn_generate.get_style_context().add_class("suggested-action")
        self._btn_generate.connect("clicked", self._on_generate_clicked)
        hb.pack_end(self._btn_generate)

    def _init_layout(self) -> None:
        root_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        root_vbox.set_margin_top(8)
        root_vbox.set_margin_bottom(8)
        root_vbox.set_margin_start(8)
        root_vbox.set_margin_end(8)
        self.add(root_vbox)

        main_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        main_paned.set_wide_handle(True)
        root_vbox.pack_start(main_paned, True, True, 0)

        # Left pane: preview toolbar + circular disc overlay + geometry bar
        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        left_box.set_size_request(460, 460)
        main_paned.pack1(left_box, resize=True, shrink=False)

        prev_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_box.pack_start(prev_bar, False, False, 0)

        self._lbl_image_info = Gtk.Label(label="No source image selected")
        self._lbl_image_info.set_xalign(0.0)
        self._lbl_image_info.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        prev_bar.pack_start(self._lbl_image_info, True, True, 0)

        self._chk_sim_preview = Gtk.ToggleButton(label="Tone / Dither Preview")
        self._chk_sim_preview.set_tooltip_text(
            "Preview grayscale quantization and ordered dither on the disc"
        )
        self._chk_sim_preview.connect("toggled", lambda *_: self._refresh_preview(force=True))
        prev_bar.pack_start(self._chk_sim_preview, False, False, 0)

        btn_reset_xf = Gtk.Button.new_with_label("Reset View")
        btn_reset_xf.set_tooltip_text("Reset rotation, scale, and pan to default")
        btn_reset_xf.connect("clicked", self._on_reset_transform)
        prev_bar.pack_start(btn_reset_xf, False, False, 0)

        preview_frame = Gtk.Frame()
        preview_frame.set_shadow_type(Gtk.ShadowType.IN)
        left_box.pack_start(preview_frame, True, True, 0)

        self._canvas = Gtk.DrawingArea()
        self._canvas.set_size_request(440, 440)
        self._canvas.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK
        )
        self._canvas.connect("draw", self._on_canvas_draw)
        self._canvas.connect("button-press-event", self._on_canvas_button_press)
        self._canvas.connect("button-release-event", self._on_canvas_button_release)
        self._canvas.connect("motion-notify-event", self._on_canvas_motion)
        self._canvas.connect("scroll-event", self._on_canvas_scroll)

        # Drag-and-drop image support
        self._canvas.drag_dest_set(
            Gtk.DestDefaults.ALL,
            [],
            Gdk.DragAction.COPY,
        )
        self._canvas.drag_dest_add_uri_targets()
        self._canvas.connect("drag-data-received", self._on_canvas_drop)
        preview_frame.add(self._canvas)

        self._lbl_geo_summary = Gtk.Label()
        self._lbl_geo_summary.set_xalign(0.0)
        self._lbl_geo_summary.get_style_context().add_class("dim-label")
        left_box.pack_start(self._lbl_geo_summary, False, False, 0)

        # Right pane: notebook tabs
        right_scroll = Gtk.ScrolledWindow()
        right_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        right_scroll.set_size_request(460, -1)
        main_paned.pack2(right_scroll, resize=False, shrink=False)

        self._notebook = Gtk.Notebook()
        right_scroll.add(self._notebook)

        self._notebook.append_page(self._build_disc_tab(), Gtk.Label(label="Disc & Output"))
        self._notebook.append_page(self._build_tone_tab(), Gtk.Label(label="Artwork & Tone"))
        self._notebook.append_page(self._build_advanced_tab(), Gtk.Label(label="Advanced Flags"))
        self._notebook.append_page(self._build_burn_tab(), Gtk.Label(label="Burn Disc"))

        # Bottom panel: progress bar + live command log
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        root_vbox.pack_start(bottom_box, False, False, 0)

        prog_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bottom_box.pack_start(prog_row, False, False, 0)

        self._progress = Gtk.ProgressBar()
        self._progress.set_show_text(True)
        self._progress.set_text("Ready")
        prog_row.pack_start(self._progress, True, True, 0)

        btn_clear_log = Gtk.Button.new_with_label("Clear Log")
        btn_clear_log.connect("clicked", self._on_clear_log)
        prog_row.pack_start(btn_clear_log, False, False, 0)

        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        log_scroll.set_size_request(-1, 145)
        log_scroll.set_shadow_type(Gtk.ShadowType.IN)
        bottom_box.pack_start(log_scroll, False, False, 0)

        self._log_view = Gtk.TextView()
        self._log_view.set_editable(False)
        self._log_view.set_cursor_visible(False)
        self._log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._apply_monospace_css(self._log_view, 9)
        self._log_buffer = self._log_view.get_buffer()
        log_scroll.add(self._log_view)

    # ------------------------------------------------------------------ Tab builders

    def _apply_monospace_css(self, widget: Gtk.Widget, size_pt: int) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(f"textview {{ font-family: monospace; font-size: {size_pt}pt; }}".encode("utf-8"))
        widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _make_grid(self) -> Gtk.Grid:
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        grid.set_margin_top(12)
        grid.set_margin_bottom(12)
        grid.set_margin_start(12)
        grid.set_margin_end(12)
        return grid

    def _add_row(self, grid: Gtk.Grid, row: int, label_text: str, widget: Gtk.Widget) -> int:
        lbl = Gtk.Label(label=label_text)
        lbl.set_xalign(0.0)
        lbl.set_valign(Gtk.Align.CENTER)
        grid.attach(lbl, 0, row, 1, 1)
        widget.set_hexpand(True)
        grid.attach(widget, 1, row, 1, 1)
        return row + 1

    def _make_slider_spin(
        self,
        min_val: float,
        max_val: float,
        step: float,
        init_val: float,
        digits: int = 0,
    ) -> Tuple[Gtk.Box, Gtk.Adjustment]:
        adj = Gtk.Adjustment(
            value=init_val,
            lower=min_val,
            upper=max_val,
            step_increment=step,
            page_increment=step * 5,
            page_size=0,
        )
        scale = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=adj)
        scale.set_draw_value(False)
        scale.set_digits(digits)
        scale.set_hexpand(True)

        spin = Gtk.SpinButton(adjustment=adj, climb_rate=step, digits=digits)
        spin.set_width_chars(7)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.pack_start(scale, True, True, 0)
        box.pack_start(spin, False, False, 0)
        adj.connect("value-changed", self._on_any_control_changed)
        return box, adj

    def _build_disc_tab(self) -> Gtk.Widget:
        grid = self._make_grid()
        r = 0

        # Binary path
        bin_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._ent_binary = Gtk.Entry()
        self._ent_binary.set_text(DEFAULT_BINARY)
        self._ent_binary.connect("changed", self._on_any_control_changed)
        bin_box.pack_start(self._ent_binary, True, True, 0)
        btn_bin = Gtk.Button.new_with_label("…")
        btn_bin.connect("clicked", self._on_pick_binary)
        bin_box.pack_start(btn_bin, False, False, 0)
        r = self._add_row(grid, r, "CLI Binary:", bin_box)

        # Source image path
        img_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._ent_source = Gtk.Entry()
        self._ent_source.set_placeholder_text("Choose PNG, JPEG, BMP, GIF…")
        self._ent_source.set_editable(False)
        img_box.pack_start(self._ent_source, True, True, 0)
        btn_img = Gtk.Button.new_with_label("Browse…")
        btn_img.connect("clicked", self._on_pick_image)
        img_box.pack_start(btn_img, False, False, 0)
        r = self._add_row(grid, r, "Source Image:", img_box)

        # Disc mode
        self._cmb_mode = Gtk.ComboBoxText()
        for mode_id, mode_label in MODE_ITEMS:
            self._cmb_mode.append(mode_id, mode_label)
        self._cmb_mode.set_active_id("cd-audio")
        self._cmb_mode.connect("changed", self._on_mode_changed)
        r = self._add_row(grid, r, "Disc Format:", self._cmb_mode)

        # Preset
        self._cmb_preset = Gtk.ComboBoxText()
        self._cmb_preset.connect("changed", self._on_preset_changed)
        r = self._add_row(grid, r, "Media Preset:", self._cmb_preset)

        self._lbl_preset_desc = Gtk.Label()
        self._lbl_preset_desc.set_xalign(0.0)
        self._lbl_preset_desc.set_line_wrap(True)
        self._lbl_preset_desc.set_max_width_chars(46)
        self._lbl_preset_desc.get_style_context().add_class("dim-label")
        grid.attach(self._lbl_preset_desc, 1, r, 1, 1)
        r += 1

        # Output file path
        out_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._ent_output = Gtk.Entry()
        self._ent_output.set_text(os.path.join(APP_DIR, "output_disc.wav"))
        self._ent_output.connect("changed", self._on_any_control_changed)
        out_box.pack_start(self._ent_output, True, True, 0)
        btn_out = Gtk.Button.new_with_label("Save As…")
        btn_out.connect("clicked", self._on_pick_output)
        out_box.pack_start(btn_out, False, False, 0)
        r = self._add_row(grid, r, "Output File:", out_box)

        # CD Audio specific options
        self._cd_audio_frame = Gtk.Frame(label="CD Audio (CD-DA) Options")
        cd_grid = self._make_grid()
        self._cd_audio_frame.add(cd_grid)
        cr = 0

        self._cmb_cd_ext = Gtk.ComboBoxText()
        self._cmb_cd_ext.append(".wav", "WAV (44.1 kHz 16-bit PCM + CUE)")
        self._cmb_cd_ext.append(".raw", "RAW (Big-endian cdrecord audio)")
        self._cmb_cd_ext.set_active_id(".wav")
        self._cmb_cd_ext.connect("changed", self._on_cd_ext_changed)
        cr = self._add_row(cd_grid, cr, "Audio Container:", self._cmb_cd_ext)

        self._sw_cd_cue = Gtk.Switch()
        self._sw_cd_cue.set_active(True)
        self._sw_cd_cue.set_halign(Gtk.Align.START)
        self._sw_cd_cue.connect("notify::active", self._on_any_control_changed)
        cr = self._add_row(cd_grid, cr, "Write .cue Sheet:", self._sw_cd_cue)

        self._sw_cd_interleave = Gtk.Switch()
        self._sw_cd_interleave.set_active(True)
        self._sw_cd_interleave.set_halign(Gtk.Align.START)
        self._sw_cd_interleave.connect("notify::active", self._on_any_control_changed)
        cr = self._add_row(cd_grid, cr, "CD-DA Delay Interleave:", self._sw_cd_interleave)

        grid.attach(self._cd_audio_frame, 0, r, 2, 1)
        r += 1

        # Hybrid / Data filesystem options
        self._data_frame = Gtk.Frame(label="Filesystem Files (--data-dir)")
        dgrid = self._make_grid()
        self._data_frame.add(dgrid)
        dr = 0

        ddir_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._ent_data_dir = Gtk.Entry()
        self._ent_data_dir.set_placeholder_text("Optional for DVD/BD; required for CD Data")
        self._ent_data_dir.connect("changed", self._on_any_control_changed)
        ddir_box.pack_start(self._ent_data_dir, True, True, 0)
        btn_ddir = Gtk.Button.new_with_label("Folder…")
        btn_ddir.connect("clicked", self._on_pick_data_dir)
        ddir_box.pack_start(btn_ddir, False, False, 0)
        btn_dclr = Gtk.Button.new_with_label("Clear")
        btn_dclr.connect("clicked", lambda *_: self._ent_data_dir.set_text(""))
        ddir_box.pack_start(btn_dclr, False, False, 0)
        dr = self._add_row(dgrid, dr, "Data Folder:", ddir_box)

        self._ent_volume_label = Gtk.Entry()
        self._ent_volume_label.set_text("DISC_IMAGE")
        self._ent_volume_label.connect("changed", self._on_any_control_changed)
        dr = self._add_row(dgrid, dr, "Volume Label:", self._ent_volume_label)

        self._cmb_file_pos = Gtk.ComboBoxText()
        self._cmb_file_pos.append("inner", "Inner Ring (default)")
        self._cmb_file_pos.append("outer", "Outer Ring (draw inner, files outer)")
        self._cmb_file_pos.set_active_id("inner")
        self._cmb_file_pos.connect("changed", self._on_any_control_changed)
        dr = self._add_row(dgrid, dr, "File Placement:", self._cmb_file_pos)

        grid.attach(self._data_frame, 0, r, 2, 1)
        r += 1

        return grid

    def _build_tone_tab(self) -> Gtk.Widget:
        grid = self._make_grid()
        r = 0

        # Artwork Transform Section
        lbl_xf = Gtk.Label()
        lbl_xf.set_markup("<b>Artwork Transform (Circular Disc Overlay)</b>")
        lbl_xf.set_xalign(0.0)
        grid.attach(lbl_xf, 0, r, 2, 1)
        r += 1

        w, self._adj_rotation = self._make_slider_spin(-180.0, 180.0, 1.0, 0.0, digits=1)
        r = self._add_row(grid, r, "Rotation (°):", w)

        w, self._adj_scale = self._make_slider_spin(10.0, 300.0, 1.0, 100.0, digits=1)
        r = self._add_row(grid, r, "Scale (%):", w)

        w, self._adj_pan_x = self._make_slider_spin(-100.0, 100.0, 1.0, 0.0, digits=1)
        r = self._add_row(grid, r, "Offset X (%):", w)

        w, self._adj_pan_y = self._make_slider_spin(-100.0, 100.0, 1.0, 0.0, digits=1)
        r = self._add_row(grid, r, "Offset Y (%):", w)

        w, self._adj_contrast = self._make_slider_spin(0.2, 3.0, 0.05, 1.0, digits=2)
        r = self._add_row(grid, r, "Contrast:", w)

        w, self._adj_gamma_exp = self._make_slider_spin(0.3, 2.5, 0.05, 1.0, digits=2)
        r = self._add_row(grid, r, "Image Gamma:", w)

        grid.attach(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), 0, r, 2, 1)
        r += 1

        # CLI Tone & Dithering Section
        lbl_tone = Gtk.Label()
        lbl_tone.set_markup("<b>CLI Tone &amp; Dithering Flags</b>")
        lbl_tone.set_xalign(0.0)
        grid.attach(lbl_tone, 0, r, 2, 1)
        r += 1

        w, self._adj_dither = self._make_slider_spin(0.0, 1.0, 0.05, 0.5, digits=2)
        r = self._add_row(grid, r, "Dither Strength:", w)

        self._cmb_tone_levels = Gtk.ComboBoxText()
        self._cmb_tone_levels.append("2", "2 Levels (Binary)")
        self._cmb_tone_levels.append("4", "4 Levels (CD Grayscale)")
        self._cmb_tone_levels.set_active_id("2")
        self._cmb_tone_levels.connect("changed", self._on_any_control_changed)
        r = self._add_row(grid, r, "Tone Levels:", self._cmb_tone_levels)

        w, self._adj_brightness = self._make_slider_spin(-64.0, 64.0, 1.0, 0.0, digits=0)
        r = self._add_row(grid, r, "Brightness Offset:", w)

        self._sw_tone_gamma = Gtk.Switch()
        self._sw_tone_gamma.set_active(False)
        self._sw_tone_gamma.set_halign(Gtk.Align.START)
        self._sw_tone_gamma.set_tooltip_text("CLI --tone-gamma (sRGB linearization before dithering)")
        self._sw_tone_gamma.connect("notify::active", self._on_any_control_changed)
        r = self._add_row(grid, r, "sRGB Linearize (--tone-gamma):", self._sw_tone_gamma)

        self._sw_invert = Gtk.Switch()
        self._sw_invert.set_active(False)
        self._sw_invert.set_halign(Gtk.Align.START)
        self._sw_invert.set_tooltip_text("Swap dark/light (--invert on Blu-ray, artwork invert on CD/DVD)")
        self._sw_invert.connect("notify::active", self._on_any_control_changed)
        r = self._add_row(grid, r, "Invert Dark / Light:", self._sw_invert)

        return grid

    def _build_advanced_tab(self) -> Gtk.Widget:
        grid = self._make_grid()
        r = 0

        def make_float_spin(lo: float, hi: float, step: float, digits: int, val: float) -> Gtk.SpinButton:
            adj = Gtk.Adjustment(value=val, lower=lo, upper=hi, step_increment=step, page_increment=step * 10)
            sp = Gtk.SpinButton(adjustment=adj, climb_rate=step, digits=digits)
            sp.connect("value-changed", self._on_geometry_spin_changed)
            return sp

        def make_int_spin(lo: int, hi: int, step: int, val: int) -> Gtk.SpinButton:
            adj = Gtk.Adjustment(value=val, lower=lo, upper=hi, step_increment=step, page_increment=step * 16)
            sp = Gtk.SpinButton(adjustment=adj, climb_rate=step, digits=0)
            sp.connect("value-changed", self._on_geometry_spin_changed)
            return sp

        self._sp_r0 = make_float_spin(15.0, 59.0, 0.1, 6, 24.5)
        r = self._add_row(grid, r, "Inner Radius (mm):", self._sp_r0)

        self._sp_r1 = make_float_spin(16.0, 60.0, 0.1, 6, 56.8)
        r = self._add_row(grid, r, "Outer Radius (mm):", self._sp_r1)

        self._sp_img_outer = make_float_spin(16.0, 60.0, 0.1, 4, 57.5)
        r = self._add_row(grid, r, "Image Outer Radius (CD):", self._sp_img_outer)

        self._sp_total_sectors = make_int_spin(16, 20000000, 16, 359849)
        r = self._add_row(grid, r, "Total Sectors:", self._sp_total_sectors)

        self._sp_usable_sectors = make_int_spin(16, 20000000, 16, 359847)
        r = self._add_row(grid, r, "Usable Sectors (CD/BD):", self._sp_usable_sectors)

        self._sp_start_angle = make_float_spin(-360.0, 360.0, 1.0, 2, 0.0)
        r = self._add_row(grid, r, "Track Start Angle (°):", self._sp_start_angle)

        self._sp_velocity = make_float_spin(100.0, 5000.0, 10.0, 2, 1200.0)
        r = self._add_row(grid, r, "Linear Velocity (CD mm/s):", self._sp_velocity)

        self._sp_channel_nm = make_float_spin(50.0, 300.0, 0.1, 2, 133.3)
        r = self._add_row(grid, r, "Channel Bit (DVD nm):", self._sp_channel_nm)

        # Cubic pitch entries (scientific notation friendly)
        pitch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._ent_pitch1 = Gtk.Entry(text="0")
        self._ent_pitch2 = Gtk.Entry(text="0")
        self._ent_pitch3 = Gtk.Entry(text="0")
        for ent, tip in (
            (self._ent_pitch1, "Linear pitch coeff"),
            (self._ent_pitch2, "Quadratic pitch coeff"),
            (self._ent_pitch3, "Cubic pitch coeff"),
        ):
            ent.set_width_chars(10)
            ent.set_tooltip_text(tip)
            ent.connect("changed", self._on_any_control_changed)
            pitch_box.pack_start(ent, True, True, 0)
        r = self._add_row(grid, r, "Pitch (Lin / Quad / Cub):", pitch_box)

        # DVD specific section
        self._dvd_adv_frame = Gtk.Frame(label="DVD Solve Options")
        dgrid = self._make_grid()
        self._dvd_adv_frame.add(dgrid)
        dr = 0

        self._sp_dvd_lba = make_int_spin(0, 5000000, 16, 0)
        dr = self._add_row(dgrid, dr, "Start LBA (--lba):", self._sp_dvd_lba)

        fill_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._sp_dvd_fill = make_int_spin(16, 5000000, 16, 2295104)
        fill_box.pack_start(self._sp_dvd_fill, True, True, 0)
        btn_full_fill = Gtk.Button.new_with_label("Full")
        btn_full_fill.set_tooltip_text("Set fill sectors to full 16-aligned disc size")
        btn_full_fill.connect("clicked", self._on_dvd_full_fill)
        fill_box.pack_start(btn_full_fill, False, False, 0)
        dr = self._add_row(dgrid, dr, "Fill Sectors (×16):", fill_box)

        self._ent_psn_offset = Gtk.Entry(text="0x30000")
        self._ent_psn_offset.connect("changed", self._on_any_control_changed)
        dr = self._add_row(dgrid, dr, "PSN Offset:", self._ent_psn_offset)

        self._sp_alpha_thresh = make_int_spin(1, 255, 1, 1)
        dr = self._add_row(dgrid, dr, "Alpha Threshold:", self._sp_alpha_thresh)

        self._sp_dvd_draw_lba = make_int_spin(0, 5000000, 16, 0)
        self._sp_dvd_draw_lba.set_tooltip_text("0 = automatic; only used when --data-dir is set")
        dr = self._add_row(dgrid, dr, "Drawing Start LBA:", self._sp_dvd_draw_lba)

        self._sw_dvd_fast = Gtk.Switch()
        self._sw_dvd_fast.set_active(True)
        self._sw_dvd_fast.set_halign(Gtk.Align.START)
        self._sw_dvd_fast.connect("notify::active", self._on_any_control_changed)
        dr = self._add_row(dgrid, dr, "Fast Output:", self._sw_dvd_fast)

        self._sp_dvd_workers = make_int_spin(0, 64, 1, 0)
        self._sp_dvd_workers.set_tooltip_text("0 = automatic CPU worker count")
        dr = self._add_row(dgrid, dr, "Fast Parallelism (0=auto):", self._sp_dvd_workers)

        self._sw_dvd_compat = Gtk.Switch()
        self._sw_dvd_compat.set_active(False)
        self._sw_dvd_compat.set_halign(Gtk.Align.START)
        self._sw_dvd_compat.connect("notify::active", self._on_any_control_changed)
        dr = self._add_row(dgrid, dr, "Read Compatibility:", self._sw_dvd_compat)

        self._cmb_dvd_compat_mode = Gtk.ComboBoxText()
        self._cmb_dvd_compat_mode.append("1", "Mode 1: Light")
        self._cmb_dvd_compat_mode.append("2", "Mode 2: Strong Black")
        self._cmb_dvd_compat_mode.append("3", "Mode 3: Zonal Strong")
        self._cmb_dvd_compat_mode.set_active_id("1")
        self._cmb_dvd_compat_mode.connect("changed", self._on_any_control_changed)
        dr = self._add_row(dgrid, dr, "Compat Mode:", self._cmb_dvd_compat_mode)

        grid.attach(self._dvd_adv_frame, 0, r, 2, 1)
        r += 1

        # CLI Command Preview
        cmd_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_cmd = Gtk.Label()
        lbl_cmd.set_markup("<b>CLI Command Preview</b>")
        lbl_cmd.set_xalign(0.0)
        cmd_box.pack_start(lbl_cmd, True, True, 0)
        btn_copy_cmd = Gtk.Button.new_with_label("Copy")
        btn_copy_cmd.connect("clicked", self._on_copy_command)
        cmd_box.pack_start(btn_copy_cmd, False, False, 0)
        grid.attach(cmd_box, 0, r, 2, 1)
        r += 1

        cmd_scroll = Gtk.ScrolledWindow()
        cmd_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        cmd_scroll.set_size_request(-1, 90)
        cmd_scroll.set_shadow_type(Gtk.ShadowType.IN)
        self._txt_cmd_preview = Gtk.TextView()
        self._txt_cmd_preview.set_editable(False)
        self._txt_cmd_preview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._apply_monospace_css(self._txt_cmd_preview, 8)
        cmd_scroll.add(self._txt_cmd_preview)
        grid.attach(cmd_scroll, 0, r, 2, 1)
        r += 1

        return grid

    def _build_burn_tab(self) -> Gtk.Widget:
        grid = self._make_grid()
        r = 0

        self._lbl_burn_tools = Gtk.Label()
        self._lbl_burn_tools.set_xalign(0.0)
        self._lbl_burn_tools.set_line_wrap(True)
        self._lbl_burn_tools.set_max_width_chars(46)
        grid.attach(self._lbl_burn_tools, 0, r, 2, 1)
        r += 1

        drv_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._cmb_drive = Gtk.ComboBoxText.new_with_entry()
        drv_box.pack_start(self._cmb_drive, True, True, 0)
        btn_ref = Gtk.Button.new_with_label("Refresh")
        btn_ref.connect("clicked", lambda *_: self._refresh_burn_tab())
        drv_box.pack_start(btn_ref, False, False, 0)
        r = self._add_row(grid, r, "Optical Drive:", drv_box)

        burn_file_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._ent_burn_file = Gtk.Entry()
        self._ent_burn_file.set_placeholder_text("Uses generated output file by default")
        burn_file_box.pack_start(self._ent_burn_file, True, True, 0)
        btn_bf = Gtk.Button.new_with_label("Browse…")
        btn_bf.connect("clicked", self._on_pick_burn_file)
        burn_file_box.pack_start(btn_bf, False, False, 0)
        r = self._add_row(grid, r, "Image / Track:", burn_file_box)

        adj_spd = Gtk.Adjustment(value=0, lower=0, upper=52, step_increment=1, page_increment=4)
        self._sp_burn_speed = Gtk.SpinButton(adjustment=adj_spd, climb_rate=1, digits=0)
        self._sp_burn_speed.set_tooltip_text("0 = drive automatic speed")
        r = self._add_row(grid, r, "Write Speed (0=Auto):", self._sp_burn_speed)

        self._chk_burn_dummy = Gtk.CheckButton(label="Simulate / Dummy burn (laser off test)")
        grid.attach(self._chk_burn_dummy, 1, r, 1, 1)
        r += 1

        self._btn_burn = Gtk.Button.new_with_label("Burn to Optical Disc…")
        self._btn_burn.get_style_context().add_class("suggested-action")
        self._btn_burn.connect("clicked", self._on_burn_clicked)
        grid.attach(self._btn_burn, 0, r, 2, 1)
        r += 1

        note = Gtk.Label(
            label="Tip: For CD Audio (.wav + .cue), wodim/cdrecord writes DAO using the generated .cue sheet. "
            "For DVD/BD ISOs, growisofs burns directly in -dvd-compat mode."
        )
        note.set_xalign(0.0)
        note.set_line_wrap(True)
        note.set_max_width_chars(48)
        note.get_style_context().add_class("dim-label")
        grid.attach(note, 0, r, 2, 1)
        r += 1

        return grid

    # ------------------------------------------------------------------ State sync

    def _current_mode(self) -> str:
        return self._cmb_mode.get_active_id() or "cd-audio"

    def _apply_mode(self, mode: str, select_first_preset: bool = False) -> None:
        self._updating_ui = True
        try:
            family = MODE_TO_FAMILY[mode]
            presets = get_presets(family)
            self._cmb_preset.remove_all()
            for p in presets:
                self._cmb_preset.append(p.id, p.name)
            if select_first_preset or not self._cmb_preset.get_active_id():
                self._cmb_preset.set_active_id(presets[0].id)
                self._load_preset_into_ui(presets[0])

            # Visibility & sensitivity by mode
            is_cd = family == "cd"
            is_cd_audio = mode == "cd-audio"
            is_dvd = family == "dvd"
            is_bd = family == "bd"

            self._cd_audio_frame.set_visible(is_cd_audio)
            self._data_frame.set_visible(not is_cd_audio)
            self._dvd_adv_frame.set_visible(is_dvd)

            self._sp_img_outer.set_sensitive(is_cd)
            self._sp_velocity.set_sensitive(is_cd)
            self._sp_usable_sectors.set_sensitive(is_cd or is_bd)
            self._sp_channel_nm.set_sensitive(is_dvd)

            # Tone levels: 4 only supported on CD
            if not is_cd:
                self._cmb_tone_levels.set_active_id("2")
            self._cmb_tone_levels.set_sensitive(is_cd)

            # Auto-adjust output extension if default-like
            cur_out = self._ent_output.get_text().strip()
            if cur_out:
                stem, ext = os.path.splitext(cur_out)
                if is_cd_audio:
                    want_ext = self._cmb_cd_ext.get_active_id() or ".wav"
                    if ext.lower() not in (".wav", ".raw"):
                        self._ent_output.set_text(stem + want_ext)
                else:
                    if ext.lower() != ".iso":
                        self._ent_output.set_text(stem + ".iso")

            # Sensible volume label default
            cur_lbl = self._ent_volume_label.get_text().strip()
            if cur_lbl in ("", "DISC_IMAGE", "CD_IMAGE", "DVD_IMAGE", "BD_IMAGE"):
                default_lbl = {"cd": "CD_IMAGE", "dvd": "DVD_IMAGE", "bd": "BD_IMAGE"}[family]
                self._ent_volume_label.set_text(default_lbl)

            mode_label = dict(MODE_ITEMS).get(mode, mode)
            self._headerbar.set_subtitle(f"{mode_label} · {self._cmb_preset.get_active_text() or ''}")
        finally:
            self._updating_ui = False

        self._update_geometry_summary()
        self._refresh_preview(force=True)
        self._update_command_preview()

    def _load_preset_into_ui(self, p: DiscPreset) -> None:
        self._sp_r0.set_value(p.inner_radius_mm)
        self._sp_r1.set_value(p.outer_radius_mm)
        self._sp_img_outer.set_value(p.image_outer_radius_mm)
        self._sp_total_sectors.set_value(p.total_sectors)
        self._sp_usable_sectors.set_value(p.usable_sectors)
        self._sp_velocity.set_value(p.linear_velocity_mm_s)
        self._sp_channel_nm.set_value(p.channel_bit_nm)
        self._ent_pitch1.set_text(f"{p.pitch_linear:.12g}" if p.pitch_linear else "0")
        self._ent_pitch2.set_text(f"{p.pitch_quadratic:.12g}" if p.pitch_quadratic else "0")
        self._ent_pitch3.set_text(f"{p.pitch_cubic:.12g}" if p.pitch_cubic else "0")
        if p.family == "dvd":
            self._sp_dvd_lba.set_value(0)
            self._sp_dvd_fill.set_value((p.total_sectors // 16) * 16)
        if p.family == "bd":
            self._sw_invert.set_active(p.invert_mapping)
        self._lbl_preset_desc.set_text(p.description)

    def _parse_float(self, text: str, default: float = 0.0) -> float:
        try:
            v = float(text.strip())
            return v if math.isfinite(v) else default
        except ValueError:
            return default

    def _build_config(self) -> JobConfig:
        mode = self._current_mode()
        family = MODE_TO_FAMILY[mode]
        preset_id = self._cmb_preset.get_active_id() or get_presets(family)[0].id
        draw_lba_val = int(self._sp_dvd_draw_lba.get_value())

        return JobConfig(
            binary_path=self._ent_binary.get_text().strip(),
            mode=mode,
            source_image=self._ent_source.get_text().strip(),
            output_path=self._ent_output.get_text().strip(),
            preset_id=preset_id,
            inner_radius_mm=self._sp_r0.get_value(),
            outer_radius_mm=self._sp_r1.get_value(),
            image_outer_radius_mm=self._sp_img_outer.get_value(),
            total_sectors=int(self._sp_total_sectors.get_value()),
            usable_sectors=int(self._sp_usable_sectors.get_value()),
            linear_velocity_mm_s=self._sp_velocity.get_value(),
            channel_bit_nm=self._sp_channel_nm.get_value(),
            start_angle_deg=self._sp_start_angle.get_value(),
            pitch_linear=self._parse_float(self._ent_pitch1.get_text(), 0.0),
            pitch_quadratic=self._parse_float(self._ent_pitch2.get_text(), 0.0),
            pitch_cubic=self._parse_float(self._ent_pitch3.get_text(), 0.0),
            rotation_deg=self._adj_rotation.get_value(),
            scale_pct=self._adj_scale.get_value(),
            pan_x_pct=self._adj_pan_x.get_value(),
            pan_y_pct=self._adj_pan_y.get_value(),
            contrast=self._adj_contrast.get_value(),
            gamma_exp=self._adj_gamma_exp.get_value(),
            visual_invert=(self._sw_invert.get_active() if family != "bd" else False),
            tone_dither=self._adj_dither.get_value(),
            tone_levels=int(self._cmb_tone_levels.get_active_id() or "2"),
            tone_brightness=int(self._adj_brightness.get_value()),
            tone_gamma=self._sw_tone_gamma.get_active(),
            alpha_threshold=int(self._sp_alpha_thresh.get_value()),
            cd_interleave=self._sw_cd_interleave.get_active(),
            cd_write_cue=self._sw_cd_cue.get_active(),
            dvd_lba=int(self._sp_dvd_lba.get_value()),
            dvd_fill_sectors=int(self._sp_dvd_fill.get_value()),
            dvd_psn_offset=self._ent_psn_offset.get_text().strip() or "0x30000",
            dvd_fast_output=self._sw_dvd_fast.get_active(),
            dvd_fast_parallelism=int(self._sp_dvd_workers.get_value()),
            dvd_read_compatibility=self._sw_dvd_compat.get_active(),
            dvd_read_compatibility_mode=int(self._cmb_dvd_compat_mode.get_active_id() or "1"),
            dvd_drawing_start_lba=(draw_lba_val if draw_lba_val > 0 else None),
            bd_invert=(self._sw_invert.get_active() if family == "bd" else False),
            data_dir=self._ent_data_dir.get_text().strip(),
            file_position=self._cmb_file_pos.get_active_id() or "inner",
            volume_label=self._ent_volume_label.get_text().strip() or "DISC_IMAGE",
        )

    def _update_geometry_summary(self) -> None:
        cfg = self._build_config()
        family = MODE_TO_FAMILY[cfg.mode]
        preset = find_preset(family, cfg.preset_id)
        disc_mm = 80 if preset.disc_diameter_mm <= 85 else 120
        sector_bytes = 2352 if cfg.mode == "cd-audio" else 2048
        sec_count = cfg.dvd_fill_sectors if (cfg.mode == "dvd" and not cfg.data_dir) else cfg.total_sectors
        est_mib = (sec_count * sector_bytes) / (1024 * 1024)
        self._lbl_geo_summary.set_text(
            f"Disc: {disc_mm} mm · Data zone: {cfg.inner_radius_mm:.2f}–{cfg.outer_radius_mm:.2f} mm · "
            f"Sectors: {cfg.total_sectors:,} · Est. output: {est_mib:,.1f} MiB"
        )

    def _update_command_preview(self) -> None:
        cfg = self._build_config()
        src = cfg.source_image or "<source_image>"
        out = cfg.output_path or "<output>"
        preview_cfg = JobConfig(**{**cfg.__dict__, "source_image": src, "output_path": out})
        cmd = build_cli_args(preview_cfg)
        self._txt_cmd_preview.get_buffer().set_text(format_cli_command(cmd))

    # ------------------------------------------------------------------ Event handlers

    def _on_any_control_changed(self, *_) -> None:
        if self._updating_ui:
            return
        self._update_geometry_summary()
        self._refresh_preview()
        self._update_command_preview()

    def _on_geometry_spin_changed(self, *_) -> None:
        if self._updating_ui:
            return
        self._update_geometry_summary()
        self._refresh_preview()
        self._update_command_preview()

    def _on_mode_changed(self, *_) -> None:
        if self._updating_ui:
            return
        self._apply_mode(self._current_mode(), select_first_preset=True)

    def _on_preset_changed(self, *_) -> None:
        if self._updating_ui:
            return
        mode = self._current_mode()
        family = MODE_TO_FAMILY[mode]
        pid = self._cmb_preset.get_active_id()
        if not pid:
            return
        preset = find_preset(family, pid)
        self._updating_ui = True
        try:
            self._load_preset_into_ui(preset)
            mode_label = dict(MODE_ITEMS).get(mode, mode)
            self._headerbar.set_subtitle(f"{mode_label} · {preset.name}")
        finally:
            self._updating_ui = False
        self._update_geometry_summary()
        self._refresh_preview(force=True)
        self._update_command_preview()

    def _on_cd_ext_changed(self, *_) -> None:
        if self._updating_ui:
            return
        ext = self._cmb_cd_ext.get_active_id() or ".wav"
        self._sw_cd_cue.set_sensitive(ext == ".wav")
        cur_out = self._ent_output.get_text().strip()
        if cur_out:
            stem, _ = os.path.splitext(cur_out)
            self._ent_output.set_text(stem + ext)
        self._update_command_preview()

    def _on_dvd_full_fill(self, *_) -> None:
        total = int(self._sp_total_sectors.get_value())
        lba = int(self._sp_dvd_lba.get_value())
        rem = max(16, ((total - lba) // 16) * 16)
        self._sp_dvd_fill.set_value(rem)

    def _on_reset_transform(self, *_) -> None:
        self._updating_ui = True
        try:
            self._adj_rotation.set_value(0.0)
            self._adj_scale.set_value(100.0)
            self._adj_pan_x.set_value(0.0)
            self._adj_pan_y.set_value(0.0)
            self._adj_contrast.set_value(1.0)
            self._adj_gamma_exp.set_value(1.0)
        finally:
            self._updating_ui = False
        self._refresh_preview(force=True)
        self._update_command_preview()

    def _on_copy_command(self, *_) -> None:
        buf = self._txt_cmd_preview.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(text, -1)
        self._append_log("Copied CLI command to clipboard.\n")

    def _on_clear_log(self, *_) -> None:
        self._log_buffer.set_text("")

    # ------------------------------------------------------------------ File pickers

    def _on_pick_binary(self, *_) -> None:
        dlg = Gtk.FileChooserDialog(
            title="Select disc-image-studio Binary",
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        if dlg.run() == Gtk.ResponseType.OK:
            self._ent_binary.set_text(dlg.get_filename())
        dlg.destroy()

    def _on_pick_image(self, *_) -> None:
        dlg = Gtk.FileChooserDialog(
            title="Select Source Artwork Image",
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        flt = Gtk.FileFilter()
        flt.set_name("Images (PNG, JPEG, BMP, GIF, WebP)")
        for pat in ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.gif", "*.webp", "*.tif", "*.tiff"):
            flt.add_pattern(pat)
            flt.add_pattern(pat.upper())
        dlg.add_filter(flt)
        if dlg.run() == Gtk.ResponseType.OK:
            self._load_image_file(dlg.get_filename())
        dlg.destroy()

    def _load_image_file(self, path: str) -> None:
        try:
            rgba, info = load_source_image(path)
        except Exception as exc:
            self._show_error("Could not load image", str(exc))
            return

        self._source_rgba = rgba
        self._source_info = info
        self._ent_source.set_text(path)
        self._lbl_image_info.set_text(
            f"{os.path.basename(path)} ({info.width}×{info.height}, {info.mode})"
        )
        self._refresh_preview(force=True)
        self._update_command_preview()

    def _on_pick_output(self, *_) -> None:
        mode = self._current_mode()
        dlg = Gtk.FileChooserDialog(
            title="Choose Output Image / Track Path",
            parent=self,
            action=Gtk.FileChooserAction.SAVE,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_SAVE, Gtk.ResponseType.OK,
        )
        dlg.set_do_overwrite_confirmation(True)
        cur = self._ent_output.get_text().strip()
        if cur:
            if os.path.isdir(os.path.dirname(cur)):
                dlg.set_current_folder(os.path.dirname(cur))
            dlg.set_current_name(os.path.basename(cur))
        else:
            default_name = "output_disc.wav" if mode == "cd-audio" else "output_disc.iso"
            dlg.set_current_name(default_name)

        if dlg.run() == Gtk.ResponseType.OK:
            chosen = dlg.get_filename()
            if not os.path.splitext(chosen)[1]:
                if mode == "cd-audio":
                    chosen += (self._cmb_cd_ext.get_active_id() or ".wav")
                else:
                    chosen += ".iso"
            self._ent_output.set_text(chosen)
            if not self._ent_burn_file.get_text().strip():
                self._ent_burn_file.set_placeholder_text(chosen)
        dlg.destroy()

    def _on_pick_data_dir(self, *_) -> None:
        dlg = Gtk.FileChooserDialog(
            title="Select Files Directory (--data-dir)",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        if dlg.run() == Gtk.ResponseType.OK:
            self._ent_data_dir.set_text(dlg.get_filename())
        dlg.destroy()

    def _on_pick_burn_file(self, *_) -> None:
        dlg = Gtk.FileChooserDialog(
            title="Select Generated ISO or WAV/RAW Track to Burn",
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        if dlg.run() == Gtk.ResponseType.OK:
            self._ent_burn_file.set_text(dlg.get_filename())
        dlg.destroy()

    # ------------------------------------------------------------------ Circular disc preview

    def _refresh_preview(self, force: bool = False) -> None:
        if self._source_rgba is None:
            self._preview_pixbuf = None
            self._canvas.queue_draw()
            return

        cfg = self._build_config()
        sim = self._chk_sim_preview.get_active()
        invert_flag = cfg.bd_invert if MODE_TO_FAMILY[cfg.mode] == "bd" else cfg.visual_invert
        key = (
            cfg.source_image,
            round(cfg.rotation_deg, 2),
            round(cfg.scale_pct, 2),
            round(cfg.pan_x_pct, 2),
            round(cfg.pan_y_pct, 2),
            round(cfg.contrast, 3),
            round(cfg.gamma_exp, 3),
            invert_flag,
            sim,
            round(cfg.tone_dither, 2) if sim else 0.0,
            cfg.tone_levels if sim else 2,
            cfg.tone_brightness if sim else 0,
            cfg.tone_gamma if sim else False,
        )
        if not force and key == self._preview_render_key:
            return

        self._preview_render_key = key
        canvas_img = render_disc_canvas(
            source_rgba=self._source_rgba,
            canvas_size=640,
            rotation_deg=cfg.rotation_deg,
            scale_pct=cfg.scale_pct,
            pan_x_pct=cfg.pan_x_pct,
            pan_y_pct=cfg.pan_y_pct,
            contrast=cfg.contrast,
            gamma_exp=cfg.gamma_exp,
            visual_invert=invert_flag,
        )
        if sim:
            canvas_img = simulate_tone_preview(
                canvas_rgba=canvas_img,
                dither_strength=cfg.tone_dither,
                levels=cfg.tone_levels,
                brightness=cfg.tone_brightness,
                srgb_linear=cfg.tone_gamma,
                invert_bd=False,  # already applied above for preview
            )
        self._preview_pixbuf = _pil_to_pixbuf(canvas_img)
        self._canvas.queue_draw()

    def _on_canvas_draw(self, widget: Gtk.DrawingArea, cr) -> bool:
        alloc = widget.get_allocation()
        w, h = alloc.width, alloc.height
        cx, cy = w / 2.0, h / 2.0

        cfg = self._build_config()
        family = MODE_TO_FAMILY[cfg.mode]
        preset = find_preset(family, cfg.preset_id)
        disc_outer_mm = preset.disc_diameter_mm / 2.0  # 60.0 or 40.0 mm
        disc_radius_px = max(40.0, min(w, h) * 0.46)
        mm_to_px = disc_radius_px / disc_outer_mm

        r_hole_px = 7.5 * mm_to_px
        r_clamp_px = 16.5 * mm_to_px
        r0_px = cfg.inner_radius_mm * mm_to_px
        r1_px = min(disc_outer_mm, cfg.outer_radius_mm) * mm_to_px

        # Studio dark background
        cr.set_source_rgb(0.11, 0.12, 0.14)
        cr.paint()

        # Subtle drop shadow under disc
        cr.arc(cx + 3, cy + 5, disc_radius_px + 2, 0, 2 * math.pi)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.45)
        cr.fill()

        # Polycarbonate disc base (annulus 7.5mm .. disc_outer_mm)
        cr.save()
        cr.new_sub_path()
        cr.arc(cx, cy, disc_radius_px, 0, 2 * math.pi)
        cr.new_sub_path()
        cr.arc_negative(cx, cy, r_hole_px, 2 * math.pi, 0)
        cr.clip()

        # Metallic substrate gradient
        if family == "cd":
            cr.set_source_rgb(0.76, 0.80, 0.84)
        elif family == "dvd":
            cr.set_source_rgb(0.68, 0.62, 0.78)
        else:
            cr.set_source_rgb(0.66, 0.73, 0.83)
        cr.paint()

        # Transformed artwork scaled to [-disc_radius_px, +disc_radius_px]
        if self._preview_pixbuf is not None:
            pb = self._preview_pixbuf
            sx = (2.0 * disc_radius_px) / pb.get_width()
            sy = (2.0 * disc_radius_px) / pb.get_height()
            cr.save()
            cr.translate(cx - disc_radius_px, cy - disc_radius_px)
            cr.scale(sx, sy)
            Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
            cr.paint()
            cr.restore()
        else:
            # Prompt text when no image is loaded
            cr.set_source_rgba(0.12, 0.14, 0.18, 0.75)
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(14.0)
            msg = "Drop an image here or click Open Image…"
            extents = cr.text_extents(msg)
            cr.move_to(cx - extents.width / 2.0, cy - r_clamp_px - 22)
            cr.show_text(msg)

        # Shade non-writable inner hub (7.5mm .. r0) and outer margin (r1 .. disc_outer_mm)
        cr.new_sub_path()
        cr.arc(cx, cy, r0_px, 0, 2 * math.pi)
        cr.new_sub_path()
        cr.arc_negative(cx, cy, r_hole_px, 2 * math.pi, 0)
        cr.set_source_rgba(0.08, 0.09, 0.11, 0.55)
        cr.fill()

        if r1_px < disc_radius_px - 1.0:
            cr.new_sub_path()
            cr.arc(cx, cy, disc_radius_px, 0, 2 * math.pi)
            cr.new_sub_path()
            cr.arc_negative(cx, cy, r1_px, 2 * math.pi, 0)
            cr.set_source_rgba(0.08, 0.09, 0.11, 0.45)
            cr.fill()

        # Inner clamping ring indicator
        cr.arc(cx, cy, r_clamp_px, 0, 2 * math.pi)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.28)
        cr.set_line_width(1.0)
        cr.stroke()

        # Data zone inner & outer rings (r0, r1)
        cr.set_dash([5.0, 4.0], 0.0)
        cr.arc(cx, cy, r0_px, 0, 2 * math.pi)
        cr.set_source_rgba(0.25, 0.85, 0.95, 0.85)
        cr.set_line_width(1.5)
        cr.stroke()

        cr.arc(cx, cy, r1_px, 0, 2 * math.pi)
        cr.set_source_rgba(0.35, 0.95, 0.55, 0.85)
        cr.set_line_width(1.5)
        cr.stroke()

        if family == "cd" and abs(cfg.image_outer_radius_mm - cfg.outer_radius_mm) > 0.05:
            r_img_out_px = min(disc_outer_mm, cfg.image_outer_radius_mm) * mm_to_px
            cr.set_dash([2.0, 3.0], 0.0)
            cr.arc(cx, cy, r_img_out_px, 0, 2 * math.pi)
            cr.set_source_rgba(1.0, 0.78, 0.25, 0.8)
            cr.set_line_width(1.2)
            cr.stroke()

        cr.set_dash([], 0.0)
        cr.restore()

        # Crisp spindle hole & outer polycarbonate edge outlines
        cr.arc(cx, cy, disc_radius_px, 0, 2 * math.pi)
        cr.set_source_rgba(0.9, 0.92, 0.96, 0.6)
        cr.set_line_width(1.5)
        cr.stroke()

        cr.arc(cx, cy, r_hole_px, 0, 2 * math.pi)
        cr.set_source_rgba(0.85, 0.88, 0.92, 0.75)
        cr.set_line_width(1.5)
        cr.stroke()

        # Legend in top-left corner
        cr.set_font_size(11.0)
        cr.set_source_rgba(0.25, 0.85, 0.95, 0.95)
        cr.move_to(10, 18)
        cr.show_text(f"r0: {cfg.inner_radius_mm:.2f} mm")
        cr.set_source_rgba(0.35, 0.95, 0.55, 0.95)
        cr.move_to(10, 34)
        cr.show_text(f"r1: {cfg.outer_radius_mm:.2f} mm")

        return False

    def _on_canvas_button_press(self, widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1 and self._source_rgba is not None:
            self._drag_active = True
            self._drag_start_x = event.x
            self._drag_start_y = event.y
            self._drag_orig_pan_x = self._adj_pan_x.get_value()
            self._drag_orig_pan_y = self._adj_pan_y.get_value()
        return True

    def _on_canvas_button_release(self, widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1:
            self._drag_active = False
        return True

    def _on_canvas_motion(self, widget: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        if not self._drag_active:
            return False
        alloc = widget.get_allocation()
        disc_radius_px = max(40.0, min(alloc.width, alloc.height) * 0.46)
        dx_pct = ((event.x - self._drag_start_x) / disc_radius_px) * 100.0
        dy_pct = ((event.y - self._drag_start_y) / disc_radius_px) * 100.0
        self._updating_ui = True
        try:
            self._adj_pan_x.set_value(max(-100.0, min(100.0, self._drag_orig_pan_x + dx_pct)))
            self._adj_pan_y.set_value(max(-100.0, min(100.0, self._drag_orig_pan_y + dy_pct)))
        finally:
            self._updating_ui = False
        self._refresh_preview()
        return True

    def _on_canvas_scroll(self, widget: Gtk.Widget, event: Gdk.EventScroll) -> bool:
        if self._source_rgba is None:
            return False
        delta = 0.0
        if event.direction == Gdk.ScrollDirection.UP:
            delta = 5.0
        elif event.direction == Gdk.ScrollDirection.DOWN:
            delta = -5.0
        elif event.direction == Gdk.ScrollDirection.SMOOTH:
            delta = -event.delta_y * 5.0
        if delta != 0.0:
            new_val = max(10.0, min(300.0, self._adj_scale.get_value() + delta))
            self._adj_scale.set_value(new_val)
        return True

    def _on_canvas_drop(self, widget, drag_context, x, y, data, info, time) -> None:
        uris = data.get_uris()
        if uris:
            parsed = urllib.parse.urlparse(uris[0])
            path = urllib.parse.unquote(parsed.path)
            if os.path.isfile(path):
                self._load_image_file(path)

    # ------------------------------------------------------------------ Process runner

    def _append_log(self, text: str) -> None:
        end_iter = self._log_buffer.get_end_iter()
        self._log_buffer.insert(end_iter, text)
        mark = self._log_buffer.create_mark(None, self._log_buffer.get_end_iter(), False)
        self._log_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)

    def _set_busy(self, busy: bool) -> None:
        self._btn_generate.set_sensitive(not busy)
        self._btn_burn.set_sensitive(not busy)
        self._btn_cancel.set_sensitive(busy)

    def _cleanup_temp_image(self) -> None:
        if self._temp_image_path and os.path.exists(self._temp_image_path):
            try:
                os.remove(self._temp_image_path)
            except OSError:
                pass
        self._temp_image_path = None

    def _run_subprocess(
        self,
        cmd: List[str],
        progress_parser,
        done_title: str,
        on_success=None,
    ) -> None:
        self._proc_cancelled = False
        self._set_busy(True)
        self._progress.set_fraction(0.0)
        self._progress.set_text("Starting…")
        self._append_log(f"$ {format_cli_command(cmd)}\n")

        def worker() -> None:
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    errors="replace",
                )
                self._proc = proc
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    GLib.idle_add(self._handle_proc_line, raw_line, progress_parser)
                rc = proc.wait()
                GLib.idle_add(self._handle_proc_done, rc, done_title, on_success)
            except Exception as exc:
                GLib.idle_add(self._handle_proc_error, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_proc_line(self, line: str, progress_parser) -> bool:
        self._append_log(line if line.endswith("\n") else line + "\n")
        parsed = progress_parser(line)
        if parsed is not None:
            frac, status = parsed
            self._progress.set_fraction(frac)
            self._progress.set_text(status)
        return False

    def _handle_proc_done(self, rc: int, done_title: str, on_success) -> bool:
        self._proc = None
        self._cleanup_temp_image()
        self._set_busy(False)
        if self._proc_cancelled:
            self._progress.set_text("Cancelled")
            self._append_log("Process cancelled by user.\n")
        elif rc == 0:
            self._progress.set_fraction(1.0)
            self._progress.set_text(done_title)
            self._append_log(f"{done_title} (exit code 0)\n")
            if on_success:
                on_success()
        else:
            self._progress.set_text(f"Failed (exit code {rc})")
            self._append_log(f"Process exited with code {rc}.\n")
        return False

    def _handle_proc_error(self, err: str) -> bool:
        self._proc = None
        self._cleanup_temp_image()
        self._set_busy(False)
        self._progress.set_text("Execution Error")
        self._append_log(f"Error: {err}\n")
        self._show_error("Command Execution Failed", err)
        return False

    def _on_generate_clicked(self, *_) -> None:
        if self._proc is not None:
            return
        cfg = self._build_config()
        errors = validate_config(cfg)
        if errors:
            self._show_error("Invalid Configuration", "\n".join(errors))
            return
        if self._source_rgba is None:
            self._show_error("Missing Image", "Please open a source image first.")
            return

        try:
            eff_img, tmp_path = prepare_cli_input_image(self._source_rgba, cfg)
            self._temp_image_path = tmp_path
        except Exception as exc:
            self._show_error("Image Export Failed", str(exc))
            return

        cmd = build_cli_args(cfg, effective_image_path=eff_img)

        def after_gen() -> None:
            self._ent_burn_file.set_placeholder_text(cfg.output_path)

        self._run_subprocess(
            cmd=cmd,
            progress_parser=parse_progress_line,
            done_title=f"Generated {os.path.basename(cfg.output_path)}",
            on_success=after_gen,
        )

    def _on_cancel_clicked(self, *_) -> None:
        if self._proc is not None:
            self._proc_cancelled = True
            try:
                self._proc.terminate()
            except OSError:
                pass

    # ------------------------------------------------------------------ Burn integration

    def _refresh_burn_tab(self) -> None:
        self._burn_tools = detect_burn_tools()
        parts: List[str] = []
        parts.append(f"growisofs: {self._burn_tools.growisofs or 'not installed'}")
        parts.append(f"wodim: {self._burn_tools.wodim or 'not installed'}")
        parts.append(f"cdrecord: {self._burn_tools.cdrecord or 'not installed'}")
        self._lbl_burn_tools.set_text("Detected tools — " + " | ".join(parts))

        drives = detect_optical_drives()
        self._cmb_drive.remove_all()
        if drives:
            for d in drives:
                self._cmb_drive.append_text(d)
            self._cmb_drive.set_active(0)
        else:
            self._cmb_drive.append_text("/dev/sr0")
            self._cmb_drive.set_active(0)

    def _on_burn_clicked(self, *_) -> None:
        if self._proc is not None:
            return
        mode = self._current_mode()
        target_file = self._ent_burn_file.get_text().strip() or self._ent_output.get_text().strip()
        device = self._cmb_drive.get_active_text() or ""
        speed = int(self._sp_burn_speed.get_value())
        simulate = self._chk_burn_dummy.get_active()

        cmd, err = build_burn_command(
            tools=self._burn_tools,
            mode=mode,
            output_path=target_file,
            device=device,
            speed=speed,
            simulate=simulate,
        )
        if err or cmd is None:
            self._show_error("Cannot Start Burn", err or "Unknown burn error.")
            return

        sim_note = " (SIMULATION / DUMMY)" if simulate else " (REAL WRITE)"
        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=f"Confirm Optical Disc Burn{sim_note}",
        )
        dlg.format_secondary_text(
            f"Drive: {device}\nFile: {target_file}\n\nCommand:\n{format_cli_command(cmd)}"
        )
        resp = dlg.run()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK:
            return

        self._run_subprocess(
            cmd=cmd,
            progress_parser=parse_burn_progress,
            done_title="Disc burn completed",
        )

    # ------------------------------------------------------------------ Helpers

    def _show_error(self, title: str, message: str) -> None:
        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text=title,
        )
        dlg.format_secondary_text(message)
        dlg.run()
        dlg.destroy()

    def _on_delete_event(self, *_) -> bool:
        if self._proc is not None:
            self._proc_cancelled = True
            try:
                self._proc.terminate()
            except OSError:
                pass
        self._cleanup_temp_image()
        return False


class DiscStudioApp(Gtk.Application):
    def __init__(self, initial_image: Optional[str] = None) -> None:
        super().__init__(application_id="org.discimagestudio.gui")
        self._initial_image = initial_image

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = DiscStudioWindow(self)
            if self._initial_image and os.path.isfile(self._initial_image):
                win._load_image_file(self._initial_image)
        win.show_all()
        win.present()


def main(argv: List[str]) -> int:
    initial_img = argv[1] if len(argv) > 1 and os.path.isfile(argv[1]) else None
    app = DiscStudioApp(initial_image=initial_img)
    return app.run(argv[:1])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
