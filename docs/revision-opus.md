# Revisar páginas con Opus 5.6

*Exportar → Revisar página con Opus 5.6* o *Revisar capítulo con Opus 5.6*
(`core/page_reviewer.py`). El programa no cambia nada: señala y tú decides.

## Antes de usarlo

- Pon tu clave en *Configuración → Credenciales → Anthropic API key (revisión)*.
  Se crea en platform.claude.com y se guarda cifrada con Windows DPAPI. También
  vale la variable de entorno `ANTHROPIC_API_KEY`.
- Se paga por uso. La suscripción a Claude no lo incluye.
- Opus 5.6 exige que la cuenta conserve los datos 30 días.

## Qué se envía

La página original, la terminada y el texto y posición de sus cajas. No se envían
nombres de archivo ni del proyecto. Las páginas largas se cortan en partes de
hasta 1100 × 1600 px con algo de solape.

## Qué señala

Texto original sin borrar, dibujo o borde dañado, texto que se sale del globo,
mal colocado o difícil de leer, y globos sin traducir. No juzga la traducción.

## Precio

El programa muestra una estimación antes de enviar y el gasto aproximado al
terminar, con el precio de Opus 5.6 (4 US$ por millón de tokens de entrada y 20
US$ de salida). Una parte completa cuesta unos 0,05 US$. Las respuestas se guardan
en `%LOCALAPPDATA%\ManhuaSuiteEditor\Reviews`: lo que no cambió no se paga otra
vez, tampoco si cancelas a mitad.

Si el filtro de seguridad de Opus 5.6 rechaza una parte, la API la pasa sola a
otro modelo de Claude (`fallbacks`). Su precio puede ser distinto del mostrado.

## Límites

- Probado con respuestas simuladas, no con una clave real.
- Puede señalar cosas que están bien o no ver un fallo pequeño.
