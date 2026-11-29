#!/usr/bin/env python3
"""VOX Factory project (.vfp) -> SynthV Studio 2 project (.svp), the reverse of svp2vfp.py.

- every VOX Factory vocal track -> one SynthV track, all its notes in the track's main group
- notes: only the notes a clip actually shows (VOX Factory clips can carry copies of notes outside their window);
  position = ticks + (startQuarter - offsetQuarter); lyric = the note's name ("-" stays a SynthV slur)
- notes never overlap, and silences up to --gap ticks (default 1/32 note) are closed,
  and a '+'/'-' note is always joined to the note before it (SynthV does not sing '+' after a silence), so SynthV does not ask
  to clean up "short silences and/or overlapping notes"; '+' (next syllable of the word) and '-' (slur) are SynthV's own
- tempo / time signature: VOX Factory's single tempo
- voice: left empty (SynthV's own "no voice" database entry); languageOverride = the clip accent's language
- audio tracks (e.g. Inst): the audio is extracted next to the .svp and loaded as a SynthV instrumental track
- not carried over (no SynthV equivalent): VOX Factory voice, timbre curves, per-note vibrato/bend, rendered vocals;
  hand-drawn pitch points are reported
usage: python3 vfp2svp.py <in.vfp> [-o out.svp] [--force]
"""
import argparse, copy, json, os, sys, uuid, wave, zipfile

BLICK, PPQ = 705600000, 480
ACCENT_LANG = {"ko-kr": "korean", "ja-jp": "japanese", "en-us": "english", "zh-cn": "mandarin"}

# ---------------------------------------------------------------- SynthV Studio 2 templates (as SV2 saves them, version 203)
TAKES = {"activeTakeId": 0, "takes": [{"id": 0, "seedDuration": 0, "seedPitch": 0, "seedTimbre": 0, "liked": False}]}
NO_VOICE = {"name": "", "language": "", "languageOverride": "", "backendType": "", "version": "-2"}
PARAMS = ["pitchDelta", "vibratoEnv", "loudness", "tension", "breathiness", "voicing", "gender", "toneShift", "mouthOpening"]
MIXER = {"gainDecibel": 0.0, "pan": 0.0, "mute": False, "solo": False, "display": True, "fxPresetName": "",
         "fxParams": {"room": {"enabled": False, "positionX": 0.0, "positionY": 0.0, "size": 15.0, "reflectionGain": 0.0},
                      "postRoomEq": {"enabled": False, "filters": [{"freq": 117.69999694824219, "gain": 0.0, "q": 0.709999978542328},
                                                                   {"freq": 692.7999877929688, "gain": 0.0, "q": 0.709999978542328},
                                                                   {"freq": 4077.699951171875, "gain": 0.0, "q": 0.709999978542328}],
                                     "lowShelf": {"freq": 25.0, "gain": 0.0}},
                      "compressor": {"enabled": False, "attack": 0.0, "ratio": 4.0, "threshold": -10.0},
                      "reverb": {"enabled": False, "type": "clean", "preDelay": 0.050000000745058, "decay": 1.0, "dryWetRatio": 0.5}}}
COLORS = ["ff7db235", "ff4794cb", "ffd6604c", "ffa36ad4", "ffe0a83a", "ff3fbfa0"]
uid = lambda: str(uuid.uuid4())

def group(name):
    return {"name": name, "uuid": uid(), "parameters": {p: {"mode": "cubic", "points": []} for p in PARAMS},
            "vocalModes": {}, "pitchControls": [], "notes": [], "musicalScale": {"type": "Major", "root": "C"}}
def track(name, order, language="", audio=None, offset=0):
    g = group("main")
    db = dict(NO_VOICE, languageOverride=language)
    ref = {"uuid": uid(), "groupID": g["uuid"], "blickAbsoluteBegin": 0, "blickAbsoluteEnd": -1, "blickOffset": offset,
           "pitchOffset": 0, "mute": False, "isInstrumental": audio is not None}
    if audio: ref["audio"] = audio
    ref.update({"database": db, "dictionary": "",
                "voice": {"vocalModeInherited": True, "vocalModePreset": "", "vocalModeParams": {}, "choirSeatingSeparation": 0.699999988079071},
                "voicePresetName": "", "takes": copy.deepcopy(TAKES), "timestampLMR": 0, "timestampLRSR": 0})
    return {"name": name, "dispColor": COLORS[order % len(COLORS)], "dispOrder": order, "renderEnabled": False,
            "mixer": copy.deepcopy(MIXER), "mainGroup": g, "mainRef": ref, "groups": []}
def sv_note(onset, duration, pitch, lyric):
    return {"uuid": uuid.uuid4().hex[:16], "musicalType": "singing", "lyrics": lyric, "phonemes": "", "accent": "",
            "onset": onset, "duration": duration, "pitch": pitch, "detune": 0,
            "attributes": {"muted": False, "evenSyllableDuration": True}, "takes": copy.deepcopy(TAKES)}

# ---------------------------------------------------------------- conversion
def visible_notes(clip):
    """notes fully inside the clip window, in project quarters (the app's isContained)"""
    lo, hi = clip["offsetQuarter"] * PPQ, (clip["offsetQuarter"] + clip["length"]) * PPQ
    shift = (clip["startQuarter"] - clip["offsetQuarter"]) * PPQ
    for k in clip["noteOrder"]:
        n = clip["noteBank"][k]
        if lo <= n["ticks"] and n["ticks"] + n["durationTicks"] <= hi:
            yield n["ticks"] + shift, n

def convert(vfp, out, gap=60):
    z = zipfile.ZipFile(vfp)
    proj = json.loads(z.read("project.json").decode("utf-8"))
    bpm = proj["tempo"]; num, den = proj.get("timeSignature", [4, 4])
    q2b = lambda ticks: int(round(ticks / PPQ * BLICK))
    svp = {"version": 203, "uuid": uid(),
           "time": {"meter": [{"index": 0, "numerator": num, "denominator": den}], "tempo": [{"position": 0, "bpm": bpm}],
                    "startTimeSeconds": 0.0},
           "library": [], "tracks": [],
           "renderConfig": {"destination": "", "filename": os.path.splitext(os.path.basename(out))[0], "numChannels": 1,
                            "aspirationFormat": "noAspiration", "bitDepth": 24, "sampleRate": 48000, "exportMixDown": True,
                            "exportPitch": False, "bypassPan": False, "bypassGain": False, "bypassEffects": False},
           "projectMixer": {"linkRoomSettings": True}, "loopBegin": 0, "loopEnd": 0, "loopEnabled": False}
    report = []
    for tid in proj["trackOrder"]:
        t = proj["trackBank"][tid]
        if t["type"] == "vocal":
            seen, notes, accents, pitch_pts, warns = set(), [], {}, 0, []
            for cid in t["clipOrder"]:
                c = t["clipBank"][cid]
                pitch_pts += len(c.get("pitchPointOrder", []))
                for tk, n in visible_notes(c):
                    key = (round(tk), n["midi"])
                    if key in seen: continue
                    seen.add(key)
                    lyric = (n.get("name") or "").strip()
                    if not lyric:
                        sy = (n.get("syllable") or "").strip()
                        at = f"{t['name']} {round(tk) / PPQ * 60 / bpm:.2f}s"
                        if not sy:                       # VOX Factory does not sing a note without a syllable either
                            warns.append(f"{at}: note without lyric or syllable dropped"); continue
                        warns.append(f"{at}: note has no lyric, used VOX Factory spelling '{sy}' (check it)")
                        lyric = sy
                    notes.append([round(tk), n["durationTicks"], n["midi"], lyric])
                    a = c["metadata"].get("accent", "en-us"); accents[a] = accents.get(a, 0) + 1
            notes.sort()
            trimmed = closed = joined = 0
            for a, b in zip(notes, notes[1:]):
                g = round(b[0] - (a[0] + a[1]), 6)                                     # VF durations can be fractional ticks
                if g < 0: a[1] = max(1, b[0] - a[0]); trimmed += 1                    # SynthV notes must not overlap
                elif g > 0 and b[3] in ("+", "-"):                                     # '+'/'-' after a silence is not sung
                    a[1] = b[0] - a[0]; joined += 1                                      # in SynthV: join it to its word
                    if g > PPQ / 2: warns.append(f"{t['name']} {b[0] / PPQ * 60 / bpm:.2f}s: '{a[3]}' extended over a {g / PPQ:.2f}-beat rest to reach its '{b[3]}'")
                elif 0 < g <= gap + 1e-6: a[1] = b[0] - a[0]; closed += 1                     # SynthV flags short silences
            # language: from the lyrics' script when they are hangul/kana (a clip's accent can disagree, e.g. a
            # Korean "우" choir on an en-us clip), otherwise from the clips' accent
            text = "".join(n[3] for n in notes)
            ko = sum(0xAC00 <= ord(ch) <= 0xD7A3 for ch in text); ja = sum(0x3040 <= ord(ch) <= 0x30FF for ch in text)
            if ko or ja: lang = "korean" if ko >= ja else "japanese"
            else: lang = ACCENT_LANG.get(max(accents, key=accents.get), "") if accents else ""
            latin = [n[3] for n in notes if lang in ("korean", "japanese") and n[3] not in ("+", "-") and n[3].isascii()]
            if latin: warns.append(f"{t['name']}: {len(latin)} Latin-letter lyric(s) in a {lang} track, SynthV may not pronounce them: {sorted(set(latin))}")
            st = track(t["name"], len(svp["tracks"]), lang)
            st["mainGroup"]["notes"] = [sv_note(q2b(tk), q2b(dt), int(m), l) for tk, dt, m, l in notes]
            svp["tracks"].append(st)
            report.append(f"vocal '{t['name']}': {len(notes)} notes, {sum(n[3] == '-' for n in notes)} holds, language {lang or '-'}, voice empty"
                          + (f", {trimmed} overlaps trimmed" if trimmed else "")
                          + (f", {joined} '+'/'-' notes joined to their word" if joined else "")
                          + (f", {closed} short gaps (<= {gap} ticks) closed" if closed else "")
                          + (f", {pitch_pts} hand-drawn pitch points not carried over" if pitch_pts else ""))
            report += ["  ! " + w for w in warns]
        elif t["type"] == "audio":
            for k, cid in enumerate(t["clipOrder"]):
                c = t["clipBank"][cid]; key = c.get("sourceAudioDataKey") or c.get("audioDataKey")
                if not key or f"resources/{key}" not in z.namelist(): continue
                ext = os.path.splitext(key)[1]
                dst = os.path.splitext(out)[0] + f"_{t['name']}{'_' + str(k + 1) if k else ''}{ext}"
                open(dst, "wb").write(z.read(f"resources/{key}"))
                meta = proj.get("audioDataBank", {}).get(key, {})
                dur = meta["sampleLength"] / meta["sampleRate"] if meta.get("sampleRate") else 0.0
                if not dur and ext == ".wav":
                    with wave.open(dst) as w: dur = w.getnframes() / w.getframerate()
                beats = [i * 60 / bpm for i in range(int(dur * bpm / 60) + 1)]
                audio = {"filename": os.path.abspath(dst), "duration": dur, "bpm": bpm, "alternativeBPMs": [bpm], "beatLocations": beats}
                # audio clip start in the timeline; the part before audioDataQuarter is silent in VOX Factory
                offset = q2b((c["startQuarter"] - c.get("offsetQuarter", 0) + c.get("audioDataQuarter", 0)) * PPQ)
                svp["tracks"].append(track(t["name"], len(svp["tracks"]), audio=audio, offset=offset))
                report.append(f"audio '{t['name']}': {os.path.basename(dst)} ({dur:.1f}s) at {offset / BLICK * 60 / bpm:.2f}s")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(svp, f, ensure_ascii=False, separators=(",", ":"))
    return svp, report

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("vfp"); ap.add_argument("-o", "--out")
    ap.add_argument("--force", action="store_true", help="overwrite an existing output file")
    ap.add_argument("--gap", type=int, default=60,
                    help="close silences up to this many ticks (480 = quarter; default 60 = 1/32 note; 0 = keep)")
    a = ap.parse_args()
    out = a.out or os.path.splitext(a.vfp)[0] + ".svp"
    if os.path.exists(out) and not a.force: sys.exit(f"{out} exists (use -o or --force)")
    svp, report = convert(a.vfp, out, a.gap)
    print(f"{out}\n  SynthV version 203 | tempo {svp['time']['tempo'][0]['bpm']} | meter {svp['time']['meter'][0]['numerator']}/{svp['time']['meter'][0]['denominator']}")
    for r in report: print("  " + r)
