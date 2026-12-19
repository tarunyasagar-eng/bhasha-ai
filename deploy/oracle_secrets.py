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

remote = ("umask 077 && cat > /opt/bhasha/secrets.env && "
          "sudo docker rm -f bhasha >/dev/null && cd /opt/bhasha/src && "
          "PUBLIC_IP=%s bash deploy/oracle_setup.sh >/dev/null && echo saved" % a.ip)
r = subprocess.run(["ssh", "-i", a.key, "-o", "StrictHostKeyChecking=accept-new", f"{a.user}@{a.ip}", remote],
                   input="\n".join(lines) + "\n", text=True, capture_output=True)
print("Saved on the server; the app restarted with them." if "saved" in r.stdout else
      f"Failed: {r.stderr.strip()[-500:]}")
