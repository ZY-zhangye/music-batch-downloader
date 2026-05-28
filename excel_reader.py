"""Excel 文件读取模块"""

from pathlib import Path
from dataclasses import dataclass


@dataclass
class SongEntry:
    """Excel 中的一行歌曲数据"""
    row: int
    raw_text: str       # G列原始文本
    external_link: str  # H列外部链接（可能为空）

    def __repr__(self):
        return f"Row{self.row}: {self.raw_text[:50]}"


def read_excel(file_path: str, text_col: int = 7, link_col: int = 8) -> list[SongEntry]:
    """
    读取 Excel 文件中的歌曲数据。

    Args:
        file_path: Excel 文件路径
        text_col: 歌曲文本所在列号（1-based，默认第7列即G列）
        link_col: 外部链接所在列号（1-based，默认第8列即H列）

    Returns:
        SongEntry 列表
    """
    import openpyxl

    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active

    entries = []
    for row_idx in range(2, ws.max_row + 1):  # 跳过表头
        raw_text = ws.cell(row=row_idx, column=text_col).value
        external_link = ws.cell(row=row_idx, column=link_col).value

        if raw_text is None or str(raw_text).strip() == "":
            continue

        raw_text = str(raw_text).strip()
        external_link = str(external_link).strip() if external_link else ""
        # 清理 "(空)"、"无" 等无效链接标记
        if external_link in ("(空)", "无", ""):
            external_link = ""

        entries.append(SongEntry(
            row=row_idx,
            raw_text=raw_text,
            external_link=external_link,
        ))

    wb.close()
    return entries
