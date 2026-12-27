"""Install the packages, open the dashboard or repeat the full run. Called by the one-click files.

Uses only what comes with Python. Everything it makes stays in the runtime folder.
Set NO_BROWSER=1 to leave the browser closed.
"""
from __future__ import annotations

import hashlib
import importlib.metadata as md
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
PACKAGES = RUNTIME / "lib"              # short names keep paths under the Windows limit
REQUIREMENTS = ROOT / "requirements.txt"
PORT_FILE = RUNTIME / "port.txt"
WINDOWS = sys.platform == "win32"
LONGEST_PACKAGE_PATH = 150
INSIDE = "Lib/site-packages" if WINDOWS else f"lib/python{sys.version_info[0]}.{sys.version_info[1]}/site-packages"
sys.path.insert(0, str(ROOT / "src"))
import results  # noqa: E402


class Problem(Exception):
    """Something the user can act on."""


def say(text=""):
    print(text, flush=True)


# ---------------------------------------------------------------- packages
def wanted() -> str:
    return hashlib.sha256("\n".join(REQUIREMENTS.read_text(encoding="utf-8").split()).encode()).hexdigest()


def installed_here() -> bool:
    """True if this Python already has every package at the listed version."""
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        spec, _, rule = line.partition(";")
        if not spec.strip() or spec.startswith("#"):
            continue
        if ("== 'win32'" in rule and not WINDOWS) or ("!= 'darwin'" in rule and sys.platform == "darwin"):
            continue
        name, version = spec.strip().split("==")
        try:
            if md.version(name) != version:
                return False
        except md.PackageNotFoundError:
            return False
    return True


def environment(packages: Path | None) -> dict:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1", "PIP_CONFIG_FILE": os.devnull,
           "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    if packages:
        env["PYTHONPATH"] = str(packages / INSIDE)
    return env


def prepare() -> dict:
    """Return the environment to run with, installing the packages first if needed."""
    if installed_here():
        return environment(None)
    ready = PACKAGES / "ready.txt"
    if ready.exists() and ready.read_text() == wanted():
        return environment(PACKAGES)
    if WINDOWS and len(str(ROOT)) + LONGEST_PACKAGE_PATH > 255:
        raise Problem("The folder is too deep for Windows.\nMove it somewhere shorter, such as the Desktop, and try again.")
    if shutil.disk_usage(ROOT).free < 1.5e9:
        raise Problem("There is not enough free disk space. Free up about 1.5 GB and try again.")
    say("Installing the packages. This happens once and takes a few minutes ...")
    part, cache, temp = RUNTIME / "new", RUNTIME / "downloads", RUNTIME / "temp"
    for folder in (part, temp):
        shutil.rmtree(folder, ignore_errors=True)
    temp.mkdir()
    done = subprocess.run([sys.executable, "-m", "pip", "install", "--only-binary", ":all:", "--no-compile",
                           "--no-warn-script-location", "--progress-bar", "off", "--quiet", "--cache-dir", str(cache),
                           "--ignore-installed", "--prefix", str(part), "-r", str(REQUIREMENTS)],
                          env={**environment(None), "TMP": str(temp), "TEMP": str(temp), "TMPDIR": str(temp)})
    if done.returncode:
        raise Problem("The packages could not be installed.\nCheck the internet connection and try again. "
                      "It carries on with what was already downloaded.")
    say("Checking the installation ...")
    if subprocess.run([sys.executable, "-c", "import numpy, pandas, plotly, pyarrow, streamlit"],
                      env=environment(part)).returncode:
        raise Problem("The packages were installed but do not start. Delete the runtime folder and try again.")
    subprocess.run([sys.executable, "-m", "compileall", "-q", "-j", "0", str(part)], env=environment(None),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    (part / "ready.txt").write_text(wanted())
    shutil.rmtree(PACKAGES, ignore_errors=True)
    results.move(part, PACKAGES)
    for folder in (cache, temp):
        shutil.rmtree(folder, ignore_errors=True)
    return environment(PACKAGES)


# ---------------------------------------------------------------- one copy at a time
def take_lock():
    """Hold a lock while this window is open. The system frees it if the program stops for any reason."""
    f = open(RUNTIME / "lock", "a+")
    try:
        f.seek(0)
        if WINDOWS:
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


# ---------------------------------------------------------------- dashboard
def answers(port) -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(f"http://127.0.0.1:{port}/_stcore/health", timeout=2).read() == b"ok"
    except OSError:
        return False


def free_port() -> int:
    for port in range(8510, 8560):
        with socket.socket() as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                continue
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise Problem("No free port was found. Restart the computer and try again.")


def show(port):
    say(f"The dashboard is open at http://127.0.0.1:{port}")
    if not os.environ.get("NO_BROWSER"):
        webbrowser.open(f"http://127.0.0.1:{port}")


def open_dashboard(env):
    port, log = free_port(), RUNTIME / "dashboard.log"
    say("Opening the dashboard ...")
    with open(log, "w", encoding="utf-8") as out:
        app = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "main.py"),
                                "--server.port", str(port), "--server.address", "127.0.0.1", "--server.headless", "true",
                                "--server.fileWatcherType", "none"], cwd=ROOT, env=env, stdout=out, stderr=out)
        try:
            for _ in range(240):
                if app.poll() is not None or answers(port):
                    break
                time.sleep(0.5)
            if app.poll() is not None or not answers(port):
                say("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]))
                raise Problem("The dashboard did not start. Delete the runtime folder and try again.")
            PORT_FILE.write_text(str(port))
            show(port)
            say("Keep this window open while you use it. Close this window to stop.")
            if app.wait():
                raise Problem("The dashboard stopped. Double-click Start to open it again.")
        except KeyboardInterrupt:
            say("Stopped.")
        finally:
            PORT_FILE.unlink(missing_ok=True)
            if app.poll() is None:
                app.terminate()


# ---------------------------------------------------------------- full run
def full_run(env):
    had_results = results.WAREHOUSE.exists()
    say("Repeating the full process from the raw data. This takes about 5 minutes ...")
    with open(RUNTIME / "full_run.log", "w", encoding="utf-8") as log:
        run = subprocess.Popen([sys.executable, str(ROOT / "run_all.py")], cwd=ROOT, env=env, text=True,
                               encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        in_error = False
        for line in run.stdout:
            log.write(line)
            in_error = in_error or line.startswith("Traceback")
            if not in_error:
                say(line.rstrip())
            last = line.strip()
    if run.wait():
        kept = "Your earlier results are safe. Double-click Start to open them." if had_results else "Try again."
        raise Problem(f"The full run did not finish.\nReason: {last}\n{kept}\nDetails are in runtime/full_run.log")


def main(mode: str) -> int:
    if mode == "check":
        return 0 if installed_here() else 1
    lock = None
    try:
        RUNTIME.mkdir(exist_ok=True)
        lock = take_lock()
        if not lock:
            port = PORT_FILE.read_text() if PORT_FILE.exists() else ""
            if mode == "start" and port and answers(port):
                show(port)
                return 0
            raise Problem("This project is already open in another window.\nClose that window first, then try again.")
        PORT_FILE.unlink(missing_ok=True)
        results.recover()
        env = prepare()
        if mode == "full":
            full_run(env)
        elif not results.WAREHOUSE.exists():
            say("There are no saved results yet, so they are made now.")
            full_run(env)
        open_dashboard(env)
        return 0
    except Problem as e:
        say(f"\nPROBLEM\n{e}")
    except KeyboardInterrupt:
        say("Stopped. Nothing is damaged, so you can start again at any time.")
    except OSError as e:
        say(f"\nPROBLEM\nA file could not be used: {e}\nClose other programs that use this folder and try again.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "start"))
