"""Extend Report model with metadata and type

Revision ID: b8e56c65b424
Revises: c1d9bf9b6473
Create Date: 2026-12-06 23:21:17.086677

"""
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = 'b8e56c65b424'
down_revision = 'c1d9bf9b6473'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table('reports'):
        return

    existing_columns = {col['name']: col for col in inspector.get_columns('reports')}
    existing_indexes = {idx['name'] for idx in inspector.get_indexes('reports') if idx.get('name')}
    existing_fks = {
        fk['name'] for fk in inspector.get_foreign_keys('reports') if fk.get('name')
    }

    with op.batch_alter_table('reports', schema=None) as batch_op:
        if 'dataset_version_id' not in existing_columns:
            batch_op.add_column(sa.Column('dataset_version_id', sa.String(length=36), nullable=True))
        if 'created_by' not in existing_columns:
            batch_op.add_column(sa.Column('created_by', sa.String(length=36), nullable=True))
        if 'report_type' not in existing_columns:
            batch_op.add_column(
                sa.Column(
                    'report_type',
                    sa.String(length=64),
                    nullable=False,
                    server_default='executive_summary',
                )
            )
        if 'title' not in existing_columns:
            batch_op.add_column(
                sa.Column(
                    'title',
                    sa.String(length=200),
                    nullable=False,
                    server_default='Business Process Intelligence Report',
                )
            )
        if 'metadata_json' not in existing_columns:
            batch_op.add_column(sa.Column('metadata_json', sa.JSON(), nullable=True))

    op.execute(sa.text("UPDATE reports SET metadata_json = '{}' WHERE metadata_json IS NULL"))

    inspector = sa.inspect(bind)
    refreshed_columns = {col['name']: col for col in inspector.get_columns('reports')}
    metadata_col = refreshed_columns.get('metadata_json')

    with op.batch_alter_table('reports', schema=None) as batch_op:
        if metadata_col is None or metadata_col.get('nullable', True):
            batch_op.alter_column(
                'metadata_json',
                existing_type=sa.JSON(),
                nullable=False,
            )

        idx_name = batch_op.f('ix_reports_dataset_version_id')
        if idx_name not in existing_indexes and 'ix_reports_dataset_version_id' not in existing_indexes:
            batch_op.create_index(idx_name, ['dataset_version_id'], unique=False)
        if 'fk_reports_created_by' not in existing_fks:
            batch_op.create_foreign_key(
                'fk_reports_created_by',
                'users',
                ['created_by'],
                ['id'],
                ondelete='SET NULL',
            )
        if 'fk_reports_dataset_version' not in existing_fks:
            batch_op.create_foreign_key(
                'fk_reports_dataset_version',
                'dataset_versions',
                ['dataset_version_id'],
                ['id'],
                ondelete='SET NULL',
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table('reports'):
        return

    existing_columns = {col['name'] for col in inspector.get_columns('reports')}
    existing_indexes = {idx['name'] for idx in inspector.get_indexes('reports') if idx.get('name')}
    existing_fks = {
        fk['name'] for fk in inspector.get_foreign_keys('reports') if fk.get('name')
    }

    with op.batch_alter_table('reports', schema=None) as batch_op:
        if 'fk_reports_dataset_version' in existing_fks:
            batch_op.drop_constraint('fk_reports_dataset_version', type_='foreignkey')
        if 'fk_reports_created_by' in existing_fks:
            batch_op.drop_constraint('fk_reports_created_by', type_='foreignkey')
        idx_name = batch_op.f('ix_reports_dataset_version_id')
        if idx_name in existing_indexes or 'ix_reports_dataset_version_id' in existing_indexes:
            batch_op.drop_index(idx_name)
        if 'metadata_json' in existing_columns:
            batch_op.drop_column('metadata_json')
        if 'title' in existing_columns:
            batch_op.drop_column('title')
        if 'report_type' in existing_columns:
            batch_op.drop_column('report_type')
        if 'created_by' in existing_columns:
            batch_op.drop_column('created_by')
        if 'dataset_version_id' in existing_columns:
            batch_op.drop_column('dataset_version_id')
