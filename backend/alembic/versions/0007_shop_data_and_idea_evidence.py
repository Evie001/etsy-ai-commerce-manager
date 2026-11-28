"""shop data workflow: traffic periods, statement imports with preview, idea evidence; views kept apart from visits

Revision ID: 0007
Revises: 0006

Existing records are kept. listing_stats rows written by the Etsy listing sync recorded the API's `views` counter as
visits; they are moved to the new `views` column and their visits become unknown (NULL), because Etsy's API offers no
visits figure. Rows typed in by hand keep their visits.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def _row_columns():
    return [sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    op.add_column('listing_stats', sa.Column('views', sa.Integer(), nullable=True))
    op.alter_column('listing_stats', 'visits', existing_type=sa.Integer(), nullable=True)
    op.execute("update listing_stats set views = visits, visits = null where source like 'Etsy API%'")

    op.create_table('traffic_periods',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('product_id', sa.String(length=32), nullable=True),
    sa.Column('scope', sa.String(length=10), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('starts_on', sa.Date(), nullable=False),
    sa.Column('ends_on', sa.Date(), nullable=False),
    sa.Column('impressions', sa.Integer(), nullable=True),
    sa.Column('views', sa.Integer(), nullable=True),
    sa.Column('visits', sa.Integer(), nullable=True),
    sa.Column('favorites', sa.Integer(), nullable=True),
    sa.Column('orders', sa.Integer(), nullable=True),
    sa.Column('units', sa.Integer(), nullable=True),
    sa.Column('revenue', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('source_detail', sa.Text(), nullable=False),
    sa.Column('nature', sa.String(length=12), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('entered_by', sa.String(length=255), nullable=False),
    *_row_columns(),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_traffic_periods_environment')),
    sa.CheckConstraint('ends_on >= starts_on', name=op.f('ck_traffic_periods_period_order')),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], name=op.f('fk_traffic_periods_product_id_products'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_traffic_periods')),
    sa.UniqueConstraint('environment', 'fingerprint', name='uq_traffic_fingerprint')
    )
    op.create_index(op.f('ix_traffic_periods_created_at'), 'traffic_periods', ['created_at'], unique=False)
    op.create_index(op.f('ix_traffic_periods_environment'), 'traffic_periods', ['environment'], unique=False)
    op.create_index(op.f('ix_traffic_periods_product_id'), 'traffic_periods', ['product_id'], unique=False)

    op.create_table('statement_imports',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('filename', sa.String(length=255), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('period_start', sa.Date(), nullable=True),
    sa.Column('period_end', sa.Date(), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('rows', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('resolutions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('report', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('actor', sa.String(length=255), nullable=False),
    sa.Column('committed_at', sa.DateTime(timezone=True), nullable=True),
    *_row_columns(),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_statement_imports_environment')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_statement_imports'))
    )
    op.create_index(op.f('ix_statement_imports_created_at'), 'statement_imports', ['created_at'], unique=False)
    op.create_index(op.f('ix_statement_imports_environment'), 'statement_imports', ['environment'], unique=False)
    op.create_index(op.f('ix_statement_imports_sha256'), 'statement_imports', ['sha256'], unique=False)
    op.create_index(op.f('ix_statement_imports_status'), 'statement_imports', ['status'], unique=False)

    op.create_table('idea_evidence',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('opportunity_id', sa.String(length=32), nullable=False),
    sa.Column('observation_id', sa.String(length=32), nullable=True),
    sa.Column('need_id', sa.String(length=32), nullable=True),
    sa.Column('stance', sa.String(length=12), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('actor', sa.String(length=255), nullable=False),
    *_row_columns(),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_idea_evidence_environment')),
    sa.ForeignKeyConstraint(['need_id'], ['customer_needs.id'], name=op.f('fk_idea_evidence_need_id_customer_needs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['observation_id'], ['observations.id'], name=op.f('fk_idea_evidence_observation_id_observations'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['opportunity_id'], ['opportunities.id'], name=op.f('fk_idea_evidence_opportunity_id_opportunities'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_idea_evidence'))
    )
    op.create_index(op.f('ix_idea_evidence_created_at'), 'idea_evidence', ['created_at'], unique=False)
    op.create_index(op.f('ix_idea_evidence_environment'), 'idea_evidence', ['environment'], unique=False)
    op.create_index(op.f('ix_idea_evidence_need_id'), 'idea_evidence', ['need_id'], unique=False)
    op.create_index(op.f('ix_idea_evidence_observation_id'), 'idea_evidence', ['observation_id'], unique=False)
    op.create_index(op.f('ix_idea_evidence_opportunity_id'), 'idea_evidence', ['opportunity_id'], unique=False)


def downgrade() -> None:
    op.drop_table('idea_evidence')
    op.drop_table('statement_imports')
    op.drop_table('traffic_periods')
    op.execute("update listing_stats set visits = coalesce(visits, views, 0)")
    op.alter_column('listing_stats', 'visits', existing_type=sa.Integer(), nullable=False)
    op.drop_column('listing_stats', 'views')
