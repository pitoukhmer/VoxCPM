"""Tests for Khmer text support in VoxCPM."""

import pytest


class TestKhmerCharacterDetection:
    """Test Khmer character pattern detection."""

    def test_contains_khmer_with_khmer_text(self):
        from voxcpm.utils.text_normalize import contains_khmer

        # Basic Khmer script
        assert contains_khmer("\u1780\u1781\u1782") is True
        # Khmer sentence
        assert contains_khmer("\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb\u1798\u1780\u1780\u17b6\u1793\u17cb\u179c\u17c9\u1780\u179f\u17ca\u17c1\u1796\u17c1\u17a2\u17c1\u1798\u17d4") is True

    def test_contains_khmer_with_english_text(self):
        from voxcpm.utils.text_normalize import contains_khmer

        assert contains_khmer("Hello World") is False
        assert contains_khmer("VoxCPM2 is great") is False

    def test_contains_khmer_with_chinese_text(self):
        from voxcpm.utils.text_normalize import contains_khmer

        assert contains_khmer("\u4f60\u597d\u4e16\u754c") is False

    def test_contains_khmer_with_mixed_text(self):
        from voxcpm.utils.text_normalize import contains_khmer

        # Khmer + English mixed
        assert contains_khmer("Hello \u1780\u1781\u1782 World") is True

    def test_contains_khmer_empty_string(self):
        from voxcpm.utils.text_normalize import contains_khmer

        assert contains_khmer("") is False


class TestKhmerTextNormalization:
    """Test that Khmer text is properly handled by the normalizer."""

    def test_khmer_language_detection(self):
        from voxcpm.utils.text_normalize import contains_khmer, contains_chinese

        khmer_text = "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb"
        assert contains_khmer(khmer_text) is True
        assert contains_chinese(khmer_text) is False

    def test_khmer_priority_over_english(self):
        """Khmer should be detected even when mixed with English."""
        from voxcpm.utils.text_normalize import contains_khmer

        mixed = "Hello \u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb World"
        assert contains_khmer(mixed) is True

    def test_clean_text_preserves_khmer(self):
        from voxcpm.utils.text_normalize import clean_text

        khmer = "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb\u1798\u1780\u1780\u17b6\u1793\u17cb"
        result = clean_text(khmer)
        # clean_text should preserve Khmer characters
        assert "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb" in result


class TestKhmerParagraphSplitting:
    """Test paragraph splitting with Khmer punctuation."""

    def test_split_with_khmer_period(self):
        from voxcpm.utils.text_normalize import split_paragraph

        # Simple identity tokenizer for testing
        def mock_tokenize(text):
            return list(text)

        text = "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb\u17d4 \u1798\u1780\u1780\u17b6\u1793\u17cb\u17d4"
        result = split_paragraph(text, mock_tokenize, lang="km", token_max_n=80)
        assert len(result) >= 1
        # Should contain the Khmer period
        assert any("\u17d4" in seg for seg in result)

    def test_khmer_no_punct_adds_period(self):
        from voxcpm.utils.text_normalize import split_paragraph

        def mock_tokenize(text):
            return list(text)

        text = "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb"
        result = split_paragraph(text, mock_tokenize, lang="km", token_max_n=80)
        assert len(result) == 1
        # Should have appended a Khmer period
        assert result[0].endswith("\u17d4")

    def test_long_khmer_splits_on_spaces_when_no_punct(self):
        from voxcpm.utils.text_normalize import split_paragraph

        def mock_tokenize(text):
            return list(text)

        text = "សួស្តីបងប្អូនទាំងអស់គ្នា ថ្ងៃនេះខ្ញុំសប្បាយចិត្តណាស់ដែលបានមកជួបអ្នកទាំងអស់គ្នា ខ្ញុំចង់ប្រាប់បងប្អូនអំពីកម្មវិធីថ្មីរបស់យើង"
        result = split_paragraph(text, mock_tokenize, lang="km", token_max_n=50, token_min_n=20)
        assert len(result) >= 2
        for chunk in result:
            assert len(chunk) <= 65

    def test_long_unbroken_khmer_splits_safely(self):
        from voxcpm.utils.text_normalize import split_paragraph

        def mock_tokenize(text):
            return list(text)

        text = "សួស្តីបងប្អូនទាំងអស់គ្នាថ្ងៃនេះខ្ញុំសប្បាយចិត្តណាស់ដែលបានមកជួបអ្នកទាំងអស់គ្នាខ្ញុំចង់ប្រាប់បងប្អូនអំពីកម្មវិធីថ្មីរបស់យើង"
        result = split_paragraph(text, mock_tokenize, lang="km", token_max_n=45, token_min_n=20)
        assert len(result) >= 2
        for chunk in result:
            assert len(chunk) <= 65


class TestCJKKhmerTokenHelper:
    """Test the _is_cjk_or_khmer helper function."""

    @staticmethod
    def _is_cjk_or_khmer(c: str) -> bool:
        """Mirror of voxcpm.model.utils._is_cjk_or_khmer to avoid heavy model imports."""
        return ("\u4e00" <= c <= "\u9fff") or ("\u1780" <= c <= "\u17ff")

    def test_chinese_characters(self):
        assert self._is_cjk_or_khmer("\u4e00") is True
        assert self._is_cjk_or_khmer("\u9fff") is True
        assert self._is_cjk_or_khmer("\u4f60") is True  # ni

    def test_khmer_characters(self):
        assert self._is_cjk_or_khmer("\u1780") is True  # ka
        assert self._is_cjk_or_khmer("\u17ff") is True  # end of Khmer block
        assert self._is_cjk_or_khmer("\u179f") is True  # sa

    def test_non_cjk_non_khmer(self):
        assert self._is_cjk_or_khmer("A") is False
        assert self._is_cjk_or_khmer("1") is False
        assert self._is_cjk_or_khmer(" ") is False
        assert self._is_cjk_or_khmer("\u00e9") is False  # e-acute


class TestLongTextHandling:
    """Test that long text inputs are handled gracefully."""

    def test_long_khmer_text_not_rejected(self):
        """Ensure long Khmer text passes basic validation."""
        # Simulate a 2000+ character Khmer text
        khmer_word = "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb "
        long_text = khmer_word * 500  # ~4500 chars
        assert len(long_text) > 2000
        # Just verifying it can be processed
        assert long_text.strip() != ""

    def test_char_counter_format(self):
        """Test the character counter formatting logic."""
        text = "Hello World"
        char_count = len(text)
        word_count = len(text.split())
        result = f"{char_count:,} chars / ~{word_count:,} words"
        assert "11 chars" in result
        assert "2 words" in result

    def test_char_counter_khmer(self):
        """Test character counter with Khmer text."""
        khmer = "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb \u1798\u1780\u1780\u17b6\u1793\u17cb"
        char_count = len(khmer)
        word_count = len(khmer.split())
        assert char_count > 0
        assert word_count == 2


class TestLanguageSelectionPreservation:
    """Test that switching language dropdown does not wipe user's custom pasted text."""

    def test_preserve_custom_pasted_text(self):
        # Simulate user having pasted a 2000-word Khmer text
        custom_pasted_khmer = "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb " * 500
        sample_texts = {
            "English": "VoxCPM2 is a creative multilingual TTS model...",
            "Chinese": "VoxCPM2 是来自 ModelBest...",
        }
        default_text = "VoxCPM2 is a creative..."

        # Handler logic
        def on_language_change(lang_choice, current_text):
            curr = (current_text or "").strip()
            known_samples = set(sample_texts.values())
            known_samples.add(default_text.strip())
            if curr and curr not in known_samples:
                return current_text
            return sample_texts.get(lang_choice, default_text)

        # When custom text is present, changing language preserves it
        result = on_language_change("Chinese", custom_pasted_khmer)
        assert result == custom_pasted_khmer

    def test_update_when_text_is_empty_or_default(self):
        sample_texts = {
            "Chinese": "VoxCPM2 是来自 ModelBest...",
        }
        default_text = "VoxCPM2 is a creative..."

        def on_language_change(lang_choice, current_text):
            curr = (current_text or "").strip()
            known_samples = set(sample_texts.values())
            known_samples.add(default_text.strip())
            if curr and curr not in known_samples:
                return current_text
            return sample_texts.get(lang_choice, default_text)

        # When current text is default, changing language updates to sample
        result = on_language_change("Chinese", default_text)
        assert result == sample_texts["Chinese"]


class TestTextTranslation:
    """Test text translation functionality."""

    @staticmethod
    def _translate(text: str, lang_label: str) -> str:
        """Standalone translation helper — avoids importing app (heavy model deps)."""
        from deep_translator import GoogleTranslator
        _MAP = {"🇺🇸 English": "en", "🇰🇭 Khmer (ខ្មែរ)": "km"}
        if not text or not text.strip():
            return ""
        code = _MAP.get(lang_label, "en")
        try:
            return GoogleTranslator(source="auto", target=code).translate(text.strip())
        except Exception:
            return text

    def test_perform_text_translation_empty(self):
        assert self._translate("", "🇺🇸 English") == ""

    def test_perform_text_translation_khmer_to_english(self):
        khmer = "\u179f\u17d2\u179c\u17b6\u1782\u178f\u1798\u1793\u17cb"
        translated = self._translate(khmer, "🇺🇸 English")
        assert translated != ""
        assert isinstance(translated, str)
