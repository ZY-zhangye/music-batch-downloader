"""批次查看/选择对话框 —— 解析完成后预览和勾选批次"""

import tkinter as tk
from tkinter import ttk


class BatchReviewDialog:
    """批次审核对话框"""

    def __init__(self, parent, parsed_songs: list, batch_size: int = 30):
        """
        Args:
            parent: 父窗口
            parsed_songs: ParsedSong 对象列表
            batch_size: 每批数量
        """
        self.parsed_songs = parsed_songs
        self.batch_size = batch_size
        self.result: list[int] | None = None  # 用户选中的索引列表

        self._top = tk.Toplevel(parent)
        self._top.title("审核批次 — 勾选要下载的歌曲")
        self._top.geometry("800x700")
        self._top.minsize(600, 400)
        self._top.transient(parent)
        self._top.grab_set()

        # 批次数据
        self._batches = []
        for i in range(0, len(parsed_songs), batch_size):
            chunk = parsed_songs[i:i + batch_size]
            self._batches.append(chunk)

        # 每个批次的变量
        self._batch_vars: list[tk.BooleanVar] = []
        self._song_vars: list[tk.BooleanVar] = []  # 每个歌曲的变量
        self._batch_frames: list[tk.Frame] = []
        self._song_frames: list[tk.Frame | None] = []  # 展开后的歌曲列表 frame
        self._expanded: list[bool] = []

        self._build_ui()
        self._top.wait_window()

    @property
    def selected_indices(self) -> list[int]:
        """返回用户选中的 parsed_songs 索引"""
        if self.result is not None:
            return self.result
        # 默认全选
        return list(range(len(self.parsed_songs)))

    # ── UI 构建 ───────────────────────────────────────────────

    def _build_ui(self):
        # 顶部工具栏
        toolbar = tk.Frame(self._top, padx=10, pady=10)
        toolbar.pack(fill=tk.X)

        tk.Label(toolbar, text=f"共 {len(self._batches)} 个批次 / {len(self.parsed_songs)} 首歌曲",
                 font=("", 10, "bold")).pack(side=tk.LEFT, padx=(0, 20))

        tk.Button(toolbar, text="全选", command=self._select_all, width=8).pack(side=tk.LEFT, padx=3)
        tk.Button(toolbar, text="取消全选", command=self._deselect_all, width=10).pack(side=tk.LEFT, padx=3)
        tk.Button(toolbar, text="反选", command=self._invert, width=8).pack(side=tk.LEFT, padx=3)
        tk.Button(toolbar, text="展开全部", command=self._expand_all, width=10).pack(side=tk.LEFT, padx=3)
        tk.Button(toolbar, text="折叠全部", command=self._collapse_all, width=10).pack(side=tk.LEFT, padx=3)

        # 滚动区域
        canvas_frame = tk.Frame(self._top)
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=10)

        self._canvas = tk.Canvas(canvas_frame, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=self._canvas.yview)
        self._scroll_frame = tk.Frame(self._canvas)

        self._scroll_frame.bind("<Configure>",
            lambda e: self._canvas.configure(scrollregion=self._canvas.bbox("all")))

        self._canvas.create_window((0, 0), window=self._scroll_frame, anchor="nw",
                                   tags="inner", width=self._canvas.winfo_reqwidth())

        self._canvas.configure(yscrollcommand=scrollbar.set)
        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # 鼠标滚轮
        def _on_mousewheel(event):
            self._canvas.yview_scroll(-1 * (event.delta // 120), "units")
        self._canvas.bind_all("<MouseWheel>", _on_mousewheel)
        self._top.bind("<Destroy>", lambda e: self._canvas.unbind_all("<MouseWheel>"))

        # Canvas 宽度跟随
        def _configure_canvas(event):
            self._canvas.itemconfig("inner", width=event.width)
        self._canvas.bind("<Configure>", _configure_canvas)

        # 构建批次条目
        for batch_idx, batch in enumerate(self._batches):
            self._build_batch_row(batch_idx, batch)

        # 底部按钮
        bottom = tk.Frame(self._top, padx=10, pady=10)
        bottom.pack(fill=tk.X, side=tk.BOTTOM)

        self._status_label = tk.Label(bottom, text="", font=("", 10))
        self._status_label.pack(side=tk.LEFT)

        tk.Button(bottom, text="确认下载选中歌曲", command=self._confirm,
                  bg="#28a745", fg="white", font=("", 11, "bold"), width=20).pack(side=tk.RIGHT)
        tk.Button(bottom, text="取消", command=self._cancel, width=10).pack(side=tk.RIGHT, padx=10)

        self._update_status()

    def _build_batch_row(self, batch_idx: int, batch: list):
        """构建一个批次行"""
        start_num = batch_idx * self.batch_size + 1
        end_num = start_num + len(batch) - 1

        # 批次变量
        bv = tk.BooleanVar(value=True)
        self._batch_vars.append(bv)
        self._expanded.append(False)
        self._song_frames.append(None)

        # 批次主行 Frame
        row_frame = tk.Frame(self._scroll_frame, bd=1, relief=tk.SOLID)
        row_frame.pack(fill=tk.X, pady=1, padx=2)

        header = tk.Frame(row_frame, padx=8, pady=4)
        header.pack(fill=tk.X)

        # Checkbox
        cb = tk.Checkbutton(header, variable=bv,
                           command=lambda bi=batch_idx: self._on_batch_toggle(bi))
        cb.pack(side=tk.LEFT)

        # 批次标签
        preview = ", ".join(f"{s.song_name}" for s in batch[:4])
        if len(batch) > 4:
            preview += f" ...等{len(batch)}首"
        label_text = f"批次 {batch_idx + 1}  ({len(batch)} 首,  #{start_num}-#{end_num})  {preview}"
        tk.Label(header, text=label_text, font=("", 9)).pack(side=tk.LEFT, padx=8)

        # 展开/折叠按钮
        expand_btn = tk.Button(header, text="▸ 展开", width=8, relief=tk.FLAT,
                              command=lambda bi=batch_idx: self._toggle_expand(bi))
        expand_btn.pack(side=tk.RIGHT, padx=4)
        expand_btn._batch_idx = batch_idx  # 存储引用

        # 存储 frame 和 btn 引用
        row_frame._batch_idx = batch_idx
        row_frame._expand_btn = expand_btn
        self._batch_frames.append(row_frame)

        # 为每首歌创建变量
        for song in batch:
            self._song_vars.append(tk.BooleanVar(value=True))

    def _toggle_expand(self, batch_idx: int):
        """展开/折叠批次"""
        self._expanded[batch_idx] = not self._expanded[batch_idx]

        # 移除旧的歌曲 frame
        old_frame = self._song_frames[batch_idx]
        if old_frame:
            old_frame.destroy()
            self._song_frames[batch_idx] = None

        if self._expanded[batch_idx]:
            # 创建歌曲列表
            batch = self._batches[batch_idx]
            song_base = batch_idx * self.batch_size

            sf = tk.Frame(self._batch_frames[batch_idx], padx=30, pady=2, bg="#f0f0f0")
            sf.pack(fill=tk.X, before=self._batch_frames[batch_idx]._expand_btn.master)

            for j, song in enumerate(batch):
                song_idx = song_base + j
                sv = self._song_vars[song_idx]

                song_row = tk.Frame(sf, bg="#f0f0f0")
                song_row.pack(fill=tk.X, pady=1)

                tk.Checkbutton(song_row, variable=sv,
                              command=lambda bi=batch_idx: self._on_song_toggle(bi)).pack(side=tk.LEFT)

                artist_str = f" — {song.artist}" if song.artist else ""
                flags = []
                if song.is_korean:
                    flags.append("韩")
                if song.is_japanese:
                    flags.append("日")
                flag_str = f"  [{','.join(flags)}]" if flags else ""
                tk.Label(song_row, text=f"{song.song_name}{artist_str}{flag_str}",
                        font=("", 9), bg="#f0f0f0").pack(side=tk.LEFT, padx=5)

            self._song_frames[batch_idx] = sf
            btn_text = "▾ 折叠"
        else:
            btn_text = "▸ 展开"

        self._batch_frames[batch_idx]._expand_btn.configure(text=btn_text)

    def _on_batch_toggle(self, batch_idx: int):
        """批次勾选变化 → 同步子项"""
        state = self._batch_vars[batch_idx].get()
        song_base = batch_idx * self.batch_size
        for j in range(len(self._batches[batch_idx])):
            self._song_vars[song_base + j].set(state)
        self._update_status()

    def _on_song_toggle(self, batch_idx: int):
        """歌曲勾选变化 → 更新批次状态"""
        song_base = batch_idx * self.batch_size
        batch_len = len(self._batches[batch_idx])
        all_on = all(self._song_vars[song_base + j].get() for j in range(batch_len))
        all_off = all(not self._song_vars[song_base + j].get() for j in range(batch_len))
        if all_on:
            self._batch_vars[batch_idx].set(True)
        elif all_off:
            self._batch_vars[batch_idx].set(False)
        self._update_status()

    def _select_all(self):
        for bv in self._batch_vars:
            bv.set(True)
        for sv in self._song_vars:
            sv.set(True)
        self._update_status()

    def _deselect_all(self):
        for bv in self._batch_vars:
            bv.set(False)
        for sv in self._song_vars:
            sv.set(False)
        self._update_status()

    def _invert(self):
        for bv in self._batch_vars:
            bv.set(not bv.get())
        for sv in self._song_vars:
            sv.set(not sv.get())
        self._update_status()

    def _expand_all(self):
        for bi in range(len(self._batches)):
            if not self._expanded[bi]:
                self._toggle_expand(bi)

    def _collapse_all(self):
        for bi in range(len(self._batches)):
            if self._expanded[bi]:
                self._toggle_expand(bi)

    def _update_status(self):
        total = len(self._song_vars)
        selected = sum(1 for sv in self._song_vars if sv.get())
        self._status_label.configure(text=f"已选: {selected} / {total} 首")

    def _confirm(self):
        self.result = [i for i, sv in enumerate(self._song_vars) if sv.get()]
        if not self.result:
            self._status_label.configure(text="请至少选择一首歌曲!", )
            return
        self._top.destroy()

    def _cancel(self):
        self.result = []
        self._top.destroy()
