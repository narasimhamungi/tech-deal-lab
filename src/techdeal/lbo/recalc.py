"""Recalculate the workbook so formula values are stored in the file.

openpyxl writes formulas without results. To read values back (for the
Python cross-check, the charts and the memo) the workbook is opened by a
spreadsheet engine that calculates and saves it:

* LibreOffice, headless, through a one-line Basic macro (Linux, macOS,
  Windows; `soffice` on PATH or in the default install folder);
* Excel through COM on Windows (pip install pywin32), if LibreOffice is
  not installed.

Either way the file is rewritten in place. The workbook is also flagged to
recalculate fully when Excel opens it.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path

MACRO = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE script:module PUBLIC "-//OpenOffice.org//DTD OfficeDocument 1.0//EN" "module.dtd">
<script:module xmlns:script="http://openoffice.org/2000/script" script:name="Module1" script:language="StarBasic">
    Sub RecalculateAndSave()
      ThisComponent.calculateAll()
      ThisComponent.store()
      ThisComponent.close(True)
    End Sub
</script:module>"""

WINDOWS_SOFFICE = [Path(os.environ.get(v, "")) / "LibreOffice" / "program" / "soffice.exe"
                   for v in ("ProgramFiles", "ProgramFiles(x86)")]


class RecalcError(RuntimeError):
    pass


def find_soffice() -> str | None:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    if platform.system() == "Windows":
        for p in WINDOWS_SOFFICE:
            if p.is_file():
                return str(p)
    mac = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    return str(mac) if mac.is_file() else None


def _libreoffice(path: Path, soffice: str, timeout: int) -> None:
    with tempfile.TemporaryDirectory(prefix="techdeal-lo-") as tmp:
        profile = Path(tmp).resolve().as_uri()
        subprocess.run([soffice, "--headless", "--terminate_after_init", f"-env:UserInstallation={profile}"],
                       capture_output=True, timeout=timeout, check=False)
        macro_dir = Path(tmp) / "user" / "basic" / "Standard"
        if not macro_dir.is_dir():
            raise RecalcError("LibreOffice did not create a user profile; nothing was recalculated")
        (macro_dir / "Module1.xba").write_text(MACRO, encoding="utf-8")
        before = path.stat().st_mtime_ns
        proc = subprocess.run(
            [soffice, "--headless", "--norestore", f"-env:UserInstallation={profile}",
             "vnd.sun.star.script:Standard.Module1.RecalculateAndSave?language=Basic&location=application",
             str(path)], capture_output=True, text=True, timeout=timeout, check=False)
        if proc.returncode != 0:
            raise RecalcError(f"LibreOffice exited {proc.returncode}: {proc.stderr.strip()[:500]}")
        if path.stat().st_mtime_ns == before:
            raise RecalcError("LibreOffice did not rewrite the workbook (is another instance running?)")


def _excel(path: Path) -> None:
    try:
        import win32com.client  # type: ignore
    except ImportError as exc:
        raise RecalcError("install LibreOffice, or pip install pywin32 to recalculate with Excel") from exc
    app = win32com.client.DispatchEx("Excel.Application")   # a private instance, not the user's open Excel
    try:
        app.Visible = False
        app.DisplayAlerts = False
        wb = app.Workbooks.Open(str(path.resolve()))
        app.CalculateFull()
        wb.Save()
        del wb                       # release the workbook before closing it
        app.Workbooks.Close()
    finally:
        app.Quit()
        # Excel disconnects its objects on Quit, so releasing this last proxy raises RPC_E_DISCONNECTED
        # (0x80010108) inside COM, which COM handles. See the pytest options in pyproject.toml.
        del app


def recalc(path: Path, engine: str = "auto", timeout: int = 180) -> str:
    """Recalculate in place; returns the engine used."""
    path = Path(path)
    if engine in ("auto", "libreoffice"):
        soffice = find_soffice()
        if soffice:
            _libreoffice(path, soffice, timeout)
            return "libreoffice"
        if engine == "libreoffice":
            raise RecalcError("LibreOffice (soffice) not found")
    if engine in ("auto", "excel") and platform.system() == "Windows":
        _excel(path)
        return "excel"
    raise RecalcError("no spreadsheet engine found: install LibreOffice (or Excel + pywin32 on Windows)")


def engine_available() -> bool:
    if find_soffice():
        return True
    if platform.system() == "Windows":
        import importlib.util
        return importlib.util.find_spec("win32com") is not None
    return False
