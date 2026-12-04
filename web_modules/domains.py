import os
import json
import subprocess
from flask import Blueprint, request, jsonify
from .core import DOMAINS_FILE, load_json, save_json

domains_bp = Blueprint("domains", __name__)

def _cert_status(domain):
    cert_path = f"/etc/letsencrypt/live/{domain}/fullchain.pem"
    exists = os.path.exists(cert_path)
    is_wild = False
    if exists:
        try:
            out = subprocess.check_output(
                ["openssl", "x509", "-in", cert_path, "-noout", "-text"],
                text=True, stderr=subprocess.DEVNULL
            )
            is_wild = "*" in out
        except Exception:
            pass
    return {"has_cert": exists, "wildcard": is_wild}

@domains_bp.route("/api/domains", methods=["GET"])
def list_domains():
    items = load_json(DOMAINS_FILE, [])
    result = []
    for d in items:
        dom = d.get("domain", "")
        st = _cert_status(dom)
        result.append({
            "domain": dom,
            "zone_id": d.get("zone_id", "None"),
            "has_token": bool(d.get("token") and d.get("token") != "None"),
            "has_cert": st["has_cert"],
            "wildcard": st["wildcard"]
        })
    return jsonify({"ok": True, "domains": result})

@domains_bp.route("/api/domains/add", methods=["POST"])
def add_domain():
    data = request.json or {}
    dom = (data.get("domain") or "").strip()
    tok = (data.get("token") or "None").strip() or "None"
    zid = (data.get("zone_id") or "None").strip() or "None"
    if not dom:
        return jsonify({"ok": False, "message": "Domain is required."})

    items = load_json(DOMAINS_FILE, [])
    if any(x.get("domain") == dom for x in items):
        return jsonify({"ok": False, "message": "Domain already exists."})

    if tok != "None":
        os.makedirs("/root/.secrets/certbot", exist_ok=True)
        cred_file = f"/root/.secrets/certbot/cf-{dom}.ini"
        with open(cred_file, "w", encoding="utf-8") as f:
            f.write(f"dns_cloudflare_api_token = {tok}\n")
        os.chmod(cred_file, 0o600)

    items.append({"domain": dom, "token": tok, "zone_id": zid})
    save_json(DOMAINS_FILE, items)
    return jsonify({"ok": True, "message": f"Domain '{dom}' added."})

@domains_bp.route("/api/domains/delete", methods=["POST"])
def delete_domain():
    dom = ((request.json or {}).get("domain") or "").strip()
    items = load_json(DOMAINS_FILE, [])
    new_items = [x for x in items if x.get("domain") != dom]
    if len(new_items) == len(items):
        return jsonify({"ok": False, "message": "Domain not found."})
    save_json(DOMAINS_FILE, new_items)
    cred_file = f"/root/.secrets/certbot/cf-{dom}.ini"
    if os.path.exists(cred_file):
        os.remove(cred_file)
    return jsonify({"ok": True, "message": f"Domain '{dom}' removed."})

@domains_bp.route("/api/domains/issue-ssl", methods=["POST"])
def issue_ssl():
    data = request.json or {}
    dom = (data.get("domain") or "").strip()
    mode = data.get("mode", "wildcard")
    items = load_json(DOMAINS_FILE, [])
    obj = next((x for x in items if x.get("domain") == dom), None)
    if not obj:
        return jsonify({"ok": False, "message": "Domain profile not found."})

    try:
        if mode == "wildcard":
            tok = obj.get("token", "")
            if not tok or tok == "None":
                return jsonify({"ok": False, "message": "Cloudflare API Token is missing for wildcard SSL."})
            os.makedirs("/root/.secrets/certbot", exist_ok=True)
            cred_file = f"/root/.secrets/certbot/cf-{dom}.ini"
            with open(cred_file, "w", encoding="utf-8") as f:
                f.write(f"dns_cloudflare_api_token = {tok}\n")
            os.chmod(cred_file, 0o600)
            cmd = [
                "certbot", "certonly", "--dns-cloudflare",
                "--dns-cloudflare-credentials", cred_file,
                "-d", dom, "-d", f"*.{dom}",
                "--agree-tos", "--register-unsafely-without-email",
                "--non-interactive", "--force-renewal"
            ]
        else:
            cmd = [
                "certbot", "certonly", "--standalone",
                "-d", dom, "--agree-tos",
                "--register-unsafely-without-email",
                "--non-interactive", "--force-renewal"
            ]

        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if res.returncode == 0:
            return jsonify({"ok": True, "message": f"SSL issued/renewed for {dom}."})
        return jsonify({"ok": False, "message": res.stderr.strip() or res.stdout.strip() or "Certbot failed."})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})
