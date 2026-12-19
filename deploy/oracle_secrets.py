"""Set the phone recorder's team code and Hugging Face token on the Oracle server.

    backend\\venv\\Scripts\\python deploy\\oracle_secrets.py --ip <server-ip> --key C:\\Users\\<you>\\.ssh\\<key-file>

Asks for both values in this terminal (hidden while typing) and sends them over SSH (standard input, not the command
line) into /opt/bhasha/secrets.env on the server, readable only by the server user, then restarts the app.
Nothing is printed or saved on this computer.
"""
import argparse
import getpass
import subprocess
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--ip", required=True)
ap.add_argument("--key", required=True, help="path to the SSH private key Oracle generated")
ap.add_argument("--user", default="ubuntu")
a = ap.parse_args()

print("Team code: any word your team types on /collect (e.g. voxnova-2027).")
code = getpass.getpass("Team code (hidden): ").strip()
print("HF token: https://huggingface.co/settings/tokens -> Fine-grained, write access to your voxnova-testset dataset.\n"
      "  It lets the server back up recordings to that private dataset. Leave empty to skip.")
token = getpass.getpass("HF token (hidden): ").strip()
lines = ([f"COLLECT_CODE={code}"] if code else []) + ([f"HF_TOKEN={token}"] if token else [])
if not lines:
    sys.exit("Nothing to set.")

ssh = ["ssh", "-i", a.key, "-o", "StrictHostKeyChecking=accept-new", f"{a.user}@{a.ip}"]
r = subprocess.run(ssh + ["umask 077 && cat > /opt/bhasha/secrets.env && echo saved"],
                   input="\n".join(lines) + "\n", text=True, capture_output=True)
if "saved" not in r.stdout:
    sys.exit(f"Failed: {r.stderr.strip()[-500:]}")
print("Saved on the server. Restarting the app with them (about a minute)...")
setup = Path(__file__).with_name("oracle_setup.sh").read_text(encoding="utf-8")
r = subprocess.run(ssh + [f"PUBLIC_IP={a.ip} bash -s"], input=setup, text=True, capture_output=True)
print("Done: the app restarted with the new values." if r.returncode == 0 else
      f"Restart failed: {r.stderr.strip()[-500:]}")
