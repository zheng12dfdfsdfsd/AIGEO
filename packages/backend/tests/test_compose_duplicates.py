"""验收 D6：docker-compose.yml 不允许重复键。"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from yaml.nodes import MappingNode, SequenceNode

ROOT = Path(__file__).resolve().parents[3]
COMPOSE = ROOT / "docker-compose.yml"


def _duplicate_keys(node: yaml.Node, path: str = "$") -> list[str]:
    duplicates: list[str] = []
    if isinstance(node, MappingNode):
        seen: set[str] = set()
        for key_node, value_node in node.value:
            key = str(key_node.value)
            if key in seen:
                duplicates.append(f"{path}.{key}")
            seen.add(key)
            duplicates.extend(_duplicate_keys(value_node, f"{path}.{key}"))
    elif isinstance(node, SequenceNode):
        for index, item in enumerate(node.value):
            duplicates.extend(_duplicate_keys(item, f"{path}[{index}]"))
    return duplicates


def test_compose_has_no_duplicate_mapping_keys() -> None:
    node = yaml.compose(COMPOSE.read_text(encoding="utf-8"))
    assert node is not None
    assert _duplicate_keys(node) == []


def test_compose_config_parses_when_docker_available() -> None:
    docker = shutil.which("docker")
    if not docker:
        pytest.skip("本机未安装 docker，跳过 docker compose config")
    result = subprocess.run(
        [docker, "compose", "config", "--quiet"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env={
            **os.environ,
            "GEO_URL_SEAL_KEY": "W-0AVBqgY9zVUd18DMlb701H5MVKbiHZ0fk2tTMtkoY=",
        },
    )
    stderr = result.stderr.lower()
    if result.returncode != 0 and (
        "is not a docker command" in stderr or "compose" not in stderr
    ):
        pytest.skip(f"docker compose 插件不可用：{result.stderr.strip()}")
    assert result.returncode == 0, result.stderr
