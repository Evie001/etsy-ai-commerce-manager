"""simplified workflow: durable workflows and image prompt sets

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

J = postgresql.JSONB(astext_type=sa.Text())


def _common() -> list:
    return [sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    op.create_table('workflows',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('kind', sa.String(length=24), nullable=False),
    sa.Column('entity_type', sa.String(length=40), nullable=False),
    sa.Column('entity_id', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('steps', J, nullable=False),
    sa.Column('params', J, nullable=False),
    sa.Column('result', J, nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('job_id', sa.String(length=32), nullable=True),
    sa.Column('started_by', sa.String(length=255), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    *_common(),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_workflows_environment')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workflows')))
    for c in ('environment', 'kind', 'entity_id', 'status', 'created_at'):
        op.create_index(op.f(f'ix_workflows_{c}'), 'workflows', [c], unique=False)
    op.create_table('prompt_sets',
    sa.Column('product_id', sa.String(length=32), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('direction', sa.Text(), nullable=False),
    sa.Column('brief', J, nullable=False),
    sa.Column('master', sa.Text(), nullable=False),
    sa.Column('prompts', J, nullable=False),
    sa.Column('checklist', J, nullable=False),
    sa.Column('origin', sa.String(length=12), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('author', sa.String(length=255), nullable=False),
    *_common(),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], name=op.f('fk_prompt_sets_product_id_products'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_prompt_sets')),
    sa.UniqueConstraint('product_id', 'version', name=op.f('uq_prompt_sets_product_id')))
    op.create_index(op.f('ix_prompt_sets_product_id'), 'prompt_sets', ['product_id'], unique=False)
    op.create_index(op.f('ix_prompt_sets_created_at'), 'prompt_sets', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_table('prompt_sets')
    op.drop_table('workflows')
