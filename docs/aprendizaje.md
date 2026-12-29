# Aprender de tus correcciones

## Traducción

El modelo de lenguaje que ya usas para traducir aprende de lo que le corriges,
sin entrenarlo ni llamarlo más veces:

- Cada caja recuerda lo que escribió el traductor (`machine_translation`). Si lo
  cambias, queda un ejemplo: original, versión descartada y versión buena. Si
  deshaces el cambio, el ejemplo desaparece.
- Al traducir se eligen hasta 12 ejemplos del mismo proyecto: los que más se
  parecen a los textos de la página y los 4 últimos. Van en la petición con
  «NO» y «SÍ». Qwen-MT los recibe como memoria de traducción. DeepL no admite
  ejemplos y no los usa.
- Traducir de nuevo una sola caja no incluye su propia corrección.
- Se guardan 600 como mucho y se borran con «Olvidar». «Aplicar lo aprendido al
  traducir» los activa o desactiva.

## Aspecto y borrado

`core/correction_memory.py` guarda ejemplos y busca los más parecidos. No es un
LLM ni entrena una red (salvo el reentrenamiento del borrado, que lanzas tú y se
explica más abajo): con las pocas correcciones de una persona, la búsqueda
por ejemplos funciona desde la tercera, se puede explicar y se puede olvidar.

## Typeo

- Cada caja corregida es un ejemplo: tipo de globo, tamaño respecto a la página,
  proporción, «¡!», puntos suspensivos y si el fondo es claro u oscuro.
- La marca de lo que elegiste (`user_style`) va en la propia caja. Por eso
  deshacer retira el ejemplo, y lo que aplica el programa no cuenta como tuyo.
- Se vota por grupos (fuente y rol, mayúsculas, color, contorno, tamaño).

| Uso | Ejemplos mínimos | Acuerdo |
|---|---|---|
| Sugerir en **Texto** | 3 | 70 % |
| Aplicar solo al traducir | 5 | 80 % |

- Al exportar el capítulo, las cajas que dejaste sin tocar cuentan en contra de
  cambiar. Nunca a favor: lo que eligió el programa no es prueba de tu gusto.
- «En el capítulo» y la traducción tampoco tocan cajas con un aspecto que ningún
  valor por defecto explica (por ejemplo, las rotuladas con versiones anteriores).
- «Quitar» devuelve lo que había antes, salvo lo que hayas editado después.
- «Olvidar» también recuerda no volver a aprender de las mismas cajas mientras
  no las cambies.

## Borrado

- Al aplicar una máscara se compara la automática con la que dejaste. En globos
  lisos solo cuenta la tinta bajo el trazo, no el ancho del pincel.
- Con tres correcciones o más, la mediana reciente es el margen extra (máximo
  6 px en globos lisos y 3 px sobre dibujo, por separado). Los globos con
  degradado no se ensanchan, porque su contorno no se reconoce. Las máscaras que
  aplicas sin tocar pesan un 35 %.
- Una letra que la máscara no vio en absoluto no se arregla con margen: no
  enseña nada al programa, pero queda guardada como muestra.

## Reentrenar la red de borrado

`core/mask_training.py`, desde *Limpiar → Motor de limpieza → Reentrenar con mis
máscaras*, a partir de 30 máscaras corregidas.

- Solo cambia la última capa de `comictextdetector_seg.onnx` (1024 pesos). Con
  tan pocas muestras, tocar más olvidaría lo que la red ya sabe. No necesita
  PyTorch.
- Un trazo de pincel no es una letra: solo enseña la tinta que hay debajo. Los
  trazos sobre dibujo no se usan.
- Se comprueba dejando fuera una cuarta parte de las cajas cada vez. La red nueva
  se activa si en esas cajas arregla al menos el 10 % de los píxeles que fallaban
  y estropea como mucho el 1 % de los que ya estaban bien.
- La original no se modifica. Si la red ajustada falta o está dañada, se usa la
  original.

Medido con el modelo real y páginas sintéticas de letra tenue (37 máscaras): en
recortes nuevos pasó de encontrar el 90,5 % del texto tenue al 100 %, y marcó de
más unos 60 a 80 píxeles por recorte de 420 × 300. Con trazos contradictorios se
rechazó, como debe. Tarda entre uno y tres minutos en una CPU de 4 núcleos.

## Archivos

En `%LOCALAPPDATA%\ManhuaSuiteEditor\Learning`:

- `corrections.json`: los ejemplos de cada proyecto. Solo los de traducción
  llevan texto. No contiene imágenes.
- `Masks`: hasta 300 recortes corregidos (página, máscara automática y
  corregida) para reentrenar la red. «Olvidar» no los borra: puedes borrar la
  carpeta.
- `comictextdetector_seg_usuario.onnx` y `reentrenamiento.json`: la red ajustada
  y su resultado. «Volver a la IA original» los borra.

## Límites

- Probado con casos sintéticos, no con tus capítulos.
- No aprende posición, curvatura de SFX ni efectos como brillo o sombra.
