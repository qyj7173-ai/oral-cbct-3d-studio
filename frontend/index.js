// OralCBCT 3D Studio — Self-Contained QwenPaw PawApp Frontend Extension (Apache-2.0)
(() => {
  const PLUGIN_ID = "oral-cbct-3d-studio";
  const VENDOR_API = `/frontend_plugin/${PLUGIN_ID}/files/frontend/vendor`;

  let threeCache = null;

  async function fetchVendorText(filename) {
    const hostFetch = globalThis.window?.QwenPaw?.host?.fetch;
    const res = hostFetch
      ? await hostFetch(`${VENDOR_API}/${filename}`)
      : await fetch(`${window.location.origin}/api${VENDOR_API}/${filename}`);
    if (!res.ok) throw new Error(`HTTP ${res.status} loading vendor/${filename}`);
    return res.text();
  }

  function toJsBlobUrl(code) {
    return URL.createObjectURL(new Blob([code], { type: "application/javascript" }));
  }

  async function loadThree() {
    if (threeCache) return threeCache;
    const [threeCode, bufCode, orbitCode, gltfCode] = await Promise.all([
      fetchVendorText("three.module.min.js"),
      fetchVendorText("BufferGeometryUtils.js"),
      fetchVendorText("OrbitControls.js"),
      fetchVendorText("GLTFLoader.js"),
    ]);
    const threeUrl = toJsBlobUrl(threeCode);
    const bufUrl = toJsBlobUrl(bufCode.replace(/\.\/three\.module\.min\.js/g, threeUrl));
    const orbitUrl = toJsBlobUrl(orbitCode.replace(/\.\/three\.module\.min\.js/g, threeUrl));
    const gltfUrl = toJsBlobUrl(
      gltfCode
        .replace(/\.\/three\.module\.min\.js/g, threeUrl)
        .replace(/\.\/BufferGeometryUtils\.js/g, bufUrl)
    );
    const [THREE, { OrbitControls }, { GLTFLoader }] = await Promise.all([
      import(threeUrl),
      import(orbitUrl),
      import(gltfUrl),
    ]);
    threeCache = { THREE, OrbitControls, GLTFLoader };
    return threeCache;
  }

  function base64ToArrayBuffer(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes.buffer;
  }

  async function createOral3DViewer(canvasHost, onSelectStructure) {
    const { THREE, OrbitControls, GLTFLoader } = await loadThree();
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0a101d);

    const w = Math.max(canvasHost.clientWidth || 640, 320);
    const h = Math.max(canvasHost.clientHeight || 480, 320);
    const camera = new THREE.PerspectiveCamera(42, w / h, 0.01, 100);
    camera.position.set(0, 0.35, 1.85);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    canvasHost.innerHTML = "";
    canvasHost.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.07;

    scene.add(new THREE.HemisphereLight(0xdbeafe, 0x1e293b, 1.1));
    const key = new THREE.DirectionalLight(0xffffff, 1.45);
    key.position.set(2.5, 3.5, 3.0);
    scene.add(key);
    const rim = new THREE.DirectionalLight(0x38bdf8, 0.65);
    rim.position.set(-2.5, 1.5, -2.5);
    scene.add(rim);

    const rootGroup = new THREE.Group();
    scene.add(rootGroup);

    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    const meshes = [];
    let selectedMesh = null;
    let savedEmissive = null;
    let rafId = 0;

    function classifyNode(name) {
      const low = (name || "").toLowerCase();
      if (low.includes("jawbone") || low.includes("mandible") || low.includes("maxilla")) return "jawbone";
      if (low.includes("canal") || low.includes("nerve")) return "canal";
      if (low.includes("pulp")) return "pulp";
      return "tooth";
    }

    function parseFdi(name) {
      const m = /^(\d+)_/.exec(name || "");
      return m ? parseInt(m[1], 10) : null;
    }

    function clearHighlight() {
      if (selectedMesh && selectedMesh.material && savedEmissive) {
        selectedMesh.material.emissive?.copy(savedEmissive);
      }
      selectedMesh = null;
      savedEmissive = null;
    }

    function onClick(ev) {
      if (!meshes.length) return;
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(meshes, false);
      if (!hits.length) return;
      const hit = hits[0].object;
      clearHighlight();
      selectedMesh = hit;
      if (hit.material && hit.material.emissive) {
        savedEmissive = hit.material.emissive.clone();
        hit.material.emissive.setHex(0x0ea5e9);
      }
      const name = hit.name || hit.parent?.name || "Unknown";
      onSelectStructure?.({ fdi_id: parseFdi(name), structure_name: name });
    }

    renderer.domElement.addEventListener("click", onClick);
    const ro = new ResizeObserver(() => {
      const cw = Math.max(canvasHost.clientWidth || 640, 200);
      const ch = Math.max(canvasHost.clientHeight || 480, 200);
      camera.aspect = cw / ch;
      camera.updateProjectionMatrix();
      renderer.setSize(cw, ch);
    });
    ro.observe(canvasHost);

    (function animate() {
      rafId = requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    })();

    return {
      async loadGlbBase64(b64) {
        clearHighlight();
        while (rootGroup.children.length) rootGroup.remove(rootGroup.children[0]);
        meshes.length = 0;
        const loader = new GLTFLoader();
        const gltf = await new Promise((res, rej) => loader.parse(base64ToArrayBuffer(b64), "", res, rej));
        gltf.scene.traverse((obj) => {
          if (obj.isMesh) {
            obj.material = obj.material.clone();
            obj.userData.role = classifyNode(obj.name || obj.parent?.name || "");
            meshes.push(obj);
          }
        });
        rootGroup.add(gltf.scene);
        this.resetCamera();
        return meshes.length;
      },
      setJawOpacity(opacity) {
        for (const m of meshes) {
          if (m.userData.role === "jawbone" && m.material) {
            m.material.transparent = opacity < 0.99;
            m.material.opacity = opacity;
            m.visible = opacity > 0.02;
            m.material.needsUpdate = true;
          }
        }
      },
      setRoleVisible(role, visible) {
        for (const m of meshes) {
          if (m.userData.role === role) m.visible = visible;
        }
      },
      resetCamera() {
        camera.position.set(0, 0.3, 1.75);
        controls.target.set(0, 0, 0);
        controls.update();
      },
      dispose() {
        cancelAnimationFrame(rafId);
        ro.disconnect();
        renderer.domElement.removeEventListener("click", onClick);
        renderer.dispose();
      },
    };
  }

  function esc(str) {
    return String(str ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function mountStudio(container, paw) {
    container.innerHTML = `
      <div style="display:grid;grid-template-columns:300px 1fr 310px;height:100%;width:100%;background:#080d18;color:#e2e8f0;font-family:system-ui,-apple-system,sans-serif;overflow:hidden;">
        <aside style="border-right:1px solid #1e293b;padding:14px;overflow-y:auto;display:flex;flex-direction:column;gap:12px;">
          <div>
            <div style="font-size:15px;font-weight:700;color:#38bdf8;">OralCBCT 3D Studio</div>
            <div style="font-size:12px;color:#94a3b8;margin-top:2px;">AI for Science · 口腔 CBCT 3D 重建与 FDI 审计</div>
          </div>
          <div style="background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:8px;">
            <label style="font-size:12px;color:#94a3b8;">测试体模场景 (Apache-2.0 原创)</label>
            <select id="oc-scenario" style="background:#1e293b;color:#f8fafc;border:1px solid #334155;border-radius:6px;padding:6px 8px;font-size:12px;">
              <option value="gap_shift_error">gap_shift_error (36→37/38 误标纠错)</option>
              <option value="edentulous_drift">edentulous_drift (36 真实缺牙漂移)</option>
              <option value="normal">normal (标准 28 牙列)</option>
            </select>
            <button id="oc-btn-pipeline" style="background:#0284c7;color:#fff;border:none;border-radius:6px;padding:8px;font-size:12px;font-weight:600;cursor:pointer;">一键运行：体模 → FDI 审计 → 3D 重建</button>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;">
              <button id="oc-btn-audit" style="background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:6px;font-size:11px;cursor:pointer;">仅运行 FDI 审计</button>
              <button id="oc-btn-glb" style="background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:6px;font-size:11px;cursor:pointer;">仅重建 3D GLB</button>
            </div>
          </div>
          <div style="background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:6px;">
            <label style="font-size:12px;color:#94a3b8;">本地真实临床掩膜 (.nii.gz 路径)</label>
            <input id="oc-local-mask" placeholder="例如 D:/.../ToothFairy3F_016_pred.nii.gz" style="background:#1e293b;color:#f8fafc;border:1px solid #334155;border-radius:6px;padding:6px 8px;font-size:11px;" />
            <button id="oc-btn-local" style="background:#0f766e;color:#fff;border:none;border-radius:6px;padding:7px;font-size:12px;font-weight:600;cursor:pointer;">加载本地真实掩膜并重建</button>
          </div>
          <div style="background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:8px;">
            <div style="font-size:12px;font-weight:600;color:#cbd5e1;">3D 透视控制</div>
            <label style="font-size:11px;color:#94a3b8;display:flex;justify-content:space-between;"><span>颌骨透明度</span><span id="oc-op-val">35%</span></label>
            <input id="oc-opacity" type="range" min="0" max="100" value="35" />
            <div style="display:flex;gap:10px;font-size:11px;">
              <label><input id="oc-chk-canal" type="checkbox" checked /> 神经管</label>
              <label><input id="oc-chk-pulp" type="checkbox" checked /> 牙髓腔</label>
              <button id="oc-btn-reset" style="margin-left:auto;background:#1e293b;color:#cbd5e1;border:1px solid #334155;border-radius:4px;padding:2px 6px;font-size:11px;cursor:pointer;">重置视角</button>
            </div>
          </div>
          <div style="background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:10px;font-size:11px;line-height:1.5;color:#cbd5e1;">
            <div style="font-weight:600;color:#38bdf8;margin-bottom:4px;">FDI 拓扑审计摘要</div>
            <div id="oc-audit-content">正在同步最新审计结果...</div>
          </div>
        </aside>
        <main style="position:relative;display:flex;flex-direction:column;overflow:hidden;">
          <div style="padding:8px 14px;background:#0f172a;border-bottom:1px solid #1e293b;font-size:12px;color:#94a3b8;display:flex;justify-content:space-between;">
            <span id="oc-status-text">就绪 · 正在加载最新 3D 场景...</span>
            <span id="oc-meta-text"></span>
          </div>
          <div id="oc-viewport" style="flex:1;position:relative;display:flex;align-items:center;justify-content:center;color:#64748b;font-size:13px;">
            3D 口腔渲染视口待加载（支持左键旋转 / 滚轮缩放 / 点击牙位查风险）
          </div>
        </main>
        <aside style="border-left:1px solid #1e293b;padding:14px;overflow-y:auto;display:flex;flex-direction:column;gap:12px;">
          <div style="font-size:13px;font-weight:700;color:#f8fafc;">口腔解剖与临床风险面板</div>
          <div style="display:flex;gap:6px;">
            <input id="oc-fdi-query" placeholder="输入 FDI 编号 (如 3, 36, 37)" style="flex:1;background:#1e293b;color:#f8fafc;border:1px solid #334155;border-radius:6px;padding:6px 8px;font-size:12px;" />
            <button id="oc-btn-query" style="background:#334155;color:#f8fafc;border:none;border-radius:6px;padding:6px 10px;font-size:12px;cursor:pointer;">查询</button>
          </div>
          <div id="oc-risk-card" style="background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:12px;font-size:12px;line-height:1.6;color:#cbd5e1;">
            点击 3D 模型中的任意牙齿、神经管、牙髓腔或颌骨，即可联动查询解剖走行、安全距离与 FDI 审计告警。
          </div>
        </aside>
      </div>
    `;

    const $ = (sel) => container.querySelector(sel);
    const statusText = $("#oc-status-text");
    const metaText = $("#oc-meta-text");
    const auditContent = $("#oc-audit-content");
    const riskCard = $("#oc-risk-card");
    const viewport = $("#oc-viewport");
    let viewer = null;
    let disposed = false;

    const setStatus = (msg) => { if (!disposed) statusText.textContent = msg; };

    function renderAudit(data) {
      if (!data || data.available === false) {
        auditContent.textContent = "尚未运行审计。点击上方按钮或通过 QwenPaw 对话触发。";
        return;
      }
      const dc = data.dice_comparison;
      const entries = (data.entries || []).slice(0, 6);
      auditContent.innerHTML = [
        `<div>重映射标签数：<b>${data.total_remapped_labels ?? 0}</b></div>`,
        dc ? `<div>GT 平均 Dice：<b>${dc.before_mean_gt} → ${dc.after_mean_gt}</b> (${dc.delta_gt >= 0 ? "+" : ""}${dc.delta_gt})</div>` : "",
        ...entries.map((e) => `<div style="margin-top:4px;padding:4px 6px;background:#1e293b;border-radius:4px;">${e.old_id} → <b>${e.new_id}</b> · ${esc(e.reason)}${e.physical_distance_mm != null ? ` (${e.physical_distance_mm} mm)` : ""}</div>`),
      ].join("");
    }

    function renderRisk(r) {
      const color = r.risk_level === "HIGH" ? "#ef4444" : r.risk_level === "MEDIUM" ? "#f59e0b" : "#10b981";
      const alerts = (r.clinical_alerts || []).map((a) => `<div style="margin-top:8px;padding:8px;background:rgba(239,68,68,0.12);border-left:3px solid #ef4444;border-radius:4px;color:#fecaca;">${esc(a)}</div>`).join("");
      riskCard.innerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;">
          <b style="color:#f8fafc;">${esc(r.title || r.structure_name)}</b>
          <span style="background:${color};color:#fff;font-size:10px;padding:2px 6px;border-radius:999px;">${esc(r.risk_level || "INFO")}</span>
        </div>
        <div style="font-size:11px;color:#94a3b8;margin-bottom:6px;">FDI / ID: ${esc(r.fdi_id ?? "-")} · ${esc(r.structure_name || "")}</div>
        <div><b>解剖特征：</b>${esc(r.anatomy || "")}</div>
        <div style="margin-top:6px;"><b>风险评估：</b>${esc(r.risk || "")}</div>
        <div style="margin-top:6px;"><b>影像建议：</b>${esc(r.imaging || "")}</div>
        ${alerts}
      `;
    }

    async function queryRisk(payload) {
      try { renderRisk(await paw.api.post("/rag/query", payload)); }
      catch (err) { riskCard.textContent = `查询失败：${err}`; }
    }

    async function ensureViewerAndLoadScene() {
      setStatus("正在加载 3D GLB 场景...");
      const sceneRes = await paw.api.get("/scene/latest");
      if (!viewer) viewer = await createOral3DViewer(viewport, (picked) => queryRisk(picked));
      const meshCount = await viewer.loadGlbBase64(sceneRes.glb_base64);
      viewer.setJawOpacity(Number($("#oc-opacity").value) / 100);
      metaText.textContent = `${sceneRes.filename} · ${meshCount} 个解剖结构`;
      setStatus("3D 场景已就绪 · 点击任意牙位或神经管查看解剖风险");
    }

    async function syncFromBackend() {
      try {
        const st = await paw.api.get("/status");
        renderAudit(st.has_audit ? await paw.api.get("/audit/latest") : { available: false });
        if (st.has_scene) await ensureViewerAndLoadScene();
        else setStatus("就绪 · 点击左侧「一键运行」或在对话中调用插件工具");
      } catch (err) { setStatus(`连接插件后端失败：${err}`); }
    }

    $("#oc-btn-pipeline").onclick = async () => {
      try {
        const scenario = $("#oc-scenario").value;
        setStatus(`1/3 正在生成 3D 口腔体模 (${scenario})...`);
        await paw.api.post("/phantom", { scenario });
        setStatus("2/3 正在运行 FDI 牙弓拓扑审计与纠错...");
        renderAudit(await paw.api.post("/audit", {}));
        setStatus("3/3 正在重建 3D PBR 网格 (.glb)...");
        await paw.api.post("/reconstruct", {});
        await ensureViewerAndLoadScene();
        await queryRisk({ fdi_id: 3, structure_name: "Left Inferior Alveolar Canal" });
      } catch (err) { setStatus(`运行失败：${err}`); }
    };
    $("#oc-btn-audit").onclick = async () => {
      try { setStatus("正在运行 FDI 拓扑审计..."); renderAudit(await paw.api.post("/audit", {})); setStatus("FDI 拓扑审计完成"); }
      catch (err) { setStatus(`审计失败：${err}`); }
    };
    $("#oc-btn-glb").onclick = async () => {
      try { setStatus("正在重建 3D PBR GLB..."); await paw.api.post("/reconstruct", {}); await ensureViewerAndLoadScene(); }
      catch (err) { setStatus(`重建失败：${err}`); }
    };
    $("#oc-btn-local").onclick = async () => {
      const p = $("#oc-local-mask").value.trim();
      if (!p) return setStatus("请先输入本地 .nii.gz 掩膜路径");
      try {
        setStatus("正在审计本地真实 CBCT 掩膜...");
        renderAudit(await paw.api.post("/audit", { pred_mask_path: p }));
        setStatus("正在重建真实 CBCT 3D 模型...");
        await paw.api.post("/reconstruct", {});
        await ensureViewerAndLoadScene();
      } catch (err) { setStatus(`本地掩膜处理失败：${err}`); }
    };
    $("#oc-opacity").oninput = (ev) => { const v = Number(ev.target.value); $("#oc-op-val").textContent = `${v}%`; viewer?.setJawOpacity(v / 100); };
    $("#oc-chk-canal").onchange = (ev) => viewer?.setRoleVisible("canal", ev.target.checked);
    $("#oc-chk-pulp").onchange = (ev) => viewer?.setRoleVisible("pulp", ev.target.checked);
    $("#oc-btn-reset").onclick = () => viewer?.resetCamera();
    $("#oc-btn-query").onclick = () => {
      const raw = $("#oc-fdi-query").value.trim();
      const num = /^\d+$/.test(raw) ? parseInt(raw, 10) : null;
      queryRisk({ fdi_id: num, structure_name: num ? "" : raw });
    };

    syncFromBackend();
    return () => { disposed = true; viewer?.dispose(); viewer = null; };
  }

  const host = globalThis.window?.QwenPaw;
  if (!host?.paw?.forApp) throw new Error("QwenPaw PawApp host SDK is unavailable");
  const paw = host.paw.forApp(PLUGIN_ID);
  host.modules ?? (host.modules = {});
  const slot = (host.modules[PLUGIN_ID] ??= {});
  slot.page?.dispose?.();
  slot.page = paw.ui.registerPage({
    path: `/apps/${PLUGIN_ID}`,
    mount: (container) => mountStudio(container, paw),
  });
})();
