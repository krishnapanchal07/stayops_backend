"""Backfill map pins for the existing fictional Ahmedabad listings."""

from alembic import op
import sqlalchemy as sa

revision = '0010_demo_map_locations'
down_revision = '0009_inquiry_accounts'
branch_labels = None
depends_on = None


def upgrade():
    properties = sa.table(
        'properties',
        sa.column('name', sa.String),
        sa.column('address', sa.String),
        sa.column('city', sa.String),
        sa.column('state', sa.String),
        sa.column('is_demo', sa.Boolean),
        sa.column('latitude', sa.Float),
        sa.column('longitude', sa.Float),
    )
    # Frozen snapshot of the illustrative coordinates in the demo seeder.
    for name, latitude, longitude in (
        ('DEMO Cedar Courtyard PG', 23.03, 72.55),
        ('DEMO Willow Shared Hostel', 23.05, 72.58),
        ('DEMO Amber Co-living', 23.04, 72.52),
    ):
        op.execute(
            properties.update()
            .where(
                properties.c.name == name,
                properties.c.address == 'DEMO address — fictional development accommodation',
                properties.c.city == 'Ahmedabad',
                properties.c.state == 'Gujarat',
                properties.c.is_demo.is_(True),
                properties.c.latitude.is_(None),
                properties.c.longitude.is_(None),
            )
            .values(latitude=latitude, longitude=longitude)
        )


def downgrade():
    # The previous schema supports coordinates. Keep them to preserve subsequent edits.
    pass
