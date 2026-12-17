#!/usr/bin/env bash
# instalar_linux.sh — Instalador user-space para Bazzite (Fedora Atomic) y Debian/Ubuntu (sin sudo)
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_HOME="$HOME/.local/share/Cota3D"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"

echo "===================================================="
echo "  Instalando Cota3D v1.5.1 para Linux (Bazzite/Debian)"
echo "===================================================="

# Preferir Python 3.11/3.12 si existe (mejor compatibilidad de wheels cadquery-ocp)
PY_BIN=""
for cand in python3.11 python3.12 python3; do
    if command -v "$cand" >/dev/null 2>&1; then
        PY_BIN="$cand"
        break
    fi
done

if [ -z "$PY_BIN" ]; then
    echo "[ERROR] No se encontró python3. En Debian: sudo apt install python3 python3-venv"
    exit 1
fi

echo "Usando Python: $($PY_BIN --version)"
mkdir -p "$APP_HOME/assets" "$BIN_DIR" "$DESKTOP_DIR"

cp -f "$SCRIPT_DIR/app.py" "$SCRIPT_DIR/theme.py" "$SCRIPT_DIR/canvas.py" "$SCRIPT_DIR/dialogs.py" "$SCRIPT_DIR/dxf_exporter.py" "$SCRIPT_DIR/engine.py" "$SCRIPT_DIR/layout.py" "$SCRIPT_DIR/renderer.py" "$SCRIPT_DIR/updater.py" "$APP_HOME/"
cp -rf "$SCRIPT_DIR/assets/"* "$APP_HOME/assets/" 2>/dev/null || true

if [ ! -d "$APP_HOME/.venv" ]; then
    echo "[1/3] Creando entorno virtual aislado en $APP_HOME/.venv ..."
    "$PY_BIN" -m venv "$APP_HOME/.venv"
fi

echo "[2/3] Instalando PySide6, numpy, ezdxf y cadquery-ocp..."
"$APP_HOME/.venv/bin/pip" install --upgrade pip
"$APP_HOME/.venv/bin/pip" install "PySide6==6.8.3" "shiboken6==6.8.3" numpy cadquery-ocp ezdxf

echo "[3/3] Creando lanzador y acceso directo en el Menú de Aplicaciones..."
cat > "$BIN_DIR/cota3d" << 'EOF'
#!/usr/bin/env bash
exec "$HOME/.local/share/Cota3D/.venv/bin/python" "$HOME/.local/share/Cota3D/app.py" "$@"
EOF
chmod +x "$BIN_DIR/cota3d"

cat > "$DESKTOP_DIR/cota3d.desktop" << EOF
[Desktop Entry]
Name=Cota3D
Comment=Planos técnicos 1:1 desde modelos 3D (STEP, STL, OBJ, 3MF, GLB, KN5)
Exec=$BIN_DIR/cota3d %f
Icon=$APP_HOME/assets/logo_256.png
Terminal=false
Type=Application
Categories=Graphics;3DGraphics;Engineering;
StartupWMClass=Cota3D
EOF

update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true

echo "===================================================="
echo "  LISTO! Buscá 'Cota3D' en tu menú de aplicaciones"
echo "  o ejecutá: cota3d"
echo "===================================================="
