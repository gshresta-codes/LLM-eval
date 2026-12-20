"""Rebuild LLM_Evaluation_Report.docx from the files in this folder.

usage: python report/build_report.py [--gate report/data/gate-dev.json] [--pilot runs/pilot]
                                     [--out LLM_Evaluation_Report.docx]

Steps: draw the nine figures and three file excerpts as SVG pages (charts.py), screenshot them to PNG with a headless
Chromium-based browser (Chrome, Chromium or Edge), lay out the document (layout.py) on top of
the Word template in template/, and zip the result.

The browser is found on PATH or through the CHROME environment variable. Under WSL a Windows
browser (msedge.exe / chrome.exe) works too; paths are converted with wslpath.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

BROWSERS = [
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "msedge", "chrome",
    "/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe",
]


def find_browser():
    for name in ([os.environ["CHROME"]] if os.environ.get("CHROME") else []) + BROWSERS:
        path = shutil.which(name) or (name if Path(name).is_file() else None)
        if path:
            return path
    sys.exit("No Chrome, Chromium or Edge found. Install one or set CHROME to its path.")


def win_path(p):
    return subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True, check=True).stdout.strip()


def screenshot(browser, html_dir, png_dir):
    """Screenshot every chart page at 2x. A Windows browser under WSL gets a Windows temp folder,
    because it cannot always write into the Linux file system."""
    windows = browser.lower().endswith(".exe")
    if windows:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-Command", "[IO.Path]::GetTempPath()"],
                             capture_output=True, text=True, check=True).stdout.strip()
        work = Path(subprocess.run(["wslpath", out], capture_output=True, text=True,
                                   check=True).stdout.strip()) / "llm-eval-report-build"
    else:
        work = Path(tempfile.mkdtemp(prefix="llm-eval-report-"))
    work.mkdir(parents=True, exist_ok=True)
    try:
        for html in sorted(html_dir.glob("*.html")):
            w, h = (html.with_suffix(".size").read_text().strip().split(",") + ["800", "600"])[:2]
            shutil.copy(html, work / html.name)
            src, png = work / html.name, work / (html.stem + ".png")
            png.unlink(missing_ok=True)
            fmt = win_path if windows else str
            subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                            "--force-device-scale-factor=2", f"--window-size={w},{h}",
                            f"--user-data-dir={fmt(work / 'profile')}", f"--screenshot={fmt(png)}",
                            ("file:///" + fmt(src).replace("\\", "/")) if windows else src.as_uri()],
                           capture_output=True, timeout=90)
            if not png.is_file():
                sys.exit(f"The browser did not produce {png.name}.")
            shutil.copy(png, png_dir / png.name)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def package(src, out):
    names = sorted((p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file()),
                   key=lambda n: (n != "[Content_Types].xml", n))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:  # fixed timestamps, so two builds of the same inputs are byte-identical
            z.writestr(zipfile.ZipInfo(n, date_time=(2026, 1, 1, 0, 0, 0)), (src / n).read_bytes(),
                       compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(out) as z:
        for n in names:
            if n.endswith((".xml", ".rels")):
                ET.fromstring(z.read(n))
    return len(names)


def build(gate, out, png_dir=None, pilot=ROOT / "runs" / "pilot"):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        art = tmp / "artifact"
        art.mkdir()
        shutil.copy(gate, art / "dev.json")
        subprocess.run([sys.executable, "-I", str(HERE / "charts.py"), str(art), str(tmp / "charts"),
                        str(pilot)],
                       check=True, stdout=subprocess.DEVNULL)
        if png_dir is None:
            png_dir = tmp / "png"
            png_dir.mkdir()
            screenshot(find_browser(), tmp / "charts", png_dir)
        subprocess.run([sys.executable, "-I", str(HERE / "layout.py"), str(HERE / "template"), str(png_dir),
                        str(tmp / "doc"), str(pilot)], check=True, stdout=subprocess.DEVNULL)
        return package(tmp / "doc", out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gate", type=Path, default=HERE / "data" / "gate-dev.json",
                    help="result file from the CI regression check (default: the 13 Dec 2026 run)")
    ap.add_argument("--pilot", type=Path, default=ROOT / "runs" / "pilot",
                    help="pilot experiment folder the pilot figures and text read (default: runs/pilot)")
    ap.add_argument("--out", type=Path, default=ROOT / "LLM_Evaluation_Report.docx")
    ap.add_argument("--png-dir", type=Path, help="use these figure PNGs instead of rendering them")
    args = ap.parse_args(argv)
    parts = build(args.gate, args.out, args.png_dir, args.pilot)
    print(f"wrote {args.out} ({parts} parts)")


if __name__ == "__main__":
    main()
