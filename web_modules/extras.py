import os
import io
import tarfile
from datetime import datetime
from flask import Blueprint, request, jsonify, send_file
from .core import APP_DIR, LOG_FILE

extras_bp = Blueprint("extras", __name__)
BACKUP_DIR = os.path.join(APP_DIR, "backups")

def _parse_stamp(name):
    # pg_deploy_backup_20261204_130430.tar.gz -> 2026-12-04 13:04:30
    try:
        core = name.replace("pg_deploy_backup_", "").replace(".tar.gz", "")
        dt = datetime.strptime(core, "%Y%m%d_%H%M%S")
        return dt.strftime("%Y-%m-%d %H:%M:%S"), dt.timestamp()
    except Exception:
        p = os.path.join(BACKUP_DIR, name)
        ts = os.path.getmtime(p) if os.path.exists(p) else 0
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S"), ts

@extras_bp.route("/api/backups", methods=["GET"])
def list_backups():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    items = []
    for name in os.listdir(BACKUP_DIR):
        if name.endswith(".tar.gz"):
            p = os.path.join(BACKUP_DIR, name)
            dt_str, ts = _parse_stamp(name)
            items.append({
                "name": name,
                "size": os.path.getsize(p),
                "datetime": dt_str,
                "ts": ts,
                "download_url": f"/api/backups/download/{name}"
            })
    items.sort(key=lambda x: x["ts"], reverse=True)
    return jsonify({"ok": True, "backups": items})

@extras_bp.route("/api/backups/create", methods=["POST"])
def create_backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    now = datetime.now()
    b_name = f"pg_deploy_backup_{now.strftime('%Y%m%d_%H%M%S')}.tar.gz"
    b_path = os.path.join(BACKUP_DIR, b_name)
    targets = ["domains.json", "nodes.json", "dns_presets.json", "web_config.json"]
    added = []
    try:
        with tarfile.open(b_path, "w:gz") as tar:
            for fn in targets:
                fp = os.path.join(APP_DIR, fn)
                if os.path.exists(fp):
                    tar.add(fp, arcname=fn)
                    added.append(fn)
        return jsonify({
            "ok": True,
            "name": b_name,
            "datetime": now.strftime("%Y-%m-%d %H:%M:%S"),
            "download_url": f"/api/backups/download/{b_name}",
            "message": f"Backup created ({', '.join(added)}): {b_name}"
        })
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})

@extras_bp.route("/api/backups/download/<path:filename>", methods=["GET"])
def download_backup(filename):
    safe = os.path.basename(filename)
    if not safe.endswith(".tar.gz"):
        return jsonify({"ok": False, "message": "File not found."}), 404
    candidates = [
        os.path.join(BACKUP_DIR, safe),
        os.path.join(BACKUP_DIR, "downloads", safe),
    ]
    fp = next((p for p in candidates if os.path.exists(p) and os.path.isfile(p)), None)
    if not fp:
        return jsonify({"ok": False, "message": "File not found."}), 404
    return send_file(fp, as_attachment=True, download_name=safe)

@extras_bp.route("/api/backups/download-bulk", methods=["POST"])
def download_bulk():
    names = (request.json or {}).get("names") or []
    valid = []
    for n in names:
        s = os.path.basename(str(n))
        p = os.path.join(BACKUP_DIR, s)
        if s.endswith(".tar.gz") and os.path.exists(p):
            valid.append((s, p))
    if not valid:
        return jsonify({"ok": False, "message": "No valid backups selected."}), 400
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as bundle:
        for s, p in valid:
            bundle.add(p, arcname=s)
    buf.seek(0)
    out_name = f"selected_backups_{datetime.now().strftime('%Y%m%d_%H%M%S')}.tar.gz"
    return send_file(buf, mimetype="application/gzip", as_attachment=True, download_name=out_name)

@extras_bp.route("/api/backups/delete-bulk", methods=["POST"])
def delete_bulk():
    names = (request.json or {}).get("names") or []
    deleted = 0
    for n in names:
        s = os.path.basename(str(n))
        p = os.path.join(BACKUP_DIR, s)
        if s.endswith(".tar.gz") and os.path.exists(p):
            os.remove(p)
            deleted += 1
    return jsonify({"ok": True, "deleted": deleted, "message": f"Deleted {deleted} backup(s)."})

@extras_bp.route("/api/backups/restore", methods=["POST"])
def restore_backup():
    name = os.path.basename(((request.json or {}).get("name") or "").strip())
    b_path = os.path.join(BACKUP_DIR, name)
    if not name or not os.path.exists(b_path):
        return jsonify({"ok": False, "message": "Backup archive not found."})
    allowed = {"domains.json", "nodes.json", "dns_presets.json", "web_config.json"}
    try:
        with tarfile.open(b_path, "r:gz") as tar:
            for member in tar.getmembers():
                base = os.path.basename(member.name)
                if base in allowed and member.isfile():
                    src_f = tar.extractfile(member)
                    if src_f:
                        with open(os.path.join(APP_DIR, base), "wb") as dst_f:
                            dst_f.write(src_f.read())
        return jsonify({"ok": True, "message": f"Restored from {name}."})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})


@extras_bp.route("/api/backups/rename", methods=["POST"])
def rename_backup():
    data = request.json or {}
    old_name = os.path.basename((data.get("old_name") or "").strip())
    new_raw = os.path.basename((data.get("new_name") or "").strip())
    if not old_name or not new_raw:
        return jsonify({"ok": False, "message": "Old and new names are required."}), 400
    if not new_raw.endswith(".tar.gz"):
        new_raw += ".tar.gz"
    old_path = os.path.join(BACKUP_DIR, old_name)
    new_path = os.path.join(BACKUP_DIR, new_raw)
    if not os.path.exists(old_path):
        return jsonify({"ok": False, "message": "Source backup not found."}), 404
    if os.path.exists(new_path):
        return jsonify({"ok": False, "message": "Target filename already exists."}), 400
    try:
        os.rename(old_path, new_path)
        return jsonify({"ok": True, "name": new_raw, "message": f"Renamed to {new_raw}."})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500

@extras_bp.route("/api/logs", methods=["GET"])
def get_logs():
    lines_cnt = max(1, min(int(request.args.get("lines", 80) or 80), 300))
    if not os.path.exists(LOG_FILE):
        return jsonify({"ok": True, "lines": ["No logs found yet."]})
    with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
        return jsonify({"ok": True, "lines": f.read().splitlines()[-lines_cnt:]})
