import sys
from .base import *

DEBUG = True
STATICFILES_STORAGE = 'django.contrib.staticfiles.storage.StaticFilesStorage'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

CSRF_TRUSTED_ORIGINS = [
    'https://*.trycloudflare.com',
    'https://*.ngrok-free.app',
    'http://127.0.0.1',
    'http://localhost',
]

_puerto = 'local'
if 'runserver' in sys.argv:
    _puerto = '8000'
    for _arg in sys.argv:
        if _arg == 'runserver':
            continue
        if _arg.isdigit() and len(_arg) >= 4:
            _puerto = _arg
            break
        elif ':' in _arg and _arg.split(':')[-1].isdigit():
            _puerto = _arg.split(':')[-1]
            break

SESSION_COOKIE_NAME = os.environ.get('SESSION_COOKIE_NAME', f'bops_session_{_puerto}')

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer',
    }
}
