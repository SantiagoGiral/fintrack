# FINTRACK — Arquitectura Técnica y Reglas de Negocio Financieras

## 1. Propósito de la Plataforma

**FINTRACK** es una plataforma web de inteligencia y gestión financiera orientada a personas, emprendedores y pequeñas empresas. Combina contabilidad operativa exacta (`Decimal`), presupuestación con alertas, control de obligaciones, flujo de caja acumulado, analítica predictiva con incertidumbre explícita, reportes exportables (Excel y PDF) y un asistente financiero conectado a los datos reales del usuario.

---

## 2. Reglas de Negocio y Precisión Contable

1. **Aritmética exacta sin deriva por punto flotante**:
   - Todo monto monetario se almacena en PostgreSQL como `NUMERIC(18, 4)` y se procesa exclusivamente con `decimal.Decimal` en Python.
   - No se aplican redondeos destructivos en cálculos intermedios (saldos, sumatorias, transferencias, ajustes ni ejecuciones presupuestales). El redondeo visual (`ROUND_HALF_EVEN`) solo se aplica al formatear la salida según la moneda (`COP`, `USD`, `EUR`, `MXN`, etc.).
2. **Integridad atómica de saldos**:
   - **Ingreso (`income`)**: suma exactamente el monto a la cuenta destino (`balance += amount`).
   - **Gasto (`expense`)**: resta exactamente el monto a la cuenta origen (`balance -= amount`).
   - **Transferencia (`transfer`)**: operación atómica de doble partida (`source.balance -= amount` y `destination.balance += amount`). Exige cuentas distintas pertenecientes al mismo usuario y **no altera** los totales de ingresos ni gastos del estado de resultados (evita doble contabilización).
   - **Ajuste (`adjustment`)**: registra explícitamente un motivo y traza el saldo anterior/nuevo sin perder auditoría.
3. **Historial inmutable de modificaciones**:
   - Cada edición o anulación de transacción genera un registro en `transaction_history` (valores previos, nuevos valores, motivo, actor y marca temporal) y recalcula exactamente los saldos afectados.
4. **Aislamiento estricto por usuario y roles**:
   - Toda consulta de cuentas, transacciones, presupuestos, obligaciones, analítica, reportes y asistente financiero filtra obligatoriamente por `user_id` del usuario autenticado (salvo endpoints administrativos explícitos para rol `admin`).
5. **Transparencia en proyecciones financieras**:
   - Toda proyección muestra explícitamente: periodo histórico analizado, modelo/supuestos utilizados, banda de incertidumbre (`lower_bound` / `upper_bound` basada en error estándar histórico) y nivel de confianza.

---

## 3. Arquitectura de Componentes

```mermaid
flowchart TB
    UI["Frontend Responsive<br/>(HTML5 + CSS3 + JS + Chart.js)"]
    API["FastAPI REST API<br/>(OpenAPI / Pydantic v2 / JWT / RBAC)"]

    subgraph Services["Servicios Financieros Independientes"]
        AUTH["Authentication & Audit"]
        ACC["Accounts Service<br/>(Bancos, Efectivo, Billeteras)"]
        TX["Transactions Service<br/>(Ingresos, Gastos, Transferencias,<br/>Comprobantes, Historial)"]
        BUD["Budgets Service<br/>(Límites y Alertas)"]
        CF["Cashflow & Obligations<br/>(Saldo Acumulado, Deudas, Cuotas)"]
        AN["Analytics Service<br/>(Pandas, NumPy, Scikit-learn)"]
        REP["Reports Service<br/>(Excel openpyxl + PDF ReportLab + Matplotlib)"]
        AI["AI Financial Assistant<br/>(Consultas reales con permisos)"]
    end

    DB[("PostgreSQL 16<br/>(SQLAlchemy 2.0 + Alembic)")]

    UI --> API
    API --> AUTH
    API --> ACC
    API --> TX
    API --> BUD
    API --> CF
    API --> AN
    API --> REP
    API --> AI

    AUTH --> DB
    ACC --> DB
    TX --> DB
    BUD --> DB
    CF --> DB
    AN --> DB
    REP --> DB
    AI --> BUD
    AI --> CF
    AI --> AN
    AI --> DB
```

---

## 4. Modelo de Datos Principal (PostgreSQL + Alembic)

```mermaid
erDiagram
    USERS ||--o{ USER_SESSIONS : "mantiene"
    USERS ||--o{ ACCOUNTS : "posee"
    USERS ||--o{ CATEGORIES : "define"
    USERS ||--o{ TRANSACTIONS : "registra"
    USERS ||--o{ BUDGETS : "configura"
    USERS ||--o{ OBLIGATIONS : "gestiona"
    USERS ||--o{ AUDIT_LOGS : "audita"
    ACCOUNTS ||--o{ TRANSACTIONS : "origen_o_destino"
    CATEGORIES ||--o{ TRANSACTIONS : "clasifica"
    CATEGORIES ||--o{ BUDGETS : "limita"
    TRANSACTIONS ||--o{ TRANSACTION_HISTORY : "traza"
    OBLIGATIONS ||--o{ OBLIGATION_PAYMENTS : "cuotas"
```
