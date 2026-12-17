/* Cota3D Lite — Responsive Touch/Desktop Controller & PWA Wiring */
import { computeSheetLayout, exportLayeredDxf, renderBlueprintSvg } from "./blueprint.js";

const $ = (id) => document.getElementById(id);

const state = {
  lang: (navigator.language || "en").toLowerCase().startsWith("es") ? "es" : "en",
  rot: { x: 0, y: 0, z: 0 },
  modelLoaded: false,
  meta: { name: "", triCount: 0, partCount: 0, dims: [0, 0, 0] },
  bom: [],
  views: null,
  layout: null,
  svgText: "",
  zoom: 1,
  panX: 0,
  panY: 0,
};

const worker = new Worker("worker.js");

function setStatus(txt) {
  $("statusBar").textContent = txt;
}

function applyLang(l) {
  state.lang = l;
  document.documentElement.lang = l;
  document.querySelectorAll("[data-en]").forEach((el) => {
    el.textContent = el.getAttribute(l === "es" ? "data-es" : "data-en");
  });
  $("btnLang").textContent = l === "es" ? "EN" : "ES";
}

function readConfig() {
  const views = [];
  if ($("vTop").checked) views.push("top");
  if ($("vFront").checked) views.push("front");
  if ($("vRight").checked) views.push("right");
  if ($("vLeft").checked) views.push("left");
  if ($("vIso").checked) views.push("iso");
  return {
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
    explodedEnabled: $("chkExploded").checked,
    explodedPct: parseInt($("rngExpPct").value, 10) || 100,
    showBalloons: $("chkBalloons").checked,
    showBom: $("chkBom").checked,
    bom: state.bom,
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
  setStatus(state.lang === "es" ? "Proyectando vistas..." : "Projecting views...");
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

worker.onmessage = (ev) => {
  const msg = ev.data;
  if (msg.type === "status") {
    setStatus(msg.message);
  } else if (msg.type === "loaded") {
    state.modelLoaded = true;
    state.meta.name = msg.name;
    state.meta.triCount = msg.triCount;
    state.meta.partCount = msg.partCount || 1;
    state.bom = msg.bom || [];
    $("filePill").textContent = msg.name;
  } else if (msg.type === "projected") {
    state.meta = { name: msg.name, triCount: msg.triCount, partCount: msg.partCount || 1, dims: msg.dims };
    state.bom = msg.bom || state.bom;
    state.views = msg.views;
    const isFirst = !state.layout;
    rebuildSheet(isFirst);
  } else if (msg.type === "error") {
    setStatus(`Error: ${msg.message}`);
    alert(msg.message);
  }
};

async function loadFile(file) {
  if (!file) return;
  state.layout = null;
  state.rot = { x: 0, y: 0, z: 0 };
  $("lblRotX").textContent = "0°";
  $("lblRotY").textContent = "0°";
  $("lblRotZ").textContent = "0°";
  setStatus(state.lang === "es" ? `Cargando ${file.name}...` : `Loading ${file.name}...`);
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
  setStatus(state.lang === "es" ? "Generando ensamble de ejemplo..." : "Generating 3-part demo assembly...");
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

// Pointer pan + wheel zoom + 2-finger pinch-to-zoom (Android/iOS)
const pointers = new Map();
let lastPinchDist = 0;
let lastPan = null;

vp.addEventListener("pointerdown", (e) => {
  if (e.target.closest("button, input, select, a")) return;
  vp.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (pointers.size === 1) {
    lastPan = { x: e.clientX, y: e.clientY };
  } else if (pointers.size === 2) {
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

// Sidebar parameter bindings
const projIds = ["vTop", "vFront", "vRight", "vLeft", "vIso", "selUp", "selFileUnit", "chkShaded", "chkExploded"];
projIds.forEach((id) => $(id).addEventListener("change", requestProjection));
$("rngCrease").addEventListener("input", () => { $("lblCrease").textContent = `${$("rngCrease").value}°`; });
$("rngCrease").addEventListener("change", requestProjection);
$("rngExpPct").addEventListener("input", () => { $("lblExpPct").textContent = `${$("rngExpPct").value}%`; });
$("rngExpPct").addEventListener("change", requestProjection);

const layoutIds = ["selStandard", "selScale", "selPaper", "selOrient", "selTheme", "selDimUnit", "chkGrid", "chkDims", "chkCal", "chkBalloons", "chkBom", "selTbStyle"];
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
$("btnLang").addEventListener("click", () => applyLang(state.lang === "es" ? "en" : "es"));
applyLang(state.lang);

// Export menu
$("btnExport").addEventListener("click", (e) => {
  e.stopPropagation();
  $("exportMenu").classList.toggle("open");
});
document.addEventListener("click", () => $("exportMenu").classList.remove("open"));

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2500);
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
  window.print();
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

$("actPng").addEventListener("click", () => {
  if (!state.svgText || !state.layout) return;
  const dpi = 300;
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
    canvas.toBlob((pngBlob) => {
      const stem = (state.meta.name || "blueprint").replace(/\.[^.]+$/, "");
      downloadBlob(pngBlob, `${stem}_300dpi.png`);
    }, "image/png");
  };
  img.src = url;
});

// PWA Registration & Android Install CTA
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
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
