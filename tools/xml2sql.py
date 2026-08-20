#!/usr/bin/env python3
"""Build Fallout4Strings.sqlite from xTranslator SST XML dumps + junklist.txt."""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent

# en/cn 来自 *_en_cn.xml 的 Source/Dest；其余语言再按 Params/Dest 填列
LANG_LIST = ["en", "cn", "cnt", "de", "es", "esmx", "fr", "it", "ja", "pl", "ptbr", "ru"]
KEEP_CHAMP = {"FULL", "ONAM"}
CMPO_RE = re.compile(r"\{\{\{([^}]+)\}\}\}")
SEP = "\x1f"
PARA_END = "\x1d"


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


def parse_sst_xml(path: Path) -> tuple[str, str, str, list[dict]]:
    tree = ET.parse(path)
    root = tree.getroot()
    params = root.find("Params")
    if params is None:
        raise ValueError(f"{path.name} 缺少 <Params>")
    addon = (params.findtext("Addon") or "").strip()
    source = (params.findtext("Source") or "").strip().lower()
    dest = (params.findtext("Dest") or "").strip().lower()
    content = root.find("Content")
    rows: list[dict] = []
    if content is None:
        return addon, source, dest, rows
    for el in content.findall("String"):
        if el.get("List", "0") not in ("0", "", None):
            continue
        rec = el.findtext("REC") or ""
        if ":" not in rec:
            continue
        grup, champ = rec.split(":", 1)
        if champ not in KEEP_CHAMP:
            continue
        rows.append(
            {
                "ADDON": addon,
                "SID": el.get("sID") or "",
                "EDID": el.findtext("EDID"),
                "GRUP": grup,
                "CHAMP": champ,
                "Source": el.findtext("Source"),
                "Dest": el.findtext("Dest"),
            }
        )
    return addon, source, dest, rows


def parse_junklist(path: Path) -> list[tuple[list[str], list[str]]]:
    entries: list[tuple[list[str], list[str]]] = []
    with path.open(encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.rstrip("\r\n")
            if not line.strip():
                continue
            match = CMPO_RE.search(line)
            if not match:
                print("警告: %s:%d 没有 {{{...}}} 材料列表，已跳过" % (path.name, lineno))
                continue
            components = [c.strip() for c in match.group(1).split(",") if c.strip()]
            if SEP not in line:
                print(f"警告: {path.name}:{lineno} 没有 0x1F 分隔符，已跳过")
                continue
            rest = line.split(SEP, 1)[1]
            if rest.endswith(PARA_END):
                rest = rest[:-1]
            names = [n.strip() for n in rest.split(SEP) if n.strip()]
            if names:
                entries.append((components, names))
    return entries


def build_empty_frame() -> pd.DataFrame:
    columns = (
        ["ADDON", "SID", "EDID", "GRUP", "CHAMP"]
        + [f"STRING_{lang.upper()}" for lang in LANG_LIST]
        + [f"SUBTITLE_{lang.upper()}" for lang in LANG_LIST]
    )
    return pd.DataFrame(columns=columns)


def load_base_rows(xml_dir: Path) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    xml_files = sorted(p for p in xml_dir.iterdir() if p.suffix.lower() == ".xml")
    base_files = [p for p in xml_files if p.name.lower().endswith("_en_cn.xml")]
    if not base_files:
        # 兼容 Params 为 en->cn 但文件名不带 _en_cn 的情况
        for path in xml_files:
            try:
                _addon, source, dest, rows = parse_sst_xml(path)
            except Exception as exc:
                print(f"警告: 无法解析 {path.name}: {exc}")
                continue
            if source == "en" and dest == "cn" and rows:
                df_xml = pd.DataFrame(rows)
                df_xml = df_xml.rename(columns={"Source": "STRING_EN", "Dest": "STRING_CN"})
                frames.append(df_xml)
                print(f"{path.name} {len(df_xml)} (en->cn)")
        if not frames:
            sys.exit(f"{xml_dir} 中没有 en->cn 的 SST XML（需要 *_en_cn.xml）")
        return pd.concat(frames, ignore_index=True)

    for path in base_files:
        addon, source, dest, rows = parse_sst_xml(path)
        if source != "en" or dest != "cn":
            print(f"警告: {path.name} 文件名是 en_cn，但 Params 为 {source}->{dest}，仍按中英列读取")
        df_xml = pd.DataFrame(rows)
        if df_xml.empty:
            print(f"{path.name} 0")
            continue
        df_xml = df_xml.rename(columns={"Source": "STRING_EN", "Dest": "STRING_CN"})
        df_xml["ADDON"] = addon
        print(f"{path.name} {len(df_xml)}")
        frames.append(df_xml)
    if not frames:
        sys.exit("没有从 *_en_cn.xml 读到 FULL/ONAM 字符串")
    return pd.concat(frames, ignore_index=True)


def fill_other_languages(df: pd.DataFrame, xml_dir: Path) -> pd.DataFrame:
    xml_files = sorted(p for p in xml_dir.iterdir() if p.suffix.lower() == ".xml")
    for path in xml_files:
        if path.name.lower().endswith("_en_cn.xml"):
            continue
        try:
            addon, source, dest, rows = parse_sst_xml(path)
        except Exception as exc:
            print(f"警告: 无法解析 {path.name}: {exc}")
            continue
        if dest == "en" or dest == "cn" or dest not in LANG_LIST:
            print(f"跳过 {path.name} (Dest={dest or '?'})")
            continue
        if not rows:
            print(f"{path.name} 0")
            continue
        col = f"STRING_{dest.upper()}"
        extra = pd.DataFrame(rows)[["ADDON", "SID", "Dest"]].copy()
        extra["ADDON"] = extra["ADDON"].fillna(addon).replace("", addon).astype(str)
        extra["SID"] = extra["SID"].astype(str)
        extra = extra.rename(columns={"Dest": "_new"}).drop_duplicates(["ADDON", "SID"])
        before_null = df[col].isna().sum() if col in df.columns else len(df)
        df = df.merge(extra, on=["ADDON", "SID"], how="left")
        if "_new" in df.columns:
            df[col] = df["_new"].combine_first(df[col])
            df = df.drop(columns=["_new"])
        filled = before_null - df[col].isna().sum()
        print(f"{path.name} {len(extra)} (Dest={dest}, 对齐写入 {filled})")
    return df


def fill_junk_subtitles(df: pd.DataFrame, junklist: Path) -> pd.DataFrame:
    if not junklist.is_file():
        print(f"未找到 {junklist}，跳过垃圾物品副标题")
        return df
    entries = parse_junklist(junklist)
    print(f"junklist: {len(entries)} 组")

    cmpo = df[df["GRUP"] == "CMPO"]
    cmpo_maps: dict[str, dict[str, str]] = {}
    for lang in LANG_LIST:
        col = f"STRING_{lang.upper()}"
        mapping: dict[str, str] = {}
        if col in cmpo.columns:
            for _, row in cmpo.iterrows():
                key = stringify(row["STRING_EN"])
                val = stringify(row[col])
                if key and val and key not in mapping:
                    mapping[key] = val
        cmpo_maps[lang] = mapping

    missing_cmpo: set[str] = set()
    junk_count = 0
    for components, names in entries:
        name_mask = (df["GRUP"] == "MISC") & df["STRING_EN"].isin(names)
        df.loc[name_mask, "GRUP"] = "JUNK"
        junk_count += int(name_mask.sum())
        for lang in LANG_LIST:
            parts = []
            for comp in components:
                translated = cmpo_maps[lang].get(comp)
                if not translated:
                    missing_cmpo.add(comp)
                    translated = comp
                parts.append(translated)
            subtitle = ", ".join(parts)
            col = f"SUBTITLE_{lang.upper()}"
            df.loc[(df["GRUP"] == "JUNK") & df["STRING_EN"].isin(names), col] = subtitle
    if missing_cmpo:
        print("警告: junklist 中有数据库找不到的材料名: " + ", ".join(sorted(missing_cmpo)))
    print(f"已将 {junk_count} 条 MISC 标为 JUNK 并写入副标题")
    return df


def parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="从 xTranslator SST XML 生成 Fallout4Strings.sqlite")
    parser.add_argument(
        "--xml-dir",
        type=Path,
        default=TOOLS_DIR / "xStrings",
        help="SST XML 目录（默认 tools/xStrings）",
    )
    parser.add_argument(
        "--junklist",
        type=Path,
        default=ROOT / "junklist.txt",
        help="垃圾物品材料表（默认仓库根目录 junklist.txt）",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=ROOT / "Fallout4Strings.sqlite",
        help="输出的 SQLite 路径",
    )
    parser.add_argument("--skip-subtitles", action="store_true", help="不处理 junklist 副标题")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    xml_dir = args.xml_dir if args.xml_dir.is_absolute() else (ROOT / args.xml_dir).resolve()
    junklist = args.junklist if args.junklist.is_absolute() else (ROOT / args.junklist).resolve()
    db_path = args.db if args.db.is_absolute() else (ROOT / args.db).resolve()

    if not xml_dir.is_dir():
        sys.exit(
            f"未找到 XML 目录: {xml_dir}\n"
            "请用 xTranslator 将游戏字符串导出为 SST XML，放到 tools/xStrings/"
        )

    print("正在生成数据库…")
    df = load_base_rows(xml_dir)
    base = build_empty_frame()
    df = pd.concat([base, df], ignore_index=True)
    df["ADDON"] = df["ADDON"].astype(str)
    df["SID"] = df["SID"].astype(str)
    print(f"基础行数: {len(df)}，开始填充其它语言")
    df = fill_other_languages(df, xml_dir)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    df.to_sql("Fallout4Strings", conn, if_exists="replace", index=False)
    conn.close()
    print(f"已写入 {db_path}")

    if not args.skip_subtitles:
        print("处理废料资源副标题…")
        conn = sqlite3.connect(db_path)
        df = pd.read_sql("SELECT * FROM Fallout4Strings", conn)
        df = fill_junk_subtitles(df, junklist)
        df.to_sql("Fallout4Strings", conn, if_exists="replace", index=False)
        conn.close()

    print("数据库已生成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
