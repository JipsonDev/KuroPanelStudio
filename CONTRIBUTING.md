# Cómo contribuir

¡Gracias por tu interés en KuroPanel Studio! Se aceptan reportes de errores,
propuestas y mejoras de código o documentación.

*English speakers: issues and pull requests in English are welcome too.*

## Reportar un error o proponer una mejora

1. Busca en los [issues](https://github.com/JipsonDev/KuroPanelStudio/issues)
   por si ya está reportado.
2. Comprueba que el problema sigue ocurriendo en la
   [última versión](https://github.com/JipsonDev/KuroPanelStudio/releases/latest).
3. Abre un issue con la plantilla correspondiente. Incluye versión, sistema,
   hardware y pasos para reproducirlo.

No publiques claves API, credenciales ni páginas que no puedas compartir
legalmente. Para problemas de seguridad, sigue [SECURITY.md](SECURITY.md).

## Preparar el entorno

Necesitas Windows 10/11 x64, Python 3.11 o posterior y Git LFS. Los pasos
completos están en [Instalación desde el código fuente](README.md#instalación-desde-el-código-fuente).

```powershell
git lfs install
git clone https://github.com/JipsonDev/KuroPanelStudio.git
cd KuroPanelStudio
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest
python -m pytest -q
```

## Enviar un pull request

1. Crea una rama desde `main` con un nombre descriptivo, por ejemplo
   `fix/ocr-timeout` o `feat/export-webp`.
2. Mantén cada PR enfocado en un solo cambio.
3. Agrega o actualiza pruebas en `tests/` cuando cambies lógica de `core/`.
4. Ejecuta `python -m pytest -q` antes de enviarlo. El flujo **Tests** lo
   vuelve a ejecutar en cada PR.
5. Si el cambio es visible para el usuario, actualiza `CHANGELOG.md` y, si
   aplica, la documentación de `docs/`.
6. Completa la plantilla del PR: qué cambia, cómo se probó y qué riesgos
   conoces.

## Código generado con IA

Gran parte del proyecto se desarrolló con asistencia de IA. Si usas IA para
contribuir, revisa cada línea antes de enviarla, entiende lo que hace y
pruébala con páginas reales. Los PR sin explicación ni pruebas pueden cerrarse.

## Qué no incluir

- Claves API, `credentials.dat`, `api_configs.json` o `settings.json`.
- Proyectos `.mseproj` personales, compilaciones (`build/`, `dist/`) o entornos virtuales.
- Páginas, fuentes o modelos con derechos de terceros sin permiso o licencia compatible.
- Modelos nuevos sin su archivo de licencia en `Models/`.
