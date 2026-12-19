# Changelog

All notable changes to this project will be documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/).

## [1.7.0-beta.3] - 2026-12-19

### Added
- **文档一致性门禁 (`tools/check_docs.py`, `tests/test_docs_consistency.py`)**: 校验 `config.example.json` 与 `DEFAULT_CONFIG` 键集合、`docs/CONFIG.md` 最小示例与配置表覆盖、核心依赖在 README/SKILL 中的同步、相对 Markdown 链接、SKILL 引用的仓库路径/章节编号（含子章节）/交叉引用与重复段落、文档中的 `--source` 取值与 `ntqq_build.py` 一致，以及 `docs/ARCHITECTURE.md` 的三级媒体链路与 OCR 关键词；CI 的 Static Audits 步骤同步执行。
- **维护指南 (`docs/MAINTENANCE.md`)**: 说明各文档职责、行为变更同步清单、验证命令与提交约定。
- **群变更行为夹具 (`tests/test_groups.py`)**: 8 个场景、19 条断言，全部在临时目录运行，不触碰真实登记表。

### Changed
- **文档与配置对齐**: `SKILL.md` 依赖说明更新为核心依赖 `cryptography` / `pydantic` / `Pillow`（GUI 可选 `.[gui]`），修正章节编号与重复段落；`README.md` 补充配置与维护文档链接、修正图片命令说明及 SKILL 链接；`docs/ARCHITECTURE.md` 并入三级媒体获取、转发消息叶子结构与本地 OCR 说明；新增 `docs/CONFIG.md` 记录 14 个配置键（含 `keep_plain`、`media_cache_dir`）。
- **配置模板与默认值**: `config.example.json` 与 `DEFAULT_CONFIG` 对齐为 14 个键，补充 `keep_plain` 与 `media_cache_dir`，移除已废弃的 `crawler` 配置。
- **发行版设置与程序更新分离 (`scripts/ntqq_config_path.py`, `gui/themes.py`, `scripts/ntqq_core.py`, `tools/assemble_release.py`)**: Windows 冻结版把用户配置保存到 `%APPDATA%\qq-group-digest\config.json`；旧版安装目录内的 `config.json` 首次启动自动迁移且不覆盖已有新配置；发行包只携带 `config.example.json`，因此替换程序文件不会重置账号、数据目录或输出设置。`NTQQ_CONFIG` 仍可用于便携或自定义配置路径。

### Fixed
- **报告脱敏全链路 (`scripts/ntqq_report.py`, `scripts/ntqq_html.py`)**: `--anonymize` 覆盖重点速览、群变更提示、`--ask` / `--search` 的提问与范围、`--member` 概览与逐条原文，以及 Markdown / HTML / JSON / `--media-list` / `--list-groups` 输出；正文中的群名、成员昵称和 5 位旧 QQ/群号一并脱敏，昵称替换改为长名优先。
- **C2C 检索隔离 (`scripts/ntqq_report.py`)**: 图片 OCR 联动检索仅对群消息 `messages` 生效，避免私聊与群消息 `msg_id` 碰撞时混入群图 OCR 文本；新增 `tests/test_report_privacy.py` 回归测试。
- **发行包装配 (`tools/assemble_release.py`)**: 补齐 `pycparser` 与顶层原生扩展 `_cffi_backend*.pyd` 的注入，并将子进程输出统一按 UTF-8 解码；修复全新嵌入式 Python 运行时下 `ntqq_decrypt.py` 导入 `cryptography` 失败的问题。

## [1.7.0-beta.2] - 2026-11-25

### Security & Privacy
- **HTML 报告模板安全加固 (`digest_report.html`)**: 收敛视图白名单，为所有动态链接增加 `safeUrl()` 协议校验，并将动态列表卡片切换、筛选项等交互改为 `data-action` 事件委托与纯文本写入 (`textContent`)，消除潜在 XSS 风险。
- **报告脱敏完整性 (`ntqq_report.py`, `ntqq_html.py`)**: 补齐 `--ask`、`--structured`、`--links`、`--actions`、`--social`、`--wrapped` 及 `--export obsidian` 在 `--anonymize` 模式下的成员代号映射、群号脱敏与 `scrub()` 处理。
- **媒体下载与路径安全 (`ntqq_core.py`, `ntqq_media.py`, `ntqq_obsidian.py`, `ntqq_links.py`)**: 强制校验证书白名单域 (`is_allowed_cdn_host`) 与 50MB 响应体上限；拦截 Obsidian 路径穿越与 Windows 保留设备名；修复域名后缀误匹配 (`notgithub.com`)。
- **发布工具与 CI 安全门禁**: `tools/assemble_release.py` 禁止将本地真实 `config.json` 打入发行包并开启 `--strict` 审计校验；扩展 `tools/audit_outbound.py` 与 `.github/workflows/ci.yml` 覆盖 `.ps1`/`.js`/`.mjs`/`.html`/`gui/` 及隐私路径变体，新增 `compileall` 与静默只读静态审计步骤。

### Fixed
- **核心引擎与数据库 (`ntqq_core.py`, `ntqq_db.py`, `ntqq_decrypt.py`, `ntqq_crypto.py`, `ntqq_key.py`, `ntqq_snapshot.py`)**:
  - 修复 Windows 小时间戳越界问题及 `_EPOCH_TZ` 零点时区偏移，统一 `safe_local_dt`；加严 `validate_config`（拒绝 `bool` 作为 `index_days`）与 `validate_sql_ident`。
  - 修复 `ntqq_db.py` FTS5 外部内容表触发器缺失，启用 `PRAGMA recursive_triggers = ON` 并兼容 `ON CONFLICT DO UPDATE`；以 `rowid` keyset pagination 重写大表安全遍历；原子落盘全部核心配置与密钥文件。
  - 加固 Windows Toolhelp 句柄清理 (`try...finally CloseHandle`)、快照目录异常回收、加密库解密页数校验与 WAL mtime 检测。
- **解析与流式抽取 (`ntqq_parser.py`, `ntqq_slice.py`, `ntqq_build.py`)**: 修复 XML 卡片单引号与 HTML 实体反转义、`fallback_extract_strings` 分段截断丢失、24/48-bit 有符号整数解码、B-tree 内部页遍历序及 `--only-groups` 游标回退与 C2C 确定性主键问题。
- **生态模块与报告 CLI (`ntqq_ocr.py`, `ntqq_glossary.py`, `ntqq_group_state.py`, `ntqq_summary_tree.py`, `ntqq_action_items.py`, `ntqq_social.py`, `ntqq_report_schema.py`, `ntqq_report.py`)**: 补齐 `ntqq_ocr.py` CLI 入口与递归遍历、修复 `--ask`/`--no-html`/`--hours 0`、修复 `sqlite3.Row` 兼容与社交图谱按 `group_code` 隔离。
- **桌面 GUI 与启动入口 (`gui/`, `gui_app.py`, `scripts/gui_app.py*`)**: 移除 `gui/app.py` 未导入 `psutil`/`sqlite3` 导致的崩溃与跨线程 Tkinter 操作，引入 `self._state_lock` 并将系统检测、进程树终止与数据库统计下沉至 `QQGuiService`；修复 `scripts/gui_app.py*` `sys.path` 遮蔽自导入问题及统一默认工作区路径。

### Changed & Packaging
- 提取公共工具函数 (`row_to_dict`, `get_row_val`, `safe_local_dt`, `validate_sql_ident`, `atomic_write_text`, `atomic_write_json`, `AT_MENTION_RE`) 消除跨模块重复实现。
- 更新 `pyproject.toml`（补齐 `py-modules`、修正 `ntqq-gui = "gui.app:main"`）、新增 `MANIFEST.in`、纳入 `gui_app.spec` 版本追踪，并同步更新 `config.example.json`、`README.md` 与 `docs/ARCHITECTURE.md`。

## [1.7.0-beta.1] - 2026-11-04

### Added (Ecosystem Evolution Beta)
- **🔗 资源与链接归档 (ntqq_links)**: 自动提取群聊内外链、代码库、网盘、多媒体与资讯，剔除追踪参数，并在网页与简报中结构化分类呈现。
- **📋 待办与决策追踪 (ntqq_action_items)**: 基于动词与 DDL 规则提取群聊待办任务与共识决策，网页端支持即时交互打勾。
- **🕸️ 社交关系图谱 (ntqq_social)**: 计算群友互动频率与紧密搭档 Top Dyads，纯本地零依赖 SVG 渲染互动拓扑网。
- **🎁 群聊 Wrapped 回顾 (ntqq_wrapped)**: Spotify 风格年度/周期群聊回顾大屏（话痨之王、夜猫子勋章、高光破纪录日）。
- **📓 Obsidian 第二大脑导出 (ntqq_obsidian)**: 一键导出兼容 Obsidian 的知识库笔记，支持 YAML frontmatter、Callouts 与双向维基链。
- **🔍 WinRT 原生 OCR 搜图 (ntqq_ocr)**: Windows 10/11 原生本地 OCR 索引构建，支持图片文字 FTS5 全文搜索。
- **GUI 生态拓展工具箱**: 桌面客户端集成 Wrapped 回顾、Obsidian 导出、资源待办、OCR 索引快捷入口。

### Fixed
- 加固 Tencent Files 路径规范化逻辑，修复由于全局 nt_qq 目录导致的父路径误削切。
- 过滤系统“戳了戳”灰条协议原始 JSON，净化头条重点发言雷达。
- 修复 sqlite3.Row 属性调用异常与 Obsidian 路径配置回退。

## [1.6.1] - 2026-11-03

### Fixed & Optimized
- **Windows GUI 无弹窗静默执行与体验优化 (Silent Subprocess Execution)**:
  - 彻底消除在 Windows 11 / Windows 10 下运行任务（提取密钥、全量索引、生成简报、一键全自动）时弹出的 PowerShell / pwsh 控制台黑框。
  - 在 `gui.service.QQGuiService` 中引入 `get_subprocess_kwargs()`，自动适配注入 `subprocess.CREATE_NO_WINDOW` 与 `STARTF_USESHOWWINDOW` / `SW_HIDE` 标志，保持实时进度与日志管道流式输出的同时抑制终端弹窗。
  - 在 `scripts/ntqq_crypto.py` 中为 `subprocess.run` 和 `subprocess.Popen` 增加静默执行配置，消除底层解密和密钥提取时的终端闪现。
  - 新增 `gui_app.pyw` 纯窗口启动脚本（关联 `pythonw.exe` 零黑框启动），并在 `gui_app.py` 中添加 `_maybe_hide_console()` 自动隐藏双击启动时产生的冗余控制台。
- **自动化测试覆盖**:
  - 新增 `tests/test_gui_service.py::test_subprocess_kwargs_suppress_window` 测试，验证跨平台控制台抑制行为。

## [1.6.0] - 2026-11-01

### Added
- **Reverse Streaming B-Tree Extraction (`--source auto/stream`)**:
  - Implemented reverse chronological B-tree traversal (`Db.rows_desc`) directly on encrypted SQLCipher databases using in-memory page decryption.
  - Added intelligent **Early Stop** threshold detection: stops immediately once messages pass the time window cutoff (`scan_day0`), bypassing hundreds of thousands of historical pages.
  - **Zero 2GB Disk Footprint**: Eliminates writing and deleting 2GB+ temporary plaintext databases on SSD, dramatically reducing disk write wear and temporary storage spikes.
  - Speed improved from 20~30s down to sub-second / 1~2s for typical time windows (7d / 30d / 90d).
- **Graceful Fallback & Full Backward Compatibility**:
  - Classic full decryption mode `--source sql` remains 100% intact and available as fallback or explicit option.
  - Automatic fallback: if streaming encounters malformed roots or checkpoint anomalies, seamlessly degrades to classic extraction.
- **Unit & Performance Tests**:
  - Added `tests/test_reverse_streaming_extract.py` covering multi-level B-tree reverse traversal, AES algorithm caching, early stop thresholds, and CLI source options (67 total passed tests).

## [1.5.1] - 2026-11-01

### Added
- Conventional Commits and GitHub Release workflows.
- Modular architecture decoupling (`ntqq_crypto`, `ntqq_db`, `ntqq_parser`, `ntqq_core` facade).
- Toolhelp32 process inspection fallback via `ctypes` when `psutil` is missing.
- Performance optimizations: N-gram keyword extraction 2x speedup, stream decryption 1MB buffering and preallocation, and SQLite read-only mmap.
