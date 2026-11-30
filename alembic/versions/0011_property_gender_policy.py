"""Store a property's optional accommodation gender policy."""

from alembic import op
import sqlalchemy as sa

revision = '0011_property_gender_policy'
down_revision = '0010_demo_map_locations'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('properties', sa.Column('gender_policy', sa.String(8), nullable=True))
    op.create_check_constraint(
        op.f('ck_properties_valid_gender_policy'), 'properties',
        "gender_policy IN ('male', 'female', 'unisex')",
    )


def downgrade():
    op.drop_constraint(op.f('ck_properties_valid_gender_policy'), 'properties', type_='check')
    op.drop_column('properties', 'gender_policy')
