"""Extend inquiries and distinguish password setup from recovery."""

from alembic import op
import sqlalchemy as sa

revision = '0009_inquiry_accounts'
down_revision = '0008_complaints'
branch_labels = None
depends_on = None

LEGACY_REFERENCES = "(kind = 'ROOM' AND property_id IS NOT NULL AND room_id IS NOT NULL) OR (kind IN ('tenant','owner','staff') AND property_id IS NULL AND room_id IS NULL AND bed_id IS NULL)"


def upgrade():
    op.add_column('users', sa.Column('password_setup_pending', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column('password_reset_tokens', sa.Column('purpose', sa.String(16), server_default='PASSWORD_RESET', nullable=False))
    op.create_check_constraint(op.f('ck_password_reset_tokens_purpose'), 'password_reset_tokens',
        "purpose IN ('PASSWORD_RESET','ACCOUNT_SETUP')")
    op.create_table('auth_email_attempts',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('recipient_digest', sa.String(64), nullable=False),
        sa.Column('category', sa.String(12), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("category IN ('INVITATION','RESET')", name=op.f('ck_auth_email_attempts_category')),
        sa.CheckConstraint("status IN ('SENDING','SENT','FAILED','UNCERTAIN')", name=op.f('ck_auth_email_attempts_status')))
    op.create_index(op.f('ix_auth_email_attempts_created_at'), 'auth_email_attempts', ['created_at'])
    op.create_index('ix_auth_email_attempts_recipient_category_created', 'auth_email_attempts', ['recipient_digest', 'category', 'created_at'])
    op.add_column('inquiries', sa.Column('applicant_type', sa.String(24)))
    op.add_column('inquiries', sa.Column('preferred_city', sa.String(100)))
    op.create_index(op.f('ix_inquiries_applicant_type'), 'inquiries', ['applicant_type'])
    op.create_index(op.f('ix_inquiries_preferred_city'), 'inquiries', ['preferred_city'])
    op.create_check_constraint(op.f('ck_inquiries_applicant_type'), 'inquiries',
        "applicant_type IN ('STUDENT','WORKING_PROFESSIONAL','STAFF_APPLICANT','OTHER')")
    op.drop_constraint(op.f('ck_inquiries_kind_reference'), 'inquiries', type_='check')
    op.create_check_constraint(op.f('ck_inquiries_kind_reference'), 'inquiries',
        "(kind = 'ROOM' AND property_id IS NOT NULL AND room_id IS NOT NULL) OR (kind IN ('tenant','owner','staff','GENERAL') AND room_id IS NULL AND bed_id IS NULL AND (kind = 'GENERAL' OR property_id IS NULL))")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM inquiries WHERE kind = 'GENERAL' OR applicant_type IS NOT NULL OR preferred_city IS NOT NULL)")):
        raise RuntimeError('Export Phase 7 inquiry records before downgrading.')
    if op.get_bind().scalar(sa.text('SELECT EXISTS (SELECT 1 FROM users WHERE password_setup_pending)')):
        raise RuntimeError('Complete account setup before downgrading.')
    op.execute("DELETE FROM password_reset_tokens WHERE purpose = 'ACCOUNT_SETUP'")
    op.drop_table('auth_email_attempts')
    op.drop_constraint(op.f('ck_password_reset_tokens_purpose'), 'password_reset_tokens', type_='check')
    op.drop_column('password_reset_tokens', 'purpose')
    op.drop_column('users', 'password_setup_pending')
    op.drop_constraint(op.f('ck_inquiries_kind_reference'), 'inquiries', type_='check')
    op.create_check_constraint(op.f('ck_inquiries_kind_reference'), 'inquiries', LEGACY_REFERENCES)
    op.drop_constraint(op.f('ck_inquiries_applicant_type'), 'inquiries', type_='check')
    op.drop_index(op.f('ix_inquiries_preferred_city'), table_name='inquiries')
    op.drop_index(op.f('ix_inquiries_applicant_type'), table_name='inquiries')
    op.drop_column('inquiries', 'preferred_city')
    op.drop_column('inquiries', 'applicant_type')
