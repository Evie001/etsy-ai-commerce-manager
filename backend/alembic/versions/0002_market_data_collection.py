"""market data collection

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('collection_runs',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('period', sa.String(length=12), nullable=False),
    sa.Column('starts_on', sa.Date(), nullable=False),
    sa.Column('ends_on', sa.Date(), nullable=False),
    sa.Column('trigger', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('stages', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('sources', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('ai_cost_usd', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('job_id', sa.String(length=32), nullable=True),
    sa.Column('started_by', sa.String(length=255), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_collection_runs_environment')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_collection_runs'))
    )
    op.create_index(op.f('ix_collection_runs_created_at'), 'collection_runs', ['created_at'], unique=False)
    op.create_index(op.f('ix_collection_runs_environment'), 'collection_runs', ['environment'], unique=False)
    op.create_table('data_sources',
    sa.Column('key', sa.String(length=40), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('daily_limit', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('monthly_limit', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('last_success_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_attempt_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('quota', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_data_sources')),
    sa.UniqueConstraint('key', name=op.f('uq_data_sources_key'))
    )
    op.create_index(op.f('ix_data_sources_created_at'), 'data_sources', ['created_at'], unique=False)
    op.create_table('keyword_candidates',
    sa.Column('environment', sa.String(length=12), nullable=False),
    sa.Column('run_id', sa.String(length=32), nullable=True),
    sa.Column('phrase', sa.String(length=160), nullable=False),
    sa.Column('topic', sa.String(length=120), nullable=False),
    sa.Column('origin', sa.String(length=40), nullable=False),
    sa.Column('origin_detail', sa.Text(), nullable=False),
    sa.Column('theme', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("environment in ('live','simulation')", name=op.f('ck_keyword_candidates_environment')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_keyword_candidates')),
    sa.UniqueConstraint('environment', 'phrase', name='uq_candidate_phrase')
    )
    op.create_index(op.f('ix_keyword_candidates_created_at'), 'keyword_candidates', ['created_at'], unique=False)
    op.create_index(op.f('ix_keyword_candidates_run_id'), 'keyword_candidates', ['run_id'], unique=False)
    op.create_table('source_calls',
    sa.Column('source', sa.String(length=40), nullable=False),
    sa.Column('run_id', sa.String(length=32), nullable=True),
    sa.Column('what', sa.String(length=80), nullable=False),
    sa.Column('cost', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('unit', sa.String(length=12), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_source_calls'))
    )
    op.create_index(op.f('ix_source_calls_created_at'), 'source_calls', ['created_at'], unique=False)
    op.create_index(op.f('ix_source_calls_run_id'), 'source_calls', ['run_id'], unique=False)
    op.create_index(op.f('ix_source_calls_source'), 'source_calls', ['source'], unique=False)
    op.add_column('observations', sa.Column('scope', sa.String(length=20), server_default='', nullable=False))
    op.add_column('observations', sa.Column('observed_on', sa.Date(), nullable=True))
    op.add_column('observations', sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('observations', sa.Column('run_id', sa.String(length=32), nullable=True))
    op.add_column('observations', sa.Column('fingerprint', sa.String(length=64), nullable=True))
    op.create_index(op.f('ix_observations_expires_at'), 'observations', ['expires_at'], unique=False)
    op.create_index(op.f('ix_observations_run_id'), 'observations', ['run_id'], unique=False)
    op.create_unique_constraint('uq_observation_fingerprint', 'observations', ['environment', 'fingerprint'])
    op.add_column('opportunities', sa.Column('run_id', sa.String(length=32), nullable=True))
    op.add_column('opportunities', sa.Column('data_expired', sa.Boolean(), server_default='false', nullable=False))
    op.create_index(op.f('ix_opportunities_run_id'), 'opportunities', ['run_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_opportunities_run_id'), table_name='opportunities')
    op.drop_column('opportunities', 'data_expired')
    op.drop_column('opportunities', 'run_id')
    op.drop_constraint('uq_observation_fingerprint', 'observations', type_='unique')
    op.drop_index(op.f('ix_observations_run_id'), table_name='observations')
    op.drop_index(op.f('ix_observations_expires_at'), table_name='observations')
    op.drop_column('observations', 'fingerprint')
    op.drop_column('observations', 'run_id')
    op.drop_column('observations', 'expires_at')
    op.drop_column('observations', 'observed_on')
    op.drop_column('observations', 'scope')
    op.drop_index(op.f('ix_source_calls_source'), table_name='source_calls')
    op.drop_index(op.f('ix_source_calls_run_id'), table_name='source_calls')
    op.drop_index(op.f('ix_source_calls_created_at'), table_name='source_calls')
    op.drop_table('source_calls')
    op.drop_index(op.f('ix_keyword_candidates_run_id'), table_name='keyword_candidates')
    op.drop_index(op.f('ix_keyword_candidates_created_at'), table_name='keyword_candidates')
    op.drop_table('keyword_candidates')
    op.drop_index(op.f('ix_data_sources_created_at'), table_name='data_sources')
    op.drop_table('data_sources')
    op.drop_index(op.f('ix_collection_runs_environment'), table_name='collection_runs')
    op.drop_index(op.f('ix_collection_runs_created_at'), table_name='collection_runs')
    op.drop_table('collection_runs')
