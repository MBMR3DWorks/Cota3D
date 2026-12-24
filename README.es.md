<p align="center">
  <img src="docs/social_preview_es.png" alt="Cota3D — Planos técnicos 1:1, Vista Explotada + BOM y DXF con capas" width="100%" />
</p>

<p align="center">
  <em>🙏 Muchas gracias a toda la comunidad de Reddit (<code>r/3DPrintingTools</code>, <code>r/hobbycnc</code>, <code>r/lasercutting</code>, <code>r/Bazzite</code>) y GitHub — especialmente a <code>@lucasaz</code>, <code>u/Grimmsland</code> y <code>u/CfaxAttax</code> — ¡sus PRs, reportes y feedback hicieron posible la v1.9.0!</em>
</p>

<p align="center">
  <a href="README.md"><strong>🇬🇧 English</strong></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <strong>🇪🇸 Español</strong>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="https://mbmr3dworks.github.io/Cota3D/"><strong>🌐 Web del Proyecto</strong></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="https://mbmr3dworks.github.io/Cota3D/lite/"><strong>📱 Probar Cota3D Lite (Web, Android e iOS)</strong></a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="https://github.com/MBMR3DWorks/Cota3D/discussions"><strong>💬 Comunidad (Discussions)</strong></a>
</p>

<p align="center">
  <strong>De tu modelo 3D a un plano técnico real 1:1, listo para imprimir, verificar con piezas físicas o enmarcar.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Versi%C3%B3n-1.9.0-2f6feb?style=flat-square" alt="Version" />
  <img src="https://img.shields.io/badge/Plataformas-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20Android%20%7C%20iOS%20Web-2b7a5b?style=flat-square" alt="Platforms" />
  <img src="https://img.shields.io/badge/CAD%20%26%20Mallas-STEP%20%7C%20STL%20%7C%20OBJ%20%7C%203MF%20%7C%20GLB%20%7C%20KN5-4b5563?style=flat-square" alt="Formats" />
  <img src="https://img.shields.io/badge/Licencia-MIT-64748b?style=flat-square" alt="License" />
</p>

---

**Cota3D** es una aplicación de escritorio gratuita y multiplataforma diseñada para makers, diseñadores 3D, estudiantes de escuelas técnicas e ingenieros que quieren convertir cualquier modelo 3D (`.STEP`, `.STL`, `.OBJ`, `.3MF`, `.GLB`/`.GLTF`, `.IGES`, `.KN5`) en un **plano técnico ortográfico a escala exacta 1:1** en segundos — sin necesidad de configurar láminas manualmente en un CAD pesado.

Ideal para:
- Imprimir un plano **1:1 en papel** y presentar tus PCBs, tornillos o piezas físicas encima antes de gastar horas de impresión 3D.
- Presentar proyectos técnicos con **rótulo editable norma IRAM 4508**, cotas **IRAM 4513** (`mm`, `cm`, `m`, `in`, `Ø`, `R`), cortes/secciones y símbolo oficial **ISO / ANSI**.
- Armar pósters o cuadros técnicos de piezas o vehículos completos en estilo **Blueprint Clásico**, **Blanco Técnico** o **CAD Oscuro** (en `A5` a `A0`, `Carta`, `Oficio`, `Tabloide` o divididos automáticamente en mosaico multi-hoja).

<p align="center">
  <img src="docs/demo_cota3d.gif" alt="Demo en vivo de Cota3D — Vista Explotada, Sombreado 3D, Ángulos Exteriores y Exportación 1:1" width="95%" />
</p>

<p align="center">
  <strong>Láminas PDF 1:1 reales exportadas con Cota3D:</strong>
  &nbsp;<a href="docs/abrecartas_V4_FINAL_Blueprint_1to1.pdf">📄 Abrecartas M9 (STEP + Explotada + BOM)</a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="docs/Xbox360_Slim_RF_Pico_Case_FullAssembly_Blueprint_1to1.pdf">📄 Carcasa Xbox 360 RF (Ensamble + BOM)</a>
</p>

> **📱 Cota3D Lite v1.2.1 (Web PWA para Android, iOS y PC + `.apk` Nativo para Android):** ¿Querés probar planos técnicos 1:1 ahora mismo **sin instalar nada**? Abrí **[Cota3D Lite en tu navegador](https://mbmr3dworks.github.io/Cota3D/lite/)** (compatible con Android, iPhone/iPad Safari y PC) o instalá el **[Cota3D_Lite_v1.2.1.apk (2.5 MB)](https://github.com/MBMR3DWorks/Cota3D/releases/download/v1.9.0/Cota3D_Lite_v1.2.1.apk)** en tu celular Android.

### Cota3D Desktop vs. Cota3D Lite

| Capacidad | 💻 Cota3D Desktop (`v1.9.0`) | 📱 Cota3D Lite (`v1.2.1` Web / Android / iOS) |
| :--- | :--- | :--- |
| **Motor y capacidad** | OpenCASCADE nativo + NumPy (ensambles STEP grandes y mallas de 900k+ triángulos) | 100% en el navegador (WASM/JS), pensado para piezas rápidas y livianas (limitado por RAM móvil) |
| **Vistas y líneas ocultas** | HLR analítico exacto, 6 vistas ortográficas, Corte `A-A`, Caballera 45°, Mover vistas | Líneas ocultas por Z-buffer, Planta/Frente/Der./Izq./Isométrica |
| **Acotación** | Lineal 3 clics, Ø/R, ∠ 4 clics, `◎ PCD` (círculo de pernos), Notas, OSNAP `Ctrl`/`Shift` | Medición táctil rápida punto a punto |
| **Exportación** | DXF 5 capas + **DXF Láser/CAM (`LWPOLYLINE` cerradas)**, PDF 1:1 multi-hoja, SVG, PNG 300 DPI | PDF/Impresión 1:1 en 1 hoja, DXF con capas, SVG, PNG 300 DPI + Compartir |
| **Ideal para** | Planos completos de taller, corte láser/CNC, plantillas 1:1 multi-hoja y ensambles pesados | Salir del paso desde el celular o tablet sin instalar nada |

---

## Galería de interfaz y modos

| v1.7.0: Ensamble STEP con Sombreado 3D + Explotada + BOM + `Tecnico` | Plano STEP Multi-Pieza con Sombreado 3D y Globos |
| :---: | :---: |
| ![Xbox 360 Explotada y BOM](docs/screenshot_09_xbox_shaded_exploded.jpg) | ![Abrecartas M9 Explotada](docs/screenshot_10_abrecartas_exploded_shaded.jpg) |

| Cota Angular Exterior en 4 Clics (`49.0°`) | Nota con Flecha en 2 Clics (`M2.5x6`) |
| :---: | :---: |
| ![Cota Angular Exterior 49°](docs/screenshot_11_exterior_angle_49deg.png) | ![Nota con flecha M2.5x6](docs/screenshot_12_leader_note_m25.jpg) |

| Malla STL: Líneas de Centro Automáticas (`+` IRAM 4502) + Sombreado 3D | Plano STEP en Modo Oscuro + Cotas IRAM 4513 |
| :---: | :---: |
| ![STL Líneas de centro](docs/screenshot_13_mbmr_centerlines_stl.jpg) | ![STEP Modo Oscuro](docs/screenshot_01_step_dark_iram.jpg) |

| Modo Claro + Blueprint Clásico + Corte `A-A` | Malla `.KN5` (907k triángulos — Toyota Cressida RX60 '81) + HUD |
| :---: | :---: |
| ![Blueprint y Corte A-A](docs/screenshot_02_blueprint_section_light.jpg) | ![Toyota Cressida KN5 en CAD Oscuro](docs/screenshot_03_kn5_cressida_cad_dark.jpg) |

| Pantalla inicial (arrastrar o hacer clic) | Ventana de Ajustes y Configuración (`⚙`) |
| :---: | :---: |
| ![Pantalla inicial](docs/screenshot_04_welcome_screen.png) | ![Ajustes y Configuración Cota3D](docs/screenshot_06_settings.png) |

| Guía rápida y Acerca de (`?`) | Modo Comparar alineado lado a lado |
| :---: | :---: |
| ![Ayuda y Acerca de Cota3D](docs/screenshot_05_about_guide.png) | ![Modo Comparar](assets/help_comparar.png) |

| Vista Explotada Smart + Globos numerados (Ensamble STEP) | Hoja 2 independiente: Ensamble 21 piezas + Tabla BOM |
| :---: | :---: |
| ![Vista Explotada Smart y Globos](docs/screenshot_07_exploded_xbox_case.jpg) | ![Hoja 2 Ensamble y Tabla BOM](docs/screenshot_08_assembly_sheet_bom.jpg) |

---

## Características principales

- **Novedades v1.5.0 – v1.9.0 (DXF Láser/CAM limpio, Tutorial Rápido, `◎ PCD`, `Tecnico` IRAM 4503 y 8 Idiomas):**
  - **Exportación `.DXF` 1:1 limpia para CAD, Láser y CNC (`ezdxf`):** genera archivos DXF **R2010** en milímetros reales con 5 capas estándar (**`CONTORNOS`**, **`OCULTAS`**, **`EJES`**, **`COTAS`**, **`ROTULO`**), pase automático de deduplicación de aristas superpuestas, fusión de micro-segmentos colineales y encadenado en **`LWPOLYLINE` cerradas**, más modo directo **`DXF Láser / CAM (solo contornos 1:1)`** listo para LightBurn/RDWorks. En modelos `.STEP`/`.IGES` emite **círculos/arcos analíticos B-Rep exactos**, y en mallas trianguladas `.STL`/`.OBJ` reconstruye **círculos ajustados coplanares (fitted)**.
  - **Tipografía técnica `Tecnico` (IRAM 4503, SIL OFL):** incluida de serie con sus **4 variantes seleccionables** (*Tecnico Fino*, *Tecnico Fino Inclinado 75°*, *Tecnico Grueso* y *Tecnico Grueso Inclinado*) además de *Monoespaciada (Consolas)*.
  - **Cotas angulares (`∠`) en 4 clics con ubicación exterior:** `Vértice → Lado 1 → Lado 2 → Clic 4 afuera` para elegir el radio y volcar el arco al exterior del vértice (opuesto por el vértice) sin pisar la pieza, con *grip* verde arrastrable, líneas auxiliares limpias y flechas externas en arcos angostos.
  - **Notas con flecha (`Nota` en 2 clics) y Líneas de centro automáticas (`+` IRAM 4502):** anotaciones técnicas editables y ejes trazo-punto automáticos en todos los agujeros detectados de las vistas ortográficas.
  - **Globos numerados arrastrables directamente en el lienzo:** reubicá cualquier globo de la Vista Explotada con reanclaje automático de su línea guía, doble clic / clic medio / menú contextual para restaurar a automático, `Ctrl+Z`/`Ctrl+Y` y guardado en `.cota3d`.
  - **Rótulo inteligente por pestaña y Tabla BOM adaptativa:** conserva datos globales (*autor*, *encabezado*, *revisor*) sin arrastrar títulos de piezas anteriores, y la tabla BOM se adapta automáticamente en **1 o 2 columnas** para ensambles largos sin truncar ítems.
- **Ensambles STEP (`XCAFDoc`), Vista Explotada, Globos y Tabla BOM:**
  - Lectura multi-pieza de ensambles `.STEP`/`.STP` preservando jerarquía, nombres de instancia/definición (con fallback a nombres de sólidos BREP), colores y transformaciones reales.
  - Proyección de **Vista Explotada** en modo **`Automático (Smart)`**, **`Eje X/Y/Z`** o **`Radial 3D`** sobre base **Isométrica (ISO)** o **Caballera (45°)**, con separación `0–200 %`, trazas punteadas y **sombreado técnico 3D** opcional.
  - **Globos numerados (`1, 2, 3...`)** arrastrables con enrutamiento inteligente anti-cruces y **Tabla BOM adaptativa** (1 o 2 columnas para ensambles largos, diálogo **`Editar Tabla BOM...`**, botón **`⚡ Solo Lámina de Ensamble`**) más modo **`Vista de ensamble en hoja aparte`** (`Hoja 1: Plano` + `Hoja 2: Ensamble` navegables y exportables juntos en PDF, DXF o impresión).
- **Auto-actualizador integrado (GitHub Releases):**
  - Verificación automática o manual de nuevas versiones desde *Acerca de / Ajustes*, descarga con validación **SHA-256** e instalación silenciosa con reinicio automático en Windows, Linux y macOS.

- **Soporte nativo de CAD y Mallas (sin FreeCAD instalado):**
  - **CAD vectorial exacto:** `.STEP`, `.STP`, `.IGES`, `.IGS`, `.BREP` mediante OpenCASCADE (`cadquery-ocp`) con aristas visibles sólidas y ocultas punteadas matemáticas.
  - **Mallas 3D de alto rendimiento:** `.STL` (binario/ASCII), `.OBJ`, `.3MF`, `.GLB` / `.GLTF` y `.KN5` (*Assetto Corsa*), con motor NumPy vectorizado multi-núcleo capaz de proyectar mallas de **900k+ triángulos** en segundos, filtro de ángulo de aristas editable (`°` + slider) y selector de piezas individuales.
- **Proyecciones ortográficas reales y alineadas:**
  - Norma **ISO (1er Diedro / IRAM 4501)** y **ANSI (3er Diedro)** con su **símbolo oficial de proyección** dibujado en vector dentro del rótulo.
  - Planta, Frente, Perfiles (Derecho/Izquierdo), Inferior, Posterior, Isométrica y **Caballera (45° — IRAM 4540)** con acomodo automático en **2 fases estrictas** (bloque ortográfico compacto sin columnas fantasma primero, vistas secundarias en huecos libres después).
  - Herramienta **`Mover vistas` estilo *Los Sims* (`Ctrl+Shift+V`)** para reubicar libremente *Isométrica*, *Caballera*, *Corte A-A* o todo el *Bloque Ortográfico en grupo* con validación en vivo **Verde / Rojo** (respeta márgenes, rótulo IRAM, barra de `50 mm` y cotas ancladas), doble clic para volver a automático y guardado por pestaña en `.cota3d`.
  - Rotación rápida **`±90°` en X, Y, Z**, selector de eje vertical (`Z-up` / `Y-up`) y conversión de unidades de archivo (`mm`, `cm`, `m`, `in`).
- **Acotación técnica completa (Norma IRAM 4513):**
  - **Lineal en 3 clics (`Acotar`):** `Clic 1 (P1)` → `Clic 2 (P2)` → `Clic 3` para ubicar la cota afuera de la pieza con líneas auxiliares finas y flechas rellenas 4:1, manteniendo `Ctrl` para **OSNAP** (centros `⊙`, vértices `□`, aristas `◇`) y `Shift` para traba ortogonal `0°/90°`.
  - **Diámetros (`Ø`) y Radios (`R`):** detección automática de agujeros, círculos y bordes redondeados (*fillets*) en modelos CAD y mallas, con clic derecho para alternar `Ø ↔ R` y brazo horizontal según IRAM 4513.
  - **Ángulos (`∠` en 4 clics), Notas con flecha (`Nota`) y Líneas de centro (`+` IRAM 4502):** acotación angular con colocación exterior/interior libre, notas técnicas con punta de flecha y ejes trazo-punto automáticos en agujeros.
  - **Edición directa y segura:** *grips* arrastrables para reubicar extremos o brazos, **anclaje automático a cada vista** (las cotas acompañan a su vista al activar Cortes `A-A` o cambiar la escala), **unidades globales o por cota** (`mm`, `cm`, `m`, `in`), historial **`Ctrl+Z` / `Ctrl+Y`** y borrado con **`Supr`**.
- **Escala exacta 1:1 + Auto-Tiling multi-hoja:**
  - Escalas `1:1`, `1:2`, `1:5`, `1:10`, `1:20`, `2:1` y **`Ajustar a 1 hoja`** con cálculo exacto y protección automática al abrir modelos a escala real (autos/aviones).
  - Formatos **`A5`**, **`A4`**, **`A3`**, **`A2`**, **`A1`**, **`A0`**, **`Carta`**, **`Oficio`** y **`Tabloide`**.
  - Mosaico continuo multi-hoja con solape configurable, líneas de corte punteadas, cruces de registro (`+`), caché LRU por viewport, una sola barra de calibración (`50.0 mm` en `A1`) y un solo rótulo abajo a la derecha.
- **Cortes, Rótulo y Exportación:**
  - **Cortes / Secciones (`CORTE A-A`)** en planos X, Y o Z con casilleros editables en **`%` y `mm` exactos** sincronizados con el slider.
  - **Rótulo técnico editable** (Compacto `14 mm` o IRAM 4508 `22 mm`) con memoria automática entre sesiones, grosores IRAM 4502 configurables y calibración fina de impresora (`X%` / `Y%`).
  - **Exportación e Impresión directa (`Ctrl+P`):** **PDF Vectorial 1:1** (600 DPI), **DXF 1:1 con capas**, **PNG 300 / 150 DPI** y **SVG Vectorial**.
  - Interfaz moderna con **Modo Oscuro / Modo Claro**, panel lateral colapsable (`Ctrl+B`), HUD flotante (`Info / Coords`), recuadro inicial clickeable y guía rápida integrada (`?`).
- **Proyectos editables por pestaña (`.cota3d`) + Autoguardado estilo Blender:**
  - Guardá la pestaña activa (**`Guardar ▾`** / `Ctrl+S` / `Ctrl+Shift+S`) en un archivo **`.cota3d`** con ruta relativa + absoluta al modelo 3D, piezas activas, rotación, corte `A-A`, parámetros, rótulo y todas las cotas manuales (con relink guiado si moviste o renombraste el modelo 3D).
  - **Autoguardado automático configurable** en *Ajustes → General e Interfaz* (activar/desactivar, intervalo en minutos de `1` a `60`, copias de respaldo en `autosave/` y opción de guardar también directo sobre `.cota3d` guardados).
- **Ventana dedicada de Ajustes y Configuración (`⚙` / `Ctrl+,`):**
  - **Aplicación instantánea por diferencia:** al guardar ajustes solo se actualiza el parámetro o subsistema cambiado sin recargar estilos ni caché innecesariamente.
  - **6 secciones especializadas:** *General e Interfaz* (idioma **Español / English**, tema Oscuro / Claro / **Seguir al sistema**, **modo compacto**, autoguardado, confirmaciones y memoria de sesión), *Usabilidad y Lienzo* (sensibilidad de zoom, invertir rueda, botón de paneo, toggles de rueda lateral/clic medio, radio e imán OSNAP siempre activo, precisión de `0` a `3` decimales en cotas), *Atajos de teclado*, *Predeterminados de trabajo* (norma, papel, unidad, calibración fija, autor y encabezado), *Rendimiento y 3D* (calidad de vista previa, caché LRU de hojas, suavizado rápido y umbrales de modelos grandes/mallas) y *Diagnóstico y Respaldo* (nivel/tamaño/retención de logs y exportar/importar `config.json`).
- **Indicadores de parámetros modificados, buscador e íconos vectoriales:**
  - **Buscador de propiedades tipo Orca Slicer (`Ctrl+F`):** filtrá cualquier parámetro por nombre o palabra clave sin importar tildes; al elegirlo, expande su bloque, hace scroll automático y parpadea para ubicarlo al instante.
  - Íconos vectoriales HiDPI nítidos en encabezados y cada parámetro modificado en **naranja** junto a su flecha de restaurar, **clic medio en el encabezado de cualquier sección** para restaurar toda la sección entera a valores de fábrica, más protección de rueda lateral.
- **Atajos de teclado de fábrica y personalizables:**
  - **31 acciones mapeables** (abrir, guardar `Ctrl+S` / `Ctrl+Shift+S`, imprimir, exportar PDF/DXF/PNG/SVG, zoom `Ctrl++` / `Ctrl+-` / `Ctrl+0`, ajustar vista, **Mover vistas `Ctrl+Shift+V`**, **Deshacer/Rehacer global `Ctrl+Z` / `Ctrl+Y`** para parámetros, vistas, globos y cotas, nueva/duplicar/cerrar pestaña, comparar, acotar, buscar, Ajustes `Ctrl+,`, tema y más) editables en vivo desde **Ajustes (`⚙`) → Atajos de teclado** con buscador, detección de conflictos y guardado automático.
- **Espacio de trabajo Multitab y Modo Comparar alineado:**
  - Múltiples pestañas dentro del proyecto con **botón `+` estilo navegador pegado a la última pestaña** (`Ctrl+T`), `⧉ Duplicar` compartiendo el modelo 3D sin duplicar RAM y doble clic para renombrar.
  - **Comparar lado a lado** con barra superior única (`A vs B`), **planos A y B perfectamente alineados horizontal y verticalmente** (`Alinear ambos`), **zoom y paneo sincronizados** más tabla en vivo con diferencias (`Δ mm` y `%`) de dimensiones y cotas manuales.

---

## Descarga rápida (sin instalar Python)

Andá a la sección **[Releases](../../releases)** y bajá la versión para tu sistema:
- **Windows (Instalador):** `Instalar_Cota3D_v1.9.0.exe`
- **Windows (Portable):** `Cota3D_v1.9.0_Portable_Win64.zip` *(descomprimir y ejecutar `Cota3D.exe`)*
- **Linux x86_64 (Flatpak):** `Cota3D_v1.9.0_x86_64.flatpak` *(paquete único: `flatpak install --user Cota3D_v1.9.0_x86_64.flatpak`, ideal para **Bazzite** / SteamOS / Fedora)*
- **Linux x86_64 (Portable — Debian, Ubuntu, Bazzite, Fedora, Arch):** `Cota3D_v1.9.0_Linux_x64.tar.gz` *(descomprimir y correr `./instalar_icono.sh` para agregar el ícono al menú)*
- **macOS Apple Silicon (M1 / M2 / M3 / M4):** `Cota3D_v1.9.0_macOS_AppleSilicon.dmg` *(arrastrar `Cota3D.app` a Aplicaciones)*
- **macOS Intel (x86_64):** `Cota3D_v1.9.0_macOS_Intel.dmg` *(arrastrar `Cota3D.app` a Aplicaciones)*
- **Android e iOS (Cota3D Lite):** `Cota3D_Lite_v1.2.1.apk` *(APK Android firmado de 2.5 MB con auto-update en vivo, o usá la **[Web PWA](https://mbmr3dworks.github.io/Cota3D/lite/)** en Android, iPhone/iPad y PC)*

> **Nota para macOS:** Al no contar con firma paga/notarización de Apple Developer, la primera vez podés abrirla con **Clic derecho → Abrir → Abrir**, o ejecutando en Terminal: `xattr -cr /Applications/Cota3D.app`.

---

## Ejecutar o compilar desde el código fuente

### Requisitos
- Python 3.11 o 3.12 (`pip install -r requirements.txt`)

### Windows
```bat
python -m venv .build_venv
.build_venv\Scripts\pip install -r requirements.txt pyinstaller
.build_venv\Scripts\python app.py
```
Para compilar el ejecutable portable y el instalador (con Inno Setup 6):
```bat
Compilar_Todo.bat
```

### Linux (Debian / Ubuntu / Bazzite / Fedora)
En Debian/Ubuntu instalar primero las librerías base de Qt si no están presentes:
```bash
sudo apt install -y python3-venv libgl1 libegl1 libxkbcommon0 libxcb-cursor0
```
Luego instalar en espacio de usuario (sin `sudo`, ideal también para sistemas inmutables como **Bazzite**):
```bash
chmod +x instalar_linux.sh
./instalar_linux.sh
```
O compilar el paquete portable `.tar.gz`:
```bash
chmod +x compilar_linux.sh
./compilar_linux.sh
```

### macOS (Apple Silicon y Intel)
```bash
python3 -m venv .build_venv_macos
.build_venv_macos/bin/pip install -r requirements.txt pyinstaller
.build_venv_macos/bin/python app.py
```
O compilar la app `.app` y el instalador `.dmg`:
```bash
chmod +x compilar_macos.sh
./compilar_macos.sh
```

---

## Créditos

- **Idea original, diseño de producto, pruebas y dirección técnica:** **MBMR 3D Works (Rodrigo Gelso)**
- **Arquitectura, desarrollo e ingeniería de software:** **Gemini (Antigravity)** — diseño e implementación del motor de proyección 3D/HLR multipieza (CAD y mallas), sistema interactivo de acotación con OSNAP, exportación vectorial 1:1 e impresión multi-hoja, interfaz de usuario PySide6, sistema de logs/diagnóstico y pipelines de compilación multiplataforma (Windows, Linux y macOS).

Publicado bajo licencia **MIT**.
