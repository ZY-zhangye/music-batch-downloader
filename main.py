"""主程序入口 + GUI 界面"""

import json
import shutil
import threading
from pathlib import Path

import ttkbootstrap as tb
from ttkbootstrap.constants import *
from ttkbootstrap.widgets.scrolled import ScrolledText

from config import AppConfig
from excel_reader import read_excel
from song_parser import SongParser
from filter import SongFilter
from youtube_source import YouTubeSource
from downloader import DownloadManager
from review_dialog import BatchReviewDialog

# 项目根目录
ROOT = Path(__file__).parent.resolve()

# 可用的 DeepSeek 模型列表
AVAILABLE_MODELS = ["deepseek-v4-pro", "deepseek-v4-flash"]


def get_ffmpeg_path() -> Path | None:
    """查找 ffmpeg，优先使用项目自带的"""
    bundled = ROOT / "ffmpeg" / "ffmpeg.exe"
    if bundled.exists():
        return bundled
    system = shutil.which("ffmpeg")
    if system:
        return Path(system)
    return None


def get_ffprobe_path() -> Path | None:
    """查找 ffprobe"""
    bundled = ROOT / "ffmpeg" / "ffprobe.exe"
    if bundled.exists():
        return bundled
    system = shutil.which("ffprobe")
    if system:
        return Path(system)
    return None


def check_ffmpeg() -> bool:
    return get_ffmpeg_path() is not None


class MusicDownloaderApp:
    """主应用 GUI"""

    def __init__(self):
        self.config = AppConfig.load()
        self._running = False
        self._thread: threading.Thread | None = None

        self.root = tb.Window(themename="superhero")
        self.root.title("音乐批量下载工具")
        self.root.geometry("900x750")
        self.root.minsize(700, 500)

        self._build_ui()
        self._load_config_to_ui()

    # ── UI 构建 ───────────────────────────────────────────────

    def _build_ui(self):
        # 顶部：文件选择
        file_frame = tb.Frame(self.root, padding=10)
        file_frame.pack(fill=X)
        file_frame.columnconfigure(1, weight=1)

        tb.Label(file_frame, text="Excel 文件:", width=10).grid(row=0, column=0, sticky=W, padx=(0, 5))
        self._file_var = tb.StringVar(value=self.config.excel_path)
        tb.Entry(file_frame, textvariable=self._file_var).grid(row=0, column=1, sticky=EW, padx=(0, 5))
        tb.Button(file_frame, text="浏览...", command=self._browse_file, bootstyle=SECONDARY).grid(row=0, column=2)

        # 设置面板
        settings = tb.Labelframe(self.root, text="设置", padding=10)
        settings.pack(fill=X, padx=10, pady=(0, 5))

        # --- 第1行: API Key + API URL ---
        tb.Label(settings, text="API Key:").grid(row=0, column=0, sticky=W, padx=(0, 10), pady=2)
        self._api_key_var = tb.StringVar(value=self.config.deepseek_api_key)
        api_entry = tb.Entry(settings, textvariable=self._api_key_var, width=45, show="*")
        api_entry.grid(row=0, column=1, sticky=W, pady=2)

        tb.Label(settings, text="API URL:").grid(row=0, column=2, sticky=W, padx=(20, 10), pady=2)
        self._api_url_var = tb.StringVar(value=self.config.deepseek_base_url)
        tb.Entry(settings, textvariable=self._api_url_var, width=35).grid(row=0, column=3, sticky=W, pady=2)

        # --- 第2行: 模型(下拉框) + 下载目录 ---
        tb.Label(settings, text="模型:").grid(row=1, column=0, sticky=W, padx=(0, 10), pady=2)
        self._model_var = tb.StringVar(value=self.config.deepseek_model)
        tb.Combobox(settings, textvariable=self._model_var, values=AVAILABLE_MODELS, width=22, state="readonly").grid(row=1, column=1, sticky=W, pady=2)

        tb.Label(settings, text="下载目录:").grid(row=1, column=2, sticky=W, padx=(20, 10), pady=2)
        dir_frame = tb.Frame(settings)
        dir_frame.grid(row=1, column=3, sticky=W, pady=2)
        self._dir_var = tb.StringVar(value=self.config.download_dir)
        tb.Entry(dir_frame, textvariable=self._dir_var, width=28).pack(side=LEFT, padx=(0, 5))
        tb.Button(dir_frame, text="...", command=self._browse_dir, bootstyle=SECONDARY).pack(side=LEFT)

        # --- 第3行: 音质 + 过滤 + 跳过 + 续传 ---
        row2 = tb.Frame(settings)
        row2.grid(row=2, column=0, columnspan=4, sticky=W, pady=(5, 0))

        tb.Label(row2, text="音质 (kbps):").pack(side=LEFT, padx=(0, 5))
        self._quality_var = tb.StringVar(value=self.config.audio_quality)
        tb.Combobox(row2, textvariable=self._quality_var, values=["128", "192", "256", "320"], width=5, state="readonly").pack(side=LEFT, padx=(0, 20))

        self._filter_var = tb.BooleanVar(value=self.config.language_filter_enabled)
        tb.Checkbutton(row2, text="启用日韩过滤", variable=self._filter_var).pack(side=LEFT, padx=(0, 20))

        self._skip_var = tb.BooleanVar(value=self.config.skip_existing)
        tb.Checkbutton(row2, text="跳过已下载", variable=self._skip_var).pack(side=LEFT, padx=(0, 20))

        self._resume_var = tb.BooleanVar(value=True)
        tb.Checkbutton(row2, text="断点续传", variable=self._resume_var).pack(side=LEFT, padx=(0, 20))

        self._preview_var = tb.BooleanVar(value=False)
        tb.Checkbutton(row2, text="解析后预览批次", variable=self._preview_var).pack(side=LEFT)

        # 统计信息
        stats_frame = tb.Frame(self.root, padding=(10, 5))
        stats_frame.pack(fill=X)

        self._stats_vars = {
            "total": tb.StringVar(value="总计: 0"),
            "done": tb.StringVar(value="成功: 0"),
            "failed": tb.StringVar(value="失败: 0"),
            "skipped": tb.StringVar(value="跳过: 0"),
            "current": tb.StringVar(value="就绪"),
        }
        for var in self._stats_vars.values():
            tb.Label(stats_frame, textvariable=var, font=("Consolas", 10)).pack(side=LEFT, padx=10)

        # 进度条
        self._progress = tb.Progressbar(self.root, mode=DETERMINATE, bootstyle=SUCCESS)
        self._progress.pack(fill=X, padx=10, pady=(5, 0))

        # 日志区
        log_frame = tb.Labelframe(self.root, text="运行日志", padding=5)
        log_frame.pack(fill=BOTH, expand=True, padx=10, pady=5)

        self._log = ScrolledText(log_frame, height=15, autohide=True, vbar=True)
        self._log.pack(fill=BOTH, expand=True)
        self._log.text.configure(state=DISABLED, font=("Consolas", 9))

        # ffmpeg 状态
        ffmpeg_ok = check_ffmpeg()
        ffmpeg_path = get_ffmpeg_path()
        ffmpeg_text = f"ffmpeg: 已就绪 ({ffmpeg_path})" if ffmpeg_ok else "ffmpeg: 未安装（下载功能不可用！）"
        ffmpeg_color = "green" if ffmpeg_ok else "red"
        self._ffmpeg_label = tb.Label(self.root, text=ffmpeg_text, foreground=ffmpeg_color, font=("", 9))
        self._ffmpeg_label.pack(anchor=W, padx=10, pady=(0, 5))

        # 底部按钮
        btn_frame = tb.Frame(self.root, padding=10)
        btn_frame.pack(fill=X)

        self._start_btn = tb.Button(btn_frame, text="开始下载", command=self._start, bootstyle=SUCCESS, width=15)
        self._start_btn.pack(side=LEFT, padx=(0, 10))

        self._stop_btn = tb.Button(btn_frame, text="停止", command=self._stop, bootstyle=DANGER, width=10, state=DISABLED)
        self._stop_btn.pack(side=LEFT, padx=(0, 10))

        tb.Button(btn_frame, text="保存设置", command=self._save_config, bootstyle=INFO).pack(side=LEFT, padx=(0, 20))

        self._test_btn = tb.Button(btn_frame, text="测试解析（仅预览）", command=self._test_parse, bootstyle=WARNING)
        self._test_btn.pack(side=LEFT)

    # ── 配置读写 ──────────────────────────────────────────────

    def _load_config_to_ui(self):
        self._file_var.set(self.config.excel_path)
        self._api_key_var.set(self.config.deepseek_api_key)
        self._api_url_var.set(self.config.deepseek_base_url)
        if self.config.deepseek_model in AVAILABLE_MODELS:
            self._model_var.set(self.config.deepseek_model)
        else:
            self._model_var.set(AVAILABLE_MODELS[0])
        self._dir_var.set(self.config.download_dir)
        self._quality_var.set(self.config.audio_quality)
        self._filter_var.set(self.config.language_filter_enabled)
        self._skip_var.set(self.config.skip_existing)

    def _sync_ui_to_config(self):
        self.config.excel_path = self._file_var.get()
        self.config.deepseek_api_key = self._api_key_var.get()
        self.config.deepseek_base_url = self._api_url_var.get()
        self.config.deepseek_model = self._model_var.get()
        self.config.download_dir = self._dir_var.get()
        self.config.audio_quality = self._quality_var.get()
        self.config.language_filter_enabled = self._filter_var.get()
        self.config.skip_existing = self._skip_var.get()

    def _save_config(self):
        self._sync_ui_to_config()
        self.config.save()
        self._log_message("设置已保存")

    # ── 文件浏览 ──────────────────────────────────────────────

    def _browse_file(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="选择 Excel 文件",
            filetypes=[("Excel 文件", "*.xlsx *.xls"), ("所有文件", "*.*")],
        )
        if path:
            self._file_var.set(path)

    def _browse_dir(self):
        from tkinter import filedialog
        path = filedialog.askdirectory(title="选择下载目录")
        if path:
            self._dir_var.set(path)

    # ── 日志 ──────────────────────────────────────────────────

    def _log_message(self, msg: str):
        self._log.text.configure(state=NORMAL)
        self._log.text.insert(END, msg + "\n")
        self._log.text.see(END)
        self._log.text.configure(state=DISABLED)

    def _clear_log(self):
        self._log.text.configure(state=NORMAL)
        self._log.text.delete("1.0", END)
        self._log.text.configure(state=DISABLED)

    # ── 核心流程 ──────────────────────────────────────────────

    def _start(self):
        """开始下载"""
        if self._running:
            return

        self._sync_ui_to_config()

        excel_path = self._file_var.get().strip()
        if not excel_path or not Path(excel_path).exists():
            self._log_message("[错误] 请先选择有效的 Excel 文件")
            return

        if not check_ffmpeg():
            self._log_message("[错误] ffmpeg 未找到，下载功能不可用")
            return

        self._running = True
        self._start_btn.configure(state=DISABLED)
        self._stop_btn.configure(state=NORMAL)
        self._test_btn.configure(state=DISABLED)
        self._clear_log()

        self._thread = threading.Thread(target=self._run_flow, daemon=True)
        self._thread.start()

    def _stop(self):
        """停止"""
        self._running = False
        self._log_message("[!] 正在停止...（当前下载完成后停止）")
        self._stop_btn.configure(state=DISABLED)

    def _update_progress(self, current: int, total: int, status: str):
        """更新进度（线程安全）"""
        self.root.after(0, lambda: self._do_update_progress(current, total, status))

    def _do_update_progress(self, current: int, total: int, status: str):
        self._progress.configure(value=(current / total * 100) if total > 0 else 0)
        self._stats_vars["current"].set(status[:80])
        self._log_message(status)

    def _get_progress_file(self) -> Path:
        """获取进度文件路径"""
        excel_name = Path(self._file_var.get()).stem
        return Path(self.config.download_dir) / f".progress_{excel_name}.json"

    def _load_progress(self) -> dict:
        """加载上次进度"""
        pf = self._get_progress_file()
        if pf.exists():
            try:
                with open(pf, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError):
                pass
        return {}

    def _save_progress(self, data: dict):
        """保存进度"""
        pf = self._get_progress_file()
        pf.parent.mkdir(parents=True, exist_ok=True)
        with open(pf, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _run_flow(self):
        """后台线程：执行完整工作流"""
        try:
            excel_path = self._file_var.get()
            resume = self._resume_var.get()
            progress = self._load_progress() if resume else {}

            # 1. 读取 Excel
            self._update_progress(0, 100, "[1/5] 读取 Excel 文件...")
            entries = read_excel(excel_path)
            self.root.after(0, lambda: self._stats_vars["total"].set(f"总计: {len(entries)}"))
            self._log_message(f"读取到 {len(entries)} 条数据")

            if not entries:
                self._log_message("[错误] Excel 中无有效数据")
                self._on_done()
                return

            # 检查是否有已完成的解析结果
            parsed = progress.get("parsed")
            if parsed is None:
                # 2. 解析歌名/歌手
                self._update_progress(0, 100, "[2/5] 解析歌名和歌手（AI 分析中...）")
                parser_obj = SongParser(self.config)
                parsed_raw = parser_obj.parse_all(entries, progress_callback=self._update_progress)
                valid_count = sum(1 for p in parsed_raw if p.is_valid)
                self._log_message(f"解析完成: {valid_count}/{len(parsed_raw)} 条有效")

                # 把 ParsedSong 序列化保存
                parsed = []
                for ps in parsed_raw:
                    parsed.append({
                        "song_name": ps.song_name,
                        "artist": ps.artist,
                        "confidence": ps.confidence,
                        "raw_text": ps.raw_text,
                        "is_japanese": ps.is_japanese,
                        "is_korean": ps.is_korean,
                    })
                progress["parsed"] = parsed
                progress["total"] = len(parsed)
                self._save_progress(progress)
            else:
                self._log_message(f"[续传] 加载已完成的解析结果 ({len(parsed)} 条)")

            # 重建 ParsedSong 对象
            from song_parser import ParsedSong
            parsed_objs = [ParsedSong(**p) for p in parsed]

            # 2.5 预览批次（可选）
            if self._preview_var.get() and parsed_objs:
                self._update_progress(0, 1, "[2.5/5] 等待审核批次...")
                review_event = threading.Event()
                selected_result = []

                def _show_review():
                    dialog = BatchReviewDialog(self.root, parsed_objs, batch_size=30)
                    selected_result.append(dialog.selected_indices)
                    review_event.set()

                self.root.after(0, _show_review)
                review_event.wait()  # 等待用户确认

                selected = selected_result[0] if selected_result else []
                parsed_objs = [parsed_objs[i] for i in selected]
                self._log_message(f"用户选择: {len(parsed_objs)}/{len(parsed)} 首")

            # 3. 过滤日韩
            self._update_progress(0, len(parsed_objs), "[3/5] 过滤日韩歌曲...")
            song_filter = SongFilter(enabled=self.config.language_filter_enabled)

            # 恢复已完成的下载记录
            completed_raw_texts = set(progress.get("completed_raw_texts", []))

            # 统计
            total = len(parsed_objs)
            already_done = len(completed_raw_texts)
            skip_count = 0
            to_download = []

            for ps in parsed_objs:
                should_skip, reason = song_filter.should_skip(ps)
                if should_skip:
                    skip_count += 1
                    self._log_message(f"  [过滤] {ps.song_name} — {ps.artist} ({reason})")
                elif ps.raw_text in completed_raw_texts:
                    pass  # 已下载
                else:
                    to_download.append(ps)

            self.root.after(0, lambda: self._stats_vars["skipped"].set(f"跳过: {skip_count}"))
            self.root.after(0, lambda: self._stats_vars["done"].set(f"成功: {already_done}"))
            self._log_message(f"过滤完成: {skip_count} 条被排除, {already_done} 条已完成, {len(to_download)} 条待下载")

            if not to_download:
                self._log_message("所有歌曲已处理完毕!")
                self._on_done()
                return

            # 4. 初始化下载源（传入 ffmpeg 路径）
            ffmpeg_path = get_ffmpeg_path()
            ffprobe_path = get_ffprobe_path()
            source = YouTubeSource(
                audio_quality=self.config.audio_quality,
                ffmpeg_location=str(ffmpeg_path.parent) if ffmpeg_path else None,
            )

            # 5. 批量下载
            self._update_progress(0, len(to_download), "[4/5] 开始下载...")

            download_dir = Path(self.config.download_dir)

            from youtube_source import DownloadResult

            for i, ps in enumerate(to_download):
                if not self._running:
                    self._log_message("[!] 用户停止")
                    break

                query = f"{ps.song_name} {ps.artist}".strip()

                # 检查已存在
                if self.config.skip_existing and self._find_mp3(download_dir, query):
                    completed_raw_texts.add(ps.raw_text)
                    progress["completed_raw_texts"] = list(completed_raw_texts)
                    self._save_progress(progress)
                    self._update_progress(i + 1, len(to_download), f"[已有] {query}")
                    continue

                # 搜索
                self._update_progress(i + 1, len(to_download), f"[搜索] {query}")
                results = source.search(query, limit=3)

                if not results:
                    self._update_progress(i + 1, len(to_download), f"[失败] {query} — 未找到结果")
                    continue

                # 下载（自动回退备选）
                dl_result = DownloadResult(success=False, error="")
                for rank, sr in enumerate(results):
                    def _hook(pct, status):
                        self._update_progress(i + 1, len(to_download),
                            f"[下载 {pct:.0f}%] {query}")

                    dl_result = source.download(sr, download_dir, progress_callback=_hook)

                    if dl_result.success:
                        break
                    else:
                        self._log_message(f"  备选{rank+1} 失败: {dl_result.error}")

                if dl_result.success:
                    completed_raw_texts.add(ps.raw_text)
                    progress["completed_raw_texts"] = list(completed_raw_texts)
                    self._save_progress(progress)
                    already_done += 1
                    self.root.after(0, lambda d=already_done: self._stats_vars["done"].set(f"成功: {d}"))
                    self._update_progress(i + 1, len(to_download), f"[完成] {query}")
                else:
                    self._update_progress(i + 1, len(to_download), f"[失败] {query} — {dl_result.error}")

            # 汇总
            self._log_message("=" * 50)
            self._log_message(f"全部完成! 成功: {len(completed_raw_texts)}, 跳过: {skip_count}, 本次待处理: {len(to_download)}")

        except Exception as e:
            self._log_message(f"[异常] {e}")
            import traceback
            self._log_message(traceback.format_exc())
        finally:
            self._on_done()

    def _find_mp3(self, directory: Path, query: str) -> bool:
        """检查目录下是否有匹配的 mp3 文件"""
        if not directory.exists():
            return False
        query_parts = set(query.lower().split())
        for f in directory.glob("*.mp3"):
            name_parts = set(f.stem.lower().split())
            overlap = query_parts & name_parts
            if len(overlap) >= min(2, len(query_parts)):
                return True
        return False

    def _on_done(self):
        """流程完成后的清理"""
        self._running = False
        self.root.after(0, lambda: self._start_btn.configure(state=NORMAL))
        self.root.after(0, lambda: self._stop_btn.configure(state=DISABLED))
        self.root.after(0, lambda: self._test_btn.configure(state=NORMAL))
        self.root.after(0, lambda: self._progress.configure(value=100))

    # ── 测试解析 ──────────────────────────────────────────────

    def _test_parse(self):
        """仅测试解析，不下载"""
        self._sync_ui_to_config()

        excel_path = self._file_var.get().strip()
        if not excel_path or not Path(excel_path).exists():
            self._log_message("[错误] 请先选择有效的 Excel 文件")
            return

        self._start_btn.configure(state=DISABLED)
        self._test_btn.configure(state=DISABLED)
        self._clear_log()

        def _run_test():
            try:
                entries = read_excel(excel_path)
                self.root.after(0, lambda: self._log_message(f"读取到 {len(entries)} 条数据"))

                from song_parser import regex_parse
                regex_ok = sum(1 for e in entries if regex_parse(e.raw_text) and regex_parse(e.raw_text).is_valid)
                self.root.after(0, lambda: self._log_message(f"正则解析成功: {regex_ok}/{len(entries)}"))

                if self.config.deepseek_api_key:
                    self.root.after(0, lambda: self._log_message("DeepSeek API 已配置，执行完整解析..."))

                    from song_parser import SongParser
                    sp = SongParser(self.config)
                    sample = entries[:30]
                    results = sp.parse_all(sample, progress_callback=lambda c, t, m: None)

                    from filter import SongFilter
                    sf = SongFilter(enabled=self.config.language_filter_enabled)

                    for entry, ps in zip(sample, results):
                        skip, reason = sf.should_skip(ps)
                        flag = f" [过滤: {reason}]" if skip else ""
                        msg = f"  {ps.song_name:20s} | {ps.artist:15s} | 置信度:{ps.confidence:.1f}{flag}"
                        self.root.after(0, lambda m=msg: self._log_message(m))

                    if len(entries) > 30:
                        self.root.after(0, lambda: self._log_message(f"  ...(仅预览前30条，共{len(entries)}条)"))
                else:
                    self.root.after(0, lambda: self._log_message("[提示] 设置 DeepSeek API Key 后可启用 AI 解析"))

            except Exception as e:
                self.root.after(0, lambda: self._log_message(f"[异常] {e}"))
            finally:
                self.root.after(0, lambda: self._start_btn.configure(state=NORMAL))
                self.root.after(0, lambda: self._test_btn.configure(state=NORMAL))

        threading.Thread(target=_run_test, daemon=True).start()

    def run(self):
        """启动 GUI"""
        self.root.mainloop()


if __name__ == "__main__":
    app = MusicDownloaderApp()
    app.run()
