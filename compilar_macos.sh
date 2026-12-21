#!/usr/bin/env bash
# compilar_macos.sh — Genera Cota3D.app + Cota3D_v1.8.0_macOS_<Arch>.dmg portable para Apple Silicon / Intel
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV="$SCRIPT_DIR/.build_venv_macos"
if [ ! -d "$VENV" ]; then
    python3 -m venv "$VENV"
fi

"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install "PySide6==6.8.3" "shiboken6==6.8.3" numpy cadquery-ocp ezdxf pyinstaller certifi

# Generar logo.icns multi-resolución Retina desde assets/logo_256.png con herramientas nativas macOS
if [ -f "assets/logo_256.png" ]; then
    ICONSET="$SCRIPT_DIR/build/Cota3D.iconset"
    rm -rf "$ICONSET"
    mkdir -p "$ICONSET"
    sips -z 16 16     assets/logo_256.png --out "$ICONSET/icon_16x16.png" >/dev/null
    sips -z 32 32     assets/logo_256.png --out "$ICONSET/icon_16x16@2x.png" >/dev/null
    sips -z 32 32     assets/logo_256.png --out "$ICONSET/icon_32x32.png" >/dev/null
    sips -z 64 64     assets/logo_256.png --out "$ICONSET/icon_32x32@2x.png" >/dev/null
    sips -z 128 128   assets/logo_256.png --out "$ICONSET/icon_128x128.png" >/dev/null
    sips -z 256 256   assets/logo_256.png --out "$ICONSET/icon_128x128@2x.png" >/dev/null
    sips -z 256 256   assets/logo_256.png --out "$ICONSET/icon_256x256.png" >/dev/null
    cp assets/logo_256.png "$ICONSET/icon_256x256@2x.png"
    sips -z 512 512   assets/logo_256.png --out "$ICONSET/icon_512x512.png" >/dev/null
    iconutil -c icns "$ICONSET" -o "assets/logo.icns"
    rm -rf "$ICONSET"
fi

rm -rf dist/Cota3D dist/Cota3D.app
"$VENV/bin/pyinstaller" --noconfirm --clean "Cota3D.spec"

# Firma ad-hoc recursiva (obligatoria en Apple Silicon para que macOS ejecute la app local)
codesign --force --deep --sign - "dist/Cota3D.app" || true

ARCH_RAW="$(uname -m)"
if [ -n "${DMG_SUFFIX:-}" ]; then
    ARCH_LABEL="$DMG_SUFFIX"
elif [ "$ARCH_RAW" = "arm64" ]; then
    ARCH_LABEL="AppleSilicon"
else
    ARCH_LABEL="Intel"
fi

STAGE="$SCRIPT_DIR/build/dmg_stage"
rm -rf "$STAGE"
mkdir -p "$STAGE"
ditto "dist/Cota3D.app" "$STAGE/Cota3D.app"
ln -s /Applications "$STAGE/Applications"

cat > "$STAGE/LEEME_macOS.txt" << 'EOF'
Cota3D v1.8.0 para macOS
========================

1. Arrastra Cota3D.app hacia la carpeta Applications.
2. Si al abrirla por primera vez macOS muestra el aviso de desarrollador no verificado (app no notarizada):
   - Opción A: Clic derecho sobre Cota3D.app -> Abrir -> Abrir.
   - Opción B (Terminal):
       xattr -cr /Applications/Cota3D.app
EOF

mkdir -p release
DMG_OUT="release/Cota3D_v1.8.0_macOS_${ARCH_LABEL}.dmg"
rm -f "$DMG_OUT"
hdiutil create -volname "Cota3D v1.8.0" -srcfolder "$STAGE" -ov -format UDZO "$DMG_OUT"
rm -rf "$STAGE"
echo "LISTO: $DMG_OUT"
