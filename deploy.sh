#!/bin/bash

# ==============================================================================
# PasarGuard Multi-Node Auto-Deployer (Modular Architecture)
# Developed by Saeed SK (@saeedsk32)
# ==============================================================================

APP_DIR="/root/pasarguard-deployer"
DOMAINS_FILE="$APP_DIR/domains.json"
NODES_FILE="$APP_DIR/nodes.json"
PRESETS_FILE="$APP_DIR/dns_presets.json"
BACKUP_DIR="$APP_DIR/backups"
LOG_FILE="$APP_DIR/deployer.log"

RST="\e[0m"
BOLD="\e[1m"
DIM="\e[2m"
C_RED="\e[38;5;196m"
C_GREEN="\e[38;5;48m"
C_YELLOW="\e[38;5;220m"
C_BLUE="\e[38;5;39m"
C_PURPLE="\e[38;5;141m"
C_CYAN="\e[38;5;51m"
C_WHITE="\e[38;5;255m"
C_GRAY="\e[38;5;244m"

ui_banner() {
    clear 2>/dev/null || true
    echo -e "${C_CYAN}╭────────────────────────────────────────────────────────────────────────╮${RST}"
    echo -e "${C_CYAN}│${RST}  ${BOLD}${C_BLUE}██████╗  ██████╗${RST} ${BOLD}${C_PURPLE}██████╗ ███████╗██████╗ ██╗      ██████╗ ██╗   ██╗${RST}   ${C_CYAN}│${RST}"
    echo -e "${C_CYAN}│${RST}  ${BOLD}${C_BLUE}██╔══██╗██╔════╝${RST} ${BOLD}${C_PURPLE}██╔══██╗██╔════╝██╔══██╗██║     ██╔═══██╗╚██╗ ██╔╝${RST}   ${C_CYAN}│${RST}"
    echo -e "${C_CYAN}│${RST}  ${BOLD}${C_BLUE}██████╔╝██║  ███╗${RST}${BOLD}${C_PURPLE}██║  ██║█████╗  ██████╔╝██║     ██║   ██║ ╚████╔╝ ${RST}   ${C_CYAN}│${RST}"
    echo -e "${C_CYAN}│${RST}  ${BOLD}${C_BLUE}██╔═══╝ ██║   ██║${RST}${BOLD}${C_PURPLE}██║  ██║██╔══╝  ██╔═══╝ ██║     ██║   ██║  ╚██╔╝  ${RST}   ${C_CYAN}│${RST}"
    echo -e "${C_CYAN}│${RST}  ${BOLD}${C_BLUE}██║     ╚██████╔╝${RST}${BOLD}${C_PURPLE}██████╔╝███████╗██║     ███████╗╚██████╔╝   ██║   ${RST}   ${C_CYAN}│${RST}"
    echo -e "${C_CYAN}│${RST}  ${DIM}Automated DevOps by Saeed SK (@saeedsk32) v1.0 (Modular)${RST}           ${C_CYAN}│${RST}"
    echo -e "${C_CYAN}╰────────────────────────────────────────────────────────────────────────╯${RST}"
}

ui_sub_banner() {
    clear 2>/dev/null || true
    echo -e "${C_CYAN}┌────────────────────────────────────────────────────────────────────────┐${RST}"
    echo -e "${C_CYAN}│${RST} ${BOLD}${C_BLUE}PasarGuard Deployer${RST} ${C_GRAY}│ By Saeed SK (@saeedsk32) │${RST} ${C_GREEN}Active${RST}                     ${C_CYAN}│${RST}"
    echo -e "${C_CYAN}└────────────────────────────────────────────────────────────────────────┘${RST}"
}

log() {
    local level="$1"
    local message="$2"
    local timestamp
    timestamp="$(date '+%Y-%m-%d %H:%M:%S')"
    echo -e "[$timestamp] [$level] $message" >> "$LOG_FILE"
    case "$level" in
        INFO)  echo -e "  ${C_BLUE}ℹ${RST} ${C_WHITE}$message${RST}" ;;
        OK)    echo -e "  ${C_GREEN}✔${RST} ${BOLD}${C_WHITE}$message${RST}" ;;
        WARN)  echo -e "  ${C_YELLOW}⚠${RST} ${C_YELLOW}$message${RST}" ;;
        ERROR) echo -e "  ${C_RED}✖${RST} ${BOLD}${C_RED}$message${RST}" ;;
    esac
}

init_db() {
    mkdir -p "$APP_DIR" "$BACKUP_DIR" "modules"
    [ ! -f "$DOMAINS_FILE" ] && echo '[]' > "$DOMAINS_FILE"
    [ ! -f "$NODES_FILE" ] && echo '[]' > "$NODES_FILE"
    if [ ! -f "$PRESETS_FILE" ] || [ "$(cat "$PRESETS_FILE" 2>/dev/null)" == "{}" ]; then
        echo '{"pool_main": ["pool1-1"]}' > "$PRESETS_FILE"
    fi
    touch "$LOG_FILE"
}

get_domains_count() {
    jq '. | length' "$DOMAINS_FILE" 2>/dev/null || echo 0
}

list_domain_profiles() {
    local count; count=$(get_domains_count)
    if [ "$count" -eq 0 ]; then
        echo -e "  ${C_YELLOW}No domain profiles registered yet.${RST}"
        return 1
    fi
    echo -e "\n  ${BOLD}${C_CYAN}Registered Cloudflare Domains:${RST}"
    local i=0
    while IFS= read -r row; do
        ((i++))
        local d z
        d=$(echo "$row" | jq -r '.domain')
        z=$(echo "$row" | jq -r '.zone_id')
        echo -e "    ${C_PURPLE}[$i]${RST} ${BOLD}$d${RST} ${C_GRAY}(Zone: $z)${RST}"
    done < <(jq -c '.[]' "$DOMAINS_FILE" 2>/dev/null)
    return 0
}

upsert_cloudflare_dns() {
    local zid="$1" tok="$2" name="$3" ip="$4" comment="$5"
    local type="A"
    [[ "$ip" == *:* ]] && type="AAAA"

    local rec_id
    rec_id=$(curl -s -X GET "https://api.cloudflare.com/client/v4/zones/$zid/dns_records?name=$name&type=$type&content=$ip" \
         -H "Authorization: Bearer $tok" -H "Content-Type: application/json" | jq -r '.result[0].id // empty' 2>/dev/null)

    if [ -n "$rec_id" ]; then
        curl -s -X PUT "https://api.cloudflare.com/client/v4/zones/$zid/dns_records/$rec_id" \
             -H "Authorization: Bearer $tok" -H "Content-Type: application/json" \
             --data "{\"type\":\"$type\",\"name\":\"$name\",\"content\":\"$ip\",\"ttl\":1,\"proxied\":false,\"comment\":\"$comment\"}" >/dev/null
        log OK "DNS Record Verified: $name -> $ip"
    else
        curl -s -X POST "https://api.cloudflare.com/client/v4/zones/$zid/dns_records" \
             -H "Authorization: Bearer $tok" -H "Content-Type: application/json" \
             --data "{\"type\":\"$type\",\"name\":\"$name\",\"content\":\"$ip\",\"ttl\":1,\"proxied\":false,\"comment\":\"$comment\"}" >/dev/null
        log OK "Created DNS Record: $name -> $ip [$comment]"
    fi
}

delete_cloudflare_dns_record() {
    local zid="$1" tok="$2" full_entry="$3"
    local name
    name=$(echo "$full_entry" | awk '{print $1}' | tr -d ' ')
    local ip
    ip=$(echo "$full_entry" | sed -n 's/.*(\(.*\)).*/\1/p' | tr -d ' ')

    [ -z "$name" ] && return

    local api_res
    api_res=$(curl -s -X GET "https://api.cloudflare.com/client/v4/zones/$zid/dns_records?name=$name" \
         -H "Authorization: Bearer $tok" -H "Content-Type: application/json" 2>/dev/null)

    local count
    count=$(echo "$api_res" | jq -r '.result | length' 2>/dev/null || echo 0)

    if [ "$count" -gt 0 ]; then
        local deleted=0
        while IFS= read -r rec; do
            local rid rcontent
            rid=$(echo "$rec" | jq -r '.id')
            rcontent=$(echo "$rec" | jq -r '.content')

            if [ -z "$ip" ] || [ "$rcontent" == "$ip" ]; then
                local del_stat
                del_stat=$(curl -s -X DELETE "https://api.cloudflare.com/client/v4/zones/$zid/dns_records/$rid" \
                     -H "Authorization: Bearer $tok" -H "Content-Type: application/json" | jq -r '.success // false' 2>/dev/null)
                if [ "$del_stat" == "true" ]; then
                    log OK "Cloudflare record purged: $name -> $rcontent"
                    deleted=1
                fi
            fi
        done < <(echo "$api_res" | jq -c '.result[]' 2>/dev/null)
    fi
}

# --- Source Modular Components ---
if [ -f "$APP_DIR/modules/01-nodes.sh" ]; then
    source "$APP_DIR/modules/01-nodes.sh"
else
    echo -e "${C_RED}Error: modules/01-nodes.sh not found!${RST}"
    exit 1
fi

init_db
sudo apt-get install -qq -y jq sshpass curl tar certbot python3 >/dev/null 2>&1

while true; do
    ui_banner
    active_nodes_count=$(jq '. | length' "$NODES_FILE" 2>/dev/null || echo 0)
    active_domains_count=$(jq '. | length' "$DOMAINS_FILE" 2>/dev/null || echo 0)

    echo -e "  ${DIM}System Status:${RST} ${C_GREEN}Active${RST}  │  ${DIM}Nodes Registered:${RST} ${BOLD}$active_nodes_count${RST}  │  ${DIM}Domains Loaded:${RST} ${BOLD}$active_domains_count${RST}\n"
    echo -e "  ${BOLD}${C_CYAN}[1] 🚀 Node Management Center${RST}      Deploy, 1-Click Migrate, Inbounds, Xray"
    echo -e "  ${BOLD}${C_CYAN}[2] 🌐 Domains & SSL Manager${RST}       Certbot, Wildcards, Multi-SSL Sync"
    echo -e "  ${BOLD}${C_CYAN}[3] ⚡ Cloudflare DNS Center${RST}       Clean IPs Table, Presets Templates"
    echo -e "  ${BOLD}${C_CYAN}[4] 💾 Backup & Restore Center${RST}     1-Click Download Link & Recovery"
    echo -e "  ${BOLD}${C_CYAN}[5] 📋 Diagnostics & Log Trace${RST}     View Live Operations History"
    echo -e "  ${BOLD}${C_GREEN}[6] 🌐 Web Dashboard Manager${RST}       1-Click Copy UI, Start/Stop & HTTPS"
    echo -e "  ${BOLD}${C_GRAY}[0] 🚪 Exit${RST}"
    echo -e "\n${C_CYAN}────────────────────────────────────────────────────────────────────────${RST}"
    read -rp "$(echo -e "  ${C_PURPLE}▶ Select Module [0-6]: ${RST}")" MAIN_CHOICE < /dev/tty

    case "$MAIN_CHOICE" in
        1) node_management_menu ;;
        2) 
            # در صورت نیاز می‌توانید ماژول دامنه‌ها را هم بعداً به پوشه modules منتقل کنید
            echo -e "  ${C_YELLOW}Domains Manager menu (Can be modularized next)${RST}"
            read -rp "Press [ENTER]..." < /dev/tty
            ;;
        3) echo -e "  ${C_YELLOW}DNS Center${RST}"; read -rp "Press [ENTER]..." < /dev/tty ;;
        4) echo -e "  ${C_YELLOW}Backup Center${RST}"; read -rp "Press [ENTER]..." < /dev/tty ;;
        5) echo -e "  ${C_YELLOW}Logs${RST}"; read -rp "Press [ENTER]..." < /dev/tty ;;
        6) echo -e "  ${C_YELLOW}Web Dashboard${RST}"; read -rp "Press [ENTER]..." < /dev/tty ;;
        0) echo -e "\n  ${C_GREEN}Goodbye!${RST}\n"; exit 0 ;;
        *) ;;
    esac
done
