import os
import json
import subprocess

APP_DIR = "/root/pasarguard-deployer"
DOMAINS_FILE = os.path.join(APP_DIR, "domains.json")
NODES_FILE = os.path.join(APP_DIR, "nodes.json")
PRESETS_FILE = os.path.join(APP_DIR, "dns_presets.json")
WEB_CONF_FILE = os.path.join(APP_DIR, "web_config.json")
LOG_FILE = os.path.join(APP_DIR, "deployer.log")

def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def save_json(path, data):
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)

def get_web_config():
    return load_json(WEB_CONF_FILE, {"port": 5050, "secret_path": "pg-admin"})

def run_ssh(node, cmd, timeout=15):
    ip = node.get("ip", "")
    port = str(node.get("ssh_port", 22))
    user = node.get("ssh_user", "root")
    pw = node.get("ssh_pass", "")
    ssh_cmd = [
        "sshpass", "-p", pw, "ssh", "-p", port,
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "LogLevel=ERROR",
        "-o", f"ConnectTimeout={timeout}",
        f"{user}@{ip}", cmd
    ]
    try:
        res = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=timeout + 5)
        return res.returncode == 0, res.stdout.strip(), res.stderr.strip()
    except Exception as e:
        return False, "", str(e)
