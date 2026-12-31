# Tira continua y exportación a un PNG

Pulsa **Tira continua** sobre el lienzo para ver el capítulo como una sola
tira y editarlo ahí mismo, sin unir los archivos originales. La rueda desplaza
la vista; Ctrl + rueda cambia el zoom; **Ajustar** encaja el ancho de la página.

## Editar en la tira

La página que ocupa el centro de la vista es el lienzo normal, con un marco
cian. Todo lo que haces en una página suelta funciona igual ahí: detectar y
leer con OCR, dibujar, mover o borrar cajas, escribir y traducir texto,
limpiar, usar los pinceles, comparar y mover marcas de agua. Los procesos
del capítulo completo (OCR, limpieza o traducción de todas las páginas)
también se lanzan sin salir de la tira.

Las páginas de arriba y abajo se ven tal como quedarían al exportar, con
textos, limpieza y marcas. Para editar una de ellas:

- desplázate hasta que ocupe el centro de la vista, o
- haz clic en ella, o elígela en la columna de páginas.

Pasa a ser la página editable y la vista sigue exactamente en el mismo punto
de la tira. Las líneas discontinuas marcan dónde termina cada página.

Las páginas siguen separadas en el proyecto: una caja no puede cruzar de una
página a otra (se recorta al borde de la página editable) y el pincel solo
pinta dentro de ella. Los globos cortados entre dos páginas se siguen leyendo
enteros con el OCR del capítulo.

Las vistas de las páginas vecinas se actualizan solas al cambiar de página,
al terminar un proceso del capítulo, al deshacer o rehacer y al cambiar las
marcas de agua.

## Exportar

**Exportar tira** genera un solo PNG con las páginas en el orden del proyecto,
incluidos textos, retoques y marcas de agua. Conserva los píxeles originales;
si los anchos difieren, centra cada página sobre fondo blanco sin escalarla.
Los archivos nuevos se importan en orden natural: `1.png`, `2.png`, `10.png`.
Los proyectos existentes conservan el orden guardado.

## Memoria y cancelación

- Solo la página editable se carga a resolución completa, como en el modo de
  página. Alrededor se muestran las vecinas necesarias para cubrir la vista
  (como máximo tres por lado).
- Cada vecina se compone en un trabajador, fuera del hilo de interfaz, y se
  guarda reducida a 6 megapíxeles como máximo. Las que salen de la vista se
  descartan.
- Al cambiar de página, la que dejas se muestra al momento tal como estaba en
  pantalla y se recompone en segundo plano con los datos guardados.
- El PNG se escribe mediante zlib en bandas de 64 filas, página a página. No
  se crea un raster con la altura completa del capítulo. El destino se
  reemplaza al terminar; cancelar o fallar conserva el archivo anterior.

Un PNG único puede superar los límites de otros visores. Por ejemplo, el
PNG válido de 900 × 216 000 de la prueba supera el límite predeterminado de
píxeles de Pillow. La tira no necesita volver a abrir ese archivo: trabaja con
las páginas originales. No se desactivan límites globales del lector para
importar archivos gigantes.

## Comprobación de rendimiento

Prueba sintética local del 31 de octubre de 2026, Windows/CPU, páginas de
900 × 1800 de color uniforme. Se usa el mismo recorte de 900 × 3000 en ambos
capítulos; los tiempos miden geometría y composición, sin inferencia neuronal.

| Páginas | Altura virtual | Crear geometría | Primer recorte | Páginas decodificadas en caché | Caché RGB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 30 | 54 000 px | 0,18 ms | 57 ms | 3 | 14,58 MB |
| 300 | 540 000 px | 0,29 ms | 42 ms | 3 | 14,58 MB |

La exportación de 120 páginas a 900 × 216 000 tardó 4,29 s y produjo un PNG
de 1 009 488 bytes. El raster RGB completo habría ocupado 583,2 MB; no se
asignó. El pico observado del proceso, incluyendo las pruebas anteriores,
fue 94,9 MB. Son datos sintéticos de este equipo; páginas con texturas,
efectos, PSD o archivos de red tendrán otros tiempos y tamaños.

Los tests verifican recortes entre páginas, memoria de caché, PNG leído con
Pillow, cancelación, conservación de parches/marcas, el paso de una página a
otra al desplazarse sin saltos de vista, que las cajas no salgan de la página
editable y la integración real con los controles de la ventana.
Consulta también [la investigación estática de la referencia](reference-38-watermarks-strip.md).

## Cajas sobre el corte entre dos páginas

Una caja de texto puede cruzar el corte: dibújala o arrástrala más allá del borde
de la página. El texto se centra en la caja entera. La caja pertenece a la página
donde empezó; en la otra se ve su texto, y al exportar cada página lleva la mitad
que le toca.
