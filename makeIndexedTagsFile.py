#!/usr/bin/env python3
"""Generate IndexedTags_xx.txt from AutoTags_xx.ini + Fallout4Strings database."""

from __future__ import annotations

import argparse
import re
import sqlite3
import struct
import sys
from configparser import RawConfigParser
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent

# 有顺序。原 XML 没有 JUNK：MISC 中含垃圾、钥匙、MODS。
# LVLI 超级物品按 WEAP / ARMO / MISC 处理；CMPO、OMOD、以及 EDID 为 c_xx_scrap 的 MISC 由本脚本处理。
KINDS = [
    "WEAP",
    "ALCH",
    "AMMO",
    "ARMO",
    "BOOK",
    "MISC",
    "JUNK",
    "NOTE",
    "CMPO",
    "OMOD",
]
EXTRA_GRUPS = {
    "WEAP": ("KYWD", "LVLI"),
    "ALCH": ("KYWD",),
    "MISC": ("KYWD", "LVLI", "KEYM"),
    "AMMO": ("KYWD",),
    "ARMO": ("KYWD", "LVLI"),
}
# AutoTags 的 * 通配不要套到这些 GRUP（WEAP/ARMO 避免全部变成默认标签；KYWD/LVLI 是附加进来的记录）
WILDCARD_SKIP_GRUPS = {"KYWD", "LVLI", "WEAP", "ARMO"}

SP = struct.pack("B", 0x1F)
PE = struct.pack("B", 0x1D)
LF = struct.pack("B", 0x0A)

EDID_RULES: dict[str, list] = {}
AT_RULES: dict[str, list] = {}
RULE_LANG = "cn"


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
    sys.exit(
        "未找到 Fallout4Strings.sqlite / Fallout4Strings.sql。"
        "请先用 xTranslator 导出 XML，再运行 python tools/xml2sql.py"
    )


def load_ini(path: Path) -> RawConfigParser:
    parser = RawConfigParser(interpolation=None)
    parser.optionxform = str
    read = parser.read(path, encoding="utf-8-sig")
    if not read:
        sys.exit(f"无法读取 INI: {path}")
    return parser


def compile_section(parser: RawConfigParser, section: str, label: str) -> list:
    compiled = []
    if not parser.has_section(section):
        print(f"警告: {label} 缺少 [{section}]")
        return compiled
    for key, value in parser.items(section):
        if key == "*":
            compiled.append(("*", value))
            continue
        try:
            compiled.append((re.compile(key), value))
        except re.error as exc:
            print(f"警告: {label} [{section}] 正则无效，已跳过: {key} ({exc})")
    return compiled


def autotag(kind: str, row: pd.Series):
    grup = stringify(row["GRUP"])
    edid = stringify(row["EDID"])
    name = stringify(row[f"STRING_{RULE_LANG.upper()}"])
    name_en = stringify(row["STRING_EN"])

    if kind == "MISC" and "_mod_" in edid:
        kind = "MODS"

    # 跳过 OMOD 集合模组、译名仍是内部 ID 的条目
    if kind == "OMOD" and (edid.startswith("modcol_") or "_" in name):
        return pd.NA
    # 附加进来的 KYWD 里，只保留英文全大写的（避免工作台分类关键词污染物品表）
    if grup == "KYWD" and not name_en.isupper():
        return pd.NA

    for pat, tag in EDID_RULES.get(kind, []):
        if pat != "*" and pat.search(edid):
            return tag
    for pat, tag in AT_RULES.get(kind, []):
        if pat == "*":
            if grup not in WILDCARD_SKIP_GRUPS:
                return tag
            continue
        if name and pat.search(name):
            return tag
    return pd.NA


def load_settings(argv: list[str] | None = None):
    config_path = ROOT / "config.ini"
    cfg = RawConfigParser(interpolation=None)
    if config_path.is_file():
        cfg.read(config_path, encoding="utf-8")

    def cfg_get(section: str, key: str, fallback: str = "") -> str:
        if cfg.has_option(section, key):
            return cfg.get(section, key).strip()
        return fallback

    parser = argparse.ArgumentParser(
        description="根据 AutoTags_xx.ini 和字符串数据库生成 IndexedTags_xx.txt"
    )
    parser.add_argument(
        "--autotags-dir",
        help="含 AutoTags_xx.ini 的目录，生成的 IndexedTags_xx.txt 也写到这里",
    )
    parser.add_argument(
        "--lang",
        default=None,
        help="用于匹配规则的语言（对应 AutoTags_xx.ini 的 xx，默认 cn）",
    )
    parser.add_argument("--db", type=Path, help="Fallout4Strings.sqlite 路径")
    parser.add_argument(
        "--edid-ini",
        type=Path,
        default=ROOT / "EDID_REGEX.ini",
        help="EDID 正则规则文件",
    )
    args = parser.parse_args(argv)

    autotags = args.autotags_dir or cfg_get("makeIndexedTagsFile", "autotags_dir")
    rule_lang = (args.lang or cfg_get("makeIndexedTagsFile", "rule_lang") or "cn").lower()

    if autotags:
        autotags_dir = Path(autotags)
        if not autotags_dir.is_absolute():
            autotags_dir = (ROOT / autotags_dir).resolve()
    else:
        autotags_dir = (ROOT / "AutoTags").resolve()

    return args, autotags_dir, rule_lang


def main(argv: list[str] | None = None) -> int:
    global RULE_LANG, EDID_RULES, AT_RULES

    args, autotags_dir, RULE_LANG = load_settings(argv)
    auto_ini = autotags_dir / f"AutoTags_{RULE_LANG}.ini"
    if not autotags_dir.is_dir():
        sys.exit(
            f"未找到 AutoTags 目录: {autotags_dir}\n"
            "请复制 config.example.ini 为 config.ini，设置 autotags_dir 为\n"
            "FIS with optimized AutoTags 的 Data/Interface/ItemSorter/FIS/AutoTags"
        )
    if not auto_ini.is_file():
        sys.exit(f"未找到 {auto_ini.name}，请确认 --lang / rule_lang 与文件名一致")
    if not args.edid_ini.is_file():
        sys.exit(f"未找到 EDID 规则文件: {args.edid_ini}")

    db_path = find_db(args.db)
    print(f"数据库: {db_path}")
    print(f"AutoTags: {auto_ini}")
    print(f"规则语言: {RULE_LANG}")

    table = "Fallout4Strings"
    df = pd.read_sql(f"SELECT * FROM {table}", con=sqlite3.connect(str(db_path)))
    string_cols = [c for c in df.columns if c.startswith("STRING_")]
    if not string_cols:
        sys.exit("数据库没有 STRING_* 列，请重新运行 tools/xml2sql.py")
    langlist = [c.split("_", 1)[1].lower() for c in string_cols]
    rule_col = f"STRING_{RULE_LANG.upper()}"
    if rule_col not in df.columns:
        sys.exit(f"数据库没有 {rule_col} 列，无法用语言 {RULE_LANG} 匹配")

    edini = load_ini(args.edid_ini)
    atini = load_ini(auto_ini)
    sections = set(KINDS) | {"MODS"}
    EDID_RULES = {kind: compile_section(edini, kind, args.edid_ini.name) for kind in sections}
    AT_RULES = {kind: compile_section(atini, kind, auto_ini.name) for kind in sections}

    autotags_dir.mkdir(parents=True, exist_ok=True)
    outputs = {lang: autotags_dir / f"IndexedTags_{lang}.txt" for lang in langlist}
    for path in outputs.values():
        path.write_bytes(b"")

    for kind in KINDS:
        mask = (df["GRUP"] == kind) & (df["CHAMP"] == "FULL")
        df_thiskind = df.loc[mask].copy()
        extra = EXTRA_GRUPS.get(kind)
        if extra:
            extra_mask = df["GRUP"].isin(extra) & (df["CHAMP"] == "FULL")
            df_thiskind = pd.concat([df_thiskind, df.loc[extra_mask]], ignore_index=True)

        subset = ["ADDON", "EDID"] if "ADDON" in df_thiskind.columns else ["EDID"]
        df_thiskind = df_thiskind.drop_duplicates(subset=subset)

        needed = ["GRUP", "EDID", "STRING_EN", rule_col]
        df_thiskind["TAG"] = df_thiskind[needed].apply(lambda row: autotag(kind, row), axis=1)
        df_thiskind = df_thiskind.dropna(subset=["TAG"])
        df_thiskind = df_thiskind.drop_duplicates(["TAG", rule_col])
        subtitle_col = f"SUBTITLE_{RULE_LANG.upper()}"
        sort_cols = ["TAG"]
        if subtitle_col in df_thiskind.columns:
            sort_cols.append(subtitle_col)
        sort_cols.append(rule_col)
        df_thiskind = df_thiskind.sort_values(by=sort_cols, ascending=True, na_position="last")
        df_thiskind = df_thiskind.reset_index(drop=True)

        tagged = int(df_thiskind["TAG"].map(stringify).ne("").sum())
        print(f"{kind}: {tagged} 条")

        for lang in langlist:
            sub_col = f"SUBTITLE_{lang.upper()}"
            name_col = f"STRING_{lang.upper()}"
            with outputs[lang].open("ab") as fh:
                ctag, csubtt = None, None
                fh.write(kind.encode("utf-8"))
                for _, row in df_thiskind.iterrows():
                    tag = stringify(row["TAG"])
                    if not tag:
                        continue
                    subtt = stringify(row[sub_col]) if sub_col in df_thiskind.columns else ""
                    if subtt:
                        if ctag != tag or csubtt != subtt:
                            ctag, csubtt = tag, subtt
                            fh.write(LF + tag.encode("utf-8"))
                            fh.write(("{{{" + subtt + "}}}").encode("utf-8"))
                    else:
                        if ctag != tag:
                            ctag = tag
                            csubtt = None
                            fh.write(LF + tag.encode("utf-8"))
                    item = stringify(row[name_col]) if name_col in df_thiskind.columns else ""
                    if item:
                        fh.write(SP + item.encode("utf-8"))
                fh.write(PE + LF)

    print("Done.")
    for lang, path in outputs.items():
        print(f"  IndexedTags_{lang}.txt -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
