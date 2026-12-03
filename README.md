# svp-vfp-converter

**Synthesizer V Studio 프로젝트(.svp) ↔ VOX Factory 프로젝트(.vfp) 변환기**

SynthV에서 만든 보컬 프로젝트를 VOX Factory로, VOX Factory 프로젝트를 SynthV로 옮겨 줍니다.
노트 · 가사 · 템포 · 반주(Inst) 트랙을 옮기고, 각 프로그램이 "생성/재생이 되는" 형태로 맞춰 줍니다.

> English summary: Two command-line tools that convert vocal projects between Synthesizer V Studio 2 (`.svp`) and
> VOX Factory (`.vfp`). Notes, lyrics (Korean / Japanese / English), tempo and an instrumental track are carried over,
> and the output follows each app's own rules so that VOX Factory can generate every clip and SynthV opens the
> project without a clean-up prompt. Built with Claude (Anthropic).

> 🖥️ **macOS 앱**: 명령줄 없이 쓰려면 [SVP-VFP Converter (macOS)](https://github.com/mint3100/svp-vfp-converter-macos)를 쓰세요.
> 같은 변환 규칙을 Swift로 옮긴 앱이라 Python·Node.js 없이 동작하고, 결과도 이 스크립트와 같습니다.
> [내려받기 (dmg)](https://github.com/mint3100/svp-vfp-converter-macos/releases/latest)

---

## 🤖 Claude로 만들었습니다

이 프로젝트의 코드, 파일 형식 분석, 변환 규칙 정리, 이 README는 **Anthropic의 Claude**(Claude Code)와 함께 작성했습니다.

- 파일 구조 분석, 앱 동작 확인, 스크립트 작성과 자동 검증은 Claude가 했습니다.
- 변환된 파일을 **실제 SynthV Studio 2와 VOX Factory에서 열어 생성·재생되는지 확인**하는 일은 사람이 했습니다.
- 확인 중에 발견된 문제(일부 구간만 생성됨, SynthV의 정리 경고창, 소리가 안 나는 `+` 노트 등)를 Claude가 원인 분석 후 규칙으로 반영하는 방식으로 다듬었습니다. 아래 [변환 과정](#변환-과정)과 [문제 해결 기록](#문제-해결-기록)이 그 과정입니다.

---

## ⚠️ 비공식 도구입니다

- Dreamtonics(Synthesizer V)나 AudAi(VOX Factory)와 관계없는 **비공식** 도구입니다.
- 공개 문서가 없는 파일 형식을 실제 파일과 앱 동작을 관찰해서 맞춘 것이라, **앱이 업데이트되면 동작하지 않을 수 있습니다.**
- 확인한 버전
  - Synthesizer V Studio 2 Pro — 프로젝트 형식 `version 203`
  - VOX Factory 2026.11 — 프로젝트 형식 `0.18.0`
- 변환 결과는 항상 앱에서 직접 확인하고, 원본 프로젝트는 따로 보관하세요.

---

## 필요한 것

| 도구 | 용도 |
|---|---|
| Python 3.9+ | 변환 스크립트 (표준 라이브러리만 사용) |
| Node.js 18+ | 일본어/음절 처리 (`vf_syllable.js`) |
| [wanakana](https://github.com/WaniKani/WanaKana) 5.3.1 | 가나 → 로마자 (`npm install`로 설치) |
| ffmpeg | 반주 음원을 vfp에 넣을 때 (`--inst`) |

```bash
git clone https://github.com/mint3100/svp-vfp-converter.git
cd svp-vfp-converter
npm install          # wanakana 설치
python3 selftest.py  # 자체 점검 (svp → vfp → svp 왕복)
```

---

## 사용법

### SynthV → VOX Factory

```bash
python3 svp2vfp.py 내곡.svp --inst 반주.mp3
```

| 옵션 | 설명 |
|---|---|
| `-o out.vfp` | 출력 파일 (기본: svp 옆에 같은 이름의 `.vfp`) |
| `--inst 파일` | 반주 음원을 `Inst` 오디오 트랙으로 0초에 넣음 |
| `--tracks "A,B"` | 변환할 SynthV 트랙 이름 (기본: 노트가 있고 음소거되지 않은 모든 트랙) |
| `--tempo BPM` | VOX Factory 템포 지정 (기본: 노래가 가장 많이 나오는 구간의 템포) |
| `--lang ko\|ja` | 가사 언어 지정 (기본: 가사 글자로 자동 판별) |
| `--force` | 같은 이름의 파일이 있어도 덮어씀 |

실행하면 트랙별 노트 수, 구간(클립) 위치, 경고, 최종 점검 결과가 출력됩니다.

```
  track '보컬' (ko): 450 notes, 31 holds, 7 clips [28-144q:137] [144-156q:4] ...
  check: OK (notes inside clips, sorted, no empty/'-' syllables, no voice ID)
```

VOX Factory에서 파일을 연 뒤 **목소리(보이스)만 고르면** 바로 생성할 수 있습니다. 목소리는 일부러 비워 둡니다.

### VOX Factory → SynthV

```bash
python3 vfp2svp.py 내곡.vfp
```

| 옵션 | 설명 |
|---|---|
| `-o out.svp` | 출력 파일 (기본: vfp 옆에 같은 이름의 `.svp`) |
| `--gap 틱` | 이 길이 이하의 짧은 쉼을 메움 (480 = 4분음표, 기본 60 = 32분음표, 0 = 메우지 않음) |
| `--force` | 같은 이름의 파일이 있어도 덮어씀 |

반주 같은 오디오 트랙은 svp 옆에 `<이름>_<트랙>.wav/.flac`으로 꺼내서 SynthV 반주 트랙으로 연결합니다.
SynthV에서 열면 **목소리만 고르면** 됩니다. 이쪽도 목소리는 비워 둡니다.

---

## 파일 형식 요약

### SynthV `.svp`
- JSON 한 덩어리. 시간 단위는 **blick** (4분음표 = 705,600,000 blick).
- `time.tempo`에 템포 변화 목록, `tracks[]`마다 `mainGroup.notes`와 노트 그룹 참조(`groups`, 위치·음높이 오프셋 포함).
- 노트: `onset`, `duration`, `pitch`, `lyrics`. 가사 `-`는 앞 소리를 끄는 노트, `+`는 여러 음절 단어의 다음 음절.
- 트랙 목소리: `mainRef.database`. 이름이 빈 database(`version "-2"`)가 SynthV가 저장하는 "목소리 없음" 상태입니다.

### VOX Factory `.vfp`
- **압축하지 않은 zip**: `project.json` + `resources/`(반주 wav, 생성된 보컬 등).
- 프로젝트 템포는 **하나뿐**입니다(템포 변화 없음).
- 보컬 트랙 → 클립(`startQuarter`, `offsetQuarter`, `length`, 4분음표 단위) → 노트.
- 노트: `ticks`/`durationTicks`(PPQ 480), `midi`, `name`(가사), `syllable`(앱의 발음 표기, 예: `가`→`ga`, `ㅓ`→`ah`, `きょ`→`kyo`).
- 클립의 `metadata.accent`가 언어(`ko-kr`, `ja-jp`, `en-us`, `zh-cn`), 트랙의 `instrument`가 목소리 ID.

---

## 변환 과정

### SynthV → VOX Factory (`svp2vfp.py`)

1. **노트 모으기**
   트랙의 메인 그룹과 참조된 노트 그룹을 모두 펼치고, 그룹 참조의 위치·음높이 오프셋을 적용해 시간순으로 정렬합니다.
   음소거된 그룹과 트랙은 제외합니다.

2. **템포 하나로 맞추기**
   VOX Factory는 템포가 하나뿐이라, SynthV 템포 변화 중 **노래가 가장 많이 나오는 구간의 템포**를 프로젝트 템포로 고릅니다.
   노트는 박자가 아니라 **실제 시간(초)**을 기준으로 다시 배치합니다. 그래서 템포가 바뀌는 곡도 0초에서 시작하는 반주와 그대로 맞습니다.

3. **가사 → 발음 표기(syllable)**
   VOX Factory는 `name`(가사)과 별도로 `syllable`(발음 표기)을 생성 서버에 보냅니다. 앱과 같은 표기를 만들어야 합니다.
   - 한국어: 한 글자를 초성 + 중성 + 종성으로 나눠 표기합니다. 예를 들어 `ㅓ`→`ah`, `ㅕ`→`yah`, `ㅡ`→`eu`이고, 첫소리 `ㅇ`은 소리가 없으며, 받침은 대표음 `k/n/t/l/m/p/ng`로 바뀝니다.
   - 일본어: wanakana로 로마자로 바꾼 뒤 앱의 재표기 규칙을 적용합니다. `u`→`eu`, `っ`는 다음 자음을 겹치고, `ん`은 다음 자음에 따라 `n/m/ng`가 됩니다.
   - SynthV 전용 입력은 경고 후 제외합니다. 숨소리(`br`), `cl`, `.음소` 같은 것들입니다.
   - 한 노트에 여러 음절이 있으면 노트를 똑같은 길이로 나눕니다.

4. **끄는 노트(`-`) 처리** ← *가장 중요*
   VOX Factory에서 끄는 노트의 발음 표기는 `-`가 아닙니다. **앞 노트의 발음을 둘로 나눠** 앞부분은 앞 노트에, 뒷부분은 끄는 노트에 줍니다.
   예를 들어 `ra, -`는 `ra, a`가 되고, `man, -`는 `ma, an`, `kyo, -, -`는 `kyo, o, o`가 됩니다.
   발음 표기가 `-`이거나 빈 노트가 하나라도 있으면 **그 클립 전체가 생성되지 않습니다.**
   모음이 없는 발음 뒤에 끄는 노트가 오면(예: `ん`=`ng`) 뒷부분이 비므로, 그 노트는 앞 노트를 늘려서 합칩니다.

5. **노트 간격 점검**
   VOX Factory는 뒤 노트가 너무 빨리 시작하면 앞 노트를 생성에서 뺍니다. 기준은 `뒤 노트 자음 수 × 0.018초 + 0.004초`입니다.
   이런 곳을 찾아 경고합니다.

6. **구간(클립) 나누기**
   VOX Factory가 MIDI를 가져올 때와 같은 규칙입니다.
   - 노트 사이 쉼이 **한 마디보다 길면** 그 마디 경계에서 자릅니다.
   - 앞 구간은 마지막 노트가 끝나는 마디에서 끝나고, 맨 마지막 구간은 마지막 노트가 끝나는 지점에서 끝납니다.
   - 모든 노트가 반드시 자기 구간 안에 들어가게 하고, 노트가 없는 구간은 만들지 않습니다.

7. **프로젝트 조립**
   앱이 새 프로젝트를 만들 때와 같은 기본값으로 처음부터 조립합니다. 트랙, 이펙트(컴프·디에서·EQ·리버브), 클립, `timbreBank`가 여기에 포함됩니다.
   목소리 ID(`instrument`)는 비워 두고, `--inst`를 주면 반주를 `Inst` 오디오 트랙으로 넣습니다.

8. **최종 점검**
   저장한 파일을 다시 열어 생성에 필요한 조건을 확인합니다. 하나라도 어긋나면 실패(종료 코드 1)로 끝납니다.
   - 모든 노트가 구간 안에 있는지
   - 노트가 정렬되어 있는지
   - 발음 표기가 `-`이거나 빈 노트가 없는지
   - 목소리 ID가 비어 있는지

### VOX Factory → SynthV (`vfp2svp.py`)

1. **보이는 노트만 가져오기**
   VOX Factory 클립에는 구간 밖 노트의 복사본이 들어 있을 수 있습니다. 클립 창 안에 완전히 들어오는 노트만 가져오고, 중복은 하나로 합칩니다.
   위치는 `ticks + (startQuarter − offsetQuarter)`로 계산합니다.

2. **가사**
   노트의 `name`을 그대로 SynthV 가사로 씁니다. VOX Factory의 `-`, `+`는 SynthV에서도 같은 뜻이라 그대로 둡니다.
   가사가 빈 노트는 발음 표기로 채우고, 확인하라고 경고합니다. 발음 표기까지 비어 있으면 VOX Factory도 부르지 않는 노트라 제외합니다.

3. **SynthV가 싫어하는 패턴 정리**
   - 겹친 노트는 앞 노트를 잘라냅니다. SynthV는 겹친 노트를 렌더링하지 않습니다.
   - 32분음표 이하의 짧은 쉼은 앞 노트를 늘려 메웁니다. 짧은 쉼이 많으면 SynthV가 열 때 *"The imported project contains many short silences and/or overlapping notes"* 경고창을 띄웁니다.
   - `+`/`-` 노트 앞에 쉼이 있으면 쉼 길이와 관계없이 앞 노트에 붙입니다. 쉼 뒤에 온 `+`는 SynthV에서 **소리가 나지 않습니다.**

4. **언어와 목소리**
   - 트랙 언어는 가사가 한글이나 가나면 그 글자로 정하고, 아니면 클립의 언어 설정을 따릅니다. 실제로 언어는 영어로 되어 있는데 가사가 "우"인 코러스가 있었습니다.
   - 목소리는 SynthV의 "목소리 없음" 상태로 두고, 언어만 `languageOverride`에 넣습니다.

5. **반주**
   오디오 트랙의 음원을 꺼내 SynthV 반주 트랙으로 연결하고, 클립 위치만큼 오프셋을 줍니다.

옮기지 않는 것(대응하는 기능이 없음): VOX Factory 목소리, 음색 곡선(timbre), 노트별 비브라토·벤드, 생성된 보컬 음원.
직접 그린 피치 포인트는 몇 개가 빠졌는지 알려 줍니다.

---

## 문제 해결 기록

실제 곡으로 테스트하며 부딪힌 문제와 원인입니다. 모두 변환기 규칙에 반영되어 있습니다.

| 증상 | 원인 | 해결 |
|---|---|---|
| VOX Factory에서 3구간 중 마지막 구간만 생성됨 | 끄는 노트의 발음 표기에 `-`가 들어감. 앱은 앞 발음을 나눠 쓰는데, `-` 표기가 있는 클립은 생성이 실패함 | 앱과 같은 분할 규칙 적용 (변환 과정 4번) |
| 템포가 바뀌는 곡이 VOX Factory에서 늘어짐 | VOX Factory는 MIDI의 첫 템포만 쓰고 템포가 하나뿐임 | 주 템포를 고르고 실제 시간 기준으로 노트 재배치 |
| 처음부터 조립한 vfp가 생성되지 않음 | 위의 `-` 표기 문제 + 자동 구간 나누기 없음 | 두 규칙을 모두 넣은 뒤 처음부터 조립해도 생성됨 |
| SynthV가 열 때 정리(Clean up) 경고창 | 1/32음표 이하의 짧은 쉼, 겹친 노트 | 쉼 메우기(`--gap`, 기본 60틱 이하), 겹침 잘라내기 |
| SynthV에서 `texting +`, `into +`의 `+`가 무음 | `+` 앞에 쉼이 있으면 SynthV가 단어를 잇지 못함 | `+`/`-`는 항상 앞 노트에 붙임 |
| SynthV에서 한글 코러스가 읽히지 않을 수 있음 | VOX Factory 클립 언어가 영어로 설정됨 | 가사 글자로 언어 판별 |
| 가사 칸이 빈 노트 | VOX Factory에서 가사 없이 발음만 입력됨 | 발음 표기로 채우고 경고 (사람이 확인해서 고침) |

---

## 검증

- **자체 점검** `python3 selftest.py`: 한국어·일본어 테스트 프로젝트를 만들어 svp → vfp → svp로 왕복하고, 모든 노트의 음높이와 가사가 유지되는지 확인합니다. 테스트 프로젝트에는 끄는 노트, 템포 변화, 짧은 쉼, 긴 쉼이 들어 있습니다.
- **앱에서 직접 확인한 곡 4곡**
  - 일본어 곡: 템포 변화 있음
  - 한국어 곡 2곡: 그중 1곡은 한국어·영어 혼합, 보컬 트랙 7개
  - 영어 곡: 보컬 트랙 12개
  - 방향별 결과
    - svp → vfp: VOX Factory에서 모든 구간 생성, 반주 재생 확인
    - vfp → svp: SynthV에서 경고창 없이 열림, 재생 확인
    - 왕복(svp → vfp → svp): 원본과 비교해 음높이·가사가 모든 노트에서 같고, 타이밍 차이는 0.5ms 이내
- 발음 표기 모듈 `vf_syllable.js`: 앱 동작과 같은지 무작위 음절 30만 개와 일본어 단어 5천여 개로 대조해 불일치 0건이었습니다.

---

## 한계

- 언어: 한국어·일본어는 발음 표기까지 변환합니다. 영어 가사는 vfp → svp 방향만 확인했습니다. svp → vfp는 한국어·일본어만 지원합니다.
- 템포 변화는 하나의 템포로 합쳐집니다. 시간 위치는 맞지만 마디선은 원곡과 다를 수 있습니다.
- 표현 파라미터(피치 곡선, 음색, 비브라토)는 서로 옮기지 않습니다.
- 한 언어 트랙 안에 다른 언어 단어가 섞이면(예: 한국어 트랙의 `baby`) 경고만 하고 그대로 둡니다.

---

## 파일

| 파일 | 내용 |
|---|---|
| `svp2vfp.py` | SynthV → VOX Factory |
| `vfp2svp.py` | VOX Factory → SynthV |
| `vf_syllable.js` | 발음 표기 모델, 일본어 표기, 끄는 노트 처리 (Node) |
| `selftest.py` | 왕복 자체 점검 |
| `package.json` | wanakana 의존성 |

macOS 앱(SwiftUI)은 별도 저장소 [svp-vfp-converter-macos](https://github.com/mint3100/svp-vfp-converter-macos)에 있습니다.

## 라이선스

MIT License. 일본어 변환에 쓰는 [wanakana](https://github.com/WaniKani/WanaKana)는 MIT 라이선스이며 `npm install`로 따로 설치됩니다.
Synthesizer V는 Dreamtonics, VOX Factory는 AudAi의 상표 또는 제품입니다.
