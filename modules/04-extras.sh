#!/bin/bash

_pg_get_web_port() {
    local conf="$APP_DIR/web_config.json"
    if [ -f "$conf" ] && command -v jq >/dev/null 2>&1; then
        jq -r ".port // 5050" "$conf" 2>/dev/null
    else
        echo "5050"
    fi
}

_pg_get_server_ip() {
    local ip
    ip=$(curl -4 -s --max-time 2 ifconfig.me 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}')
    echo "${ip:-127.0.0.1}"
}

_pg_list_backups_sorted() {
    local b_dir="$1"
    mapfile -t B_LIST < <(ls -1t "$b_dir"/*.tar.gz 2>/dev/null)
    if [ "${#B_LIST[@]}" -eq 0 ]; then
        echo -e "  ${C_YELLOW}No backups found in $b_dir.${RST}"
        return 1
    fi
    local i=1
    for f in "${B_LIST[@]}"; do
        local ts size
        ts=$(date -r "$f" '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo "N/A")
        size=$(du -h "$f" 2>/dev/null | awk '{print $1}')
        echo "  [$i] $(basename "$f")  |  $ts  |  $size"
        ((i++))
    done
    return 0
}

_pg_resolve_targets() {
    local expr="$1"
    SEL_FILES=()
    local count="${#B_LIST[@]}"
    [ "$count" -eq 0 ] && return 1

    local norm
    norm=$(echo "$expr" | tr '[:upper:]' '[:lower:]' | xargs)

    case "$norm" in
        old|oldest)
            SEL_FILES+=("${B_LIST[$((count - 1))]}")
            ;;
        new|latest|newest)
            SEL_FILES+=("${B_LIST[0]}")
            ;;
        *)
            for tok in $norm; do
                if [[ "$tok" =~ ^[0-9]+$ ]] && [ "$tok" -ge 1 ] && [ "$tok" -le "$count" ]; then
                    local cand="${B_LIST[$((tok - 1))]}"
                    local already=0
                    for ex in "${SEL_FILES[@]}"; do
                        [ "$ex" = "$cand" ] && already=1 && break
                    done
                    [ "$already" -eq 0 ] && SEL_FILES+=("$cand")
                fi
            done
            ;;
    esac

    [ "${#SEL_FILES[@]}" -gt 0 ]
}

backup_restore_center() {
    local B_DIR="${BACKUP_DIR:-$APP_DIR/backups}"
    local DL_DIR="$B_DIR/downloads"
    mkdir -p "$B_DIR" "$DL_DIR"

    while true; do
        ui_sub_banner
        echo -e "  ${BOLD}${C_CYAN}MODULE 4: BACKUP & RESTORE CENTER${RST}"
        echo -e "  ${C_GRAY}Sorted newest -> oldest | Instant loop without manual refresh${RST}\n"
        echo -e "  ${C_CYAN}[1]${RST} Create Backup & Download Link"
        echo -e "  ${C_CYAN}[2]${RST} Restore Backup (Select Archive)"
        echo -e "  ${C_CYAN}[3]${RST} Manage Backups (Download / Delete / Rename)"
        echo -e "  ${C_GRAY}[0]${RST} Back to Main Dashboard"
        read -rp "$(echo -e "\n  ${C_PURPLE}▶ Select Option [0-3]: ${RST}")" BC_OPT < /dev/tty

        case "$BC_OPT" in
            1)
                local b_name="pg_deploy_backup_$(date +%Y%m%d_%H%M%S).tar.gz"
                local b_path="$B_DIR/$b_name"
                tar -czf "$b_path" -C "$APP_DIR" domains.json nodes.json dns_presets.json web_config.json 2>/dev/null
                cp -f "$b_path" "$DL_DIR/$b_name" 2>/dev/null
                local srv_ip w_port
                srv_ip=$(_pg_get_server_ip)
                w_port=$(_pg_get_web_port)
                echo -e "\n  ${C_GREEN}✔ Backup created:${RST} $b_path"
                echo -e "  ${C_CYAN}▶ Download URL:${RST}  http://${srv_ip}:${w_port}/api/backups/download/${b_name}"
                echo -e "  ${C_CYAN}▶ Exported Copy:${RST} $DL_DIR/$b_name"
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            2)
                echo ""
                if _pg_list_backups_sorted "$B_DIR"; then
                    read -rp $'\n  ▶ Select backup number or full path to restore: ' R_IN < /dev/tty
                    local R_PATH=""
                    if [[ "$R_IN" =~ ^[0-9]+$ ]] && [ "$R_IN" -ge 1 ] && [ "$R_IN" -le "${#B_LIST[@]}" ]; then
                        R_PATH="${B_LIST[$((R_IN - 1))]}"
                    else
                        R_PATH="$R_IN"
                    fi
                    if [ -f "$R_PATH" ]; then
                        tar -xzf "$R_PATH" -C "$APP_DIR" 2>/dev/null
                        echo -e "  ${C_GREEN}✔ Restored from:${RST} $(basename "$R_PATH")"
                    else
                        echo -e "  ${C_RED}✖ Backup file not found.${RST}"
                    fi
                fi
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            3)
                echo ""
                echo -e "  ${BOLD}${C_CYAN}Select Action:${RST} [1] Download  |  [2] Delete  |  [3] Rename"
                read -rp "  ▶ Action [1-3]: " ACT_IN < /dev/tty
                echo ""
                if ! _pg_list_backups_sorted "$B_DIR"; then
                    read -rp "Press [ENTER] to continue..." < /dev/tty
                    continue
                fi

                case "$ACT_IN" in
                    1|download|dl)
                        echo -e "\n  ${C_GRAY}Select number(s) (e.g. 1 2), 'new' (latest), or 'old' (oldest):${RST}"
                        read -rp "  ▶ Target: " T_IN < /dev/tty
                        if _pg_resolve_targets "$T_IN"; then
                            local srv_ip w_port
                            srv_ip=$(_pg_get_server_ip)
                            w_port=$(_pg_get_web_port)
                            if [ "${#SEL_FILES[@]}" -eq 1 ]; then
                                local bn
                                bn=$(basename "${SEL_FILES[0]}")
                                cp -f "${SEL_FILES[0]}" "$DL_DIR/$bn"
                                echo -e "\n  ${C_GREEN}✔ Ready:${RST} $DL_DIR/$bn"
                                echo -e "  ${C_CYAN}▶ Download URL:${RST} http://${srv_ip}:${w_port}/api/backups/download/${bn}"
                            else
                                local bundle_name="pg_backups_selected_$(date +%Y%m%d_%H%M%S).tar.gz"
                                local bundle_path="$DL_DIR/$bundle_name"
                                local tar_args=()
                                for sf in "${SEL_FILES[@]}"; do
                                    tar_args+=("-C" "$B_DIR" "$(basename "$sf")")
                                done
                                tar -czf "$bundle_path" "${tar_args[@]}" 2>/dev/null
                                echo -e "\n  ${C_GREEN}✔ Bundled ${#SEL_FILES[@]} files:${RST} $bundle_path"
                                echo -e "  ${C_CYAN}▶ Download URL:${RST} http://${srv_ip}:${w_port}/api/backups/download/${bundle_name}"
                            fi
                        else
                            echo -e "\n  ${C_YELLOW}No valid backup selected.${RST}"
                        fi
                        ;;
                    2|delete|del|rm)
                        echo -e "\n  ${C_GRAY}Select number(s) (e.g. 1 2), 'new' (latest), or 'old' (oldest):${RST}"
                        read -rp "  ▶ Target to delete: " T_IN < /dev/tty
                        if _pg_resolve_targets "$T_IN"; then
                            for sf in "${SEL_FILES[@]}"; do
                                rm -f "$sf"
                                echo -e "  ${C_GREEN}✔ Deleted:${RST} $(basename "$sf")"
                            done
                        else
                            echo -e "\n  ${C_YELLOW}No valid backup selected.${RST}"
                        fi
                        ;;
                    3|rename|ren|mv)
                        echo -e "\n  ${C_GRAY}Select one backup by number, 'new', or 'old':${RST}"
                        read -rp "  ▶ Target file: " T_IN < /dev/tty
                        if _pg_resolve_targets "$T_IN"; then
                            local src_file="${SEL_FILES[0]}"
                            read -rp "  ▶ New name (without or with .tar.gz): " NEW_NAME < /dev/tty
                            NEW_NAME=$(basename "$(echo "$NEW_NAME" | xargs)")
                            if [ -n "$NEW_NAME" ]; then
                                [[ "$NEW_NAME" != *.tar.gz ]] && NEW_NAME="${NEW_NAME}.tar.gz"
                                local dst_file="$B_DIR/$NEW_NAME"
                                mv -f "$src_file" "$dst_file"
                                echo -e "  ${C_GREEN}✔ Renamed to:${RST} $(basename "$dst_file")"
                            else
                                echo -e "  ${C_YELLOW}Name cannot be empty.${RST}"
                            fi
                        else
                            echo -e "\n  ${C_YELLOW}No valid backup selected.${RST}"
                        fi
                        ;;
                    *)
                        echo -e "  ${C_YELLOW}Invalid action.${RST}"
                        ;;
                esac
                read -rp "Press [ENTER] to continue..." < /dev/tty
                ;;
            0) break ;;
            *) ;;
        esac
    done
}

view_logs() {
    ui_sub_banner
    echo -e "  ${BOLD}${C_CYAN}MODULE 5: DIAGNOSTICS & OPERATION LOG TRACE${RST}\n"
    if [ -f "$LOG_FILE" ]; then
        tail -n 30 "$LOG_FILE"
    else
        echo -e "  ${C_YELLOW}No logs found yet.${RST}"
    fi
    read -rp "  Press [ENTER] to return..." < /dev/tty
}
