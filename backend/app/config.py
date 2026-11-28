"""运行配置：端口、跨域、运行环境。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    app_name: str = "内河航运调度中心"
    env: str = "local"
    port: int = 8000
    allowed_origins: list[str] = field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ]
    )
    page_size_default: int = 20
    page_size_max: int = 200
    # 取证签名密钥：签发/核验取证核对包的 HMAC 密钥。
    # 开发环境用默认值，部署时通过 FORENSIC_SECRET 环境变量替换。
    forensic_secret: str = field(
        default_factory=lambda: os.environ.get(
            "FORENSIC_SECRET", "inland-forensic-dev-key")
    )


settings = Settings()
