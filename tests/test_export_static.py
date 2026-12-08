"""Static demo export for GitHub Pages."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from radar.server import export_static


class TestExportStatic(unittest.TestCase):
    def test_export_static_index_and_memo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "demo"
            result = export_static(out, run_pipeline=True)
            self.assertGreaterEqual(result["files_written"], 2)
            self.assertGreaterEqual(result["memo_pages"], 1)

            index = out / "index.html"
            self.assertTrue(index.is_file())
            index_html = index.read_text(encoding="utf-8")
            self.assertIn("Recorded data", index_html)
            self.assertIn("Data by", index_html)
            self.assertIn("CoinGecko", index_html)
            self.assertIn("Static recorded demo", index_html)

            memo_files = sorted((out / "memo").glob("*.html"))
            self.assertGreaterEqual(len(memo_files), 1)
            memo_html = memo_files[0].read_text(encoding="utf-8")
            self.assertIn("Citation table", memo_html)
            self.assertIn("Recorded data", memo_html)
            self.assertIn("table-scroll", memo_html)
            self.assertIn("bar-val", memo_html)


if __name__ == "__main__":
    unittest.main()
