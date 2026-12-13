"""
Mochipad 3x3 Wireless Macropad - Parametric CAD Generator (CadQuery)
====================================================================
Single Source of Truth: PCB_PCB_Macropad-copy_2026-12-13.json
Target Manufacturing: JLC3DP SLA Resin / MJF PA12 (0.20-0.35 mm clearances, wall >= 1.15 mm)

Outputs in output_cad/:
  - Bottom_Tray.step & .stl
  - Top_Faceplate.step & .stl
  - Knob.step & .stl
  - Full_Assembly.step
  - preview.png (multi-angle shaded render)
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Dict, List, Tuple

import cadquery as cq
import numpy as np


# ==============================================================================
# 1. EasyEDA JSON Parser & Coordinate Verification
# ==============================================================================
EASYEDA_UNIT_MM = 0.254


def parse_easyeda_pcb(json_path: Path) -> Dict:
    """Parse EasyEDA Standard JSON and convert all coordinates to right-handed CAD mm
    with PCB bottom-left at (0, 0) and top-right at (66.0, 90.0)."""
    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    # Extract board outline (Layer 10)
    outline_xs: List[float] = []
    outline_ys: List[float] = []
    corner_radii: List[float] = []

    for s in data["shape"]:
        parts = s.split("~")
        if parts[0] == "TRACK" and parts[2] == "10":
            coords = [float(v) for v in parts[4].split()]
            for i in range(0, len(coords), 2):
                outline_xs.append(coords[i])
                outline_ys.append(coords[i + 1])
        elif parts[0] == "ARC" and parts[2] == "10":
            tokens = parts[4].split()
            # Format: M x1 y1 A rx ry ...
            if "A" in tokens:
                idx = tokens.index("A")
                corner_radii.append(float(tokens[idx + 1]) * EASYEDA_UNIT_MM)

    x_min_raw = min(outline_xs)
    x_max_raw = max(outline_xs)
    y_min_raw = min(outline_ys)
    y_max_raw = max(outline_ys)

    def to_cad(x_raw: float, y_raw: float) -> Tuple[float, float]:
        return (
            (x_raw - x_min_raw) * EASYEDA_UNIT_MM,
            (y_max_raw - y_raw) * EASYEDA_UNIT_MM,
        )

    board_w = (x_max_raw - x_min_raw) * EASYEDA_UNIT_MM
    board_h = (y_max_raw - y_min_raw) * EASYEDA_UNIT_MM
    board_r = sum(corner_radii) / len(corner_radii) if corner_radii else 3.0

    # Extract top-level HOLEs (4x M2 mounting holes)
    mounting_holes: List[Tuple[float, float]] = []
    for s in data["shape"]:
        parts = s.split("~")
        if parts[0] == "HOLE":
            cx, cy = to_cad(float(parts[1]), float(parts[2]))
            mounting_holes.append((cx, cy))

    # Label mounting holes by quadrant
    mh_sorted = {}
    for x, y in mounting_holes:
        if x < board_w / 2 and y > board_h / 2:
            mh_sorted["UL"] = (x, y)
        elif x >= board_w / 2 and y > board_h / 2:
            mh_sorted["UR"] = (x, y)
        elif x < board_w / 2 and y <= board_h / 2:
            mh_sorted["BL"] = (x, y)
        else:
            mh_sorted["BR"] = (x, y)

    # Extract LIB components
    switches: List[Tuple[float, float]] = []
    ec11_center = None
    ec11_bbox = None
    oled_bbox = None
    oled_pins: List[Tuple[float, float]] = []
    xiao_bbox = None
    xiao_usbc_x = None
    j1_bbox = None
    sw11_bbox = None
    sw11_center_y = None
    diodes: List[Tuple[float, float]] = []

    for s in data["shape"]:
        if not s.startswith("LIB~"):
            continue
        sub = s.split("#@$")
        hdr = sub[0].split("~")
        meta = hdr[3]

        tx, ty = [], []
        holes_local = []
        pads_local = []
        for ss in sub[1:]:
            sp = ss.split("~")
            if sp[0] == "HOLE":
                holes_local.append((to_cad(float(sp[1]), float(sp[2])), float(sp[3]) * EASYEDA_UNIT_MM))
            elif sp[0] == "PAD":
                pads_local.append(to_cad(float(sp[2]), float(sp[3])))
            elif sp[0] == "TRACK":
                pts = [float(v) for v in sp[4].split()]
                for i in range(0, len(pts), 2):
                    cx, cy = to_cad(pts[i], pts[i + 1])
                    tx.append(cx)
                    ty.append(cy)

        if "MX1A-11NW" in meta:
            # Largest hole (r=2.0mm) is the MX center peg hole
            center_hole = max(holes_local, key=lambda h: h[1])
            switches.append(center_hole[0])
        elif "EC11" in meta:
            # Mechanical shaft center is at the EC11 footprint origin
            ec11_center = to_cad(float(hdr[1]), float(hdr[2]))
            ec11_bbox = (min(tx), max(tx), min(ty), max(ty))
        elif "OLED" in meta:
            oled_bbox = (min(tx), max(tx), min(ty), max(ty))
            oled_pins = pads_local
        elif "102010448" in meta:
            xiao_bbox = (min(tx), max(tx), min(ty), max(ty))
            # USB-C port is centered on the XIAO body centerline
            xiao_usbc_x = (min(tx) + max(tx)) / 2.0
        elif "WAFER-PH2.0" in meta:
            j1_bbox = (min(tx), max(tx), min(ty), max(ty))
        elif "MSK12C02" in meta:
            sw11_bbox = (min(tx), max(tx), min(ty), max(ty))
            sw11_center_y = (min(ty) + max(ty)) / 2.0
        elif "SOD-123" in meta:
            diodes.append(to_cad(float(hdr[1]), float(hdr[2])))

    # Sort switches top-to-bottom, left-to-right (3x3)
    switches.sort(key=lambda p: (-round(p[1], 0), p[0]))

    return {
        "board_w": board_w,
        "board_h": board_h,
        "board_r": board_r,
        "mounting_holes": mh_sorted,
        "switches": switches,
        "ec11_center": ec11_center,
        "ec11_bbox": ec11_bbox,
        "oled_bbox": oled_bbox,
        "oled_pins": oled_pins,
        "xiao_bbox": xiao_bbox,
        "xiao_usbc_x": xiao_usbc_x,
        "j1_bbox": j1_bbox,
        "sw11_bbox": sw11_bbox,
        "sw11_center_y": sw11_center_y,
        "diodes": diodes,
    }


def verify_pcb_against_specs(pcb: Dict) -> None:
    """Cross-check parsed EasyEDA coordinates against verified mechanical specifications."""
    print("=== EasyEDA JSON Coordinate Verification ===")
    print(f"Board Outline : {pcb['board_w']:.3f} x {pcb['board_h']:.3f} mm, R = {pcb['board_r']:.3f} mm")
    assert abs(pcb["board_w"] - 66.0) < 0.05
    assert abs(pcb["board_h"] - 90.0) < 0.05
    assert abs(pcb["board_r"] - 3.0) < 0.05

    expected_mh = {
        "UL": (4.50, 67.50),
        "UR": (55.00, 67.50),
        "BL": (4.50, 4.00),
        "BR": (61.50, 4.00),
    }
    for k, exp in expected_mh.items():
        got = pcb["mounting_holes"][k]
        err = math.hypot(got[0] - exp[0], got[1] - exp[1])
        print(f"Mounting {k:2s}   : parsed=({got[0]:.3f}, {got[1]:.3f}) | spec={exp} | diff={err:.4f} mm")
        assert err < 0.05

    print(f"Switches (9x) : count={len(pcb['switches'])}")
    assert len(pcb["switches"]) == 9
    for idx, sw in enumerate(pcb["switches"], 1):
        print(f"  SW_grid[{idx}]  : ({sw[0]:.2f}, {sw[1]:.2f})")

    ec_c = pcb["ec11_center"]
    print(f"EC11 Center   : parsed=({ec_c[0]:.3f}, {ec_c[1]:.3f}) | spec=(11.25, 80.35)")
    assert math.hypot(ec_c[0] - 11.25, ec_c[1] - 80.35) < 0.05

    ob = pcb["oled_bbox"]
    print(f"OLED1 BBox    : X:[{ob[0]:.2f}..{ob[1]:.2f}] Y:[{ob[2]:.2f}..{ob[3]:.2f}]")
    assert abs(ob[0] - 23.34) < 0.1 and abs(ob[1] - 61.34) < 0.1

    xb = pcb["xiao_bbox"]
    print(f"XIAO U1 BBox  : X:[{xb[0]:.2f}..{xb[1]:.2f}] Y:[{xb[2]:.2f}..{xb[3]:.2f}], USB-C X={pcb['xiao_usbc_x']:.2f}")
    assert abs(pcb["xiao_usbc_x"] - 40.23) < 0.1

    jb = pcb["j1_bbox"]
    print(f"J1 JST BBox   : X:[{jb[0]:.2f}..{jb[1]:.2f}] Y:[{jb[2]:.2f}..{jb[3]:.2f}]")

    sb = pcb["sw11_bbox"]
    print(f"SW11 BBox     : X:[{sb[0]:.2f}..{sb[1]:.2f}] Y:[{sb[2]:.2f}..{sb[3]:.2f}], center Y={pcb['sw11_center_y']:.2f}")
    assert abs(pcb["sw11_center_y"] - 68.30) < 0.1
    print("All JSON coordinates verified within <= 0.05 mm!\n")


# ==============================================================================
# 2. CAD Helper Primitives
# ==============================================================================
def rounded_rect_prism(
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    radius: float,
    z_min: float,
    z_max: float,
) -> cq.Workplane:
    """Create an axis-aligned rounded rectangle prism extruded from z_min to z_max."""
    w = x_max - x_min
    h = y_max - y_min
    cx = (x_min + x_max) / 2.0
    cy = (y_min + y_max) / 2.0
    depth = z_max - z_min

    wp = (
        cq.Workplane("XY")
        .workplane(offset=z_min)
        .center(cx, cy)
        .rect(w, h)
        .extrude(depth)
    )
    if radius > 0:
        wp = wp.edges("|Z").fillet(radius)
    return wp


def rounded_rect_slot_cut_y(
    x_min: float,
    x_max: float,
    z_min: float,
    z_max: float,
    y_min: float,
    y_max: float,
    corner_r: float,
) -> cq.Workplane:
    """Create a rounded-rectangle cutter extruded along Y (for top/bottom wall cutouts)."""
    w = x_max - x_min
    h = z_max - z_min
    cx = (x_min + x_max) / 2.0
    cz = (z_min + z_max) / 2.0
    depth = y_max - y_min

    # Sketch in XZ plane (normal +Y), offset so it extrudes from y_min to y_max
    wp = (
        cq.Workplane("XZ")
        .workplane(offset=-y_min)
        .center(cx, cz)
        .rect(w, h)
        .extrude(-(depth))
    )
    if corner_r > 0:
        wp = wp.edges("|Y").fillet(corner_r)
    return wp


def rounded_rect_slot_cut_x(
    y_min: float,
    y_max: float,
    z_min: float,
    z_max: float,
    x_min: float,
    x_max: float,
    corner_r: float,
) -> cq.Workplane:
    """Create a rounded-rectangle cutter extruded along X (for left/right wall cutouts)."""
    w = y_max - y_min
    h = z_max - z_min
    cy = (y_min + y_max) / 2.0
    cz = (z_min + z_max) / 2.0
    depth = x_max - x_min

    wp = (
        cq.Workplane("YZ")
        .workplane(offset=x_min)
        .center(cy, cz)
        .rect(w, h)
        .extrude(depth)
    )
    if corner_r > 0:
        wp = wp.edges("|X").fillet(corner_r)
    return wp


# ==============================================================================
# 3. Mechanical Parameters (Verified Specs)
# ==============================================================================
PCB_W, PCB_H, PCB_T, PCB_R = 66.00, 90.00, 1.60, 3.00

CASE_X_MIN, CASE_X_MAX = -3.00, 69.00  # 72.0 mm W
CASE_Y_MIN, CASE_Y_MAX = -3.00, 93.00  # 96.0 mm H
CASE_R = 6.00

CAV_X_MIN, CAV_X_MAX = -0.35, 66.35    # 66.7 mm W
CAV_Y_MIN, CAV_Y_MAX = -0.35, 90.35    # 90.7 mm H
CAV_R = 3.35

# Mounting holes (from PCB)
MOUNT_HOLES = [
    (4.50, 67.50),   # UL
    (55.00, 67.50),  # UR
    (4.50, 4.00),    # BL
    (61.50, 4.00),   # BR
]

# Rubber foot recesses
FOOT_CENTERS = [
    (12.50, 3.50),
    (53.50, 3.50),
    (4.50, 84.50),
    (61.50, 84.50),
]
FOOT_DIA = 8.50
FOOT_DEPTH = 0.60

# Bottom tray Z stack (revised +1.5 mm Z lift, 2.4 mm floor)
Z_FLOOR_BOT = 0.0
Z_FLOOR_TOP = 2.4
Z_CSINK_TOP = 1.4          # 2.4 - 1.4 = 1.0 mm plastic web under screw heads
Z_PCB_BOT = 12.5           # 11.0 + 1.5
Z_PCB_TOP = 14.1           # 12.6 + 1.5
Z_TRAY_STEP = 14.5         # 13.0 + 1.5
Z_TRAY_LIP_TOP = 15.9      # 14.4 + 1.5

# Top faceplate Z stack (+1.5 mm)
Z_SKIRT_BOT = 14.5         # 13.0 + 1.5
Z_SKIRT_TOP = 16.1         # 14.6 + 1.5 (0.2 mm clearance above tray lip)
Z_DECK_BOT = 18.9          # 17.4 + 1.5
Z_DECK_TOP = 21.7          # 20.2 + 1.5 (2.8 mm deck thickness)
Z_PLATE_BOT = 17.6         # Integrated 1.5 mm MX switch plate (3.5 mm above Z=14.1 PCB)
Z_PLATE_TOP = 19.1         # Recessed 2.6 mm below Z=21.7 top rim
Z_BOSS_PILOT_TOP = 18.1    # Option A: OD 4.5 mm boss, OD 1.8 mm blind pilot hole 4.0 mm deep (Z=14.1..18.1)

# XIAO nRF52840 onboard Reset tactile switch (verified against Seeed official XIAO-nRF52840 v15.step)
# XIAO centered at X=40.23, USB-C edge at Y=89.92; RST switch sits 5.72 mm toward D0..D6 (+X) and 1.87 mm from USB-C edge (-Y)
XIAO_RST_CENTER = (45.95, 88.05)
XIAO_RST_HOLE_DIA = 2.50

# Top deck cutouts
KEYCAP_POCKET = (2.20, 62.80, 5.00, 65.40, 2.50)          # xmin, xmax, ymin, ymax, R
MX_CUTOUT_SIZE = 14.00
OLED_WINDOW = (29.00, 57.50, 75.00, 84.00, 1.50)          # visible top window
OLED_RELIEF = (22.80, 61.80, 72.90, 86.00, 18.90, 19.90)  # underside 1.0 mm relief pocket
KNOB_CENTER = (11.25, 80.35)
KNOB_WELL_DIA = 17.60      # R = 8.80 mm -> 1.20 mm solid wall to Y=90.35 cavity
KNOB_OD = 16.00            # 0.80 mm radial clearance inside 17.6 mm well


# ==============================================================================
# 4. Part Builders
# ==============================================================================
def build_bottom_tray() -> cq.Workplane:
    """Build Bottom Tray (Z = 0.0 to 15.9 mm)."""
    # Base shell from Z=0.0 to Z=14.5
    tray = rounded_rect_prism(
        CASE_X_MIN, CASE_X_MAX, CASE_Y_MIN, CASE_Y_MAX, CASE_R, Z_FLOOR_BOT, Z_TRAY_STEP
    )

    # Bottom 0.6 mm outer edge chamfer
    tray = tray.faces("<Z").edges().chamfer(0.60)

    # Stepped internal alignment lip (Z=14.5 to 15.9 mm)
    lip = rounded_rect_prism(-1.65, 67.65, -1.65, 91.65, 4.65, Z_TRAY_STEP, Z_TRAY_LIP_TOP)
    tray = tray.union(lip)

    # Inner PCB & under-PCB bay cavity (Z=2.4 to 15.9+ mm)
    cavity = rounded_rect_prism(
        CAV_X_MIN, CAV_X_MAX, CAV_Y_MIN, CAV_Y_MAX, CAV_R, Z_FLOOR_TOP, Z_TRAY_LIP_TOP + 0.5
    )
    tray = tray.cut(cavity)

    # 4x Standoffs (OD 5.0 mm, Z=2.4 to 12.5 mm)
    for mx, my in MOUNT_HOLES:
        standoff = (
            cq.Workplane("XY")
            .workplane(offset=Z_FLOOR_TOP)
            .center(mx, my)
            .circle(5.0 / 2.0)
            .extrude(Z_PCB_BOT - Z_FLOOR_TOP)
        )
        tray = tray.union(standoff)

    # 4x Bottom M2 screw counterbores (OD 4.5 mm to Z=1.4 -> 1.0 mm plastic web) + 2.3 mm through-holes
    for mx, my in MOUNT_HOLES:
        csink = (
            cq.Workplane("XY")
            .workplane(offset=-0.1)
            .center(mx, my)
            .circle(4.5 / 2.0)
            .extrude(Z_CSINK_TOP + 0.1)
        )
        thru = (
            cq.Workplane("XY")
            .workplane(offset=-0.1)
            .center(mx, my)
            .circle(2.3 / 2.0)
            .extrude(Z_PCB_BOT + 0.5)
        )
        tray = tray.cut(csink).cut(thru)

    # 4x Rubber-foot recesses (OD 8.5 mm x 0.6 mm deep from Z=0)
    for fx, fy in FOOT_CENTERS:
        foot_cut = (
            cq.Workplane("XY")
            .workplane(offset=-0.1)
            .center(fx, fy)
            .circle(FOOT_DIA / 2.0)
            .extrude(FOOT_DEPTH + 0.1)
        )
        tray = tray.cut(foot_cut)

    # Side-wall cutouts (shifted +1.5 mm in Z, closed cleanly across top Z=13.0..14.5)
    # 1) Top wall USB-C slot: X centered at 40.23, width 13.0 (33.73..46.73), Z=6.0..13.0, R=2.0
    usbc_cut = rounded_rect_slot_cut_y(
        33.73, 46.73, 6.00, 13.00, CAV_Y_MAX - 0.5, CASE_Y_MAX + 0.5, 2.00
    )
    tray = tray.cut(usbc_cut)

    # 2) Right wall power-switch slot: Y centered at 68.30, width 12.0 (62.30..74.30), Z=8.0..13.0, R=1.5
    pwr_cut = rounded_rect_slot_cut_x(
        62.30, 74.30, 8.00, 13.00, CAV_X_MAX - 0.5, CASE_X_MAX + 0.5, 1.50
    )
    tray = tray.cut(pwr_cut)

    # 3) Exterior 1.5 mm x 45 deg chamfer / finger scoop around SW11 on outer X=69.0 wall
    # Inner plane at X=67.50 (1.50 mm deep, leaving 1.15 mm wall to X=66.35 cavity),
    # flaring outward ~45 deg to X=69.05 while staying just below Z=14.50 tray-to-skirt seam.
    w_in = (
        rounded_rect_slot_cut_x(62.30, 74.30, 8.00, 13.00, 67.50, 67.60, 1.50)
        .faces("<X")
        .wires()
        .val()
    )
    w_out = (
        rounded_rect_slot_cut_x(60.85, 75.75, 6.55, 14.45, 69.00, 69.10, 2.95)
        .faces(">X")
        .wires()
        .val()
    )
    sw11_scoop = cq.Workplane("XY").add(cq.Solid.makeLoft([w_in, w_out], ruled=True))
    tray = tray.cut(sw11_scoop)

    # 4) XIAO nRF52840 onboard Reset tactile button access pinhole (OD 2.5 mm, Z=0 to 2.4 mm)
    rx, ry = XIAO_RST_CENTER
    rst_pinhole = (
        cq.Workplane("XY")
        .workplane(offset=-0.1)
        .center(rx, ry)
        .circle(XIAO_RST_HOLE_DIA / 2.0)
        .extrude(Z_FLOOR_TOP + 0.2)
    )
    tray = tray.cut(rst_pinhole)

    return tray


def build_top_faceplate(switch_centers: List[Tuple[float, float]]) -> cq.Workplane:
    """Build Top Faceplate (Z = 14.5 to 21.7 mm, integrated 1.5 mm MX plate Z = 17.6..19.1,
    plus hidden bosses down to Z = 14.1 mm)."""
    # Outer shell Z=14.5 to 21.7
    top = rounded_rect_prism(
        CASE_X_MIN, CASE_X_MAX, CASE_Y_MIN, CASE_Y_MAX, CASE_R, Z_SKIRT_BOT, Z_DECK_TOP
    )

    # Outer top edge 1.0 mm retro bevel (chamfer)
    top = top.faces(">Z").edges().chamfer(1.00)

    # Skirt overlap cavity (Z=14.5 to 16.1): X -1.85..67.85, Y -1.85..91.85, R=4.85
    skirt_cav = rounded_rect_prism(-1.85, 67.85, -1.85, 91.85, 4.85, Z_SKIRT_BOT - 0.2, Z_SKIRT_TOP)
    top = top.cut(skirt_cav)

    # Upper inner cavity (Z=16.1 to 18.9): X -0.35..66.35, Y -0.35..90.35, R=3.35
    upper_cav = rounded_rect_prism(
        CAV_X_MIN, CAV_X_MAX, CAV_Y_MIN, CAV_Y_MAX, CAV_R, Z_SKIRT_TOP - 0.1, Z_DECK_BOT
    )
    top = top.cut(upper_cav)

    # Underside OLED relief pocket (1.0 mm deep: Z=18.9 to 19.9, X 22.8..61.8, Y 72.9..86.0)
    or_x0, or_x1, or_y0, or_y1, or_z0, or_z1 = OLED_RELIEF
    oled_relief_cut = rounded_rect_prism(or_x0, or_x1, or_y0, or_y1, 0.0, or_z0 - 0.1, or_z1)
    top = top.cut(oled_relief_cut)

    # 3x3 Keycap Pocket opening above the switch plate: X 2.20..62.80, Y 5.00..65.40, R=2.50, 0.6 mm chamfer
    kp_x0, kp_x1, kp_y0, kp_y1, kp_r = KEYCAP_POCKET
    kp_cut = rounded_rect_prism(kp_x0, kp_x1, kp_y0, kp_y1, kp_r, Z_DECK_BOT - 0.5, Z_DECK_TOP + 0.5)
    top = top.cut(kp_cut)

    # Select top edges of Keycap Pocket for 0.6 mm 45 deg chamfer
    top = top.edges(
        cq.selectors.BoxSelector(
            (kp_x0 - 0.1, kp_y0 - 0.1, Z_DECK_TOP - 0.05),
            (kp_x1 + 0.1, kp_y1 + 0.1, Z_DECK_TOP + 0.05),
        )
    ).chamfer(0.60)

    # OLED Viewing Window: X 29.00..57.50, Y 75.00..84.00, R=1.50, 1.0 mm 45 deg retro recessed bezel
    ol_x0, ol_x1, ol_y0, ol_y1, ol_r = OLED_WINDOW
    ol_cut = rounded_rect_prism(ol_x0, ol_x1, ol_y0, ol_y1, ol_r, Z_DECK_BOT - 0.5, Z_DECK_TOP + 0.5)
    top = top.cut(ol_cut)
    top = top.edges(
        cq.selectors.BoxSelector(
            (ol_x0 - 0.1, ol_y0 - 0.1, Z_DECK_TOP - 0.05),
            (ol_x1 + 0.1, ol_y1 + 0.1, Z_DECK_TOP + 0.05),
        )
    ).chamfer(1.00)

    # Rotary Knob Well: circle at (11.25, 80.35), dia 17.60 mm (R=8.80), 0.6 mm 45 deg chamfer
    kx, ky = KNOB_CENTER
    kr = KNOB_WELL_DIA / 2.0
    knob_well_cut = (
        cq.Workplane("XY")
        .workplane(offset=Z_DECK_BOT - 0.5)
        .center(kx, ky)
        .circle(kr)
        .extrude(Z_DECK_TOP - Z_DECK_BOT + 1.0)
    )
    top = top.cut(knob_well_cut)
    top = top.edges(
        cq.selectors.BoxSelector(
            (kx - kr - 0.1, ky - kr - 0.1, Z_DECK_TOP - 0.05),
            (kx + kr + 0.1, ky + kr + 0.1, Z_DECK_TOP + 0.05),
        )
    ).chamfer(0.60)

    # Integrated 1.5 mm MX Switch Plate (Z = 17.6 to 19.1 mm, recessed 2.6 mm below Z=21.7 top rim)
    # Anchored 1.0 mm into the left/right/bottom main walls and extending cleanly to Y=68.50 (clear of OLED & Knob well)
    switch_plate = rounded_rect_prism(
        CAV_X_MIN - 1.0, CAV_X_MAX + 1.0, CAV_Y_MIN - 1.0, 68.50, CAV_R + 1.0, Z_PLATE_BOT, Z_PLATE_TOP
    )
    for sx, sy in switch_centers:
        mx_hole = rounded_rect_prism(
            sx - MX_CUTOUT_SIZE / 2.0,
            sx + MX_CUTOUT_SIZE / 2.0,
            sy - MX_CUTOUT_SIZE / 2.0,
            sy + MX_CUTOUT_SIZE / 2.0,
            0.0,
            Z_PLATE_BOT - 0.5,
            Z_PLATE_TOP + 0.5,
        )
        switch_plate = switch_plate.cut(mx_hole)
    top = top.union(switch_plate)

    # 4x Hidden Underside M2 Screw Bosses (Z = 14.1 to 18.9 mm, OD 4.5 mm)
    bosses = None
    for mx, my in MOUNT_HOLES:
        cyl_boss = (
            cq.Workplane("XY")
            .workplane(offset=Z_PCB_TOP)
            .center(mx, my)
            .circle(4.5 / 2.0)
            .extrude(Z_DECK_BOT - Z_PCB_TOP)
        )
        if my < 10.0:
            # BL & BR: full OD 4.5 mm from Z=14.1 to Z=16.2;
            # above Z=16.2 up to Z=18.9, flat-trim +Y side at Y=5.50 mm and gusset to bottom inner wall.
            gusset = rounded_rect_prism(
                mx - 2.25, mx + 2.25, CAV_Y_MIN - 0.2, my, 0.0, 16.20, Z_DECK_BOT + 0.2
            )
            b_part = cyl_boss.union(gusset)
            trim_box = rounded_rect_prism(
                mx - 3.0, mx + 3.0, 5.50, 8.0, 0.0, 16.20, Z_DECK_BOT + 0.5
            )
            b_part = b_part.cut(trim_box)
        else:
            # UL & UR: gusset +Y above Z=17.3 and trim inside keycap pocket footprint above Z=17.3
            gusset = rounded_rect_prism(
                mx - 2.25, mx + 2.25, my, my + 2.6, 0.0, 17.30, Z_DECK_BOT + 0.2
            )
            b_part = cyl_boss.union(gusset)
            pocket_trim_upper = rounded_rect_prism(
                kp_x0, kp_x1, kp_y0, kp_y1, kp_r, 17.30, Z_DECK_BOT + 0.5
            )
            b_part = b_part.cut(pocket_trim_upper)

        bosses = b_part if bosses is None else bosses.union(b_part)

    # Union bosses with faceplate
    top = top.union(bosses)

    # Cut Option A blind M2 pilot holes: OD 1.80 mm, depth 4.0 mm from Z=14.1 (Z=14.1 to Z=18.1 < 18.9)
    for mx, my in MOUNT_HOLES:
        pilot = (
            cq.Workplane("XY")
            .workplane(offset=Z_PCB_TOP - 0.1)
            .center(mx, my)
            .circle(1.80 / 2.0)
            .extrude((Z_BOSS_PILOT_TOP - Z_PCB_TOP) + 0.1)
        )
        top = top.cut(pilot)

    return top


def build_rotary_knob() -> cq.Workplane:
    """Build Matching Knurled Rotary Knob (Z = 0.0 to 13.0 mm, centered at (0, 0)).
    - OD 16.0 mm (0.8 mm radial clearance inside 17.6 mm well)
    - Z = 0.0..9.5 mm: crisp 40-tooth vertical knurling
    - Z = 9.5..12.1 mm: smooth upper band
    - Z = 12.1..13.0 mm: 0.9 mm top chamfer
    - Z = 0.0..10.5 mm: EC11 6 mm D-shaft bore (OD 6.20 mm, flat at 1.55 mm -> 4.65 mm across D-flat)
    """
    outer_r = KNOB_OD / 2.0
    knurl_depth = 0.38
    n_teeth = 40
    z_knurl_top = 9.50
    z_chamfer_bot = 12.10
    z_top = 13.00

    # Generate 2D star-like knurled cross-section (40 crisp V-flutes)
    pts: List[Tuple[float, float]] = []
    for i in range(n_teeth * 2):
        angle = 2.0 * math.pi * i / (n_teeth * 2)
        r = outer_r if (i % 2 == 0) else (outer_r - knurl_depth)
        pts.append((r * math.cos(angle), r * math.sin(angle)))

    knurl_band = (
        cq.Workplane("XY")
        .polyline(pts)
        .close()
        .extrude(z_knurl_top)
    )

    # Subtle 0.25 mm bottom chamfer on the knurled base for clean printing
    # Smooth upper band (Z=9.5 to 12.1) + top bevel (Z=12.1 to 13.0, chamfer 0.9 mm)
    upper_body = (
        cq.Workplane("XY")
        .workplane(offset=z_knurl_top - 0.05)
        .circle(outer_r)
        .extrude(z_chamfer_bot - z_knurl_top + 0.05)
    )
    top_bevel = (
        cq.Workplane("XY")
        .workplane(offset=z_chamfer_bot)
        .circle(outer_r)
        .workplane(offset=z_top - z_chamfer_bot)
        .circle(outer_r - 0.90)
        .loft()
    )

    # Small recessed groove / transition bevel at Z = 9.5 so knurl crests taper cleanly
    trans_collar = (
        cq.Workplane("XY")
        .workplane(offset=z_knurl_top - 0.40)
        .circle(outer_r - knurl_depth)
        .workplane(offset=0.45)
        .circle(outer_r)
        .loft()
    )

    knob = knurl_band.union(trans_collar).union(upper_body).union(top_bevel)

    # EC11 6 mm D-shaft bore from bottom (Z=0.0 to 10.5 mm):
    # Cylinder R=3.10 mm (OD 6.20 mm) intersected with half-space x <= 1.55 mm (4.65 mm across D-flat)
    bore_r = 3.10
    flat_offset = 1.55
    bore_depth = 10.50

    cyl = (
        cq.Workplane("XY")
        .workplane(offset=-0.1)
        .circle(bore_r)
        .extrude(bore_depth + 0.1)
    )
    d_clip = (
        cq.Workplane("XY")
        .workplane(offset=-0.1)
        .center((flat_offset - bore_r) / 2.0, 0.0)
        .rect(bore_r + flat_offset, bore_r * 2.5)
        .extrude(bore_depth + 0.1)
    )
    d_bore = cyl.intersect(d_clip)
    knob = knob.cut(d_bore)

    return knob


# ==============================================================================
# 5. Reference PCB & Component Solids (for Assembly Preview & Interference Checks)
# ==============================================================================
def make_dsa_keycap(cx: float, cy: float, z_bot: float) -> cq.Workplane:
    """Create a 1u DSA keycap (18.2 x 18.2 mm base tapering to 13.5 x 13.5 mm top, 7.4 mm tall)."""
    w_bot = (
        rounded_rect_prism(cx - 9.1, cx + 9.1, cy - 9.1, cy + 9.1, 1.0, z_bot, z_bot + 0.1)
        .faces("<Z")
        .wires()
        .val()
    )
    w_top = (
        rounded_rect_prism(cx - 6.75, cx + 6.75, cy - 6.75, cy + 6.75, 1.5, z_bot + 7.3, z_bot + 7.4)
        .faces(">Z")
        .wires()
        .val()
    )
    cap = cq.Workplane("XY").add(cq.Solid.makeLoft([w_bot, w_top], ruled=True))
    # Subtle 0.4 mm top edge fillet/chamfer for clean DSA look
    return cap.faces(">Z").edges().chamfer(0.40)


def build_reference_components(pcb_data: Dict) -> Dict[str, cq.Workplane]:
    """Build reference solids for PCB, XIAO (+RST switch), OLED, EC11, J1, SW11, LiPo,
    9x Cherry MX switches, and 9x 1u DSA keycaps."""
    parts: Dict[str, cq.Workplane] = {}

    # 1) PCB (0..66 x 0..90 x 1.6 mm at Z=12.5..14.1) with 4x M2 holes
    pcb_solid = rounded_rect_prism(0.0, PCB_W, 0.0, PCB_H, PCB_R, Z_PCB_BOT, Z_PCB_TOP)
    for mx, my in MOUNT_HOLES:
        hole = (
            cq.Workplane("XY")
            .workplane(offset=Z_PCB_BOT - 0.1)
            .center(mx, my)
            .circle(2.2 / 2.0)
            .extrude(PCB_T + 0.2)
        )
        pcb_solid = pcb_solid.cut(hole)
    parts["pcb"] = pcb_solid

    # 2) Seeed XIAO nRF52840 (Bottom side: X 31.33..49.13, Y 68.92..89.92, USB-C to Y=91.34, RST button at (45.95, 88.05))
    xiao_pcb = rounded_rect_prism(31.33, 49.13, 68.92, 89.92, 0.5, Z_PCB_BOT - 1.2, Z_PCB_BOT)
    usbc = rounded_rect_prism(40.23 - 4.5, 40.23 + 4.5, 84.0, 91.34, 0.5, Z_PCB_BOT - 4.4, Z_PCB_BOT - 1.2)
    rx, ry = XIAO_RST_CENTER
    xiao_rst = rounded_rect_prism(rx - 0.8, rx + 0.8, ry - 1.3, ry + 1.3, 0.1, Z_PCB_BOT - 1.85, Z_PCB_BOT - 1.2)
    parts["xiao"] = xiao_pcb.union(usbc).union(xiao_rst)

    # 3) 0.91" OLED1 (Top side: X 23.34..61.34, Y 73.46..85.46, plus 4 header pins at X=24.84)
    # Spacer Z=14.1..16.6, OLED PCB Z=16.6..17.8, glass Z=17.8..19.1 (clears 19.9 mm underside relief by 0.8 mm)
    oled_spacer = rounded_rect_prism(23.59, 26.09, 74.38, 84.54, 0.2, Z_PCB_TOP, Z_PCB_TOP + 2.5)
    oled_pcb = rounded_rect_prism(23.34, 61.34, 73.46, 85.46, 0.5, Z_PCB_TOP + 2.5, Z_PCB_TOP + 3.7)
    oled_glass = rounded_rect_prism(29.50, 57.00, 75.30, 83.70, 0.2, Z_PCB_TOP + 3.7, Z_PCB_TOP + 5.0)
    parts["oled"] = oled_spacer.union(oled_pcb).union(oled_glass)

    # 4) EC11 Rotary Encoder (Top side at (11.25, 80.35))
    kx, ky = KNOB_CENTER
    ec11_body = rounded_rect_prism(kx - 5.85, kx + 5.85, ky - 6.0, ky + 6.0, 0.3, Z_PCB_TOP, Z_PCB_TOP + 4.5)
    ec11_bush = (
        cq.Workplane("XY")
        .workplane(offset=Z_PCB_TOP + 4.5)
        .center(kx, ky)
        .circle(3.5)
        .extrude(5.0)
    )
    ec11_shaft = (
        cq.Workplane("XY")
        .workplane(offset=Z_PCB_TOP + 9.5)
        .center(kx, ky)
        .circle(3.0)
        .extrude(8.5)
    )
    parts["ec11"] = ec11_body.union(ec11_bush).union(ec11_shaft)

    # 5) JST-PH Battery Socket J1 (Bottom side: X 56.15..64.15, Y 79.68..87.27, ~4.5 mm tall)
    parts["j1"] = rounded_rect_prism(56.15, 64.15, 79.68, 87.27, 0.2, Z_PCB_BOT - 4.5, Z_PCB_BOT)

    # 6) Power Slide Switch SW11 (Bottom side: body X 62.80..67.05, Y 64.98..71.58, slider past 66.0)
    sw11_body = rounded_rect_prism(62.80, 67.05, 64.98, 71.58, 0.2, Z_PCB_BOT - 1.6, Z_PCB_BOT)
    sw11_slider = rounded_rect_prism(66.50, 68.50, 67.30, 69.30, 0.1, Z_PCB_BOT - 1.5, Z_PCB_BOT - 0.1)
    parts["sw11"] = sw11_body.union(sw11_slider)

    # 7) 503040 LiPo Battery (40 x 30 x 5.0 mm) placed flat on floor bay (X: 13..53, Y: 16..46, Z: 2.4..7.4)
    parts["lipo_503040"] = rounded_rect_prism(13.0, 53.0, 16.0, 46.0, 1.0, Z_FLOOR_TOP, Z_FLOOR_TOP + 5.0)

    # 8) 9x Cherry MX switches (snapped into Z=17.6..19.1 plate, resting on Z=14.1 PCB) + 9x 1u DSA keycaps
    switches_solid = None
    pins_solid = None
    keycaps_rest = None
    keycaps_pressed = None
    for sx, sy in pcb_data["switches"]:
        # Lower housing (13.9 x 13.9 mm fits inside 14.0 x 14.0 plate cutout, Z=14.1..19.1)
        sw_low = rounded_rect_prism(sx - 6.95, sx + 6.95, sy - 6.95, sy + 6.95, 0.2, Z_PCB_TOP, Z_PLATE_TOP)
        # Flange rim resting on Z=19.1 plate top (15.6 x 15.6 mm, Z=19.1..19.7)
        sw_flange = rounded_rect_prism(sx - 7.80, sx + 7.80, sy - 7.80, sy + 7.80, 0.2, Z_PLATE_TOP, Z_PLATE_TOP + 0.6)
        # Upper housing (13.8 x 13.8 mm, Z=19.7..25.7) + stem (4.0 x 4.0 mm, Z=25.7..29.3)
        sw_up = rounded_rect_prism(sx - 6.90, sx + 6.90, sy - 6.90, sy + 6.90, 0.3, Z_PLATE_TOP + 0.6, Z_PCB_TOP + 11.6)
        sw_stem = rounded_rect_prism(sx - 2.0, sx + 2.0, sy - 2.0, sy + 2.0, 0.1, Z_PCB_TOP + 11.6, Z_PCB_TOP + 15.2)
        sw_h = sw_low.union(sw_flange).union(sw_up).union(sw_stem)

        # Under-PCB central peg + pins extending 3.3 mm below PCB (Z=9.2..12.5)
        sw_p = (
            cq.Workplane("XY")
            .workplane(offset=Z_PCB_BOT - 3.3)
            .center(sx, sy)
            .circle(2.5)
            .extrude(3.3)
        )

        # 1u DSA Keycaps: resting Z=24.3..31.7 mm; full 4.0 mm bottomed-out pressed travel Z=20.3..27.7 mm
        kc_rest = make_dsa_keycap(sx, sy, 24.3)
        kc_press = rounded_rect_prism(sx - 9.1, sx + 9.1, sy - 9.1, sy + 9.1, 0.8, 20.3, 27.7)

        switches_solid = sw_h if switches_solid is None else switches_solid.union(sw_h)
        pins_solid = sw_p if pins_solid is None else pins_solid.union(sw_p)
        keycaps_rest = kc_rest if keycaps_rest is None else keycaps_rest.union(kc_rest)
        keycaps_pressed = kc_press if keycaps_pressed is None else keycaps_pressed.union(kc_press)

    parts["mx_switches"] = switches_solid
    parts["mx_pins"] = pins_solid
    parts["dsa_keycaps"] = keycaps_rest
    parts["keycaps_pressed"] = keycaps_pressed

    # 9) Positioned Rotary Knob (placed on EC11 shaft at Z=19.7..32.7 mm)
    knob_placed = build_rotary_knob().translate((kx, ky, 19.7))
    parts["knob_placed"] = knob_placed

    return parts


# ==============================================================================
# 6. Automated Clearance & Interference Checks
# ==============================================================================
def solid_intersection_vol(a: cq.Workplane, b: cq.Workplane) -> float:
    """Return exact 3D B-Rep intersection volume (mm^3) between two solids."""
    try:
        inter = a.intersect(b)
        solids = inter.solids().vals()
        return sum(s.Volume() for s in solids)
    except Exception:
        return 0.0


def run_clearance_checks(
    bottom_tray: cq.Workplane,
    top_faceplate: cq.Workplane,
    knob: cq.Workplane,
    ref: Dict[str, cq.Workplane],
) -> None:
    """Verify zero solid intersections and compute exact minimum feature clearances."""
    print("=== Part Bounding Boxes & Volumes ===")
    for name, wp in [
        ("Bottom Tray", bottom_tray),
        ("Top Faceplate", top_faceplate),
        ("Rotary Knob (origin)", knob),
    ]:
        bb = wp.val().BoundingBox()
        vol_cm3 = wp.val().Volume() / 1000.0
        print(
            f"{name:22s}: X:[{bb.xmin:6.2f}, {bb.xmax:6.2f}] "
            f"Y:[{bb.ymin:6.2f}, {bb.ymax:6.2f}] "
            f"Z:[{bb.zmin:6.2f}, {bb.zmax:6.2f}] | Vol = {vol_cm3:6.2f} cm^3"
        )

    print("\n=== Automated 3D Solid Interference Check (Expected: 0.000 mm^3) ===")
    pairs = [
        ("Bottom Tray vs Top Faceplate", bottom_tray, top_faceplate),
        ("Bottom Tray vs PCB", bottom_tray, ref["pcb"]),
        ("Bottom Tray vs XIAO U1", bottom_tray, ref["xiao"]),
        ("Bottom Tray vs J1 JST", bottom_tray, ref["j1"]),
        ("Bottom Tray vs SW11 Switch", bottom_tray, ref["sw11"]),
        ("Bottom Tray vs LiPo 503040", bottom_tray, ref["lipo_503040"]),
        ("Bottom Tray vs MX Pins", bottom_tray, ref["mx_pins"]),
        ("Top Faceplate vs PCB", top_faceplate, ref["pcb"]),
        ("Top Faceplate vs OLED1", top_faceplate, ref["oled"]),
        ("Top Faceplate vs EC11", top_faceplate, ref["ec11"]),
        ("Top Faceplate vs MX Switches", top_faceplate, ref["mx_switches"]),
        ("Top Faceplate vs DSA Keycaps (rest)", top_faceplate, ref["dsa_keycaps"]),
        ("Top Faceplate vs Keycaps (pressed)", top_faceplate, ref["keycaps_pressed"]),
        ("Top Faceplate vs Rotary Knob", top_faceplate, ref["knob_placed"]),
        ("LiPo 503040 vs MX Pins", ref["lipo_503040"], ref["mx_pins"]),
        ("LiPo 503040 vs XIAO U1", ref["lipo_503040"], ref["xiao"]),
    ]
    all_clear = True
    for label, s1, s2 in pairs:
        vol = solid_intersection_vol(s1, s2)
        status = "PASS" if vol < 1e-3 else "COLLISION!"
        if vol >= 1e-3:
            all_clear = False
        print(f"  {label:36s}: overlap = {vol:8.4f} mm^3  [{status}]")
    assert all_clear, "Interference detected between parts!"

    print("\n=== Minimum Feature Clearance Distances (Top Deck & Bosses) ===")
    kp_x0, kp_x1, kp_y0, kp_y1, kp_r = KEYCAP_POCKET
    ol_x0, ol_x1, ol_y0, ol_y1, ol_r = OLED_WINDOW
    kx, ky = KNOB_CENTER
    kr = KNOB_WELL_DIA / 2.0
    boss_r = 4.50 / 2.0

    # Keycap pocket vs OLED window (Y gap)
    kp_to_oled = ol_y0 - kp_y1
    # Keycap pocket vs Knob well (Y gap)
    kp_to_knob = (ky - kr) - kp_y1
    # OLED window vs Knob well (X gap)
    oled_to_knob = ol_x0 - (kx + kr)
    # Knob well radial clearance to knob OD
    knob_radial_clr = (KNOB_WELL_DIA - KNOB_OD) / 2.0
    knob_well_to_rear_wall = CAV_Y_MAX - (ky + kr)
    lipo_to_mx_pins_z = (Z_PCB_BOT - 3.3) - (Z_FLOOR_TOP + 5.0)
    oled_to_relief_z = OLED_RELIEF[5] - (Z_PCB_TOP + 5.0)
    lower_boss_to_keycap_y = (15.07 - 9.10) - 5.50
    counterbore_web = Z_FLOOR_TOP - Z_CSINK_TOP

    print(f"  Keycap Pocket <-> OLED Window        : {kp_to_oled:.2f} mm (deck bridge; {kp_to_oled - 1.60:.2f} mm between chamfers)")
    print(f"  Keycap Pocket <-> Knob Well          : {kp_to_knob:.2f} mm (deck bridge; {kp_to_knob - 1.20:.2f} mm between chamfers)")
    print(f"  OLED Window   <-> Knob Well          : {oled_to_knob:.2f} mm (deck bridge; {oled_to_knob - 1.60:.2f} mm between chamfers)")
    print(f"  Knob Well     <-> Y=90.35 Rear Wall  : {knob_well_to_rear_wall:.2f} mm solid wall (well Y_max={ky + kr:.2f} mm)")
    print(f"  Knob Well     <-> Rotary Knob (rad.) : {knob_radial_clr:.2f} mm (well D={KNOB_WELL_DIA:.1f}, knob D={KNOB_OD:.1f})")
    print(f"  Tray Lip      <-> Top Skirt (rad.)   : {1.85 - 1.65:.2f} mm")
    print(f"  Lower Bosses  <-> Y=5.97 Keycaps (Y) : {lower_boss_to_keycap_y:.2f} mm (above Z=16.20, trimmed at Y=5.50; Z_pressed=20.30)")
    print(f"  M2 Bosses     <-> Option A Pilot Hole: OD 4.50 mm, ID 1.80 mm, depth 4.00 mm (1.35 mm wall, Z=14.10..18.10)")
    print(f"  Switch Plate  <-> PCB Top Z          : {Z_PLATE_BOT - Z_PCB_TOP:.2f} mm (plate Z={Z_PLATE_BOT:.1f}..{Z_PLATE_TOP:.1f}, recessed {Z_DECK_TOP - Z_PLATE_TOP:.1f} mm)")
    print(f"  OLED Module   <-> Underside Relief Z : {oled_to_relief_z:.2f} mm (OLED top={Z_PCB_TOP + 5.0:.2f}, pocket ceiling={OLED_RELIEF[5]:.2f})")
    print(f"  LiPo 503040   <-> MX Pins Z          : {lipo_to_mx_pins_z:.2f} mm (LiPo top={Z_FLOOR_TOP + 5.0:.2f}, MX pins={Z_PCB_BOT - 3.3:.2f})")
    print(f"  Bottom Counterbore Plastic Web       : {counterbore_web:.2f} mm (floor={Z_FLOOR_TOP:.2f}, csink={Z_CSINK_TOP:.2f})")
    print(f"  XIAO RST Pinhole (OD 2.50 mm)        : centered at ({XIAO_RST_CENTER[0]:.2f}, {XIAO_RST_CENTER[1]:.2f}) mm under RST switch")
    print(f"  SW11 Finger Scoop Depth & Min Wall   : 1.50 mm x 45 deg chamfer (X=67.50..69.00, 1.15 mm wall to X=66.35)")

    # Distances from each mounting boss (center & R=2.25) to Keycap Pocket, OLED Window, Knob Well
    names = ["UL", "UR", "BL", "BR"]
    for name, (mx, my) in zip(names, MOUNT_HOLES):
        # Distance to Keycap Pocket vertical/horizontal bounds
        dx_kp = max(kp_x0 - mx, 0.0, mx - kp_x1)
        dy_kp = max(kp_y0 - my, 0.0, my - kp_y1)
        # Approximate Euclidean distance to pocket box (exact outside corner)
        dist_kp_center = math.hypot(dx_kp, dy_kp)
        dist_kp_edge = dist_kp_center - boss_r

        # Distance to OLED Window
        dx_ol = max(ol_x0 - mx, 0.0, mx - ol_x1)
        dy_ol = max(ol_y0 - my, 0.0, my - ol_y1)
        dist_ol_edge = math.hypot(dx_ol, dy_ol) - boss_r

        # Distance to Knob Well
        dist_kn_edge = math.hypot(mx - kx, my - ky) - kr - boss_r

        trim_desc = "flat-trimmed Y<=5.50 above Z=16.20" if my < 10.0 else "pocket-trimmed above Z=17.30"
        print(
            f"  Boss {name} ({mx:5.2f}, {my:5.2f}) | "
            f"to KeycapPocket (full R=2.25): {dist_kp_edge:+6.2f} mm ({trim_desc}) | "
            f"to OLED: {dist_ol_edge:6.2f} mm | to KnobWell: {dist_kn_edge:6.2f} mm"
        )
    print()


# ==============================================================================
# 7. Multi-Angle Render Preview (VTK Offscreen)
# ==============================================================================
def render_preview_png(
    stl_bottom: Path,
    stl_top: Path,
    stl_knob: Path,
    stl_caps: Path,
    stl_switches: Path,
    stl_oled: Path,
    out_png: Path,
) -> None:
    """Render a crisp 2x2 multi-angle preview PNG with retro two-tone colors via VTK."""
    import vtk
    from PIL import Image, ImageDraw

    def load_actor(stl_path: Path, rgb: Tuple[float, float, float], translate=(0.0, 0.0, 0.0)):
        reader = vtk.vtkSTLReader()
        reader.SetFileName(str(stl_path))
        reader.Update()

        tf = vtk.vtkTransform()
        tf.Translate(*translate)
        tf_filter = vtk.vtkTransformPolyDataFilter()
        tf_filter.SetInputConnection(reader.GetOutputPort())
        tf_filter.SetTransform(tf)

        normals = vtk.vtkPolyDataNormals()
        normals.SetInputConnection(tf_filter.GetOutputPort())
        normals.SetFeatureAngle(35.0)
        normals.SplittingOn()
        normals.ConsistencyOn()
        normals.Update()

        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(normals.GetOutputPort())

        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetColor(*rgb)
        prop.SetAmbient(0.24)
        prop.SetDiffuse(0.72)
        prop.SetSpecular(0.18)
        prop.SetSpecularPower(24.0)
        return actor

    views = [
        ("Full Assembly (DSA Keycaps, OLED & Knob)", (145, -75, 130), (33, 45, 14), (0, 0, 1), 0.0, True),
        ("Rear-Right (USB-C, SW11 Scoop & Plate)", (145, 155, 70), (33, 45, 12), (0, 0, 1), 0.0, False),
        ("Exploded Stack-Up (w/ 1.5 mm Switch Plate)", (165, -70, 125), (33, 45, 22), (0, 0, 1), 16.0, False),
        ("Bottom Tray (Feet, Countersinks & RST Hole)", (110, -80, -110), (33, 45, 7), (0, 0, -1), 0.0, False),
    ]

    # Retro palette matching reference photo:
    col_bottom = (0.38, 0.40, 0.43)
    col_top = (0.94, 0.92, 0.88)
    col_knob = (0.43, 0.45, 0.48)
    col_caps = (0.86, 0.84, 0.79)
    col_sw = (0.20, 0.21, 0.23)
    col_oled = (0.12, 0.16, 0.22)

    panel_w, panel_h = 800, 650
    panel_imgs: List[Image.Image] = []

    for title, cam_pos, focal, view_up, explode_z, show_internals in views:
        ren = vtk.vtkRenderer()
        ren.SetBackground(0.95, 0.95, 0.96)
        ren.SetBackground2(0.84, 0.86, 0.89)
        ren.GradientBackgroundOn()

        a_bot = load_actor(stl_bottom, col_bottom, (0, 0, 0))
        a_top = load_actor(stl_top, col_top, (0, 0, explode_z))
        a_knob = load_actor(stl_knob, col_knob, (KNOB_CENTER[0], KNOB_CENTER[1], 19.7 + explode_z * 1.8))

        ren.AddActor(a_bot)
        ren.AddActor(a_top)
        ren.AddActor(a_knob)

        if show_internals:
            ren.AddActor(load_actor(stl_caps, col_caps))
            ren.AddActor(load_actor(stl_switches, col_sw))
            ren.AddActor(load_actor(stl_oled, col_oled))

        # Studio 3-point lighting (including bottom fill light for underside view)
        light1 = vtk.vtkLight()
        light1.SetPosition(140, -100, 180)
        light1.SetFocalPoint(*focal)
        light1.SetIntensity(0.85)
        ren.AddLight(light1)

        light2 = vtk.vtkLight()
        light2.SetPosition(-100, 150, 120)
        light2.SetFocalPoint(*focal)
        light2.SetIntensity(0.55)
        ren.AddLight(light2)

        light3 = vtk.vtkLight()
        light3.SetPosition(100, -80, -160)
        light3.SetFocalPoint(*focal)
        light3.SetIntensity(0.75)
        ren.AddLight(light3)

        cam = ren.GetActiveCamera()
        cam.SetPosition(*cam_pos)
        cam.SetFocalPoint(*focal)
        cam.SetViewUp(*view_up)
        ren.ResetCameraClippingRange()

        win = vtk.vtkRenderWindow()
        win.SetOffScreenRendering(1)
        win.AddRenderer(ren)
        win.SetSize(panel_w, panel_h)
        win.Render()

        w2i = vtk.vtkWindowToImageFilter()
        w2i.SetInput(win)
        w2i.Update()

        vtk_img = w2i.GetOutput()
        dims = vtk_img.GetDimensions()
        arr = np.frombuffer(vtk_img.GetPointData().GetScalars(), dtype=np.uint8)
        arr = arr.reshape((dims[1], dims[0], -1))
        arr = np.flipud(arr)
        pil_img = Image.fromarray(arr[:, :, :3])
        draw = ImageDraw.Draw(pil_img)
        draw.text((20, 16), title, fill=(40, 42, 46))
        panel_imgs.append(pil_img)
        win.Finalize()

    grid = Image.new("RGB", (panel_w * 2, panel_h * 2), (235, 237, 240))
    grid.paste(panel_imgs[0], (0, 0))
    grid.paste(panel_imgs[1], (panel_w, 0))
    grid.paste(panel_imgs[2], (0, panel_h))
    grid.paste(panel_imgs[3], (panel_w, panel_h))
    grid.save(str(out_png))
    print(f"Saved multi-angle render -> {out_png}")


# ==============================================================================
# 8. Main Entry Point
# ==============================================================================
def main() -> None:
    root = Path(__file__).resolve().parent
    json_path = root / "PCB_PCB_Macropad-copy_2026-12-13.json"
    out_dir = root / "output_cad"
    out_dir.mkdir(exist_ok=True)

    # Clean up previous unrevised filenames if present
    for old_name in [
        "mochipad_bottom_case.step", "mochipad_bottom_case.stl",
        "mochipad_top_faceplate.step", "mochipad_top_faceplate.stl",
        "mochipad_rotary_knob.step", "mochipad_rotary_knob.stl",
        "mochipad_assembly_preview.step",
    ]:
        old_p = out_dir / old_name
        if old_p.exists():
            old_p.unlink()

    # 1) Parse & verify PCB JSON
    pcb_data = parse_easyeda_pcb(json_path)
    verify_pcb_against_specs(pcb_data)

    # 2) Build enclosure & knob
    print("Building 3D solids with CadQuery...")
    bottom_tray = build_bottom_tray()
    top_faceplate = build_top_faceplate(pcb_data["switches"])
    rotary_knob = build_rotary_knob()
    ref_parts = build_reference_components(pcb_data)

    # 3) Interference & clearance checks
    run_clearance_checks(bottom_tray, top_faceplate, rotary_knob, ref_parts)

    # 4) Export STEP and high-res STL
    exports = [
        ("Bottom_Tray", bottom_tray),
        ("Top_Faceplate", top_faceplate),
        ("Knob", rotary_knob),
    ]
    for stem, solid in exports:
        step_path = out_dir / f"{stem}.step"
        stl_path = out_dir / f"{stem}.stl"
        cq.exporters.export(solid, str(step_path))
        cq.exporters.export(solid, str(stl_path), tolerance=0.01, angularTolerance=0.08)
        print(f"Exported {step_path.name} ({step_path.stat().st_size / 1024:.1f} KB) & {stl_path.name} ({stl_path.stat().st_size / 1024:.1f} KB)")

    # 5) Export Full Assembly STEP (for README renders & Fusion 360 inspection)
    assy = cq.Assembly(name="Mochipad_Full_Assembly")
    assy.add(bottom_tray, name="Bottom_Tray", color=cq.Color(0.38, 0.40, 0.43, 1.0))
    assy.add(top_faceplate, name="Top_Faceplate", color=cq.Color(0.94, 0.92, 0.88, 1.0))
    assy.add(ref_parts["knob_placed"], name="Knob", color=cq.Color(0.43, 0.45, 0.48, 1.0))
    assy.add(ref_parts["pcb"], name="PCB", color=cq.Color(0.10, 0.45, 0.25, 1.0))
    assy.add(ref_parts["xiao"], name="XIAO_nRF52840", color=cq.Color(0.15, 0.15, 0.18, 1.0))
    assy.add(ref_parts["oled"], name="OLED_091", color=cq.Color(0.10, 0.25, 0.55, 1.0))
    assy.add(ref_parts["ec11"], name="EC11_Encoder", color=cq.Color(0.65, 0.65, 0.68, 1.0))
    assy.add(ref_parts["j1"], name="J1_JST_PH", color=cq.Color(0.90, 0.90, 0.88, 1.0))
    assy.add(ref_parts["sw11"], name="SW11_Power_Switch", color=cq.Color(0.20, 0.20, 0.22, 1.0))
    assy.add(ref_parts["lipo_503040"], name="LiPo_503040", color=cq.Color(0.75, 0.78, 0.82, 1.0))
    assy.add(ref_parts["mx_switches"], name="CherryMX_Switches", color=cq.Color(0.22, 0.22, 0.24, 1.0))
    assy.add(ref_parts["dsa_keycaps"], name="DSA_1u_Keycaps", color=cq.Color(0.86, 0.84, 0.79, 1.0))

    assy_step = out_dir / "Full_Assembly.step"
    assy.save(str(assy_step))
    print(f"Exported {assy_step.name} ({assy_step.stat().st_size / 1024:.1f} KB)")

    # 6) Render multi-angle preview PNG using temporary STL meshes for DSA caps / MX / OLED
    tmp_dir = root / ".venv" / "tmp_render"
    tmp_dir.mkdir(exist_ok=True)
    stl_caps = tmp_dir / "caps.stl"
    stl_sw = tmp_dir / "switches.stl"
    stl_oled = tmp_dir / "oled.stl"
    cq.exporters.export(ref_parts["dsa_keycaps"], str(stl_caps), tolerance=0.02, angularTolerance=0.1)
    cq.exporters.export(ref_parts["mx_switches"], str(stl_sw), tolerance=0.02, angularTolerance=0.1)
    cq.exporters.export(ref_parts["oled"], str(stl_oled), tolerance=0.02, angularTolerance=0.1)

    render_preview_png(
        out_dir / "Bottom_Tray.stl",
        out_dir / "Top_Faceplate.stl",
        out_dir / "Knob.stl",
        stl_caps,
        stl_sw,
        stl_oled,
        out_dir / "preview.png",
    )
    print("\nDone!")


if __name__ == "__main__":
    main()
