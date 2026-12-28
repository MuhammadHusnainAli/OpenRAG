# Migrations

Applied by the `migrate` service before anything else starts, on every deploy:

```bash
python -m migrations.run            # what the service runs
alembic revision -m "add x" --rev-id 0007     # a new, empty migration
```

Rules that keep a deploy safe:

1. **Never edit a migration that has been released.** Add a new one.
2. **The old version keeps running while a migration is applied.** Add columns as nullable or
   with a default. To rename or remove something, add the new form in one release, and drop the
   old form in the next.
3. **One concern per migration.** Each one runs in a transaction: it applies completely or not at all.
4. **A new table with company data needs `tenant_id`, row-level security and a policy** in the same
   migration. `tests/e2e/test_tenants.py` fails otherwise.
5. **Big tables:** build indexes with `CREATE INDEX CONCURRENTLY` inside
   `with op.get_context().autocommit_block():`.
6. Going back means restoring a backup (`./start.sh backup` before you deploy), not a downgrade.
