# KuroPanel Studio: notas para asistentes de código

## Usa el grafo del código antes de leer archivos

El repositorio se consulta con [graphify](https://github.com/Graphify-Labs/graphify) para no gastar tokens
leyendo archivos enteros (`ui/canvas_view.py` y `ui/main_window.py` pasan de 5.000 líneas cada uno).

```bash
uv tool install graphifyy          # una vez por máquina (o: pipx install graphifyy)
graphify update . --no-cluster     # unos 10 s; solo código, en local, sin LLM
```

Antes de abrir un archivo grande:

- `graphify explain "nombre"`: dónde está una función o clase, quién la llama y a qué llama.
- `graphify path "A" "B"`: cómo se conectan dos símbolos.
- `graphify query "pregunta"`: el subgrafo que toca una pregunta.

Después lee solo las líneas que el grafo señala. Vuelve a ejecutar `graphify update . --no-cluster`
tras cambiar código. `graphify-out/` está en `.gitignore`: no se sube.

## Pruebas

- `QT_QPA_PLATFORM=offscreen python -m pytest -q` con `LOCALAPPDATA` en una carpeta temporal.
- `tests/test_box_workflow.py` y `tests/test_mask_training.py` se ejecutan en procesos aparte del resto.
- No llames a ningún OCR ni traductor de pago desde las pruebas.
