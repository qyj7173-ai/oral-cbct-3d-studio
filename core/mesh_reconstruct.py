"""3D oral CBCT PBR GLB mesh reconstruction pipeline."""

from __future__ import annotations

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import SimpleITK as sitk
import trimesh
from skimage.measure import marching_cubes
from trimesh.visual.material import PBRMaterial

from .fdi_audit import load_label_names, read_sitk_safe

MIN_VOXELS = 30
SCALE_FACTOR = 0.01  # mm -> glTF units (100 mm -> 1.0 unit)

R_LPS_TO_GLTF = np.array(
    [
        [1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0],
        [0.0, -1.0, 0.0],
    ],
    dtype=np.float64,
)


def sanitize_name(name: str) -> str:
    return re.sub(r"[^\w\-]+", "_", name.strip()).strip("_") or "unnamed"


def strip_medical_ext(filename: str) -> str:
    if filename.endswith(".nii.gz"):
        return filename[:-7]
    if filename.endswith(".mha"):
        return filename[:-4]
    return Path(filename).stem


def get_target_faces(name: str) -> int:
    low = name.lower()
    if any(k in low for k in ("pulp", "canal", "nerve")):
        return 3_000
    if any(k in low for k in ("jawbone", "mandible", "maxilla", "pharynx", "sinus")):
        return 50_000
    if any(k in low for k in ("tooth", "incisor", "canine", "premolar", "molar", "crown", "bridge", "implant")):
        return 6_000
    return 3_000


def make_pbr_material(name: str) -> PBRMaterial:
    low = name.lower()
    if "pulp" in low:
        return PBRMaterial(
            name="Mat_Pulp",
            baseColorFactor=[185 / 255, 35 / 255, 45 / 255, 1.0],
            roughnessFactor=0.4,
            metallicFactor=0.0,
        )
    if any(k in low for k in ("canal", "nerve")):
        return PBRMaterial(
            name="Mat_Canal",
            baseColorFactor=[255 / 255, 210 / 255, 0.0, 1.0],
            roughnessFactor=0.35,
            metallicFactor=0.0,
        )
    if any(k in low for k in ("jawbone", "mandible", "maxilla")):
        return PBRMaterial(
            name="Mat_Jawbone",
            baseColorFactor=[235 / 255, 225 / 255, 205 / 255, 90 / 255],
            roughnessFactor=0.6,
            metallicFactor=0.0,
            alphaMode="BLEND",
            doubleSided=True,
        )
    if any(k in low for k in ("tooth", "incisor", "canine", "premolar", "molar", "crown", "bridge", "implant")):
        return PBRMaterial(
            name="Mat_Tooth",
            baseColorFactor=[248 / 255, 245 / 255, 235 / 255, 1.0],
            roughnessFactor=0.25,
            metallicFactor=0.0,
        )
    return PBRMaterial(
        name="Mat_Other",
        baseColorFactor=[140 / 255, 175 / 255, 210 / 255, 70 / 255],
        roughnessFactor=0.5,
        metallicFactor=0.0,
        alphaMode="BLEND",
        doubleSided=True,
    )


def _process_single_structure(task: tuple) -> dict[str, Any] | None:
    cid, cname, submask, offset_zyx, m_lps, origin_xyz, flip_faces, voxel_vol_mm3, voxel_count = task
    low = cname.lower()
    is_fine = any(k in low for k in ("pulp", "canal", "nerve"))
    if is_fine:
        step = 1
        smooth_iters = 8
    elif submask.size > 12_000_000:
        step = 3
        smooth_iters = 4
    elif submask.size > 150_000:
        step = 2
        smooth_iters = 5
    else:
        step = 1
        smooth_iters = 8

    try:
        verts_local, faces, _, _ = marching_cubes(submask, level=0.5, step_size=step)
    except (ValueError, RuntimeError):
        return None
    if len(verts_local) == 0 or len(faces) == 0:
        return None

    verts_zyx = verts_local + offset_zyx
    verts_ijk = verts_zyx[:, [2, 1, 0]].astype(np.float64)
    verts_lps = verts_ijk @ m_lps.T + origin_xyz
    verts_gltf = verts_lps @ R_LPS_TO_GLTF.T
    if flip_faces:
        faces = faces[:, ::-1].copy()

    mesh = trimesh.Trimesh(vertices=verts_gltf, faces=faces, process=True)
    faces_before = int(len(mesh.faces))

    trimesh.smoothing.filter_taubin(mesh, lamb=0.5, nu=-0.53, iterations=smooth_iters)

    target_faces = get_target_faces(cname)
    decimated = False
    if len(mesh.faces) > target_faces:
        try:
            mesh = mesh.simplify_quadric_decimation(face_count=target_faces)
            decimated = True
        except Exception:
            decimated = False

    return {
        "cid": cid,
        "cname": cname,
        "vertices": np.asarray(mesh.vertices, dtype=np.float32),
        "faces": np.asarray(mesh.faces, dtype=np.int32),
        "faces_before": faces_before,
        "faces_after": int(len(mesh.faces)),
        "decimated": decimated,
        "volume_mm3": round(float(voxel_count * voxel_vol_mm3), 2),
    }


def reconstruct_cbct_to_glb(
    label_path: Path,
    output_dir: Path,
    dataset_json_path: Path | None = None,
    workers: int | None = None,
) -> dict[str, Any]:
    """Reconstruct multi-structure oral CBCT mask into a PBR GLB scene."""
    t0 = time.perf_counter()
    label_map = load_label_names(dataset_json_path)
    case_id = strip_medical_ext(label_path.name)
    output_dir.mkdir(parents=True, exist_ok=True)

    img = read_sitk_safe(label_path)
    spacing_xyz = np.array(img.GetSpacing(), dtype=np.float64)
    direction = np.array(img.GetDirection(), dtype=np.float64).reshape(3, 3)
    origin_xyz = np.array(img.GetOrigin(), dtype=np.float64)
    arr = sitk.GetArrayFromImage(img)
    voxel_vol_mm3 = float(np.prod(spacing_xyz))

    m_lps = direction @ np.diag(spacing_xyz)
    m_total = R_LPS_TO_GLTF @ m_lps
    det_from_zyx = -1.0 * float(np.linalg.det(m_total))
    flip_faces = det_from_zyx < 0

    max_workers = workers if workers is not None else min(4, os.cpu_count() or 2)

    tasks = []
    unique_ids = [int(x) for x in np.unique(arr) if int(x) != 0]
    for cid in unique_ids:
        coords = np.argwhere(arr == cid)
        if len(coords) < MIN_VOXELS:
            continue
        z0, y0, x0 = coords.min(axis=0)
        z1, y1, x1 = coords.max(axis=0) + 1
        sub = (arr[z0:z1, y0:y1, x0:x1] == cid).astype(np.uint8)
        sub_pad = np.pad(sub, pad_width=1, mode="constant", constant_values=0)
        offset_zyx = np.array([z0 - 1, y0 - 1, x0 - 1], dtype=np.float64)
        cname = label_map.get(cid, f"label_{cid}")
        tasks.append((cid, cname, sub_pad, offset_zyx, m_lps, origin_xyz, flip_faces, voxel_vol_mm3, len(coords)))

    if not tasks:
        raise ValueError(f"No anatomical structures with >= {MIN_VOXELS} voxels found in {label_path}")

    tasks.sort(key=lambda t: t[2].size, reverse=True)

    results: list[dict[str, Any]] = []
    if max_workers <= 1:
        for task in tasks:
            res = _process_single_structure(task)
            if res is not None:
                results.append(res)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_process_single_structure, t) for t in tasks]
            for fut in as_completed(futures):
                res = fut.result()
                if res is not None:
                    results.append(res)

    results.sort(key=lambda r: r["cid"])

    global_min = np.min([r["vertices"].min(axis=0) for r in results], axis=0)
    global_max = np.max([r["vertices"].max(axis=0) for r in results], axis=0)
    global_center = 0.5 * (global_min + global_max)

    scene = trimesh.Scene()
    total_faces_before = 0
    total_faces_after = 0
    decimated_count = 0
    structure_summary = []

    for r in results:
        verts_norm = (r["vertices"].astype(np.float64) - global_center) * SCALE_FACTOR
        mesh = trimesh.Trimesh(vertices=verts_norm, faces=r["faces"], process=False)
        mesh.visual = trimesh.visual.TextureVisuals(material=make_pbr_material(r["cname"]))
        node_name = f"{r['cid']:02d}_{sanitize_name(r['cname'])}"
        scene.add_geometry(mesh, node_name=node_name, geom_name=node_name)

        total_faces_before += r["faces_before"]
        total_faces_after += r["faces_after"]
        if r["decimated"]:
            decimated_count += 1
        structure_summary.append(
            {
                "fdi_id": r["cid"],
                "name": r["cname"],
                "node_name": node_name,
                "faces": r["faces_after"],
                "volume_mm3": r["volume_mm3"],
            }
        )

    out_stem = case_id[:-6] if case_id.endswith("_fixed") else case_id
    glb_path = output_dir / f"{out_stem}_scene.glb"
    scene.export(str(glb_path))
    glb_mb = round(glb_path.stat().st_size / (1024 * 1024), 3)
    elapsed = round(time.perf_counter() - t0, 2)

    return {
        "case_id": case_id,
        "glb_path": str(glb_path),
        "glb_mb": glb_mb,
        "nodes": len(results),
        "decimated": decimated_count,
        "total_faces_before": total_faces_before,
        "total_faces_after": total_faces_after,
        "elapsed_sec": elapsed,
        "structures": structure_summary,
    }
