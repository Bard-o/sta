"""checkin: crea las tablas del check-in, cambio de silla y consultas fallidas

Revision ID: d62bd582c1ba
Revises: 924eb7c2276b
Create Date: 2026-12-02 04:42:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d62bd582c1ba"
down_revision: str | None = "924eb7c2276b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "checkins",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tiquete_id", sa.Integer(), nullable=False),
        sa.Column("pasabordo_clave", sa.String(length=255), nullable=False),
        sa.Column("realizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "actualizado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tiquete_id"],
            ["tiquetes.id"],
            name=op.f("fk_checkins_tiquete_id_tiquetes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checkins")),
        sa.UniqueConstraint("tiquete_id", name=op.f("uq_checkins_tiquete_id")),
        sa.UniqueConstraint("pasabordo_clave", name=op.f("uq_checkins_pasabordo_clave")),
    )
    op.create_table(
        "cambios_de_silla",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tiquete_id", sa.Integer(), nullable=False),
        sa.Column("silla_anterior", sa.Integer(), nullable=False),
        sa.Column("silla_nueva", sa.Integer(), nullable=False),
        sa.Column("realizado_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "actualizado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "silla_anterior > 0",
            name=op.f("ck_cambios_de_silla_silla_anterior_positiva"),
        ),
        sa.CheckConstraint(
            "silla_nueva > 0",
            name=op.f("ck_cambios_de_silla_silla_nueva_positiva"),
        ),
        sa.CheckConstraint(
            "silla_anterior <> silla_nueva",
            name=op.f("ck_cambios_de_silla_sillas_distintas"),
        ),
        sa.ForeignKeyConstraint(
            ["tiquete_id"],
            ["tiquetes.id"],
            name=op.f("fk_cambios_de_silla_tiquete_id_tiquetes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cambios_de_silla")),
        sa.UniqueConstraint("tiquete_id", name=op.f("uq_cambios_de_silla_tiquete_id")),
    )
    op.create_table(
        "consultas_checkin_fallidas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ip", sa.String(length=45), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consultas_checkin_fallidas")),
    )
    op.create_index(
        "ix_consultas_checkin_fallidas_ip_creado_en",
        "consultas_checkin_fallidas",
        ["ip", "creado_en"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_consultas_checkin_fallidas_ip_creado_en",
        table_name="consultas_checkin_fallidas",
    )
    op.drop_table("consultas_checkin_fallidas")
    op.drop_table("cambios_de_silla")
    op.drop_table("checkins")
