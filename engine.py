"""
engine.py — Standalone 3D Model Loader & Exact Orthographic Projection Engine for Cota3D.

Supports (zero FreeCAD installation required when `OCP` / `cadquery-ocp` is present):
  - CAD solids (.step, .stp, .iges, .igs, .brep) via OpenCASCADE HLR:
      * Primary: standalone `OCP` (cadquery-ocp)
      * Fallback: `FreeCAD` (Part + TechDraw) when running inside FreeCAD Python
  - Triangle meshes (.stl, .obj, .3mf, .glb, .gltf, .kn5) via pure Python + NumPy:
      * Fast vectorized feature/silhouette extraction & exact depth visibility
      * Cooperative cancellation for 1M+ triangle meshes
"""

from __future__ import annotations

import base64
import json
import math
import os
import re

# Disable OpenBLAS multi-threading before importing numpy (prevents Windows 0xc0000005 under ThreadPoolExecutor/QThread)
for _blas_env in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_blas_env, "1")

import struct
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

_OCP_LOCK = threading.RLock()

# Detect available CAD backend: prefer standalone OCP (cadquery-ocp), fallback to FreeCAD
CAD_BACKEND = "none"
try:
    from OCP.Bnd import Bnd_Box
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_GTransform,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_Transform,
    )
    from OCP.BRepLib import BRepLib
    from OCP.BRepTools import BRepTools
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_GTrsf, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape, HLRBRep_PolyAlgo, HLRBRep_PolyHLRToShape
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.IGESControl import IGESControl_Reader
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS, TopoDS_Compound

    CAD_BACKEND = "ocp"
except Exception:
    try:
        import FreeCAD
        from FreeCAD import Matrix, Vector
        import Mesh as FCMesh
        import Part
        import TechDraw

        CAD_BACKEND = "freecad"
    except Exception:
        CAD_BACKEND = "none"

XCAF_AVAILABLE = False
if CAD_BACKEND == "ocp":
    try:
        from OCP.Quantity import Quantity_Color
        from OCP.STEPCAFControl import STEPCAFControl_Reader
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.TDataStd import TDataStd_Name
        import OCP.TDF as _ocp_tdf
        from OCP.TDF import TDF_Label
        from OCP.TDocStd import TDocStd_Document
        from OCP.TopLoc import TopLoc_Location
        from OCP.XCAFDoc import (
            XCAFDoc_ColorCurv,
            XCAFDoc_ColorGen,
            XCAFDoc_ColorSurf,
            XCAFDoc_DocumentTool,
        )

        _TDF_LabelSeq = getattr(_ocp_tdf, "TDF_LabelSequence", None)
        if _TDF_LabelSeq is None:
            from OCP.collections import Sequence_TDF_Label as _TDF_LabelSeq  # type: ignore
        XCAF_AVAILABLE = True
    except Exception:
        XCAF_AVAILABLE = False


CAVALIER_K = 0.5 * math.sqrt(0.5)  # IRAM 4540: 45 deg receding axis, 1:2 (0.5) depth reduction
_CAVALIER_VIEW_DIR = np.array([CAVALIER_K, -1.0, CAVALIER_K], dtype=np.float64)
_CAVALIER_VIEW_DIR /= float(np.linalg.norm(_CAVALIER_VIEW_DIR))

VIEW_BASIS: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {
    "front": (
        np.array([0.0, -1.0, 0.0]),
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ),
    "top": (
        np.array([0.0, 0.0, 1.0]),
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
    ),
    "bottom": (
        np.array([0.0, 0.0, -1.0]),
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, -1.0, 0.0]),
    ),
    "right": (
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ),
    "left": (
        np.array([-1.0, 0.0, 0.0]),
        np.array([0.0, -1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ),
    "back": (
        np.array([0.0, 1.0, 0.0]),
        np.array([-1.0, 0.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ),
    "iso": (
        np.array([1.0, -1.0, 1.0]) / math.sqrt(3.0),
        np.array([1.0, 1.0, 0.0]) / math.sqrt(2.0),
        np.array([-1.0, 1.0, 2.0]) / math.sqrt(6.0),
    ),
    "cavalier": (
        _CAVALIER_VIEW_DIR,
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ),
}

SECTION_BASIS: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {
    "Z": (np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])),
    "Y": (np.array([0.0, 1.0, 0.0]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])),
    "X": (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])),
}

VIEW_LABELS_ES: Dict[str, str] = {
    "front": "FRENTE (FRONT)",
    "top": "PLANTA (TOP)",
    "bottom": "INFERIOR (BOTTOM)",
    "right": "PERFIL DER. (RIGHT)",
    "left": "PERFIL IZQ. (LEFT)",
    "back": "POSTERIOR (BACK)",
    "iso": "ISOMÉTRICA (ISO)",
    "cavalier": "CABALLERA (IRAM 4540)",
    "exploded": "VISTA EXPLOTADA",
}


class ProjectionCancelled(Exception):
    """Raised internally when a projection worker is superseded by a newer request."""


@dataclass
class ModelPart:
    name: str
    kind: str  # "cad" or "mesh"
    shape: Any = None
    vertices: Optional[np.ndarray] = None  # (N, 3) float64
    faces: Optional[np.ndarray] = None     # (M, 3) int32
    enabled: bool = True
    definition_name: str = ""
    color_rgb: Optional[Tuple[float, float, float]] = None
    material: str = ""
    item_no: int = 0


@dataclass
class BomEntry:
    item_no: int
    name: str
    material: str = ""
    quantity: int = 1
    part_indices: List[int] = field(default_factory=list)
    color_rgb: Optional[Tuple[float, float, float]] = None


@dataclass
class PartAnchor2D:
    item_no: int
    part_index: int
    definition_name: str
    anchor_xy: Tuple[float, float]
    bbox_2d: Tuple[float, float, float, float]


@dataclass
class ProjectedView:
    name: str
    label: str
    visible_lines: List[np.ndarray] = field(default_factory=list)
    hidden_lines: List[np.ndarray] = field(default_factory=list)
    xmin: float = 0.0
    xmax: float = 0.0
    ymin: float = 0.0
    ymax: float = 0.0
    # Detected circles & arcs in raw 2D model-view coords:
    # (cx, cy, r, is_full, is_hidden, a_start_rad_ccw, a_sweep_rad)
    detected_circles: List[Tuple[float, float, float, bool, bool, float, float]] = field(default_factory=list)
    trail_lines: List[np.ndarray] = field(default_factory=list)
    part_anchors: List[PartAnchor2D] = field(default_factory=list)
    shaded_tris: Optional[Tuple[np.ndarray, np.ndarray]] = None
    _cached_vis_path: object = field(default=None, repr=False, compare=False)
    _cached_hid_path: object = field(default=None, repr=False, compare=False)

    @property
    def width(self) -> float:
        return max(0.0, self.xmax - self.xmin)

    @property
    def height(self) -> float:
        return max(0.0, self.ymax - self.ymin)


@dataclass
class LoadedModel:
    filepath: str
    filename: str
    kind: str  # "cad" or "mesh"
    parts: List[ModelPart] = field(default_factory=list)

    @property
    def total_faces(self) -> int:
        return sum(len(p.faces) for p in self.parts if p.faces is not None)

    @property
    def is_assembly(self) -> bool:
        return len(self.parts) > 1

    def volume_cm3(self, unit_scale: float = 1.0, only_enabled: bool = True) -> float:
        """Estimate total 3D volume in cm³ (exact B-Rep for CAD, signed tetrahedra for Mesh)."""
        total_mm3 = 0.0
        for part in self.parts:
            if only_enabled and not part.enabled:
                continue
            cached = getattr(part, "_cached_vol_raw", None)
            if cached is None:
                v_raw = 0.0
                if self.kind == "cad" and getattr(part, "shape", None) is not None:
                    try:
                        from OCP.BRepGProp import BRepGProp
                        from OCP.GProp import GProp_GProps
                        props = GProp_GProps()
                        BRepGProp.VolumeProperties_s(part.shape, props)
                        v_raw = abs(float(props.Mass()))
                    except Exception:
                        v_raw = 0.0
                elif part.vertices is not None and part.faces is not None and len(part.faces) > 0:
                    try:
                        verts = np.asarray(part.vertices, dtype=np.float64)
                        faces = np.asarray(part.faces, dtype=np.int64)
                        v0 = verts[faces[:, 0]]
                        v1 = verts[faces[:, 1]]
                        v2 = verts[faces[:, 2]]
                        v_raw = abs(float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))))) / 6.0
                    except Exception:
                        v_raw = 0.0
                setattr(part, "_cached_vol_raw", v_raw)
                cached = v_raw
            total_mm3 += float(cached)
        s = float(unit_scale or 1.0)
        return (total_mm3 * (s ** 3)) / 1000.0

    def build_bom(self, only_enabled: bool = True) -> List[BomEntry]:
        """Group model parts into numbered BOM entries and stamp item_no onto parts."""
        by_key: Dict[str, BomEntry] = {}
        entries: List[BomEntry] = []
        for idx, part in enumerate(self.parts):
            if only_enabled and not part.enabled:
                part.item_no = 0
                continue
            canon = (part.definition_name or part.name or "").strip() or f"Pieza {idx + 1}"
            key = canon.lower()
            entry = by_key.get(key)
            if entry is None:
                entry = BomEntry(
                    item_no=len(entries) + 1,
                    name=canon,
                    material=part.material or "",
                    quantity=1,
                    part_indices=[idx],
                    color_rgb=part.color_rgb,
                )
                by_key[key] = entry
                entries.append(entry)
            else:
                entry.quantity += 1
                entry.part_indices.append(idx)
                if not entry.material and part.material:
                    entry.material = part.material
                if entry.color_rgb is None and part.color_rgb is not None:
                    entry.color_rgb = part.color_rgb
            part.item_no = entry.item_no
        return entries

    def get_bounds(
        self,
        up_axis: str = "Z",
        unit_scale: float = 1.0,
        rot_deg: Tuple[int, int, int] = (0, 0, 0),
    ) -> Tuple[np.ndarray, np.ndarray]:
        mins, maxs = [], []
        for p in self.parts:
            if not p.enabled:
                continue
            if p.kind == "cad" and p.shape is not None:
                s = _transform_cad_shape(p.shape, up_axis, unit_scale, rot_deg)
                lo, hi = _cad_shape_bbox(s)
                mins.append(lo)
                maxs.append(hi)
            elif p.kind == "mesh" and p.vertices is not None and len(p.vertices) > 0:
                v = _transform_vertices(p.vertices, up_axis, unit_scale, rot_deg)
                mins.append(v.min(axis=0))
                maxs.append(v.max(axis=0))
        if not mins:
            return np.zeros(3), np.zeros(3)
        return np.min(np.array(mins), axis=0), np.max(np.array(maxs), axis=0)


# ---------------------------------------------------------------------------
# 3D Transforms
# ---------------------------------------------------------------------------

def _rot_matrix_3x3(rx: int, ry: int, rz: int) -> np.ndarray:
    m = np.eye(3, dtype=np.float64)
    if rx % 360 != 0:
        a = math.radians(rx)
        c, s = round(math.cos(a), 12), round(math.sin(a), 12)
        m = np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64) @ m
    if ry % 360 != 0:
        a = math.radians(ry)
        c, s = round(math.cos(a), 12), round(math.sin(a), 12)
        m = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64) @ m
    if rz % 360 != 0:
        a = math.radians(rz)
        c, s = round(math.cos(a), 12), round(math.sin(a), 12)
        m = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64) @ m
    return m


def _mat3_mul_pts(pts: np.ndarray, m3: np.ndarray) -> np.ndarray:
    """Thread-safe (N, 3) @ m3.T without invoking OpenBLAS dgemm."""
    x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
    out = np.empty((len(pts), 3), dtype=np.float64)
    out[:, 0] = x * m3[0, 0] + y * m3[0, 1] + z * m3[0, 2]
    out[:, 1] = x * m3[1, 0] + y * m3[1, 1] + z * m3[1, 2]
    out[:, 2] = x * m3[2, 0] + y * m3[2, 1] + z * m3[2, 2]
    return out


def _mat4_mul_pts(pts: np.ndarray, m4: np.ndarray) -> np.ndarray:
    """Thread-safe affine (N, 3) transform by 4x4 matrix without OpenBLAS."""
    out = _mat3_mul_pts(pts, m4[:3, :3])
    out[:, 0] += m4[0, 3]
    out[:, 1] += m4[1, 3]
    out[:, 2] += m4[2, 3]
    return out


def _transform_vertices(
    verts: np.ndarray,
    up_axis: str = "Z",
    unit_scale: float = 1.0,
    rot_deg: Tuple[int, int, int] = (0, 0, 0),
) -> np.ndarray:
    v = verts if abs(unit_scale - 1.0) < 1e-9 else (verts * float(unit_scale))
    if up_axis == "Y":
        out = np.empty_like(v)
        out[:, 0] = v[:, 0]
        out[:, 1] = -v[:, 2]
        out[:, 2] = v[:, 1]
        v = out
    rx, ry, rz = rot_deg
    if (rx % 360) or (ry % 360) or (rz % 360):
        v = _mat3_mul_pts(v, _rot_matrix_3x3(rx, ry, rz))
    return v


def _cad_shape_bbox(shape: Any, use_triangulation: bool = False) -> Tuple[List[float], List[float]]:
    if CAD_BACKEND == "ocp":
        with _OCP_LOCK:
            box = Bnd_Box()
            fn = getattr(BRepBndLib, "AddOptimal_s", None) or getattr(BRepBndLib, "AddOptimal")
            fn(shape, box, bool(use_triangulation), False)
            pmin = box.CornerMin()
            pmax = box.CornerMax()
            return [pmin.X(), pmin.Y(), pmin.Z()], [pmax.X(), pmax.Y(), pmax.Z()]
    bb = shape.BoundBox
    return [bb.XMin, bb.YMin, bb.ZMin], [bb.XMax, bb.YMax, bb.ZMax]


def _transform_cad_shape(
    shape: Any,
    up_axis: str = "Z",
    unit_scale: float = 1.0,
    rot_deg: Tuple[int, int, int] = (0, 0, 0),
) -> Any:
    rx, ry, rz = rot_deg
    has_rot = bool((rx % 360) or (ry % 360) or (rz % 360))
    if up_axis == "Z" and abs(unit_scale - 1.0) < 1e-9 and not has_rot:
        return shape

    if CAD_BACKEND == "ocp":
        with _OCP_LOCK:
            trsf = gp_Trsf()
            if abs(unit_scale - 1.0) >= 1e-9:
                s = gp_Trsf()
                s.SetScale(gp_Pnt(0.0, 0.0, 0.0), float(unit_scale))
                trsf.PreMultiply(s)
            if up_axis == "Y":
                r = gp_Trsf()
                r.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), math.pi / 2.0)
                trsf.PreMultiply(r)
            if rx % 360:
                r = gp_Trsf()
                r.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), math.radians(rx))
                trsf.PreMultiply(r)
            if ry % 360:
                r = gp_Trsf()
                r.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0)), math.radians(ry))
                trsf.PreMultiply(r)
            if rz % 360:
                r = gp_Trsf()
                r.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), math.radians(rz))
                trsf.PreMultiply(r)
            return BRepBuilderAPI_Transform(shape, trsf, True).Shape()

    # FreeCAD fallback
    m = Matrix()
    if abs(unit_scale - 1.0) >= 1e-9:
        m.scale(unit_scale, unit_scale, unit_scale)
    if up_axis == "Y":
        rot = Matrix()
        rot.rotateX(math.pi / 2.0)
        m = rot.multiply(m)
    if rx % 360:
        r = Matrix()
        r.rotateX(math.radians(rx))
        m = r.multiply(m)
    if ry % 360:
        r = Matrix()
        r.rotateY(math.radians(ry))
        m = r.multiply(m)
    if rz % 360:
        r = Matrix()
        r.rotateZ(math.radians(rz))
        m = r.multiply(m)
    return shape.transformGeometry(m) if abs(unit_scale - 1.0) >= 1e-9 else shape.transformed(m)


# ---------------------------------------------------------------------------
# Pure-NumPy Fast Mesh Loaders (STL, OBJ, 3MF, GLB/GLTF, KN5)
# ---------------------------------------------------------------------------

def _check_cancel(cancel_check: Optional[Callable[[], bool]]) -> None:
    if cancel_check is not None and cancel_check():
        raise ProjectionCancelled()


def _load_stl_arrays(filepath: str, cancel_check: Optional[Callable[[], bool]] = None) -> Tuple[np.ndarray, np.ndarray]:
    """Fast pure-NumPy binary & ASCII STL loader with vertex welding."""
    _check_cancel(cancel_check)
    fsize = os.path.getsize(filepath)
    is_binary = False
    if fsize >= 84:
        with open(filepath, "rb") as f:
            header = f.read(80)
            (n_tris,) = struct.unpack("<I", f.read(4))
            if 84 + n_tris * 50 == fsize:
                is_binary = True

    if is_binary:
        with open(filepath, "rb") as f:
            f.seek(80)
            (n_tris,) = struct.unpack("<I", f.read(4))
            dt = np.dtype([("normal", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
            raw = np.fromfile(f, dtype=dt, count=n_tris)
        _check_cancel(cancel_check)
        tris = raw["v"].reshape(-1, 3).astype(np.float64)
    else:
        pts: List[Tuple[float, float, float]] = []
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            for li, line in enumerate(f):
                if (li & 4095) == 0:
                    _check_cancel(cancel_check)
                s = line.lstrip()
                if s.startswith("vertex ") or s.startswith("VERTEX "):
                    toks = s.split()
                    if len(toks) >= 4:
                        pts.append((float(toks[1]), float(toks[2]), float(toks[3])))
        n_tris = len(pts) // 3
        if n_tris == 0:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
        tris = np.array(pts[: n_tris * 3], dtype=np.float64)

    _check_cancel(cancel_check)
    if len(tris) == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    # Weld identical vertices (quantized to 1e-4 mm) so dihedral edge extraction works cleanly!
    q = np.round(tris * 10000.0).astype(np.int64)
    # Pack 3x int64 rows via structured view for fast np.unique
    q_view = np.ascontiguousarray(q).view(np.dtype((np.void, q.dtype.itemsize * 3))).ravel()
    _, uniq_idx, inv = np.unique(q_view, return_index=True, return_inverse=True)
    _check_cancel(cancel_check)
    verts = tris[uniq_idx]
    faces = inv.astype(np.int32).reshape(-1, 3)
    return verts, faces


def _parse_mtl_colors(mtl_path: str) -> Dict[str, Tuple[float, float, float]]:
    """Parse Wavefront .MTL diffuse Kd colors keyed by material name."""
    colors: Dict[str, Tuple[float, float, float]] = {}
    if not mtl_path or not os.path.isfile(mtl_path):
        return colors
    cur_mtl = ""
    try:
        with open(mtl_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                low = s.lower()
                if low.startswith("newmtl "):
                    cur_mtl = s[7:].strip()
                elif low.startswith("kd ") and cur_mtl:
                    toks = s.split()
                    if len(toks) >= 4:
                        try:
                            rgb = (
                                max(0.0, min(1.0, float(toks[1]))),
                                max(0.0, min(1.0, float(toks[2]))),
                                max(0.0, min(1.0, float(toks[3]))),
                            )
                            colors[cur_mtl] = rgb
                        except ValueError:
                            pass
    except Exception:
        pass
    return colors


def _load_obj_parts(filepath: str, cancel_check: Optional[Callable[[], bool]] = None) -> List[ModelPart]:
    """Pure-Python/NumPy Wavefront .OBJ loader preserving named objects/groups and .MTL colors."""
    _check_cancel(cancel_check)
    all_verts: List[Tuple[float, float, float]] = []
    groups: Dict[str, List[Tuple[int, int, int]]] = {}
    group_mat: Dict[str, str] = {}
    mtl_colors: Dict[str, Tuple[float, float, float]] = {}
    base_dir = os.path.dirname(filepath)
    stem = os.path.splitext(os.path.basename(filepath))[0]
    cur_name = stem
    cur_mat = ""

    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        for li, line in enumerate(f):
            if (li & 4095) == 0:
                _check_cancel(cancel_check)
                if (li & 16383) == 0:
                    time.sleep(0)
            if not line or line[0] == "#":
                continue
            if line.startswith("v "):
                toks = line.split()
                if len(toks) >= 4:
                    all_verts.append((float(toks[1]), float(toks[2]), float(toks[3])))
            elif line.startswith("mtllib "):
                mtl_rel = line[7:].strip()
                if mtl_rel:
                    mtl_abs = mtl_rel if os.path.isabs(mtl_rel) else os.path.join(base_dir, mtl_rel)
                    mtl_colors.update(_parse_mtl_colors(mtl_abs))
            elif line.startswith("usemtl "):
                cur_mat = line[7:].strip()
                if cur_name not in group_mat and cur_mat:
                    group_mat[cur_name] = cur_mat
            elif line.startswith("o ") or line.startswith("g "):
                nm = line[2:].strip()
                if nm:
                    cur_name = nm
            elif line.startswith("f "):
                toks = line.split()[1:]
                if len(toks) < 3:
                    continue
                nv = len(all_verts)
                idxs: List[int] = []
                for t in toks:
                    vi = int(t.split("/")[0])
                    idxs.append(vi - 1 if vi > 0 else nv + vi)
                flist = groups.setdefault(cur_name, [])
                if cur_mat and cur_name not in group_mat:
                    group_mat[cur_name] = cur_mat
                v0 = idxs[0]
                for i in range(1, len(idxs) - 1):
                    flist.append((v0, idxs[i], idxs[i + 1]))

    if not all_verts or not groups:
        return []

    v_arr = np.array(all_verts, dtype=np.float64)
    parts: List[ModelPart] = []
    for gname, flist in groups.items():
        _check_cancel(cancel_check)
        if not flist:
            continue
        f_raw = np.array(flist, dtype=np.int32)
        valid = (f_raw[:, 0] >= 0) & (f_raw[:, 1] >= 0) & (f_raw[:, 2] >= 0) & (f_raw[:, 0] < len(v_arr)) & (f_raw[:, 1] < len(v_arr)) & (f_raw[:, 2] < len(v_arr))
        f_raw = f_raw[valid]
        if len(f_raw) == 0:
            continue
        uniq, inv = np.unique(f_raw.ravel(), return_inverse=True)
        mat_name = group_mat.get(gname, "")
        parts.append(
            ModelPart(
                name=gname,
                kind="mesh",
                vertices=v_arr[uniq],
                faces=inv.astype(np.int32).reshape(-1, 3),
                definition_name=gname,
                material=mat_name,
                color_rgb=mtl_colors.get(mat_name),
            )
        )
    return parts


def _parse_3mf_hex_color(raw: str) -> Optional[Tuple[float, float, float]]:
    s = (raw or "").strip().lstrip("#")
    if len(s) in (6, 8):
        try:
            r = int(s[0:2], 16) / 255.0
            g = int(s[2:4], 16) / 255.0
            b = int(s[4:6], 16) / 255.0
            return (r, g, b)
        except ValueError:
            return None
    return None


def _load_3mf_parts(filepath: str, cancel_check: Optional[Callable[[], bool]] = None) -> List[ModelPart]:
    _check_cancel(cancel_check)
    parts: List[ModelPart] = []
    with zipfile.ZipFile(filepath, "r") as zf:
        model_files = [n for n in zf.namelist() if n.lower().endswith(".model")]
        for mf in model_files:
            _check_cancel(cancel_check)
            root = ET.fromstring(zf.read(mf))
            ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""

            unit_attr = (root.attrib.get("unit") or "millimeter").lower()
            u_scale = {
                "micron": 0.001,
                "millimeter": 1.0,
                "centimeter": 10.0,
                "meter": 1000.0,
                "inch": 25.4,
                "foot": 304.8,
            }.get(unit_attr, 1.0)

            res_map: Dict[Tuple[str, str], Tuple[Optional[Tuple[float, float, float]], str]] = {}
            for el in root.iter():
                tl = el.tag.split("}")[-1].lower()
                if tl == "basematerials":
                    pid = el.attrib.get("id", "")
                    b_idx = 0
                    for ch in el:
                        if ch.tag.split("}")[-1].lower() == "base":
                            rgb = _parse_3mf_hex_color(ch.attrib.get("displaycolor", ""))
                            mname = (ch.attrib.get("name") or "").strip()
                            res_map[(pid, str(b_idx))] = (rgb, mname)
                            b_idx += 1
                elif tl == "colorgroup":
                    pid = el.attrib.get("id", "")
                    c_idx = 0
                    for ch in el:
                        if ch.tag.split("}")[-1].lower() == "color":
                            rgb = _parse_3mf_hex_color(ch.attrib.get("color", ""))
                            res_map[(pid, str(c_idx))] = (rgb, "")
                            c_idx += 1

            objects: Dict[str, Tuple[str, np.ndarray, np.ndarray, Optional[Tuple[float, float, float]], str]] = {}
            for obj in root.iter(f"{ns}object"):
                _check_cancel(cancel_check)
                oid = obj.attrib.get("id", "")
                oname = obj.attrib.get("name") or f"Parte_{oid}"
                pid = obj.attrib.get("pid", "")
                pindex = obj.attrib.get("pindex", "0")
                col_rgb, mat_nm = res_map.get((pid, pindex), (None, ""))
                mesh_el = obj.find(f"{ns}mesh")
                if mesh_el is None:
                    continue
                verts_el = mesh_el.find(f"{ns}vertices")
                tris_el = mesh_el.find(f"{ns}triangles")
                if verts_el is None or tris_el is None:
                    continue
                vlist = [
                    (
                        float(v.attrib["x"]) * u_scale,
                        float(v.attrib["y"]) * u_scale,
                        float(v.attrib["z"]) * u_scale,
                    )
                    for v in verts_el.findall(f"{ns}vertex")
                ]
                flist = [
                    (int(t.attrib["v1"]), int(t.attrib["v2"]), int(t.attrib["v3"]))
                    for t in tris_el.findall(f"{ns}triangle")
                ]
                if vlist and flist:
                    objects[oid] = (
                        oname,
                        np.array(vlist, dtype=np.float64),
                        np.array(flist, dtype=np.int32),
                        col_rgb,
                        mat_nm,
                    )

            build_el = root.find(f"{ns}build")
            if build_el is not None and objects:
                used = False
                seen_names: Dict[str, int] = {}
                for idx, item in enumerate(build_el.findall(f"{ns}item")):
                    oid = item.attrib.get("objectid", "")
                    if oid not in objects:
                        continue
                    used = True
                    oname, verts, faces, col_rgb, mat_nm = objects[oid]
                    tf = item.attrib.get("transform")
                    if tf:
                        vals = [float(x) for x in tf.split()]
                        if len(vals) == 12:
                            mat = np.array(
                                [
                                    [vals[0], vals[3], vals[6]],
                                    [vals[1], vals[4], vals[7]],
                                    [vals[2], vals[5], vals[8]],
                                ],
                                dtype=np.float64,
                            )
                            tvec = np.array([vals[9], vals[10], vals[11]], dtype=np.float64) * u_scale
                            verts = _mat3_mul_pts(verts, mat) + tvec
                    cnt_n = seen_names.get(oname, 0) + 1
                    seen_names[oname] = cnt_n
                    label = oname if cnt_n == 1 else f"{oname} #{cnt_n}"
                    parts.append(
                        ModelPart(
                            name=label,
                            kind="mesh",
                            vertices=verts,
                            faces=faces,
                            definition_name=oname,
                            color_rgb=col_rgb,
                            material=mat_nm,
                        )
                    )
                if used:
                    continue

            for oname, verts, faces, col_rgb, mat_nm in objects.values():
                parts.append(
                    ModelPart(
                        name=oname,
                        kind="mesh",
                        vertices=verts,
                        faces=faces,
                        definition_name=oname,
                        color_rgb=col_rgb,
                        material=mat_nm,
                    )
                )
    return parts


def _load_gltf_parts(filepath: str, cancel_check: Optional[Callable[[], bool]] = None) -> List[ModelPart]:
    _check_cancel(cancel_check)
    ext = os.path.splitext(filepath)[1].lower()
    base_dir = os.path.dirname(filepath)
    bin_chunk = b""

    if ext == ".glb":
        with open(filepath, "rb") as f:
            header = f.read(12)
            if len(header) < 12 or header[:4] != b"glTF":
                raise ValueError("Archivo GLB inválido.")
            json_chunk = b""
            while True:
                ch = f.read(8)
                if len(ch) < 8:
                    break
                clen, ctype = struct.unpack("<II", ch)
                cdata = f.read(clen)
                if ctype == 0x4E4F534A:
                    json_chunk = cdata
                elif ctype == 0x004E4942:
                    bin_chunk = cdata
            gltf = json.loads(json_chunk.decode("utf-8"))
    else:
        with open(filepath, "r", encoding="utf-8") as f:
            gltf = json.load(f)

    buffers: List[bytes] = []
    for buf in gltf.get("buffers", []):
        uri = buf.get("uri")
        if uri is None:
            buffers.append(bin_chunk)
        elif uri.startswith("data:"):
            _, b64 = uri.split(",", 1)
            buffers.append(base64.b64decode(b64))
        else:
            with open(os.path.join(base_dir, uri), "rb") as bf:
                buffers.append(bf.read())

    comp_dtypes = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    type_counts = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def read_accessor(acc_idx: int) -> np.ndarray:
        acc = gltf["accessors"][acc_idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        buf = buffers[bv["buffer"]]
        dtype = comp_dtypes[acc["componentType"]]
        ncomp = type_counts[acc["type"]]
        count = acc["count"]
        offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = bv.get("byteStride", 0)
        itemsize = np.dtype(dtype).itemsize * ncomp
        if stride and stride != itemsize:
            raw = np.frombuffer(buf, dtype=np.uint8, count=count * stride, offset=offset)
            raw = raw.reshape(count, stride)[:, :itemsize].copy()
            arr = raw.view(dtype).reshape(count, ncomp)
        else:
            arr = np.frombuffer(buf, dtype=dtype, count=count * ncomp, offset=offset)
            if ncomp > 1:
                arr = arr.reshape(count, ncomp)
        return arr

    def node_matrix(node: dict) -> np.ndarray:
        if "matrix" in node:
            return np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
        m = np.eye(4, dtype=np.float64)
        if "scale" in node:
            sx, sy, sz = node["scale"]
            m = np.diag([sx, sy, sz, 1.0]) @ m
        if "rotation" in node:
            qx, qy, qz, qw = node["rotation"]
            rot = np.array([
                [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw),     2*(qx*qz + qy*qw),     0.0],
                [2*(qx*qy + qz*qw),     1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw),     0.0],
                [2*(qx*qz - qy*qw),     2*(qy*qz + qx*qw),     1 - 2*(qx*qx + qy*qy), 0.0],
                [0.0,                   0.0,                   0.0,                   1.0],
            ], dtype=np.float64)
            m = rot @ m
        if "translation" in node:
            tx, ty, tz = node["translation"]
            tr = np.eye(4, dtype=np.float64)
            tr[:3, 3] = [tx, ty, tz]
            m = tr @ m
        return m

    parts: List[ModelPart] = []
    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])

    def visit(n_idx: int, parent_m: np.ndarray):
        _check_cancel(cancel_check)
        node = nodes[n_idx]
        cur_m = parent_m @ node_matrix(node)
        if "mesh" in node:
            mesh = meshes[node["mesh"]]
            name = node.get("name") or mesh.get("name") or f"Parte_{n_idx}"
            v_list, f_list = [], []
            v_off = 0
            for prim in mesh.get("primitives", []):
                if prim.get("mode", 4) != 4:
                    continue
                attrs = prim.get("attributes", {})
                if "POSITION" not in attrs:
                    continue
                pos = read_accessor(attrs["POSITION"]).astype(np.float64)
                if "indices" in prim:
                    idx = read_accessor(prim["indices"]).astype(np.int32).reshape(-1, 3)
                else:
                    n = (len(pos) // 3) * 3
                    idx = np.arange(n, dtype=np.int32).reshape(-1, 3)
                pos_t = _mat4_mul_pts(pos, cur_m)
                v_list.append(pos_t)
                f_list.append(idx + v_off)
                v_off += len(pos_t)
            if v_list and f_list:
                parts.append(ModelPart(name=name, kind="mesh", vertices=np.vstack(v_list), faces=np.vstack(f_list)))
        for ch in node.get("children", []):
            visit(ch, cur_m)

    scenes = gltf.get("scenes", [])
    if scenes:
        sc = scenes[gltf.get("scene", 0)]
        for root_idx in sc.get("nodes", []):
            visit(root_idx, np.eye(4, dtype=np.float64))
    else:
        for i in range(len(nodes)):
            visit(i, np.eye(4, dtype=np.float64))

    return parts


def _load_kn5_parts(filepath: str, cancel_check: Optional[Callable[[], bool]] = None) -> List[ModelPart]:
    _check_cancel(cancel_check)
    chunks: List[bytes] = []
    with open(filepath, "rb") as f:
        while True:
            _check_cancel(cancel_check)
            chunk = f.read(8 * 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
    data = b"".join(chunks)
    del chunks
    _check_cancel(cancel_check)

    pos = 0

    def read_fmt(fmt: str):
        nonlocal pos
        sz = struct.calcsize(fmt)
        if pos < 0 or pos + sz > len(data):
            raise ValueError("Este archivo .KN5 está cifrado a nivel binario o tiene una estructura no estándar y no puede abrirse.")
        vals = struct.unpack_from(fmt, data, pos)
        pos += sz
        return vals

    def read_str() -> str:
        nonlocal pos
        (slen,) = read_fmt("<i")
        if slen <= 0:
            return ""
        if pos + slen > len(data):
            raise ValueError("Este archivo .KN5 está cifrado a nivel binario o tiene una estructura no estándar y no puede abrirse.")
        s = data[pos : pos + slen].decode("utf-8", errors="replace")
        pos += slen
        return s

    if data[:6] != b"sc6969":
        raise ValueError("Archivo KN5 inválido (cabecera no reconocida).")
    pos = 6

    (version,) = read_fmt("<i")
    if version >= 6:
        read_fmt("<i")

    (n_tex,) = read_fmt("<i")
    if n_tex < 0 or n_tex > 100000:
        raise ValueError("Este archivo .KN5 está cifrado a nivel binario o tiene una estructura no estándar y no puede abrirse.")
    for ti in range(n_tex):
        if (ti & 63) == 0:
            _check_cancel(cancel_check)
        read_fmt("<i")
        read_str()
        (tlen,) = read_fmt("<i")
        if tlen < 0 or pos + tlen > len(data):
            raise ValueError("Este archivo .KN5 está cifrado a nivel binario o tiene una estructura no estándar y no puede abrirse.")
        pos += tlen

    (n_mat,) = read_fmt("<i")
    if n_mat < 0 or n_mat > 100000:
        raise ValueError("Este archivo .KN5 está cifrado a nivel binario o tiene una estructura no estándar y no puede abrirse.")
    for mi in range(n_mat):
        if (mi & 63) == 0:
            _check_cancel(cancel_check)
        read_str()
        read_str()
        read_fmt("<BB")
        if version >= 5:
            read_fmt("<i")
        (n_props,) = read_fmt("<i")
        for _ in range(n_props):
            read_str()
            pos += 4 + 8 + 12 + 16
        (n_maps,) = read_fmt("<i")
        for _ in range(n_maps):
            read_str()
            read_fmt("<i")
            read_str()

    parts: List[ModelPart] = []

    def read_node(parent_m: np.ndarray):
        nonlocal pos
        _check_cancel(cancel_check)
        (node_class,) = read_fmt("<i")
        name = read_str()
        (n_children,) = read_fmt("<i")
        read_fmt("<B")

        cur_m = parent_m
        if node_class == 1:
            vals = read_fmt("<16f")
            mat = np.array(vals, dtype=np.float64).reshape(4, 4).T
            cur_m = parent_m @ mat
        elif node_class in (2, 3):
            pos += 3
            if node_class == 3:
                (n_bones,) = read_fmt("<i")
                for _ in range(n_bones):
                    read_str()
                    pos += 64
            (n_verts,) = read_fmt("<i")
            v_stride = 44 if node_class == 2 else 76
            if n_verts < 0 or pos + n_verts * v_stride > len(data):
                raise ValueError("Este archivo .KN5 está cifrado a nivel binario o tiene una estructura no estándar y no puede abrirse.")
            if n_verts > 0:
                raw_v = np.frombuffer(data, dtype=np.uint8, count=n_verts * v_stride, offset=pos).reshape(n_verts, v_stride)
                verts = raw_v[:, :12].copy().view(np.float32).reshape(n_verts, 3).astype(np.float64)
                pos += n_verts * v_stride
            else:
                verts = np.zeros((0, 3), dtype=np.float64)

            (n_idx,) = read_fmt("<i")
            if n_idx < 0 or pos + n_idx * 2 > len(data):
                raise ValueError("Este archivo .KN5 está cifrado a nivel binario o tiene una estructura no estándar y no puede abrirse.")
            if n_idx > 0:
                idx = np.frombuffer(data, dtype=np.uint16, count=n_idx, offset=pos).astype(np.int32)
                pos += n_idx * 2
                n_tri = len(idx) // 3
                faces = idx[: n_tri * 3].reshape(n_tri, 3)
            else:
                faces = np.zeros((0, 3), dtype=np.int32)

            pos += 4 + 4 + 4 + 4 + 16 + 1

            if len(verts) > 0 and len(faces) > 0:
                vt = _mat4_mul_pts(verts, cur_m) * 1000.0
                parts.append(ModelPart(name=name or f"Mesh_{len(parts)+1}", kind="mesh", vertices=vt, faces=faces))
                if (len(parts) & 31) == 0:
                    time.sleep(0)  # Yield GIL so Qt UI remains smooth while parsing large KN5 files

        for _ in range(n_children):
            read_node(cur_m)

    read_node(np.eye(4, dtype=np.float64))
    return parts


# ---------------------------------------------------------------------------
# CAD Loader (OCP standalone or FreeCAD fallback)
# ---------------------------------------------------------------------------

def _is_generic_step_name(name: str) -> bool:
    low = (name or "").strip().lower()
    if not low:
        return True
    return low.startswith(("open cascade", "solid", "compound", "shape", "none", "=>"))


_STEP_SOLID_NAME_RE = re.compile(r"\b(?:MANIFOLD_SOLID_BREP|BREP_WITH_VOIDS)\s*\(\s*'((?:[^']|'')*)'")


def _extract_step_solid_names_from_text(text: str) -> List[str]:
    """Extract solid names in entity order from STEP AP203/AP214 text."""
    return [m.replace("''", "'").strip() for m in _STEP_SOLID_NAME_RE.findall(text or "")]


def _extract_step_solid_names(filepath: str) -> List[str]:
    """Safely read a STEP file and extract MANIFOLD_SOLID_BREP / BREP_WITH_VOIDS names."""
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as fh:
            return _extract_step_solid_names_from_text(fh.read())
    except Exception:
        return []


def _build_named_cad_solids(
    solids: List[Any],
    raw_names: List[str],
    color: Optional[Tuple[float, float, float]] = None,
) -> List[ModelPart]:
    """Build ModelPart list for multi-solid CAD shapes, recovering STEP solid names when available."""
    use_raw = (len(raw_names) == len(solids)) and any(
        nm and not _is_generic_step_name(nm) for nm in raw_names
    )
    parts: List[ModelPart] = []
    def_counts: Dict[str, int] = {}
    used_disp: set = set()
    for idx, sol in enumerate(solids, 1):
        cand = raw_names[idx - 1].strip() if use_raw else ""
        canon = cand if (cand and not _is_generic_step_name(cand)) else f"Sólido {idx}"
        ckey = canon.lower()
        n_inst = def_counts.get(ckey, 0) + 1
        def_counts[ckey] = n_inst
        disp = canon if (n_inst == 1 and canon not in used_disp) else f"{canon} #{n_inst}"
        while disp in used_disp:
            n_inst += 1
            disp = f"{canon} #{n_inst}"
        used_disp.add(disp)
        parts.append(
            ModelPart(
                name=disp,
                kind="cad",
                shape=sol,
                definition_name=canon,
                color_rgb=color,
            )
        )
    return parts


def _xcaf_label_name(lbl: Any) -> str:
    try:
        attr = TDataStd_Name()
        if lbl.FindAttribute(TDataStd_Name.GetID_s(), attr):
            return str(attr.Get().ToExtString() or "").strip()
    except Exception:
        pass
    return ""


def _xcaf_shape_color(ct: Any, st: Any, lbl: Any, shp: Any) -> Optional[Tuple[float, float, float]]:
    """Extract RGB color safely using XCAFDoc_ColorTool instance GetColor(TopoDS_Shape, ...)."""
    sc = Quantity_Color()

    def _probe(cand_shp: Any) -> Optional[Tuple[float, float, float]]:
        if cand_shp is None or cand_shp.IsNull():
            return None
        for ctype in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen, XCAFDoc_ColorCurv):
            try:
                if ct.GetColor(cand_shp, ctype, sc):
                    return (
                        max(0.0, min(1.0, float(sc.Red()))),
                        max(0.0, min(1.0, float(sc.Green()))),
                        max(0.0, min(1.0, float(sc.Blue()))),
                    )
            except Exception:
                continue
        return None

    top_col = _probe(shp)
    if top_col is not None:
        return top_col

    try:
        subs = _TDF_LabelSeq()
        st.GetSubShapes_s(lbl, subs)
        for j in range(1, subs.Length() + 1):
            try:
                sub_shp = st.GetShape_s(subs.Value(j))
                sub_col = _probe(sub_shp)
                if sub_col is not None:
                    return sub_col
            except Exception:
                continue
    except Exception:
        pass
    return None


def _load_step_xcaf_ocp(
    filepath: str,
    stem: str,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> Optional[List[ModelPart]]:
    """Load STEP assembly via OCP XCAF preserving hierarchy, part names, instances, and native colors."""
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    reader.SetColorMode(True)
    reader.SetLayerMode(False)
    if reader.ReadFile(filepath) != IFSelect_RetDone:
        raise RuntimeError(f"No se pudo leer el archivo STEP: {filepath}")
    _check_cancel(cancel_check)
    if not reader.Transfer(doc):
        return None
    _check_cancel(cancel_check)

    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

    free_shapes = _TDF_LabelSeq()
    st.GetFreeShapes(free_shapes)
    if free_shapes.Length() == 0:
        return None

    leaves: List[Tuple[str, str, Any, Optional[Tuple[float, float, float]]]] = []

    def _walk(lbl: Any, parent_loc: Any, parent_col: Optional[Tuple[float, float, float]]) -> None:
        _check_cancel(cancel_check)
        nm = _xcaf_label_name(lbl)
        is_ref = st.IsReference_s(lbl)
        is_asm = st.IsAssembly_s(lbl)
        loc = st.GetLocation_s(lbl)
        cur_loc = parent_loc.Multiplied(loc)
        cur_col = _xcaf_shape_color(ct, st, lbl, st.GetShape_s(lbl)) or parent_col

        if is_ref:
            ref_lbl = TDF_Label()
            st.GetReferredShape_s(lbl, ref_lbl)
            ref_nm = _xcaf_label_name(ref_lbl)
            ref_col = cur_col or _xcaf_shape_color(ct, st, ref_lbl, st.GetShape_s(ref_lbl))
            if st.IsAssembly_s(ref_lbl):
                comps = _TDF_LabelSeq()
                st.GetComponents_s(ref_lbl, comps)
                for ci in range(1, comps.Length() + 1):
                    _walk(comps.Value(ci), cur_loc, ref_col)
            else:
                base_shp = st.GetShape_s(ref_lbl)
                if base_shp is not None and not base_shp.IsNull():
                    if ref_col is None:
                        ref_col = _xcaf_shape_color(ct, st, ref_lbl, base_shp)
                    leaves.append((ref_nm or nm, nm, base_shp.Moved(cur_loc), ref_col))
        elif is_asm:
            comps = _TDF_LabelSeq()
            st.GetComponents_s(lbl, comps)
            for ci in range(1, comps.Length() + 1):
                _walk(comps.Value(ci), cur_loc, cur_col)
        else:
            base_shp = st.GetShape_s(lbl)
            if base_shp is not None and not base_shp.IsNull():
                if cur_col is None:
                    cur_col = _xcaf_shape_color(ct, st, lbl, base_shp)
                leaves.append((nm, nm, base_shp.Moved(cur_loc), cur_col))

    for fi in range(1, free_shapes.Length() + 1):
        _walk(free_shapes.Value(fi), TopLoc_Location(), None)

    if not leaves:
        return None

    solid_fn = getattr(TopoDS, "Solid_s", None) or getattr(TopoDS, "Solid")
    if len(leaves) == 1:
        def_nm, inst_nm, shp, col = leaves[0]
        solids: List[Any] = []
        exp = TopExp_Explorer(shp, TopAbs_SOLID)
        while exp.More():
            _check_cancel(cancel_check)
            solids.append(solid_fn(exp.Current()))
            exp.Next()
        if len(solids) > 1:
            return _build_named_cad_solids(solids, _extract_step_solid_names(filepath), color=col)
        raw_nm = def_nm or inst_nm
        clean_nm = stem if _is_generic_step_name(raw_nm) else raw_nm
        return [
            ModelPart(
                name=clean_nm,
                kind="cad",
                shape=shp,
                definition_name=clean_nm,
                color_rgb=col,
            )
        ]

    # Multi-part assembly: preserve definition_name for BOM grouping + unique display names
    parts: List[ModelPart] = []
    def_counts: Dict[str, int] = {}
    used_display: set = set()
    for idx, (def_nm, inst_nm, shp, col) in enumerate(leaves, 1):
        canon = def_nm if not _is_generic_step_name(def_nm) else (
            inst_nm if not _is_generic_step_name(inst_nm) else f"Pieza {idx}"
        )
        ckey = canon.lower()
        n_inst = def_counts.get(ckey, 0) + 1
        def_counts[ckey] = n_inst

        cand_disp = (inst_nm or "").strip()
        if _is_generic_step_name(cand_disp) or cand_disp == canon or cand_disp in used_display:
            disp = canon if (n_inst == 1 and canon not in used_display) else f"{canon} #{n_inst}"
            while disp in used_display:
                n_inst += 1
                disp = f"{canon} #{n_inst}"
        else:
            disp = cand_disp
        used_display.add(disp)
        parts.append(
            ModelPart(
                name=disp,
                kind="cad",
                shape=shp,
                definition_name=canon,
                color_rgb=col,
            )
        )
    return parts


def _load_cad_parts(filepath: str, ext: str, stem: str, cancel_check: Optional[Callable[[], bool]] = None) -> List[ModelPart]:
    _check_cancel(cancel_check)
    if CAD_BACKEND == "ocp":
        with _OCP_LOCK:
            if ext in (".step", ".stp") and XCAF_AVAILABLE:
                try:
                    xcaf_parts = _load_step_xcaf_ocp(filepath, stem, cancel_check=cancel_check)
                    if xcaf_parts:
                        return xcaf_parts
                except ProjectionCancelled:
                    raise
                except Exception:
                    pass

            if ext in (".step", ".stp"):
                reader = STEPControl_Reader()
                if reader.ReadFile(filepath) != IFSelect_RetDone:
                    raise RuntimeError(f"No se pudo leer el archivo STEP: {filepath}")
                _check_cancel(cancel_check)
                reader.TransferRoots()
                shape = reader.OneShape()
            elif ext in (".iges", ".igs"):
                reader = IGESControl_Reader()
                if reader.ReadFile(filepath) != IFSelect_RetDone:
                    raise RuntimeError(f"No se pudo leer el archivo IGES: {filepath}")
                _check_cancel(cancel_check)
                reader.TransferRoots()
                shape = reader.OneShape()
            else:
                shape = TopoDS_Compound()
                read_fn = getattr(BRepTools, "Read_s", None) or getattr(BRepTools, "Read")
                read_fn(shape, filepath, BRep_Builder())

            _check_cancel(cancel_check)
            solids_fb: List[Any] = []
            solid_fn = getattr(TopoDS, "Solid_s", None) or getattr(TopoDS, "Solid")
            exp = TopExp_Explorer(shape, TopAbs_SOLID)
            while exp.More():
                _check_cancel(cancel_check)
                solids_fb.append(solid_fn(exp.Current()))
                exp.Next()
            if not solids_fb:
                return [ModelPart(name=stem, kind="cad", shape=shape)]
            if len(solids_fb) == 1:
                return [ModelPart(name=stem, kind="cad", shape=solids_fb[0])]
            raw_fb = _extract_step_solid_names(filepath) if ext in (".step", ".stp") else []
            return _build_named_cad_solids(solids_fb, raw_fb)

    elif CAD_BACKEND == "freecad":
        parts = []
        doc_name = "Cota3D_Import"
        if doc_name in FreeCAD.listDocuments():
            FreeCAD.closeDocument(doc_name)
        doc = FreeCAD.newDocument(doc_name)
        try:
            import Import
            Import.insert(filepath, doc.Name)
            _check_cancel(cancel_check)
            doc.recompute()
            for obj in doc.Objects:
                _check_cancel(cancel_check)
                if hasattr(obj, "Shape") and obj.Shape and not obj.Shape.isNull():
                    if len(obj.Shape.Solids) > 0 or len(obj.Shape.Faces) > 0:
                        if obj.TypeId in ("App::Part", "App::DocumentObjectGroup"):
                            continue
                        parts.append(ModelPart(name=obj.Label or obj.Name, kind="cad", shape=obj.Shape.copy()))
        except ProjectionCancelled:
            raise
        except Exception:
            parts = []
        finally:
            try:
                FreeCAD.closeDocument(doc.Name)
            except Exception:
                pass
        if not parts:
            shp = Part.read(filepath)
            solids = shp.Solids
            if len(solids) > 1:
                for i, sol in enumerate(solids, 1):
                    parts.append(ModelPart(name=f"Sólido {i}", kind="cad", shape=sol))
            else:
                parts.append(ModelPart(name=stem, kind="cad", shape=shp))
        return parts

    else:
        raise RuntimeError("No hay motor CAD (OCP ni FreeCAD) disponible para leer archivos STEP/IGES.")


def load_model(filepath: str, cancel_check: Optional[Callable[[], bool]] = None) -> LoadedModel:
    if not os.path.isfile(filepath):
        raise FileNotFoundError(f"No se encontró el archivo: {filepath}")
    _check_cancel(cancel_check)

    ext = os.path.splitext(filepath)[1].lower()
    filename = os.path.basename(filepath)
    stem = os.path.splitext(filename)[0]

    if ext in (".step", ".stp", ".iges", ".igs", ".brep", ".brp"):
        parts = _load_cad_parts(filepath, ext, stem, cancel_check=cancel_check)
        return LoadedModel(filepath=filepath, filename=filename, kind="cad", parts=parts)

    elif ext == ".stl":
        v, f = _load_stl_arrays(filepath, cancel_check=cancel_check)
        return LoadedModel(
            filepath=filepath,
            filename=filename,
            kind="mesh",
            parts=[ModelPart(name=stem, kind="mesh", vertices=v, faces=f)],
        )

    elif ext == ".obj":
        parts = _load_obj_parts(filepath, cancel_check=cancel_check)
        return LoadedModel(filepath=filepath, filename=filename, kind="mesh", parts=parts)

    elif ext == ".3mf":
        parts = _load_3mf_parts(filepath, cancel_check=cancel_check)
        return LoadedModel(filepath=filepath, filename=filename, kind="mesh", parts=parts)

    elif ext in (".glb", ".gltf"):
        parts = _load_gltf_parts(filepath, cancel_check=cancel_check)
        return LoadedModel(filepath=filepath, filename=filename, kind="mesh", parts=parts)

    elif ext == ".kn5":
        parts = _load_kn5_parts(filepath, cancel_check=cancel_check)
        return LoadedModel(filepath=filepath, filename=filename, kind="mesh", parts=parts)

    elif ext in (".ply", ".off") and CAD_BACKEND == "freecad":
        m = FCMesh.Mesh(filepath)
        pts, facets = m.Topology
        v = np.array([[p.x, p.y, p.z] for p in pts], dtype=np.float64)
        f = np.array(facets, dtype=np.int32)
        return LoadedModel(
            filepath=filepath,
            filename=filename,
            kind="mesh",
            parts=[ModelPart(name=stem, kind="mesh", vertices=v, faces=f)],
        )

    elif ext in (".sldprt", ".sldasm"):
        raise ValueError(
            "Los archivos nativos de SolidWorks (.SLDPRT / .SLDASM) usan un formato propietario cerrado.\n"
            "Exportá tu pieza o ensamble desde SolidWorks como .STEP (AP214 o AP242) para abrirlo en Cota3D "
            "con geometría exacta, nombres de piezas, colores y vista explotada."
        )

    else:
        raise ValueError(f"Formato no soportado: {ext}")


# ---------------------------------------------------------------------------
# CAD HLR Projection (OCP standalone or FreeCAD TechDraw)
# ---------------------------------------------------------------------------

def _ocp_edges_to_polylines_2d(shape_2d: Any, deflection: float = 0.08) -> List[np.ndarray]:
    if shape_2d is None or shape_2d.IsNull():
        return []
    build3d = getattr(BRepLib, "BuildCurves3d_s", None) or getattr(BRepLib, "BuildCurves3d")
    edge_fn = getattr(TopoDS, "Edge_s", None) or getattr(TopoDS, "Edge")
    build3d(shape_2d)
    lines: List[np.ndarray] = []
    exp = TopExp_Explorer(shape_2d, TopAbs_EDGE)
    while exp.More():
        edge = edge_fn(exp.Current())
        exp.Next()
        try:
            curve = BRepAdaptor_Curve(edge)
            disc = GCPnts_QuasiUniformDeflection(curve, deflection)
            if disc.IsDone() and disc.NbPoints() >= 2:
                pts = []
                for i in range(1, disc.NbPoints() + 1):
                    p = curve.Value(disc.Parameter(i))
                    pts.append((p.X(), p.Y()))
                lines.append(np.array(pts, dtype=np.float64))
        except Exception:
            continue
    return lines


def _count_cad_faces(shapes: List[Any], limit: int = 2600) -> int:
    """Count B-Rep faces across shapes, stopping early once past limit."""
    cnt = 0
    for s in shapes:
        if s is None or s.IsNull():
            continue
        exp = TopExp_Explorer(s, TopAbs_FACE)
        while exp.More():
            cnt += 1
            if cnt > limit:
                return cnt
            exp.Next()
    return cnt


def _project_cad_view_ocp(
    shapes: List[Any],
    view_name: str,
    include_hidden: bool = True,
    exact_bbox: Optional[Tuple[List[float], List[float]]] = None,
) -> ProjectedView:
    if view_name == "cavalier":
        # Avoid BRepBuilderAPI_GTransform(comp, gt, True) which crashes OCP with access violation on complex trimmed NURBS.
        # Project tessellated B-Rep parts via the exact IRAM 4540 shear vector projector instead.
        n_faces = _count_cad_faces(shapes, limit=2600)
        defl = 0.28 if n_faces > 1200 else 0.16
        parts_vf: List[Tuple[np.ndarray, np.ndarray]] = []
        for s in shapes:
            if s is None or s.IsNull():
                continue
            v_arr, f_arr = _tessellate_cad_part(s, deflection=defl)
            if len(v_arr) > 0 and len(f_arr) > 0:
                parts_vf.append((v_arr, f_arr))
        if not parts_vf:
            return ProjectedView(name=view_name, label=VIEW_LABELS_ES.get(view_name, view_name.upper()))
        return _project_mesh_view(parts_vf, "cavalier", crease_angle_deg=26.0, include_hidden=False)

    if view_name == "iso":
        include_hidden = False

    with _OCP_LOCK:
        view_dir, right_ax, up_ax = VIEW_BASIS[view_name]

        builder = BRep_Builder()
        comp = TopoDS_Compound()
        builder.MakeCompound(comp)
        for s in shapes:
            builder.Add(comp, s)

        # Project using gp_Ax2(origin, Z=view_dir, X=right_ax) -> Y automatically equals up_ax!
        ax2 = gp_Ax2(
            gp_Pnt(0.0, 0.0, 0.0),
            gp_Dir(float(view_dir[0]), float(view_dir[1]), float(view_dir[2])),
            gp_Dir(float(right_ax[0]), float(right_ax[1]), float(right_ax[2])),
        )
        n_faces = _count_cad_faces(shapes, limit=2600)
        if n_faces > 2500:
            BRepMesh_IncrementalMesh(comp, 0.5, False, 0.5, True)
            phlr = HLRBRep_PolyAlgo(comp)
            phlr.Projector(HLRAlgo_Projector(ax2))
            phlr.Update()
            hlr_shapes: Any = HLRBRep_PolyHLRToShape()
            hlr_shapes.Update(phlr)
        else:
            hlr = HLRBRep_Algo()
            hlr.Add(comp)
            hlr.Projector(HLRAlgo_Projector(ax2))
            hlr.Update()
            hlr.Hide()
            hlr_shapes = HLRBRep_HLRToShape(hlr)

        vis_lines: List[np.ndarray] = []
        for shp in (hlr_shapes.VCompound(), hlr_shapes.OutLineVCompound()):
            vis_lines.extend(_ocp_edges_to_polylines_2d(shp))

        hid_lines: List[np.ndarray] = []
        if include_hidden:
            for shp in (hlr_shapes.HCompound(), hlr_shapes.OutLineHCompound()):
                hid_lines.extend(_ocp_edges_to_polylines_2d(shp))

        if vis_lines:
            all_pts = np.vstack(vis_lines)
            xmin, xmax = float(all_pts[:, 0].min()), float(all_pts[:, 0].max())
            ymin, ymax = float(all_pts[:, 1].min()), float(all_pts[:, 1].max())
            if view_name in ("front", "back", "left", "right", "top", "bottom"):
                try:
                    blo, bhi = exact_bbox if exact_bbox is not None else _cad_shape_bbox(comp, use_triangulation=False)
                    corners = np.array(
                        [
                            [blo[0], blo[1], blo[2]],
                            [bhi[0], blo[1], blo[2]],
                            [blo[0], bhi[1], blo[2]],
                            [bhi[0], bhi[1], blo[2]],
                            [blo[0], blo[1], bhi[2]],
                            [bhi[0], blo[1], bhi[2]],
                            [blo[0], bhi[1], bhi[2]],
                            [bhi[0], bhi[1], bhi[2]],
                        ],
                        dtype=np.float64,
                    )
                    ux = corners @ right_ax
                    uy = corners @ up_ax
                    xmin = min(xmin, float(ux.min()))
                    xmax = max(xmax, float(ux.max()))
                    ymin = min(ymin, float(uy.min()))
                    ymax = max(ymax, float(uy.max()))
                except Exception:
                    pass
        else:
            xmin = xmax = ymin = ymax = 0.0

        return ProjectedView(
            name=view_name,
            label=VIEW_LABELS_ES.get(view_name, view_name.upper()),
            visible_lines=vis_lines,
            hidden_lines=hid_lines,
            xmin=xmin,
            xmax=xmax,
            ymin=ymin,
            ymax=ymax,
        )


def _discretize_fc_compound_2d(compound: Any, deflection: float = 0.08) -> List[np.ndarray]:
    if compound is None or compound.isNull():
        return []
    lines: List[np.ndarray] = []
    for edge in compound.Edges:
        try:
            if edge.Length < 1e-4:
                continue
        except Exception:
            continue
        if "Line" in type(edge.Curve).__name__:
            p0 = edge.Vertexes[0].Point
            p1 = edge.Vertexes[-1].Point
            lines.append(np.array([[p0.x, p0.y], [p1.x, p1.y]], dtype=np.float64))
        else:
            pts = edge.discretize(Deflection=deflection)
            if len(pts) >= 2:
                lines.append(np.array([[p.x, p.y] for p in pts], dtype=np.float64))
    return lines


def _project_cad_view_freecad(
    shapes: List[Any],
    view_name: str,
    include_hidden: bool = True,
) -> ProjectedView:
    view_dir, right_ax, up_ax = VIEW_BASIS[view_name]
    compound = shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)

    if view_name == "cavalier":
        rot_mat = Matrix(
            1.0, CAVALIER_K, 0.0, 0.0,
            0.0, CAVALIER_K, 1.0, 0.0,
            0.0, -1.0,       0.0, 0.0,
            0.0, 0.0,        0.0, 1.0,
        )
    else:
        rot_mat = Matrix(
            right_ax[0], right_ax[1], right_ax[2], 0.0,
            up_ax[0],    up_ax[1],    up_ax[2],    0.0,
            view_dir[0], view_dir[1], view_dir[2], 0.0,
            0.0,         0.0,         0.0,         1.0,
        )
    local_shape = compound.transformed(rot_mat)
    bb = local_shape.BoundBox

    proj = TechDraw.projectEx(local_shape, Vector(0, 0, 1))
    vis_lines: List[np.ndarray] = []
    for idx in (0, 3):
        if idx < len(proj) and not proj[idx].isNull():
            vis_lines.extend(_discretize_fc_compound_2d(proj[idx]))

    hid_lines: List[np.ndarray] = []
    if include_hidden:
        for idx in (5, 8):
            if idx < len(proj) and not proj[idx].isNull():
                hid_lines.extend(_discretize_fc_compound_2d(proj[idx]))

    if vis_lines:
        all_pts = np.vstack(vis_lines)
        py_min, py_max = float(all_pts[:, 1].min()), float(all_pts[:, 1].max())
        if abs(-py_max - bb.YMin) + abs(-py_min - bb.YMax) < abs(py_min - bb.YMin) + abs(py_max - bb.YMax):
            vis_lines = [np.column_stack([a[:, 0], -a[:, 1]]) for a in vis_lines]
            hid_lines = [np.column_stack([a[:, 0], -a[:, 1]]) for a in hid_lines]
        px_min, px_max = float(all_pts[:, 0].min()), float(all_pts[:, 0].max())
        if abs(-px_max - bb.XMin) + abs(-px_min - bb.XMax) < abs(px_min - bb.XMin) + abs(px_max - bb.XMax):
            vis_lines = [np.column_stack([-a[:, 0], a[:, 1]]) for a in vis_lines]
            hid_lines = [np.column_stack([-a[:, 0], a[:, 1]]) for a in hid_lines]

    return ProjectedView(
        name=view_name,
        label=VIEW_LABELS_ES.get(view_name, view_name.upper()),
        visible_lines=vis_lines,
        hidden_lines=hid_lines,
        xmin=bb.XMin,
        xmax=bb.XMax,
        ymin=bb.YMin,
        ymax=bb.YMax,
    )


# ---------------------------------------------------------------------------
# Mesh Orthographic Projection (STL / OBJ / 3MF / GLB / KN5)
# ---------------------------------------------------------------------------

def _extract_mesh_candidate_edges(
    verts: np.ndarray,
    faces: np.ndarray,
    view_dir: np.ndarray,
    crease_angle_deg: float = 25.0,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> np.ndarray:
    if len(faces) == 0:
        return np.zeros((0, 2), dtype=np.int32)
    _check_cancel(cancel_check)

    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(fn, axis=1, keepdims=True)
    fn = np.divide(fn, norms, out=np.zeros_like(fn), where=norms > 1e-12)
    facing = fn[:, 0] * view_dir[0] + fn[:, 1] * view_dir[1] + fn[:, 2] * view_dir[2]
    _check_cancel(cancel_check)

    e0 = faces[:, [0, 1]]
    e1 = faces[:, [1, 2]]
    e2 = faces[:, [2, 0]]
    all_e = np.vstack([e0, e1, e2])
    face_ids = np.tile(np.arange(len(faces), dtype=np.int32), 3)

    u = np.minimum(all_e[:, 0], all_e[:, 1])
    v = np.maximum(all_e[:, 0], all_e[:, 1])

    n_verts = int(len(verts)) + 1
    keys = u.astype(np.int64) * n_verts + v.astype(np.int64)
    _check_cancel(cancel_check)
    order = np.argsort(keys, kind="mergesort")
    _check_cancel(cancel_check)
    keys_s = keys[order]
    u_s = u[order]
    v_s = v[order]
    f_s = face_ids[order]

    diffs = np.empty(len(keys_s) + 1, dtype=bool)
    diffs[0] = True
    diffs[-1] = True
    diffs[1:-1] = keys_s[1:] != keys_s[:-1]
    starts = np.nonzero(diffs[:-1])[0]
    counts = np.diff(np.nonzero(diffs)[0])

    cos_thresh = math.cos(math.radians(crease_angle_deg))

    idx1 = starts[counts == 1]
    idx2 = starts[counts == 2]
    fA = f_s[idx2]
    fB = f_s[idx2 + 1]

    dot_ab = np.sum(fn[fA] * fn[fB], axis=1)
    is_sharp = dot_ab < cos_thresh
    is_sil = (facing[fA] > 1e-5) != (facing[fB] > 1e-5)
    keep2 = idx2[is_sharp | is_sil]

    idx3 = starts[counts > 2]
    keep = np.concatenate([idx1, keep2, idx3])
    return np.column_stack([u_s[keep], v_s[keep]])


def _circumcircle_3pts(
    p1: np.ndarray,
    p2: np.ndarray,
    p3: np.ndarray,
) -> Optional[Tuple[float, float, float]]:
    """Exact 2D circumcircle through three points; rejects nearly collinear triples."""
    ax, ay = float(p1[0]), float(p1[1])
    bx, by = float(p2[0]), float(p2[1])
    cx, cy = float(p3[0]), float(p3[1])
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-10:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    if not (0.15 <= r <= 5000.0):
        return None
    return ux, uy, r


def fit_and_validate_circle(
    pts: np.ndarray,
    is_closed: bool = False,
) -> Optional[Tuple[float, float, float, bool, float, float]]:
    """
    Algebraic Kåsa circle fit + monotone angular sweep validator.
    Works on both analytical CAD curves and CAD/Blender polygonal tessellations
    while strictly rejecting polygons (<8 sides like hex nuts), organic splines, and corners.
    Returns (cx, cy, r, is_full, a_start_rad_ccw, a_sweep_rad) or None.
    """
    n = len(pts)
    if n < 4:
        return None
    xm = float(pts[:, 0].mean())
    ym = float(pts[:, 1].mean())
    x0 = pts[:, 0] - xm
    y0 = pts[:, 1] - ym
    A = np.column_stack([2.0 * x0, 2.0 * y0, np.ones_like(x0)])
    sol, _, rank, _ = np.linalg.lstsq(A, x0 * x0 + y0 * y0, rcond=None)
    if rank < 3:
        return None
    a, b, c_val = float(sol[0]), float(sol[1]), float(sol[2])
    r2 = c_val + a * a + b * b
    if r2 <= 0.02:
        return None
    r = math.sqrt(r2)
    if not (0.15 <= r <= 5000.0):
        return None
    cx = xm + a
    cy = ym + b
    dists = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
    errs = np.abs(dists - r)
    max_err = float(errs.max())
    rms_err = float(np.sqrt(np.mean(errs * errs)))
    if max_err > min(0.08, max(0.015, r * 0.008)):
        return None
    if rms_err > min(0.04, max(0.008, r * 0.004)):
        return None

    angs = np.arctan2(pts[:, 1] - cy, pts[:, 0] - cx)
    angs_seq = np.append(angs, angs[0]) if is_closed else angs
    dth = np.diff(angs_seq)
    dth = (dth + math.pi) % (2.0 * math.pi) - math.pi
    abs_dth = np.abs(dth)
    if np.any(abs_dth > math.radians(48.0)):
        return None
    sig = dth[abs_dth > 1e-4]
    if len(sig) < 3:
        return None
    if not (np.all(sig > 0.0) or np.all(sig < 0.0)):
        return None
    sweep = float(np.sum(abs_dth))
    if n < 8 and sweep < math.radians(35.0):
        return None
    if sweep < math.radians(28.0):
        return None
    is_full = bool((is_closed or sweep >= math.radians(315.0)) and n >= 8)
    if is_closed and not is_full:
        return None
    if is_full:
        a_start, a_sweep = 0.0, 2.0 * math.pi
    else:
        a_start = float(angs[0] if sig[0] > 0.0 else angs[-1])
        a_sweep = min(2.0 * math.pi, sweep)
    return cx, cy, r, is_full, a_start, a_sweep


def _simplify_collinear_2d(
    pts: np.ndarray,
    edge_vis: Optional[np.ndarray] = None,
    is_closed: bool = False,
    max_perp: float = 1e-3,
    max_sin: float = 2e-3,
) -> Tuple[np.ndarray, Optional[np.ndarray]]:
    """Collapse collinear mid-face pass-through vertices (e.g. diagonal edges from mesh slicing)."""
    n = len(pts)
    if n < 3:
        return pts, edge_vis
    res_pts = [pts[0]]
    res_vis: Optional[List[bool]] = [] if edge_vis is not None and len(edge_vis) >= n - 1 else None
    last_vis = bool(edge_vis[0]) if res_vis is not None else True

    for i in range(1, n):
        cur_p = pts[i]
        next_p = pts[(i + 1) % n] if (i == n - 1 and is_closed) else (pts[i + 1] if i < n - 1 else None)
        next_v = bool(edge_vis[i]) if (res_vis is not None and i < len(edge_vis)) else last_vis
        drop = False
        if next_p is not None and len(res_pts) >= 1:
            a, b, c = res_pts[-1], cur_p, next_p
            v1 = b - a
            v2 = c - b
            l1 = math.hypot(float(v1[0]), float(v1[1]))
            l2 = math.hypot(float(v2[0]), float(v2[1]))
            if l1 > 1e-6 and l2 > 1e-6:
                cross = abs(float(v1[0] * v2[1] - v1[1] * v2[0]))
                dot = float(v1[0] * v2[0] + v1[1] * v2[1])
                if dot > 0.0 and (cross / (l1 * l2)) < max_sin:
                    lc = math.hypot(float(c[0] - a[0]), float(c[1] - a[1]))
                    if lc > 1e-9:
                        perp = abs(float((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0]))) / lc
                        if perp < max_perp:
                            drop = True
        if drop:
            last_vis = last_vis or next_v
        else:
            if res_vis is not None:
                res_vis.append(last_vis)
            res_pts.append(cur_p)
            last_vis = next_v

    if is_closed and len(res_pts) >= 4:
        # Also check whether index 0 itself was a collinear midpoint between res_pts[-1] and res_pts[1]
        a, b, c = res_pts[-1], res_pts[0], res_pts[1]
        v1, v2 = b - a, c - b
        l1 = math.hypot(float(v1[0]), float(v1[1]))
        l2 = math.hypot(float(v2[0]), float(v2[1]))
        if l1 > 1e-6 and l2 > 1e-6:
            cross = abs(float(v1[0] * v2[1] - v1[1] * v2[0]))
            dot = float(v1[0] * v2[0] + v1[1] * v2[1])
            if dot > 0.0 and (cross / (l1 * l2)) < max_sin:
                lc = math.hypot(float(c[0] - a[0]), float(c[1] - a[1]))
                if lc > 1e-9 and (abs(float((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0]))) / lc) < max_perp:
                    res_pts.pop(0)
                    if res_vis is not None and len(res_vis) >= 2:
                        first_v = res_vis.pop(0)
                        res_vis[-1] = bool(res_vis[-1] or first_v)

    if res_vis is not None:
        if is_closed and len(res_vis) < len(res_pts):
            res_vis.append(last_vis)
        ev_out: Optional[np.ndarray] = np.asarray(res_vis[: len(res_pts)], dtype=bool)
    else:
        ev_out = None
    return np.asarray(res_pts, dtype=np.float64), ev_out


def _extract_arcs_from_chain(
    pts: np.ndarray,
    is_closed: bool = False,
    edge_vis: Optional[np.ndarray] = None,
) -> List[Tuple[float, float, float, bool, float, float, float]]:
    """
    Extract exact circles or sub-arcs from an ordered 2D polyline chain.
    Returns list of (cx, cy, r, is_full, a_start, a_sweep, vis_frac).
    """
    if len(pts) < 4:
        return []
    d = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
    keep = np.concatenate(([True], d > 1e-5))
    pts_f = pts[keep]
    ev_f = edge_vis[keep[1:]] if edge_vis is not None and len(edge_vis) == len(d) else None
    if is_closed and len(pts_f) >= 2 and math.hypot(pts_f[0, 0] - pts_f[-1, 0], pts_f[0, 1] - pts_f[-1, 1]) < 1e-3:
        pts_f = pts_f[:-1]
    pts_f, ev_f = _simplify_collinear_2d(pts_f, edge_vis=ev_f, is_closed=is_closed)
    n = len(pts_f)
    if n < 4:
        return []

    whole = fit_and_validate_circle(pts_f, is_closed=is_closed)
    if whole is not None:
        v_frac = float(np.mean(ev_f)) if (ev_f is not None and len(ev_f) > 0) else 1.0
        cx, cy, r, is_full, a_start, a_sweep = whole
        return [(cx, cy, r, is_full, a_start, a_sweep, v_frac)]

    found: List[Tuple[float, float, float, bool, float, float, float]] = []
    if is_closed:
        pad = min(6, n)
        work = np.vstack([pts_f, pts_f[:pad]])
        ev_w = np.concatenate([ev_f, ev_f[:pad]]) if (ev_f is not None and len(ev_f) >= pad) else ev_f
    else:
        work = pts_f
        ev_w = ev_f
    m = len(work)
    i = 0
    while i <= m - 4:
        cc = _circumcircle_3pts(work[i], work[i + 1], work[i + 2])
        if cc is None:
            i += 1
            continue
        cx, cy, r = cc
        tol = min(0.06, max(0.015, r * 0.008))
        if abs(math.hypot(work[i + 3, 0] - cx, work[i + 3, 1] - cy) - r) > tol:
            i += 1
            continue
        v0 = work[i + 1] - work[i]
        v1 = work[i + 2] - work[i + 1]
        v2 = work[i + 3] - work[i + 2]
        c0 = v0[0] * v1[1] - v0[1] * v1[0]
        c1 = v1[0] * v2[1] - v1[1] * v2[0]
        if c0 * c1 <= 0.0:
            i += 1
            continue
        sgn = 1.0 if c0 > 0.0 else -1.0
        j = i + 4
        cur_cx, cur_cy, cur_r = cx, cy, r
        while j < m:
            if is_closed and (j - i) >= n:
                break
            va = work[j - 1] - work[j - 2]
            vb = work[j] - work[j - 1]
            if (va[0] * vb[1] - va[1] * vb[0]) * sgn <= 0.0:
                break
            if abs(math.hypot(work[j, 0] - cur_cx, work[j, 1] - cur_cy) - cur_r) > min(0.08, max(0.02, cur_r * 0.012)):
                break
            j += 1
            if (j - i) in (5, 8, 12, 20, 32):
                f2 = fit_and_validate_circle(work[i:j], is_closed=False)
                if f2 is not None:
                    cur_cx, cur_cy, cur_r = f2[0], f2[1], f2[2]
        res = fit_and_validate_circle(work[i:j], is_closed=False)
        if res is not None:
            if ev_w is not None and j - 1 <= len(ev_w) and (j - 1) > i:
                v_frac = float(np.mean(ev_w[i : j - 1]))
            else:
                v_frac = 1.0
            rx, ry, rr, rfull, r_as, r_sw = res
            found.append((rx, ry, rr, rfull, r_as, r_sw, v_frac))
            i = j - 1
        else:
            i += 1
    return found


def _chain_2d_segments_to_circles(
    segs: List[np.ndarray],
    edge_vis: Optional[np.ndarray] = None,
    include_hidden: bool = False,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> List[Tuple[float, float, float, bool, bool, float, float]]:
    """Chain disconnected 2D (2,2) segments and extract validated circles & arcs."""
    if len(segs) < 4:
        return []
    arr = np.asarray(segs, dtype=np.float64)
    if arr.ndim != 3 or arr.shape[1:] != (2, 2):
        return []

    p0 = np.round(arr[:, 0] * 1000.0).astype(np.int64)
    p1 = np.round(arr[:, 1] * 1000.0).astype(np.int64)
    adj: Dict[Tuple[int, int], List[Tuple[int, int, Tuple[int, int]]]] = defaultdict(list)
    seen_e = set()
    for i in range(len(arr)):
        k0 = (int(p0[i, 0]), int(p0[i, 1]))
        k1 = (int(p1[i, 0]), int(p1[i, 1]))
        if k0 == k1:
            continue
        ek = (k0, k1) if k0 <= k1 else (k1, k0)
        if ek in seen_e:
            continue
        seen_e.add(ek)
        adj[k0].append((i, 0, k1))
        adj[k1].append((i, 1, k0))

    used = [False] * len(arr)
    raw_circs: List[Tuple[float, float, float, bool, bool, float, float]] = []
    keys = [k for k, v in adj.items() if len(v) != 2] + [k for k, v in adj.items() if len(v) == 2]
    for step_k, start_k in enumerate(keys):
        if (step_k & 1023) == 0:
            _check_cancel(cancel_check)
        for ei, end_idx, next_k in adj[start_k]:
            if used[ei]:
                continue
            used[ei] = True
            pts_list = [arr[ei, end_idx], arr[ei, 1 - end_idx]]
            e_indices = [ei]
            cur_k = next_k
            while True:
                cands = [(nei, nend, nnk) for (nei, nend, nnk) in adj[cur_k] if not used[nei]]
                if not cands:
                    break
                if len(cands) == 1:
                    nei, nend, nnk = cands[0]
                else:
                    vp = pts_list[-1] - pts_list[-2]
                    npv = math.hypot(float(vp[0]), float(vp[1]))
                    best = None
                    best_dot = -2.0
                    for cand in cands:
                        vnext = arr[cand[0], 1 - cand[1]] - arr[cand[0], cand[1]]
                        nnv = math.hypot(float(vnext[0]), float(vnext[1]))
                        if npv > 1e-9 and nnv > 1e-9:
                            dot = float(vp[0] * vnext[0] + vp[1] * vnext[1]) / (npv * nnv)
                            if dot > best_dot:
                                best_dot = dot
                                best = cand
                    if best is None or best_dot < 0.2:
                        break
                    nei, nend, nnk = best
                used[nei] = True
                pts_list.append(arr[nei, 1 - nend])
                e_indices.append(nei)
                cur_k = nnk
                if cur_k == start_k:
                    break
            if len(pts_list) >= 4:
                pts_arr = np.asarray(pts_list, dtype=np.float64)
                ev_arr = edge_vis[e_indices] if edge_vis is not None else None
                for cx, cy, r, is_full, a_start, a_sweep, v_frac in _extract_arcs_from_chain(
                    pts_arr, is_closed=(cur_k == start_k), edge_vis=ev_arr
                ):
                    is_hid = v_frac < 0.35
                    if is_hid and not include_hidden:
                        continue
                    raw_circs.append((cx, cy, r, is_full, is_hid, a_start, a_sweep))

    ded: Dict[Tuple[int, int, int], Tuple[float, float, float, bool, bool, float, float]] = {}
    for item in raw_circs:
        cx, cy, r, is_full, is_hid, a_start, a_sweep = item
        dk = (round(cx * 10.0), round(cy * 10.0), round(r * 10.0))
        prev = ded.get(dk)
        if prev is None or (not is_hid, is_full, a_sweep) > (not prev[4], prev[3], prev[6]):
            ded[dk] = item
    return list(ded.values())


def _detect_mesh_circles_from_edges(
    v_local: np.ndarray,
    edges: np.ndarray,
    edge_vis_mask: np.ndarray,
    view_name: str,
    include_hidden: bool = True,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> List[Tuple[float, float, float, bool, bool, float, float]]:
    """
    OrcaSlicer-style coplanar edge clustering + exact circle/arc recovery for polygonal meshes.
    Clusters edges perpendicular to the projection axis by Z depth so overlapping faces at
    different heights never interfere during polyline chaining.
    """
    if view_name in ("iso", "cavalier") or len(edges) < 4:
        return []
    _check_cancel(cancel_check)

    ea = v_local[edges[:, 0]]
    eb = v_local[edges[:, 1]]
    coplanar = np.abs(ea[:, 2] - eb[:, 2]) < 0.03
    if not np.any(coplanar):
        return []
    e_cop = edges[coplanar]
    vis_cop = edge_vis_mask[coplanar]
    if len(e_cop) < 4 or len(e_cop) > 90000:
        return []

    z_mid = 0.5 * (v_local[e_cop[:, 0], 2] + v_local[e_cop[:, 1], 2])
    z_ord = np.argsort(z_mid, kind="mergesort")
    z_s = z_mid[z_ord]
    breaks = np.nonzero(np.diff(z_s) > 0.04)[0] + 1
    starts = np.concatenate(([0], breaks))
    ends = np.concatenate((breaks, [len(z_s)]))

    raw_circs: List[Tuple[float, float, float, bool, bool, float, float]] = []
    for c_i, (s_idx, e_idx) in enumerate(zip(starts, ends)):
        if (e_idx - s_idx) < 4:
            continue
        if (c_i & 63) == 0:
            _check_cancel(cancel_check)
        grp = z_ord[s_idx:e_idx]
        sub_edges = e_cop[grp]
        sub_vis = vis_cop[grp]
        p0_2d = v_local[sub_edges[:, 0], :2]
        p1_2d = v_local[sub_edges[:, 1], :2]
        k0_arr = np.round(p0_2d * 1000.0).astype(np.int64)
        k1_arr = np.round(p1_2d * 1000.0).astype(np.int64)

        adj: Dict[Tuple[int, int], List[Tuple[int, int, Tuple[int, int]]]] = defaultdict(list)
        seen_e = set()
        for li in range(len(sub_edges)):
            k0 = (int(k0_arr[li, 0]), int(k0_arr[li, 1]))
            k1 = (int(k1_arr[li, 0]), int(k1_arr[li, 1]))
            if k0 == k1:
                continue
            ek = (k0, k1) if k0 <= k1 else (k1, k0)
            if ek in seen_e:
                continue
            seen_e.add(ek)
            adj[k0].append((li, 0, k1))
            adj[k1].append((li, 1, k0))

        used = [False] * len(sub_edges)
        keys = [k for k, v in adj.items() if len(v) != 2] + [k for k, v in adj.items() if len(v) == 2]
        for start_k in keys:
            for ei, end_idx, next_k in adj[start_k]:
                if used[ei]:
                    continue
                used[ei] = True
                pts_list = [
                    p0_2d[ei] if end_idx == 0 else p1_2d[ei],
                    p1_2d[ei] if end_idx == 0 else p0_2d[ei],
                ]
                e_indices = [ei]
                cur_k = next_k
                while True:
                    cands = [(nei, nend, nnk) for (nei, nend, nnk) in adj[cur_k] if not used[nei]]
                    if not cands:
                        break
                    if len(cands) == 1:
                        nei, nend, nnk = cands[0]
                    else:
                        vp = pts_list[-1] - pts_list[-2]
                        npv = math.hypot(float(vp[0]), float(vp[1]))
                        best = None
                        best_dot = -2.0
                        for cand in cands:
                            ci, cend, _ = cand
                            c_start = p0_2d[ci] if cend == 0 else p1_2d[ci]
                            c_end = p1_2d[ci] if cend == 0 else p0_2d[ci]
                            vn = c_end - c_start
                            nnv = math.hypot(float(vn[0]), float(vn[1]))
                            if npv > 1e-9 and nnv > 1e-9:
                                dot = float(vp[0] * vn[0] + vp[1] * vn[1]) / (npv * nnv)
                                if dot > best_dot:
                                    best_dot = dot
                                    best = cand
                        if best is None or best_dot < 0.2:
                            break
                        nei, nend, nnk = best
                    used[nei] = True
                    pts_list.append(p1_2d[nei] if nend == 0 else p0_2d[nei])
                    e_indices.append(nei)
                    cur_k = nnk
                    if cur_k == start_k:
                        break
                if len(pts_list) >= 4:
                    pts_arr = np.asarray(pts_list, dtype=np.float64)
                    ev_arr = sub_vis[e_indices]
                    for cx, cy, r, is_full, a_start, a_sweep, v_frac in _extract_arcs_from_chain(
                        pts_arr, is_closed=(cur_k == start_k), edge_vis=ev_arr
                    ):
                        is_hid = v_frac < 0.35
                        if is_hid and not include_hidden:
                            continue
                        raw_circs.append((cx, cy, r, is_full, is_hid, a_start, a_sweep))

    ded: Dict[Tuple[int, int, int], Tuple[float, float, float, bool, bool, float, float]] = {}
    for item in raw_circs:
        cx, cy, r, is_full, is_hid, a_start, a_sweep = item
        dk = (round(cx * 10.0), round(cy * 10.0), round(r * 10.0))
        prev = ded.get(dk)
        if prev is None or (not is_hid, is_full, a_sweep) > (not prev[4], prev[3], prev[6]):
            ded[dk] = item
    return list(ded.values())


def _classify_mesh_edges_visibility(
    v_local: np.ndarray,
    faces: np.ndarray,
    edges: np.ndarray,
    grid_res: int = 96,
    cancel_check: Optional[Callable[[], bool]] = None,
    return_vis_edges: bool = False,
):
    if len(edges) == 0:
        if return_vis_edges:
            return [], [], edges, np.zeros(0, dtype=bool)
        return [], []

    p0 = v_local[faces[:, 0]]
    p1 = v_local[faces[:, 1]]
    p2 = v_local[faces[:, 2]]
    cross_z = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0])
    occ_mask = cross_z > 1e-8
    if not np.any(occ_mask):
        vis = [v_local[e, :2] for e in edges]
        if return_vis_edges:
            return vis, [], edges, np.ones(len(edges), dtype=bool)
        return vis, []

    t0 = p0[occ_mask]
    t1 = p1[occ_mask]
    t2 = p2[occ_mask]
    area2 = cross_z[occ_mask]

    xmin, ymin = float(v_local[:, 0].min()), float(v_local[:, 1].min())
    xmax, ymax = float(v_local[:, 0].max()), float(v_local[:, 1].max())
    dx = max(xmax - xmin, 1e-6)
    dy = max(ymax - ymin, 1e-6)
    z_span = max(float(v_local[:, 2].max() - v_local[:, 2].min()), 1.0)
    z_eps = max(0.05, z_span * 1e-3)

    if len(t0) > 150000:
        grid_res = 128

    tx_min = np.clip(((np.minimum(np.minimum(t0[:, 0], t1[:, 0]), t2[:, 0]) - xmin) / dx * grid_res).astype(np.int32), 0, grid_res - 1)
    tx_max = np.clip(((np.maximum(np.maximum(t0[:, 0], t1[:, 0]), t2[:, 0]) - xmin) / dx * grid_res).astype(np.int32), 0, grid_res - 1)
    ty_min = np.clip(((np.minimum(np.minimum(t0[:, 1], t1[:, 1]), t2[:, 1]) - ymin) / dy * grid_res).astype(np.int32), 0, grid_res - 1)
    ty_max = np.clip(((np.maximum(np.maximum(t0[:, 1], t1[:, 1]), t2[:, 1]) - ymin) / dy * grid_res).astype(np.int32), 0, grid_res - 1)

    ea = v_local[edges[:, 0]]
    eb = v_local[edges[:, 1]]
    min_edge_len = 1e-4 if len(edges) <= 35000 else max(1e-4, 0.00045 * max(dx, dy))
    valid_e = (np.abs(ea[:, 0] - eb[:, 0]) + np.abs(ea[:, 1] - eb[:, 1])) >= min_edge_len
    ea = ea[valid_e]
    eb = eb[valid_e]
    edges_valid = edges[valid_e]
    if len(ea) == 0:
        if return_vis_edges:
            return [], [], edges_valid, np.zeros(0, dtype=bool)
        return [], []
    mids = 0.5 * (ea + eb)
    gx_e = np.clip(((mids[:, 0] - xmin) / dx * grid_res).astype(np.int32), 0, grid_res - 1)
    gy_e = np.clip(((mids[:, 1] - ymin) / dy * grid_res).astype(np.int32), 0, grid_res - 1)
    cell_ids = gy_e * grid_res + gx_e

    single_cell = (tx_min == tx_max) & (ty_min == ty_max)
    single_idx = np.nonzero(single_cell)[0]
    single_cells = ty_min[single_idx] * grid_res + tx_min[single_idx]

    grid: List[List[int]] = [[] for _ in range(grid_res * grid_res)]
    if len(single_idx) > 0:
        s_ord = np.argsort(single_cells, kind="mergesort")
        sc_sorted = single_cells[s_ord]
        si_sorted = single_idx[s_ord]
        breaks = np.nonzero(np.diff(sc_sorted))[0] + 1
        starts = np.concatenate(([0], breaks))
        ends = np.concatenate((breaks, [len(sc_sorted)]))
        for s_i, e_i in zip(starts, ends):
            grid[int(sc_sorted[s_i])] = si_sorted[s_i:e_i].tolist()

    multi_idx = np.nonzero(~single_cell)[0]
    for k, ti in enumerate(multi_idx):
        if (k & 2047) == 0:
            if cancel_check and cancel_check():
                raise ProjectionCancelled()
            time.sleep(0)
        ti_int = int(ti)
        for gy in range(int(ty_min[ti]), int(ty_max[ti]) + 1):
            row = gy * grid_res
            for gx in range(int(tx_min[ti]), int(tx_max[ti]) + 1):
                grid[row + gx].append(ti_int)

    # Vectorized per-cell batched occlusion test (10x-25x faster than per-edge Python loop)
    occluded_mask = np.zeros(len(ea), dtype=bool)
    e_ord = np.argsort(cell_ids, kind="mergesort")
    ec_sorted = cell_ids[e_ord]
    ebreaks = np.nonzero(np.diff(ec_sorted))[0] + 1
    estarts = np.concatenate(([0], ebreaks))
    eends = np.concatenate((ebreaks, [len(ec_sorted)]))

    for c_idx_loop, (es, ee) in enumerate(zip(estarts, eends)):
        if (c_idx_loop & 127) == 0:
            if cancel_check and cancel_check():
                raise ProjectionCancelled()
            time.sleep(0)
        cid = int(ec_sorted[es])
        t_list = grid[cid]
        if not t_list:
            continue
        tris = np.asarray(t_list, dtype=np.int32)
        a0 = t0[tris]
        a1 = t1[tris]
        a2 = t2[tris]
        inv_a = 1.0 / area2[tris]

        e_indices = e_ord[es:ee]
        chunk_sz = max(16, min(256, 32768 // max(len(tris), 1)))
        for b0 in range(0, len(e_indices), chunk_sz):
            b_idx = e_indices[b0 : b0 + chunk_sz]
            px = mids[b_idx, 0:1]
            py = mids[b_idx, 1:2]
            pz = mids[b_idx, 2:3]

            w0 = ((a1[:, 0] - px) * (a2[:, 1] - py) - (a1[:, 1] - py) * (a2[:, 0] - px)) * inv_a
            w1 = ((a2[:, 0] - px) * (a0[:, 1] - py) - (a2[:, 1] - py) * (a0[:, 0] - px)) * inv_a
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
            if np.any(inside):
                z_tri = np.where(inside, w0 * a0[:, 2] + w1 * a1[:, 2] + w2 * a2[:, 2], -1e30)
                occluded_mask[b_idx] = np.max(z_tri, axis=1) > (pz[:, 0] + z_eps)

    segs_all = np.stack([ea[:, :2], eb[:, :2]], axis=1)
    vis_lines = list(segs_all[~occluded_mask])
    hid_lines = list(segs_all[occluded_mask])
    if return_vis_edges:
        return vis_lines, hid_lines, edges_valid, ~occluded_mask
    return vis_lines, hid_lines


def _project_mesh_arrays_view(
    verts: np.ndarray,
    faces: np.ndarray,
    view_name: str,
    crease_angle_deg: float = 25.0,
    include_hidden: bool = True,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> ProjectedView:
    view_dir, right_ax, up_ax = VIEW_BASIS[view_name]
    if view_name == "cavalier":
        v_local = np.empty_like(verts)
        v_local[:, 0] = verts[:, 0] + CAVALIER_K * verts[:, 1]
        v_local[:, 1] = verts[:, 2] + CAVALIER_K * verts[:, 1]
        v_local[:, 2] = -verts[:, 1]
    else:
        basis = np.vstack([right_ax, up_ax, view_dir])
        v_local = _mat3_mul_pts(verts, basis)

    if cancel_check and cancel_check():
        raise ProjectionCancelled()

    edges = _extract_mesh_candidate_edges(
        verts, faces, view_dir, crease_angle_deg=crease_angle_deg, cancel_check=cancel_check
    )

    if cancel_check and cancel_check():
        raise ProjectionCancelled()

    vis_lines, hid_lines, edges_valid, edge_vis_mask = _classify_mesh_edges_visibility(
        v_local, faces, edges, cancel_check=cancel_check, return_vis_edges=True
    )
    if not include_hidden:
        hid_lines = []
    det_circles = _detect_mesh_circles_from_edges(
        v_local, edges_valid, edge_vis_mask, view_name, include_hidden=include_hidden, cancel_check=cancel_check
    )

    return ProjectedView(
        name=view_name,
        label=VIEW_LABELS_ES.get(view_name, view_name.upper()),
        visible_lines=vis_lines,
        hidden_lines=hid_lines,
        xmin=float(v_local[:, 0].min()),
        xmax=float(v_local[:, 0].max()),
        ymin=float(v_local[:, 1].min()),
        ymax=float(v_local[:, 1].max()),
        detected_circles=det_circles,
    )


def _project_mesh_view(
    parts_vf: List[Tuple[np.ndarray, np.ndarray]],
    view_name: str,
    crease_angle_deg: float = 25.0,
    include_hidden: bool = True,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> ProjectedView:
    view_dir, right_ax, up_ax = VIEW_BASIS[view_name]

    v_list, f_list = [], []
    offset = 0
    for v, f in parts_vf:
        if len(v) == 0 or len(f) == 0:
            continue
        v_list.append(v)
        f_list.append(f + offset)
        offset += len(v)
    if not v_list:
        return ProjectedView(name=view_name, label=VIEW_LABELS_ES.get(view_name, view_name.upper()))

    verts = np.vstack(v_list)
    faces = np.vstack(f_list)

    if view_name == "cavalier":
        v_local = np.empty_like(verts)
        v_local[:, 0] = verts[:, 0] + CAVALIER_K * verts[:, 1]
        v_local[:, 1] = verts[:, 2] + CAVALIER_K * verts[:, 1]
        v_local[:, 2] = -verts[:, 1]
    else:
        basis = np.vstack([right_ax, up_ax, view_dir])
        v_local = _mat3_mul_pts(verts, basis)

    if cancel_check and cancel_check():
        raise ProjectionCancelled()

    edges = _extract_mesh_candidate_edges(
        verts, faces, view_dir, crease_angle_deg=crease_angle_deg, cancel_check=cancel_check
    )

    if cancel_check and cancel_check():
        raise ProjectionCancelled()

    vis_lines, hid_lines, edges_valid, edge_vis_mask = _classify_mesh_edges_visibility(
        v_local, faces, edges, cancel_check=cancel_check, return_vis_edges=True
    )
    if not include_hidden:
        hid_lines = []
    det_circles = _detect_mesh_circles_from_edges(
        v_local, edges_valid, edge_vis_mask, view_name, include_hidden=include_hidden, cancel_check=cancel_check
    )

    return ProjectedView(
        name=view_name,
        label=VIEW_LABELS_ES.get(view_name, view_name.upper()),
        visible_lines=vis_lines,
        hidden_lines=hid_lines,
        xmin=float(v_local[:, 0].min()),
        xmax=float(v_local[:, 0].max()),
        ymin=float(v_local[:, 1].min()),
        ymax=float(v_local[:, 1].max()),
        detected_circles=det_circles,
    )


# ---------------------------------------------------------------------------
# Public Projection API
# ---------------------------------------------------------------------------

def _build_shading_sources_for_parts(
    parts_and_shapes: List[Tuple[ModelPart, Any]],
    up_axis: str = "Z",
    unit_scale: float = 1.0,
    rot_deg: Tuple[int, int, int] = (0, 0, 0),
    offsets_3d: Optional[List[np.ndarray]] = None,
) -> List[Tuple[np.ndarray, np.ndarray, Tuple[float, float, float]]]:
    sources: List[Tuple[np.ndarray, np.ndarray, Tuple[float, float, float]]] = []
    for k, (p, tr_shape) in enumerate(parts_and_shapes):
        col = p.color_rgb if p.color_rgb is not None else _TECH_PALETTE_RGB[k % len(_TECH_PALETTE_RGB)]
        if p.kind == "cad" and tr_shape is not None:
            v, f = _tessellate_cad_part(tr_shape)
        elif p.kind == "mesh" and p.vertices is not None and p.faces is not None and len(p.vertices) > 0 and len(p.faces) > 0:
            v = _transform_vertices(p.vertices, up_axis, unit_scale, rot_deg)
            if offsets_3d is not None and k < len(offsets_3d):
                v = v + offsets_3d[k]
            f = p.faces
        else:
            continue
        if len(v) > 0 and len(f) > 0:
            sources.append((v, f, col))
    return sources


def project_model(
    model: LoadedModel,
    views: List[str],
    up_axis: str = "Z",
    unit_scale: float = 1.0,
    rot_deg: Tuple[int, int, int] = (0, 0, 0),
    crease_angle_deg: float = 25.0,
    include_hidden: bool = True,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    compute_shading: bool = False,
) -> Dict[str, ProjectedView]:
    enabled_parts = [p for p in model.parts if p.enabled]
    if not enabled_parts:
        return {}

    result: Dict[str, ProjectedView] = {}
    total = len(views)
    want_shade_views = compute_shading and any(vn in ("iso", "cavalier") for vn in views)

    if model.kind == "cad":
        shapes = [_transform_cad_shape(p.shape, up_axis, unit_scale, rot_deg) for p in enabled_parts if p.shape is not None]
        if not shapes:
            return {}
        proj_fn = _project_cad_view_ocp if CAD_BACKEND == "ocp" else _project_cad_view_freecad
        exact_bbox_ocp: Optional[Tuple[List[float], List[float]]] = None
        if CAD_BACKEND == "ocp" and any(v in ("front", "back", "left", "right", "top", "bottom") for v in views):
            try:
                _b = BRep_Builder()
                _c = TopoDS_Compound()
                _b.MakeCompound(_c)
                for _s in shapes:
                    _b.Add(_c, _s)
                exact_bbox_ocp = _cad_shape_bbox(_c, use_triangulation=False)
            except Exception:
                exact_bbox_ocp = None
        for i, vn in enumerate(views):
            if cancel_check and cancel_check():
                raise ProjectionCancelled()
            if progress_cb:
                progress_cb(i + 1, total, VIEW_LABELS_ES.get(vn, vn))
            inc_h = False if vn in ("iso", "cavalier") else include_hidden
            if CAD_BACKEND == "ocp":
                result[vn] = _project_cad_view_ocp(shapes, vn, include_hidden=inc_h, exact_bbox=exact_bbox_ocp)
            else:
                result[vn] = proj_fn(shapes, vn, include_hidden=inc_h)
        if want_shade_views:
            cad_pairs = [(p, _transform_cad_shape(p.shape, up_axis, unit_scale, rot_deg)) for p in enabled_parts if p.shape is not None]
            shade_srcs = _build_shading_sources_for_parts(cad_pairs, up_axis, unit_scale, rot_deg)
            for vn in views:
                if vn in ("iso", "cavalier") and vn in result:
                    result[vn].shaded_tris = _build_shaded_tris(shade_srcs, vn)
    else:
        v_list, f_list = [], []
        offset = 0
        for p in enabled_parts:
            if p.vertices is None or p.faces is None or len(p.vertices) == 0 or len(p.faces) == 0:
                continue
            v_tr = _transform_vertices(p.vertices, up_axis, unit_scale, rot_deg)
            v_list.append(v_tr)
            f_list.append(p.faces + offset)
            offset += len(v_tr)
        if not v_list:
            return {}
        verts = np.vstack(v_list)
        faces = np.vstack(f_list)

        if len(views) == 1:
            vn = views[0]
            if progress_cb:
                progress_cb(1, 1, VIEW_LABELS_ES.get(vn, vn))
            inc_h = False if vn in ("iso", "cavalier") else include_hidden
            result[vn] = _project_mesh_arrays_view(
                verts,
                faces,
                vn,
                crease_angle_deg=crease_angle_deg,
                include_hidden=inc_h,
                cancel_check=cancel_check,
            )
        else:
            # Project multiple views concurrently while leaving 1 logical core free for the Qt UI thread
            max_w = max(1, min(3, (os.cpu_count() or 2) - 1, len(views)))
            done_cnt = 0
            pending = list(views)
            if progress_cb:
                progress_cb(0, total, VIEW_LABELS_ES.get(views[0], views[0]))
            with ThreadPoolExecutor(max_workers=max_w) as pool:
                fut_map = {
                    pool.submit(
                        _project_mesh_arrays_view,
                        verts,
                        faces,
                        vn,
                        crease_angle_deg,
                        (False if vn in ("iso", "cavalier") else include_hidden),
                        cancel_check,
                    ): vn
                    for vn in views
                }
                for fut in as_completed(fut_map):
                    vn = fut_map[fut]
                    if cancel_check and cancel_check():
                        raise ProjectionCancelled()
                    result[vn] = fut.result()
                    done_cnt += 1
                    if vn in pending:
                        pending.remove(vn)
                    if progress_cb:
                        next_vn = pending[0] if pending else vn
                        progress_cb(done_cnt, total, VIEW_LABELS_ES.get(next_vn, next_vn))

        if want_shade_views:
            mesh_pairs = [(p, None) for p in enabled_parts]
            shade_srcs = _build_shading_sources_for_parts(mesh_pairs, up_axis, unit_scale, rot_deg)
            for vn in views:
                if vn in ("iso", "cavalier") and vn in result:
                    result[vn].shaded_tris = _build_shaded_tris(shade_srcs, vn)

    return result


_TECH_PALETTE_RGB: Tuple[Tuple[float, float, float], ...] = (
    (0.55, 0.68, 0.84),  # Steel blue
    (0.76, 0.78, 0.81),  # Brushed aluminum
    (0.84, 0.72, 0.44),  # Brass / gold
    (0.56, 0.73, 0.62),  # Sage anodize
    (0.66, 0.61, 0.78),  # Technical slate violet
    (0.82, 0.56, 0.50),  # Terracotta / copper
    (0.50, 0.72, 0.78),  # Cyan alloy
    (0.70, 0.70, 0.64),  # Warm titanium
)


def _tessellate_cad_part(shape: Any, deflection: float = 0.45) -> Tuple[np.ndarray, np.ndarray]:
    """Extract (verts, faces) triangulation from a B-Rep shape under _OCP_LOCK."""
    if CAD_BACKEND != "ocp" or shape is None or shape.IsNull():
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    face_fn = getattr(TopoDS, "Face_s", None) or getattr(TopoDS, "Face")
    tri_fn = getattr(BRep_Tool, "Triangulation_s", None) or getattr(BRep_Tool, "Triangulation")

    v_chunks: List[np.ndarray] = []
    f_chunks: List[np.ndarray] = []
    v_off = 0
    with _OCP_LOCK:
        BRepMesh_IncrementalMesh(shape, float(deflection), False, 0.5, True)
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            face = face_fn(exp.Current())
            exp.Next()
            loc = TopLoc_Location()
            tri = tri_fn(face, loc)
            if tri is None or tri.NbNodes() == 0 or tri.NbTriangles() == 0:
                continue
            trsf = loc.Transformation()
            is_ident = loc.IsIdentity()
            nb_n = tri.NbNodes()
            nodes = np.empty((nb_n, 3), dtype=np.float64)
            for ni in range(1, nb_n + 1):
                p = tri.Node(ni)
                if not is_ident:
                    p = p.Transformed(trsf)
                nodes[ni - 1, 0] = p.X()
                nodes[ni - 1, 1] = p.Y()
                nodes[ni - 1, 2] = p.Z()

            nb_t = tri.NbTriangles()
            tris = np.empty((nb_t, 3), dtype=np.int32)
            rev = (face.Orientation() == TopAbs_REVERSED)
            for ti in range(1, nb_t + 1):
                t = tri.Triangle(ti)
                i1, i2, i3 = t.Value(1) - 1, t.Value(2) - 1, t.Value(3) - 1
                if rev:
                    tris[ti - 1, 0], tris[ti - 1, 1], tris[ti - 1, 2] = i1, i3, i2
                else:
                    tris[ti - 1, 0], tris[ti - 1, 1], tris[ti - 1, 2] = i1, i2, i3

            v_chunks.append(nodes)
            f_chunks.append(tris + v_off)
            v_off += nb_n

    if not v_chunks:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.vstack(v_chunks), np.vstack(f_chunks)


def _build_shaded_tris(
    parts_vfc: List[Tuple[np.ndarray, np.ndarray, Tuple[float, float, float]]],
    view_name: str,
    max_tris: int = 18000,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Build painter-sorted 2D shaded triangles ((K,3,2), (K,3) uint8) in pure NumPy."""
    if not parts_vfc:
        return None
    view_dir, right_ax, up_ax = VIEW_BASIS.get(view_name, VIEW_BASIS["iso"])
    light_dir = np.array([0.45, -0.55, 0.70], dtype=np.float64)
    light_dir /= float(np.linalg.norm(light_dir))
    basis3 = np.vstack([right_ax, up_ax, view_dir]) if view_name != "cavalier" else None

    pts2_list: List[np.ndarray] = []
    zmean_list: List[np.ndarray] = []
    cols_list: List[np.ndarray] = []
    areas_list: List[np.ndarray] = []

    for v, f, rgb in parts_vfc:
        if len(v) == 0 or len(f) == 0:
            continue
        if view_name == "cavalier":
            v_loc = np.empty_like(v)
            v_loc[:, 0] = v[:, 0] + CAVALIER_K * v[:, 1]
            v_loc[:, 1] = v[:, 2] + CAVALIER_K * v[:, 1]
            v_loc[:, 2] = -v[:, 1]
        else:
            v_loc = _mat3_mul_pts(v, basis3)

        p0 = v[f[:, 0]]
        p1 = v[f[:, 1]]
        p2 = v[f[:, 2]]
        cross = np.cross(p1 - p0, p2 - p0)
        norm_len = np.linalg.norm(cross, axis=1)
        valid = norm_len > 1e-8
        if not np.any(valid):
            continue

        f_v = f[valid]
        cross_v = cross[valid]
        nlen_v = norm_len[valid]
        normals = cross_v / nlen_v[:, None]
        # abs(dot) ensures open-shell CAD surfaces shade cleanly without black flipped facets
        ndotl = np.abs(normals[:, 0] * light_dir[0] + normals[:, 1] * light_dir[1] + normals[:, 2] * light_dir[2])
        shade = 0.42 + 0.58 * ndotl

        base_rgb = np.array(rgb, dtype=np.float64) * 255.0
        tri_cols = np.clip(shade[:, None] * base_rgb[None, :], 0.0, 255.0).astype(np.uint8)

        tri_2d = v_loc[f_v][:, :, :2]
        z_m = v_loc[f_v][:, :, 2].mean(axis=1)

        pts2_list.append(tri_2d)
        zmean_list.append(z_m)
        cols_list.append(tri_cols)
        areas_list.append(nlen_v)

    if not pts2_list:
        return None
    all_pts2 = np.vstack(pts2_list)
    all_z = np.concatenate(zmean_list)
    all_cols = np.vstack(cols_list)
    all_areas = np.concatenate(areas_list)

    if len(all_z) > max_tris:
        keep_idx = np.argpartition(all_areas, -max_tris)[-max_tris:]
        all_pts2 = all_pts2[keep_idx]
        all_z = all_z[keep_idx]
        all_cols = all_cols[keep_idx]

    order = np.argsort(all_z, kind="mergesort")
    return all_pts2[order], all_cols[order]


# ---------------------------------------------------------------------------
# 3D Assembly Explosion Engine (STEP / 3MF / Multi-Part)
# ---------------------------------------------------------------------------

def _translate_cad_shape(shape: Any, dx: float, dy: float, dz: float) -> Any:
    if abs(dx) + abs(dy) + abs(dz) < 1e-7:
        return shape
    if CAD_BACKEND == "ocp":
        with _OCP_LOCK:
            trsf = gp_Trsf()
            trsf.SetTranslation(gp_Vec(float(dx), float(dy), float(dz)))
            return BRepBuilderAPI_Transform(shape, trsf, True).Shape()
    m = Matrix()
    m.move(Vector(float(dx), float(dy), float(dz)))
    return shape.transformed(m)


def _project_pts_2d(pts3: np.ndarray, view_name: str) -> np.ndarray:
    """Project (N, 3) 3D points into 2D view coordinates matching VIEW_BASIS / Cavalier."""
    if view_name == "cavalier":
        out = np.empty((len(pts3), 2), dtype=np.float64)
        out[:, 0] = pts3[:, 0] + CAVALIER_K * pts3[:, 1]
        out[:, 1] = pts3[:, 2] + CAVALIER_K * pts3[:, 1]
        return out
    vdir, right_ax, up_ax = VIEW_BASIS.get(view_name, VIEW_BASIS["iso"])
    basis3 = np.vstack([right_ax, up_ax, vdir])
    return _mat3_mul_pts(pts3, basis3)[:, :2]


def _part_transformed_bbox(
    part: ModelPart,
    up_axis: str,
    unit_scale: float,
    rot_deg: Tuple[int, int, int],
) -> Tuple[np.ndarray, np.ndarray]:
    if part.kind == "cad" and part.shape is not None:
        s = _transform_cad_shape(part.shape, up_axis, unit_scale, rot_deg)
        lo, hi = _cad_shape_bbox(s)
        return np.array(lo, dtype=np.float64), np.array(hi, dtype=np.float64)
    if part.kind == "mesh" and part.vertices is not None and len(part.vertices) > 0:
        v = _transform_vertices(part.vertices, up_axis, unit_scale, rot_deg)
        return v.min(axis=0), v.max(axis=0)
    return np.zeros(3, dtype=np.float64), np.zeros(3, dtype=np.float64)


def compute_explosion_offsets(
    model: LoadedModel,
    explode_factor: float = 1.0,
    explode_mode: str = "auto",
    up_axis: str = "Z",
    unit_scale: float = 1.0,
    rot_deg: Tuple[int, int, int] = (0, 0, 0),
    part_order: Optional[List[int]] = None,
) -> Tuple[List[np.ndarray], List[Tuple[np.ndarray, np.ndarray]]]:
    """
    Compute 3D displacement vectors per enabled part and origin-to-exploded trail segments.
    When `part_order` (list of original `model.parts` indices) is provided, parts stack
    strictly in that user-defined order from `part_order[0]` (anchor) outward along the
    chosen axis with uniform non-overlapping 3D AABB clearance.
    """
    enabled_pairs = [(idx, p) for idx, p in enumerate(model.parts) if p.enabled]
    enabled_parts = [p for _, p in enabled_pairs]
    n = len(enabled_parts)
    zero_offsets = [np.zeros(3, dtype=np.float64) for _ in range(n)]
    if n < 2 or explode_factor <= 1e-6:
        return zero_offsets, []

    los: List[np.ndarray] = []
    his: List[np.ndarray] = []
    centers: List[np.ndarray] = []
    sizes: List[np.ndarray] = []
    vols: List[float] = []
    for p in enabled_parts:
        lo, hi = _part_transformed_bbox(p, up_axis, unit_scale, rot_deg)
        los.append(lo)
        his.append(hi)
        centers.append(0.5 * (lo + hi))
        sz = np.maximum(hi - lo, 1e-3)
        sizes.append(sz)
        vols.append(float(sz[0] * sz[1] * sz[2]))

    C = np.vstack(centers)
    glo = np.min(np.vstack(los), axis=0)
    ghi = np.max(np.vstack(his), axis=0)
    diag = max(float(np.linalg.norm(ghi - glo)), 1.0)
    gcenter = 0.5 * (glo + ghi)

    # Anchor core part: largest volume (tie-break closest to global centroid)
    max_vol = max(vols)
    anchor_idx = min(
        range(n),
        key=lambda i: (
            0 if vols[i] >= max_vol * 0.99 else 1,
            -vols[i],
            float(np.linalg.norm(C[i] - gcenter)),
            i,
        ),
    )
    anchor_c = C[anchor_idx]

    mode = (explode_mode or "auto").strip().lower()
    offsets = [np.zeros(3, dtype=np.float64) for _ in range(n)]

    # Custom user-specified explosion order (SolidWorks/Fusion-style explicit sequence)
    if part_order:
        orig_to_en = {orig_i: en_i for en_i, (orig_i, _) in enumerate(enabled_pairs)}
        seq: List[int] = []
        for oi in part_order:
            if oi in orig_to_en and orig_to_en[oi] not in seq:
                seq.append(orig_to_en[oi])
        for en_i in range(n):
            if en_i not in seq:
                seq.append(en_i)
        if mode in ("axis_x", "axis_y", "axis_z"):
            u = {"axis_x": np.array([1.0, 0.0, 0.0]), "axis_y": np.array([0.0, 1.0, 0.0]), "axis_z": np.array([0.0, 0.0, 1.0])}[mode]
        else:
            try:
                _u, _sv, vh = np.linalg.svd(C - np.mean(C, axis=0), full_matrices=False)
                u = np.array(vh[0], dtype=np.float64)
            except Exception:
                u = np.array([0.0, 0.0, 1.0], dtype=np.float64)
            d_end = C[seq[-1]] - C[seq[0]]
            if float(np.dot(d_end, u)) < -1e-4:
                u = -u
            elif abs(float(np.dot(d_end, u))) <= 1e-4:
                dom = int(np.argmax(np.abs(u)))
                if u[dom] < 0:
                    u = -u
        ef = float(explode_factor)
        for k_pos in range(1, len(seq)):
            a = seq[k_pos - 1]
            b = seq[k_pos]
            ca = C[a] + offsets[a]
            cb = C[b]
            h_a = 0.5 * float(np.dot(sizes[a], np.abs(u)))
            h_b = 0.5 * float(np.dot(sizes[b], np.abs(u)))
            lat_ab = min(float(np.max(sizes[a])), float(np.max(sizes[b])))
            pair_pad = max(3.5, 0.14 * diag, 0.22 * lat_ab) * ef
            target_b_proj = float(np.dot(ca, u)) + h_a + h_b + pair_pad
            cur_b_proj = float(np.dot(cb, u))
            offsets[b] = u * (target_b_proj - cur_b_proj)
        trails_ord: List[Tuple[np.ndarray, np.ndarray]] = []
        for i in range(n):
            if float(np.linalg.norm(offsets[i])) > 1e-3:
                trails_ord.append((C[i].copy(), C[i] + offsets[i]))
        return offsets, trails_ord

    if mode in ("axis_x", "axis_y", "axis_z"):
        ax_map = {
            "axis_x": np.array([1.0, 0.0, 0.0]),
            "axis_y": np.array([0.0, 1.0, 0.0]),
            "axis_z": np.array([0.0, 0.0, 1.0]),
        }
        u = ax_map[mode]
        coords = np.array([float(np.dot(C[i] - anchor_c, u)) for i in range(n)], dtype=np.float64)
        # Cluster co-planar parts that share an axial station within 2% of diag
        order = sorted(range(n), key=lambda i: coords[i])
        stations: List[List[int]] = []
        for idx_i in order:
            if not stations or abs(coords[idx_i] - coords[stations[-1][0]]) > 0.02 * diag:
                stations.append([idx_i])
            else:
                stations[-1].append(idx_i)
        anchor_st = next(si for si, grp in enumerate(stations) if anchor_idx in grp)
        step_gap = 0.24 * diag * float(explode_factor)
        for si, grp in enumerate(stations):
            delta_st = si - anchor_st
            for idx_i in grp:
                if idx_i == anchor_idx:
                    continue
                d_val = coords[idx_i]
                base_push = d_val * 0.85 * float(explode_factor)
                if delta_st == 0:
                    # Coplanar with anchor on this axis: push radially or +step
                    rad = (C[idx_i] - anchor_c) - d_val * u
                    rn = float(np.linalg.norm(rad))
                    if rn > 1e-4:
                        offsets[idx_i] = (rad / rn) * step_gap
                    else:
                        offsets[idx_i] = u * step_gap
                else:
                    sgn = 1.0 if delta_st > 0 else -1.0
                    min_push = delta_st * step_gap
                    final_push = base_push + sgn * 0.16 * diag * float(explode_factor)
                    if abs(final_push) < abs(min_push):
                        final_push = min_push
                    offsets[idx_i] = u * final_push

    elif mode == "radial":
        for i in range(n):
            if i == anchor_idx:
                continue
            d = C[i] - anchor_c
            dn = float(np.linalg.norm(d))
            if dn < 1e-4:
                ang = 2.0 * math.pi * i / max(1, n)
                u = np.array([math.cos(ang), math.sin(ang), 0.35])
                u /= float(np.linalg.norm(u))
            else:
                u = d / dn
            mag = (dn * 0.90 + 0.25 * diag) * float(explode_factor)
            offsets[i] = u * mag

    else:
        # "auto": smart 2-part / SVD dominant-axis / 3D cluster explosion
        if n == 2:
            other = 1 - anchor_idx
            d = C[other] - anchor_c
            dn = float(np.linalg.norm(d))
            u = (d / dn) if dn > 1e-4 else np.array([0.0, 0.0, 1.0])
            part_span = float(np.linalg.norm(sizes[other]))
            mag = max(0.35 * diag, 0.70 * part_span) * float(explode_factor)
            offsets[other] = u * mag
        else:
            C_cent = C - np.mean(C, axis=0)
            try:
                _u, svals, vh = np.linalg.svd(C_cent, full_matrices=False)
                s0 = float(svals[0]) if len(svals) > 0 else 0.0
                s1 = float(svals[1]) if len(svals) > 1 else 0.0
                u_main = np.array(vh[0], dtype=np.float64)
            except Exception:
                s0, s1 = 1.0, 1.0
                u_main = np.array([0.0, 0.0, 1.0])

            # Prefer positive major component so explosion direction stays deterministic
            dom_i = int(np.argmax(np.abs(u_main)))
            if u_main[dom_i] < 0:
                u_main = -u_main

            if s0 > 1.65 * (s1 + 1e-6):
                # Separate parts stacked perpendicular to u_main (e.g. top cover over a long enclosure)
                perp_indices: List[int] = []
                axial_indices: List[int] = []
                for i in range(n):
                    if i == anchor_idx:
                        continue
                    ov_len = max(
                        0.0,
                        min(his[i][dom_i], his[anchor_idx][dom_i]) - max(los[i][dom_i], los[anchor_idx][dom_i]),
                    )
                    ov_main = ov_len / max(min(sizes[i][dom_i], sizes[anchor_idx][dom_i]), 1e-4)
                    ax_span = 0.5 * (sizes[i][dom_i] + sizes[anchor_idx][dom_i]) + 1e-6
                    norm_ax = abs(C[i][dom_i] - anchor_c[dom_i]) / ax_span
                    perp_axes_i = [ax for ax in range(3) if ax != dom_i]
                    best_perp_sep = max(
                        abs(C[i][ax] - anchor_c[ax]) / (0.5 * (sizes[i][ax] + sizes[anchor_idx][ax]) + 1e-6)
                        for ax in perp_axes_i
                    )
                    if ov_main > 0.50 and norm_ax < 0.35 and best_perp_sep > 0.30:
                        perp_indices.append(i)
                    else:
                        axial_indices.append(i)

                # Predominantly axial assembly (preserves bolt-hole alignment per station!)
                ax_coords = np.array([float(np.dot(C[i] - anchor_c, u_main)) for i in range(n)], dtype=np.float64)
                ax_pool = [anchor_idx] + axial_indices
                order = sorted(ax_pool, key=lambda i: ax_coords[i])
                stations = []
                for idx_i in order:
                    if not stations or abs(ax_coords[idx_i] - ax_coords[stations[-1][0]]) > 0.025 * diag:
                        stations.append([idx_i])
                    else:
                        stations[-1].append(idx_i)
                anchor_st = next(si for si, grp in enumerate(stations) if anchor_idx in grp)
                step_gap = 0.22 * diag * float(explode_factor)

                def _push_perp_part(idx_p: int) -> Tuple[np.ndarray, float]:
                    d_p = C[idx_p] - anchor_c
                    d_rad_p = d_p - ax_coords[idx_p] * u_main
                    perp_axes = [ax for ax in range(3) if ax != dom_i]
                    norm_sep: Dict[int, float] = {}
                    for ax in perp_axes:
                        denom = 0.5 * (sizes[idx_p][ax] + sizes[anchor_idx][ax]) + 1e-6
                        norm_sep[ax] = abs(C[idx_p][ax] - anchor_c[ax]) / denom
                    best_ax = max(perp_axes, key=lambda ax: norm_sep[ax])
                    other_ax = perp_axes[1] if perp_axes[0] == best_ax else perp_axes[0]
                    if norm_sep[best_ax] > 0.15 and norm_sep[best_ax] >= 1.5 * norm_sep[other_ax]:
                        sgn_p = 1.0 if (C[idx_p][best_ax] - anchor_c[best_ax]) >= -1e-4 else -1.0
                        u_p = np.zeros(3, dtype=np.float64)
                        u_p[best_ax] = sgn_p
                    else:
                        rn_p = float(np.linalg.norm(d_rad_p))
                        u_p = (d_rad_p / rn_p) if rn_p > 1e-4 else np.array([0.0, 0.0, 1.0])
                    rn_p = float(np.linalg.norm(d_rad_p))
                    p_span = float(np.linalg.norm(sizes[idx_p]))
                    mag_p = max(rn_p * 0.85 + 0.25 * diag, 0.55 * p_span) * float(explode_factor)
                    return u_p, mag_p

                # Explode perpendicular covers cleanly along their natural axis, staggering same-direction layers
                perp_groups: Dict[Tuple[int, int, int], List[Tuple[int, np.ndarray, float]]] = {}
                for idx_p in perp_indices:
                    u_p, mag_p = _push_perp_part(idx_p)
                    key_dir = (int(round(u_p[0] * 10)), int(round(u_p[1] * 10)), int(round(u_p[2] * 10)))
                    perp_groups.setdefault(key_dir, []).append((idx_p, u_p, mag_p))
                for grp_p in perp_groups.values():
                    grp_p.sort(key=lambda item: float(np.dot(C[item[0]] - anchor_c, item[1])))
                    for layer_i, (idx_p, u_p, mag_p) in enumerate(grp_p):
                        offsets[idx_p] = u_p * (mag_p + layer_i * 0.16 * diag * float(explode_factor))

                for si, grp in enumerate(stations):
                    delta_st = si - anchor_st
                    for k_in_grp, idx_i in enumerate(grp):
                        if idx_i == anchor_idx:
                            continue
                        d = C[idx_i] - anchor_c
                        ax_c = ax_coords[idx_i]
                        d_rad = d - ax_c * u_main
                        if delta_st == 0:
                            u_p, mag_p = _push_perp_part(idx_i)
                            if float(np.linalg.norm(d_rad)) <= 0.03 * diag:
                                offsets[idx_i] = u_main * ((k_in_grp + 1) * step_gap)
                            else:
                                offsets[idx_i] = u_p * mag_p
                        else:
                            sgn = 1.0 if delta_st > 0 else -1.0
                            ax_push = ax_c * 0.95 * float(explode_factor) + sgn * 0.16 * diag * float(explode_factor)
                            min_ax = delta_st * step_gap
                            if abs(ax_push) < abs(min_ax):
                                ax_push = min_ax
                            # If multiple different parts are concentric at exact same axis point, stagger slightly
                            if len(grp) > 1:
                                min_rn = min(float(np.linalg.norm(C[m] - C[n2])) for m in grp for n2 in grp if m != n2)
                                if min_rn < 0.03 * diag:
                                    ax_push += sgn * k_in_grp * 0.12 * diag * float(explode_factor)
                            offsets[idx_i] = u_main * ax_push + d_rad * (0.12 * float(explode_factor))
            else:
                # 3D clustered assembly -> radial explosion
                for i in range(n):
                    if i == anchor_idx:
                        continue
                    d = C[i] - anchor_c
                    dn = float(np.linalg.norm(d))
                    if dn < 1e-4:
                        ang = 2.0 * math.pi * i / max(1, n)
                        u = np.array([math.cos(ang), math.sin(ang), 0.35])
                        u /= float(np.linalg.norm(u))
                    else:
                        u = d / dn
                    part_span = float(np.linalg.norm(sizes[i]))
                    mag = max(dn * 0.85 + 0.20 * diag, 0.55 * part_span) * float(explode_factor)
                    offsets[i] = u * mag

    # Ensure uniform minimum 3D/isometric clearance from anchor and between ALL pairs of parts
    if float(explode_factor) > 0.05:
        ef = float(explode_factor)
        for i in range(n):
            if i == anchor_idx:
                continue
            off_n = float(np.linalg.norm(offsets[i]))
            if off_n <= 1e-4:
                continue
            u_i = offsets[i] / off_n
            h_i = 0.5 * float(np.dot(sizes[i], np.abs(u_i)))
            h_a = 0.5 * float(np.dot(sizes[anchor_idx], np.abs(u_i)))
            cur_proj = float(np.dot(C[i] - anchor_c, u_i))
            lat_ia = min(float(np.max(sizes[i])), float(np.max(sizes[anchor_idx])))
            min_clear_gap = max(3.5, 0.14 * diag, 0.22 * lat_ia) * ef
            need_push = max(0.0, (h_i + h_a + min_clear_gap) - cur_proj)
            if off_n < need_push:
                offsets[i] = u_i * need_push

        # Pairwise 3D AABB anti-collision pass with the SAME uniform clearance rhythm
        # (fixes coaxial/concentric rings and nested blade-in-sheath assemblies).
        for _pass in range(10):
            moved = False
            order_dist = sorted(
                range(n),
                key=lambda k: (
                    0 if k == anchor_idx else 1,
                    float(np.linalg.norm((C[k] + offsets[k]) - anchor_c)),
                    k,
                ),
            )
            for pos_a in range(n):
                a = order_dist[pos_a]
                la = los[a] + offsets[a]
                ha = his[a] + offsets[a]
                ca = C[a] + offsets[a]
                for pos_b in range(pos_a + 1, n):
                    b = order_dist[pos_b]
                    lb = los[b] + offsets[b]
                    hb = his[b] + offsets[b]
                    lat_ab = min(float(np.max(sizes[a])), float(np.max(sizes[b])))
                    pair_pad = max(3.5, 0.14 * diag, 0.22 * lat_ab) * ef
                    ov = np.minimum(ha, hb) - np.maximum(la, lb) + pair_pad
                    if np.all(ov > 0.0):
                        # Push part b outward along its own explosion direction to preserve straight trails
                        off_b_n = float(np.linalg.norm(offsets[b]))
                        if off_b_n > 1e-4:
                            u_push = offsets[b] / off_b_n
                        else:
                            d_ab = (C[b] + offsets[b]) - ca
                            dn_ab = float(np.linalg.norm(d_ab))
                            if dn_ab > 1e-4:
                                u_push = d_ab / dn_ab
                            else:
                                u_push = np.array([0.0, 0.0, 1.0], dtype=np.float64)
                        cb = C[b] + offsets[b]
                        h_a_u = 0.5 * float(np.dot(sizes[a], np.abs(u_push)))
                        h_b_u = 0.5 * float(np.dot(sizes[b], np.abs(u_push)))
                        cur_sep = float(np.dot(cb - ca, u_push))
                        need_extra = (h_a_u + h_b_u + pair_pad) - cur_sep
                        if need_extra > 1e-3:
                            offsets[b] = offsets[b] + u_push * need_extra
                            moved = True
            if not moved:
                break

    trails: List[Tuple[np.ndarray, np.ndarray]] = []
    for i in range(n):
        if float(np.linalg.norm(offsets[i])) > 1e-3:
            trails.append((C[i].copy(), C[i] + offsets[i]))
    return offsets, trails


def project_exploded_view(
    model: LoadedModel,
    explode_factor: float = 1.0,
    explode_mode: str = "auto",
    view_name: str = "iso",
    up_axis: str = "Z",
    unit_scale: float = 1.0,
    rot_deg: Tuple[int, int, int] = (0, 0, 0),
    crease_angle_deg: float = 25.0,
    include_hidden: bool = False,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    compute_shading: bool = False,
    part_order: Optional[List[int]] = None,
) -> Optional[ProjectedView]:
    """Project an exploded assembly view with dashed explosion trails and per-part 2D anchors."""
    enabled_pairs = [(idx, p) for idx, p in enumerate(model.parts) if p.enabled]
    if not enabled_pairs:
        return None
    if view_name not in VIEW_BASIS:
        view_name = "iso"

    model.build_bom(only_enabled=True)
    if cancel_check and cancel_check():
        raise ProjectionCancelled()

    offsets_3d, trail_segments_3d = compute_explosion_offsets(
        model,
        explode_factor=explode_factor,
        explode_mode=explode_mode,
        up_axis=up_axis,
        unit_scale=unit_scale,
        rot_deg=rot_deg,
        part_order=part_order,
    )

    if progress_cb:
        progress_cb(1, 2, "Calculando explosión 3D...")

    # Translate each enabled part and compute per-part 2D bboxes & outward balloon anchor points
    translated_shapes: List[Any] = []
    part_verts: List[np.ndarray] = []
    part_faces: List[np.ndarray] = []
    part_bboxes_2d: List[Tuple[int, int, str, Tuple[float, float, float, float], Tuple[float, float]]] = []

    v_offset = 0
    for k, (orig_idx, p) in enumerate(enabled_pairs):
        if cancel_check and cancel_check():
            raise ProjectionCancelled()
        dx, dy, dz = float(offsets_3d[k][0]), float(offsets_3d[k][1]), float(offsets_3d[k][2])
        def_nm = (p.definition_name or p.name or f"Pieza {orig_idx + 1}").strip()

        if model.kind == "cad" and p.shape is not None:
            s_tr = _transform_cad_shape(p.shape, up_axis, unit_scale, rot_deg)
            s_exp = _translate_cad_shape(s_tr, dx, dy, dz)
            translated_shapes.append(s_exp)
            lo, hi = _cad_shape_bbox(s_exp)
            corners = np.array(
                [
                    [lo[0], lo[1], lo[2]],
                    [hi[0], lo[1], lo[2]],
                    [lo[0], hi[1], lo[2]],
                    [hi[0], hi[1], lo[2]],
                    [lo[0], lo[1], hi[2]],
                    [hi[0], lo[1], hi[2]],
                    [lo[0], hi[1], hi[2]],
                    [hi[0], hi[1], hi[2]],
                ],
                dtype=np.float64,
            )
            c2 = _project_pts_2d(corners, view_name)
        elif p.kind == "mesh" and p.vertices is not None and p.faces is not None and len(p.vertices) > 0 and len(p.faces) > 0:
            v_tr = _transform_vertices(p.vertices, up_axis, unit_scale, rot_deg) + offsets_3d[k]
            part_verts.append(v_tr)
            part_faces.append(p.faces + v_offset)
            v_offset += len(v_tr)
            c2 = _project_pts_2d(v_tr, view_name)
        else:
            continue

        px0, px1 = float(c2[:, 0].min()), float(c2[:, 0].max())
        py0, py1 = float(c2[:, 1].min()), float(c2[:, 1].max())
        cx_p, cy_p = 0.5 * (px0 + px1), 0.5 * (py0 + py1)
        part_bboxes_2d.append((p.item_no, orig_idx, def_nm, (px0, px1, py0, py1), (cx_p, cy_p)))

    if progress_cb:
        progress_cb(2, 2, "Proyectando vista explotada...")

    if model.kind == "cad":
        if not translated_shapes:
            return None
        proj_fn = _project_cad_view_ocp if CAD_BACKEND == "ocp" else _project_cad_view_freecad
        pv = proj_fn(translated_shapes, view_name, include_hidden=include_hidden)
    else:
        if not part_verts:
            return None
        pv = _project_mesh_arrays_view(
            np.vstack(part_verts),
            np.vstack(part_faces),
            view_name,
            crease_angle_deg=crease_angle_deg,
            include_hidden=include_hidden,
            cancel_check=cancel_check,
        )

    # Project explosion trails & compute outward anchors
    trail_2d: List[np.ndarray] = []
    for p0, p1 in trail_segments_3d:
        seg2 = _project_pts_2d(np.vstack([p0, p1]), view_name)
        if float(np.hypot(seg2[1, 0] - seg2[0, 0], seg2[1, 1] - seg2[0, 1])) > 1e-3:
            trail_2d.append(seg2)

    anchors: List[PartAnchor2D] = []
    if part_bboxes_2d:
        g_cx = sum(it[4][0] for it in part_bboxes_2d) / len(part_bboxes_2d)
        g_cy = sum(it[4][1] for it in part_bboxes_2d) / len(part_bboxes_2d)
        for item_no, orig_idx, def_nm, (px0, px1, py0, py1), (cx_p, cy_p) in part_bboxes_2d:
            dx_c = cx_p - g_cx
            dy_c = cy_p - g_cy
            dn = math.hypot(dx_c, dy_c)
            ux, uy = (dx_c / dn, dy_c / dn) if dn > 1e-4 else (0.7071, 0.7071)
            # Anchor inset slightly from outer bbox rim toward part center
            hx = max(1e-3, 0.5 * (px1 - px0)) * 0.55
            hy = max(1e-3, 0.5 * (py1 - py0)) * 0.55
            ax = cx_p + ux * hx
            ay = cy_p + uy * hy
            anchors.append(
                PartAnchor2D(
                    item_no=item_no,
                    part_index=orig_idx,
                    definition_name=def_nm,
                    anchor_xy=(float(ax), float(ay)),
                    bbox_2d=(px0, px1, py0, py1),
                )
            )

    pct_lbl = int(round(max(0.0, float(explode_factor)) * 100.0))
    pv.name = "exploded"
    pv.label = f"VISTA EXPLOTADA ({pct_lbl}%)"
    pv.trail_lines = trail_2d
    pv.part_anchors = anchors

    if compute_shading and view_name in ("iso", "cavalier"):
        if model.kind == "cad":
            cad_pairs = [(p, translated_shapes[k]) for k, (_oi, p) in enumerate(enabled_pairs) if k < len(translated_shapes)]
            shade_srcs = _build_shading_sources_for_parts(cad_pairs, up_axis, unit_scale, rot_deg)
        else:
            mesh_pairs = [(p, None) for (_oi, p) in enabled_pairs]
            shade_srcs = _build_shading_sources_for_parts(mesh_pairs, up_axis, unit_scale, rot_deg, offsets_3d=offsets_3d)
        pv.shaded_tris = _build_shaded_tris(shade_srcs, view_name)

    # Expand bounds to include trails if any
    if trail_2d:
        t_pts = np.vstack(trail_2d)
        if pv.visible_lines:
            pv.xmin = min(pv.xmin, float(t_pts[:, 0].min()))
            pv.xmax = max(pv.xmax, float(t_pts[:, 0].max()))
            pv.ymin = min(pv.ymin, float(t_pts[:, 1].min()))
            pv.ymax = max(pv.ymax, float(t_pts[:, 1].max()))
        else:
            pv.xmin, pv.xmax = float(t_pts[:, 0].min()), float(t_pts[:, 0].max())
            pv.ymin, pv.ymax = float(t_pts[:, 1].min()), float(t_pts[:, 1].max())
    return pv


# ---------------------------------------------------------------------------
# Cross-Section / Cut Plane Engine (OCP CAD + FreeCAD + Mesh)
# ---------------------------------------------------------------------------

def _slice_mesh_plane(
    verts: np.ndarray,
    faces: np.ndarray,
    normal: np.ndarray,
    right_ax: np.ndarray,
    up_ax: np.ndarray,
    plane_val: float,
) -> List[np.ndarray]:
    if len(faces) == 0:
        return []
    d = (verts[:, 0] * normal[0] + verts[:, 1] * normal[1] + verts[:, 2] * normal[2]) - plane_val
    d0, d1, d2 = d[faces[:, 0]], d[faces[:, 1]], d[faces[:, 2]]
    dmin = np.minimum(np.minimum(d0, d1), d2)
    dmax = np.maximum(np.maximum(d0, d1), d2)
    mask = (dmin <= 0.0) & (dmax >= 0.0) & (dmax - dmin > 1e-9)
    if not np.any(mask):
        return []

    cf = faces[mask]
    cd0, cd1, cd2 = d0[mask], d1[mask], d2[mask]
    v0, v1, v2 = verts[cf[:, 0]], verts[cf[:, 1]], verts[cf[:, 2]]
    basis2d = np.vstack([right_ax, up_ax])
    segs: List[np.ndarray] = []

    for i in range(len(cf)):
        pts = []
        vals = (cd0[i], cd1[i], cd2[i])
        vs = (v0[i], v1[i], v2[i])
        for a, b in ((0, 1), (1, 2), (2, 0)):
            da, db = vals[a], vals[b]
            if (da <= 0.0 and db > 0.0) or (db <= 0.0 and da > 0.0):
                t = da / (da - db)
                pts.append(vs[a] + t * (vs[b] - vs[a]))
        if len(pts) >= 2:
            p2d = np.vstack([pts[0], pts[1]]) @ basis2d.T
            if abs(p2d[0, 0] - p2d[1, 0]) + abs(p2d[0, 1] - p2d[1, 1]) > 1e-4:
                segs.append(p2d)
    return segs


def project_section(
    model: LoadedModel,
    axis: str,
    pos_ratio: float,
    up_axis: str = "Z",
    unit_scale: float = 1.0,
    rot_deg: Tuple[int, int, int] = (0, 0, 0),
) -> Optional[ProjectedView]:
    enabled_parts = [p for p in model.parts if p.enabled]
    if not enabled_parts:
        return None

    axis = axis.upper()
    if axis not in SECTION_BASIS:
        axis = "Z"
    normal, right_ax, up_ax = SECTION_BASIS[axis]
    bmin, bmax = model.get_bounds(up_axis, unit_scale, rot_deg)
    ax_idx = {"X": 0, "Y": 1, "Z": 2}[axis]
    lo, hi = float(bmin[ax_idx]), float(bmax[ax_idx])
    if hi - lo < 1e-4:
        return None

    r = max(0.01, min(0.99, float(pos_ratio)))
    plane_val = lo + r * (hi - lo)
    rel_mm = plane_val - lo

    lines: List[np.ndarray] = []
    basis2d = np.vstack([right_ax, up_ax])

    if model.kind == "cad":
        shapes = [_transform_cad_shape(p.shape, up_axis, unit_scale, rot_deg) for p in enabled_parts if p.shape is not None]
        if not shapes:
            return None

        if CAD_BACKEND == "ocp":
            with _OCP_LOCK:
                builder = BRep_Builder()
                comp = TopoDS_Compound()
                builder.MakeCompound(comp)
                for s in shapes:
                    builder.Add(comp, s)
                pt_on_pln = normal * plane_val
                pln = gp_Pln(
                    gp_Pnt(float(pt_on_pln[0]), float(pt_on_pln[1]), float(pt_on_pln[2])),
                    gp_Dir(float(normal[0]), float(normal[1]), float(normal[2])),
                )
                face_pln = BRepBuilderAPI_MakeFace(pln).Face()
                sec = BRepAlgoAPI_Section(comp, face_pln)
                sec.Build()
                if sec.IsDone():
                    sec_shape = sec.Shape()
                    edge_fn = getattr(TopoDS, "Edge_s", None) or getattr(TopoDS, "Edge")
                    exp = TopExp_Explorer(sec_shape, TopAbs_EDGE)
                    while exp.More():
                        edge = edge_fn(exp.Current())
                        exp.Next()
                        try:
                            curve = BRepAdaptor_Curve(edge)
                            disc = GCPnts_QuasiUniformDeflection(curve, 0.06)
                            if disc.IsDone() and disc.NbPoints() >= 2:
                                arr3 = np.array(
                                    [[curve.Value(disc.Parameter(i)).X(), curve.Value(disc.Parameter(i)).Y(), curve.Value(disc.Parameter(i)).Z()]
                                     for i in range(1, disc.NbPoints() + 1)],
                                    dtype=np.float64,
                                )
                                lines.append(arr3 @ basis2d.T)
                        except Exception:
                            continue
        elif CAD_BACKEND == "freecad":
            compound = shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)
            wires = compound.slice(Vector(float(normal[0]), float(normal[1]), float(normal[2])), plane_val)
            for w in wires:
                for edge in w.Edges:
                    try:
                        pts = edge.discretize(Deflection=0.06)
                    except Exception:
                        continue
                    if len(pts) >= 2:
                        arr3 = np.array([[p.x, p.y, p.z] for p in pts], dtype=np.float64)
                        lines.append(arr3 @ basis2d.T)
    else:
        for p in enabled_parts:
            if p.vertices is None or p.faces is None or len(p.faces) == 0:
                continue
            v = _transform_vertices(p.vertices, up_axis, unit_scale, rot_deg)
            lines.extend(_slice_mesh_plane(v, p.faces, normal, right_ax, up_ax, plane_val))

    if not lines:
        return None

    det_sec_circles: List[Tuple[float, float, float, bool, bool, float, float]] = []
    if model.kind != "cad":
        det_sec_circles = _chain_2d_segments_to_circles(lines, include_hidden=False)

    all_pts = np.vstack(lines)
    return ProjectedView(
        name="section",
        label=f"CORTE A-A ({axis} = {rel_mm:.2f} mm)",
        visible_lines=lines,
        hidden_lines=[],
        xmin=float(all_pts[:, 0].min()),
        xmax=float(all_pts[:, 0].max()),
        ymin=float(all_pts[:, 1].min()),
        ymax=float(all_pts[:, 1].max()),
        detected_circles=det_sec_circles,
    )
