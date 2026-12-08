"""row level security

Postgres row-level security (RLS) as a second wall behind the `WHERE tenant_id = …` that every query already has
(note 11). With it, a query that forgets the tenant filter still sees only the caller's rows.

Why a separate role: RLS never applies to superusers or to a table's owner, and the app connects as the owner (a
superuser in Docker). So request transactions switch to `ciq_tenant`, a NOLOGIN role without BYPASSRLS, with
`SET LOCAL ROLE` plus `set_config('app.tenant_id', …, true)` (app/db.py). Both are transaction-local: when the
transaction ends the pooled connection is back to the owner with no tenant, so nothing leaks to the next request.
Migrations, the ingestion worker and admin scripts keep running as the owner (trusted code, not request input).

Fail closed: no tenant set → `ciq_current_tenant()` is NULL → every policy is false → zero rows, and writes fail.
Roles are cluster-wide, so CREATE ROLE is guarded (the test database lives in the same cluster).

Revision ID: a4e120400221
Revises: 44edab72b69a
Create Date: 2026-12-08
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a4e120400221"
down_revision: str | Sequence[str] | None = "44edab72b69a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "ciq_tenant"
# Tables with a tenant_id column: the policy compares it with the transaction's tenant.
DIRECT = ["api_keys", "documents", "chunks", "ingestion_jobs", "query_logs"]


def upgrade() -> None:
    op.execute(
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} NOLOGIN NOBYPASSRLS;
            END IF;
        END $$;
        """
    )
    # SET ROLE needs membership. A superuser has it implicitly; a managed-cloud owner (e.g. RDS) needs the grant.
    op.execute(f"GRANT {ROLE} TO CURRENT_USER")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    op.execute(f"GRANT SELECT ON tenants TO {ROLE}")
    for t in [*DIRECT, "document_versions"]:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO {ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {ROLE}")

    # STABLE SQL function: the planner inlines it, so `tenant_id = ciq_current_tenant()` can still use an index.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION ciq_current_tenant() RETURNS uuid
        LANGUAGE sql STABLE AS $$ SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid $$
        """
    )
    for t in DIRECT:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {t} "
            "USING (tenant_id = ciq_current_tenant()) WITH CHECK (tenant_id = ciq_current_tenant())"
        )
    # document_versions has no tenant_id: a version is visible when its document is. The subquery on documents is
    # itself filtered by the documents policy, so this follows the same rule.
    op.execute("ALTER TABLE document_versions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON document_versions "
        "USING (EXISTS (SELECT 1 FROM documents d WHERE d.id = document_id)) "
        "WITH CHECK (EXISTS (SELECT 1 FROM documents d WHERE d.id = document_id))"
    )
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant_isolation ON tenants USING (id = ciq_current_tenant())")


def downgrade() -> None:
    for t in ["tenants", "document_versions", *DIRECT]:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS ciq_current_tenant()")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE}")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {ROLE}")
    # The role itself is left in place: roles are cluster-wide and other databases (tests) may still use it.
