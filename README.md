# mudaqqiq — مُدقِّق

By **Abdullah Abdel-karim**

A rule-based Arabic text checker. Pure Python standard library, no network calls, no model calls: every finding comes from a rule you can read, test and argue with.

Arabic writing tools usually fall into two camps: spell-checkers that only look at dictionaries, and "AI" proofreaders that rewrite your sentence and hope. `mudaqqiq` does neither. It reports what is mechanically wrong (spacing, punctuation, hamza, ta-marbuta, glued words, mixed digits) and leaves anything that depends on meaning for a human.

```console
$ python3 mudaqqiq.py check sample-errors.txt
sample-errors.txt: 13 ملاحظة
  [error] SP-01    1:15  « ،»  مسافة قبل علامة ترقيم → ،
  [error] SP-02    1:31  «،»  لا توجد مسافة بعد علامة الترقيم → ، 
  [error] HM-01    1:37  «اكثر»  همزة قطع ناقصة في كلمة شائعة → أكثر
  [error] TH-01     2:6  «الي»  خطأ في كتابة الذال/الذي → إلى
  [error] TM-01    2:10  «المدرسه»  تاء مربوطة مكتوبة هاء → المدرسة
  ...
  [info ] PU-02    3:20  «...»  نقاط ثلاث بدل علامة الحذف → …
  [error] GL-01    3:24  «وانشالله»  كلمات ملتصقة → وإن شاء الله
  [error] PU-01    3:42  «؟؟»  علامة ترقيم مكررة → ؟

$ python3 mudaqqiq.py check sample-clean.txt
sample-clean.txt: لا توجد ملاحظات.

$ python3 -m unittest -v test_mudaqqiq.py
Ran 9 tests in 0.004s
OK
```

## What it checks

| Code | What it finds | Auto-fix |
| --- | --- | --- |
| `SP-01` | space before a punctuation mark | yes |
| `SP-02` | no space after a punctuation mark | yes |
| `SP-03` | double spaces | yes |
| `SP-04` | Arabic glued to a Latin letter | no |
| `SP-05` | spaces around a slash between Arabic words | yes |
| `PU-01` | repeated `؟` or `!` | yes |
| `PU-02` | `...` instead of `…` | yes |
| `PU-03` | Latin comma inside Arabic text | yes |
| `PU-04` | Latin question mark ending an Arabic word | yes |
| `EL-01` | letter stretched for emphasis (`جداااا`) | no |
| `EL-02` | tatweel inside a word | no |
| `EL-03` | a word repeated twice in a row | no |
| `EL-05` | bare alef starting a word that needs a hamza | no |
| `DG-01` | Arabic-Indic and Western digits mixed on one line | no |
| `HM-01` | missing hamza in common words (`اكثر` → `أكثر`) | yes, except `ان` |
| `GL-01` | glued words (`انشالله` → `إن شاء الله`) | yes |
| `TM-01` | ta-marbuta written as ha (`المدرسه`) | yes |
| `TH-01` | `ذالك`, `الذى`, `الي`, `هذة` | yes |
| `RG-01` | Egyptian colloquial word in formal text | never (info only) |

## Usage

```bash
python3 mudaqqiq.py check FILE [--json] [--min-severity error|warn|info]
python3 mudaqqiq.py fix FILE [--write OUT] [--dry-run]
python3 mudaqqiq.py stats FILE
python3 mudaqqiq.py selftest
python3 -m unittest -v test_mudaqqiq.py
```

`stats` reports word count, average sentence length, longest sentence, findings by severity and by rule, and an error rate per 100 words — enough to compare two drafts.

## Design decisions

**URLs are cut out before any rule runs.** Real text is full of links; every punctuation rule would otherwise fire inside `https://…`. `check` and `fix` both operate on the text between URLs and leave them byte-for-byte intact.

**Colloquial Arabic is not an error.** `حاجه`, `مش`, `ازاي`, `عشان` are correct in Egyptian writing. They are reported at `info` severity and never rewritten, so the tool stays quiet on real messages instead of crying wolf.

**Nothing meaning-dependent is auto-fixed.** `ان` can be `أن` or `إن`; the tool reports it and refuses to choose. Same for `إن شاء الله` inside a longer word boundary it cannot prove.

**False positives cost more than misses.** A checker that flags correct text gets ignored within a day. The test suite therefore has a "no findings on clean text" case as its first test, and every rule has a case that must fire.

## Tested on real text

| Corpus | Result |
| --- | --- |
| 120 real messages from one Egyptian WhatsApp thread, no content included (6,918 characters) | 22 findings: 4 errors, 3 warnings, 15 style notes; 5 safe auto-fixes |
| 12,590-character formal Modern Standard Arabic article | 1 finding (a stylistic tatweel), no false errors |
| 13 planted-error samples + 5 behaviour tests | 18/18 (built-in `selftest`), 9/9 (unittest) |

## Limits

- It is a surface checker, not a grammar engine: it will not catch a wrong case ending, a broken sentence, or a word used in the wrong sense.
- The dictionaries are small on purpose. Adding a word to `HAMZA_WORDS` or `TA_MARBUTA` is the intended way to extend it; each addition needs a test.
- It does not handle diacritized text specially: a fully voweled passage may produce spacing findings around its harakat.

## License

MIT.
