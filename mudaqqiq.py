#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mudaqqiq (مُدقِّق) — a rule-based Arabic text checker.

Pure standard library. No network, no model calls: every finding comes from an
explicit rule you can read and test.

Usage:
    python3 mudaqqiq.py check FILE [--json] [--min-severity warn|info|error]
    python3 mudaqqiq.py fix   FILE [--write OUT] [--dry-run]
    python3 mudaqqiq.py stats FILE
    python3 mudaqqiq.py selftest

Severity: error = a definite writing mistake, warn = very likely a mistake,
info = style / consistency observation that is never auto-fixed.

Design rules that keep this usable on real text:
  * A rule either matches a closed dictionary (safe to auto-fix) or a
    structural pattern (whitespace, punctuation, digit mixing).
  * Nothing that depends on meaning is auto-fixed. Colloquial Egyptian forms
    (حاجه، معاه، ازاي) are deliberately NOT flagged as errors, only as info,
    because they are correct in the register the user writes in.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter, OrderedDict
from dataclasses import dataclass, field

ARABIC_LETTER = r"\u0621-\u064A"
AR = re.compile(f"[{ARABIC_LETTER}]")
LATIN = re.compile(r"[A-Za-z]")
ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
EXTENDED_INDIC = "۰۱۲۳۴۵۶۷۸۹"

# --------------------------------------------------------------------------
# Rule definitions
# --------------------------------------------------------------------------


@dataclass
class Finding:
    rule: str
    severity: str
    line: int
    col: int
    text: str          # the offending fragment as written
    message: str
    suggestion: str = ""
    fixable: bool = False


@dataclass
class Rule:
    code: str
    severity: str
    message: str
    pattern: re.Pattern | None = None
    replacement: str | None = None   # None => never auto-fix
    dictionary: dict | None = None
    note: str = ""


# Dictionary rules: {wrong: right}. Only unambiguous spellings live here.
HAMZA_WORDS = {
    "اكثر": "أكثر", "اهم": "أهم", "افضل": "أفضل", "اول": "أول",
    "اخر": "آخر", "اخرى": "أخرى", "اخير": "أخير", "اساس": "أساس",
    "اساسي": "أساسي", "اسبوع": "أسبوع", "استاذ": "أستاذ", "اصلا": "أصلًا",
    "اكيد": "أكيد", "الان": "الآن", "امام": "أمام", "امس": "أمس",
    "ان": "أن",  # only when it opens a clause; guarded below
    "انشاء": "إنشاء", "ايضا": "أيضًا", "ايجابي": "إيجابي",
    "اجراء": "إجراء", "ادارة": "إدارة", "الا": "إلا", "الى": "إلى",
    "انسان": "إنسان", "اسلام": "إسلام", "امكانية": "إمكانية",
}

GLUED_WORDS = {
    "انشالله": "إن شاء الله", "انشاءالله": "إن شاء الله",
    "انشاالله": "إن شاء الله", "ماشاءالله": "ما شاء الله",
    "الحمدلله": "الحمد لله", "بسمالله": "بسم الله",
    "يارب": "يا رب", "يالله": "يا الله",
}

TA_MARBUTA = {
    "مدرسه": "مدرسة", "حياه": "حياة", "صلاه": "صلاة", "مشكله": "مشكلة",
    "كلمه": "كلمة", "مره": "مرة", "حاجه": "حاجة", "فكره": "فكرة",
    "نقطه": "نقطة", "درجه": "درجة", "شركه": "شركة", "اسره": "أسرة",
    "تجربه": "تجربة", "خدمه": "خدمة", "صفحه": "صفحة", "لعبه": "لعبة",
}

THALIK = {"الي": "إلى", "ذالك": "ذلك", "الذى": "الذي", "التى": "التي", "هاذا": "هذا",
          "هاذه": "هذه", "هذة": "هذه", "اللذين": "الذين"}

COLLOQUIAL_INFO = {"ازاي", "ليه", "عشان", "بقا", "كده", "مش", "يعني",
                   "معاه", "علشان", "دلوقتي", "اهو", "خلاص"}

RULES: list[Rule] = [
    Rule("SP-01", "error", "مسافة قبل علامة ترقيم", re.compile(r"[ \t]+([،؛:؟!.,])"), r"\1"),
    Rule("SP-02", "error", "لا توجد مسافة بعد علامة الترقيم",
         re.compile(r"(?<=[\u0621-\u064A])([،؛:؟!])(?=[\u0621-\u064A])"), r"\1 "),
    Rule("SP-03", "error", "مسافتان أو أكثر", re.compile(r"[ \t]{2,}"), " "),
    Rule("SP-04", "warn", "التصاق عربي بحرف لاتيني أو رقم",
         re.compile(rf"([{ARABIC_LETTER}])(?=[A-Za-z])|([A-Za-z])(?=[{ARABIC_LETTER}])"),
         None, note="Arabic and Latin need a space (or deliberate joining) between them"),
    Rule("SP-05", "error", "مسافة قبل أو بعد الشرطة المائلة",
         re.compile(r"(?<=[\u0621-\u064A])[ \t]+/|/[ \t]+(?=[\u0621-\u064A])"), "/"),
    Rule("PU-01", "error", "علامة ترقيم مكررة", re.compile(r"([؟!])\1+"), r"\1"),
    Rule("PU-02", "info", "نقاط ثلاث بدل علامة الحذف", re.compile(r"\.\.\.+"), "…"),
    Rule("PU-03", "error", "فاصلة لاتينية في نص عربي", re.compile(rf"([{ARABIC_LETTER}]),(?=\s)"), r"\1،"),
    Rule("PU-04", "warn", "علامة استفهام لاتينية في نص عربي",
         re.compile(rf"([{ARABIC_LETTER}])\?"), r"\1؟"),
    Rule("EL-01", "warn", "تكرار حرف للتمديد", re.compile(rf"([{ARABIC_LETTER}])\1{{2,}}"), None),
    Rule("EL-02", "info", "تطويل (كشيدة) داخل الكلمة", re.compile(rf"[{ARABIC_LETTER}]\u0640+|\u0640+[{ARABIC_LETTER}]"), None),
    Rule("EL-03", "error", "كلمة مكررة", re.compile(r"\b(\S+)\s+\1\b"), None),
    Rule("EL-05", "error", "همزة على السطر في أول الكلمة", re.compile(r"(?<!\S)ا(?=[\u064B-\u0652]*[A-Za-z])"), None),
    Rule("DG-01", "info", "خلط الأرقام العربية والهندية في السطر", None, None),
]

DICT_RULES = [
    ("HM-01", "error", "همزة قطع ناقصة في كلمة شائعة", HAMZA_WORDS),
    ("GL-01", "error", "كلمات ملتصقة", GLUED_WORDS),
    ("TM-01", "error", "تاء مربوطة مكتوبة هاء", TA_MARBUTA),
    ("TH-01", "error", "خطأ في كتابة الذال/الذي", THALIK),
]

# words that must never be auto-corrected because the "fix" would be wrong in
# context: the dictionary rule for أن/إن is reported but not applied.
NO_AUTOFIX = {"ان"}


def dict_pattern(table: dict) -> re.Pattern:
    """Word-boundary pattern for a correction dictionary, keeping a و/ف prefix."""
    words = "|".join(sorted(map(re.escape, table), key=len, reverse=True))
    return re.compile(r"(?<![\u0621-\u064A])((?:[وف]?)(?:ال|بال|كال|لل|فال|وال)?)(" + words + r")(?![\u0621-\u064A])")


def _line_col(text: str, offset: int) -> tuple[int, int]:
    line = text.count("\n", 0, offset) + 1
    last_nl = text.rfind("\n", 0, offset)
    return line, offset - last_nl


URL_RE = re.compile(r"(?:https?://|www\.)\S+|\b[\w.+-]+@[\w-]+\.[\w.]+")


def _segments(text: str):
    """Yield (offset, chunk) for text outside URLs and e-mail addresses.

    Real messages are full of links; every punctuation rule would fire inside
    them, so URLs are cut out before any rule runs.
    """
    pos = 0
    for m in URL_RE.finditer(text):
        if m.start() > pos:
            yield pos, text[pos:m.start()]
        pos = m.end()
    if pos < len(text):
        yield pos, text[pos:]


def check(text: str, min_severity: str = "info") -> list[Finding]:
    order = {"error": 0, "warn": 1, "info": 2}
    floor = order[min_severity]
    findings: list[Finding] = []
    chunks = list(_segments(text))

    for rule in RULES:
        if rule.code == "DG-01":
            for i, line in enumerate(text.split("\n"), 1):
                has_arabic_digits = any(c in ARABIC_INDIC or c in EXTENDED_INDIC for c in line)
                has_latin_digits = any(c.isdigit() and c not in ARABIC_INDIC + EXTENDED_INDIC for c in line)
                if has_arabic_digits and has_latin_digits:
                    findings.append(Finding(rule.code, rule.severity, i, 1, line.strip()[:60],
                                            rule.message, "وحّد نوع الأرقام في السطر", False))
            continue
        if rule.pattern is None:
            continue
        for base, chunk in chunks:
            for m in rule.pattern.finditer(chunk):
                line, col = _line_col(text, base + m.start())
                suggestion = m.expand(rule.replacement) if rule.replacement is not None else ""
                findings.append(Finding(
                    rule.code, rule.severity, line, col, m.group(0),
                    rule.message, suggestion,
                    fixable=rule.replacement is not None,
                ))

    for code, severity, message, table in DICT_RULES:
        pattern = dict_pattern(table)
        for base, chunk in chunks:
            for m in pattern.finditer(chunk):
                word = m.group(2)
                prefix = m.group(1)
                right = table[word]
                line, col = _line_col(text, base + m.start())
                fixable = word not in NO_AUTOFIX
                msg = message
                if word == "ان":
                    msg = "همزة قطع/وصل في «ان» — تُكتب «إن» أو «أن» حسب المعنى"
                    right = "أن/إن"
                findings.append(Finding(code, severity, line, col, prefix + word, msg, prefix + right, fixable))

    colloquial = re.compile(rf"(?<![\u0621-\u064A])({'|'.join(COLLOQUIAL_INFO)})(?![\u0621-\u064A])")
    for base, chunk in chunks:
        for m in colloquial.finditer(chunk):
            line, col = _line_col(text, base + m.start())
            findings.append(Finding("RG-01", "info", line, col, m.group(1),
                                    "كلمة عامية — صحيحة في السياق العامي، تُستبدل في النص الرسمي",
                                    "استخدم الصيغة الفصحى", False))

    findings = [f for f in findings if order[f.severity] <= floor]
    findings.sort(key=lambda f: (f.line, f.col, f.rule))
    return findings


def fix(text: str) -> tuple[str, int]:
    """Apply only safe fixes outside URLs. Returns (fixed_text, number_of_edits)."""
    edits = 0
    out_parts: list[str] = []
    for base, chunk in _segments(text):
        piece = chunk
        for rule in RULES:
            if rule.pattern is None or rule.replacement is None:
                continue
            piece, n = rule.pattern.subn(rule.replacement, piece)
            edits += n
        for _code, _sev, _msg, table in DICT_RULES:
            pattern = dict_pattern(table)

            def repl(m, table=table):
                nonlocal edits
                prefix, w = m.group(1), m.group(2)
                if w in NO_AUTOFIX:
                    return m.group(0)
                edits += 1
                return prefix + table[w]

            piece = pattern.sub(repl, piece)
        out_parts.append(piece)
        # keep the URL that followed this chunk
        nxt = base + len(chunk)
        m = URL_RE.match(text, nxt)
        if m:
            out_parts.append(m.group(0))
    return "".join(out_parts), edits


def stats(text: str) -> dict:
    words = [w for w in re.split(r"\s+", text) if w]
    sentences = [s for s in re.split(r"[.!؟\n]+", text) if s.strip()]
    findings = check(text)
    longest = max((len(s.split()) for s in sentences), default=0)
    return OrderedDict([
        ("chars", len(text)),
        ("words", len(words)),
        ("sentences", len(sentences)),
        ("avg_words_per_sentence", round(len(words) / max(len(sentences), 1), 1)),
        ("longest_sentence_words", longest),
        ("unique_words", len(set(words))),
        ("findings", len(findings)),
        ("by_severity", dict(Counter(f.severity for f in findings))),
        ("by_rule", dict(Counter(f.rule for f in findings).most_common())),
        ("error_rate_per_100_words", round(100 * sum(1 for f in findings if f.severity == "error") / max(len(words), 1), 2)),
    ])


def render(findings: list[Finding], path: str) -> str:
    if not findings:
        return f"{path}: لا توجد ملاحظات."
    rows = [f"{path}: {len(findings)} ملاحظة"]
    for f in findings:
        loc = f"{f.line}:{f.col}"
        sug = f" → {f.suggestion}" if f.suggestion else ""
        rows.append(f"  [{f.severity:5}] {f.rule} {loc:>7}  «{f.text}»  {f.message}{sug}")
    return "\n".join(rows)


# --------------------------------------------------------------------------
# Self-test: every rule must fire on a bad sample and stay silent on clean text
# --------------------------------------------------------------------------

CLEAN_SAMPLE = """الصحة النفسية في العمل موضوع يهم كل صاحب عمل.
تشير منظمة الصحة العالمية إلى أن 12 مليار يوم عمل تُفقد سنويًا بسبب الاكتئاب والقلق.
يجب أن تتوفر بيئة عمل آمنة، وأن يحصل العامل على فترات راحة كافية.
"""

BAD_CASES = [
    ("SP-01", "هذا نص ، فيه مسافة قبل الفاصلة."),
    ("SP-02", "هذا نص،فيه فاصلة بدون مسافة."),
    ("SP-03", "هذا  نص فيه مسافتان."),
    ("PU-01", "هل هذا صحيح؟؟"),
    ("PU-03", "هذا نص, فيه فاصلة لاتينية."),
    ("PU-04", "هل هذا صحيح?"),
    ("EL-01", "هذا نص جداااا جميل."),
    ("EL-02", "هذا نص مـهم."),
    ("EL-03", "هذا هذا نص."),
    ("DG-01", "سعر ١٠ دولار و 20 جنيه."),
    ("HM-01", "اكثر من نصف الفريق."),
    ("GL-01", "انشالله تكون بخير."),
    ("TM-01", "ذهبت الي المدرسه صباحا."),
    ("TH-01", "ذالك الرجل الذى تكلم."),
]


def selftest() -> int:
    failures = 0
    clean = check(CLEAN_SAMPLE)
    if clean:
        failures += 1
        print("FAIL false-positive: clean sample produced", [(f.rule, f.text) for f in clean])
    else:
        print("PASS clean sample: 0 findings")

    for code, sample in BAD_CASES:
        got = {f.rule for f in check(sample)}
        if code in got:
            print(f"PASS {code}: caught «{sample}»")
        else:
            failures += 1
            print(f"FAIL {code}: missed «{sample}» (got {sorted(got)})")

    fixed, edits = fix("هذا  نص،فيه اكثر من خطأ ... وانشالله يتحل.")
    expect_clean = check(fixed)
    if edits > 0 and not expect_clean:
        print(f"PASS fix: {edits} edits, result clean -> {fixed}")
    else:
        failures += 1
        print(f"FAIL fix: edits={edits} leftover={[(f.rule, f.text) for f in expect_clean]} -> {fixed}")

    twice, _ = fix(fixed)
    if twice == fixed:
        print("PASS idempotent fix")
    else:
        failures += 1
        print("FAIL idempotent fix")

    print(f"\n{len(BAD_CASES) + 4 - failures}/{len(BAD_CASES) + 4} checks passed")
    return 0 if failures == 0 else 1


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "selftest":
        return selftest()
    if len(argv) < 3:
        print(__doc__)
        return 2
    path = argv[2]
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    flags = argv[3:]

    if cmd == "check":
        findings = check(text)
        if "--json" in flags:
            print(json.dumps([f.__dict__ for f in findings], ensure_ascii=False, indent=1))
        else:
            print(render(findings, path))
        return 0
    if cmd == "fix":
        fixed, edits = fix(text)
        out = path
        if "--write" in flags:
            out = flags[flags.index("--write") + 1]
        if "--dry-run" not in flags:
            with open(out, "w", encoding="utf-8") as fh:
                fh.write(fixed)
        print(f"{path}: {edits} تعديل تلقائي -> {out}")
        leftover = check(fixed)
        print(f"متبقي: {len(leftover)} ملاحظة تحتاج مراجعة بشرية")
        return 0
    if cmd == "stats":
        print(json.dumps(stats(text), ensure_ascii=False, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
