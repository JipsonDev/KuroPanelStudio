"""Runtime translations for the editor's visible Qt controls.

Widget text is presentation only: project data, provider identifiers and OCR /
translation language settings keep their original values.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QGroupBox, QLabel, QLineEdit, QPlainTextEdit,
    QSpinBox, QTabBar, QTabWidget, QTextEdit, QWidget,
)


ES_TO_EN = {
    "Aplicar": "Apply",
    "En el capítulo": "Whole chapter",
    "Ignorar": "Ignore",
    "Quitar": "Remove",
    "Aprendido de tus correcciones": "Learned from your corrections",
    "Aplicar lo aprendido al traducir": "Apply what was learned when translating",
    "Olvidar lo aprendido de este proyecto": "Forget what this project taught",
    "Eliminar última": "Delete last",
    "Eliminar todas": "Delete all", "Eliminar todas las cajas…": "Delete all boxes…",
    "El traductor ve tus correcciones parecidas: qué escribiste y qué descartaste. El aspecto solo cambia en "
    "cajas que no hayas editado a mano y con al menos cinco correcciones que coincidan.":
        "The translator sees your similar corrections: what you wrote and what you rejected. The look only changes in "
        "boxes you have not edited by hand and with at least five corrections that agree.",
    "Copiar textos": "Copy texts", "Original y traducción de la página": "Original and translation of the page",
    "Original de la página": "Original text of the page", "Traducción de la página": "Translation of the page",
    "Original del capítulo": "Original text of the chapter",
    "Traducción del capítulo": "Translation of the chapter",
    "Repartir en las cajas": "Share out among the boxes", "Para cajas nuevas": "For new boxes",
    "Pone cada texto en su caja, en orden de lectura. Lo que sobre espera a las cajas nuevas. No toca el OCR.":
        "Puts each text in its box, in reading order. What is left waits for new boxes. The OCR is not touched.",
    "Guarda los textos: cada caja que dibujes tomará el siguiente.":
        "Keeps the texts: each box you draw takes the next one.",
    "Caja seleccionada": "Selected box",
    "Abrir proyecto editable": "Open editable project",
    "Nada que abrir": "Nothing to open",
    "Nombres repetidos": "Repeated names",
    "Hay imágenes con el mismo nombre en carpetas distintas. Suelta las de una sola carpeta.":
        "Some images have the same name in different folders. Drop the ones from a single folder.",
    "Suelta imágenes, un PSD o la carpeta de un capítulo.": "Drop images, a PSD or a chapter folder.",
    "Leyendo páginas y limpiezas…": "Reading pages and cleaned areas…",
    "Abrir proyecto editable…": "Open editable project…",
    "Arrastra una carpeta de imágenes o abre un proyecto guardado.": "Drop an image folder or open a saved project.",
    "Detecta las cajas en Procesar, revisa el texto y exporta desde la cabecera.": "Detect boxes in Process, review the text and export from the header.",
    "Detectar cajas · YOLO": "Detect boxes · YOLO",
    "Detección local de texto, sin usar la API.": "Local text detection, without API requests.",
    "Alcance de detección YOLO": "YOLO detection scope",
    "Detectar cajas de la página": "Detect page boxes",
    "Detectar cajas del capítulo": "Detect chapter boxes",
    "En lote se conservan las páginas que ya tienen cajas.": "Batch detection preserves pages that already have boxes.",
    "Reconocer texto · OCR": "Recognize text · OCR",
    "Lee las cajas detectadas y reutiliza el OCR guardado.": "Read detected boxes and reuse saved OCR.",
    "Exportar página, capítulo o tira continua": "Export page, chapter or continuous strip",
    "Página actual…": "Current page…",
    "Capítulo en páginas…": "Chapter as pages…",
    "Tira continua en PNG…": "Continuous strip as PNG…",
    "Formato de página: PNG": "Page format: PNG",
    "Formato de página: JPG": "Page format: JPG",
    "Formato de página: WEBP": "Page format: WEBP",
    "Formato de página: PSD": "Page format: PSD",
    "Abre un capítulo": "Open a chapter",
    "Cajas ya disponibles": "Boxes already available",
    "Todas las páginas ya tienen cajas. Puedes volver a detectar en una página desde Página actual.": "All pages already have boxes. You can detect again using Current page.",
    "Carga imágenes antes de detectar cajas en todo el capítulo.": "Load images before detecting boxes across the chapter.",
    "Detectando cajas del capítulo…": "Detecting chapter boxes…",
    "Detección YOLO del capítulo": "Chapter YOLO detection",
    "Usar ajuste equilibrado": "Use balanced preset",
    "Límite automático por capítulo": "Automatic limit per chapter",
    "22 % de ancho · 55 % de opacidad · alternar lados · unos 7.000 px entre centros · máximo 24 por capítulo. Reemplaza las posiciones manuales de todo el capítulo.":
        "22% width · 55% opacity · alternating sides · about 7,000 px between centers · up to 24 per chapter. Replaces manual positions throughout the chapter.",
    "Reduce la cantidad en capítulos largos. No limita las posiciones manuales ni la cantidad fija.":
        "Reduces the count in long chapters. Does not limit manual positions or the fixed count.",
    "Tira continua": "Continuous strip",
    "Exportar tira": "Export strip",
    "Ver y editar el capítulo como una tira continua · la página del centro se edita igual que una página normal":
        "View and edit the chapter as a continuous strip · the page in the middle edits like a normal page",
    "Guardar todo el capítulo en un solo PNG a resolución original":
        "Save the full chapter as one PNG at original resolution",
    "Exportar capítulo como tira": "Export chapter as a strip",
    "Desplázate o haz clic en otra página para editarla aquí mismo: OCR, cajas, texto y limpieza funcionan igual que en una página.":
        "Scroll or click another page to edit it right here: OCR, boxes, text and cleaning work just like on a single page.",
    "Abre un capítulo para ver sus páginas en tira.": "Open a chapter to see its pages as a strip.",
    "●  El modelo se cargará al primer uso": "●  The model will load on first use",
    "Primero revisa la máscara roja. Puedes borrar falsos positivos antes de aplicar la limpieza.":
        "Review the red mask first. You can erase false positives before cleaning.",
    "Pincel de máscara (M). Dibuja, revisa en rojo y luego aplica la limpieza":
        "Mask brush (M). Draw, review in red, then apply cleaning",
    "Parches de limpieza · no destructivo": "Cleaning patches · non-destructive",
    "Pinta sobre las zonas rojas que la limpieza no debe modificar.":
        "Paint over red areas that cleaning must not change.",
    "Ejecuta la detección antes de limpiar.": "Run detection before cleaning.",
    "⚠ El texto no cabe en el globo": "⚠ Text does not fit inside the balloon",
    # Window, navigation and empty state.
    "Espacio de edición de manhuas": "Manhua editing workspace",
    "Abrir": "Open", "Guardar": "Save", "Exportar": "Export",
    "Editar": "Edit", "Páginas": "Pages", "Capas": "Layers",
    "Procesar": "Process", "Guión": "Script", "Texto": "Text",
    "Efectos": "Effects", "Herramientas": "Tools", "Documento": "Document",
    "Abrir capítulo": "Open chapter", "Abrir proyecto": "Open project",
    "Guardar proyecto": "Save project", "Exportar página": "Export page",
    "Exportar capítulo": "Export chapter", "Comparar": "Compare",
    "Abrir carpeta del capítulo…": "Open chapter folder…",
    "Abrir archivo PSD/PSB…": "Open PSD/PSB file…",
    "Abrir capítulo (Ctrl+O) o archivo PSD/PSB": "Open a chapter (Ctrl+O) or PSD/PSB file",
    "Guardar proyecto (Ctrl+S)": "Save project (Ctrl+S)",
    "Exportar la página actual": "Export the current page",
    "Deshacer": "Undo", "Rehacer": "Redo",
    "Deshacer (Ctrl+Z)": "Undo (Ctrl+Z)", "Rehacer (Ctrl+Y)": "Redo (Ctrl+Y)",
    "Cambiar proyecto…": "Switch project…", "Configuración…": "Settings…",
    "Buscar actualizaciones…": "Check for updates…",
    "Buscar actualizaciones automáticamente al iniciar": "Check for updates automatically at startup",
    "Actualizaciones": "Updates",
    "Instala la aplicación de Windows para recibir actualizaciones automáticas.":
        "Install the Windows application to receive automatic updates.",
    "Sin actualizaciones": "No updates",
    "No se pudo buscar actualizaciones": "Could not check for updates",
    "Actualización disponible": "Update available",
    "Se descargará y verificará el instalador antes de cerrar la aplicación.":
        "The installer will be downloaded and verified before the application closes.",
    "El instalador local ya está verificado. Se abrirá al cerrar la aplicación.":
        "The local installer has been verified. It will open when the application closes.",
    "Actualizar ahora": "Update now", "Más tarde": "Later",
    "Proceso en curso": "Task in progress",
    "Espera a que termine antes de actualizar.": "Wait for it to finish before updating.",
    "Descargando actualización…": "Downloading update…",
    "Actualizando KuroPanel Studio": "Updating KuroPanel Studio",
    "No se pudo actualizar": "Could not update",
    "No se pudo abrir el instalador": "Could not open the installer",
    "Marca de agua…": "Watermark…", "Menú de aplicación": "Application menu",
    "Proyecto, configuración y marca de agua": "Project, settings and watermark",
    "Ocultar o recuperar paneles": "Hide or restore panels",
    "Ocultar o recuperar paneles (Ctrl+Shift+F)": "Hide or restore panels (Ctrl+Shift+F)",
    "TU PRÓXIMA PÁGINA": "YOUR NEXT PAGE",
    "Una historia empieza aquí": "A story begins here",
    "Abre tu capítulo": "Open your chapter",
    "Abre un capítulo o arrastra tus imágenes para empezar a editar.":
        "Open a chapter or drop your images here to start editing.",
    "Abrir una carpeta de imágenes (Ctrl+O)": "Open an image folder (Ctrl+O)",
    "Abrir PSD / PSB": "Open PSD / PSB",
    "01  Detectar y leer\n02  Limpiar y traducir\n03  Rotular y exportar":
        "01  Detect and read\n02  Clean and translate\n03  Typeset and export",
    "Siguiente página pendiente": "Next pending page",
    "Modo de enfoque": "Focus mode",
    "Quitar último retoque": "Remove last retouch",
    "Pincel de color": "Color brush", "Tampón de clonar": "Clone stamp",
    "Pincel corrector puntual": "Spot healing brush",
    "Restaurar original": "Restore original",
    "Pincel de máscara": "Mask brush", "Eliminar cuadro": "Delete box",

    # Pages and page status.
    "Sin capítulo cargado": "No chapter loaded",
    "Capítulo sin imágenes cargadas": "Chapter has no images loaded",
    "Dimensiones pendientes": "Dimensions pending",
    "Todas": "All", "Sin detectar": "Undetected",
    "Pendiente OCR": "OCR pending", "Pendiente traducción": "Translation pending",
    "Pendiente limpieza": "Cleaning pending", "Con error": "With errors",
    "Sin rotular": "Not typeset", "Rotuladas": "Typeset",
    "Buscar…": "Search…", "Buscar página…": "Search pages…", "Buscar página": "Search pages",
    "Filtrar páginas": "Filter pages",
    "Ver las páginas en varias filas": "Show pages in several rows",
    "Haz clic en una caja de la página.": "Click a box on the page.",
    "Ver las páginas en una fila": "Show pages in one row",
    "Invertir orden de visualización": "Reverse display order",
    "Ir a la siguiente página pendiente": "Go to next pending page",
    "Ir a la siguiente página pendiente del filtro (Ctrl+Alt+N)":
        "Go to next pending page in the filter (Ctrl+Alt+N)",
    "Opciones de imagen": "Image options", "Abrir página": "Open page",
    "Cajas detectadas": "Boxes detected", "OCR completado": "OCR complete",
    "Imagen limpiada": "Image cleaned", "Traducción completada": "Translation complete",
    "Página rotulada": "Page typeset",
    "Error de proceso en esta página": "Processing error on this page",
    "Estados del flujo de cada página": "Workflow status for each page",
    "D Detectada · O OCR · L Limpia · T Traducida · R Rotulada":
        "D Detected · O OCR · L Cleaned · T Translated · R Typeset",

    # Processing dock.
    "Capítulo cargado": "Chapter loaded", "Ocultar aviso de capítulo": "Dismiss chapter notice",
    "&Traducir": "&Translate", "&Limpiar": "&Clean",
    "Leer texto (OCR)": "Read text (OCR)",
    "Detecta las cajas y reconoce solo el texto pendiente.":
        "Detect boxes and recognize only pending text.",
    "Proveedor y modelo": "Provider and model", "Configura el motor de OCR": "Configure the OCR engine",
    "Escribe el identificador del modelo": "Enter the model ID",
    "Selecciona un modelo o escribe su identificador exacto de Alibaba Cloud":
        "Select a model or enter its exact Alibaba Cloud ID",
    "Selecciona un modelo o escribe el identificador disponible en tu cuenta.":
        "Select a model or enter the ID available in your account.",
    "Configurar proveedor OCR": "Configure OCR provider",
    "Abrir proveedor y modelo": "Open provider and model",
    "Detectar cajas de texto": "Detect text boxes", "Leer texto": "Read text",
    "Releer caja seleccionada": "Reread selected box",
    "Realiza una nueva solicitud al proveedor, aunque haya OCR guardado":
        "Send a new request to the provider, even if OCR is cached",
    "Se reutiliza el OCR guardado. Releer caja realiza una nueva solicitud.":
        "Saved OCR is reused. Rereading a box sends a new request.",
    "Sesión OCR: sin solicitudes": "OCR session: no requests",
    "Ajustes de detección": "Detection settings",
    "Sensibilidad, idioma y filtros": "Sensitivity, language and filters",
    "La detección usa el modelo local. Puedes detectar cajas antes de leer el texto.":
        "Detection uses the local model. You can detect boxes before reading text.",
    "tokens no reportados": "tokens not reported",
    "Traducir diálogo": "Translate dialogue",
    "Traduce el texto reconocido usando el glosario del proyecto.":
        "Translate recognized text using the project glossary.",
    "Configura el motor de traducción": "Configure the translation engine",
    "Configurar proveedor de traducción": "Configure translation provider",
    "Sin proyecto de traducción asignado": "No translation project assigned",
    "Traducir texto": "Translate text",
    "Limpiar página": "Clean page", "Limpiar capítulo": "Clean chapter",
    "Prepara la máscara, revisa los trazos y aplica la limpieza.":
        "Prepare the mask, review strokes and apply cleaning.",
    "Motor de limpieza": "Cleaning engine", "Modelo local y rendimiento": "Local model and performance",
    "Configurar motor de limpieza": "Configure cleaning engine",
    "Preparar limpieza": "Prepare cleaning",
    "Primero revisa la máscara roja. Puedes borrar falsos positivos antes de aplicar LaMa.":
        "Review the red mask first. You can erase false positives before applying LaMa.",
    "Aplicar limpieza": "Apply cleaning",
    "Control de calidad": "Quality control",
    "Comparar original, máscara protegida y resultado caja por caja":
        "Compare original, protected mask and result box by box",
    "Retoque manual": "Manual retouch",
    "Pinceles, restauración y máscara": "Brushes, restoration and mask",
    "Pintar (P)": "Paint (P)",
    "Pincel de color (P). Alt + clic toma un color del lienzo":
        "Color brush (P). Alt + click picks a canvas color",
    "Tampón de clonar (S)": "Clone stamp (S)",
    "Tampón de clonar (S). Alt + clic fija el origen de textura":
        "Clone stamp (S). Alt + click sets the texture source",
    "Corrector puntual (H)": "Spot healing (H)",
    "Corrector puntual (H). Pinta para mezclar y fusionar la textura circundante":
        "Spot healing (H). Paint to blend nearby texture",
    "Restaurar original (R)": "Restore original (R)",
    "Recupera con el pincel los píxeles exactos de la imagen original, sin quitar otros retoques":
        "Brush back exact source pixels without removing other retouches",
    "Crear máscara (M)": "Create mask (M)",
    "Pincel de máscara (M). Dibuja, revisa en rojo y luego aplica LaMa":
        "Mask brush (M). Draw, review in red, then apply LaMa",
    "Cuentagotas: toma un color del lienzo (también Alt + clic)":
        "Eyedropper: pick a canvas color (also Alt + click)",
    "Elimina el último parche del pincel, incluso si venía guardado en el proyecto":
        "Remove the latest brush patch, even if it was saved in the project",
    "Reparar antiguos": "Repair old strokes",
    "Elimina los trazos largos creados por el antiguo error de desplazamiento":
        "Remove long strokes created by the former offset bug",
    "Opacidad limpieza": "Cleaning opacity",
    "Caja seleccionada": "Selected box", "Página actual": "Current page",
    "Todo el capítulo": "Entire chapter", "Configurar OCR": "Configure OCR",
    "Configurar traducción": "Configure translation",
    "Lectura y portapapeles": "Reading and clipboard",
    "Opciones de copia y formato": "Copy and formatting options",
    "Flujo y lectura": "Workflow and reading",
    "Ajustes del pincel": "Brush settings",
    "Lectura manga · derecha → izquierda": "Manga reading · right → left",
    "Aplica la lectura de derecha a izquierda a todas las páginas del capítulo.":
        "Read right to left on every page of the chapter.",
    "Ordena las cajas de cada fila de derecha a izquierda y mantiene el avance de arriba abajo":
        "Order each row's boxes from right to left, then continue downward",
    "Autodetectar cajas de texto con YOLO": "Automatically detect text boxes with YOLO",
    "Detectar cajas (YOLO)": "Detect boxes (YOLO)",
    "Pincel máscara": "Mask brush", "Dibuja manualmente la máscara de limpieza": "Draw the cleaning mask manually",
    "Grosor del pincel": "Brush size",

    # Inspector, script and canvas.
    "Página anterior": "Previous page", "Página siguiente": "Next page",
    "El OCR completo aparecerá numerado aquí.": "Full OCR will appear here with numbers.",
    "Copiar página": "Copy page", "Copiar capítulo": "Copy chapter",
    "Pegar y distribuir texto": "Paste and distribute text",
    "Aplicar texto": "Apply text", "Eliminar seleccionadas": "Delete selected",
    "Exporta sin cajas visibles y conserva la resolución original.":
        "Export without visible boxes and preserve the original resolution.",
    "Página": "Page", "OCR de la página": "Page OCR",
    "Aplicar al terminar de escribir": "Apply when finished typing",
    "Gestión de cajas": "Box management", "Última": "Last",
    "Exportación final": "Final export",
    "Escribe la traducción...": "Enter the translation...",
    "Centrar en el lienzo": "Center on canvas",
    "Copiar traducción": "Copy translation",
    "Traducir los globos de la página activa": "Translate balloons on the active page",
    "Copiar todo el guión al portapapeles": "Copy the entire script to the clipboard",
    "Búsqueda y Reemplazo": "Find and Replace",
    "Texto a buscar...": "Find text...", "Reemplazar con...": "Replace with...",
    "Coincidir mayúsculas / minúsculas": "Match case",
    "Palabra completa": "Whole word", "Todo el proyecto": "Entire project",
    "Diálogos de la página": "Page dialogue", "Filtrar diálogos...": "Filter dialogue...",
    "Diálogo": "Dialogue", "Guión y Traducción": "Script and Translation",
    "Traducciones para cajas nuevas": "Translations for new boxes",
    "Pega una entrada por línea o separa párrafos con una línea vacía. Se omiten los números.":
        "Paste one entry per line or separate paragraphs with a blank line. Numbers are omitted.",
    "1. Primera traducción\n2. Segunda traducción": "1. First translation\n2. Second translation",
    "Preparar cola": "Prepare queue", "Vaciar": "Clear",
    "0 traducciones pendientes": "0 pending translations",
    "Reemplazar por": "Replace with", "Ámbito": "Scope",
    "Copiado": "Copied", "Contorno": "Outline", "Más efectos": "More effects",
    "Tira": "Strip", "Ver las páginas en dos columnas": "Show the pages in two columns",
    "Fuente del proyecto: diálogo, grito, narración… Cada rol trae su fuente, tamaño y color.":
        "Project font: dialogue, shout, narration… Each role brings its font, size and colour.",
    "Arrastra para mover · Ctrl + clic o Supr para borrar":
        "Drag to move · Ctrl + click or Delete to remove",
    "Arrastra para mover · Esquinas para redimensionar · Ctrl + clic para borrar":
        "Drag to move · Corners to resize · Ctrl + click to remove",
    "Arrastra para mover · Esquinas y lados para redimensionar · Ctrl + arrastrar esquina para escalar texto · Mayús + clic para seleccionar varias · Ctrl + clic o Supr para borrar":
        "Drag to move · Corners and sides to resize · Ctrl + drag a corner to scale text · Shift + click to select several · Ctrl + click or Delete to remove",
    "Lo rojo se va a borrar.":
        "Red areas will be erased.",
    "Añadir": "Add",
    "Pinta lo que falta por borrar (M). Alt quita; Shift + mover cambia el tamaño":
        "Paint what is still to be erased (M). Alt removes; Shift + move changes the size",
    "Pinta lo que la limpieza no debe tocar (N). Alt añade; Shift + mover cambia el tamaño":
        "Paint what cleaning must not touch (N). Alt adds; Shift + move changes the size",
    "Borra lo marcado en rojo (Intro)": "Erases what is marked in red (Enter)",
    "Descartar": "Discard", "Descartar máscara (Esc)": "Discard mask (Esc)",
    "Máscara lista": "Mask ready",
    "Pinta lo que falta por borrar y pulsa Intro. Con Alt quitas.":
        "Paint what is still to be erased and press Enter. Hold Alt to remove.",
    "Reentrenar con mis máscaras": "Retrain with my masks",
    "Volver a la IA original": "Go back to the original AI",
    "Ajusta la última capa de la IA con las máscaras que corregiste. Se hace en este equipo "
    "y solo se activa si mejora en cajas que no usó para aprender.":
        "Adjusts the last layer of the AI with the masks you corrected. It runs on this computer "
        "and is only used if it does better on boxes it did not learn from.",
    "Reentrenando la IA de borrado…": "Retraining the erasing AI…",
    "El reentrenamiento no mejoró la IA": "Retraining did not improve the AI",
    "IA de borrado ajustada": "Erasing AI adjusted",
    "IA original activa": "Original AI in use",
    "Tus máscaras corregidas se conservan para otro intento.": "Your corrected masks are kept for another try.",
    "Ya puedes reentrenar la IA de borrado": "You can now retrain the erasing AI",
    "Fuente del proyecto": "Project font",
    "Elegir proyecto de fuentes…": "Choose font project…",
    "Crear proyecto de fuentes…": "Create font project…", "Varias fuentes": "Several fonts", "Varios": "Several",
    "Máx.": "Max.", "Media": "Medium", "Negra": "Black",
    "Sin máscara pendiente": "No pending mask", "Ctrl+Z la recupera.": "Ctrl+Z brings it back.",
    "Pinta lo que falta por borrar": "Paint what is still to be erased",
    "Hay 30 máscaras corregidas. Está en Limpiar › Motor de limpieza.":
        "There are 30 corrected masks. It is in Clean › Cleaning engine.",
    "Diálogo, grito, narración… Cada rol trae su fuente, tamaño y color.":
        "Dialogue, shout, narration… Each role brings its font, size and color.",
    "Elige la biblioteca y el proyecto. La fuente de cada caja se elige arriba.":
        "Choose the library and the project. The font of each box is chosen above.",
    "La fuente de cada caja se elige arriba. El proyecto no cambiará durante este capítulo.":
        "The font of each box is chosen above. The project will not change during this chapter.",
    "Ahora elige arriba la fuente de cada caja.": "Now choose the font of each box above.",
    "Arrastra un PNG aquí": "Drag a PNG here",
    "Arrastra para comparar limpieza y original": "Drag to compare clean and original",
    "Abre un capítulo para comenzar": "Open a chapter to begin",
    "Editando en el lienzo · Tab pasa a la siguiente caja · Ctrl+Enter guarda · Esc cancela":
        "Editing on canvas · Tab goes to the next box · Ctrl+Enter saves · Esc cancels",
    "Para onomatopeyas: el texto se vuelve una forma que puedes curvar, inclinar y deformar.":
        "For sound effects: the text becomes a shape you can curve, slant and distort.",
    "Unir cajas": "Join boxes", "Ver todo": "Show all", "Abrir carpeta": "Open folder",
    "Ninguna capa con esa búsqueda": "No layer matches that search",
    "Ningún diálogo con ese texto": "No dialogue with that text",
    "Ninguna página con este filtro": "No page matches this filter",
    "Doble clic: volver al valor inicial": "Double click: back to the initial value",
    "Guardar proyecto (Ctrl+S) · Hay cambios sin guardar": "Save project (Ctrl+S) · There are unsaved changes",
    "Corregir el texto original (OCR)": "Correct the original text (OCR)",
    "Ctrl+Intro guarda · Esc cancela": "Ctrl+Enter saves · Esc cancels",
    "Texto original": "Original text", "Traducir solo esta caja": "Translate only this box",
    "Capítulo ya limpio": "Chapter already clean",
    "Para repetir una página, elige «Página actual».": "To repeat a page, choose “Current page”.",
    "Antes de exportar": "Before exporting", "Exportar igual": "Export anyway",
    "Queda algo por terminar": "Something is unfinished", "Ver": "Show",
    "Ir a la primera sin exportar todavía": "Go to the first one without exporting yet",
    "Caja bloqueada": "Locked box",
    "Desbloquea las cajas antes de unirlas.": "Unlock the boxes before joining them.",
    "No se pudo abrir la carpeta": "Could not open the folder", "No se pueden unir": "They cannot be joined",
    "Una de las cajas es la mitad de un globo cortado entre dos páginas.":
        "One of the boxes is half of a balloon cut between two pages.",
    "Restablecer zoom al 100%": "Reset zoom to 100%",
    "Original a la izquierda · limpieza a la derecha · arrastra el divisor":
        "Original on left · cleaned on right · drag the divider",
    "Comparar original y limpieza": "Compare original and cleaned",
    "Ocultar o mostrar panel de herramientas": "Hide or show tools panel",
    "Ocultar panel para ampliar el lienzo": "Hide panel to enlarge the canvas",
    "Ajustar imagen": "Fit image", "Mostrar panel de herramientas": "Show tools panel",
    "Abrir imágenes": "Open images", "Ajustar": "Fit", "Más": "More",
    "Traducir": "Translate", "Capa": "Layer",
    "EXPORTACIÓN FINAL": "FINAL EXPORT", 
    "TIPOGRAFÍA PROFESIONAL": "PROFESSIONAL TYPESETTING",
    "Sin proyecto tipográfico\nConfigúralo antes de comenzar el capítulo":
        "No typesetting project\nConfigure one before starting the chapter",
    "Selecciona primero una biblioteca y después un proyecto.":
        "Select a library first, then a project.",
    "Diálogo  ·  GRITOS  ·  Aa 123": "Dialogue  ·  SHOUTS  ·  Aa 123",
    "Modelo local": "Local model", 
    "Sin proyecto asignado · los términos nuevos no se conservarán":
        "No project assigned · new terms will not be saved",
    "●  LaMa se cargará al primer uso": "●  LaMa will load on first use",
    "●  Agrega la API key de Alibaba Cloud en Configuración":
        "●  Add the Alibaba Cloud API key in Settings",
    "Arrastra libremente las cuatro esquinas directamente sobre el SFX en el lienzo. Los valores permanecen editables aquí.":
        "Drag the four corners directly on the SFX canvas. Values remain editable here.",
    "P color · S clonar · H corrector · R restaurar · M máscara  |  Shift+mover: tamaño  |  Alt+clic: origen/color":
        "P paint · S clone · H heal · R restore · M mask  |  Shift+move: size  |  Alt+click: source/color",
    "Configuración guardada": "Settings saved",
    "Credenciales cifradas y flujo de IA actualizado.":
        "Credentials encrypted and AI workflow updated.",

    # Layers.
    "Región de texto": "Text region", "Esperando cambios": "Waiting for changes",
    "Imagen original": "Original image", "Base · resolución original": "Base · original resolution",
    "Imagen limpia": "Cleaned image", "Parches LaMa · no destructivo": "LaMa patches · non-destructive",
    "Limpieza automática": "Automatic cleaning", "Capas PSD": "PSD layers",
    "Pintura manual": "Manual paint", "Restauración original": "Original restoration",
    "Buscar por nombre o texto…": "Search by name or text…",
    "Renombrar capa": "Rename layer", "Duplicar capa": "Duplicate layer",
    "Mostrar u ocultar selección": "Show or hide selection",
    "Bloquear o desbloquear selección": "Lock or unlock selection",
    "Subir en el orden": "Move up", "Bajar en el orden": "Move down",
    "Alejar": "Zoom out", "Renombrar capa…": "Rename layer…", "Más opciones": "More options",
    "Sentido de lectura, copiar y pegar": "Reading direction, copy and paste",
    "Texto de toda la página": "Text of the whole page",
    "Eliminar varias cajas": "Delete several boxes",
    "Eliminar las cajas seleccionadas": "Delete the selected boxes",
    "Vista y orden de las páginas": "Page view and order",
    "Detalles del sistema": "System details",
    "Arrastra las cuatro esquinas del SFX en el lienzo para darle perspectiva":
        "Drag the four corners of the SFX on the canvas to give it perspective",
    "Busca el texto en este equipo, sin usar la API. En lote se conservan las páginas que ya tienen cajas.":
        "Finds the text on this computer, without using the API. A batch keeps the pages that already have boxes.",
    "Eliminar capa": "Delete layer", "Más acciones de capa": "More layer actions",
    "Aún no hay cajas de texto": "No text boxes yet", "Detectar cajas": "Detect boxes",
    "Buscar cajas de texto en la página actual": "Find text boxes on the current page",
    "Nombre de la capa:": "Layer name:", "Sin parches": "No patches",
    "Ocultar capa": "Hide layer", "Mostrar capa": "Show layer",
    "Desbloquear geometría": "Unlock geometry", "Bloquear geometría": "Lock geometry",
    "Mostrar u ocultar": "Show or hide", "Bloquear o desbloquear": "Lock or unlock",
    "Subir capa": "Move layer up", "Bajar capa": "Move layer down",
    "Abre una página para detectar texto": "Open a page to detect text",
    "Desbloquear capa": "Unlock layer", "Bloquear capa": "Lock layer",
    "El PSD se recarga después de guardarlo en Photoshop":
        "PSD reloads after you save it in Photoshop",
    "Recargar automáticamente después de guardar en Photoshop":
        "Reload automatically after saving in Photoshop",
    "Sincronizar PSD ahora": "Sync PSD now",

    # Typesetting, effects and SFX.
    "Selecciona una capa de texto": "Select a text layer",
    "Herramientas de texto": "Text tools",
    "Estilos rápidos": "Quick styles",
    "Diálogo": "Dialogue", "Grito": "Shout", "Pensamiento": "Thought",
    "Susurro": "Whisper", "Narración": "Narration",
    "Proyecto de fuentes": "Font project", "Fuente y color": "Font and color",
    "Ajuste al globo": "Balloon fit", "Opciones avanzadas": "Advanced options",
    "Estilos guardados": "Saved styles", "Fuente": "Font",
    "Tamaño máximo": "Maximum size", "Tamaño fijo": "Fixed size",
    "Ajustar fuente automáticamente": "Fit font automatically",
    "El texto se centra y mantiene distancia del borde detectado.":
        "Text is centered with clearance from the detected outline.",
    "El texto usa la caja rectangular y su margen interior.":
        "Text uses the rectangular box and its inner margin.",
    "El texto vertical usa la caja; el ajuste al globo queda en pausa.":
        "Vertical text uses the box; balloon fitting is paused.",
    "Compresión máxima": "Maximum condensing",
    "Margen interior de caja": "Box inner margin",
    "Comprimir antes de reducir": "Condense before shrinking",
    "Tipografía profesional": "Professional typesetting",
    "ESTILOS RÁPIDOS (1 CLIC)": "QUICK STYLES (1 CLICK)",
    "💬 Diálogo": "💬 Dialogue", "⚡ Grito": "⚡ Shout",
    "💭 Pensar": "💭 Thought", "🤫 Susurro": "🤫 Whisper",
    "📜 Narrar": "📜 Narration", "💥 SFX": "💥 SFX",
    "1 · Proyecto y rol": "1 · Project and role",
    "2 · Fuente de capa": "2 · Layer font",
    "3 · Composición": "3 · Composition",
    "4 · Apariencia": "4 · Appearance", "5 · Estilos": "5 · Styles",
    "Sin proyecto tipográfico": "No typesetting project",
    "Elige la biblioteca, el proyecto y luego el rol que usará esta capa.":
        "Choose the library, project and role for this layer.",
    "Puedes reemplazar la fuente aunque la capa tenga un perfil asignado.":
        "You can override the font even when the layer has a profile.",
    "Fuente manual · Segoe UI": "Manual font · Segoe UI",
    "Negrita": "Bold", "Extra negrita": "Extra bold",
    "Seminegrita": "Semibold",
    "Como fue escrito": "As written", "TODO MAYÚSCULAS": "ALL CAPS",
    "todo minúsculas": "all lowercase",
    "Vista previa de la fuente": "Font preview",
    "Ajustar tamaño de fuente automáticamente": "Fit font size automatically",
    "Ajustar texto ahora": "Fit text now",
    "Seguir contorno del globo": "Follow balloon outline",
    "Centra el texto dentro del área detectada y adapta cada línea al ancho seguro del globo.":
        "Center text in the detected interior and fit each line to the balloon's safe width.",
    "Forma de adaptación": "Shape mode",
    "Tipo de globo": "Balloon type",
    "Automático": "Automatic",
    "Diálogo": "Dialogue", "Grito": "Shout", "Cuadro": "Caption",
    "Diálogo · ovalado": "Dialogue · oval",
    "Grito · puntiagudo": "Shout · pointed",
    "Cuadro · rectangular": "Caption · rectangular",
    "Pensamiento · nube": "Thought · cloud",
    "Cuadro · narración": "Caption · narration",
    "SFX · onomatopeya": "SFX · sound effect",
    "Detectado: Pensamiento · puedes corregirlo aquí.":
        "Detected: Thought · you can correct it here.",
    "Detectado: SFX · puedes corregirlo aquí.":
        "Detected: SFX · you can correct it here.",
    "Elige el tipo de esta caja. Automático analiza el contorno; una elección manual tiene prioridad.":
        "Choose this box's type. Automatic analyzes the outline; a manual choice takes priority.",
    "Usa la fuente asignada a ese tipo en el proyecto.":
        "Uses the font assigned to this type in the project.",
    "Detectado: Diálogo · puedes corregirlo aquí.":
        "Detected: Dialogue · you can correct it here.",
    "Detectado: Grito · puedes corregirlo aquí.":
        "Detected: Shout · you can correct it here.",
    "Detectado: Cuadro · puedes corregirlo aquí.":
        "Detected: Caption · you can correct it here.",
    "Automático (según el globo)": "Automatic (by balloon)",
    "Ovalado / Elipse (Diálogo)": "Oval / Ellipse (Dialogue)",
    "Diamante / Puntiagudo (Gritos)": "Diamond / Pointed (Shouts)",
    "Rectangular (Cuadros)": "Rectangular (Boxes)",
    "Margen mínimo del globo": "Minimum balloon margin",
    "El programa aumenta este margen en globos grandes o con contornos gruesos para que las letras no toquen el borde.":
        "The app increases this margin for large balloons or thick outlines so letters stay clear of the edge.",
    "Centrado óptico": "Optical centering",
    "Detectar automáticamente": "Detect automatically",
    "Chino": "Chinese", "Japonés": "Japanese", "Coreano": "Korean",
    "Izquierda": "Left", "Centro": "Center", "Derecha": "Right",
    "Arriba": "Top", "Abajo": "Bottom",
    "Separación silábica en español": "Spanish hyphenation",
    "Separar palabras largas con guion": "Hyphenate long words",
    "Evitar palabras huérfanas": "Avoid orphan words",
    "Puntuación colgante": "Hanging punctuation",
    "Comprimir antes de reducir la fuente": "Condense before shrinking font",
    "Texto vertical": "Vertical text",
    "Componer el texto verticalmente": "Set text vertically",
    "⚠ El texto no cabe dentro del globo": "⚠ Text does not fit inside the balloon",
    "Color del texto": "Text color", "Personaje o narrador": "Character or narrator",
    "Selecciona una biblioteca…": "Select a library…",
    "Selecciona un proyecto…": "Select a project…",
    "Usar fuente manual": "Use manual font",
    "Proyecto activo": "Active project", "ROL PARA ESTA CAPA": "ROLE FOR THIS LAYER",
    "Estilo de la fuente": "Font style", "Formato de texto": "Text format",
    "TAMAÑO": "SIZE", "Reglas del idioma": "Language rules",
    "Escala manual": "Manual scale", "Escala horizontal": "Horizontal scale",
    "Escala vertical": "Vertical scale", "Alineación horizontal": "Horizontal alignment",
    "Posición vertical": "Vertical position", "Rotación": "Rotation",
    "MARGEN INTERIOR": "INNER PADDING",
    "Fijo para este capítulo": "Fixed for this chapter",
    "Listo para usar": "Ready to use",
    "Nombre del preset": "Preset name", "Activar trazo exterior": "Enable outer stroke",
    "Segundo trazo exterior": "Second outer stroke",
    "Relleno degradado": "Gradient fill", "Activar resplandor": "Enable glow",
    "Activar sombra": "Enable shadow", "Restablecer efectos": "Reset effects",
    "Efectos de texto": "Text effects", "Preset profesional": "Professional preset",
    "Color del trazo": "Stroke color", "Color del segundo trazo": "Second stroke color",
    "Color inicial": "Start color", "Color final": "End color",
    "Ángulo": "Angle", "Color del resplandor": "Glow color",
    "Sombra paralela": "Drop shadow", "Color de la sombra": "Shadow color",
    "Desplazamiento X": "X offset", "Desplazamiento Y": "Y offset",
    "Opacidad de sombra": "Shadow opacity", "Fusión": "Blend",
    "Trazo exterior": "Outer stroke",
    "Convertir esta capa en SFX vectorial": "Convert this layer to vector SFX",
    "Organizar automáticamente dentro de la caja": "Arrange automatically within the box",
    "Curva Bézier editable en el lienzo": "Editable Bézier curve on canvas",
    "Arco / curva": "Arc / curve", "Inclinación": "Tilt",
    "Expansión": "Expansion", "Impacto / rotación": "Impact / rotation",
    "Activar malla de deformación 3 × 3": "Enable 3 × 3 distortion mesh",
    "Restablecer perspectiva": "Reset perspective",
    "Conservar como forma editable": "Keep as editable shape",
    "Convertir texto a forma": "Convert text to shape",
    "SFX y texto especial": "SFX and special text",
    "Perspectiva por nodos": "Node perspective",

    # Settings and common dialogs.
    "Idioma de la interfaz": "Interface language", "Interfaz": "Interface",
    "Cambia los menús y controles de KuroPanel Studio. No modifica los idiomas de OCR ni de traducción.":
        "Change KuroPanel Studio menus and controls. OCR and translation languages stay unchanged.",
    "Configuración · Proveedores y seguridad": "Settings · Providers and security",
    "Credenciales": "Credentials", "Mostrar claves": "Show keys",
    "Clave guardada y cifrada para este usuario": "Key saved and encrypted for this user",
    "Pega aquí la clave del proveedor": "Paste the provider key here",
    "Sin configurar": "Not configured",
    "Los campos con puntos ya están guardados. Al pulsar Guardar se cifran con Windows DPAPI; si vacías un campo, esa clave se elimina.":
        "Masked fields are already saved. Save encrypts keys with Windows DPAPI; clearing a field removes that key.",
    "Modelo OCR": "OCR model", "URL de Alibaba OCR": "Alibaba OCR URL",
    "Copia la URL base de tu región y espacio de trabajo desde Model Studio. La clave y el modelo deben estar disponibles allí. Vacío usa el servidor internacional.":
        "Copy the base URL for your region and workspace from Model Studio. The key and model must be available there. Blank uses the international server.",
    "Proveedor de traducción": "Translation provider", "Modelo": "Model",
    "Idioma origen": "Source language", "Idioma destino": "Target language",
    "OCR y traducción": "OCR and translation",
    "Autoguardado (minutos)": "Autosave (minutes)",
    "Recargar PSD automáticamente al guardarlo en Photoshop":
        "Reload PSD automatically when saved in Photoshop",
    "Conserva el zoom, las cajas y los ajustes de capa al detectar Ctrl+S en Photoshop":
        "Keep zoom, boxes and layer settings when Ctrl+S is detected in Photoshop",
    "Sincronización PSD": "PSD sync", "Recuperación": "Recovery",
    "Las limpiezas permanecen como parches no destructivos; nunca se sobrescriben los originales.":
        "Cleaning stays as non-destructive patches; originals are never overwritten.",
    "Automático según el equipo": "Automatic for this computer",
    "Bajo consumo": "Low power", "Equilibrado": "Balanced",
    "Máximo rendimiento": "Maximum performance",
    "Automático (recomendado)": "Automatic (recommended)",
    "No descargar": "Do not unload",
    "Perfil de recursos": "Resource profile", "Procesador de modelos": "Model processor",
    "Liberar GPU sin uso": "Release idle GPU", "Caché de imágenes": "Image cache",
    "Comportamiento": "Behavior", "Rendimiento": "Performance",
    "1 página en RAM · texto solo en el área visible · sin precarga · 1 tarea de modelo.":
        "1 page in RAM · text only in the visible area · no preload · 1 model task.",
    "Página actual y vecinas · composición visible progresiva · 2 tareas de E/S.":
        "Current and nearby pages · progressive visible composition · 2 I/O tasks.",
    "Hasta 2 páginas vecinas por lado · cachés amplias · precarga y mayor paralelismo.":
        "Up to 2 nearby pages per side · larger caches · preloading and more parallelism.",
    "Automático usa la tarjeta gráfica cuando está disponible. Los lotes se ajustan a la VRAM libre y los modelos inactivos se descargan sin borrar OCR ni máscaras.":
        "Automatic uses the graphics card when available. Batches adapt to free VRAM and idle models unload without deleting OCR or masks.",
    "Perfiles de fuentes": "Font profiles",
    "Escribe el identificador del modelo OCR.": "Enter the OCR model ID.",
    "Configuración OCR": "OCR settings",
    "Guardar cambios": "Save changes", "Cancelar": "Cancel",
    "Marca de agua": "Watermark",
    "Medir solo el logo visible": "Measure visible logo only",
    "Adaptar al espacio libre": "Adapt to free space",
    "Márgenes y apariencia": "Margins and appearance",
    "Distancia entre centros": "Distance between centers",
    "Automática": "Automatic",
    "Sin reparto calculado": "No layout calculated",
    "Abre una página para ver el tamaño final.": "Open a page to see the final size.",
    "Sin logo visible. Selecciona un PNG con contenido.": "No visible logo. Select a PNG with content.",
    "El PNG no contiene un logo visible.": "The PNG contains no visible logo.",
    "Ignora el borde transparente del PNG al calcular el tamaño y la alineación.":
        "Ignore the transparent PNG border when calculating size and alignment.",
    "Distancia aproximada entre centros de marcas. Cero calcula una distancia según el ancho del capítulo.":
        "Approximate distance between watermark centers. Zero calculates a distance from chapter width.",
    "Adaptar busca otro lado en la misma zona si una caja de texto bloquea la posición elegida.":
        "Adapt tries another side in the same area if a text box blocks the chosen position.",
    "Arriba izquierda": "Top left", "Arriba centro": "Top center", "Arriba derecha": "Top right",
    "Centro izquierda": "Middle left", "Centro derecha": "Middle right",
    "Abajo izquierda": "Bottom left", "Abajo centro": "Bottom center", "Abajo derecha": "Bottom right",
    "Seleccionar PNG…": "Select PNG…", "Sin archivo seleccionado": "No file selected",
    "Repartir por el capítulo completo": "Distribute across the entire chapter",
    "Cantidad automática según la altura del capítulo": "Automatic count based on chapter height",
    "Columna alineada": "Aligned column",
    "Alternar izquierda y derecha": "Alternate left and right",
    "Evitar cajas de texto detectadas": "Avoid detected text boxes",
    "Dejar espacio en las uniones de páginas": "Leave space at page joins",
    "Mostrar previsualización durante la edición": "Show preview while editing",
    "Redistribuir esta página": "Redistribute this page",
    "Redistribuir todo el capítulo": "Redistribute entire chapter",
    "Tamaño, posición y apariencia": "Size, position and appearance",
    "Porcentaje del ancho de página": "Percent of page width",
    "Ancho exacto en píxeles": "Exact width in pixels",
    "Mantener dentro de la página": "Keep within page",
    "Quitar de página": "Remove from page",
    "Quitar de capítulo": "Remove from chapter",
    "Carga un PNG para comenzar.": "Load a PNG to begin.",
    "Distribución": "Distribution", "Tamaño": "Size",
    "Posición y alineación": "Position and alignment",
    "Margen horizontal": "Horizontal margin", "Margen vertical": "Vertical margin",
    "Modo de fusión": "Blend mode",
    "Separación mínima entre marcas": "Minimum watermark spacing",
    "Cantidad total en el capítulo": "Total count in chapter",
    "Seleccionar proyecto de trabajo": "Select working project",
    "Proyecto para este capítulo": "Project for this chapter",
    "Tipo de proyecto": "Project type",
    "Buscar proyecto por nombre…": "Search projects by name…",
    "Selecciona un proyecto": "Select a project",
    "Usar este proyecto": "Use this project",
    "Todos los proyectos": "All projects",
    "No hay proyectos que coincidan con la búsqueda.": "No projects match your search.",
    "Aquí verás las fuentes y el glosario asociados.":
        "Associated fonts and glossary will appear here.",
    "Este proyecto todavía no tiene fuentes asignadas.":
        "This project has no assigned fonts yet.",
    "Biblioteca de perfiles": "Profile library",
    "Selecciona una biblioteca y un proyecto": "Select a library and project",
    "Selecciona primero una biblioteca y un proyecto.":
        "Select a library and project first.",
    "Los perfiles se guardan automáticamente dentro del programa. Sigue el orden: crea un tipo, crea un proyecto y asigna sus fuentes.":
        "Profiles are saved automatically in the app. Create a type, then a project, then assign its fonts.",
    "Segoe UI\nAa 123  ·  DIÁLOGO  ·  漢字  ·  한글":
        "Segoe UI\nAa 123  ·  DIALOGUE  ·  漢字  ·  한글",
    "Selecciona un tipo": "Select a type", "Selecciona un proyecto": "Select a project",
    "1 · Biblioteca": "1 · Library", "2 · Proyecto de traducción": "2 · Translation project",
    "+ Crear": "+ Create", "Renombrar": "Rename", "Eliminar": "Delete",
    "Crear una nueva biblioteca, por ejemplo Manhwas":
        "Create a new library, for example Manhwas",
    "Crear un proyecto dentro de la biblioteca seleccionada":
        "Create a project in the selected library",
    "Fuentes y estilos del proyecto": "Project fonts and styles",
    "Plantillas:": "Templates:",
    "Buscar rol o fuente en este proyecto…": "Search roles or fonts in this project…",
    "Nombre del rol (ej: Diálogo, Gritos, Narrador…)":
        "Role name (e.g. Dialogue, Shouts, Narrator…)",
    "Buscar fuente instalada o del proyecto…": "Search installed or project font…",
    "Nombre del rol": "Role name", "Fuente tipográfica": "Font family",
    "Tamaño base": "Base size", "Grosor / Peso": "Weight",
    "Énfasis": "Emphasis", "Mayúsculas": "Capitalization",
    "Cursiva": "Italic", "Subrayado": "Underline", "Tachado": "Strikethrough",
    "Vista previa": "Preview",
    "Completa el nombre de uso y selecciona una fuente.":
        "Enter a role name and select a font.",
    "Vaciar la selección y crear una asignación independiente":
        "Clear selection and create a separate assignment",
    "+ Agregar asignación": "+ Add assignment",
    "Importar TTF/OTF…": "Import TTF/OTF…",
    "Copiar una fuente externa dentro de este proyecto":
        "Copy an external font into this project",
    "Glosario y contexto de traducción del proyecto":
        "Project glossary and translation context",
    "Se usa automáticamente al traducir. Puedes pegar JSON, CSV, tablas Markdown, original=traducción, original: traducción, flechas, Tab o texto libre. El sistema lo normaliza al guardar y la API mantiene esos términos.":
        "Used automatically for translation. Paste JSON, CSV, Markdown tables, original=translation, original: translation, arrows, tabs or free text. The app normalizes it when saving and the API keeps those terms.",
    "Guardar contexto": "Save context", "Copiar glosario": "Copy glossary",
    "Pegar y combinar": "Paste and merge", "Restaurar prompt": "Restore prompt",
    "Selecciona un proyecto para editar su contexto.":
        "Select a project to edit its context.",
    "Nuevo tipo de proyecto": "New project type",
    "Nombre del tipo (ejemplo: Manhwas):": "Type name (example: Manhwas):",
    "Nuevo proyecto": "New project",
    "Nombre del proyecto (ejemplo: Valiente):": "Project name (example: Valiente):",
    "Renombrar tipo": "Rename type", "Nuevo nombre del tipo de proyecto:": "New project type name:",
    "Eliminar tipo de proyecto": "Delete project type",
    "Renombrar proyecto": "Rename project", "Nuevo nombre del proyecto:": "New project name:",
    "Eliminar proyecto": "Delete project",
    "Cambios pendientes · se guardarán automáticamente.":
        "Pending changes · they will be saved automatically.",
    "Glosario copiado. Puedes pegarlo en otro proyecto o editor.":
        "Glossary copied. You can paste it into another project or editor.",
    "Nueva asignación: escribe un nombre y elige su fuente y estilo.":
        "New assignment: enter a name and choose its font and style.",
    "Importar fuente": "Import font",
    "Color de la fuente": "Font color",
    "Cambios sin guardar. Revisa el nombre y pulsa Guardar.":
        "Unsaved changes. Review the name and click Save.",
    "Normal (400)": "Normal (400)", "Seminegrita (600)": "Semibold (600)",
    "Negrita (700)": "Bold (700)",
    "Extra negrita (800)": "Extra bold (800)",
    "Prompt permanente": "Permanent prompt",
    "GLOSARIO · ORIGINAL → TRADUCCIÓN → CATEGORÍA → NOTA":
        "GLOSSARY · ORIGINAL → TRANSLATION → CATEGORY → NOTE",
    "Crea o selecciona primero un tipo de proyecto.":
        "Create or select a project type first.",
    "Como fue escrito (Original)": "As written (Original)",
    "Nombre de uso": "Role name", "Nombre que aparecerá en Texto:": "Name shown in Text:",
    "Fuente seleccionada:": "Selected font:",
    "No se encontró ninguna fuente con ese nombre.":
        "No font with that name was found.",
    "Las fuentes siguientes pertenecen solamente a este proyecto.":
        "The following fonts belong only to this project.",
    "MAYÚSCULAS": "CAPITALIZATION",
    "Selecciona un tipo y un proyecto antes de asignar fuentes.":
        "Select a type and project before assigning fonts.",
    "Selecciona una fuente válida de los resultados del menú.":
        "Select a valid font from the menu results.",
    "Selecciona un tipo y un proyecto antes de importar una fuente.":
        "Select a type and project before importing a font.",

    # Progress and status.
    "Sin imagen": "No image", "Sin operaciones medidas": "No measured operations",
    "●  Listo": "●  Ready", "●  Procesando": "●  Processing",
    "Detalles": "Details", "Ver detalle": "View details",
    "Cancelar operación en curso": "Cancel current operation",
    "Progreso de la operación": "Operation progress",
    "Error de proceso": "Processing error",
    "Listo": "Ready", "Procesando": "Processing", "Procesando…": "Processing…", "Completado": "Completed",
    "Sin imagen · 0 × 0 px": "No image · 0 × 0 px",
    # Section titles and field labels, in sentence case.
    "Ancho exacto": "Exact width",
    "Apariencia": "Appearance",
    "Archivo PNG": "PNG file",
    "Biblioteca": "Library",
    "Buscar": "Find",
    "Ciclos": "Cycles",
    "Control de calidad por caja": "Quality check by box",
    "Degradado": "Gradient",
    "Desenfoque": "Blur",
    "Grosor": "Thickness",
    "Grosor adicional exterior": "Extra outer thickness",
    "Imagen": "Image",
    "Interlineado": "Line spacing",
    "Máscara protegida": "Protected mask",
    "Onda": "Wave",
    "Opacidad": "Opacity",
    "Original": "Original",
    "Porcentaje": "Percentage",
    "Preset": "Preset",
    "Radio": "Radius",
    "Resplandor": "Glow",
    "Resultado + residuos": "Result + leftovers",
    "Trayectoria": "Path",
    "Trazo": "Stroke",
    # Docked interface
    "Elige un pincel. Shift + mover cambia su tamaño.": "Choose a brush. Shift + move changes its size.",
    "Pintar · Alt + clic toma un color": "Paint · Alt + click picks a color",
    "Clonar · Alt + clic fija el origen": "Clone · Alt + click sets the source",
    "Corregir · pinta sobre la mancha": "Heal · paint over the blemish",
    "Restaurar · recupera la imagen original": "Restore · brings back the original image",
    "Máscara · pinta lo que falta por borrar e Intro": "Mask · paint what is left to erase, then Enter",
    "Máscara · quita lo que no se debe borrar": "Mask · remove what must not be erased",
    "Máscara de texto con IA": "AI text mask",
    "Descartar máscara": "Discard mask",
    "Reparar trazos antiguos": "Repair old strokes",
    "Copiar": "Copy",
    "Pegar": "Paste",
    "Acercar": "Zoom in",
    "Ajustar la página a la ventana": "Fit the page to the window",
    "Estilo completo": "Full style",
    "Nombre del estilo": "Style name",
    "Pegar traducciones": "Paste translations",
    "Reparte el texto copiado entre las cajas, en su orden. No toca el OCR.": "Shares the copied text among the boxes, in their order. The OCR is not touched.",
    "No se eliminó nada": "Nothing was deleted",
    "La caja está bloqueada o no hay ninguna seleccionada.": "The box is locked, or none is selected.",
    "Configura la traducción": "Set up translation",
    "Falta el proveedor de traducción para procesar el capítulo.": "The translation provider is missing to process the chapter.",
    "No se encontró ese texto.": "That text was not found.",
    "Crear…": "Create…",
    "Narrador": "Narrator",
    "Olvidar lo aprendido": "Forget what was learned",
    "¿Olvidar lo aprendido en este proyecto?": "Forget what was learned in this project?",
    "Se borrarán sus ejemplos. Las cajas ya rotuladas no cambian.": "Its examples will be deleted. Boxes already typeset do not change.",
    "Olvidar": "Forget",
    "Buscar y reemplazar": "Find and replace",
    "Distinguir mayúsculas": "Match case",
    "Secciones de la configuración": "Settings sections",
    "Convertir en SFX vectorial": "Turn into vector SFX",
    "Forma": "Shape",
    "Acomodar las líneas en la caja": "Arrange the lines in the box",
    "Curva Bézier en el lienzo": "Bézier curve on the canvas",
    "Malla de deformación 3 × 3": "3 × 3 warp mesh",
    "Estilos": "Styles",
    "Ajustar el tamaño al globo": "Fit the size to the balloon",
    "Guardados": "Saved",
    "Arrastra aquí la carpeta con las páginas": "Drag the folder with the pages here",
    "Abrir carpeta…": "Open folder…",
    "Abrir proyecto guardado": "Open saved project",
    "Abrir PSD o PSB": "Open PSD or PSB",
}

# Short-lived operation names, warnings and progress copy also pass through
# the same presentation layer when a toast, menu or task bar is shown.
ES_TO_EN.update({
    "Color tomado": "Color picked",
    "Retoque eliminado": "Retouch removed",
    "Tiras eliminadas": "Strips removed",
    "Página copiada": "Page copied", "Capítulo copiado": "Chapter copied",
    "Caja copiada": "Box copied", "Texto distribuido": "Text distributed",
    "Capa eliminada": "Layer removed", "Capa consolidada": "Layer consolidated",
    "No se pudo sincronizar el PSD": "Could not sync PSD",
    "Proyecto asignado": "Project assigned", "Proyecto cambiado": "Project changed",
    "Preset guardado": "Preset saved", "Efectos copiados": "Effects copied",
    "Efectos pegados": "Effects pasted", "Estilo guardado": "Style saved",
    "Falta la marca": "Watermark missing", "Marca aplicada": "Watermark applied",
    "Tipografía aplicada": "Typesetting applied", "Detección YOLO": "YOLO detection",
    "OCR completado": "OCR complete", "OCR del capítulo": "Chapter OCR",
    "Traducción": "Translation", "Traducción del capítulo": "Chapter translation",
    "Máscara de texto": "Text mask", "Limpieza": "Cleaning",
    "Limpieza de capítulo": "Chapter cleaning",
    "Texto aplicado": "Text applied", "Exportación": "Export",
    "Exportación del capítulo": "Chapter export",
    "Proyecto guardado": "Project saved", "Proyecto abierto": "Project opened",
    "Pincel de color · P": "Color brush · P",
    "Trazo descartado": "Stroke discarded", "Capa bloqueada": "Layer locked",
    "Sin retoques": "No retouches", "Sin tiras": "No strips",
    "Proceso en curso": "Operation in progress", "Sin página": "No page",
    "Sin texto": "No text", "Caja sin texto": "Empty box",
    "Sin capítulo": "No chapter", "Portapapeles vacío": "Clipboard empty",
    "Nada que consolidar": "Nothing to consolidate",
    "Sin PSD activo": "No active PSD", "Imagen sincronizada": "Image synced",
    "Biblioteca cambiada": "Library changed",
    "Selecciona una capa": "Select a layer",
    "Sin efectos copiados": "No copied effects", "Sin proyectos": "No projects",
    "Proceso cancelado": "Operation cancelled",
    "No se pudo cargar la imagen": "Could not load image",
    "Carpeta no válida": "Invalid folder", "Cargar capítulo": "Load chapter",
    "No se pudo cargar el capítulo": "Could not load chapter",
    "Sin imágenes": "No images", "Abre un capítulo": "Open a chapter",
    "Selecciona una caja": "Select a box",
    "Sin cajas de texto": "No text boxes", "Sin OCR": "No OCR",
    "Glosario actualizado": "Glossary updated",
    "No hay regiones": "No regions", "Limpieza bloqueada": "Cleaning locked",
    "No hay cajas": "No boxes", "Sin máscara": "No mask",
    "Máscara cancelada": "Mask cancelled", "Capas bloqueadas": "Locked layers",
    "No hay cajas en el capítulo": "No boxes in the chapter",
    "Sin tinta detectada": "No text ink detected",
    "Sin limpieza para revisar": "No cleaning to review",
    "Sin máscara editable": "No editable mask",
    "Texto o capa faltante": "Missing text or layer",
    "Sin proyecto": "No project", "Proyecto incompleto": "Incomplete project",
    "Trabajo recuperado": "Work recovered",
    "Páginas no reconocidas": "Unrecognized pages",
    "PSD actualizado": "PSD up to date", "PSD pendiente": "PSD pending",
    "OCR ya disponible": "OCR already available",
    "OCR mediante API": "OCR via API",
    "Traducción ya disponible": "Translation already available",
    "No se pudo guardar": "Could not save", "No se pudo abrir": "Could not open",
    "No se pudo recuperar": "Could not recover",
    "Corrector puntual · H": "Spot healing · H",
    "Restaurar original · R": "Restore original · R",
    "Pincel de máscara · M": "Mask brush · M",
    "Editor de máscara": "Mask editor", "Cuentagotas": "Eyedropper",
    "Selecciones eliminadas": "Selections removed",
    "Función sin backend": "Function unavailable",
    "Se quitó el último parche manual de esta página.":
        "The latest manual patch on this page was removed.",
    "Se retiraron sus parches sin modificar la imagen original.":
        "Its patches were removed without changing the original image.",
    "Puedes pegarlos en una o varias capas seleccionadas.":
        "You can paste them onto one or more selected layers.",
    "Se restauró el cambio anterior.": "The previous change was restored.",
    "Se volvió a aplicar el cambio.": "The change was applied again.",
    "Las regiones reales se dibujaron sobre el canvas.":
        "Detected regions were drawn on the canvas.",
    "El texto reconocido se insertó en las cajas y en el panel de aplicación.":
        "Recognized text was inserted into boxes and the apply panel.",
    "Las traducciones quedaron editables por capa.":
        "Translations remain editable per layer.",
    "La máscara está lista para revisión.": "The mask is ready for review.",
    "La máscara revisada se aplicó sin modificar las zonas borradas.":
        "The reviewed mask was applied without changing erased areas.",
    "Se detectó un salto fuera del lienzo; no se modificó la imagen.":
        "A stroke jumped outside the canvas; the image was not changed.",
    "Desbloquea la capa de retoque antes de modificarla.":
        "Unlock the retouch layer before editing it.",
    "Esta página no tiene parches manuales.": "This page has no manual patches.",
    "No hay un parche manual que eliminar.": "There is no manual patch to remove.",
    "Esta página no tiene retoques guardados.": "This page has no saved retouches.",
    "No se encontraron parches con el patrón defectuoso.":
        "No patches with the faulty pattern were found.",
    "La máscara contenía un salto fuera del lienzo.":
        "The mask contained a stroke outside the canvas.",
    "Espera a que termine la tarea actual.": "Wait for the current task to finish.",
    "Abre un capítulo antes de copiar texto.": "Open a chapter before copying text.",
    "La página todavía no contiene OCR ni texto pendiente.":
        "This page has no OCR or pending text yet.",
    "El capítulo todavía no contiene OCR ni texto pendiente.":
        "This chapter has no OCR or pending text yet.",
    "La caja seleccionada todavía no contiene texto.":
        "The selected box has no text yet.",
    "Abre un capítulo antes de pegar texto.": "Open a chapter before pasting text.",
    "Copia primero el OCR o las traducciones.": "Copy OCR or translations first.",
    "Desbloquea la capa antes de eliminarla.": "Unlock the layer before deleting it.",
    "Desbloquea la capa antes de consolidarla.":
        "Unlock the layer before consolidating it.",
    "Esta capa necesita al menos dos parches.":
        "This layer needs at least two patches.",
    "Selecciona una página PSD o PSB para sincronizarla.":
        "Select a PSD or PSB page to sync.",
    "El preset debe partir de una capa de texto.":
        "The preset must start from a text layer.",
    "Copia primero los efectos de una capa.": "Copy effects from a layer first.",
    "Abre Ajustes para crear tu primer proyecto de traducción.":
        "Open Settings to create your first translation project.",
    "Elige la caja cuyo texto deseas componer.":
        "Choose the box whose text you want to typeset.",
    "Espera a que termine la limpieza, OCR o traducción antes de deshacer.":
        "Wait for cleaning, OCR or translation to finish before undoing.",
    "Espera a que termine la limpieza, OCR o traducción antes de rehacer.":
        "Wait for cleaning, OCR or translation to finish before redoing.",
    "No hay cambios anteriores.": "There are no earlier changes.",
    "No hay cambios posteriores.": "There are no later changes.",
    "No se aplicaron resultados de la tarea.": "No task results were applied.",
    "Arrastra una carpeta local que contenga imágenes.":
        "Drop a local folder containing images.",
    "Leyendo imágenes…": "Reading images…",
    "La carpeta no contiene imágenes compatibles.":
        "The folder has no supported images.",
    "Selecciona una carpeta con imágenes antes de ejecutar YOLO.":
        "Select an image folder before running YOLO.",
    "Haz clic en una caja antes de ejecutar OCR individual.":
        "Click a box before running OCR on it.",
    "Espera a que termine la operación actual.":
        "Wait for the current operation to finish.",
    "Selecciona una carpeta con imágenes antes de ejecutar OCR.":
        "Select an image folder before running OCR.",
    "Primero ejecuta Autodetectar texto (YOLO).":
        "Run automatic text detection (YOLO) first.",
    "Carga imágenes antes de ejecutar OCR por lote.":
        "Load images before running batch OCR.",
    "Detecta o dibuja cajas en las páginas primero.":
        "Detect or draw boxes on the pages first.",
    "Ejecuta OCR o escribe texto en las cajas antes de traducir.":
        "Run OCR or enter text in boxes before translating.",
    "Ninguna capa contiene texto original para traducir.":
        "No layer has source text to translate.",
    "Ejecuta la detección antes de usar LaMa.":
        "Run detection before using LaMa.",
    "Desbloquea la capa Limpieza automática.":
        "Unlock the Automatic cleaning layer.",
    "Detecta o dibuja una caja antes de limpiar.":
        "Detect or draw a box before cleaning.",
    "Haz clic en una caja del lienzo y pulsa Una capa.":
        "Click a canvas box and choose One layer.",
    "No se detectó tinta de texto dentro de las cajas.":
        "No text ink was detected inside the boxes.",
    "El borrador salió del lienzo y no se aplicó.":
        "The eraser went outside the canvas and was not applied.",
    "Primero genera y revisa la máscara OCR.":
        "Generate and review the OCR mask first.",
    "No se aplicó ninguna limpieza.": "No cleaning was applied.",
    "Carga imágenes antes de limpiar el capítulo.":
        "Load images before cleaning the chapter.",
    "Detecta o dibuja cajas en las páginas antes de ejecutar el lote.":
        "Detect or draw boxes on the pages before running the batch.",
    "Desbloquea la capa Limpieza automática para aplicar el resultado.":
        "Unlock the Automatic cleaning layer to apply the result.",
    "Ajusta las cajas al texto antes de limpiar.":
        "Fit boxes to the text before cleaning.",
    "Aplica primero la limpieza automática a una o más cajas.":
        "Apply automatic cleaning to one or more boxes first.",
    "Repite la detección de esta caja para reconstruirla.":
        "Detect this box again to rebuild it.",
    "Selecciona una capa y escribe su texto final.":
        "Select a layer and enter its final text.",
    "Abre un capítulo antes de guardar.": "Open a chapter before saving.",
    "Abre un capítulo antes de exportar.": "Open a chapter before exporting.",
    "Abre un capítulo antes de guardar el proyecto.":
        "Open a chapter before saving the project.",
    "No se encontró ninguna imagen original del proyecto.":
        "No original project image was found.",
    "Guárdalo como proyecto para conservar esta sesión.":
        "Save it as a project to keep this session.",
    "Desbloquea esa capa de retoque antes de pintar.":
        "Unlock that retouch layer before painting.",
    "Los encabezados no coinciden con las imágenes del capítulo.":
        "The headers do not match the chapter images.",
    "No se encontraron líneas para distribuir.":
        "No lines were found to distribute.",
    "El archivo activo ya coincide con Photoshop.":
        "The active file already matches Photoshop.",
    "OCR ya completado · sin solicitudes nuevas":
        "OCR already complete · no new requests",
    "Todas las cajas de esta página ya contienen OCR.":
        "All boxes on this page already have OCR.",
    "OCR del capítulo ya completado": "Chapter OCR already complete",
    "Todas las cajas del capítulo ya contienen OCR.":
        "All chapter boxes already have OCR.",
    "Haz clic en una caja antes de traducirla.":
        "Click a box before translating it.",
    "Página ya traducida · sin solicitudes nuevas":
        "Page already translated · no new requests",
    "Todas las cajas de esta página ya están traducidas.":
        "All boxes on this page are already translated.",
    "Capítulo ya traducido": "Chapter already translated",
    "Todas las cajas del capítulo ya están traducidas.":
        "All chapter boxes are already translated.",
    "Ninguna página contiene texto original para traducir.":
        "No page has source text to translate.",
    "Pinta sobre manchas o imperfecciones para fusionar la textura.":
        "Paint over marks or imperfections to blend the texture.",
    "Pinta para recuperar exactamente los píxeles de la imagen original.":
        "Paint to restore exact pixels from the original image.",
    "Pinta la máscara, revísala en rojo y pulsa Aplicar limpieza.":
        "Paint the mask, review it in red and click Apply cleaning.",
    "Pinta sobre las zonas rojas que LaMa no debe modificar.":
        "Paint over red areas that LaMa must not change.",
    "Haz clic sobre el color que deseas tomar.":
        "Click the color you want to pick.",
    "Se quitaron las regiones seleccionadas.":
        "Selected regions were removed.",
    "Configuración": "Settings",
    "Procesar capítulo completo": "Process whole chapter",
    "Detecta las cajas, lee el texto, limpia y traduce todo el capítulo, en ese orden. Se detiene en el primer problema y no repite lo que ya está hecho": "Detects boxes, reads the text, cleans and translates the whole chapter, in that order. Stops at the first problem and never repeats finished work",
    "Eliminar caja": "Delete box",
    "Eliminar caja (Supr)": "Delete box (Del)",
    "Importar contexto (.txt)": "Import context (.txt)",
    "Importar contexto (.txt)…": "Import context (.txt)…",
    'Importa el glosario, el contexto y el estilo de esta obra desde un .txt; incluye el prompt para obtenerlo': "Imports this series' glossary, context and style from a .txt; includes the prompt to obtain it",
    "Igualar tamaño de letra del capítulo": "Unify chapter font size",
    'Usa en todos los globos de diálogo el tamaño habitual del capítulo; los globos donde el texto no cabe siguen reduciéndolo': "Uses the chapter's usual size in every dialogue balloon; balloons where the text does not fit still shrink it",
    "Probar conexión": "Test connection",
    "Comprueba la clave, la región y el modelo con una sola solicitud.": "Checks the key, region and model with a single request.",
    "Envía una imagen pequeña con la clave, el modelo y la URL escritos aquí, sin guardarlos": "Sends a small image with the key, model and URL typed here, without saving them",
    "Proveedor OCR": "OCR provider",
    "Para comprobar una clave de OCR, pégala aquí y pulsa «Probar conexión» en la pestaña «OCR y traducción»; no hace falta guardar antes.": "To check an OCR key, paste it here and press “Test connection” in the “OCR and translation” tab; no need to save first.",
    "Listo para subir (cortado y .zip)…": "Ready to upload (sliced and .zip)…",
    "Exportar listo para subir": "Export ready to upload",
    "Altura de cada imagen": "Height of each image",
    "Ancho": "Width",
    "Formato": "Format",
    "Calidad": "Quality",
    "Crear también un .zip con las imágenes": "Also create a .zip with the images",
    "Carpeta": "Folder",
    "Cambiar…": "Change…",
    "Copiar prompt": "Copy prompt",
    "Guardar prompt como .txt…": "Save prompt as .txt…",
    "Abrir .txt…": "Open .txt…",
    "Importar al proyecto": "Import into project",
    "Todavía no hay nada que importar.": "Nothing to import yet.",
    "Quitar del capítulo…  (Supr)": "Remove from chapter…  (Del)",
    "Automático · según el fondo": "Automatic · by background",
    "Automático usa MI-GAN, más rápido, en fondos lisos y LaMa en texturas y degradados": "Automatic uses MI-GAN, faster, on flat backgrounds and LaMa on textures and gradients",
    "SFX": "SFX",
})


ES_TO_EN.update({
    "Recientes": "Recent",
    "Quitar de recientes": "Remove from recent",
    "Proyecto": "Project",
    "Hoy": "Today",
    "Ayer": "Yesterday",
    "1 página": "1 page",
    "Ya no está ahí": "It is no longer there",
    "El capítulo se movió o se borró. Lo quité de recientes.": "The chapter was moved or deleted. I removed it from recent.",
    "Atajos de teclado": "Keyboard shortcuts",
    "Atajos de teclado…": "Keyboard shortcuts…",
    "Buscar un atajo…": "Search a shortcut…",
    "Buscar un atajo": "Search a shortcut",
    "Ningún atajo con esa búsqueda": "No shortcut matches that search",
    "Las teclas de una sola letra no actúan mientras escribes en un campo.": "Single-letter keys do nothing while you type in a field.",
    "Lienzo": "Canvas",
    "Cajas": "Boxes",
    "Retoque": "Retouch",
    "Quitar de la máscara": "Remove from mask",
    "Acercar o alejar": "Zoom in or out",
    "Ver la página original mientras la mantienes": "See the original page while you hold it",
    "Escribir dentro de una caja": "Write inside a box",
    "Pasar a la caja siguiente o anterior al escribir": "Go to the next or previous box while writing",
    "Guardar el texto que escribes": "Save the text you are writing",
    "Cancelar el texto que escribes": "Cancel the text you are writing",
    "Añadir o quitar una caja de la selección": "Add or remove a box from the selection",
    "Cambiar el tamaño de la letra con la caja": "Scale the lettering with the box",
    "Tamaño del pincel": "Brush size",
    "Tamaño del pincel al mover": "Brush size while moving",
    "Tomar origen del tampón o color del pincel": "Pick the clone source or the brush colour",
    "Hacer lo contrario con el pincel de máscara": "Do the opposite with the mask brush",
    "Aplicar la máscara pendiente": "Apply the pending mask",
    "Descartar la máscara pendiente": "Discard the pending mask",
    "Ir a OCR, Traducir o Limpiar": "Go to OCR, Translate or Clean",
    "Rueda": "Wheel",
    "Clic": "Click",
    "Doble clic": "Double click",
    "Arrastrar esquina": "Drag corner",
    "Mover": "Move",
    "Intro": "Enter",
    "Supr": "Del",
    "Re Pág": "PgUp",
    "Av Pág": "PgDn",
    "o": "or",
    "Abriendo…": "Opening…",
    "En vivo": "Live",
    "Abrir esta página en Photoshop y ver aquí cada cambio al momento, sin guardar": "Open this page in Photoshop and see every change here at once, without saving",
    "Abriendo la página en Photoshop…": "Opening the page in Photoshop…",
    "Cada cambio de Photoshop se ve aquí al momento · clic para dejar de seguirla": "Every Photoshop change shows here at once · click to stop following it",
    "Editar en Photoshop en tiempo real": "Edit in Photoshop in real time",
    "Página abierta en Photoshop": "Page open in Photoshop",
    "Cada cambio se ve aquí al momento. No hace falta guardar.": "Every change shows here at once. No need to save.",
    "No se pudo abrir en Photoshop": "Could not open in Photoshop",
    "Se cerró en Photoshop. Los cambios que hiciste se quedan aquí.": "It was closed in Photoshop. The changes you made stay here.",
    "Photoshop tarda en responder": "Photoshop is slow to answer",
    "Si tiene una ventana o un aviso abierto, ciérralo y la página se abrirá.": "If it has a window or a notice open, close it and the page will open.",
    "Se dejó de seguir la página": "The page is no longer followed",
    "Desbloquea «Pintura manual»: ahí llegan los cambios de Photoshop.": "Unlock «Manual paint»: Photoshop changes arrive there.",
    "No encontré Photoshop instalado en este equipo.": "Photoshop was not found on this computer.",
    "El tamaño de la página cambió en Photoshop.": "The page size changed in Photoshop.",
    "Se perdió el enlace con Photoshop.": "The link with Photoshop was lost.",
    "Texto leído en esta página": "Text read on this page",
    "Página traducida": "Page translated",
    "Página limpiada": "Page cleaned",
    "Sin traducir": "Not translated",
    "Viendo el original · suelta O para volver": "Viewing the original · release O to go back",
})


PATTERNS = (
    (r"^Hace (\d+) días$", r"\1 days ago"),
    (r"^(\d+) páginas$", r"\1 pages"),
    (r"^YOLO completado · (\d+) página\(s\) procesadas$", r"YOLO complete · \1 page(s) processed"),
    (r"^(\d+) páginas en el capítulo\. El lote conserva las páginas con cajas\.$", r"\1 pages in the chapter. Batch detection preserves pages with boxes."),
    (r"^Tamaño final: (\d+) × (\d+) px · página (\d+) × (\d+) px$",
     r"Final size: \1 × \2 px · page \3 × \4 px"),
    (r"^(\d+) marca\(s\) en el capítulo\. Las zonas sin espacio pueden quedar sin marca\.$",
     r"\1 watermark(s) in chapter. Areas without room may remain unmarked."),
    (r"^(\d+) traducciones pendientes$", r"\1 pending translations"),
    (r"^(\d+) cajas: los cambios van a todas$", r"\1 boxes: changes go to all of them"),
    (r"^Editando capa (\d+) · los cambios se ven en tiempo real$",
     r"Editing layer \1 · changes appear live"),
    (r"^Fuente manual  ·  (.+)$", r"Manual font  ·  \1"),
    (r"^Rol (.+)  ·  (.+)$", r"Role \1  ·  \2"),
    (r"^Ya tienes la versión (\d+\.\d+\.\d+)\.$", r"You already have version \1."),
    (r"^KuroPanel Studio (\d+\.\d+\.\d+) está disponible\.\nVersión actual: (\d+\.\d+\.\d+)\.$",
     r"KuroPanel Studio \1 is available.\nCurrent version: \2."),
    (r"^Páginas \((\d+)\)$", r"Pages (\1)"),
    (r"^Carpeta: (.+?)(?: · (\d+) rotuladas)?$", None),
    (r"^(\d+) imágenes disponibles\.$", r"\1 images available."),
    (r"^(\d+) imagen disponible\.$", r"\1 image available."),
    (r"^Página (\d+) de (\d+)$", r"Page \1 of \2"),
    (r"^Caja (\d+)$", r"Box \1"),
    (r"^Capas PSD \((\d+)\)$", r"PSD layers (\1)"),
    (r"^Retoque · (\d+) parches$", r"Retouch · \1 patches"),
    (r"^(\d+) diálogos$", r"\1 dialogues"),
    (r"^(\d+) caja\(s\) sin traducir$", r"\1 untranslated box(es)"),
    (r"^(\d+) página\(s\) sin limpiar$", r"\1 page(s) not cleaned"),
    (r"^(\d+) texto\(s\) que no caben, en las páginas que abriste$",
     r"\1 text(s) that do not fit, in the pages you opened"),
    (r"^(\d+) página\(s\) limpiadas$", r"\1 page(s) cleaned"),
    (r"^(\d+) página\(s\) limpiadas · (\d+) ya lo estaban$", r"\1 page(s) cleaned · \2 already were"),
    (r"^(\d+) página\(s\) limpiadas · (\d+) bloqueadas$", r"\1 page(s) cleaned · \2 locked"),
    (r"^(\d+) página\(s\) limpiadas · (\d+) ya lo estaban · (\d+) bloqueadas$",
     r"\1 page(s) cleaned · \2 already were · \3 locked"),
    (r"^Página (\d+) · caja (\S+) · (\d+) de (\d+)$", r"Page \1 · box \2 · \3 of \4"),
    (r"^Reemplazado en la caja (\S+)$", r"Replaced in box \1"),
    (r"^(\d+) · (\d+) sin traducir$", r"\1 · \2 untranslated"),
    (r"^(\d+) reemplazo\(s\) hecho\(s\)\.$", r"\1 replacements made."),
    (r"^Reemplazado en la caja (\d+)$", r"Replaced in box \1"),
    (r"^Encontrado en la caja (\d+)$", r"Found in box \1"),
    (r"^Sesión OCR: (\d+) solicitud\(es\)$", r"OCR session: \1 requests"),
    (r"^●  Configura (.+) y su modelo$", r"●  Configure \1 and its model"),
    (r"^Configura (.+) y su modelo$", r"Configure \1 and its model"),
    (r"^Última: (.+) · (.+)$", r"Last: \1 · \2"),
    (r"^Detectado: ([\d.]+) GB RAM · (\d+) núcleos físicos · perfil recomendado: (.+)\.$",
     r"Detected: \1 GB RAM · \2 physical cores · recommended profile \3."),
    (r"^(\d+) máscara\(s\) corregidas de (\d+) necesarias\.$", r"\1 corrected masks of \2 needed."),
    (r"^(\d+) máscara\(s\) corregidas\.$", r"\1 corrected masks."),
    (r"^Has corregido: traducciones (\d+) · cajas (\d+) · máscaras (\d+)\. Margen de borrado aprendido: (.*)\. "
     r"Se guarda en este equipo\. Al traducir, las traducciones corregidas que más se parecen van "
     r"en la misma petición, como ejemplo\.$",
     r"You have corrected: translations \1 · boxes \2 · masks \3. Learned erasing margin: \4. "
     r"It is kept on this computer. When translating, the most similar corrected translations go "
     r"in the same request, as examples."),
    (r"^Traducido siguiendo (\d+) correcciones tuyas$", r"Translated following \1 of your corrections"),
    (r"^●  Traducido siguiendo (\d+) correcciones tuyas$", r"●  Translated following \1 of your corrections"),
    (r"^Usando la IA ajustada con (\d+) máscaras \((.*)\)\. (\d+) máscara\(s\) corregidas\.$",
     r"Using the AI adjusted with \1 masks (\2). \3 corrected masks."),
    (r"^Máscara (?:manual lista|editada) · ([\d.,]+) píxeles$", r"Mask edited · \1 pixels"),
    (r"^En cajas que no usó para aprender arregla el (\d+%) de lo que antes fallaba\. "
     r"Puedes volver a la original en Motor de limpieza\.$",
     r"On boxes it did not learn from it fixes \1 of what used to fail. You can go back in Cleaning engine."),
    (r"^(.+) · (\d+) rotuladas$", r"\1 · \2 typeset"),
    (r"^Proyecto: (.+) · glosario vacío$", r"Project: \1 · empty glossary"),
    (r"^Proyecto: (.+) · (\d+) términos? del glosario$", r"Project: \1 · \2 glossary terms"),
    (r"^(.+)  ·  (\d+) fuentes?  ·  (\d+) términos? en el glosario$", r"\1  ·  \2 fonts  ·  \3 glossary terms"),
)

EN_TO_ES = {english: spanish for spanish, english in ES_TO_EN.items()}


def translate_text(source: str, language: str) -> str:
    """Translate only known UI copy; never guess at user or document text."""
    if not source:
        return source
    if language != "en":
        return EN_TO_ES.get(source, source)
    direct = ES_TO_EN.get(source)
    if direct is not None:
        return direct
    for expression, replacement in PATTERNS:
        match = re.fullmatch(expression, source)
        if match:
            if replacement is None:  # folder name is user data
                return f"Folder: {match[1]}" + (f" · {match[2]} typeset" if match[2] else "")
            return match.expand(replacement)
    return source


class UiTranslator(QObject):
    """Translate static and newly updated Qt text without changing control IDs."""

    def __init__(self, app, language: str = "es") -> None:
        super().__init__(app)
        self.app = app
        self.language = language if language in {"es", "en"} else "es"
        self._busy = False
        app.installEventFilter(self)

    def set_language(self, language: str) -> None:
        self.language = language if language in {"es", "en"} else "es"
        for window in self.app.topLevelWidgets():
            self.refresh(window)

    def eventFilter(self, watched, event):
        if self._busy or self.language != "en":
            return False
        if event.type() == QEvent.Show and isinstance(watched, QWidget):
            self.refresh(watched)
        elif event.type() == QEvent.Paint and isinstance(
            watched, (QLabel, QAbstractButton, QGroupBox, QLineEdit,
                      QTextEdit, QPlainTextEdit, QSpinBox, QTabBar, QTabWidget, QComboBox),
        ):
            self._busy = True
            try:
                self._translate_one(watched)
                if isinstance(watched, QTabBar) and isinstance(watched.parentWidget(), QTabWidget):
                    self._translate_one(watched.parentWidget())
            finally:
                self._busy = False
        elif event.type() == QEvent.ToolTip:
            self._busy = True
            try:
                self._translate_one(watched)
            finally:
                self._busy = False
        return False

    def refresh(self, root: QObject) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            self._translate_one(root)
            for child in root.findChildren(QWidget):
                self._translate_one(child)
            for action in root.findChildren(QAction):
                self._translate_one(action)
        finally:
            self._busy = False

    def _field(self, obj, key: str, current: str, setter) -> None:
        source_key = f"_kuro_i18n_source_{key}"
        rendered_key = f"_kuro_i18n_rendered_{key}"
        language_key = f"_kuro_i18n_language_{key}"
        rendered = obj.property(rendered_key)
        if not current and rendered is None:
            return
        if rendered is not None and current == rendered and obj.property(language_key) == self.language:
            return
        if rendered is None or current != rendered:
            obj.setProperty(source_key, current)
        source = obj.property(source_key)
        translated = translate_text(str(source or ""), self.language)
        if current != translated:
            setter(translated)
        obj.setProperty(rendered_key, translated)
        obj.setProperty(language_key, self.language)

    def _indexed(self, obj, key: str, count: int, getter, setter) -> None:
        state = dict(obj.property(f"_kuro_i18n_{key}") or {})
        for index in range(count):
            current = getter(index)
            source, rendered = state.get(index, (current, None))
            if current != rendered:
                source = current
            translated = translate_text(source, self.language)
            if current != translated:
                was_blocked = obj.blockSignals(True)
                try:
                    setter(index, translated)
                finally:
                    obj.blockSignals(was_blocked)
            state[index] = (source, translated)
        obj.setProperty(f"_kuro_i18n_{key}", state)

    def _translate_one(self, obj) -> None:
        if not isinstance(obj, (QWidget, QAction)):
            return
        if obj.property("kuro_i18n_ignore"):
            return
        if isinstance(obj, QWidget):
            self._field(obj, "title", obj.windowTitle(), obj.setWindowTitle)
            self._field(obj, "tooltip", obj.toolTip(), obj.setToolTip)
            self._field(obj, "accessible", obj.accessibleName(), obj.setAccessibleName)
        if isinstance(obj, QAction):
            self._field(obj, "text", obj.text(), obj.setText)
            self._field(obj, "tooltip", obj.toolTip(), obj.setToolTip)
        if isinstance(obj, QLabel):
            self._field(obj, "text", obj.text(), obj.setText)
        elif isinstance(obj, QAbstractButton):
            self._field(obj, "text", obj.text(), obj.setText)
        elif isinstance(obj, QGroupBox):
            self._field(obj, "group_title", obj.title(), obj.setTitle)
        if isinstance(obj, (QLineEdit, QTextEdit, QPlainTextEdit)):
            self._field(obj, "placeholder", obj.placeholderText(), obj.setPlaceholderText)
        if isinstance(obj, QSpinBox):
            self._field(obj, "special_value", obj.specialValueText(), obj.setSpecialValueText)
        if isinstance(obj, QTabWidget):
            self._indexed(obj, "tabs", obj.count(), obj.tabText, obj.setTabText)
        if isinstance(obj, QComboBox) and obj.property("kuro_i18n_choices"):
            # Opt in only fixed choices with stable IDs. Project names, font
            # roles and model IDs are user data and must never be translated.
            indices = [index for index in range(obj.count()) if obj.itemData(index) is not None]
            if indices:
                state = dict(obj.property("_kuro_i18n_combo") or {})
                for index in indices:
                    current = obj.itemText(index)
                    source, rendered = state.get(index, (current, None))
                    if current != rendered:
                        source = current
                    translated = translate_text(source, self.language)
                    if current != translated:
                        was_blocked = obj.blockSignals(True)
                        try:
                            obj.setItemText(index, translated)
                        finally:
                            obj.blockSignals(was_blocked)
                    state[index] = (source, translated)
                obj.setProperty("_kuro_i18n_combo", state)
