# Photoshop en tiempo real

El botón «Photoshop», bajo la página, envía la página a Photoshop y la sigue mientras la editas allí. No hace falta guardar.

## Qué se envía y qué vuelve

- Se envía la página con la limpieza que ya tiene, **sin los textos ni la marca de agua**, como PNG en `%LOCALAPPDATA%\ManhuaSuiteEditor\Photoshop`.
- KuroPanel pregunta a Photoshop unas cinco veces por segundo si su historial se movió. Cuando se movió y llevas 0,3 s sin tocar, Photoshop guarda una copia plana (TIFF sin comprimir) junto a la página. Guardar una copia no cambia el documento, su historial ni su estado de guardado.
- La copia se compara con la que Photoshop guardó al abrir la página y **solo vuelven los píxeles distintos**, como parches de la capa «Pintura manual». Lo que no tocaste no se pinta encima.
- Deshacer en Photoshop devuelve la página a como estaba también en KuroPanel.
- Los cambios entran en el historial de KuroPanel una vez por pausa, no una vez por trazo.

En el PC de referencia (Photoshop 2027, página de 800 × 12000) preguntar cuesta 4 ms, leer el identificador del historial 63 ms y guardar la copia 0,2 s; un cambio tarda menos de un segundo en verse.

## Cómo habla con Photoshop

`core/photoshop_live.py` tiene tres piezas:

| Pieza | Qué hace |
|---|---|
| `PowerShellHost` | Un PowerShell oculto que mantiene una conexión COM con Photoshop y ejecuta el JavaScript que recibe. Prueba `Photoshop.Application` y, si ese nombre está roto en el registro, los `Photoshop.Application.NNN`. |
| `Photoshop` | Las tres preguntas: abrir, estado (documento delante, revisión, documentos abiertos) y copia plana. La revisión es el identificador del estado del historial, que cambia aunque el historial esté lleno. |
| `LiveLink` | El hilo que sigue las páginas, espera a que pares y devuelve los parches. |

No se instala nada en Photoshop ni se añade ninguna dependencia a KuroPanel.

## Casos que cubre

- Photoshop ocupado (un filtro, un trazo): se espera y se vuelve a preguntar, sin aviso.
- Otra pestaña delante: no se exporta nada hasta que vuelves a la página.
- Cierras el documento o Photoshop: se deja de seguir y lo hecho se queda en KuroPanel. Photoshop no se vuelve a abrir solo.
- Cambias el tamaño del lienzo en Photoshop: se deja de seguir y se avisa, porque los parches ya no encajarían.
- Cerrar KuroPanel no cierra Photoshop ni sus documentos.

## Límites conocidos

- Mientras la página se sigue, lo que hiciste en Photoshop vuelve a llegar con el siguiente cambio aunque lo deshagas en KuroPanel. Para quitarlo, deshazlo en Photoshop.
- Si Photoshop está arrancando, KuroPanel espera hasta un minuto antes de avisar de que no pudo abrir la página.
- Lo que pintes en KuroPanel después queda por encima de lo que llegó de Photoshop.

## Pruebas

`tests/test_photoshop_live.py` recorre el viaje completo con un Photoshop simulado: edición, deshacer, trazos seguidos, otra pestaña, ocupado, cierre, error al abrir, el protocolo del proceso auxiliar y el botón en la ventana.
