"""Tests for the Khmer text frontend (number/symbol verbalization)."""
import pytest

from voxcpm.utils.khmer_frontend import (
    number_to_words,
    expand_numbers,
    expand_symbols,
    normalize_khmer,
    segment_words,
)


class TestNumberToWords:
    @pytest.mark.parametrize(
        "num,expected",
        [
            ("0", "សូន្យ"),
            ("5", "ប្រាំ"),
            ("10", "ដប់"),
            ("15", "ដប់ប្រាំ"),
            ("20", "ម្ភៃ"),
            ("21", "ម្ភៃមួយ"),
            ("30", "សាមសិប"),
            ("99", "កៅសិបប្រាំបួន"),
            ("100", "មួយរយ"),
            ("105", "មួយរយប្រាំ"),
            ("2026", "ពីរពាន់ម្ភៃប្រាំមួយ"),
            ("1000000", "មួយលាន"),
        ],
    )
    def test_integers(self, num, expected):
        assert number_to_words(num) == expected

    def test_khmer_numerals(self):
        # ២០២៦ (Khmer digits) reads the same as 2026.
        assert number_to_words("២០២៦") == number_to_words("2026")

    def test_thousands_separator(self):
        assert number_to_words("1,000") == number_to_words("1000") == "មួយពាន់"

    def test_decimal(self):
        # 3.14 -> "បី ចុច មួយ បួន" (joined, no spaces)
        assert number_to_words("3.14") == "បី" + "ចុច" + "មួយ" + "បួន"

    def test_negative(self):
        assert number_to_words("-5") == "ដក" + "ប្រាំ"


class TestExpandInText:
    def test_number_embedded_in_khmer(self):
        # digits glued to Khmer text stay glued after verbalization
        out = expand_numbers("ឆ្នាំ2026")
        assert "2026" not in out
        assert out == "ឆ្នាំ" + "ពីរពាន់ម្ភៃប្រាំមួយ"

    def test_percent(self):
        out = normalize_khmer("15%")
        assert "%" not in out and "15" not in out
        assert "ភាគរយ" in out

    def test_currency_reorder(self):
        # "$5" is spoken amount-first in Khmer: five dollars, not dollars five.
        out = normalize_khmer("$5")
        assert out == "ប្រាំ" + "ដុល្លារ"

    def test_no_digits_untouched(self):
        s = "សួស្តី​ពិភពលោក"
        assert normalize_khmer(s) == s.strip()


class TestSegmentation:
    def test_segment_graceful_without_lib(self, monkeypatch):
        import voxcpm.utils.khmer_frontend as kf

        monkeypatch.setattr(kf, "_seg_fn", False)  # simulate missing khmer-nltk
        s = "ខ្ញុំចង់ទៅផ្សារ"
        assert kf.segment_words(s) == s

    def test_segment_inserts_boundaries_if_available(self):
        seg = segment_words("ខ្ញុំចង់ទៅផ្សារ")
        # Either boundaries were inserted (lib present) or text is unchanged.
        assert seg.replace("​", "") == "ខ្ញុំចង់ទៅផ្សារ"


class TestNormalizerIntegration:
    def test_khmer_branch_uses_frontend(self):
        from voxcpm.utils.text_normalize import TextNormalizer

        tn = TextNormalizer()
        out = tn.normalize("តម្លៃ ២០២៦ ដុល្លារ")
        assert "២០២៦" not in out
        assert "ពីរពាន់ម្ភៃប្រាំមួយ" in out
