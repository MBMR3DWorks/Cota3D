# Changelog — Cota3D

Todas las versiones publicadas y compilaciones archivadas para **Windows**, **Linux** y **macOS** (*MBMR 3D Works (Rodrigo Gelso)* + *Gemini (Antigravity)*).

---

## [3.0.0] - 2027-01-02 (New Year 2027 Edition)

### Added
- **Unified CAD Exchanger-Style Workspace (`app.py`, `theme.py`):**
  - Integrated document tabs (`+` and compact `⧉` duplicate button) directly into the sleek top bar alongside `MBMR ▾`, `Open`, `Save`, `Print`, `Export`, Theme, Settings, and Help — eliminating stacked redundant headers and giving the blueprint maximum screen space.
  - Centered floating-style **CAD Tool Pill Dock** (`#cadPillDock`) grouping *Properties*, *View*, *Dimensioning*, *Layout*, and *Manual Dimensions* in one symmetrical capsule, paired with a compact sheet pagination pill (`‹ Sheet 1/1 ›`).
  - Smooth **`200 ms OutCubic` slide animations** for both collapsible side drawers (*Properties* on the left, *Manual Dimensions* on the right) in Dark & Light themes.
- **Infinite Magnetic Crosshair Guides during `Dimension` (`canvas.py`):**
  - Full-viewport horizontal & vertical dashed alignment guides while picking P1/P2, magnetically snapping to any view's exact outer model bounds (`Left / Right / Top / Bottom` in emerald green) so you can measure accurately from internal centers (e.g., wheel hubs) to distant outer edges (e.g., bumpers) without hunting for a vertex.
- **`Alt` 5× Micro-Precision Mode (`canvas.py`):**
  - Hold **`Alt`** while dimensioning, dragging dimension grips, dragging assembly balloons, or moving views (`0.1 mm` step) for silky 5× slower zero-jump precision with a live `ALT · Fino 5×` badge.
- **Free Placement Override (`Ctrl`) on Circular Detail Views (`canvas.py`):**
  - Hold **`Ctrl`** while placing or dragging `DETALLE A` to bypass collision locks on dense sheets.
- **Unsaved-Changes Protection & Smart Multi-Tab Open Prompt (`app.py`):**
  - Closing a modified tab or exiting the app prompts to *Save* (direct save if linked, or *Save As* if new), *Don't Save*, or *Cancel*.
  - Opening a new model while a blueprint is already active asks whether to **Open in New Tab** (default), **Replace Current Tab** (with unsaved-changes guard), or **Cancel**.
- **Smooth Animated Home Brand Button & Crisp Individual Recent Removal (`home_view.py`):**
  - Smooth `190 ms OutCubic` hover expansion on the bottom-left MBMR brand button and a pixel-centered vector `×` button on every recent-file card.

### Fixed
- **Zoom/Pan Stability While Dimensioning (`canvas.py`, `app.py`):**
  - Live linear dimension preview now re-projects from canvas coordinates every frame so zooming or panning mid-dimension stays 100% locked to the model, and adding a dimension no longer forces the right drawer open or shifts the viewport zoom.
- **Multiple Dimensions From the Same Center/Point (`canvas.py`):**
  - Existing dimension grips no longer hijack the first click when a drawing tool is active, allowing unlimited dimensions from the same hole center or vertex.
- **Large-Sheet IRAM Title Block Alignment (`renderer.py`):**
  - Fixed lower 3-column split from `0.36 / 0.70` to symmetric `0.33 / 0.67`, centering the title column at exactly `50.0%` on large sheets (`A1` / `A0`).
- **`.cota3d` Recents Deduplication & 3D Thumbnails (`app.py`):**
  - Opening a `.cota3d` project no longer duplicates the underlying 3D model in Recent Files and captures the 3D isometric thumbnail directly for the `.cota3d` card.

---

## [2.1.0] - 2026-12-29

### Added
- **ISO 5457 / IRAM 4504 Reference Grid Frame & 25 mm Binding Margin (`layout.py`, `renderer.py`, `app.py`):**
  - Optional 5 mm perimeter reference zone frame (`A–D` / `1–6`), 4 official `0.5 mm` centering marks (`+5 mm` inward), and bottom orientation triangle (`▼`) across screen, PDF, SVG, and PNG exports.
  - Optional **25 mm left binding margin** toggle per IRAM 4504 for punched/bound shop binders.
- **Dimensional Tolerances (`±`, Stacked `+a/-b`, ISO Fits `H7`/`g6`) (`layout.py`, `renderer.py`, `dxf_exporter.py`, `app.py`):**
  - Add symmetric (`±0.10`), ISO fit (`H7`, `g6`), or stacked superscript/subscript asymmetric (`+0.05/-0.02`) tolerances to linear, `Ø`, `R`, and `◎ PCD` dimensions via the Manual Dimensions panel, exported to PDF/SVG/PNG/DXF.
- **Surface Roughness Symbol (`Ra` — ISO 1302 / IRAM 4517) & Circular Detail View (`DETALLE A (2:1)`) (`canvas.py`, `renderer.py`, `dxf_exporter.py`, `app.py`):**
  - New 2-click **`Ra`** tool drawing the official machined-surface checkmark symbol on a clean horizontal landing shelf (left or right, never crossed by the leader).
  - New 3-click **`Detail`** tool (`Click 1 = center → Click 2 = source radius → Click 3 = zoomed circle position`) rendering crisp vector-clipped `2:1`–`5:1` detail magnifications.
- **3D Volume / Estimated Mass & General Tolerance in Title Block (`engine.py`, `dialogs.py`, `renderer.py`):**
  - Computes exact 3D volume (`cm³`) from OpenCASCADE B-Rep solids and triangulated meshes, displaying estimated mass (`~XX.X g` / `kg`) for common materials (PLA, PETG, ABS, Aluminum 6061, Steel 1045, Stainless 304, Brass) alongside optional general tolerance (`ISO 2768-m`, `IRAM 4513`, `ASME Y14.5`).
- Full 8-language UI translations (`en`, `es`, `pt`, `de`, `fr`, `it`, `zh`, `ja`) for all new Drafting Office controls.

### Fixed
- **`.STEP` Recent-File Thumbnails on Start Page (`app.py`):**
  - Fixed `_capture_recent_thumbnail()` to render complete CAD HLR polylines via `QPainterPath` instead of only the first segment of each curve, and added cache prefix `v2_` to automatically refresh old `.STEP` thumbnails.

---

## [2.0.0] - 2026-12-25

### Added
- **CAD Exchanger-Style Start Page (`home_view.py`, `app.py`):**
  - New 3-column landing workspace with **Recent files** (cached 3D isometric thumbnails + drag & drop), 6 illustrated **Quick tutorials**, **4 built-in `.STEP` sample models** (`assets/samples/` — L-Bracket, 6-Hole PCD Flange, 45° Chamfer Block, and 3-Part Assembly with BOM), **Settings**, **About**, an expandable bottom-left MBMR web button, and a right-hand **Latest news / Changelog** feed.
  - Closing the last open blueprint tab automatically returns cleanly to the Start Page (with status bar hidden on Home).
- **Modernized & Unified Workspace UI (`theme.py`, `app.py`, `canvas.py`):**
  - Unified Editor `DARK_QSS` palette to match the Start Page's deep navy-slate aesthetic (`#11161f`, `#161b24`, `#1a2230`, `#283347`) with rounded controls and translucent blue active-tool pills.
  - Added a clean unified **`MBMR ▾`** top-left menu button (*Back to Start Page*, *Open*, *Save*, *Print*, *Settings*, *About*) and a floating **`Explode ▾`** popover right below the canvas toolbar.
  - Added a sleek centered **frosted-glass loading overlay** (rotating spinner, file/stage status, rounded progress bar, `Esc` hint) that blocks accidental clicks and hides the empty drop-zone prompt while loading heavy 3D models or projecting views.

### Fixed
- **Full Deep Localization Across All 8 Languages (`i18n_ui_full.py`, `i18n_pt_extra.py` — reported by `u/LeborgneRemarkable` on `r/hobbycnc`):**
  - Generalized the dynamic tooltip, dialog, Help/About, Shortcuts, Compare table, and BOM translator hooks across **English, Spanish, Portuguese, German, French, Italian, Chinese, and Japanese**, eliminating mixed Spanish text when running non-Spanish locales.
- **Mosaic Empty-Row/Column Auto-Pruning & Corner Cross Spacing (`layout.py`, `renderer.py`):**
  - Automatically prunes completely empty trailing mosaic rows/columns after manual view compaction with `Move Views` (e.g. shrinking `2×2` down to `2×1` when views fit) while keeping the title block clear.
  - Spaced edge registration crosshairs (`20 mm` from corners) so they no longer cluster next to interior corner intersections in `2×2+` mosaics.

---

## [1.9.0] - 2026-12-23

### Added
- **New Blueprint Theme — Technical Pen / B&W (`Estilógrafo`, `renderer.py`, `app.py`, `i18n_ui_full.py`):**
  - Pure white paper with crisp `#111111` monochrome technical-pen lines, ideal for B&W laser printers and classic Rotring-style technical sheets.
- **Photoshop-Style Magnetic Centering Guides in `Move Views` (`canvas.py`):**
  - Dragging views or the orthographic block in `Mover vistas` now gently snaps (`±3.5 mm`) to the sheet's horizontal and vertical center axes with live magenta alignment guides and a center-cross indicator (hold `Ctrl` to bypass snap).
- **Clean Multi-Page Mosaic Print Options (`layout.py`, `renderer.py`, `app.py`):**
  - Added toggles in **Scale, Sheet & Auto-Tiling** to show/hide the top `MOSAICO A1 (Hoja 1/N)` header, show/hide registration crosshairs (`+`), and choose between `LÁMINA Nº 1 (2×1)` or a clean `LÁMINA Nº 1` in the title block.
  - Refined interior mosaic cut lines to a subtle `0.10 mm` light-gray dashed seam and prevented registration crosshairs from overlapping the bottom-right title block.

### Fixed
- **Small-Model Auto-Fit Scaling on Large Sheets (`layout.py`):**
  - Removed the `20:1` upper scale cap in `compute_layout()` binary search (`hi` now adapts dynamically up to `500:1`), so small parts in millimeters now properly scale up when switching from A4 to A3/A2/A1/A0 with **Fit to 1 sheet**.
- **Tight Angular Dimension Label Overlap (`renderer.py`, `dxf_exporter.py`):**
  - Pushed angular dimension labels cleanly outside narrow arcs (e.g. `45.0°` chamfers) so degree text no longer overlaps the arc or extension lines in screen preview, PDF, SVG, or DXF.
- **Direct Printing Full-Page & Axis DPI Hardening (`app.py`, `renderer.py`):**
  - Re-applies `printer.setPageLayout(...)` and `printer.setFullPage(True)` after `QPrintDialog.exec()` and uses separate `physicalDpiX()` / `physicalDpiY()` scaling in `print_blueprint()`.

---

## [1.8.0] - 2026-12-21

### Added
- **Clean Laser / CAM DXF Geometry Pass & Outlines-Only Mode (`dxf_exporter.py`, `app.py` — feedback by `u/CfaxAttax`):**
  - Added automatic overlapping/collinear segment deduplication, collinear micro-segment merging, and connected-edge chaining into clean closed **`LWPOLYLINE`** loops across both `CONTORNOS` and `OCULTAS` layers — preventing laser stutter and double-cuts in LightBurn / RDWorks / CAM software.
  - Added **`Laser / CAM DXF (outlines only 1:1)`** directly under the Export menu to emit clean visible outlines and mathematical `CIRCLE`/`ARC` entities without borders, title blocks, hidden lines, or dimensions.
- **Animated 3-Step Quick Start Tutorial (`dialogs.py`, `app.py`):**
  - Lightweight 30-FPS vector-animated onboarding dialog shown on first launch across all 8 languages (`en`, `es`, `pt`, `de`, `fr`, `it`, `zh`, `ja`), with **"Skip for now"** / **"Don't show again on startup"** persistence and a permanent **`🎓 Quick Start Tutorial`** button inside Help / About (`?`).
- **Desktop vs Cota3D Lite Comparison & Circle Accuracy Documentation (`README.md`, `README.es.md`, `docs/lite/`):**
  - Added a clear side-by-side comparison clarifying **Cota3D Desktop** (native OpenCASCADE, large assemblies, exact HLR, Section A-A, PCD, Laser DXF) vs **Cota3D Lite** (pocket browser/mobile edition subject to browser RAM).
  - Clarified exact analytical B-Rep circles/arcs on `.STEP`/`.IGES` vs coplanar fitted circles on triangulated `.STL`/`.OBJ` meshes (feedback by `u/CfaxAttax`).

### Fixed
- **Cota3D Lite `v1.2.1` — iPhone & iPad `.STL`/`.STEP` File Picker Fix (`docs/lite/index.html`, `app.js`, `sw.js` — reported by `u/Grimmsland`):**
  - Removed the strict `accept="..."` filter on `<input type="file">` that caused iOS/iPadOS Safari to grey out `.stl`, `.step`, and `.3mf` files, replacing it with friendly client-side extension validation.
  - Fixed the sidebar "Get Desktop" button text wrapping on narrow screens and added a clear Lite vs Desktop note in the drop zone and About modal.
- **Bolt Circle / PCD Dimension Fixes (`canvas.py` — compiled into `v1.8.0` binaries):**
  - Fixed 3rd-click commitment (`measurement_added.emit`), preserved exact PCD diameter when dragging the leader handle, and removed the center grip so multiple concentric PCDs can share the exact same center.

---

## [1.7.0] - 2026-12-18

### Added
- **Bolt Circle / PCD Dimension Tool (`◎ PCD`):** Interactive 3-click Pitch Circle Diameter tool (Click 1 = pattern center, Click 2 = bolt hole center, Click 3 = callout placement) with automatic hole-pattern counting (`PCD Ø 70.00 mm (6×)`), dash-dot centerline pitch circle rendering in Canvas/PDF/SVG/PNG, and native `CIRCLE` on `EJES` + callout on `COTAS` in 1:1 DXF export.
- **Exploded View Part Order & Anchor Control (`Explosion order...`):** SolidWorks/Fusion-style dialog with drag-and-drop / Up / Down / Reverse / Automatic reset so concentric or ambiguous parts (e.g., threaded collars, rings, hubs) stack in the exact user-defined assembly sequence with uniform non-overlapping spacing.
- **Complete Brazilian Portuguese (`pt-BR`) Localization (Community PR #4 by @lucasaz):** Full translation of Help/About, keyboard shortcuts, tooltips, status bar, Canvas HUD, Compare panel, BOM editor, and dialogs.
- **Extended Deep Localization Across All 8 Languages:** Extended dynamic status bar, sheet badge, mesh badge, BOM "+N items" footer, and dialog translations to all 8 supported languages (`en`, `es`, `pt`, `de`, `fr`, `it`, `zh`, `ja`).

## [1.6.0] - 2026-12-18

### Added
- **Universal 8-Language Localization (Desktop + Cota3D Lite v1.2.0):** Full support for **English (`en`)**, **Español (`es`)**, **Português (`pt`)**, **Deutsch (`de`)**, **Français (`fr`)**, **Italiano (`it`)**, **中文 (`zh`)**, and **日本語 (`ja`)** across 100% of menus, dropdowns, dialogs (all 6 Settings pages with live preview, Title Block, Printer Calibration), blueprints, BOM tables, title blocks, and UTF-8 DXF exports.
- **OS Locale Auto-Detection:** Fresh installations automatically detect the operating system's language among the 8 supported languages (falling back to English for other locales).
- **Automatic CJK Font Fallback:** Chinese and Japanese blueprint labels automatically render with crisp CJK system fonts in Canvas, PDF, PNG, and SVG exports (zero tofu boxes) while numeric dimensions keep Tecnico IRAM 4503 typography.

### Fixed
- **Zero-Collision Smart Exploded View (`engine.py`):** Fixed coaxial/concentric parts being misclassified as perpendicular covers, and added a uniform pairwise 3D AABB anti-collision pass so stacked hubs/rings and nested blade-in-sheath assemblies separate with even spacing and zero overlap.
- **Exact Analytical B-Rep View Dimensions (`engine.py`):** Principal orthographic views now use exact B-Rep bounds (`use_triangulation=False`, cached once per projection) eliminating 0.08–0.50 mm chord-discretization discrepancies across views.
- **Cota3D Lite UTF-8 DXF Export (`docs/lite/blueprint.js`):** Removed legacy ASCII-only regex filter so accented European and CJK view titles export cleanly in DXF.

## [v1.5.2] — 2026-12-18

### Mejoras y correcciones (Community Feedback — Issues #1, #2, #3)
- **Impresión y PDF 1:1 sin recortes (Issue #3):**
  - `make_qt_page_layout()` ahora mapea todos los tamaños estándar (`A5`–`A0`, `Carta/Letter`, `Oficio/Legal`, `Tabloide/Tabloid`) a `QPageSize.PageSizeId` nativo con orientación real `Landscape`/`Portrait` y `FullPageMode`, evitando que los drivers de Windows/macOS/Linux (como *Microsoft Print to PDF*) rechacen el tamaño personalizado y recorten láminas horizontales.
  - Refuerzo de `@media print` en Cota3D Lite para evitar cortes en impresión PDF desde navegadores.
- **Láminas, rótulo, BOM, DXF y menú lateral 100% en Inglés o 100% en Español (Issue #1):**
  - Al seleccionar **English** en Ajustes, todos los títulos de vistas (`TOP`, `FRONT`, `RIGHT`, `LEFT`, `ISOMETRIC`, `EXPLODED VIEW`), barra de calibración `50.0 mm`, tabla BOM, rótulo (Compacto e IRAM 4508), mosaicos, DXF y checkboxes del panel lateral pasan íntegramente a inglés sin textos mezclados (y a español puro en `ES`), con actualización en vivo.
- **Cota3D Lite (Web PWA & Android APK):**
  - Alineación corregida de la vista `LEFT` en norma ANSI 3er Diedro (Issue #2), sombreado subdividido en el ensamble demo, globos sin solapamiento con el título y switch de **Líneas ocultas punteadas** (`Hidden Lines`).

---

## [v1.5.1] — 2026-12-17

### Mejoras y correcciones
- **Cotas angulares (`∠`) con 4.º clic libre y ubicación exterior:**
  - Nuevo 4.º clic (`Vértice → Lado 1 → Lado 2 → Clic 4 afuera`) y *grip* verde para arrastrar el arco libremente hacia afuera o volcarlo al cuadrante exterior del vértice (opuesto por el vértice, mismo ángulo `θ`), evitando superposiciones con la pieza.
  - Líneas auxiliares limpias separadas del sólido, flechas externas automáticas en arcos angostos y texto despejado por fuera del arco (en pantalla, PDF, PNG, SVG y DXF).
- **Selector completo de variantes `Tecnico` (IRAM 4503):**
  - Ahora podés elegir las 4 variantes de **Tecnico** (*Fino*, *Fino Inclinado 75°*, *Grueso*, *Grueso Inclinado*) además de *Monoespaciada*.

### Artefactos incluidos (`release/v1.5.1/`)
- `Instalar_Cota3D_v1.5.1.exe` *(Instalador Windows x64)*
- `Cota3D_v1.5.1_Portable_Win64.zip` *(Portable Windows x64)*
- `Cota3D_v1.5.1_Linux_x64.tar.gz` *(Portable Linux x64)*
- `Cota3D_v1.5.1_macOS_AppleSilicon.dmg` *(macOS M1/M2/M3/M4)*
- `Cota3D_v1.5.1_macOS_Intel.dmg` *(macOS x86_64)*

---

## [v1.5.0] — 2026-12-17

### Novedades principales
- **Exportación `.DXF` 1:1 con capas (`ezdxf`) para AutoCAD / LibreCAD / CNC / Láser:**
  - Generación de archivos DXF **R2010** en milímetros reales 1:1 (`$MEASUREMENT=1`, `$INSUNITS=4`) con 5 capas estándar: **`CONTORNOS`**, **`OCULTAS`**, **`EJES`**, **`COTAS`** y **`ROTULO`**.
  - Entidades matemáticas reales **`CIRCLE`** y **`ARC`** en agujeros y empalmes ortográficos con deduplicación automática de polilíneas segmentadas.
  - Exportación completa de cotas automáticas/manuales (lineales, `Ø`, `R`, `∠` y notas), líneas de centro `+`, globos numerados, tabla BOM y rótulo (incluyendo exportación separada `_Plano.dxf` y `_Ensamble.dxf` con *Vista de ensamble en hoja aparte*).
- **Tipografía técnica bajo norma (`Tecnico` IRAM 4503, SIL OFL):**
  - Fuente técnica normalizada integrada en `assets/fonts/` (`tecnico_regular.ttf`, `tecnico_bold.ttf`, variantes inclinadas) con escalado real por `capHeight` en láminas, cotas, rótulo, globos y BOM, más selector **Tipografía** (*Tecnico (IRAM 4503)* / *Monoespaciada*) en *Estilo, Grilla y Geometría*.
- **Acotación angular, notas con flecha y líneas de centro (`+`):**
  - **Cota angular en 3 clics (`∠` / *Ángulo*)** y **Nota con flecha en 2 clics (*Nota*)**, ambas con OSNAP, traba `Shift`, vista previa en vivo, *grips* arrastrables, edición de texto, Undo/Redo y persistencia `.cota3d`.
  - **Líneas de centro automáticas (`+` IRAM 4502)** trazo-punto en agujeros circulares detectados de vistas ortográficas.
- **Globos numerados arrastrables directamente en el lienzo:**
  - Arrastrá cualquier globo de la Vista Explotada con reanclaje automático de su línea guía sobre el borde de la pieza (evitando cruces), doble clic / clic medio / menú contextual para restaurar a automático, historial `Ctrl+Z`/`Ctrl+Y` y guardado en `.cota3d`.
- **Calidad de vida, STEP multiparte y BOM adaptativa:**
  - Rótulo inteligente por pestaña (conserva estilo, encabezado, autor y revisor globales, limpiando campos específicos del documento en pestañas nuevas/vacías).
  - Extracción de nombres reales de sólidos `MANIFOLD_SOLID_BREP` / `BREP_WITH_VOIDS` como fallback cuando un archivo `.STEP` no trae nombres XCAF.
  - **Tabla BOM adaptativa sin truncar:** ajuste automático de alto de fila (`>18` y `>30` ítems) y división automática a **2 columnas** en láminas amplias.
  - Suite automatizada de tests unitarios (`unittest` en `tests/`).

### Artefactos incluidos (`release/v1.5.0/`)
- `Instalar_Cota3D_v1.5.0.exe` *(Instalador Windows x64)*
- `Cota3D_v1.5.0_Portable_Win64.zip` *(Portable Windows x64)*
- `Cota3D_v1.5.0_Linux_x64.tar.gz` *(Portable Linux x64)*
- `Cota3D_v1.5.0_macOS_AppleSilicon.dmg` *(macOS M1/M2/M3/M4)*
- `Cota3D_v1.5.0_macOS_Intel.dmg` *(macOS x86_64)*

---

## [v1.4.0] — 2026-12-08

### Novedades principales
- **Ensambles STEP (`XCAFDoc` / `STEPCAFControl_Reader`) y Vista Explotada:**
  - Lectura multi-pieza de ensambles `.STEP`/`.STP` preservando jerarquía, nombres de instancia/definición, colores y transformaciones reales sin romper modelos de una sola pieza.
  - Proyección de **Vista Explotada** en modo **`Automático (Smart)`**, **`Eje X`**, **`Eje Y`**, **`Eje Z`** o **`Radial 3D`**, sobre vista base **Isométrica (ISO)** o **Caballera (45°)**, con separación ajustable `0–200 %` y trazas de explosión punteadas.
- **Globos numerados y Tabla BOM (Lista de Materiales):**
  - **Globos perimetrales numerados (`1, 2, 3...`)** con detección de colisiones y punteros hacia cada componente del ensamble.
  - **Tabla BOM automática** en lámina con agrupación inteligente de piezas repetidas, botón **`⚡ Solo Lámina de Ensamble`** y diálogo **`Editar Tabla BOM...`** para personalizar nombres y materiales con persistencia y `Ctrl+Z` / `Ctrl+Y`.
- **Vista de ensamble en hoja aparte (dentro de la misma pestaña):**
  - Nuevo modo **`Vista de ensamble en hoja aparte`** que separa el plano en **Hoja 1: Plano** (vistas ortográficas y cortes) y **Hoja 2: Ensamble** (vista explosionada + globos + tabla BOM auto-ajustados a 1 hoja).
  - Navegable desde la barra superior (`Hoja 1: Plano` / `Hoja 2: Ensamble` y `‹ Anterior` / `Siguiente ›`), y exportable en el **mismo PDF vectorial / impresión 1:1** (respetando orientaciones independientes por hoja) o en PNGs diferenciados (`_Plano` / `_Ensamble`).
- **Sombreado técnico en vistas 3D:**
  - Sombreado suave opcional en vistas **Isométrica**, **Caballera** y **Explotada** para mejorar la lectura volumétrica de conjuntos complejos.

### Artefactos incluidos (`release/v1.4.0/`)
- `Instalar_Cota3D_v1.4.0.exe` *(Instalador Windows x64)*
- `Cota3D_v1.4.0_Portable_Win64.zip` *(Portable Windows x64)*
- `Cota3D_v1.4.0_Linux_x64.tar.gz` *(Portable Linux x64)*
- `Cota3D_v1.4.0_macOS_AppleSilicon.dmg` *(macOS M1/M2/M3/M4)*
- `Cota3D_v1.4.0_macOS_Intel.dmg` *(macOS x86_64)*

---

## [v1.3.0] — 2026-12-04

### Novedades principales
- **Motor de Layout en 2 Fases estrictas (Norma ISO/ANSI primero, secundarias después):**
  - **Fase 1 (Bloque Ortográfico prioritario):** las vistas ortográficas (`Frente`, `Planta`, `Perfiles`, `Inferior`, `Posterior`) se organizan primero compactando columnas vacías (por ejemplo, si desactivás `Perfil Izq.`, `Posterior` se corre directamente al lado de `Frente` con separación uniforme `gap_mm` y alineación horizontal perfecta).
  - **Fase 2 (Vistas secundarias inteligentes):** `Isométrica`, `Caballera (45°)` y `Corte A-A` ocupan únicamente cuadrantes libres reales sin insertar nunca columnas fantasma entre vistas ortográficas (corrigiendo también el encastre compacto de `Caballera` sola en `Portrait`/`Landscape`).
- **Herramienta interactiva `Mover vistas` estilo *Los Sims* (`Ctrl+Shift+V`):**
  - Reubicá libremente **`Isométrica`**, **`Caballera`** o **`Corte A-A`**, o desplazá todo el **Bloque Ortográfico completo en grupo** como una sola pieza rígida sin romper la alineación ISO/IRAM/ANSI.
  - **Validación de colisiones y auto-acomodo inteligente (🟩 / 🟥):** evalúa en tiempo real límites de hoja, invasión al rótulo IRAM 4508, barra de `50 mm` y cotas manuales ancladas; cuando arrastrás hacia un hueco ajustado o intercambiás bloques de lugar, **reacomoda automáticamente** las vistas vecinas mostrando un fantasma en vivo (`⇄ Auto-acomodo`), mientras que solo marca **rojo** si realmente es imposible ubicarlas sin salir de lámina.
  - **Multiselección en lienzo:** seleccioná múltiples vistas juntas con **`Ctrl+Clic`**, **caja de selección** sobre espacio vacío o **clic derecho → *Seleccionar vistas secundarias juntas*** (por ej. para mover *Isométrica + Caballera* juntas hacia arriba o abajo en un solo arrastre).
  - Doble clic o clic medio restaura la posición automática, sus cotas manuales viajan pegadas a la vista y las posiciones personalizadas se guardan dentro del archivo `.cota3d`.
- **Deshacer / Rehacer global unificado (`Ctrl+Z` / `Ctrl+Y`):**
  - Pila única de hasta **50 pasos por pestaña** que cubre cambios de **parámetros del panel lateral** (con agrupado automático de ajustes rápidos en sliders/spinboxes), **reubicación de vistas** y **cotas manuales**, con restauración instantánea desde caché y **`30` atajos personalizables** en *Ajustes*.

### Artefactos incluidos (`release/v1.3.0/`)
- `Instalar_Cota3D_v1.3.0.exe` *(Instalador Windows x64)*
- `Cota3D_v1.3.0_Portable_Win64.zip` *(Portable Windows x64)*
- `Cota3D_v1.3.0_Linux_x64.tar.gz` *(Portable Linux x64)*
- `Cota3D_v1.3.0_Linux_Kit.zip` *(Código fuente + instalador para Linux)*
- `Cota3D_v1.3.0_macOS_AppleSilicon.dmg` *(macOS M1/M2/M3/M4)*
- `Cota3D_v1.3.0_macOS_Intel.dmg` *(macOS x86_64)*
- `RELEASE_NOTES.md` y `SHA256SUMS.txt`

---

## [v1.2.0] — 2026-12-04

### Novedades principales
- **Proyectos editables por pestaña (`.cota3d`) y Autoguardado estilo Blender:**
  - Nuevo botón **`Guardar ▾`** (`Ctrl+S` / `Ctrl+Shift+S`) para guardar **únicamente la pestaña activa** como proyecto editable `.cota3d`, conservando todas tus cotas manuales (con unidad, texto y anclaje por vista), corte `A-A`, rotación, piezas activas, parámetros de hoja/estilo y rótulo.
  - Vincula automáticamente el modelo 3D por **ruta relativa + absoluta**, y si moviste o renombraste el modelo te ofrece un selector rápido para relinkearlo sin perder trabajo.
  - **Autoguardado por pestaña** configurable desde *Ajustes → General e Interfaz* (activar/desactivar, intervalo `1–60 min`, respaldos en `autosave/` y opción de actualizar también el `.cota3d` ya guardado).
- **Ajustes instantáneos por diferencia (Delta-Only Apply):**
  - `apply_app_settings()` ahora detecta exactamente qué opción cambió y actualiza **solo** ese subsistema, evitando reconstruir hojas de estilo Qt ni limpiar caché de manera innecesaria.
- **Vista Caballera (IRAM 4540) + UX de Panel y Pestañas:**
  - Nueva proyección **Caballera (`45°`, reducción `0.5`)** tanto para sólidos CAD (`OCP`/`FreeCAD`) como para mallas 3D (`.STL`/`.OBJ`/`.3MF`/`.GLB`/`.KN5`), ubicable junto a *Isométrica* y *Corte A-A*.
  - Botón **`+`** en barra compacta dinámica (`_CompactTabBar`): acompaña automáticamente al ancho real de las pestañas (con *eliding* limpio en nombres largos y desplazamiento en overflow) sin bloquear ni superponerse jamás a ninguna pestaña abierta.
  - Íconos vectoriales monocromo nítidos en **2× HiDPI** (`Buscar`, `Restaurar`, flechas y botones `↺` naranja de cada parámetro sin depender de glifos del sistema ni recorte por padding).
  - **Clic medio en encabezado de sección:** hacer clic con la rueda sobre el título de cualquier bloque del panel lateral restaura **toda esa sección** a valores de fábrica sin colapsarla.
  - **29 acciones** personalizables en *Ajustes → Atajos de teclado* (sumando `Guardar proyecto` `Ctrl+S` y `Guardar como...` `Ctrl+Shift+S`).

### Artefactos incluidos (`release/v1.2.0/`)
- `Instalar_Cota3D_v1.2.0.exe` *(Instalador Windows x64)*
- `Cota3D_v1.2.0_Portable_Win64.zip` *(Portable Windows x64)*
- `Cota3D_v1.2.0_Linux_x64.tar.gz` *(Portable Linux x64)*
- `Cota3D_v1.2.0_Linux_Kit.zip` *(Código fuente + instalador para Linux)*
- `Cota3D_v1.2.0_macOS_AppleSilicon.dmg` *(macOS M1/M2/M3/M4)*
- `Cota3D_v1.2.0_macOS_Intel.dmg` *(macOS x86_64)*
- `RELEASE_NOTES.md` y `SHA256SUMS.txt`

---

## [v1.1.0] — 2026-12-04

### Novedades principales
- **Ventana dedicada de Ajustes y Configuración (`⚙` / `Ctrl+,`):**
  - **Separación clara respecto de Ayuda (`?`):** *Ajustes* concentra toda la configuración de la aplicación dividida en **6 secciones** (*General e Interfaz*, *Usabilidad y Lienzo*, *Atajos de teclado*, *Predeterminados*, *Rendimiento y 3D*, *Diagnóstico y Respaldo*), mientras que *Ayuda* queda enfocada en guía visual, referencia rápida y créditos (con accesos directos a Ajustes).
  - **General, Idioma y Apariencia:** Selector en vivo entre **Español / English**, tema **Oscuro / Claro / Seguir sistema operativo**, **modo compacto de interfaz**, recordar ventana/última carpeta, y confirmaciones opcionales al cerrar con cotas o restaurar parámetros.
  - **Usabilidad y Lienzo:** Sensibilidad de rueda para zoom (`1.05×–1.40×`), invertir dirección de zoom, botón de paneo (`Izquierdo o medio` / `Solo medio` / `Derecho o medio`), toggles para protección de rueda en panel lateral y restauración por clic medio, radio OSNAP configurable (`6–30 px`), modo **OSNAP siempre activo**, y precisión de cotas de **`0` a `3` decimales**.
  - **Atajos de teclado (`27` acciones):** Tabla editable trasladada a *Ajustes* con nueva acción `Abrir Ajustes (Ctrl+,)` y buscador instantáneo sin tildes.
  - **Predeterminados de trabajo:** Norma (`ISO`/`ANSI`), hoja habitual, unidad de cotas, formato de rótulo, calibración fija de impresora (`X%`/`Y%`), autor y encabezado por defecto aplicables a pestañas nuevas o al plano actual.
  - **Rendimiento y Motor 3D:** Calidad de vista previa en lienzo (*Alta*, *Balanceada*, *Rápida*), límite de caché LRU en RAM (`16–160` hojas), suavizado rápido durante paneo, y umbrales configurables para modelos gigantes y aviso de mallas pesadas.
  - **Diagnóstico, Logs y Respaldo:** Control de nivel de log, tamaño máximo por archivo (`128–4096 KB`), retención (`2–50` sesiones), limpieza de logs antiguos, **Exportar / Importar `config.json`** y restablecimiento total a fábrica.

### Artefactos incluidos (`release/v1.1.0/`)
- `Instalar_Cota3D_v1.1.0.exe` *(Instalador Windows x64)*
- `Cota3D_v1.1.0_Portable_Win64.zip` *(Portable Windows x64)*
- `Cota3D_v1.1.0_Linux_x64.tar.gz` *(Portable Linux x64)*
- `Cota3D_v1.1.0_Linux_Kit.zip` *(Código fuente + instalador para Linux)*
- `Cota3D_v1.1.0_macOS_AppleSilicon.dmg` *(macOS M1/M2/M3/M4)*
- `Cota3D_v1.1.0_macOS_Intel.dmg` *(macOS x86_64)*
- `RELEASE_NOTES.md` y `SHA256SUMS.txt`

---

## [v1.0.1] — 2026-12-04

### Novedades principales
- **Indicadores de parámetros modificados y buscador tipo Orca Slicer:**
  - **Buscador de propiedades (`🔍` / `Ctrl+F`):** popup rápido con filtrado sin tildes; al seleccionar un parámetro, expande automáticamente su bloque colapsable, scrollea hasta el control y lo hace parpadear para ubicarlo al instante.
  - Cada parámetro cambiado respecto del valor de fábrica en el panel lateral izquierdo se marca en **naranja** junto con un botón **`↺` clickeable** para restaurarlo individualmente (además de botón **`↺`** superior en *PROPIEDADES* para restaurar todo a fábrica al instante).
  - Indicador **`●`** en el título de secciones colapsables con parámetros modificados.
- **Atajos de teclado de fábrica y personalizables (`Atajos y Controles`):**
  - **26 acciones mapeables** (abrir `Ctrl+O`, imprimir `Ctrl+P`, exportar PDF/PNG/SVG, zoom por teclado `Ctrl++` / `Ctrl+-`, ajustar vista `Ctrl+0`, nueva/duplicar/cerrar pestaña, alternar Modo Comparar, herramientas de acotación, buscador `Ctrl+F`, tema y más).
  - Editor interactivo dentro de **Ayuda (`?`) → Atajos y Controles** con `QKeySequenceEdit`, detección de conflictos, limpieza individual, restauración por acción o global a fábrica y persistencia en `config.json`.
- **Espacio de trabajo Multitab y Modo Comparar alineado:**
  - Barra de pestañas arriba del lienzo (`+` / `Ctrl+T` nueva pestaña, `⧉ Duplicar` compartiendo el mismo `LoadedModel` en memoria sin consumir RAM extra, doble clic para renombrar, reordenamiento y cierre).
  - Botón **Comparar** con barra superior única (`CompararHeaderBar`) por encima de ambos lienzos para que **Pestaña A y Pestaña B queden exactamente alineadas en altura (`Y`) y tamaño**, con botón **`Alinear ambos`**, **zoom y paneo sincronizados** más tabla comparativa en vivo con dimensiones globales (`X`, `Y`, `Z`), escala/papel y cotas manuales con diferencia exacta (**`Δ`** y **`%`**).
- **Guía de Ayuda, UX, Diagnóstico y Packaging:**
  - **Capturas de la Guía de Ayuda y documentación regeneradas** (`help_interfaz.png`, `help_comparar.png`, `help_acotar.png`, `help_corte.png`, `screenshot_01_step_dark_iram.jpg`, `screenshot_05_about_guide.png`).
  - **Clic medio (rueda)** sobre cualquier parámetro del panel lateral para restaurarlo a su valor de fábrica.
  - **Protección de rueda del mouse** en combos, spinboxes y sliders del panel lateral para scrollear sin alterar valores por accidente.
  - **Nivel de log configurable** (`OFF`, `ERROR`, `WARNING`, `INFO`, `DEBUG`) desde *Acerca de*, con archivos de sesión rotativos por tamaño (`512 KB`) y retención máxima de `10` logs dentro de la carpeta `logs/`.
  - Ventana **Acerca de** maximizable (botón maximizar + size grip).
  - Mensajes de error claros al intentar abrir archivos `.KN5` cifrados a nivel binario o con estructura no estándar.
  - Créditos y metadata actualizados a **MBMR 3D Works (Rodrigo Gelso)** con detalle técnico de **Gemini (Antigravity)**.

### Artefactos incluidos (`release/v1.0.1/`)
- `Instalar_Cota3D_v1.0.1.exe` *(Instalador Windows x64)*
- `Cota3D_v1.0.1_Portable_Win64.zip` *(Portable Windows x64)*
- `Cota3D_v1.0.1_Linux_x64.tar.gz` *(Portable Linux x64)*
- `Cota3D_v1.0.1_Linux_Kit.zip` *(Código fuente + instalador para Linux)*
- `Cota3D_v1.0.1_macOS_AppleSilicon.dmg` *(macOS M1/M2/M3/M4)*
- `Cota3D_v1.0.1_macOS_Intel.dmg` *(macOS x86_64)*
- `RELEASE_NOTES.md` y `SHA256SUMS.txt`

---

## [v1.0.0] — 2026-12-03

### Lanzamiento inicial
- Conversión directa de modelos **CAD** (`.STEP`, `.STP`, `.IGES`, `.IGS`, `.BREP`) vía OpenCASCADE (`cadquery-ocp`) y **mallas 3D** (`.STL`, `.OBJ`, `.3MF`, `.GLB`/`.GLTF`, `.KN5`, `.PLY`) a planos ortográficos a **escala real 1:1**.
- Vistas ortográficas **ISO (IRAM 4501 — 1er Diedro)** y **ANSI (3er Diedro)** con símbolo vectorial oficial en rótulo, rotación `±90°`, selección individual de piezas y **Corte / Sección `A-A`** interactivo (`%` / `mm`).
- Sistema completo de acotación técnica **IRAM 4513**: acotación lineal en 3 clics con **OSNAP (`Ctrl`)** y traba ortogonal (`Shift`), **Diámetros (`Ø`) y Radios (`R`)**, grips editables, unidades por cota (`mm`/`cm`/`m`/`in`) y historial `Ctrl+Z`/`Ctrl+Y`.
- Auto-tiling multi-hoja (`A5` a `A0`, `Carta`, `Oficio`, `Tabloide`) con solape, marcas de registro, barra de calibración `50 mm` y calibración fina de impresora (`X%`/`Y%`).
- Rótulo editable **IRAM 4508** (Compacto o Técnico con selector de calendario), grosores **IRAM 4502**, exportación vectorial **PDF 1:1**, **SVG**, **PNG** (150/300 DPI) e impresión directa (`Ctrl+P`).
- Cancelación segura con `Esc`, barra de progreso animada y soporte multiplataforma (**Windows**, **Linux**, **macOS Intel & Apple Silicon**).

### Artefactos incluidos (`release/v1.0.0/`)
- `Instalar_Cota3D_v1.0.exe`
- `Cota3D_v1.0_Portable_Win64.zip`
- `Cota3D_v1.0_Linux_x64.tar.gz`
- `Cota3D_v1.0_Linux_Kit.zip`
- `Cota3D_v1.0_macOS_AppleSilicon.dmg`
- `Cota3D_v1.0_macOS_Intel.dmg`
- `RELEASE_NOTES.md` y `SHA256SUMS.txt`
