# OralCBCT 3D Studio (QwenPaw Plugin)

**OralCBCT 3D Studio** 是一个面向 **AI for Science（口腔医学影像科研）** 的 **QwenPaw** 前后端一体功能扩展插件。它将口腔 CBCT 3D 分割后处理、ISO 3950 / FDI 牙弓物理空间拓扑审计与自动纠错、多结构 3D PBR 网格重建（`.glb`）、口腔高危解剖风险评估以及交互式 3D 可视化工作台集成到 QwenPaw 智能体与桌面控制台中。

## 核心能力

### 1. 后端 Agent Tools（供 QwenPaw 对话直接调用）
- **`generate_oral_cbct_phantom`**：100% 原创、Apache-2.0 合规的 3D 参数化口腔体模生成器，可在无 GPU、无外部大数据集的环境下生成标准 LPS 物理空间 `.nii.gz`（含上下颌骨、双侧下牙槽神经管、全口 FDI 恒牙与牙髓腔），支持 `gap_shift_error`（编号错位）、`edentulous_drift`（真实缺牙漂移）和 `normal` 三种科研验证场景。
- **`audit_fdi_dental_arch`**：基于 LPS 物理空间质心与 U 形牙弓单调极角排序，自动修复牙位顺序反转、区分“无物理缺隙的 AI 误标跳号（≤ 13.5 mm 自动纠错并同步牙髓腔）”与“真实缺牙漂移（> 13.5 mm 保留编号并标记临床复核）”，支持与 Ground Truth 对比逐牙位 Dice。
- **`reconstruct_cbct_3d_glb`**：对多结构 CBCT 分割掩膜执行 Marching Cubes 等值面提取、LPS→glTF 坐标对齐、Taubin 保体积平滑、分结构二次误差抽稀及临床 PBR 材质赋予（半透明颌骨、亮黄神经管、深红牙髓腔、象牙白牙体），一键导出 `.glb` 及各结构面数/体积（mm³）统计。
- **`assess_oral_anatomy_risk`**：结合最新 FDI 审计报告，输出目标牙位/高危结构（如下牙槽神经管 ≥ 2.0 mm 安全距离、磨牙区近中漂移复核）的结构化解剖与科研风险评估。
- **`run_cbct_nnunet_inference`**（可选 GPU 扩展）：支持传入本地 nnUNetv2 权重目录与真实临床 CBCT `.nii.gz`，执行自动 RAS 方向对齐的 78 类 3D 分割推理与 FDI 映射。

### 2. 前端 3D 科研工作台（QwenPaw `PawApp` 扩展）
- 通过 `window.QwenPaw.paw.forApp("oral-cbct-3d-studio")` 在 QwenPaw 桌面端挂载专属交互页面 `/apps/oral-cbct-3d-studio`。
- 支持一键运行「体模生成 → FDI 审计 → 3D 重建」或加载本地真实 `.nii.gz` 临床掩膜，实时 360° 旋转缩放 3D 口腔模型、调节颌骨半透明透视、切换神经管/牙髓显隐，点击任意 3D 解剖结构即时弹出解剖风险与 FDI 审计告警。

## 安装与使用

1. **前置条件**：QwenPaw `>= 2.3.1`，Python 依赖 `numpy`、`SimpleITK`、`scikit-image`、`trimesh`（可选 GPU 推理依赖 `torch` + `nnunetv2`）。
2. **安装插件**：在 QwenPaw 插件市场安装 `oral-cbct-3d-studio`，或将插件 ZIP 解压安装至 QwenPaw 插件目录并启用。
3. **快速体验**：
   - 在对话窗口直接向 QwenPaw 发送指令，例如：*“生成一个存在牙位跳号误标的口腔 CBCT 体模，运行 FDI 拓扑审计并重建 3D GLB 模型，然后评估左下后牙区 37 号牙与下牙槽神经管的解剖风险。”*
   - 打开 QwenPaw 中的 **OralCBCT 3D Studio** 面板，即可 360° 交互浏览刚刚生成的 3D 口腔模型与审计结果。

## 真实临床数据集与学术引用（ToothFairy3）

本插件代码采用 **Apache 2.0** 协议开源，**不包含任何第三方医学影像数据**。如需在真实临床 CBCT 数据上测试本插件，请前往 ToothFairy3 官网自行合规注册下载：<https://ditto.ing.unimore.it/toothfairy3/#download>（CC BY-NC-SA 协议）。若您使用 ToothFairy3 数据集，请务必引用以下官方论文：

**APA：**
- Lumetti, L., Tan, ZQ., Borghi, L., Addison, O., Li, Y., Rosati, G., van Nistelrooij, N., Vinayahalingam, S., Grana, C., & Bolelli, F. (2026). *ToothFairy3: Scaling CBCT Maxillofacial Segmentation to 77 Classes with U-Mamba2*. MICCAI 2026.
- Bolelli, F., Marchesini, K., van Nistelrooij, N., Lumetti, L., Pipoli, V., Ficarra, E., Vinayahalingam, S., & Grana, C. (2025). *Segmenting Maxillofacial Structures in CBCT Volumes*. IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR), 1–10. https://dx.doi.org/10.1109/CVPR52734.2025.00494
- Lumetti, L., Pipoli, V., Bolelli, F., Ficarra, E., & Grana, C. (2024). *Enhancing Patch-Based Learning for the Segmentation of the Mandibular Canal*. IEEE Access, 1–12. https://doi.org/10.1109/ACCESS.2024.3408629

## License

Copyright 2026 super_loong. Licensed under the [Apache License, Version 2.0](LICENSE).
