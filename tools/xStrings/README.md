# xStrings

Put xTranslator SST XML exports here. They are **not** part of git.

Expected files look like `{Addon}_en_{lang}.xml`, for example:

- `Fallout4_en_cn.xml`  (Source=en, Dest=cn — this is the base table)
- `Fallout4_en_de.xml`
- `DLCNukaWorld_en_cn.xml`
- `ccBGSFO4096-AS_Enclave_en_ja.xml`

The importer reads `<Params><Addon>`, `<Source>` and `<Dest>` inside each XML, so extra underscores in the addon name are fine.

See the repository README for export steps.
