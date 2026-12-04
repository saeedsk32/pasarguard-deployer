import os
import time
import json
import uuid
import subprocess
from flask import Blueprint, request, jsonify
from .core import DOMAINS_FILE, NODES_FILE, load_json, save_json, run_ssh

nodes_bp = Blueprint("nodes", __name__)
CACHE = {"status": {}, "vault": {}}
CACHE_TTL = 60

@nodes_bp.route("/api/node/<int:idx>/status")
def node_status(idx):
    force = request.args.get("force") == "1"
    now = time.time()
    if not force and idx in CACHE["status"] and now - CACHE["status"][idx]["ts"] < CACHE_TTL:
        return jsonify(CACHE["status"][idx]["data"])

    nodes = load_json(NODES_FILE, [])
    if idx < 0 or idx >= len(nodes):
        return jsonify({"ok": False}), 404

    n = nodes[idx]
    aport = n.get("api_port", 62051)
    bdom = n.get("base_domain", "")
    cmd = f"""
    export PATH=/usr/local/bin:$PATH
    echo "===CC==="
    sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null || echo "unknown"
    echo "===PORT==="
    ss -tlpn 2>/dev/null | grep -q {aport} && echo "ONLINE" || echo "STANDBY"
    echo "===XRAY==="
    pg-node 2>/dev/null | grep -A1 'Current Xray-core version:' | tail -n1 | tr -d ' \\r'
    echo "===CERT==="
    openssl x509 -in /var/lib/pg-node/certs/ssl_cert.pem 2>/dev/null || openssl x509 -in /var/lib/pg-node/certs/{bdom}/fullchain.pem 2>/dev/null || true
    """
    ok, out, _ = run_ssh(n, cmd, timeout=6)
    if not ok:
        return jsonify({"online": False, "bbr": "Unreachable", "xray": "Unreachable", "leaf_cert": ""})

    parts = out.split("===")
    cc, port_st, xray_v, cert_str = "unknown", "STANDBY", "Unknown", ""
    for i in range(len(parts)):
        if parts[i] == "CC" and i + 1 < len(parts): cc = parts[i + 1].strip()
        elif parts[i] == "PORT" and i + 1 < len(parts): port_st = parts[i + 1].strip()
        elif parts[i] == "XRAY" and i + 1 < len(parts): xray_v = parts[i + 1].strip()
        elif parts[i] == "CERT" and i + 1 < len(parts): cert_str = parts[i + 1].strip()

    res_data = {
        "online": port_st == "ONLINE",
        "bbr": f"Active ({cc})" if "bbr" in cc else cc,
        "xray": xray_v or "Unknown",
        "leaf_cert": cert_str
    }
    CACHE["status"][idx] = {"ts": now, "data": res_data}
    return jsonify(res_data)

@nodes_bp.route("/api/node/<int:idx>/vault")
def node_vault(idx):
    force = request.args.get("force") == "1"
    now = time.time()
    if not force and idx in CACHE["vault"] and now - CACHE["vault"][idx]["ts"] < CACHE_TTL * 2:
        return jsonify({"profiles": CACHE["vault"][idx]["data"]})

    nodes = load_json(NODES_FILE, [])
    if idx < 0 or idx >= len(nodes):
        return jsonify({"profiles": []}), 404

    n = nodes[idx]
    ok, files_out, _ = run_ssh(n, "find /var/lib/pg-node/certs -type f \\( -name 'fullchain.pem' -o -name 'self_cert.pem' \\) 2>/dev/null | sort", timeout=8)
    if not ok or not files_out:
        return jsonify({"profiles": []})

    _, active_hash, _ = run_ssh(n, "md5sum /var/lib/pg-node/certs/ssl_cert.pem 2>/dev/null | awk '{print $1}'", timeout=5)
    profiles = []
    for cf in files_out.splitlines():
        cf = cf.strip()
        if not cf:
            continue
        kf = os.path.join(os.path.dirname(cf), "self_key.pem" if "self_cert.pem" in cf else "privkey.pem")
        cmd = f"""
        echo "===HASH===" && md5sum "{cf}" 2>/dev/null | awk '{{print $1}}'
        echo "===SUBJ===" && openssl x509 -in "{cf}" -noout -subject 2>/dev/null | sed 's/subject=//;s/^[ \\t]*//'
        echo "===LEAF===" && openssl x509 -in "{cf}" 2>/dev/null
        echo "===FULL===" && cat "{cf}" 2>/dev/null
        echo "===KEY===" && cat "{kf}" 2>/dev/null
        """
        ok_p, p_out, _ = run_ssh(n, cmd, timeout=8)
        if not ok_p:
            continue
        segs = p_out.split("===")
        chash = subj = leaf = full = priv = ""
        for i in range(len(segs)):
            if segs[i] == "HASH" and i + 1 < len(segs): chash = segs[i + 1].strip()
            elif segs[i] == "SUBJ" and i + 1 < len(segs): subj = segs[i + 1].strip()
            elif segs[i] == "LEAF" and i + 1 < len(segs): leaf = segs[i + 1].strip()
            elif segs[i] == "FULL" and i + 1 < len(segs): full = segs[i + 1].strip()
            elif segs[i] == "KEY" and i + 1 < len(segs): priv = segs[i + 1].strip()

        profiles.append({
            "cert_path": cf,
            "key_path": kf,
            "subject": subj,
            "levels": full.count("BEGIN CERTIFICATE") or 1,
            "active": bool(active_hash and chash == active_hash),
            "leaf_cert": leaf,
            "fullchain": full,
            "privkey": priv
        })

    CACHE["vault"][idx] = {"ts": now, "data": profiles}
    return jsonify({"profiles": profiles})

@nodes_bp.route("/api/node/deploy", methods=["POST"])
def deploy_node_web():
    domains = load_json(DOMAINS_FILE, [])
    nodes = load_json(NODES_FILE, [])
    data = request.json or {}

    base_domain = data.get("domain")
    dom_obj = next((d for d in domains if d.get("domain") == base_domain), None)
    if not dom_obj:
        return jsonify({"ok": False, "message": "Selected domain profile not found."})

    node_host = data.get("hostname", "node1").strip()
    node_ip = data.get("ip", "").strip()
    ssh_port = str(data.get("ssh_port", "22")).strip()
    ssh_user = data.get("ssh_user", "root").strip()
    ssh_pass = data.get("ssh_pass", "")
    node_port = str(data.get("service_port", "62050")).strip()
    api_port = str(data.get("api_port", "62051")).strip()
    proto_str = data.get("protocol", "grpc")
    proto_flag = "--use-rest" if proto_str == "rest" else "--use-grpc"

    if not node_ip or not ssh_pass:
        return jsonify({"ok": False, "message": "IP and SSH password are required."})

    temp_node = {"ip": node_ip, "ssh_port": ssh_port, "ssh_user": ssh_user, "ssh_pass": ssh_pass}
    ok_ssh, _, err_ssh = run_ssh(temp_node, "echo ok", timeout=8)
    if not ok_ssh:
        return jsonify({"ok": False, "message": f"SSH connection failed: {err_ssh}"})

    cf_token, zone_id = dom_obj["token"], dom_obj["zone_id"]
    fqdn = f"{node_host}.{base_domain}"
    rec_type = "AAAA" if ":" in node_ip else "A"

    res = subprocess.run(
        ["curl", "-s", "-X", "GET", f"https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records?name={fqdn}&type={rec_type}&content={node_ip}",
         "-H", f"Authorization: Bearer {cf_token}", "-H", "Content-Type: application/json"],
        capture_output=True, text=True
    )
    rec_id = ""
    try:
        items = json.loads(res.stdout).get("result", [])
        if items:
            rec_id = items[0].get("id", "")
    except Exception:
        pass

    payload = json.dumps({"type": rec_type, "name": fqdn, "content": node_ip, "ttl": 1, "proxied": False, "comment": f"PG-Node: {node_host}"})
    if rec_id:
        subprocess.run(["curl", "-s", "-X", "PUT", f"https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records/{rec_id}", "-H", f"Authorization: Bearer {cf_token}", "-H", "Content-Type: application/json", "--data", payload], capture_output=True)
    else:
        subprocess.run(["curl", "-s", "-X", "POST", f"https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records", "-H", f"Authorization: Bearer {cf_token}", "-H", "Content-Type: application/json", "--data", payload], capture_output=True)

    run_ssh(temp_node, f"hostnamectl set-hostname '{node_host}' || true; ufw allow {node_port}/tcp; ufw allow {api_port}/tcp; ufw allow 22/tcp; ufw --force enable || true", timeout=15)

    gen_key = str(uuid.uuid4())
    install_cmd = f"echo -e 'y\\ny' | pg-node uninstall 2>/dev/null || true; docker rm -f node 2>/dev/null || true; curl -sL https://github.com/PasarGuard/scripts/raw/main/pg-node.sh -o /tmp/pg-node.sh && chmod +x /tmp/pg-node.sh && /tmp/pg-node.sh install {proto_flag} --service-port {node_port} --api-port {api_port} --api-key {gen_key} -y; pg-node core-update --version latest -y 2>/dev/null || true"
    run_ssh(temp_node, install_cmd, timeout=120)

    l_cert = f"/etc/letsencrypt/live/{base_domain}/fullchain.pem"
    l_key = f"/etc/letsencrypt/live/{base_domain}/privkey.pem"
    if os.path.exists(l_cert) and os.path.exists(l_key):
        run_ssh(temp_node, f"mkdir -p /var/lib/pg-node/certs/{base_domain}", timeout=10)
        scp_base = ["sshpass", "-p", ssh_pass, "scp", "-P", ssh_port, "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"]
        subprocess.run(scp_base + [l_cert, f"{ssh_user}@{node_ip}:/var/lib/pg-node/certs/{base_domain}/fullchain.pem"], capture_output=True)
        subprocess.run(scp_base + [l_key, f"{ssh_user}@{node_ip}:/var/lib/pg-node/certs/{base_domain}/privkey.pem"], capture_output=True)
        run_ssh(temp_node, f"cp -f /var/lib/pg-node/certs/{base_domain}/fullchain.pem /var/lib/pg-node/certs/ssl_cert.pem; cp -f /var/lib/pg-node/certs/{base_domain}/privkey.pem /var/lib/pg-node/certs/ssl_key.pem; systemctl restart pg-node-service 2>/dev/null || docker restart node 2>/dev/null || true", timeout=15)

    nodes.append({
        "hostname": node_host,
        "ip": node_ip,
        "address": fqdn,
        "service_port": int(node_port),
        "api_port": int(api_port),
        "protocol": proto_str,
        "api_token": gen_key,
        "base_domain": base_domain,
        "ssh_pass": ssh_pass,
        "ssh_port": int(ssh_port),
        "ssh_user": ssh_user,
        "dns_records": [f"{fqdn} ({node_ip})"],
        "ssl_domains": [base_domain]
    })
    save_json(NODES_FILE, nodes)
    return jsonify({"ok": True, "message": "Node successfully deployed and attached!"})

@nodes_bp.route("/api/node/<int:idx>/action", methods=["POST"])
def node_action(idx):
    nodes = load_json(NODES_FILE, [])
    domains = load_json(DOMAINS_FILE, [])
    if idx < 0 or idx >= len(nodes):
        return jsonify({"ok": False, "message": "Invalid node index"}), 404

    n = nodes[idx]
    act = (request.json or {}).get("action")
    CACHE["status"].pop(idx, None)
    CACHE["vault"].pop(idx, None)

    if act == "restart":
        ok, _, _ = run_ssh(n, "export PATH=/usr/local/bin:$PATH; pg-node restart -y 2>/dev/null || docker restart node 2>/dev/null || true")
        return jsonify({"ok": ok, "message": "Node service restarted"})
    elif act == "update_xray":
        ok, _, _ = run_ssh(n, "export PATH=/usr/local/bin:$PATH; pg-node core-update --version latest -y 2>/dev/null || true", timeout=35)
        return jsonify({"ok": ok, "message": "Xray-core updated to latest version"})
    elif act == "bbr_toggle":
        _, cc, _ = run_ssh(n, "sysctl -n net.ipv4.tcp_congestion_control")
        if "bbr" in cc:
            run_ssh(n, "echo 'net.core.default_qdisc=pfifo_fast' > /etc/sysctl.d/99-bbr.conf; echo 'net.ipv4.tcp_congestion_control=cubic' >> /etc/sysctl.d/99-bbr.conf; sysctl --system >/dev/null 2>&1")
            return jsonify({"ok": True, "message": "TCP BBR disabled (reverted to cubic)"})
        run_ssh(n, "modprobe tcp_bbr 2>/dev/null || true; echo 'net.core.default_qdisc=fq' > /etc/sysctl.d/99-bbr.conf; echo 'net.ipv4.tcp_congestion_control=bbr' >> /etc/sysctl.d/99-bbr.conf; sysctl --system >/dev/null 2>&1")
        return jsonify({"ok": True, "message": "TCP BBR enabled (fq + bbr)"})
    elif act == "purge_node":
        sport = n.get("service_port", 62050)
        run_ssh(n, f"export PATH=/usr/local/bin:$PATH; echo -e 'y\\ny' | pg-node uninstall 2>/dev/null || true; docker rm -f node 2>/dev/null || true; systemctl stop pg-node pg-node-service 2>/dev/null || true; rm -rf /opt/pg-node /var/lib/pg-node /usr/local/bin/pg-node /usr/bin/pg-node /etc/systemd/system/pg-node*.service; ufw delete allow {sport}/tcp 2>/dev/null || true", timeout=20)
        bdom = n.get("base_domain")
        dom_obj = next((d for d in domains if d.get("domain") == bdom), None)
        if dom_obj:
            zid, tok = dom_obj["zone_id"], dom_obj["token"]
            for rec_entry in n.get("dns_records", []):
                fqdn = rec_entry.split()[0].strip()
                res = subprocess.run(["curl", "-s", "-X", "GET", f"https://api.cloudflare.com/client/v4/zones/{zid}/dns_records?name={fqdn}", "-H", f"Authorization: Bearer {tok}", "-H", "Content-Type: application/json"], capture_output=True, text=True)
                try:
                    for it in json.loads(res.stdout).get("result", []):
                        rid = it.get("id")
                        if rid:
                            subprocess.run(["curl", "-s", "-X", "DELETE", f"https://api.cloudflare.com/client/v4/zones/{zid}/dns_records/{rid}", "-H", f"Authorization: Bearer {tok}", "-H", "Content-Type: application/json"], capture_output=True)
                except Exception:
                    pass
        nodes.pop(idx)
        save_json(NODES_FILE, nodes)
        return jsonify({"ok": True, "message": "Node uninstalled and DNS records purged"})

    return jsonify({"ok": False, "message": "Unknown action"})
