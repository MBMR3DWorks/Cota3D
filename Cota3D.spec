# -*- mode: python ; coding: utf-8 -*-
# Cota3D.spec — PyInstaller build spec (Windows, Linux & macOS standalone app with OCP STEP + PySide6)

import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ocp_bins = collect_dynamic_libs("OCP")
try:
    certifi_datas = collect_data_files("certifi")
except Exception:
    certifi_datas = []
is_mac = (sys.platform == "darwin")
app_icon = "assets/logo.icns" if (is_mac and os.path.isfile("assets/logo.icns")) else "assets/logo.ico"

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=ocp_bins,
    datas=[("assets", "assets")] + certifi_datas,
    hiddenimports=[
        "OCP",
        "OCP.Bnd",
        "OCP.BRep",
        "OCP.BRepAdaptor",
        "OCP.BRepAlgoAPI",
        "OCP.BRepBndLib",
        "OCP.BRepBuilderAPI",
        "OCP.BRepLib",
        "OCP.BRepMesh",
        "OCP.BRepTools",
        "OCP.GCPnts",
        "OCP.gp",
        "OCP.HLRAlgo",
        "OCP.HLRBRep",
        "OCP.IFSelect",
        "OCP.IGESControl",
        "OCP.Quantity",
        "OCP.STEPCAFControl",
        "OCP.STEPControl",
        "OCP.TCollection",
        "OCP.TDataStd",
        "OCP.TDF",
        "OCP.TDocStd",
        "OCP.TopAbs",
        "OCP.TopExp",
        "OCP.TopLoc",
        "OCP.TopoDS",
        "OCP.XCAFDoc",
        "OCP.collections",
        "PySide6.QtSvg",
        "PySide6.QtPrintSupport",
    ] + collect_submodules("ezdxf") + (["certifi"] if certifi_datas else []),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "vtk",
        "vtkmodules",
        "matplotlib",
        "PIL",
        "tkinter",
        "FreeCAD",
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtMultimedia",
        "PySide6.QtSql",
        "PySide6.QtNetwork",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtPdf",
    ],
    noarchive=False,
)

# Strip conda-forge ICU & Windows CRT stub DLLs that can shadow Windows System32 DLLs
a.binaries = [
    b for b in a.binaries
    if not os.path.basename(b[0]).lower().startswith(("icu", "api-ms-win-"))
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Cota3D",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=app_icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Cota3D",
)

if is_mac:
    app = BUNDLE(
        coll,
        name="Cota3D.app",
        icon="assets/logo.icns" if os.path.isfile("assets/logo.icns") else None,
        bundle_identifier="com.mbmr.cota3d",
        info_plist={
            "CFBundleName": "Cota3D",
            "CFBundleDisplayName": "Cota3D",
            "CFBundleShortVersionString": "1.3.0",
            "CFBundleVersion": "1.3.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "3D Model",
                    "CFBundleTypeRole": "Viewer",
                    "CFBundleTypeExtensions": [
                        "step", "stp", "iges", "igs", "brep",
                        "stl", "obj", "3mf", "glb", "gltf", "kn5",
                    ],
                }
            ],
        },
    )
