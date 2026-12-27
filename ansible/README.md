# Ansible v0.9

Linux targets: Debian/Ubuntu with Docker Engine + Compose v2 installed. Mac is a
controller or an externally attached inference node; this playbook does not manage macOS.

1. Run `./colony.sh init` locally and configure the YAML and secrets.
2. Set `deployment.nodes` addresses/profiles; `render` produces `runtime/inventory.yaml`.
   Alternatively copy `inventory.example.yml` to `inventory.yml` and edit it.
3. Install `ansible-core` and `ansible.posix` (`ansible-galaxy collection install -r ansible/requirements.yml`).
4. Run `./colony.sh deploy`.

The source zip is copied, not assumed to exist in a remote Git repository.
Existing data, backups, project sources and vendor checkouts are not overwritten.
Use a separate `colony_config_local_path` for a remote node with different private
addresses. Explicitly set provider/embedding URLs and host bind IPs in that file.
Vault-encrypt the operator secrets file for shared administration and add
`--ask-vault-pass` when running the playbook. Do not give agents the human token.
