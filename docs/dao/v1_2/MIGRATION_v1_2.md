# Migration v1.1 -> v1.2

Keep the v1.1 release and a full operational backup. Stop/fence the old integration writer before attaching its local state to v1.2. Food snapshots are not substitutes for PostgreSQL/application/secret backups.

1. Install v1.2 into a new release directory and verify SHA256SUMS.
2. Run scripts/migrate_config_v12.py OLD_CONFIG.yaml NEW_CONFIG.yaml. It retains your existing provider/model/role/limits settings, adds the complete digestion section and food service profiles. It creates a new output file rather than overwriting an existing config.
3. Inspect source roots, profiles, state mounts and backup capacity. Transfer operational credentials through your existing protected process; keep the existing SLE signing key when restoring an existing authoritative cell. Never send that key to the food replica.
4. Install pinned runtime dependencies. Validate/render the migrated config. Start only one integration writer on local disk.
5. Originals/envelopes from v1.1 remain valid. Missing segment metadata is recreated from the retained original when you explicitly digest it. Historical body/certificate formats remain readable; v1.2 adds optional food_snapshot to new bodies.
6. v1.2 configuration creates a new policy epoch. In-flight v1.1 plans cannot silently execute/accept under the new config. Finish/reconcile them with the old release or create new bounded v1.2 traces with predecessor references. Do not rewrite approved plans/certificates or automatically replay uncertain effects.
7. Existing approved v1.1 traces have no food_snapshot and cannot use the new MCP food tools until a new v1.2 plan selects exact material refs. Existing exports/replay remain available.

The trace and food indexes use SQLite rollback journaling (DELETE, writer synchronous=EXTRA) in v1.2, allowing cold reads from the MCP container's read-only mount without creating WAL/SHM files. The sole writer changes the existing trace journal mode during startup; stop old writers/readers before migration. SQLite transactions and the authority journal remain in place; this is a storage setting change, not a rewrite of historical plans.

The legacy Qdrant food pipeline remains optional and disabled by default. Its former shortcut `./colony.sh food PATH` is now `./colony.sh legacy food PATH`; new `food` commands operate on the bounded immutable digestion layer.

For a new installation use docs/FOOD_DEPLOYMENT_v1_2_RU.md. Replica startup rejects a primary .env instead of spreading its credentials to another machine.
