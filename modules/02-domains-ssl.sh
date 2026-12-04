#!/bin/bash

_pg_domains_file() {
    echo "${APP_DIR}/domains.json"
}

_pg_ensure_domains_json() {
    local df
    df=$(_pg_domains_file)
    if [ ! -f "$df" ] || [ ! -s "$df" ]; then
        echo '{"domains":[]}' > "$df"
    fi
}

_pg_cert_expiry_info() {
    local dom="$1"
    local crt="/etc/letsencrypt/live/$dom/fullchain.pem"
    if [ -f "$crt" ] && command -v openssl >/dev/null 2>&1; then
        openssl x509 -enddate -noout -in "$crt" 2>/dev/null | sed 's/notAfter=//'
    else
        echo "no cert"
    fi
}

_pg_list_domains_table() {
    _pg_ensure_domains_json
    local df
    df=$(_pg_domains_file)
    python3 - "$df" << 'PYEOF'
import json, os, subprocess, sys
p = sys.argv[1]
try:
    data = json.load(open(p, encoding="utf-8"))
except Exception:
    data = {"domains": []}
doms = data.get("domains") if isinstance(data, dict) else (data if isinstance(data, list) else [])
if not doms:
    print("  No domain profiles registered yet.")
    sys.exit(0)
for idx, item in enumerate(doms, 1):
    if isinstance(item, str):
        name, zid, has_tok = item, "-", False
    else:
        name = item.get("domain") or item.get("name") or "-"
        zid = item.get("zone_id") or "-"
        has_tok = bool(item.get("cf_token"))
    crt = f"/etc/letsencrypt/live/{name}/fullchain.pem"
    exp = "no cert"
    if os.path.exists(crt):
        r = subprocess.run(["openssl", "x509", "-enddate", "-noout", "-in", crt], capture_output=True, text=True)
        if r.returncode == 0:
            exp = r.stdout.strip().replace("notAfter=", "")
    print(f"  [{idx}] {name}  |  Zone: {zid}  |  CF: {'yes' if has_tok else 'no'}  |  Exp: {exp}")
PYEOF
}

domains_ssl_menu() {
    _pg_ensure_domains_json
    local df
    df=$(_pg_domains_file)

    while true; do
        ui_sub_banner
        echo -e "  ${BOLD}${C_CYAN}MODULE 2: DOMAINS, WILDCARDS & SSL MANAGER${RST}"
        echo -e "  ${C_GRAY}HTTP-01, Cloudflare DNS-01 Wildcards, Expiry & Quick DNS Record${RST}\n"
        echo -e "  ${C_CYAN}[1]${RST} 🌐 List & Add Domain Profiles"
        echo -e "  ${C_CYAN}[2]${RST} ⚙️  Edit / Delete Profiles"
        echo -e "  ${C_CYAN}[3]${RST} 🔐 Issue / Renew SSL (Standard or Wildcard DNS-01)"
        echo -e "  ${C_CYAN}[4]${RST} 🔍 Scan & Import Server Certificates"
        echo -e "  ${C_CYAN}[5]${RST} 🌐 Create & Issue Subdomain SSL"
        echo -e "  ${C_CYAN}[6]${RST} 🔄 Push / Reload Certificates to Services"
        echo -e "  ${C_CYAN}[7]${RST} ⚡ Quick Cloudflare DNS Record (A / CNAME)"
        echo -e "  ${C_GRAY}[0]${RST}  Back to Main Dashboard"
        read -rp "$(echo -e "\n  ${C_PURPLE}▶ Select Option [0-7]: ${RST}")" D_OPT < /dev/tty

        case "$D_OPT" in
            1)
                echo ""
                _pg_list_domains_table
                echo ""
                read -rp "  ▶ Enter domain to add (or ENTER to skip): " NEW_DOM < /dev/tty
                NEW_DOM=$(echo "$NEW_DOM" | xargs)
                if [ -n "$NEW_DOM" ]; then
                    read -rp "  ▶ Cloudflare Zone ID (optional): " NEW_ZONE < /dev/tty
                    read -rp "  ▶ Cloudflare API Token (optional): " NEW_TOK < /dev/tty
                    python3 - "$df" "$NEW_DOM" "$NEW_ZONE" "$NEW_TOK" << 'PYEOF'
import json, sys
p, dom, zid, tok = sys.argv[1:5]
data = json.load(open(p, encoding="utf-8"))
doms = data.get("domains") if isinstance(data, dict) else []
for item in doms:
    if isinstance(item, dict) and item.get("domain") == dom:
        item["zone_id"] = zid.strip()
        if tok.strip():
            item["cf_token"] = tok.strip()
        break
else:
    doms.append({"domain": dom, "zone_id": zid.strip(), "cf_token": tok.strip(), "ssl_status": "ready"})
json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
print(f"  ✔ Saved domain profile: {dom}")
PYEOF
                fi
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            2)
                echo ""
                _pg_list_domains_table
                read -rp $'\n  ▶ Enter index to edit/delete (or ENTER to cancel): ' IDX < /dev/tty
                if [[ "$IDX" =~ ^[0-9]+$ ]] && [ "$IDX" -ge 1 ]; then
                    read -rp "  ▶ Action [e]dit / [d]elete: " ACT < /dev/tty
                    if [[ "$ACT" =~ ^[dD]$ ]]; then
                        python3 - "$df" "$IDX" << 'PYEOF'
import json, sys
p, idx = sys.argv[1], int(sys.argv[2]) - 1
data = json.load(open(p, encoding="utf-8"))
doms = data.get("domains") or []
if 0 <= idx < len(doms):
    removed = doms.pop(idx)
    json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
    print(f"  ✔ Deleted: {removed.get('domain') if isinstance(removed, dict) else removed}")
else:
    print("  ✖ Invalid index.")
PYEOF
                    elif [[ "$ACT" =~ ^[eE]$ ]]; then
                        read -rp "  ▶ New Zone ID: " NZ < /dev/tty
                        read -rp "  ▶ New CF Token (leave empty to keep): " NT < /dev/tty
                        python3 - "$df" "$IDX" "$NZ" "$NT" << 'PYEOF'
import json, sys
p, idx, nz, nt = sys.argv[1], int(sys.argv[2]) - 1, sys.argv[3].strip(), sys.argv[4].strip()
data = json.load(open(p, encoding="utf-8"))
doms = data.get("domains") or []
if 0 <= idx < len(doms) and isinstance(doms[idx], dict):
    doms[idx]["zone_id"] = nz
    if nt:
        doms[idx]["cf_token"] = nt
    json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
    print(f"  ✔ Updated: {doms[idx].get('domain')}")
else:
    print("  ✖ Invalid index.")
PYEOF
                    fi
                fi
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            3)
                echo ""
                _pg_list_domains_table
                read -rp $'\n  ▶ Enter domain name (or number): ' T_IN < /dev/tty
                T_DOM=$(python3 - "$df" "$T_IN" << 'PYEOF'
import json, sys
p, inp = sys.argv[1], sys.argv[2].strip()
data = json.load(open(p, encoding="utf-8"))
doms = data.get("domains") or []
if inp.isdigit():
    i = int(inp) - 1
    if 0 <= i < len(doms):
        x = doms[i]
        print(x.get("domain") if isinstance(x, dict) else x)
        sys.exit(0)
print(inp)
PYEOF
)
                if [ -n "$T_DOM" ]; then
                    read -rp "  ▶ Include wildcard (*.${T_DOM}) via Cloudflare DNS-01? [y/N]: " WC < /dev/tty
                    if [[ "$WC" =~ ^[yY]$ ]]; then
                        CF_TOK=$(python3 - "$df" "$T_DOM" << 'PYEOF'
import json, sys
p, dom = sys.argv[1], sys.argv[2]
data = json.load(open(p, encoding="utf-8"))
for x in (data.get("domains") or []):
    if isinstance(x, dict) and x.get("domain") == dom:
        print(x.get("cf_token", ""))
        break
PYEOF
)
                        [ -z "$CF_TOK" ] && read -rp "  ▶ Cloudflare API Token: " CF_TOK < /dev/tty
                        local cred="/tmp/pg_cf_cred_$$.ini"
                        printf "dns_cloudflare_api_token = %s\n" "$CF_TOK" > "$cred"
                        chmod 600 "$cred"
                        certbot certonly --dns-cloudflare --dns-cloudflare-credentials "$cred" \
                            --dns-cloudflare-propagation-seconds 15 \
                            -d "$T_DOM" -d "*.$T_DOM" \
                            --non-interactive --agree-tos --register-unsafely-without-email 2>&1 | tail -n 15
                        rm -f "$cred"
                    elif command -v certbot >/dev/null 2>&1; then
                        certbot certonly --nginx -d "$T_DOM" --non-interactive --agree-tos --register-unsafely-without-email 2>&1 | tail -n 15
                    else
                        echo "  ✖ certbot not installed."
                    fi
                fi
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            4)
                echo ""
                if [ -d /etc/letsencrypt/live ]; then
                    ls -la /etc/letsencrypt/live
                    python3 - "$df" << 'PYEOF'
import glob, json, os, sys
p = sys.argv[1]
data = json.load(open(p, encoding="utf-8"))
doms = data.get("domains") or []
existing = {(x.get("domain") if isinstance(x, dict) else x) for x in doms}
added = 0
for dpath in sorted(glob.glob("/etc/letsencrypt/live/*")):
    dname = os.path.basename(dpath)
    if os.path.isdir(dpath) and dname not in existing:
        doms.append({"domain": dname, "zone_id": "", "cf_token": "", "ssl_status": "imported"})
        existing.add(dname)
        added += 1
json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
print(f"  ✔ Imported {added} certificate domain(s).")
PYEOF
                else
                    echo "  No /etc/letsencrypt/live directory found."
                fi
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            5)
                echo ""
                read -rp "  ▶ Enter subdomain (e.g. panel.mediacover.shop): " SUB_DOM < /dev/tty
                SUB_DOM=$(echo "$SUB_DOM" | xargs)
                if [ -n "$SUB_DOM" ] && command -v certbot >/dev/null 2>&1; then
                    certbot certonly --standalone -d "$SUB_DOM" --non-interactive --agree-tos --register-unsafely-without-email 2>&1 | tail -n 12
                fi
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            6)
                echo ""
                read -rp "  ▶ Domain name to check/reload: " P_DOM < /dev/tty
                P_DOM=$(echo "$P_DOM" | xargs)
                local cert_dir="/etc/letsencrypt/live/$P_DOM"
                if [ -d "$cert_dir" ]; then
                    echo "  ✔ Certs present in $cert_dir (Expiry: $(_pg_cert_expiry_info "$P_DOM"))"
                    systemctl is-active --quiet nginx && systemctl reload nginx && echo "  ✔ Reloaded nginx."
                else
                    echo "  ✖ Not found: $cert_dir"
                fi
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            7)
                echo ""
                read -rp "  ▶ Zone ID: " ZID < /dev/tty
                read -rp "  ▶ CF API Token: " CFT < /dev/tty
                read -rp "  ▶ Record Type [A/CNAME]: " RTYPE < /dev/tty
                read -rp "  ▶ Record Name (e.g. sub or @): " RNAME < /dev/tty
                read -rp "  ▶ Content (IP or target): " RCONT < /dev/tty
                read -rp "  ▶ Proxied [true/false]: " RPROX < /dev/tty
                RPROX="${RPROX:-false}"
                curl -s -X POST "https://api.cloudflare.com/client/v4/zones/${ZID}/dns_records" \
                    -H "Authorization: Bearer ${CFT}" \
                    -H "Content-Type: application/json" \
                    --data "{\"type\":\"${RTYPE}\",\"name\":\"${RNAME}\",\"content\":\"${RCONT}\",\"proxied\":${RPROX}}" | jq -r '.success, .errors[0].message // "Created"'
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            0) break ;;
            *) ;;
        esac
    done
}
