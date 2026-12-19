# 维护指南

面向后续维护者（包括 AI Agent）。目标：让文档与代码行为保持一致，避免「文档漂移」。

## 文档职责

| 文件 | 面向 | 负责内容 |
|---|---|---|
| `README.md` | 使用者 | 安装、常用命令、功能概览、已知限制 |
| `SKILL.md` | AI Agent | 操作铁律、标准流程、输出格式、脱敏规则、版本漂移处理 |
| `docs/ARCHITECTURE.md` | 开发者 | 数据结构、解密/抽取/媒体/OCR/生态模块与安全边界 |
| `docs/CONFIG.md` | 使用者/维护者 | 全部配置键的类型、默认值、作用 |
| `config.example.json` | 使用者 | 配置模板；键集合必须与 `ntqq_core.DEFAULT_CONFIG` 一致（`_note` 除外） |
| `CHANGELOG.md` | 维护者 | 版本变更记录；开发中的变更写入 `[Unreleased]` |

唯一事实源是代码行为（`scripts/ntqq_core.py` 的 `DEFAULT_CONFIG`、`pyproject.toml` 的依赖、各脚本实际读取的配置与参数）。发现文档与代码不一致时，必须修正其中一方，不能放任。

## 行为变更同步清单

修改以下内容时逐项同步：

- [ ] **配置键**：`config.example.json`、`scripts/ntqq_core.py`（`DEFAULT_CONFIG`）、`docs/CONFIG.md`，以及 README/SKILL 中提到该键的说明。
- [ ] **发行版配置路径**：保持用户配置位于程序目录之外；发行包只带 `config.example.json`，不得重新打入 `config.json`。
- [ ] **依赖**：`pyproject.toml`、`README.md` 安装段、`SKILL.md` 依赖说明（含可选 GUI/dev 依赖）。
- [ ] **命令/流程**：`README.md` 常用命令、`SKILL.md` 标准流程；章节增删后检查编号连续与「见第 N 节」交叉引用。
- [ ] **数据/解析/媒体链路**：`docs/ARCHITECTURE.md` 与 `SKILL.md` 对应章节（如转发消息两层 repeated、图片三级取法 + OCR）。
- [ ] **群变更/测试**：测试放在 `tests/`（不要放 `run/`，该目录被 `.gitignore` 忽略）；若改动 `tests/test_groups.py` 的场景或断言数量，同步 `SKILL.md` 中的描述。
- [ ] **版本记录**：在 `CHANGELOG.md` 的 `[Unreleased]` 下记录用户可见的变更。
- [ ] **对外发布/文档**：遵守 `SKILL.md` 第 8 节脱敏规则——真实群名、群号、QQ 号、本机用户名、绝对路径、词库具体词条不得进入仓库或文档示例。

## 验证命令

在仓库根目录执行（Windows PowerShell）：

```powershell
$env:PYTHONIOENCODING = 'utf-8'
python -m compileall -q scripts gui tools tests
python tools/check_docs.py
python tests\test_groups.py
python -m pytest -q
python tools/audit_outbound.py
```

`tools/check_docs.py` 检查：配置示例/默认值/配置文档键集合一致、核心依赖在 README/SKILL 中同步、相对 Markdown 链接有效、SKILL 引用的仓库路径存在、SKILL 章节编号（含 `### N.N` 子章节）与交叉引用正确、无重复长段落、文档中的 `--source` 取值与 `ntqq_build.py` 一致、ARCHITECTURE 保留三级媒体链路与 OCR 关键词。

同一检查已接入 `pytest`（`tests/test_docs_consistency.py`）与 `.github/workflows/ci.yml` 的 Static Audits 步骤。

## 提交约定

- 使用 Conventional Commits（如 `docs:`、`test:`、`fix:`、`feat:`），一次提交只做一件逻辑相关的事。
- 合并远端前先 `git fetch` 并确认成功；不要用未确认的远端引用做 `git reset --hard`（见 `SKILL.md` 第 8.3 节）。
- 不在提交中夹带 `config.json`、聊天内容、密钥、总结产出或真实群信息。
