/* Cota3D Lite — Client-Side 3D Mesh Parser & Orthographic/ISO Projection Worker */
"use strict";

let currentModel = null; // { name, positions: Float32Array (9*N), triCount }

const UNIT_SCALE = { mm: 1.0, cm: 10.0, m: 1000.0, in: 25.4 };

const VIEW_BASIS = {
  top:   { label: "PLANTA (TOP)",       u: [1, 0, 0],  v: [0, 1, 0],  d: [0, 0, 1] },
  front: { label: "FRENTE (FRONT)",     u: [1, 0, 0],  v: [0, 0, 1],  d: [0, -1, 0] },
  right: { label: "PERFIL DER. (RIGHT)",u: [0, 1, 0],  v: [0, 0, 1],  d: [1, 0, 0] },
  left:  { label: "PERFIL IZQ. (LEFT)", u: [0, -1, 0], v: [0, 0, 1],  d: [-1, 0, 0] },
  iso:   {
    label: "ISOMÉTRICA (ISO)",
    u: [0.70710678, 0.70710678, 0.0],
    v: [-0.40824829, 0.40824829, 0.81649658],
    d: [0.57735027, -0.57735027, 0.57735027],
  },
};

function parseSTL(buffer) {
  const bytes = new Uint8Array(buffer);
  const view = new DataView(buffer);
  let isBinary = false;
  if (bytes.byteLength >= 84) {
    const triCount = view.getUint32(80, true);
    if (84 + triCount * 50 === bytes.byteLength && triCount > 0) {
      isBinary = true;
    }
  }
  if (isBinary) {
    const triCount = view.getUint32(80, true);
    const pos = new Float32Array(triCount * 9);
    let off = 84;
    for (let i = 0; i < triCount; i++) {
      off += 12; // skip normal
      const base = i * 9;
      for (let k = 0; k < 9; k++) {
        pos[base + k] = view.getFloat32(off, true);
        off += 4;
      }
      off += 2; // attribute byte count
    }
    return pos;
  }
  // ASCII STL fallback
  const text = new TextDecoder("utf-8").decode(bytes);
  const verts = [];
  const re = /vertex\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)/g;
  let m;
  while ((m = re.exec(text)) !== null) {
    verts.push(parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]));
  }
  const triCount = Math.floor(verts.length / 9);
  return new Float32Array(verts.slice(0, triCount * 9));
}

function parseOBJ(buffer) {
  const text = new TextDecoder("utf-8").decode(new Uint8Array(buffer));
  const vList = [];
  const out = [];
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line || line.charCodeAt(0) === 35) continue;
    if (line.startsWith("v ")) {
      const p = line.split(/\s+/);
      if (p.length >= 4) {
        vList.push(parseFloat(p[1]), parseFloat(p[2]), parseFloat(p[3]));
      }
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
  return new Float32Array(out);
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

async function parse3MF(buffer) {
  const view = new DataView(buffer);
  const bytes = new Uint8Array(buffer);
  // Find End of Central Directory (0x06054b50)
  let eocd = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65558); i--) {
    if (view.getUint32(i, true) === 0x06054b50) {
      eocd = i;
      break;
    }
  }
  if (eocd < 0) throw new Error("Archivo .3MF inválido (no es un ZIP válido).");
  const cdEntries = view.getUint16(eocd + 10, true);
  let cdOff = view.getUint32(eocd + 16, true);
  const decoder = new TextDecoder("utf-8");
  const out = [];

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

    // Extract per-<mesh> blocks
    const meshRe = /<mesh\b[^>]*>([\s\S]*?)<\/mesh>/gi;
    let mm;
    while ((mm = meshRe.exec(xml)) !== null) {
      const block = mm[1];
      const vList = [];
      const vRe = /<vertex\b[^>]*\bx="([^"]+)"[^>]*\by="([^"]+)"[^>]*\bz="([^"]+)"/gi;
      let vm;
      while ((vm = vRe.exec(block)) !== null) {
        vList.push(parseFloat(vm[1]), parseFloat(vm[2]), parseFloat(vm[3]));
      }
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
    }
  }
  return new Float32Array(out);
}

function generateDemoBracket() {
  // Parametric L-Bracket: 70 x 45 x 42 mm with base plate, vertical wall & gusset rib
  const tris = [];
  function addBox(x0, y0, z0, x1, y1, z1) {
    const p = [
      [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
      [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
    ];
    const f = [
      [0, 2, 1], [0, 3, 2], // bottom
      [4, 5, 6], [4, 6, 7], // top
      [0, 1, 5], [0, 5, 4], // front
      [2, 3, 7], [2, 7, 6], // back
      [0, 4, 7], [0, 7, 3], // left
      [1, 2, 6], [1, 6, 5], // right
    ];
    for (const [a, b, c] of f) {
      tris.push(...p[a], ...p[b], ...p[c]);
    }
  }
  // Base plate (70 x 45 x 8 mm)
  addBox(0, 0, 0, 70, 45, 8);
  // Vertical flange (10 x 45 x 42 mm)
  addBox(0, 0, 8, 10, 45, 42);
  // Top boss / pad on base (24 x 24 x 4 mm)
  addBox(34, 10.5, 8, 58, 34.5, 12);
  // Triangular reinforcement rib (center Y=19..26, X=10..34, Z=8..36)
  const yA = 19, yB = 26;
  const rP = [
    [10, yA, 8], [34, yA, 8], [10, yA, 36],
    [10, yB, 8], [34, yB, 8], [10, yB, 36],
  ];
  const rF = [
    [0, 1, 2], [3, 5, 4],
    [1, 4, 5], [1, 5, 2],
    [0, 2, 5], [0, 5, 3],
    [0, 3, 4], [0, 4, 1],
  ];
  for (const [a, b, c] of rF) {
    tris.push(...rP[a], ...rP[b], ...rP[c]);
  }
  return new Float32Array(tris);
}

function transformPositions(rawPos, opts) {
  const scale = UNIT_SCALE[opts.unit] || 1.0;
  const yUp = opts.upAxis === "Y";
  const rx = ((opts.rotX || 0) * Math.PI) / 180;
  const ry = ((opts.rotY || 0) * Math.PI) / 180;
  const rz = ((opts.rotZ || 0) * Math.PI) / 180;
  const cx = Math.cos(rx), sx = Math.sin(rx);
  const cy = Math.cos(ry), sy = Math.sin(ry);
  const cz = Math.cos(rz), sz = Math.sin(rz);

  const n = rawPos.length;
  const out = new Float32Array(n);
  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;

  for (let i = 0; i < n; i += 3) {
    let x = rawPos[i] * scale;
    let y = rawPos[i + 1] * scale;
    let z = rawPos[i + 2] * scale;
    if (yUp) {
      const ty = y;
      y = -z;
      z = ty;
    }
    if (rx) { const ty = y * cx - z * sx; const tz = y * sx + z * cx; y = ty; z = tz; }
    if (ry) { const tx = x * cy + z * sy; const tz = -x * sy + z * cy; x = tx; z = tz; }
    if (rz) { const tx = x * cz - y * sz; const ty = x * sz + y * cz; x = tx; y = ty; }
    out[i] = x; out[i + 1] = y; out[i + 2] = z;
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
    if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
  }

  // Re-center to origin [0..dim]
  for (let i = 0; i < n; i += 3) {
    out[i] -= minX;
    out[i + 1] -= minY;
    out[i + 2] -= minZ;
  }
  return {
    pos: out,
    dims: [maxX - minX, maxY - minY, maxZ - minZ],
  };
}

function buildEdgeTopology(pos) {
  const triCount = pos.length / 9;
  const normals = new Float32Array(triCount * 3);
  const edgeMap = new Map();
  const edges = []; // [ax,ay,az, bx,by,bz, t1, t2]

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

    const k0 = qKey(x0, y0, z0);
    const k1 = qKey(x1, y1, z1);
    const k2 = qKey(x2, y2, z2);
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

function projectView(pos, topo, viewName, creaseDeg, withShading) {
  const basis = VIEW_BASIS[viewName];
  const [ux, uy, uz] = basis.u;
  const [vx, vy, vz] = basis.v;
  const [dx, dy, dz] = basis.d;
  const cosThresh = Math.cos((creaseDeg * Math.PI) / 180);
  const { normals, edges, triCount } = topo;

  const segs = [];
  let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;

  // Bounds from all vertices
  for (let i = 0; i < pos.length; i += 3) {
    const x = pos[i], y = pos[i + 1], z = pos[i + 2];
    const pu = x * ux + y * uy + z * uz;
    const pv = x * vx + y * vy + z * vz;
    if (pu < xmin) xmin = pu; if (pu > xmax) xmax = pu;
    if (pv < ymin) ymin = pv; if (pv > ymax) ymax = pv;
  }

  for (let i = 0; i < edges.length; i++) {
    const [ax, ay, az, bx, by, bz, t1, t2] = edges[i];
    let keep = false;
    if (t2 === -1) {
      keep = true;
    } else {
      const n1x = normals[t1 * 3], n1y = normals[t1 * 3 + 1], n1z = normals[t1 * 3 + 2];
      const n2x = normals[t2 * 3], n2y = normals[t2 * 3 + 1], n2z = normals[t2 * 3 + 2];
      const dotN = n1x * n2x + n1y * n2y + n1z * n2z;
      if (dotN < cosThresh) {
        keep = true;
      } else {
        const d1 = n1x * dx + n1y * dy + n1z * dz;
        const d2 = n2x * dx + n2y * dy + n2z * dz;
        if ((d1 >= 0 && d2 < 0) || (d1 < 0 && d2 >= 0)) keep = true;
      }
    }
    if (!keep) continue;
    const u1 = ax * ux + ay * uy + az * uz;
    const v1 = ax * vx + ay * vy + az * vz;
    const u2 = bx * ux + by * uy + bz * uz;
    const v2 = bx * vx + by * vy + bz * vz;
    if (Math.hypot(u2 - u1, v2 - v1) < 0.02) continue;
    segs.push(u1, v1, u2, v2);
  }

  let shadedTris = null;
  if (withShading && viewName === "iso" && triCount <= 18000) {
    const lx = 0.45, ly = -0.35, lz = 0.82;
    const items = [];
    for (let t = 0; t < triCount; t++) {
      const nx = normals[t * 3], ny = normals[t * 3 + 1], nz = normals[t * 3 + 2];
      if (nx * dx + ny * dy + nz * dz <= -0.02) continue;
      const b = t * 9;
      const x0 = pos[b], y0 = pos[b + 1], z0 = pos[b + 2];
      const x1 = pos[b + 3], y1 = pos[b + 4], z1 = pos[b + 5];
      const x2 = pos[b + 6], y2 = pos[b + 7], z2 = pos[b + 8];
      const depth = ((x0 + x1 + x2) * dx + (y0 + y1 + y2) * dy + (z0 + z1 + z2) * dz) / 3.0;
      const shade = Math.max(0.28, Math.min(1.0, 0.42 + 0.58 * Math.max(0, nx * lx + ny * ly + nz * lz)));
      items.push([
        depth,
        x0 * ux + y0 * uy + z0 * uz, x0 * vx + y0 * vy + z0 * vz,
        x1 * ux + y1 * uy + z1 * uz, x1 * vx + y1 * vy + z1 * vz,
        x2 * ux + y2 * uy + z2 * uz, x2 * vx + y2 * vy + z2 * vz,
        shade,
      ]);
    }
    items.sort((a, b) => a[0] - b[0]);
    shadedTris = new Float32Array(items.length * 7);
    for (let i = 0; i < items.length; i++) {
      const it = items[i], o = i * 7;
      shadedTris[o] = it[1]; shadedTris[o + 1] = it[2];
      shadedTris[o + 2] = it[3]; shadedTris[o + 3] = it[4];
      shadedTris[o + 4] = it[5]; shadedTris[o + 5] = it[6];
      shadedTris[o + 6] = it[7];
    }
  }

  return {
    name: viewName,
    label: basis.label,
    xmin, xmax, ymin, ymax,
    width: Math.max(0, xmax - xmin),
    height: Math.max(0, ymax - ymin),
    segs: new Float32Array(segs),
    shadedTris,
  };
}

self.onmessage = async (ev) => {
  const msg = ev.data;
  try {
    if (msg.type === "load") {
      let rawPos;
      const ext = (msg.name.split(".").pop() || "").toLowerCase();
      if (msg.demo) {
        rawPos = generateDemoBracket();
      } else if (ext === "stl") {
        rawPos = parseSTL(msg.buffer);
      } else if (ext === "obj") {
        rawPos = parseOBJ(msg.buffer);
      } else if (ext === "3mf") {
        rawPos = await parse3MF(msg.buffer);
      } else {
        throw new Error(`Formato .${ext} no soportado en Lite todavía (usá .STL, .OBJ o .3MF).`);
      }
      if (!rawPos || rawPos.length < 9) {
        throw new Error("El archivo 3D no contiene triángulos válidos.");
      }
      currentModel = { name: msg.name, rawPos, triCount: rawPos.length / 9 };
      self.postMessage({ type: "loaded", name: msg.name, triCount: currentModel.triCount });
    }

    if (msg.type === "project" || (msg.type === "load" && msg.projectOpts)) {
      if (!currentModel) return;
      const opts = msg.projectOpts || msg.opts;
      const { pos, dims } = transformPositions(currentModel.rawPos, opts);
      const topo = buildEdgeTopology(pos);
      const views = {};
      const transfers = [];
      for (const vName of opts.views) {
        if (!VIEW_BASIS[vName]) continue;
        const pv = projectView(pos, topo, vName, opts.creaseDeg || 25, !!opts.shaded);
        views[vName] = pv;
        transfers.push(pv.segs.buffer);
        if (pv.shadedTris) transfers.push(pv.shadedTris.buffer);
      }
      self.postMessage({
        type: "projected",
        name: currentModel.name,
        triCount: currentModel.triCount,
        dims,
        views,
      }, transfers);
    }
  } catch (err) {
    self.postMessage({ type: "error", message: String(err && err.message ? err.message : err) });
  }
};
