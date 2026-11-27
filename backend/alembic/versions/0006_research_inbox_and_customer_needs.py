"""research inbox and customer needs (additive only)

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('research_inbox',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('filename', sa.String(length=255), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('asset_id', sa.String(length=32), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('source', sa.String(length=160), nullable=False),
    sa.Column('reference', sa.Text(), nullable=False),
    sa.Column('collected_on', sa.Date(), nullable=True),
    sa.Column('period', sa.String(length=40), nullable=False),
    sa.Column('country', sa.String(length=8), nullable=False),
    sa.Column('scope', sa.String(length=20), nullable=False),
    sa.Column('nature', sa.String(length=12), nullable=False),
    sa.Column('limitations', sa.Text(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('rows', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('needs', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('notes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('import_id', sa.String(length=32), nullable=True),
    sa.Column('verified_by', sa.String(length=255), nullable=False),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_research_inbox_environment')),
    sa.ForeignKeyConstraint(['asset_id'], ['assets.id'], name=op.f('fk_research_inbox_asset_id_assets'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_research_inbox')),
    sa.UniqueConstraint('environment', 'sha256', name='uq_inbox_sha')
    )
    op.create_index(op.f('ix_research_inbox_created_at'), 'research_inbox', ['created_at'], unique=False)
    op.create_index(op.f('ix_research_inbox_environment'), 'research_inbox', ['environment'], unique=False)
    op.create_index(op.f('ix_research_inbox_status'), 'research_inbox', ['status'], unique=False)
    op.create_table('customer_needs',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('inbox_id', sa.String(length=32), nullable=True),
    sa.Column('topic', sa.String(length=160), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('need', sa.Text(), nullable=False),
    sa.Column('quote', sa.Text(), nullable=False),
    sa.Column('source', sa.String(length=160), nullable=False),
    sa.Column('collected_on', sa.Date(), nullable=True),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_customer_needs_environment')),
    sa.ForeignKeyConstraint(['inbox_id'], ['research_inbox.id'], name=op.f('fk_customer_needs_inbox_id_research_inbox'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_customer_needs'))
    )
    op.create_index(op.f('ix_customer_needs_created_at'), 'customer_needs', ['created_at'], unique=False)
    op.create_index(op.f('ix_customer_needs_environment'), 'customer_needs', ['environment'], unique=False)
    op.create_index(op.f('ix_customer_needs_inbox_id'), 'customer_needs', ['inbox_id'], unique=False)
    op.create_index(op.f('ix_customer_needs_topic'), 'customer_needs', ['topic'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_customer_needs_topic'), table_name='customer_needs')
    op.drop_index(op.f('ix_customer_needs_inbox_id'), table_name='customer_needs')
    op.drop_index(op.f('ix_customer_needs_environment'), table_name='customer_needs')
    op.drop_index(op.f('ix_customer_needs_created_at'), table_name='customer_needs')
    op.drop_table('customer_needs')
    op.drop_index(op.f('ix_research_inbox_status'), table_name='research_inbox')
    op.drop_index(op.f('ix_research_inbox_environment'), table_name='research_inbox')
    op.drop_index(op.f('ix_research_inbox_created_at'), table_name='research_inbox')
    op.drop_table('research_inbox')
