# Fuentes de la obra: contexto de Gemini en la traducción

Ni los cuadernos de Gemini (antes NotebookLM) ni los Gems tienen una API pública
que se pueda llamar con una clave de la API de Gemini, así que KuroPanel no puede
conectarse a ellos directamente. Lo que sí se puede es sacar su conocimiento y
dárselo al traductor:

1. **Cuaderno de Gemini / NotebookLM:** en cada nota o respuesta usa
   «Exportar a Docs». En Google Docs, *Archivo → Descargar → .docx o .txt*.
   También puedes descargar las fuentes originales del cuaderno si son documentos.
2. **Gem:** copia sus instrucciones y, si tiene archivos de conocimiento, descárgalos.
3. En **Ajustes → Proyecto → Fuentes de la obra**, pulsa **Añadir archivos…** o
   **Pegar texto del Gem o cuaderno…**.

Los archivos se guardan en la carpeta `context` del proyecto de traducción y se
envían en cada solicitud, después del prompt permanente y antes del glosario,
que es la parte estable que los proveedores cobran a precio de caché.

Límites por solicitud: Gemini 400 000 caracteres, OpenAI 120 000, DeepSeek y
Alibaba 60 000. Qwen-MT y DeepL no usan las fuentes. Más fuentes significa más
tokens en cada lote: deja solo lo útil para traducir (personajes, relaciones,
tratamientos, nombres, resumen de la historia).

Para convertir las fuentes en glosario, usa además **Importar contexto (.txt)…**:
envía su prompt en el chat del Gem o del cuaderno y pega la respuesta.
