import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"StudioApp"))
from commons_search import queries, eligible, relevance, search
from historical_library import normalized, digest_image, remember, lookup, acquire, export_attribution
from PIL import Image
import io

class HistoricalTests(unittest.TestCase):
    def candidate(self):
        return dict(id="1",title="Harappan pottery India",description="Harappan ceramic vessel",creator="Museum",license="CC BY 4.0",license_url="https://creativecommons.org/licenses/by/4.0/",source="https://commons.wikimedia.org/wiki/File:Pottery.jpg",url="https://upload.wikimedia.org/example.jpg",width=1920,height=1080)
    def test_queries(self):
        self.assertEqual(queries("pottery","Pottery\nceramic"),["pottery","ceramic"])
    def test_license(self):
        page={"pageid":1,"imageinfo":[{"mime":"image/jpeg","url":"https://upload.wikimedia.org/a.jpg","descriptionurl":"https://commons.wikimedia.org/wiki/File:A.jpg","extmetadata":{"LicenseShortName":{"value":"CC BY-NC 4.0"}}}]}
        self.assertIsNone(eligible(page))
        page["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"]="Public domain"
        self.assertIsNotNone(eligible(page))
    def test_ranking(self):
        c=self.candidate()
        self.assertGreater(relevance(c,"Harappan pottery"),relevance(c,"Roman coins"))
    def test_exclusion(self):
        with patch("commons_search.fetch_query",return_value=[self.candidate()]):
            self.assertEqual(search("pottery",exclude=["1"])["candidates"],[])
            self.assertEqual(len(search("pottery","ceramic")["candidates"]),1)
    def test_library(self):
        with tempfile.TemporaryDirectory() as tmp, patch("historical_library.DB",Path(tmp)/"test.sqlite3"):
            b=io.BytesIO()
            Image.new("RGB",(20,20),"red").save(b,format="PNG")
            data=normalized(b.getvalue())
            meta=dict(self.candidate(),original_digest=digest_image(data))
            remember(data,meta)
            self.assertEqual(lookup("1")[0],data)
    def test_duplicate_prevention_and_attribution(self):
        with tempfile.TemporaryDirectory() as tmp, patch("historical_library.DB",Path(tmp)/"test.sqlite3"):
            project=Path(tmp)/"IH-001";project.mkdir();(project/"Images").mkdir();(project/"OriginalImages").mkdir()
            b=io.BytesIO();Image.new("RGB",(20,20),"red").save(b,format="PNG");data=normalized(b.getvalue())
            candidate=dict(self.candidate(),original_digest=digest_image(data),method="commons")
            with patch("historical_library.request",return_value=data):
                downloaded,meta=acquire(candidate,project,"IH-001.01.01")
            self.assertEqual(downloaded,data)
            (project/"Images"/"IH-001.01.01.png").write_bytes(data)
            import hashlib,json
            (project/"ImageGenerated.json").write_text(json.dumps({"IH-001.01.01":{"sha":hashlib.sha256(data).hexdigest(),"approved":True,"provenance":meta}}),encoding="utf8")
            rows=export_attribution(project);self.assertEqual(rows[0]["license"],"CC BY 4.0")
            with self.assertRaises(ValueError):acquire(candidate,project,"IH-001.01.02")

if __name__=="__main__":
    unittest.main()
