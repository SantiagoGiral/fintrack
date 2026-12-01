"""Datos semilla de demostración en COP (6 meses de operación realista + usuarios con roles)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.authentication.security import hash_password
from fintrack.budgets.service import BudgetsService
from fintrack.cashflow.obligations import ObligationsService
from fintrack.cashflow.service import _shift_month
from fintrack.models import Category, User
from fintrack.transactions.service import TransactionsService

DEFAULT_CATEGORIES = [
    ("Ventas de Servicios", "income", "#10b981"),
    ("Consultoría", "income", "#059669"),
    ("Otros Ingresos", "income", "#14b8a6"),
    ("Nómina", "expense", "#ef4444"),
    ("Arriendo Oficina", "expense", "#f97316"),
    ("Marketing Digital", "expense", "#8b5cf6"),
    ("Software y Nube", "expense", "#3b82f6"),
    ("Servicios Públicos", "expense", "#06b6d4"),
    ("Alimentación y Operación", "expense", "#f59e0b"),
    ("Impuestos y Legales", "expense", "#ec4899"),
]


def ensure_default_categories(db: Session, user_id: int) -> dict[str, Category]:
    mapping: dict[str, Category] = {}
    for name, kind, color in DEFAULT_CATEGORIES:
        cat = (
            db.query(Category)
            .filter(Category.user_id == user_id, Category.name == name, Category.kind == kind)
            .first()
        )
        if not cat:
            cat = Category(user_id=user_id, name=name, kind=kind, color=color)
            db.add(cat)
            db.flush()
        mapping[name] = cat
    db.commit()
    return mapping


def seed_demo_data(db: Session) -> dict[str, int]:
    """Crea usuarios demo con roles, cuentas en COP, historial de 6 meses, presupuestos y obligaciones."""
    created = {"users": 0, "transactions": 0}

    users_spec = [
        ("demo", "demo@fintrack.local", "Sofía Ramírez", "FintrackDemo!2026", "business_owner", "sme", "Estudio Creativo Andino S.A.S."),
        ("personal", "personal@fintrack.local", "Andrés Pardo", "FintrackUser!2026", "personal", "personal", None),
        ("analyst", "analyst@fintrack.local", "Laura Gómez (Analista)", "FintrackAnalyst!2026", "analyst", "sme", "Estudio Creativo Andino S.A.S."),
        ("admin", "admin@fintrack.local", "Administrador FINTRACK", "FintrackAdmin!2026", "admin", "sme", "FINTRACK HQ"),
    ]

    user_objs: dict[str, User] = {}
    for username, email, full_name, pwd, role, ptype, biz in users_spec:
        u = db.query(User).filter(User.username == username).first()
        if not u:
            u = User(
                username=username,
                email=email,
                full_name=full_name,
                password_hash=hash_password(pwd),
                role=role,
                profile_type=ptype,
                business_name=biz,
                currency="COP",
                locale="es-CO",
                is_active=True,
            )
            db.add(u)
            db.commit()
            db.refresh(u)
            created["users"] += 1
        user_objs[username] = u
        ensure_default_categories(db, u.id)

    # Poblar historial financiero realista para 'demo' solo si aún no tiene cuentas
    demo = user_objs["demo"]
    acc_svc = AccountsService(db)
    if not acc_svc.list_accounts(demo.id):
        cats = ensure_default_categories(db, demo.id)
        bank = acc_svc.create_account(
            user=demo,
            name="Bancolombia Empresarial",
            account_type="bank",
            institution="Bancolombia",
            currency="COP",
            initial_balance=Decimal("12500000"),
        )
        cash = acc_svc.create_account(
            user=demo,
            name="Caja Menor Oficina",
            account_type="cash",
            institution="Efectivo",
            currency="COP",
            initial_balance=Decimal("1200000"),
        )
        wallet = acc_svc.create_account(
            user=demo,
            name="Nequi Negocios",
            account_type="digital_wallet",
            institution="Nequi",
            currency="COP",
            initial_balance=Decimal("2300000"),
        )

        tx_svc = TransactionsService(db)
        today = date.today()

        # 6 meses de operación progresiva (crecimiento moderado de ingresos + gastos realistas en COP)
        for offset in range(5, -1, -1):
            y, m = _shift_month(today.year, today.month, -offset)
            step = 5 - offset  # 0..5

            # Ingresos mensuales
            tx_svc.create_transaction(
                user=demo,
                tx_type="income",
                account_id=bank.id,
                category_id=cats["Ventas de Servicios"].id,
                amount=Decimal(str(11500000 + step * 550000)),
                tx_date=date(y, m, 5),
                description=f"Facturación mensual clientes recurrentes {y}-{m:02d}",
                tags=["facturacion", "recurrente"],
            )
            tx_svc.create_transaction(
                user=demo,
                tx_type="income",
                account_id=wallet.id,
                category_id=cats["Consultoría"].id,
                amount=Decimal(str(2400000 + step * 180000)),
                tx_date=date(y, m, 18),
                description=f"Asesoría estratégica proyecto digital {y}-{m:02d}",
                tags=["consultoria"],
            )

            # Gastos fijos y operativos
            tx_svc.create_transaction(
                user=demo,
                tx_type="expense",
                account_id=bank.id,
                category_id=cats["Nómina"].id,
                amount=Decimal("4800000"),
                tx_date=date(y, m, 15),
                description=f"Pago nómina equipo operativo {y}-{m:02d}",
                tags=["fijo", "nomina"],
            )
            tx_svc.create_transaction(
                user=demo,
                tx_type="expense",
                account_id=bank.id,
                category_id=cats["Arriendo Oficina"].id,
                amount=Decimal("2100000"),
                tx_date=date(y, m, 3),
                description=f"Arriendo espacio coworking {y}-{m:02d}",
                tags=["fijo", "arriendo"],
            )
            tx_svc.create_transaction(
                user=demo,
                tx_type="expense",
                account_id=wallet.id,
                category_id=cats["Software y Nube"].id,
                amount=Decimal(str(680000 + step * 25000)),
                tx_date=date(y, m, 10),
                description="Suscripciones cloud y herramientas SaaS",
                tags=["saas", "cloud"],
            )
            tx_svc.create_transaction(
                user=demo,
                tx_type="expense",
                account_id=cash.id,
                category_id=cats["Alimentación y Operación"].id,
                amount=Decimal(str(520000 + step * 30000)),
                tx_date=date(y, m, 12),
                description="Insumos cafetería y gastos operativos oficina",
                tags=["operacion"],
            )
            tx_svc.create_transaction(
                user=demo,
                tx_type="expense",
                account_id=bank.id,
                category_id=cats["Servicios Públicos"].id,
                amount=Decimal("430000"),
                tx_date=date(y, m, 14),
                description="Internet fibra óptica y energía",
                tags=["servicios"],
            )

            # Marketing: normal meses 0..4, campaña atípica en el mes actual para demostrar detección de anomalías y alerta presupuestal
            mkt_amt = Decimal("3650000") if offset == 0 else Decimal(str(950000 + step * 60000))
            tx_svc.create_transaction(
                user=demo,
                tx_type="expense",
                account_id=bank.id,
                category_id=cats["Marketing Digital"].id,
                amount=mkt_amt,
                tx_date=date(y, m, min(20, today.day if offset == 0 else 20)),
                description="Campaña pauta lanzamiento anual" if offset == 0 else "Pauta digital mensual Meta/Google",
                tags=["marketing", "crecimiento"],
            )

            # Transferencia interna mensual (no altera P&L)
            tx_svc.create_transaction(
                user=demo,
                tx_type="transfer",
                account_id=bank.id,
                destination_account_id=cash.id,
                amount=Decimal("600000"),
                tx_date=date(y, m, 8),
                description="Reposición mensual de caja menor",
                tags=["interno"],
            )
            created["transactions"] += 9

        # Presupuestos del mes actual
        bud_svc = BudgetsService(db)
        bud_svc.upsert_budget(user=demo, year=today.year, month=today.month, limit_amount=Decimal("12000000"), notes="Techo operativo mensual")
        bud_svc.upsert_budget(user=demo, year=today.year, month=today.month, category_id=cats["Marketing Digital"].id, limit_amount=Decimal("2000000"), alert_threshold_pct=Decimal("80"))
        bud_svc.upsert_budget(user=demo, year=today.year, month=today.month, category_id=cats["Nómina"].id, limit_amount=Decimal("5000000"), alert_threshold_pct=Decimal("85"))
        bud_svc.upsert_budget(user=demo, year=today.year, month=today.month, category_id=cats["Software y Nube"].id, limit_amount=Decimal("900000"), alert_threshold_pct=Decimal("80"))

        # Obligaciones activas
        ob_svc = ObligationsService(db)
        ob_svc.create_obligation(
            user=demo,
            title="Crédito Capital de Trabajo",
            creditor="Bancolombia",
            obligation_type="loan",
            total_amount=Decimal("18000000"),
            installment_amount=Decimal("1650000"),
            total_installments=12,
            due_date=today + timedelta(days=5),
            interest_rate_pct=Decimal("14.50"),
            notes="Crédito empresarial para renovación de equipos",
        )
        ob_svc.create_obligation(
            user=demo,
            title="Tarjeta Corporativa Visa",
            creditor="Banco de Bogotá",
            obligation_type="credit_card",
            total_amount=Decimal("2400000"),
            installment_amount=Decimal("800000"),
            total_installments=3,
            due_date=today + timedelta(days=14),
            interest_rate_pct=Decimal("24.00"),
            notes="Licencias anuales y viajes comerciales",
        )
        ob_svc.create_obligation(
            user=demo,
            title="Declaración Retención en la Fuente",
            creditor="DIAN",
            obligation_type="tax",
            total_amount=Decimal("1350000"),
            installment_amount=Decimal("1350000"),
            total_installments=1,
            due_date=today + timedelta(days=22),
            interest_rate_pct=Decimal("0.00"),
            notes="Obligación tributaria mensual",
        )

    # Cuenta mínima aislada para 'personal'
    personal = user_objs["personal"]
    if not acc_svc.list_accounts(personal.id):
        acc_svc.create_account(
            user=personal,
            name="Cuenta Ahorros Personal",
            account_type="bank",
            institution="Davivienda",
            currency="COP",
            initial_balance=Decimal("3500000"),
        )

    return created
