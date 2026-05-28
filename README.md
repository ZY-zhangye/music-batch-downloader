# Music Batch Downloader

批量音乐下载工具 — 从 Excel 读取歌单，AI 智能解析歌名歌手，自动搜索并下载 MP3。

## 功能

- **Excel 读取** — 支持任意格式的歌单（歌名+歌手混合文本）
- **AI 解析** — 接入 DeepSeek API，智能识别歌名、歌手、语言（日/韩标记）
- **日韩过滤** — 自动排除日语/韩语歌手和歌曲
- **批次预览** — 解析完成后可逐批展开审核，勾选要下载的歌曲
- **断点续传** — 停止后可继续，不会重复解析或下载
- **可换源架构** — 抽象音乐源接口，方便切换搜索平台

## 安装

```bash
pip install -r requirements.txt
```

### ffmpeg

程序需要 ffmpeg 来转换 MP3。将 `ffmpeg.exe` 和 `ffprobe.exe` 放入项目 `ffmpeg/` 目录即可，无需系统安装。

### DeepSeek API Key

1. 访问 [platform.deepseek.com](https://platform.deepseek.com/api_keys) 获取 API Key
2. 在程序 GUI 中填入，或手动创建 `config.json`:

```json
{
  "deepseek_api_key": "sk-xxx",
  "deepseek_base_url": "https://api.deepseek.com/v1",
  "deepseek_model": "deepseek-v4-pro"
}
```

## 使用

```bash
python main.py
```

1. 选择 Excel 文件（歌曲信息在 G 列）
2. 填入 DeepSeek API Key
3. （可选）勾选「解析后预览批次」— 解析完后审核勾选
4. 点击「开始下载」

## Excel 格式

| 列 | 内容 |
|----|------|
| G | 歌名+歌手（格式不限：`歌名+歌手` / `歌名-歌手` / `《歌名》歌手` 等） |
| H | 外部链接（可选，暂未使用） |

## 项目结构

```
├── main.py              # GUI 主程序
├── config.py            # 配置管理
├── excel_reader.py      # Excel 读取
├── song_parser.py       # AI 解析（DeepSeek + 正则回退）
├── music_source.py      # 音乐源抽象接口
├── youtube_source.py    # YouTube 源（yt-dlp）
├── filter.py            # 日韩语言过滤器
├── downloader.py        # 下载编排器
├── review_dialog.py     # 批次审核对话框
└── requirements.txt     # 依赖
```

## 添加新音乐源

实现 `music_source.py` 中的 `MusicSource` 接口即可：

```python
class KugouSource(MusicSource):
    @property
    def name(self) -> str:
        return "酷狗音乐"

    def search(self, query: str, limit: int = 3) -> list[SearchResult]:
        # 调用酷狗 API 搜索
        ...

    def download(self, result, output_dir, ...) -> DownloadResult:
        # 下载歌曲
        ...
```

然后在 `main.py` 中替换 `YouTubeSource` 为 `KugouSource`。
