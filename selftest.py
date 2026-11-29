#!/usr/bin/env python3
"""Self test: build a small SynthV project, convert it to VOX Factory and back, and check the round trip.

The test project has Korean and Japanese tracks with hold notes ("-"), a tempo change, short gaps and rests,
so it exercises syllable spelling, the hold rule, clip cutting and the reverse conversion.
usage: python3 selftest.py
"""
import json, os, subprocess, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import vfp2svp                                   # reuse its SynthV templates
BLICK = 705600000

def build_svp(path):
    svp = {"version": 203, "uuid": vfp2svp.uid(),
           "time": {"meter": [{"index": 0, "numerator": 4, "denominator": 4}],
                    "tempo": [{"position": 0, "bpm": 90.0}, {"position": 8 * BLICK, "bpm": 120.0}], "startTimeSeconds": 0.0},
           "library": [], "tracks": [], "renderConfig": {}, "projectMixer": {"linkRoomSettings": True},
           "loopBegin": 0, "loopEnd": 0, "loopEnabled": False}
    songs = {"korean": (["가", "나", "-", "다", "라", "-", "-", "마", "바", "사", "앙", "-"], 60),
             "japanese": (["きょ", "う", "-", "かっ", "た", "ん", "-", "の", "は", "る", "ー", "よ"], 64)}
    for k, (lang, (lyrics, base)) in enumerate(songs.items()):
        t = vfp2svp.track(f"{lang} test", k, lang)
        pos = 8 * BLICK
        for i, l in enumerate(lyrics):
            dur = BLICK // 2
            gap = 0 if l in "-ー" else (BLICK // 32 if i % 3 else 0)       # some tiny gaps
            if i == 7: gap = 6 * BLICK                                         # a long rest -> a second clip
            pos += gap
            t["mainGroup"]["notes"].append(vfp2svp.sv_note(pos, dur, base + (i % 5), l))
            pos += dur
        svp["tracks"].append(t)
    json.dump(svp, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return svp

def run(*args):
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True)
    print(r.stdout.rstrip())
    if r.returncode: print(r.stderr); sys.exit("FAILED: " + " ".join(args))

def main():
    tmp = tempfile.mkdtemp()
    src, vfp, back = (os.path.join(tmp, n) for n in ("test.svp", "test.vfp", "back.svp"))
    build_svp(src)
    run(os.path.join(HERE, "svp2vfp.py"), src, "-o", vfp)
    run(os.path.join(HERE, "vfp2svp.py"), vfp, "-o", back)
    proj = json.loads(zipfile.ZipFile(vfp).read("project.json"))
    syl = {proj["trackBank"][t]["name"]: [c["noteBank"][k]["syllable"] for c in proj["trackBank"][t]["clipBank"].values() for k in c["noteOrder"]]
           for t in proj["trackOrder"]}
    print("  syllables:", json.dumps(syl, ensure_ascii=False))
    assert all("-" not in s and "" not in s for s in syl.values()), "hold notes must not keep '-' as syllable"
    a = json.load(open(src, encoding="utf-8")); b = json.load(open(back, encoding="utf-8"))
    for ta, tb in zip(a["tracks"], b["tracks"]):
        src_notes = ta["mainGroup"]["notes"]
        # expected: "ー" becomes "-", and a hold after "ん" (no vowel) is merged into the "ん" note
        exp = [n for i, n in enumerate(src_notes) if not (n["lyrics"] in "-ー" and i and src_notes[i - 1]["lyrics"] == "ん")]
        la = [n["lyrics"] if n["lyrics"] != "ー" else "-" for n in exp]
        lb = [n["lyrics"] for n in tb["mainGroup"]["notes"]]
        assert [n["pitch"] for n in exp] == [n["pitch"] for n in tb["mainGroup"]["notes"]], ta["name"]
        assert la == lb, (ta["name"], la, lb)
    print("selftest OK: svp -> vfp -> svp keeps every note's pitch and lyric (a hold after ん is merged); no '-' syllables in the vfp")

if __name__ == "__main__":
    main()
