"""音乐源抽象接口 —— 方便后续换源（酷狗/网易云等）"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Callable


@dataclass
class SearchResult:
    """搜索结果"""
    title: str
    url: str
    duration: float  # 秒
    source: str      # 来源标识
    confidence: float  # 匹配度 0-1

    def __repr__(self):
        return f"[{self.source}] {self.title} ({self.duration:.0f}s)"


@dataclass
class DownloadResult:
    """下载结果"""
    success: bool
    file_path: Optional[Path] = None
    error: str = ""


class MusicSource(ABC):
    """音乐源基类"""

    @property
    @abstractmethod
    def name(self) -> str:
        """来源名称"""
        ...

    @abstractmethod
    def search(self, query: str, limit: int = 3) -> list[SearchResult]:
        """
        搜索歌曲。

        Args:
            query: 搜索关键词（推荐格式: "歌名 歌手"）
            limit: 最多返回条数

        Returns:
            搜索结果列表，按匹配度降序排列
        """
        ...

    @abstractmethod
    def download(
        self,
        result: SearchResult,
        output_dir: Path,
        filename_template: str = "{artist} - {title}",
        progress_callback: Optional[Callable[[float, str], None]] = None,
    ) -> DownloadResult:
        """
        下载歌曲。

        Args:
            result: 搜索结果
            output_dir: 输出目录
            filename_template: 文件名模板
            progress_callback: 进度回调 (percent 0-100, status_text)

        Returns:
            DownloadResult
        """
        ...
