"""Run this ONCE (after creating the venv and installing requirements) to
set up every way to launch Claude Agent:

  Startup\\Claude Agent.lnk           auto-launches on login, standard user
  Desktop\\Claude Agent.lnk           manual launch, standard user
  Desktop\\Claude Agent (Admin).lnk   manual launch, elevated (UAC prompt)

All three point straight at the venv's pythonw.exe running app.pyw -- there
is no build/freeze step. Editing the Python/HTML/CSS/JS source takes effect
on the next launch.

We deliberately do NOT package this as a PyInstaller .exe: a frozen exe is
a brand-new, unsigned file hash on every build, and Windows Defender's
real-time protection was observed both transiently and persistently
sandboxing/blocking that process's own filesystem access as a result (the
"claude CLI was not found" errors, even though the file always genuinely
existed). pythonw.exe is a long-established, already-trusted interpreter,
so launching through it sidesteps that fight entirely.

Usage:
    python setup_shortcuts.py
"""
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHONW = os.path.join(HERE, ".venv", "Scripts", "pythonw.exe")
SCRIPT = os.path.join(HERE, "app.pyw")

if not os.path.isfile(PYTHONW):
    raise SystemExit(
        f"Could not find {PYTHONW}\n"
        "Create the venv and install dependencies first:\n"
        "  python -m venv .venv\n"
        "  .venv\\Scripts\\pip install -r requirements.txt"
    )


def run_ps(script):
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"PowerShell step failed:\n{result.stderr}")
    return result.stdout.strip()


def make_shortcut(path, elevated=False):
    ps_script = f"""
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut('{path}')
$shortcut.TargetPath = '{PYTHONW}'
$shortcut.Arguments = '"{SCRIPT}"'
$shortcut.WorkingDirectory = '{HERE}'
$shortcut.IconLocation = '{PYTHONW}'
$shortcut.Description = 'Claude Agent'
$shortcut.Save()
"""
    if elevated:
        # WScript.Shell has no property for the "Run as administrator"
        # checkbox -- it's a single bit (0x20) in a byte at a fixed offset
        # in the .lnk binary format, patched in after saving.
        ps_script += f"""
$bytes = [System.IO.File]::ReadAllBytes('{path}')
$bytes[0x15] = $bytes[0x15] -bor 0x20
[System.IO.File]::WriteAllBytes('{path}', $bytes)
"""
    run_ps(ps_script)
    print(f"Created: {path}")


startup_dir = os.path.join(
    os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Startup"
)
desktop_dir = run_ps("[Environment]::GetFolderPath('Desktop')")

make_shortcut(os.path.join(startup_dir, "Claude Agent.lnk"))
make_shortcut(os.path.join(desktop_dir, "Claude Agent.lnk"))
make_shortcut(os.path.join(desktop_dir, "Claude Agent (Admin).lnk"), elevated=True)

print()
print("Claude Agent will now:")
print("  - launch automatically on login (standard user)")
print("  - launch from the Desktop icon on demand (standard user)")
print("  - launch elevated from the Desktop (Admin) icon, with a UAC")
print("    prompt, for one-off tasks that need Administrator rights")
