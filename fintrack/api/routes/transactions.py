"""Endpoints de transacciones, categorías, transferencias, comprobantes e historial."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from fintrack.api.dependencies import get_client_ip, require_permission
from fintrack.api.schemas import (
    CategoryCreateRequest,
    TransactionCreateRequest,
    TransactionUpdateRequest,
    TransactionVoidRequest,
)
from fintrack.authentication.audit import record_audit
from fintrack.database import get_db
from fintrack.decimal_utils import decimal_str, format_currency
from fintrack.models import Category, Transaction, User
from fintrack.transactions.service import ReceiptValidationError, TransactionsService

router = APIRouter(tags=["Transacciones y Categorías"])


def _serialize_tx(tx: Transaction) -> dict:
    return {
        "id": tx.id,
        "tx_type": tx.tx_type,
        "account_id": tx.account_id,
        "account_name": tx.account.name if tx.account else None,
        "destination_account_id": tx.destination_account_id,
        "destination_account_name": tx.destination_account.name if tx.destination_account else None,
        "category_id": tx.category_id,
        "category_name": tx.category.name if tx.category else ("Transferencia Interna" if tx.tx_type == "transfer" else "Sin categoría"),
        "amount": decimal_str(tx.amount),
        "amount_formatted": format_currency(tx.amount, tx.currency),
        "currency": tx.currency,
        "tx_date": tx.tx_date.isoformat(),
        "description": tx.description,
        "tags": tx.tags or [],
        "receipt_filename": tx.receipt_filename,
        "notes": tx.notes,
        "is_voided": tx.is_voided,
        "history_count": len(tx.history),
        "created_at": tx.created_at.isoformat(),
    }


@router.get("/categories")
def list_categories(
    kind: str | None = None,
    user: User = Depends(require_permission("transactions:read")),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = db.query(Category).filter(Category.user_id == user.id)
    if kind:
        q = q.filter(Category.kind == kind)
    rows = q.order_by(Category.kind.asc(), Category.name.asc()).all()
    return [{"id": c.id, "name": c.name, "kind": c.kind, "color": c.color} for c in rows]


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreateRequest,
    user: User = Depends(require_permission("transactions:write")),
    db: Session = Depends(get_db),
) -> dict:
    kind = payload.kind.strip().lower()
    if kind not in ("income", "expense"):
        raise HTTPException(status_code=400, detail="Tipo de categoría inválido ('income' o 'expense').")
    exists = (
        db.query(Category)
        .filter(Category.user_id == user.id, Category.name == payload.name.strip(), Category.kind == kind)
        .first()
    )
    if exists:
        raise HTTPException(status_code=409, detail="Ya existe una categoría con ese nombre y tipo.")
    cat = Category(user_id=user.id, name=payload.name.strip(), kind=kind, color=payload.color.strip())
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "kind": cat.kind, "color": cat.color}


@router.get("/transactions")
def list_transactions(
    tx_type: str | None = None,
    account_id: int | None = None,
    category_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    tag: str | None = None,
    search: str | None = None,
    include_voided: bool = False,
    limit: int = 150,
    user: User = Depends(require_permission("transactions:read")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = TransactionsService(db).list_transactions(
        user.id,
        tx_type=tx_type,
        account_id=account_id,
        category_id=category_id,
        start_date=start_date,
        end_date=end_date,
        tag=tag,
        search=search,
        include_voided=include_voided,
        limit=limit,
    )
    return [_serialize_tx(t) for t in rows]


@router.post("/transactions", status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreateRequest,
    request: Request,
    user: User = Depends(require_permission("transactions:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        tx = TransactionsService(db).create_transaction(
            user=user,
            tx_type=payload.tx_type,
            account_id=payload.account_id,
            destination_account_id=payload.destination_account_id,
            category_id=payload.category_id,
            amount=payload.amount,
            tx_date=payload.tx_date,
            description=payload.description,
            tags=payload.tags,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action=f"transaction.{tx.tx_type}",
        resource_type="transaction",
        resource_id=str(tx.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"amount": decimal_str(tx.amount), "account_id": tx.account_id},
    )
    return _serialize_tx(tx)


@router.patch("/transactions/{transaction_id}")
def update_transaction(
    transaction_id: int,
    payload: TransactionUpdateRequest,
    request: Request,
    user: User = Depends(require_permission("transactions:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        tx = TransactionsService(db).update_transaction(
            user=user,
            transaction_id=transaction_id,
            amount=payload.amount,
            tx_date=payload.tx_date,
            description=payload.description,
            category_id=payload.category_id,
            tags=payload.tags,
            notes=payload.notes,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="transaction.update",
        resource_type="transaction",
        resource_id=str(tx.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"reason": payload.reason},
    )
    return _serialize_tx(tx)


@router.post("/transactions/{transaction_id}/void")
def void_transaction(
    transaction_id: int,
    payload: TransactionVoidRequest,
    request: Request,
    user: User = Depends(require_permission("transactions:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        tx = TransactionsService(db).void_transaction(user=user, transaction_id=transaction_id, reason=payload.reason)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="transaction.void",
        resource_type="transaction",
        resource_id=str(tx.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"reason": payload.reason},
    )
    return _serialize_tx(tx)


@router.get("/transactions/{transaction_id}/history")
def get_transaction_history(
    transaction_id: int,
    user: User = Depends(require_permission("transactions:read")),
    db: Session = Depends(get_db),
) -> list[dict]:
    tx = db.query(Transaction).filter(Transaction.id == transaction_id, Transaction.user_id == user.id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transacción no encontrada.")
    return [
        {
            "id": h.id,
            "action": h.action,
            "previous_values": h.previous_values,
            "new_values": h.new_values,
            "reason": h.reason,
            "created_at": h.created_at.isoformat(),
        }
        for h in tx.history
    ]


@router.post("/transactions/{transaction_id}/receipt")
async def upload_receipt(
    transaction_id: int,
    file: UploadFile = File(...),
    user: User = Depends(require_permission("transactions:write")),
    db: Session = Depends(get_db),
) -> dict:
    content = await file.read()
    try:
        tx = TransactionsService(db).attach_receipt(
            user=user,
            transaction_id=transaction_id,
            filename=file.filename or "",
            content=content,
        )
    except (ValueError, ReceiptValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"transaction_id": tx.id, "receipt_filename": tx.receipt_filename}
