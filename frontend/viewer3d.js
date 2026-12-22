// Lightweight Three.js GLB viewer module for OralCBCT 3D Studio (Apache-2.0)

const THREE_CDN = "https://cdn.jsdelivr.net/npm/three@0.164.1/build/three.module.js";
const ORBIT_CDN = "https://cdn.jsdelivr.net/npm/three@0.164.1/examples/jsm/controls/OrbitControls.js";
const GLTF_CDN = "https://cdn.jsdelivr.net/npm/three@0.164.1/examples/jsm/loaders/GLTFLoader.js";

let threeCache = null;

async function loadThree() {
  if (threeCache) return threeCache;
  const [THREE, { OrbitControls }, { GLTFLoader }] = await Promise.all([
    import(THREE_CDN),
    import(ORBIT_CDN),
    import(GLTF_CDN),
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

export async function createOral3DViewer(canvasHost, onSelectStructure) {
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

  // Clinical studio lighting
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

  function parseFdiFromName(name) {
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

  function onPointerClick(ev) {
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
    if (typeof onSelectStructure === "function") {
      onSelectStructure({ fdi_id: parseFdiFromName(name), structure_name: name });
    }
  }

  renderer.domElement.addEventListener("click", onPointerClick);

  const ro = new ResizeObserver(() => {
    const cw = Math.max(canvasHost.clientWidth || 640, 200);
    const ch = Math.max(canvasHost.clientHeight || 480, 200);
    camera.aspect = cw / ch;
    camera.updateProjectionMatrix();
    renderer.setSize(cw, ch);
  });
  ro.observe(canvasHost);

  function animate() {
    rafId = requestAnimationFrame(animate);
    controls.update();
    renderer.render(scene, camera);
  }
  animate();

  return {
    async loadGlbBase64(b64) {
      clearHighlight();
      while (rootGroup.children.length) rootGroup.remove(rootGroup.children[0]);
      meshes.length = 0;

      const loader = new GLTFLoader();
      const buf = base64ToArrayBuffer(b64);
      const gltf = await new Promise((resolve, reject) => loader.parse(buf, "", resolve, reject));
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
      renderer.domElement.removeEventListener("click", onPointerClick);
      renderer.dispose();
    },
  };
}
