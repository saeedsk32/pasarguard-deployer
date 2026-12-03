# 🚀 PasarGuard Multi-Node Auto-Deployer

**Author:** Saeed SK (`@saeedsk32`) | **Version:** `v1.0.0.3` (Pre-release) | **OS:** Ubuntu 22.04 / 24.04 LTS

Modular DevOps CLI & automation framework for orchestrating PasarGuard nodes, Cloudflare DNS/Clean IPs, SSL/Wildcard certificate workflows, backup/restore, diagnostics, and web dashboard management.

## ⚡ Quick Install (`v1.0.0.3`)

~~~bash
bash <(curl -Ls [https://raw.githubusercontent.com/saeedsk32/pasarguard-deployer/v1.0.0.3/deploy.sh](https://raw.githubusercontent.com/saeedsk32/pasarguard-deployer/v1.0.0.3/deploy.sh))
~~~

## 📦 Key Modules & Capabilities (`v1.0.0.3`)

- **Module 1 — Node Management Center (`modules/01-nodes.sh`):** Interactive node deployment (`deploy_new_node`), management of saved nodes (`manage_saved_nodes`), attaching existing active nodes (`add_existing_active_node`), TCP BBR tuning, SAN Self-Signed cert generation, multi-SSL pre-seeding, and node-level DNS management.
- **Module 2 — Domains & SSL Manager:** Cloudflare domain profile management (`domains.json`) and Let's Encrypt Wildcard SSL issuance/renewal via DNS-01 (`certbot --dns-cloudflare`).
- **Module 3 — Cloudflare DNS & Clean IPs Center:** Round-Robin IP attachment to subdomains and reusable DNS preset templates (`dns_presets.json`).
- **Module 4 — Backup & Restore Center:** Compressed `.tar.gz` backup archives of JSON inventories/configs (`domains.json`, `nodes.json`, `dns_presets.json`) and archive restoration.
- **Module 5 — Diagnostics & Log Trace:** Live inspection of operation history (`deployer.log`).
- **Module 6 — Web Dashboard Manager:** Control and configuration (`web_config.json`) for the web interface service (`pg-deploy-web.service`).
