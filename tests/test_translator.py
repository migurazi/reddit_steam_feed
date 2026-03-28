"""
translator.py 단위 테스트.

번역 함수의 fallback 동작, 캐시, 빈 입력 처리를 검증한다.
네트워크 호출은 모킹하여 오프라인에서도 동작한다.
"""

from unittest.mock import patch, MagicMock
import pytest

from translator import translate_text, translate_title, translate_body, _cache


@pytest.fixture(autouse=True)
def clear_cache():
    """각 테스트 전에 번역 캐시를 초기화한다."""
    _cache.clear()
    yield
    _cache.clear()


class TestTranslateText:
    """translate_text 함수 테스트."""

    def test_empty_string_returns_empty(self):
        """빈 문자열은 번역 없이 그대로 반환."""
        assert translate_text("") == ""
        assert translate_text("   ") == "   "

    @patch("translator._translator")
    def test_successful_translation(self, mock_translator):
        """번역 성공 시 번역 결과를 반환한다."""
        mock_translator.translate.return_value = "무료 게임"
        result = translate_text("Free Game")
        assert result == "무료 게임"

    @patch("translator._translator")
    def test_cache_hit(self, mock_translator):
        """같은 텍스트는 두 번째부터 캐시에서 반환 (API 미호출)."""
        mock_translator.translate.return_value = "번역됨"

        translate_text("Hello")  # 첫 호출: API 호출
        translate_text("Hello")  # 두 번째: 캐시

        assert mock_translator.translate.call_count == 1

    @patch("translator._translator")
    def test_fallback_on_error(self, mock_translator):
        """번역 실패 시 원문을 그대로 반환 (앱이 멈추지 않음)."""
        mock_translator.translate.side_effect = Exception("Network error")
        result = translate_text("Original Text")
        assert result == "Original Text"


class TestTranslateTitle:
    """translate_title 함수 테스트."""

    @patch("translator._translator")
    def test_adds_title_ko_field(self, mock_translator):
        """게시물에 title_ko 필드가 추가된다."""
        mock_translator.translate.return_value = "한국어 제목"
        post = {"title": "English Title"}
        result = translate_title(post)
        assert result["title_ko"] == "한국어 제목"
        assert result["title"] == "English Title"  # 원문 유지


class TestTranslateBody:
    """translate_body 함수 테스트."""

    @patch("translator._translator")
    def test_adds_selftext_ko_field(self, mock_translator):
        """게시물에 selftext_ko 필드가 추가된다."""
        mock_translator.translate.return_value = "번역된 본문"
        post = {"selftext": "English body text"}
        result = translate_body(post)
        assert result["selftext_ko"] == "번역된 본문"

    @patch("translator._translator")
    def test_truncates_long_body(self, mock_translator):
        """5000자 초과 본문은 잘라서 번역한다."""
        mock_translator.translate.return_value = "잘린 결과"
        long_text = "x" * 6000
        post = {"selftext": long_text}
        translate_body(post)

        # translate가 호출된 텍스트 길이 확인 (5000 + "..." = 5003)
        called_text = mock_translator.translate.call_args[0][0]
        assert len(called_text) == 5003

    @patch("translator._translator")
    def test_empty_body(self, mock_translator):
        """빈 본문은 번역 호출 없이 빈 문자열 반환."""
        post = {"selftext": ""}
        result = translate_body(post)
        assert result["selftext_ko"] == ""
        mock_translator.translate.assert_not_called()
