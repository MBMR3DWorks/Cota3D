# Cota3D v1.0.0 — Lanzamiento Inicial

Primera versión oficial estable de **Cota3D**, la herramienta de escritorio para generar planos técnicos ortográficos **en escala exacta 1:1** desde modelos 3D, lista para Windows y Linux sin dependencias externas.

## Qué incluye esta versión
- **Lectura nativa de CAD y Mallas:** `.STEP`, `.STP`, `.IGES`, `.IGS`, `.BREP` (OpenCASCADE `OCP 8.0`), `.STL`, `.OBJ`, `.3MF`, `.GLB` / `.GLTF` y `.KN5` (*Assetto Corsa*) con motor NumPy multi-núcleo y selector de piezas individuales.
- **Vistas ortográficas alineadas + Corte `A-A`:** ISO (1er Diedro / IRAM 4501) y ANSI (3er Diedro) con símbolo oficial de proyección en el rótulo, rotación `±90°` en X/Y/Z y **Cortes / Secciones (`CORTE A-A`)** con entrada numérica en **`%` y `mm` exactos**.
- **Acotación técnica IRAM 4513 completa:** cotas lineales en **3 clics** (líneas auxiliares afuera + OSNAP `Ctrl` + `Shift` `0°/90°`), detección automática de **Diámetros (`Ø`) y Radios (`R`)** en agujeros y redondeos, *grips* arrastrables anclados a cada vista, unidades globales e individuales (`mm`, `cm`, `m`, `in`), **`Ctrl+Z` / `Ctrl+Y`** y borrado con **`Supr`**.
- **Escala 1:1 + Auto-Tiling multi-hoja:** soporta `A5` a `A0`, `Carta`, `Oficio` y `Tabloide`, mosaico continuo con solape y cruces de registro (`+`), caché LRU por viewport y ajuste automático anti-sobrecarga al abrir vehículos/modelos a escala real.
- **Rótulo técnico editable (Compacto / IRAM 4508)**, grosores IRAM 4502 configurables, calibración fina de impresora (`X%`/`Y%`) y temas **Blanco Técnico**, **Blueprint Clásico** y **CAD Oscuro**.
- **Interfaz Modo Oscuro / Modo Claro** con guía rápida integrada (`?`), recuadro de carga clickeable y exportación **PDF Vectorial 1:1, SVG, PNG 300/150 DPI e Impresión directa (`Ctrl+P`)**.

## Descargas
- **`Instalar_Cota3D_v1.0.exe`** — Instalador clásico para Windows 64-bit (crea accesos directos en Escritorio y Menú Inicio).
- **`Cota3D_v1.0_Portable_Win64.zip`** — Versión portable para Windows 64-bit (descomprimir y abrir `Cota3D.exe`).
- **`Cota3D_v1.0_Linux_x64.tar.gz`** — Versión portable para Linux 64-bit (Debian, Ubuntu, Bazzite, Fedora, Arch). Incluye `instalar_icono.sh` para crear el acceso directo con el ícono de Cota3D.
