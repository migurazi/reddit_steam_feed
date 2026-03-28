"""
config.py 단위 테스트.

filters.json / settings.json 읽기/쓰기와
기본값 자동 생성을 검증한다.
"""

import json
import os
import tempfile
import shutil
import pytest


class TestLoadFilters:
    """load_filters / save_filters 테스트."""

    def test_creates_from_default_if_missing(self, tmp_path, monkeypatch):
        """filters.json이 없으면 filters.default.json에서 복사한다."""
        # 임시 디렉토리에 default 파일 생성
        default_data = {"subreddits": [], "max_age_days": 5}
        default_path = tmp_path / "filters.default.json"
        filters_path = tmp_path / "filters.json"
        default_path.write_text(json.dumps(default_data), encoding="utf-8")

        # config 모듈의 경로를 임시 경로로 패치
        import config
        monkeypatch.setattr(config, "FILTERS_PATH", filters_path)
        monkeypatch.setattr(config, "FILTERS_DEFAULT_PATH", default_path)

        result = config.load_filters()

        assert filters_path.exists()
        assert result["max_age_days"] == 5

    def test_save_and_load_roundtrip(self, tmp_path, monkeypatch):
        """저장한 필터를 다시 읽으면 동일하다."""
        import config
        filters_path = tmp_path / "filters.json"
        default_path = tmp_path / "filters.default.json"
        default_path.write_text("{}", encoding="utf-8")

        monkeypatch.setattr(config, "FILTERS_PATH", filters_path)
        monkeypatch.setattr(config, "FILTERS_DEFAULT_PATH", default_path)

        test_data = {"keywords": {"priority": ["test"]}, "max_age_days": 7}
        config.save_filters(test_data)

        loaded = config.load_filters()
        assert loaded["max_age_days"] == 7
        assert loaded["keywords"]["priority"] == ["test"]


class TestLoadSettings:
    """load_settings / save_settings 테스트."""

    def test_creates_default_if_missing(self, tmp_path, monkeypatch):
        """settings.json이 없으면 기본값으로 생성한다."""
        import config
        settings_path = tmp_path / "settings.json"
        monkeypatch.setattr(config, "SETTINGS_PATH", settings_path)

        result = config.load_settings()

        assert settings_path.exists()
        assert result["theme"] == "dark"

    def test_save_and_load_theme(self, tmp_path, monkeypatch):
        """테마를 저장하고 다시 읽으면 동일하다."""
        import config
        settings_path = tmp_path / "settings.json"
        monkeypatch.setattr(config, "SETTINGS_PATH", settings_path)

        config.save_settings({"theme": "light"})
        loaded = config.load_settings()
        assert loaded["theme"] == "light"
