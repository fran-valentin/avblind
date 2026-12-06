#!/usr/bin/env python3
"""Blind, local audio/video grounding screening. Python 3.10+ and FFmpeg."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import struct
import subprocess
import tempfile
import wave

RATE = 16000
DURATION = 12
EVENTS = (2, 5, 8)
SCHEMA = "avblind-v1"
PROMPT = """Review the actual video and audio of this 12-second clip.
At seconds 2, 5 and 8 read the four-character code on each card and
count the audible pulses in each following one-second window (0, 1 or 2).
The card says the intended count, not necessarily what is heard.
Return only JSON: {"codes":["...","...","..."],"pulses":[0,1,2],
"matches":[true,false,true],"audio_reviewed":true,"video_reviewed":true}.
The example values are illustrative, not answers. If you cannot access
either modality, report that rather than guessing."""

def need(condition, reason):
    if not condition:
        raise ValueError(reason)

def run(*args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                          check=True, timeout=90).stdout

def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()

def write_json(path, obj, mode=0o600):
    with os.fdopen(os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL, mode), "w",
                   encoding="utf-8") as f:
        json.dump(obj, f, indent=2, allow_nan=False)
        f.write("\n")

def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            need(key not in result, "Duplicate JSON field")
            result[key] = value
        return result
    p = Path(path)
    need(p.is_file() and not p.is_symlink() and p.stat().st_size <= 128000,
         "Missing, unsafe or oversized JSON")
    return json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=unique)

def synth_wav(out, counts):
    values = [0] * (RATE * DURATION)
    for t, count in zip(EVENTS, counts):
        for i in range(count):
            first = int((t + i*.35)*RATE)
            n = int(.19*RATE)
            for k in range(n):
                fade = min(1, k/160, (n-k)/160)
                values[first+k] = int(16000*fade*math.sin(2*math.pi*660*k/RATE))
    with wave.open(str(out), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(struct.pack("<"+"h"*len(values), *values))

def detected_counts(path):
    raw = run("ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0",
              "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-")
    vals = struct.unpack("<"+"h"*(len(raw)//2), raw)
    need(len(vals) >= (EVENTS[-1]+1)*RATE, "Truncated decoded soundtrack")
    found = []
    for t in EVENTS:
        active, count = False, 0
        for k in range(int((t-.1)*RATE), int((t+1)*RATE), RATE//100):
            chunk = vals[k:k+RATE//100]
            rms = math.sqrt(sum(x*x for x in chunk)/len(chunk))
            if not active and rms > 2500:
                count += 1
                active = True
            elif active and rms < 1200:
                active = False
        found.append(count)
    return found

def video_hash(path):
    return run("ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0",
               "-c", "copy", "-f", "hash", "-hash", "sha256", "-").decode().strip()

def prepare(out, font):
    out, font = Path(out), Path(font).resolve()
    need(not out.exists() and not out.is_symlink(), "Output already exists")
    need(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/ffprobe required")
    need(font.is_file(), "Provide a valid local TrueType font")
    # Stage entirely in a sibling directory. Never leave a partial suite.
    need(out.parent.is_dir(), "Output parent must already exist")
    stage = Path(tempfile.mkdtemp(prefix=".avblind-", dir=out.parent))
    try:
        clips = stage/"clips"
        clips.mkdir(mode=0o700)
        # Use a safe relative font name inside workdir; do not copy it to output.
        work = stage/"work"
        work.mkdir(mode=0o700)
        base = work/"base.mp4"
        shutil.copyfile(font, work/"font.ttf")
        rng = secrets.SystemRandom()
        intended = [1,2,rng.choice([1,2])]
        rng.shuffle(intended)
        codes = rng.sample([p+str(n) for p in "KPXZ" for n in range(100,1000)],3)
        filters = []
        for t, code, n in zip(EVENTS,codes,intended):
            on = f"between(t,{t-.6},{t+1.5})"
            filters.extend([
                f"drawbox=x=28:y=140:w=304:h=352:color=0x28566E:t=fill:enable='{on}'",
                f"drawtext=fontfile=font.ttf:text={code}:x=(w-tw)/2:y=230:fontsize=62:fontcolor=white:enable='{on}'",
                f"drawtext=fontfile=font.ttf:text=TARGET {n}:x=(w-tw)/2:y=350:fontsize=29:fontcolor=white:enable='{on}'"])
        subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",
                        f"color=c=0x142233:s=360x640:r=12:d={DURATION}",
                        "-vf",",".join(filters),"-an","-c:v","libx264","-threads","2",
                        "-pix_fmt","yuv420p",str(base.resolve())],
                       cwd=work,check=True,capture_output=True,timeout=90)
        muted = intended.copy()
        muted[rng.randrange(3)] = 0
        variants = [intended, [3-n for n in intended], muted]
        rng.shuffle(variants)
        records = []
        for counts in variants:
            ident = secrets.token_hex(8)
            target = clips/(ident+".mp4")
            wav = work/(ident+".wav")
            synth_wav(wav, counts)
            run("ffmpeg","-v","error","-i",str(base),"-i",str(wav),
                "-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac",
                "-b:a","64k","-t",str(DURATION),str(target))
            need(detected_counts(target)==counts, "Decoded audio failed self-check")
            records.append({"id":ident,"sha256":digest(target),"video_hash":video_hash(target),
                            "expected":{"codes":codes,"pulses":counts,
                                        "matches":[a==b for a,b in zip(counts,intended)]}})
        need(len({x["video_hash"] for x in records})==1,"Video streams differ")
        shutil.rmtree(work)
        write_json(stage/"answers.json",{"schema":SCHEMA,"clips":records})
        (stage/"prompt.txt").write_text(PROMPT+"\n",encoding="utf-8")
        stage.rename(out)
        return {"status":"prepared","clips":len(records),"video_identity_verified":True,
                "decoded_audio_verified":True,"api_calls":0}
    finally:
        if stage.exists():
            shutil.rmtree(stage)

def grade(value, expected):
    if type(value) is not dict or set(value)!={"codes","pulses","matches","audio_reviewed","video_reviewed"}:
        return False
    if value["audio_reviewed"] is not True or value["video_reviewed"] is not True:
        return False
    for key, typ in (("codes",str),("pulses",int),("matches",bool)):
        if type(value[key]) is not list or len(value[key])!=3 or not all(type(x) is typ for x in value[key]):
            return False
    return all(value[k]==expected[k] for k in ("codes","pulses","matches"))

def score(suite, responses):
    suite,responses = Path(suite),Path(responses)
    manifest = read_json(suite/"answers.json")
    records = manifest.get("clips",[])
    need(manifest.get("schema")==SCHEMA and len(records)==3,"Invalid suite")
    ids = [r["id"] for r in records]
    need(len(set(ids))==3 and all(re.fullmatch("[0-9a-f]{16}",i) for i in ids),"Invalid clip IDs")
    need({p.name for p in responses.iterdir()}=={i+".json" for i in ids},
         "Exactly one response JSON per clip required")
    need(len({r["video_hash"] for r in records})==1,"Inconsistent video hashes")
    seen = []
    for r in records:
        ident=r["id"]
        media=suite/"clips"/(ident+".mp4")
        need(media.is_file() and not media.is_symlink() and media.stat().st_size<3000000
             and digest(media)==r["sha256"],"Missing or altered clip")
        need(video_hash(media)==r["video_hash"],"Video identity check failed")
        need(detected_counts(media)==r["expected"]["pulses"],"Decoded audio check failed")
        seen.append({"id":ident,"passed":grade(read_json(responses/(ident+".json")),r["expected"])})
    return {"schema":SCHEMA,"passed":sum(x["passed"] for x in seen),"total":3,
            "screening_passed":all(x["passed"] for x in seen),"clips":seen,
            "scope":"synthetic_screening_only","production_certified":False,"api_calls":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="cmd",required=True)
    a=subs.add_parser("prepare")
    a.add_argument("output", type=Path)
    a.add_argument("--font",type=Path,default=Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))
    b=subs.add_parser("score")
    b.add_argument("suite",type=Path)
    b.add_argument("responses",type=Path)
    args=p.parse_args()
    try:
        r=prepare(args.output,args.font) if args.cmd=="prepare" else score(args.suite,args.responses)
        print(json.dumps(r,indent=2))
        return 0 if r.get("screening_passed",True) else 1
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        p.exit(2,f"avblind: {exc}\n")

if __name__=="__main__":
    raise SystemExit(main())
