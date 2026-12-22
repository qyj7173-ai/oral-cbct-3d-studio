"""FDI dental arch topology audit, auto-correction, and Dice evaluation."""

from __future__ import annotations

import json
import math
import shutil
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import SimpleITK as sitk

from .labels import FDI_LABEL_MAP, classify_structure_group

QUADRANT_BASES = {
    "UR": (10, "upper", "right"),  # 11..18
    "UL": (20, "upper", "left"),   # 21..28
    "LL": (30, "lower", "left"),   # 31..38
    "LR": (40, "lower", "right"),  # 41..48
}


def read_sitk_safe(path: Path) -> sitk.Image:
    if str(path).isascii():
        return sitk.ReadImage(str(path))
    with tempfile.TemporaryDirectory(prefix="oral_r_") as td:
        tmp = Path(td) / path.name
        shutil.copy2(path, tmp)
        return sitk.ReadImage(str(tmp))


def write_sitk_safe(img: sitk.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if str(path).isascii():
        sitk.WriteImage(img, str(path))
        return
    with tempfile.TemporaryDirectory(prefix="oral_w_") as td:
        tmp = Path(td) / path.name
        sitk.WriteImage(img, str(tmp))
        shutil.copy2(tmp, path)


def load_label_names(dataset_json_path: Path | None = None) -> dict[int, str]:
    names = dict(FDI_LABEL_MAP)
    if dataset_json_path and dataset_json_path.exists():
        with dataset_json_path.open("r", encoding="utf-8") as f:
            meta = json.load(f)
        for k, v in meta.get("labels", {}).items():
            if isinstance(v, int):
                names[int(v)] = str(k)
            elif not isinstance(v, list):
                try:
                    names[int(k)] = str(v)
                except ValueError:
                    continue
    return names


def voxel_centroids_to_lps(arr: np.ndarray, img: sitk.Image, tooth_ids: list[int]) -> dict[int, np.ndarray]:
    """Compute physical LPS (mm) centroid for each present tooth label."""
    spacing = np.array(img.GetSpacing(), dtype=np.float64)
    direction = np.array(img.GetDirection(), dtype=np.float64).reshape(3, 3)
    origin = np.array(img.GetOrigin(), dtype=np.float64)
    m_lps = direction @ np.diag(spacing)

    centroids: dict[int, np.ndarray] = {}
    for tid in tooth_ids:
        coords = np.argwhere(arr == tid)
        if len(coords) == 0:
            continue
        zyx = coords.mean(axis=0)
        ijk = np.array([zyx[2], zyx[1], zyx[0]], dtype=np.float64)
        centroids[tid] = ijk @ m_lps.T + origin
    return centroids


def arch_sort_angle(pt: np.ndarray, mid_x: float, back_y: float) -> float:
    dx = abs(float(pt[0]) - mid_x)
    dy = back_y - float(pt[1])
    return math.atan2(dx, dy)


def compute_dice_report(gt_arr: np.ndarray, pred_arr: np.ndarray, fdi_names: dict[int, str]) -> dict[str, Any]:
    gt_ids = set(int(x) for x in np.unique(gt_arr) if int(x) != 0)
    pred_ids = set(int(x) for x in np.unique(pred_arr) if int(x) != 0)
    union_ids = sorted(gt_ids | pred_ids)

    per_class = []
    for fid in union_ids:
        g = gt_arr == fid
        p = pred_arr == fid
        g_sum, p_sum = int(g.sum()), int(p.sum())
        inter = int(np.logical_and(g, p).sum())
        dice = (2.0 * inter / (g_sum + p_sum)) if (g_sum + p_sum) > 0 else 1.0
        name = fdi_names.get(fid, f"label_{fid}")
        per_class.append(
            {
                "fdi_id": fid,
                "name": name,
                "group": classify_structure_group(name),
                "gt_voxels": g_sum,
                "pred_voxels": p_sum,
                "dice": round(dice, 4),
                "in_gt": fid in gt_ids,
                "in_pred": fid in pred_ids,
            }
        )

    groups = {}
    for gname in ("上下颌骨", "恒牙", "下牙槽神经管/牙髓腔", "其他结构(咽部/修复体/上颌窦)"):
        items = [x for x in per_class if x["group"] == gname and x["in_gt"]]
        if not items:
            continue
        s_items = sorted(items, key=lambda x: x["dice"])
        groups[gname] = {
            "count": len(items),
            "mean_dice": round(float(np.mean([x["dice"] for x in items])), 4),
            "min": s_items[0],
            "max": s_items[-1],
        }

    return {
        "gt_class_count": len(gt_ids),
        "pred_class_count": len(pred_ids),
        "union_class_count": len(union_ids),
        "mean_dice_gt_classes": round(float(np.mean([x["dice"] for x in per_class if x["in_gt"]])), 4) if gt_ids else 0.0,
        "mean_dice_union_classes": round(float(np.mean([x["dice"] for x in per_class])), 4) if union_ids else 0.0,
        "groups": groups,
        "per_class": per_class,
    }


def audit_and_fix_fdi_topology(
    pred_path: Path,
    out_mask_path: Path,
    audit_json_path: Path,
    gt_path: Path | None = None,
    dataset_json_path: Path | None = None,
) -> dict[str, Any]:
    """Run LPS-space FDI dental arch topology audit & auto-correction."""
    fdi_names = load_label_names(dataset_json_path)
    img = read_sitk_safe(pred_path)
    arr = sitk.GetArrayFromImage(img)
    present_ids = set(int(x) for x in np.unique(arr) if int(x) != 0)

    all_teeth = [
        t
        for q_base, _, _ in QUADRANT_BASES.values()
        for t in range(q_base + 1, q_base + 9)
        if t in present_ids
    ]
    centroids = voxel_centroids_to_lps(arr, img, all_teeth)

    remap: dict[int, int] = {}
    audit_entries: list[dict[str, Any]] = []

    for _arch_name, q_keys in (("upper", ("UR", "UL")), ("lower", ("LR", "LL"))):
        arch_teeth = [
            t
            for qk in q_keys
            for t in range(QUADRANT_BASES[qk][0] + 1, QUADRANT_BASES[qk][0] + 9)
            if t in centroids
        ]
        if not arch_teeth:
            continue
        arch_pts = np.array([centroids[t] for t in arch_teeth])
        mid_x = float(np.median(arch_pts[:, 0]))
        back_y = float(arch_pts[:, 1].max()) + 5.0

        for qk in q_keys:
            base, _, _side = QUADRANT_BASES[qk]
            q_teeth = [t for t in range(base + 1, base + 9) if t in centroids]
            if len(q_teeth) < 2:
                continue

            ordered = sorted(q_teeth, key=lambda t: arch_sort_angle(centroids[t], mid_x, back_y))
            assigned = list(ordered)

            # Rule 1: Fix monotonic arch sequence inversions
            sorted_ids = sorted(ordered)
            if assigned != sorted_ids:
                for old_id, new_id in zip(ordered, sorted_ids):
                    if old_id != new_id:
                        audit_entries.append(
                            {
                                "quadrant": qk,
                                "old_id": old_id,
                                "new_id": new_id,
                                "old_name": fdi_names.get(old_id, ""),
                                "new_name": fdi_names.get(new_id, ""),
                                "reason": "arch_order_inversion_fixed",
                                "auto_fixed": True,
                            }
                        )
                assigned = sorted_ids

            # Rule 2: Distinguish false gap-shift from genuine edentulous space
            for i in range(len(ordered) - 1):
                cur_pos = assigned[i] - base
                nxt_pos = assigned[i + 1] - base
                gap = nxt_pos - cur_pos
                if gap <= 1:
                    continue
                dist_mm = float(np.linalg.norm(centroids[ordered[i + 1]] - centroids[ordered[i]]))
                threshold_mm = 13.5 if cur_pos >= 5 else 10.5
                if dist_mm <= threshold_mm:
                    shift = gap - 1
                    for j in range(i + 1, len(ordered)):
                        new_cur = assigned[j] - shift
                        assigned[j] = new_cur
                        audit_entries.append(
                            {
                                "quadrant": qk,
                                "old_id": ordered[j],
                                "new_id": new_cur,
                                "old_name": fdi_names.get(ordered[j], ""),
                                "new_name": fdi_names.get(new_cur, ""),
                                "gap_after_id": assigned[i],
                                "physical_distance_mm": round(dist_mm, 2),
                                "threshold_mm": threshold_mm,
                                "reason": f"gap_shift_without_edentulous_space (-{shift})",
                                "auto_fixed": True,
                                "needs_doctor_review": True,
                            }
                        )
                else:
                    for j in range(i + 1, len(ordered)):
                        audit_entries.append(
                            {
                                "quadrant": qk,
                                "old_id": ordered[j],
                                "new_id": assigned[j],
                                "old_name": fdi_names.get(ordered[j], ""),
                                "new_name": fdi_names.get(assigned[j], ""),
                                "gap_after_id": assigned[i],
                                "physical_distance_mm": round(dist_mm, 2),
                                "threshold_mm": threshold_mm,
                                "reason": "genuine_edentulous_gap_detected_preserved_for_doctor_review",
                                "auto_fixed": False,
                                "needs_doctor_review": True,
                            }
                        )

            for orig_id, final_id in zip(ordered, assigned):
                if orig_id != final_id:
                    remap[orig_id] = final_id

    # Rule 3: Synchronize corresponding pulp labels (tooth_id + 100)
    pulp_remap: dict[int, int] = {}
    for old_t, new_t in list(remap.items()):
        old_p, new_p = old_t + 100, new_t + 100
        if old_p in present_ids:
            pulp_remap[old_p] = new_p
            audit_entries.append(
                {
                    "quadrant": "PULP_SYNC",
                    "old_id": old_p,
                    "new_id": new_p,
                    "old_name": fdi_names.get(old_p, ""),
                    "new_name": fdi_names.get(new_p, ""),
                    "reason": f"synced_with_tooth_{old_t}_to_{new_t}",
                    "auto_fixed": True,
                }
            )

    full_remap = {**remap, **pulp_remap}
    fixed_arr = arr.copy()
    if full_remap:
        # Clear all source voxels first, then write remapped targets (prevents chained overwrites)
        for old_id in full_remap:
            fixed_arr[arr == old_id] = 0
        for old_id, new_id in full_remap.items():
            fixed_arr[arr == old_id] = new_id

    fixed_img = sitk.GetImageFromArray(fixed_arr)
    fixed_img.CopyInformation(img)
    write_sitk_safe(fixed_img, out_mask_path)

    audit: dict[str, Any] = {
        "input_mask": str(pred_path),
        "output_mask": str(out_mask_path),
        "present_tooth_count": len(all_teeth),
        "total_remapped_labels": len(full_remap),
        "remap_table": {str(k): v for k, v in sorted(full_remap.items())},
        "auto_fixed_ids": sorted(full_remap.values()),
        "entries": audit_entries,
    }

    if gt_path is not None and gt_path.exists():
        gt_arr = sitk.GetArrayFromImage(read_sitk_safe(gt_path))
        if gt_arr.shape == arr.shape:
            before_rep = compute_dice_report(gt_arr, arr, fdi_names)
            after_rep = compute_dice_report(gt_arr, fixed_arr, fdi_names)
            audit["dice_comparison"] = {
                "before_mean_gt": before_rep["mean_dice_gt_classes"],
                "after_mean_gt": after_rep["mean_dice_gt_classes"],
                "delta_gt": round(after_rep["mean_dice_gt_classes"] - before_rep["mean_dice_gt_classes"], 4),
                "before_mean_union": before_rep["mean_dice_union_classes"],
                "after_mean_union": after_rep["mean_dice_union_classes"],
                "groups_before": {k: v["mean_dice"] for k, v in before_rep["groups"].items()},
                "groups_after": {k: v["mean_dice"] for k, v in after_rep["groups"].items()},
                "fixed_ids_detail": [
                    {
                        "fdi_id": fid,
                        "name": fdi_names.get(fid, ""),
                        "dice_before": next((x["dice"] for x in before_rep["per_class"] if x["fdi_id"] == fid), 0.0),
                        "dice_after": next((x["dice"] for x in after_rep["per_class"] if x["fdi_id"] == fid), 0.0),
                    }
                    for fid in sorted(set(full_remap.keys()) | set(full_remap.values()))
                ],
            }

    audit_json_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_json_path.open("w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    return audit
