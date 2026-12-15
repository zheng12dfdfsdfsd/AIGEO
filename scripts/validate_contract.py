"""校验 OpenAPI 契约文件是否合法。CI 与本地 make contract 共用。"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml
from openapi_spec_validator import validate

CONTRACT = Path(__file__).resolve().parents[1] / "contracts" / "openapi.yaml"


def main() -> int:
    if not CONTRACT.exists():
        print(f"契约文件不存在：{CONTRACT}")
        return 1
    with CONTRACT.open(encoding="utf-8") as handle:
        spec = yaml.safe_load(handle)
    validate(spec)
    print(
        f"契约合法：OpenAPI {spec['openapi']}，"
        f"{len(spec['paths'])} 个路径，"
        f"{len(spec['components']['schemas'])} 个 schema"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
