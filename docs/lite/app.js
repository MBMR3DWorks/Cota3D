/* Cota3D Lite — Responsive Touch/Desktop Controller & PWA Wiring */
import { computeSheetLayout, exportLayeredDxf, renderBlueprintSvg } from "./blueprint.js?v=10";
import { detectInitialLang, translateUiElement, trLiteStatus } from "./i18n.js?v=10";

const LITE_VERSION = "v1.2.1";

const $ = (id) => document.getElementById(id);

const state = {
  lang: detectInitialLang(),
  rot: { x: 0, y: 0, z: 0 },
  modelLoaded: false,
  meta: { name: "", triCount: 0, partCount: 0, dims: [0, 0, 0] },
  partsMeta: [],
  enabledParts: [],
  bom: [],
  customDims: [],
  measureMode: false,
  pendingPin: null,
  views: null,
  layout: null,
  svgText: "",
  zoom: 1,
  panX: 0,
  panY: 0,
};

const worker = new Worker("worker.js?v=10");

function showLoading(msg) {
  const ov = $("loadingOverlay");
  if (!ov) return;
  if (msg) $("loadingMsg").textContent = msg;
  ov.classList.add("active");
}
function hideLoading() {
  const ov = $("loadingOverlay");
  if (ov) ov.classList.remove("active");
}

function setStatus(txt) {
  $("statusBar").textContent = txt;
}

function applyLang(l) {
  state.lang = l;
  try { localStorage.setItem("cota3d_lite_lang", l); } catch (_) {}
  document.documentElement.lang = l;
  document.querySelectorAll("[data-en]").forEach((el) => {
    translateUiElement(el, l);
  });
  const sel = $("selLang");
  if (sel && sel.value !== l) sel.value = l;
  if (state.views) rebuildSheet(false);
}

function readConfig() {
  const views = [];
  if ($("vTop").checked) views.push("top");
  if ($("vFront").checked) views.push("front");
  if ($("vRight").checked) views.push("right");
  if ($("vLeft").checked) views.push("left");
  if ($("vIso").checked) views.push("iso");
  return {
    lang: state.lang,
    views,
    standard: $("selStandard").value,
    upAxis: $("selUp").value,
    unit: $("selFileUnit").value,
    rotX: state.rot.x,
    rotY: state.rot.y,
    rotZ: state.rot.z,
    creaseDeg: parseInt($("rngCrease").value, 10) || 25,
    scale: parseFloat($("selScale").value) || 0,
    paper: $("selPaper").value,
    orientation: $("selOrient").value,
    theme: $("selTheme").value,
    dimUnit: $("selDimUnit").value,
    showGrid: $("chkGrid").checked,
    showDims: $("chkDims").checked,
    showCal: $("chkCal").checked,
    shaded: $("chkShaded").checked,
    showHidden: $("chkHidden").checked,
    explodedEnabled: $("chkExploded").checked,
    explodedPct: parseInt($("rngExpPct").value, 10) || 100,
    showBalloons: $("chkBalloons").checked,
    showBom: $("chkBom").checked,
    bom: state.bom,
    enabledParts: state.enabledParts,
    customDims: state.customDims,
    pendingPin: state.pendingPin,
    tbStyle: $("selTbStyle").value,
    tbTitle: $("txtTitle").value.trim(),
    tbAuthor: $("txtAuthor").value.trim(),
  };
}

function requestProjection() {
  if (!state.modelLoaded) return;
  const cfg = readConfig();
  if (!cfg.views.length) {
    $("sheetContainer").innerHTML = "";
    return;
  }
  setStatus(trLiteStatus(state.lang, "_proj", "Projecting views...", "Proyectando vistas..."));
  worker.postMessage({ type: "project", opts: cfg });
}

function rebuildSheet(resetFit = false) {
  if (!state.views) return;
  const cfg = readConfig();
  const layout = computeSheetLayout(state.views, cfg);
  if (!layout) return;
  state.layout = layout;
  state.svgText = renderBlueprintSvg(layout, cfg, state.meta);
  $("sheetContainer").innerHTML = state.svgText;
  $("emptyState").style.display = "none";
  $("btnExport").disabled = false;
  $("btnClearDims").style.display = state.customDims.length ? "inline-flex" : "none";

  const [dx, dy, dz] = state.meta.dims;
  const sStr = Math.abs(layout.scale - 1.0) < 1e-3 ? "1:1" : `${layout.scale.toFixed(2)}:1`;
  setStatus(`${state.meta.name} • ${dx.toFixed(1)}×${dy.toFixed(1)}×${dz.toFixed(1)} mm • ${cfg.paper} (${sStr}) • ${state.meta.triCount.toLocaleString()} tris`);
  if (resetFit) fitView();
}

function updateTransform() {
  $("stage").style.transform = `translate(${state.panX}px, ${state.panY}px) scale(${state.zoom})`;
}

function fitView() {
  if (!state.layout) return;
  const vp = $("viewport");
  const svgEl = $("sheetContainer").querySelector("svg");
  if (!svgEl) return;
  // Convert mm to CSS px (96 DPI -> 3.779527559 px/mm)
  const wPx = state.layout.paperW * 3.779527559;
  const hPx = state.layout.paperH * 3.779527559;
  const pad = 28;
  const z = Math.min((vp.clientWidth - pad * 2) / wPx, (vp.clientHeight - pad * 2) / hPx);
  state.zoom = Math.max(0.15, Math.min(4.0, z));
  state.panX = (vp.clientWidth - wPx * state.zoom) * 0.5;
  state.panY = (vp.clientHeight - hPx * state.zoom) * 0.5;
  updateTransform();
}

function zoomAt(factor, cx, cy) {
  const nextZ = Math.max(0.15, Math.min(8.0, state.zoom * factor));
  const ratio = nextZ / state.zoom;
  state.panX = cx - (cx - state.panX) * ratio;
  state.panY = cy - (cy - state.panY) * ratio;
  state.zoom = nextZ;
  updateTransform();
}

function renderPartsList() {
  const sec = $("secParts");
  const list = $("partsList");
  if (!state.partsMeta || state.partsMeta.length <= 1) {
    sec.style.display = "none";
    list.innerHTML = "";
    return;
  }
  sec.style.display = "block";
  list.innerHTML = "";
  state.partsMeta.forEach((p, idx) => {
    const lbl = document.createElement("label");
    lbl.className = "check-row";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = !!state.enabledParts[idx];
    cb.addEventListener("change", () => {
      state.enabledParts[idx] = cb.checked;
      state.customDims = [];
      state.pendingPin = null;
      requestProjection();
    });
    const sp = document.createElement("span");
    sp.textContent = p.name;
    sp.style.overflow = "hidden";
    sp.style.textOverflow = "ellipsis";
    sp.style.whiteSpace = "nowrap";
    lbl.append(cb, sp);
    list.appendChild(lbl);
  });
}

function snapSheetPoint(xMm, yMm) {
  if (!state.layout) return { x: xMm, y: yMm };
  const tolMm = Math.max(1.8, 16 / (state.zoom * 3.779527559));
  let best = { x: xMm, y: yMm }, bestD = tolMm;
  for (const pv of state.layout.placed) {
    if (pv.name === "iso" || pv.name === "exploded") continue;
    const v = pv.view, s = pv.scale, segs = v.segs;
    for (let i = 0; i < segs.length; i += 2) {
      const px = pv.x + (segs[i] - v.xmin) * s;
      const py = pv.y + (v.ymax - segs[i + 1]) * s;
      const d = Math.hypot(px - xMm, py - yMm);
      if (d < bestD) { bestD = d; best = { x: px, y: py }; }
    }
  }
  return best;
}

worker.onmessage = (ev) => {
  const msg = ev.data;
  if (msg.type === "status") {
    setStatus(msg.message);
    const lm = $("loadingMsg");
    if (lm && $("loadingOverlay")?.classList.contains("active")) lm.textContent = msg.message;
  } else if (msg.type === "loaded") {
    state.modelLoaded = true;
    state.meta.name = msg.name;
    state.meta.triCount = msg.triCount;
    state.meta.partCount = msg.partCount || 1;
    state.partsMeta = msg.partsMeta || [];
    state.enabledParts = state.partsMeta.map(() => true);
    state.bom = msg.bom || [];
    state.customDims = [];
    state.pendingPin = null;
    $("filePill").textContent = msg.name;
    renderPartsList();
  } else if (msg.type === "projected") {
    hideLoading();
    state.meta = { name: msg.name, triCount: msg.triCount, partCount: msg.partCount || 1, dims: msg.dims };
    state.bom = msg.bom || [];
    state.views = msg.views;
    const isFirst = !state.layout;
    if (!Object.keys(msg.views || {}).length) {
      $("sheetContainer").innerHTML = "";
      setStatus(state.lang === "es" ? "Activá al menos una pieza para proyectar." : "Enable at least one part to project.");
      return;
    }
    rebuildSheet(isFirst);
  } else if (msg.type === "error") {
    hideLoading();
    setStatus(`Error: ${msg.message}`);
    alert(msg.message);
  }
};

const SUPPORTED_EXT_RE = /\.(step|stp|iges|igs|brep|stl|obj|3mf)$/i;

async function loadFile(file) {
  if (!file) return;
  if (!SUPPORTED_EXT_RE.test(file.name || "")) {
    const errTxt = state.lang === "es"
      ? `Formato no soportado (${file.name}). Usá .STEP, .STP, .IGES, .IGS, .BREP, .STL, .OBJ o .3MF.`
      : `Unsupported file format (${file.name}). Please choose .STEP, .STP, .IGES, .IGS, .BREP, .STL, .OBJ or .3MF.`;
    setStatus(errTxt);
    alert(errTxt);
    return;
  }
  state.layout = null;
  state.rot = { x: 0, y: 0, z: 0 };
  $("lblRotX").textContent = "0°";
  $("lblRotY").textContent = "0°";
  $("lblRotZ").textContent = "0°";
  const loadTxt = state.lang === "es" ? `Cargando ${file.name}...` : `Loading ${file.name}...`;
  setStatus(loadTxt);
  showLoading(loadTxt);
  const buf = await file.arrayBuffer();
  worker.postMessage({ type: "load", name: file.name, buffer: buf, projectOpts: readConfig() }, [buf]);
  closeDrawer();
}

function loadDemo() {
  state.layout = null;
  state.rot = { x: 0, y: 0, z: 0 };
  $("lblRotX").textContent = "0°";
  $("lblRotY").textContent = "0°";
  $("lblRotZ").textContent = "0°";
  $("chkExploded").checked = true;
  const demoTxt = state.lang === "es" ? "Generando ensamble de ejemplo..." : "Generating 3-part demo assembly...";
  setStatus(demoTxt);
  showLoading(demoTxt);
  worker.postMessage({ type: "load", name: "Ensamble_Demo_3Piezas.step", demo: true, projectOpts: readConfig() });
  closeDrawer();
}

// File open + Drag & Drop
$("btnOpen").addEventListener("click", () => $("fileInput").click());
$("btnEmptyOpen").addEventListener("click", () => $("fileInput").click());
$("btnLoadDemo").addEventListener("click", loadDemo);
$("fileInput").addEventListener("change", (e) => {
  if (e.target.files && e.target.files[0]) loadFile(e.target.files[0]);
  e.target.value = "";
});

const vp = $("viewport");
vp.addEventListener("dragover", (e) => { e.preventDefault(); $("emptyState").classList.add("dragover"); });
vp.addEventListener("dragleave", () => $("emptyState").classList.remove("dragover"));
vp.addEventListener("drop", (e) => {
  e.preventDefault();
  $("emptyState").classList.remove("dragover");
  if (e.dataTransfer.files && e.dataTransfer.files[0]) loadFile(e.dataTransfer.files[0]);
});

// Pointer pan + wheel zoom + 2-finger pinch-to-zoom + tap-to-measure
const pointers = new Map();
let lastPinchDist = 0;
let lastPan = null;
let tapStart = null;

vp.addEventListener("pointerdown", (e) => {
  if (e.target.closest("button, input, select, a")) return;
  vp.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (pointers.size === 1) {
    lastPan = { x: e.clientX, y: e.clientY };
    tapStart = { x: e.clientX, y: e.clientY, t: Date.now() };
  } else if (pointers.size === 2) {
    tapStart = null;
    const pts = [...pointers.values()];
    lastPinchDist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
  }
});

vp.addEventListener("pointermove", (e) => {
  if (!pointers.has(e.pointerId)) return;
  pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  const rect = vp.getBoundingClientRect();
  if (pointers.size === 1 && lastPan) {
    state.panX += e.clientX - lastPan.x;
    state.panY += e.clientY - lastPan.y;
    lastPan = { x: e.clientX, y: e.clientY };
    updateTransform();
  } else if (pointers.size === 2) {
    const pts = [...pointers.values()];
    const dist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
    if (lastPinchDist > 4) {
      const cx = (pts[0].x + pts[1].x) * 0.5 - rect.left;
      const cy = (pts[0].y + pts[1].y) * 0.5 - rect.top;
      zoomAt(dist / lastPinchDist, cx, cy);
    }
    lastPinchDist = dist;
  }
});

const endPointer = (e) => {
  if (
    state.measureMode &&
    state.layout &&
    tapStart &&
    pointers.size === 1 &&
    Math.hypot(e.clientX - tapStart.x, e.clientY - tapStart.y) < 9 &&
    Date.now() - tapStart.t < 450
  ) {
    const rect = vp.getBoundingClientRect();
    const xMm = (e.clientX - rect.left - state.panX) / (state.zoom * 3.779527559);
    const yMm = (e.clientY - rect.top - state.panY) / (state.zoom * 3.779527559);
    if (xMm >= 0 && xMm <= state.layout.paperW && yMm >= 0 && yMm <= state.layout.paperH) {
      const snapped = snapSheetPoint(xMm, yMm);
      if (!state.pendingPin) {
        state.pendingPin = snapped;
        rebuildSheet(false);
        setStatus(state.lang === "es" ? "Medir: tocá el 2.º punto..." : "Measure: tap 2nd point...");
      } else {
        const p1 = state.pendingPin;
        const p2 = snapped;
        const distMm = Math.hypot(p2.x - p1.x, p2.y - p1.y) / Math.max(state.layout.scale, 1e-4);
        if (distMm > 0.1) {
          state.customDims.push({ x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y, distMm });
        }
        state.pendingPin = null;
        rebuildSheet(false);
      }
    }
  }
  tapStart = null;
  pointers.delete(e.pointerId);
  if (pointers.size < 2) lastPinchDist = 0;
  if (pointers.size === 1) {
    const p = [...pointers.values()][0];
    lastPan = { x: p.x, y: p.y };
  } else {
    lastPan = null;
  }
};
vp.addEventListener("pointerup", endPointer);
vp.addEventListener("pointercancel", endPointer);

vp.addEventListener("wheel", (e) => {
  e.preventDefault();
  const rect = vp.getBoundingClientRect();
  const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
  zoomAt(factor, e.clientX - rect.left, e.clientY - rect.top);
}, { passive: false });

$("btnZoomIn").addEventListener("click", () => zoomAt(1.2, vp.clientWidth * 0.5, vp.clientHeight * 0.5));
$("btnZoomOut").addEventListener("click", () => zoomAt(1 / 1.2, vp.clientWidth * 0.5, vp.clientHeight * 0.5));
$("btnFit").addEventListener("click", fitView);
window.addEventListener("resize", () => { if (state.layout) fitView(); });

$("btnMeasure").addEventListener("click", () => {
  state.measureMode = !state.measureMode;
  state.pendingPin = null;
  $("btnMeasure").classList.toggle("btn-active", state.measureMode);
  vp.classList.toggle("measure-cursor", state.measureMode);
  if (state.layout) rebuildSheet(false);
  if (state.measureMode) {
    setStatus(state.lang === "es" ? "Medir activo: tocá 2 puntos (imán automático a vértices)." : "Measure active: tap 2 points (auto-snaps to vertices).");
  }
});
$("btnClearDims").addEventListener("click", () => {
  state.customDims = [];
  state.pendingPin = null;
  rebuildSheet(false);
});
$("btnPartsAll").addEventListener("click", () => {
  state.enabledParts = state.partsMeta.map(() => true);
  renderPartsList();
  requestProjection();
});
$("btnPartsNone").addEventListener("click", () => {
  state.enabledParts = state.partsMeta.map(() => false);
  renderPartsList();
  requestProjection();
});

// Sidebar parameter bindings
const projIds = ["vTop", "vFront", "vRight", "vLeft", "vIso", "selUp", "selFileUnit", "chkShaded", "chkExploded"];
projIds.forEach((id) => $(id).addEventListener("change", requestProjection));
$("rngCrease").addEventListener("input", () => { $("lblCrease").textContent = `${$("rngCrease").value}°`; });
$("rngCrease").addEventListener("change", requestProjection);
$("rngExpPct").addEventListener("input", () => { $("lblExpPct").textContent = `${$("rngExpPct").value}%`; });
$("rngExpPct").addEventListener("change", requestProjection);

const layoutIds = ["selStandard", "selScale", "selPaper", "selOrient", "selTheme", "selDimUnit", "chkGrid", "chkDims", "chkCal", "chkHidden", "chkBalloons", "chkBom", "selTbStyle"];
layoutIds.forEach((id) => $(id).addEventListener("change", () => rebuildSheet(id === "selPaper" || id === "selOrient")));
["txtTitle", "txtAuthor"].forEach((id) => $(id).addEventListener("input", () => rebuildSheet(false)));

document.querySelectorAll("[data-rot]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const [axis, delta] = btn.getAttribute("data-rot").split(":");
    state.rot[axis] = (state.rot[axis] + parseInt(delta, 10) + 360) % 360;
    $(`lblRot${axis.toUpperCase()}`).textContent = `${state.rot[axis]}°`;
    requestProjection();
  });
});

// Mobile drawer
function closeDrawer() {
  $("sidebar").classList.remove("open");
  $("drawerBackdrop").classList.remove("open");
}
$("btnMenu").addEventListener("click", () => {
  $("sidebar").classList.toggle("open");
  $("drawerBackdrop").classList.toggle("open");
});
$("drawerBackdrop").addEventListener("click", closeDrawer);

// Language toggle
$("selLang").addEventListener("change", (e) => applyLang(e.target.value));
applyLang(state.lang);

// Export menu
$("btnExport").addEventListener("click", (e) => {
  e.stopPropagation();
  $("exportMenu").classList.toggle("open");
});
document.addEventListener("click", () => $("exportMenu").classList.remove("open"));

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => {
      const res = String(reader.result || "");
      resolve(res.includes(",") ? res.split(",")[1] : res);
    };
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

async function downloadBlob(blob, filename, preferShare = false) {
  const mime = blob.type || "application/octet-stream";
  // Native Android APK bridge (Cota3DAndroid)
  if (window.Cota3DAndroid && typeof window.Cota3DAndroid.saveOrShareFile === "function") {
    try {
      const b64 = await blobToBase64(blob);
      window.Cota3DAndroid.saveOrShareFile(b64, filename, mime, Boolean(preferShare));
      return;
    } catch (err) {
      console.warn("Android bridge export error:", err);
    }
  }
  // Web Share API (Android Chrome / iOS Safari PWA)
  if (preferShare && navigator.share) {
    try {
      const file = new File([blob], filename, { type: mime });
      if (!navigator.canShare || navigator.canShare({ files: [file] })) {
        await navigator.share({
          title: `Cota3D Lite — ${filename}`,
          files: [file],
        });
        return;
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
    }
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2500);
}

function renderBlueprintPngBlob(dpi = 300) {
  return new Promise((resolve, reject) => {
    if (!state.svgText || !state.layout) return reject(new Error("No layout"));
    const wPx = Math.round((state.layout.paperW / 25.4) * dpi);
    const hPx = Math.round((state.layout.paperH / 25.4) * dpi);
    const img = new Image();
    const blob = new Blob([state.svgText], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = wPx;
      canvas.height = hPx;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, wPx, hPx);
      URL.revokeObjectURL(url);
      canvas.toBlob((pngBlob) => resolve(pngBlob), "image/png");
    };
    img.onerror = (e) => {
      URL.revokeObjectURL(url);
      reject(e);
    };
    img.src = url;
  });
}

$("actPrintPdf").addEventListener("click", () => {
  if (!state.layout) return;
  let styleTag = document.getElementById("dynPrintPage");
  if (!styleTag) {
    styleTag = document.createElement("style");
    styleTag.id = "dynPrintPage";
    document.head.appendChild(styleTag);
  }
  styleTag.textContent = `@media print { @page { size: ${state.layout.paperW}mm ${state.layout.paperH}mm; margin: 0; } }`;
  if (window.Cota3DAndroid && typeof window.Cota3DAndroid.printBlueprint === "function") {
    const stem = (state.meta.name || "Cota3D_Blueprint").replace(/\.[^.]+$/, "");
    window.Cota3DAndroid.printBlueprint(`${stem}_1to1`);
    return;
  }
  window.print();
});

$("actSharePng").addEventListener("click", async () => {
  if (!state.svgText || !state.layout) return;
  try {
    const pngBlob = await renderBlueprintPngBlob(300);
    const stem = (state.meta.name || "blueprint").replace(/\.[^.]+$/, "");
    await downloadBlob(pngBlob, `${stem}_Cota3D_300dpi.png`, true);
  } catch (err) {
    console.warn(err);
  }
});

$("actSvg").addEventListener("click", () => {
  if (!state.svgText) return;
  const stem = (state.meta.name || "blueprint").replace(/\.[^.]+$/, "");
  downloadBlob(new Blob([state.svgText], { type: "image/svg+xml;charset=utf-8" }), `${stem}_1to1.svg`);
});

$("actDxf").addEventListener("click", () => {
  if (!state.layout) return;
  const dxf = exportLayeredDxf(state.layout, readConfig(), state.meta);
  const stem = (state.meta.name || "blueprint").replace(/\.[^.]+$/, "");
  downloadBlob(new Blob([dxf], { type: "application/dxf;charset=utf-8" }), `${stem}_1to1.dxf`);
});

$("actPng").addEventListener("click", async () => {
  if (!state.svgText || !state.layout) return;
  try {
    const pngBlob = await renderBlueprintPngBlob(300);
    const stem = (state.meta.name || "blueprint").replace(/\.[^.]+$/, "");
    await downloadBlob(pngBlob, `${stem}_300dpi.png`, false);
  } catch (err) {
    console.warn(err);
  }
});

// About / Version modal (safe inside APK & PWA — never navigates away)
const isAndroidApk = Boolean(window.Cota3DAndroid);
const runtimeTxt = isAndroidApk ? "Android App • Auto-Update" : "Web PWA • 100% Client-Side";
if ($("sidebarVer")) $("sidebarVer").textContent = `Cota3D Lite ${LITE_VERSION}${isAndroidApk ? " • APK" : ""}`;
if ($("aboutVerPill")) $("aboutVerPill").textContent = LITE_VERSION;
if ($("aboutRuntime")) $("aboutRuntime").textContent = runtimeTxt;
$("btnAbout")?.addEventListener("click", () => $("aboutModal")?.classList.add("open"));
$("btnCloseAbout")?.addEventListener("click", () => $("aboutModal")?.classList.remove("open"));
$("aboutModal")?.addEventListener("click", (e) => {
  if (e.target === $("aboutModal")) $("aboutModal").classList.remove("open");
});

// PWA Registration & Android Install CTA
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js", { updateViaCache: "none" })
    .then((reg) => reg.update().catch(() => {}))
    .catch(() => {});
}
let deferredPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredPrompt = e;
  $("btnInstall").style.display = "inline-flex";
});
$("btnInstall").addEventListener("click", async () => {
  if (!deferredPrompt) return;
  deferredPrompt.prompt();
  await deferredPrompt.userChoice;
  deferredPrompt = null;
  $("btnInstall").style.display = "none";
});
