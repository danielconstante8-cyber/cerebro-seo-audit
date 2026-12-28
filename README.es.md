# Cerebro SEO Audit (español)

Herramienta de línea de comandos en Python para revisar SEO multilingüe de sitios estáticos de manera reproducible y sin modificar el sitio. Señala problemas de canonical, hreflang y metadatos. Desarrollada para [Cerebro Híbrido](https://cerebrohibrido.com), como proyecto independiente con ejemplos sintéticos. No contiene datos privados del sitio.

## Primer uso sin instalar

Requiere Python 3.10 o posterior. Desde la carpeta del proyecto:

```bash
python3 -m cerebro_seo_audit --directory tests/fixtures/site \
  --base-url https://example.test/ --expected-lang es --expected-lang en \
  --expected-lang pt-BR --check-links --json
```

El resultado esperado es tres páginas revisadas sin hallazgos. No hay conexión a internet.

Instalación opcional en un entorno virtual (la compilación necesita setuptools):

```bash
python3 -m venv .venv
# macOS/Linux:
. .venv/bin/activate
# PowerShell: .venv\Scripts\Activate.ps1
python -m pip install .
cerebro-seo-audit --help
```

## Auditoría de tu web

Antes de publicar, usa el modo local para revisar el directorio de páginas generadas:

```bash
cerebro-seo-audit --directory ./dist --base-url https://tu-sitio.example/ \
  --max-pages 500 --json > reporte-seo.json
```

Para revisar un sitemap público de un sitio propio o con permiso explícito, confirma la autorización y utiliza una URL HTTPS final, sin redirecciones:

```bash
cerebro-seo-audit --sitemap https://tu-sitio.example/sitemap.xml \
  --authorized --max-pages 50 --delay 1.5 --json > reporte-seo-live.json
```

Los dominios de los ejemplos son marcadores. El modo web es estrictamente de lectura: GET secuencial, sin login, cookies, credenciales, POST, cambios al sitio ni solicitudes de indexación. Revisa robots.txt, respeta exclusiones y demoras admitidas, detiene el acceso si falla robots.txt salvo 404/410, rechaza redirecciones y orígenes distintos, evita direcciones DNS no públicas y URL con parámetros de consulta. Límite de 2 MiB por respuesta, 20 sitemaps y 100 HTML por defecto (máximo 1000), con al menos 0,5 segundos entre solicitudes.

## Qué revisa

- Canonical ausente, múltiple, inválido, no autorreferente o dirigido a una página observada con noindex.
- Hreflang inválido, duplicado, sin autorreferencia, sin reciprocidad, conjunto de equivalencias diferente, idioma discordante y destino observado con noindex; divergencias entre el HTML y el sitemap.
- Idiomas opcionales esperados: repite `--expected-lang es --expected-lang en --expected-lang pt-BR` únicamente si realmente esperas esas versiones en todas las páginas indexables.
- Título y meta descripción ausentes, duplicados y consejos heurísticos de longitud.
- `--check-links`: informa destinos internos no observados, sin solicitarlos. **No demuestra enlaces rotos**.
- Cobertura parcial declarada cuando hay límites, restricciones de robots, exclusiones o errores de acceso.

## JSON y códigos de salida

El esquema JSON versión 1 especifica `summary` (páginas descubiertas, auditadas, cobertura completa, errores, advertencias e información), y una lista `findings` con gravedad, código estable, URL, detalle y destino opcional. El resultado se ordena sin marcas de tiempo. Los valores de consultas y credenciales URL se ocultan en los campos de URL del informe; revisa cualquier diagnóstico antes de compartirlo. Código de salida 0: no hay errores (puede haber advertencias o cobertura parcial); 1: errores o ninguna página auditada; 2: opciones inválidas.

## Límites

Solo analiza HTML estático y las etiquetas del head, no ejecuta JavaScript ni reproduce reglas de servidores. Supone `index.html` como ruta con barra final y mantiene las demás extensiones. El modo local usa UTF-8. Solo recorre el origen autorizado y admite XML normal, no sitemaps comprimidos. No valida completamente todos los códigos BCP 47. Hreflang entre dominios puede ser correcto pero aparecerá como no observado. Una discrepancia sitemap/HTML no siempre es un error si se usa intencionalmente una sola forma de indicar idiomas. Tampoco ofrece garantías de posicionamiento, volumen de búsquedas o indexación real. Revisar el contexto antes de corregir.

Las verificaciones DNS reducen solicitudes accidentales a direcciones privadas, pero no constituyen una defensa completa contra DNS rebinding ni entornos de red maliciosos. No conviertas este CLI en un servicio web que acepte URL arbitrarias. Los reportes pueden revelar rutas o diagnósticos internos; mantenlos privados salvo revisión.

## Pruebas y skill

```bash
python3 -B -m unittest discover -s tests -v
```

Los casos son sintéticos y la red se simula. La skill reutilizable está en `skills/cerebro-seo-audit/SKILL.md`: cópiala a la carpeta de skills de tu agente y deja el CLI disponible en PATH o indica la ubicación del proyecto.

Licencia MIT © 2026 Daniel Constante (Cerebro Híbrido).

## Herramientas de código abierto relacionadas

- [Cerebro Subtitle QA](https://github.com/danielconstante8-cyber/cerebro-subtitle-qa) — Revisa estructura y tiempos de SRT/WebVTT sin modificar subtítulos.
- [Cerebro Video Preflight](https://github.com/danielconstante8-cyber/cerebro-video-preflight) — Revisa encuadre, códec, audio y decodificación opcional de video local.
- [Cerebro PDF Check](https://github.com/danielconstante8-cyber/cerebro-pdf-check) — Revisa texto extraíble y posibles escaneos de PDF local; no realiza OCR.

Más recursos para creadores: [Cerebro Híbrido](https://cerebrohibrido.com/recursos/creadores/).
