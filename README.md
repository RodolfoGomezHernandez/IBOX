# Nimbus - Sistema de People Analytics (Dotación y Reclutamiento)

Plataforma empresarial de recursos humanos construida en **Django 6**, orientada a la gestión integral de **Dotación** y **Reclutamiento y Selección**.

## Módulos Incluidos

- **Autenticación y Cuentas Corporativas (`core`):**
  - Inicio de sesión con normalización de usuario y RUT.
  - Recuperación y cambio obligatorio de contraseña.
  - Perfil de usuario y registro de actividad/auditoría.
  - Matriz de permisos granulares y asignación de roles.
  - Sistema de notificaciones reactivas.

- **Gestión de Dotación (`dotacion`):**
  - Maestro general de colaboradores con avatares y fotografías.
  - Validación y formateo en tiempo real de RUT chileno.
  - Autocompletado inteligente de Cuenta RUT (BancoEstado).
  - Mantenedor con barra flotante inferior ("push abajo") para acciones masivas e individuales.
  - Registro de contratos, turnos y documentos de personal.
  - Lista de colaboradores bloqueados (no recontratables).
  - Exportación e importación masiva en formato Excel (.xlsx).
  - Descarga de fichas de contratación individuales y consolidadas en PDF.

- **Reclutamiento y Selección (`reclutamiento`):**
  - Solicitudes de dotación por área y cargo.
  - Gestión de campañas y temporadas agrícolas estacionales.
  - Funnel de candidatos, postulaciones y tracking de estados.
  - Citaciones a entrevistas e inducción con integración a WhatsApp.
  - Registro público de postulaciones con enlace seguro.
  - KPIs analíticos de captura y cumplimiento de temporadas.
  - Soporte de anonimización legal de datos (Ley N° 21.719).

- **Estructura Organizacional y Maestros (`core.urls_configuracion`):**
  - Mantenedores de Áreas, Faenas, Cargos y Perfiles de Cargo.
  - Matriz de temporadas estacionales.

---

## Requisitos Previos

- **Python 3.12+** (probado con Python 3.13)
- **Node.js** (opcional, para recompilar estilos Tailwind CSS)
- **Git**

---

## Instalación y Puesta en Marcha

### 1. Clonar el repositorio
```bash
git clone https://github.com/RodolfoGomezHernandez/Nimbus.git
cd Nimbus
```

### 2. Configurar el Entorno Virtual
```bash
# Crear entorno virtual
python -m venv .venv

# Activar en Windows (PowerShell)
.venv\Scripts\Activate.ps1

# Activar en Linux/macOS
source .venv/bin/activate
```

### 3. Instalar Dependencias
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configurar Variables de Entorno
Copia el archivo `.env.example` como `.env` en la raíz del proyecto y ajusta tus credenciales locales:
```bash
cp .env.example .env
```

### 5. Ejecutar Migraciones
```bash
python manage.py migrate
```

### 6. Crear Superusuario Administrador
```bash
python manage.py createsuperuser
```

### 7. Iniciar el Servidor de Desarrollo
```bash
python manage.py runserver
```
La aplicación estará disponible en `http://127.0.0.1:8000/`.

---

## Reglas de Arquitectura y Seguridad

- **Prohibición Absoluta de Secretos:** Nunca incluir contraseñas, tokens de API o claves privadas en archivos del repositorio o commits. Toda variable sensible se lee desde el entorno con `.env`.
- **Estandarización de RUT:** Todo ingreso de RUT cuenta con algoritmo de validación de dígito verificador y formateo automático de puntos y guión.
- **Normalización ETL:** Los textos se procesan y almacenan en mayúsculas sin caracteres diacríticos para asegurar consistencia e interoperabilidad.
