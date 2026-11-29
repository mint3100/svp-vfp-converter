#!/usr/bin/env python3
"""SynthV Studio project (.svp) -> VOX Factory project (.vfp), assembled from scratch.

The project is written the way VOX Factory 0.18.0 itself writes one: the same default track, device and
clip templates as the app, and its own rules for the parts that decide whether generation works:
  - lyrics -> syllables: Korean via the app's jamo tables, Japanese via wanakana + the app's respelling (vf_syllable.js)
  - "-" (hold) notes take the second half of the previous syllable (vf_syllable.js); never syllable "-"
  - clips are cut where the gap between notes is longer than one bar, as the app's MIDI import does
  - every note sits fully inside its clip; notes are sorted; no voice ID (instrument null)
VOX Factory has one tempo: notes are placed by absolute time from the SynthV tempo map, so an
instrumental that starts at 0 s stays in sync.

usage: python3 svp2vfp.py <in.svp> [-o out.vfp] [--inst audio] [--tracks "A,B"] [--tempo BPM] [--lang ko|ja] [--force]
(default output: <in>.vfp next to the svp; an existing file is not overwritten without --force)
"""
import argparse, copy, json, math, os, random, string, subprocess, sys, tempfile, wave, zipfile

TOOLS = os.path.dirname(os.path.abspath(__file__))
BLICK, PPQ = 705600000, 480
C5, PX, DC = 0.018, 0.004, 4 * 0.018          # app's note spacing constants
VERSION = "0.18.0"

# ---------------------------------------------------------------- default templates, as VOX Factory 0.18.0 writes them
TIMBRE = {k: [] for k in ("loudness", "intensity", "breathiness", "voicing", "gender", "tone_shift")}
CLIP_META = {"style": "Normal.A", "accent": "en-us", "transpose": 0, "harmonicRatio": 1, "pitchDetection": "Accurate"}
def clip_tpl(kind):
    return {"type": kind, "lengthType": "quarter" if kind == "vocal" else "time", "name": "", "startQuarter": 0,
            "offsetQuarter": 0, "length": 0, "noteBank": {}, "noteOrder": [], "pitchPointBank": {}, "pitchPointOrder": [],
            "timbreBank": copy.deepcopy(TIMBRE), "nextNoteIndex": 0, "useSource": True, "pinnedAudioDataOrder": [],
            "audioDataOrder": [], "audioDataQuarter": 0, "metadata": dict(CLIP_META)}
def note_tpl():
    return {"time": 0, "midi": 60, "name": "", "syllable": "", "velocity": 100 / 127, "duration": 0, "ticks": 0,
            "durationTicks": 0, "noteType": None, "vibratoDepth": None, "preBend": None, "postBend": None,
            "harmonicRatio": None, "correctionParam": {"modulation": 1, "center": 0},
            "vibratoParam": {"amplitude": 0, "frequency": 5, "start": 0, "phase": 0, "fadeIn": 0.2, "fadeOut": 0.2},
            "growlParam": {"start": 0, "duration": 0}}
def devices(on):
    return [
        {"type": "audioEffect", "name": "simpleCompressor", "state": {"on": on, "preset": "normal"},
         "params": {"mix": 0.5, "threshold": -21, "knee": 0, "ratio": 8, "attack": 0.005, "release": 0.05, "makeupGain": 4.5}},
        {"type": "audioEffect", "name": "simpleDeEsser", "state": {"on": on, "preset": "normal"},
         "params": {"frequency": 4120, "threshold": -28, "ratio": 16, "amount": 1, "splitMode": True}},
        {"type": "audioEffect", "name": "simpleEQ", "state": {"on": on, "preset": "lead"},
         "params": {"scale": 1, "highpassFreq": 70, "highpassQ": 1, "lowBandFreq": 600, "lowBandGain": -3, "lowBandQ": 1,
                    "lowMidBandFreq": 500, "lowMidBandGain": 0, "lowMidBandQ": 1, "midBandFreq": 750, "midBandGain": -3,
                    "midBandQ": 1, "highMidBandFreq": 1500, "highMidBandGain": 0, "highMidBandQ": 1, "highBandFreq": 10000,
                    "highBandGain": 1.5, "highBandQ": 0.3, "lowpassFreq": 20000, "lowpassQ": 1}},
        {"type": "audioEffect", "name": "simpleConvolver", "state": {"on": on, "preset": "stPatricksChurch2"},
         "params": {"mix": 0.25, "preDelay": 0.01, "impulseResponseKey": "reverbjs_StPatricksChurchPatringtonPosition2"}}]
AUDIO_VIEW = {"view": "waveform", "colormap": "Heated Metal", "window": "Hann", "windowSize": 1024, "hopSize": 256,
              "fMin": 27.5, "fMax": None, "levelMin": None, "levelMax": None, "levelScale": "dB", "numBins": 230, "binsPerOctave": 24}
COLORS = ["#7878f1", "#f17878", "#78c8f1", "#a078f1", "#f1b478", "#78f1a0"]

# ---------------------------------------------------------------- Korean syllables (VOX Factory spelling: onset + vowel + neutralised coda)
ONS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
NUC = ["ㅏ","ㅐ","ㅑ","ㅒ","ㅓ","ㅔ","ㅕ","ㅖ","ㅗ","ㅘ","ㅙ","ㅚ","ㅛ","ㅜ","ㅝ","ㅞ","ㅟ","ㅠ","ㅡ","ㅢ","ㅣ"]
COD = ["","ㅋ","ㅋ","ㅋ","ㄴ","ㄴ","ㄴ","ㅌ","ㄹ","ㄹ","ㄹ","ㄹ","ㄹ","ㄹ","ㄹ","ㄹ","ㅁ","ㅍ","ㅍ","ㅌ","ㅌ","ㅇ","ㅌ","ㅌ","ㅋ","ㅌ","ㅍ","ㅌ"]
D0 = {"ㄱ":"g","ㄲ":"kk","ㄴ":"n","ㄷ":"d","ㄸ":"tt","ㄹ":"r","ㅁ":"m","ㅂ":"b","ㅃ":"pp","ㅅ":"s","ㅆ":"ss","ㅇ":"ng","ㅈ":"j","ㅉ":"cc",
      "ㅊ":"ch","ㅋ":"k","ㅌ":"t","ㅍ":"p","ㅎ":"h","ㅏ":"a","ㅐ":"ae","ㅑ":"ya","ㅒ":"yae","ㅓ":"ah","ㅔ":"e","ㅕ":"yah","ㅖ":"ye",
      "ㅗ":"o","ㅘ":"wa","ㅙ":"wae","ㅚ":"we","ㅛ":"yo","ㅜ":"u","ㅝ":"wah","ㅞ":"we","ㅟ":"wi","ㅠ":"yu","ㅡ":"eu","ㅢ":"eui","ㅣ":"i"}
is_hangul = lambda c: 0xAC00 <= ord(c) <= 0xD7A3
is_kana = lambda c: 0x3040 <= ord(c) <= 0x30FF
def ko_syllable(ch):
    i = ord(ch) - 0xAC00
    s, o, a = i // 588, (i % 588) // 28, i % 28
    ons = D0[ONS[s]]; ons = "" if ons == "ng" else ons
    cod = D0.get(COD[a], ""); cod = "l" if cod == "r" else cod
    return ons + D0[NUC[o]] + cod

def node(mode, data):
    r = subprocess.run(["node", os.path.join(TOOLS, "vf_syllable.js"), mode], input=json.dumps(data, ensure_ascii=False),
                       capture_output=True, text=True, check=True, cwd=TOOLS)
    return json.loads(r.stdout)

# ---------------------------------------------------------------- SynthV reading
HOLD = {"-", "+", "+~", "ー"}                     # SynthV slur marks, Japanese long-vowel mark
SKIP = {"br", "cl", "sil", "sp", "pau", ""}
def read_svp(path):
    p = json.loads(open(path, "rb").read().rstrip(b"\x00").decode("utf-8"))
    lib = {g["uuid"]: g for g in p.get("library", [])}
    tracks = []
    for t in p["tracks"]:
        mr = t.get("mainRef", {})
        notes = [dict(n, onset=n["onset"] + mr.get("blickOffset", 0), pitch=n["pitch"] + mr.get("pitchOffset", 0))
                 for n in t["mainGroup"]["notes"]]
        for g in t.get("groups", []):
            if g.get("isMuted"): continue
            notes += [dict(n, onset=n["onset"] + g["blickOffset"], pitch=n["pitch"] + g.get("pitchOffset", 0))
                      for n in lib[g["groupID"]]["notes"]]
        notes.sort(key=lambda n: n["onset"])
        db = mr.get("database", {})
        tracks.append({"name": t["name"].strip() or "Vocal", "notes": notes, "mute": t.get("mixer", {}).get("mute", False),
                       "db_lang": db.get("languageOverride") or db.get("language") or ""})
    return p, tracks

def make_sec(tempo):
    tempo = sorted(tempo, key=lambda t: t["position"])
    def sec(blick):
        t = 0.0
        for i, tp in enumerate(tempo):
            nxt = tempo[i + 1]["position"] if i + 1 < len(tempo) else float("inf")
            if blick <= nxt: return t + (blick - tp["position"]) / BLICK * 60 / tp["bpm"]
            t += (nxt - tp["position"]) / BLICK * 60 / tp["bpm"]
    return sec

def main_tempo(tempo, notes):
    """the tempo under which most of the singing happens"""
    if len(tempo) == 1: return tempo[0]["bpm"]
    tempo = sorted(tempo, key=lambda t: t["position"]); w = {}
    for n in notes:
        i = max(k for k, tp in enumerate(tempo) if tp["position"] <= max(n["onset"], 0))
        w[tempo[i]["bpm"]] = w.get(tempo[i]["bpm"], 0) + n["duration"]
    return max(w, key=w.get)

# ---------------------------------------------------------------- conversion
def detect_lang(track, forced):
    if forced: return forced
    text = "".join(n["lyrics"] for n in track["notes"])
    ko, ja = sum(map(is_hangul, text)), sum(map(is_kana, text))
    if ko or ja: return "ko" if ko >= ja else "ja"
    return {"korean": "ko", "japanese": "ja"}.get(track["db_lang"], "ja")

def lyric_units(lyric, lang, warn):
    """-> list of (name, syllable) the SV note is sung as; [] = drop the note"""
    l = lyric.strip()
    if l in HOLD: return [("-", "-")]
    if l.lower() in SKIP or l.startswith("."):
        warn(f"'{l}' (breath/phoneme input) dropped"); return []
    if lang == "ko":
        if all(is_hangul(c) for c in l): return [(c, ko_syllable(c)) for c in l]
        warn(f"'{l}' is not hangul, used as written"); return [(l, l.lower())]
    if not any(map(is_kana, l)): warn(f"'{l}' is not kana, read as romaji")
    c = JA[l]
    return list(zip(c["names"], c["syl"]))

JA = {}
def prepare_ja(lyrics):
    """convert every distinct Japanese lyric in one node call"""
    todo = sorted({l.strip() for l in lyrics} - set(JA))
    todo = [l for l in todo if l not in HOLD and l.lower() not in SKIP and not l.startswith(".")]
    if todo:
        for l, c in zip(todo, node("ja", [l if any(map(is_kana, l)) else l.lower() for l in todo])): JA[l] = c

def convert_track(track, lang, sec, bpm, bar_q):
    warns = []
    if lang == "ja": prepare_ja(n["lyrics"] for n in track["notes"])
    raw = []                                            # (start s, end s, pitch, name, syllable)
    for n in track["notes"]:
        s0, s1 = sec(n["onset"]), sec(n["onset"] + n["duration"])
        units = lyric_units(n["lyrics"], lang, lambda m: warns.append(f"{s0:7.2f}s {m}"))
        if len(units) > 1: warns.append(f"{s0:7.2f}s '{n['lyrics']}' has {len(units)} syllables, note split evenly")
        for k, (nm, sy) in enumerate(units):
            a = s0 + (s1 - s0) * k / len(units); b = s0 + (s1 - s0) * (k + 1) / len(units)
            raw.append([a, b, int(n["pitch"]), nm, sy])
    # ticks at the single VOX Factory tempo; trim overlaps
    notes = []
    for a, b, pitch, nm, sy in raw:
        tk = int(round(a * bpm / 60 * PPQ)); te = int(round(b * bpm / 60 * PPQ))
        if notes and notes[-1]["ticks"] + notes[-1]["durationTicks"] > tk:
            prev = notes[-1]
            if tk <= prev["ticks"]:
                warns.append(f"{a:7.2f}s '{nm}' starts on top of '{prev['name']}', dropped"); continue
            warns.append(f"{a:7.2f}s '{prev['name']}' overlapped the next note, shortened")
            prev["durationTicks"] = tk - prev["ticks"]
        notes.append({"ticks": tk, "durationTicks": max(1, te - tk), "midi": pitch, "name": nm, "syllable": sy})
    fin = node("finalize", [{"name": n["name"], "syllable": n["syllable"]} for n in notes])
    for n, f in zip(notes, fin): n.update(syllable=f["syllable"], ons=f["ons"])
    # a hold after a syllable without a vowel (e.g. Japanese "ん" -> "ng") gets an empty half and would be skipped:
    # lengthen the note before it over the hold instead
    merged = []
    for n in notes:
        if n["name"] == "-" and not n["syllable"] and merged and merged[-1]["syllable"]:
            p = merged[-1]; p["durationTicks"] = n["ticks"] + n["durationTicks"] - p["ticks"]
            warns.append(f"{n['ticks']/PPQ*60/bpm:7.2f}s hold after '{p['name']}' ({p['syllable']}, no vowel) merged into that note")
            continue
        merged.append(n)
    notes = merged
    for i, n in enumerate(notes):
        if not n["syllable"]: warns.append(f"{n['ticks']/PPQ*60/bpm:7.2f}s note '{n['name']}' has no syllable (hold with nothing before it)")
    # the app's spacing check: note i is skipped at synthesis if a later note starts too soon after it
    t = lambda k: k / PPQ * 60 / bpm
    for i, n in enumerate(notes):
        for m in notes[i + 1:]:
            d = t(m["ticks"]) - t(n["ticks"])
            if d >= DC: break
            if d < m["ons"] * C5 + PX:
                warns.append(f"{t(n['ticks']):7.2f}s '{n['name']}' is followed too closely by '{m['name']}' ({d*1000:.0f} ms): VOX Factory will skip it"); break
    # clips: the app's cutClipAutoIntervals (cut where the gap is longer than one bar)
    prev_end = 0.0
    cuts = [[0.0, None]]
    for i, n in enumerate(notes):
        h = n["ticks"] / PPQ; g = prev_end if i else 0.0
        if bar_q < h - g:
            f = math.floor(h / bar_q) * bar_q
            if f > cuts[-1][0]:
                cuts[-1][1] = math.ceil(g / bar_q) * bar_q if i else f
                cuts.append([f, None])
        prev_end = (n["ticks"] + n["durationTicks"]) / PPQ
    cuts[-1][1] = prev_end                             # the app ends the last clip at the last note's end
    clips = []
    for a, b in cuts:
        inside = [n for n in notes if a * PPQ <= n["ticks"] and n["ticks"] + n["durationTicks"] <= b * PPQ]
        if inside: clips.append((a, b, inside))
    assert sum(len(c[2]) for c in clips) == len(notes), "a note fell outside every clip"
    return clips, notes, warns

def build(svp_path, out, inst=None, only=None, bpm=None, lang=None):
    p, tracks = read_svp(svp_path)
    tempo = p["time"]["tempo"]; sec = make_sec(tempo)
    meter = p["time"]["meter"][0]; num, den = meter["numerator"], meter["denominator"]
    bar_q = num * 4 / den
    sel = [t for t in tracks if t["notes"] and (only is None or t["name"] in only) and (only is not None or not t["mute"])]
    if not sel: sys.exit("no vocal track with notes selected; tracks: " + ", ".join(repr(t["name"]) for t in tracks))
    bpm = bpm or main_tempo(tempo, [n for t in sel for n in t["notes"]])
    sid = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(11))
    ctr = {"tr": 0, "cl": 0, "no": 0, "de": 0, "au": 0}
    def key(kind):
        ctr[kind] += 1; return f"{sid}-{kind}{ctr[kind]}"
    proj = {"version": VERSION, "projectName": os.path.splitext(os.path.basename(out))[0], "tempo": bpm,
            "timeSignature": [num, den], "loop": [0, 16], "master": {"volume": 1, "pan": 0},
            "trackBank": {}, "trackOrder": [], "selectedTrackBank": [], "selectedClipBank": [], "selectedNoteBank": [],
            "audioDataBank": {}}
    def new_track(kind, name, color, dev_on):
        t = {"type": kind, "name": name, "instrument": None, "h": 3, "color": color, "volume": 1, "pan": 0, "solo": False,
             "mute": False, "arm": False, "clipBank": {}, "clipOrder": [], "devicePreset": "leadVocal", "deviceBank": {},
             "deviceOrder": [], "audioViewProperty": dict(AUDIO_VIEW)}
        for d in devices(dev_on):
            k = key("de"); t["deviceBank"][k] = d; t["deviceOrder"].append(k)
        k = key("tr"); proj["trackBank"][k] = t; proj["trackOrder"].append(k)
        return t
    report = []
    for ti, tr in enumerate(sel):
        lg = detect_lang(tr, lang)
        clips, notes, warns = convert_track(tr, lg, sec, bpm, bar_q)
        vt = new_track("vocal", tr["name"], COLORS[ti % len(COLORS)], True)
        for a, b, inside in clips:
            c = clip_tpl("vocal")
            c.update(name=" ".join(n["name"] for n in inside), startQuarter=a, offsetQuarter=a, length=b - a)
            c["metadata"]["accent"] = {"ko": "ko-kr", "ja": "ja-jp"}[lg]
            for n in sorted(inside, key=lambda n: n["ticks"]):
                x = note_tpl()
                x.update(time=n["ticks"] / PPQ * 60 / bpm, midi=n["midi"], name=n["name"], syllable=n["syllable"],
                         duration=n["durationTicks"] / PPQ * 60 / bpm, ticks=n["ticks"], durationTicks=n["durationTicks"])
                k = key("no"); c["noteBank"][k] = x; c["noteOrder"].append(k)
            k = key("cl"); vt["clipBank"][k] = c; vt["clipOrder"].append(k)
        report.append((tr["name"], lg, notes, clips, warns))
    if inst:
        tmp = tempfile.mkdtemp(); wav = os.path.join(tmp, "inst.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", inst, "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", wav], check=True)
        with wave.open(wav) as w: frames, sr, ch = w.getnframes(), w.getframerate(), w.getnchannels()
        ctr["au"] += 1; akey = f"{sid}-au{ctr['au']}.wav"
        proj["audioDataBank"][akey] = {"sampleRate": sr, "numberOfChannels": ch, "sampleLength": frames}
        at = new_track("audio", "Inst", "#78a0f1", False)
        c = clip_tpl("audio")
        c.update(name=os.path.splitext(os.path.basename(inst))[0], length=frames / sr, sourceAudioDataKey=akey,
                 audioDataKey=akey, audioDataOrder=[akey])
        k = key("cl"); at["clipBank"][k] = c; at["clipOrder"].append(k)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr(zipfile.ZipInfo("resources/"), b"")
        if inst: z.write(wav, f"resources/{akey}")
        z.writestr("project.json", json.dumps(proj, ensure_ascii=False, separators=(",", ":")))
    return proj, report, bpm

def verify(proj):
    """re-open the written project and check what generation depends on"""
    bad = []
    for tid in proj["trackOrder"]:
        t = proj["trackBank"][tid]
        if t["type"] != "vocal": continue
        if t["instrument"] is not None: bad.append(f"{t['name']}: voice ID set")
        for cid in t["clipOrder"]:
            c = t["clipBank"][cid]; ns = [c["noteBank"][k] for k in c["noteOrder"]]
            lo, hi = c["offsetQuarter"] * PPQ, (c["offsetQuarter"] + c["length"]) * PPQ
            if any(n["ticks"] < lo or n["ticks"] + n["durationTicks"] > hi for n in ns): bad.append(f"{cid}: note outside clip")
            if any(n["syllable"] in ("", "-") for n in ns): bad.append(f"{cid}: empty or '-' syllable")
            if [n["ticks"] for n in ns] != sorted(n["ticks"] for n in ns): bad.append(f"{cid}: notes not sorted")
    return bad

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("svp"); ap.add_argument("-o", "--out")
    ap.add_argument("--inst", help="instrumental audio to add as an 'Inst' track at 0 s")
    ap.add_argument("--tracks", help="comma-separated SynthV track names (default: every unmuted track with notes)")
    ap.add_argument("--tempo", type=float, help="VOX Factory tempo (default: the tempo most of the singing is in)")
    ap.add_argument("--lang", choices=["ko", "ja"], help="lyric language (default: detected from the lyrics)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing output file")
    a = ap.parse_args()
    out = a.out or os.path.splitext(a.svp)[0] + ".vfp"
    if os.path.exists(out) and not a.force: sys.exit(f"{out} exists (use -o or --force)")
    proj, report, bpm = build(a.svp, out, a.inst, a.tracks.split(",") if a.tracks else None, a.tempo, a.lang)
    print(f"{out}\n  VOX Factory {VERSION} | tempo {bpm} | time signature {proj['timeSignature']} | voice ID none")
    for name, lg, notes, clips, warns in report:
        print(f"  track '{name}' ({lg}): {len(notes)} notes, {sum(n['name'] == '-' for n in notes)} holds, {len(clips)} clips "
              + " ".join(f"[{a:g}-{b:g}q:{len(i)}]" for a, b, i in clips))
        for w in warns: print("    !", w)
    bad = verify(proj)
    print("  check:", "OK (notes inside clips, sorted, no empty/'-' syllables, no voice ID)" if not bad else bad)
    sys.exit(1 if bad else 0)
