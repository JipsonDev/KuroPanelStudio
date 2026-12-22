# Aprender de tus correcciones

`core/correction_memory.py` guarda ejemplos y busca los más parecidos. No es un
LLM ni entrena una red: con las pocas correcciones de una persona, la búsqueda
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

- Al exportar el capítulo, las cajas que dejaste sin tocar cuentan como «está
  bien así». Evita que unas pocas excepciones se vuelvan la regla.

## Borrado

- Al aplicar una máscara se compara la automática con la que dejaste. En globos
  lisos solo cuenta la tinta bajo el trazo, no el ancho del pincel.
- Con tres correcciones o más, la mediana reciente es el margen extra (máximo
  6 px), por separado para globos lisos y fondos con dibujo. Las máscaras que
  aplicas sin tocar pesan un 35 %.
- Una letra que la máscara no vio en absoluto no se arregla con margen: no
  enseña nada al programa, pero queda guardada como muestra.

## Archivos

En `%LOCALAPPDATA%\\ManhuaSuiteEditor\\Learning`:

- `corrections.json`: los ejemplos de cada proyecto, sin textos ni imágenes.
- `Masks`: hasta 300 recortes corregidos (página, máscara automática y
  corregida). Servirían para reentrenar la red de segmentación más adelante;
  hoy el programa no los usa. «Olvidar» no los borra: puedes borrar la carpeta.

## Límites

- Probado con casos sintéticos, no con tus capítulos.
- No aprende posición, curvatura de SFX ni efectos como brillo o sombra.
