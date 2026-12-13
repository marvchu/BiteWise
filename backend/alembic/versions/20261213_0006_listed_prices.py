"""Allow unknown required costs on posted base prices."""

import sqlalchemy as sa
from alembic import op

revision = "20261213_0006"
down_revision = "20261213_0005"
branch_labels = None
depends_on = None


def table_options():
    # SQLite batch reflection omits unnamed check constraints from revision 0004.
    if op.get_context().dialect.name != "sqlite":
        return {}
    return {
        "table_args": tuple(
            sa.CheckConstraint(sql)
            for sql in (
                "cents > 0 and required_cents >= 0 and cents + required_cents <= 10000",
                "maximum is null or (maximum >= cents and maximum + required_cents <= 10000)",
                "calories is null or calories between 0 and 5000",
                "calories_max is null or (calories is not null and calories_max between calories and 5000)",
            )
        )
    }


def upgrade():
    with op.batch_alter_table("price_observations", **table_options()) as batch:
        batch.alter_column("required_cents", existing_type=sa.Integer(), nullable=True)
        batch.create_check_constraint(
            "listed_price_bounds",
            "cents between 1 and 10000 AND (maximum IS NULL OR maximum between cents and 10000)",
        )


def downgrade():
    if not op.get_context().as_sql and op.get_bind().scalar(
        sa.text("SELECT count(*) FROM price_observations WHERE required_cents IS NULL")
    ):
        raise RuntimeError(
            "Cannot downgrade while base prices with unknown modifier costs exist"
        )
    with op.batch_alter_table("price_observations", **table_options()) as batch:
        batch.drop_constraint("listed_price_bounds", type_="check")
        batch.alter_column("required_cents", existing_type=sa.Integer(), nullable=False)
