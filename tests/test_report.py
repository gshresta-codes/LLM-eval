"""The report generator in report/ builds a valid Word file (no browser needed: stub figures)."""

import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "report"))
import build_report  # noqa: E402

FIGURES = ["fig1_pipeline", "fig2_uncertainty", "fig3_units", "fig4_latency", "fig5_price",
           "fig6_pilot_passrate", "fig7_pilot_squares", "fig8_pilot_cost", "fig9_pilot_latency",
           "snap1_pilot_criteria", "snap2_criteria_bars", "snap3_pilot_manifest"]


def tiny_png(path, w=1300, h=600):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = zlib.compress(b"".join(b"\x00" + b"\xff\xff\xff" * w for _ in range(h)))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


class ReportBuildTests(unittest.TestCase):
    def test_charts_write_every_figure(self):
        with tempfile.TemporaryDirectory() as tmp:
            art = Path(tmp) / "art"
            art.mkdir()
            (art / "dev.json").write_bytes((ROOT / "report/data/gate-dev.json").read_bytes())
            subprocess.run([sys.executable, "-I", str(ROOT / "report/charts.py"), str(art), str(Path(tmp) / "c")],
                           check=True, capture_output=True)
            self.assertEqual(sorted(p.stem for p in (Path(tmp) / "c").glob("*.html")), FIGURES)
            self.assertEqual(len(list((Path(tmp) / "c").glob("*.size"))), len(FIGURES))

    def test_build_makes_a_valid_docx_with_every_figure(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "png"
            png.mkdir()
            for name in FIGURES:
                tiny_png(png / f"{name}.png")
            out = Path(tmp) / "report.docx"
            build_report.build(ROOT / "report/data/gate-dev.json", out, png_dir=png)
            with zipfile.ZipFile(out) as z:
                self.assertEqual(z.namelist()[0], "[Content_Types].xml")
                self.assertIn("word/document.xml", z.namelist())
                for name in FIGURES:
                    self.assertIn(f"word/media/{name}.png", z.namelist())
                doc = z.read("word/document.xml").decode("utf-8")
            self.assertIn("Can a cheaper model", doc)
            self.assertEqual(doc.count("<wp:inline"), len(FIGURES))


if __name__ == "__main__":
    unittest.main()
