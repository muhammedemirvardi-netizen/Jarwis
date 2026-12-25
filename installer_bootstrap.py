"""Windowless self-installer for the JARWIS OMEGA portable bundle."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path


APP_NAME = "JARWIS OMEGA"
PROCESS_NAME = "JarwisOmega.exe"
PAYLOAD_NAME = "JarwisOmega_payload.zip"
OLD_DIR_PREFIX = "JarwisOmega.old."
FALLBACK_DIR_PREFIX = "JarwisOmega.install."

CREATE_NO_WINDOW = 0x08000000
STARTF_USESHOWWINDOW = 0x00000001
SW_HIDE = 0


def hidden_startupinfo() -> subprocess.STARTUPINFO | None:
    """Return STARTUPINFO that keeps console helper tools invisible."""
    if os.name != "nt":
        return None
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = SW_HIDE
    return startupinfo


def bundle_dir() -> Path:
    """Return the directory that contains bundled installer resources."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent / "build_installer_payload"


def local_app_dir() -> Path:
    """Return the per-user install directory."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise RuntimeError("LOCALAPPDATA bulunamadı.")
    return Path(local_app_data) / "Programs" / "JarwisOmega"


def install_parent_dir() -> Path:
    """Return the per-user Programs directory used for JARWIS installs."""
    return local_app_dir().parent


def run_hidden(args: list[str], timeout: int = 15) -> subprocess.CompletedProcess[str]:
    """Run a Windows helper command without creating a visible console."""
    return subprocess.run(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        startupinfo=hidden_startupinfo(),
        timeout=timeout,
        check=False,
        text=True,
    )


def installed_process_ids(install_dir: Path) -> set[int]:
    """Find running JARWIS processes whose binaries live in known install dirs."""
    if os.name != "nt":
        return set()

    process_ids: set[int] = set()
    install_parent = install_dir.parent
    install_roots = [
        str(path).casefold()
        for path in install_parent.glob("JarwisOmega*")
        if path.is_dir() or path == install_dir
    ]
    if str(install_dir).casefold() not in install_roots:
        install_roots.append(str(install_dir).casefold())

    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            wmi = win32com.client.GetObject("winmgmts:")
            for proc in wmi.ExecQuery("SELECT ProcessId, Name, ExecutablePath, CommandLine FROM Win32_Process"):
                name = str(getattr(proc, "Name", "") or "").casefold()
                if name == "jarwisomega_setup.exe":
                    continue
                exe_path = str(getattr(proc, "ExecutablePath", "") or "")
                command_line = str(getattr(proc, "CommandLine", "") or "")
                haystack = f"{exe_path}\n{command_line}".casefold()
                is_jarwis_process = name in {PROCESS_NAME.casefold(), "qtwebengineprocess.exe"} or "jarwisomega" in name
                if is_jarwis_process and any(root and root in haystack for root in install_roots):
                    process_ids.add(int(proc.ProcessId))
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass
    return process_ids


def kill_running_app(install_dir: Path) -> None:
    """Stop running JARWIS processes and their child process trees."""
    if os.name != "nt":
        return
    for _ in range(4):
        process_ids = installed_process_ids(install_dir)
        for pid in process_ids:
            try:
                run_hidden(["taskkill.exe", "/PID", str(pid), "/T", "/F"], timeout=10)
            except Exception:
                pass
        try:
            run_hidden(["taskkill.exe", "/IM", PROCESS_NAME, "/T", "/F"], timeout=10)
        except Exception:
            pass
        time.sleep(0.45)
        if not installed_process_ids(install_dir):
            return


def safe_extract(archive: zipfile.ZipFile, destination: Path) -> None:
    """Extract the payload while rejecting paths outside the install dir."""
    destination_root = destination.resolve()
    for member in archive.infolist():
        target = (destination / member.filename).resolve()
        try:
            target.relative_to(destination_root)
        except ValueError as exc:
            raise RuntimeError(f"Güvensiz paket yolu engellendi: {member.filename}") from exc
    archive.extractall(destination)


def remove_best_effort(path: Path) -> None:
    """Remove old install artifacts without failing the new installation."""
    if not path.exists():
        return
    for _ in range(5):
        try:
            shutil.rmtree(path)
            return
        except Exception:
            time.sleep(0.5)


def unique_install_sibling(install_dir: Path, prefix: str) -> Path:
    """Return a unique sibling directory under the JARWIS install parent."""
    install_parent = install_dir.parent.resolve()
    for attempt in range(100):
        candidate = install_dir.with_name(f"{prefix}{int(time.time())}.{os.getpid()}.{attempt}").resolve()
        try:
            candidate.relative_to(install_parent)
        except ValueError as exc:
            raise RuntimeError(f"Güvensiz kurulum hedefi engellendi: {candidate}") from exc
        if not candidate.exists():
            return candidate
        time.sleep(0.02)
    raise RuntimeError("Benzersiz kurulum klasörü oluşturulamadı.")


def rotate_existing_install(install_dir: Path) -> Path | None:
    """Move the current install aside so locked files cannot block extraction."""
    if not install_dir.exists():
        return None

    for attempt in range(20):
        backup_dir = unique_install_sibling(install_dir, OLD_DIR_PREFIX)
        try:
            install_dir.rename(backup_dir)
            return backup_dir
        except OSError:
            kill_running_app(install_dir)
            time.sleep(0.5)

    return None


def cleanup_old_installs(install_dir: Path, current_backup: Path | None = None) -> None:
    """Delete stale rotated install folders after a successful install."""
    parent = install_dir.parent
    if not parent.exists():
        return
    for prefix in (OLD_DIR_PREFIX, FALLBACK_DIR_PREFIX):
        for candidate in parent.glob(f"{prefix}*"):
            if candidate == install_dir or (current_backup and candidate == current_backup):
                continue
            remove_best_effort(candidate)


def install_payload(payload_zip: Path, install_dir: Path) -> Path:
    """Extract the portable bundle into the user install directory."""
    if not payload_zip.exists():
        raise FileNotFoundError(f"Installer payload bulunamadı: {payload_zip}")

    install_parent = install_dir.parent
    install_parent.mkdir(parents=True, exist_ok=True)

    kill_running_app(install_dir)
    backup_dir = rotate_existing_install(install_dir)
    target_dir = install_dir
    if install_dir.exists():
        target_dir = unique_install_sibling(install_dir, FALLBACK_DIR_PREFIX)
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(payload_zip, "r") as archive:
            safe_extract(archive, target_dir)
    except Exception:
        remove_best_effort(target_dir)
        if target_dir == install_dir and backup_dir and backup_dir.exists() and not install_dir.exists():
            try:
                backup_dir.rename(install_dir)
            except Exception:
                pass
        raise

    exe_path = target_dir / PROCESS_NAME
    if not exe_path.exists():
        raise FileNotFoundError(f"{APP_NAME} kurulamadı: {exe_path}")
    if backup_dir:
        remove_best_effort(backup_dir)
    cleanup_old_installs(target_dir, current_backup=backup_dir)
    return exe_path


def known_folder(csidl: int) -> Path | None:
    """Resolve a Windows shell folder by CSIDL."""
    if os.name != "nt":
        return None
    buffer = ctypes.create_unicode_buffer(260)
    result = ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buffer)
    if result != 0 or not buffer.value:
        return None
    return Path(buffer.value)


def create_shortcut(link_path: Path, target_path: Path, working_dir: Path) -> None:
    """Create a Windows shortcut using WScript.Shell when available."""
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortcut(str(link_path))
            shortcut.TargetPath = str(target_path)
            shortcut.WorkingDirectory = str(working_dir)
            shortcut.IconLocation = str(target_path)
            shortcut.Save()
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        # Shortcuts are convenience only; installation itself must not fail.
        pass


def create_shortcuts(exe_path: Path, install_dir: Path) -> None:
    """Create Desktop and Start Menu shortcuts if the shell permits it."""
    start_menu = known_folder(2)
    if start_menu:
        app_menu = start_menu / APP_NAME
        app_menu.mkdir(parents=True, exist_ok=True)
        create_shortcut(start_menu / f"{APP_NAME}.lnk", exe_path, install_dir)
        create_shortcut(app_menu / f"{APP_NAME}.lnk", exe_path, install_dir)

    desktop = known_folder(16)
    if desktop:
        create_shortcut(desktop / f"{APP_NAME}.lnk", exe_path, install_dir)


def launch_app(exe_path: Path, install_dir: Path) -> None:
    """Launch the installed app without opening any helper console."""
    subprocess.Popen(
        [str(exe_path)],
        cwd=str(install_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        startupinfo=hidden_startupinfo(),
    )


def show_error(message: str) -> None:
    """Show a native error dialog for installer failures."""
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, message, f"{APP_NAME} Setup", 0x10)
    else:
        print(message, file=sys.stderr)


def main() -> int:
    """Install the bundled JARWIS build and start it."""
    try:
        payload_zip = bundle_dir() / PAYLOAD_NAME
        install_dir = local_app_dir()
        exe_path = install_payload(payload_zip, install_dir)
        runtime_dir = exe_path.parent
        create_shortcuts(exe_path, runtime_dir)
        launch_app(exe_path, runtime_dir)
        return 0
    except Exception as exc:
        show_error(f"Kurulum tamamlanamadı:\n{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
