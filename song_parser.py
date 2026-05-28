"""歌曲名/歌手提取模块 —— 优先 DeepSeek AI，辅以正则回退"""

import json
import re
import time
from dataclasses import dataclass, field
from typing import Optional

import requests


@dataclass
class ParsedSong:
    """解析后的歌曲信息"""
    song_name: str
    artist: str
    confidence: float = 1.0  # 置信度 0-1
    raw_text: str = ""
    is_japanese: bool = False
    is_korean: bool = False

    @property
    def is_valid(self) -> bool:
        return bool(self.song_name and self.song_name.strip())


# ── 正则回退解析器 ───────────────────────────────────────────

# 常见分隔模式：(歌名)分隔符(歌手)
_RE_PATTERNS = [
    # 书名号包裹歌名：《歌名》歌手
    re.compile(r'[《「]([^》」]+)[》」]\s*[-—~+＋、，,\s]?\s*(.+)'),
    # 歌名 - 歌手 / 歌名+歌手
    re.compile(r'^(.+?)\s*[-—~+＋——]\s*(.+?)(?:[（(][^)）]*[)）])?\s*$'),
    # 歌手在前：歌手 - 歌名（注意：用长度启发式判断）
    # 纯空格分隔
    re.compile(r'^(.+?)\s{2,}(.+?)\s*$'),
    # 歌手+歌名（无分隔符）：尝试在已知模式下拆分
]


def regex_parse(text: str) -> Optional[ParsedSong]:
    """正则回退：尝试用常见模式拆分歌名和歌手"""
    text = text.strip()
    if not text:
        return None

    # 清理掉纯数字、过短的无效输入
    if re.match(r'^\d+$', text):
        return None
    if len(text) < 2:
        return None

    # 模式1: 《歌名》歌手
    m = _RE_PATTERNS[0].match(text)
    if m:
        song = m.group(1).strip()
        artist = m.group(2).strip()
        if song and artist:
            return ParsedSong(song_name=song, artist=artist, confidence=0.75, raw_text=text)

    # 模式2: 歌名 - 歌手 / 歌名+歌手
    m = _RE_PATTERNS[1].match(text)
    if m:
        song = m.group(1).strip()
        artist = m.group(2).strip()
        # 排除 「歌名DJ版」这类无歌手的情况
        if song and artist and len(artist) >= 2:
            return ParsedSong(song_name=song, artist=artist, confidence=0.7, raw_text=text)

    # 模式3: 多空格分隔
    m = _RE_PATTERNS[2].match(text)
    if m:
        a = m.group(1).strip()
        b = m.group(2).strip()
        if a and b:
            # 通常歌名在前，但有时歌手在前（看长度）
            if len(a) <= 6 and len(b) > len(a):
                return ParsedSong(song_name=b, artist=a, confidence=0.5, raw_text=text)
            else:
                return ParsedSong(song_name=a, artist=b, confidence=0.5, raw_text=text)

    return None


# ── DeepSeek AI 解析器 ────────────────────────────────────────

SYSTEM_PROMPT = """你是一个音乐数据提取助手。你的任务是从任意格式的文本中提取歌曲名和歌手名，并判断是否为日韩歌曲。

规则：
1. 返回 JSON 数组，每个元素为 {"song_name": "...", "artist": "...", "is_japanese": false, "is_korean": false}
2. 如果文本中有多首歌，返回多个对象
3. 歌名和歌手名只保留核心部分，去掉"（版本）"、"DJ版"、"remix"等修饰
4. 如果无法确定歌手，artist 设为空字符串 ""
5. is_japanese: 歌手或歌曲是否为日语的（日本歌手/组合/动漫歌曲等）
6. is_korean: 歌手或歌曲是否为韩语的（K-pop组合/歌手等）
7. 对于 BLACKPINK、BTS、aespa、IVE、TWICE 等明显是 K-pop 的组合标记 is_korean=true
8. 对于米津玄师、YOASOBI、Ado、Official髭男dism 等明显是日本歌手标记 is_japanese=true
9. 不要编造内容，忠于原文
10. 只需要返回 JSON，不要解释

示例：
输入: "那个远方+陈楚生"
输出: [{"song_name": "那个远方", "artist": "陈楚生", "is_japanese": false, "is_korean": false}]

输入: "Whiplash——aespa"
输出: [{"song_name": "Whiplash", "artist": "aespa", "is_japanese": false, "is_korean": true}]"""


@dataclass
class DeepSeekParser:
    api_key: str
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    _session: requests.Session = field(default_factory=requests.Session)

    def __post_init__(self):
        self.api_key = self.api_key.strip()
        self.base_url = self.base_url.strip().rstrip("/")
        self.model = self.model.strip()

    def parse_batch(self, texts: list[str]) -> list[list[ParsedSong]]:
        """
        批量解析文本列表。

        Args:
            texts: 原始文本列表

        Returns:
            每个元素对应输入文本的解析结果列表（可能含多首歌）
        """
        if not self.api_key:
            raise ValueError("DeepSeek API Key 未设置")

        # 构建批量请求
        user_content = "请解析以下文本，对每个编号返回歌名和歌手：\n\n"
        for i, text in enumerate(texts):
            user_content += f"[{i}] {text}\n"
        user_content += "\n返回格式：{\"results\": [{\"index\": 编号, \"songs\": [{\"song_name\": \"...\", \"artist\": \"...\", \"is_japanese\": false, \"is_korean\": false}]}]}"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            "temperature": 0.1,
            "max_tokens": 8192,
            "thinking": {"type": "disabled"},
        }

        for attempt in range(3):
            try:
                resp = self._session.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=120,
                )
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"].strip()

                # 提取 JSON
                json_match = re.search(r'\{[\s\S]*\}', content)
                if not json_match:
                    if attempt < 2:
                        time.sleep(1 * (attempt + 1))
                        continue
                    return [[] for _ in texts]

                result = json.loads(json_match.group())
                results_map = {}
                for item in result.get("results", []):
                    idx = item["index"]
                    songs = []
                    for s in item.get("songs", []):
                        songs.append(ParsedSong(
                            song_name=s.get("song_name", "").strip(),
                            artist=s.get("artist", "").strip(),
                            confidence=0.9,
                            raw_text=texts[idx] if idx < len(texts) else "",
                            is_japanese=s.get("is_japanese", False),
                            is_korean=s.get("is_korean", False),
                        ))
                    results_map[idx] = songs

                return [results_map.get(i, []) for i in range(len(texts))]

            except (requests.RequestException, json.JSONDecodeError, KeyError) as e:
                err_detail = str(e)
                if hasattr(e, 'response') and e.response is not None:
                    try:
                        err_detail += f" | body: {e.response.text[:300]}"
                    except Exception:
                        pass
                if attempt < 2:
                    time.sleep(1 * (attempt + 1))
                else:
                    print(f"DeepSeek API 调用失败 (第{attempt+1}次): {err_detail}")
                    return [[] for _ in texts]

        return [[] for _ in texts]

    def parse_single(self, text: str) -> list[ParsedSong]:
        """解析单条文本"""
        results = self.parse_batch([text])
        return results[0] if results else []


# ── 联合解析器 ────────────────────────────────────────────────

class SongParser:
    """歌曲解析器：DeepSeek AI 为主，正则回退为辅"""

    def __init__(self, config):
        self.config = config
        self.ds_parser: Optional[DeepSeekParser] = None
        if config.deepseek_api_key:
            self.ds_parser = DeepSeekParser(
                api_key=config.deepseek_api_key,
                base_url=config.deepseek_base_url,
                model=config.deepseek_model,
            )

    def parse_all(self, entries, progress_callback=None) -> list[ParsedSong]:
        """
        解析所有 Excel 条目，返回扁平化的 ParsedSong 列表。

        Args:
            entries: SongEntry 列表
            progress_callback: 进度回调 (current_batch, total_batches, message)

        Returns:
            ParsedSong 列表（与原始条目一一对应，多歌曲的只取第一首）
        """
        from excel_reader import SongEntry

        raw_texts = [e.raw_text for e in entries]
        results: list[Optional[ParsedSong]] = [None] * len(raw_texts)

        # Phase 1: 正则快速处理简单格式
        regex_ok = 0
        unresolved_indices = []
        for i, text in enumerate(raw_texts):
            parsed = regex_parse(text)
            if parsed and parsed.is_valid:
                results[i] = parsed
                regex_ok += 1
            else:
                unresolved_indices.append(i)

        if progress_callback:
            progress_callback(0, 1, f"正则解析: {regex_ok}/{len(raw_texts)}, 待 AI 处理: {len(unresolved_indices)}")

        # Phase 2: DeepSeek 处理剩余复杂格式
        if unresolved_indices and self.ds_parser:
            batch_size = 30
            total_batches = (len(unresolved_indices) + batch_size - 1) // batch_size
            for batch_start in range(0, len(unresolved_indices), batch_size):
                batch_num = batch_start // batch_size + 1
                batch_indices = unresolved_indices[batch_start:batch_start + batch_size]
                batch_texts = [raw_texts[idx] for idx in batch_indices]

                if progress_callback:
                    progress_callback(batch_num, total_batches,
                        f"AI 解析第 {batch_num}/{total_batches} 批 ({len(batch_texts)} 条)...")

                try:
                    batch_results = self.ds_parser.parse_batch(batch_texts)
                    ai_ok = 0
                    for j, idx in enumerate(batch_indices):
                        songs = batch_results[j]
                        if songs:
                            results[idx] = songs[0]
                            ai_ok += 1
                        else:
                            results[idx] = ParsedSong(
                                song_name=raw_texts[idx],
                                artist="",
                                confidence=0.1,
                                raw_text=raw_texts[idx],
                            )
                    if progress_callback:
                        progress_callback(batch_num, total_batches,
                            f"AI 解析第 {batch_num}/{total_batches} 批: 成功 {ai_ok}/{len(batch_texts)}")
                except Exception as e:
                    msg = f"DeepSeek 批次 {batch_num} 解析失败: {e}"
                    print(msg)
                    if progress_callback:
                        progress_callback(batch_num, total_batches, msg)
                    for idx in batch_indices:
                        results[idx] = ParsedSong(
                            song_name=raw_texts[idx],
                            artist="",
                            confidence=0.1,
                            raw_text=raw_texts[idx],
                        )
        else:
            if not self.ds_parser and unresolved_indices:
                if progress_callback:
                    progress_callback(1, 1, f"未配置 API Key，{len(unresolved_indices)} 条用原文本当歌名")
            for idx in unresolved_indices:
                results[idx] = ParsedSong(
                    song_name=raw_texts[idx],
                    artist="",
                    confidence=0.2,
                    raw_text=raw_texts[idx],
                )

        return results
