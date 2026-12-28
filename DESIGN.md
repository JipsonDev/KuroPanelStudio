# KuroPanel Studio: interfaz de edición

El modo es **Operate**: leer el capítulo, detectar cajas, limpiar y rotular. El
contenido del lienzo tiene prioridad sobre los controles.

## Estructura

De arriba abajo: cabecera con el documento, las herramientas y la configuración;
página y panel de la herramienta; tira de páginas.

- Las siete herramientas (Capas, Editar, Procesar, Guión, Texto, Efectos, SFX)
  están en una barra en el centro de la cabecera y cambian el panel derecho.
- Las páginas del capítulo quedan siempre a la vista bajo el lienzo. No son una
  herramienta: no ocupan el panel ni hay que ir a buscarlas.
- Las superficies encajan borde con borde y se separan con una línea de 1 px.
  Zoom, ajuste y número de página van en una barra propia sobre el lienzo.
- Sin capítulo abierto solo se ven Abrir, la configuración y el inicio.

## Solo lo que hace falta

- El título de un panel no repite el nombre de la herramienta ya marcada arriba.
- Una explicación va en la descripción emergente, no en una línea fija.
- Un control sin efecto en ese momento no se muestra: los ajustes de un efecto
  apagado, *Comparar* sin limpieza, o un buscador con ocho elementos o menos.
- Lo que está activo nunca se oculta: un filtro puesto, una capa bloqueada, un error.
- Lo ocasional va en una sección plegada o en el menú de tres puntos del panel.

## Sistema visual

Los colores viven en `ui/theme.py`. La hoja `assets/styles/theme.qss` los
escribe como `@nombre` y los controles dibujados a mano usan `color("nombre")`.
No se escriben colores sueltos en los paneles.

- **Superficies**: `bg2` blanco en cabecera, paneles y menús; `canvas` el gris
  donde se apoya la página; `bg1` gris claro del inicio; `bg3` botones;
  `bg4` y `bg5` encima de ellos. `line` separa y `line_field` rodea lo que se
  escribe o se elige.
- **Texto**: `text`, `text2`, `text3`, todos con contraste AA en cada superficie.
- **Azul `#2456D8`** (`accent`): una acción principal por panel, y la selección
  (`selected` de fondo). La segunda acción en importancia usa el papel
  `Accent`: botón neutro con el icono azul.
- **Estados**: `success`, `warning`, `error`, siempre con texto o icono.
- Segoe UI 12 px, 11 px para lo secundario, 15 px para títulos de panel y
  22 px para el inicio y los diálogos. Etiquetas en minúscula, sin mayúsculas.
- Radio de 4 px en insignias, 6 px en controles y 8 px en menús, avisos y
  diálogos. Espaciado de 4/8/12/16 px. Márgenes de 16 px en los paneles.
- Botones rellenos sin borde; campos y selectores blancos con línea.
- Lo que se enciende o apaga en un panel es un `Switch`, con el nombre a la
  izquierda y el interruptor a la derecha. En diálogos, casillas.
- Las secciones plegables llevan una línea arriba y miden lo mismo en todos los
  paneles (44 px). Muestran a la derecha el valor elegido.
- Los iconos se dibujan para cada escala de pantalla en `ui/widgets/icons.py`.
- Cabecera de 52 px. Al estrechar la ventana, primero pasan a
  icono Abrir, Guardar y Exportar; si aún no caben, también las herramientas.
- Un valor corto va en la misma línea que su nombre (`field_row`).

## Movimiento

`ui/motion.py`. El estado cambia al instante; solo se anima cómo se dibuja.

| Qué | Duración | Para qué |
| --- | --- | --- |
| Pasar el ratón por un botón | 90 ms | se puede pulsar |
| Herramienta activa | 140 ms | adónde fuiste |
| OCR, Traducir, Limpiar | 140 ms | qué paso está activo |
| Interruptor | 120 ms | confirma el cambio |
| Abrir una sección | 140 ms | de dónde sale el contenido |
| Entrada de un aviso | 160 ms | se nota sin destellos |
| Barra de progreso | 200 ms | sin saltos |
| Paso completado en una página | 240 ms | qué página terminó |
| Guardar | marca durante 1,2 s | confirma Ctrl+S |
| Carpeta sobre el inicio | 100 ms | se puede soltar ahí |

Nunca se anima el lienzo, el zoom, el cambio de página, las cajas, los
pinceles, el tamaño de los paneles, los errores ni lo que se cierra. Se apaga
con los efectos de animación de Windows desactivados, con el perfil de bajo
consumo y en las pruebas (`KUROPANEL_MOTION=1` o `0` lo fuerza).

## Un lugar por acción

- Cabecera: abrir carpeta/proyecto/PSD, guardar, deshacer/rehacer,
  exportar página/capítulo/tira y elegir formato de página.
- Lienzo: zoom, ajuste, comparación, tira continua y navegación de páginas.
- Procesar: detección YOLO local, reconocimiento OCR, traducción y limpieza.
  Proveedor y modelo permanecen en una sola sección desplegable por proceso.
- Editar: edición de texto, OCR y gestión de cajas. No repite
  navegación, zoom, progreso general ni acciones de archivo.
- La barra superior de progreso conserva cancelación y errores del lote.
  El pie de Procesar conserva el alcance y la acción principal al desplazar.

Las acciones contextuales de capas, copia y edición siguen disponibles.
La simplificación cambia dónde se encuentran los comandos, no los proyectos.
