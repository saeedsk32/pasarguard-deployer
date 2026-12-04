#!/bin/bash
WEB_CONF_FILE="$APP_DIR/web_config.json"
WEB_SERVICE_NAME="pg-deploy-web"
WEB_SERVICE_FILE="/etc/systemd/system/${WEB_SERVICE_NAME}.service"

init_web_config() {
    if [ ! -f "$WEB_CONF_FILE" ] || ! jq -e '.secret_path' "$WEB_CONF_FILE" >/dev/null 2>&1; then
        local sp
        sp=$(python3 -c "import secrets; print(secrets.token_urlsafe(16))")
        cat << CFG > "$WEB_CONF_FILE"
{
  "port": 5050,
  "secret_path": "$sp"
}
CFG
    fi
}

ensure_web_systemd_service() {
    cat << EOF > "$WEB_SERVICE_FILE"
[Unit]
Description=PasarGuard Deployer Web Dashboard
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=$APP_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $APP_DIR/web_panel.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload >/dev/null 2>&1
}

web_dashboard_menu() {
    init_web_config
    ensure_web_systemd_service

    while true; do
        ui_sub_banner
        echo -e "  ${BOLD}${C_CYAN}MODULE 6: WEB DASHBOARD MANAGER (SIMPLE HTTP + SECRET LINK)${RST}\n"

        local w_port w_path w_status srv_ip
        w_port=$(jq -r '.port // 5050' "$WEB_CONF_FILE" 2>/dev/null)
        w_path=$(jq -r '.secret_path // ""' "$WEB_CONF_FILE" 2>/dev/null)
        srv_ip=$(curl -s4 --max-time 2 ifconfig.me 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}')

        if systemctl is-active --quiet "$WEB_SERVICE_NAME"; then
            w_status="${C_GREEN}● Running (Active)${RST}"
        else
            w_status="${C_RED}○ Stopped${RST}"
        fi

        echo -e "  ${C_GREEN}┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RST}"
        echo -e "  ${C_GREEN}┃${RST}  Service Status : $w_status"
        echo -e "  ${C_GREEN}┃${RST}  Access Link    : ${BOLD}${C_CYAN}http://${srv_ip}:${w_port}/${w_path}${RST}"
        echo -e "  ${C_GREEN}┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RST}\n"

        echo -e "    ${C_GREEN}[1]${RST} ▶️  Start / Restart Web Panel"
        echo -e "    ${C_RED}[2]${RST} ⏹️  Stop Web Panel"
        echo -e "    ${C_CYAN}[3]${RST} 🔌 Change Port"
        echo -e "    ${C_PURPLE}[4]${RST} 🔄 Generate New Secret Link"
        echo -e "    ${C_GRAY}[0]${RST} 🔙 Back to Main Menu"

        read -rp "$(echo -e "\n  ${C_PURPLE}▶ Select Option [0-4]: ${RST}")" W_OPT < /dev/tty
        case "$W_OPT" in
            1)
                ensure_web_systemd_service
                ufw allow "$w_port"/tcp >/dev/null 2>&1 || true
                systemctl enable --now "$WEB_SERVICE_NAME" >/dev/null 2>&1
                systemctl restart "$WEB_SERVICE_NAME"
                log OK "Web Panel started on port $w_port"
                read -rp "  Press [ENTER] to continue..." < /dev/tty
                ;;
            2)
                systemctl stop "$WEB_SERVICE_NAME" >/dev/null 2>&1 || true
                log OK "Web Panel stopped."
                read -rp "  Press [ENTER] to continue..." < /dev/tty
                ;;
            3)
                read -rp "  ▶ Enter Web Port [$w_port]: " NP < /dev/tty
                NP=${NP:-$w_port}
                local tmp_w; tmp_w=$(mktemp)
                jq --arg p "$NP" '.port = ($p|tonumber)' "$WEB_CONF_FILE" > "$tmp_w" && mv "$tmp_w" "$WEB_CONF_FILE"
                ufw allow "$NP"/tcp >/dev/null 2>&1 || true
                systemctl restart "$WEB_SERVICE_NAME" >/dev/null 2>&1 || true
                log OK "Port updated to $NP."
                read -rp "  Press [ENTER] to continue..." < /dev/tty
                ;;
            4)
                local new_sp; new_sp=$(python3 -c "import secrets; print(secrets.token_urlsafe(16))")
                local tmp_s; tmp_s=$(mktemp)
                jq --arg sp "$new_sp" '.secret_path = $sp' "$WEB_CONF_FILE" > "$tmp_s" && mv "$tmp_s" "$WEB_CONF_FILE"
                log OK "New secret link generated."
                read -rp "  Press [ENTER] to continue..." < /dev/tty
                ;;
            0) break ;;
            *) ;;
        esac
    done
}
