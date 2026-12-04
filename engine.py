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

# Disable OpenBLAS multi-threading before importing numpy (prevents Windows 0xc0000005 under ThreadPoolExecutor/QThread)
for _blas_env in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_blas_env, "1")

import struct
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

_OCP_LOCK = threading.RLock()

# Detect available CAD backend: prefer standalone OCP (cadquery-ocp), fallback to FreeCAD
CAD_BACKEND = "none"
try:
    from OCP.Bnd import Bnd_Box
    from OCP.BRep import BRep_Builder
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
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_GTrsf, gp_Pln, gp_Pnt, gp_Trsf
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.IGESControl import IGESControl_Reader
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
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


def _cad_shape_bbox(shape: Any) -> Tuple[List[float], List[float]]:
    if CAD_BACKEND == "ocp":
        with _OCP_LOCK:
            box = Bnd_Box()
            fn = getattr(BRepBndLib, "AddOptimal_s", None) or getattr(BRepBndLib, "AddOptimal")
            fn(shape, box, True, False)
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


def _load_obj_parts(filepath: str, cancel_check: Optional[Callable[[], bool]] = None) -> List[ModelPart]:
    """Pure-Python/NumPy Wavefront .OBJ loader preserving named objects/groups."""
    _check_cancel(cancel_check)
    all_verts: List[Tuple[float, float, float]] = []
    groups: Dict[str, List[Tuple[int, int, int]]] = {}
    stem = os.path.splitext(os.path.basename(filepath))[0]
    cur_name = stem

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
        parts.append(
            ModelPart(
                name=gname,
                kind="mesh",
                vertices=v_arr[uniq],
                faces=inv.astype(np.int32).reshape(-1, 3),
            )
        )
    return parts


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

            objects: Dict[str, Tuple[str, np.ndarray, np.ndarray]] = {}
            for obj in root.iter(f"{ns}object"):
                _check_cancel(cancel_check)
                oid = obj.attrib.get("id", "")
                oname = obj.attrib.get("name") or f"Parte_{oid}"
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
                    )

            build_el = root.find(f"{ns}build")
            if build_el is not None and objects:
                used = False
                for idx, item in enumerate(build_el.findall(f"{ns}item")):
                    oid = item.attrib.get("objectid", "")
                    if oid not in objects:
                        continue
                    used = True
                    oname, verts, faces = objects[oid]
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
                    label = oname if idx == 0 or oname != f"Parte_{oid}" else f"{oname}_{idx+1}"
                    parts.append(ModelPart(name=label, kind="mesh", vertices=verts, faces=faces))
                if used:
                    continue

            for oname, verts, faces in objects.values():
                parts.append(ModelPart(name=oname, kind="mesh", vertices=verts, faces=faces))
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

def _load_cad_parts(filepath: str, ext: str, stem: str, cancel_check: Optional[Callable[[], bool]] = None) -> List[ModelPart]:
    _check_cancel(cancel_check)
    if CAD_BACKEND == "ocp":
        with _OCP_LOCK:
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
            parts: List[ModelPart] = []
            solid_fn = getattr(TopoDS, "Solid_s", None) or getattr(TopoDS, "Solid")
            exp = TopExp_Explorer(shape, TopAbs_SOLID)
            idx = 1
            while exp.More():
                _check_cancel(cancel_check)
                sol = solid_fn(exp.Current())
                parts.append(ModelPart(name=f"Sólido {idx}", kind="cad", shape=sol))
                idx += 1
                exp.Next()
            if not parts:
                parts.append(ModelPart(name=stem, kind="cad", shape=shape))
            elif len(parts) == 1:
                parts[0].name = stem
            return parts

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


def _project_cad_view_ocp(
    shapes: List[Any],
    view_name: str,
    include_hidden: bool = True,
) -> ProjectedView:
    with _OCP_LOCK:
        view_dir, right_ax, up_ax = VIEW_BASIS[view_name]

        builder = BRep_Builder()
        comp = TopoDS_Compound()
        builder.MakeCompound(comp)
        for s in shapes:
            builder.Add(comp, s)

        if view_name == "cavalier":
            # Oblique Cavalier (IRAM 4540): x' = x + k*y, z' = z + k*y, then orthographic front HLR
            gt = gp_GTrsf()
            gt.SetValue(1, 2, CAVALIER_K)
            gt.SetValue(3, 2, CAVALIER_K)
            comp = BRepBuilderAPI_GTransform(comp, gt, True).Shape()
            view_dir = np.array([0.0, -1.0, 0.0])
            right_ax = np.array([1.0, 0.0, 0.0])

        # Project using gp_Ax2(origin, Z=view_dir, X=right_ax) -> Y automatically equals up_ax!
        ax2 = gp_Ax2(
            gp_Pnt(0.0, 0.0, 0.0),
            gp_Dir(float(view_dir[0]), float(view_dir[1]), float(view_dir[2])),
            gp_Dir(float(right_ax[0]), float(right_ax[1]), float(right_ax[2])),
        )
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


def _classify_mesh_edges_visibility(
    v_local: np.ndarray,
    faces: np.ndarray,
    edges: np.ndarray,
    grid_res: int = 96,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> Tuple[List[np.ndarray], List[np.ndarray]]:
    if len(edges) == 0:
        return [], []

    p0 = v_local[faces[:, 0]]
    p1 = v_local[faces[:, 1]]
    p2 = v_local[faces[:, 2]]
    cross_z = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0])
    occ_mask = cross_z > 1e-8
    if not np.any(occ_mask):
        vis = [v_local[e, :2] for e in edges]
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
    if len(ea) == 0:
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

    vis_lines, hid_lines = _classify_mesh_edges_visibility(v_local, faces, edges, cancel_check=cancel_check)
    if not include_hidden:
        hid_lines = []

    return ProjectedView(
        name=view_name,
        label=VIEW_LABELS_ES.get(view_name, view_name.upper()),
        visible_lines=vis_lines,
        hidden_lines=hid_lines,
        xmin=float(v_local[:, 0].min()),
        xmax=float(v_local[:, 0].max()),
        ymin=float(v_local[:, 1].min()),
        ymax=float(v_local[:, 1].max()),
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

    vis_lines, hid_lines = _classify_mesh_edges_visibility(v_local, faces, edges, cancel_check=cancel_check)
    if not include_hidden:
        hid_lines = []

    return ProjectedView(
        name=view_name,
        label=VIEW_LABELS_ES.get(view_name, view_name.upper()),
        visible_lines=vis_lines,
        hidden_lines=hid_lines,
        xmin=float(v_local[:, 0].min()),
        xmax=float(v_local[:, 0].max()),
        ymin=float(v_local[:, 1].min()),
        ymax=float(v_local[:, 1].max()),
    )


# ---------------------------------------------------------------------------
# Public Projection API
# ---------------------------------------------------------------------------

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
) -> Dict[str, ProjectedView]:
    enabled_parts = [p for p in model.parts if p.enabled]
    if not enabled_parts:
        return {}

    result: Dict[str, ProjectedView] = {}
    total = len(views)

    if model.kind == "cad":
        shapes = [_transform_cad_shape(p.shape, up_axis, unit_scale, rot_deg) for p in enabled_parts if p.shape is not None]
        if not shapes:
            return {}
        proj_fn = _project_cad_view_ocp if CAD_BACKEND == "ocp" else _project_cad_view_freecad
        for i, vn in enumerate(views):
            if cancel_check and cancel_check():
                raise ProjectionCancelled()
            if progress_cb:
                progress_cb(i + 1, total, VIEW_LABELS_ES.get(vn, vn))
            result[vn] = proj_fn(shapes, vn, include_hidden=include_hidden)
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
            result[vn] = _project_mesh_arrays_view(
                verts,
                faces,
                vn,
                crease_angle_deg=crease_angle_deg,
                include_hidden=include_hidden,
                cancel_check=cancel_check,
            )
        else:
            # Project multiple views concurrently while leaving 1 logical core free for the Qt UI thread
            max_w = max(1, min(3, (os.cpu_count() or 2) - 1, len(views)))
            done_cnt = 0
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
                        include_hidden,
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
                    if progress_cb:
                        progress_cb(done_cnt, total, VIEW_LABELS_ES.get(vn, vn))

    return result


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
    )
