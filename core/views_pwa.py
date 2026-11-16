import os
import mimetypes
from django.conf import settings
from django.http import HttpResponse, Http404, FileResponse
from django.views.decorators.clickjacking import xframe_options_exempt

# Directorio donde Expo Web exporta la aplicación compilada
PWA_DIST_DIR = os.path.abspath(os.path.join(settings.BASE_DIR, '..', 'app_movil', 'dist'))

@xframe_options_exempt
def pwa_serve_view(request, path=''):
    """
    Sirve la versión PWA / Web de la app móvil Mi Aurora en la ruta /app/.
    Permite a los usuarios de iPhone (iOS) y navegadores móviles instalar la app
    como un acceso directo independiente (Standalone PWA) directamente desde Safari/Chrome.
    """
    if path:
        clean_path = path.lstrip('/')
        file_path = os.path.normpath(os.path.join(PWA_DIST_DIR, clean_path))
        
        # Prevenir Path Traversal
        if not file_path.startswith(PWA_DIST_DIR):
            raise Http404("Recurso no encontrado")
        
        if os.path.isfile(file_path):
            content_type, _ = mimetypes.guess_type(file_path)
            if file_path.endswith('.json') or file_path.endswith('.webmanifest'):
                content_type = 'application/manifest+json'
            elif file_path.endswith(('.js', '.mjs')):
                content_type = 'application/javascript'
            elif file_path.endswith('.css'):
                content_type = 'text/css'
            elif file_path.endswith('.wasm'):
                content_type = 'application/wasm'
            elif file_path.endswith('.ico'):
                content_type = 'image/x-icon'
            respuesta = FileResponse(open(file_path, 'rb'), content_type=content_type or 'application/octet-stream')
            # Bundles con hash y motor de detección versionado: no cambian, se guardan un año
            if clean_path.startswith(('_expo/static/', 'mediapipe/')):
                respuesta['Cache-Control'] = 'public, max-age=31536000, immutable'
            return respuesta

    # Servir index.html de la PWA
    index_file = os.path.join(PWA_DIST_DIR, 'index.html')
    if not os.path.exists(index_file):
        return HttpResponse(
            """
            <!DOCTYPE html>
            <html lang="es">
            <head><meta charset="utf-8"><title>Mi Aurora Móvil</title></head>
            <body style="font-family:sans-serif; text-align:center; padding:50px; background:#001E3D; color:#FFF;">
                <h2>Mi Aurora Móvil (PWA)</h2>
                <p>La versión web móvil está siendo preparada. Ejecute <code>npm run build:web</code> dentro de <code>app_movil</code>.</p>
            </body>
            </html>
            """,
            content_type='text/html; charset=utf-8'
        )
    
    with open(index_file, 'r', encoding='utf-8') as f:
        html = f.read()

    # Inyectar meta-tags de iOS para Safari (Standalone PWA y touch-icon) si no están presentes
    if '<meta name="apple-mobile-web-app-capable"' not in html:
        ios_meta = """
    <meta name="apple-mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
    <meta name="apple-mobile-web-app-title" content="Mi Aurora" />
    <link rel="apple-touch-icon" href="/app/apple-touch-icon.png" />
    <link rel="manifest" href="/app/manifest.json" />
    <meta name="theme-color" content="#001E3D" />
        """
        html = html.replace('</head>', f'{ios_meta}\n</head>')
    
    return HttpResponse(html, content_type='text/html; charset=utf-8')
