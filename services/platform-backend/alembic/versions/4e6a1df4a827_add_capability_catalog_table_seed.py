"""add capability catalog table + seed

Revision ID: 4e6a1df4a827
Revises: 805d71538336
Create Date: 2026-06-25 12:26:28.188422
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from repkate_backend.common.ids import new_id

# revision identifiers, used by Alembic.
revision: str = '4e6a1df4a827'
down_revision: str | None = '805d71538336'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _p(name: str, label: str, ptype: str = "text", required: bool = True) -> dict[str, object]:
    return {"name": name, "label": label, "type": ptype, "required": required}


# Curated V1 catalog as a materialized-path tree (flat rows; nesting is the `ref`).
# Providers carry connection_type + deep_link; actions require the connection.
_SEED: list[dict[str, object]] = [
    # --- WhatsApp (platform channel) ---
    {"ref": "platform_ref:whatsapp", "kind": "provider", "label": "WhatsApp",
     "description": "Platform-owned WhatsApp Business channel. No connection required — Repkate sends via its own Meta WABA number.",
     "connection_type": None, "deep_link": None,
     "requires_connection": False, "invokable": False, "sort_order": 10},
    {"ref": "platform_ref:whatsapp:send_message", "kind": "action", "label": "Send WhatsApp Message",
     "description": "Send a WhatsApp message to a recipient via the platform WABA channel.",
     "params": [_p("to", "Recipient phone (E.164)"), _p("text", "Message")],
     "requires_connection": False, "invokable": True, "sort_order": 11},
    # --- GST portal (portal / guided_login) ---
    {"ref": "portal_ref:gst", "kind": "provider", "label": "GST Portal",
     "description": "Indian GST portal.", "connection_type": "guided_login",
     "deep_link": {"label": "Connect GST Portal", "route": "connect/guided-login/gst"},
     "requires_connection": False, "invokable": False, "sort_order": 20},
    {"ref": "portal_ref:gst:login", "kind": "action", "label": "GST Login",
     "description": "Log in to the GST portal.",
     "requires_connection": False, "invokable": True, "sort_order": 21},
    {"ref": "portal_ref:gst:file_gstr1", "kind": "action", "label": "File GSTR-1",
     "description": "File the GSTR-1 outward-supplies return.",
     "params": [_p("period", "Return period (MMYYYY)")],
     "requires_connection": True, "invokable": True, "sort_order": 22},
    {"ref": "portal_ref:gst:file_gstr3b", "kind": "action", "label": "File GSTR-3B",
     "description": "File the GSTR-3B summary return.",
     "params": [_p("period", "Return period (MMYYYY)")],
     "requires_connection": True, "invokable": True, "sort_order": 23},
    {"ref": "portal_ref:gst:download_returns", "kind": "action", "label": "Download GST returns",
     "description": "Download filed returns / reports from the GST portal.",
     "requires_connection": True, "invokable": True, "sort_order": 24},
    # --- Email (connector / credential) ---
    {"ref": "connector_ref:email", "kind": "provider", "label": "Email",
     "description": "Outbound email connector.", "connection_type": "credential",
     "deep_link": {"label": "Connect Email", "route": "connect/credential/email"},
     "requires_connection": False, "invokable": False, "sort_order": 30},
    {"ref": "connector_ref:email:send", "kind": "action", "label": "Send Email",
     "description": "Email a report or notification.",
     "params": [_p("to", "Recipient", "email")],
     "requires_connection": True, "invokable": True, "sort_order": 31},
]


def upgrade() -> None:
    op.create_table(
        'capability',
        sa.Column('ref', sa.String(length=300), nullable=False),
        sa.Column('kind', sa.Enum('provider', 'group', 'action', name='capability_kind_enum', native_enum=False), nullable=False),
        sa.Column('label', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('params', sa.JSON(), nullable=False),
        sa.Column('connection_type', sa.Enum('guided_login', 'oauth', 'credential', name='capability_connection_type_enum', native_enum=False), nullable=True),
        sa.Column('deep_link', sa.JSON(), nullable=True),
        sa.Column('requires_connection', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('invokable', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('enabled', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('sort_order', sa.Integer(), server_default='0', nullable=False),
        sa.Column('id', sa.String(length=80), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_capability')),
    )
    op.create_index(op.f('ix_capability_ref'), 'capability', ['ref'], unique=True)
    op.create_index(op.f('ix_capability_kind'), 'capability', ['kind'], unique=False)
    op.create_index(op.f('ix_capability_enabled'), 'capability', ['enabled'], unique=False)

    seed_table = sa.table(
        'capability',
        sa.column('id', sa.String),
        sa.column('ref', sa.String),
        sa.column('kind', sa.String),
        sa.column('label', sa.String),
        sa.column('description', sa.Text),
        sa.column('params', sa.JSON),
        sa.column('connection_type', sa.String),
        sa.column('deep_link', sa.JSON),
        sa.column('requires_connection', sa.Boolean),
        sa.column('invokable', sa.Boolean),
        sa.column('enabled', sa.Boolean),
        sa.column('sort_order', sa.Integer),
    )
    op.bulk_insert(
        seed_table,
        [
            {
                "id": new_id("capability"),
                "description": "",
                "params": [],
                "connection_type": None,
                "deep_link": None,
                "requires_connection": True,
                "invokable": True,
                "enabled": True,
                "sort_order": 0,
                **row,
            }
            for row in _SEED
        ],
    )
    # NOTE: `casbin_rule` is adapter-managed (not Alembic) — intentionally not dropped.


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM capability WHERE ref IN "
            "('platform_ref:whatsapp', 'platform_ref:whatsapp:send_message')"
        )
    )
    op.drop_index(op.f('ix_capability_enabled'), table_name='capability')
    op.drop_index(op.f('ix_capability_kind'), table_name='capability')
    op.drop_index(op.f('ix_capability_ref'), table_name='capability')
    op.drop_table('capability')
