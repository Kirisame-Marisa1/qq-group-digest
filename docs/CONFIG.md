# 配置说明

配置文件为仓库根目录下的 `config.json`（与 `scripts/`、`schema/` 同级），从 `config.example.json` 复制后按需修改。`config.json` 已被 `.gitignore` 忽略，不要提交；示例中的值都是占位符。

模板里的 `_note` 只是说明字段，代码不读取。

## 配置键总表

| 键 | 类型 | 默认值 | 作用 |
|---|---|---|---|
| `root` | string | `""`（空值：Windows 为 `D:/QQChatCache`，Linux/macOS 为 `~/.qqchatcache`） | 数据根目录，所有产物（`data/`、`keys/`、`media/`、`knowledge/`、`output/`、`run/`、`logs/`）都放在它下面。在 `ntqq_core` 模块 import 时求值，修改后需重开进程才生效。 |
| `account` | string | `""` | QQ 号。用于拼 `<qq_data_dir>/<account>/nt_qq/...` 路径、定位 `nt_data/Pic` 图片缓存；`ntqq_key.py` 的 `db_dir()` 也优先用这里的 `account`，为空时才回退命令行 `--qq`。 |
| `qq_data_dir` | string | `""`（空值：`%USERPROFILE%\Documents\Tencent Files`） | QQ 数据目录。QQ 安装/数据目录不在默认盘时必填；`ntqq_core.qq_data_dir()` 每次调用时读取，默认值会展开 `%USERPROFILE%`，自定义路径支持 `~` 展开。 |
| `index_days` | int | `30` | `ntqq_build.py` 未显式传 `--days` 时的滚动索引天数。 |
| `decrypt` | string 数组 | `["nt_msg.db", "group_info.db", "profile_info.db"]` | `ntqq_build.py` 需要解密的库文件名列表（位于 `<qq_data_dir>/<account>/nt_qq/nt_db/`）。 |
| `class_groups` | int 数组 | `[]` | 班群号列表。班群模式/报告中会格外详细地输出。 |
| `group_aliases` | object | `{}` | 群名缩写到全称的映射（如 `"某校简称": "某某大学"`），供 `ntqq_report.py --ask` 解析群名；`load_aliases()` 直接从 `config.json` 读取。 |
| `media_cache_dir` | string | `""` | 图片缓存目录；留空表示使用 `<root>/media`。 |

## 最小示例

```json
{
  "root": "D:/QQChatCache",
  "account": "YOUR_QQ",
  "qq_data_dir": "",
  "index_days": 30,
  "decrypt": ["nt_msg.db", "group_info.db", "profile_info.db"],
  "class_groups": [],
  "group_aliases": {},
  "media_cache_dir": ""
}
```

## 注意

- `root` 在模块 import 时求值；`qq_data_dir` 在每次调用时读取。改完 `root` 后请重新启动脚本进程。
- `config.json` 不要提交到仓库（`.gitignore` 已忽略），也不要外传。
- 改完可先用 `python -c "import json; json.load(open('config.json', encoding='utf-8'))"` 验证 JSON 合法。
- 旧模板里的 `qq_exe`、`class_group_names`、`glossary_autoupdate` 当前代码均不读取，不要再加回；除非未来实现了对应功能。
