"""
home_view.py — CAD Exchanger-inspired Start Page for Cota3D v2.0.0+.

Three-column modern landing experience:
  - Left navigation rail: Recent files, Tutorials, Samples, Settings, About,
    optional "Back to Blueprint" button, and bottom-left expandable MBMR web button.
  - Center workspace: Recent files grid (with cached blueprint thumbnails + "+ Open file" card),
    6 illustrated Tutorial cards, and 4 built-in .STEP Sample cards with 3D-shaded previews.
  - Right "Latest news" panel: Pinned community/Lite card + clickable version changelog feed.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from theme import APP_VERSION


_HOME_I18N: Dict[str, Dict[str, str]] = {
    "es": {
        "recent_nav": "Archivos recientes",
        "tutorials_nav": "Tutoriales",
        "samples_nav": "Ejemplos",
        "settings_nav": "Ajustes",
        "about_nav": "Acerca de",
        "back_editor": "← Volver al plano",
        "recent_title": "Abiertos recientemente",
        "tutorials_title": "Tutoriales rápidos",
        "samples_title": "Modelos de ejemplo (.STEP)",
        "news_title": "Novedades",
        "open_new": "+ Abrir archivo",
        "open_sub": "STEP, STL, 3MF, OBJ, GLB o .cota3d\n(también podés arrastrar aquí)",
        "clear_recent": "Limpiar lista",
        "pinned_title": "Cota3D Lite & Comunidad",
        "pinned_desc": "Probá Cota3D en el navegador o celular y sumate a GitHub Discussions para ideas y planos.",
        "pinned_tag": "fijado",
        "brand_hover": "MBMR 3D Works • Web",
        "tut_1": "De 3D a Plano 1:1",
        "tut_2": "Acotación, Ø/R, ∠ y ◎ PCD",
        "tut_3": "Ensambles STEP y BOM",
        "tut_4": "Corte A-A y Mover vistas",
        "tut_5": "DXF Láser / CAM y PDF 1:1",
        "tut_6": "Mosaico y Calibración 50 mm",
        "smp_1": "Soporte en L — Plano 1:1",
        "smp_2": "Brida 6 agujeros — ◎ PCD",
        "smp_3": "Bloque Chaflán 45° — Corte",
        "smp_4": "Ensamble 3 piezas — BOM",
    },
    "en": {
        "recent_nav": "Recent files",
        "tutorials_nav": "Tutorials",
        "samples_nav": "Samples",
        "settings_nav": "Settings",
        "about_nav": "About",
        "back_editor": "← Back to blueprint",
        "recent_title": "Recently viewed",
        "tutorials_title": "Quick tutorials",
        "samples_title": "Sample models (.STEP)",
        "news_title": "Latest news",
        "open_new": "+ Open file",
        "open_sub": "STEP, STL, 3MF, OBJ, GLB or .cota3d\n(or drag & drop anywhere here)",
        "clear_recent": "Clear list",
        "pinned_title": "Cota3D Lite & Community",
        "pinned_desc": "Try Cota3D in your browser or phone, and join GitHub Discussions for ideas & blueprints.",
        "pinned_tag": "pinned",
        "brand_hover": "MBMR 3D Works • Web",
        "tut_1": "3D Model to 1:1 Blueprint",
        "tut_2": "Dims, Ø/R, ∠ & ◎ PCD",
        "tut_3": "STEP Assemblies & BOM",
        "tut_4": "Section A-A & Move Views",
        "tut_5": "Laser / CAM DXF & 1:1 PDF",
        "tut_6": "Multi-Sheet & 50 mm Calib.",
        "smp_1": "L-Bracket — 1:1 Blueprint",
        "smp_2": "6-Hole Flange — ◎ PCD",
        "smp_3": "45° Chamfer Block — Section",
        "smp_4": "3-Part Assembly — BOM",
    },
    "pt": {
        "recent_nav": "Arquivos recentes",
        "tutorials_nav": "Tutoriais",
        "samples_nav": "Exemplos",
        "settings_nav": "Configurações",
        "about_nav": "Sobre",
        "back_editor": "← Voltar ao plano",
        "recent_title": "Abertos recentemente",
        "tutorials_title": "Tutoriais rápidos",
        "samples_title": "Modelos de exemplo (.STEP)",
        "news_title": "Novidades",
        "open_new": "+ Abrir arquivo",
        "open_sub": "STEP, STL, 3MF, OBJ, GLB ou .cota3d\n(ou arraste e solte aqui)",
        "clear_recent": "Limpar lista",
        "pinned_title": "Cota3D Lite e Comunidade",
        "pinned_desc": "Use o Cota3D no navegador ou celular e participe do GitHub Discussions.",
        "pinned_tag": "fixado",
        "brand_hover": "MBMR 3D Works • Web",
        "tut_1": "De 3D para Plano 1:1",
        "tut_2": "Cotas, Ø/R, ∠ e ◎ PCD",
        "tut_3": "Montagens STEP e BOM",
        "tut_4": "Corte A-A e Mover vistas",
        "tut_5": "DXF Laser / CAM e PDF 1:1",
        "tut_6": "Mosaico e Calibração 50 mm",
        "smp_1": "Suporte em L — Plano 1:1",
        "smp_2": "Flange 6 furos — ◎ PCD",
        "smp_3": "Bloco Chanfro 45° — Corte",
        "smp_4": "Montagem 3 peças — BOM",
    },
    "de": {
        "recent_nav": "Zuletzt geöffnet",
        "tutorials_nav": "Tutorials",
        "samples_nav": "Beispiele",
        "settings_nav": "Einstellungen",
        "about_nav": "Über",
        "back_editor": "← Zur Zeichnung",
        "recent_title": "Zuletzt angesehen",
        "tutorials_title": "Kurzanleitungen",
        "samples_title": "Beispielmodelle (.STEP)",
        "news_title": "Neuigkeiten",
        "open_new": "+ Datei öffnen",
        "open_sub": "STEP, STL, 3MF, OBJ, GLB oder .cota3d\n(oder hierher ziehen)",
        "clear_recent": "Liste leeren",
        "pinned_title": "Cota3D Lite & Community",
        "pinned_desc": "Teste Cota3D im Browser oder mobil und mach bei GitHub Discussions mit.",
        "pinned_tag": "angepinnt",
        "brand_hover": "MBMR 3D Works • Web",
        "tut_1": "3D-Modell zu 1:1 Zeichnung",
        "tut_2": "Maße, Ø/R, ∠ & ◎ PCD",
        "tut_3": "STEP-Baugruppen & BOM",
        "tut_4": "Schnitt A-A & Ansichten",
        "tut_5": "Laser / CAM DXF & PDF",
        "tut_6": "Mosaik & 50-mm-Kalib.",
        "smp_1": "L-Winkel — 1:1 Zeichnung",
        "smp_2": "6-Loch-Flansch — ◎ PCD",
        "smp_3": "45°-Fasenblock — Schnitt",
        "smp_4": "3-Teile-Baugruppe — BOM",
    },
    "fr": {
        "recent_nav": "Fichiers récents",
        "tutorials_nav": "Tutoriels",
        "samples_nav": "Exemples",
        "settings_nav": "Paramètres",
        "about_nav": "À propos",
        "back_editor": "← Retour au plan",
        "recent_title": "Récemment ouverts",
        "tutorials_title": "Tutoriels rapides",
        "samples_title": "Modèles d'exemple (.STEP)",
        "news_title": "Nouveautés",
        "open_new": "+ Ouvrir un fichier",
        "open_sub": "STEP, STL, 3MF, OBJ, GLB ou .cota3d\n(ou glisser-déposer ici)",
        "clear_recent": "Effacer",
        "pinned_title": "Cota3D Lite & Communauté",
        "pinned_desc": "Essayez Cota3D sur navigateur/mobile et rejoignez GitHub Discussions.",
        "pinned_tag": "épinglé",
        "brand_hover": "MBMR 3D Works • Web",
        "tut_1": "Modèle 3D vers Plan 1:1",
        "tut_2": "Cotes, Ø/R, ∠ & ◎ PCD",
        "tut_3": "Assemblages STEP & BOM",
        "tut_4": "Coupe A-A & Déplacer vues",
        "tut_5": "DXF Laser / CAM & PDF 1:1",
        "tut_6": "Mosaïque & Calib. 50 mm",
        "smp_1": "Équerre L — Plan 1:1",
        "smp_2": "Bride 6 trous — ◎ PCD",
        "smp_3": "Bloc Chanfrein 45° — Coupe",
        "smp_4": "Assemblage 3 pièces — BOM",
    },
    "it": {
        "recent_nav": "File recenti",
        "tutorials_nav": "Tutorial",
        "samples_nav": "Esempi",
        "settings_nav": "Impostazioni",
        "about_nav": "Informazioni",
        "back_editor": "← Torna alla tavola",
        "recent_title": "Aperti di recente",
        "tutorials_title": "Tutorial rapidi",
        "samples_title": "Modelli di esempio (.STEP)",
        "news_title": "Novità",
        "open_new": "+ Apri file",
        "open_sub": "STEP, STL, 3MF, OBJ, GLB o .cota3d\n(o trascina qui)",
        "clear_recent": "Svuota lista",
        "pinned_title": "Cota3D Lite e Community",
        "pinned_desc": "Prova Cota3D nel browser o su mobile e unisciti a GitHub Discussions.",
        "pinned_tag": "in evidenza",
        "brand_hover": "MBMR 3D Works • Web",
        "tut_1": "Da 3D a Tavola 1:1",
        "tut_2": "Quote, Ø/R, ∠ e ◎ PCD",
        "tut_3": "Assiemi STEP e BOM",
        "tut_4": "Sezione A-A e Sposta viste",
        "tut_5": "DXF Laser / CAM e PDF 1:1",
        "tut_6": "Mosaico e Calib. 50 mm",
        "smp_1": "Staffa a L — Tavola 1:1",
        "smp_2": "Flangia 6 fori — ◎ PCD",
        "smp_3": "Blocco Smusso 45° — Sez.",
        "smp_4": "Assieme 3 parti — BOM",
    },
    "zh": {
        "recent_nav": "最近文件",
        "tutorials_nav": "教程",
        "samples_nav": "示例模型",
        "settings_nav": "设置",
        "about_nav": "关于",
        "back_editor": "← 返回图纸",
        "recent_title": "最近查看",
        "tutorials_title": "快速教程",
        "samples_title": "内置示例 (.STEP)",
        "news_title": "最新动态",
        "open_new": "+ 打开文件",
        "open_sub": "STEP、STL、3MF、OBJ、GLB 或 .cota3d\n（支持直接拖放）",
        "clear_recent": "清空列表",
        "pinned_title": "Cota3D Lite 与社区",
        "pinned_desc": "在浏览器或手机上体验 Cota3D，并在 GitHub Discussions 分享图纸。",
        "pinned_tag": "置顶",
        "brand_hover": "MBMR 3D Works • 官网",
        "tut_1": "3D 模型生成 1:1 工程图",
        "tut_2": "尺寸、Ø/R、∠ 与 ◎ PCD",
        "tut_3": "STEP 装配体与 BOM",
        "tut_4": "A-A 剖视与移动视图",
        "tut_5": "激光 / CAM DXF 与 PDF",
        "tut_6": "多页拼接与 50 mm 校准",
        "smp_1": "L 型支架 — 1:1 图纸",
        "smp_2": "6 孔法兰 — ◎ PCD",
        "smp_3": "45° 倒角块 — 剖视",
        "smp_4": "3 件装配体 — BOM",
    },
    "ja": {
        "recent_nav": "最近のファイル",
        "tutorials_nav": "チュートリアル",
        "samples_nav": "サンプル",
        "settings_nav": "設定",
        "about_nav": "バージョン情報",
        "back_editor": "← 図面に戻る",
        "recent_title": "最近開いたファイル",
        "tutorials_title": "クイックチュートリアル",
        "samples_title": "サンプルモデル (.STEP)",
        "news_title": "最新情報",
        "open_new": "+ ファイルを開く",
        "open_sub": "STEP, STL, 3MF, OBJ, GLB または .cota3d\n（ドラッグ＆ドロップ対応）",
        "clear_recent": "履歴をクリア",
        "pinned_title": "Cota3D Lite & コミュニティ",
        "pinned_desc": "ブラウザやスマホで Cota3D を試し、GitHub Discussions に参加しよう。",
        "pinned_tag": "固定",
        "brand_hover": "MBMR 3D Works • Web",
        "tut_1": "3D から 1:1 図面へ",
        "tut_2": "寸法、Ø/R、∠、◎ PCD",
        "tut_3": "STEP アセンブリと BOM",
        "tut_4": "断面 A-A とビュー移動",
        "tut_5": "レーザー DXF と 1:1 PDF",
        "tut_6": "タイル印刷と 50 mm 校正",
        "smp_1": "L 型ブラケット — 1:1",
        "smp_2": "6 穴フランジ — ◎ PCD",
        "smp_3": "45° 面取りブロック",
        "smp_4": "3 部品アセンブリ — BOM",
    },
}

_RELEASE_NEWS = [
    (
        "v2.0.0",
        "Start Page, Collapsible Workspace & Full 8-Lang UI",
        "New CAD Exchanger-style Home with recent thumbnails, built-in .STEP samples, collapsible Properties drawer, Quick Explode popover, mosaic auto-prune & complete 8-language localization.",
        "2026-12-25",
        "https://github.com/MBMR3DWorks/Cota3D/releases/tag/v2.0.0",
    ),
    (
        "v1.9.0",
        "Technical Pen (B&W), Magnetic Guides & Clean Mosaic",
        "New monochrome Technical Pen blueprint theme, Photoshop-style centering guides in Move Views, clean mosaic print toggles & small-model Auto-Fit fix.",
        "2026-12-23",
        "https://github.com/MBMR3DWorks/Cota3D/releases/tag/v1.9.0",
    ),
    (
        "v1.8.0",
        "Clean Laser / CAM DXF & Animated Quick Start",
        "Automatic DXF edge deduplication + closed LWPOLYLINE chaining, Laser/CAM outlines-only DXF mode, 3-step Quick Start tutorial & iOS Safari Lite fix.",
        "2026-12-21",
        "https://github.com/MBMR3DWorks/Cota3D/releases/tag/v1.8.0",
    ),
    (
        "v1.7.0",
        "Bolt Circle (◎ PCD), Explode Order & pt-BR",
        "3-click Pitch Circle Diameter tool with auto hole count, custom explosion part order editor & full Brazilian Portuguese localization.",
        "2026-12-19",
        "https://github.com/MBMR3DWorks/Cota3D/releases/tag/v1.7.0",
    ),
    (
        "v1.6.0",
        "8 Languages, Zero-Collision Explode & Exact B-Rep",
        "Universal 8-language support with OS auto-detect, CJK font fallback, uniform 3D AABB anti-collision explode & exact B-Rep orthographic bounds.",
        "2026-12-18",
        "https://github.com/MBMR3DWorks/Cota3D/releases/tag/v1.6.0",
    ),
]


def _make_close_x_icon(color_hex: str = "#94a3b8") -> QIcon:
    """Draw a pixel-perfect centered vector X icon (avoids font baseline drift on Windows/Linux)."""
    pm = QPixmap(12, 12)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(QColor(color_hex), 1.6, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(3.0, 3.0), QPointF(9.0, 9.0))
    p.drawLine(QPointF(9.0, 3.0), QPointF(3.0, 9.0))
    p.end()
    return QIcon(pm)


def _tr_home(lang: str, key: str) -> str:
    d = _HOME_I18N.get(lang) or _HOME_I18N["en"]
    return d.get(key) or _HOME_I18N["en"].get(key, key)


def _shorten_path(path: str, max_len: int = 44) -> str:
    parent = os.path.dirname(path) or ""
    if len(parent) <= max_len:
        return parent
    return parent[:18] + "…" + parent[-(max_len - 19):]


def _make_tutorial_thumb(idx: int, is_dark: bool) -> QPixmap:
    """Paint a crisp CAD-style illustrated card banner with play button overlay."""
    w, h = 320, 148
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    palettes = [
        (QColor("#1e3a8a"), QColor("#0284c7")),
        (QColor("#0f766e"), QColor("#14b8a6")),
        (QColor("#4c1d95"), QColor("#7c3aed")),
        (QColor("#9a3412"), QColor("#ea580c")),
        (QColor("#065f46"), QColor("#10b981")),
        (QColor("#1e293b"), QColor("#3b82f6")),
    ]
    c0, c1 = palettes[idx % len(palettes)]
    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0.0, c0)
    grad.setColorAt(1.0, c1)
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(0, 0, w, h), 10, 10)

    # Subtle blueprint grid lines
    p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
    for gx in range(20, w, 24):
        p.drawLine(gx, 0, gx, h)
    for gy in range(20, h, 24):
        p.drawLine(0, gy, w, gy)

    # Distinct schematic glyph per tutorial
    p.setPen(QPen(QColor(255, 255, 255, 200), 1.8))
    p.setBrush(Qt.NoBrush)
    if idx == 0:  # 3D -> 3 ortho views
        p.drawRect(QRectF(36, 30, 62, 42))
        p.drawRect(QRectF(36, 82, 62, 34))
        p.drawRect(QRectF(110, 30, 38, 42))
        p.drawEllipse(QPointF(67, 51), 11, 11)
        p.drawRect(QRectF(186, 36, 98, 76))
    elif idx == 1:  # PCD + dims
        p.drawEllipse(QPointF(90, 74), 38, 38)
        p.setPen(QPen(QColor(254, 240, 138, 230), 1.4, Qt.DashDotLine))
        p.drawEllipse(QPointF(90, 74), 24, 24)
        p.setPen(QPen(QColor(255, 255, 255, 220), 1.5))
        import math
        for k in range(6):
            a = math.radians(k * 60)
            p.drawEllipse(QPointF(90 + 24 * math.cos(a), 74 + 24 * math.sin(a)), 4.5, 4.5)
        p.drawLine(175, 48, 280, 48)
        p.drawLine(175, 96, 280, 96)
    elif idx == 2:  # Exploded + BOM
        p.drawRoundedRect(QRectF(56, 32, 74, 22), 3, 3)
        p.drawRoundedRect(QRectF(72, 64, 74, 18), 3, 3)
        p.drawRoundedRect(QRectF(88, 92, 74, 24), 3, 3)
        p.drawRect(QRectF(200, 34, 86, 68))
        for ry in (52, 68, 84):
            p.drawLine(200, ry, 286, ry)
    elif idx == 3:  # Section A-A + Move views
        p.drawRect(QRectF(48, 36, 90, 72))
        p.setPen(QPen(QColor(244, 114, 182, 235), 2.0, Qt.DashLine))
        p.drawLine(93, 18, 93, 126)
        p.drawLine(28, 72, 290, 72)
    elif idx == 4:  # Laser DXF + PDF
        p.setPen(QPen(QColor(167, 243, 208, 240), 2.2))
        p.drawRoundedRect(QRectF(52, 34, 108, 76), 12, 12)
        p.drawEllipse(QPointF(84, 72), 14, 14)
        p.drawEllipse(QPointF(128, 72), 14, 14)
        p.drawRect(QRectF(196, 38, 80, 68))
    else:  # Mosaic + 50 mm bar
        p.drawRect(QRectF(48, 30, 86, 86))
        p.drawRect(QRectF(144, 30, 86, 86))
        p.setPen(QPen(QColor(252, 165, 165, 240), 3.0))
        p.drawLine(58, 44, 120, 44)

    # Centered play button circle (CAD Exchanger Tutorials style)
    cx, cy = w * 0.5, h * 0.5
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(15, 23, 42, 165))
    p.drawEllipse(QPointF(cx, cy), 22, 22)
    tri = QPolygonF([QPointF(cx - 6, cy - 10), QPointF(cx - 6, cy + 10), QPointF(cx + 11, cy)])
    p.setBrush(QColor(255, 255, 255, 240))
    p.drawPolygon(tri)
    p.end()
    return pm


class _ClickableCard(QFrame):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class _ExpandableBrandButton(QPushButton):
    """Bottom-left MBMR brand button that smoothly animates open on hover & opens website."""

    def __init__(self, icon: QIcon, hover_text: str, parent=None):
        super().__init__(parent)
        self._hover_text = hover_text
        self._collapsed_w = 44
        self._expanded_w = 192
        self.setIcon(icon)
        self.setIconSize(QSize(26, 26))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(40)
        self.setMinimumWidth(self._collapsed_w)
        self.setMaximumWidth(self._collapsed_w)
        self.setText("")
        self.setToolTip("https://mbmr3dworks.github.io/Cota3D/")
        self.setObjectName("homeBrandBtn")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._anim = QPropertyAnimation(self, b"maximumWidth", self)
        self._anim.setDuration(190)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(self._on_anim_done)
        self._expanding = False
        self.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://mbmr3dworks.github.io/Cota3D/")))

    def set_hover_text(self, text: str):
        self._hover_text = text

    def _on_anim_done(self):
        if not self._expanding:
            self.setText("")

    def enterEvent(self, event):
        self._expanding = True
        self.setText("  " + self._hover_text)
        self._anim.stop()
        self._anim.setStartValue(self.width())
        self._anim.setEndValue(self._expanded_w)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._expanding = False
        self._anim.stop()
        self._anim.setStartValue(self.width())
        self._anim.setEndValue(self._collapsed_w)
        self._anim.start()
        super().leaveEvent(event)


class HomeView(QWidget):
    """CAD Exchanger-inspired 3-column Start Page for Cota3D v2.0.0."""

    open_dialog_requested = Signal()
    open_file_requested = Signal(str)
    remove_recent_requested = Signal(str)
    clear_recent_requested = Signal()
    settings_requested = Signal()
    about_requested = Signal()
    tutorial_requested = Signal(int)
    back_to_editor_requested = Signal()

    def __init__(
        self,
        brand_icon: QIcon,
        samples_dir: str,
        thumb_dir: str,
        parent=None,
    ):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._brand_icon = brand_icon
        self._samples_dir = samples_dir
        self._thumb_dir = thumb_dir
        self._lang = "es"
        self._is_dark = True
        self._recent_files: List[Dict[str, str]] = []
        self._has_open_tabs = False
        self._active_nav = 0

        self._build_ui()
        self.apply_theme(True)
        self.set_language("es")

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- 1) Left Navigation Rail ----
        self.left_rail = QFrame()
        self.left_rail.setObjectName("homeLeftRail")
        self.left_rail.setFixedWidth(220)
        l_lay = QVBoxLayout(self.left_rail)
        l_lay.setContentsMargins(14, 18, 14, 14)
        l_lay.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        lbl_ic = QLabel()
        lbl_ic.setPixmap(self._brand_icon.pixmap(34, 34))
        brand_row.addWidget(lbl_ic)
        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        self.lbl_app_name = QLabel("Cota3D")
        self.lbl_app_name.setObjectName("homeBrandTitle")
        self.lbl_app_ver = QLabel(f"v{APP_VERSION}")
        self.lbl_app_ver.setObjectName("homeBrandVer")
        title_col.addWidget(self.lbl_app_name)
        title_col.addWidget(self.lbl_app_ver)
        brand_row.addLayout(title_col)
        brand_row.addStretch()
        l_lay.addLayout(brand_row)

        l_lay.addSpacing(8)

        self.btn_back_editor = QPushButton("← Volver al plano")
        self.btn_back_editor.setObjectName("homeBackBtn")
        self.btn_back_editor.setCursor(Qt.PointingHandCursor)
        self.btn_back_editor.clicked.connect(self.back_to_editor_requested.emit)
        self.btn_back_editor.setVisible(False)
        l_lay.addWidget(self.btn_back_editor)

        l_lay.addSpacing(4)

        self.btn_nav_recent = QPushButton("🕐  Archivos recientes")
        self.btn_nav_tutorials = QPushButton("🎓  Tutoriales")
        self.btn_nav_samples = QPushButton("📦  Ejemplos")
        self.btn_nav_settings = QPushButton("⚙  Ajustes")
        self.btn_nav_about = QPushButton("ℹ  Acerca de")

        self._nav_buttons = [
            self.btn_nav_recent,
            self.btn_nav_tutorials,
            self.btn_nav_samples,
            self.btn_nav_settings,
            self.btn_nav_about,
        ]
        for idx, b in enumerate(self._nav_buttons):
            b.setObjectName("homeNavBtn")
            b.setCursor(Qt.PointingHandCursor)
            b.setCheckable(idx < 3)
            b.setFixedHeight(38)
            l_lay.addWidget(b)

        self.btn_nav_recent.clicked.connect(lambda: self._switch_page(0))
        self.btn_nav_tutorials.clicked.connect(lambda: self._switch_page(1))
        self.btn_nav_samples.clicked.connect(lambda: self._switch_page(2))
        self.btn_nav_settings.clicked.connect(self.settings_requested.emit)
        self.btn_nav_about.clicked.connect(self.about_requested.emit)

        l_lay.addStretch()

        self.btn_brand_web = _ExpandableBrandButton(self._brand_icon, "MBMR 3D Works • Web")
        l_lay.addWidget(self.btn_brand_web, alignment=Qt.AlignLeft)

        root.addWidget(self.left_rail)

        # ---- 2) Center Stacked Area ----
        self.center_frame = QFrame()
        self.center_frame.setObjectName("homeCenter")
        c_lay = QVBoxLayout(self.center_frame)
        c_lay.setContentsMargins(24, 20, 24, 16)
        c_lay.setSpacing(14)

        hdr_row = QHBoxLayout()
        self.lbl_center_title = QLabel("Abiertos recientemente")
        self.lbl_center_title.setObjectName("homeSectionTitle")
        hdr_row.addWidget(self.lbl_center_title)
        hdr_row.addStretch()
        self.btn_clear_recent = QPushButton("Limpiar lista")
        self.btn_clear_recent.setObjectName("homeSubBtn")
        self.btn_clear_recent.setCursor(Qt.PointingHandCursor)
        self.btn_clear_recent.clicked.connect(self.clear_recent_requested.emit)
        hdr_row.addWidget(self.btn_clear_recent)
        c_lay.addLayout(hdr_row)

        self.stack = QStackedWidget()

        # Page 0: Recent files
        self._recent_scroll = QScrollArea()
        self._recent_scroll.setWidgetResizable(True)
        self._recent_scroll.setFrameShape(QFrame.NoFrame)
        self._recent_container = QWidget()
        self._recent_container.setObjectName("homeScrollContent")
        self._recent_grid = QGridLayout(self._recent_container)
        self._recent_grid.setContentsMargins(2, 2, 8, 12)
        self._recent_grid.setSpacing(14)
        self._recent_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._recent_scroll.setWidget(self._recent_container)
        self.stack.addWidget(self._recent_scroll)

        # Page 1: Tutorials
        self._tut_scroll = QScrollArea()
        self._tut_scroll.setWidgetResizable(True)
        self._tut_scroll.setFrameShape(QFrame.NoFrame)
        self._tut_container = QWidget()
        self._tut_container.setObjectName("homeScrollContent")
        self._tut_grid = QGridLayout(self._tut_container)
        self._tut_grid.setContentsMargins(2, 2, 8, 12)
        self._tut_grid.setSpacing(16)
        self._tut_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._tut_scroll.setWidget(self._tut_container)
        self.stack.addWidget(self._tut_scroll)

        # Page 2: Samples
        self._smp_scroll = QScrollArea()
        self._smp_scroll.setWidgetResizable(True)
        self._smp_scroll.setFrameShape(QFrame.NoFrame)
        self._smp_container = QWidget()
        self._smp_container.setObjectName("homeScrollContent")
        self._smp_grid = QGridLayout(self._smp_container)
        self._smp_grid.setContentsMargins(2, 2, 8, 12)
        self._smp_grid.setSpacing(16)
        self._smp_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._smp_scroll.setWidget(self._smp_container)
        self.stack.addWidget(self._smp_scroll)

        c_lay.addWidget(self.stack, 1)
        root.addWidget(self.center_frame, 1)

        # ---- 3) Right News / Changelog Sidebar ----
        self.right_rail = QFrame()
        self.right_rail.setObjectName("homeRightRail")
        self.right_rail.setFixedWidth(310)
        r_lay = QVBoxLayout(self.right_rail)
        r_lay.setContentsMargins(16, 20, 14, 14)
        r_lay.setSpacing(12)

        self.lbl_news_title = QLabel("Novedades")
        self.lbl_news_title.setObjectName("homeSectionTitle")
        r_lay.addWidget(self.lbl_news_title)

        news_scroll = QScrollArea()
        news_scroll.setWidgetResizable(True)
        news_scroll.setFrameShape(QFrame.NoFrame)
        self._news_box = QWidget()
        self._news_box.setObjectName("homeScrollContent")
        self._news_lay = QVBoxLayout(self._news_box)
        self._news_lay.setContentsMargins(0, 0, 6, 8)
        self._news_lay.setSpacing(10)
        self._news_lay.setAlignment(Qt.AlignTop)
        news_scroll.setWidget(self._news_box)
        r_lay.addWidget(news_scroll, 1)

        root.addWidget(self.right_rail)

        self._switch_page(0)

    def _switch_page(self, idx: int):
        self._active_nav = idx
        self.stack.setCurrentIndex(idx)
        for i in range(3):
            self._nav_buttons[i].setChecked(i == idx)
        title_keys = ["recent_title", "tutorials_title", "samples_title"]
        self.lbl_center_title.setText(_tr_home(self._lang, title_keys[idx]))
        self.btn_clear_recent.setVisible(idx == 0 and len(self._recent_files) > 0)

    def set_has_open_tabs(self, has_tabs: bool):
        self._has_open_tabs = bool(has_tabs)
        self.btn_back_editor.setVisible(self._has_open_tabs)

    def set_recent_files(self, recents: List[Dict[str, str]]):
        self._recent_files = list(recents or [])
        self._rebuild_recent_grid()
        self.btn_clear_recent.setVisible(self._active_nav == 0 and len(self._recent_files) > 0)

    def set_language(self, lang: str):
        self._lang = lang if lang in _HOME_I18N else "en"
        self.btn_nav_recent.setText("🕐  " + _tr_home(self._lang, "recent_nav"))
        self.btn_nav_tutorials.setText("🎓  " + _tr_home(self._lang, "tutorials_nav"))
        self.btn_nav_samples.setText("📦  " + _tr_home(self._lang, "samples_nav"))
        self.btn_nav_settings.setText("⚙  " + _tr_home(self._lang, "settings_nav"))
        self.btn_nav_about.setText("ℹ  " + _tr_home(self._lang, "about_nav"))
        self.btn_back_editor.setText(_tr_home(self._lang, "back_editor"))
        self.btn_clear_recent.setText(_tr_home(self._lang, "clear_recent"))
        self.lbl_news_title.setText(_tr_home(self._lang, "news_title"))
        self.btn_brand_web.set_hover_text(_tr_home(self._lang, "brand_hover"))
        self._switch_page(self._active_nav)
        self._rebuild_recent_grid()
        self._rebuild_tutorials_grid()
        self._rebuild_samples_grid()
        self._rebuild_news_panel()

    def apply_theme(self, is_dark: bool):
        self._is_dark = bool(is_dark)
        if is_dark:
            bg_rail = "#161b24"
            bg_main = "#11161f"
            bg_card = "#1a2230"
            bg_card_hov = "#222d40"
            border = "#283347"
            txt = "#e8eef8"
            sub = "#8ea0bc"
            accent = "#3b82f6"
            accent_soft = "rgba(59, 130, 246, 0.18)"
        else:
            bg_rail = "#ffffff"
            bg_main = "#f4f6fa"
            bg_card = "#ffffff"
            bg_card_hov = "#f0f5ff"
            border = "#dce3ee"
            txt = "#152033"
            sub = "#5f708a"
            accent = "#2563eb"
            accent_soft = "rgba(37, 99, 235, 0.12)"

        self.setStyleSheet(f"""
            HomeView, QWidget#homeScrollContent {{
                background: transparent;
            }}
            HomeView QLabel {{
                background: transparent;
            }}
            QFrame#homeLeftRail {{
                background: {bg_rail};
                border-right: 1px solid {border};
            }}
            QFrame#homeCenter {{
                background: {bg_main};
            }}
            QFrame#homeRightRail {{
                background: {bg_rail};
                border-left: 1px solid {border};
            }}
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{
                background: transparent;
            }}
            QLabel#homeBrandTitle {{
                font-size: 18px;
                font-weight: 700;
                color: {txt};
            }}
            QLabel#homeBrandVer {{
                font-size: 11px;
                font-weight: 600;
                color: {accent};
            }}
            QLabel#homeSectionTitle {{
                font-size: 17px;
                font-weight: 600;
                color: {txt};
            }}
            QPushButton#homeNavBtn {{
                text-align: left;
                padding: 0 12px;
                border: none;
                border-radius: 7px;
                color: {sub};
                font-size: 13px;
                font-weight: 500;
                background: transparent;
            }}
            QPushButton#homeNavBtn:hover {{
                background: {accent_soft};
                color: {txt};
            }}
            QPushButton#homeNavBtn:checked {{
                background: {accent_soft};
                color: {accent};
                font-weight: 700;
            }}
            QPushButton#homeBackBtn {{
                text-align: left;
                padding: 8px 12px;
                border: 1px solid {accent};
                border-radius: 7px;
                color: {accent};
                background: {accent_soft};
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#homeBackBtn:hover {{
                background: {accent};
                color: #ffffff;
            }}
            QPushButton#homeBrandBtn {{
                border: 1px solid {border};
                border-radius: 8px;
                padding: 4px 8px;
                background: {bg_card};
                color: {txt};
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#homeBrandBtn:hover {{
                border-color: {accent};
                background: {accent_soft};
            }}
            QPushButton#homeSubBtn {{
                border: 1px solid {border};
                border-radius: 6px;
                padding: 4px 10px;
                background: transparent;
                color: {sub};
                font-size: 11px;
            }}
            QPushButton#homeSubBtn:hover {{
                color: {txt};
                border-color: {accent};
            }}
            QFrame#homeCard {{
                background: {bg_card};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            QFrame#homeCard:hover {{
                border-color: {accent};
                background: {bg_card_hov};
            }}
            QFrame#homeOpenCard {{
                background: {bg_card};
                border: 1.5px dashed {border};
                border-radius: 10px;
            }}
            QFrame#homeOpenCard:hover {{
                border-color: {accent};
                background: {accent_soft};
            }}
            QFrame#homeNewsCard {{
                background: {bg_card};
                border: 1px solid {border};
                border-radius: 9px;
            }}
            QFrame#homeNewsCard:hover {{
                border-color: {accent};
            }}
            QLabel#homeCardTitle {{
                font-size: 13px;
                font-weight: 600;
                color: {txt};
            }}
            QLabel#homeCardSub {{
                font-size: 11px;
                color: {sub};
            }}
            QLabel#homeBadge {{
                font-size: 10px;
                font-weight: 700;
                color: {accent};
                background: {accent_soft};
                border-radius: 4px;
                padding: 2px 6px;
            }}
            QPushButton#homeRemoveBtn {{
                border: 1px solid {border};
                border-radius: 10px;
                color: {sub};
                background: {bg_rail};
                font-size: 13px;
                font-weight: 700;
                padding: 0px;
            }}
            QPushButton#homeRemoveBtn:hover {{
                border-color: #ef4444;
                background: rgba(239, 68, 68, 0.25);
                color: #ef4444;
            }}
        """)
        self._rebuild_tutorials_grid()
        self._rebuild_news_panel()

    @staticmethod
    def _clear_layout(lay):
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_recent_grid(self):
        self._clear_layout(self._recent_grid)

        # Card 0: "+ Open file"
        open_card = _ClickableCard()
        open_card.setObjectName("homeOpenCard")
        open_card.setFixedSize(248, 198)
        ol = QVBoxLayout(open_card)
        ol.setAlignment(Qt.AlignCenter)
        ol.setSpacing(8)
        lbl_plus = QLabel(_tr_home(self._lang, "open_new"))
        lbl_plus.setObjectName("homeCardTitle")
        lbl_plus.setAlignment(Qt.AlignCenter)
        f = lbl_plus.font()
        f.setPointSize(13)
        lbl_plus.setFont(f)
        lbl_sub = QLabel(_tr_home(self._lang, "open_sub"))
        lbl_sub.setObjectName("homeCardSub")
        lbl_sub.setAlignment(Qt.AlignCenter)
        lbl_sub.setWordWrap(True)
        ol.addWidget(lbl_plus)
        ol.addWidget(lbl_sub)
        open_card.clicked.connect(self.open_dialog_requested.emit)
        self._recent_grid.addWidget(open_card, 0, 0)

        cols = 3
        for i, entry in enumerate(self._recent_files[:11]):
            slot = i + 1
            r, c = divmod(slot, cols)
            path = str(entry.get("path", ""))
            name = os.path.basename(path) or path
            ext = os.path.splitext(name)[1].lower()
            kind = ".COTA3D" if ext == ".cota3d" else ("CAD" if ext in (".step", ".stp", ".iges", ".igs", ".brep") else "MALLA")
            thumb = str(entry.get("thumb", ""))

            card = _ClickableCard()
            card.setObjectName("homeCard")
            card.setFixedSize(248, 198)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 10, 10, 10)
            cl.setSpacing(6)

            top_bar = QHBoxLayout()
            badge = QLabel(kind)
            badge.setObjectName("homeBadge")
            top_bar.addWidget(badge)
            top_bar.addStretch()
            btn_rm = QPushButton("")
            btn_rm.setObjectName("homeRemoveBtn")
            btn_rm.setIcon(_make_close_x_icon("#cbd5e1" if self._is_dark else "#475569"))
            btn_rm.setIconSize(QSize(11, 11))
            btn_rm.setFixedSize(22, 22)
            btn_rm.setCursor(Qt.PointingHandCursor)
            btn_rm.setToolTip("Quitar de recientes")
            btn_rm.clicked.connect(lambda _=False, p=path: self.remove_recent_requested.emit(p))
            top_bar.addWidget(btn_rm)
            cl.addLayout(top_bar)

            lbl_img = QLabel()
            lbl_img.setAlignment(Qt.AlignCenter)
            lbl_img.setFixedHeight(104)
            lbl_img.setStyleSheet(
                f"background: {'rgba(255,255,255,0.04)' if self._is_dark else '#f8fafc'}; border-radius: 7px;"
            )
            if thumb and os.path.isfile(thumb):
                pm = QPixmap(thumb)
                if not pm.isNull():
                    lbl_img.setPixmap(pm.scaled(220, 98, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            if lbl_img.pixmap().isNull():
                lbl_img.setPixmap(self._brand_icon.pixmap(48, 48))
            cl.addWidget(lbl_img)

            lbl_n = QLabel(name if len(name) <= 28 else name[:26] + "…")
            lbl_n.setObjectName("homeCardTitle")
            lbl_n.setToolTip(path)
            lbl_p = QLabel(_shorten_path(path, 34))
            lbl_p.setObjectName("homeCardSub")
            lbl_p.setToolTip(path)
            cl.addWidget(lbl_n)
            cl.addWidget(lbl_p)

            card.clicked.connect(lambda p=path: self.open_file_requested.emit(p))
            self._recent_grid.addWidget(card, r, c)

    def _rebuild_tutorials_grid(self):
        self._clear_layout(self._tut_grid)
        cols = 3
        for idx in range(6):
            r, c = divmod(idx, cols)
            card = _ClickableCard()
            card.setObjectName("homeCard")
            card.setFixedSize(252, 184)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 8, 8, 10)
            cl.setSpacing(8)

            lbl_img = QLabel()
            lbl_img.setAlignment(Qt.AlignCenter)
            pm = _make_tutorial_thumb(idx, self._is_dark)
            lbl_img.setPixmap(pm.scaled(234, 128, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            cl.addWidget(lbl_img)

            lbl_t = QLabel(_tr_home(self._lang, f"tut_{idx + 1}"))
            lbl_t.setObjectName("homeCardTitle")
            lbl_t.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            cl.addWidget(lbl_t)

            card.clicked.connect(lambda i=idx: self.tutorial_requested.emit(i))
            self._tut_grid.addWidget(card, r, c)

    def _rebuild_samples_grid(self):
        self._clear_layout(self._smp_grid)
        samples = [
            ("01_Soporte_L.step", "smp_1", "STEP"),
            ("02_Brida_PCD.step", "smp_2", "STEP • PCD"),
            ("03_Bloque_Chaflan_45.step", "smp_3", "STEP • 45°"),
            ("04_Ensamble_Caja_3pzas.step", "smp_4", "STEP • BOM"),
        ]
        cols = 2
        for idx, (fname, title_key, badge_txt) in enumerate(samples):
            fpath = os.path.join(self._samples_dir, fname)
            png_path = os.path.splitext(fpath)[0] + ".png"
            r, c = divmod(idx, cols)

            card = _ClickableCard()
            card.setObjectName("homeCard")
            card.setFixedSize(368, 224)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 12)
            cl.setSpacing(6)

            top = QHBoxLayout()
            b = QLabel(badge_txt)
            b.setObjectName("homeBadge")
            top.addWidget(b)
            top.addStretch()
            cl.addLayout(top)

            lbl_img = QLabel()
            lbl_img.setAlignment(Qt.AlignCenter)
            lbl_img.setFixedHeight(136)
            if os.path.isfile(png_path):
                pm = QPixmap(png_path)
                if not pm.isNull():
                    lbl_img.setPixmap(pm.scaled(320, 132, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            cl.addWidget(lbl_img)

            lbl_t = QLabel(_tr_home(self._lang, title_key))
            lbl_t.setObjectName("homeCardTitle")
            lbl_f = QLabel(fname)
            lbl_f.setObjectName("homeCardSub")
            cl.addWidget(lbl_t)
            cl.addWidget(lbl_f)

            card.clicked.connect(lambda p=fpath: self.open_file_requested.emit(p))
            self._smp_grid.addWidget(card, r, c)

    def _rebuild_news_panel(self):
        self._clear_layout(self._news_lay)

        # Pinned Community / Cota3D Lite card
        pin = _ClickableCard()
        pin.setObjectName("homeNewsCard")
        pl = QVBoxLayout(pin)
        pl.setContentsMargins(12, 10, 12, 10)
        pl.setSpacing(4)
        top_p = QHBoxLayout()
        lbl_pt = QLabel("📌 " + _tr_home(self._lang, "pinned_title"))
        lbl_pt.setObjectName("homeCardTitle")
        lbl_pt.setWordWrap(True)
        top_p.addWidget(lbl_pt, 1)
        pl.addLayout(top_p)
        lbl_pd = QLabel(_tr_home(self._lang, "pinned_desc"))
        lbl_pd.setObjectName("homeCardSub")
        lbl_pd.setWordWrap(True)
        pl.addWidget(lbl_pd)
        lbl_ptag = QLabel(_tr_home(self._lang, "pinned_tag"))
        lbl_ptag.setObjectName("homeBadge")
        pl.addWidget(lbl_ptag, alignment=Qt.AlignLeft)
        pin.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://github.com/MBMR3DWorks/Cota3D/discussions")))
        self._news_lay.addWidget(pin)

        # Version release cards
        for ver, title, desc, date_str, url in _RELEASE_NEWS:
            nc = _ClickableCard()
            nc.setObjectName("homeNewsCard")
            nl = QVBoxLayout(nc)
            nl.setContentsMargins(12, 10, 12, 10)
            nl.setSpacing(4)
            row = QHBoxLayout()
            bv = QLabel(ver)
            bv.setObjectName("homeBadge")
            row.addWidget(bv)
            dt = QLabel(date_str)
            dt.setObjectName("homeCardSub")
            row.addStretch()
            row.addWidget(dt)
            nl.addLayout(row)

            lt = QLabel(title)
            lt.setObjectName("homeCardTitle")
            lt.setWordWrap(True)
            ld = QLabel(desc)
            ld.setObjectName("homeCardSub")
            ld.setWordWrap(True)
            nl.addWidget(lt)
            nl.addWidget(ld)

            nc.clicked.connect(lambda u=url: QDesktopServices.openUrl(QUrl(u)))
            self._news_lay.addWidget(nc)

    # Drag & drop directly onto Start Page
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            local = urls[0].toLocalFile()
            if local and os.path.isfile(local):
                self.open_file_requested.emit(local)
                event.acceptProposedAction()
                return
        super().dropEvent(event)
