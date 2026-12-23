"""website guests, card payments (Click, Payme)"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for value in ("click", "payme"):
        op.execute(f"ALTER TYPE paymentmethod ADD VALUE IF NOT EXISTS '{value}'")
    op.execute("ALTER TYPE orderstatus ADD VALUE IF NOT EXISTS 'refund_pending' BEFORE 'refunded'")
    op.execute(sa.schema.CreateSequence(sa.Sequence("guest_user_id_seq")))
    op.add_column("users", sa.Column("web_token_hash", sa.String(64), nullable=True))
    op.create_unique_constraint("users_web_token_hash_key", "users", ["web_token_hash"])
    op.add_column("orders", sa.Column("access_token", sa.String(64), nullable=True))
    op.add_column("orders", sa.Column("notify_chat_id", sa.BigInteger(), nullable=True))
    op.create_unique_constraint("orders_access_token_key", "orders", ["access_token"])
    op.create_table(
        "card_transactions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("provider", postgresql.ENUM(name="paymentmethod", create_type=False), nullable=False),
        sa.Column("ext_id", sa.String(64), nullable=False),
        sa.Column("payment_id", sa.BigInteger(), sa.ForeignKey("payments.id"), nullable=False),
        sa.Column("amount_tiyin", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.SmallInteger(), nullable=False),
        sa.Column("reason", sa.Integer(), nullable=True),
        sa.Column("ext_time", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("performed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.UniqueConstraint("provider", "ext_id", name="uq_card_tx_ext"),
    )
    op.create_index("ix_card_tx_payment", "card_transactions", ["payment_id"])
    op.create_index("ix_card_tx_time", "card_transactions", ["provider", "ext_time"])


def downgrade() -> None:
    # PostgreSQL cannot drop enum values; the extra ones are harmless and upgrade() is idempotent about them
    op.drop_table("card_transactions")
    op.drop_constraint("orders_access_token_key", "orders")
    op.drop_column("orders", "notify_chat_id")
    op.drop_column("orders", "access_token")
    op.drop_constraint("users_web_token_hash_key", "users")
    op.drop_column("users", "web_token_hash")
    op.execute(sa.schema.DropSequence(sa.Sequence("guest_user_id_seq")))
