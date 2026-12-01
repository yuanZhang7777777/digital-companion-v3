"""p0 compliance fields and tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-05 18:08:36.913733
"""
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op


revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 存量行的非空新列靠 server_default 回填
    op.create_table('cloud_consent',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('provider_kind', sa.String(), nullable=False),
    sa.Column('host', sa.String(), nullable=False),
    sa.Column('data_categories', sa.JSON(), nullable=False),
    sa.Column('granted_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('cloud_consent', schema=None) as batch_op:
        batch_op.create_index('ix_cloud_consent_kind_host', ['provider_kind', 'host'], unique=False)

    op.create_table('consent_archive',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('persona_id', sa.String(), nullable=False),
    sa.Column('persona_name', sa.String(), nullable=False),
    sa.Column('consent_snapshot', sa.JSON(), nullable=False),
    sa.Column('reason', sa.String(), nullable=False),
    sa.Column('archived_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('consent_archive', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_consent_archive_persona_id'), ['persona_id'], unique=False)

    op.create_table('declaration_record',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('age_group', sa.String(), nullable=False),
    sa.Column('agreed', sa.Boolean(), nullable=False),
    sa.Column('is_downgrade_confirmation', sa.Boolean(), nullable=False),
    sa.Column('emergency_contact', sa.String(), nullable=True),
    sa.Column('note', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('declaration_record', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_declaration_record_created_at'), ['created_at'], unique=False)

    with op.batch_alter_table('consent_record', schema=None) as batch_op:
        batch_op.add_column(sa.Column('statement_version', sa.String(), nullable=False, server_default='v1'))
        batch_op.add_column(sa.Column('not_public_figure_confirmed', sa.Boolean(), nullable=False, server_default=sa.false()))

    with op.batch_alter_table('life_event', schema=None) as batch_op:
        batch_op.add_column(sa.Column('rejected', sa.Boolean(), nullable=False, server_default=sa.false()))

    with op.batch_alter_table('memory_fact', schema=None) as batch_op:
        batch_op.add_column(sa.Column('rejected', sa.Boolean(), nullable=False, server_default=sa.false()))

    with op.batch_alter_table('style_exemplar', schema=None) as batch_op:
        batch_op.add_column(sa.Column('confirmed', sa.Boolean(), nullable=False, server_default=sa.true()))



def downgrade() -> None:
    # 存量行的非空新列靠 server_default 回填
    with op.batch_alter_table('style_exemplar', schema=None) as batch_op:
        batch_op.drop_column('confirmed')

    with op.batch_alter_table('memory_fact', schema=None) as batch_op:
        batch_op.drop_column('rejected')

    with op.batch_alter_table('life_event', schema=None) as batch_op:
        batch_op.drop_column('rejected')

    with op.batch_alter_table('consent_record', schema=None) as batch_op:
        batch_op.drop_column('not_public_figure_confirmed')
        batch_op.drop_column('statement_version')

    with op.batch_alter_table('declaration_record', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_declaration_record_created_at'))

    op.drop_table('declaration_record')
    with op.batch_alter_table('consent_archive', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_consent_archive_persona_id'))

    op.drop_table('consent_archive')
    with op.batch_alter_table('cloud_consent', schema=None) as batch_op:
        batch_op.drop_index('ix_cloud_consent_kind_host')

    op.drop_table('cloud_consent')
