"""Deploy BHASHA AI to Azure Container Apps (works on the free Azure for Students subscription: no card).

Once, in your own terminal:  az login          (browser sign-in with the account that has Azure for Students)

    backend\\venv\\Scripts\\python deploy\\azure_deploy.py              # launch / update the app
    backend\\venv\\Scripts\\python deploy\\azure_deploy.py --always-on  # keep one copy running (no wake-up wait; uses
                                                                     # more credit: turn on for judging days only)
    backend\\venv\\Scripts\\python deploy\\azure_deploy.py --sleep      # back to sleeping when idle
    backend\\venv\\Scripts\\python deploy\\azure_deploy.py secrets      # set the team code and HF token (asks for
                                                                     # them in YOUR terminal; never printed or saved)

The image is built by GitHub Actions (.github/workflows/image.yml) and published to ghcr.io/<github-owner>/bhasha-ai,
because Azure's own image builder is not available on student subscriptions. Push to GitHub, wait for the
"Build app image" run to finish, then run this script.

What it creates (resource group "voxnova"): a Container Apps environment without paid log storage, and the app:
2 CPU cores, 4 GB memory, HTTPS, scaling to zero when unused. Costs come out of the student credit.
"""
from __future__ import annotations

import argparse
import getpass
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AZ = shutil.which("az") or shutil.which("az.cmd")


def az(*args, check=True, quiet=False, capture=True) -> str:
    """Run an Azure CLI command; never echoes secrets (callers pass them only via --secrets)."""
    shown = " ".join(a if not a.startswith(("hf-token=", "collect-code=", "--password")) else "***" for a in args)
    if not quiet:
        print("  az", shown[:160])
    r = subprocess.run([AZ, *args, "--only-show-errors"], capture_output=capture, text=True, cwd=ROOT)
    if check and r.returncode != 0:
        sys.exit(f"\nAzure CLI failed: az {shown[:120]}\n{(r.stderr or '').strip()[:1500]}")
    return (r.stdout or "").strip() if capture else ""


def exists(*args) -> bool:
    return subprocess.run([AZ, *args, "--only-show-errors"], capture_output=True, text=True).returncode == 0


def account() -> dict:
    r = subprocess.run([AZ, "account", "show", "-o", "json"], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("Not signed in to Azure. In your terminal run:  az login   (then rerun this script)")
    return json.loads(r.stdout)


def names(a, sub_id: str) -> dict:
    return {"rg": a.resource_group, "env": "voxnova-env", "app": a.name}


def deploy(a):
    acct = account()
    print(f"Subscription: {acct['name']}  ({acct['user']['name']})")
    n = names(a, acct["id"])
    for ns in ("Microsoft.App", "Microsoft.OperationalInsights"):
        az("provider", "register", "--namespace", ns, "--wait", quiet=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    image = f"ghcr.io/{a.github_owner.lower()}/bhasha-ai:{a.tag or sha or 'latest'}"
    print(f"Image: {image}  (built by GitHub Actions)")
    print("1/3 resource group")
    if not exists("group", "show", "-n", n["rg"]):
        az("group", "create", "-n", n["rg"], "-l", a.location, "-o", "none")
    print("2/3 container apps environment")
    if not exists("containerapp", "env", "show", "-n", n["env"], "-g", n["rg"]):
        az("containerapp", "env", "create", "-n", n["env"], "-g", n["rg"], "-l", a.location,
           "--logs-destination", "none", "-o", "none")
    print("3/3 the app")
    minr = "1" if a.always_on else "0"
    env = [f"TESTSET_REPO={a.testset_repo}", "WARMUP=1"]
    if exists("containerapp", "show", "-n", n["app"], "-g", n["rg"]):
        az("containerapp", "update", "-n", n["app"], "-g", n["rg"], "--image", image, "--cpu", "2", "--memory", "4Gi",
           "--min-replicas", minr, "--max-replicas", "1", "--set-env-vars", *env, "-o", "none")
    else:
        az("containerapp", "create", "-n", n["app"], "-g", n["rg"], "--environment", n["env"], "--image", image,
           "--target-port", "7860", "--ingress", "external", "--cpu", "2", "--memory", "4Gi",
           "--min-replicas", minr, "--max-replicas", "1", "--env-vars", *env, "-o", "none")
    fqdn = az("containerapp", "show", "-n", n["app"], "-g", n["rg"], "--query",
              "properties.configuration.ingress.fqdn", "-o", "tsv", quiet=True)
    print(f"\nApp:            https://{fqdn}")
    print(f"Phone recorder: https://{fqdn}/collect   (after:  python deploy\\azure_deploy.py secrets)")
    print("First visit after it has slept takes about a minute while the models load." if minr == "0"
          else "Always on: remember to run with --sleep after the judging days to save credit.")


def set_scale(a, minr: str):
    n = names(a, account()["id"])
    az("containerapp", "update", "-n", n["app"], "-g", n["rg"], "--min-replicas", minr, "-o", "none")
    print("Always on." if minr == "1" else "Sleeps when idle.")


def secrets(a):
    """Asks for the values in this terminal (hidden while typing). They go straight to Azure, nowhere else."""
    n = names(a, account()["id"])
    print("Team code: any word your team will type on /collect (e.g. voxnova-2027).")
    code = getpass.getpass("Team code (hidden): ").strip()
    print("HF token: create one at https://huggingface.co/settings/tokens  (Fine-grained, with write access to\n"
          f"  {a.testset_repo}); it lets the app save recordings to your private dataset. Leave empty to skip.")
    token = getpass.getpass("HF token (hidden): ").strip()
    pairs, refs = [], []
    if code:
        pairs.append(f"collect-code={code}"); refs.append("COLLECT_CODE=secretref:collect-code")
    if token:
        pairs.append(f"hf-token={token}"); refs.append("HF_TOKEN=secretref:hf-token")
    if not pairs:
        sys.exit("Nothing to set.")
    az("containerapp", "secret", "set", "-n", n["app"], "-g", n["rg"], "--secrets", *pairs, "-o", "none")
    az("containerapp", "update", "-n", n["app"], "-g", n["rg"], "--set-env-vars", *refs, "-o", "none")
    print("Saved in Azure. The app restarts with them in about a minute.")


if __name__ == "__main__":
    if not AZ:
        sys.exit("Azure CLI not found. Install:  winget install -e --id Microsoft.AzureCLI")
    ap = argparse.ArgumentParser()
    ap.add_argument("action", nargs="?", default="deploy", choices=["deploy", "secrets"])
    ap.add_argument("--name", default="bhasha-ai")
    ap.add_argument("--resource-group", default="voxnova")
    ap.add_argument("--location", default="centralindia",
                    help="Azure region; student subscriptions allow only some (try southindia, eastasia, westeurope)")
    ap.add_argument("--github-owner", default="tarunyasagar-eng", help="owner of the GitHub repo that builds the image")
    ap.add_argument("--tag", help="image tag (default: the current commit, which GitHub Actions must have built)")
    ap.add_argument("--testset-repo", default="Tarunya7777/voxnova-testset")
    ap.add_argument("--always-on", action="store_true")
    ap.add_argument("--sleep", action="store_true")
    a = ap.parse_args()
    if a.action == "secrets":
        secrets(a)
    elif a.sleep:
        set_scale(a, "1" if a.always_on else "0")
    else:
        deploy(a)
