"""vuelos: agrega el motivo y la hora de la cancelacion por fuerza mayor

Revision ID: df734f52aff9
Revises: d62bd582c1ba
Create Date: 2026-12-02 06:28:45.841571

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "df734f52aff9"
down_revision: str | None = "d62bd582c1ba"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("vuelos", sa.Column("motivo_cancelacion", sa.String(length=20), nullable=True))
    op.add_column("vuelos", sa.Column("detalle_cancelacion", sa.String(length=500), nullable=True))
    op.add_column("vuelos", sa.Column("cancelado_en", sa.DateTime(timezone=True), nullable=True))
    # RF-20: el motivo sale de un catálogo cerrado. Alembic no autogenera los CHECK.
    op.create_check_constraint(
        op.f("ck_vuelos_motivo_cancelacion_del_catalogo"),
        "vuelos",
        "motivo_cancelacion IS NULL OR motivo_cancelacion IN "
        "('desastre_natural', 'protesta', 'huelga', 'obstruccion_pista', 'otro')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_vuelos_motivo_cancelacion_del_catalogo"), "vuelos", type_="check")
    op.drop_column("vuelos", "cancelado_en")
    op.drop_column("vuelos", "detalle_cancelacion")
    op.drop_column("vuelos", "motivo_cancelacion")
