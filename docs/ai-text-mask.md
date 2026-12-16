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
