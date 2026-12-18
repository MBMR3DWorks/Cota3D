/* Cota3D Lite — 1:1 Orthographic Layout Engine, Vector SVG Renderer & Layered DXF Exporter */

export const PAPER_SIZES_MM = {
  A4: [210, 297],
  A3: [297, 420],
  Letter: [215.9, 279.4],
  A5: [148, 210],
};

export const THEMES = {
  white: {
    bg: "#ffffff",
    gridMin: "#e5ecf5",
    gridMaj: "#cbd5e1",
    visible: "#0f2544",
    border: "#1e3a6e",
    text: "#0f2544",
    subtext: "#475569",
    dim: "#c81e1e",
    cal: "#c81e1e",
    titleBg: "#f8fafc",
    shadeBase: [148, 178, 214],
  },
  blueprint: {
    bg: "#0b3d7a",
    gridMin: "#124c94",
    gridMaj: "#1a5fb4",
    visible: "#ffffff",
    border: "#e0f2fe",
    text: "#ffffff",
    subtext: "#bae6fd",
    dim: "#fde047",
    cal: "#fde047",
    titleBg: "#093366",
    shadeBase: [56, 130, 210],
  },
  dark: {
    bg: "#0f172a",
    gridMin: "#18233a",
    gridMaj: "#243454",
    visible: "#f1f5f9",
    border: "#38bdf8",
    text: "#f8fafc",
    subtext: "#94a3b8",
    dim: "#f87171",
    cal: "#f87171",
    titleBg: "#131f38",
    shadeBase: [92, 130, 178],
  },
};

function escXml(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const BP_I18N = {
  en: {
    views: {
      top: "TOP",
      front: "FRONT",
      right: "RIGHT",
      left: "LEFT",
      iso: "ISOMETRIC",
      exploded: "EXPLODED VIEW",
    },
    calBar: (s) => `50.0 mm TRUE SCALE — VERIFY WITH RULER (Scale ${s})`,
    bomNo: "ITEM",
    bomDesc: "PART / DESCRIPTION",
    bomQty: "QTY.",
    defaultHeader: "COTA3D LITE — TECHNICAL DRAWING",
    author: "AUTHOR",
    proj: "PROJ.",
    date: "DATE",
    scaleShort: "SCALE",
    scaleReal: "1:1 (TRUE)",
    sheetNo: "SHEET Nº 1",
    sheetCompact: "SHEET 1/1",
    paper: "PAPER",
    mat: "MAT.",
    isoStd: "ISO (1st Angle)",
    ansiStd: "ANSI (3rd Angle)",
    dateLocale: "en-US",
    dxfLayers: { visible: "OUTLINES", hidden: "HIDDEN", dims: "DIMENSIONS", title: "TITLEBLOCK" },
  },
  es: {
    views: {
      top: "PLANTA",
      front: "FRENTE",
      right: "PERFIL DER.",
      left: "PERFIL IZQ.",
      iso: "ISOMÉTRICA",
      exploded: "VISTA EXPLOTADA",
    },
    calBar: (s) => `50.0 mm REALES — VERIFICAR CON REGLA (Escala ${s})`,
    bomNo: "Nº",
    bomDesc: "PIEZA / DESCRIPCIÓN",
    bomQty: "CANT.",
    defaultHeader: "COTA3D LITE — PLANO TÉCNICO",
    author: "AUTOR",
    proj: "PROY.",
    date: "FECHA",
    scaleShort: "ESCALA",
    scaleReal: "1:1 (REAL)",
    sheetNo: "LÁMINA Nº 1",
    sheetCompact: "HOJA 1/1",
    paper: "PAPEL",
    mat: "MAT.",
    isoStd: "ISO (1er Diedro)",
    ansiStd: "ANSI (3er Diedro)",
    dateLocale: "es-AR",
    dxfLayers: { visible: "CONTORNOS", hidden: "OCULTAS", dims: "COTAS", title: "ROTULO" },
  },
  pt: {
    views: { top: "SUPERIOR", front: "FRONTAL", right: "LATERAL DIR.", left: "LATERAL ESQ.", iso: "ISOMÉTRICA", exploded: "VISTA EXPLODIDA" },
    calBar: (s) => `50.0 mm REAIS — VERIFICAR COM RÉGUA (Escala ${s})`,
    bomNo: "Nº", bomDesc: "PEÇA / DESCRIÇÃO", bomQty: "QTD.",
    defaultHeader: "COTA3D LITE — DESENHO TÉCNICO",
    author: "AUTOR", proj: "PROJ.", date: "DATA", scaleShort: "ESCALA", scaleReal: "1:1 (REAL)",
    sheetNo: "FOLHA Nº 1", sheetCompact: "FOLHA 1/1", paper: "PAPEL", mat: "MAT.",
    isoStd: "ISO (1º Diedro)", ansiStd: "ANSI (3º Diedro)", dateLocale: "pt-BR",
    dxfLayers: { visible: "CONTORNOS", hidden: "OCULTAS", dims: "COTAS", title: "LEGENDA" },
  },
  de: {
    views: { top: "DRAUFSICHT", front: "VORDERANSICHT", right: "RECHTS", left: "LINKS", iso: "ISOMETRIE", exploded: "EXPLOSIONSANSICHT" },
    calBar: (s) => `50.0 mm ORIGINALMASS — MIT LINEAL PRÜFEN (Maßstab ${s})`,
    bomNo: "POS.", bomDesc: "BAUTEIL / BENENNUNG", bomQty: "MENGE",
    defaultHeader: "COTA3D LITE — TECHNISCHE ZEICHNUNG",
    author: "ERSTELLER", proj: "PROJEKT", date: "DATUM", scaleShort: "MASSTAB", scaleReal: "1:1 (REAL)",
    sheetNo: "BLATT NR. 1", sheetCompact: "BLATT 1/1", paper: "FORMAT", mat: "WERKST.",
    isoStd: "ISO (1. Winkel)", ansiStd: "ANSI (3. Winkel)", dateLocale: "de-DE",
    dxfLayers: { visible: "KANTEN", hidden: "VERDECKT", dims: "MASSE", title: "SCHRIFTFELD" },
  },
  fr: {
    views: { top: "DESSUS", front: "FACE", right: "DROITE", left: "GAUCHE", iso: "ISOMÉTRIQUE", exploded: "VUE ÉCLATÉE" },
    calBar: (s) => `50.0 mm ÉCHELLE RÉELLE — VÉRIFIER À LA RÈGLE (Échelle ${s})`,
    bomNo: "REP.", bomDesc: "PIÈCE / DÉSIGNATION", bomQty: "QTÉ",
    defaultHeader: "COTA3D LITE — DESSIN TECHNIQUE",
    author: "AUTEUR", proj: "PROJET", date: "DATE", scaleShort: "ÉCHELLE", scaleReal: "1:1 (RÉEL)",
    sheetNo: "FEUILLE Nº 1", sheetCompact: "FEUILLE 1/1", paper: "FORMAT", mat: "MAT.",
    isoStd: "ISO (1er Dièdre)", ansiStd: "ANSI (3e Dièdre)", dateLocale: "fr-FR",
    dxfLayers: { visible: "CONTOURS", hidden: "CACHEES", dims: "COTES", title: "CARTOUCHE" },
  },
  it: {
    views: { top: "PIANTA", front: "FRONTE", right: "DESTRA", left: "SINISTRA", iso: "ISOMETRICA", exploded: "VISTA ESPLOSA" },
    calBar: (s) => `50.0 mm REALI — VERIFICARE CON RIGHELLO (Scala ${s})`,
    bomNo: "POS.", bomDesc: "PARTE / DESCRIZIONE", bomQty: "QTÀ",
    defaultHeader: "COTA3D LITE — DISEGNO TECNICO",
    author: "AUTORE", proj: "PROGETTO", date: "DATA", scaleShort: "SCALA", scaleReal: "1:1 (REALE)",
    sheetNo: "TAVOLA Nº 1", sheetCompact: "FOGLIO 1/1", paper: "FORMATO", mat: "MAT.",
    isoStd: "ISO (1° Diedro)", ansiStd: "ANSI (3° Diedro)", dateLocale: "it-IT",
    dxfLayers: { visible: "CONTORNI", hidden: "NASCOSTE", dims: "QUOTE", title: "CARTIGLIO" },
  },
  zh: {
    views: { top: "俯视图", front: "主视图", right: "右视图", left: "左视图", iso: "等轴测图", exploded: "爆炸图" },
    calBar: (s) => `50.0 mm 实际尺寸 — 请用直尺校验 (比例 ${s})`,
    bomNo: "序号", bomDesc: "零件 / 名称", bomQty: "数量",
    defaultHeader: "COTA3D LITE — 工程图纸",
    author: "制图", proj: "项目", date: "日期", scaleShort: "比例", scaleReal: "1:1 (实际)",
    sheetNo: "图号 1", sheetCompact: "第 1/1 页", paper: "图幅", mat: "材料",
    isoStd: "ISO (第一视角)", ansiStd: "ANSI (第三视角)", dateLocale: "zh-CN",
    dxfLayers: { visible: "OUTLINES", hidden: "HIDDEN", dims: "DIMENSIONS", title: "TITLEBLOCK" },
  },
  ja: {
    views: { top: "平面図", front: "正面図", right: "右側面図", left: "左側面図", iso: "等角投影図", exploded: "分解図" },
    calBar: (s) => `50.0 mm 実寸 — 定規で確認 (尺度 ${s})`,
    bomNo: "番号", bomDesc: "部品 / 名称", bomQty: "数量",
    defaultHeader: "COTA3D LITE — 製作図面",
    author: "作成者", proj: "案件", date: "日付", scaleShort: "尺度", scaleReal: "1:1 (現尺)",
    sheetNo: "図番 1", sheetCompact: "シート 1/1", paper: "用紙", mat: "材質",
    isoStd: "ISO (第一角法)", ansiStd: "ANSI (第三角法)", dateLocale: "ja-JP",
    dxfLayers: { visible: "OUTLINES", hidden: "HIDDEN", dims: "DIMENSIONS", title: "TITLEBLOCK" },
  },
};

function getBpLang(cfg) {
  const k = String((cfg && cfg.lang) || "en").toLowerCase().split("-")[0];
  return BP_I18N[k] || BP_I18N.en;
}

function localizedViewTitle(pv, tr) {
  if (pv.name === "exploded") {
    const pct = pv.view && pv.view.explodedPct != null ? pv.view.explodedPct : 100;
    return `${tr.views.exploded} (${pct}%)`;
  }
  return tr.views[pv.name] || (pv.view && pv.view.label) || pv.name.toUpperCase();
}

export function formatDim(mmVal, unit) {
  if (unit === "cm") return `${(mmVal / 10).toFixed(2)} cm`;
  if (unit === "in") return `${(mmVal / 25.4).toFixed(3)} in`;
  return `${mmVal.toFixed(2)} mm`;
}

export function computeSheetLayout(views, cfg) {
  const [baseW, baseH] = PAPER_SIZES_MM[cfg.paper] || PAPER_SIZES_MM.A4;
  const margin = 10;
  const titleH = cfg.tbStyle === "iram" ? 22 : 14;
  const gap = 18;

  // Grid slots per standard (ISO 1st-angle vs ANSI 3rd-angle)
  // ANSI 3rd-angle: TOP above FRONT; LEFT to the left of FRONT; RIGHT to the right of FRONT
  const isISO = cfg.standard !== "ANSI";
  const gridPos = isISO
    ? { right: [0, 0], front: [1, 0], left: [2, 0], top: [1, 1], iso: [0, 1], exploded: [2, 1] }
    : { exploded: [0, 0], top: [1, 0], iso: [2, 0], left: [0, 1], front: [1, 1], right: [2, 1] };

  const activeNames = Object.keys(views).filter((k) => views[k] && views[k].width > 1e-4 && views[k].height > 1e-4);
  if (!activeNames.length) return null;

  // Compact occupied rows & cols
  const usedCols = [...new Set(activeNames.map((n) => gridPos[n][0]))].sort((a, b) => a - b);
  const usedRows = [...new Set(activeNames.map((n) => gridPos[n][1]))].sort((a, b) => a - b);

  const colW = new Map();
  const rowH = new Map();
  for (const n of activeNames) {
    const [c, r] = gridPos[n];
    colW.set(c, Math.max(colW.get(c) || 0, views[n].width));
    rowH.set(r, Math.max(rowH.get(r) || 0, views[n].height));
  }

  const totalModelW = usedCols.reduce((s, c) => s + colW.get(c), 0);
  const totalModelH = usedRows.reduce((s, r) => s + rowH.get(r), 0);
  const nGapX = Math.max(0, usedCols.length - 1);
  const nGapY = Math.max(0, usedRows.length - 1);

  const hasBom = !!(cfg.explodedEnabled && cfg.showBom && cfg.bom && cfg.bom.length > 0);
  const bomRows = hasBom ? Math.min(cfg.bom.length, 22) : 0;
  const bomRowH = bomRows > 12 ? 3.8 : 4.4;
  const bomBottom = hasBom ? ((cfg.showCal ? 9.5 : 3.0) + 5.0 + bomRows * bomRowH) : 0;
  const padL = 14, padR = 12, padT = Math.max(16, bomBottom + 9.0), padB = 14;
  const evalOrientation = (pw, ph) => {
    const drawW = pw - 2 * margin;
    const drawH = ph - 2 * margin - titleH;
    const availW = Math.max(20, drawW - padL - padR - nGapX * gap);
    const availH = Math.max(20, drawH - padT - padB - nGapY * gap);
    const fitScale = Math.min(availW / Math.max(1e-3, totalModelW), availH / Math.max(1e-3, totalModelH));
    return { pw, ph, drawW, drawH, fitScale };
  };

  let chosen;
  if (cfg.orientation === "Portrait") {
    chosen = evalOrientation(Math.min(baseW, baseH), Math.max(baseW, baseH));
  } else if (cfg.orientation === "Landscape") {
    chosen = evalOrientation(Math.max(baseW, baseH), Math.min(baseW, baseH));
  } else {
    const p = evalOrientation(Math.min(baseW, baseH), Math.max(baseW, baseH));
    const l = evalOrientation(Math.max(baseW, baseH), Math.min(baseW, baseH));
    chosen = l.fitScale > p.fitScale ? l : p;
  }

  const scale = cfg.scale > 0 ? cfg.scale : Math.min(1.0, Math.max(0.02, chosen.fitScale * 0.96));

  const scaledW = totalModelW * scale + nGapX * gap;
  const scaledH = totalModelH * scale + nGapY * gap;
  const startX = margin + Math.max(padL, (chosen.drawW - scaledW) * 0.5);
  const startY = margin + Math.max(padT, (chosen.drawH - scaledH) * 0.5);

  const colX = new Map();
  let curX = startX;
  for (const c of usedCols) {
    colX.set(c, curX);
    curX += colW.get(c) * scale + gap;
  }
  const rowY = new Map();
  let curY = startY;
  for (const r of usedRows) {
    rowY.set(r, curY);
    curY += rowH.get(r) * scale + gap;
  }

  const placed = activeNames.map((n) => {
    const v = views[n];
    const [c, r] = gridPos[n];
    const w = v.width * scale;
    const h = v.height * scale;
    const x = colX.get(c) + (colW.get(c) * scale - w) * 0.5;
    const y = rowY.get(r) + (rowH.get(r) * scale - h) * 0.5;
    return { name: n, view: v, x, y, w, h, scale };
  });

  return {
    paperW: chosen.pw,
    paperH: chosen.ph,
    drawX: margin,
    drawY: margin,
    drawW: chosen.drawW,
    drawH: chosen.drawH,
    titleH,
    scale,
    placed,
  };
}

function svgArrowDim(x1, y1, x2, y2, label, color, horizontal) {
  const aw = 2.0, ah = 0.55;
  const parts = [];
  parts.push(`<line x1="${x1.toFixed(2)}" y1="${y1.toFixed(2)}" x2="${x2.toFixed(2)}" y2="${y2.toFixed(2)}" stroke="${color}" stroke-width="0.22" />`);
  if (horizontal) {
    parts.push(`<line x1="${x1.toFixed(2)}" y1="${(y1 - 1.5).toFixed(2)}" x2="${x1.toFixed(2)}" y2="${(y1 + 1.5).toFixed(2)}" stroke="${color}" stroke-width="0.18" />`);
    parts.push(`<line x1="${x2.toFixed(2)}" y1="${(y2 - 1.5).toFixed(2)}" x2="${x2.toFixed(2)}" y2="${(y2 + 1.5).toFixed(2)}" stroke="${color}" stroke-width="0.18" />`);
    if (Math.abs(x2 - x1) > 5) {
      parts.push(`<polygon points="${x1},${y1} ${x1 + aw},${y1 - ah} ${x1 + aw},${y1 + ah}" fill="${color}" />`);
      parts.push(`<polygon points="${x2},${y2} ${x2 - aw},${y2 - ah} ${x2 - aw},${y2 + ah}" fill="${color}" />`);
    }
    const mx = (x1 + x2) * 0.5;
    parts.push(`<text x="${mx.toFixed(2)}" y="${(y1 - 1.3).toFixed(2)}" fill="${color}" font-size="2.6" font-weight="700" text-anchor="middle">${escXml(label)}</text>`);
  } else {
    parts.push(`<line x1="${(x1 - 1.5).toFixed(2)}" y1="${y1.toFixed(2)}" x2="${(x1 + 1.5).toFixed(2)}" y2="${y1.toFixed(2)}" stroke="${color}" stroke-width="0.18" />`);
    parts.push(`<line x1="${(x2 - 1.5).toFixed(2)}" y1="${y2.toFixed(2)}" x2="${(x2 + 1.5).toFixed(2)}" y2="${y2.toFixed(2)}" stroke="${color}" stroke-width="0.18" />`);
    if (Math.abs(y2 - y1) > 5) {
      parts.push(`<polygon points="${x1},${y1} ${x1 - ah},${y1 + aw} ${x1 + ah},${y1 + aw}" fill="${color}" />`);
      parts.push(`<polygon points="${x2},${y2} ${x2 - ah},${y2 - aw} ${x2 + ah},${y2 - aw}" fill="${color}" />`);
    }
    const my = (y1 + y2) * 0.5;
    parts.push(`<text x="${(x1 - 1.5).toFixed(2)}" y="${my.toFixed(2)}" fill="${color}" font-size="2.6" font-weight="700" text-anchor="middle" transform="rotate(-90 ${(x1 - 1.5).toFixed(2)} ${my.toFixed(2)})">${escXml(label)}</text>`);
  }
  return parts.join("");
}

function svgProjectionSymbol(cx, cy, h, standard, color) {
  const rBig = h * 0.42;
  const rSmall = rBig * 0.52;
  const trapW = h * 0.78;
  const gap = h * 0.42;
  let circX, coneX0, coneX1;
  if (standard === "ANSI") {
    circX = cx - (trapW * 0.5 + gap * 0.5);
    coneX0 = cx + (gap * 0.5 - trapW * 0.5) + rBig * 0.5;
    coneX1 = coneX0 + trapW;
  } else {
    coneX0 = cx - (trapW + gap * 0.5 + rBig) * 0.5;
    coneX1 = coneX0 + trapW;
    circX = coneX1 + gap + rBig * 0.5;
  }
  return [
    `<line x1="${(Math.min(coneX0, circX - rBig) - 1).toFixed(2)}" y1="${cy.toFixed(2)}" x2="${(Math.max(coneX1, circX + rBig) + 1).toFixed(2)}" y2="${cy.toFixed(2)}" stroke="${color}" stroke-width="0.14" stroke-dasharray="2,0.8,0.4,0.8" />`,
    `<line x1="${circX.toFixed(2)}" y1="${(cy - rBig - 0.8).toFixed(2)}" x2="${circX.toFixed(2)}" y2="${(cy + rBig + 0.8).toFixed(2)}" stroke="${color}" stroke-width="0.14" stroke-dasharray="2,0.8,0.4,0.8" />`,
    `<circle cx="${circX.toFixed(2)}" cy="${cy.toFixed(2)}" r="${rBig.toFixed(2)}" fill="none" stroke="${color}" stroke-width="0.24" />`,
    `<circle cx="${circX.toFixed(2)}" cy="${cy.toFixed(2)}" r="${rSmall.toFixed(2)}" fill="none" stroke="${color}" stroke-width="0.24" />`,
    `<polygon points="${coneX0},${cy - rSmall} ${coneX1},${cy - rBig} ${coneX1},${cy + rBig} ${coneX0},${cy + rSmall}" fill="none" stroke="${color}" stroke-width="0.24" />`,
  ].join("");
}

export function renderBlueprintSvg(layout, cfg, meta) {
  const th = THEMES[cfg.theme] || THEMES.white;
  const tr = getBpLang(cfg);
  const { paperW: pw, paperH: ph, drawX: dx, drawY: dy, drawW: dw, drawH: dh, titleH } = layout;
  const out = [];
  out.push(`<svg xmlns="http://www.w3.org/2000/svg" width="${pw}mm" height="${ph}mm" viewBox="0 0 ${pw} ${ph}" style="font-family: 'TecnicoLite', 'Consolas', sans-serif;">`);

  // Paper background
  out.push(`<rect x="0" y="0" width="${pw}" height="${ph}" fill="${th.bg}" />`);

  // Clipped drawing region
  out.push(`<defs><clipPath id="drawClip"><rect x="${dx}" y="${dy}" width="${dw}" height="${dh}" /></clipPath></defs>`);
  out.push(`<g clip-path="url(#drawClip)">`);

  // 10 mm engineering grid
  if (cfg.showGrid) {
    const step = 10;
    const gMin = [], gMaj = [];
    for (let x = dx; x <= dx + dw + 0.1; x += step) {
      const target = Math.round((x - dx) / 50) * 50 === Math.round(x - dx) ? gMaj : gMin;
      target.push(`M${x.toFixed(1)},${dy}V${(dy + dh).toFixed(1)}`);
    }
    for (let y = dy; y <= dy + dh + 0.1; y += step) {
      const target = Math.round((y - dy) / 50) * 50 === Math.round(y - dy) ? gMaj : gMin;
      target.push(`M${dx},${y.toFixed(1)}H${(dx + dw).toFixed(1)}`);
    }
    if (gMin.length) out.push(`<path d="${gMin.join(" ")}" stroke="${th.gridMin}" stroke-width="0.12" fill="none" />`);
    if (gMaj.length) out.push(`<path d="${gMaj.join(" ")}" stroke="${th.gridMaj}" stroke-width="0.22" fill="none" />`);
  }

  // Calibration bar (50.0 mm real)
  if (cfg.showCal) {
    const bx = dx + 3, by = dy + 3;
    for (let i = 0; i < 5; i++) {
      out.push(`<rect x="${bx + i * 10}" y="${by}" width="10" height="2.8" fill="${i % 2 === 0 ? th.cal : "none"}" stroke="${th.cal}" stroke-width="0.22" />`);
    }
    const sStr = Math.abs(layout.scale - 1.0) < 1e-3 ? "1:1" : `${layout.scale.toFixed(2)}:1`;
    out.push(`<text x="${bx + 53}" y="${by + 2.3}" fill="${th.cal}" font-size="2.3" font-weight="700">${escXml(tr.calBar(sStr))}</text>`);
  }

  // Views
  for (const pv of layout.placed) {
    const v = pv.view;
    const s = pv.scale;

    // Optional flat technical shading on Isometric / Exploded (with per-part RGB colors!)
    if (cfg.shaded && v.shadedTris && v.shadedTris.length) {
      const st = v.shadedTris;
      const polys = [];
      for (let i = 0; i < st.length; i += 9) {
        const x0 = (pv.x + (st[i] - v.xmin) * s).toFixed(2);
        const y0 = (pv.y + (v.ymax - st[i + 1]) * s).toFixed(2);
        const x1 = (pv.x + (st[i + 2] - v.xmin) * s).toFixed(2);
        const y1 = (pv.y + (v.ymax - st[i + 3]) * s).toFixed(2);
        const x2 = (pv.x + (st[i + 4] - v.xmin) * s).toFixed(2);
        const y2 = (pv.y + (v.ymax - st[i + 5]) * s).toFixed(2);
        const col = `rgb(${Math.round(st[i + 6])},${Math.round(st[i + 7])},${Math.round(st[i + 8])})`;
        polys.push(`<polygon points="${x0},${y0} ${x1},${y1} ${x2},${y2}" fill="${col}" stroke="${col}" stroke-width="0.06" />`);
      }
      out.push(`<g>${polys.join("")}</g>`);
    }

    // Explosion trajectory trails
    if (pv.name === "exploded" && v.trailSegs && v.trailSegs.length) {
      const tr = v.trailSegs;
      const td = [];
      for (let i = 0; i < tr.length; i += 4) {
        const x1 = (pv.x + (tr[i] - v.xmin) * s).toFixed(2);
        const y1 = (pv.y + (v.ymax - tr[i + 1]) * s).toFixed(2);
        const x2 = (pv.x + (tr[i + 2] - v.xmin) * s).toFixed(2);
        const y2 = (pv.y + (v.ymax - tr[i + 3]) * s).toFixed(2);
        td.push(`M${x1},${y1}L${x2},${y2}`);
      }
      if (td.length) {
        out.push(`<path d="${td.join(" ")}" stroke="${th.subtext}" stroke-width="0.18" stroke-dasharray="2.4,1.2,0.5,1.2" fill="none" />`);
      }
    }

    // Optional hidden (back-facing) dashed edges
    if (cfg.showHidden && v.hiddenSegs && v.hiddenSegs.length) {
      const hSegs = v.hiddenSegs;
      const hdParts = [];
      for (let i = 0; i < hSegs.length; i += 4) {
        const x1 = (pv.x + (hSegs[i] - v.xmin) * s).toFixed(2);
        const y1 = (pv.y + (v.ymax - hSegs[i + 1]) * s).toFixed(2);
        const x2 = (pv.x + (hSegs[i + 2] - v.xmin) * s).toFixed(2);
        const y2 = (pv.y + (v.ymax - hSegs[i + 3]) * s).toFixed(2);
        hdParts.push(`M${x1},${y1}L${x2},${y2}`);
      }
      if (hdParts.length) {
        out.push(`<path d="${hdParts.join(" ")}" stroke="${th.subtext}" stroke-width="0.18" stroke-dasharray="1.8,1.1" stroke-opacity="0.58" stroke-linecap="round" fill="none" />`);
      }
    }

    // Crisp visible feature & silhouette edges
    const segs = v.segs;
    const dParts = [];
    for (let i = 0; i < segs.length; i += 4) {
      const x1 = (pv.x + (segs[i] - v.xmin) * s).toFixed(2);
      const y1 = (pv.y + (v.ymax - segs[i + 1]) * s).toFixed(2);
      const x2 = (pv.x + (segs[i + 2] - v.xmin) * s).toFixed(2);
      const y2 = (pv.y + (v.ymax - segs[i + 3]) * s).toFixed(2);
      dParts.push(`M${x1},${y1}L${x2},${y2}`);
    }
    if (dParts.length) {
      out.push(`<path d="${dParts.join(" ")}" stroke="${th.visible}" stroke-width="0.34" stroke-linecap="round" stroke-linejoin="round" fill="none" />`);
    }

    // Exploded numbered balloons
    if (pv.name === "exploded" && cfg.showBalloons && v.partAnchors && v.partAnchors.length) {
      const balloons = computeLiteBalloons(pv, layout);
      for (const b of balloons) {
        const dxB = b.bx - b.ax, dyB = b.by - b.ay;
        const dist = Math.hypot(dxB, dyB);
        const lx = dist > b.r ? b.bx - (dxB / dist) * b.r : b.bx;
        const ly = dist > b.r ? b.by - (dyB / dist) * b.r : b.by;
        out.push(`<line x1="${b.ax.toFixed(2)}" y1="${b.ay.toFixed(2)}" x2="${lx.toFixed(2)}" y2="${ly.toFixed(2)}" stroke="${th.text}" stroke-width="0.22" />`);
        out.push(`<circle cx="${b.ax.toFixed(2)}" cy="${b.ay.toFixed(2)}" r="0.55" fill="${th.text}" />`);
        out.push(`<circle cx="${b.bx.toFixed(2)}" cy="${b.by.toFixed(2)}" r="${b.r.toFixed(2)}" fill="${th.bg}" stroke="${th.text}" stroke-width="0.28" />`);
        out.push(`<text x="${b.bx.toFixed(2)}" y="${(b.by + b.r * 0.34).toFixed(2)}" fill="${th.text}" font-size="${(b.r * 0.88).toFixed(2)}" font-weight="700" text-anchor="middle">${b.itemNo}</text>`);
      }
    }

    // View title
    out.push(`<text x="${(pv.x + pv.w * 0.5).toFixed(2)}" y="${(pv.y - 3.0).toFixed(2)}" fill="${th.text}" font-size="2.7" font-weight="700" text-anchor="middle">${escXml(localizedViewTitle(pv, tr))}</text>`);

    // Automatic overall dimensions on orthographic views
    if (cfg.showDims && pv.name !== "iso" && pv.name !== "exploded") {
      if (v.width > 0.05) {
        out.push(svgArrowDim(pv.x, pv.y + pv.h + 5.2, pv.x + pv.w, pv.y + pv.h + 5.2, formatDim(v.width, cfg.dimUnit), th.dim, true));
      }
      if (v.height > 0.05) {
        out.push(svgArrowDim(pv.x - 5.2, pv.y, pv.x - 5.2, pv.y + pv.h, formatDim(v.height, cfg.dimUnit), th.dim, false));
      }
    }
  }

  // BOM Table (top-left when exploded + BOM enabled)
  if (cfg.explodedEnabled && cfg.showBom && cfg.bom && cfg.bom.length) {
    const bomX = dx + 3;
    const bomY = dy + (cfg.showCal ? 9.5 : 3.0);
    const bomW = Math.min(72, Math.max(54, dw * 0.30));
    const hdrH = 5.0;
    const rowH = cfg.bom.length > 12 ? 3.8 : 4.4;
    const shown = cfg.bom.slice(0, 22);
    const bomH = hdrH + shown.length * rowH;
    const c1 = bomX + bomW * 0.14;
    const c2 = bomX + bomW * 0.84;
    out.push(`<rect x="${bomX}" y="${bomY}" width="${bomW}" height="${bomH}" fill="${th.bg}" stroke="${th.border}" stroke-width="0.34" />`);
    out.push(`<rect x="${bomX}" y="${bomY}" width="${bomW}" height="${hdrH}" fill="${th.titleBg}" stroke="${th.border}" stroke-width="0.30" />`);
    out.push(`<line x1="${c1}" y1="${bomY}" x2="${c1}" y2="${bomY + bomH}" stroke="${th.border}" stroke-width="0.22" />`);
    out.push(`<line x1="${c2}" y1="${bomY}" x2="${c2}" y2="${bomY + bomH}" stroke="${th.border}" stroke-width="0.22" />`);
    out.push(`<text x="${(bomX + c1) * 0.5}" y="${bomY + 3.4}" fill="${th.text}" font-size="1.95" font-weight="700" text-anchor="middle">${escXml(tr.bomNo)}</text>`);
    out.push(`<text x="${c1 + 1.4}" y="${bomY + 3.4}" fill="${th.text}" font-size="1.95" font-weight="700">${escXml(tr.bomDesc)}</text>`);
    out.push(`<text x="${(c2 + bomX + bomW) * 0.5}" y="${bomY + 3.4}" fill="${th.text}" font-size="1.95" font-weight="700" text-anchor="middle">${escXml(tr.bomQty)}</text>`);
    shown.forEach((e, idx) => {
      const ry = bomY + hdrH + idx * rowH;
      if (idx > 0) out.push(`<line x1="${bomX}" y1="${ry}" x2="${bomX + bomW}" y2="${ry}" stroke="${th.border}" stroke-width="0.18" />`);
      const tyR = ry + rowH * 0.68;
      out.push(`<text x="${(bomX + c1) * 0.5}" y="${tyR}" fill="${th.text}" font-size="1.85" font-weight="700" text-anchor="middle">${e.itemNo}</text>`);
      out.push(`<text x="${c1 + 1.4}" y="${tyR}" fill="${th.text}" font-size="1.85">${escXml(String(e.name).slice(0, 26))}</text>`);
      out.push(`<text x="${(c2 + bomX + bomW) * 0.5}" y="${tyR}" fill="${th.text}" font-size="1.85" font-weight="700" text-anchor="middle">${e.quantity}</text>`);
    });
  }

  // Custom touch-measured dimensions (Phase C)
  for (const m of cfg.customDims || []) {
    const dxM = m.x2 - m.x1, dyM = m.y2 - m.y1;
    const len = Math.hypot(dxM, dyM);
    if (len < 0.2) continue;
    const ux = dxM / len, uy = dyM / len;
    const aw = 2.0, ah = 0.55;
    const nx = -uy, ny = ux;
    out.push(`<line x1="${m.x1.toFixed(2)}" y1="${m.y1.toFixed(2)}" x2="${m.x2.toFixed(2)}" y2="${m.y2.toFixed(2)}" stroke="${th.dim}" stroke-width="0.28" />`);
    out.push(`<circle cx="${m.x1.toFixed(2)}" cy="${m.y1.toFixed(2)}" r="0.6" fill="${th.dim}" />`);
    out.push(`<circle cx="${m.x2.toFixed(2)}" cy="${m.y2.toFixed(2)}" r="0.6" fill="${th.dim}" />`);
    if (len > 4.5) {
      out.push(`<polygon points="${m.x1},${m.y1} ${m.x1 + ux * aw + nx * ah},${m.y1 + uy * aw + ny * ah} ${m.x1 + ux * aw - nx * ah},${m.y1 + uy * aw - ny * ah}" fill="${th.dim}" />`);
      out.push(`<polygon points="${m.x2},${m.y2} ${m.x2 - ux * aw + nx * ah},${m.y2 - uy * aw + ny * ah} ${m.x2 - ux * aw - nx * ah},${m.y2 - uy * aw - ny * ah}" fill="${th.dim}" />`);
    }
    let ang = (Math.atan2(dyM, dxM) * 180) / Math.PI;
    if (ang >= 89.5) ang -= 180;
    else if (ang < -90.5) ang += 180;
    const rad = (ang * Math.PI) / 180;
    const lx = 0.5 * (m.x1 + m.x2) + Math.sin(rad) * 2.2;
    const ly = 0.5 * (m.y1 + m.y2) - Math.cos(rad) * 2.2;
    out.push(`<text x="${lx.toFixed(2)}" y="${ly.toFixed(2)}" fill="${th.dim}" font-size="2.7" font-weight="700" text-anchor="middle" transform="rotate(${ang.toFixed(1)} ${lx.toFixed(2)} ${ly.toFixed(2)})">${escXml(formatDim(m.distMm, cfg.dimUnit))}</text>`);
  }
  if (cfg.pendingPin) {
    const pp = cfg.pendingPin;
    out.push(`<circle cx="${pp.x.toFixed(2)}" cy="${pp.y.toFixed(2)}" r="1.4" fill="none" stroke="#10b981" stroke-width="0.45" />`);
    out.push(`<circle cx="${pp.x.toFixed(2)}" cy="${pp.y.toFixed(2)}" r="0.45" fill="#10b981" />`);
  }
  out.push(`</g>`);

  // Outer drawing border
  out.push(`<rect x="${dx}" y="${dy}" width="${dw}" height="${dh}" fill="none" stroke="${th.border}" stroke-width="0.45" />`);

  // Title Block
  const ty = dy + dh;
  const sTxt = Math.abs(layout.scale - 1.0) < 1e-3 ? tr.scaleReal : `${layout.scale.toFixed(2)}:1`;
  const stdTxt = cfg.standard === "ANSI" ? tr.ansiStd : tr.isoStd;
  const dateStr = new Date().toLocaleDateString(tr.dateLocale);
  const titleStr = (cfg.tbTitle || meta.name.replace(/\.[^.]+$/, "")).toUpperCase();
  const [mx, my, mz] = meta.dims || [0, 0, 0];

  out.push(`<rect x="${dx}" y="${ty}" width="${dw}" height="${titleH}" fill="${th.titleBg}" stroke="${th.border}" stroke-width="0.48" />`);
  if (cfg.tbStyle === "iram") {
    const banH = 7.0;
    const yMid = ty + banH;
    const rowH = (titleH - banH) / 3;
    const c1 = dx + dw * 0.36;
    const c2 = dx + dw * 0.70;
    out.push(`<line x1="${dx}" y1="${yMid}" x2="${dx + dw}" y2="${yMid}" stroke="${th.border}" stroke-width="0.4" />`);
    out.push(`<line x1="${c1}" y1="${yMid}" x2="${c1}" y2="${ty + titleH}" stroke="${th.border}" stroke-width="0.38" />`);
    out.push(`<line x1="${c2}" y1="${yMid}" x2="${c2}" y2="${ty + titleH}" stroke="${th.border}" stroke-width="0.38" />`);
    for (const i of [1, 2]) {
      const ry = yMid + i * rowH;
      out.push(`<line x1="${dx}" y1="${ry}" x2="${c1}" y2="${ry}" stroke="${th.border}" stroke-width="0.24" />`);
      out.push(`<line x1="${c2}" y1="${ry}" x2="${dx + dw}" y2="${ry}" stroke="${th.border}" stroke-width="0.24" />`);
    }
    const cySplit = yMid + (titleH - banH) * 0.56;
    out.push(`<line x1="${c1}" y1="${cySplit}" x2="${c2}" y2="${cySplit}" stroke="${th.border}" stroke-width="0.2" />`);
    out.push(`<text x="${dx + dw * 0.5}" y="${ty + 4.8}" fill="${th.text}" font-size="3.6" font-weight="700" text-anchor="middle">${escXml((cfg.tbHeader || tr.defaultHeader).toUpperCase())}</text>`);
    out.push(`<text x="${dx + 2.2}" y="${yMid + rowH * 0.68}" fill="${th.text}" font-size="2.1" font-weight="700">${escXml(tr.author)}: ${escXml(cfg.tbAuthor || "")}</text>`);
    out.push(`<text x="${dx + 2.2}" y="${yMid + rowH * 1.68}" fill="${th.text}" font-size="2.0">${escXml(tr.proj)}: ${escXml(cfg.tbProject || "")}</text>`);
    out.push(`<text x="${dx + 2.2}" y="${yMid + rowH * 2.68}" fill="${th.text}" font-size="2.0">${escXml(tr.date)}: ${dateStr}</text>`);
    out.push(`<text x="${(c1 + c2) * 0.5}" y="${yMid + (cySplit - yMid) * 0.65}" fill="${th.text}" font-size="3.0" font-weight="700" text-anchor="middle">${escXml(titleStr.slice(0, 26))}</text>`);
    out.push(`<text x="${(c1 + c2) * 0.5 - 5}" y="${cySplit + (ty + titleH - cySplit) * 0.66}" fill="${th.subtext}" font-size="1.9" font-weight="700" text-anchor="middle">${escXml(tr.scaleShort)} ${sTxt} (${cfg.standard}) • ${mx.toFixed(1)}×${my.toFixed(1)}×${mz.toFixed(1)} mm</text>`);
    out.push(svgProjectionSymbol(c2 - 7.5, cySplit + (ty + titleH - cySplit) * 0.5, 4.4, cfg.standard, th.text));
    out.push(`<text x="${c2 + 2.2}" y="${yMid + rowH * 0.68}" fill="${th.text}" font-size="2.1" font-weight="700">${escXml(tr.sheetNo)}</text>`);
    out.push(`<text x="${c2 + 2.2}" y="${yMid + rowH * 1.68}" fill="${th.text}" font-size="2.0">${escXml(tr.paper)}: ${cfg.paper}</text>`);
    out.push(`<text x="${c2 + 2.2}" y="${yMid + rowH * 2.68}" fill="${th.text}" font-size="2.0">${escXml(tr.mat)}: ${escXml(cfg.tbMaterial || "—")}</text>`);
  } else {
    const c1 = dx + dw * 0.44, c2 = dx + dw * 0.70, c3 = dx + dw * 0.86;
    for (const cx of [c1, c2, c3]) {
      out.push(`<line x1="${cx}" y1="${ty}" x2="${cx}" y2="${ty + titleH}" stroke="${th.border}" stroke-width="0.34" />`);
    }
    out.push(`<text x="${dx + 2.4}" y="${ty + 5.6}" fill="${th.text}" font-size="2.8" font-weight="700">${escXml(titleStr.slice(0, 32))}</text>`);
    out.push(`<text x="${dx + 2.4}" y="${ty + 10.8}" fill="${th.subtext}" font-size="2.0">Dims: ${mx.toFixed(2)} × ${my.toFixed(2)} × ${mz.toFixed(2)} mm</text>`);
    out.push(`<text x="${c1 + 2.0}" y="${ty + 5.6}" fill="${th.text}" font-size="2.3" font-weight="700">${escXml(tr.scaleShort)}: ${sTxt}</text>`);
    out.push(`<text x="${c1 + 2.0}" y="${ty + 10.8}" fill="${th.subtext}" font-size="1.95">${escXml(stdTxt)}</text>`);
    out.push(svgProjectionSymbol(c2 - 8.5, ty + titleH * 0.5, 5.6, cfg.standard, th.text));
    out.push(`<text x="${c2 + 2.0}" y="${ty + 5.6}" fill="${th.text}" font-size="2.2" font-weight="700">${escXml(tr.paper)}: ${cfg.paper}</text>`);
    out.push(`<text x="${c2 + 2.0}" y="${ty + 10.8}" fill="${th.subtext}" font-size="1.95">${escXml(tr.date)}: ${dateStr}</text>`);
    out.push(`<text x="${c3 + 2.0}" y="${ty + 5.6}" fill="${th.text}" font-size="2.2" font-weight="700">${escXml(tr.sheetCompact)}</text>`);
    out.push(`<text x="${c3 + 2.0}" y="${ty + 10.8}" fill="${th.subtext}" font-size="1.9">Cota3D Lite</text>`);
  }

  out.push(`</svg>`);
  return out.join("\n");
}

export function computeLiteBalloons(pv, layout) {
  const v = pv.view;
  const s = pv.scale;
  const cx = pv.x + pv.w * 0.5;
  const cy = pv.y + pv.h * 0.5;
  const byItem = new Map();
  for (const a of v.partAnchors || []) {
    const ax = pv.x + (a.ax - v.xmin) * s;
    const ay = pv.y + (v.ymax - a.ay) * s;
    const d2 = (ax - cx) ** 2 + (ay - cy) ** 2;
    const prev = byItem.get(a.itemNo);
    if (!prev || d2 > prev.d2) byItem.set(a.itemNo, { itemNo: a.itemNo, ax, ay, d2 });
  }
  const list = [...byItem.values()].sort((a, b) => a.itemNo - b.itemNo);
  const r = list.length <= 10 ? 2.8 : 2.3;
  const halo = Math.max(10.0, Math.min(15.0, Math.min(pv.w, pv.h) * 0.24));
  const minX = layout.drawX + r + 1.5, maxX = layout.drawX + layout.drawW - r - 1.5;
  // Keep balloons strictly below the view title headline (pv.y - 3.0)
  const minY = Math.max(layout.drawY + r + 1.5, pv.y + r + 0.6);
  const maxY = layout.drawY + layout.drawH - r - 1.5;

  // Fan balloons cleanly around the perimeter so collinear stacked parts never collide
  const nodes = list.map((it, idx) => {
    let dx = it.ax - cx, dy = it.ay - cy;
    let n = Math.hypot(dx, dy);
    let ang;
    if (n < Math.max(2.0, pv.w * 0.06)) {
      // Middle / centered part -> place cleanly to the right-side or left-side
      ang = idx % 2 === 0 ? 0.12 : Math.PI - 0.12;
    } else {
      ang = Math.atan2(dy, dx);
      // Avoid pointing straight up into the headline
      if (ang > -Math.PI * 0.82 && ang < -Math.PI * 0.18) {
        ang = dx >= 0 ? -Math.PI * 0.15 : -Math.PI * 0.85;
      }
    }
    const ux = Math.cos(ang), uy = Math.sin(ang);
    const bx = Math.max(minX, Math.min(maxX, it.ax + ux * (halo + r)));
    const by = Math.max(minY, Math.min(maxY, it.ay + uy * (halo + r)));
    return { itemNo: it.itemNo, ax: it.ax, ay: it.ay, bx, by, r };
  });

  const dMin = 2 * r + 2.4;
  for (let iter = 0; iter < 40; iter++) {
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const dx = nodes[j].bx - nodes[i].bx;
        const dy = nodes[j].by - nodes[i].by;
        const dist = Math.hypot(dx, dy);
        if (dist < dMin) {
          const ux = dist > 1e-3 ? dx / dist : (i % 2 === 0 ? 0.8 : -0.8);
          const uy = dist > 1e-3 ? dy / dist : 0.6;
          const push = 0.55 * (dMin - dist);
          nodes[i].bx = Math.max(minX, Math.min(maxX, nodes[i].bx - ux * push));
          nodes[i].by = Math.max(minY, Math.min(maxY, nodes[i].by - uy * push));
          nodes[j].bx = Math.max(minX, Math.min(maxX, nodes[j].bx + ux * push));
          nodes[j].by = Math.max(minY, Math.min(maxY, nodes[j].by + uy * push));
        }
      }
    }
  }
  return nodes;
}

export function exportLayeredDxf(layout, cfg, meta) {
  const tr = getBpLang(cfg);
  const ly = tr.dxfLayers;
  const { paperW: pw, paperH: ph, drawX: dx, drawY: dy, drawW: dw, drawH: dh, titleH } = layout;
  const lines = [];
  const push = (...a) => { for (const v of a) lines.push(String(v)); };

  // Minimal clean R12 ASCII DXF with $INSUNITS mm + 4 CAD layers
  push("0", "SECTION", "2", "HEADER", "9", "$MEASUREMENT", "70", "1", "9", "$INSUNITS", "70", "4", "0", "ENDSEC");
  push("0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70", "4");
  for (const [name, aci, lt] of [
    [ly.visible, 7, "CONTINUOUS"],
    [ly.hidden, 8, "DASHED"],
    [ly.dims, 1, "CONTINUOUS"],
    [ly.title, 5, "CONTINUOUS"],
  ]) {
    push("0", "LAYER", "2", name, "70", "0", "62", aci, "6", lt);
  }
  push("0", "ENDTAB", "0", "ENDSEC");
  push("0", "SECTION", "2", "ENTITIES");

  const addLine = (x1, y1, x2, y2, layer) => {
    push(
      "0", "LINE", "8", layer,
      "10", x1.toFixed(4), "20", (ph - y1).toFixed(4), "30", "0.0",
      "11", x2.toFixed(4), "21", (ph - y2).toFixed(4), "31", "0.0"
    );
  };
  const addRect = (x, y, w, h, layer) => {
    addLine(x, y, x + w, y, layer);
    addLine(x + w, y, x + w, y + h, layer);
    addLine(x + w, y + h, x, y + h, layer);
    addLine(x, y + h, x, y, layer);
  };
  const addText = (x, y, text, hMm, layer, rot = 0) => {
    const clean = String(text || "").replace(/[\r\n\t\x00-\x1F\x7F]/g, " ");
    push(
      "0", "TEXT", "8", layer,
      "10", x.toFixed(4), "20", (ph - y).toFixed(4), "30", "0.0",
      "40", hMm.toFixed(2), "1", clean, "50", rot.toFixed(1)
    );
  };

  // Margins & title block
  addRect(0, 0, pw, ph, ly.title);
  addRect(dx, dy, dw, dh, ly.title);
  addRect(dx, dy + dh, dw, titleH, ly.title);
  const titleStr = (cfg.tbTitle || meta.name.replace(/\.[^.]+$/, "")).toUpperCase();
  const sTxt = Math.abs(layout.scale - 1.0) < 1e-3 ? "1:1" : `${layout.scale.toFixed(2)}:1`;
  addText(dx + 3, dy + dh + titleH * 0.65, `${titleStr}  |  ${tr.scaleShort} ${sTxt} (${cfg.standard})`, 2.6, ly.title);

  // Views & auto dims
  for (const pv of layout.placed) {
    const v = pv.view;
    const s = pv.scale;
    if (cfg.showHidden && v.hiddenSegs && v.hiddenSegs.length) {
      const hs = v.hiddenSegs;
      for (let i = 0; i < hs.length; i += 4) {
        addLine(
          pv.x + (hs[i] - v.xmin) * s,
          pv.y + (v.ymax - hs[i + 1]) * s,
          pv.x + (hs[i + 2] - v.xmin) * s,
          pv.y + (v.ymax - hs[i + 3]) * s,
          ly.hidden
        );
      }
    }
    const segs = v.segs;
    for (let i = 0; i < segs.length; i += 4) {
      addLine(
        pv.x + (segs[i] - v.xmin) * s,
        pv.y + (v.ymax - segs[i + 1]) * s,
        pv.x + (segs[i + 2] - v.xmin) * s,
        pv.y + (v.ymax - segs[i + 3]) * s,
        ly.visible
      );
    }
    addText(pv.x + pv.w * 0.25, pv.y - 2.5, localizedViewTitle(pv, tr), 2.4, ly.title);
    if (cfg.showDims && pv.name !== "iso" && pv.name !== "exploded") {
      if (v.width > 0.05) {
        const yd = pv.y + pv.h + 5.2;
        addLine(pv.x, yd, pv.x + pv.w, yd, ly.dims);
        addText(pv.x + pv.w * 0.35, yd - 1.5, formatDim(v.width, cfg.dimUnit), 2.4, ly.dims);
      }
      if (v.height > 0.05) {
        const xd = pv.x - 5.2;
        addLine(xd, pv.y, xd, pv.y + pv.h, ly.dims);
        addText(xd - 1.5, pv.y + pv.h * 0.65, formatDim(v.height, cfg.dimUnit), 2.4, ly.dims, 90);
      }
    }
  }

  for (const m of cfg.customDims || []) {
    addLine(m.x1, m.y1, m.x2, m.y2, ly.dims);
    addText(0.5 * (m.x1 + m.x2), 0.5 * (m.y1 + m.y2) - 1.5, formatDim(m.distMm, cfg.dimUnit), 2.5, ly.dims);
  }

  push("0", "ENDSEC", "0", "EOF");
  return lines.join("\n");
}
