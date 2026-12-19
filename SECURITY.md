# Política de seguridad

## Versiones con soporte

Solo la [última versión publicada](https://github.com/JipsonDev/KuroPanelStudio/releases/latest)
recibe correcciones. La aplicación instalada puede actualizarse sola desde
**Configuración → Interfaz** o desde el menú superior.

## Reportar una vulnerabilidad

**No abras un issue público** para problemas de seguridad, por ejemplo:

- Exposición de claves API o de `credentials.dat`.
- Fallos en la verificación SHA-256 del actualizador automático.
- Archivos `.mseproj`, PSD/PSB o imágenes que ejecuten código o escriban fuera de su carpeta.

Repórtalo de forma privada desde la pestaña **Security → Report a vulnerability**
de este repositorio. Incluye la versión, los pasos para reproducirlo y el
impacto que observaste.

Recibirás una respuesta lo antes posible. Este es un proyecto personal, así que
los tiempos pueden variar.

## Buenas prácticas para usuarios

- Descarga el instalador solo desde las
  [Releases oficiales](https://github.com/JipsonDev/KuroPanelStudio/releases) y
  compara su SHA-256 con `SHA256SUMS.txt`.
- Usa claves API con el mínimo de permisos y límites de gasto en cada proveedor.
- Recuerda que el OCR y la traducción por API envían recortes de las páginas
  al proveedor que elijas.
