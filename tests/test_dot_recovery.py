"""Regression tests for local PAGE XML extension (synthetic data only)."""
import csv
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from src.segmentation.sinai_dot_recovery import process, read_points, local


def get_lines(path):
    root = ET.parse(path).getroot()
    return [read_points(e) for e in root.iter() if local(e.tag) == "TextLine"]


def polygon_mask(points, size):
    mask = np.zeros(size, dtype=np.uint8)
    cv2.fillPoly(mask, [points.astype(np.int32)], 255)
    return mask


class DotRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.base = Path(self.t.name)
        h, w = 130, 220
        image = np.full((h, w, 3), 240, np.uint8)
        # Well inside the 5%-95% horizontal span, outside but close to line 1.
        cv2.circle(image, (100, 35), 2, (0, 0, 0), -1)
        cv2.rectangle(image, (35, 54), (185, 60), (0, 0, 0), -1)
        self.image = self.base / "folio.png"
        Image.fromarray(image).save(self.image)
        self.xml = self.base / "folio.xml"
        self.xml.write_text(
            '<?xml version="1.0" encoding="utf-8"?>'
            '<PcGts><Page imageWidth="220" imageHeight="130">'
            '<TextRegion id="region"><TextLine id="one">'
            '<Coords points="30,40 190,40 190,65 30,65"/>'
            '<TextEquiv><Unicode>النص</Unicode></TextEquiv></TextLine>'
            '</TextRegion></Page></PcGts>', encoding="utf-8")
        self.row = {"document_id": "1", "page": "folio.xml",
                    "selected_xml": str(self.xml), "selected_image": str(self.image)}

    def test_source_never_modified_and_transcription_preserved(self):
        original = self.xml.read_bytes()
        result = process(self.row, self.base / "output", 12, .4, .1, 0)
        self.assertEqual(self.xml.read_bytes(), original)
        result_xml = Path(result["proposed_xml"])
        self.assertTrue(result_xml.is_file())
        self.assertIn("النص", result_xml.read_text())
        self.assertEqual(result["source_xml_sha256"],
                         __import__("hashlib").sha256(original).hexdigest())

    def test_no_loss_of_original_polygon_pixels(self):
        original = get_lines(self.xml)[0]
        result = process(self.row, self.base / "output", 12, .4, .1, 0)
        changed = get_lines(Path(result["proposed_xml"]))[0]
        old = polygon_mask(original, (130, 220))
        new = polygon_mask(changed, (130, 220))
        self.assertEqual(np.count_nonzero((old != 0) & (new == 0)), 0)

    def test_reject_neighbor_overlap_in_output(self):
        tree = ET.parse(self.xml)
        region = next(e for e in tree.iter() if local(e.tag) == "TextRegion")
        line = ET.SubElement(region, "TextLine", id="neighbor")
        ET.SubElement(line, "Coords", points="30,25 190,25 190,38 30,38")
        tree.write(self.xml, encoding="utf-8", xml_declaration=True)
        original_lines = get_lines(self.xml)
        result = process(self.row, self.base / "output", 12, .4, .1, 0)
        updated = get_lines(Path(result["proposed_xml"]))
        exclusion = polygon_mask(original_lines[1], (130, 220))
        new_mask = polygon_mask(updated[0], (130, 220))
        old_mask = polygon_mask(original_lines[0], (130, 220))
        self.assertEqual(np.count_nonzero((new_mask != 0) & (old_mask == 0) & (exclusion != 0)), 0)


if __name__ == "__main__":
    unittest.main()
