"""Real reminders on Windows: a one-time Task Scheduler task that shows a Windows notification at the set time.

The task runs as the signed-in user (no admin rights), deletes itself after it fires, and is named "BHASHA AI
reminder <id>" so it is easy to find in Task Scheduler. Nothing is created until the user presses "Set reminder".
"""
from __future__ import annotations

import os
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

FOLDER = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BhashaAI" / "reminders"
TASK_PREFIX = "BHASHA AI reminder "
# Windows PowerShell's registered app id, so the notification can be shown without installing anything.
_AUMID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _toast_script(text: str, task_name: str) -> str:
    return f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t = $x.GetElementsByTagName('text')
$t.Item(0).AppendChild($x.CreateTextNode('BHASHA AI reminder')) > $null
$t.Item(1).AppendChild($x.CreateTextNode({_ps_quote(text)})) > $null
$n = [Windows.UI.Notifications.ToastNotification]::new($x)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier({_ps_quote(_AUMID)}).Show($n)
Unregister-ScheduledTask -TaskName {_ps_quote(task_name)} -Confirm:$false -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $PSCommandPath -ErrorAction SilentlyContinue
"""


def _run(ps: str) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                          text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def schedule(text: str, at: datetime) -> dict:
    """Create the reminder. Returns {"ok", "name", "at"} or {"ok": False, "error"}."""
    if at <= datetime.now():
        return {"ok": False, "error": "time_passed"}
    rid = uuid.uuid4().hex[:6]
    name = TASK_PREFIX + rid
    FOLDER.mkdir(parents=True, exist_ok=True)
    script = FOLDER / f"{rid}.ps1"
    script.write_text(_toast_script(text, name), encoding="utf-8-sig")
    ps = (f"$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "
          f"{_ps_quote(f'-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"{script}\"')}; "
          f"$t = New-ScheduledTaskTrigger -Once -At ([datetime]::Parse({_ps_quote(at.isoformat())})); "
          f"$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable; "
          f"Register-ScheduledTask -TaskName {_ps_quote(name)} -Action $a -Trigger $t -Settings $s "
          f"-Description {_ps_quote('Set by voice with BHASHA AI: ' + text)} | Out-Null; 'ok'")
    r = _run(ps)
    if "ok" not in r.stdout:
        script.unlink(missing_ok=True)
        return {"ok": False, "error": (r.stderr or r.stdout).strip()[-300:]}
    return {"ok": True, "name": name, "at": at.isoformat(timespec="minutes")}


def cancel(name: str) -> bool:
    if not name.startswith(TASK_PREFIX):
        return False
    r = _run(f"Unregister-ScheduledTask -TaskName {_ps_quote(name)} -Confirm:$false; 'ok'")
    (FOLDER / f"{name[len(TASK_PREFIX):]}.ps1").unlink(missing_ok=True)
    return "ok" in r.stdout


def pending() -> list[str]:
    r = _run(f"Get-ScheduledTask -TaskName {_ps_quote(TASK_PREFIX + '*')} -ErrorAction SilentlyContinue | "
             "ForEach-Object { $_.TaskName }")
    return [line.strip() for line in r.stdout.splitlines() if line.strip()]
