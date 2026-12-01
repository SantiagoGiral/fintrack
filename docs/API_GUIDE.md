# FINTRACK — Guía de API REST

Documentación interactiva disponible en:
- **Swagger UI**: `http://localhost:8001/api/docs`
- **ReDoc**: `http://localhost:8001/api/redoc`

## Endpoints por Módulo

- **Autenticación y Perfil**: `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`, `PATCH /api/v1/auth/profile`, `GET /api/v1/currencies`
- **Cuentas**: `GET /api/v1/accounts`, `POST /api/v1/accounts`, `POST /api/v1/accounts/{id}/adjustments`, `GET /api/v1/accounts/{id}/verify`
- **Transacciones y Categorías**: `GET /api/v1/categories`, `POST /api/v1/categories`, `GET /api/v1/transactions`, `POST /api/v1/transactions`, `PATCH /api/v1/transactions/{id}`, `POST /api/v1/transactions/{id}/void`, `GET /api/v1/transactions/{id}/history`, `POST /api/v1/transactions/{id}/receipt`
- **Presupuestos**: `GET /api/v1/budgets`, `POST /api/v1/budgets`
- **Flujo de Caja y Obligaciones**: `GET /api/v1/cashflow/monthly`, `GET /api/v1/cashflow/compare`, `GET /api/v1/obligations`, `POST /api/v1/obligations`, `POST /api/v1/obligations/{id}/payments`
- **Inteligencia Financiera**: `GET /api/v1/analytics/overview`, `GET /api/v1/analytics/projections`, `GET /api/v1/analytics/atypical-expenses`
- **Dashboard**: `GET /api/v1/dashboard/summary`
- **Reportes**: `GET /api/v1/reports/monthly`, `GET /api/v1/reports/export/excel`, `GET /api/v1/reports/export/pdf`
- **Asistente Financiero**: `GET /api/v1/assistant/suggestions`, `POST /api/v1/assistant/ask`
