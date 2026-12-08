"""Tests for mudaqqiq. Run: python3 -m unittest discover -s tests -v"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mudaqqiq  # noqa: E402

CLEAN = """الصحة النفسية في العمل موضوع يهم كل صاحب عمل.
تشير منظمة الصحة العالمية إلى أن 12 مليار يوم عمل تُفقد سنويًا بسبب الاكتئاب والقلق.
يجب أن تتوفر بيئة عمل آمنة، وأن يحصل العامل على فترات راحة كافية.
"""


class TestNoFalsePositives(unittest.TestCase):
    def test_clean_text_has_no_findings(self):
        self.assertEqual(mudaqqiq.check(CLEAN), [])

    def test_urls_are_ignored(self):
        text = "افتح الرابط https://example.com/a/b?x=1,2 ثم اقرأ."
        self.assertEqual([f for f in mudaqqiq.check(text) if f.rule.startswith("SP")], [])


class TestRulesFire(unittest.TestCase):
    CASES = [
        ("SP-01", "هذا نص ، فيه مسافة قبل الفاصلة."),
        ("SP-02", "هذا نص،فيه فاصلة بدون مسافة."),
        ("SP-03", "هذا  نص فيه مسافتان."),
        ("PU-01", "هل هذا صحيح؟؟"),
        ("PU-03", "هذا نص, فيه فاصلة لاتينية."),
        ("PU-04", "هل هذا صحيح?"),
        ("EL-01", "هذا نص جداااا جميل."),
        ("EL-03", "هذا هذا نص."),
        ("DG-01", "سعر ١٠ دولار و 20 جنيه."),
        ("HM-01", "اكثر من نصف الفريق."),
        ("GL-01", "انشالله تكون بخير."),
        ("TM-01", "ذهبت الي المدرسه صباحا."),
        ("TH-01", "ذالك الرجل الذى تكلم."),
    ]

    def test_each_rule_catches_its_case(self):
        for code, sample in self.CASES:
            with self.subTest(rule=code):
                rules = {f.rule for f in mudaqqiq.check(sample)}
                self.assertIn(code, rules, f"{code} missed: {sample}")

    def test_severity_filter(self):
        text = "هذا  نص فيه مشكلة."
        self.assertTrue(all(f.severity == "error" for f in mudaqqiq.check(text, "error")))


class TestFix(unittest.TestCase):
    def test_fix_removes_all_safe_errors(self):
        fixed, edits = mudaqqiq.fix("هذا  نص،فيه اكثر من خطأ ... وانشالله يتحل.")
        self.assertGreater(edits, 0)
        self.assertEqual(mudaqqiq.check(fixed), [])

    def test_fix_is_idempotent(self):
        once, _ = mudaqqiq.fix("هذا  نص فيه اكثر خطأ.")
        twice, edits = mudaqqiq.fix(once)
        self.assertEqual(once, twice)
        self.assertEqual(edits, 0)

    def test_fix_keeps_urls_untouched(self):
        text = "الرابط https://example.com/a--b  موجود."
        fixed, _ = mudaqqiq.fix(text)
        self.assertIn("https://example.com/a--b", fixed)

    def test_ambiguous_word_is_reported_but_not_rewritten(self):
        text = "قال ان الطريق طويل."
        findings = [f for f in mudaqqiq.check(text) if f.text == "ان"]
        self.assertTrue(findings)
        fixed, _ = mudaqqiq.fix(text)
        self.assertIn("ان", fixed)


class TestStats(unittest.TestCase):
    def test_stats_counts(self):
        s = mudaqqiq.stats("كلمة كلمة. جملة ثانية هنا.")
        self.assertEqual(s["words"], 5)
        self.assertGreaterEqual(s["findings"], 1)


if __name__ == "__main__":
    unittest.main()
