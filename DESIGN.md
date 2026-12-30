# KuroPanel Studio: interfaz de edición

El modo es **Operate**: leer el capítulo, detectar cajas, limpiar y rotular. El
contenido del lienzo tiene prioridad sobre los controles.

## Estructura

Arriba, la cabecera con el documento. Debajo, de izquierda a derecha:
herramientas, páginas, lienzo y la columna de paneles.

- Las herramientas (Procesar, Guión, Texto, SFX) están en una columna a la izquierda, con icono y nombre. Capas, la última, solo tiene botón si la ventana es baja y no cabe debajo de la herramienta: así las demás no cambian de sitio.
- Cada acción está en un solo sitio.
- Las páginas del capítulo quedan siempre a la vista en la columna de al lado.
  No son una herramienta: no ocupan el panel ni hay que ir a buscarlas.
- A la derecha, *Texto* reúne letras y efectos (`ui/style_panel.py`) y
  *Capas* queda debajo de cualquier herramienta. *Guión* ocupa toda la columna
  porque ya es la lista de las cajas.
- Las superficies encajan borde con borde y se separan con una línea de 1 px.
  Zoom, ajuste y número de página van en una barra propia bajo la página.
- Sin capítulo abierto solo se ven Abrir, la configuración y el inicio.

## Solo lo que hace falta

- Cada panel empieza con su nombre a la misma altura (`PanelHeading`), porque
  hay varios a la vez en la columna.
- Una explicación va en la descripción emergente, no en una línea fija.
- Un control sin efecto en ese momento no se muestra: los ajustes de un efecto
  apagado, *Comparar* sin limpieza, o un buscador con ocho elementos o menos.
- Lo que está activo nunca se oculta: un filtro puesto, una capa bloqueada, un error.
- Lo ocasional va en una sección plegada o en el menú de tres puntos del panel.

## Sistema visual

Los colores viven en `ui/theme.py`. La hoja `assets/styles/theme.qss` los
escribe como `@nombre` y los controles dibujados a mano usan `color("nombre")`.
No se escriben colores sueltos en los paneles.

- **Superficies**, de más oscura a más clara: `canvas` donde se apoya la página;
  `bg0` campos; `bg1` inicio; `bg2` cabecera, columnas y paneles; `bg3` botones;
  `bg4` y `bg5` encima de ellos. `divider` separa columnas, `rule` separa
  secciones y `line_field` rodea lo que se escribe o se elige.
- **Texto**: `text`, `text2`, `text3`, todos con contraste AA en cada superficie.
- **Coral `#FF5C4D`** (`accent`): una acción principal por panel, y la selección
  (`selected` de fondo). Para texto e iconos se usa `accent_text`, más claro.
  La segunda acción en importancia usa el papel `Accent`: botón neutro con el
  icono coral.
- **Estados**: `success`, `warning`, `error`, siempre con texto o icono.
- Outfit (`assets/fonts`, registrada como «KuroPanel UI») 13 px, 12 px para lo secundario, 15 px para títulos de panel y
  22 px para el inicio y los diálogos. Etiquetas en minúscula, sin mayúsculas.
- Radio de 4 px en insignias, 6 px en controles y 8 px en menús, avisos y
  diálogos. Espaciado de 4/8/12/16 px. Márgenes de 16 px en los paneles.
- Botones rellenos sin borde; campos y selectores más oscuros, con línea.
- Lo que se enciende o apaga en un panel es un `Switch`, con el nombre a la
  izquierda y el interruptor a la derecha. En diálogos, casillas.
- Las secciones plegables llevan una línea arriba y miden lo mismo en todos los
  paneles (44 px). Muestran a la derecha el valor elegido.
- Los iconos se dibujan para cada escala de pantalla en `ui/widgets/icons.py`.
- Cabecera de 48 px. Al estrechar la ventana, primero se oculta el nombre del
  documento y luego Abrir, Guardar y Exportar pasan a icono.
- En ventanas bajas las herramientas muestran solo el icono; por debajo de
  900 px de ancho, las miniaturas son más pequeñas.
- Un efecto es una línea con color y deslizador; en cero está apagado.
- Un valor corto va en la misma línea que su nombre (`field_row`).

## Movimiento

`ui/motion.py`. El estado cambia al instante; solo se anima cómo se dibuja.

| Qué | Duración | Para qué |
| --- | --- | --- |
| Pasar el ratón por un botón | 90 ms | se puede pulsar |
| Fila de la caja bajo el ratón | 90 ms | cuál es en Capas y Guión |
| Tirador de un deslizador | 90 ms | se puede arrastrar |
| Miniatura bajo el ratón | 90 ms | se puede abrir |
| Línea de tiempo de un aviso | lo que dura | cuánto queda; se para con el ratón encima |
| Icono de la herramienta elegida | 260 ms | cuál elegiste |
| Panel de la herramienta | 180 ms | el contenido cambió |
| Abrir una sección | 140 ms | de dónde sale el contenido |
| Avisos que se recolocan | 160 ms | cuál se fue |
| Llegada de una miniatura | 160 ms | la página ya cargó |
| Lista que viaja a otra página o caja | 180 ms | no perder el sitio; la rueda la detiene |
| Botón de Deshacer o Rehacer con el teclado | 220 ms | la tecla llegó, sin aviso encima |
| Barra de progreso | 200 ms | sin saltos |
| Paso completado en una página | 240 ms | qué página terminó |
| Guardar y copiar | marca durante 1,2 s | confirma la acción |
| Punto de Guardar | 120 ms | hay cambios sin guardar |
| Carpeta sobre el inicio | 100 ms | se puede soltar ahí |
| Capítulo reciente bajo el ratón | 110 ms | se puede abrir |
| Curva de iOS y macOS (`ui.motion.spring`, cúbica 0.32, 0.72, 0, 1) | 220 a 320 ms | sale al momento y se asienta despacio, sin pasarse |
| Interruptor | 220 ms | confirma el cambio; el tirador se estira mientras se pulsa |
| Control segmentado y herramienta activa | 280 ms | adónde fuiste |
| Entrada de un aviso | 320 ms | se nota sin destellos |
| Botón que se oscurece al pulsarlo | 220 ms | el clic llegó; todo el botón, sin onda |
| Llegada de los capítulos recientes | 160 ms, 40 ms entre uno y otro | cuáles son, sin destello |
| Marca de paso hecho en OCR, Traducir o Limpiar | 180 ms | la página ya tiene ese paso |
| Punto del botón Photoshop | 1,3 s cada 1,6 s | la página se sigue en vivo |
| Onda en el botón Photoshop | 220 ms | acaba de llegar un cambio |

Nunca se anima el lienzo, el zoom, el cambio de página, las cajas, los
pinceles, el tamaño de los paneles, los errores ni lo que se cierra. Se apaga
con los efectos de animación de Windows desactivados, si se elige el perfil
de bajo consumo (no cuando lo asigna «Automático») y en las pruebas (`KUROPANEL_MOTION=1` o `0` lo fuerza).

## Un lugar por acción

- Cabecera: abrir carpeta/proyecto/PSD, guardar, deshacer/rehacer,
  exportar página/capítulo/tira y elegir formato de página.
- Lienzo: zoom, ajuste, comparación, tira continua y navegación de páginas.
- Procesar: detección YOLO local, reconocimiento OCR, traducción y limpieza.
  Proveedor y modelo permanecen en una sola sección desplegable por proceso.
- Guión: texto final, OCR y gestión de cajas de la página. No repite
  navegación, zoom, progreso general ni acciones de archivo.
- La barra superior de progreso conserva cancelación y errores del lote.
  El pie de Procesar conserva el alcance y la acción principal al desplazar.

Las acciones contextuales de capas, copia y edición siguen disponibles.
La simplificación cambia dónde se encuentran los comandos, no los proyectos.
