"""语言过滤器 —— 检测并排除日韩歌曲/歌手"""

import re

# Unicode 范围
_HANGUL = re.compile(r'[가-힯ᄀ-ᇿ㄰-㆏]')  # 韩文
_HIRAGANA = re.compile(r'[぀-ゟ]')    # 平假名
_KATAKANA = re.compile(r'[゠-ヿ]')    # 片假名


def _has_hangul(text: str) -> bool:
    return bool(_HANGUL.search(text))


def _has_kana(text: str) -> bool:
    return bool(_HIRAGANA.search(text)) or bool(_KATAKANA.search(text))


def _detect_langdetect(text: str) -> str | None:
    """仅当含拉丁字符时才用 langdetect，避免纯 CJK 文本误判为韩语"""
    has_latin = bool(re.search(r'[a-zA-Z]{3,}', text))
    if not has_latin:
        return None
    try:
        from langdetect import detect, DetectorFactory
        DetectorFactory.seed = 0
        return detect(text)
    except Exception:
        return None


def is_japanese_or_korean(song_name: str, artist: str,
                          ai_is_japanese: bool = False,
                          ai_is_korean: bool = False) -> tuple[bool, str]:
    """
    判断歌曲是否为日语或韩语。

    检测策略（按优先级）：
    1. AI (DeepSeek) 标记 — 能识别拉丁字母写的日韩艺人
    2. Unicode 快速扫描 — 韩文 Hangul / 日文假名
    3. langdetect — 仅在含拉丁字符时启用

    Returns:
        (是否为日韩, 原因说明)
    """
    if ai_is_korean:
        return True, "AI 识别为韩语/K-pop"
    if ai_is_japanese:
        return True, "AI 识别为日语/J-pop"

    if _has_hangul(artist) or _has_hangul(song_name):
        return True, "包含韩文 Hangul 字符"

    if _has_kana(artist) or _has_kana(song_name):
        return True, "包含日文假名"

    text = f"{artist} {song_name}".strip()
    if text and len(text) >= 4:
        lang = _detect_langdetect(text)
        if lang == "ko":
            return True, "langdetect 检测为韩语"
        if lang == "ja":
            return True, "langdetect 检测为日语"

    return False, ""


class SongFilter:
    """歌曲过滤器"""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.stats = {"total": 0, "filtered": 0, "passed": 0}

    def should_skip(self, parsed_song) -> tuple[bool, str]:
        """
        判断歌曲是否应该被跳过。

        Returns:
            (是否跳过, 跳过原因)
        """
        self.stats["total"] += 1

        if not self.enabled:
            self.stats["passed"] += 1
            return False, ""

        if not parsed_song.is_valid:
            self.stats["filtered"] += 1
            return True, "无法解析歌名/歌手"

        is_jk, reason = is_japanese_or_korean(
            parsed_song.song_name,
            parsed_song.artist,
            ai_is_japanese=parsed_song.is_japanese,
            ai_is_korean=parsed_song.is_korean,
        )

        if is_jk:
            self.stats["filtered"] += 1
            return True, reason

        self.stats["passed"] += 1
        return False, ""
