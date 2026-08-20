#!/usr/bin/env python3
"""Translate AutoTags-style item-name lists from one language to another.

This is NOT the IndexedTags generator. It looks up FULL names in
Fallout4Strings.sqlite and rewrites AutoTags rule keys, for example:

    Blueprints|Encrypted Holotape=[NoteMisc]
        ->
    蓝图|加密全息卡带=[NoteMisc]

Regex fragments that cannot be exact-matched (Butcher.+Hook, Slocum.+)
are left unchanged and printed as warnings.

Typical use:
    python tools/en2cn.py AutoTags_en.ini -o AutoTags_cn.ini --from en --to cn
    python tools/en2cn.py rules.txt --grup MISC --from en --to cn
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent

# AutoTags 的 [SECTION] 与数据库 GRUP 不完全一致时的回退查找顺序
GRUP_FALLBACK = {
    "MODS": ["MISC"],
    "JUNK": ["JUNK", "MISC"],
    "OMOD": ["OMOD"],
    "CMPO": ["CMPO"],
}


def stringify(value) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return "" if text.lower() == "nan" else text


def find_db(explicit: Path | None) -> Path:
    if explicit is not None:
        if not explicit.is_file():
            sys.exit(f"未找到数据库: {explicit}")
        return explicit
    for name in ("Fallout4Strings.sqlite", "Fallout4Strings.sql"):
        candidate = ROOT / name
        if candidate.is_file():
            return candidate
    sys.exit("未找到 Fallout4Strings.sqlite，请先运行 python tools/xml2sql.py")


def build_lookup(df: pd.DataFrame, src_col: str, dst_col: str) -> dict[str, dict[str, str]]:
    """grup -> {source_name: dest_name}, plus '*' for any grup."""
    tables: dict[str, dict[str, str]] = {"*": {}}
    for _, row in df.iterrows():
        src = stringify(row[src_col])
        dst = stringify(row[dst_col])
        if not src or not dst:
            continue
        grup = stringify(row["GRUP"]) or "*"
        tables.setdefault(grup, {})
        tables[grup].setdefault(src, dst)
        tables["*"].setdefault(src, dst)
    return tables


def lookup_name(name: str, grup: str, tables: dict[str, dict[str, str]]) -> str | None:
    order = [grup] if grup else []
    order.extend(GRUP_FALLBACK.get(grup, []))
    order.append("*")
    seen = set()
    for key in order:
        if not key or key in seen:
            continue
        seen.add(key)
        found = tables.get(key, {}).get(name)
        if found:
            return found
    return None


# 含分组/量词的是正则，不能按 | 切开当物品名
REGEXISH = re.compile(r"[\[\](){}^$\\+*?]")


def translate_key(key: str, grup: str, tables: dict[str, dict[str, str]], missing: list[str]) -> str:
    if REGEXISH.search(key):
        found = lookup_name(key, grup, tables)
        if found:
            return found
        missing.append(key)
        return key
    parts = [p.strip() for p in key.split("|")]
    out = []
    for part in parts:
        if not part:
            continue
        found = lookup_name(part, grup, tables)
        if found:
            out.append(found)
        else:
            missing.append(part)
            out.append(part)
    return "|".join(out)


def translate_lines(lines: list[str], tables: dict[str, dict[str, str]], default_grup: str) -> tuple[list[str], list[str]]:
    grup = default_grup
    missing: list[str] = []
    out: list[str] = []
    for raw in lines:
        line = raw.rstrip("\r\n")
        stripped = line.strip()
        if not stripped or stripped.startswith(";") or stripped.startswith("#"):
            out.append(line)
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            grup = stripped[1:-1].strip() or default_grup
            out.append(line)
            continue
        if "=" not in line:
            # 允许第一行单独写 GRUP 名（旧 en2cn.txt 格式）
            if stripped in (
                "WEAP",
                "ARMO",
                "ALCH",
                "MISC",
                "JUNK",
                "MODS",
                "AMMO",
                "NOTE",
                "BOOK",
                "OMOD",
                "CMPO",
            ):
                grup = stripped
            out.append(line)
            continue
        key, value = line.split("=", 1)
        new_key = translate_key(key.strip(), grup, tables, missing)
        out.append(new_key + "=" + value.strip())
    return out, missing


def parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        description="把 AutoTags 规则中的物品名按数据库译成另一种语言（不是 IndexedTags 生成器）"
    )
    parser.add_argument("input", type=Path, help="AutoTags_xx.ini 或旧版 en2cn.txt 规则文件")
    parser.add_argument("-o", "--output", type=Path, help="输出文件（默认在输入文件名后加 .translated）")
    parser.add_argument("--from", dest="src_lang", default="en", help="源语言列，默认 en")
    parser.add_argument("--to", dest="dst_lang", default="cn", help="目标语言列，默认 cn")
    parser.add_argument("--grup", default="", help="默认 GRUP（读完整 INI 时会被 [SECTION] 覆盖）")
    parser.add_argument("--db", type=Path, help="Fallout4Strings.sqlite 路径")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    src_path = args.input
    if not src_path.is_file():
        sys.exit(f"未找到输入文件: {src_path}")
    dst_path = args.output
    if dst_path is None:
        dst_path = src_path.with_name(src_path.stem + ".translated" + src_path.suffix)

    db_path = find_db(args.db)
    src_col = f"STRING_{args.src_lang.upper()}"
    dst_col = f"STRING_{args.dst_lang.upper()}"
    df = pd.read_sql("SELECT * FROM Fallout4Strings", con=sqlite3.connect(str(db_path)))
    for col in (src_col, dst_col, "GRUP"):
        if col not in df.columns:
            sys.exit(f"数据库缺少列 {col}")
    if "CHAMP" in df.columns:
        df = df[df["CHAMP"] == "FULL"]

    tables = build_lookup(df, src_col, dst_col)
    lines = src_path.read_text(encoding="utf-8-sig").splitlines()
    translated, missing = translate_lines(lines, tables, args.grup.upper())
    dst_path.write_text("\n".join(translated) + "\n", encoding="utf-8", newline="\n")
    print(f"已写入 {dst_path}")
    unique_missing = sorted(set(missing))
    if unique_missing:
        print(f"未精确匹配 {len(unique_missing)} 个片段（已原样保留，多为正则）:")
        for name in unique_missing[:50]:
            print(f"  {name}")
        if len(unique_missing) > 50:
            print(f"  … 另外 {len(unique_missing) - 50} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
