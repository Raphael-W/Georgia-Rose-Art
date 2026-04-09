"""Add query optimization indexes

Revision ID: a1b2c3d4e5f6
Revises: 43c8bbc4751d
Create Date: 2026-04-02 00:00:00.000000

"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "a1b2c3d4e5f6"
down_revision = "43c8bbc4751d"
branch_labels = None
depends_on = None


def upgrade():
    # Phase 1: Critical - photos queried by commission_id + type on every commission render
    with op.batch_alter_table("photos", schema=None) as batch_op:
        batch_op.create_index("idx_photos_commission_id_type", ["commission_id", "type"])

    # Phase 1: Critical - payments checked on every commission load and checkout
    with op.batch_alter_table("payments", schema=None) as batch_op:
        batch_op.create_index("idx_payments_commission_id", ["commission_id"])

    # Phase 1: Critical - events filtered by action + actor for dashboard badge count
    with op.batch_alter_table("events", schema=None) as batch_op:
        batch_op.create_index("idx_events_action_actor", ["action", "actor"])
        batch_op.create_index("idx_events_actor", ["actor"])

    # Phase 2: Important - public gallery filtered by hide + completion_date, sorted by completion_date
    with op.batch_alter_table("commissions", schema=None) as batch_op:
        batch_op.create_index("idx_commissions_hide_completion", ["hide", "completion_date"])
        batch_op.create_index("idx_commissions_completion_date", ["completion_date"])
        batch_op.create_index("idx_commissions_selected_reference", ["selected_reference"])

    # Phase 2: Important - device event timeline sorted by time
    with op.batch_alter_table("events", schema=None) as batch_op:
        batch_op.create_index("idx_events_actor_time", ["actor", "time"])

    # Phase 3: Nice to have - device status checks
    with op.batch_alter_table("verifiedDevices", schema=None) as batch_op:
        batch_op.create_index("idx_verified_devices_block_dev", ["block", "dev"])


def downgrade():
    with op.batch_alter_table("verifiedDevices", schema=None) as batch_op:
        batch_op.drop_index("idx_verified_devices_block_dev")

    with op.batch_alter_table("events", schema=None) as batch_op:
        batch_op.drop_index("idx_events_actor_time")
        batch_op.drop_index("idx_events_actor")
        batch_op.drop_index("idx_events_action_actor")

    with op.batch_alter_table("commissions", schema=None) as batch_op:
        batch_op.drop_index("idx_commissions_selected_reference")
        batch_op.drop_index("idx_commissions_completion_date")
        batch_op.drop_index("idx_commissions_hide_completion")

    with op.batch_alter_table("payments", schema=None) as batch_op:
        batch_op.drop_index("idx_payments_commission_id")

    with op.batch_alter_table("photos", schema=None) as batch_op:
        batch_op.drop_index("idx_photos_commission_id_type")