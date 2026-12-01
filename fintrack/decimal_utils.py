"""Utilidades de aritmética financiera exacta con Decimal y formato regional por moneda.

Regla contable estricta:
- Todos los cálculos internos se conservan con precisión exacta de 4 decimales (NUMERIC(18, 4))
  sin redondear prematuramente para evitar diferencias contables acumuladas.
- El redondeo de presentación (ROUND_HALF_EVEN) ocurre únicamente al formatear valores para el usuario.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from typing import Any

INTERNAL_QUANT = Decimal("0.0001")
ZERO = Decimal("0.0000")

SUPPORTED_CURRENCIES: dict[str, dict[str, Any]] = {
    "COP": {"name": "Peso Colombiano", "symbol": "$", "decimals": 0, "thousands": ".", "decimal_sep": ",", "locale": "es-CO"},
    "USD": {"name": "Dólar Estadounidense", "symbol": "US$", "decimals": 2, "thousands": ",", "decimal_sep": ".", "locale": "en-US"},
    "EUR": {"name": "Euro", "symbol": "€", "decimals": 2, "thousands": ".", "decimal_sep": ",", "locale": "es-ES"},
    "MXN": {"name": "Peso Mexicano", "symbol": "MX$", "decimals": 2, "thousands": ",", "decimal_sep": ".", "locale": "es-MX"},
    "PEN": {"name": "Sol Peruano", "symbol": "S/", "decimals": 2, "thousands": ",", "decimal_sep": ".", "locale": "es-PE"},
    "BRL": {"name": "Real Brasileño", "symbol": "R$", "decimals": 2, "thousands": ".", "decimal_sep": ",", "locale": "pt-BR"},
    "GBP": {"name": "Libra Esterlina", "symbol": "£", "decimals": 2, "thousands": ",", "decimal_sep": ".", "locale": "en-GB"},
}


def to_decimal(value: Any) -> Decimal:
    """Convierte de forma segura cualquier entrada numérica o cadena a Decimal exacto (4 decimales)."""
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value.quantize(INTERNAL_QUANT, rounding=ROUND_HALF_EVEN)
    if isinstance(value, int):
        return Decimal(value).quantize(INTERNAL_QUANT)
    if isinstance(value, float):
        # Usa str(value) para evitar artefactos binarios de float
        return Decimal(str(value)).quantize(INTERNAL_QUANT, rounding=ROUND_HALF_EVEN)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return ZERO
        try:
            return Decimal(cleaned).quantize(INTERNAL_QUANT, rounding=ROUND_HALF_EVEN)
        except InvalidOperation as exc:
            raise ValueError(f"Monto decimal inválido: '{value}'") from exc
    raise ValueError(f"Tipo no soportado para monto financiero: {type(value).__name__}")


def decimal_str(value: Decimal | Any) -> str:
    """Serializa un Decimal exacto a cadena sin notación científica ni pérdida de precisión."""
    d = to_decimal(value)
    return format(d, "f")


def format_currency(value: Decimal | Any, currency: str = "COP", *, show_decimals: bool | None = None) -> str:
    """Formatea un valor Decimal según la moneda y convenciones regionales."""
    d = to_decimal(value)
    cfg = SUPPORTED_CURRENCIES.get(currency.upper(), SUPPORTED_CURRENCIES["USD"])
    decimals = cfg["decimals"] if show_decimals is None else (2 if show_decimals else 0)
    quant = Decimal("1") if decimals == 0 else Decimal("1." + "0" * decimals)
    rounded = d.quantize(quant, rounding=ROUND_HALF_EVEN)

    sign = "-" if rounded < 0 else ""
    abs_val = abs(rounded)
    formatted_raw = f"{abs_val:,.{decimals}f}"
    # Reemplazar separadores estándar (',' miles, '.' decimales) por los regionales
    localized = (
        formatted_raw.replace(",", "_TH_")
        .replace(".", cfg["decimal_sep"])
        .replace("_TH_", cfg["thousands"])
    )
    symbol = cfg["symbol"]
    if currency.upper() == "EUR":
        return f"{sign}{localized} {symbol}"
    return f"{sign}{symbol} {localized}"


def validate_currency(currency: str) -> str:
    code = currency.strip().upper()
    if code not in SUPPORTED_CURRENCIES:
        raise ValueError(
            f"Moneda '{currency}' no soportada. Disponibles: {', '.join(sorted(SUPPORTED_CURRENCIES))}."
        )
    return code
