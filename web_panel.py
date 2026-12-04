#!/usr/bin/env python3
from flask import Flask, request, Response, render_template, make_response, redirect
from web_modules.core import DOMAINS_FILE, NODES_FILE, load_json, get_web_config
from web_modules.nodes import nodes_bp
from web_modules.domains import domains_bp
from web_modules.dns import dns_bp
from web_modules.extras import extras_bp

app = Flask(__name__)

@app.before_request
def check_secret_access():
    conf = get_web_config()
    secret = conf.get("secret_path", "").strip("/")
    req_path = request.path.strip("/")

    # اگر کاربر با لینک مخفی وارد شد، کوکی سشن ست کن و به صفحه اصلی بفرست
    if secret and req_path == secret:
        resp = make_response(redirect("/"))
        resp.set_cookie("pg_session", secret, max_age=86400, httponly=True, samesite="Lax")
        return resp

    # بررسی معتبر بودن کوکی سشن برای صفحه اصلی و APIها
    if not secret or request.cookies.get("pg_session") != secret:
        return Response("404 Not Found", 404)

app.register_blueprint(nodes_bp)
app.register_blueprint(domains_bp)
app.register_blueprint(dns_bp)
app.register_blueprint(extras_bp)

@app.route("/")
def index():
    nodes = load_json(NODES_FILE, [])
    domains = load_json(DOMAINS_FILE, [])
    web_conf = get_web_config()
    resp = make_response(render_template("index.html", nodes=nodes, domains=domains, web_conf=web_conf))
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/api/domains", methods=["GET"])
def api_get_domains():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "domains.json")
    if not os.path.exists(p):
        return jsonify({"ok": True, "domains": []})
    import json
    try:
        d = json.load(open(p, encoding="utf-8"))
        doms = d.get("domains") if isinstance(d, dict) else (d if isinstance(d, list) else [])
        norm = []
        for x in doms:
            if isinstance(x, str):
                norm.append({"domain": x, "zone_id": "", "ssl_status": "none"})
            elif isinstance(x, dict):
                norm.append(x)
        return jsonify({"ok": True, "domains": norm})
    except Exception as e:
        return jsonify({"ok": False, "domains": [], "message": str(e)})

@app.route("/api/domains/add", methods=["POST"])
def api_add_domain():
    import json
    data = request.json or {}
    dom = (data.get("domain") or "").strip()
    if not dom:
        return jsonify({"ok": False, "message": "Domain is required."}), 400
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "domains.json")
    d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"domains": []}
    doms = d.get("domains") if isinstance(d, dict) else []
    doms.append({
        "domain": dom,
        "zone_id": (data.get("zone_id") or "").strip(),
        "cf_token": (data.get("cf_token") or "").strip(),
        "ssl_status": "none"
    })
    json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
    return jsonify({"ok": True, "message": f"Added {dom}."})


@app.route("/api/domains/delete", methods=["POST"])
def api_delete_domain():
    import json
    data = request.json or {}
    dom = (data.get("domain") or "").strip()
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "domains.json")
    if not os.path.exists(p):
        return jsonify({"ok": False, "message": "domains.json not found."}), 404
    d = json.load(open(p, encoding="utf-8"))
    doms = d.get("domains") if isinstance(d, dict) else []
    new_doms = [x for x in doms if (x.get("domain") if isinstance(x, dict) else x) != dom]
    json.dump({"domains": new_doms}, open(p, "w", encoding="utf-8"), indent=2)
    return jsonify({"ok": True, "message": f"Removed {dom}."})

@app.route("/api/domains/issue-ssl", methods=["POST"])
def api_issue_domain_ssl():
    import json, subprocess, tempfile
    data = request.json or {}
    dom = (data.get("domain") or "").strip()
    wildcard = bool(data.get("wildcard"))
    if not dom:
        return jsonify({"ok": False, "message": "Domain required."}), 400
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "domains.json")
    d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"domains": []}
    doms = d.get("domains") if isinstance(d, dict) else []
    prof = next((x for x in doms if isinstance(x, dict) and x.get("domain") == dom), {})
    cf_tok = (data.get("cf_token") or prof.get("cf_token") or "").strip()
    domains_arg = ["-d", dom] + (["-d", f"*.{dom}"] if wildcard else [])
    try:
        if wildcard and cf_tok:
            with tempfile.NamedTemporaryFile("w", delete=False) as tf:
                tf.write(f"dns_cloudflare_api_token = {cf_tok}\n")
                cred_path = tf.name
            os.chmod(cred_path, 0o600)
            cmd = ["certbot", "certonly", "--dns-cloudflare", "--dns-cloudflare-credentials", cred_path, "--dns-cloudflare-propagation-seconds", "15"] + domains_arg + ["--non-interactive", "--agree-tos", "--register-unsafely-without-email"]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            os.remove(cred_path)
        else:
            cmd = ["certbot", "certonly", "--nginx"] + domains_arg + ["--non-interactive", "--agree-tos", "--register-unsafely-without-email"]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        ok = (res.returncode == 0)
        for x in doms:
            if isinstance(x, dict) and x.get("domain") == dom:
                x["ssl_status"] = "issued" if ok else "failed"
        json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
        out = (res.stdout + "\n" + res.stderr).strip().splitlines()[-6:]
        return jsonify({"ok": ok, "message": "\n".join(out) or ("SSL issued." if ok else "SSL failed.")})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})


@app.route("/api/domains/edit", methods=["POST"])
def api_edit_domain():
    import json
    data = request.json or {}
    old_dom = (data.get("old_domain") or data.get("domain") or "").strip()
    new_dom = (data.get("new_domain") or old_dom).strip()
    zid = (data.get("zone_id") or "").strip()
    tok = (data.get("cf_token") or "").strip()
    if not old_dom or not new_dom:
        return jsonify({"ok": False, "message": "Domain name is required."}), 400
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "domains.json")
    d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"domains": []}
    doms = d.get("domains") if isinstance(d, dict) else []
    updated = False
    for x in doms:
        if isinstance(x, dict) and x.get("domain") == old_dom:
            x["domain"] = new_dom
            x["zone_id"] = zid
            if tok:
                x["cf_token"] = tok
            updated = True
            break
    if not updated:
        return jsonify({"ok": False, "message": "Domain profile not found."}), 404
    json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
    return jsonify({"ok": True, "message": f"Updated {new_dom}."})

@app.route("/api/domains/scan-certs", methods=["POST"])
def api_scan_certs():
    import glob, json
    live_dir = "/etc/letsencrypt/live"
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "domains.json")
    d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"domains": []}
    doms = d.get("domains") if isinstance(d, dict) else []
    existing = {(x.get("domain") if isinstance(x, dict) else x) for x in doms}
    found, added = [], 0
    if os.path.isdir(live_dir):
        for dp in sorted(glob.glob(os.path.join(live_dir, "*"))):
            if os.path.isdir(dp):
                dn = os.path.basename(dp)
                found.append(dn)
                if dn not in existing:
                    doms.append({"domain": dn, "zone_id": "", "cf_token": "", "ssl_status": "imported"})
                    existing.add(dn)
                    added += 1
    json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
    return jsonify({"ok": True, "found": found, "added": added, "message": f"Scanned {len(found)} cert(s), imported {added} new."})

@app.route("/api/domains/subdomain-ssl", methods=["POST"])
def api_subdomain_ssl():
    import json, subprocess
    data = request.json or {}
    sub = (data.get("subdomain") or "").strip()
    if not sub:
        return jsonify({"ok": False, "message": "Subdomain is required."}), 400
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "domains.json")
    d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"domains": []}
    doms = d.get("domains") if isinstance(d, dict) else []
    if not any((x.get("domain") if isinstance(x, dict) else x) == sub for x in doms):
        doms.append({"domain": sub, "zone_id": "", "cf_token": "", "ssl_status": "pending"})
        json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
    try:
        cmd = ["certbot", "certonly", "--standalone", "-d", sub, "--non-interactive", "--agree-tos", "--register-unsafely-without-email"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        ok = (res.returncode == 0)
        for x in doms:
            if isinstance(x, dict) and x.get("domain") == sub:
                x["ssl_status"] = "issued" if ok else "failed"
        json.dump({"domains": doms}, open(p, "w", encoding="utf-8"), indent=2)
        out = (res.stdout + "\n" + res.stderr).strip().splitlines()[-5:]
        return jsonify({"ok": ok, "message": "\n".join(out) or ("Subdomain SSL issued." if ok else "Subdomain SSL failed.")})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})

@app.route("/api/domains/push-certs", methods=["POST"])
def api_push_certs():
    import subprocess
    data = request.json or {}
    dom = (data.get("domain") or "").strip()
    if not dom:
        return jsonify({"ok": False, "message": "Domain is required."}), 400
    cert_dir = f"/etc/letsencrypt/live/{dom}"
    if not os.path.isdir(cert_dir):
        return jsonify({"ok": False, "message": f"Certificate directory not found: {cert_dir}"}), 404
    reloaded = []
    for svc in ["nginx", "pasarguard", "xray"]:
        chk = subprocess.run(["systemctl", "is-active", "--quiet", svc])
        if chk.returncode == 0:
            r = subprocess.run(["systemctl", "reload", svc], capture_output=True, text=True)
            if r.returncode != 0:
                subprocess.run(["systemctl", "restart", svc], capture_output=True, text=True)
            reloaded.append(svc)
    return jsonify({"ok": True, "cert_dir": cert_dir, "reloaded": reloaded, "message": f"Certs verified in {cert_dir}. Reloaded: {', '.join(reloaded) or 'none'}"})

@app.route("/api/domains/cf-dns", methods=["POST"])
def api_cf_dns():
    import json, urllib.request, urllib.error
    data = request.json or {}
    zid = (data.get("zone_id") or "").strip()
    tok = (data.get("cf_token") or "").strip()
    rtype = (data.get("type") or "A").strip().upper()
    name = (data.get("name") or "").strip()
    content = (data.get("content") or "").strip()
    proxied = bool(data.get("proxied", False))
    if not (zid and tok and name and content):
        return jsonify({"ok": False, "message": "Zone ID, CF Token, Name, and Content are required."}), 400
    url = f"https://api.cloudflare.com/client/v4/zones/{zid}/dns_records"
    payload = json.dumps({"type": rtype, "name": name, "content": content, "proxied": proxied}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST", headers={
        "Authorization": f"Bearer {tok}",
        "Content-Type": "application/json"
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            ok = bool(body.get("success"))
            err_msg = (body.get("errors") or [{}])[0].get("message", "DNS record created.")
            return jsonify({"ok": ok, "message": "DNS record created successfully." if ok else err_msg})
    except urllib.error.HTTPError as e:
        return jsonify({"ok": False, "message": f"Cloudflare HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:200]}"})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})

if __name__ == "__main__":
    conf = get_web_config()
    port = int(conf.get("port", 5050))
    app.run(host="0.0.0.0", port=port, debug=False)
