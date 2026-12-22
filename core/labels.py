"""Standard ISO 3950 / FDI oral anatomy label dictionary and clinical risk KB."""

from __future__ import annotations

from typing import Any

# Standard ISO 3950 / FDI oral anatomical structure labels
FDI_LABEL_MAP: dict[int, str] = {
    1: "Lower Jawbone",
    2: "Upper Jawbone",
    3: "Left Inferior Alveolar Canal",
    4: "Right Inferior Alveolar Canal",
    5: "Left Maxillary Sinus",
    6: "Right Maxillary Sinus",
    7: "Pharynx",
    8: "Bridge",
    9: "Crown",
    10: "Implant",
    11: "Upper Right Central Incisor",
    12: "Upper Right Lateral Incisor",
    13: "Upper Right Canine",
    14: "Upper Right First Premolar",
    15: "Upper Right Second Premolar",
    16: "Upper Right First Molar",
    17: "Upper Right Second Molar",
    18: "Upper Right Third Molar (Wisdom Tooth)",
    21: "Upper Left Central Incisor",
    22: "Upper Left Lateral Incisor",
    23: "Upper Left Canine",
    24: "Upper Left First Premolar",
    25: "Upper Left Second Premolar",
    26: "Upper Left First Molar",
    27: "Upper Left Second Molar",
    28: "Upper Left Third Molar (Wisdom Tooth)",
    31: "Lower Left Central Incisor",
    32: "Lower Left Lateral Incisor",
    33: "Lower Left Canine",
    34: "Lower Left First Premolar",
    35: "Lower Left Second Premolar",
    36: "Lower Left First Molar",
    37: "Lower Left Second Molar",
    38: "Lower Left Third Molar (Wisdom Tooth)",
    41: "Lower Right Central Incisor",
    42: "Lower Right Lateral Incisor",
    43: "Lower Right Canine",
    44: "Lower Right First Premolar",
    45: "Lower Right Second Premolar",
    46: "Lower Right First Molar",
    47: "Lower Right Second Molar",
    48: "Lower Right Third Molar (Wisdom Tooth)",
    103: "Left Mandibular Incisive Canal",
    104: "Right Mandibular Incisive Canal",
    105: "Lingual Canal",
}

# Add pulp chamber labels (tooth FDI + 100)
for _tid in list(FDI_LABEL_MAP):
    if 11 <= _tid <= 48:
        FDI_LABEL_MAP[_tid + 100] = f"{FDI_LABEL_MAP[_tid]} Pulp"

ORAL_RISK_KB: dict[str, dict[str, Any]] = {
    "canal": {
        "title": "下牙槽神经管 (Inferior Alveolar Canal)",
        "risk_level": "HIGH",
        "anatomy": "走行于下颌骨体内，自下颌孔斜向前下，经下颌磨牙及前磨牙根尖下方穿出颏孔。",
        "risk": "高危结构：种植体植入或阻生智齿拔除时，建议保留至少 2.0 mm 骨性安全距离，防止下牙槽神经损伤与下唇麻木。",
        "imaging": "建议在 0.3 mm 各向同性 CBCT 及半透明 3D 颌骨视图中追踪骨皮质边界及与 36/37/38、46/47/48 根尖的垂直距离。",
        "tags": ["高危神经", "安全距离 ≥2.0mm", "种植/拔牙评估"],
    },
    "pulp": {
        "title": "牙髓腔与根管系统 (Dental Pulp Chamber)",
        "risk_level": "MEDIUM",
        "anatomy": "位于牙本质深层，包含冠髓与根髓，提供牙体营养、感觉与修复性牙本质形成功能。",
        "risk": "中危结构：深龋去腐或冠修复备牙需警惕意外穿髓；根管治疗前应核查根管数目、形态与弯曲度。",
        "imaging": "高分辨 CBCT 可辅助识别隐匿根管（如上颌第一磨牙 MB2）及髓石钙化。",
        "tags": ["牙体牙髓", "根管评估", "显微治疗"],
    },
    "jawbone": {
        "title": "上下颌骨骨性支架 (Maxilla / Mandible)",
        "risk_level": "MEDIUM",
        "anatomy": "承载牙列咬合力的核心颅颌面骨结构，下颌骨皮质骨致密，上颌骨松质骨比例较高且毗邻上颌窦。",
        "risk": "需重点评估牙槽嵴剩余骨高度与颊舌向骨宽度；缺牙区常伴随牙槽骨吸收与邻牙倾斜漂移。",
        "imaging": "建议开启 3D 半透明颌骨模式透视牙根长度、骨开窗/骨开裂及神经管走行。",
        "tags": ["骨量评估", "半透明透视", "种植规划"],
    },
    "molar": {
        "title": "后牙磨牙区 (Molar Region)",
        "risk_level": "HIGH",
        "anatomy": "多根大牙（上颌常为三根，下颌常为双根），承担主要咀嚼咬合力。",
        "risk": "下颌磨牙根尖紧邻下牙槽神经管；第一磨牙缺失后，后方第二/第三磨牙易近中倾斜漂移，易引发 AI 牙位编号歧义。",
        "imaging": "重点观察根分叉病变、牙周膜间隙及与下牙槽神经管/上颌窦底的垂直安全距离。",
        "tags": ["多根牙", "近中漂移复核", "咬合核心"],
    },
    "anterior": {
        "title": "前牙与前磨牙区 (Anterior / Premolar)",
        "risk_level": "LOW",
        "anatomy": "切牙与尖牙多为单根，唇侧骨板较薄；前磨牙位于咬合过渡区，下颌前磨牙根尖邻近颏孔。",
        "risk": "美学区种植需严格保护唇侧骨壁；下颌 34/35、44/45 区域操作需避开颏孔及神经前袢。",
        "imaging": "建议在矢状面与 3D 视图联合评估唇侧骨厚度及牙根倾斜度。",
        "tags": ["美学区", "颏孔毗邻", "单根为主"],
    },
    "other": {
        "title": "上气道 / 修复体结构 (Pharynx / Restoration)",
        "risk_level": "LOW",
        "anatomy": "上气道形态与阻塞性睡眠呼吸暂停（OSA）及正颌气道评估相关；金属修复体在 CBCT 中易产生射线硬化伪影。",
        "risk": "评估气道最窄截面积及修复体边缘密合度。",
        "imaging": "3D 体积重建有助于直观对比术前术后气道容积变化。",
        "tags": ["气道评估", "伪影识别"],
    },
}


def classify_structure_group(name: str) -> str:
    low = (name or "").lower()
    if any(k in low for k in ("jawbone", "mandible", "maxilla")):
        return "上下颌骨"
    if "pulp" in low or "canal" in low or "nerve" in low:
        return "下牙槽神经管/牙髓腔"
    if any(k in low for k in ("incisor", "canine", "premolar", "molar", "tooth")):
        return "恒牙"
    return "其他结构(咽部/修复体/上颌窦)"


def query_oral_anatomy_risk(
    fdi_id: int | None = None,
    structure_name: str = "",
    audit_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return structured clinical/scientific anatomy & risk assessment for a dental structure."""
    resolved_name = structure_name.strip() if structure_name else ""
    if not resolved_name and fdi_id is not None:
        resolved_name = FDI_LABEL_MAP.get(int(fdi_id), f"Structure_{fdi_id}")

    low = resolved_name.lower()
    if "pulp" in low or (fdi_id is not None and fdi_id >= 111):
        key = "pulp"
    elif "canal" in low or "nerve" in low or fdi_id in (3, 4, 103, 104, 105):
        key = "canal"
    elif "jawbone" in low or "mandible" in low or "maxilla" in low or fdi_id in (1, 2):
        key = "jawbone"
    elif ("molar" in low and "premolar" not in low) or (
        fdi_id is not None and 11 <= fdi_id <= 48 and (fdi_id % 10) >= 6
    ):
        key = "molar"
    elif any(k in low for k in ("incisor", "canine", "premolar", "tooth")) or (
        fdi_id is not None and 11 <= fdi_id <= 48
    ):
        key = "anterior"
    else:
        key = "other"

    result = dict(ORAL_RISK_KB[key])
    result["fdi_id"] = fdi_id
    result["structure_name"] = resolved_name or result["title"]
    result["source"] = "oral-cbct-3d-studio-kb-v1"

    alerts: list[str] = []
    if audit_report and fdi_id is not None:
        for entry in audit_report.get("entries", []):
            if entry.get("old_id") == fdi_id or entry.get("new_id") == fdi_id:
                reason = entry.get("reason", "")
                dist = entry.get("physical_distance_mm")
                if entry.get("auto_fixed"):
                    alerts.append(
                        f"拓扑审计已自动纠错：{entry.get('old_id')} -> {entry.get('new_id')} "
                        f"({reason}" + (f", 实测间距 {dist} mm" if dist is not None else "") + ")。"
                    )
                elif entry.get("needs_doctor_review"):
                    alerts.append(
                        f"检测到真实物理缺隙（间距 {dist} mm > 阈值 {entry.get('threshold_mm')} mm），"
                        f"保留 AI 牙位编号 {entry.get('new_id')}，建议结合临床病史确认缺牙与邻牙近中漂移。"
                    )
    if alerts:
        result["clinical_alerts"] = alerts
    return result
