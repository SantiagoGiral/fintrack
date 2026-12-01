# FINTRACK — Manual de Instalación y Despliegue

## Requisitos Previos

- **Opción Docker (recomendada para producción/portafolio)**: Docker Engine 24+ y Docker Compose v2+.
- **Opción Local (desarrollo)**: Python 3.11 o 3.12+, `pip` o `uv`, y opcionalmente PostgreSQL 16 (para desarrollo local rápido también soporta SQLite).

---

## Opción 1: Despliegue Completo con Docker Compose (PostgreSQL 16 + Alembic + FINTRACK)

1. Clona o ubica el repositorio `fintrack`:
   ```bash
   cd fintrack
   cp .env.example .env
   ```
2. Ajusta las credenciales en `.env` (especialmente `FINTRACK_JWT_SECRET` y `POSTGRES_PASSWORD`).
3. Construye y levanta los servicios:
   ```bash
   docker compose up --build
   ```
   El contenedor de FINTRACK ejecuta automáticamente `alembic upgrade head` al iniciar antes de lanzar Uvicorn.
4. Accede a la plataforma:
   - **Aplicación Web (Dashboard + Asistente)**: `http://localhost:8001/`
   - **API Swagger OpenAPI**: `http://localhost:8001/api/docs`
   - **ReDoc**: `http://localhost:8001/api/redoc`

---

## Opción 2: Instalación Local en Python

1. Crea y activa el entorno virtual:
   ```bash
   cd fintrack
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   # Linux / macOS:
   source .venv/bin/activate
   ```
2. Instala las dependencias:
   ```bash
   pip install -r requirements.txt
   ```
3. Copia el archivo de entorno:
   ```bash
   cp .env.example .env
   ```
4. Aplica las migraciones de Alembic:
   ```bash
   alembic upgrade head
   ```
5. Inicia el servidor:
   ```bash
   uvicorn fintrack.api.main:app --reload --port 8001
   ```

---

## Usuarios Demo Pre-cargados

| Usuario | Contraseña | Rol | Moneda Demo |
|---|---|---|---|
| `demo` | `FintrackDemo!2026` | `business_owner` | `COP` (`es-CO`) |
| `personal` | `FintrackUser!2026` | `personal` | `COP` (`es-CO`) |
| `admin` | `FintrackAdmin!2026` | `admin` | `COP` (`es-CO`) |

El usuario `demo` incluye 6 meses de historial financiero realista en **COP** (ingresos de ventas y servicios, nómina/arriendo/marketing/servicios, transferencias internas, presupuestos y obligaciones con fechas de vencimiento) para demostrar inmediatamente el Dashboard, las proyecciones con incertidumbre, los reportes Excel/PDF y el Asistente Financiero.

---

## Ejecución de Pruebas Automatizadas

```bash
pytest -v
```
