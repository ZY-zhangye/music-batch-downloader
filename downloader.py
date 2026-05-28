"""下载管理器 —— 串联搜索与下载流程"""

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Callable

from music_source import MusicSource, SearchResult, DownloadResult


@dataclass
class DownloadTask:
    """单个下载任务"""
    parsed_song: object  # ParsedSong
    status: str = "pending"  # pending / searching / downloading / done / failed / skipped
    result_file: Optional[Path] = None
    error: str = ""
    skipped_reason: str = ""


class DownloadManager:
    """下载管理器"""

    def __init__(
        self,
        source: MusicSource,
        output_dir: Path,
        skip_existing: bool = True,
        progress_file: str = "download_progress.json",
    ):
        self.source = source
        self.output_dir = Path(output_dir)
        self.skip_existing = skip_existing
        self.progress_file = progress_file
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.tasks: list[DownloadTask] = []
        self._progress: dict = {}  # 持久化进度数据

    def _load_progress(self):
        """加载上次进度"""
        if Path(self.progress_file).exists():
            try:
                with open(self.progress_file, "r", encoding="utf-8") as f:
                    self._progress = json.load(f)
            except (json.JSONDecodeError, IOError):
                self._progress = {}

    def _save_progress(self):
        """保存当前进度"""
        data = {
            "completed": [
                {"raw": t.parsed_song.raw_text, "file": str(t.result_file)}
                for t in self.tasks if t.status == "done"
            ],
            "failed": [
                {"raw": t.parsed_song.raw_text, "error": t.error}
                for t in self.tasks if t.status == "failed"
            ],
        }
        with open(self.progress_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def run(
        self,
        parsed_songs: list,  # list[ParsedSong]
        filter_obj: object,   # SongFilter
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        should_stop: Optional[Callable[[], bool]] = None,
    ):
        """
        执行批量下载。

        Args:
            parsed_songs: 解析后的歌曲列表
            filter_obj: 过滤器
            progress_callback: 总进度回调 (current, total, status_text)
            should_stop: 返回 True 时停止
        """
        self._load_progress()

        # 构建任务列表
        self.tasks = []
        for ps in parsed_songs:
            skip, reason = filter_obj.should_skip(ps)
            task = DownloadTask(parsed_song=ps)
            if skip:
                task.status = "skipped"
                task.skipped_reason = reason
            self.tasks.append(task)

        total = len(self.tasks)
        completed_count = 0

        for i, task in enumerate(self.tasks):
            if should_stop and should_stop():
                break

            if task.status == "skipped":
                if progress_callback:
                    progress_callback(i + 1, total, f"[跳过] {task.parsed_song.song_name} — {task.skipped_reason}")
                continue

            song = task.parsed_song
            query = f"{song.song_name} {song.artist}".strip()

            # 检查已下载
            if self.skip_existing and self._is_already_downloaded(query):
                task.status = "done"
                task.result_file = self._find_existing(query)
                if progress_callback:
                    progress_callback(i + 1, total, f"[已有] {query}")
                continue

            # 搜索
            task.status = "searching"
            if progress_callback:
                progress_callback(i + 1, total, f"[搜索] {query}")

            results = self.source.search(query, limit=3)
            if not results:
                task.status = "failed"
                task.error = "未找到匹配结果"
                if progress_callback:
                    progress_callback(i + 1, total, f"[失败] {query} — 未找到结果")
                self._save_progress()
                continue

            # 下载（取最佳匹配）
            task.status = "downloading"
            best = results[0]

            def _dl_progress(pct: float, status: str):
                if progress_callback:
                    progress_callback(i + 1, total, f"[下载 {pct:.0f}%] {query} — {status}")

            dl_result = self.source.download(
                best,
                self.output_dir,
                progress_callback=_dl_progress,
            )

            if dl_result.success:
                task.status = "done"
                task.result_file = dl_result.file_path
                if progress_callback:
                    progress_callback(i + 1, total, f"[完成] {query}")
            else:
                # 尝试下一结果
                fallback_success = False
                for fb_result in results[1:]:
                    dl_result = self.source.download(fb_result, self.output_dir)
                    if dl_result.success:
                        task.status = "done"
                        task.result_file = dl_result.file_path
                        fallback_success = True
                        if progress_callback:
                            progress_callback(i + 1, total, f"[完成] {query} (备选)")
                        break

                if not fallback_success:
                    task.status = "failed"
                    task.error = dl_result.error
                    if progress_callback:
                        progress_callback(i + 1, total, f"[失败] {query} — {dl_result.error}")

            self._save_progress()
            time.sleep(0.5)  # 避免请求过快

        # 汇总
        done = sum(1 for t in self.tasks if t.status == "done")
        failed = sum(1 for t in self.tasks if t.status == "failed")
        skipped = sum(1 for t in self.tasks if t.status == "skipped")

        if progress_callback:
            progress_callback(total, total,
                f"完成! 成功: {done}, 失败: {failed}, 跳过: {skipped}")

        return {"done": done, "failed": failed, "skipped": skipped}

    def _is_already_downloaded(self, query: str) -> bool:
        """检查是否已下载过"""
        return self._find_existing(query) is not None

    def _find_existing(self, query: str) -> Optional[Path]:
        """查找已存在的文件"""
        # 快速匹配：检查 progress 记录
        completed = self._progress.get("completed", [])
        for item in completed:
            if item.get("raw") == query:
                path = Path(item.get("file", ""))
                if path.exists():
                    return path

        # 按文件名模糊匹配
        mp3_files = list(self.output_dir.glob("*.mp3"))
        query_parts = set(query.lower().split())
        for f in mp3_files:
            name_parts = set(f.stem.lower().split())
            overlap = query_parts & name_parts
            if len(overlap) >= min(2, len(query_parts)):
                return f

        return None
