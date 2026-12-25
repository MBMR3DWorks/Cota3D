"""
i18n_pt_extra.py — Complementos de português do Brasil (pt-BR) para o Cota3D.

O app tem muitos textos escritos direto em espanhol (Ajuda, atalhos, mensagens de status)
que não passavam por nenhuma tabela. Este módulo traduz esses textos.

- PT_EXACT: chave = texto original em espanhol (exato) -> tradução.
- PT_PREFIX: chave = início do texto original (textos HTML longos) -> tradução completa.
- fix_pt(): usado nos textos montados em tempo de execução (status, folhas, etc.).
"""

from __future__ import annotations

import re
from typing import Dict, Optional

PT_EXACT: Dict[str, str] = {
    # ---- Janela de Ajuda ----
    "Ayuda y Acerca de Cota3D": "Ajuda e Sobre o Cota3D",
    "Guía completa": "Guia completo",
    "Controles y Atajos": "Controles e Atalhos",
    "Acerca de": "Sobre",
    "Cerrar": "Fechar",
    "1. Barra Superior, Carga de Modelos y Barra de Estado": "1. Barra Superior, Carregamento de Modelos e Barra de Status",
    "2. Panel Izquierdo de Propiedades (en orden de aparición)": "2. Painel Esquerdo de Propriedades (na ordem em que aparecem)",
    "3. Barra del Lienzo, Pestañas, Comparativa y Acotación (IRAM 4513)": "3. Barra da Tela, Abas, Comparação e Cotagem (IRAM 4513)",
    "4. Panel Derecho «Cotas Manuales» y Edición Directa": "4. Painel Direito «Cotas Manuais» e Edição Direta",
    "5. Corte A-A, Escala Real 1:1 y Calibración de Impresora": "5. Corte A-A, Escala Real 1:1 e Calibração da Impressora",
    "⚙ Personalizar atajos en Ajustes...": "⚙ Personalizar atalhos nas Configurações...",
    "<b>Atajos activos actualmente:</b> podés personalizar cualquiera desde <b>Ajustes (⚙) → Atajos de teclado</b>.":
        "<b>Atalhos ativos no momento:</b> você pode personalizar qualquer um em <b>Configurações (⚙) → Atalhos de Teclado</b>.",
    "De tu modelo 3D a un plano técnico real 1:1 listo para imprimir o enmarcar.":
        "Do seu modelo 3D a um desenho técnico real 1:1, pronto para imprimir ou emoldurar.",
    "↻ Buscar actualizaciones": "↻ Buscar atualizações",
    "⚙ Diagnóstico, Logs y Respaldo en Ajustes...": "⚙ Diagnóstico, Logs e Backup nas Configurações...",
    "Categoría": "Categoria",
    "Acción": "Ação",
    "Atajo": "Atalho",

    # ---- Atalhos de teclado (theme.HOTKEY_DEFS) ----
    "Archivo": "Arquivo",
    "Pestañas y Comparar": "Abas e Comparação",
    "Vista y Lienzo": "Visualização e Tela",
    "Acotación": "Cotagem",
    "Edición": "Edição",
    "Interfaz": "Interface",
    "Abrir modelo 3D o proyecto (.cota3d)": "Abrir modelo 3D ou projeto (.cota3d)",
    "Guardar proyecto (.cota3d)": "Salvar projeto (.cota3d)",
    "Guardar proyecto como...": "Salvar projeto como...",
    "Imprimir plano 1:1": "Imprimir desenho 1:1",
    "Exportar PDF vectorial 1:1": "Exportar PDF vetorial 1:1",
    "Exportar PNG 300 DPI": "Exportar PNG 300 DPI",
    "Exportar SVG (hoja actual)": "Exportar SVG (folha atual)",
    "Exportar DXF 1:1 con capas (CAD/CNC)": "Exportar DXF 1:1 com camadas (CAD/CNC)",
    "DXF Láser / CAM (solo contornos 1:1)": "DXF Laser / CAM (somente contornos 1:1)",
    "🎓 Tutorial rápido": "🎓 Tutorial rápido",
    "DXF Láser / CAM Exportado": "DXF Laser / CAM Exportado",
    "Estilógrafo (blanco y negro)": "Caneta Técnica (P&B)",
    "Encabezado superior de mosaico": "Cabeçalho superior do mosaico",
    "Cruces de registro (+) en mosaico": "Cruzes de registro (+) no mosaico",
    "Indicar grilla (2×1) en rótulo": "Mostrar grade (2×1) na legenda",
    "Muestra u oculta el rótulo superior «MOSAICO A1 (Hoja 1/N)...» en planos multi-hoja.": "Mostra ou oculta o cabeçalho superior «MOSAICO A1 (Folha 1/N)...» em planos multi-folha.",
    "Muestra u oculta las cruces de registro (+) sobre las líneas de corte en planos multi-hoja.": "Mostra ou oculta as cruzes de registro (+) sobre as linhas de corte em planos multi-folha.",
    "Si se desactiva, muestra solo «LÁMINA Nº 1» limpia en el rótulo incluso en planos multi-hoja.": "Se desativado, mostra apenas «PRANCHA Nº 1» limpa na legenda mesmo em planos multi-folha.",
    "Nueva pestaña vacía": "Nova aba vazia",
    "Duplicar pestaña actual": "Duplicar aba atual",
    "Cerrar pestaña actual": "Fechar aba atual",
    "Activar/desactivar Comparar": "Ativar/desativar Comparar",
    "Acercar zoom": "Aumentar zoom",
    "Alejar zoom": "Diminuir zoom",
    "Ajustar vista al plano": "Ajustar vista ao desenho",
    "Alternar Mosaico / Hoja individual": "Alternar Mosaico / Folha única",
    "Mostrar/ocultar Info / Coords": "Mostrar/ocultar Info / Coords",
    "Herramienta Mover vistas (estilo Sims)": "Ferramenta Mover vistas (estilo Sims)",
    "Hoja anterior (vista individual)": "Folha anterior (vista única)",
    "Hoja siguiente (vista individual)": "Próxima folha (vista única)",
    "Herramienta Acotar (3 clics)": "Ferramenta Cotar (3 cliques)",
    "Herramienta Ø / R (IRAM 4513)": "Ferramenta Ø / R (IRAM 4513)",
    "Mostrar/ocultar panel Cotas Manuales": "Mostrar/ocultar painel Cotas Manuais",
    "Deshacer (parámetros, vistas y cotas)": "Desfazer (parâmetros, vistas e cotas)",
    "Rehacer (parámetros, vistas y cotas)": "Refazer (parâmetros, vistas e cotas)",
    "Buscar propiedad en panel lateral": "Buscar propriedade no painel lateral",
    "Mostrar/ocultar panel lateral": "Mostrar/ocultar painel lateral",
    "Restaurar todos los parámetros a fábrica": "Restaurar todos os parâmetros ao padrão de fábrica",
    "Alternar tema claro / oscuro": "Alternar tema claro / escuro",
    "Abrir Ajustes / Configuración": "Abrir Configurações",
    "Abrir Ayuda y Acerca de Cota3D": "Abrir Ajuda e Sobre o Cota3D",

    # ---- Configurações ----
    " hojas": " folhas",
    " archivos": " arquivos",
    " triángulos": " triângulos",
    "Atajo actual": "Atalho atual",
    "Fábrica": "Padrão",
    "Pieza / Descripción": "Peça / Descrição",
    "Cant.": "Qtd.",
    "Filtrar atajo o acción (ej: zoom, comparar, pdf, Ctrl+P, pestaña)...":
        "Filtrar atalho ou ação (ex.: zoom, comparar, pdf, Ctrl+P, aba)...",
    "Ej: MBMR 3D Works (Rodrigo Gelso)": "Ex: MBMR 3D Works (Rodrigo Gelso)",
    "Hacé doble clic sobre cualquier acción para editar su combinación de teclas (o usá los botones inferiores):":
        "Dê um clique duplo em qualquer ação para editar a combinação de teclas (ou use os botões abaixo):",
    "Escribí el nombre o palabra clave del parámetro y hacé clic para ir directo a él:":
        "Digite o nome ou uma palavra-chave do parâmetro e clique para ir direto a ele:",

    # ---- Tela principal ----
    "Listo. Arrastrá un archivo .STEP, .STL, .OBJ o .3MF para generar su plano 1:1.":
        "Pronto. Arraste um arquivo .STEP, .STL, .OBJ ou .3MF para gerar o desenho 1:1.",
    "Ajustes aplicados y guardados.": "Configurações aplicadas e salvas.",
    "Dimensiones: —": "Dimensões: —",

    # ---- Mensagens da barra de status (texto fixo) ----
    "Todos los parámetros restaurados a valores de fábrica.": "Todos os parâmetros restaurados aos valores de fábrica.",
    "Pestaña reiniciada.": "Aba reiniciada.",
    "Modo Comparar activo: ambos planos alineados horizontal y verticalmente.":
        "Modo Comparar ativo: os dois desenhos alinhados na horizontal e na vertical.",
    "Modo Comparar desactivado.": "Modo Comparar desativado.",
    "Todos los atajos restaurados a valores de fábrica.": "Todos os atalhos restaurados aos valores de fábrica.",
    "Sin cambios pendientes en Ajustes.": "Nenhuma alteração pendente nas Configurações.",
    "Apertura de proyecto cancelada: modelo 3D faltante.": "Abertura do projeto cancelada: modelo 3D ausente.",
    "Cota eliminada (Ctrl+Z para deshacer).": "Cota excluída (Ctrl+Z para desfazer).",
    "Acotar: Clic 1 (P1) → Clic 2 (P2) → Clic 3 (ubicar cota). Ctrl=imán, Shift=0°/90°, Esc=cancelar, Ctrl+Z=deshacer.":
        "Cotar: Clique 1 (P1) → Clique 2 (P2) → Clique 3 (posicionar a cota). Ctrl=ímã, Shift=0°/90°, Esc=cancelar, Ctrl+Z=desfazer.",
    "Regla lineal desactivada.": "Régua linear desativada.",
    "Acotar Ø / R (IRAM 4513): Clic 1 sobre círculo o arco → Clic 2 para ubicar (Clic der. Ø↔R, Esc=cancelar, Ctrl+Z=deshacer).":
        "Cotar Ø / R (IRAM 4513): Clique 1 em um círculo ou arco → Clique 2 para posicionar (Clique dir. Ø↔R, Esc=cancelar, Ctrl+Z=desfazer).",
    "Herramienta Ø / R desactivada.": "Ferramenta Ø / R desativada.",
    "Acotar Ángulo (∠): Clic 1 (Vértice) → Clic 2 (Lado 1) → Clic 3 (Lado 2) → Clic 4 afuera para ubicar el arco. Ctrl=imán, Shift=0°/90°, Esc=cancelar.":
        "Cotar Ângulo (∠): Clique 1 (Vértice) → Clique 2 (Lado 1) → Clique 3 (Lado 2) → Clique 4 do lado de fora para posicionar o arco. Ctrl=ímã, Shift=0°/90°, Esc=cancelar.",
    "Herramienta de ángulo desactivada.": "Ferramenta de ângulo desativada.",
    "Nota con flecha: Clic 1 (punta sobre pieza) → Clic 2 (ubicación del texto). Ctrl=imán, Shift=0°/90°, Esc=cancelar.":
        "Nota com seta: Clique 1 (ponta sobre a peça) → Clique 2 (posição do texto). Ctrl=ímã, Shift=0°/90°, Esc=cancelar.",
    "Herramienta de nota desactivada.": "Ferramenta de nota desativada.",
    "Mover vistas: arrastrá para mover (auto-acomodo inteligente), Ctrl+clic o caja para mover varias juntas, clic der. = menú, 2× clic = auto.":
        "Mover vistas: arraste para mover (reposicionamento inteligente), Ctrl+clique ou caixa para mover várias juntas, clique dir. = menu, 2× clique = automático.",
    "Modo Mover vistas desactivado.": "Modo Mover vistas desativado.",
    "Cota actualizada (Ctrl+Z para deshacer).": "Cota atualizada (Ctrl+Z para desfazer).",
    "Cotas manuales eliminadas (Ctrl+Z para deshacer).": "Cotas manuais excluídas (Ctrl+Z para desfazer).",
    "Operación cancelada (Esc).": "Operação cancelada (Esc).",
    "Movimiento de vista cancelado (Esc).": "Movimento de vista cancelado (Esc).",
    "Medición en curso cancelada (presioná Esc otra vez para salir del modo acotar).":
        "Medição em andamento cancelada (pressione Esc outra vez para sair do modo cotar).",
    "Herramienta Acotar desactivada (Esc).": "Ferramenta Cotar desativada (Esc).",
    "Herramienta Ø / R desactivada (Esc).": "Ferramenta Ø / R desativada (Esc).",
    "Herramienta de ángulo desactivada (Esc).": "Ferramenta de ângulo desativada (Esc).",
    "Herramienta de nota desactivada (Esc).": "Ferramenta de nota desativada (Esc).",
    "Herramienta Mover vistas desactivada (Esc).": "Ferramenta Mover vistas desativada (Esc).",
    "SolidWorks nativo (.SLDPRT/.SLDASM): exportá como .STEP AP214/AP242.":
        "SolidWorks nativo (.SLDPRT/.SLDASM): exporte como .STEP AP214/AP242.",
    "Error al cargar el archivo.": "Erro ao carregar o arquivo.",
    "Lámina de Ensamble activada (Vista Explotada + Globos + Tabla BOM).":
        "Folha de Montagem ativada (Vista Explodida + Balões + Tabela BOM).",
    "Tabla BOM actualizada.": "Tabela BOM atualizada.",
    "Plano actualizado al instante (desde caché).": "Desenho atualizado na hora (do cache).",
    "Deteniendo tarea anterior... (Esc para cancelar)": "Interrompendo a tarefa anterior... (Esc para cancelar)",
    "Vista(s) reacomodadas automáticamente al cambiar la lámina para evitar superposiciones.":
        "Vista(s) reposicionada(s) automaticamente ao trocar a folha, para evitar sobreposições.",

    # ---- Editor da Tabela BOM ----
    "Editar Tabla BOM (Lista de Materiales)": "Editar Tabela BOM (Lista de Materiais)",
    "Hacé doble clic en <b>Pieza / Descripción</b> o <b>Material</b> para personalizar los textos de la lámina:":
        "Dê um clique duplo em <b>Peça / Descrição</b> ou <b>Material</b> para personalizar os textos da folha:",
    "Restaurar originales": "Restaurar originais",
    "Aceptar": "OK",

    # ---- Caixas de aviso (QMessageBox): títulos ----
    "Cotas manuales cargadas": "Cotas manuais carregadas",
    "Restaurar parámetros a fábrica": "Restaurar parâmetros de fábrica",
    "Error al guardar proyecto": "Erro ao salvar o projeto",
    "Error al abrir proyecto": "Erro ao abrir o projeto",
    "Modelo 3D no encontrado": "Modelo 3D não encontrado",
    "Formato nativo de SolidWorks": "Formato nativo do SolidWorks",
    "Error de carga": "Erro de carregamento",
    "Tabla BOM": "Tabela BOM",
    "Error de proyección": "Erro de projeção",
    "Modelo grande detectado": "Modelo grande detectado",
    "Error de impresión": "Erro de impressão",
    "PDF 1:1 Exportado": "PDF 1:1 exportado",
    "Error al exportar PDF": "Erro ao exportar PDF",
    "Error al exportar PNG": "Erro ao exportar PNG",
    "SVG Exportado": "SVG exportado",
    "Error al exportar SVG": "Erro ao exportar SVG",
    "DXF 1:1 Exportado": "DXF 1:1 exportado",
    "Error al exportar DXF": "Erro ao exportar DXF",
    "Atajo ya asignado": "Atalho já atribuído",
    "Error al exportar": "Erro ao exportar",
    "Error al importar": "Erro ao importar",
    "Restablecer aplicación a fábrica": "Restaurar o aplicativo ao padrão de fábrica",
    "Error al actualizar": "Erro ao atualizar",
    "Error al preparar actualización": "Erro ao preparar a atualização",
    "Actualización descargada": "Atualização baixada",

    # ---- Caixas de aviso: textos fixos ----
    "Tenés cotas manuales en el proyecto.\n¿Seguro que querés cerrar Cota3D?":
        "Há cotas manuais no projeto.\nTem certeza de que quer fechar o Cota3D?",
    "¿Seguro que querés restaurar todos los parámetros del plano actual a valores de fábrica?":
        "Tem certeza de que quer restaurar todos os parâmetros do desenho atual aos valores de fábrica?",
    "Los archivos nativos de SolidWorks (.SLDPRT / .SLDASM) usan un formato propietario cerrado.\n\n"
    "Exportá tu pieza o ensamble desde SolidWorks como .STEP (AP214 o AP242) para abrirlo en Cota3D "
    "con geometría exacta, nombres de piezas, colores y vista explotada.":
        "Os arquivos nativos do SolidWorks (.SLDPRT / .SLDASM) usam um formato proprietário fechado.\n\n"
        "Exporte a peça ou montagem no SolidWorks como .STEP (AP214 ou AP242) para abrir no Cota3D "
        "com geometria exata, nomes das peças, cores e vista explodida.",
    "Cargá un modelo o ensamble 3D primero para editar su Lista de Materiales.":
        "Carregue primeiro um modelo ou montagem 3D para editar a Lista de Materiais.",
    "No hay piezas activas en el modelo.": "Não há peças ativas no modelo.",
    "Se restaurarán todos los ajustes, atajos de teclado y parámetros del plano a valores de fábrica.\n¿Continuar?":
        "Todas as configurações, atalhos de teclado e parâmetros do desenho voltarão aos valores de fábrica.\nContinuar?",

    # ---- Dicas (tooltips) ----
    "Clic medio (rueda): restaurar valor de fábrica": "Clique do meio (roda): restaurar valor de fábrica",
    "Clic izquierdo: expandir / colapsar sección": "Clique esquerdo: expandir / recolher seção",
    "Modificado respecto al valor de fábrica (naranja).\nClic en ↺ (o clic medio en el control) para restaurar valor de fábrica.":
        "Alterado em relação ao valor de fábrica (laranja).\nClique em ↺ (ou clique do meio no controle) para restaurar o valor de fábrica.",
    "Abrir modelo 3D o proyecto (.STEP, .STL, .OBJ, .3MF, .GLB, .KN5, .cota3d)":
        "Abrir modelo 3D ou projeto (.STEP, .STL, .OBJ, .3MF, .GLB, .KN5, .cota3d)",
    "Acotar (3 clics): P1 → P2 → posición (Ctrl=imán, Shift=0°/90°)":
        "Cotar (3 cliques): P1 → P2 → posição (Ctrl=ímã, Shift=0°/90°)",
    "Acotar Diámetro (Ø) o Radio (R) IRAM 4513": "Cotar Diâmetro (Ø) ou Raio (R) IRAM 4513",
    "Acotar ángulo (∠): Clic 1 = Vértice, Clic 2 = Brazo 1, Clic 3 = Brazo 2":
        "Cotar ângulo (∠): Clique 1 = Vértice, Clique 2 = Lado 1, Clique 3 = Lado 2",
    "Acotar ángulo (∠): Clic 1 = Vértice, Clic 2 = Brazo 1, Clic 3 = Brazo 2 (Ctrl=imán, Shift=0°/90°)":
        "Cotar ângulo (∠): Clique 1 = Vértice, Clique 2 = Lado 1, Clique 3 = Lado 2 (Ctrl=ímã, Shift=0°/90°)",
    "Ajustar plano completo en pantalla": "Ajustar o desenho inteiro na tela",
    "Ajustar vista y alinear exactamente ambos planos A y B": "Ajustar a vista e alinhar exatamente os desenhos A e B",
    "Alternar entre vista Mosaico completo y Hoja individual": "Alternar entre Mosaico completo e Folha única",
    "Aplica sombreado plano con colores del modelo en Isométrica, Caballera y Vista Explotada.":
        "Aplica sombreamento plano com as cores do modelo na Isométrica, na Cavaleira e na Vista Explodida.",
    "Borrar cota seleccionada (Supr)": "Excluir a cota selecionada (Del)",
    "Buscar propiedad en el panel lateral": "Buscar propriedade no painel lateral",
    "Cancelar carga o proyección en curso": "Cancelar o carregamento ou a projeção em andamento",
    "Cerrar vista comparativa": "Fechar a vista comparativa",
    "Comparar lado a lado gráficos y mediciones con otra pestaña": "Comparar lado a lado desenhos e medidas com outra aba",
    "Deshacer último cambio (parámetros, vistas o cotas)": "Desfazer a última alteração (parâmetros, vistas ou cotas)",
    "Dibuja ejes trazo-punto (IRAM 4502) en los agujeros detectados de las vistas ortográficas.":
        "Desenha linhas de centro traço-ponto (IRAM 4502) nos furos detectados das vistas ortográficas.",
    "Duplicar pestaña actual (comparte el modelo 3D sin RAM extra)": "Duplicar a aba atual (compartilha o modelo 3D sem RAM extra)",
    "Guardar proyecto de la pestaña actual (.cota3d)": "Salvar o projeto da aba atual (.cota3d)",
    "Hacé clic para abrir o cambiar de modelo 3D": "Clique para abrir ou trocar o modelo 3D",
    "Imprimir directamente en escala exacta 1:1": "Imprimir direto em escala exata 1:1",
    "Mostrar metadatos y coordenadas flotantes": "Mostrar dados do modelo e coordenadas flutuantes",
    "Mostrar panel lateral": "Mostrar painel lateral",
    "Ocultar panel lateral": "Ocultar painel lateral",
    "Mostrar u ocultar el panel derecho de cotas manuales": "Mostrar ou ocultar o painel direito de cotas manuais",
    "Nota con flecha: Clic 1 = punta sobre pieza, Clic 2 = ubicación del texto":
        "Nota com seta: Clique 1 = ponta sobre a peça, Clique 2 = posição do texto",
    "Nota con flecha: Clic 1 = punta sobre pieza, Clic 2 = ubicación del texto (Ctrl=imán)":
        "Nota com seta: Clique 1 = ponta sobre a peça, Clique 2 = posição do texto (Ctrl=ímã)",
    "Nueva pestaña vacía": "Nova aba vazia",
    "Oculta las vistas ortográficas, activa Vista Explotada + Globos + Tabla BOM y ajusta a 1 hoja.":
        "Oculta as vistas ortográficas, ativa Vista Explodida + Balões + Tabela BOM e ajusta para 1 folha.",
    "Pestañas de proyecto (doble clic para renombrar, ＋ para agregar, ⧉ para duplicar)":
        "Abas de projeto (clique duplo para renomear, ＋ para adicionar, ⧉ para duplicar)",
    "Posición exacta del plano de corte en milímetros": "Posição exata do plano de corte em milímetros",
    "Posición exacta del plano de corte en porcentaje (1–99%)": "Posição exata do plano de corte em porcentagem (1–99%)",
    "Rehacer último cambio": "Refazer a última alteração",
    "Restaurar todos los parámetros a valores de fábrica": "Restaurar todos os parâmetros aos valores de fábrica",
    "Reubicar libremente Isométrica/Caballera/Corte A-A o Bloque Ortográfico (estilo Sims)":
        "Mover livremente Isométrica/Cavaleira/Corte A-A ou o Bloco Ortográfico (estilo Sims)",
    "Separa en 2 hojas dentro de la misma pestaña:\n• Hoja 1: Plano técnico (vistas ortográficas y cortes)\n"
    "• Hoja 2: Vista explosionada + globos + tabla BOM (navegable y exportable en el mismo PDF/impresión)":
        "Separa em 2 folhas na mesma aba:\n• Folha 1: Desenho técnico (vistas ortográficas e cortes)\n"
        "• Folha 2: Vista explodida + balões + tabela BOM (navegável e exportável no mesmo PDF/impressão)",
    "Tipografía técnica IRAM 4503 (Fino, Inclinado 75°, Grueso o Grueso Inclinado) o monoespaciada.":
        "Fonte técnica IRAM 4503 (Fina, Inclinada 75°, Grossa ou Grossa Inclinada) ou monoespaçada.",
    "Unidad de visualización para todas las cotas del plano (automáticas, lineales, Ø y R).":
        "Unidade de exibição de todas as cotas do desenho (automáticas, lineares, Ø e R).",
    "Unidad original en la que fue guardado el archivo 3D (para convertirlo a escala real 1:1 en mm).":
        "Unidade original em que o arquivo 3D foi salvo (para convertê-lo à escala real 1:1 em mm).",
    "Ver Hoja 1 (Plano técnico con vistas ortográficas y cortes)": "Ver Folha 1 (Desenho técnico com vistas ortográficas e cortes)",
    "Ver Hoja 2 independiente (Vista explosionada + globos + tabla BOM)": "Ver Folha 2 separada (Vista explodida + balões + tabela BOM)",
    "Ángulo umbral de aristas en mallas STL/OBJ/KN5 (5°–60°)": "Ângulo-limite das arestas em malhas STL/OBJ/KN5 (5°–60°)",
    "Close Tab": "Fechar aba",

    # ---- Nomes de parâmetros (busca de propriedades e «Restaurar ...») ----
    "Activar Corte A-A": "Ativar Corte A-A",
    "Activar Vista Explotada": "Ativar Vista Explodida",
    "Aristas ocultas": "Arestas ocultas",
    "Aristas visibles": "Arestas visíveis",
    "Auto-tiling multi-hoja": "Auto-tiling multifolha",
    "Barra de calibración 50 mm": "Barra de calibração 50 mm",
    "Calibración impresora X": "Calibração da impressora X",
    "Calibración impresora Y": "Calibração da impressora Y",
    "Calibrar con regla (50 mm)...": "Calibrar com régua (50 mm)...",
    "Cotas generales automáticas": "Cotas gerais automáticas",
    "Editar datos del rótulo...": "Editar dados da legenda...",
    "Eje vertical": "Eixo vertical",
    "Factor de explosión (%)": "Fator de explosão (%)",
    "Formato de rótulo": "Formato da legenda",
    "Globos numerados": "Balões numerados",
    "Líneas de centro (+)": "Linhas de centro (+)",
    "Líneas de cota": "Linhas de cota",
    "Líneas ocultas punteadas": "Linhas ocultas tracejadas",
    "Modo de explosión": "Modo de explosão",
    "Mostrar grilla técnica": "Mostrar grade técnica",
    "Norma de proyección": "Norma de projeção",
    "Orientación": "Orientação",
    "Paso de grilla": "Passo da grade",
    "Piezas / Cuerpos y Dimensiones": "Peças / Corpos e Dimensões",
    "Plano de corte": "Plano de corte",
    "Posición de corte": "Posição do corte",
    "Preset de grosores IRAM": "Predefinição de espessuras IRAM",
    "Rotación Eje X (±90°)": "Rotação Eixo X (±90°)",
    "Rotación Eje Y (±90°)": "Rotação Eixo Y (±90°)",
    "Rotación Eje Z (±90°)": "Rotação Eixo Z (±90°)",
    "Rotación Eje X": "Rotação Eixo X",
    "Rotación Eje Y": "Rotação Eixo Y",
    "Rotación Eje Z": "Rotação Eixo Z",
    "Separación entre vistas": "Espaço entre vistas",
    "Solape": "Sobreposição",
    "Sombreado técnico en vistas 3D": "Sombreamento técnico nas vistas 3D",
    "Tamaño texto cota": "Tamanho do texto da cota",
    "Tema del plano": "Tema do desenho",
    "Tipografía del plano": "Fonte do desenho",
    "Unidad de cotas": "Unidade das cotas",
    "Unidades del archivo": "Unidades do arquivo",
    "Vista Caballera (45°)": "Vista Cavaleira (45°)",
    "Vista Frente": "Vista Frontal",
    "Vista Inferior": "Vista Inferior",
    "Vista Isométrica": "Vista Isométrica",
    "Vista Perfil Der.": "Vista Lateral Dir.",
    "Vista Perfil Izq.": "Vista Lateral Esq.",
    "Vista Planta": "Vista Superior",
    "Vista Posterior": "Vista Posterior",
    "Vista de ensamble en hoja aparte": "Vista de montagem em folha separada",
    "Vista de explosión": "Vista de explosão",
    "Ángulo aristas malla": "Ângulo das arestas da malha",

    # ---- Modo Comparar ----
    "Medida / Propiedad": "Medida / Propriedade",
    "Pestaña A (Activa)": "Aba A (Ativa)",
    "Pestaña B (Comparada)": "Aba B (Comparada)",
    "Diferencia (B − A)": "Diferença (B − A)",
    "Ancho total (X)": "Largura total (X)",
    "Profundidad total (Y)": "Profundidade total (Y)",
    "Alto total (Z)": "Altura total (Z)",
    "Escala y papel": "Escala e papel",
    "Igual": "Igual",
    "Distinta": "Diferente",
    "Solo en 1 pestaña": "Só em 1 aba",

    # ---- Legenda (textos de exemplo) ----
    "(Vacío = usa el nombre del archivo 3D)": "(Vazio = usa o nome do arquivo 3D)",
    "Ej: LÁMINA Nº 1": "Ex: FOLHA Nº 1",

    # ---- Calibração da impressora ----
    "Imprimí un plano de prueba al 100% y medí con regla o calibre cuánto midió\n"
    "realmente la barra de calibración de 50.0 mm en el papel.\n"
    "Cota3D calculará el factor exacto de compensación para futuras impresiones.":
        "Imprima um desenho de teste em 100% e meça com régua ou paquímetro quanto\n"
        "a barra de calibração de 50,0 mm mediu de fato no papel.\n"
        "O Cota3D vai calcular o fator exato de compensação para as próximas impressões.",
}

# Mensagens com valores variáveis (f-strings): (regex do original, modelo em pt-BR).
_PATTERNS = tuple((re.compile(rx, re.S), rep) for rx, rep in (
    (r"No se puede ubicar ahí: (.*)", r"Não é possível posicionar ali: \1"),
    (r"(.*): restaurado a valor de fábrica \(↺\)\.", r"\1: restaurado ao valor de fábrica (↺)."),
    (r"Nueva pestaña creada: (.*)\.", r"Nova aba criada: \1."),
    (r"Pestaña duplicada: (.*)\.", r"Aba duplicada: \1."),
    (r"Parámetro ubicado: «(.*)»\.", r"Parâmetro localizado: «\1»."),
    (r"Autoguardado completado \((.*) plano/s\)\.", r"Salvamento automático concluído (\1 desenho(s))."),
    (r"Proyecto guardado: (.*)", r"Projeto salvo: \1"),
    (r"Calibración de impresora guardada: (.*)", r"Calibração da impressora salva: \1"),
    (r"Deshacer \((.*)\) — (\d+) paso/s restantes\.", r"Desfazer (\1) — \2 passo(s) restante(s)."),
    (r"Rehacer \((.*)\)\.", r"Refazer (\1)."),
    (r"Reubicado: (.*) \(Ctrl\+Z para deshacer, 2× clic para volver a automático\)\.",
     r"Reposicionado: \1 (Ctrl+Z para desfazer, 2× clique para voltar ao automático)."),
    (r"(.*): devuelta\(s\) a posición automática según norma\.", r"\1: devolvida(s) à posição automática conforme a norma."),
    (r"Globo Nº (.*) reposicionado\. Doble clic o clic medio para restaurar\.",
     r"Balão Nº \1 reposicionado. Clique duplo ou clique do meio para restaurar."),
    (r"Cota agregada: (.*) \((\d+) cota/s manuales\)\.", r"Cota adicionada: \1 (\2 cota(s) manual(is))."),
    (r"Deteniendo tarea anterior para abrir (.*)\.\.\. \(Esc para cancelar\)",
     r"Interrompendo a tarefa anterior para abrir \1... (Esc para cancelar)"),
    (r"Cargando (.*)\.\.\. \(Esc para cancelar\)", r"Carregando \1... (Esc para cancelar)"),
    (r"Modelo cargado en pestaña «(.*)»\.", r"Modelo carregado na aba «\1»."),
    # Caixas de aviso com valores variáveis
    (r"No se encontró el archivo 3D original «(.*)» vinculado a este proyecto\.\n¿Querés buscar manualmente su nueva ubicación\?",
     r"O arquivo 3D original «\1» vinculado a este projeto não foi encontrado.\nQuer procurar a nova localização manualmente?"),
    (r"El modelo requiere (\d+) hojas en la escala actual \(umbral: (.*)\)\.\n¿Ajustar automáticamente a 1 hoja\?",
     r"O modelo precisa de \1 folhas na escala atual (limite: \2).\nAjustar automaticamente para 1 folha?"),
    (r"Modelo grande \((\d+) hojas en escala anterior\) → ajustado automáticamente a 1 hoja para evitar sobrecarga\.",
     r"Modelo grande (\1 folhas na escala anterior) → ajustado automaticamente para 1 folha, para evitar sobrecarga."),
    (r"Se guardó correctamente en:\n(.*?)\nIncluye (\d+) hojas \(Plano \+ Ensamble/BOM\)\.\n\n"
     r"Recordá imprimir al 100% / 'Tamaño real' \(sin 'Ajustar a página'\) y verificar la barra de 50\.0 mm en la Hoja A1 con regla\.",
     r"Salvo em:\n\1\nInclui \2 folhas (Desenho + Montagem/BOM).\n\nLembre de imprimir em 100% / 'Tamanho real' "
     r"(sem 'Ajustar à página') e de conferir com régua a barra de 50,0 mm na Folha A1."),
    (r"Se guardó correctamente en:\n(.*?)\n\n"
     r"Recordá imprimir al 100% / 'Tamaño real' \(sin 'Ajustar a página'\) y verificar la barra de 50\.0 mm en la Hoja A1 con regla\.",
     r"Salvo em:\n\1\n\nLembre de imprimir em 100% / 'Tamanho real' (sem 'Ajustar à página') "
     r"e de conferir com régua a barra de 50,0 mm na Folha A1."),
    (r"PNG (\d+) DPI Exportado", r"PNG \1 DPI exportado"),
    (r"Archivos guardados:\n(.*)", r"Arquivos salvos:\n\1"),
    (r"Archivo vectorial guardado:\n(.*)", r"Arquivo vetorial salvo:\n\1"),
    (r"Archivo\(s\) CAD con capas \(CONTORNOS, OCULTAS, EJES, COTAS, ROTULO\):\n(.*)",
     r"Arquivo(s) CAD com camadas (CONTORNOS, OCULTAS, EJES, COTAS, ROTULO):\n\1"),
    (r"La combinación «(.*)» ya está asignada a «(.*)»\.\n¿Reasignarla a «(.*)»\?",
     r"A combinação «\1» já está atribuída a «\2».\nPassar para «\3»?"),
    (r"Globo Nº (\d+) restaurado a posición automática\.", r"Balão Nº \1 restaurado à posição automática."),
    (r"Todos los globos restaurados a posición automática\.", r"Todos os balões restaurados à posição automática."),
    (r"Plano actualizado en escala exacta\.", r"Desenho atualizado em escala exata."),
    (r"Malla • (.*)", r"Malha • \1"),
    (r"Archivo de sesión actual: (.*)", r"Arquivo da sessão atual: \1"),
    (r"Compensación resultante: (.*)", r"Compensação resultante: \1"),
    (r"Abrir carpeta de registros: (.*)", r"Abrir a pasta de logs: \1"),
    (r"(.*)\nHacé clic para abrir otro archivo", r"\1\nClique para abrir outro arquivo"),
    (r"Malla pesada \((.*) triángulos\)\. Podés ajustar calidad de lienzo en ⚙ Ajustes → Rendimiento\.",
     r"Malha pesada (\1 triângulos). Você pode ajustar a qualidade da tela em ⚙ Configurações → Desempenho."),
))

# Textos HTML longos: a chave é o INÍCIO do original (>= 24 caracteres, único).
PT_PREFIX: Dict[str, str] = {
    "• <b>Abrir modelo o proyecto (.cota3d):</b>": (
        "• <b>Abrir modelo ou projeto (.cota3d):</b> Clique em <b>Abrir</b>, na área tracejada central, ou arraste um arquivo direto para a tela. "
        "Aceita CAD vetorial (<code>.STEP</code>, <code>.STP</code>, <code>.IGES</code>, <code>.IGS</code>, <code>.BREP</code>), "
        "malhas 3D (<code>.STL</code>, <code>.OBJ</code>, <code>.3MF</code>, <code>.GLB</code>, <code>.GLTF</code>, <code>.KN5</code>) e projetos salvos <code>.cota3d</code>.<br>"
        "• <b>Salvar projeto por aba (Salvar ▾ / Ctrl+S):</b> Salva toda a aba ativa (modelo vinculado, cotas manuais, corte A-A, rotação, parâmetros e legenda) em um arquivo <code>.cota3d</code> editável. Há também salvamento automático configurável, no estilo do Blender, nas Configurações.<br>"
        "• <b>Etiqueta do arquivo e selo:</b> Mostra o nome do modelo carregado (clique para trocar de arquivo) e se é <code>CAD</code> ou <code>Malha • triângulos</code>.<br>"
        "• <b>Imprimir e Exportar ▾:</b> Imprima em escala real 1:1 (<b>Ctrl+P</b>) ou exporte em <b>PDF Vetorial 1:1</b>, <b>PNG 300 DPI</b>, <b>PNG 150 DPI</b> ou <b>SVG</b> (folha atual).<br>"
        "• <b>Tema (☀ / ☾), Configurações (⚙) e Ajuda (?):</b> Alterne entre modo escuro/claro, abra as <b>Configurações (Ctrl+,)</b> para ajustar idioma, usabilidade, atalhos, desempenho e logs, ou consulte este guia.<br>"
        "• <b>Barra de status inferior e cancelar (Esc / ✕):</b> Arquivos pesados são carregados e projetados em segundo plano, com barra animada, sem travar a janela. "
        "Se escolheu o arquivo errado ou quer interromper um processo longo, pressione <b>Esc</b> ou clique no botão <b>✕</b> ao lado da barra de carregamento."
    ),
    "Podés ocultar o mostrar este panel": (
        "Você pode ocultar ou mostrar este painel a qualquer momento com <b>Ctrl+B</b> ou pela seta no topo:<br>"
        "• <b>Painel Esquerdo de Propriedades (indicadores de fábrica):</b> Todo parâmetro alterado em relação ao valor de fábrica é marcado em <b>laranja</b>, com um botão <b>↺</b> clicável para restaurá-lo. Use o <b>clique do meio</b> no título de qualquer seção para restaurar a seção inteira (e o <b>↺</b> no topo de PROPRIEDADES para restaurar tudo).<br>"
        "• <b>Peças / Corpos do Modelo:</b> Mostra as dimensões totais do modelo (<code>X × Y × Z mm</code>) e permite marcar ou desmarcar sólidos ou submalhas individuais (<code>Todas</code> / <code>Nenhuma</code>).<br>"
        "• <b>Vistas Ortográficas:</b> Escolha a norma de projeção — <b>ISO (IRAM 4501 — 1º Diedro)</b> ou <b>ANSI (3º Diedro)</b> — e ative/desative as vistas <i>Frontal</i>, <i>Superior</i>, <i>Lateral Dir.</i>, <i>Lateral Esq.</i>, <i>Inferior</i>, <i>Posterior</i>, <i>Isométrica</i> e <i>Cavaleira (45° — IRAM 4540)</i>.<br>"
        "• <b>Rotação do Modelo (±90°):</b> Gire a orientação inicial em passos exatos de -90° / +90° nos eixos <b>X</b>, <b>Y</b> ou <b>Z</b>, ou volte para <b>Resetar 0°</b>.<br>"
        "• <b>Corte / Seção (A-A):</b> Gere um plano de corte automático em tempo real (<b>Plano Z Horizontal</b>, <b>Plano X Transversal</b> ou <b>Plano Y Longitudinal</b>) "
        "e defina a posição exata com o controle deslizante ou digitando o valor em <b>%</b> ou <b>mm</b>.<br>"
        "• <b>Escala, Folha e Auto-Tiling:</b> Escolha a escala (<code>1:1 Real</code>, <code>1:2</code>, <code>1:5</code>, <code>1:10</code>, <code>1:20</code>, <code>2:1</code> ou <code>Ajustar a 1 folha</code>), o formato do papel (<code>A4</code>, <code>A3</code>, <code>A2</code>, <code>A1</code>, <code>Carta</code>, <code>Ofício</code>) e a orientação (<code>Auto</code>, <code>Vertical</code>, <code>Horizontal</code>). "
        "Com <b>Auto-tiling multifolha</b> você define a <i>Sobreposição</i>, o <i>Espaço entre vistas</i> e a compensação exata da impressora (<i>Calib. X %</i> / <i>Calib. Y %</i> / botão <i>Calibrar com régua (50 mm)...</i>).<br>"
        "• <b>Legenda Técnica (IRAM 4508):</b> Alterne entre o formato <i>Compacto (14 mm)</i> ou <i>Técnico IRAM / Escola Técnica (22 mm)</i> e personalize instituição, autor, projeto, título, folha, revisor, material e data com <b>seletor de calendário</b> (ou a data automática de hoje). Todos os dados ficam salvos em <code>config.json</code>.<br>"
        "• <b>Espessuras Técnicas (IRAM 4502):</b> Use predefinições (<i>Padrão IRAM</i>, <i>Fino / Detalhe</i>, <i>Grosso / Pôster</i>) ou ajuste manualmente, em mm, o contorno visível, as linhas ocultas, as linhas de cota e o tamanho do texto da cota.<br>"
        "• <b>Estilo, Grade e Geometria:</b> Selecione o tema do desenho (<i>Branco Técnico</i>, <i>Blueprint Clássico</i>, <i>CAD Escuro</i>), linhas ocultas tracejadas, passo da grade (mm), cotas gerais automáticas, <b>Unidade global das cotas</b> (<code>mm</code>, <code>cm</code>, <code>m</code>, <code>in</code>), barra de calibração de 50 mm, eixo vertical (<code>Z-up</code> / <code>Y-up</code>), unidades de origem do arquivo e <b>Ângulo das arestas da malha (°)</b> para filtrar facetas curvas em <code>.STL/.OBJ/.KN5</code>."
    ),
    "• <b>Pestañas de proyecto (Ctrl+T": (
        "• <b>Abas de projeto (Ctrl+T / ⧉ Duplicar):</b> Trabalhe com vários desenhos ou variantes na mesma janela. Duplicar uma aba compartilha o modelo 3D já em memória, sem recarregá-lo nem consumir mais RAM.<br>"
        "• <b>Comparar:</b> Abre a vista dividida lado a lado, alinhada, entre a aba ativa (A) e outra aba (B), com <b>zoom e deslocamento sincronizados</b> e uma tabela comparativa em tempo real com as diferenças (Δ mm e %) das dimensões e das cotas manuais.<br>"
        "• <b>Lupa 🔍 (Buscar propriedade) e Configurações (⚙):</b> Clique na lupa de <i>PROPRIEDADES</i> (ou pressione <b>Ctrl+F</b>) para ir na hora a qualquer parâmetro, com destaque piscante, e personalize os atalhos em <b>Configurações (⚙) → Atalhos de Teclado</b>.<br>"
        "• <b>Navegação e vista:</b> <b>Ajustar vista</b> enquadra o desenho completo; <b>Vista: Mosaico / Folha única</b> alterna entre ver todas as folhas ou percorrê-las uma a uma com <b>&lt; Anterior</b> / <b>Próxima &gt;</b>.<br>"
        "• <b>Mover vistas estilo Sims (Ctrl+Shift+V):</b> Reposicione livremente a <i>Isométrica</i>, a <i>Cavaleira</i> ou o <i>Corte A-A</i> (ou todo o <i>Bloco Ortográfico em grupo</i>, sem quebrar o alinhamento ISO/ANSI). A vista fica <b>verde</b> se couber nas margens sem sobreposição e <b>vermelha</b> se pisar em outra vista, nas cotas ou na legenda. Clique duplo ou clique do meio sobre uma vista restaura a posição automática.<br>"
        "• <b>Desfazer / Refazer unificado (Ctrl+Z / Ctrl+Y):</b> Recupere até 50 passos de parâmetros do painel lateral, movimento de vistas e cotas manuais em um único histórico.<br>"
        "• <b>Info / Coords:</b> Ativa o painel flutuante com os dados do modelo (arquivo, formato, peças ativas, triângulos/vértices, caixa envolvente, escala) e as coordenadas do cursor em tempo real (<i>Folha</i>, <i>Global</i> e <i>Relativa</i> desde o último clique).<br>"
        "• <b>Cotar (3 cliques):</b> <b>Clique 1 (P1)</b> → <b>Clique 2 (P2)</b> → <b>Clique 3</b> para posicionar a linha de cota do lado de fora. Segure <b>Ctrl</b> para o ímã OSNAP (centro, vértice ou aresta) e <b>Shift</b> para restringir a 0° / 90°. Clique direito reinicia a cota atual.<br>"
        "• <b>Ø / R (IRAM 4513):</b> Passe o mouse sobre qualquer círculo ou canto arredondado para destacá-lo; o <b>Clique 1</b> fixa o arco/furo e o <b>Clique 2</b> posiciona o braço de leitura. O <b>clique direito</b> antes do 2º clique alterna entre diâmetro (<b>Ø</b>) e raio (<b>R</b>).<br>"
        "• <b>Cancelar sem sair com Esc:</b> Enquanto mede com <i>Cotar</i> ou <i>Ø / R</i>, o <b>1º Esc</b> cancela a cota em andamento e o <b>2º Esc</b> sai da ferramenta. Além disso, o clique duplo na tela fica desativado durante a cotagem, para você não perder o zoom nem o foco."
    ),
    "• <b>Grips interactivos:</b>": (
        "• <b>Alças interativas:</b> Arraste qualquer <b>ponto azul</b> para mover as extremidades P1/P2 de uma cota linear, ou o <b>ponto verde</b> para ajustar a altura ou o braço de <i>Ø / R</i>.<br>"
        "• <b>Lista de Cotas Manuais:</b> Clique em <b>Cotas (N)</b> para mostrar ou ocultar o painel direito. Você pode ligar/desligar cotas individuais pela caixa de seleção, usar <b>↶ Desfazer (Ctrl+Z)</b> e <b>↷ Refazer (Ctrl+Y)</b> (até 50 passos), pressionar <b>Del</b> ou <b>Excluir</b>, usar <b>Limpar todas</b>, ou dar clique duplo / <b>Editar texto</b> para converter aquela cota para <code>mm / cm / m / in</code> ou escrever um texto próprio.<br>"
        "• <b>Cotas ancoradas à sua vista:</b> Cada cota manual fica vinculada à sua vista (Frontal, Superior, Lateral etc.) e acompanha a posição e a escala automaticamente quando você ativa o <i>Corte A-A</i> ou muda o tamanho da folha."
    ),
    "• <b>Verificación física 1:1:</b>": (
        "• <b>Verificação física 1:1:</b> No canto superior esquerdo da Folha A1 aparece uma <b>barra vermelha de 50,0 mm reais</b>. Ao imprimir em PDF ou papel, escolha sempre <i>Tamanho real / Escala 100%</i> (desative «Ajustar à página»).<br>"
        "• <b>Compensação por régua:</b> Se ao medir essa barra impressa com régua ou paquímetro o resultado for diferente de 50,0 mm (ex.: 49,4 mm), informe o valor medido em <b>Calibrar com régua (50 mm)...</b> e o Cota3D ajustará X/Y automaticamente nas próximas impressões.<br>"
        "• <b>Mosaicos multifolha:</b> Quando um desenho ultrapassa uma folha, cada folha inclui código de grade (<i>A1, B1, A2...</i>), linhas de sobreposição e marcas de registro para alinhar e colar as folhas sem erro."
    ),
    "<h3>Controles fijos del mouse y modificadores</h3>": (
        "<h3>Controles fixos do mouse e modificadores</h3>"
        "<table cellspacing='6' cellpadding='5' width='100%'>"
        "<tr><td><b>Esc</b></td><td>Cancela o carregamento/projeção em andamento ou a medição ativa (o 2º Esc sai de Cotar / Ø-R).</td></tr>"
        "<tr><td><b>Del (Delete)</b></td><td>Exclui a cota selecionada na lista <i>Cotas Manuais</i>.</td></tr>"
        "<tr><td><b>Roda do mouse</b></td><td>Zoom centrado na posição do cursor (configurável nas Configurações).</td></tr>"
        "<tr><td><b>Clique esquerdo + arrastar</b></td><td>Desloca a tela (pan) ou move as alças azuis/verdes de uma cota.</td></tr>"
        "<tr><td><b>Clique duplo na tela</b></td><td>Ajusta o desenho completo à tela (desativado durante a cotagem, para não perder o foco).</td></tr>"
        "<tr><td><b>Segurar Ctrl (em Cotar)</b></td><td>Ativa o ímã OSNAP preciso para centros de círculo, vértices e arestas.</td></tr>"
        "<tr><td><b>Segurar Shift (em Cotar)</b></td><td>Restringe o segundo ponto estritamente à horizontal (0°) ou à vertical (90°).</td></tr>"
        "<tr><td><b>Clique direito (em Ø / R)</b></td><td>Alterna o prefixo entre diâmetro (<b>Ø</b>) e raio (<b>R</b>) antes de fixar o braço.</td></tr>"
        "<tr><td><b>Clique direito (em Cotar 3 cliques)</b></td><td>Reinicia os cliques da medição linear atual.</td></tr>"
        "<tr><td><b>Clique do meio (roda) sobre um parâmetro</b></td><td>Restaura esse controle do painel lateral ao valor de fábrica (ou clique no <b>↺</b> ao lado do parâmetro).</td></tr>"
        "<tr><td><b>Clique duplo na aba do projeto</b></td><td>Renomeia a aba atual (ideal para comparar variantes com <b>Comparar</b>).</td></tr>"
        "<tr><td><b>Roda sobre o painel lateral</b></td><td>Rola somente a barra lateral (configurável nas Configurações).</td></tr>"
        "<tr><td><b>Clique duplo em uma cota da lista</b></td><td>Abre o editor para mudar a unidade (<code>mm/cm/m/in</code>) ou usar um texto personalizado.</td></tr>"
        "</table>"
    ),
    "<b>Guía rápida de uso</b><br>": (
        "<b>Guia rápido de uso</b><br>"
        "• <b>Abrir modelo:</b> Arraste um .STEP, .STL, .OBJ, .3MF, .GLB ou .KN5 para a tela, ou clique na área tracejada / botão <b>Abrir</b> (<b>Esc</b> ou <b>✕</b> cancela o carregamento).<br>"
        "• <b>Cotar linear (3 cliques):</b> Clique 1 (P1) → Clique 2 (P2) → Clique 3 (posicionar a cota do lado de fora). Segure <b>Ctrl</b> para o ímã (centro/vértice/aresta), <b>Shift</b> para 0°/90° e <b>Esc</b> para cancelar.<br>"
        "• <b>Cotar Ø / R (IRAM 4513):</b> Clique 1 sobre um círculo ou arco → Clique 2 para posicionar o braço (o clique direito alterna Ø ↔ R; <b>Esc</b> cancela).<br>"
        "• <b>Mover e desfazer cotas:</b> Arraste os pontos azuis/verdes de qualquer cota. <b>Ctrl+Z</b> desfaz, <b>Ctrl+Y</b> refaz e <b>Del</b> exclui.<br>"
        "• <b>Atalhos:</b> <b>Ctrl+P</b> Imprimir 1:1 · <b>Ctrl+,</b> Configurações · <b>Ctrl+B</b> Painel lateral · Clique duplo na tela = Ajustar vista."
    ),
    "• Proyecciones ortográficas alineadas": (
        "• Projeções ortográficas alinhadas (ISO IRAM 4501 / ANSI)\n"
        "• Escala exata 1:1, Auto-tiling multifolha e calibração da impressora com 50 mm\n"
        "• Cortes / Seções (A-A), legenda IRAM 4508 com calendário e exportação em PDF / SVG / PNG"
    ),
    "<b>Créditos</b><br>": (
        "<b>Créditos</b><br>"
        "Ideia original, design de produto, testes e direção técnica: "
        "<b>MBMR 3D Works (Rodrigo Gelso)</b><br>"
        "Arquitetura, desenvolvimento e engenharia de software: <b>Gemini (Antigravity)</b><br>"
        "<span style='color: #8c96a6; font-size: 10.5px;'>"
        "Motor 3D/HLR multipeça (CAD + malhas), cotagem interativa com OSNAP, "
        "exportação vetorial 1:1 (PDF/SVG/PNG/impressão), interface multiplataforma "
        "e compilação automatizada para Windows, Linux e macOS.</span>"
    ),
}

# Vocabulário para textos montados em tempo de execução (f-strings). Só roda em pt.
_WORDS = (
    (re.compile(r"\bhojas\b"), "folhas"),
    (re.compile(r"\bHojas\b"), "Folhas"),
    (re.compile(r"\bhoja\b"), "folha"),
    (re.compile(r"\bHoja\b"), "Folha"),
    (re.compile(r"\bPlano\b"), "Desenho"),
    (re.compile(r"\bEnsamble\b"), "Montagem"),
    (re.compile(r"\barchivos\b"), "arquivos"),
    (re.compile(r"\bDimensiones\b"), "Dimensões"),
    (re.compile(r"\bfuera del papel\b"), "fora do papel"),
    (re.compile(r"\bIncluye\b"), "Inclui"),
    # Painel Info / Coords (HUD)
    (re.compile(r"\bARCHIVO\b"), "ARQUIVO"),
    (re.compile(r"CAD Vectorial"), "CAD Vetorial"),
    (re.compile(r"Malla 3D"), "Malha 3D"),
    (re.compile(r"\bPiezas:"), "Peças: "),
    (re.compile(r"\bactivas\b"), "ativas"),
    (re.compile(r"\bMalla:"), "Malha: "),
    (re.compile(r"\btriángulos\b"), "triângulos"),
    (re.compile(r"Global plano"), "Global do desenho"),
    (re.compile(r"Relativa pieza"), "Relativa à peça"),
    (re.compile(r"fuera de vistas"), "fora das vistas"),
)


def lookup(text: str) -> Optional[str]:
    """Tradução pt-BR de um texto original em espanhol, ou None se não houver."""
    if not text:
        return None
    hit = PT_EXACT.get(text)
    if hit is not None:
        return hit
    for prefix, pt in PT_PREFIX.items():
        if text.startswith(prefix):
            return pt
    return None


def fix_pt(text: str) -> str:
    """Traduz texto dinâmico: tabela exata/prefixo; senão troca o vocabulário espanhol conhecido."""
    hit = lookup(text)
    if hit is not None:
        return hit
    for rx, rep in _PATTERNS:
        m = rx.fullmatch(text)
        if m:
            return m.expand(rep)
    out = text
    for rx, rep in _WORDS:
        out = rx.sub(rep, out)
    return out


def _pt_strict(text):
    """Só tabelas e padrões (sem troca de vocabulário): não mexe em mensagens de erro nem caminhos."""
    if not isinstance(text, str):
        return text
    hit = lookup(text)
    if hit is not None:
        return hit
    for rx, rep in _PATTERNS:
        m = rx.fullmatch(text)
        if m:
            return m.expand(rep)
    return text


# Idioma ativo? O app atualiza ao iniciar (config.json) e ao trocar de idioma.
ACTIVE = False
ACTIVE_LANG = "es"

_SUF_MID = "\nClic medio (rueda): restaurar valor de fábrica"
_RX_HOTKEY = re.compile(r"(.*) (\((?:Ctrl|Shift|Alt|F\d|Esc|Del|Supr)[^()]*\))", re.S)
_RX_RESTORE = re.compile(r"Restaurar «(.*)»", re.S)


def ui_translate(text, lang: Optional[str] = None):
    """Multi-language translator for dynamic tooltips & dialogs (all 8 languages)."""
    if not isinstance(text, str) or not text:
        return text
    lk = lang or ("pt" if ACTIVE else ACTIVE_LANG)
    if lk == "es":
        return text
    if lk == "pt":
        res_pt = pt_ui(text)
        if res_pt != text:
            return res_pt
    from i18n_ui_full import translate_text
    if text.endswith(_SUF_MID) and text != _SUF_MID.lstrip("\n"):
        base_tr = ui_translate(text[: -len(_SUF_MID)], lk)
        suf_tr = translate_text(_SUF_MID.lstrip("\n"), lk)
        return f"{base_tr}\n{suf_tr}"
    tr = translate_text(text, lk)
    if tr != text:
        return tr
    m = _RX_HOTKEY.fullmatch(text)
    if m:
        base = translate_text(m.group(1), lk)
        if base != m.group(1):
            return f"{base} {m.group(2)}"
    return text


def pt_ui(text):
    """Tradução de textos curtos da interface (dicas, nomes): tabela + sufixos conhecidos."""
    if not isinstance(text, str) or not text:
        return text
    if text.endswith(_SUF_MID) and text != _SUF_MID.lstrip("\n"):
        return pt_ui(text[: -len(_SUF_MID)]) + "\n" + PT_EXACT[_SUF_MID.lstrip("\n")]
    out = _pt_strict(text)
    if out is not text:
        return out
    m = _RX_RESTORE.fullmatch(text)
    if m:
        return f"Restaurar «{pt_ui(m.group(1))}»"
    m = _RX_HOTKEY.fullmatch(text)
    if m and lookup(m.group(1)) is not None:
        return f"{lookup(m.group(1))} {m.group(2)}"
    return text


def install_pt_hooks() -> None:
    """Routes QMessageBox and QWidget.setToolTip through the active non-Spanish language."""
    from PySide6.QtWidgets import QMessageBox, QWidget

    def wrap_box(orig):
        def f(parent, title, text, *args, **kwargs):
            lk = "pt" if ACTIVE else ACTIVE_LANG
            if lk != "es":
                title = ui_translate(title, lk)
                text = ui_translate(text, lk)
            return orig(parent, title, text, *args, **kwargs)
        return staticmethod(f)

    for name in ("question", "information", "warning", "critical"):
        setattr(QMessageBox, name, wrap_box(getattr(QMessageBox, name)))

    orig_tip = QWidget.setToolTip

    def set_tip(self, text):
        lk = "pt" if ACTIVE else ACTIVE_LANG
        orig_tip(self, ui_translate(text, lk) if lk != "es" else text)

    QWidget.setToolTip = set_tip
