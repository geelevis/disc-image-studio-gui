"""Built-in optical disc presets extracted from ./disc-image-studio."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class DiscPreset:
    """Physical and logical geometry preset for CD, DVD, or Blu-ray media."""

    id: str
    family: str  # "cd", "dvd", "bd"
    name: str
    description: str
    inner_radius_mm: float
    outer_radius_mm: float
    total_sectors: int
    usable_sectors: int
    disc_diameter_mm: float = 120.0
    linear_velocity_mm_s: float = 1200.0
    channel_bit_nm: float = 133.3
    pitch_linear: float = 0.0
    pitch_quadratic: float = 0.0
    pitch_cubic: float = 0.0
    invert_mapping: bool = False
    image_outer_radius_mm: float = 57.5
    is_custom: bool = False


CD_PRESETS: List[DiscPreset] = [
    DiscPreset(
        id="cd-80",
        family="cd",
        name="Standard 80 min CD (700 MB)",
        description="ECMA-130 / ISO/IEC 10149 standard 1200 mm/s, 120 mm, 359,849 sectors (24.5–56.8 mm).",
        inner_radius_mm=24.5,
        outer_radius_mm=56.8,
        total_sectors=359849,
        usable_sectors=359847,
        linear_velocity_mm_s=1200.0,
        image_outer_radius_mm=57.5,
    ),
    DiscPreset(
        id="cd-74",
        family="cd",
        name="Standard 74 min CD (650 MB)",
        description="ECMA-130 / ISO/IEC 10149 standard 1200 mm/s, 120 mm, 333,000 sectors (24.5–56.8 mm).",
        inner_radius_mm=24.5,
        outer_radius_mm=56.8,
        total_sectors=333000,
        usable_sectors=332998,
        linear_velocity_mm_s=1200.0,
        image_outer_radius_mm=57.5,
    ),
    DiscPreset(
        id="ritek-medical-aqua",
        family="cd",
        name="Ritek Medical Aqua CD-R (Calibrated)",
        description="Measured 24.911–57.931 mm, 359,845 sectors, 1200 mm/s. MID 97m15s17f (RSD80M-00009 80).",
        inner_radius_mm=24.911275,
        outer_radius_mm=57.931155,
        total_sectors=359845,
        usable_sectors=359843,
        linear_velocity_mm_s=1200.0,
        image_outer_radius_mm=57.931155,
    ),
    DiscPreset(
        id="verbatim-azo-43438",
        family="cd",
        name="Verbatim CD-R AZO 43438 (Calibrated)",
        description="Measured 24.838–58.021 mm, 359,848 sectors, 1200 mm/s. MID 97m34s23f (ZE6778-CDR-A80A AZO).",
        inner_radius_mm=24.837775,
        outer_radius_mm=58.020875,
        total_sectors=359848,
        usable_sectors=359846,
        linear_velocity_mm_s=1200.0,
        image_outer_radius_mm=58.020875,
    ),
    DiscPreset(
        id="verbatim-cd-rw-43480",
        family="cd",
        name="Verbatim CD-RW 43480 (Calibrated)",
        description="Measured 24.848–58.041 mm, 359,849 sectors (359,847 writable), cubic pitch. ATIP 97m34s23f.",
        inner_radius_mm=24.848239635686063,
        outer_radius_mm=58.04108441549514,
        total_sectors=359849,
        usable_sectors=359847,
        linear_velocity_mm_s=1200.0,
        pitch_linear=-6.950098231109995e-06,
        pitch_quadratic=-1.7729155165195826e-05,
        pitch_cubic=1.630320478970918e-05,
        image_outer_radius_mm=58.04108441549514,
    ),
    DiscPreset(
        id="custom-cd",
        family="cd",
        name="Custom CD Geometry",
        description="Manually specify radii, sectors, velocity, and cubic pitch coefficients.",
        inner_radius_mm=24.5,
        outer_radius_mm=56.8,
        total_sectors=359849,
        usable_sectors=359847,
        linear_velocity_mm_s=1200.0,
        image_outer_radius_mm=57.5,
        is_custom=True,
    ),
]

DVD_PRESETS: List[DiscPreset] = [
    DiscPreset(
        id="dvd-5-120mm",
        family="dvd",
        name="Standard 12 cm Single-Layer DVD (DVD-5)",
        description="ISO/IEC 16448 standard 120 mm DVD-5 data zone: 24.0–58.0 mm, 2,295,104 sectors.",
        inner_radius_mm=24.0,
        outer_radius_mm=58.0,
        total_sectors=2295104,
        usable_sectors=2295104,
        channel_bit_nm=133.3,
    ),
    DiscPreset(
        id="verbatim-dvd-r-azo-43533",
        family="dvd",
        name="Verbatim DVD-R AZO 43533 (Calibrated)",
        description="Verified calibration 23.991–57.965 mm, 2,297,888 sectors, cubic pitch. MID MCC 03RG20.",
        inner_radius_mm=23.991460627731737,
        outer_radius_mm=57.964893657925366,
        total_sectors=2297888,
        usable_sectors=2297888,
        channel_bit_nm=133.3,
        pitch_linear=-3.9256854319227684e-05,
        pitch_quadratic=6.964795915429256e-05,
        pitch_cubic=-4.670918950137523e-05,
    ),
    DiscPreset(
        id="verbatim-dvd-r-azo-43523",
        family="dvd",
        name="Verbatim DVD-R AZO 43523 (Calibrated)",
        description="Measured 23.991–57.965 mm, 2,297,888 sectors, cubic pitch (matches 43533).",
        inner_radius_mm=23.991460627731737,
        outer_radius_mm=57.964893657925366,
        total_sectors=2297888,
        usable_sectors=2297888,
        channel_bit_nm=133.3,
        pitch_linear=-3.9256854319227684e-05,
        pitch_quadratic=6.964795915429256e-05,
        pitch_cubic=-4.670918950137523e-05,
    ),
    DiscPreset(
        id="verbatim-dvd-plus-r-azo-43498",
        family="dvd",
        name="Verbatim DVD+R AZO 43498 (Calibrated)",
        description="Measured 23.954–57.981 mm, 2,295,104 sectors, cubic pitch.",
        inner_radius_mm=23.954070288547207,
        outer_radius_mm=57.981456053451275,
        total_sectors=2295104,
        usable_sectors=2295104,
        channel_bit_nm=133.3,
        pitch_linear=-1.1055153059816393e-05,
        pitch_quadratic=-1.7233535436312236e-06,
        pitch_cubic=5.55123860136712e-06,
    ),
    DiscPreset(
        id="verbatim-dvd-plus-rw-94520-95043",
        family="dvd",
        name="Verbatim DVD+RW 94520 / 95043 (Calibrated)",
        description="Measured 23.980–57.992 mm, 2,295,104 sectors, cubic pitch. MID MKM A02.",
        inner_radius_mm=23.980218014466367,
        outer_radius_mm=57.992242964473164,
        total_sectors=2295104,
        usable_sectors=2295104,
        channel_bit_nm=133.3,
        pitch_linear=-1.1634886202119528e-05,
        pitch_quadratic=-3.3979833896105916e-07,
        pitch_cubic=4.091381687648905e-06,
    ),
    DiscPreset(
        id="verbatim-dvd-rw-43284-43285",
        family="dvd",
        name="Verbatim DVD-RW 43284 / 43285 (Calibrated)",
        description="Measured 23.987–57.961 mm, 2,297,888 sectors, cubic pitch. MID MCC 01RW4X.",
        inner_radius_mm=23.987195309256087,
        outer_radius_mm=57.96147511900821,
        total_sectors=2297888,
        usable_sectors=2297888,
        channel_bit_nm=133.3,
        pitch_linear=-6.895292187853084e-05,
        pitch_quadratic=0.00011961924687769748,
        pitch_cubic=-7.110501507157955e-05,
    ),
    DiscPreset(
        id="philips-dvd-plus-r",
        family="dvd",
        name="Philips DVD+R (Calibrated)",
        description="Measured 24.158–57.881 mm, 2,295,104 sectors, cubic pitch.",
        inner_radius_mm=24.157723798864616,
        outer_radius_mm=57.8810391592571,
        total_sectors=2295104,
        usable_sectors=2295104,
        channel_bit_nm=133.3,
        pitch_linear=-0.00015487792452410765,
        pitch_quadratic=0.0001962455822194293,
        pitch_cubic=-8.668360288829189e-05,
    ),
    DiscPreset(
        id="ritek-dvd-plus-r-e-series",
        family="dvd",
        name="Ritek DVD+R E-Series (Calibrated)",
        description="Measured 24.048–58.026 mm, 2,295,104 sectors, cubic pitch.",
        inner_radius_mm=24.048201325754512,
        outer_radius_mm=58.02648816120639,
        total_sectors=2295104,
        usable_sectors=2295104,
        channel_bit_nm=133.3,
        pitch_linear=4.448895078187968e-05,
        pitch_quadratic=-0.00010130233076827166,
        pitch_cubic=6.625808735161595e-05,
    ),
    DiscPreset(
        id="ritek-dvd-plus-rw-4x",
        family="dvd",
        name="Ritek Excellent X DVD+RW 4x (Calibrated)",
        description="Measured 23.942–58.144 mm, 2,295,104 sectors, cubic pitch. MID RITEK-004-48.",
        inner_radius_mm=23.94175055849737,
        outer_radius_mm=58.14381800018976,
        total_sectors=2295104,
        usable_sectors=2295104,
        channel_bit_nm=133.3,
        pitch_linear=2.527588772812498e-05,
        pitch_quadratic=-6.043471664833591e-06,
        pitch_cubic=-8.489947530016172e-08,
    ),
    DiscPreset(
        id="ritek-dvd-r-e-series",
        family="dvd",
        name="Ritek DVD-R E-Series (Calibrated)",
        description="Measured 24.063–58.234 mm, 2,298,496 total (2,297,888 usable) sectors, cubic pitch.",
        inner_radius_mm=24.063109184084034,
        outer_radius_mm=58.23373375457525,
        total_sectors=2298496,
        usable_sectors=2297888,
        channel_bit_nm=133.3,
        pitch_linear=-3.2229430281730407e-06,
        pitch_quadratic=1.0507210681810583e-05,
        pitch_cubic=-8.562064227346657e-06,
    ),
    DiscPreset(
        id="dvd-5-80mm",
        family="dvd",
        name="Standard 8 cm Mini DVD (DVD-5)",
        description="ISO/IEC 16448 standard 80 mm single-layer DVD: 24.0–38.0 mm, 714,544 sectors.",
        inner_radius_mm=24.0,
        outer_radius_mm=38.0,
        total_sectors=714544,
        usable_sectors=713936,
        disc_diameter_mm=80.0,
        channel_bit_nm=133.3,
    ),
    DiscPreset(
        id="my-verbatim-mcc004",
        family="dvd",
        name="My Verbatim MCC004 (Calibrated)",
        description="Drive-timing calibrated Verbatim MCC/004 DVD+R: 23.954–57.981 mm, 2,295,104 sectors, cubic pitch (0.24° RMS).",
        inner_radius_mm=23.954063965052054,
        outer_radius_mm=57.98145977552822,
        total_sectors=2295104,
        usable_sectors=2295104,
        channel_bit_nm=133.3,
        pitch_linear=-1.7045503176232374e-05,
        pitch_quadratic=-4.6720848376943733e-07,
        pitch_cubic=1.1387424321916153e-05,
        is_custom=True,
    ),
    DiscPreset(
        id="custom-dvd",
        family="dvd",
        name="Custom DVD Geometry",
        description="Manually specify radii, total/fill sectors, channel-bit length, and cubic pitch.",
        inner_radius_mm=24.0,
        outer_radius_mm=58.0,
        total_sectors=2295104,
        usable_sectors=2295104,
        channel_bit_nm=133.3,
        is_custom=True,
    ),
]

BD_PRESETS: List[DiscPreset] = [
    DiscPreset(
        id="bd-r-sl-25gb",
        family="bd",
        name="Standard 25 GB Single-Layer BD-R",
        description="ISO/IEC 30190 standard single-layer BD-R: 24.0–58.0 mm, 12,219,392 sectors.",
        inner_radius_mm=24.0,
        outer_radius_mm=58.0,
        total_sectors=12219392,
        usable_sectors=12219392,
        invert_mapping=False,
    ),
    DiscPreset(
        id="bd-r-ritek-10x",
        family="bd",
        name="Ritek BD-R 10x (Calibrated)",
        description="Measured 23.988–58.023 mm, 12,219,392 sectors. MID RITEK-BR2.",
        inner_radius_mm=23.98822105616562,
        outer_radius_mm=58.023234731100764,
        total_sectors=12219392,
        usable_sectors=12219392,
        invert_mapping=False,
    ),
    DiscPreset(
        id="bd-r-ritek-12x",
        family="bd",
        name="Ritek BD-R 12x (Calibrated)",
        description="Measured 23.988–58.022 mm, 12,219,392 sectors.",
        inner_radius_mm=23.98795,
        outer_radius_mm=58.02236,
        total_sectors=12219392,
        usable_sectors=12219392,
        invert_mapping=False,
    ),
    DiscPreset(
        id="bd-r-verbatim-64099",
        family="bd",
        name="Verbatim BD-R 64099 (Calibrated)",
        description="Measured 23.987–57.988 mm, 12,219,392 sectors. MID CMCMAG-BA5.",
        inner_radius_mm=23.987042157339335,
        outer_radius_mm=57.987960341783236,
        total_sectors=12219392,
        usable_sectors=12219392,
        invert_mapping=False,
    ),
    DiscPreset(
        id="bd-r-verbatim-64293",
        family="bd",
        name="Verbatim BD-R 64293 (Calibrated)",
        description="Measured 23.987–57.988 mm, 12,219,392 sectors (matches 64099).",
        inner_radius_mm=23.987042157339335,
        outer_radius_mm=57.987960341783236,
        total_sectors=12219392,
        usable_sectors=12219392,
        invert_mapping=False,
    ),
    DiscPreset(
        id="bd-re-verbatim-43614",
        family="bd",
        name="Verbatim BD-RE 43614 (Calibrated)",
        description="Measured 23.987–57.989 mm, 12,219,392 sectors, cubic pitch. MID CMCMAG-CN2.",
        inner_radius_mm=23.987215945206195,
        outer_radius_mm=57.9887794672236,
        total_sectors=12219392,
        usable_sectors=12219392,
        pitch_linear=9.828857433309327e-06,
        pitch_quadratic=-2.23099595737756e-05,
        pitch_cubic=1.4515048946969683e-05,
        invert_mapping=False,
    ),
    DiscPreset(
        id="custom-bd",
        family="bd",
        name="Custom Blu-ray BD-R Geometry",
        description="Uses standard 25 GB base preset with custom sector count, angle, and cubic pitch.",
        inner_radius_mm=24.0,
        outer_radius_mm=58.0,
        total_sectors=12219392,
        usable_sectors=12219392,
        invert_mapping=False,
        is_custom=True,
    ),
]

PRESETS_BY_FAMILY: Dict[str, List[DiscPreset]] = {
    "cd": CD_PRESETS,
    "dvd": DVD_PRESETS,
    "bd": BD_PRESETS,
}


def get_presets(family: str) -> List[DiscPreset]:
    return PRESETS_BY_FAMILY[family]


def find_preset(family: str, preset_id: str) -> DiscPreset:
    for preset in PRESETS_BY_FAMILY[family]:
        if preset.id == preset_id:
            return preset
    return PRESETS_BY_FAMILY[family][0]
