import json
from pathlib import Path
import shutil
import tempfile
import unittest

import avblind as a

FONT=Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")

class Grading(unittest.TestCase):
    def test_strict_types(self):
        e={"codes":["K111","K222","K333"],"pulses":[1,0,2],"matches":[True,False,True]}
        v={**e,"audio_reviewed":True,"video_reviewed":True}
        self.assertTrue(a.grade(v,e))
        self.assertFalse(a.grade({**v,"pulses":[True,0,2]},e))
        self.assertFalse(a.grade({**v,"matches":[1,0,1]},e))
        self.assertFalse(a.grade({**v,"audio_reviewed":False},e))
        self.assertFalse(a.grade({**v,"comment":"irrelevant"},e))

    def test_duplicate_key_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"r.json";p.write_text('{"x":1,"x":2}')
            with self.assertRaisesRegex(ValueError,"Duplicate"):
                a.read_json(p)

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and FONT.is_file(),
                     "Requires FFmpeg and local test font")
class Media(unittest.TestCase):
    def test_real_media_and_blind_scoring(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);suite=root/"suite";answers=root/"responses";answers.mkdir()
            status=a.prepare(suite,FONT)
            self.assertEqual(status["clips"],3)
            self.assertTrue(status["decoded_audio_verified"])
            self.assertEqual(set(p.name for p in suite.iterdir()),{"clips","answers.json","prompt.txt"})
            m=a.read_json(suite/"answers.json")
            self.assertEqual(len({c["video_hash"] for c in m["clips"]}),1)
            matched=next(r for r in m["clips"] if all(r["expected"]["matches"]))
            # A vision-only guess, same audible counts for all identical images,
            # must fail. These are fixture responses, not actual model output.
            guess={**matched["expected"],"audio_reviewed":True,"video_reviewed":True}
            for c in m["clips"]:
                (answers/(c["id"]+".json")).write_text(json.dumps(guess))
            self.assertEqual(a.score(suite,answers)["passed"],1)
            for c in m["clips"]:
                (answers/(c["id"]+".json")).write_text(json.dumps(
                    {**c["expected"],"audio_reviewed":True,"video_reviewed":True}))
            self.assertTrue(a.score(suite,answers)["screening_passed"])
            (answers/"extra.json").write_text("{}")
            with self.assertRaisesRegex(ValueError,"Exactly one"):
                a.score(suite,answers)
            (answers/"extra.json").unlink()
            p=suite/"clips"/(m["clips"][0]["id"]+".mp4")
            with p.open("ab") as f:f.write(b"tampered")
            with self.assertRaisesRegex(ValueError,"altered"):
                a.score(suite,answers)
            with self.assertRaisesRegex(ValueError,"already exists"):
                a.prepare(suite,FONT)

if __name__=="__main__":
    unittest.main()
