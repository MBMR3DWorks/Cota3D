/* Cota3D Lite — Client-Side 3D CAD (STEP/IGES/BREP via occt-import-js WASM) & Mesh (STL/OBJ/3MF) Projection Worker */
"use strict";

let currentModel = null; // { name, kind, parts: [{ name, rawPos, colorRgb, itemNo }], bom: [{ itemNo, name, quantity }], triCount }
let occtPromise = null;

const OCCT_CDN = "https://cdn.jsdelivr.net/npm/occt-import-js@0.0.23/dist/";
const UNIT_SCALE = { mm: 1.0, cm: 10.0, m: 1000.0, in: 25.4 };

const PART_PALETTE = [
  [120, 155, 196],
  [146, 178, 146],
  [196, 168, 120],
  [168, 142, 188],
  [130, 178, 188],
  [196, 140, 140],
];

const VIEW_BASIS = {
  top:   { label: "PLANTA (TOP)",        u: [1, 0, 0],  v: [0, 1, 0],  d: [0, 0, 1] },
  front: { label: "FRENTE (FRONT)",      u: [1, 0, 0],  v: [0, 0, 1],  d: [0, -1, 0] },
  right: { label: "PERFIL DER. (RIGHT)", u: [0, 1, 0],  v: [0, 0, 1],  d: [1, 0, 0] },
  left:  { label: "PERFIL IZQ. (LEFT)",  u: [0, -1, 0], v: [0, 0, 1],  d: [-1, 0, 0] },
  iso:   {
    label: "ISOMÉTRICA (ISO)",
    u: [0.70710678, 0.70710678, 0.0],
    v: [-0.40824829, 0.40824829, 0.81649658],
    d: [0.57735027, -0.57735027, 0.57735027],
  },
};

async function getOcct() {
  if (!occtPromise) {
    occtPromise = (async () => {
      self.postMessage({ type: "status", message: "Cargando motor CAD OpenCASCADE (WASM ~3 MB)..." });
      importScripts(OCCT_CDN + "occt-import-js.js");
      return await occtimportjs({
        locateFile: (fname) => OCCT_CDN + fname,
      });
    })();
  }
  return occtPromise;
}

async function parseCAD(buffer, ext, fallbackName) {
  const occt = await getOcct();
  const fileBytes = new Uint8Array(buffer);
  const params = {
    linearUnit: "millimeter",
    linearDeflectionType: "bounding_box_ratio",
    linearDeflection: 0.0025,
    angularDeflection: 0.35,
  };
  let res;
  if (ext === "iges" || ext === "igs") {
    res = occt.ReadIgesFile(fileBytes, params);
  } else if (ext === "brep") {
    res = occt.ReadBrepFile(fileBytes, params);
  } else {
    res = occt.ReadStepFile(fileBytes, params);
  }
  if (!res || !res.success || !res.meshes || !res.meshes.length) {
    throw new Error("No se pudo leer geometría válida del archivo CAD.");
  }
  const parts = [];
  for (let mi = 0; mi < res.meshes.length; mi++) {
    const m = res.meshes[mi];
    const posArr = m.attributes && m.attributes.position && m.attributes.position.array;
    const idxArr = m.index && m.index.array;
    if (!posArr || !idxArr || idxArr.length < 3) continue;
    const triCount = Math.floor(idxArr.length / 3);
    const flat = new Float32Array(triCount * 9);
    for (let t = 0; t < triCount; t++) {
      const i0 = idxArr[t * 3] * 3;
      const i1 = idxArr[t * 3 + 1] * 3;
      const i2 = idxArr[t * 3 + 2] * 3;
      const o = t * 9;
      flat[o] = posArr[i0];     flat[o + 1] = posArr[i0 + 1]; flat[o + 2] = posArr[i0 + 2];
      flat[o + 3] = posArr[i1]; flat[o + 4] = posArr[i1 + 1]; flat[o + 5] = posArr[i1 + 2];
      flat[o + 6] = posArr[i2]; flat[o + 7] = posArr[i2 + 1]; flat[o + 8] = posArr[i2 + 2];
    }
    let col = null;
    if (Array.isArray(m.color) && m.color.length >= 3) {
      col = [
        Math.round(Math.max(0, Math.min(1, m.color[0])) * 255),
        Math.round(Math.max(0, Math.min(1, m.color[1])) * 255),
        Math.round(Math.max(0, Math.min(1, m.color[2])) * 255),
      ];
    }
    const nm = (m.name && String(m.name).trim()) || `${fallbackName.replace(/\.[^.]+$/, "")}_${mi + 1}`;
    parts.push({ name: nm, rawPos: flat, colorRgb: col });
  }
  if (!parts.length) throw new Error("El archivo CAD no contiene sólidos triangulables.");
  return parts;
}

function parseSTL(buffer, fallbackName) {
  const bytes = new Uint8Array(buffer);
  const view = new DataView(buffer);
  let isBinary = false;
  if (bytes.byteLength >= 84) {
    const triCount = view.getUint32(80, true);
    if (84 + triCount * 50 === bytes.byteLength && triCount > 0) isBinary = true;
  }
  let pos;
  if (isBinary) {
    const triCount = view.getUint32(80, true);
    pos = new Float32Array(triCount * 9);
    let off = 84;
    for (let i = 0; i < triCount; i++) {
      off += 12;
      const base = i * 9;
      for (let k = 0; k < 9; k++) { pos[base + k] = view.getFloat32(off, true); off += 4; }
      off += 2;
    }
  } else {
    const text = new TextDecoder("utf-8").decode(bytes);
    const verts = [];
    const re = /vertex\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)/g;
    let m;
    while ((m = re.exec(text)) !== null) verts.push(parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]));
    pos = new Float32Array(verts.slice(0, Math.floor(verts.length / 9) * 9));
  }
  return [{ name: fallbackName.replace(/\.[^.]+$/, ""), rawPos: pos, colorRgb: null }];
}

function parseOBJ(buffer, fallbackName) {
  const text = new TextDecoder("utf-8").decode(new Uint8Array(buffer));
  const vList = [];
  const groups = new Map();
  let curName = fallbackName.replace(/\.[^.]+$/, "");
  const getBuf = (nm) => {
    if (!groups.has(nm)) groups.set(nm, []);
    return groups.get(nm);
  };
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line || line.charCodeAt(0) === 35) continue;
    if (line.startsWith("o ") || line.startsWith("g ")) {
      const nm = line.slice(2).trim();
      if (nm) curName = nm;
    } else if (line.startsWith("v ")) {
      const p = line.split(/\s+/);
      if (p.length >= 4) vList.push(parseFloat(p[1]), parseFloat(p[2]), parseFloat(p[3]));
    } else if (line.startsWith("f ")) {
      const p = line.split(/\s+/);
      const idxs = [];
      const nVerts = vList.length / 3;
      for (let j = 1; j < p.length; j++) {
        const raw = parseInt(p[j].split("/")[0], 10);
        if (!Number.isFinite(raw) || raw === 0) continue;
        const idx = raw > 0 ? raw - 1 : nVerts + raw;
        if (idx >= 0 && idx < nVerts) idxs.push(idx);
      }
      const out = getBuf(curName);
      for (let j = 1; j + 1 < idxs.length; j++) {
        const i0 = idxs[0] * 3, i1 = idxs[j] * 3, i2 = idxs[j + 1] * 3;
        out.push(
          vList[i0], vList[i0 + 1], vList[i0 + 2],
          vList[i1], vList[i1 + 1], vList[i1 + 2],
          vList[i2], vList[i2 + 1], vList[i2 + 2]
        );
      }
    }
  }
  const parts = [];
  for (const [nm, arr] of groups.entries()) {
    if (arr.length >= 9) parts.push({ name: nm, rawPos: new Float32Array(arr), colorRgb: null });
  }
  return parts;
}

async function inflateRaw(u8) {
  if (typeof DecompressionStream === "undefined") {
    throw new Error("Este navegador no soporta DecompressionStream para .3MF.");
  }
  const ds = new DecompressionStream("deflate-raw");
  const writer = ds.writable.getWriter();
  writer.write(u8);
  writer.close();
  const ab = await new Response(ds.readable).arrayBuffer();
  return new Uint8Array(ab);
}

async function parse3MF(buffer, fallbackName) {
  const view = new DataView(buffer);
  const bytes = new Uint8Array(buffer);
  let eocd = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65558); i--) {
    if (view.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error("Archivo .3MF inválido (no es un ZIP válido).");
  const cdEntries = view.getUint16(eocd + 10, true);
  let cdOff = view.getUint32(eocd + 16, true);
  const decoder = new TextDecoder("utf-8");
  const parts = [];
  let pIdx = 1;

  for (let e = 0; e < cdEntries; e++) {
    if (view.getUint32(cdOff, true) !== 0x02014b50) break;
    const method = view.getUint16(cdOff + 10, true);
    const compSize = view.getUint32(cdOff + 20, true);
    const nameLen = view.getUint16(cdOff + 28, true);
    const extraLen = view.getUint16(cdOff + 30, true);
    const commentLen = view.getUint16(cdOff + 32, true);
    const lfhOff = view.getUint32(cdOff + 42, true);
    const fname = decoder.decode(bytes.subarray(cdOff + 46, cdOff + 46 + nameLen));
    cdOff += 46 + nameLen + extraLen + commentLen;
    if (!fname.toLowerCase().endsWith(".model")) continue;

    const lNameLen = view.getUint16(lfhOff + 26, true);
    const lExtraLen = view.getUint16(lfhOff + 28, true);
    const dataStart = lfhOff + 30 + lNameLen + lExtraLen;
    const rawSlice = bytes.subarray(dataStart, dataStart + compSize);
    const xmlBytes = method === 0 ? rawSlice : method === 8 ? await inflateRaw(rawSlice) : null;
    if (!xmlBytes) continue;
    const xml = decoder.decode(xmlBytes);

    const objRe = /<object\b([^>]*)>([\s\S]*?)<\/object>/gi;
    let om;
    while ((om = objRe.exec(xml)) !== null) {
      const attrs = om[1];
      const body = om[2];
      const nmM = /\bname="([^"]+)"/i.exec(attrs);
      const nm = (nmM && nmM[1].trim()) || `${fallbackName.replace(/\.[^.]+$/, "")}_${pIdx}`;
      const meshM = /<mesh\b[^>]*>([\s\S]*?)<\/mesh>/i.exec(body);
      if (!meshM) continue;
      const block = meshM[1];
      const vList = [];
      const vRe = /<vertex\b[^>]*\bx="([^"]+)"[^>]*\by="([^"]+)"[^>]*\bz="([^"]+)"/gi;
      let vm;
      while ((vm = vRe.exec(block)) !== null) vList.push(parseFloat(vm[1]), parseFloat(vm[2]), parseFloat(vm[3]));
      const out = [];
      const tRe = /<triangle\b[^>]*\bv1="(\d+)"[^>]*\bv2="(\d+)"[^>]*\bv3="(\d+)"/gi;
      let tm;
      const nV = vList.length / 3;
      while ((tm = tRe.exec(block)) !== null) {
        const a = parseInt(tm[1], 10), b = parseInt(tm[2], 10), c = parseInt(tm[3], 10);
        if (a < nV && b < nV && c < nV) {
          out.push(
            vList[a * 3], vList[a * 3 + 1], vList[a * 3 + 2],
            vList[b * 3], vList[b * 3 + 1], vList[b * 3 + 2],
            vList[c * 3], vList[c * 3 + 1], vList[c * 3 + 2]
          );
        }
      }
      if (out.length >= 9) {
        parts.push({ name: nm, rawPos: new Float32Array(out), colorRgb: null });
        pIdx++;
      }
    }
  }
  return parts;
}

function generateDemoAssembly() {
  function boxTris(x0, y0, z0, x1, y1, z1, sub = 4) {
    const out = [];
    const addQuad = (p00, p10, p11, p01) => {
      out.push(...p00, ...p10, ...p11, ...p00, ...p11, ...p01);
    };
    const lerp3 = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
    const addFace = (a, b, c, d) => {
      for (let i = 0; i < sub; i++) {
        const u0 = i / sub, u1 = (i + 1) / sub;
        for (let j = 0; j < sub; j++) {
          const v0 = j / sub, v1 = (j + 1) / sub;
          const bilerp = (u, v) => lerp3(lerp3(a, b, u), lerp3(d, c, u), v);
          addQuad(bilerp(u0, v0), bilerp(u1, v0), bilerp(u1, v1), bilerp(u0, v1));
        }
      }
    };
    const p = [
      [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
      [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
    ];
    addFace(p[0], p[3], p[2], p[1]); // bottom (-Z)
    addFace(p[4], p[5], p[6], p[7]); // top (+Z)
    addFace(p[0], p[1], p[5], p[4]); // front (-Y)
    addFace(p[2], p[3], p[7], p[6]); // back (+Y)
    addFace(p[0], p[4], p[7], p[3]); // left (-X)
    addFace(p[1], p[2], p[6], p[5]); // right (+X)
    return new Float32Array(out);
  }
  // 3-part demo assembly (Base + Top Cover + Center Bushing) so Exploded + BOM work in 1 tap!
  return [
    { name: "Base_Mount", rawPos: boxTris(0, 0, 0, 72, 46, 12, 4), colorRgb: [120, 155, 196] },
    { name: "Top_Cover", rawPos: boxTris(6, 5, 12, 66, 41, 18, 4), colorRgb: [146, 178, 146] },
    { name: "Center_Bushing", rawPos: boxTris(26, 15, 18, 46, 31, 30, 3), colorRgb: [196, 168, 120] },
  ];
}

function assignBom(parts) {
  const byName = new Map();
  const bom = [];
  for (let i = 0; i < parts.length; i++) {
    const p = parts[i];
    const key = p.name.trim() || `Pieza_${i + 1}`;
    let entry = byName.get(key);
    if (!entry) {
      entry = { itemNo: bom.length + 1, name: key, quantity: 0 };
      byName.set(key, entry);
      bom.push(entry);
    }
    entry.quantity += 1;
    p.itemNo = entry.itemNo;
    if (!p.colorRgb) {
      p.colorRgb = PART_PALETTE[(entry.itemNo - 1) % PART_PALETTE.length];
    }
  }
  return bom;
}

function transformParts(parts, opts) {
  const scale = UNIT_SCALE[opts.unit] || 1.0;
  const yUp = opts.upAxis === "Y";
  const rx = ((opts.rotX || 0) * Math.PI) / 180;
  const ry = ((opts.rotY || 0) * Math.PI) / 180;
  const rz = ((opts.rotZ || 0) * Math.PI) / 180;
  const cx = Math.cos(rx), sx = Math.sin(rx);
  const cy = Math.cos(ry), sy = Math.sin(ry);
  const cz = Math.cos(rz), sz = Math.sin(rz);

  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;

  const transformed = parts.map((p) => {
    const raw = p.rawPos;
    const out = new Float32Array(raw.length);
    for (let i = 0; i < raw.length; i += 3) {
      let x = raw[i] * scale;
      let y = raw[i + 1] * scale;
      let z = raw[i + 2] * scale;
      if (yUp) { const ty = y; y = -z; z = ty; }
      if (rx) { const ty = y * cx - z * sx; const tz = y * sx + z * cx; y = ty; z = tz; }
      if (ry) { const tx = x * cy + z * sy; const tz = -x * sy + z * cy; x = tx; z = tz; }
      if (rz) { const tx = x * cz - y * sz; const ty = x * sz + y * cz; x = tx; y = ty; }
      out[i] = x; out[i + 1] = y; out[i + 2] = z;
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
      if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
    }
    return { name: p.name, itemNo: p.itemNo, colorRgb: p.colorRgb, pos: out };
  });

  for (const tp of transformed) {
    const a = tp.pos;
    let pMinX = Infinity, pMinY = Infinity, pMinZ = Infinity;
    let pMaxX = -Infinity, pMaxY = -Infinity, pMaxZ = -Infinity;
    for (let i = 0; i < a.length; i += 3) {
      a[i] -= minX; a[i + 1] -= minY; a[i + 2] -= minZ;
      if (a[i] < pMinX) pMinX = a[i]; if (a[i] > pMaxX) pMaxX = a[i];
      if (a[i + 1] < pMinY) pMinY = a[i + 1]; if (a[i + 1] > pMaxY) pMaxY = a[i + 1];
      if (a[i + 2] < pMinZ) pMinZ = a[i + 2]; if (a[i + 2] > pMaxZ) pMaxZ = a[i + 2];
    }
    tp.bbox = [pMinX, pMinY, pMinZ, pMaxX, pMaxY, pMaxZ];
    tp.center = [0.5 * (pMinX + pMaxX), 0.5 * (pMinY + pMaxY), 0.5 * (pMinZ + pMaxZ)];
  }
  return {
    parts: transformed,
    dims: [maxX - minX, maxY - minY, maxZ - minZ],
  };
}

function buildEdgeTopology(pos) {
  const triCount = pos.length / 9;
  const normals = new Float32Array(triCount * 3);
  const edgeMap = new Map();
  const edges = [];
  const qKey = (x, y, z) => `${Math.round(x * 100)},${Math.round(y * 100)},${Math.round(z * 100)}`;

  for (let t = 0; t < triCount; t++) {
    const b = t * 9;
    const x0 = pos[b], y0 = pos[b + 1], z0 = pos[b + 2];
    const x1 = pos[b + 3], y1 = pos[b + 4], z1 = pos[b + 5];
    const x2 = pos[b + 6], y2 = pos[b + 7], z2 = pos[b + 8];
    const ux = x1 - x0, uy = y1 - y0, uz = z1 - z0;
    const vx = x2 - x0, vy = y2 - y0, vz = z2 - z0;
    let nx = uy * vz - uz * vy;
    let ny = uz * vx - ux * vz;
    let nz = ux * vy - uy * vx;
    const nl = Math.hypot(nx, ny, nz);
    if (nl > 1e-9) { nx /= nl; ny /= nl; nz /= nl; }
    normals[t * 3] = nx; normals[t * 3 + 1] = ny; normals[t * 3 + 2] = nz;

    const k0 = qKey(x0, y0, z0), k1 = qKey(x1, y1, z1), k2 = qKey(x2, y2, z2);
    const pairs = [
      [k0, k1, x0, y0, z0, x1, y1, z1],
      [k1, k2, x1, y1, z1, x2, y2, z2],
      [k2, k0, x2, y2, z2, x0, y0, z0],
    ];
    for (let e = 0; e < 3; e++) {
      const [ka, kb, ax, ay, az, bx, by, bz] = pairs[e];
      if (ka === kb) continue;
      const key = ka < kb ? `${ka}|${kb}` : `${kb}|${ka}`;
      const existing = edgeMap.get(key);
      if (existing === undefined) {
        edgeMap.set(key, edges.length);
        edges.push([ax, ay, az, bx, by, bz, t, -1]);
      } else if (edges[existing][7] === -1) {
        edges[existing][7] = t;
      }
    }
  }
  return { normals, edges, triCount };
}

function projectPartsList(partsWithOffsets, viewName, label, creaseDeg, withShading) {
  const basis = VIEW_BASIS[viewName];
  const [ux, uy, uz] = basis.u;
  const [vx, vy, vz] = basis.v;
  const [dx, dy, dz] = basis.d;
  const cosThresh = Math.cos((creaseDeg * Math.PI) / 180);

  const segs = [];
  const hiddenSegs = [];
  const candEdges = [];
  const shadedItems = [];
  const partAnchors = [];
  const trailSegs = [];
  let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
  let zmin = Infinity, zmax = -Infinity;
  const totalTris = partsWithOffsets.reduce((s, p) => s + p.pos.length / 9, 0);
  const doShade = withShading && (viewName === "iso") && totalTris <= 22000;
  const lx = 0.45, ly = -0.35, lz = 0.82;

  for (const item of partsWithOffsets) {
    const { pos, shift, topo, itemNo, colorRgb, center } = item;
    const [sx, sy, sz] = shift;
    const { normals, edges, triCount } = topo;

    let pMinU = Infinity, pMaxU = -Infinity, pMinV = Infinity, pMaxV = -Infinity;
    for (let i = 0; i < pos.length; i += 3) {
      const x = pos[i] + sx, y = pos[i + 1] + sy, z = pos[i + 2] + sz;
      const pu = x * ux + y * uy + z * uz;
      const pv = x * vx + y * vy + z * vz;
      const pd = x * dx + y * dy + z * dz;
      if (pu < xmin) xmin = pu; if (pu > xmax) xmax = pu;
      if (pv < ymin) ymin = pv; if (pv > ymax) ymax = pv;
      if (pd < zmin) zmin = pd; if (pd > zmax) zmax = pd;
      if (pu < pMinU) pMinU = pu; if (pu > pMaxU) pMaxU = pu;
      if (pv < pMinV) pMinV = pv; if (pv > pMaxV) pMaxV = pv;
    }

    if (Math.hypot(sx, sy, sz) > 0.5) {
      const c0u = center[0] * ux + center[1] * uy + center[2] * uz;
      const c0v = center[0] * vx + center[1] * vy + center[2] * vz;
      const c1u = (center[0] + sx) * ux + (center[1] + sy) * uy + (center[2] + sz) * uz;
      const c1v = (center[0] + sx) * vx + (center[1] + sy) * vy + (center[2] + sz) * vz;
      trailSegs.push(c0u, c0v, c1u, c1v);
    }

    partAnchors.push({
      itemNo,
      ax: 0.5 * (pMinU + pMaxU),
      ay: 0.5 * (pMinV + pMaxV),
      rx0: pMinU, ry0: pMinV, rx1: pMaxU, ry1: pMaxV,
    });

    for (let i = 0; i < edges.length; i++) {
      const [ax, ay, az, bx, by, bz, t1, t2] = edges[i];
      let keep = false;
      let isHidden = false;
      const n1x = normals[t1 * 3], n1y = normals[t1 * 3 + 1], n1z = normals[t1 * 3 + 2];
      const d1 = n1x * dx + n1y * dy + n1z * dz;
      if (t2 === -1) {
        keep = true;
        isHidden = d1 < -1e-4;
      } else {
        const n2x = normals[t2 * 3], n2y = normals[t2 * 3 + 1], n2z = normals[t2 * 3 + 2];
        const d2 = n2x * dx + n2y * dy + n2z * dz;
        if (n1x * n2x + n1y * n2y + n1z * n2z < cosThresh) {
          keep = true;
          isHidden = d1 < -1e-4 && d2 < -1e-4;
        } else if ((d1 >= 0 && d2 < 0) || (d1 < 0 && d2 >= 0)) {
          keep = true;
          isHidden = false;
        }
      }
      if (!keep) continue;
      const x1 = ax + sx, y1 = ay + sy, z1 = az + sz;
      const x2 = bx + sx, y2 = by + sy, z2 = bz + sz;
      const u1 = x1 * ux + y1 * uy + z1 * uz;
      const v1 = x1 * vx + y1 * vy + z1 * vz;
      const u2 = x2 * ux + y2 * uy + z2 * uz;
      const v2 = x2 * vx + y2 * vy + z2 * vz;
      if (Math.hypot(u2 - u1, v2 - v1) < 0.02) continue;
      const pd1 = x1 * dx + y1 * dy + z1 * dz;
      const pd2 = x2 * dx + y2 * dy + z2 * dz;
      candEdges.push(u1, v1, pd1, u2, v2, pd2, isHidden ? 1 : 0);
    }

    if (doShade) {
      const [cr, cg, cb] = colorRgb || [140, 175, 212];
      for (let t = 0; t < triCount; t++) {
        const nx = normals[t * 3], ny = normals[t * 3 + 1], nz = normals[t * 3 + 2];
        if (nx * dx + ny * dy + nz * dz <= -0.02) continue;
        const b = t * 9;
        const x0 = pos[b] + sx, y0 = pos[b + 1] + sy, z0 = pos[b + 2] + sz;
        const x1 = pos[b + 3] + sx, y1 = pos[b + 4] + sy, z1 = pos[b + 5] + sz;
        const x2 = pos[b + 6] + sx, y2 = pos[b + 7] + sy, z2 = pos[b + 8] + sz;
        const depth = ((x0 + x1 + x2) * dx + (y0 + y1 + y2) * dy + (z0 + z1 + z2) * dz) / 3.0;
        const shade = Math.max(0.32, Math.min(1.0, 0.44 + 0.56 * Math.max(0, nx * lx + ny * ly + nz * lz)));
        shadedItems.push([
          depth,
          x0 * ux + y0 * uy + z0 * uz, x0 * vx + y0 * vy + z0 * vz,
          x1 * ux + y1 * uy + z1 * uz, x1 * vx + y1 * vy + z1 * vz,
          x2 * ux + y2 * uy + z2 * uz, x2 * vx + y2 * vy + z2 * vz,
          Math.round(cr * shade), Math.round(cg * shade), Math.round(cb * shade),
        ]);
      }
    }
  }

  // Fast software Z-buffer HLR: separates internal/occluded edges from front visible edges
  const useZBuf = totalTris <= 45000 && xmax > xmin + 1e-4 && ymax > ymin + 1e-4 && candEdges.length > 0;
  let zbuf = null;
  const ZRES = 320;
  let zScale = 1.0, zOffU = 0.0, zOffV = 0.0, zEps = 0.25;
  if (useZBuf) {
    zbuf = new Float32Array(ZRES * ZRES);
    zbuf.fill(-1e30);
    const span = Math.max(xmax - xmin, ymax - ymin);
    zScale = (ZRES - 4) / span;
    zOffU = 2.0 - xmin * zScale;
    zOffV = 2.0 - ymin * zScale;
    zEps = Math.max(0.28, (zmax - zmin) * 0.015);

    for (const item of partsWithOffsets) {
      const { pos, shift } = item;
      const [sx, sy, sz] = shift;
      for (let b = 0; b < pos.length; b += 9) {
        const x0 = pos[b] + sx, y0 = pos[b + 1] + sy, z0 = pos[b + 2] + sz;
        const x1 = pos[b + 3] + sx, y1 = pos[b + 4] + sy, z1 = pos[b + 5] + sz;
        const x2 = pos[b + 6] + sx, y2 = pos[b + 7] + sy, z2 = pos[b + 8] + sz;
        const pu0 = (x0 * ux + y0 * uy + z0 * uz) * zScale + zOffU;
        const pv0 = (x0 * vx + y0 * vy + z0 * vz) * zScale + zOffV;
        const pd0 = x0 * dx + y0 * dy + z0 * dz;
        const pu1 = (x1 * ux + y1 * uy + z1 * uz) * zScale + zOffU;
        const pv1 = (x1 * vx + y1 * vy + z1 * vz) * zScale + zOffV;
        const pd1 = x1 * dx + y1 * dy + z1 * dz;
        const pu2 = (x2 * ux + y2 * uy + z2 * uz) * zScale + zOffU;
        const pv2 = (x2 * vx + y2 * vy + z2 * vz) * zScale + zOffV;
        const pd2 = x2 * dx + y2 * dy + z2 * dz;

        const area = (pu1 - pu0) * (pv2 - pv0) - (pv1 - pv0) * (pu2 - pu0);
        if (Math.abs(area) < 1e-4) continue;
        const invArea = 1.0 / area;
        const minPx = Math.max(0, Math.floor(Math.min(pu0, pu1, pu2)));
        const maxPx = Math.min(ZRES - 1, Math.ceil(Math.max(pu0, pu1, pu2)));
        const minPy = Math.max(0, Math.floor(Math.min(pv0, pv1, pv2)));
        const maxPy = Math.min(ZRES - 1, Math.ceil(Math.max(pv0, pv1, pv2)));

        for (let py = minPy; py <= maxPy; py++) {
          const cy = py + 0.5;
          const rowOff = py * ZRES;
          for (let px = minPx; px <= maxPx; px++) {
            const cx = px + 0.5;
            const w0 = ((pu1 - cx) * (pv2 - cy) - (pv1 - cy) * (pu2 - cx)) * invArea;
            const w1 = ((pu2 - cx) * (pv0 - cy) - (pv2 - cy) * (pu0 - cx)) * invArea;
            const w2 = 1.0 - w0 - w1;
            if (w0 >= -1e-4 && w1 >= -1e-4 && w2 >= -1e-4) {
              const pz = w0 * pd0 + w1 * pd1 + w2 * pd2;
              const idx = rowOff + px;
              if (pz > zbuf[idx]) zbuf[idx] = pz;
            }
          }
        }
      }
    }
  }

  for (let i = 0; i < candEdges.length; i += 7) {
    const u1 = candEdges[i], v1 = candEdges[i + 1], pd1 = candEdges[i + 2];
    const u2 = candEdges[i + 3], v2 = candEdges[i + 4], pd2 = candEdges[i + 5];
    let isHidden = candEdges[i + 6] === 1;
    if (!isHidden && zbuf) {
      let occ = 0;
      for (const t of [0.25, 0.5, 0.75]) {
        const su = u1 + (u2 - u1) * t;
        const sv = v1 + (v2 - v1) * t;
        const sz = pd1 + (pd2 - pd1) * t;
        const px = Math.max(1, Math.min(ZRES - 2, Math.round(su * zScale + zOffU)));
        const py = Math.max(1, Math.min(ZRES - 2, Math.round(sv * zScale + zOffV)));
        // Minimum Z in 3x3 neighborhood: guarantees silhouette & front crease edges stay visible
        let minNeighZ = 1e30;
        for (let oy = -1; oy <= 1; oy++) {
          const r = (py + oy) * ZRES;
          for (let ox = -1; ox <= 1; ox++) {
            const zv = zbuf[r + px + ox];
            if (zv < minNeighZ) minNeighZ = zv;
          }
        }
        if (minNeighZ > sz + zEps) occ++;
      }
      if (occ === 3) isHidden = true;
    }
    if (isHidden) hiddenSegs.push(u1, v1, u2, v2);
    else segs.push(u1, v1, u2, v2);
  }

  let shadedTris = null;
  if (doShade && shadedItems.length) {
    shadedItems.sort((a, b) => a[0] - b[0]);
    shadedTris = new Float32Array(shadedItems.length * 9);
    for (let i = 0; i < shadedItems.length; i++) {
      const it = shadedItems[i], o = i * 9;
      shadedTris[o] = it[1]; shadedTris[o + 1] = it[2];
      shadedTris[o + 2] = it[3]; shadedTris[o + 3] = it[4];
      shadedTris[o + 4] = it[5]; shadedTris[o + 5] = it[6];
      shadedTris[o + 6] = it[7]; shadedTris[o + 7] = it[8]; shadedTris[o + 8] = it[9];
    }
  }

  return {
    name: label.startsWith("VISTA EXPLOTADA") ? "exploded" : viewName,
    label,
    xmin, xmax, ymin, ymax,
    width: Math.max(0, xmax - xmin),
    height: Math.max(0, ymax - ymin),
    segs: new Float32Array(segs),
    hiddenSegs: new Float32Array(hiddenSegs),
    trailSegs: new Float32Array(trailSegs),
    shadedTris,
    partAnchors,
  };
}

function computeExplodedShifts(parts, dims, factor) {
  if (parts.length <= 1 || factor <= 0.01) {
    return parts.map(() => [0, 0, 0]);
  }
  // Global assembly centroid
  const gcx = dims[0] * 0.5, gcy = dims[1] * 0.5, gcz = dims[2] * 0.5;
  const diag = Math.max(10, Math.hypot(dims[0], dims[1], dims[2]));
  // Anchor largest part near origin and push others outward along dominant axis
  let maxVol = -1, baseIdx = 0;
  for (let i = 0; i < parts.length; i++) {
    const b = parts[i].bbox;
    const vol = (b[3] - b[0]) * (b[4] - b[1]) * (b[5] - b[2]);
    if (vol > maxVol) { maxVol = vol; baseIdx = i; }
  }
  const bc = parts[baseIdx].center;
  return parts.map((p, i) => {
    if (i === baseIdx) return [0, 0, 0];
    let vx = p.center[0] - bc[0];
    let vy = p.center[1] - bc[1];
    let vz = p.center[2] - bc[2];
    let n = Math.hypot(vx, vy, vz);
    if (n < 1e-3) {
      vx = p.center[0] - gcx; vy = p.center[1] - gcy; vz = p.center[2] - gcz;
      n = Math.hypot(vx, vy, vz);
    }
    if (n < 1e-3) { vz = 1.0; n = 1.0; }
    // Snap cleanly to dominant axis if strongly aligned (Smart Auto Explode!)
    const ax = Math.abs(vx), ay = Math.abs(vy), az = Math.abs(vz);
    const mx = Math.max(ax, ay, az);
    if (mx > 0.65 * n) {
      if (ax === mx) { vy = 0; vz = 0; vx = Math.sign(vx); }
      else if (ay === mx) { vx = 0; vz = 0; vy = Math.sign(vy); }
      else { vx = 0; vy = 0; vz = Math.sign(vz); }
    } else {
      vx /= n; vy /= n; vz /= n;
    }
    const dist = (0.32 * diag + 0.55 * n) * factor;
    return [vx * dist, vy * dist, vz * dist];
  });
}

self.onmessage = async (ev) => {
  const msg = ev.data;
  try {
    if (msg.type === "load") {
      let parts;
      const ext = (msg.name.split(".").pop() || "").toLowerCase();
      if (msg.demo) {
        parts = generateDemoAssembly();
      } else if (["step", "stp", "iges", "igs", "brep"].includes(ext)) {
        parts = await parseCAD(msg.buffer, ext, msg.name);
      } else if (ext === "stl") {
        parts = parseSTL(msg.buffer, msg.name);
      } else if (ext === "obj") {
        parts = parseOBJ(msg.buffer, msg.name);
      } else if (ext === "3mf") {
        parts = await parse3MF(msg.buffer, msg.name);
      } else {
        throw new Error(`Formato .${ext} no soportado (usá .STEP, .IGES, .STL, .OBJ o .3MF).`);
      }
      const bom = assignBom(parts);
      const triCount = parts.reduce((s, p) => s + p.rawPos.length / 9, 0);
      if (triCount < 1) throw new Error("El archivo 3D no contiene triángulos válidos.");
      const partsMeta = parts.map((p, idx) => ({ idx, name: p.name, itemNo: p.itemNo }));
      currentModel = { name: msg.name, parts, bom, triCount };
      self.postMessage({ type: "loaded", name: msg.name, triCount, partCount: parts.length, partsMeta, bom });
    }

    if (msg.type === "project" || (msg.type === "load" && msg.projectOpts)) {
      if (!currentModel) return;
      const opts = msg.projectOpts || msg.opts;
      const mask = Array.isArray(opts.enabledParts) && opts.enabledParts.length === currentModel.parts.length
        ? opts.enabledParts
        : null;
      const activeRawParts = mask ? currentModel.parts.filter((_, idx) => !!mask[idx]) : currentModel.parts;
      if (!activeRawParts.length) {
        self.postMessage({
          type: "projected",
          name: currentModel.name,
          triCount: 0,
          partCount: currentModel.parts.length,
          bom: [],
          dims: [0, 0, 0],
          views: {},
        });
        return;
      }
      const activeBom = assignBom(activeRawParts.map((p) => ({ ...p })));
      const { parts, dims } = transformParts(activeRawParts, opts);
      // Stamp active itemNo onto transformed parts
      for (let i = 0; i < parts.length; i++) {
        const match = activeBom.find((b) => b.name === (parts[i].name.trim() || `Pieza_${i + 1}`));
        if (match) parts[i].itemNo = match.itemNo;
      }
      const withTopo = parts.map((p) => ({ ...p, topo: buildEdgeTopology(p.pos), shift: [0, 0, 0] }));
      const activeTriCount = activeRawParts.reduce((s, p) => s + p.rawPos.length / 9, 0);
      const views = {};
      const transfers = [];
      for (const vName of opts.views) {
        if (!VIEW_BASIS[vName]) continue;
        const pv = projectPartsList(withTopo, vName, VIEW_BASIS[vName].label, opts.creaseDeg || 25, !!opts.shaded);
        views[vName] = pv;
        transfers.push(pv.segs.buffer, pv.hiddenSegs.buffer);
        if (pv.shadedTris) transfers.push(pv.shadedTris.buffer);
      }
      if (opts.explodedEnabled) {
        const pct = Math.max(0, Math.min(200, opts.explodedPct ?? 100));
        const shifts = computeExplodedShifts(parts, dims, pct / 100.0);
        const expList = withTopo.map((p, i) => ({ ...p, shift: shifts[i] }));
        const evView = projectPartsList(expList, "iso", `VISTA EXPLOTADA (${pct}%)`, opts.creaseDeg || 25, !!opts.shaded);
        evView.explodedPct = pct;
        views.exploded = evView;
        transfers.push(evView.segs.buffer, evView.hiddenSegs.buffer);
        if (evView.trailSegs) transfers.push(evView.trailSegs.buffer);
        if (evView.shadedTris) transfers.push(evView.shadedTris.buffer);
      }
      self.postMessage({
        type: "projected",
        name: currentModel.name,
        triCount: activeTriCount,
        partCount: currentModel.parts.length,
        bom: activeBom,
        dims,
        views,
      }, transfers);
    }
  } catch (err) {
    self.postMessage({ type: "error", message: String(err && err.message ? err.message : err) });
  }
};
