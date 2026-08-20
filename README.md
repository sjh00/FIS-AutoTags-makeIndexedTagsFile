# FIS-AutoTags-makeIndexedTagsFile

为 [FallUI Item Sorter with optimized AutoTags-wolfjay](https://www.nexusmods.com/fallout4/mods/84165) 从 `AutoTags_xx.ini` 生成 `IndexedTags_xx.txt`。

IndexedTags 给 HUD 用，并给垃圾物品加上分解材料副标题。适合改过 AutoTags 后需要重生成索引的 MODer。

Generates `IndexedTags_xx.txt` from `AutoTags_xx.ini` for "FallUI Item Sorter with optimized AutoTags-wolfjay" mod. IndexedTags is consumed by the HUD and adds scrap-component subtitles on junk items.

---

## 依赖

- Python 3.9+
- `pip install -r requirements.txt`（目前只需 pandas）
- 正版 Fallout 4 + [xTranslator](https://github.com/MGuffin/xTranslator)（只有第一次建库需要）
- 已安装的 [FIS with optimized AutoTags-wolfjay](https://www.nexusmods.com/fallout4/mods/84165)

---

## 使用流程

### 1. 配置路径

```text
copy config.example.ini config.ini
```

编辑 `config.ini`，把 `autotags_dir` 指到 MOD 里这一层：

```text
.../FIS with optimized AutoTags-wolfjay/Data/Interface/ItemSorter/FIS/AutoTags
```

`rule_lang` 填你改的那份 AutoTags 的语言代码，中文一般是 `cn`。

也可以不写 config，运行时传：

```text
python makeIndexedTagsFile.py --autotags-dir "D:/Mods/.../AutoTags" --lang cn
```

### 2. 准备字符串数据库（只需一次，或游戏/语言包更新后重做）

1. 用 xTranslator 打开 Fallout 4。
2. Source 选 `en`，Dest 选 `cn`，导出 SST XML 到 `tools/xStrings/`。主文件应类似 `Fallout4_en_cn.xml`。DLC 和 Creation Club 同样导出。
3. 再把 Dest 换成 `cnt` / `de` / `es` / `esmx` / `fr` / `it` / `ja` / `pl` / `ptbr` / `ru`，导出到同一目录。
4. 生成数据库：

```text
python tools/xml2sql.py
```

会在仓库根目录写出 `Fallout4Strings.sqlite`。脚本按 XML 里的 `<Dest>` 识别语言，插件名里带下划线（如 `AS_Enclave`）也可以。

已有旧的 `Fallout4Strings.sql`（其实是 SQLite）时，主脚本仍会读取它。

### 3. 改 AutoTags，再生成 IndexedTags

编辑 `AutoTags_cn.ini`（或你的 `rule_lang` 对应文件）。正则从上到下第一次命中生效，**更具体的规则写在更宽泛的规则前面**。

```text
python makeIndexedTagsFile.py
```

会向 `autotags_dir` 写入 `IndexedTags_en.txt`、`IndexedTags_cn.txt` 等所有数据库里有的语言。

---

## 各脚本干什么

### `makeIndexedTagsFile.py`（主流程）

读取字符串库 + `EDID_REGEX.ini` + `AutoTags_{lang}.ini`，写出 IndexedTags。

### `tools/xml2sql.py`

把 xTranslator XML 收成 SQLite，并用 `junklist.txt` 把垃圾物品从 MISC 改标为 JUNK、填上各国语言的材料副标题。

```text
python tools/xml2sql.py --xml-dir tools/xStrings --junklist junklist.txt
```

### `tools/en2cn.py`（可选，不是生成 IndexedTags 的）

当初用来把 `AutoTags_en.ini` 里用 `|` 罗列的**英文物品名**对照成中文，方便写 `AutoTags_cn.ini`。例如：

```text
Blueprints|Encrypted Holotape=[NoteMisc]
```

对照后：

```text
蓝图|加密全息卡带=[NoteMisc]
```

含正则的片段（`Butcher.+Hook`、`Slocum.+`）对不上就原样保留，并打印警告。

```text
python tools/en2cn.py AutoTags_en.ini -o AutoTags_cn.ini --from en --to cn
```

旧的 `tools/en2cn.txt` 只是一次对照草稿，不要提交。

---

## `EDID_REGEX.ini`

在显示名匹配之前，按物品 EDID 打标签。用于废料（`_Acid_scrap$`）、武器配件 OMOD 等显示名不稳定的记录。同样是从上到下第一次命中。

---

## 版权

- 脚本：MIT，见 [LICENSE](LICENSE)
- Fallout 4 文本与商标：Bethesda Softworks / ZeniMax Media
- FIS / FallUI Item Sorter、本 MOD 的 AutoTags：归原作者；本仓库只发布生成器，不包含 MOD 本体
