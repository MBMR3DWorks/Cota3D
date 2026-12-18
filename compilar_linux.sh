#!/usr/bin/env bash
# compilar_linux.sh — Genera Cota3D_v1.6.0_Linux_x64.tar.gz portable con PyInstaller + script de ícono .desktop
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV="$SCRIPT_DIR/.build_venv_linux"
if [ ! -d "$VENV" ]; then
    python3 -m venv "$VENV"
fi

"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install "PySide6==6.8.3" "shiboken6==6.8.3" numpy cadquery-ocp ezdxf pyinstaller certifi

"$VENV/bin/pyinstaller" --noconfirm --clean "Cota3D.spec"

# Incluir script instalar_icono.sh dentro de la carpeta portable para crear el acceso directo con logo MBMR 3D Works
cat > "dist/Cota3D/instalar_icono.sh" << 'EOF'
#!/usr/bin/env bash
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/cota3d.desktop" << DESKTOP
[Desktop Entry]
Name=Cota3D
Comment=Planos técnicos 1:1 desde modelos 3D
Exec="$APP_DIR/Cota3D" %f
Icon=$APP_DIR/_internal/assets/logo_256.png
Terminal=false
Type=Application
Categories=Graphics;3DGraphics;Engineering;
StartupWMClass=Cota3D
DESKTOP
chmod +x "$HOME/.local/share/applications/cota3d.desktop"
for desk in "$HOME/Desktop" "$HOME/Escritorio"; do
    if [ -d "$desk" ]; then
        cp "$HOME/.local/share/applications/cota3d.desktop" "$desk/Cota3D.desktop"
        chmod +x "$desk/Cota3D.desktop"
    fi
done
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
echo "Listo! Acceso directo Cota3D con ícono MBMR 3D Works creado en el Menú y Escritorio."
EOF
chmod +x "dist/Cota3D/instalar_icono.sh"

mkdir -p release
tar -czf release/Cota3D_v1.6.0_Linux_x64.tar.gz -C dist Cota3D
echo "LISTO: release/Cota3D_v1.6.0_Linux_x64.tar.gz"
