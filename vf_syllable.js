// Syllable helpers that reproduce how VOX Factory spells and treats note syllables.
// Written for interoperability, from observing the app's behaviour; not affiliated with the app's maker.
//
//   node vf_syllable.js ja        stdin: ["か", "きょ", "-", ...]        -> [{names: [...], syl: [...]}, ...]
//   node vf_syllable.js finalize  stdin: [{name, syllable}, ...]          -> [{name, syllable, ons}, ...]
//
// "ja"       Japanese lyric -> VOX Factory syllable spelling (wanakana romaji + the app's respelling rules)
// "finalize" hold notes ("-") take the second half of the previous syllable, as the app does when a note is
//            slurred; "ons" is the onset length the app uses when it checks how close two notes may start
const wanakana = require('wanakana');

// ---------------------------------------------------------------- syllable model
// A VOX Factory syllable is onset + nucleus + coda, written with these symbols.
const CONSONANTS = new Set(["m", "b", "p", "pp", "v", "f", "dh", "th", "n", "r", "rr", "l", "d", "t", "tt", "s", "ss",
  "z", "cc", "sh", "zh", "j", "ch", "sr", "zr", "cr", "y", "ng", "g", "k", "kk", "x", "h", "w", "'"]);
const VOWELS = new Set(["a", "ae", "ah", "ao", "e", "eo", "o", "i", "ih", "u", "uh", "eu", "ue"]);
// two-letter vowel symbols, keyed by first letter
const VOWEL_PAIRS = { a: "eo", e: "ou", o: "e", u: "e" };

// Cut a spelling into symbols, longest match first: doubled letter, "?h", "sr/zr/cr", "ng", vowel pair.
function symbols(text) {
  const out = [];
  for (let i = 0; i < text.length; i++) {
    const c = text[i], n = text[i + 1];
    if (n === undefined) { out.push(c); continue; }
    if (n === c) { out.push(c + n); i++; }
    else if (n === "h") { out.push(c + "h"); i++; }
    else if ("szc".includes(c) && n === "r") { out.push(c + "r"); i++; }
    else if (c === "n" && n === "g") { out.push("ng"); i++; }
    else if (VOWEL_PAIRS[c] && VOWEL_PAIRS[c].includes(n)) { out.push(c + n); i++; }
    else out.push(c);
  }
  return out;
}

class Syllable {
  constructor(text = "") {
    this.onset = []; this.nucleus = []; this.coda = [];
    for (const s of symbols(text)) {
      if (CONSONANTS.has(s) && this.nucleus.length === 0) this.onset.push(s);
      else if (VOWELS.has(s)) this.nucleus.push(s);
      else if (CONSONANTS.has(s)) this.coda.push(s);
      // anything else is not a VOX Factory symbol and is left out
    }
  }
  static of(onset, nucleus, coda) {
    const s = new Syllable(); s.onset = onset; s.nucleus = nucleus; s.coda = coda; return s;
  }
  toString() { return [...this.onset, ...this.nucleus, ...this.coda].join(""); }
  // Split over `parts` notes: the first keeps the onset and the first vowel, the last gets every vowel and the
  // coda, the ones in between hold the first vowel (e.g. "man" in 2 -> "ma" + "an", "kyo" in 3 -> "kyo" "o" "o").
  split(parts) {
    const first = this.nucleus.length ? [this.nucleus[0]] : [];
    const out = [];
    for (let k = 0; k < parts; k++) {
      if (k === 0) out.push(Syllable.of(this.onset, first, []));
      else if (k === parts - 1) out.push(Syllable.of([], this.nucleus, this.coda));
      else out.push(Syllable.of([], first, []));
    }
    return out;
  }
}

// ---------------------------------------------------------------- Japanese
// Small kana stay with the kana before them (きょ, かっ ...).
const SMALL = "ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮʔ";
const moras = text => { const out = []; for (const c of text) (SMALL.includes(c) && out.length) ? out[out.length - 1] += c : out.push(c); return out; };

// Respelling applied to the romaji, in order. [from, to, all occurrences?]
const JA_RULES = [
  ["ei", "i", 1], ["ey", "y", 1], ["ou", "u", 1], ["ou", "u", 1],
  ["ua", "a", 1], ["ue", "e", 1], ["ui", "i", 1], ["uo", "o", 1], ["uu", "u", 0],
  ["fy", "f", 1], ["vy", "v", 1],
  ["ʔ/k", "k/k", 1], ["ʔ/t", "t/t", 1], ["ʔ/p", "p/p", 1],           // small tsu doubles the next consonant
  ["u", "eu", 1],
  ["ɴ/k", "ng/k", 1], ["ɴ/g", "ng/g", 1],                             // ん assimilates to the next consonant
  ["ɴ/t", "n/t", 1], ["ɴ/d", "n/d", 1], ["ɴ/s", "n/s", 1], ["ɴ/z", "n/z", 1], ["ɴ/n", "n/n", 1], ["ɴ/r", "n/r", 1],
  ["ɴ/p", "m/p", 1], ["ɴ/b", "m/b", 1], ["ɴ/m", "m/m", 1], ["ɴ", "ng", 1],
];
function japanese(word) {
  if (word === "-") return { names: ["-"], syl: ["-"] };
  const names = moras(word.replaceAll("ー", "-").replaceAll("＋", "+"));
  const marked = word.replaceAll("っ", "ʔ").replaceAll("ッ", "ʔ").replaceAll("ん", "ɴ").replaceAll("ン", "ɴ");
  let r = wanakana.toRomaji(moras(marked).join("/"));
  for (const [from, to, all] of JA_RULES) r = all ? r.replaceAll(from, to) : r.replace(from, to);
  return { names, syl: r.split("/").map(s => new Syllable(s).toString()) };
}

// ---------------------------------------------------------------- hold notes
function finalize(items) {
  for (let i = 0; i < items.length; i++) {
    if (items[i].name !== "-") continue;
    if (i === 0 || !items[i - 1].syllable) { items[i].syllable = ""; continue; }
    const [a, b] = new Syllable(items[i - 1].syllable).split(2);
    items[i - 1].syllable = a.toString();
    items[i].syllable = b.toString();
  }
  for (const it of items) it.ons = new Syllable(it.syllable).onset.length;
  return items;
}

module.exports = { Syllable, symbols, japanese, finalize };

if (require.main === module) {
  const data = JSON.parse(require('fs').readFileSync(0, 'utf8'));
  const mode = process.argv[2];
  const out = mode === "ja" ? data.map(japanese) : mode === "finalize" ? finalize(data) : null;
  if (!out) { console.error("usage: node vf_syllable.js ja|finalize < input.json"); process.exit(2); }
  process.stdout.write(JSON.stringify(out));
}
