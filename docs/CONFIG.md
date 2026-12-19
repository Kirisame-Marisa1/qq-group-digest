# 配置说明

配置文件为仓库根目录下的 `config.json`（与 `scripts/`、`schema/` 同级），可手动从 `config.example.json` 复制，或运行 `python scripts/ntqq_init.py` 自动探测本机 QQ 账号与 `QQ.exe` 路径并生成。`config.json` 已被 `.gitignore` 忽略，不要提交；示例中的值都是占位符。

模板里的 `_note` 只是说明字段，代码不读取。

## 配置键总表

| 键 | 类型 | 默认值 | 作用 |
|---|---|---|---|
| `root` | string | `""`（空值：Windows 为 `D:/QQChatCache`，Linux/macOS 为 `~/.qqchatcache`） | 数据根目录，所有产物（`data/`、`keys/`、`media/`、`knowledge/`、`output/`、`run/`、`logs/`）都放在它下面。在 `ntqq_core` 模块 import 时求值，修改后需重开进程才生效。 |
| `account` | string | `""` | QQ 号。用于拼 `<qq_data_dir>/<account>/nt_qq/...` 路径、定位 `nt_data/Pic` 图片缓存；`ntqq_key.py` 的 `db_dir()` 优先使用显式传入的 `--qq`，未传或为占位符时才回退这里的 `account`。 |
| `qq_data_dir` | string | `""`（空值：`%USERPROFILE%\Documents\Tencent Files`） | QQ 数据目录。QQ 安装/数据目录不在默认盘时必填；`ntqq_core.qq_data_dir()` 每次调用时读取，默认值会展开 `%USERPROFILE%`，自定义路径支持 `~` 展开。兼容 GUI 的旧键 `account_root`（`qq_data_dir` 优先）。 |
| `qq_exe` | string | `"C:/Program Files/Tencent/QQNT/QQ.exe"` | 本机 QQ 主程序路径。`ntqq_init.py` 探测不到时会回退到该默认值，并把探测结果写回 `config.json`；当前业务脚本不直接启动 QQ。 |
| `index_days` | int | `30` | `ntqq_build.py` 未显式传 `--days` / `--window` 时的滚动索引天数。 |
| `decrypt` | string 数组 | `["nt_msg.db", "group_info.db", "profile_info.db"]` | `ntqq_build.py` 需要解密的库文件名列表（位于 `<qq_data_dir>/<account>/nt_qq/nt_db/`）。 |
| `class_groups` | int 数组 | `[]` | 班群号列表。班群模式/报告中会格外详细地输出。 |
| `class_group_names` | object | `{}` | 班群号到名称的映射；`ntqq_init.py` 初始化时会补齐为空对象，当前报告逻辑未直接读取（兼容保留）。 |
| `group_aliases` | object | `{}` | 群名缩写到全称的映射（如 `"某校简称": "某某大学"`），供 `ntqq_report.py --ask` 解析群名；`load_aliases()` 直接从 `config.json` 读取。 |
| `glossary_autoupdate` | bool | `true` | 关键词库自动更新开关（兼容保留；当前代码仅保留默认值，未读取该开关）。 |
| `include_c2c` | bool | `false` | 是否同时索引私聊消息。为 `true` 时 `ntqq_build.py` 会把 `c2c_msg_table` 抽取到独立的 `c2c_messages` / `c2c_groups` 表，与群聊物理隔离；也可用 `--include-c2c` 临时开启。 |
| `clean_plain_after_build` | bool | `false` | 构建索引后是否自动清理 `data/plain/` 下的明文数据库副本（按 `decrypt` 列表）；也可用 `--clean-plain` 临时开启。 |
| `keep_plain` | bool | `true`（`DEFAULT_CONFIG`；`config.example.json` 中为 `false`） | 是否保留明文缓存 `data/plain/nt_msg.db`。为 `false` 且未传 `--keep-plain` 时，`ntqq_build.py` 在构建后调用 `cleanup_plain` 删除 `nt_msg.db` 及其 `-wal`/`-shm`/`-journal`；与 `clean_plain_after_build` 的「清理全部明文库副本」不同。 |
| `media_cache_dir` | string | `""` | 图片缓存目录；留空表示使用 `<root>/media`。`ntqq_media.py` 与 `ntqq_ocr.py` 都会读取。 |

## 最小示例

```json
{
  "root": "D:/QQChatCache",
  "account": "YOUR_QQ",
  "qq_data_dir": "C:/Users/YOUR_NAME/Documents/Tencent Files",
  "qq_exe": "C:/Program Files/Tencent/QQNT/QQ.exe",
  "index_days": 30,
  "decrypt": ["nt_msg.db", "group_info.db", "profile_info.db"],
  "class_groups": [],
  "class_group_names": {},
  "group_aliases": {},
  "glossary_autoupdate": true,
  "include_c2c": false,
  "clean_plain_after_build": false,
  "keep_plain": false,
  "media_cache_dir": ""
}
```

## 注意

- `root` 在模块 import 时求值；`qq_data_dir` 在每次调用时读取。改完 `root` 后请重新启动脚本进程。
- 也可以运行 `python scripts/ntqq_init.py`，自动扫描本机 QQ 账号与 `QQ.exe` 路径并生成/更新 `config.json`。
- `config.json` 不要提交到仓库（`.gitignore` 已忽略），也不要外传；Windows 下落盘的密钥缓存 `key_map.json` / `rkey.json` 默认经 DPAPI 加密。
- 改完可先用 `python -c "import json; json.load(open('config.json', encoding='utf-8'))"` 验证 JSON 合法。

## 配置文件位置

| 运行方式 | 默认位置 |
|---|---|
| 源码/开发环境 | 仓库根目录 `config.json` |
| Windows 发行版（冻结 GUI 或随包脚本） | `%APPDATA%\qq-group-digest\config.json` |
| 自定义/便携模式 | 环境变量 `NTQQ_CONFIG` 指定的路径 |

Windows 发行包只包含 `config.example.json`，不包含用户 `config.json`。旧版把配置放在 `gui_app.exe` 同目录；新版首次启动时会把它复制到 `%APPDATA%\qq-group-digest\config.json`，迁移不会覆盖已经存在的新配置。这样替换程序目录不会丢失账号、QQ 数据目录、输出目录等设置。
