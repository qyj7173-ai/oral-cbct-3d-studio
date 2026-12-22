"""Optional offline GPU nnUNetv2 inference for real clinical CBCT volumes."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
import SimpleITK as sitk

from .fdi_audit import read_sitk_safe, write_sitk_safe
from .labels import FDI_LABEL_MAP


def run_cbct_nnunet_inference(
    cbct_path: Path,
    model_trainer_dir: Path,
    output_dir: Path,
    checkpoint_name: str = "checkpoint_final.safetensors",
    fold: str = "all",
    fdi_dataset_json: Path | None = None,
) -> dict[str, Any]:
    """Run offline nnUNetv2 3D segmentation with RAS orientation alignment and FDI mapping."""
    if not cbct_path.exists():
        raise FileNotFoundError(f"CBCT input file not found: {cbct_path}")
    if not model_trainer_dir.exists():
        raise FileNotFoundError(
            f"nnUNetv2 trainer directory not found: {model_trainer_dir}. "
            "Configure a local ToothFairy3 nnUNetv2 weights folder to run real GPU segmentation."
        )

    try:
        import torch
        from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor
    except ImportError as exc:
        raise RuntimeError(
            "Optional GPU dependencies 'torch' and 'nnunetv2' are not installed in this environment. "
            "Install PyTorch (CUDA) + nnunetv2 to run raw CBCT segmentation, or use "
            "audit_fdi_dental_arch / reconstruct_cbct_3d_glb directly on segmentation masks."
        ) from exc

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is not available; 78-class 3D fullres CBCT inference requires a CUDA GPU.")

    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    output_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    predictor = nnUNetPredictor(
        tile_step_size=0.5,
        use_gaussian=True,
        use_mirroring=False,
        perform_everything_on_device=False,
        device=torch.device("cuda", 0),
        verbose=False,
        verbose_preprocessing=False,
        allow_tqdm=False,
    )
    predictor.initialize_from_trained_model_folder(
        str(model_trainer_dir),
        use_folds=(fold,),
        checkpoint_name=checkpoint_name,
    )

    # Canonical RAS alignment before inference to avoid Left/Right mirroring on LAS volumes
    orig_img = read_sitk_safe(cbct_path)
    ras_img = sitk.DICOMOrient(orig_img, "RAS")
    ras_arr = sitk.GetArrayFromImage(ras_img).astype(np.float32)[None, ...]  # (1, Z, Y, X)
    props = {"sitk_stuff": {"spacing": ras_img.GetSpacing(), "origin": ras_img.GetOrigin(), "direction": ras_img.GetDirection()}, "spacing": list(ras_img.GetSpacing())[::-1]}

    seg_ras = predictor.predict_single_npy_array(ras_arr, props, None, None, False)
    seg_ras_img = sitk.GetImageFromArray(seg_ras.astype(np.uint16))
    seg_ras_img.CopyInformation(ras_img)
    seg_aligned = sitk.Resample(seg_ras_img, orig_img, sitk.Transform(), sitk.sitkNearestNeighbor, 0, sitk.sitkUInt16)
    seg_arr = sitk.GetArrayFromImage(seg_aligned)

    # Map model raw class IDs to standard FDI IDs using model dataset.json if present
    model_ds_json = model_trainer_dir / "dataset.json"
    if model_ds_json.exists():
        with model_ds_json.open("r", encoding="utf-8") as f:
            m_labels = json.load(f).get("labels", {})
        name_to_fdi = {v: k for k, v in FDI_LABEL_MAP.items()}
        if fdi_dataset_json and fdi_dataset_json.exists():
            with fdi_dataset_json.open("r", encoding="utf-8") as f:
                for k, v in json.load(f).get("labels", {}).items():
                    if isinstance(v, int):
                        name_to_fdi[k] = v
        mapped = np.zeros_like(seg_arr, dtype=np.uint16)
        for name, mid in m_labels.items():
            if isinstance(mid, int) and mid > 0 and name in name_to_fdi:
                mapped[seg_arr == mid] = name_to_fdi[name]
        seg_arr = mapped

    out_img = sitk.GetImageFromArray(seg_arr)
    out_img.CopyInformation(orig_img)
    stem = cbct_path.name[:-7] if cbct_path.name.endswith(".nii.gz") else cbct_path.stem
    out_path = output_dir / f"{stem}_pred_fdi.nii.gz"
    write_sitk_safe(out_img, out_path)

    elapsed = round(time.perf_counter() - t0, 2)
    present_ids = [int(x) for x in np.unique(seg_arr) if int(x) != 0]
    return {
        "input_cbct": str(cbct_path),
        "output_mask_path": str(out_path),
        "gpu_name": torch.cuda.get_device_name(0),
        "detected_structures": len(present_ids),
        "elapsed_sec": elapsed,
    }
