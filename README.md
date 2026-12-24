<p align="center">
  <img src="docs/social_preview.png" alt="Cota3D — 3D Models to 1:1 Technical Blueprints, Exploded BOMs & Layered DXF" width="100%" />
</p>

<p align="center">
  <em>🙏 Huge thank you to everyone on Reddit (<code>r/3DPrintingTools</code>, <code>r/hobbycnc</code>, <code>r/lasercutting</code>, <code>r/Bazzite</code>) and GitHub — including <code>@lucasaz</code>, <code>u/Grimmsland</code>, and <code>u/CfaxAttax</code> — whose PRs, bug reports, and feedback directly shaped v1.9.0!</em>
</p>

<p align="center">
  <strong>🇬🇧 English</strong>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="README.es.md"><strong>🇪🇸 Español</strong></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="https://mbmr3dworks.github.io/Cota3D/"><strong>🌐 Project Website</strong></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="https://mbmr3dworks.github.io/Cota3D/lite/"><strong>📱 Try Cota3D Lite (Web, Android &amp; iOS)</strong></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="https://github.com/MBMR3DWorks/Cota3D/discussions"><strong>💬 Community Discussions</strong></a>
</p>

<p align="center">
  <strong>Convert any 3D model (STEP, STL, 3MF, OBJ, GLB, IGES, KN5) into a true 1:1 orthographic technical blueprint, exploded BOM & layered DXF/PDF/SVG drawing in seconds.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-1.9.0-2f6feb?style=flat-square" alt="Version" />
  <img src="https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20Android%20%7C%20iOS%20Web-2b7a5b?style=flat-square" alt="Platforms" />
  <img src="https://img.shields.io/badge/3D%20Input-STEP%20%7C%20STL%20%7C%203MF%20%7C%20OBJ%20%7C%20GLB%20%7C%20KN5-4b5563?style=flat-square" alt="3D Input" />
  <img src="https://img.shields.io/badge/2D%20Export-DXF%20%7C%20PDF%201%3A1%20%7C%20SVG%20%7C%20PNG%20300DPI-0ea5e9?style=flat-square" alt="2D Export" />
  <img src="https://img.shields.io/badge/License-MIT-64748b?style=flat-square" alt="License" />
</p>

---

**Cota3D** is a free, open-source, cross-platform desktop application for **makers, 3D printing enthusiasts, CNC/laser operators, engineering students, and CAD designers**. Drop any 3D CAD file (`.STEP`, `.STP`, `.IGES`, `.BREP`) or 3D mesh (`.STL`, `.3MF`, `.OBJ`, `.GLB`/`.GLTF`, `.KN5`) and automatically generate a **true-scale 1:1 orthographic engineering drawing**, **exploded assembly view with Bill of Materials (BOM)**, and **layered 1:1 `.DXF` / vector `.PDF` / `.SVG`** — without configuring complex CAD drawing sheets by hand.

### Built for real-world workflows
- **Test-fit before 3D printing:** Print a true **1:1 paper template** (including multi-page tiled posters with cut marks & alignment crosshairs and a `50.0 mm` ruler verification bar) to test PCBs, bearings, or fasteners directly on paper before spending hours printing.
- **STEP/STL to Clean Layered DXF for CNC & Laser Cutting:** Export clean 1:1 **R2010 `.DXF`** files in millimeters with dedicated layers (`CONTORNOS`, `OCULTAS`, `EJES`, `COTAS`, `ROTULO`), **closed `LWPOLYLINE` contours** with overlapping-edge deduplication & collinear merging, and a **Laser / CAM outlines-only** mode ready for LightBurn, AutoCAD, LibreCAD, or CAM. Circles/arcs are **exact analytical B-Rep curves** on `.STEP`/`.IGES` models and **coplanar fitted circles** on triangulated `.STL`/`.OBJ` meshes.
- **Assembly Documentation & Technical School Standards:** Generate **exploded views**, **draggable numbered balloons**, **adaptive 1/2-column BOM tables**, **IRAM 4503 `Tecnico` technical lettering**, **ISO (1st-angle)** or **ANSI (3rd-angle)** projection symbols, **cross-sections (`A-A`)**, and editable **IRAM 4508** title blocks.

<p align="center">
  <img src="docs/demo_cota3d.gif" alt="Cota3D Live Demo — STEP Exploded View, 3D Shading, Exterior Angles & 1:1 Export" width="95%" />
</p>

<p align="center">
  <strong>Real 1:1 Exported Sample PDFs:</strong>
  &nbsp;<a href="docs/abrecartas_V4_FINAL_Blueprint_1to1.pdf">📄 M9 Letter Opener (STEP + Exploded + BOM)</a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="docs/Xbox360_Slim_RF_Pico_Case_FullAssembly_Blueprint_1to1.pdf">📄 Xbox 360 RF Case (Full Assembly + BOM)</a>
</p>

> **📱 Cota3D Lite v1.2.1 (Browser PWA for Android, iOS & PC + Signed Android `.apk`):** Want to test 1:1 blueprints right now with **zero installation**? Open **[Cota3D Lite in your browser](https://mbmr3dworks.github.io/Cota3D/lite/)** (works on Android, iPhone/iPad Safari & desktop browsers) or install the signed **[Cota3D_Lite_v1.2.1.apk (2.5 MB)](https://github.com/MBMR3DWorks/Cota3D/releases/download/v1.9.0/Cota3D_Lite_v1.2.1.apk)** on Android.

### Cota3D Desktop vs. Cota3D Lite

| Capability | 💻 Cota3D Desktop (`v1.9.0`) | 📱 Cota3D Lite (`v1.2.1` Web / Android / iOS) |
| :--- | :--- | :--- |
| **Engine & Capacity** | Native OpenCASCADE + NumPy (large STEP assemblies & 900k+ tri meshes) | 100% in-browser WASM/JS (best for quick lightweight parts; limited by mobile browser RAM) |
| **Hidden Lines & Views** | Exact analytical CAD HLR, 6 ortho views, Section `A-A`, Cavalier 45°, Move Views | Z-buffer hidden lines, Top/Front/Right/Left/Isometric |
| **Dimensioning** | Linear 3-click, Ø/R, ∠ 4-click, `◎ PCD` Bolt Circle, Leader Notes, OSNAP `Ctrl`/`Shift` | Quick tap-to-measure point-to-point distance |
| **Exports** | 5-layer & **Laser-clean `LWPOLYLINE` DXF**, 1:1 multi-page tiled PDF, SVG, PNG 300 DPI | 1:1 single-sheet Print/PDF, layered DXF, SVG, PNG 300 DPI + mobile Share |
| **Best For** | Full workshop blueprints, laser/CNC cutting, multi-page 1:1 templates & heavy assemblies | Zero-install quick checks & pocket 1:1 drawings on your phone or tablet |

---

## Interface & Mode Gallery

| v1.7.0: 3D Shaded STEP Assembly + Exploded + BOM + `Tecnico` Font | Multi-Part STEP Blueprint with 3D Shading & Balloons |
| :---: | :---: |
| ![Xbox 360 Shaded Exploded BOM](docs/screenshot_09_xbox_shaded_exploded.jpg) | ![Abrecartas M9 Shaded Exploded](docs/screenshot_10_abrecartas_exploded_shaded.jpg) |

| 4-Click Exterior Angular Dimension (`49.0°`) | 2-Click Leader Callout Note (`M2.5x6`) |
| :---: | :---: |
| ![Exterior Angular Dim 49 deg](docs/screenshot_11_exterior_angle_49deg.png) | ![Leader Note M2.5x6](docs/screenshot_12_leader_note_m25.jpg) |

| STL Mesh: Auto Hole Centerlines (`+` IRAM 4502) + 3D Shading | Exact STEP HLR Blueprint in Dark Mode + IRAM 4513 Dimensions |
| :---: | :---: |
| ![STL Hole Centerlines](docs/screenshot_13_mbmr_centerlines_stl.jpg) | ![STEP Dark Mode Blueprint](docs/screenshot_01_step_dark_iram.jpg) |

| Light Mode + Classic Blueprint + Section `A-A` | High-Poly `.KN5` Mesh (907k triangles — Toyota Cressida RX60 '81) + HUD |
| :---: | :---: |
| ![Blueprint and Section A-A](docs/screenshot_02_blueprint_section_light.jpg) | ![Toyota Cressida KN5 in CAD Dark](docs/screenshot_03_kn5_cressida_cad_dark.jpg) |

| Exploded View (Smart Auto) + Numbered Balloons | Independent Sheet 2: 21-Part Assembly + BOM Table |
| :---: | :---: |
| ![Smart Exploded View & Balloons](docs/screenshot_07_exploded_xbox_case.jpg) | ![Sheet 2 Assembly & BOM](docs/screenshot_08_assembly_sheet_bom.jpg) |

| Welcome Drop Zone | Settings & Preferences (`⚙`) |
| :---: | :---: |
| ![Welcome Screen](docs/screenshot_04_welcome_screen.png) | ![Settings Dialog](docs/screenshot_06_settings.png) |

| Quick Guide & About (`?`) | Side-by-Side Aligned Compare Mode |
| :---: | :---: |
| ![About & Quick Guide](docs/screenshot_05_about_guide.png) | ![Compare Mode](assets/help_comparar.png) |

---

## Key Features

- **1:1 Clean Layered & Laser/CAM `.DXF` Export (`ezdxf`) (v1.5.0–v1.9.0):**
  - Exports **DXF R2010** in exact millimeters (`$MEASUREMENT=1`, `$INSUNITS=4`) organized into 5 CAD layers: **`CONTORNOS`** (visible outlines), **`OCULTAS`** (dashed hidden edges), **`EJES`** (centerlines & trails), **`COTAS`** (dimensions & notes), and **`ROTULO`** (border, title block, balloons & BOM).
  - **Laser / CAM Geometry Optimization:** Automatically deduplicates overlapping edges, merges collinear micro-segments, and chains connected edges into clean closed **`LWPOLYLINE`** loops — plus a dedicated **`Laser / CAM DXF (outlines only 1:1)`** export mode for LightBurn/RDWorks.
  - Emits **exact analytical `CIRCLE`/`ARC` entities** on `.STEP`/`.IGES` CAD models and **coplanar fitted circles** on triangulated `.STL`/`.OBJ` meshes (without duplicate segmented polylines).
  - Supports multi-sheet export (`_Plano.dxf` + `_Ensamble.dxf`) when **Assembly View on Separate Sheet** is active.
- **Bundled `Tecnico` Technical Font (IRAM 4503, SIL OFL):**
  - Ships with all **4 variants of `Tecnico`** (*Regular / Fino*, *Italic 75° / Fino Inclinado*, *Bold / Grueso*, and *Bold Italic / Grueso Inclinado*) plus *Monospace (Consolas / DejaVu Sans Mono)*, selectable live for dimensions, title blocks, balloons, and BOM tables.
- **Complete Technical Dimensioning & Annotations (IRAM 4513 / ISO / ANSI):**
  - **Linear 3-click (`Acotar`):** `Click 1 (P1)` → `Click 2 (P2)` → `Click 3` to pull the dimension line outside the part with fine extension lines, 4:1 filled arrowheads, `Ctrl` **OSNAP** (hole centers `⊙`, vertices `□`, edges `◇`), and `Shift` `0°/90°` lock.
  - **Diameter (`Ø`) & Radius (`R`):** Automatic circle, hole, and fillet arc detection on both CAD and mesh views; right-click toggles `Ø ↔ R`.
  - **Angular (`∠` in 4 clicks):** `Vertex → Arm 1 → Arm 2 → Click 4` to freely place the arc radius outside the part or flip it to the exterior vertical-angle quadrant with clean extension lines and a draggable green grip.
  - **Leader Notes (`Nota` in 2 clicks) & Automatic Hole Centerlines (`+` IRAM 4502):** Editable callout notes with arrowheads and automatic dash-dot centerlines through detected orthographic holes.
  - **View-anchored & Editable:** Draggable grips, per-dimension or global units (`mm`, `cm`, `m`, `in`), precision (`0–3` decimals), and automatic reflow when changing scale or toggling cross-sections.
- **Multi-Part STEP Assemblies (`XCAFDoc`), Exploded View, Draggable Balloons & BOM:**
  - Reads multi-part `.STEP`/`.STP` assemblies preserving hierarchy, part names (with `MANIFOLD_SOLID_BREP` fallback), colors, and transforms.
  - **Exploded View** in **`Smart Auto`**, **`X / Y / Z Axis`**, or **`3D Radial`** modes over **Isometric** or **Cavalier (45°)** base views, with `0–200%` separation, dotted trajectory trails, and optional **3D technical flat shading**.
  - **Draggable Numbered Balloons (`1, 2, 3...`):** Drag any balloon directly on the canvas with automatic leader re-anchoring, double-click / middle-click / context menu reset to auto, Undo/Redo, and `.cota3d` persistence.
  - **Adaptive BOM Table & Separate Assembly Sheet:** Automatically scales row height and splits into **2 columns** for large assemblies without truncating items, includes **`Edit BOM...`** & **`Assembly Sheet Only`**, and supports **Sheet 1 (Orthographic Plan) + Sheet 2 (Assembly + BOM)** inside the same tab, exported together to PDF, DXF, PNG, or Print.
- **Native CAD & High-Performance Mesh Engine (No FreeCAD required):**
  - **Exact CAD HLR:** `.STEP`, `.STP`, `.IGES`, `.IGS`, `.BREP` via OpenCASCADE (`cadquery-ocp`) with exact visible and dashed hidden lines.
  - **Vectorized NumPy Mesh Engine:** `.STL` (binary/ASCII), `.OBJ`, `.3MF`, `.GLB`/`.GLTF`, and `.KN5` (*Assetto Corsa*), capable of projecting **900k+ triangles** in seconds with adjustable crease angle (`°`) and per-part visibility toggles.
- **2-Phase Orthographic Layout, Sims-Style `Move Views` & True 1:1 Multi-Page Tiling:**
  - Strict 2-phase layout (compact aligned ISO/ANSI orthographic block first; Isometric, Cavalier 45°, and Section `A-A` placed in free pockets).
  - Interactive **`Move Views` (`Ctrl+Shift+V`)** with live green/red collision validation, multi-select (`Ctrl+Click` or marquee box), and smart auto-reflow.
  - Scales `1:1`, `1:2`, `1:5`, `1:10`, `1:20`, `2:1`, and `Fit to 1 Sheet` across **`A5`–`A0`**, **`Letter`**, **`Legal`**, and **`Tabloid`** with seamless multi-page tiling, overlap margins, cut lines, registration crosshairs (`+`), and printer `X% / Y%` calibration.
- **Multitab Workspace, Side-by-Side Compare, `.cota3d` Projects & Auto-Updater:**
  - Browser-style tabs (`Ctrl+T`, duplicate without duplicating mesh RAM), synchronized **Side-by-Side Compare** (`Δ mm` & `%` table), per-tab **`.cota3d`** editable project files, Blender-style configurable autosave, **50-step unified Undo/Redo (`Ctrl+Z`/`Ctrl+Y`)**, **English / Spanish UI**, Dark / Light / System themes, **31 customizable hotkeys**, and built-in **GitHub Releases Auto-Updater** with SHA-256 verification.

---

## Quick Download (No Python Required)

Go to **[Releases](../../releases)** and download the latest build (`v1.9.0`) for your OS:

| Platform | Package | Notes |
| :--- | :--- | :--- |
| **Windows x64 (Installer)** | `Instalar_Cota3D_v1.9.0.exe` | Standard Windows installer (no admin required) |
| **Windows x64 (Portable)** | `Cota3D_v1.9.0_Portable_Win64.zip` | Unzip and run `Cota3D.exe` |
| **Linux x86_64 (Flatpak)** | `Cota3D_v1.9.0_x86_64.flatpak` | Single-file bundle (`flatpak install --user Cota3D_v1.9.0_x86_64.flatpak`), ideal for **Bazzite** / SteamOS / Fedora |
| **Linux x86_64 (Portable)** | `Cota3D_v1.9.0_Linux_x64.tar.gz` | Works on Debian, Ubuntu, **Bazzite**, Fedora, Arch; run `./instalar_icono.sh` for menu shortcut |
| **macOS Apple Silicon** | `Cota3D_v1.9.0_macOS_AppleSilicon.dmg` | M1 / M2 / M3 / M4 — drag `Cota3D.app` to Applications |
| **macOS Intel (x86_64)** | `Cota3D_v1.9.0_macOS_Intel.dmg` | Drag `Cota3D.app` to Applications |
| **Android & iOS (Cota3D Lite)** | `Cota3D_Lite_v1.2.1.apk` | Signed 2.5 MB native Android APK with live auto-update (or open the **[Web PWA](https://mbmr3dworks.github.io/Cota3D/lite/)** on Android, iPhone/iPad & PC) |

> **macOS note:** Because the app is not notarized with a paid Apple Developer certificate, on first launch use **Right-click → Open → Open**, or run `xattr -cr /Applications/Cota3D.app` in Terminal.

---

## Run or Build from Source

### Requirements
- Python 3.11 or 3.12 (`pip install -r requirements.txt`)

### Windows
```bat
python -m venv .build_venv
.build_venv\Scripts\pip install -r requirements.txt pyinstaller
.build_venv\Scripts\python app.py
```
Build portable ZIP + Inno Setup installer:
```bat
Compilar_Todo.bat
```

### Linux (Debian / Ubuntu / Bazzite / Fedora)
On Debian/Ubuntu, install base Qt/OpenGL libraries if missing:
```bash
sudo apt install -y python3-venv libgl1 libegl1 libxkbcommon0 libxcb-cursor0
```
User-space install (no `sudo`, works on immutable distros like **Bazzite**):
```bash
chmod +x instalar_linux.sh
./instalar_linux.sh
```
Or build the standalone `.tar.gz` bundle:
```bash
chmod +x compilar_linux.sh
./compilar_linux.sh
```

### macOS (Apple Silicon & Intel)
```bash
python3 -m venv .build_venv_macos
.build_venv_macos/bin/pip install -r requirements.txt pyinstaller
.build_venv_macos/bin/python app.py
```
Or build `.app` + `.dmg`:
```bash
chmod +x compilar_macos.sh
./compilar_macos.sh
```

### Run Unit Tests
```bash
python -m unittest discover -s tests -v
```

---

## Credits

- **Original concept, product design, testing & technical direction:** **MBMR 3D Works (Rodrigo Gelso)**
- **Architecture, software engineering & cross-platform pipelines:** **Gemini (Antigravity)**
- **Bundled technical font:** **Tecnico** by Cristhian Gómez (SIL Open Font License 1.1, IRAM 4503 inspired)

Released under the **MIT License**.
