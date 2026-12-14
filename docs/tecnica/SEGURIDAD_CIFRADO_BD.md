# Cifrado de Datos Sensibles en Base de Datos — Nimbus ERP

## 1. Arquitectura y Diseño

Nimbus ERP implementa cifrado simétrico autenticado a nivel de campo en la capa ORM transversal (`core/crypto.py`), compatible tanto con **SQLite** (desarrollo local) como con **PostgreSQL** (producción).

- **Algoritmo**: `Fernet` / `MultiFernet` de la librería `cryptography` (AES-128-CBC + HMAC-SHA256 con timestamp).
- **Prefijo en BD**: `enc::v1::<token_fernet>`.
- **Campos personalizados**:
  - `core.crypto.EncryptedCharField`: almacena el ciphertext en columna `TEXT` (evitando truncamiento por `max_length`), manteniendo el comportamiento de `CharField` (`TextInput` / `Select` con `choices`) en formularios Django.
  - `core.crypto.EncryptedTextField`: almacena el ciphertext en columna `TEXT` con `Textarea` en formularios.
  - `core.crypto.EncryptedEmailField`: igual que `EncryptedCharField` con validación `EmailField`.
  - `core.crypto.EncryptedDateField`: cifra fechas ISO (`YYYY-MM-DD`) en columna `TEXT` y retorna `datetime.date` en Python (`forms.DateField` en formularios).
- **Índice ciego HMAC-SHA256 (`telefono_hash`)**: `Candidato` y `Colaborador` mantienen un hash determinista (`core.crypto.blind_index_telefono`) de los últimos 9 dígitos del teléfono para detectar teléfonos duplicados en SQL sin exponer el número en texto plano.
- **Preservación de nulos y vacíos**: `None` y `""` no se cifran para no romper filtros `isnull=True` ni cadenas vacías.
- **Compatibilidad de migración**: si un registro previo está en texto plano, se lee sin error hasta ejecutar el comando de cifrado masivo.

---

## 2. Campos Cifrados (Categoría Especial, Financieros, Contacto, Domicilio y Nacimiento)

*(Se mantienen sin cifrar `rut` y `nombres`/`apellidos`/`nombre_completo` para preservar claves primarias/foráneas y búsquedas rápidas, además de dimensiones agregables de KPIs como `comuna`, `ciudad`, `region`, `sexo`, `escolaridad`, `cargo`, `area` y `seccion`.)*

| Aplicación | Modelo | Campos cifrados |
|---|---|---|
| `reclutamiento` (`apps/administracion_finanzas/personas`) | `Candidato` | `fecha_nacimiento`, `telefono` (+ `telefono_hash`), `email`, `contacto_emergencia_nombre`, `contacto_emergencia_parentesco`, `contacto_emergencia_telefono`, `direccion`, `numero`, `sector`, `titulo_profesional`, `prevision_salud`, `isapre`, `afp`, `tipo_pension`, `tipo_discapacidad`, `banco`, `tipo_cuenta`, `numero_cuenta`, `motivo_bloqueo`, `observacion_ia` |
| `reclutamiento` (`apps/administracion_finanzas/personas`) | `FotoSolicitud` | `telefono` |
| `reclutamiento` (`apps/administracion_finanzas/personas`) | `EventoCandidato` | `descripcion` |
| `reclutamiento` (`apps/administracion_finanzas/personas`) | `ParticipacionTemporada` | `motivo_termino` |
| `dotacion` (`apps/administracion_finanzas/rrhh`) | `Colaborador` | `fecha_nacimiento`, `titulo_profesional`, `email`, `correo_institucional`, `telefono` (+ `telefono_hash`), `direccion`, `sector`, `contacto_emergencia_nombre`, `contacto_emergencia_parentesco`, `contacto_emergencia_telefono`, `afp`, `sistema_salud`, `isapre`, `tipo_pension`, `tipo_discapacidad`, `banco`, `tipo_cuenta`, `numero_cuenta`, `forma_pago`, `sindicato`, `motivo_fuero`, `motivo_bloqueo` |
| `dotacion` (`apps/administracion_finanzas/rrhh`) | `HistorialEstado` | `motivo` |
| `dotacion` (`apps/administracion_finanzas/rrhh`) | `PersonaBloqueada` | `motivo` |
| `asistencia` (`apps/administracion_finanzas/rrhh/asistencia`) | `IncidenciaAsistencia` | `motivo` |

---

## 3. Gestión de Llaves (`.env`)

Las llaves nunca se almacenan en el código fuente ni en el repositorio. Se configuran mediante la variable de entorno `FIELD_ENCRYPTION_KEYS` (lista separada por comas):

```bash
# Generar una nueva llave Fernet:
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

```env
FIELD_ENCRYPTION_KEYS=<llave_primaria_vigente>
```

> [!CAUTION]
> Respalde la llave de producción en un gestor de secretos seguro. Si se pierde `FIELD_ENCRYPTION_KEYS`, los valores cifrados en la base de datos no pueden recuperarse.

---

## 4. Comandos de Operación y Rotación de Llaves

```bash
# 1. Auditar estado (cuántos valores están cifrados vs texto plano)
python manage.py encriptar_datos_sensibles --verificar

# 2. Cifrar todos los registros en texto plano existentes en la BD
python manage.py encriptar_datos_sensibles

# 3. Rotar llaves sin downtime:
#    a) Colocar la nueva llave primero en FIELD_ENCRYPTION_KEYS=<llave_nueva>,<llave_anterior>
#    b) Ejecutar:
python manage.py encriptar_datos_sensibles --rotar-llaves
python manage.py encriptar_imagenes_sensibles --rotar-llaves
#    c) Retirar <llave_anterior> de FIELD_ENCRYPTION_KEYS una vez confirmada la rotación.
```

---

## 5. Cifrado de Imágenes y Archivos Sensibles en Disco (`media/`)

Todas las fotografías y documentos de personas se almacenan cifrados en disco mediante `core.crypto.EncryptedFileSystemStorage` (cabecera `NMBENC1\x00` + token Fernet) y se sirven únicamente a usuarios autenticados a través de `/media-segura/<ruta>` (`core.media_views.servir_archivo_cifrado`), con protección contra Path Traversal y cabeceras `Cache-Control: private, no-store` y `X-Content-Type-Options: nosniff`.

- **Campos con `EncryptedFileSystemStorage`**:
  - `Candidato`: `foto_cedula_frente`, `foto_cedula_dorso`, `foto_selfie`, `foto_reconocimiento_facial`
  - `EventoCandidato.imagen`, `AdjuntoEventoCandidato.imagen`
  - `Colaborador.foto`, `PersonaBloqueada.foto`, `AdjuntoPersonaBloqueada.imagen`
- **Comando de cifrado y auditoría de archivos**:
  ```bash
  python manage.py encriptar_imagenes_sensibles --verificar
  python manage.py encriptar_imagenes_sensibles
  python manage.py encriptar_imagenes_sensibles --rotar-llaves
  ```
