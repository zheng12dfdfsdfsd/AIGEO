"""部署配置：密钥前置校验、.env 生效、compose 透传与持久卷。"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from cryptography.fernet import Fernet

from app.config import Settings, get_settings
from app.measurement.settings import measurement_settings_from_env
from app.platforms.qwen_web import qwen_config_from_env
from app.platforms.registry import platform_config_from_env

ROOT = Path(__file__).resolve().parents[3]
COMPOSE = ROOT / "docker-compose.yml"
ENV_EXAMPLE = ROOT / ".env.example"


def _settings_fields() -> set[str]:
    return {name.upper() for name in Settings.model_fields}


def _env_example_keys() -> set[str]:
    keys: set[str] = set()
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*#?\s*([A-Z][A-Z0-9_]*)=", line)
        if match:
            keys.add(match.group(1))
    return keys


def _compose() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def test_missing_seal_key_fails_fast() -> None:
    with pytest.raises(ValueError, match="GEO_URL_SEAL_KEY"):
        Settings(_env_file=None, app_env="docker", geo_url_seal_key="")


def test_check_script_fails_with_generation_command() -> None:
    env = {key: value for key, value in os.environ.items() if key != "GEO_URL_SEAL_KEY"}
    result = subprocess.run(
        ["bash", "scripts/check-deploy-env.sh"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "GEO_URL_SEAL_KEY 未设置" in result.stderr
    assert "Fernet.generate_key" in result.stderr


def test_check_script_passes_with_valid_key() -> None:
    key = Fernet.generate_key().decode()
    env = {**os.environ, "GEO_URL_SEAL_KEY": key}
    result = subprocess.run(
        ["bash", "scripts/check-deploy-env.sh"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_env_file_values_reach_settings_and_measurement(
    monkeypatch, tmp_path
) -> None:
    for key in (
        "APP_NAME",
        "GEO_KIMI_API_KEY",
        "GEO_MEASUREMENT_MAX_CONCURRENCY",
        "GEO_QWEN_WEB_REGION",
    ):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "APP_NAME=DotenvName",
                "GEO_KIMI_API_KEY=dotenv-kimi-key",
                "GEO_MEASUREMENT_MAX_CONCURRENCY=9",
                "GEO_QWEN_WEB_REGION=cn",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert settings.app_name == "DotenvName"
        assert settings.geo_measurement_max_concurrency == 9
        assert settings.geo_kimi_api_key == "dotenv-kimi-key"
        assert measurement_settings_from_env().max_concurrency == 9
        assert qwen_config_from_env().region == "cn"
        assert platform_config_from_env("kimi").api_key == "dotenv-kimi-key"
    finally:
        get_settings.cache_clear()


def test_every_settings_field_is_passed_through_compose() -> None:
    env_block = _compose()["x-backend-env"]
    assert _settings_fields() <= set(env_block), "compose x-backend-env 缺少 Settings 字段"


def test_env_example_covers_every_settings_field() -> None:
    missing = _settings_fields() - _env_example_keys()
    assert not missing, f".env.example 缺少：{sorted(missing)}"


def test_compose_requires_seal_key_and_mounts_persistent_volumes() -> None:
    data = _compose()
    assert ":?GEO_URL_SEAL_KEY 必须设置" in data["x-backend-env"]["GEO_URL_SEAL_KEY"]
    assert "Fernet.generate_key" in data["x-backend-env"]["GEO_URL_SEAL_KEY"]

    for service in ("api", "worker"):
        volumes = data["services"][service]["volumes"]
        assert any(item.endswith(":/app/data/published") for item in volumes)
        assert any(item.endswith(":/app/data/artifacts") for item in volumes)
    assert {"published_data", "artifacts_data"} <= set(data["volumes"])
