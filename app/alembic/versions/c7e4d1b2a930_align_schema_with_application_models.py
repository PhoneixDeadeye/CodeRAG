"""Align the production schema with the application models.

Revision ID: c7e4d1b2a930
Revises: f9c2a4f1f4b1
Create Date: 2026-10-09 00:00:00.000000+00:00
"""

from alembic import context, op
import sqlalchemy as sa
import hashlib


revision = "c7e4d1b2a930"
down_revision = "f9c2a4f1f4b1"
branch_labels = None
depends_on = None


def _add_column_if_missing(*args, **kwargs):
    kwargs.setdefault("if_not_exists", True)
    return op.add_column(*args, **kwargs)


def _create_table_if_missing(*args, **kwargs):
    kwargs.setdefault("if_not_exists", True)
    return op.create_table(*args, **kwargs)


def _create_index_if_missing(*args, **kwargs):
    kwargs.setdefault("if_not_exists", True)
    return op.create_index(*args, **kwargs)


def _create_foreign_key_if_missing(
    name, source_table, referent_table, local_cols, remote_cols
):
    if not context.is_offline_mode():
        existing = sa.inspect(op.get_bind()).get_foreign_keys(source_table)
        if any(foreign_key.get("name") == name for foreign_key in existing):
            return
    op.create_foreign_key(name, source_table, referent_table, local_cols, remote_cols)


def upgrade() -> None:
    _add_column_if_missing(
        "organizations", sa.Column("subscription_id", sa.String(), nullable=True)
    )
    _add_column_if_missing(
        "organizations", sa.Column("settings_json", sa.JSON(), nullable=True)
    )

    _add_column_if_missing(
        "users", sa.Column("organization_role", sa.String(), nullable=True)
    )
    _add_column_if_missing("users", sa.Column("role", sa.String(), nullable=True))
    _add_column_if_missing("users", sa.Column("github_id", sa.String(), nullable=True))
    _add_column_if_missing("users", sa.Column("avatar_url", sa.String(), nullable=True))
    _add_column_if_missing(
        "users", sa.Column("preferred_llm_provider", sa.String(), nullable=True)
    )
    _create_index_if_missing(
        op.f("ix_users_github_id"), "users", ["github_id"], unique=True
    )

    _add_column_if_missing(
        "chat_messages", sa.Column("sources", sa.JSON(), nullable=True)
    )

    _create_table_if_missing(
        "api_keys",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=True),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("is_revoked", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_api_keys_organization_id_organizations"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_api_keys_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_api_keys")),
        sa.UniqueConstraint("key", name=op.f("uq_api_keys_key")),
    )
    _create_index_if_missing(op.f("ix_api_keys_key"), "api_keys", ["key"], unique=True)
    _create_index_if_missing(
        op.f("ix_api_keys_organization_id"), "api_keys", ["organization_id"]
    )
    _create_index_if_missing(op.f("ix_api_keys_user_id"), "api_keys", ["user_id"])

    # Earlier application versions created this table through SQLAlchemy's
    # metadata API and stored plaintext API keys. Convert any such values as
    # part of the release migration before the new authentication code runs.
    if not context.is_offline_mode():
        connection = op.get_bind()
        for key_id, raw_key in connection.execute(
            sa.text("SELECT id, key FROM api_keys")
        ):
            if raw_key and raw_key.startswith("cr_"):
                connection.execute(
                    sa.text("UPDATE api_keys SET key = :digest WHERE id = :id"),
                    {
                        "digest": hashlib.sha256(raw_key.encode("utf-8")).hexdigest(),
                        "id": key_id,
                    },
                )

    _create_table_if_missing(
        "subscription_plans",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("tier", sa.String(), nullable=False),
        sa.Column("max_repos", sa.Integer(), nullable=True),
        sa.Column("max_queries_per_day", sa.Integer(), nullable=True),
        sa.Column("max_storage_mb", sa.Integer(), nullable=True),
        sa.Column("price_cents", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=True),
        sa.Column("features_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscription_plans")),
        sa.UniqueConstraint("name", name=op.f("uq_subscription_plans_name")),
    )
    _create_index_if_missing(
        op.f("ix_subscription_plans_tier"), "subscription_plans", ["tier"]
    )

    _create_table_if_missing(
        "subscriptions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=True),
        sa.Column("plan_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("stripe_subscription_id", sa.String(), nullable=True),
        sa.Column("current_period_start", sa.DateTime(), nullable=True),
        sa.Column("current_period_end", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_subscriptions_organization_id_organizations"),
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["subscription_plans.id"],
            name=op.f("fk_subscriptions_plan_id_subscription_plans"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscriptions")),
        sa.UniqueConstraint(
            "stripe_subscription_id",
            name=op.f("uq_subscriptions_stripe_subscription_id"),
        ),
    )
    _create_index_if_missing(
        op.f("ix_subscriptions_organization_id"), "subscriptions", ["organization_id"]
    )
    _create_index_if_missing(
        op.f("ix_subscriptions_plan_id"), "subscriptions", ["plan_id"]
    )
    _create_index_if_missing(
        op.f("ix_subscriptions_status"), "subscriptions", ["status"]
    )
    _create_foreign_key_if_missing(
        op.f("fk_organizations_subscription_id_subscriptions"),
        "organizations",
        "subscriptions",
        ["subscription_id"],
        ["id"],
    )

    _create_table_if_missing(
        "usage_metrics",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=True),
        sa.Column("metric_type", sa.String(), nullable=False),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_usage_metrics_organization_id_organizations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_metrics")),
    )
    _create_index_if_missing(
        op.f("ix_usage_metrics_organization_id"), "usage_metrics", ["organization_id"]
    )
    _create_index_if_missing(
        op.f("ix_usage_metrics_metric_type"), "usage_metrics", ["metric_type"]
    )
    _create_index_if_missing(
        op.f("ix_usage_metrics_recorded_at"), "usage_metrics", ["recorded_at"]
    )

    _create_table_if_missing(
        "invoices",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=True),
        sa.Column("subscription_id", sa.String(), nullable=True),
        sa.Column("amount_cents", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("stripe_invoice_id", sa.String(), nullable=True),
        sa.Column("period_start", sa.DateTime(), nullable=True),
        sa.Column("period_end", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_invoices_organization_id_organizations"),
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscriptions.id"],
            name=op.f("fk_invoices_subscription_id_subscriptions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoices")),
        sa.UniqueConstraint(
            "stripe_invoice_id", name=op.f("uq_invoices_stripe_invoice_id")
        ),
    )
    _create_index_if_missing(
        op.f("ix_invoices_organization_id"), "invoices", ["organization_id"]
    )
    _create_index_if_missing(
        op.f("ix_invoices_subscription_id"), "invoices", ["subscription_id"]
    )
    _create_index_if_missing(op.f("ix_invoices_status"), "invoices", ["status"])

    _create_table_if_missing(
        "github_tokens",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("encrypted_access_token", sa.Text(), nullable=False),
        sa.Column("refresh_token", sa.Text(), nullable=True),
        sa.Column("github_username", sa.String(), nullable=True),
        sa.Column("scopes", sa.String(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_github_tokens_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_github_tokens")),
    )
    _create_index_if_missing(
        op.f("ix_github_tokens_user_id"), "github_tokens", ["user_id"]
    )

    _add_column_if_missing(
        "repositories", sa.Column("is_private", sa.Boolean(), nullable=True)
    )
    _add_column_if_missing(
        "repositories", sa.Column("github_token_id", sa.String(), nullable=True)
    )
    _create_foreign_key_if_missing(
        op.f("fk_repositories_github_token_id_github_tokens"),
        "repositories",
        "github_tokens",
        ["github_token_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_repositories_github_token_id_github_tokens"),
        "repositories",
        type_="foreignkey",
    )
    op.drop_column("repositories", "github_token_id")
    op.drop_column("repositories", "is_private")
    op.drop_index(op.f("ix_github_tokens_user_id"), table_name="github_tokens")
    op.drop_table("github_tokens")
    op.drop_index(op.f("ix_invoices_status"), table_name="invoices")
    op.drop_index(op.f("ix_invoices_subscription_id"), table_name="invoices")
    op.drop_index(op.f("ix_invoices_organization_id"), table_name="invoices")
    op.drop_table("invoices")
    op.drop_index(op.f("ix_usage_metrics_recorded_at"), table_name="usage_metrics")
    op.drop_index(op.f("ix_usage_metrics_metric_type"), table_name="usage_metrics")
    op.drop_index(op.f("ix_usage_metrics_organization_id"), table_name="usage_metrics")
    op.drop_table("usage_metrics")
    op.drop_constraint(
        op.f("fk_organizations_subscription_id_subscriptions"),
        "organizations",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_subscriptions_status"), table_name="subscriptions")
    op.drop_index(op.f("ix_subscriptions_plan_id"), table_name="subscriptions")
    op.drop_index(op.f("ix_subscriptions_organization_id"), table_name="subscriptions")
    op.drop_table("subscriptions")
    op.drop_index(op.f("ix_subscription_plans_tier"), table_name="subscription_plans")
    op.drop_table("subscription_plans")
    op.drop_index(op.f("ix_api_keys_user_id"), table_name="api_keys")
    op.drop_index(op.f("ix_api_keys_organization_id"), table_name="api_keys")
    op.drop_index(op.f("ix_api_keys_key"), table_name="api_keys")
    op.drop_table("api_keys")
    op.drop_column("chat_messages", "sources")
    op.drop_index(op.f("ix_users_github_id"), table_name="users")
    op.drop_column("users", "preferred_llm_provider")
    op.drop_column("users", "avatar_url")
    op.drop_column("users", "github_id")
    op.drop_column("users", "role")
    op.drop_column("users", "organization_role")
    op.drop_column("organizations", "settings_json")
    op.drop_column("organizations", "subscription_id")
