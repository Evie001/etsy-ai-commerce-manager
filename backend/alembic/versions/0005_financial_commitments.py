"""financial commitments: reservations held against the capital policy (additive only)

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('commitments',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('key', sa.String(length=160), nullable=False),
    sa.Column('budget', sa.String(length=20), nullable=False),
    sa.Column('operation', sa.String(length=40), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('state', sa.String(length=12), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('entity_type', sa.String(length=24), nullable=False),
    sa.Column('entity_id', sa.String(length=32), nullable=False),
    sa.Column('actor', sa.String(length=255), nullable=False),
    sa.Column('history', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_commitments_environment')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_commitments')),
    sa.UniqueConstraint('environment', 'key', name='uq_commitment_key')
    )
    op.create_index(op.f('ix_commitments_created_at'), 'commitments', ['created_at'], unique=False)
    op.create_index(op.f('ix_commitments_environment'), 'commitments', ['environment'], unique=False)
    op.create_index(op.f('ix_commitments_state'), 'commitments', ['state'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_commitments_state'), table_name='commitments')
    op.drop_index(op.f('ix_commitments_environment'), table_name='commitments')
    op.drop_index(op.f('ix_commitments_created_at'), table_name='commitments')
    op.drop_table('commitments')
