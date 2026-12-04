import urllib.request
import urllib.parse
import json
from flask import Blueprint, request, jsonify
from .core import DOMAINS_FILE, PRESETS_FILE, load_json, save_json

dns_bp = Blueprint("dns", __name__)

def _cf_api(method, path, token, payload=None):
    url = f"https://api.cloudflare.com/client/v4{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))

def _upsert_record(zone_id, token, name, ip, comment="CleanIP-RoundRobin"):
    rec_type = "AAAA" if ":" in ip else "A"
    q = urllib.parse.urlencode({"name": name, "type": rec_type, "content": ip})
    existing = _cf_api("GET", f"/zones/{zone_id}/dns_records?{q}", token).get("result", [])
    body = {
        "type": rec_type,
        "name": name,
        "content": ip,
        "ttl": 1,
        "proxied": False,
        "comment": comment
    }
    if existing:
        rec_id = existing[0]["id"]
        _cf_api("PUT", f"/zones/{zone_id}/dns_records/{rec_id}", token, body)
        return "updated"
    _cf_api("POST", f"/zones/{zone_id}/dns_records", token, body)
    return "created"

@dns_bp.route("/api/dns/attach-clean-ips", methods=["POST"])
def attach_clean_ips():
    data = request.json or {}
    domain = (data.get("domain") or "").strip()
    sub = (data.get("subdomain") or "").strip().strip(".")
    raw_ips = data.get("ips", [])

    if isinstance(raw_ips, str):
        ips = [x.strip() for x in raw_ips.split(",") if x.strip()]
    else:
        ips = [str(x).strip() for x in raw_ips if str(x).strip()]

    if not domain or not sub or not ips:
        return jsonify({"ok": False, "message": "Domain, subdomain, and at least one IP are required."})

    domains = load_json(DOMAINS_FILE, [])
    dom_obj = next((d for d in domains if d.get("domain") == domain), None)
    if not dom_obj:
        return jsonify({"ok": False, "message": "Domain profile not found."})

    token = dom_obj.get("token", "")
    zone_id = dom_obj.get("zone_id", "")
    if not token or token == "None" or not zone_id or zone_id == "None":
        return jsonify({"ok": False, "message": "Cloudflare token or zone_id is missing for this domain."})

    fqdn = f"{sub}.{domain}"
    results = []
    try:
        for ip in ips:
            st = _upsert_record(zone_id, token, fqdn, ip)
            results.append({"ip": ip, "status": st})
        return jsonify({"ok": True, "fqdn": fqdn, "results": results, "message": f"Clean IPs applied to {fqdn}."})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})

@dns_bp.route("/api/dns/presets", methods=["GET"])
def get_presets():
    return jsonify({"ok": True, "presets": load_json(PRESETS_FILE, {})})

@dns_bp.route("/api/dns/presets/save", methods=["POST"])
def save_preset():
    data = request.json or {}
    name = (data.get("name") or "").strip()
    subs = data.get("subdomains", [])
    if isinstance(subs, str):
        subs = [x.strip() for x in subs.split(",") if x.strip()]
    else:
        subs = [str(x).strip() for x in subs if str(x).strip()]

    if not name or not subs:
        return jsonify({"ok": False, "message": "Preset name and subdomains are required."})

    presets = load_json(PRESETS_FILE, {})
    presets[name] = subs
    save_json(PRESETS_FILE, presets)
    return jsonify({"ok": True, "presets": presets, "message": f"Preset '{name}' saved."})

@dns_bp.route("/api/dns/presets/delete", methods=["POST"])
def delete_preset():
    name = ((request.json or {}).get("name") or "").strip()
    presets = load_json(PRESETS_FILE, {})
    if name not in presets:
        return jsonify({"ok": False, "message": "Preset not found."})
    del presets[name]
    save_json(PRESETS_FILE, presets)
    return jsonify({"ok": True, "presets": presets, "message": f"Preset '{name}' deleted."})
