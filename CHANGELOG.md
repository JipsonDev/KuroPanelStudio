# Historial de cambios

## 0.3.13 — Panel sin cortes y buscador de fuentes

- **Capas ya no se corta.** Sus filas, hasta «Imagen original», quedan a la vista en ventanas pequeñas y grandes; la lista de cajas se desplaza por dentro.
- **El buscador de fuentes enseña las coincidencias al escribir**, y Enter o un clic aplican la elegida. Volver a la fuente que la caja ya tenía, después de mirar otras, ahora la deja puesta.
- **El clic en una fila de Capas centra su caja en la página**, también en modo Tira.
- **El primer texto chino tras abrir el programa ya no lo para varios segundos**: con muchas fuentes instaladas, sus datos se cargan en los primeros segundos.
- El desplegable del rol de fuente termina en «…» cuando no cabe, en vez de cortar una letra.

## 0.3.12 — Recalcular el tamaño sin esperar

- **Al estirar una caja, el texto se recalcula mucho más rápido**, sobre todo con chino y japonés, que en la 0.3.10 habían quedado igual de lentos: el texto ya no va por detrás de la caja. Da las mismas líneas y tamaños.

## 0.3.11 — Cambiar la fuente de varias cajas sin parón

- **Cambiar la fuente o el tamaño de varias cajas a la vez ya no congela la ventana.** La caja activa cambia al momento y las demás una tras otra.
- **La primera vez que se usa una fuente cuyo nombre empieza por «[» ya no para el programa unos segundos.** Con miles de fuentes instaladas, sus datos se cargan poco a poco tras arrancar.

## 0.3.10 — Editar sin tirones

- **Estirar una caja, pasar por la lista de fuentes y cambiar el tamaño ya no congelan la ventana.** El reparto del texto en líneas es de 3 a 5 veces más rápido y da las mismas líneas. Al estirar, la caja sigue al ratón aunque el texto tarde en componerse.
- **Dos globos pegados ya no salen como una sola caja.** Si la detección da una caja sobre los dos y otra para cada uno, se queda con las de cada globo.
- **La marca del sitio repetida en el borde de cada página ya no se manda a leer.**

## 0.3.9 — Ctrl + clic y detección del capítulo

- **Ctrl + clic vuelve a borrar la caja**, como antes de la 0.3.0. Para elegir varias cajas usa Mayús + clic.
- **«Detectar cajas» en todo el capítulo ya no se salta una página por tener una caja suelta.** Si la página solo tiene cajas dibujadas a mano y sin leer, se conservan y se añaden las que faltan. Las páginas ya detectadas o con texto leído siguen sin tocarse, así una caja borrada no vuelve.

## 0.3.8 — Modo Tira sobre los cortes

- **Las páginas muy altas y anchas ya abren.** Una tira de 60.000 px de alto dejaba de abrirse a partir de 1.119 px de ancho: se veía la miniatura y el centro quedaba vacío.
- **Un globo partido entre dos páginas queda como un solo globo.** Al leerlo, la caja que lleva el texto pasa a cubrir las dos mitades, así el texto se compone en el globo entero. Al limpiar el capítulo, cada mitad se limpia viendo la otra, así no quedan letras junto al corte. Los cortes ya no se dibujan sobre la página: son marcas en el margen.
- **En modo Tira, el pincel de color y el de restaurar cruzan el corte.** Un solo trazo sigue en la página de arriba o de abajo, y se deshace de una vez. La máscara de limpieza, el clon y el corrector todavía se detienen en el corte.
- **En modo Tira, una caja de texto puede cruzar el corte entre dos páginas.** Dibújala o arrástrala sobre un globo partido: el texto se centra en la caja entera, se ve seguido en pantalla y al exportar sale la mitad que toca en cada página.

## 0.3.7 — Photoshop en tiempo real, recientes y atajos

- **Photoshop en tiempo real.** El botón «Photoshop», bajo la página, la abre en Photoshop sin sus textos. Cada cambio que hagas allí aparece en KuroPanel en menos de un segundo, sin guardar. Deshacer en Photoshop también lo deshace aquí. Lo que llega se guarda en la capa «Pintura manual», se exporta con la página y entra en el historial. Solo vuelve lo que cambiaste, así que el resto de la página no se toca. Necesita Photoshop instalado en Windows.
- **El inicio muestra tus últimos capítulos** con la miniatura de su primera página. Un clic lo abre; la × o Supr lo quitan de la lista. Si moviste o borraste la carpeta, desaparece solo.
- **Acabado al estilo de macOS e iOS**: esquinas más redondas, grises neutros, barras y avisos que flotan con sombra, interruptores verdes como los de iOS con un tirador que se estira al pulsarlo, deslizadores con tirador blanco, listas de opciones como botones, anillo de foco suave y barras de desplazamiento finas. Las animaciones usan la curva de iOS: salen al momento y se asientan despacio. Al pulsar un botón se oscurece entero y se suelta, en vez de la onda de antes.
- **Iconos nuevos**: todos se redibujaron con una sola línea redondeada y un poco más gruesa, para que se lean mejor en pequeño. Cambian sobre todo el engranaje, guardar, exportar, la papelera, deshacer y rehacer, recargar, las capas y los avisos. La herramienta elegida en la barra izquierda lleva su icono más marcado.
- **La detección encuentra más textos**: la página se mira una segunda vez en franjas más cortas, así la letra pequeña y los globos de un solo carácter ya no se pierden. Los títulos, logotipos y globos cortados por el borde, que antes se descartaban por grandes, ahora se revisan de cerca y se quedan con sus líneas. Tarda unas décimas más por página.
- **«?» o F1 abren los atajos de teclado**, con buscador. También está en el menú del engranaje.
- **Mantén pulsada la O para ver la página original**, sin limpieza ni textos; al soltarla vuelve tu trabajo.
- **OCR, Traducir y Limpiar muestran una marca** cuando la página ya tiene ese paso hecho.
- «Detectar cajas» ya no aparece dos veces: mientras está en Procesar, Capas no lo repite.
- Capas ocupa el sitio que la herramienta deja vacío, en vez de quedarse siempre con el mismo alto.
- Un error se lee antes: su icono va delante del mensaje y la barra cambia de color.
- En Guión, el número de una caja sin traducir se ve en otro color y «Diálogo» ya no se repite en cada fila.

## 0.3.6 — globos discontinuos y globos negros

- **Los globos de línea discontinua conservan su borde**, también sobre página blanca y con el texto pegado. El programa reconoce la forma del globo aunque la línea esté cortada en rayas largas, cortas o puntos.
- **Los globos negros o de color con el texto hasta el borde se limpian enteros por dentro** sin perder el contorno. Si la IA se salta una línea de texto de un globo reconocido, se completa.
- Los dibujos dentro del globo (una cara, un corazón) no se toman por texto.

## 0.3.5 — la limpieza respeta los bordes

- **La limpieza ya no se come el borde de los globos.** La IA decide trazo por trazo qué es letra y qué es borde o dibujo, y el borde queda protegido hasta el final. En 504 globos de prueba, los que perdían más de un 5 % del borde pasan de 115 a 31. Mejora sobre todo en globos negros, de color, con degradado, puntiagudos, de línea discontinua o con el texto pegado al borde.
- El margen que el programa aprende de tus correcciones tampoco puede pisar el borde.

## 0.3.4 — más estable y sin parones al cargar

- **Corregido un cierre inesperado** que podía ocurrir al detectar, limpiar o traducir después de haber cerrado un diálogo.
- **Cargar el detector de textos ya no para la ventana**: YOLO trabaja en su propio proceso, como la limpieza.
- **Abrir un proyecto grande o recuperar el trabajo ya no congela la ventana** mientras se leen las páginas. Se ve el progreso y se puede cancelar.
- **Al arrastrar imágenes sueltas se abren solo esas**, en orden de lectura. Para abrir el capítulo entero, arrastra su carpeta. También se puede soltar un proyecto guardado.
- «Más tarde», al ofrecer recuperar el trabajo, ya lo conserva de verdad: cerrar el programa sin cambios lo borraba.

## 0.3.3 — capítulos largos sin tirones y una interfaz más viva

- **Editar, deshacer y cambiar de página ya no se frena en capítulos largos.** El historial copiaba el capítulo entero en cada cambio; ahora solo copia la página que cambió. Con 120 páginas y 3.000 cajas, cambiar de página pasa de 200 a unos 25 ms y el historial usa mucha menos memoria.
- **Guardar y abrir proyectos es más rápido**: 6,0 s a 1,1 s al guardar 100 páginas limpias, 2,9 s a 1,1 s al abrirlas. El formato no cambia.
- Un capítulo largo y las páginas con muchas cajas se abren sin congelar la ventana.
- Detectar y preparar el borrado usan cerca de un tercio menos de procesador, con el mismo resultado.
- La primera limpieza espera menos: el modelo que reconoce las letras se carga antes.
- **Más respuestas pequeñas**: las listas viajan hasta la página o la caja elegida, las miniaturas aparecen con suavidad, los avisos se recolocan deslizándose y los botones Deshacer y Rehacer responden también con el teclado.
- Las microinteracciones ya no se apagan solas en equipos con 8 GB de memoria o cuatro núcleos.
- Menos avisos repetidos: la barra de una tarea terminada se va sola, y guardar o deshacer responden en su botón. Los errores se quedan hasta que los cierres.
- Mientras algo se procesa, los botones que no pueden empezar se ven apagados, y los iconos desactivados ya no parecen encendidos.

## 0.3.2 — limpiar y detectar con la tarjeta gráfica

- **El instalador usa tu tarjeta gráfica** (NVIDIA, AMD o Intel con DirectX 12). Antes solo usaba el procesador. En una RTX 4060, cada pasada de LaMa bajó de 21 s a 1 s, y detectar cajas, de 0,19 s a 0,015 s.
- Limpiar varias cajas a la vez con DirectML ya no puede cerrar el programa.

## 0.3.1 — abrir capítulos vuelve a funcionar

- Corregido: en la 0.3.0 no se podía abrir ningún capítulo, ni al arrastrar imágenes ni con *Abrir* ni desde un PSD.

## 0.3.0 — interfaz oscura y un programa que aprende de tus correcciones

- **Las cajas ya no se desordenan al soltarlas.** Mientras arrastras una esquina ves el resultado final, con contorno y sombra, y al soltar no cambia nada. Antes se recalculaba con otra regla: cambiaban los saltos de línea y la letra podía pasar de 25 a 15.
  - Una caja que ajustas a mano manda sobre el globo: más grande nunca da letra más pequeña.
  - Ctrl + esquina agranda el texto con las mismas líneas.
  - Mover una caja no cambia el número de las demás ni obliga a repetir su OCR si ya está traducida y rotulada.
  - Si arrastras una esquina y la devuelves a su sitio, la caja queda como estaba.
- **Escribir sobre la página guarda la frase**, no sus saltos de línea, guiones ni mayúsculas de dibujo.
- **El aviso de texto que no cabe** se lee en cajas pequeñas y con la página lejos, y ya no sale en cajas sin globo cuyo texto sí cabe.
- **La página ajustada a la ventana se vuelve a ajustar** al cambiar el tamaño. Si elegiste un zoom, se respeta.
- **Con varias cajas elegidas**, la fuente, el estilo y el tamaño quedan en blanco si no coinciden.
- El tamaño dice *Máx.* cuando el texto se ajusta solo, y usa puntos, su unidad real.
- **Lados para estirar:** la caja elegida tiene un tirador en cada lado. Las cajas tienen esquinas redondas, tiradores circulares y el número en una pastilla, que se pone ámbar si el texto no cabe.
- **Varias cajas a la vez:** elígelas con Ctrl + clic y arrastra una para moverlas todas.
- **Avisos nuevos**, con el estado en color y una línea que muestra cuánto les queda. Esperan mientras tienes el ratón encima. En ventanas bajas sale uno a la vez, y un error no lo quita un aviso de que algo salió bien.
- **El traductor aprende de ti.** Cuando corriges una traducción, las siguientes peticiones llevan los ejemplos parecidos del proyecto: qué escribiste y qué descartaste. No hace peticiones de más. Se ve y se olvida en *Configuración › Perfiles de fuentes*. DeepL no admite ejemplos.
- **Letra nueva**, Outfit, más redonda y un punto más grande. Viene con el programa y no aparece entre las fuentes de rotulación. La pantalla de carga también es oscura.
- **Sin acciones repetidas:**
  - *Copiar* es un solo botón en *Guión*, con el original y la traducción juntos, el original o la traducción de la página o del capítulo.
  - *Pegar traducciones* es una sola sección: *Repartir en las cajas* o *Para cajas nuevas*.
  - Traducir la página está solo en *Procesar*. *Guión* conserva el botón de cada caja.
  - *Eliminar todas las cajas* está en el menú de *Capas*. *Eliminar última* se quita: Supr o Ctrl+Z hacen lo mismo.
  - *Texto* no ofrece un estilo que ya está entre las fuentes del proyecto.
  - El botón *Capas* solo sale en ventanas bajas, donde no caben debajo de la herramienta.
- **Más respuesta al ratón:** una onda sale de donde pulsas, el icono de la herramienta salta al elegirla, su panel entra con un fundido, la miniatura se acerca y la flecha de cada sección se mueve. Se apaga con las animaciones de Windows.
- **Cuatro herramientas en lugar de siete:** *Procesar*, *Guión*, *Texto* y *SFX*. *Efectos* está dentro de *Texto*, y *Editar* se reparte entre *Guión* y *Capas*.
- **De una caja a otra sin buscarla.** Un clic en una línea de *Guión* o en *Capas* lleva a la caja, y al pasar el ratón se iluminan a la vez la caja y su fila. *Buscar siguiente* recorre todo el capítulo y abre la página que toque.
- **Tab pasa a la siguiente caja** al escribir sobre la página, también a la página siguiente. Mayús + Tab vuelve.
- **Lo hecho a mano no se repite.** *Traducir* no vuelve a enviar los textos que escribiste tú, y *Limpiar capítulo* solo limpia las cajas que faltan y conserva lo pintado con el pincel. Para repetir una página, usa *Página actual*.
- **Unir cajas:** selecciona varias y elígelo en su menú o en el de *Capas*. Junta textos y traducciones en orden de lectura; Ctrl+Z las separa.
- **Corregir el OCR en Guión** con el lápiz o doble clic sobre el original, y **traducir solo esa caja** con el botón de al lado.
- **Antes de exportar el capítulo** avisa si quedan cajas sin traducir, páginas sin limpiar o textos que no caben, y te lleva a la primera. No avisa de pasos que no usaste en el capítulo.
- Las flechas de página se leen bien sobre el fondo oscuro y se apagan en la primera y la última página. *SFX* explica para qué sirve.
- El aviso de exportación terminada tiene **Abrir carpeta**.
- **Guardar muestra un punto** cuando hay cambios sin guardar. Copiar responde con una marca en el propio botón.
- **La rueda del ratón ya no cambia valores** al desplazarte por un panel. Los deslizadores van adonde haces clic y vuelven al valor inicial con doble clic.
- Las cajas bloqueadas se pueden seleccionar y muestran un candado junto al número.
- Una búsqueda o un filtro sin resultados lo dice y ofrece *Ver todo*.
- **Interfaz nueva, oscura y con los paneles a la vista.** Las herramientas y las páginas del capítulo van en columnas a la izquierda, la página en el centro, y *Texto*, *Efectos* y *Capas* juntos a la derecha, sin cambiar de pestaña. Todo encaja borde con borde, en grises neutros, con coral para lo seleccionado y la acción principal. Los comandos y atajos hacen lo mismo que antes.
- **Contorno, sombra y resplandor son tres deslizadores**: en cero, el efecto está apagado. Lo demás (segundo trazo, degradado, detalles, estilos) está en *Más efectos*.
- **La alineación del texto se elige con tres botones** y tamaño y color van en la misma línea.
- **El número de cada caja sale por fuera**, encima de la caja, y ya no tapa las primeras letras.
- **Al revisar una máscara** solo quedan a la vista *Añadir*, *Quitar*, *Descartar* y *Aplicar limpieza*; los ajustes se pliegan y vuelven al terminar.
- **Menos cosas a la vista.** Se quitan los títulos y explicaciones repetidos (quedan al pasar el cursor), la barra de estado y los controles que aún no hacen falta: *Comparar* aparece al haber limpieza, los buscadores con más de 8 páginas, capas o diálogos, y los ajustes de cada efecto al activarlo. OCR usa un solo alcance para detectar y leer.
- **Dónde quedó cada cosa:** *Detalles del sistema* en el menú del engranaje; dos columnas e invertir orden en el menú de *Páginas*; renombrar capa en el menú de *Capas*; copiar, pegar, sentido de lectura e igualar tamaño de letra en *Más opciones*.
- **El inicio solo muestra lo que sirve**: abrir una carpeta, un proyecto o un PSD. Las herramientas aparecen con el capítulo.
- **Zoom, ajuste y número de página en una barra bajo la página**, y cajas más finas con tiradores del mismo tamaño a cualquier zoom.
- **Guión** muestra primero los diálogos; buscar y preparar traducciones quedan debajo, plegados.
- **Texto** reúne los estilos del proyecto y los guardados en una sola sección.
- **Configuración** tiene las secciones a la izquierda, y las casillas de los paneles son interruptores.
- **Los iconos se ven nítidos** con la pantalla de Windows al 125, 150 o 200 %.
- Corregido: *Reemplazar todo* en *Todo el capítulo* solo cambiaba la página abierta.
- Corregido: el contador de Guión decía «todo traducido» con diálogos sin traducir.
- Corregido: el pincel seguía activo al cambiar de herramienta y pintaba al elegir una caja.
- *Pegar traducciones* nunca cambia el texto OCR, y *Procesar capítulo completo* avisa antes de empezar si falta configurar la traducción.
- **Capas** queda siempre debajo de la herramienta elegida, salvo en *Guión*; elegida como herramienta, ocupa toda la columna.
- **El avance de cada página se ve en su tarjeta** como una línea de cinco pasos (detectar, OCR, limpiar, traducir, rotular), y la miniatura llena la tarjeta también en páginas muy largas.
- Los valores numéricos de Texto, Efectos, SFX y Marca de agua van en una sola línea.
- **Microinteracciones**: la herramienta activa y OCR, Traducir y Limpiar se deslizan, las secciones se despliegan, el progreso avanza sin saltos y Guardar responde con una marca. Se desactivan si Windows tiene apagados los efectos de animación o con el perfil *Bajo consumo*.
- Corregido: en Capas, el ojo y el candado podían quedar fuera del panel, y «Abrir» parecía seleccionado al iniciar.
- **Reparar un borrado con menos clics.** La máscara roja se puede ampliar y recortar ahí mismo: *Añadir* (M), ya activo al abrirla, y *Quitar* (N). Con Alt haces lo contrario durante un trazo, Intro aplica, Esc cancela y Ctrl+Z deshace el último trazo. En el control de calidad, *Aceptar caja* pasa a la siguiente pendiente.
- **Ctrl + clic selecciona varias cajas** en la página. Antes borraba la caja; para borrar usa Supr o el menú de la caja.
- **La fuente del proyecto (diálogo, grito…) está arriba en Texto**, sin abrir ninguna sección.
- **Los avisos ya no tapan OCR, Traducir y Limpiar**: salen en la esquina inferior izquierda, junto a la página.
- **Reentrenar la IA de borrado con tus máscaras.** Con 30 máscaras corregidas se activa el botón en *Limpiar → Motor de limpieza*. Se hace en tu equipo, solo se usa si mejora en cajas que no vio al aprender y se puede volver a la original.
- **Aprende de tus correcciones de typeo.** Cuando corriges igual tres cajas parecidas (tipo de globo, fuente, tamaño, mayúsculas, color o contorno), **Texto** lo sugiere en las demás: *Aplicar*, *En el capítulo* o *Ignorar*. Con cinco que coincidan se aplica solo al traducir. Nunca cambia lo que elegiste a mano, y Ctrl+Z también retira lo aprendido.
- **Aprende cuánto margen necesita el borrado.** Si añades máscara alrededor de las letras en varias cajas, las siguientes máscaras salen más anchas (hasta 6 px en globos lisos, sin tocar el contorno, y 3 px sobre dibujo).
- Lo aprendido se guarda por proyecto en tu equipo, no se envía a ningún servicio y se puede borrar en *Configuración → Perfiles de fuentes*. Ver [docs/aprendizaje.md](docs/aprendizaje.md).
- **Editar varias cajas a la vez** solo cambia el valor que tocas. Antes, cambiar el tamaño de un grito y un diálogo juntos les ponía a los dos la misma fuente, grosor y forma.
- **Pintar máscara sobre un globo ya limpio** ya no hace reaparecer el texto borrado antes.
- La revisión de limpieza muestra el globo alrededor del texto, para ver si el borde quedó dañado.

## 0.2.31 — tira continua editable y borrado de texto con IA

- **Editar en la tira continua.** La tira ya no es solo para mirar: la página que ocupa el centro de la vista es el lienzo normal, así que OCR, detección, cajas, texto, traducción, limpieza, pinceles y marcas funcionan ahí sin salir de la tira. Al desplazarte hasta la página siguiente o anterior, o al hacer clic en ella, pasa a ser la editable y la vista sigue en el mismo sitio. Las vecinas se ven con sus textos y limpieza, y se actualizan al terminar un proceso del capítulo o al deshacer. Ver [docs/continuous-strip.md](docs/continuous-strip.md).

- **Máscara de texto con IA.** La limpieza usa `comictextdetector_seg.onnx`, una red entrenada con manga y cómics que marca cada letra píxel a píxel, en lugar de partir del rectángulo de la línea. Añade el contorno blanco y el brillo de las letras, y rellena el hueco de las onomatopeyas con contorno.
- **El borde del globo no se pinta.** En globos planos la máscara se recorta al interior del globo; si el globo no se reconoce, se usan las protecciones anteriores.
- Interruptor «Máscara de texto con IA» en *Limpiar página*, activo por defecto. Sin el modelo, o si no carga, la limpieza sigue como antes.
- **Más rápida en CPU.** Con la copia INT8 del modelo (`--calibration`), un capítulo largo de 49 cajas tarda 21 s, frente a 85 s con FP32 y 39 s antes de la IA. En GPU se usa FP32.
- **Onomatopeyas con contorno blanco y centro negro** se borran enteras: se rellena lo que encierra el contorno.
- **Globos con degradado** se rellenan con su degradado ajustado en lugar de pasar por LaMa.
- `build_windows.ps1` genera el modelo si falta (`-TextMaskCalibration <carpeta>` para la copia INT8, `-SkipTextSegmenter` para no incluirlo) y el instalador lleva su licencia GPL-3.0.
- **Globos de pensamiento puntiagudos o con huecos.** La red confundía el borde en zigzag con letras. Ahora se descartan los trazos largos y poco densos fuera de las líneas de texto, y los trazos de tinta del borde no entran en la máscara. Con la caja ajustada al texto ya no queda texto sin borrar (antes quedaba una palabra entera en estos globos).
- **Onomatopeyas con contorno blanco sobre dibujo** ya no se tapan con una mancha blanca: si alrededor de las letras no hay papel del globo, se reconstruye el fondo.
- **Onomatopeyas gigantes**: en cajas grandes la IA también mira una copia reducida, donde reconoce letras de cientos de píxeles, y sus trazos gruesos ya no se confunden con líneas dibujadas.
- **Rayas «——» y trazos largos al final de una frase** se borran enteros, y un carácter suelto junto a puntos suspensivos («金丹二重……») ya no se queda sin borrar.
- Detalles y medidas en [docs/ai-text-mask.md](docs/ai-text-mask.md).

## 0.2.28 — revisión completa: no perder trabajo, gastar menos y menos clics

Resultado de una revisión del programa entero. Comprobado con las tiras del capítulo 185.

**No perder trabajo**
- El resultado de detectar, leer o traducir la «página actual» se aplica en la página donde se lanzó: si cambiaste de página mientras corría, el programa vuelve a ella antes de aplicarlo. Antes caía en la página que estuvieras viendo.
- Abrir otro capítulo o proyecto, soltar una carpeta sobre la ventana y cerrar el programa preguntan qué hacer con los cambios sin guardar. En «Recuperar trabajo», «Más tarde» conserva el autoguardado.
- Editar una caja mientras el OCR corre ya no pierde el texto leído ni deshace lo que cambiaste.
- Globos cortados entre dos páginas: releer una mitad vuelve a leer el globo entero, la mitad sin texto cuenta como terminada, y un fallo al unirlos no descarta las páginas ya leídas.
- «Abrir página» con la lista invertida, Supr sin página seleccionada, una URL de OCR inválida con Gemini elegido y el tamaño de letra puesto después de igualar ya se comportan bien.

**Gastar menos**
- Los rótulos de una línea que se repiten con el mismo tamaño (el texto de una marca de agua) no se envían a OCR ni a traducción; se siguen limpiando. En el capítulo 185 eran 17 de 119 cajas.
- Cada lote de traducción lleva solo los términos del glosario que aparecen en él.
- Si la traducción del capítulo falla en una página, las anteriores se conservan y se avisa dónde se detuvo. Un tiempo de espera agotado ya no reenvía el lote.

**Calidad**
- Varios párrafos de narración ya no se unen en una sola caja (la de 2450 px del capítulo 185 pasa a tres) y el OCR nunca reduce un recorte a menos de la mitad.
- Importar contexto (.txt): una regla de estilo con dos puntos ya no abre el glosario ni crea términos falsos.
- «Listo para subir» reemplaza las imágenes numeradas de la exportación anterior, no deja una última imagen fina y usa menos memoria.

**Menos clics y más claro**
- «Procesar capítulo completo» detecta, lee, limpia y traduce el capítulo en orden; se detiene en el primer problema y no repite lo ya hecho.
- El alcance («Página actual» / «Todo el capítulo») se comparte entre los pasos y se recuerda.
- Atajos: P, S, H, R y M para los pinceles (se anunciaban pero no existían) y RePág / AvPág para cambiar de página.
- Los errores se muestran como error y duran más en pantalla; «Eliminar todas» pide confirmación.
- «Configurar OCR» abre la pestaña de claves; los mensajes indican la pestaña correcta.
- Bordes de botones y campos más visibles, foco del teclado visible, letras de al menos 11 px y leyenda de los estados de página.
- Los botones de los diálogos (Guardar, Cancelar, Eliminar, Cerrar) aparecen en español.
- Cambiar el perfil de rendimiento ya no vuelve a cobrar el OCR de las cajas ya leídas.

**Velocidad**
- Exportar es más rápido: cada fuente se carga una vez por tamaño.

## 0.2.27 — Gemini para OCR, menos gasto y mejor typeo

Comprobado con las tiras del capítulo 185.

**OCR**
- Gemini se puede usar como proveedor de OCR (modelo predeterminado `gemini-3.1-flash-lite`, con capa gratuita). Sirve de respaldo si Alibaba bloquea la cuenta o se acaba el saldo.
- Los modelos Qwen generales (`qwen3.8-flash`, `qwen3.8-27b`, `qwen-plus`…) ya no «piensan» antes de responder en OCR ni en traducción: el razonamiento oculto se cobraba como salida y no mejora la lectura. Gemini usa su nivel de razonamiento más bajo. Si un modelo no acepta esa opción, se reenvía como antes.
- Configuración → OCR y traducción tiene «Probar conexión»: envía una imagen pequeña con la clave, el modelo y la URL escritos y dice en segundos si funcionan, sin guardar nada.
- En el OCR del capítulo, un globo cortado entre dos páginas se une y se lee una sola vez. El texto va a la mitad más alta; la otra mitad se sigue limpiando.

**Detección**
- Narraciones, globos con picos y SFX que el detector marcaba con poca confianza ya no se pierden: se aceptan si tienen letras sobre fondo plano o un relleno de color con borde blanco. En el capítulo 185 aparecen dos bloques de narración, un globo y un SFX que faltaban; las marcas de agua siguen ignoradas.

**Traducción**
- «Importar contexto (.txt)» (panel de traducción y Configuración → Perfiles): la ventana incluye el prompt para obtener el contexto (copiar o guardar como .txt); se envía en el chat donde se traduce la obra y la respuesta, guardada en un .txt, se abre desde ahí. El glosario, el contexto de la historia y las reglas de estilo pasan al proyecto de traducción de KuroPanel y se usan en cada traducción con Qwen, Gemini, OpenAI o DeepSeek. Volver a importar actualiza los términos y reemplaza el contexto anterior sin tocar tus instrucciones propias.

**Typeo**
- Las líneas ya no terminan en «de», «la», «con», «que»…, se evita una palabra corta sola en medio del globo y se prefiere cortar donde termina una frase.
- El tamaño de letra del diálogo se iguala solo al terminar de traducir el capítulo: se mide una muestra de globos como en la exportación y la mediana pasa a ser el máximo. El botón «Igualar tamaño de letra del capítulo» hace lo mismo cuando quieras; los globos donde no cabe el texto siguen reduciéndolo.
- Estilo según el tipo de caja: grito (negrita y mayúsculas), pensamiento (cursiva; reconoce las nubes), narración (cuadro) y SFX (relleno blanco con doble contorno; reconoce las letras de color con borde blanco sobre el dibujo). Si el proyecto tiene un rol con ese nombre («Gritos», «Pensamiento», «Narrador», «SFX»), se usa su fuente y estilo. En el capítulo 185 los 9 SFX encontrados son correctos.

**Limpieza**
- Nuevo modelo «Automático · según el fondo» (predeterminado): MI-GAN, más rápido, en fondos lisos y LaMa en texturas y degradados. En el capítulo 185, 23 de 26 globos van con MI-GAN y los SFX sobre el dibujo con LaMa.

**Exportar y capítulo**
- Exportar → «Listo para subir (cortado y .zip)»: une el capítulo y lo corta a una altura (2000 px por defecto), moviendo cada corte a una fila lisa cercana y nunca por una caja de texto; nombres 001, 002…, JPG/WEBP/PNG y un .zip. En el capítulo 185: 73 imágenes y ningún corte por texto.
- Las exportaciones se abren en la carpeta del proyecto o del capítulo (antes, en la del programa) y recuerdan la última carpeta. Exportar el capítulo nunca pisa las imágenes originales: si coincidirían, se guarda en «Exportado».
- Quitar una imagen del capítulo: clic derecho en la miniatura → «Quitar del capítulo…» o tecla Supr. El archivo se conserva salvo que elijas enviarlo a la Papelera.

## 0.2.26 — motivo real del rechazo y lista de modelos que se conserva

- Cuando Alibaba Cloud rechazaba una solicitud con HTTP 401 o 403, la app indicaba siempre «clave no válida» y ocultaba el motivo que da Alibaba (modelo sin activar, permisos de la región, cuenta restringida…). Ahora ese motivo aparece en «Ver detalle», en OCR y en traducción.
- Una cuenta con pago pendiente o restringida («Access denied, please make sure your account is in good standing») se identifica como tal en vez de mostrarse como un error desconocido o de clave.
- El selector de modelo del panel ahora muestra el modelo que se está usando. Al guardar en Configuración, el panel seguía mostrando el modelo anterior; y al abrir la app, el modelo de traducción se cambiaba por el predeterminado del proveedor.
- Los modelos que escribes (por ejemplo `qwen3.8-flash`) se añaden a la lista de OCR o traducción y siguen ahí al volver a abrir la app (hasta 20 por lista). El modelo de traducción se guarda al terminar de escribirlo, no letra por letra.

## 0.2.25 — páginas que ya no se congelan al mostrar el texto

- Al abrir una página después del OCR, el panel podía quedarse congelado mientras colocaba el texto. En los globos altos o cortados por el borde de la página se probaban hasta 24 números de líneas imposibles, y cada globo podía tardar más de un segundo. Ahora se descartan antes de buscar los saltos de línea: en las tiras del capítulo 185 el texto se coloca de 3 a 5 veces más rápido y el resultado es idéntico en los 544 casos comparados.

## 0.2.24 — OCR que continúa tras un fallo, errores claros y limpieza de rótulos densos

Comprobado con las tiras del capítulo 185.

**OCR**
- Un fallo de red ya no detiene la tanda: se leen las demás cajas y solo quedan pendientes las fallidas. Al volver a ejecutar OCR se envían solo esas. Tras cuatro fallos seguidos se deja de enviar y no se empiezan páginas nuevas. Los errores de clave o de saldo siguen deteniendo la tanda.
- El OCR del capítulo procesa dos páginas a la vez dentro del mismo límite de conexiones; una página con pocas cajas ya no deja conexiones paradas esperando su respuesta más lenta.

**Progreso y errores**
- Cada fallo se muestra igual en la barra de progreso, el aviso y el estado del proveedor: qué pasó y qué hacer (conexión, saldo, clave, modelo, saturación, memoria, GPU, archivo). El texto técnico sigue en «Ver detalle».
- Un resultado parcial, como cajas sin leer, se marca en ámbar en la barra en vez de «Completado».
- La barra estima el tiempo restante y, en el OCR del capítulo, cuenta las páginas terminadas.

**Limpieza**
- Las letras gruesas con poco interlineado se limpian en todas las líneas («够了大姐…»).
- Un rótulo con borde blanco sobre piel clara ya no deja manchas blancas con la forma del texto («突然拿出»).
- Los corazones, estrellas y otros adornos de color junto a texto negro o gris se conservan.
- La versión de caché de máscaras pasa a 48.

**Rendimiento**
- La detección calcula la geometría de los globos mientras se ejecuta la red: alrededor de un 10 % menos de tiempo en una tira de 60.000 px con dos núcleos, con los mismos resultados.

## 0.2.23 — limpieza de rótulos, costuras de detección, reintentos de OCR y globos cortados

Comprobado con las tres tiras del capítulo 185 (900 × 60.000 px) y una página sintética de manga.

- Detección: cuando una franja corta un bloque y la franja vecina lo ve entero, se conserva la caja completa. Un párrafo perdía sus primeras líneas.
- Detección: un bloque que ocupa más del 15 % de la imagen se conserva si sus píxeles son rotulación sobre fondo uniforme.
- Limpieza: una letra gruesa ya no se toma por un globo; antes solo se rellenaba su hueco interior y el texto quedaba intacto.
- Limpieza: las letras gruesas se completan fuera de la banda del detector y el trazo inferior de un glifo ya no queda como guion.
- Limpieza: un glifo que toca o roza el contorno del globo ya no deja sin borrar su columna.
- Limpieza: una franja blanca de calle que cruza un efecto dibujado sobre la ilustración ya no desvía la caja al relleno plano.
- Limpieza: si el localizador no responde a un rótulo pálido procesado junto a un globo vecino, se repite con esa caja sola. La caja quedaba sin limpiar.
- Limpieza: la máscara cubre el borde blanco o de color de un rótulo sobre ilustración y sigue un borde negro cortado por la caja; la reconstrucción dejaba una mancha clara con la forma del texto. La versión de caché de máscaras pasa a 46.
- OCR: las conexiones inactivas más de 20 s se renuevan antes de enviar y se reintentan los fallos al abrir la conexión. Una respuesta 429 o 503 se reenvía hasta dos veces. Un envío que pudo haberse leído (corte a mitad, 500, 504) sigue sin repetirse.
- OCR: los recortes muy pequeños se amplían hacia un área de 20.000 px, con un límite de 2× por lado. La instrucción pide leer las columnas de derecha a izquierda y omitir el furigana. Las lecturas en caché siguen siendo válidas. Sin comprobar contra la API.
- Typpeo: un globo cortado por el borde de la página usa todo su interior en vez de la caja del texto original.
- Pruebas: `tests/test_edge_glyphs_and_large_blocks.py`.

## 0.2.22 — bloques de lectura manga

- Si las cajas forman bloques claramente separados a la derecha e izquierda, el orden manga completa primero el bloque derecho. Las filas alineadas mantienen la lectura de arriba abajo y de derecha a izquierda.
- Se verificó el orden con las siete cajas de la captura, las diez de la página completa y cajas existentes al abrir un proyecto.

## 0.2.21 — orden de lectura manga

- La detección YOLO ordena de derecha a izquierda los globos de una misma fila, aunque estén a distinta altura.
- La lectura manga se aplica a todas las páginas del capítulo y se guarda con el proyecto.
- Lienzo, guion, texto copiado, OCR y traducción usan el mismo orden de lectura. Cambiar la dirección actualiza los números de las cajas existentes y conserva su texto.

## 0.2.20 — interfaz simplificada y YOLO por capítulo

- Cabecera compacta, superficies neutras y paneles planos; selección dorada discreta y más espacio para el lienzo.
- Un solo acceso a detección YOLO en Procesar. El Inspector se concentra en la caja seleccionada; navegación y zoom permanecen en el lienzo y las acciones de archivo en la cabecera.
- Exportar reúne página, capítulo, tira y formato. Abrir incluye proyectos editables. Proveedor y modelo se configuran en una sola sección por proceso.
- YOLO para todo el capítulo, página a página, con progreso y cancelación. Conserva páginas con cajas y trabajo nuevo realizado durante la detección.
- Cancelar o fallar no aplica resultados parciales; el lote se puede deshacer. Se corrige una referencia antigua a current_page que bloqueaba deshacer y sincronizar el guion.
- Verificación local: 566 pruebas aprobadas, 6 omitidas y 11 subpruebas aprobadas; YOLO real en CPU detectó texto en tres páginas sintéticas. Revisión visual amplia/compacta e inglés/español.

## 0.2.19 — nitidez de la tira y marcas equilibradas

- La tira evita reducir dos veces los trazos finos: niveles de detalle con sobremuestreo y densidad física de pantalla, píxeles nativos a aumentos de lectura y Lanczos al alejar.
- Las teselas visibles tienen prioridad sobre el margen; el nivel de detalle se adapta al presupuesto de 48 MiB para evitar zonas vacías en ventanas grandes.
- Ajuste predeterminado equilibrado para marcas nuevas: ancho 22 %, opacidad 55 %, lados alternados, intervalo aproximado 7.000 px y máximo 24 por capítulo.
- Nuevo límite automático por capítulo y botón para aplicar el ajuste a un PNG existente y redistribuir las posiciones manuales. Los proyectos antiguos conservan su diseño hasta elegirlo.
- Verificación local: 558 pruebas aprobadas, 6 omitidas y 11 subpruebas aprobadas.

## 0.2.18 — tira continua y reparto de marcas

- Vista continua del capítulo con carga de teselas por visibilidad, presupuesto de pixmaps y descarte de resultados antiguos. Doble clic abre la página para editarla.
- Marcas movibles y borrables directamente en la tira; se guardan por página, participan en el historial y coinciden con la exportación.
- Exportar tira genera un único PNG a resolución original por bandas, sin un raster del capítulo completo y conservando el destino anterior si se cancela.
- Corrección del reparto denso: respeta capacidad y márgenes sin descartar marcas que sí caben.
- Importación con orden natural de nombres (1, 2, 10); se conserva el orden de proyectos guardados.
- Investigación estática con REA y bytecode del ejecutable 38.0.0 suministrado por el usuario. Implementación propia y pruebas de rendimiento documentadas.
- Verificación local: 552 pruebas aprobadas, 6 omitidas y 11 subpruebas aprobadas.

## 0.2.17 — limpieza MI-GAN

- MI-GAN ONNX como opción predeterminada para configuraciones nuevas; selección persistente de MI-GAN o LaMa en Motor de limpieza.
- El motor seleccionado se aplica a la limpieza automática, por capítulo y al pincel, dentro del proceso aislado.
- Pesos MI-GAN incluidos en ambos instaladores, licencia MIT y procedencia con revisión y SHA-256 documentados.
- Recortes de hasta 512 × 512, omisión de zonas vacías y composición exacta por máscara; se mantienen el relleno sólido protegido, los contornos radiales y las posiciones de marcas de agua.
- Verificación local: 539 pruebas aprobadas, 6 omitidas y 11 subpruebas aprobadas, incluida inferencia MI-GAN real en el proceso de limpieza.

## 0.2.16 — limpieza y conservación de marcas de agua

### Protección de globos radiales

- Una comprobación final del interior evita que la recuperación automática de letras y halos vuelva a seleccionar rayos y puntas del globo.
- Conservación de bordes discontinuos y de globos cortados por el marco de la imagen, sin modificar el pincel ni las máscaras revisadas manualmente.
- Caché de máscaras versión 45 y regresiones con tres coronas sintéticas y dos selecciones de un ejemplo real conservado fuera del repositorio.
- Verificación: 528 pruebas aprobadas, 6 omitidas y 11 subpruebas. En el ejemplo real, los píxeles del dibujo modificados pasan de 3691 a 0 en una selección amplia, eliminando todo el texto oscuro anotado.

### Posiciones de marcas de agua

- La exportación conserva las posiciones manuales al desactivar «Mantener dentro de la página», incluidas coordenadas negativas y marcas parcialmente fuera de los bordes.
- Mover marcas de una página conserva la distribución y alternancia de las otras. Solo se omiten las marcas automáticas que entran en conflicto con el espacio reservado por una manual.
- Los cambios de marcas de agua se detectan como cambios del documento y participan en deshacer, rehacer y autoguardado.
- Regresiones de planificación, historial y exportación real de capítulos comparada píxel a píxel con el lienzo.

### Limpieza a resolución original

- Los recortes grandes de LaMa se dividen en inferencias de hasta 1024 × 1024 con contexto, sin reducir la resolución.
- Se omiten las máscaras vacías y las zonas sin selección; el procesamiento conserva los píxeles fuera de la máscara.

## 0.2.15 — tamaño y distribución de marcas de agua

- El tamaño y la alineación se calculan sobre el contenido visible del PNG; se puede conservar el borde transparente desactivando «Medir solo el logo visible».
- Tamaño uniforme entre páginas del mismo ancho en un capítulo. Los cortes demasiado cortos quedan sin marca en lugar de recibir una miniatura.
- Control de distancia aproximada entre centros para la cantidad automática, independiente del espacio libre mínimo entre logos.
- Modo «Adaptar al espacio libre»: busca otro lado dentro de la misma zona cuando el texto bloquea la ubicación elegida, conservando la separación continua entre páginas.
- Tamaño y alineación accesibles sin desplegar opciones avanzadas, resumen de dimensiones finales y total de marcas del capítulo, y textos nuevos en español e inglés.
- Verificación local: 513 pruebas y 11 subpruebas aprobadas; incluye 17 casos nuevos de geometría, reparto, interfaz y coincidencia entre lienzo y exportación.

## 0.2.14 — composición al exportar

- La exportación conserva las medidas, líneas, centrado y posición finales del lienzo. Corrige el texto más pequeño causado por interpretar puntos tipográficos como píxeles.
- El documento tipográfico del lienzo se dibuja con Qt al exportar, conservando el espaciado y los caracteres de respaldo de las fuentes de manga, también en segundo plano.
- PNG, JPG, WebP y PSD comparten la composición guardada. PSD coloca juntos los píxeles y su máscara y conserva texto que excede la caja inicial del OCR.
- Los proyectos antiguos incorporan las medidas finales cuando se vuelven a mostrar sus páginas en el lienzo. Sin un documento del lienzo válido, se mantiene la composición de respaldo.

## 0.2.13 — limpieza, pegado de guion y exportación

- Las tarjetas de Guión se actualizan sin recrear todos los editores. Conservan el cursor, el foco y el historial de deshacer cuando su contenido no cambia.
- La cola conserva su selección en los refrescos sin cambios y limita el texto de las vistas previas; la traducción completa sigue disponible en el proyecto y en la ayuda emergente.
- Al editar o pegar una traducción, el lienzo muestra una vista previa inmediata y agrupa la composición final tras 180 ms sin nuevas ediciones.
- Corregido `attempt to get argmax of an empty sequence` al exportar cajas que cruzan los bordes de la página. La composición conserva el tamaño solicitado y el resultado se recorta al tamaño de la imagen.
- Pruebas de exportación PNG, JPG, WebP y PSD con cajas parcialmente y completamente fuera de página, y de conservación del cursor, deshacer, filtros y cola.
- Medición local con 500 diálogos: refresco sin cambios de aproximadamente 872 ms a 8 ms. Es una medición del panel, no de toda la edición del capítulo.
- Verificación: 475 pruebas y 11 subpruebas aprobadas juntas. Este resultado no demuestra que el cierre nativo intermitente de Qt observado en ejecuciones anteriores esté resuelto.
- Publicación para Windows mediante GitHub Releases, con las mejoras de limpieza de 0.2.12 y las de detección y consumo OCR de 0.2.11 que hasta ahora se distribuían en compilaciones locales.

## 0.2.12 — limpieza de halos, compilación local

- Recuperación de motas y halos grises junto a letras confirmadas, en fondos planos blancos, coloreados y oscuros, sin extender la máscara a marcas alejadas o líneas largas.
- Estimación del fondo sin incluir texto ya enmascarado y protección del margen de selección y del dibujo próximo.
- Corrección de degradados tras LaMa más conservadora para preservar reconstrucciones de ilustraciones que cruzan el texto.
- Caché de máscaras versión 44 y evaluación adicional de contraste tenue en zonas de fondo plano anotadas. En una subzona real, residuos grises de 87 a 0; las siete zonas mantienen cero residuos oscuros con el criterio anterior.
- Revisión de herramientas de GitHub y confirmación de que el modelo LaMa incluido ya es la variante especializada en manga. Sin nuevas llamadas API, pesos ni dependencias.
- Verificación: 452 pruebas y 11 subpruebas aprobadas juntas; las siete pruebas de idioma aprobaron por separado. Persiste el cierre nativo de Qt al reunirlas en el mismo proceso, incluso con perfil temporal; documentado en `docs/processing-performance.md`.

## 0.2.11 — mejoras disponibles en el código fuente y compilación local

- Segunda búsqueda local de texto en globos cerrados que quedaron sin marcar, con una revisión de YOLO a mayor escala solo en esas zonas.
- Conservación de bloques grandes respaldados por líneas alineadas; corrige el globo de prueba cuya cuarta línea desaparecía del marcado.
- OCR con márgenes uniformes recortados, menos ampliaciones innecesarias y reutilización de recortes idénticos entre cajas, páginas y reinicios. Conserva resolución para diálogos muy alargados.
- Detección de respuestas OCR truncadas, sin guardarlas como lecturas completas ni repetir automáticamente la solicitud.
- Limpieza de pequeños restos grises, coloreados y claros sobre fondos oscuros cuando pertenecen a caracteres ya enmascarados, con protección de textura y contornos.
- Cálculo de residuos limitado al entorno de cada componente, para evitar procesar repetidamente toda la imagen.
- Revisión visual con navegación y acciones separadas; las vistas original, máscara y resultado se reajustan al redimensionar la ventana.
- Evaluación de limpieza con recortes originales guardados y pruebas de cobertura, protección del dibujo y consumo OCR mediante API simulada.
- Verificación del 11 de octubre de 2026: 448 pruebas y 11 subpruebas aprobadas con configuración temporal de usuario. La ejecución con el perfil habitual presentó un cierre nativo de Qt en la prueba de idioma; la reproducción y los comandos se documentan en `docs/processing-performance.md`.

## 0.2.9

- Clasificación automática y selección manual del tipo de globo por caja: diálogo, grito y cuadro, con las fuentes configuradas para esos roles.
- Menú de clic derecho para cambiar el tipo y la separación de palabras largas con guion; el texto original conserva su contenido y saltos de línea.
- Composición estable al tocar o mover cajas, redimensionado en vivo y borde morado más visible.
- Cola de traducciones visible en Guión, con devolución de entradas al deshacer la creación de una caja.
- Canal de actualización local para instaladores generados en el equipo, además de GitHub Releases.

## 0.2.3

- Las cajas de texto movidas o redimensionadas manualmente limitan la composición a sus propios bordes, incluso dentro de un globo grande.
- El texto vuelve a ajustarse al soltar la caja, con la misma geometría en el lienzo y la exportación.
- La detección del globo completo sigue disponible para cajas OCR que todavía no se han ajustado manualmente.

## 0.2.2

- Detección del globo completo alrededor de cajas OCR pequeñas, con margen seguro y uso de la misma geometría al exportar.
- Recomposición en vivo durante la edición con doble clic, aviso de desbordamiento y conservación de deshacer y rehacer.
- Escalado de caja y texto con Ctrl al arrastrar una esquina; edición y controles de redimensionado compatibles.
- Herramientas de texto reorganizadas y estilos de diálogo adaptativos por defecto, respetando ajustes manuales previos.

## 0.2.1

- Actualización de estados en la lista de páginas sin volver a aplicar estilos a insignias que no cambiaron.
- Cola de miniaturas visibles reutilizada mientras se cargan las páginas, y recalculada al desplazarse, filtrar o redimensionar la lista.
- Tamaño de archivo tomado de los metadatos ya obtenidos durante el escaneo del capítulo, sin otra consulta al disco desde la interfaz.
- Notas de versión explícitas en GitHub Releases, publicadas automáticamente junto al instalador y `SHA256SUMS.txt`.

## 0.2.0

- Instalador para Windows con comprobación y aplicación de actualizaciones desde GitHub Releases.
- Interfaz en español e inglés, reorganización de herramientas y progreso de operaciones.
- OCR por cajas y por capítulo, traducción con proveedores configurables y control del gasto de OCR.
- Mejoras de detección de texto, limpieza de globos y revisión visual de la limpieza.
- Distribución de marcas de agua a lo largo de un capítulo continuo.
- Importación PSD/PSB, exportación a resolución original y autoguardado.
