"""应用配置管理"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class AppConfig:
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"
    download_dir: str = "./downloads"
    audio_quality: str = "192"  # kbps
    skip_existing: bool = True
    excel_path: str = ""
    concurrent_downloads: int = 2
    language_filter_enabled: bool = True

    _config_path: str = field(default="config.json", repr=False)

    @classmethod
    def load(cls, path: str = "config.json") -> "AppConfig":
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            obj = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
            obj._config_path = path
            return obj
        return cls(_config_path=path)

    def save(self, path: str | None = None):
        target = path or self._config_path
        d = {k: v for k, v in self.__dict__.items() if not k.startswith("_")}
        with open(target, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
