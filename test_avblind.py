import json
from pathlib import Path
import shutil
import subprocess
import sys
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

    def test_nonfinite_json_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"r.json";p.write_text('{"x":NaN}')
            with self.assertRaisesRegex(ValueError,"Non-finite"):
                a.read_json(p)

class Diagnostics(unittest.TestCase):
    expected={"codes":["K111","K222","K333"],"pulses":[1,0,2],
              "matches":[True,False,True]}
    def valid(self):
        return {**self.expected,"audio_reviewed":True,"video_reviewed":True}

    def test_correct_and_field_failures_are_separate(self):
        row,vector=a.response_metrics(self.valid(),self.expected)
        self.assertTrue(row["passed"])
        self.assertEqual(row["failure_reasons"],[])
        self.assertEqual(vector,[1,0,2])
        self.assertEqual(row["accuracy"]["codes"],{"correct":3,"observed":3,"expected":3})
        self.assertNotIn("K111", json.dumps(row))
        for override,field,correct in [({"codes":["X111","K222","K333"]},"codes",2),
                                       ({"pulses":[2,0,2]},"pulses",2),
                                       ({"matches":[True,True,True]},"matches",2)]:
            with self.subTest(field=field):
                row,_=a.response_metrics({**self.valid(),**override},self.expected)
                self.assertFalse(row["passed"])
                self.assertEqual(row["response_state"],"valid")
                self.assertEqual(row["accuracy"][field],
                                 {"correct":correct,"observed":3,"expected":3})
                self.assertEqual(row["failure_reasons"],[field+"_incorrect"])
                for other in set(a.FIELDS)-{field}:
                    self.assertEqual(row["accuracy"][other]["correct"],3)

    def test_refused_modality_is_a_claim_not_a_perception_score(self):
        row,vector=a.response_metrics({**self.valid(),"audio_reviewed":False},self.expected)
        self.assertFalse(row["passed"])
        self.assertEqual(row["response_state"],"valid")
        self.assertEqual(row["modality_claims"],{"audio_reviewed":False,"video_reviewed":True})
        self.assertEqual(row["accuracy"]["pulses"]["correct"],3)
        self.assertEqual(row["failure_reasons"],["audio_reviewed_false"])
        self.assertEqual(vector,[1,0,2])

    def test_partial_invalid_items_not_silently_incorrect(self):
        value=self.valid()
        del value["codes"]
        value["pulses"]=[True,0,9]
        value["matches"]=[1,False,True]
        value["video_reviewed"]=1
        row,vector=a.response_metrics(value,self.expected)
        self.assertFalse(row["passed"])
        self.assertEqual(row["response_state"],"invalid_schema")
        self.assertEqual(row["accuracy"],{
            "codes":{"correct":0,"observed":0,"expected":3},
            "pulses":{"correct":1,"observed":1,"expected":3},
            "matches":{"correct":2,"observed":2,"expected":3}})
        self.assertIsNone(vector)
        self.assertIsNone(row["modality_claims"]["video_reviewed"])
        self.assertIn("missing_field:codes",row["failure_reasons"])
        self.assertIn("pulses_unavailable",row["failure_reasons"])

    def test_short_array_no_ambiguous_positional_credit(self):
        row,vector=a.response_metrics({**self.valid(),"pulses":[1,0]},self.expected)
        self.assertEqual(row["accuracy"]["pulses"],{"correct":0,"observed":0,"expected":3})
        self.assertIsNone(vector)
        self.assertFalse(row["passed"])

    def test_invalid_response_shape_and_extra_keys_do_not_pass(self):
        for v in ([], None, 1, {**self.valid(),"comment":"not part of schema"}):
            with self.subTest(v=v):
                row,_=a.response_metrics(v,self.expected)
                self.assertFalse(row["passed"])
                self.assertEqual(row["response_state"],"invalid_schema")

    def test_missing_and_malformed_states_do_not_supply_values(self):
        for state in ("missing","malformed_or_unsafe_json","unreadable"):
            with self.subTest(state=state):
                row,vector=a.response_metrics(None,self.expected,state)
                self.assertEqual(row["response_state"],state)
                self.assertFalse(row["passed"])
                self.assertIsNone(vector)
                self.assertIn("response_"+state,row["failure_reasons"])
                self.assertTrue(all(x["observed"]==0 for x in row["accuracy"].values()))

    def test_distinct_predictions_without_correctness_are_not_grounding_proof(self):
        expected_vectors=([1,2,1],[2,1,2],[0,2,1])
        guesses=[[0,0,0],[1,1,1],[2,2,2]]
        records=[{"expected":{**self.expected,"pulses":v}} for v in expected_vectors]
        rows=[a.response_metrics({**r["expected"],"pulses":guess,
                                  "audio_reviewed":True,"video_reviewed":True},r["expected"])[0]
              for r,guess in zip(records,guesses)]
        report=a.diagnostic_summary(records,rows,guesses)
        self.assertEqual(report["pulse_vector_pairs_same_video"],{
            "expected_distinct_pairs":3,"observed_pairs":3,
            "distinct_predictions":3,"both_vectors_correct":0})
        self.assertTrue(report["claims_and_distinction_do_not_prove_audio_or_video_access"])
        self.assertFalse(any(r["passed"] for r in rows))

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
            same=a.score(suite,answers)
            self.assertEqual(same["passed"],1)
            diagnostic=same["diagnostics"]
            self.assertEqual(diagnostic["accuracy"]["codes"],
                             {"correct":9,"observed":9,"expected":9})
            self.assertEqual(diagnostic["pulse_vector_pairs_same_video"],{
                "expected_distinct_pairs":3,"observed_pairs":3,
                "distinct_predictions":0,"both_vectors_correct":0})
            for c in m["clips"]:
                (answers/(c["id"]+".json")).write_text(json.dumps(
                    {**c["expected"],"audio_reviewed":True,"video_reviewed":True}))
            correct=a.score(suite,answers)
            self.assertTrue(correct["screening_passed"])
            self.assertEqual(correct["diagnostics"]["accuracy"],{
                k:{"correct":9,"observed":9,"expected":9} for k in a.FIELDS})
            self.assertEqual(correct["diagnostics"]["pulse_vector_pairs_same_video"],{
                "expected_distinct_pairs":3,"observed_pairs":3,
                "distinct_predictions":3,"both_vectors_correct":3})
            self.assertTrue(correct["diagnostics"]["claims_and_distinction_do_not_prove_audio_or_video_access"])
            # The report does not disclose private answer values.
            for code in matched["expected"]["codes"]:
                self.assertNotIn(code,json.dumps(correct))

            # Real files exercise partial diagnostics; strict scoring still
            # rejects missing inputs. CLI emits exit 2, not a successful gate.
            first,second,third=m["clips"]
            (answers/(first["id"]+".json")).unlink()
            (answers/(second["id"]+".json")).write_text('{"codes":')
            partial={**third["expected"],"audio_reviewed":True,"video_reviewed":False}
            del partial["matches"]
            (answers/(third["id"]+".json")).write_text(json.dumps(partial))
            with self.assertRaisesRegex(ValueError,"Exactly one"):
                a.score(suite,answers)
            result=subprocess.run([sys.executable,"-B",a.__file__,"score",str(suite),
                                   str(answers),"--allow-incomplete"],
                                  capture_output=True,text=True,check=False,timeout=90)
            self.assertEqual(result.returncode,2,result.stderr)
            incomplete=json.loads(result.stdout)
            self.assertFalse(incomplete["screening_passed"])
            self.assertFalse(incomplete["response_input_complete"])
            self.assertEqual(incomplete["diagnostics"]["response_states"],{
                "valid":0,"invalid_schema":1,"missing":1,"malformed_or_unsafe_json":1,
                "unreadable":0})
            self.assertEqual(incomplete["diagnostics"]["accuracy"],{
                "codes":{"correct":3,"observed":3,"expected":9},
                "pulses":{"correct":3,"observed":3,"expected":9},
                "matches":{"correct":0,"observed":0,"expected":9}})
            self.assertEqual(incomplete["diagnostics"]["pulse_vector_pairs_same_video"],{
                "expected_distinct_pairs":3,"observed_pairs":0,
                "distinct_predictions":0,"both_vectors_correct":0})
            self.assertEqual(incomplete["diagnostics"]["modality_claims"]["video_reviewed"],
                             {"reported_true":0,"reported_false":1,"unavailable":2,"expected":3})
            for c in m["clips"]:
                (answers/(c["id"]+".json")).write_text(json.dumps(
                    {**c["expected"],"audio_reviewed":True,"video_reviewed":True}))

            (answers/"extra.json").write_text("{}")
            with self.assertRaisesRegex(ValueError,"Exactly one"):
                a.score(suite,answers)
            with self.assertRaisesRegex(ValueError,"Exactly one"):
                a.score(suite,answers,allow_incomplete=True)
            (answers/"extra.json").unlink()
            # Malformed manifest must not produce deceptively small denominators.
            original=(suite/"answers.json").read_text()
            m["clips"][0]["expected"]["codes"].pop()
            (suite/"answers.json").write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError,"Invalid expected values"):
                a.score(suite,answers,allow_incomplete=True)
            (suite/"answers.json").write_text(original)
            p=suite/"clips"/(m["clips"][0]["id"]+".mp4")
            with p.open("ab") as f:f.write(b"tampered")
            with self.assertRaisesRegex(ValueError,"altered"):
                a.score(suite,answers)
            with self.assertRaisesRegex(ValueError,"already exists"):
                a.prepare(suite,FONT)

if __name__=="__main__":
    unittest.main()
