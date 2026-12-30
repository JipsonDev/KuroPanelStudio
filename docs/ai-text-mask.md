# Máscara de texto con IA

## Problema

`ocr.onnx` es un detector de *regiones* de texto (PaddleOCR DB): marca la zona de
cada línea, no las letras. Toda la máscara se reconstruía después con heurísticas
de color. Cuando fallaban quedaban contornos blancos, brillos y restos de
onomatopeyas («no borra todo el texto»), o el crecimiento llegaba al contorno del
globo y el relleno lo pintaba («borra los bordes»).

## Solución

`core/ai_text_mask.py` usa la rama de segmentación de
[comic-text-detector](https://github.com/dmMaze/comic-text-detector), entrenada
con manga y cómics para marcar las letras píxel a píxel.

1. Se segmenta la caja YOLO más 53 px, a media resolución y con tamaño de
   entrada dinámico (`Models/comictextdetector_seg.onnx`, 65 MB).
2. Se conservan las letras de la caja, incluidas las que la caja cortó en la
   misma línea; el texto de un globo vecino no se toma.
3. Se rellenan los huecos de las letras y se añade el contorno o brillo
   pegado a ellas (hasta 14 px, contraste LAB > 28 respecto al fondo cercano).
4. Fondos con dibujo o degradado: la máscara de IA sustituye a la heurística y
   va a LaMa/MI-GAN.
5. Globos planos: se añaden las letras que faltaban y la máscara se recorta al
   interior del globo (papel conectado a las letras y lo que encierra). El
   contorno nunca forma parte del interior. Si el globo no se reconoce, se
   vuelve a las protecciones anteriores y solo se añaden las letras.
6. Los globos que la ruta de contorno validado ya resuelve no pasan por la IA.

`MASK_PIPELINE_VERSION` pasa a 49 y la caché distingue el interruptor.
Si el modelo falta (o es un puntero de Git LFS sin descargar) o no carga, la
limpieza sigue con la ruta heurística.

## Ronda 2: velocidad, onomatopeyas y degradados

- **INT8 en CPU.** `scripts/export_text_segmenter.py --calibration <carpeta>`
  crea `comictextdetector_seg_int8.onnx` con cuantización estática (QDQ,
  48 recortes de las páginas indicadas). En CPU se usa esa copia; con CUDA o
  DirectML, la FP32. Calibrado solo con el capítulo 51, en la página de
  HAREM 91 (no vista) la máscara coincide visualmente con FP32. IoU medio por
  caja frente a FP32: 0,95. En el contenedor de pruebas (Xeon con VNNI) la
  red es unas 18 veces más rápida; en CPU sin VNNI la ganancia será menor.
- **Contornos blancos.** Si un contorno blanco toca las letras, lo que
  encierra se añade cuando contiene letras. Las líneas finas encerradas (el
  contorno de un globo sobre página blanca) no se añaden, y si lo añadido
  supera el doble de la máscara se descarta.
- **Degradados.** En la ruta LaMa se ajusta una superficie cuadrática por
  canal al anillo de 6 px que rodea la máscara. Si explica el anillo (error
  p95 ≤ 5, variación ≥ 12 niveles, anillo completo dentro del recorte y
  máscara no mayor que tres veces el anillo), se pinta esa superficie
  (`gradient_fill`). Las ventanas translúcidas y el dibujo no cumplen y
  siguen en LaMa. Las dos páginas de prueba no tienen globos de degradado:
  esta ruta solo está validada con casos sintéticos.
- Si el modelo falla al cargar, no se vuelve a intentar hasta reiniciar.

## Ronda 3: globos de pensamiento puntiagudos y con huecos

La red marca el borde en zigzag de estos globos como si fuera texto. Tres arreglos:

- `_drop_drawn_lines` descarta componentes más largos que 2,2 veces el tamaño de una letra con poco relleno, y los trazos poco densos fuera de las filas de texto. Una fila de texto la definen letras densas con otra letra densa al lado; un trozo suelto de punta no crea una fila.
- La continuación por la misma línea no añade componentes que tocan el borde del recorte.
- `protect_drawn_lines` saca de la máscara los trazos de tinta largos y finos del color del borde que no son letras; `keep_components_near` deja solo lo cercano a las letras en el camino de relleno plano.

Banco sintético (12 globos: puntiagudo o nube, sobre arte, trama o blanco, con huecos de 0 o 6 px; caja ajustada al texto o al globo entero). Píxeles de texto sin borrar / píxeles del borde dañados:

| Caso | Sin IA, caja ajustada | Con IA, caja ajustada | Sin IA, caja del globo | Con IA, caja del globo |
|---|---|---|---|---|
| Puntiagudo sobre arte | 1830 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Puntiagudo sobre trama, huecos 6 | 0 / 158 | 0 / 281 | 0 / 0 | 0 / 0 |
| Puntiagudo sobre blanco, sin huecos | 1830 / 0 | 0 / 0 | 0 / 1094 | 0 / 291 |
| Puntiagudo sobre blanco, huecos 6 | 0 / 165 | 0 / 368 | 0 / 2869 | 0 / 898 |
| Nube (todos) | 0 / 0 | 0 / 0 | 0 / hasta 156 | 0 / hasta 13 |

El borde tiene unos 10 000 píxeles; lo que queda dañado son cortes pequeños en puntas que entran en la caja. Las páginas reales de prueba no cambian salvo una onomatopeya, que queda algo más limpia.

## Ronda 4: votar trazos enteros

En páginas reales la red marca más del 90 % de la tinta de una letra y casi nada
de la del borde (845 de 858 letras; 205 de 209 trazos de dibujo por debajo del
10 %). El daño venía de los pasos posteriores, que agrandan la marca píxel a
píxel para cubrir contornos y brillos. `core/stroke_vote.py` decide antes, por
trazo completo:

1. Mira si las letras están sobre papel (anillo de 4 a 9 px del mismo color, y
   más allá también). Sobre dibujo no decide nada y todo sigue como antes.
2. Un trazo largo que la red marcó solo en parte es una línea: lo marcado se
   retira de las letras, salvo que tenga forma de letra.
3. Al levantar las letras, los trazos largos que se alejan de ellas son dibujo.
   El contorno de una letra perfilada no se aleja: va pegado a ella.
4. Unas rayas que rodean el texto por todos los lados y siguen una curva son un
   globo de línea discontinua, aunque la red las marque como letras.
5. Lo votado como dibujo no lo puede borrar ningún paso posterior, tampoco el
   margen aprendido de las correcciones.

Sobre papel, el brillo se mide contra ese papel y no contra lo que haya a 14 px,
que en un globo pequeño ya es la página. Por eso antes se borraban enteros
globos negros y de color.

Banco sintético con verdad conocida: 14 estilos, texto centrado, cerca o tocando
el borde, sobre blanco o sobre dibujo, JPEG 88. El segundo lote (otra fuente,
otros tamaños, otros fondos) se generó después de ajustar el método; tras verlo
se ajustó la medida del papel al tamaño de la letra y se corrigió lo que
encontró la revisión del código.

| | 0.3.4 | Ahora |
|---|---|---|
| Lote 1, 336 máscaras: borde borrado, media | 10,2 % | 0,9 % |
| Lote 1: pierden más del 5 % del borde | 72 | 17 |
| Lote 1: texto sin borrar, media | 0,67 % | 0,79 % |
| Lote 2, 168 máscaras: borde borrado, media | 11,4 % | 2,1 % |
| Lote 2: pierden más del 5 % del borde | 43 | 14 |
| Lote 2: texto sin borrar, media | 0,42 % | 0,59 % |

En 77 cajas reales cambian 11 máscaras: el borde que se borraba queda entero y
las onomatopeyas salen igual o algo mejor. Lo que aún falla: letras pegadas al
borde de un globo pequeño o con trama sobre un dibujo cargado. Si una letra está
dibujada encima del borde, se conserva el borde y puede quedar parte de esa
letra. Un subrayado ondulado se conserva como dibujo.

## Ronda 5: reconocer la forma del globo

Quedaban dos fallos: las rayas largas de un globo discontinuo sobre blanco, y el
texto que llena el globo hasta el borde sobre un dibujo, donde no hay anillo de
papel que medir. `core/stroke_vote.py` busca ahora el globo entero:

- `closed_balloon`: el papel entre las letras llega hasta un borde liso, ovalado o
  rectangular. Una nube o un globo puntiagudo no cumplen y siguen con la ronda 4.
  El contorno de una onomatopeya se descarta: va siempre a la misma distancia de
  la letra, o la red lo marca casi entero.
- `_dashed_outline`: rayas o puntos de grosor parecido, tumbados sobre una misma
  curva y por todos los lados. Las filas de puntos suspensivos se descartan por
  los huecos entre filas.
- Una nube discontinua no queda plana sobre ninguna curva. Para ella sigue la
  comprobación de la ronda 4 (`_wavy_dashes`), que protege las rayas sin
  completar el texto.

Con el globo reconocido, su borde es dibujo y el texto se completa aunque la red
se salte una línea. Un trazo suelto que no sigue ninguna línea de texto se deja.

| Borde borrado, media | 0.3.5 | Ahora |
|---|---|---|
| Discontinuo sobre blanco, dos lotes difíciles (54) | 34,9 % | 2,0 % |
| Discontinuo sobre dibujo (72) | 25,2 % | 19,0 % |
| Negro sobre blanco (36) | 26,2 % | 1,1 % |
| Negro sobre dibujo (18) | 64,7 % | 21,7 % |

Esos lotes son más duros que los de la ronda 4: letra de 18 a 38 px, globos muy
pequeños y texto encima del borde. Lo que aún falla es casi todo de ese tipo:
globos diminutos sobre un dibujo cargado o del mismo color que el papel.

## Validación

Dos capítulos reales aportados por el usuario (54 cajas). Comparación visual
por caja frente a `v0.2.28`, mismas cajas YOLO, CPU:

- Ventanas de sistema con texto azul brillante: antes quedaban manchas azules;
  ahora se borra el texto y el brillo.
- Página promocional con letras grandes en contorno: antes quedaba la mitad
  del texto; ahora se borra entero.
- Onomatopeyas rojas o negras con contorno blanco: antes quedaba el contorno
  como un «fantasma» y trazos sueltos; ahora se borran. Una onomatopeya con
  núcleo negro grande todavía deja parte del trazo.
- 35 globos blancos: resultado igual que antes, contornos intactos.
- La marca de agua translúcida de bajo contraste sigue sin detectarse.

Coste: en un contenedor CPU lento de 4 núcleos, un capítulo largo de 49 cajas
pasó de 39 s a 85 s; la página corta de 5 cajas, de 25 s a 25–32 s. Con GPU
(CUDA o DirectML) la red usa el mismo proveedor que LaMa.

Pruebas: `tests/test_ai_text_mask.py` (41 casos sintéticos, sin modelo real).
Suite completa: 675 aprobadas; 3 fallos de `test_ui_workflow.py` ya existían
antes del cambio (credenciales y fuentes del sistema).

## Modelo y licencia

El modelo no se guarda en Git. Para generarlo (unos 65 MB):

```powershell
.\.venv\Scripts\python.exe -m pip install onnx
.\.venv\Scripts\python.exe -m scripts.export_text_segmenter
```

Sin él la app funciona como antes y el interruptor no tiene efecto. Los
archivos `.spec` lo incluyen en el instalador, así que hay que generarlo
antes de compilar.


`scripts/export_text_segmenter.py` descarga la exportación ONNX publicada por
manga-image-translator, comprueba su SHA-256, extrae la salida `seg` y la deja
con entrada dinámica. La salida es idéntica bit a bit a la del modelo completo.

comic-text-detector y manga-image-translator se publican bajo **GPL-3.0**.
Distribuir el instalador con este modelo puede implicar obligaciones de esa
licencia; revísalo antes de publicar una versión.
