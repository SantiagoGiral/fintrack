# FINTRACK — Plataforma de Inteligencia y Gestión Financiera

**FINTRACK** es una plataforma web integral de gestión e inteligencia financiera orientada a personas, emprendedores y pequeñas empresas (PYMEs). Combina contabilidad operativa exacta con `Decimal` (`NUMERIC(18, 4)`), presupuestos con alertas, flujo de caja acumulado, control de obligaciones, proyecciones con incertidumbre explícita, reportes exportables a Excel y PDF (con gráficos Matplotlib) y un **Asistente Financiero Inteligente** conectado a los datos reales del usuario.

---

## Stack Tecnológico

| Capa | Tecnologías |
|---|---|
| **Backend** | Python 3.12, FastAPI, PostgreSQL 16, SQLAlchemy 2.0, Pydantic v2, Alembic, PyJWT |
| **Frontend** | HTML5, CSS3 (diseño fintech responsive), JavaScript modular, Chart.js |
| **Análisis & Reportes** | Pandas, NumPy, Scikit-learn (`Ridge`, `IsolationForest`), Matplotlib, OpenPyXL, ReportLab |
| **Infraestructura & QA** | Docker, Docker Compose, Git, Pytest |

---

## Módulos y Capacidades Clave

1. **Usuarios, Perfiles y Seguridad (`fintrack/authentication/`)**:
   - Registro, login, logout con revocación real de sesión JWT, roles RBAC (`admin`, `business_owner`, `analyst`, `personal`), aislamiento estricto de datos por usuario y auditoría financiera.
   - Moneda configurable (`COP` por defecto en demo + `USD`, `EUR`, `MXN`, `PEN`, `BRL`, `GBP`) y formato regional.
2. **Cuentas y Conciliación (`fintrack/accounts/`)**:
   - Cuentas bancarias, efectivo y billeteras digitales.
   - Ajustes contables auditados y verificación de integridad de saldos contra el libro mayor (`difference == 0.0000`).
3. **Transacciones (`fintrack/transactions/`)**:
   - Ingresos, gastos y transferencias internas atómicas de doble partida (excluidas del estado de resultados para evitar doble contabilización).
   - Categorías, etiquetas, fechas, adjunto seguro de comprobantes e historial inmutable de modificaciones (`transaction_history`).
4. **Presupuestos (`fintrack/budgets/`)**:
   - Presupuesto global mensual y límites por categoría con alertas automáticas (`ok`, `warning` desde 80%, `exceeded` > 100%).
5. **Flujo de Caja y Obligaciones (`fintrack/cashflow/`)**:
   - Entradas, salidas, flujo neto, saldo acumulado y comparación entre periodos.
   - Gestión de deudas, cuotas, intereses, calendario de vencimientos y registro de abonos vinculados a cuentas.
6. **Inteligencia Financiera (`fintrack/analytics/`)**:
   - Proyección de ingresos, gastos y flujo de caja con **supuestos explícitos, periodo analizado e intervalo de incertidumbre al 80%**.
   - Detección de gastos atípicos (`IsolationForest` + desviación por categoría), categorías de mayor crecimiento, tendencia de ahorro y recomendaciones basadas en datos históricos.
7. **Asistente Financiero IA (`fintrack/ai_assistant/`)**:
   - Responde preguntas reales del usuario (*¿Cuánto gasté este mes?*, *¿Cuál es mi categoría de mayor gasto?*, *¿Cuánto puedo ahorrar?*, *¿Cómo cambió mi flujo de caja?*, *¿Estoy cumpliendo mi presupuesto?*, vencimientos y proyecciones) respetando permisos y aislamiento por usuario.
8. **Reportes (`fintrack/reports/`)**:
   - Exportación a **Excel (`.xlsx`)** multi-hoja y **PDF (`.pdf`)** con gráfico **Matplotlib** incrustado, tablas de ejecución presupuestal y recomendaciones.

---

## Inicio Rápido

### Opción A — Docker Compose (PostgreSQL 16 + Alembic + FINTRACK)
```bash
cp .env.example .env
docker compose up --build
```
- **App Web**: `http://localhost:8001/`
- **Swagger OpenAPI**: `http://localhost:8001/api/docs`

### Opción B — Ejecución Local en Python
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn fintrack.api.main:app --reload --port 8001
```

### Perfiles Demo Pre-cargados (COP)
| Usuario | Contraseña | Rol | Descripción |
|---|---|---|---|
| `demo` | `FintrackDemo!2026` | `business_owner` | PYME demo con 6 meses de historial en COP, presupuestos y obligaciones |
| `personal` | `FintrackUser!2026` | `personal` | Cuenta personal aislada para validar separación de datos |
| `analyst` | `FintrackAnalyst!2026` | `analyst` | Rol solo lectura + exportación de reportes |
| `admin` | `FintrackAdmin!2026` | `admin` | Acceso administrativo y auditoría |

---

## Pruebas Automatizadas
```bash
pytest -v
```
Verifica precisión contable `Decimal` (sin deriva de punto flotante), conciliación de saldos, transferencias atómicas, presupuestos con alertas, flujo de caja acumulado, obligaciones, proyecciones con bandas de incertidumbre, asistente IA, aislamiento por usuario, RBAC y exportación de Excel/PDF.

---

## Documentación Adicional
- [Arquitectura y Reglas de Negocio](docs/ARCHITECTURE.md)
- [Manual de Instalación](docs/INSTALLATION.md)
- [Guía de API REST](docs/API_GUIDE.md)
