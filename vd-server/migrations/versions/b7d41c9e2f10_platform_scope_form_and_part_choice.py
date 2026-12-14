"""platform scope: page form values + vehicle part choices

Revision ID: b7d41c9e2f10
Revises: 8b069ae6b880
Create Date: 2026-12-15 21:10:00.000000

平台开发带来两处结构变化：
1. 平台级版本轨没有子项目，`vehicle_source.sub_project_id` 必须允许 NULL；
2. 表单类值（节点/团队/输入/方案/原则）与"车型选了平台哪个部件"都不适合塞进
   metric_value，各自独立成表，仍然只引用 revision。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "b7d41c9e2f10"
down_revision = "8b069ae6b880"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "page_form_value",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("revision_id", sa.String(length=36), nullable=False),
        sa.Column("page_key", sa.String(length=64), nullable=False),
        sa.Column("section_key", sa.String(length=64), nullable=False),
        sa.Column("field_key", sa.String(length=64), nullable=False),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_page_form_value")),
        sa.ForeignKeyConstraint(
            ["revision_id"],
            ["revision.id"],
            name=op.f("fk_page_form_value_revision_id_revision"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "revision_id",
            "page_key",
            "section_key",
            "field_key",
            name=op.f("uq_page_form_value_revision_id_page_key_section_key_field_key"),
        ),
    )
    op.create_index(
        "ix_page_form_value_scan",
        "page_form_value",
        ["revision_id", "page_key"],
        unique=False,
    )

    op.create_table(
        "vehicle_part_choice",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("revision_id", sa.String(length=36), nullable=False),
        sa.Column("sub_project_id", sa.String(length=36), nullable=False),
        sa.Column("module_key", sa.String(length=64), nullable=False),
        sa.Column("row_id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vehicle_part_choice")),
        sa.ForeignKeyConstraint(
            ["revision_id"],
            ["revision.id"],
            name=op.f("fk_vehicle_part_choice_revision_id_revision"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sub_project_id"],
            ["sub_project.id"],
            name=op.f("fk_vehicle_part_choice_sub_project_id_sub_project"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["row_id"],
            ["structure_row.id"],
            name=op.f("fk_vehicle_part_choice_row_id_structure_row"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "revision_id",
            "sub_project_id",
            "module_key",
            "row_id",
            name=op.f("uq_vehicle_part_choice_revision_id_sub_project_id_module_key_row_id"),
        ),
    )
    op.create_index(
        "ix_vehicle_part_choice_lookup",
        "vehicle_part_choice",
        ["revision_id", "sub_project_id"],
        unique=False,
    )

    # 平台级来源没有子项目：SQLite 需要 batch 重建表
    with op.batch_alter_table("vehicle_source", schema=None) as batch_op:
        batch_op.alter_column("sub_project_id", existing_type=sa.String(length=36), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("vehicle_source", schema=None) as batch_op:
        batch_op.alter_column("sub_project_id", existing_type=sa.String(length=36), nullable=False)

    op.drop_index("ix_vehicle_part_choice_lookup", table_name="vehicle_part_choice")
    op.drop_table("vehicle_part_choice")
    op.drop_index("ix_page_form_value_scan", table_name="page_form_value")
    op.drop_table("page_form_value")