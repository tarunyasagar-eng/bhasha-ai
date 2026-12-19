"""Set the phone recorder's team code and Hugging Face token on the Oracle server.

    backend\\venv\\Scripts\\python deploy\\oracle_secrets.py --ip <server-ip> --key C:\\Users\\<you>\\.ssh\\<key-file>

The team code is typed (visibly: it is shared with teammates). The HF token is read from the clipboard, so nothing
has to be pasted into a hidden prompt; only its first characters and length are shown, and the clipboard is cleared
afterwards. Both go over SSH (standard input, not the command line) into /opt/bhasha/secrets.env on the server,
readable only by the server user, then the app restarts. Nothing is saved on this computer.
"""
import argparse
import subprocess
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--ip", required=True)
ap.add_argument("--key", required=True, help="path to the SSH private key Oracle generated")
ap.add_argument("--user", default="ubuntu")
a = ap.parse_args()


def clipboard(value=None):
    cmd = "Get-Clipboard -Raw" if value is None else "Set-Clipboard -Value ' '"
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True)
    return (r.stdout or "").strip()


print("1) TEAM CODE: any word your team will type on the /collect page (e.g. voxnova2027).")
code = input("   Type the team code and press Enter: ").strip()

print("\n2) HF TOKEN (optional, backs up recordings to your private voxnova-testset dataset).")
print("   Copy the token on the Hugging Face page (the Copy button), then come back here.")
token = ""
while True:
    ans = input("   Press Enter once it is copied, or type  skip  to leave it out: ").strip().lower()
    if ans == "skip":
        break
    token = clipboard()
    if token.startswith("hf_") and " " not in token and len(token) > 20:
        print(f"   Got it: {token[:5]}... ({len(token)} characters)")
        break
    print("   The clipboard does not hold a Hugging Face token (it should start with hf_). Copy it again.")

lines = ([f"COLLECT_CODE={code}"] if code else []) + ([f"HF_TOKEN={token}"] if token else [])
if not lines:
    sys.exit("Nothing to set.")

ssh = ["ssh", "-i", a.key, "-o", "StrictHostKeyChecking=accept-new", f"{a.user}@{a.ip}"]
# bytes, not text: on Windows text mode turns every \n into \r\n, which breaks bash and the env file
r = subprocess.run(ssh + ["umask 077 && cat > /opt/bhasha/secrets.env && echo saved"],
                   input=("\n".join(lines) + "\n").encode(), capture_output=True)
if b"saved" not in r.stdout:
    sys.exit(f"Failed: {r.stderr.decode(errors='replace').strip()[-500:]}")
if token:
    clipboard("")  # don't leave the token sitting in the clipboard
print("Saved on the server. Restarting the app with them (about a minute)...")
setup = Path(__file__).with_name("oracle_setup.sh").read_bytes().replace(b"\r\n", b"\n")
r = subprocess.run(ssh + [f"PUBLIC_IP={a.ip} bash -s"], input=setup, capture_output=True)
print("Done: the app restarted with the new values." if r.returncode == 0 else
      f"Restart failed: {r.stderr.decode(errors='replace').strip()[-500:]}")
