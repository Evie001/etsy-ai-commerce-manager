"""no assumed starting budget: money limits are optional and empty until the owner sets them

Revision ID: 0008
Revises: 0007

Data only; the schema is unchanged. The saved money policy (settings row "capital") loses the planned starting capital,
and every reserve or budget that still holds the old built-in default (reserve 80, listing 5, experiments 5, fees and
contingency 10, advertising 0, software 0) becomes "no limit set". A value the owner changed is kept as it is.
Ledger entries, including recorded deposits, are never touched.
"""
import json
from decimal import Decimal, InvalidOperation

import sqlalchemy as sa

from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

OLD_DEFAULTS = {"reserve_minimum": "80", "listing_budget": "5", "experiment_budget": "5", "contingency_budget": "10",
                "advertising_budget": "0", "software_budget": "0"}


def _same(value, default: str) -> bool:
    try:
        return value is not None and Decimal(str(value)) == Decimal(default)
    except InvalidOperation:
        return False


def _rewrite(fn) -> None:
    bind = op.get_bind()
    row = bind.execute(sa.text("select id, value from settings where key = 'capital'")).first()
    if row is None:
        return
    value = row.value if isinstance(row.value, dict) else json.loads(row.value)
    new = fn(dict(value))
    bind.execute(sa.text("update settings set value = cast(:v as jsonb) where id = :id"), {"v": json.dumps(new), "id": row.id})


def upgrade() -> None:
    def clear(v: dict) -> dict:
        v.pop("starting_capital", None)
        for key, default in OLD_DEFAULTS.items():
            if _same(v.get(key), default):
                v[key] = None
        return v
    _rewrite(clear)


def downgrade() -> None:
    # The previous version needs every field filled; empty limits get the old defaults back.
    def fill(v: dict) -> dict:
        for key, default in OLD_DEFAULTS.items():
            if v.get(key) is None:
                v[key] = default
        v.setdefault("starting_capital", "100")
        return v
    _rewrite(fill)
