# -*- coding: utf-8 -*-
"""OralCBCT 3D Studio — QwenPaw full-stack AI for Science plugin."""

from __future__ import annotations

import asyncio
import base64
import json
import os
from pathlib import Path
from typing import Any

from qwenpaw.plugins.apps import HttpResponse, PawApp
from qwenpaw.plugins.tools import ToolContext, ToolResult, ToolSpec

from .core.fdi_audit import audit_and_fix_fdi_topology
from .core.labels import query_oral_anatomy_risk
from .core.mesh_reconstruct import reconstruct_cbct_to_glb
from .core.nnunet_runner import run_cbct_nnunet_inference
from .core.phantom import generate_dental_phantom

PLUGIN_ID = "oral-cbct-3d-studio"
STATE_FILENAME = "studio_state.json"


def _workspace_dir() -> Path:
    custom = os.environ.get("ORAL_CBCT_WORKSPACE", "").strip()
    root = Path(custom) if custom else (Path.home() / ".qwenpaw" / "oral_cbct_studio")
    root.mkdir(parents=True, exist_ok=True)
    return root


def _load_state() -> dict[str, Any]:
    path = _workspace_dir() / STATE_FILENAME
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_state(updates: dict[str, Any]) -> dict[str, Any]:
    state = _load_state()
    state.update(updates)
    path = _workspace_dir() / STATE_FILENAME
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def _json_result(data: dict[str, Any]) -> ToolResult:
    return ToolResult.text(json.dumps(data, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# Agent Tool Handlers (callable by QwenPaw LLM Agents)
# ---------------------------------------------------------------------------

async def tool_generate_phantom(_call: ToolContext, arguments: dict[str, Any]) -> ToolResult:
    scenario = str(arguments.get("scenario") or "gap_shift_error")
    case_name = str(arguments.get("case_name") or "Phantom_OralCBCT_001")
    spacing_mm = float(arguments.get("spacing_mm") or 0.8)
    out_dir = _workspace_dir() / "phantoms"

    res = await asyncio.to_thread(
        generate_dental_phantom,
        out_dir,
        scenario,
        case_name,
        spacing_mm,
    )
    _save_state(
        {
            "latest_case": case_name,
            "latest_pred_mask": res["pred_mask_path"],
            "latest_gt_mask": res["gt_mask_path"],
        }
    )
    return _json_result(res)


async def tool_audit_fdi(_call: ToolContext, arguments: dict[str, Any]) -> ToolResult:
    state = _load_state()
    explicit_pred = str(arguments.get("pred_mask_path") or "").strip()
    pred_str = explicit_pred or str(state.get("latest_pred_mask") or "").strip()
    if not pred_str:
        return _json_result(
            {"error": "Missing pred_mask_path. Provide a .nii.gz mask path or run generate_oral_cbct_phantom first."}
        )
    pred_path = Path(pred_str)
    gt_str = str(arguments.get("gt_mask_path") or ("" if explicit_pred else state.get("latest_gt_mask") or "")).strip()
    gt_path = Path(gt_str) if gt_str else None
    ds_str = str(arguments.get("dataset_json_path") or "").strip()
    ds_path = Path(ds_str) if ds_str else None

    out_dir = _workspace_dir() / "audits"
    stem = pred_path.name[:-7] if pred_path.name.endswith(".nii.gz") else pred_path.stem
    out_mask = out_dir / f"{stem}_fixed.nii.gz"
    audit_json = out_dir / f"{stem}_fdi_audit.json"

    report = await asyncio.to_thread(
        audit_and_fix_fdi_topology,
        pred_path,
        out_mask,
        audit_json,
        gt_path,
        ds_path,
    )
    _save_state(
        {
            "latest_fixed_mask": str(out_mask),
            "latest_audit_json": str(audit_json),
        }
    )
    return _json_result(report)


async def tool_reconstruct_glb(_call: ToolContext, arguments: dict[str, Any]) -> ToolResult:
    state = _load_state()
    mask_str = str(
        arguments.get("mask_path")
        or state.get("latest_fixed_mask")
        or state.get("latest_pred_mask")
        or ""
    ).strip()
    if not mask_str:
        return _json_result(
            {"error": "Missing mask_path. Provide a .nii.gz path or run generate_oral_cbct_phantom / audit_fdi_dental_arch first."}
        )
    mask_path = Path(mask_str)
    ds_str = str(arguments.get("dataset_json_path") or "").strip()
    ds_path = Path(ds_str) if ds_str else None

    out_dir = _workspace_dir() / "scenes"
    res = await asyncio.to_thread(reconstruct_cbct_to_glb, mask_path, out_dir, ds_path)
    _save_state(
        {
            "latest_glb_path": res["glb_path"],
            "latest_scene_meta": res,
        }
    )
    return _json_result(res)


async def tool_assess_anatomy_risk(_call: ToolContext, arguments: dict[str, Any]) -> ToolResult:
    state = _load_state()
    fdi_raw = arguments.get("fdi_id")
    fdi_id = int(fdi_raw) if fdi_raw is not None and str(fdi_raw).strip() != "" else None
    structure_name = str(arguments.get("structure_name") or "")

    audit_path_str = str(arguments.get("audit_json_path") or state.get("latest_audit_json") or "").strip()
    audit_report = None
    if audit_path_str and Path(audit_path_str).exists():
        audit_report = json.loads(Path(audit_path_str).read_text(encoding="utf-8"))

    res = query_oral_anatomy_risk(fdi_id=fdi_id, structure_name=structure_name, audit_report=audit_report)
    return _json_result(res)


async def tool_run_nnunet(_call: ToolContext, arguments: dict[str, Any]) -> ToolResult:
    cbct_path = Path(str(arguments.get("cbct_path") or "").strip())
    model_dir = Path(str(arguments.get("model_trainer_dir") or "").strip())
    out_dir = _workspace_dir() / "predictions"
    try:
        res = await asyncio.to_thread(run_cbct_nnunet_inference, cbct_path, model_dir, out_dir)
    except Exception as exc:
        return _json_result({"error": str(exc)})
    _save_state({"latest_pred_mask": res["output_mask_path"]})
    return _json_result(res)


# ---------------------------------------------------------------------------
# PawApp HTTP API (powers the embedded QwenPaw Desktop 3D Studio frontend)
# ---------------------------------------------------------------------------

def build_paw_app() -> PawApp:
    app = PawApp("OralCBCT 3D Studio", app_id=PLUGIN_ID)

    @app.route("/status", methods=("GET",))
    async def status(_context, _request):
        state = _load_state()
        glb_path = state.get("latest_glb_path")
        audit_path = state.get("latest_audit_json")
        return {
            "plugin_id": PLUGIN_ID,
            "workspace": str(_workspace_dir()),
            "has_scene": bool(glb_path and Path(glb_path).exists()),
            "has_audit": bool(audit_path and Path(audit_path).exists()),
            "state": state,
        }

    @app.route("/phantom", methods=("POST",))
    async def api_phantom(_context, request):
        body = request.json() or {}
        scenario = str(body.get("scenario") or "gap_shift_error")
        case_name = str(body.get("case_name") or "Phantom_OralCBCT_001")
        spacing_mm = float(body.get("spacing_mm") or 0.8)
        res = await asyncio.to_thread(
            generate_dental_phantom,
            _workspace_dir() / "phantoms",
            scenario,
            case_name,
            spacing_mm,
        )
        _save_state(
            {
                "latest_case": case_name,
                "latest_pred_mask": res["pred_mask_path"],
                "latest_gt_mask": res["gt_mask_path"],
            }
        )
        return res

    @app.route("/audit", methods=("POST",))
    async def api_audit(_context, request):
        body = request.json() or {}
        state = _load_state()
        explicit_pred = str(body.get("pred_mask_path") or "").strip()
        pred_str = explicit_pred or str(state.get("latest_pred_mask") or "").strip()
        if not pred_str or not Path(pred_str).exists():
            return HttpResponse({"detail": "No prediction mask found. Generate a phantom or pass pred_mask_path."}, status=400)
        pred_path = Path(pred_str)
        gt_str = str(body.get("gt_mask_path") or ("" if explicit_pred else state.get("latest_gt_mask") or "")).strip()
        gt_path = Path(gt_str) if gt_str and Path(gt_str).exists() else None
        out_dir = _workspace_dir() / "audits"
        stem = pred_path.name[:-7] if pred_path.name.endswith(".nii.gz") else pred_path.stem
        out_mask = out_dir / f"{stem}_fixed.nii.gz"
        audit_json = out_dir / f"{stem}_fdi_audit.json"
        report = await asyncio.to_thread(audit_and_fix_fdi_topology, pred_path, out_mask, audit_json, gt_path)
        _save_state({"latest_fixed_mask": str(out_mask), "latest_audit_json": str(audit_json)})
        return report

    @app.route("/reconstruct", methods=("POST",))
    async def api_reconstruct(_context, request):
        body = request.json() or {}
        state = _load_state()
        mask_str = str(
            body.get("mask_path") or state.get("latest_fixed_mask") or state.get("latest_pred_mask") or ""
        ).strip()
        if not mask_str or not Path(mask_str).exists():
            return HttpResponse({"detail": "No segmentation mask found."}, status=400)
        res = await asyncio.to_thread(reconstruct_cbct_to_glb, Path(mask_str), _workspace_dir() / "scenes")
        _save_state({"latest_glb_path": res["glb_path"], "latest_scene_meta": res})
        return res

    @app.route("/audit/latest", methods=("GET",))
    async def api_audit_latest(_context, _request):
        state = _load_state()
        audit_path = state.get("latest_audit_json")
        if not audit_path or not Path(audit_path).exists():
            return {"available": False, "entries": [], "total_remapped_labels": 0}
        data = json.loads(Path(audit_path).read_text(encoding="utf-8"))
        data["available"] = True
        return data

    @app.route("/scene/latest", methods=("GET",))
    async def api_scene_latest(_context, _request):
        state = _load_state()
        glb_path = state.get("latest_glb_path")
        if not glb_path or not Path(glb_path).exists():
            return HttpResponse({"detail": "No 3D GLB scene generated yet."}, status=404)
        raw = Path(glb_path).read_bytes()
        return {
            "filename": Path(glb_path).name,
            "size_bytes": len(raw),
            "meta": state.get("latest_scene_meta", {}),
            "glb_base64": base64.b64encode(raw).decode("ascii"),
        }

    @app.route("/rag/query", methods=("POST",))
    async def api_rag_query(_context, request):
        body = request.json() or {}
        fdi_raw = body.get("fdi_id")
        fdi_id = int(fdi_raw) if fdi_raw is not None and str(fdi_raw).strip() != "" else None
        name = str(body.get("structure_name") or body.get("name") or "")
        state = _load_state()
        audit_report = None
        audit_path = state.get("latest_audit_json")
        if audit_path and Path(audit_path).exists():
            audit_report = json.loads(Path(audit_path).read_text(encoding="utf-8"))
        return query_oral_anatomy_risk(fdi_id=fdi_id, structure_name=name, audit_report=audit_report)

    return app


class Plugin:
    """QwenPaw plugin entry class (duck-typed register hook)."""

    def register(self, context) -> None:
        context.register_tool(
            ToolSpec(
                name="generate_oral_cbct_phantom",
                description=(
                    "Generate an Apache-2.0 compliant 3D procedural oral CBCT segmentation phantom (.nii.gz) "
                    "in LPS coordinates with jawbones, bilateral inferior alveolar canals, teeth, and pulps. "
                    "Supports scenarios: 'gap_shift_error', 'edentulous_drift', or 'normal'."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "scenario": {
                            "type": "string",
                            "enum": ["gap_shift_error", "edentulous_drift", "normal"],
                            "description": "Test scenario to synthesize.",
                        },
                        "case_name": {"type": "string", "description": "Case identifier."},
                        "spacing_mm": {"type": "number", "description": "Isotropic voxel spacing in mm (default 0.8)."},
                    },
                    "additionalProperties": False,
                },
                handler=tool_generate_phantom,
                enabled=True,
            )
        )
        context.register_tool(
            ToolSpec(
                name="audit_fdi_dental_arch",
                description=(
                    "Audit and auto-correct FDI dental arch numbering in a 3D CBCT segmentation mask (.nii.gz) "
                    "using physical LPS centroids, monotonic U-arch polar sorting, edentulous gap distance "
                    "thresholds (13.5 mm posterior / 10.5 mm anterior), pulp synchronization, and optional Dice evaluation."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "pred_mask_path": {"type": "string", "description": "Path to predicted .nii.gz mask."},
                        "gt_mask_path": {"type": "string", "description": "Optional ground-truth .nii.gz path for Dice comparison."},
                        "dataset_json_path": {"type": "string", "description": "Optional custom dataset.json label mapping."},
                    },
                    "additionalProperties": False,
                },
                handler=tool_audit_fdi,
                enabled=True,
            )
        )
        context.register_tool(
            ToolSpec(
                name="reconstruct_cbct_3d_glb",
                description=(
                    "Reconstruct a multi-structure oral CBCT segmentation mask (.nii.gz) into a smoothed, "
                    "quadric-decimated PBR 3D scene (.glb) with LPS-to-glTF alignment and per-structure volume/face metrics."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "mask_path": {"type": "string", "description": "Path to .nii.gz mask (defaults to latest audited mask)."},
                        "dataset_json_path": {"type": "string", "description": "Optional custom dataset.json label mapping."},
                    },
                    "additionalProperties": False,
                },
                handler=tool_reconstruct_glb,
                enabled=True,
            )
        )
        context.register_tool(
            ToolSpec(
                name="assess_oral_anatomy_risk",
                description=(
                    "Query clinical & scientific oral anatomy knowledge and risk alerts (e.g., inferior alveolar canal "
                    ">=2.0 mm safety margin, pulp chamber, molar drift) linked with the latest FDI audit report."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "fdi_id": {"type": "integer", "description": "ISO 3950 / FDI structure ID (e.g., 3, 37, 38, 136)."},
                        "structure_name": {"type": "string", "description": "Anatomical structure name."},
                        "audit_json_path": {"type": "string", "description": "Optional path to FDI audit JSON."},
                    },
                    "additionalProperties": False,
                },
                handler=tool_assess_anatomy_risk,
                enabled=True,
            )
        )
        context.register_tool(
            ToolSpec(
                name="run_cbct_nnunet_inference",
                description=(
                    "Run offline GPU nnUNetv2 78-class 3D segmentation on a real clinical CBCT volume (.nii.gz) "
                    "with canonical RAS alignment and FDI mapping (requires local CUDA GPU and nnUNetv2 model weights)."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "cbct_path": {"type": "string", "description": "Path to input CBCT .nii.gz volume."},
                        "model_trainer_dir": {"type": "string", "description": "Local path to nnUNetv2 trained model folder."},
                    },
                    "required": ["cbct_path", "model_trainer_dir"],
                    "additionalProperties": False,
                },
                handler=tool_run_nnunet,
                enabled=True,
            )
        )
        build_paw_app().register(context)


plugin = Plugin()
