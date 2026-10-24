import unittest
import xml.etree.ElementTree as ET
from src.sinai_htr.audit import evaluate

class TestAudit(unittest.TestCase):
    def test_missing_text_and_short_line(self):
        lines = []
        for i in range(5):
            right=25 if i == 4 else 110
            unicode = "" if i == 4 else "<TextEquiv><Unicode>سلام</Unicode></TextEquiv>"
            lines.append(f'<TextLine id="l{i}"><Coords points="10,{i*20} {right},{i*20} {right},{i*20+10} 10,{i*20+10}"/>{unicode}</TextLine>')
        xml = '<PcGts><Page imageWidth="200" imageHeight="200"><TextRegion id="r">'+"".join(lines)+'</TextRegion></Page></PcGts>'
        proposals = evaluate(ET.ElementTree(ET.fromstring(xml)))
        self.assertTrue(any(x["line_id"]=="l4" and x["type"]=="geometry_review" for x in proposals))
        self.assertTrue(any(x["line_id"]=="l4" and x["type"]=="transcription_review" for x in proposals))
        self.assertTrue(all(x["status"]=="review_required" for x in proposals))

if __name__=="__main__":
    unittest.main()
