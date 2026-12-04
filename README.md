# PasarGuard Multi-Node Auto-Deployer (v1.0.0.4)

Modular CLI and Web Dashboard orchestrator by Saeed SK (@saeedsk32) for PasarGuard nodes, Cloudflare DNS, wildcard SSL certificates, and server backups.

## One-Line Installation (v1.0.0.4)

```bash
bash -c 'set -e; git clone -b v1.0.0.4 --depth 1 [https://github.com/saeedsk32/pasarguard-deployer.git](https://github.com/saeedsk32/pasarguard-deployer.git) /root/pasarguard-deployer 2>/dev/null || (cd /root/pasarguard-deployer && git fetch -t && git checkout v1.0.0.4); cd /root/pasarguard-deployer; chmod +x install.sh deploy.sh modules/*.sh; bash install.sh'
```

## What is New in v1.0.0.4

- Backup & Restore Center (CLI & Web): instant export to backups/downloads, multi-select (1 2 / 1,2), new/old keywords, rename, and Select All in Web UI.
- Domains, Wildcards & SSL Manager (CLI & Web): domain profiles in domains.json, standard and Cloudflare DNS-01 wildcard SSL, certificate scan/import, service reload, and quick DNS records.
- Release hygiene: VERSION set to 1.0.0.4, tagged v1.0.0.4, and .gitignore updated.
