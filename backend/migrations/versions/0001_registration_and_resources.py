"""Create users and seed two classified resources."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("login", sa.String(32), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("clearance", sa.String(16), server_default="internal", nullable=False),
        sa.UniqueConstraint("login", name="uq_users_login"),
        sa.CheckConstraint(
            "clearance IN ('public', 'internal', 'confidential', 'secret')",
            name="ck_users_clearance",
        ),
    )

    resources = op.create_table(
        "resources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("classification", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "classification IN ('public', 'internal', 'confidential', 'secret')",
            name="ck_resources_classification",
        ),
    )
    op.bulk_insert(
        resources,
        [
            {
                "title": "Рабочая инструкция",
                "classification": "internal",
                "content": "Заявки на оборудование принимаются по будням с 09:00 до 17:00.",
            },
            {
                "title": "План аудита",
                "classification": "confidential",
                "content": "Выборочная проверка договоров запланирована на 25 декабря.",
            },
        ],
    )


def downgrade() -> None:
    op.drop_table("resources")
    op.drop_table("users")
