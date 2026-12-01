"""Esquemas Pydantic v2 con validación estricta de montos Decimal y fechas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


# --- Auth & Profile ---
class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=128)
    password: str = Field(..., min_length=8, max_length=128)
    profile_type: str = Field(default="personal")  # personal | entrepreneur | sme
    business_name: str | None = None
    currency: str = Field(default="COP")
    locale: str = Field(default="es-CO")


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=4, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = None
    profile_type: str | None = None
    business_name: str | None = None
    currency: str | None = None
    locale: str | None = None


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    role: str
    profile_type: str
    business_name: str | None = None
    currency: str
    locale: str
    permissions: list[str] = Field(default_factory=list)
    created_at: datetime


# --- Accounts ---
class AccountCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    account_type: str = Field(..., description="bank | cash | digital_wallet")
    institution: str | None = None
    currency: str | None = None
    initial_balance: Decimal = Field(default=Decimal("0"))


class AccountUpdateRequest(BaseModel):
    name: str | None = None
    institution: str | None = None
    is_active: bool | None = None


class AccountAdjustmentRequest(BaseModel):
    delta_amount: Decimal = Field(..., description="Ajuste positivo o negativo en precisión Decimal")
    reason: str = Field(..., min_length=3, max_length=255)
    tx_date: date | None = None


# --- Categories & Transactions ---
class CategoryCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    kind: str = Field(..., description="income | expense")
    color: str = Field(default="#0ea5e9")


class TransactionCreateRequest(BaseModel):
    tx_type: str = Field(..., description="income | expense | transfer")
    account_id: int
    destination_account_id: int | None = None
    category_id: int | None = None
    amount: Decimal = Field(..., gt=Decimal("0"))
    tx_date: date
    description: str = Field(..., min_length=2, max_length=255)
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None


class TransactionUpdateRequest(BaseModel):
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    tx_date: date | None = None
    description: str | None = None
    category_id: int | None = None
    tags: list[str] | None = None
    notes: str | None = None
    reason: str = Field(default="Actualización de registro", min_length=2, max_length=255)


class TransactionVoidRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=255)


# --- Budgets ---
class BudgetUpsertRequest(BaseModel):
    year: int = Field(..., ge=2000, le=2100)
    month: int = Field(..., ge=1, le=12)
    category_id: int | None = None
    limit_amount: Decimal = Field(..., gt=Decimal("0"))
    alert_threshold_pct: Decimal = Field(default=Decimal("80.00"), ge=Decimal("1"), le=Decimal("100"))
    notes: str | None = None


# --- Obligations ---
class ObligationCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=120)
    creditor: str = Field(..., min_length=2, max_length=120)
    obligation_type: str = Field(default="loan")
    total_amount: Decimal = Field(..., gt=Decimal("0"))
    installment_amount: Decimal = Field(..., gt=Decimal("0"))
    total_installments: int = Field(default=1, ge=1, le=360)
    interest_rate_pct: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("200"))
    due_date: date
    currency: str | None = None
    notes: str | None = None


class ObligationPaymentRequest(BaseModel):
    amount: Decimal = Field(..., gt=Decimal("0"))
    payment_date: date | None = None
    account_id: int | None = None
    notes: str | None = None


# --- Assistant ---
class AssistantAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)
