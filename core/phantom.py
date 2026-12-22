"""Procedural 3D oral CBCT segmentation phantom generator (100% Apache-2.0)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import SimpleITK as sitk

from .labels import FDI_LABEL_MAP


def _write_sitk_safe(img: sitk.Image, path: Path) -> None:
    import shutil
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    if str(path).isascii():
        sitk.WriteImage(img, str(path))
        return
    with tempfile.TemporaryDirectory(prefix="oral_w_") as td:
        tmp = Path(td) / path.name
        sitk.WriteImage(img, str(tmp))
        shutil.copy2(tmp, path)


def _draw_ellipsoid(
    vol: np.ndarray,
    center_mm: tuple[float, float, float],
    radii_mm: tuple[float, float, float],
    spacing_mm: float,
    label_id: int,
    overwrite: bool = True,
) -> None:
    """Rasterize a 3D ellipsoid in LPS physical mm coordinates into a (Z, Y, X) volume."""
    cx, cy, cz = center_mm
    rx, ry, rz = radii_mm
    nz, ny, nx = vol.shape

    x0 = max(0, int(math.floor((cx - rx) / spacing_mm)))
    x1 = min(nx, int(math.ceil((cx + rx) / spacing_mm)) + 1)
    y0 = max(0, int(math.floor((cy - ry) / spacing_mm)))
    y1 = min(ny, int(math.ceil((cy + ry) / spacing_mm)) + 1)
    z0 = max(0, int(math.floor((cz - rz) / spacing_mm)))
    z1 = min(nz, int(math.ceil((cz + rz) / spacing_mm)) + 1)
    if x0 >= x1 or y0 >= y1 or z0 >= z1:
        return

    zz = (np.arange(z0, z1, dtype=np.float32) * spacing_mm - cz) / rz
    yy = (np.arange(y0, y1, dtype=np.float32) * spacing_mm - cy) / ry
    xx = (np.arange(x0, x1, dtype=np.float32) * spacing_mm - cx) / rx
    mask = (zz[:, None, None] ** 2 + yy[None, :, None] ** 2 + xx[None, None, :] ** 2) <= 1.0

    sub = vol[z0:z1, y0:y1, x0:x1]
    if overwrite:
        sub[mask] = label_id
    else:
        sub[mask & (sub == 0)] = label_id


def _arch_point(side: int, pos: int, is_upper: bool) -> tuple[float, float, float]:
    """Compute realistic U-shaped dental arch physical coordinates (mm) in LPS space.

    side: +1 for Left (FDI 2x/3x, +X in LPS), -1 for Right (FDI 1x/4x, -X in LPS).
    pos: 1 (Central Incisor) .. 8 (Wisdom Tooth).
    """
    # Center of volume around (50, 50, 45) mm; anterior is smaller Y (-Y), posterior is +Y
    theta = (pos - 0.5) * 0.215  # radians along U-arch (~8.5mm adjacent spacing, ~16.8mm skipped-molar gap)
    rx_arch = 34.5 if is_upper else 33.0
    ry_arch = 39.5 if is_upper else 37.5
    x = 50.0 + side * rx_arch * math.sin(theta)
    y = 62.0 - ry_arch * math.cos(theta)
    z = 52.0 if is_upper else 34.0
    return (x, y, z)


def generate_dental_phantom(
    output_dir: Path,
    scenario: str = "gap_shift_error",
    case_name: str = "Phantom_OralCBCT_001",
    spacing_mm: float = 0.8,
) -> dict[str, Any]:
    """Generate a lightweight, anatomically grounded 3D oral CBCT mask (.nii.gz).

    Scenarios:
      - 'gap_shift_error': Tooth 36 is present in normal position but mislabeled as 37
        (and 37 as 38) along with their pulps -> tests FDI auto-correction + Dice jump.
      - 'edentulous_drift': Tooth 36 is genuinely missing (~18 mm physical gap between 35 & 37),
        preserving 37/38 for clinical doctor review.
      - 'normal': Clean 28-tooth adult dentition with jawbones and bilateral alveolar canals.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    # Volume 100 x 100 x 86 mm -> ~125 x 125 x 108 voxels at 0.8 mm spacing (fast & crisp)
    nx = int(round(100.0 / spacing_mm))
    ny = int(round(100.0 / spacing_mm))
    nz = int(round(86.0 / spacing_mm))

    gt_vol = np.zeros((nz, ny, nx), dtype=np.uint16)

    # 1. U-shaped Lower Jawbone (1) and Upper Jawbone (2)
    for step in range(45):
        t = -1.45 + 2.90 * (step / 44.0)
        lx = 50.0 + 28.5 * math.sin(t)
        ly = 58.0 - 32.5 * math.cos(t)
        _draw_ellipsoid(gt_vol, (lx, ly, 23.0), (5.8, 5.8, 8.5), spacing_mm, 1, overwrite=True)

        ux = 50.0 + 30.0 * math.sin(t)
        uy = 58.0 - 34.5 * math.cos(t)
        _draw_ellipsoid(gt_vol, (ux, uy, 63.0), (5.5, 5.5, 7.2), spacing_mm, 2, overwrite=True)

    # 2. Bilateral Inferior Alveolar Canals (3 = Left, 4 = Right) running inside mandible
    for side, cid in ((+1, 3), (-1, 4)):
        for step in range(28):
            t = 0.52 + 0.92 * (step / 27.0)
            cx = 50.0 + side * 28.2 * math.sin(t)
            cy = 58.0 - 32.2 * math.cos(t)
            cz = 20.5 + 3.2 * (step / 27.0)
            _draw_ellipsoid(gt_vol, (cx, cy, cz), (1.7, 1.7, 1.7), spacing_mm, cid, overwrite=True)

    # 3. Adult dentition (positions 1..7 in all 4 quadrants = 28 teeth + pulps)
    quadrants = (
        (10, -1, True),   # UR 11..17
        (20, +1, True),   # UL 21..27
        (30, +1, False),  # LL 31..37
        (40, -1, False),  # LR 41..47
    )
    tooth_centers: dict[int, tuple[float, float, float]] = {}

    for base, side, is_upper in quadrants:
        for pos in range(1, 8):
            tid = base + pos
            if scenario == "edentulous_drift" and tid == 36:
                continue  # Genuine missing lower-left first molar
            cx, cy, cz = _arch_point(side, pos, is_upper)
            tooth_centers[tid] = (cx, cy, cz)
            r_xy = 3.8 if pos >= 6 else (3.1 if pos >= 4 else 2.6)
            r_z = 6.2 if is_upper else 6.0
            _draw_ellipsoid(gt_vol, (cx, cy, cz), (r_xy, r_xy, r_z), spacing_mm, tid, overwrite=True)
            # Internal pulp chamber (tid + 100)
            _draw_ellipsoid(
                gt_vol,
                (cx, cy, cz + (0.6 if is_upper else -0.6)),
                (r_xy * 0.42, r_xy * 0.42, r_z * 0.55),
                spacing_mm,
                tid + 100,
                overwrite=True,
            )

    if scenario == "edentulous_drift":
        # Add wisdom tooth 38 behind 37 so 35 -> 37 -> 38 mirrors real clinical drift
        cx, cy, cz = _arch_point(+1, 8, False)
        tooth_centers[38] = (cx, cy, cz)
        _draw_ellipsoid(gt_vol, (cx, cy, cz), (3.8, 3.8, 5.8), spacing_mm, 38, overwrite=True)
        _draw_ellipsoid(gt_vol, (cx, cy, cz - 0.5), (1.5, 1.5, 3.2), spacing_mm, 138, overwrite=True)

    # Build predicted volume (inject realistic FDI labeling error for gap_shift_error)
    pred_vol = gt_vol.copy()
    injected_errors: dict[str, int] = {}
    if scenario == "gap_shift_error":
        # Simulate AI mislabeling 36->37, 37->38 (and pulps 136->137, 137->138) without physical gap
        pred_vol[gt_vol == 37] = 38
        pred_vol[gt_vol == 36] = 37
        pred_vol[gt_vol == 137] = 138
        pred_vol[gt_vol == 136] = 137
        injected_errors = {"36->37": 37, "37->38": 38, "136->137": 137, "137->138": 138}

    pred_img = sitk.GetImageFromArray(pred_vol)
    pred_img.SetSpacing((spacing_mm, spacing_mm, spacing_mm))
    pred_img.SetOrigin((0.0, 0.0, 0.0))
    pred_img.SetDirection((1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))

    gt_img = sitk.GetImageFromArray(gt_vol)
    gt_img.CopyInformation(pred_img)

    pred_path = output_dir / f"{case_name}_{scenario}_pred.nii.gz"
    gt_path = output_dir / f"{case_name}_{scenario}_gt.nii.gz"
    _write_sitk_safe(pred_img, pred_path)
    _write_sitk_safe(gt_img, gt_path)

    present_ids = [int(x) for x in np.unique(pred_vol) if int(x) != 0]
    return {
        "case_name": case_name,
        "scenario": scenario,
        "spacing_mm": spacing_mm,
        "shape_zyx": list(pred_vol.shape),
        "pred_mask_path": str(pred_path),
        "gt_mask_path": str(gt_path),
        "structure_count": len(present_ids),
        "injected_errors": injected_errors,
        "sample_labels": {str(i): FDI_LABEL_MAP.get(i, f"label_{i}") for i in present_ids[:10]},
    }
