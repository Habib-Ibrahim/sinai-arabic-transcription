"""Regression test for PAGE XML namespace/tag parsing in review exporter."""
import tempfile
import unittest
from pathlib import Path
from scripts.export_reviewed_pagexml import regions

class ReviewedExportTests(unittest.TestCase):
    def test_regions_reads_namespaced_line(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "folio.xml"
            path.write_text(
                '<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15">'
                '<Page imageWidth="100" imageHeight="100"><TextRegion id="r">'
                '<TextLine id="line1"><Coords points="1,2 40,2 40,12 1,12"/>'
                '<TextEquiv><Unicode>عربي</Unicode></TextEquiv></TextLine>'
                '</TextRegion></Page></PcGts>', encoding="utf-8")
            tree, found = regions(path)
            self.assertIn("line1", found)
            self.assertEqual(found["line1"].get("points"), "1,2 40,2 40,12 1,12")

if __name__ == "__main__":
    unittest.main()
