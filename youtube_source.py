"""YouTube 音乐源实现（基于 yt-dlp）"""

import re
import time
from pathlib import Path
from typing import Optional, Callable

import yt_dlp

from music_source import MusicSource, SearchResult, DownloadResult


def _sanitize_filename(name: str) -> str:
    """清理文件名中的非法字符"""
    return re.sub(r'[\\/:*?"<>|]', '_', name).strip()


class YouTubeSource(MusicSource):
    """YouTube 音乐源"""

    def __init__(self, audio_quality: str = "192", ffmpeg_location: str | None = None):
        self._quality = audio_quality
        self._ffmpeg_location = ffmpeg_location

    @property
    def name(self) -> str:
        return "YouTube"

    def search(self, query: str, limit: int = 3) -> list[SearchResult]:
        """在 YouTube 上搜索歌曲"""
        search_query = f"ytsearch{limit}:{query} audio"

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "force_generic_extractor": False,
        }

        results = []
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(search_query, download=False)
                entries = info.get("entries", []) if info else []

                for entry in entries:
                    if not entry:
                        continue
                    title = entry.get("title", "")
                    url = entry.get("url") or entry.get("webpage_url", "")
                    if not url and entry.get("id"):
                        url = f"https://www.youtube.com/watch?v={entry['id']}"
                    duration = entry.get("duration", 0) or 0

                    # 简单相关度：搜索词中的词出现在标题中的比例
                    query_words = set(query.lower().split())
                    title_words = set(title.lower().split())
                    if query_words:
                        confidence = len(query_words & title_words) / len(query_words)
                    else:
                        confidence = 0.5

                    results.append(SearchResult(
                        title=title,
                        url=url,
                        duration=duration,
                        source=self.name,
                        confidence=confidence,
                    ))

        except Exception as e:
            print(f"YouTube 搜索失败: {e}")

        # 按置信度排序
        results.sort(key=lambda r: r.confidence, reverse=True)
        return results[:limit]

    def download(
        self,
        result: SearchResult,
        output_dir: Path,
        filename_template: str = "{artist} - {title}",
        progress_callback: Optional[Callable[[float, str], None]] = None,
    ) -> DownloadResult:
        """
        下载 YouTube 音频并提取为 MP3。

        Args:
            result: 搜索结果
            output_dir: 输出目录
            filename_template: 文件名模板（暂用 result.title）
            progress_callback: 进度回调

        Returns:
            DownloadResult
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        output_template = str(output_dir / "%(title)s.%(ext)s")

        last_status = [""]

        def _hook(d: dict):
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                downloaded = d.get("downloaded_bytes", 0)
                if total > 0:
                    pct = downloaded / total * 100
                else:
                    # 无总大小信息时用速度指示
                    speed = d.get("speed") or 0
                    pct = min(downloaded / (10 * 1024 * 1024), 99) if downloaded else 0

                speed_str = d.get("_speed_str", "")
                eta_str = d.get("_eta_str", "")
                status = f"下载中... {speed_str} 剩余 {eta_str}"
                last_status[0] = status
                if progress_callback:
                    progress_callback(pct, status)

            elif d.get("status") == "finished":
                if progress_callback:
                    progress_callback(95, "转换 MP3 中...")
                last_status[0] = "转换中..."

        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": output_template,
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": self._quality,
            }],
            "progress_hooks": [_hook],
            "quiet": True,
            "no_warnings": True,
            "no_color": True,
            "socket_timeout": 30,
            "retries": 3,
            "fragment_retries": 3,
        }

        if self._ffmpeg_location:
            ydl_opts["ffmpeg_location"] = self._ffmpeg_location

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(result.url, download=True)
                if not info:
                    return DownloadResult(success=False, error="无法获取视频信息")

                # yt-dlp 生成的输出文件名
                # 提取音频后扩展名变为 .mp3
                title = info.get("title", "unknown")
                expected_file = output_dir / _sanitize_filename(f"{title}.mp3")

                if expected_file.exists():
                    if progress_callback:
                        progress_callback(100, "完成")
                    return DownloadResult(success=True, file_path=expected_file)

                # 搜索目录下刚创建的 mp3 文件
                mp3_files = sorted(output_dir.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
                if mp3_files:
                    recent = mp3_files[0]
                    age = time.time() - recent.stat().st_mtime
                    if age < 60:  # 1分钟内创建
                        if progress_callback:
                            progress_callback(100, "完成")
                        return DownloadResult(success=True, file_path=recent)

                return DownloadResult(success=False, error="下载完成但找不到输出文件")

        except yt_dlp.utils.DownloadError as e:
            error_msg = str(e)
            if "Video unavailable" in error_msg:
                error_msg = "视频不可用（可能被删除或地区限制）"
            elif "Private video" in error_msg:
                error_msg = "视频为私有"
            return DownloadResult(success=False, error=error_msg)
        except Exception as e:
            return DownloadResult(success=False, error=str(e))
