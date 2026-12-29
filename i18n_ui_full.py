"""
i18n_ui_full.py — Complete 8-language UI dictionary & recursive Qt widget translator.
Covers 100% of MainWindow dropdowns, Export menu, Compare/Dims buttons,
SettingsDialog (all 6 pages), TitleBlockDialog, PrinterCalDialog, and BomEditorDialog.
"""

from __future__ import annotations

import locale
from typing import Dict, Optional

from i18n import normalize_lang, SUPPORTED_LANGUAGES
from i18n_pt_extra import lookup as _pt_lookup


def detect_os_lang() -> str:
    """Auto-detect OS UI language among our 8 supported languages, falling back to 'en'."""
    candidates = []
    try:
        from PySide6.QtCore import QLocale
        candidates.append(QLocale.system().name())
        for ul in QLocale.system().uiLanguages():
            candidates.append(str(ul))
    except Exception:
        pass
    try:
        loc = locale.getlocale()[0]
        if loc:
            candidates.append(str(loc))
    except Exception:
        pass
    for cand in candidates:
        code = str(cand or "").strip().lower().replace("_", "-").split("-")[0]
        if code in SUPPORTED_LANGUAGES:
            return code
    return "en"


# Key = canonical Spanish source string; value = (en, pt, de, fr, it, zh, ja)
_LANG_ORDER = ("en", "pt", "de", "fr", "it", "zh", "ja")

_RAW_TABLE: Dict[str, tuple] = {
    # ---- MainWindow labels, buttons, menus ----
    "Dimensiones: —": ("Dimensions: —", "Dimensões: —", "Abmessungen: —", "Dimensions : —", "Dimensioni: —", "尺寸：—", "寸法：—"),
    "Eje X:": ("X Axis:", "Eixo X:", "X-Achse:", "Axe X :", "Asse X:", "X 轴:", "X軸:"),
    "Eje Y:": ("Y Axis:", "Eixo Y:", "Y-Achse:", "Axe Y :", "Asse Y:", "Y 轴:", "Y軸:"),
    "Eje Z:": ("Z Axis:", "Eixo Z:", "Z-Achse:", "Axe Z :", "Asse Z:", "Z 轴:", "Z軸:"),
    "↶ Deshacer": ("↶ Undo", "↶ Desfazer", "↶ Rückgängig", "↶ Annuler", "↶ Annulla", "↶ 撤销", "↶ 元に戻す"),
    "↷ Rehacer": ("↷ Redo", "↷ Refazer", "↷ Wiederholen", "↷ Rétablir", "↷ Ripeti", "↷ 重做", "↷ やり直し"),
    "Editar texto": ("Edit text", "Editar texto", "Text bearbeiten", "Éditer texte", "Modifica testo", "编辑文字", "テキスト編集"),
    "Borrar": ("Delete", "Excluir", "Löschen", "Supprimer", "Elimina", "删除", "削除"),
    "Limpiar todas": ("Clear all", "Limpar todas", "Alle löschen", "Tout effacer", "Cancella tutto", "全部清除", "すべてクリア"),
    "↔   Comparar con B:": ("↔   Compare with B:", "↔   Comparar com B:", "↔   Vergleichen mit B:", "↔   Comparer avec B :", "↔   Confronta con B:", "↔   与 B 对比:", "↔   Bと比較:"),
    "PDF Vectorial 1:1 (Recomendado)": ("Vector PDF 1:1 (Recommended)", "PDF Vetorial 1:1 (Recomendado)", "Vektor-PDF 1:1 (Empfohlen)", "PDF Vectoriel 1:1 (Recommandé)", "PDF Vettoriale 1:1 (Consigliato)", "1:1 矢量 PDF (推荐)", "ベクター PDF 1:1 (推奨)"),
    "PNG 300 DPI (Impresión)": ("PNG 300 DPI (Print)", "PNG 300 DPI (Impressão)", "PNG 300 DPI (Druck)", "PNG 300 DPI (Impression)", "PNG 300 DPI (Stampa)", "PNG 300 DPI (打印)", "PNG 300 DPI (印刷用)"),
    "PNG 150 DPI (Rápido / Vista)": ("PNG 150 DPI (Fast / Preview)", "PNG 150 DPI (Rápido / Prévia)", "PNG 150 DPI (Schnell / Vorschau)", "PNG 150 DPI (Rapide / Aperçu)", "PNG 150 DPI (Rapido / Anteprima)", "PNG 150 DPI (快速预览)", "PNG 150 DPI (高速プレビュー)"),
    "SVG Vectorial (Hoja actual)": ("Vector SVG (Current sheet)", "SVG Vetorial (Folha atual)", "Vektor-SVG (Aktuelles Blatt)", "SVG Vectoriel (Feuille active)", "SVG Vettoriale (Foglio corrente)", "矢量 SVG (当前页)", "ベクター SVG (現在のシート)"),
    "DXF 1:1 con Capas (AutoCAD / CNC / Láser)": ("Layered DXF 1:1 (AutoCAD / CNC / Laser)", "DXF 1:1 com Camadas (AutoCAD / CNC / Laser)", "DXF 1:1 mit Layern (AutoCAD / CNC / Laser)", "DXF 1:1 avec Calques (AutoCAD / CNC / Laser)", "DXF 1:1 a Livelli (AutoCAD / CNC / Laser)", "1:1 分层 DXF (AutoCAD / CNC / 激光)", "レイヤー DXF 1:1 (AutoCAD / CNC / レーザー)"),
    "DXF Láser / CAM (solo contornos 1:1)": ("Laser / CAM DXF (outlines only 1:1)", "DXF Laser / CAM (somente contornos 1:1)", "Laser / CAM DXF (nur Konturen 1:1)", "DXF Laser / CAM (contours seuls 1:1)", "DXF Laser / CAM (solo contorni 1:1)", "激光 / CAM DXF（仅 1:1 轮廓）", "レーザー / CAM DXF（外形線のみ 1:1）"),
    "🎓 Tutorial rápido": ("🎓 Quick Start Tutorial", "🎓 Tutorial rápido", "🎓 Schnellstart-Tutorial", "🎓 Tutoriel rapide", "🎓 Tutorial rapido", "🎓 快速入门教程", "🎓 クイックスタート"),
    "DXF Láser / CAM Exportado": ("Laser / CAM DXF Exported", "DXF Laser / CAM Exportado", "Laser / CAM DXF exportiert", "DXF Laser / CAM exporté", "DXF Laser / CAM esportato", "已导出激光 / CAM DXF", "レーザー / CAM DXF を出力しました"),

    # ---- MainWindow & Settings QComboBox items ----
    "ISO (1er Diedro / IRAM)": ("ISO (1st Angle)", "ISO (1º Diedro)", "ISO (1. Winkel)", "ISO (1er Dièdre)", "ISO (1° Diedro)", "ISO (第一视角)", "ISO (第一角法)"),
    "ANSI (3er Diedro)": ("ANSI (3rd Angle)", "ANSI (3º Diedro)", "ANSI (3. Winkel)", "ANSI (3e Dièdre)", "ANSI (3° Diedro)", "ANSI (第三视角)", "ANSI (第三角法)"),
    "Plano Z (Horizontal)": ("Z Plane (Horizontal)", "Plano Z (Horizontal)", "Z-Ebene (Horizontal)", "Plan Z (Horizontal)", "Piano Z (Orizzontale)", "Z 平面 (水平)", "Z 平面 (水平)"),
    "Plano X (Transversal)": ("X Plane (Cross)", "Plano X (Transversal)", "X-Ebene (Quer)", "Plan X (Transversal)", "Piano X (Trasversale)", "X 平面 (横向)", "X 平面 (横断面)"),
    "Plano Y (Longitudinal)": ("Y Plane (Longitudinal)", "Plano Y (Longitudinal)", "Y-Ebene (Längs)", "Plan Y (Longitudinal)", "Piano Y (Longitudinale)", "Y 平面 (纵向)", "Y 平面 (縦断面)"),
    "Automático (Smart)": ("Automatic (Smart)", "Automático (Smart)", "Automatisch (Smart)", "Automatique (Smart)", "Automatico (Smart)", "自动 (智能)", "自動 (スマート)"),
    "Eje X": ("X Axis", "Eixo X", "X-Achse", "Axe X", "Asse X", "X 轴", "X軸"),
    "Eje Y": ("Y Axis", "Eixo Y", "Y-Achse", "Axe Y", "Asse Y", "Y 轴", "Y軸"),
    "Eje Z": ("Z Axis", "Eixo Z", "Z-Achse", "Axe Z", "Asse Z", "Z 轴", "Z軸"),
    "Radial 3D": ("3D Radial", "Radial 3D", "3D Radial", "Radial 3D", "Radiale 3D", "3D 径向", "3D 放射状"),
    "Isométrica (ISO)": ("Isometric (ISO)", "Isométrica (ISO)", "Isometrie (ISO)", "Isométrique (ISO)", "Isometrica (ISO)", "等轴测 (ISO)", "等角投影 (ISO)"),
    "Caballera (45°)": ("Cavalier (45°)", "Cavaleira (45°)", "Kavalier (45°)", "Cavalière (45°)", "Cavaliera (45°)", "斜二测 (45°)", "キャバリエ (45°)"),
    "1:1 (Real)": ("1:1 (True Scale)", "1:1 (Real)", "1:1 (Originalmaß)", "1:1 (Échelle réelle)", "1:1 (Reale)", "1:1 (实际比例)", "1:1 (現尺)"),
    "Ajustar a 1 hoja": ("Fit to 1 sheet", "Ajustar a 1 folha", "Auf 1 Blatt einpassen", "Ajuster à 1 feuille", "Adatta a 1 foglio", "适应单页", "1枚に収める"),
    "Carta": ("Letter", "Carta", "Letter", "Lettre (Letter)", "Letter", "Letter (信纸)", "レター (Letter)"),
    "Oficio": ("Legal", "Ofício", "Legal", "Légal (Legal)", "Legal", "Legal (法律纸)", "リーガル (Legal)"),
    "Tabloide": ("Tabloid", "Tabloide", "Tabloid", "Tabloïd", "Tabloid", "Tabloid", "タブロイド"),
    "Auto": ("Auto", "Auto", "Auto", "Auto", "Auto", "自动", "自動"),
    "Vertical": ("Portrait", "Retrato", "Hochformat", "Portrait", "Verticale", "纵向", "縦向き"),
    "Horizontal": ("Landscape", "Paisagem", "Querformat", "Paysage", "Orizzontale", "横向", "横向き"),
    "Compacto (14 mm)": ("Compact (14 mm)", "Compacto (14 mm)", "Kompakt (14 mm)", "Compact (14 mm)", "Compatto (14 mm)", "紧凑 (14 mm)", "コンパクト (14 mm)"),
    "Técnico IRAM (22 mm)": ("Technical ISO/IRAM (22 mm)", "Técnico ISO/IRAM (22 mm)", "Technisch DIN/ISO (22 mm)", "Technique ISO (22 mm)", "Tecnico ISO (22 mm)", "标准工程标题栏 (22 mm)", "標準表題欄 (22 mm)"),
    "Técnico IRAM 4508 (22 mm)": ("Technical ISO/IRAM (22 mm)", "Técnico ISO/IRAM (22 mm)", "Technisch DIN/ISO (22 mm)", "Technique ISO (22 mm)", "Tecnico ISO (22 mm)", "标准工程标题栏 (22 mm)", "標準表題欄 (22 mm)"),
    "Técnico IRAM / Escuela Técnica (22 mm)": ("Technical ISO/IRAM (22 mm)", "Técnico ISO/IRAM (22 mm)", "Technisch DIN/ISO (22 mm)", "Technique ISO (22 mm)", "Tecnico ISO (22 mm)", "标准工程标题栏 (22 mm)", "標準表題欄 (22 mm)"),
    "Estándar IRAM (0.35 / 0.18 / 0.22)": ("Standard ISO (0.35 / 0.18 / 0.22)", "Padrão ISO (0.35 / 0.18 / 0.22)", "Standard ISO (0.35 / 0.18 / 0.22)", "Standard ISO (0.35 / 0.18 / 0.22)", "Standard ISO (0.35 / 0.18 / 0.22)", "标准 ISO (0.35 / 0.18 / 0.22)", "標準 ISO (0.35 / 0.18 / 0.22)"),
    "Fino técnico (0.25 / 0.13 / 0.15)": ("Fine Technical (0.25 / 0.13 / 0.15)", "Fino Técnico (0.25 / 0.13 / 0.15)", "Fein Technisch (0.25 / 0.13 / 0.15)", "Fin Technique (0.25 / 0.13 / 0.15)", "Fine Tecnico (0.25 / 0.13 / 0.15)", "精细工程线 (0.25 / 0.13 / 0.15)", "細線テクニカル (0.25 / 0.13 / 0.15)"),
    "Grueso / Póster (0.50 / 0.25 / 0.30)": ("Bold / Poster (0.50 / 0.25 / 0.30)", "Grosso / Pôster (0.50 / 0.25 / 0.30)", "Stark / Poster (0.50 / 0.25 / 0.30)", "Épais / Poster (0.50 / 0.25 / 0.30)", "Spesso / Poster (0.50 / 0.25 / 0.30)", "粗线 / 海报 (0.50 / 0.25 / 0.30)", "太線 / ポスター (0.50 / 0.25 / 0.30)"),
    "Personalizado": ("Custom", "Personalizado", "Benutzerdefiniert", "Personnalisé", "Personalizzato", "自定义", "カスタム"),
    "Blanco Técnico (impresión)": ("Technical White (Print)", "Branco Técnico (Impressão)", "Technisches Weiß (Druck)", "Blanc Technique (Impression)", "Bianco Tecnico (Stampa)", "工程白底 (打印)", "テクニカル白 (印刷用)"),
    "Blueprint Clásico (azul)": ("Classic Blueprint (Blue)", "Blueprint Clássico (Azul)", "Klassische Blaupause", "Blueprint Classique (Bleu)", "Blueprint Classico (Blu)", "经典蓝图 (蓝色)", "クラシック青図 (ブルー)"),
    "CAD Oscuro": ("Dark CAD", "CAD Escuro", "Dunkles CAD", "CAD Sombre", "CAD Scuro", "深色 CAD", "ダーク CAD"),
    "Estilógrafo (blanco y negro)": ("Technical Pen (B&W)", "Caneta Técnica (P&B)", "Tuschezeichner (S/W)", "Stylo Technique (N&B)", "Stilografo (Bianco e Nero)", "针管笔（黑白）", "製図ペン（白黒）"),
    "Encabezado superior de mosaico": ("Top mosaic header", "Cabeçalho superior do mosaico", "Obere Mosaik-Kopfzeile", "En-tête supérieur de mosaïque", "Intestazione superiore mosaico", "顶部拼接页眉", "上部モザイクヘッダー"),
    "Cruces de registro (+) en mosaico": ("Mosaic registration crosses (+)", "Cruzes de registro (+) no mosaico", "Mosaik-Passermarken (+)", "Croix de repère (+) mosaïque", "Croci di registro (+) mosaico", "拼接套准十字 (+)", "モザイク位置合わせ十字 (+)"),
    "Indicar grilla (2×1) en rótulo": ("Show tile grid (2×1) in title block", "Mostrar grade (2×1) na legenda", "Raster (2×1) im Schriftfeld zeigen", "Afficher grille (2×1) dans cartouche", "Mostra griglia (2×1) nel cartiglio", "在标题栏显示拼接网格 (2×1)", "表題欄にタイル格子 (2×1) を表示"),
    # ---- v2.0.0 Start Page / Quick Menu / Quick Explode / Help / Hotkeys / Compare / BOM (all 8 langs) ----
    "← Volver a Inicio": ("← Back to Start Page", "← Voltar ao Início", "← Zur Startseite", "← Retour à l'accueil", "← Torna alla Home", "← 返回主页", "← ホームに戻る"),
    "Abrir archivo / proyecto...": ("Open file / project...", "Abrir arquivo / projeto...", "Datei / Projekt öffnen...", "Ouvrir fichier / projet...", "Apri file / progetto...", "打开文件 / 项目...", "ファイル / プロジェクトを開く..."),
    "Imprimir 1:1...": ("Print 1:1...", "Imprimir 1:1...", "1:1 drucken...", "Imprimer 1:1...", "Stampa 1:1...", "1:1 打印...", "1:1 印刷..."),
    "Ajustes...": ("Settings...", "Configurações...", "Einstellungen...", "Paramètres...", "Impostazioni...", "设置...", "設定..."),
    "Acerca de...": ("About...", "Sobre...", "Über...", "À propos...", "Informazioni...", "关于...", "バージョン情報..."),
    "Explotar ▾": ("Explode ▾", "Explodir ▾", "Explodieren ▾", "Éclater ▾", "Esplodi ▾", "爆炸视图 ▾", "分解 ▾"),
    "Vista Explotada": ("Exploded View", "Vista Explodida", "Explosionsansicht", "Vue éclatée", "Vista esplosa", "爆炸视图", "分解図"),
    "Restaurar (100%)": ("Reset (100%)", "Restaurar (100%)", "Zurücksetzen (100%)", "Réinitialiser (100%)", "Ripristina (100%)", "重置 (100%)", "リセット (100%)"),
    "Menú principal / Volver a Inicio": ("Main menu / Back to Start Page", "Menu principal / Voltar ao Início", "Hauptmenü / Zur Startseite", "Menu principal / Retour à l'accueil", "Menu principale / Torna alla Home", "主菜单 / 返回主页", "メインメニュー / ホームに戻る"),
    "Control flotante rápido de Vista Explotada (activar, separación % y reset)": ("Quick floating Exploded View control (toggle, separation % & reset)", "Controle flutuante rápido de Vista Explodida", "Schnelle Explosionsansicht-Steuerung", "Contrôle flottant rapide de Vue éclatée", "Controllo rapido Vista esplosa", "爆炸视图快速浮动控制", "分解図クイックコントロール"),
    "Ayuda y Acerca de Cota3D": ("Help & About Cota3D", "Ajuda e Sobre o Cota3D", "Hilfe & Über Cota3D", "Aide et À propos de Cota3D", "Aiuto e Informazioni su Cota3D", "帮助与关于 Cota3D", "ヘルプと Cota3D について"),
    "Guía completa": ("Complete Guide", "Guia completo", "Vollständige Anleitung", "Guide complet", "Guida completa", "完整指南", "完全ガイド"),
    "Controles y Atajos": ("Controls & Shortcuts", "Controles e Atalhos", "Steuerung & Kürzel", "Contrôles et Raccourcis", "Controlli e Scorciatoie", "控制与快捷键", "操作とショートカット"),
    "Acerca de": ("About", "Sobre", "Über", "À propos", "Informazioni", "关于", "バージョン情報"),
    "Cerrar": ("Close", "Fechar", "Schließen", "Fermer", "Chiudi", "关闭", "閉じる"),
    "Categoría": ("Category", "Categoria", "Kategorie", "Catégorie", "Categoria", "分类", "カテゴリ"),
    "Acción": ("Action", "Ação", "Aktion", "Action", "Azione", "操作", "操作"),
    "Atajo": ("Shortcut", "Atalho", "Kürzel", "Raccourci", "Scorciatoia", "快捷键", "ショートカット"),
    "Atajo actual": ("Current shortcut", "Atalho atual", "Aktuelles Kürzel", "Raccourci actuel", "Scorciatoia attuale", "当前快捷键", "現在のショートカット"),
    "Fábrica": ("Default", "Padrão", "Standard", "Par défaut", "Predefinito", "默认", "既定"),
    "Archivo": ("File", "Arquivo", "Datei", "Fichier", "File", "文件", "ファイル"),
    "Pestañas y Comparar": ("Tabs & Compare", "Abas e Comparação", "Tabs & Vergleichen", "Onglets et Comparer", "Schede e Confronta", "标签与对比", "タブと比較"),
    "Vista y Lienzo": ("View & Canvas", "Visualização e Tela", "Ansicht & Zeichenfläche", "Vue et Canevas", "Vista e Area disegno", "视图与画布", "表示とキャンバス"),
    "Acotación": ("Dimensioning", "Cotagem", "Bemaßung", "Cotation", "Quotatura", "尺寸标注", "寸法記入"),
    "Edición": ("Editing", "Edição", "Bearbeitung", "Édition", "Modifica", "编辑", "編集"),
    "Interfaz": ("Interface", "Interface", "Oberfläche", "Interface", "Interfaccia", "界面", "インターフェース"),
    "Pieza / Descripción": ("Part / Description", "Peça / Descrição", "Teil / Beschreibung", "Pièce / Description", "Parte / Descrizione", "零件 / 描述", "部品 / 説明"),
    "Cant.": ("Qty.", "Qtd.", "Menge", "Qté", "Qtà", "数量", "数量"),
    "Medida / Propiedad": ("Measurement / Property", "Medida / Propriedade", "Maß / Eigenschaft", "Mesure / Propriété", "Misura / Proprietà", "测量 / 属性", "測定 / プロパティ"),
    "Pestaña A (Activa)": ("Tab A (Active)", "Aba A (Ativa)", "Tab A (Aktiv)", "Onglet A (Actif)", "Scheda A (Attiva)", "标签 A（当前）", "タブ A（アクティブ）"),
    "Pestaña B (Comparada)": ("Tab B (Compared)", "Aba B (Comparada)", "Tab B (Verglichen)", "Onglet B (Comparé)", "Scheda B (Confrontata)", "标签 B（对比）", "タブ B（比較）"),
    "Diferencia (B − A)": ("Difference (B − A)", "Diferença (B − A)", "Differenz (B − A)", "Différence (B − A)", "Differenza (B − A)", "差值 (B − A)", "差分 (B − A)"),
    "COMPARATIVA DE DIMENSIONES Y COTAS": ("DIMENSIONS & MEASUREMENTS COMPARISON", "COMPARATIVO DE DIMENSÕES E COTAS", "ABMESSUNGS- & MASSVERGLEICH", "COMPARAISON DES DIMENSIONS ET COTES", "CONFRONTO DIMENSIONI E QUOTE", "尺寸与标注对比", "寸法・測定値の比較"),
    "Filtrar atajo o acción (ej: zoom, comparar, pdf, Ctrl+P, pestaña)...": ("Filter shortcut or action (e.g. zoom, compare, pdf, Ctrl+P, tab)...", "Filtrar atalho ou ação (ex.: zoom, comparar, pdf, Ctrl+P, aba)...", "Kürzel oder Aktion filtern (z. B. Zoom, PDF, Strg+P)...", "Filtrer raccourci ou action (ex. zoom, comparer, pdf, Ctrl+P)...", "Filtra scorciatoia o azione (es. zoom, confronta, pdf, Ctrl+P)...", "筛选快捷键或操作（如 zoom、pdf、Ctrl+P）...", "ショートカットや操作を検索（例: zoom, pdf, Ctrl+P）..."),
    "Clic medio (rueda): restaurar valor de fábrica": ("Middle-click (wheel): reset to factory default", "Clique do meio (roda): restaurar padrão de fábrica", "Mittelklick (Mausrad): auf Werkseinstellung zurücksetzen", "Clic milieu (molette) : réinitialiser par défaut", "Clic centrale (rotella): ripristina predefinito", "中键（滚轮）：恢复出厂默认", "中クリック（ホイール）：既定値にリセット"),
    "↻ Buscar actualizaciones": ("↻ Check for updates", "↻ Buscar atualizações", "↻ Nach Updates suchen", "↻ Rechercher des mises à jour", "↻ Controlla aggiornamenti", "↻ 检查更新", "↻ アップデートを確認"),
    "⚙ Personalizar atajos en Ajustes...": ("⚙ Customize shortcuts in Settings...", "⚙ Personalizar atalhos nas Configurações...", "⚙ Kürzel in Einstellungen anpassen...", "⚙ Personnaliser les raccourcis dans Paramètres...", "⚙ Personalizza scorciatoie in Impostazioni...", "⚙ 在设置中自定义快捷键...", "⚙ 設定でショートカットをカスタマイズ..."),
    "⚙ Diagnóstico, Logs y Respaldo en Ajustes...": ("⚙ Diagnostics, Logs & Backup in Settings...", "⚙ Diagnóstico, Logs e Backup nas Configurações...", "⚙ Diagnose, Logs & Backup in Einstellungen...", "⚙ Diagnostic, Journaux et Sauvegarde...", "⚙ Diagnostica, Log e Backup...", "⚙ 诊断、日志与备份...", "⚙ 診断・ログ・バックアップ..."),
    "Abrir modelo 3D o proyecto (.cota3d)": ("Open 3D model or project (.cota3d)", "Abrir modelo 3D ou projeto (.cota3d)", "3D-Modell oder Projekt öffnen (.cota3d)", "Ouvrir modèle 3D ou projet (.cota3d)", "Apri modello 3D o progetto (.cota3d)", "打开 3D 模型或项目 (.cota3d)", "3D モデルまたはプロジェクトを開く (.cota3d)"),
    "Guardar proyecto (.cota3d)": ("Save project (.cota3d)", "Salvar projeto (.cota3d)", "Projekt speichern (.cota3d)", "Enregistrer le projet (.cota3d)", "Salva progetto (.cota3d)", "保存项目 (.cota3d)", "プロジェクトを保存 (.cota3d)"),
    "Guardar proyecto como...": ("Save project as...", "Salvar projeto como...", "Projekt speichern unter...", "Enregistrer le projet sous...", "Salva progetto come...", "项目另存为...", "名前を付けてプロジェクトを保存..."),
    "Imprimir plano 1:1": ("Print 1:1 blueprint", "Imprimir desenho 1:1", "1:1 Zeichnung drucken", "Imprimer le plan 1:1", "Stampa tavola 1:1", "打印 1:1 工程图", "1:1 図面を印刷"),
    "Exportar PDF vectorial 1:1": ("Export 1:1 Vector PDF", "Exportar PDF vetorial 1:1", "1:1 Vektor-PDF exportieren", "Exporter PDF vectoriel 1:1", "Esporta PDF vettoriale 1:1", "导出 1:1 矢量 PDF", "1:1 ベクター PDF を出力"),
    "Exportar PNG 300 DPI": ("Export 300 DPI PNG", "Exportar PNG 300 DPI", "PNG 300 DPI exportieren", "Exporter PNG 300 DPI", "Esporta PNG 300 DPI", "导出 300 DPI PNG", "300 DPI PNG を出力"),
    "Exportar SVG (hoja actual)": ("Export SVG (current sheet)", "Exportar SVG (folha atual)", "SVG exportieren (aktuelles Blatt)", "Exporter SVG (feuille actuelle)", "Esporta SVG (foglio corrente)", "导出 SVG（当前页）", "SVG を出力（現在のシート）"),
    "Exportar DXF 1:1 con capas (CAD/CNC)": ("Export 1:1 Layered DXF (CAD/CNC)", "Exportar DXF 1:1 com camadas (CAD/CNC)", "1:1 Ebenen-DXF exportieren (CAD/CNC)", "Exporter DXF 1:1 avec calques (CAD/CNC)", "Esporta DXF 1:1 a layer (CAD/CNC)", "导出 1:1 分层 DXF (CAD/CNC)", "1:1 レイヤー DXF を出力 (CAD/CNC)"),
    "Buscar propiedad en el panel (Ctrl+F)": ("Search property in panel (Ctrl+F)", "Buscar propriedade no painel (Ctrl+F)", "Eigenschaft im Panel suchen (Strg+F)", "Rechercher une propriété (Ctrl+F)", "Cerca proprietà nel pannello (Ctrl+F)", "搜索属性面板 (Ctrl+F)", "プロパティを検索 (Ctrl+F)"),
    "Restaurar todos los parámetros a valores de fábrica": ("Reset all parameters to factory defaults", "Restaurar todos os parâmetros ao padrão", "Alle Parameter auf Werkseinstellungen zurücksetzen", "Réinitialiser tous les paramètres par défaut", "Ripristina tutti i parametri predefiniti", "将所有参数恢复为出厂默认值", "すべてのパラメータを既定値に戻す"),
    "Ocultar panel lateral (Ctrl+B)": ("Hide sidebar panel (Ctrl+B)", "Ocultar painel lateral (Ctrl+B)", "Seitenleiste ausblenden (Strg+B)", "Masquer le panneau latéral (Ctrl+B)", "Nascondi pannello laterale (Ctrl+B)", "隐藏侧边栏 (Ctrl+B)", "サイドパネルを隠す (Ctrl+B)"),
    "Alternar entre vista Mosaico completo y Hoja individual": ("Toggle between full Mosaic and Single-Sheet view", "Alternar entre Mosaico completo e Folha única", "Zwischen Mosaik- und Einzelblattansicht wechseln", "Basculer entre vue Mosaïque et Feuille unique", "Alterna tra vista Mosaico e Foglio singolo", "在完整拼接视图与单页视图间切换", "モザイク表示と単一シート表示を切り替え"),
    "Mostrar u ocultar el panel derecho de cotas manuales": ("Show or hide right Manual Dimensions panel", "Mostrar ou ocultar painel direito de cotas manuais", "Rechtes Panel für manuelle Maße ein-/ausblenden", "Afficher ou masquer le panneau des cotes manuelles", "Mostra o nascondi pannello quote manuali", "显示或隐藏右侧手动标注面板", "右側の手動寸法パネルを表示/非表示"),
    "Nueva pestaña vacía (Ctrl+T)": ("New empty tab (Ctrl+T)", "Nova aba vazia (Ctrl+T)", "Neuer leerer Tab (Strg+T)", "Nouvel onglet vide (Ctrl+T)", "Nuova scheda vuota (Ctrl+T)", "新建空白标签页 (Ctrl+T)", "新しい空のタブ (Ctrl+T)"),
    "Archivo no encontrado": ("File not found", "Arquivo não encontrado", "Datei nicht gefunden", "Fichier introuvable", "File non trovato", "找不到文件", "ファイルが見つかりません"),
    # ---- v2.1.0 Drafting Office (ISO 5457 / Tolerances / Ra / Detail View / Mass) ----
    "Marco con coordenadas (ISO 5457 / IRAM 4504)": ("Reference grid frame (ISO 5457 / IRAM 4504)", "Moldura com coordenadas (ISO 5457)", "Referenzraster-Rahmen (ISO 5457)", "Cadre à coordonnées (ISO 5457)", "Riquadro con coordinate (ISO 5457)", "参考坐标边框 (ISO 5457)", "基準グリッド枠 (ISO 5457)"),
    "Margen de archivado (25 mm izq.)": ("Binding margin (25 mm left)", "Margem de encadernação (25 mm esq.)", "Heftrand (25 mm links)", "Marge de reliure (25 mm gauche)", "Margine di rilegatura (25 mm sx)", "装订边距（左 25 mm）", "綴じ代マージン（左 25 mm）"),
    "Tolerancia general:": ("General tolerance:", "Tolerância geral:", "Allgemeintoleranz:", "Tolérance générale :", "Tolleranza generale:", "一般公差：", "一般公差："),
    "Masa estimada (material):": ("Estimated mass (material):", "Massa estimada (material):", "Geschätzte Masse (Material):", "Masse estimée (matériau) :", "Massa stimata (materiale):", "估算质量（材料）：", "推定質量（材質）："),
    "Detalle": ("Detail", "Detalhe", "Detail", "Détail", "Dettaglio", "局部放大", "詳細図"),
    "Tolerancia (±)...": ("Tolerance (±)...", "Tolerância (±)...", "Toleranz (±)...", "Tolérance (±)...", "Tolleranza (±)...", "公差 (±)...", "公差 (±)..."),
    "Milímetros (mm)": ("Millimeters (mm)", "Milímetros (mm)", "Millimeter (mm)", "Millimètres (mm)", "Millimetri (mm)", "毫米 (mm)", "ミリメートル (mm)"),
    "Centímetros (cm)": ("Centimeters (cm)", "Centímetros (cm)", "Zentimeter (cm)", "Centimètres (cm)", "Centimetri (cm)", "厘米 (cm)", "センチメートル (cm)"),
    "Metros (m)": ("Meters (m)", "Metros (m)", "Meter (m)", "Mètres (m)", "Metri (m)", "米 (m)", "メートル (m)"),
    "Pulgadas (in)": ("Inches (in)", "Polegadas (in)", "Zoll (in)", "Pouces (in)", "Pollici (in)", "英寸 (in)", "インチ (in)"),
    "Z-up (CAD / Impresión 3D)": ("Z-up (CAD / 3D Printing)", "Z-up (CAD / Impressão 3D)", "Z-up (CAD / 3D-Druck)", "Z-up (CAD / Impression 3D)", "Z-up (CAD / Stampa 3D)", "Z 轴朝上 (CAD / 3D打印)", "Z-up (CAD / 3Dプリント)"),
    "Y-up (Blender / OBJ)": ("Y-up (Blender / OBJ)", "Y-up (Blender / OBJ)", "Y-up (Blender / OBJ)", "Y-up (Blender / OBJ)", "Y-up (Blender / OBJ)", "Y 轴朝上 (Blender / OBJ)", "Y-up (Blender / OBJ)"),
    "Tecnico Fino (IRAM 4503)": ("Tecnico Regular (Technical)", "Tecnico Fino (Técnica)", "Tecnico Normal (DIN/ISO)", "Tecnico Fin (Technique)", "Tecnico Fine (Tecnica)", "Tecnico 细体 (工程字体)", "Tecnico 細字 (技術書体)"),
    "Tecnico Fino Inclinado (IRAM 75°)": ("Tecnico Italic (75°)", "Tecnico Itálico (75°)", "Tecnico Kursiv (75°)", "Tecnico Italique (75°)", "Tecnico Corsivo (75°)", "Tecnico 斜体 (75°)", "Tecnico 斜体 (75°)"),
    "Tecnico Grueso (Negrita)": ("Tecnico Bold", "Tecnico Negrito", "Tecnico Fett", "Tecnico Gras", "Tecnico Grassetto", "Tecnico 粗体", "Tecnico 太字"),
    "Tecnico Grueso Inclinado": ("Tecnico Bold Italic", "Tecnico Negrito Itálico", "Tecnico Fett Kursiv", "Tecnico Gras Italique", "Tecnico Grassetto Corsivo", "Tecnico 粗斜体", "Tecnico 太字斜体"),
    "Monoespaciada (Consolas)": ("Monospace (Consolas)", "Monoespaçada (Consolas)", "Festbreite (Consolas)", "Chasse fixe (Consolas)", "Monospazio (Consolas)", "等宽字体 (Consolas)", "等幅フォント (Consolas)"),

    # ---- SettingsDialog (all 6 pages) ----
    "Ajustes y Configuración — Cota3D": ("Settings & Preferences — Cota3D", "Configurações — Cota3D", "Einstellungen — Cota3D", "Paramètres — Cota3D", "Impostazioni — Cota3D", "设置与偏好 — Cota3D", "設定 — Cota3D"),
    "⚙  General e Interfaz": ("⚙  General & Interface", "⚙  Geral e Interface", "⚙  Allgemein & Oberfläche", "⚙  Général et Interface", "⚙  Generale e Interfaccia", "⚙  常规与界面", "⚙  一般・インターフェース"),
    "🖱  Usabilidad y Lienzo": ("🖱  Usability & Canvas", "🖱  Usabilidade e Tela", "🖱  Bedienung & Zeichenfläche", "🖱  Ergonomie et Canevas", "🖱  Usabilità e Tela", "🖱  交互与画布", "🖱  操作性・キャンバス"),
    "⌨  Atajos de teclado": ("⌨  Keyboard Shortcuts", "⌨  Atalhos de Teclado", "⌨  Tastenkürzel", "⌨  Raccourcis clavier", "⌨  Scorciatoie tastiera", "⌨  快捷键", "⌨  ショートカット"),
    "📐  Predeterminados": ("📐  Work Defaults", "📐  Padrões de Projeto", "📐  Standardwerte", "📐  Valeurs par défaut", "📐  Predefiniti", "📐  默认参数", "📐  既定値"),
    "⚡  Rendimiento y 3D": ("⚡  Performance & 3D", "⚡  Desempenho e 3D", "⚡  Leistung & 3D", "⚡  Performances et 3D", "⚡  Prestazioni e 3D", "⚡  性能与 3D", "⚡  パフォーマンス・3D"),
    "🛠  Diagnóstico y Respaldo": ("🛠  Diagnostics & Backup", "🛠  Diagnóstico e Backup", "🛠  Diagnose & Sicherung", "🛠  Diagnostic et Sauvegarde", "🛠  Diagnostica e Backup", "🛠  诊断与备份", "🛠  診断・バックアップ"),
    "Apariencia e Idioma": ("Appearance & Language", "Aparência e Idioma", "Darstellung & Sprache", "Apparence et Langue", "Aspetto e Lingua", "外观与语言", "外観と言語"),
    "Inicio, Sesión y Confirmaciones": ("Startup, Session & Confirmations", "Inicialização, Sessão e Confirmações", "Start, Sitzung & Bestätigungen", "Démarrage, Session et Confirmations", "Avvio, Sessione e Conferme", "启动、会话与确认", "起動・セッション・確認"),
    "Autoguardado por Pestaña (estilo Blender)": ("Per-Tab Autosave (Blender-style)", "Salvamento Automático por Aba", "Automatisches Speichern pro Tab", "Sauvegarde auto par onglet", "Salvataggio automatico per scheda", "按标签页自动保存", "タブ別自動保存"),
    "Navegación y Panel Lateral": ("Navigation & Sidebar", "Navegação e Painel Lateral", "Navigation & Seitenleiste", "Navigation et Panneau latéral", "Navigazione e Barra laterale", "导航与侧边栏", "ナビゲーション・サイドバー"),
    "Acotación e Imán OSNAP": ("Dimensioning & OSNAP Magnet", "Cotagem e Snap de Objeto (OSNAP)", "Bemaßung & OSNAP-Fang", "Cotation et Aimant OSNAP", "Quotatura e Magnete OSNAP", "标注与 OSNAP 捕捉", "寸法・OSNAP スナップ"),
    "Valores iniciales para proyectos nuevos y nuevas pestañas": ("Defaults for new projects and tabs", "Padrões para novos projetos e abas", "Standardwerte für neue Projekte und Tabs", "Valeurs par défaut pour nouveaux projets", "Valori iniziali per nuovi progetti e schede", "新项目与新标签页默认值", "新規プロジェクト・タブの既定値"),
    "Caché y Calidad de Vista Previa (Exportar PDF/PNG siempre al máximo)": ("Cache & Preview Quality (PDF/PNG export is always full quality)", "Cache e Qualidade de Prévia (PDF/PNG sempre no máximo)", "Cache & Vorschauqualität (PDF/PNG-Export immer maximal)", "Cache et Qualité d'aperçu (PDF/PNG toujours au maximum)", "Cache e Qualità Anteprima (PDF/PNG sempre al massimo)", "缓存与预览质量 (PDF/PNG 始终最高质量导出)", "キャッシュとプレビュー品質 (PDF/PNG は常に最高品質)"),
    "Protección con Modelos Grandes y Mallas 3D": ("Large Model & 3D Mesh Protection", "Proteção para Modelos Grandes e Malhas 3D", "Schutz für große Modelle & 3D-Netze", "Protection modèles lourds et maillages 3D", "Protezione Modelli Grandi e Mesh 3D", "大模型与 3D 网格保护", "大規模モデル・3Dメッシュ保護"),
    "Registros de Diagnóstico (carpeta logs/)": ("Diagnostic Logs (logs/ folder)", "Logs de Diagnóstico (pasta logs/)", "Diagnoseprotokolle (Ordner logs/)", "Journaux de diagnostic (dossier logs/)", "Log di Diagnostica (cartella logs/)", "诊断日志 (logs/ 文件夹)", "診断ログ (logs/ フォルダ)"),
    "Respaldo y Restablecimiento": ("Backup & Reset", "Backup e Restauração", "Sicherung & Zurücksetzen", "Sauvegarde et Réinitialisation", "Backup e Ripristino", "备份与重置", "バックアップとリセット"),
    "Tema visual:": ("Visual theme:", "Tema visual:", "Design-Theme:", "Thème visuel :", "Tema visivo:", "界面主题:", "外観テーマ:"),
    "Oscuro": ("Dark", "Escuro", "Dunkel", "Sombre", "Scuro", "深色", "ダーク"),
    "Claro": ("Light", "Claro", "Hell", "Clair", "Chiaro", "浅色", "ライト"),
    "Seguir sistema operativo": ("Follow OS", "Seguir sistema", "System folgen", "Suivre le système", "Segui sistema", "跟随系统", "OS に従う"),
    "Modo compacto de interfaz (espaciado reducido para pantallas chicas)": ("Compact UI mode (tighter spacing for smaller screens)", "Modo compacto de interface (para telas menores)", "Kompakter Modus (für kleinere Bildschirme)", "Mode d'interface compact (écrans réduits)", "Modalità interfaccia compatta (schermi piccoli)", "紧凑界面模式 (适合小屏幕)", "コンパクトUIモード (小画面向け)"),
    "Recordar tamaño y posición de la ventana al iniciar": ("Remember window size and position on startup", "Lembrar tamanho e posição da janela", "Fenstergröße und -position merken", "Mémoriser taille et position de la fenêtre", "Ricorda dimensione e posizione finestra", "启动时记住窗口大小和位置", "起動時にウィンドウサイズと位置を復元"),
    "Recordar última carpeta abierta": ("Remember last opened folder", "Lembrar última pasta aberta", "Zuletzt geöffneten Ordner merken", "Mémoriser le dernier dossier ouvert", "Ricorda ultima cartella aperta", "记住上次打开的文件夹", "最後に開いたフォルダを記憶"),
    "Pedir confirmación al cerrar si hay cotas manuales cargadas": ("Confirm before closing when manual dimensions exist", "Confirmar ao fechar se houver cotas manuais", "Beim Schließen bestätigen, wenn manuelle Maße vorhanden sind", "Confirmer à la fermeture si des cotes manuelles existent", "Chiedi conferma alla chiusura se ci sono quote manuali", "存在手动标注时关闭前确认", "手動寸法がある場合は終了前に確認"),
    "Pedir confirmación antes de restaurar todos los parámetros a fábrica": ("Confirm before resetting all parameters to factory defaults", "Confirmar antes de restaurar tudo ao padrão de fábrica", "Vor dem Zurücksetzen aller Parameter bestätigen", "Confirmer avant de réinitialiser tous les paramètres", "Chiedi conferma prima di ripristinare tutti i parametri", "重置全部参数前请求确认", "全パラメータの初期化前に確認"),
    "Buscar actualizaciones automáticamente al iniciar": ("Check for updates automatically on startup", "Verificar atualizações automaticamente ao iniciar", "Beim Start automatisch nach Updates suchen", "Vérifier les mises à jour au démarrage", "Controlla automaticamente gli aggiornamenti all'avvio", "启动时自动检查更新", "起動時にアップデートを自動確認"),
    "Activar autoguardado automático de planos (.cota3d)": ("Enable automatic blueprint autosave (.cota3d)", "Ativar salvamento automático (.cota3d)", "Automatisches Speichern aktivieren (.cota3d)", "Activer la sauvegarde automatique (.cota3d)", "Attiva salvataggio automatico (.cota3d)", "启用图纸自动保存 (.cota3d)", "自動保存を有効化 (.cota3d)"),
    "Intervalo de autoguardado:": ("Autosave interval:", "Intervalo de salvamento:", "Speicherintervall:", "Intervalle de sauvegarde :", "Intervallo salvataggio:", "自动保存间隔:", "自動保存間隔:"),
    "Guardar también directo sobre el archivo .cota3d ya guardado": ("Also overwrite already-saved .cota3d project file", "Sobrescrever também o arquivo .cota3d já salvo", "Bereits gespeicherte .cota3d-Datei ebenfalls überschreiben", "Écraser aussi le fichier .cota3d déjà enregistré", "Sovrascrivi anche il file .cota3d già salvato", "同时覆盖已保存的 .cota3d 项目文件", "保存済みの .cota3d ファイルも上書き"),
    "Respaldo automático:": ("Automatic backup:", "Backup automático:", "Automatische Sicherung:", "Sauvegarde auto :", "Backup automatico:", "自动备份:", "自動バックアップ:"),
    "Abrir carpeta autosave/": ("Open autosave/ folder", "Abrir pasta autosave/", "Ordner autosave/ öffnen", "Ouvrir dossier autosave/", "Apri cartella autosave/", "打开 autosave/ 文件夹", "autosave/ フォルダを開く"),
    "Sensibilidad de rueda (zoom):": ("Scroll wheel zoom sensitivity:", "Sensibilidade do zoom:", "Mausrad-Zoom-Empfindlichkeit:", "Sensibilité du zoom :", "Sensibilità zoom rotella:", "滚轮缩放灵敏度:", "ホイールズーム感度:"),
    "Invertir dirección de la rueda para acercar/alejar": ("Invert scroll wheel zoom direction", "Inverter direção do zoom", "Zoom-Richtung des Mausrads umkehren", "Inverser le sens du zoom", "Inverti direzione zoom", "反转滚轮缩放方向", "ズーム方向を反転"),
    "Botón de paneo en lienzo:": ("Canvas pan button:", "Botão de pan na tela:", "Schwenk-Taste:", "Bouton de panoramique :", "Pulsante pan:", "画布平移按键:", "パン操作ボタン:"),
    "Clic izquierdo o medio (predeterminado)": ("Left or middle click (default)", "Clique esquerdo ou do meio (padrão)", "Links- oder Mittelklick (Standard)", "Clic gauche ou milieu (par défaut)", "Clic sinistro o centrale (predefinito)", "左键或中键 (默认)", "左または中クリック (既定)"),
    "Solo clic medio (rueda)": ("Middle click only (wheel)", "Apenas clique do meio", "Nur Mittelklick (Rad)", "Clic milieu uniquement", "Solo clic centrale", "仅中键 (滚轮)", "中クリックのみ"),
    "Clic derecho o medio": ("Right or middle click", "Clique direito ou do meio", "Rechts- oder Mittelklick", "Clic droit ou milieu", "Clic destro o centrale", "右键或中键", "右または中クリック"),
    "Clic medio (rueda) sobre parámetro del panel restaura a fábrica": ("Middle-click on any sidebar parameter resets it to default", "Clique do meio (roda) em um parâmetro do painel restaura o padrão de fábrica", "Mittelklick auf Parameter setzt auf Standard zurück", "Clic milieu sur un paramètre le réinitialise", "Clic centrale su un parametro lo ripristina", "中键点击侧栏参数恢复默认值", "サイドバー項目の中クリックで既定値に戻す"),
    "Proteger controles del panel lateral contra rueda accidental al scrollear": ("Protect sidebar controls from accidental scroll-wheel changes", "Proteger controles laterais contra rolagem acidental", "Seitenleisten-Steuerelemente vor versehentlichem Scrollen schützen", "Protéger les contrôles latéraux de la molette", "Proteggi controlli laterali dallo scorrimento accidentale", "防止滚动时误改侧边栏数值", "スクロール時の誤操作からサイドバーを保護"),
    "Radio de captura OSNAP:": ("OSNAP capture radius:", "Raio de captura OSNAP:", "OSNAP-Fangradius:", "Rayon de capture OSNAP :", "Raggio cattura OSNAP:", "OSNAP 捕捉半径:", "OSNAP スナップ半径:"),
    "Imán OSNAP siempre activo en Acotar (mantener Ctrl para suspender)": ("Keep OSNAP always on when dimensioning (hold Ctrl to pause)", "Manter OSNAP sempre ativo ao cotar (segure Ctrl para pausar)", "OSNAP beim Bemaßen immer aktiv (Strg zum Pausieren)", "OSNAP toujours actif en cotation (Ctrl pour suspendre)", "Mantieni OSNAP sempre attivo (tieni Ctrl per sospendere)", "标注时始终开启 OSNAP (按住 Ctrl 临时暂停)", "寸法時に OSNAP を常時有効 (Ctrl で一時解除)"),
    "Precisión de cotas:": ("Dimension precision:", "Precisão das cotas:", "Maßgenauigkeit:", "Précision des cotes :", "Precisione quote:", "标注小数位数:", "寸法精度:"),
    "0 decimales (ej. 32 mm)": ("0 decimals (e.g. 32 mm)", "0 decimais (ex. 32 mm)", "0 Dezimalstellen (z. B. 32 mm)", "0 décimale (ex. 32 mm)", "0 decimali (es. 32 mm)", "0 位小数 (如 32 mm)", "小数 0 桁 (例: 32 mm)"),
    "1 decimal (ej. 32.0 mm)": ("1 decimal (e.g. 32.0 mm)", "1 decimal (ex. 32.0 mm)", "1 Dezimalstelle (z. B. 32.0 mm)", "1 décimale (ex. 32.0 mm)", "1 decimale (es. 32.0 mm)", "1 位小数 (如 32.0 mm)", "小数 1 桁 (例: 32.0 mm)"),
    "2 decimales (ej. 32.00 mm — estándar)": ("2 decimals (e.g. 32.00 mm — standard)", "2 decimais (ex. 32.00 mm — padrão)", "2 Dezimalstellen (z. B. 32.00 mm — Standard)", "2 décimales (ex. 32.00 mm — standard)", "2 decimali (es. 32.00 mm — standard)", "2 位小数 (如 32.00 mm — 标准)", "小数 2 桁 (例: 32.00 mm — 標準)"),
    "3 decimales (ej. 32.000 mm)": ("3 decimals (e.g. 32.000 mm)", "3 decimais (ex. 32.000 mm)", "3 Dezimalstellen (z. B. 32.000 mm)", "3 décimales (ex. 32.000 mm)", "3 decimali (es. 32.000 mm)", "3 位小数 (如 32.000 mm)", "小数 3 桁 (例: 32.000 mm)"),
    "Hacé doble clic sobre cualquier acción para editar su combinación de teclas (o usá los botones inferiores):": ("Double-click any action to edit its shortcut (or use the buttons below):", "Clique duas vezes em qualquer ação para editar seu atalho:", "Doppelklicken Sie auf eine Aktion, um das Tastenkürzel zu ändern:", "Double-cliquez sur une action pour modifier son raccourci :", "Fai doppio clic su un'azione per modificare la scorciatoia:", "双击任意操作以编辑快捷键 (或使用下方按钮):", "任意の操作をダブルクリックしてショートカットを編集:"),
    "Editar atajo...": ("Edit shortcut...", "Editar atalho...", "Kürzel bearbeiten...", "Modifier raccourci...", "Modifica scorciatoia...", "编辑快捷键...", "ショートカット編集..."),
    "Quitar atajo": ("Clear shortcut", "Remover atalho", "Kürzel entfernen", "Effacer raccourci", "Rimuovi scorciatoia", "清除快捷键", "ショートカット解除"),
    "↺ Restaurar seleccionado": ("↺ Reset selected", "↺ Restaurar selecionado", "↺ Auswahl zurücksetzen", "↺ Réinitialiser sélection", "↺ Ripristina selezionato", "↺ 重置选中项", "↺ 選択項目をリセット"),
    "↺ Restaurar todos a fábrica": ("↺ Reset all to defaults", "↺ Restaurar todos ao padrão", "↺ Alle zurücksetzen", "↺ Tout réinitialiser", "↺ Ripristina tutto", "↺ 全部恢复默认", "↺ すべて初期化"),
    "Norma de proyección:": ("Projection standard:", "Norma de projeção:", "Projektionsnorm:", "Norme de projection :", "Norma di proiezione:", "投影标准:", "投影規格:"),
    "Tamaño de hoja habitual:": ("Default paper size:", "Tamanho de papel padrão:", "Standard-Blattformat:", "Format de papier par défaut :", "Formato foglio predefinito:", "默认纸张尺寸:", "既定の用紙サイズ:"),
    "Unidad de cotas por defecto:": ("Default dimension units:", "Unidade de cotas padrão:", "Standard-Maßeinheit:", "Unités de cote par défaut :", "Unità quote predefinite:", "默认标注单位:", "既定の寸法単位:"),
    "Formato de rótulo:": ("Title block style:", "Formato de legenda:", "Schriftfeld-Stil:", "Format de cartouche :", "Formato cartiglio:", "标题栏样式:", "表題欄の形式:"),
    "Calibración fija impresora X:": ("Default printer cal. X:", "Calibração fixa impr. X:", "Standard-Druckerkal. X:", "Étalonnage impr. X :", "Calibrazione stamp. X:", "默认打印校准 X:", "既定の印刷校正 X:"),
    "Calibración fija impresora Y:": ("Default printer cal. Y:", "Calibração fixa impr. Y:", "Standard-Druckerkal. Y:", "Étalonnage impr. Y :", "Calibrazione stamp. Y:", "默认打印校准 Y:", "既定の印刷校正 Y:"),
    "Autor por defecto:": ("Default author:", "Autor padrão:", "Standard-Ersteller:", "Auteur par défaut :", "Autore predefinito:", "默认制图人:", "既定の作成者:"),
    "Encabezado por defecto:": ("Default header:", "Cabeçalho padrão:", "Standard-Kopfzeile:", "En-tête par défaut :", "Intestazione predefinita:", "默认标题:", "既定のヘッダー:"),
    "Aplicar estos predeterminados al plano actual": ("Apply these defaults to current blueprint", "Aplicar estes padrões ao desenho atual", "Diese Standardwerte auf aktuelle Zeichnung anwenden", "Appliquer ces valeurs au plan actuel", "Applica questi predefiniti alla tavola corrente", "将这些默认值应用到当前图纸", "これらの既定値を現在の図面に適用"),
    "Calidad de lienzo:": ("Canvas quality:", "Qualidade da tela:", "Darstellungsqualität:", "Qualité du canevas :", "Qualità tela:", "画布预览质量:", "キャンバス品質:"),
    "Alta nitidez (recomendado)": ("High sharpness (recommended)", "Alta nitidez (recomendado)", "Hohe Schärfe (empfohlen)", "Haute netteté (recommandé)", "Alta nitidezza (consigliato)", "高清晰度 (推荐)", "高精細 (推奨)"),
    "Balanceada (85%)": ("Balanced (85%)", "Balanceada (85%)", "Ausgewogen (85%)", "Équilibrée (85%)", "Bilanciata (85%)", "均衡 (85%)", "バランス (85%)"),
    "Rápida (65% — PCs modestas)": ("Fast (65% — low-spec PCs)", "Rápida (65% — PCs modestos)", "Schnell (65% — ältere PCs)", "Rapide (65% — PC modestes)", "Rapida (65% — PC modesti)", "快速 (65% — 低配电脑)", "高速 (65% — 軽量)"),
    "Límite de caché en RAM (LRU):": ("RAM cache limit (LRU):", "Limite de cache RAM (LRU):", "RAM-Cache-Limit (LRU):", "Limite cache RAM (LRU) :", "Limite cache RAM (LRU):", "内存缓存上限 (LRU):", "RAM キャッシュ上限 (LRU):"),
    "Reducir suavizado (antialiasing) durante arrastre rápido en el lienzo": ("Reduce antialiasing during fast canvas pan", "Reduzir antialiasing durante arraste rápido", "Kantenglättung beim schnellen Verschieben reduzieren", "Réduire l'anticrénelage pendant le panoramique rapide", "Riduci antialiasing durante lo spostamento rapido", "快速平移画布时降低抗锯齿", "高速パン中にアンチエイリアスを軽減"),
    "Modelos gigantes al abrir:": ("Large models on open:", "Modelos grandes ao abrir:", "Große Modelle beim Öffnen:", "Grands modèles à l'ouverture :", "Modelli grandi all'apertura:", "打开大型模型时:", "大規模モデルを開く際:"),
    "Auto-ajustar a 1 hoja si supera umbral": ("Auto-fit to 1 sheet if above threshold", "Ajustar a 1 folha se exceder o limite", "Automatisch auf 1 Blatt einpassen", "Ajuster auto à 1 feuille si seuil dépassé", "Adatta auto a 1 foglio se supera soglia", "超过阈值时自动适应单页", "しきい値超えで1枚に自動調整"),
    "Preguntar antes de ajustar a 1 hoja": ("Ask before fitting to 1 sheet", "Perguntar antes de ajustar a 1 folha", "Vor dem Einpassen auf 1 Blatt fragen", "Demander avant d'ajuster à 1 feuille", "Chiedi prima di adattare a 1 foglio", "适应单页前询问", "1枚に調整する前に確認"),
    "Desactivado (mantener escala seleccionada)": ("Disabled (keep selected scale)", "Desativado (manter escala)", "Deaktiviert (Maßstab beibehalten)", "Désactivé (garder l'échelle)", "Disattivato (mantieni scala)", "禁用 (保持所选比例)", "無効 (選択尺度を維持)"),
    "Umbral de protección:": ("Protection threshold:", "Limite de proteção:", "Schutzschwelle:", "Seuil de protection :", "Soglia protezione:", "保护阈值:", "保護しきい値:"),
    "Aviso de malla pesada:": ("Heavy mesh warning:", "Aviso de malha pesada:", "Warnung bei dichtem Netz:", "Avertissement maillage lourd :", "Avviso mesh pesante:", "高面数网格警告:", "高密度メッシュ警告:"),
    "Nivel de log:": ("Log level:", "Nível de log:", "Log-Stufe:", "Niveau de journal :", "Livello log:", "日志级别:", "ログレベル:"),
    "OFF — Desactivado": ("OFF — Disabled", "OFF — Desativado", "OFF — Deaktiviert", "OFF — Désactivé", "OFF — Disattivato", "OFF — 禁用", "OFF — 無効"),
    "ERROR — Solo errores": ("ERROR — Errors only", "ERROR — Apenas erros", "ERROR — Nur Fehler", "ERROR — Erreurs seules", "ERROR — Solo errori", "ERROR — 仅错误", "ERROR — エラーのみ"),
    "WARNING — Advertencias y errores": ("WARNING — Warnings & errors", "WARNING — Avisos e erros", "WARNING — Warnungen & Fehler", "WARNING — Avertissements et erreurs", "WARNING — Avvisi ed errori", "WARNING — 警告与错误", "WARNING — 警告とエラー"),
    "INFO — Estándar (recomendado)": ("INFO — Standard (recommended)", "INFO — Padrão (recomendado)", "INFO — Standard (empfohlen)", "INFO — Standard (recommandé)", "INFO — Standard (consigliato)", "INFO — 标准 (推荐)", "INFO — 標準 (推奨)"),
    "DEBUG — Diagnóstico detallado": ("DEBUG — Detailed diagnostics", "DEBUG — Diagnóstico detalhado", "DEBUG — Detaillierte Diagnose", "DEBUG — Diagnostic détaillé", "DEBUG — Diagnostica dettagliata", "DEBUG — 详细诊断", "DEBUG — 詳細診断"),
    "Tamaño máximo por archivo:": ("Max file size:", "Tamanho máx. por arquivo:", "Max. Dateigröße:", "Taille max par fichier :", "Dimensione max file:", "单文件最大大小:", "最大ファイルサイズ:"),
    "Sesiones recientes retenidas:": ("Retained recent sessions:", "Sessões recentes mantidas:", "Aufbewahrte Sitzungen:", "Sessions récentes conservées :", "Sessioni recenti conservate:", "保留最近会话数:", "保持する最近のセッション:"),
    "Archivos:": ("Files:", "Arquivos:", "Dateien:", "Fichiers :", "File:", "文件:", "ファイル:"),
    "Abrir carpeta logs/": ("Open logs/ folder", "Abrir pasta logs/", "Ordner logs/ öffnen", "Ouvrir dossier logs/", "Apri cartella logs/", "打开 logs/ 文件夹", "logs/ フォルダを開く"),
    "Abrir log actual": ("Open current log", "Abrir log atual", "Aktuelles Log öffnen", "Ouvrir journal actuel", "Apri log corrente", "打开当前日志", "現在のログを開く"),
    "Limpiar logs antiguos": ("Clean old logs", "Limpar logs antigos", "Alte Logs bereinigen", "Nettoyer anciens journaux", "Pulisci vecchi log", "清理旧日志", "古いログを削除"),
    "Exportar configuración (.json)...": ("Export settings (.json)...", "Exportar configurações (.json)...", "Einstellungen exportieren (.json)...", "Exporter paramètres (.json)...", "Esporta impostazioni (.json)...", "导出配置 (.json)...", "設定をエクスポート (.json)..."),
    "Importar configuración (.json)...": ("Import settings (.json)...", "Importar configurações (.json)...", "Einstellungen importieren (.json)...", "Importer paramètres (.json)...", "Importa impostazioni (.json)...", "导入配置 (.json)...", "設定をインポート (.json)..."),
    "Restablecer aplicación a fábrica": ("Reset app to factory defaults", "Restaurar app aos padrões", "App auf Werkseinstellungen zurücksetzen", "Réinitialiser l'application", "Ripristina app predefinita", "将应用恢复出厂设置", "アプリを初期設定に戻す"),
    "Restaurar página a fábrica": ("Reset page to defaults", "Restaurar página ao padrão", "Seite zurücksetzen", "Réinitialiser cette page", "Ripristina pagina", "重置当前页", "このページを初期化"),
    "Aplicar": ("Apply", "Aplicar", "Übernehmen", "Appliquer", "Applica", "应用", "適用"),
    "Aceptar": ("OK", "OK", "OK", "OK", "OK", "确定", "OK"),
    "Cancelar": ("Cancel", "Cancelar", "Abbrechen", "Annuler", "Annulla", "取消", "キャンセル"),

    # ---- TitleBlockDialog & PrinterCalDialog ----
    "Editar Rótulo Técnico (IRAM 4508)": ("Edit Title Block (ISO / IRAM)", "Editar Legenda Técnica", "Schriftfeld bearbeiten (DIN / ISO)", "Éditer le Cartouche Technique", "Modifica Cartiglio Tecnico", "编辑工程标题栏", "表題欄を編集"),
    "Encabezado / Institución:": ("Header / Organization:", "Cabeçalho / Instituição:", "Kopfzeile / Firma:", "En-tête / Organisation :", "Intestazione / Ente:", "页眉 / 机构:", "ヘッダー / 組織:"),
    "Autor / Alumno:": ("Author:", "Autor:", "Ersteller:", "Auteur :", "Autore:", "制图人:", "作成者:"),
    "Proyecto / Año y Div.:": ("Project / Dept.:", "Projeto / Setor:", "Projekt / Abt.:", "Projet / Dép. :", "Progetto / Rep.:", "项目 / 部门:", "案件 / 部署:"),
    "Título de la lámina:": ("Drawing title:", "Título da folha:", "Zeichnungstitel:", "Titre du plan :", "Titolo tavola:", "图纸标题:", "図面タイトル:"),
    "Lámina Nº:": ("Sheet No.:", "Folha Nº:", "Blatt Nr.:", "Feuille Nº :", "Tavola Nº:", "图号:", "図番:"),
    "Revisó / Profesor:": ("Reviewed by:", "Revisado por:", "Geprüft von:", "Vérifié par :", "Verificato da:", "审核:", "検図:"),
    "Material / Obs. / Calif.:": ("Material / Notes:", "Material / Obs.:", "Werkstoff / Hinweise:", "Matière / Obs. :", "Materiale / Note:", "材料 / 备注:", "材質 / 備考:"),
    "Fecha:": ("Date:", "Data:", "Datum:", "Date :", "Data:", "日期:", "日付:"),
    "Hoy (automática)": ("Today (automatic)", "Hoje (automática)", "Heute (automatisch)", "Aujourd'hui (auto)", "Oggi (automatica)", "今天 (自动)", "今日 (自動)"),
    "Tus datos se guardan automáticamente para futuras sesiones (config.json).": ("Your defaults are automatically saved for future sessions (config.json).", "Seus dados são salvos automaticamente para futuras sessões.", "Ihre Angaben werden automatisch für künftige Sitzungen gespeichert.", "Vos données sont enregistrées automatiquement pour les prochaines sessions.", "I tuoi dati vengono salvati automaticamente per le sessioni future.", "您的数据会自动保存以供后续会话使用 (config.json)。", "入力内容は次回以降のセッション用に自動保存されます。"),
    "Calibración de Impresora (Barra 50.0 mm)": ("Printer Calibration (50.0 mm Bar)", "Calibração de Impressora (Barra 50.0 mm)", "Druckerkalibrierung (50,0-mm-Balken)", "Étalonnage Imprimante (Barre 50,0 mm)", "Calibrazione Stampante (Barra 50.0 mm)", "打印机校准 (50.0 mm 校准尺)", "プリンター校正 (50.0 mm バー)"),
    "Medida real en X (horizontal):": ("Measured X length (horizontal):", "Medida real em X (horizontal):", "Gemessene X-Länge (horizontal):", "Mesure réelle X (horizontale) :", "Misura reale X (orizzontale):", "实测 X 长度 (水平):", "実測 X 長さ (水平):"),
    "Medida real en Y (vertical):": ("Measured Y length (vertical):", "Medida real em Y (vertical):", "Gemessene Y-Länge (vertikal):", "Mesure réelle Y (verticale) :", "Misura reale Y (verticale):", "实测 Y 长度 (垂直):", "実測 Y 長さ (垂直):"),

    # ---- v1.7.0 Explosion Order, BOM Editor & Search/Shortcut extras ----
    "Orden de explosión...": ("Explosion order...", "Ordem de explosão...", "Explosionsreihenfolge...", "Ordre d'éclatement...", "Ordine di esplosione...", "爆炸顺序...", "分解順序..."),
    "Orden de Explosión (Piezas)": ("Explosion Order (Parts)", "Ordem de Explosão (Peças)", "Explosionsreihenfolge (Teile)", "Ordre d'Éclatement (Pièces)", "Ordine di Esplosione (Parti)", "爆炸顺序 (零件)", "分解順序 (部品)"),
    "Definí el orden en que se separan las piezas (la 1ª queda como ancla fija y las siguientes se apilan hacia afuera):": ("Set the order in which parts separate (the 1st stays fixed as anchor and the rest stack outward):", "Defina a ordem em que as peças se separam (a 1ª fica fixa como âncora):", "Legen Sie die Reihenfolge fest (das 1. Teil bleibt fixiert):", "Définissez l'ordre de séparation (la 1re pièce reste fixe) :", "Imposta l'ordine di separazione (la 1ª resta fissa):", "设置零件分离顺序（第 1 个零件固定为基准，其余依次向外排列）：", "部品の分解順序を設定（1番目が固定基準となり順に外側へ配置）："),
    "▲ Subir": ("▲ Move Up", "▲ Subir", "▲ Nach oben", "▲ Monter", "▲ Su", "▲ 上移", "▲ 上へ"),
    "▼ Bajar": ("▼ Move Down", "▼ Descer", "▼ Nach unten", "▼ Descendre", "▼ Giù", "▼ 下移", "▼ 下へ"),
    "↕ Invertir orden": ("↕ Reverse Order", "↕ Inverter ordem", "↕ Umkehren", "↕ Inverser", "↕ Inverti", "↕ 反转顺序", "↕ 順序を反転"),
    "↺ Automático (Smart)": ("↺ Automatic (Smart)", "↺ Automático (Smart)", "↺ Automatisch (Smart)", "↺ Automatique (Smart)", "↺ Automatico (Smart)", "↺ 自动 (智能)", "↺ 自動 (スマート)"),
    "Editar Tabla BOM (Lista de Materiales)": ("Edit BOM Table (Bill of Materials)", "Editar Tabela BOM (Lista de Materiais)", "Stückliste (BOM) bearbeiten", "Éditer la Nomenclature (BOM)", "Modifica Distinta Base (BOM)", "编辑 BOM 物料清单", "BOM 部品表を編集"),
    "Restaurar originales": ("Restore originals", "Restaurar originais", "Originale wiederherstellen", "Restaurer originaux", "Ripristina originali", "恢复原始名称", "元に戻す"),
    "Ayuda y Acerca de Cota3D": ("Help & About Cota3D", "Ajuda e Sobre o Cota3D", "Hilfe & Über Cota3D", "Aide et À propos de Cota3D", "Guida e Info su Cota3D", "帮助与关于 Cota3D", "ヘルプと Cota3D について"),
    "Plano actualizado en escala exacta.": ("Blueprint updated at exact scale.", "Desenho atualizado em escala exata.", "Zeichnung im exakten Maßstab aktualisiert.", "Plan mis à jour à l'échelle exacte.", "Tavola aggiornata in scala esatta.", "图纸已按精确比例更新。", "図面を正確な尺度で更新しました。"),
    "Plano actualizado al instante (desde caché).": ("Blueprint updated instantly (cached).", "Desenho atualizado instantaneamente (cache).", "Zeichnung sofort aktualisiert (Cache).", "Plan mis à jour instantanément (cache).", "Tavola aggiornata istantaneamente (cache).", "图纸已即时更新（来自缓存）。", "図面を即座に更新しました（キャッシュ）。"),
    "Ajustes aplicados y guardados.": ("Settings applied and saved.", "Configurações aplicadas e salvas.", "Einstellungen übernommen und gespeichert.", "Paramètres appliqués et enregistrés.", "Impostazioni applicate e salvate.", "设置已应用并保存。", "設定を適用して保存しました。"),
    "Sin cambios pendientes en Ajustes.": ("No pending changes in Settings.", "Sem alterações pendentes nas Configurações.", "Keine ausstehenden Änderungen.", "Aucune modification en attente.", "Nessuna modifica in sospeso.", "设置无待保存更改。", "未保存の変更はありません。"),
    "Orden de explosión actualizado.": ("Explosion order updated.", "Ordem de explosão atualizada.", "Explosionsreihenfolge aktualisiert.", "Ordre d'éclatement mis à jour.", "Ordine di esplosione aggiornato.", "爆炸顺序已更新。", "分解順序を更新しました。"),
    "Orden de explosión restaurado a Automático (Smart).": ("Explosion order reset to Automatic (Smart).", "Ordem de explosão restaurada para Automático (Smart).", "Explosionsreihenfolge auf Automatisch zurückgesetzt.", "Ordre d'éclatement réinitialisé en Automatique.", "Ordine di esplosione ripristinato ad Automatico.", "爆炸顺序已重置为自动（智能）。", "分解順序を自動（スマート）にリセットしました。"),
    "Herramienta PCD desactivada.": ("PCD tool deactivated.", "Ferramenta PCD desativada.", "PCD-Werkzeug deaktiviert.", "Outil PCD désactivé.", "Strumento PCD disattivato.", "PCD 工具已关闭。", "PCD ツールを終了しました。"),
    "PCD / Círculo de centros: Clic 1 (Centro) → Clic 2 (Centro de un agujero) → Clic 3 (ubicar cota). Ctrl=imán, Esc=cancelar.": ("PCD / Bolt Circle: Click 1 (Center) → Click 2 (Hole center) → Click 3 (place callout). Ctrl=snap, Esc=cancel.", "PCD / Círculo de furos: Clique 1 (Centro) → Clique 2 (Centro de um furo) → Clique 3 (posicionar cota).", "PCD / Lochkreis: Klick 1 (Zentrum) → Klick 2 (Bohrungsmitte) → Klick 3 (Maß platzieren).", "PCD / Cercle de perçage : Clic 1 (Centre) → Clic 2 (Centre d'un trou) → Clic 3 (placer la cote).", "PCD / Cerchio fori: Clic 1 (Centro) → Clic 2 (Centro foro) → Clic 3 (posiziona quota).", "PCD / 节圆直径：第1次点击（中心）→ 第2次点击（孔中心）→ 第3次点击（放置标注）。", "PCD / ピッチ円：1クリック目（中心）→ 2クリック目（穴中心）→ 3クリック目（寸法配置）。"),
}


def fix_dynamic_text(text: str, lang: object) -> str:
    """Translate dynamic status/badge/label strings for all 8 languages (delegates PT to i18n_pt_extra)."""
    if not text:
        return text
    lk = normalize_lang(lang, default="en")
    if lk == "es":
        return text
    if lk == "pt":
        try:
            from i18n_pt_extra import fix_pt
            return fix_pt(text)
        except Exception:
            pass
    if text in _RAW_TABLE:
        return translate_text(text, lk)
    import re
    # Dynamic "Dimensiones: X × Y × Z mm"
    if text.startswith("Dimensiones:"):
        lbl = {"en": "Dimensions:", "pt": "Dimensões:", "de": "Abmessungen:", "fr": "Dimensions :", "it": "Dimensioni:", "zh": "尺寸：", "ja": "寸法："}.get(lk, "Dimensions:")
        return lbl + text[len("Dimensiones:"):]
    # Dynamic "Malla • 26k tri"
    if text.startswith("Malla • "):
        lbl = {"en": "Mesh • ", "pt": "Malha • ", "de": "Netz • ", "fr": "Maillage • ", "it": "Mesh • ", "zh": "网格 • ", "ja": "メッシュ • "}.get(lk, "Mesh • ")
        return lbl + text[len("Malla • "):]
    # Dynamic "1 hoja A4 (Horizontal)" / "N hojas A4 (...)"
    m = re.match(r"^(\d+)\s+hoja(s?)\s+(.+)$", text)
    if m:
        cnt, rest = m.group(1), m.group(3)
        ori_map = {
            "Horizontal": translate_text("Horizontal", lk),
            "Vertical": translate_text("Vertical", lk),
        }
        for k_o, v_o in ori_map.items():
            rest = rest.replace(k_o, v_o)
        sw = {"en": "sheet" if cnt == "1" else "sheets", "pt": "folha" if cnt == "1" else "folhas", "de": "Blatt" if cnt == "1" else "Blätter", "fr": "feuille" if cnt == "1" else "feuilles", "it": "foglio" if cnt == "1" else "fogli", "zh": "页", "ja": "枚"}.get(lk, "sheet")
        return f"{cnt} {sw} {rest}"
    # Dynamic "Autoguardado completado (N plano/s)."
    m2 = re.match(r"^Autoguardado completado \((\d+) plano/s\)\.$", text)
    if m2:
        n = m2.group(1)
        return {"en": f"Autosave complete ({n} blueprint(s)).", "de": f"Automatisches Speichern abgeschlossen ({n}).", "fr": f"Sauvegarde auto terminée ({n}).", "it": f"Salvataggio automatico completato ({n}).", "zh": f"自动保存完成（{n} 张图纸）。", "ja": f"自動保存完了（{n} 件）。"}.get(lk, f"Autosave complete ({n}).")
    return text


def translate_text(es_text: str, lang: object) -> str:
    lk = normalize_lang(lang, default="en")
    if lk == "es":
        return es_text
    row = _RAW_TABLE.get(es_text)
    if not row:
        # pt-BR: textos que estavam só em espanhol (Ajuda, atalhos, status...)
        return (_pt_lookup(es_text) or es_text) if lk == "pt" else es_text
    idx = _LANG_ORDER.index(lk)
    return row[idx] if idx < len(row) else es_text


def translate_widget_tree(root: object, lang: object) -> None:
    """Recursively translate all QLabels, QCheckBoxes, QPushButtons, QGroupBoxes,
    QComboBox items, QListWidget items, QActions, and windowTitle under `root`."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import (
        QAbstractSpinBox,
        QCheckBox,
        QComboBox,
        QGroupBox,
        QLabel,
        QLineEdit,
        QListWidget,
        QPushButton,
        QTableWidget,
        QTabWidget,
    )

    lk = normalize_lang(lang, default="en")
    _ROLE_SRC = int(Qt.UserRole) + 99

    def _known(cur) -> bool:
        return cur in _RAW_TABLE or _pt_lookup(cur) is not None

    def _tr_prop(obj, getter, setter):
        src = obj.property("_i18n_src")
        if src is None:
            cur = getter()
            if _known(cur):
                obj.setProperty("_i18n_src", cur)
                src = cur
        if src:
            setter(translate_text(str(src), lk))

    # Abas, sufixos de spinbox e textos de exemplo (placeholder) também têm texto próprio.
    for tw in root.findChildren(QTabWidget):
        for i in range(tw.count()):
            src = tw.tabBar().tabData(i)
            if src is None:
                cur = tw.tabText(i)
                if _known(cur):
                    tw.tabBar().setTabData(i, cur)
                    src = cur
            if src:
                tw.setTabText(i, translate_text(str(src), lk))
    for sp in root.findChildren(QAbstractSpinBox):
        if hasattr(sp, "suffix") and hasattr(sp, "setSuffix"):
            _tr_prop(sp, sp.suffix, sp.setSuffix)
    for le in root.findChildren(QLineEdit):
        _tr_prop(le, le.placeholderText, le.setPlaceholderText)
    for tbl in root.findChildren(QTableWidget):
        for c in range(tbl.columnCount()):
            hi = tbl.horizontalHeaderItem(c)
            if hi is None:
                continue
            src = hi.data(_ROLE_SRC)
            if src is None and _known(hi.text()):
                src = hi.text()
                hi.setData(_ROLE_SRC, src)
            if src:
                hi.setText(translate_text(str(src), lk))

    if hasattr(root, "windowTitle") and hasattr(root, "setWindowTitle"):
        _tr_prop(root, root.windowTitle, root.setWindowTitle)

    for w in root.findChildren(QGroupBox):
        _tr_prop(w, w.title, w.setTitle)
    for w in root.findChildren(QLabel):
        _tr_prop(w, w.text, w.setText)
    for w in root.findChildren(QCheckBox):
        _tr_prop(w, w.text, w.setText)
    for w in root.findChildren(QPushButton):
        _tr_prop(w, w.text, w.setText)
    for a in root.findChildren(QAction):
        _tr_prop(a, a.text, a.setText)

    for cmb in root.findChildren(QComboBox):
        for i in range(cmb.count()):
            src = cmb.itemData(i, _ROLE_SRC)
            if src is None:
                cur = cmb.itemText(i)
                if cur in _RAW_TABLE:
                    cmb.setItemData(i, cur, _ROLE_SRC)
                    src = cur
            if src:
                cmb.setItemText(i, translate_text(str(src), lk))

    for lst in root.findChildren(QListWidget):
        for i in range(lst.count()):
            it = lst.item(i)
            if it is None:
                continue
            src = it.data(_ROLE_SRC)
            if src is None:
                cur = it.text()
                if cur in _RAW_TABLE:
                    it.setData(_ROLE_SRC, cur)
                    src = cur
            if src:
                it.setText(translate_text(str(src), lk))

    # Live tooltip re-translation across all 8 languages
    from PySide6.QtWidgets import QWidget as _QW
    for w in root.findChildren(_QW):
        tt = w.toolTip()
        if not tt:
            continue
        src_tt = w.property("_i18n_tip_src")
        if src_tt is None and _known(tt):
            w.setProperty("_i18n_tip_src", tt)
            src_tt = tt
        if src_tt:
            w.setToolTip(translate_text(str(src_tt), lk))
