"""Made values in data into their own columns

Revision ID: d2e63b11c090
Revises: c0006b1e1608
Create Date: 2026-03-17 13:38:32.909803

"""

from alembic import op
import sqlalchemy as sa
import json


# revision identifiers, used by Alembic.
revision = "d2e63b11c090"
down_revision = "c0006b1e1608"
branch_labels = None
depends_on = None


def upgrade():
    import json

    with op.batch_alter_table("commissions") as batch_op:
        batch_op.add_column(sa.Column("pet_name", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("pet_type", sa.String(), nullable=True))

    # Reflect a lightweight table reference
    conn = op.get_bind()
    commissions = sa.table(
        "commissions",
        sa.column("id"),
        sa.column("data"),
        sa.column("pet_name"),
        sa.column("pet_type"),
    )

    rows = conn.execute(sa.select(commissions.c.id, commissions.c.data)).fetchall()
    for row in rows:
        parsed = json.loads(row.data)
        conn.execute(
            commissions.update()
            .where(commissions.c.id == row.id)
            .values(
                pet_name=parsed["pet_name"],
                pet_type=parsed["pet_type"],
            )
        )

    with op.batch_alter_table("commissions") as batch_op:
        batch_op.alter_column("pet_name", nullable=False)
        batch_op.alter_column("pet_type", nullable=False)
        batch_op.drop_column("data")


def downgrade():
    with op.batch_alter_table("your_table") as batch_op:
        batch_op.add_column(sa.Column("data", sa.String(), nullable=True))

    conn = op.get_bind()
    your_table = sa.table(
        "your_table",
        sa.column("id"),
        sa.column("data"),
        sa.column("pet_name"),
        sa.column("pet_type"),
    )

    rows = conn.execute(
        sa.select(your_table.c.id, your_table.c.pet_name, your_table.c.pet_type)
    ).fetchall()
    for row in rows:
        conn.execute(
            your_table.update()
            .where(your_table.c.id == row.id)
            .values(data=json.dumps({"pet_name": row.pet_name, "pet_type": row.pet_type}))
        )

    with op.batch_alter_table("your_table") as batch_op:
        batch_op.alter_column("data", nullable=False)
        batch_op.drop_column("pet_name")
        batch_op.drop_column("pet_type")
