# qq-group-digest

> 把 QQ 群聊变成可检索、可统计、可总结的本地资料库。
> 全程**本地、只读、不登录**：不跑协议端、不注入 QQ、不改任何 QQ 数据。

一个给 AI Agent 用的 **skill**（技能）包 + 一套可独立运行的 Python 脚本。
把本机的 QQ 聊天数据库解密成明文，建滚动索引，出结构化报告（含群图片识别），
再由 AI 按你要的格式写成总结。

---

## 它解决什么

- **我 QQ 里的群到底在聊什么？**（一周 / 一个月 / 今天）
- **现在各群都在聊什么？**（多群横向汇总）
- **哪些是通知公告、哪些是闲聊？**（自动挑「重点速览」）
- **班群/工作群有什么必须知道的事？**（逐条详细模式）
- **某个关键词在哪些群、什么时候出现过？**
- **图片里的通知、二维码、表格怎么办？**（不用你点开，直接按 md5 取原图并识图）

---

## 它为什么安全

| 做法 | 说明 |
|---|---|
| ❌ 不登录 | 不使用任何 QQ 协议端（NapCat / go-cqhttp / OneBot），没有账号风控风险 |
| ❌ 不注入 | 不注入 DLL、不 Hook QQ、不修改 QQ 内存 |
| ❌ 不上传 | 聊天内容不出本机；只有取图片时会访问腾讯自己的 CDN |
| ✅ 只读 | 读本机已存在的数据库文件 + 读一次 QQ 进程内存拿解密密钥 |
| ✅ 可删 | 解密出的 4.3 GB 明文库放在缓存目录，随时整目录删除（或加 `--clean-plain` 构建后自动清理） |
| 🔒 本地凭据加密 | Windows 下落盘的密钥缓存（`key_map.json` / `rkey.json`）默认经 **Windows DPAPI** 绑定当前系统登录用户加密存储 |

> 从腾讯侧看，本工具只做了两件事：读本地文件、按图片 md5 请求一次公共 CDN。
> 拿到的图片 URL 是腾讯自家的公开图片地址（见下方「图片」一节）。

---

## 原理（三句话）

腾讯 NTQQ 把聊天记录存在本地的 **SQLCipher 加密 SQLite** 里（`nt_msg.db`，文件开头有 1024 字节自定义头）。
密钥只存在于 QQ 进程内存中（`wrapper.node` 里形如 `x'<64hex_key><32hex_salt>'` 的字符串），磁盘上没有明文副本。
拿到密钥后逐页 AES-256-CBC 解密，就得到一个普通 SQLite 库，之后全是常规 SQL 查询。

实测参数（QQ 9.9.27 时代）：

| 参数 | 值 |
|---|---|
| 自定义头 | 1024 字节 |
| page size | 4096 |
| reserved space per page | **80**（写在 page1 原始头里，别自己重建！） |
| 加密区 | 每页前 4048 字节 |
| HMAC | SHA-1，20 字节，位于页尾 |
| KDF | PBKDF2-HMAC-SHA512，4000 次迭代，32 字节密钥 |
| 模式 | WAL |

实测性能：**4.3 GB 库解密约 12–14 秒**。

---

## 安装

需要：Windows + 本机 QQ（NTQQ 版本）+ Python 3.10+。

```bash
pip install cryptography pydantic Pillow
# 若需使用桌面 GUI 客户端：
pip install -e ".[gui]"
# 或者安装完整开发环境（含 pytest 与 GUI）：
pip install -e ".[dev,gui]"
```

把仓库放到任意位置，推荐使用**一键初始化向导**自动发现本机 QQ 号与安装路径：

```bash
# 方式 A：一键初始化（自动扫描 Documents\Tencent Files 下的 QQ 号并生成 config.json + 目录）
python scripts/ntqq_init.py

# 方式 B：手动复制配置模板并填入你的 QQ 号
#1) 复制配置模板并填入你的 QQ 号
copy config.example.json config.json

# 2) 取密钥（需要 QQ 正在运行并已登录；ntqq_build.py 也会自动调用）
python scripts/ntqq_key.py --qq <你的QQ号> -o ../keys/key_map.json

# 3) 解密 + 建索引
python scripts/ntqq_build.py --days 30

# 4) 出报告
python scripts/ntqq_report.py --active --hours 6 --brief --out ../output/_tmp.md
```

Windows 上建议用绝对路径调用解释器，并设 `PYTHONIOENCODING=utf-8`，避免中文乱码。

完整配置键说明见 [docs/CONFIG.md](docs/CONFIG.md)；维护与文档同步约定见 [docs/MAINTENANCE.md](docs/MAINTENANCE.md)。

### Windows 发行版与升级

Windows 发行版把用户设置保存在 `%APPDATA%\qq-group-digest\config.json`，与程序文件分离。发行包只携带脱敏的 `config.example.json`，不携带 `config.json`。

- 从旧版升级时，先直接用新版文件覆盖旧安装目录（不要先删除整个目录）；新版首次启动会把旧目录的 `config.json` 自动迁移到 `%APPDATA%\qq-group-digest\config.json`。
- 迁移只在新位置尚无配置时执行，不会覆盖已经存在的新配置。完成首次迁移后，后续更新只需替换程序目录，QQ 号、数据目录、输出目录等设置都会保留。
- 需要使用便携配置或指定其他位置时，设置环境变量 `NTQQ_CONFIG=<配置文件路径>` 即可覆盖默认位置。

### 目录布局

脚本把产物都放在**数据根目录**下（`config.json` 的 `root` 指定，想放哪都行，只要可写）。
`root` 留空时的默认值：**Windows 用 `D:/QQChatCache`，Linux/macOS 用 `~/.qqchatcache`**。
下面用 `<root>` 代指：

```
<root>/
├─ app/            本仓库（scripts/ schema/ config.json SKILL.md）
├─ data/           明文库 plain/ + 索引 index.db
├─ keys/           密钥缓存
├─ media/          下载到的图片
├─ knowledge/glossary/  关键词库
├─ output/         总结产出
├─ run/            临时文件
└─ logs/           按日滚动日志 qq-digest.log（保留 7 天）
```

---

## 常用命令

```bash
# 一键初始化配置与目录（自动扫描本机 QQ 账号与 QQ.exe 路径）
python scripts/ntqq_init.py
python scripts/ntqq_init.py --qq <你的QQ号> --root D:/QQChatCache --include-c2c

# 建/刷新滚动索引（默认开启增量索引，自动判断密钥缓存是否有效、源库是否变化）
python scripts/ntqq_build.py --days 30
python scripts/ntqq_build.py --days 30 --rebuild          # 强制全量重建索引
python scripts/ntqq_build.py --days 30 --clean-plain      # 构建完成后自动删除 data/plain/ 明文库副本

# 持续监听模式：后台定期检测 nt_msg.db(-wal) 变动并自动增量刷新索引
python scripts/ntqq_build.py --watch --interval 300

# 多群速览 / 单群详述 / 关键词检索（支持 FTS5 多词检索） / 群列表
# 注：传入 --out foo.md 时默认同时生成同名交互式可视化简报 foo.html（Bento 看板 + 纸上日报 + 对话气泡；加 --no-html 可关闭）
python scripts/ntqq_report.py --active --hours 6 --brief --out ../output/digest.md
python scripts/ntqq_report.py --group <群号或群名片段> --days 7 --html ../output/group.html
python scripts/ntqq_report.py --search <关键词> --days 30
python scripts/ntqq_report.py --search "关键词A 关键词B" --days 30
python scripts/ntqq_report.py --list-groups

# 私聊（C2C）索引与报告（存储在独立表 c2c_messages / c2c_groups，默认与群聊完全物理隔离）
python scripts/ntqq_build.py --days 30 --include-c2c
python scripts/ntqq_report.py --c2c --hours 24 --brief
python scripts/ntqq_report.py --contact <QQ号或昵称> --days 7
python scripts/ntqq_report.py --c2c --list-groups

# 班群模式：重点速览在前 + 逐群不限篇幅
python scripts/ntqq_report.py --class-mode --days 7

# 📦 资源合辑与待办决议雷达（自动抽取外链/文档与 @某人/截止时间任务）
python scripts/ntqq_report.py --group <群号> --days 7 --links --actions

# 📷 本地 WinRT 零依赖 OCR 识图（建立图片全文索引并在 --search 中联动图片文字）
python scripts/ntqq_media.py --groups all --days 30 --ocr
python scripts/ntqq_report.py --search "课程表" --days 30

# 📓 Obsidian 第二大脑导出（标准 Frontmatter + Callouts + 双链 [[...]] + chat-qq 气泡）
python scripts/ntqq_report.py --group <群号> --days 7 --export obsidian --obsidian-vault D:/MyObsidianVault

# 🕸️ 群聊社交互动网络分析 & ✨ 群聊时光机回忆录 (Chat Wrapped)
python scripts/ntqq_report.py --group <群号> --days 30 --social
python scripts/ntqq_report.py --group <群号> --days 365 --wrapped --html ../output/wrapped.html

# 可溯源结构化报告（4 大标准化板块：热点话题 Top N、重要资源归档、金句高光、活跃度微画像 + 精确 [Ref: #seq] 锚点）
python scripts/ntqq_report.py --group <群号> --days 7 --structured --out ../output/digest_structured.md

# 图片：默认按 md5 走多媒体 CDN 取原图，失败回退本机 Pic / 旧 gchat（--prefer-local 可先查本机）
python scripts/ntqq_media.py --groups <群号,群号> --days 30 --workers 4

# 直接问一句话（自动解析时间 + 群名 + 关键词，IDF 加权打分）
python scripts/ntqq_report.py --ask "某群今天聊某话题了吗"

# 外传前脱敏：昵称->代号、群号->群N、QQ号抹掉
python scripts/ntqq_report.py --group <群> --days 7 --anonymize

# 调试日志：控制台输出 DEBUG 详情（日志文件默认写入 <root>/logs/qq-digest.log）
python scripts/ntqq_build.py --days 30 --verbose
python scripts/ntqq_report.py --active --hours 6 --verbose

# 关键词库：扫描 / 查用法 / 入库 / 看清单
python scripts/ntqq_glossary.py --scan --days 60 --top 60
python scripts/ntqq_glossary.py --context X --limit 15
python scripts/ntqq_glossary.py --apply draft.json
python scripts/ntqq_glossary.py --list

# 群变更：新入群 / 已退群 / 改名（report 与 build 里也会自动跑）
python scripts/ntqq_group_state.py --scan
python scripts/ntqq_group_state.py --list
python scripts/ntqq_group_state.py --list --in-group
python scripts/ntqq_group_state.py --left <群号或群名片段>    # 手工补记一个已退的群

# 可选：缺口体检与按 seq 补缺口（L1a 只读体检；L1b 自建加载器仅在用户显式执行时临时拉取缺口并恢复官方 QQ）
python tools/gap_audit.py --days 30 --top 18                                  # 体检静默窗口、逐日总量与 seq 覆盖率
python tools/gap_plan.py --days 30                                            # 生成合并扫描段后的缺口表 injector/out/fill-plan.json
powershell -ExecutionPolicy Bypass -File injector/run_selfloader.ps1          # 可选独立加载器注入取回 + SHA256 复检 + 恢复官方 QQ
python scripts/ntqq_build.py --window 30d --source stream                     # 按需流式解密重建索引
python tools/import_filled.py                                                 # 合并 filled-messages.jsonl 兜底副本入库
python tools/coverage_check.py --days 30 --top 25                             # 四口径覆盖率验收（大段缺口归零即 100%）
python tools/purge_filled.py                                                  # 校验「副本 ⊆ 索引」后清理副本
```

---

## 功能

### 数据层
- **一键初始化向导（`ntqq_init.py`）**：自动扫描 `%USERPROFILE%\Documents\Tencent Files` 下的 QQ 账号目录与本机 `QQ.exe` 路径，生成并校验 `config.json`
- 从 QQ 进程内存提取 SQLCipher 密钥（不注入、不 Hook，普通用户权限即可；实测扫描 808 MB 用 0.8 秒）
- **Windows DPAPI 密钥保护与明文清理**：落盘的 `key_map.json` 与 `rkey.json` 自动使用当前 Windows 登录凭据（DPAPI）加密；支持 `--clean-plain`（或 `config.json` 中 `"clean_plain_after_build": true`）在建完索引后自动删除 `data/plain/` 下的明文数据库副本
- 流式逐页解密，**不把 4 GB 读进内存**（识别出的一些同类工具会整文件读入，容易 OOM）
- **保留 page1 原始头**（reserved=80），这是能否正确读出内容的关键
- **行级容错**：活跃写入的库会有损坏页；自动重拉快照重试 3 轮，仍失败则按天补取并记录缺口
- 版本漂移检测：比对 `sqlite_master` 结构指纹，不一致就拒绝产出并生成重解析报告
- **分级日志（`logs/qq-digest.log`）**：控制台默认输出精简 `INFO` 信息，完整 `DEBUG` 诊断日志按日滚动写入 `logs/qq-digest.log`（保留 7 天），支持 `--verbose` 实时输出到终端

### 抽取层
- **增量索引与持续监听**：`ntqq_build.py` 默认根据上次 `cutoff_ts` 增量扫描新增消息（自动回退 1 天覆盖跨午夜/延迟落盘），`--rebuild` 强制全量重建；支持 `--watch --interval 300` 持续监听源库 WAL 变动
- **私聊（C2C）物理隔离支持**：通过 `--include-c2c`（或配置 `"include_c2c": true`）抽取 `c2c_msg_table`，存入独立的 `c2c_messages` 与 `c2c_groups` 表，与群聊数据完全物理隔离，互不干扰
- 群消息主表秒级时间戳、发送者 QQ/UID、群名片/昵称（群名片 → 全局昵称 → QQ 号 回退）
- 消息正文是 Protobuf（`40800` 列），自带一个**无依赖的 wire 解码器**
- **转发消息展开**：转发正文在 `40900` 列（repeated，每条子记录就是一条被转发的原始消息），
  而每条子记录的 `40800` **本身又是 repeated**——它的每个叶子条目才是消息段
  （`45002=1` 文本在 `45101`、`45002=2` 图片在 `45402` 文件名）。取文本要遍历全部叶子，
  只取第一条会拿到引用段/图片段，导致**转发正文整段丢失**
- 消息类型：文本 / 图片 / 表情 / 视频 / 音频 / 文件 / 引用 / 转发 / 系统
- **群变更登记**：把当前 `group_list` 与上一次的记录比对，报出 **新入群 / 已退群 /
  退群后回归 / 群改名**。首次只建基线；若一次扫描读到的群数掉了一半以上，判为库没读出来，
  **挂起退群判定**，避免批量误报

### 生态与智能分析层（新升级）
- **群内资源与外链归集（`ntqq_links.py`）**：智能抽取 URL、GitHub 仓库、技术文章、影音视频、网盘与在线文档，自动清洗跟踪参数（`utm_*`, `spm_*`），统计分享频次与推荐人。
- **待办与决议雷达（`ntqq_action_items.py`）**：规则与启发式识别 `@某人`、截止时间（DDL）、任务动词与会议/公告决议，过滤日常闲聊误报，支持 `--actions`。
- **Windows 原生 OCR 本地识图检索（`ntqq_ocr.py`）**：零依赖调用 WinRT `Windows.Media.Ocr`，离线识别图片文字存入 `media_ocr` 表，`--search` 联动搜索图片内容。
- **Obsidian 个人知识库导出（`ntqq_obsidian.py`）**：支持 `--export obsidian`，输出规范 YAML 元数据、Callout 重点卡片、双向链接 `[[...]]` 与 `obsidian-chat-view-qq` 原生气泡代码块。
- **社交互动拓扑与群聊时光机（`ntqq_social.py` / `ntqq_wrapped.py`）**：计算 `@` 互动、引用回复与轮转对话；生成年度/阶段 Chat Wrapped 回忆录与独立 HTML 故事卡片。

### 报告层
- **零依赖交互式 HTML 可视化简报（`ntqq_html.py`）**：传 `--out <path>.md`（或 `--html <path>.html`）时自动同目录生成纯本地离线单文件 `.html` 可视化简报（GUI 亦支持一键打开），内置九种离线视图一键切换：
  - **✨ Claude 风格视窗（Claude Artifact View）**：基于 Anthropic 品牌色彩与排版美学（暖象牙白 `#FAF9F5`、赤陶珊瑚色 `#D97757`、板岩蓝 `#6A9BCC`、灰绿 `#788C5D` 与经典衬线标题），采用双栏 Artifacts 布局。左侧导航轨提供群聊切换、议题直达与群友画像，右侧画布呈现时段话题叙事、对话气泡流、高光金句与完整阅读体验。
  - **🌸 莫奈纸雕视图（Maison des Mots Art Direction）**：基于 BaxterL/maison-des-mots 法式洛可可纸雕与手账拼贴美学（奶白 `#FBF9F4`、墨蓝 `#1E2748`、银蓝 `#BFC8E0`、雾蓝 `#DCE2F1` 与藕粉 `#E8C9D0`），模切白边 + 1px 细墨蓝线纸质感、四角花角、复古公报报头（Gazette Masthead）、右缘模切书签导航（01 重点信笺、02 各群信札、03 名册档案、04 晨昏时序）、和纸胶带、章节信札与火漆印章盖印交互。
  - **🍱 Bento 交互看板**：顶部 5 宫格指标卡、📌 重点雷达（`@全体` / 通知 / 班群 / 转发）、多群标签筛选与实时搜索、24 小时活跃柱状图、**时段话题自动聚类卡片 + 可展开原生 QQ 聊天气泡**、高光金句卡片、以及**群友画像榜**（自动打标 `👑 榜一担当` / `🌙 深夜夜猫子` / `📢 情报转发员` / `📝 长文输出王` / `💬 接梗互动王` / `🎯 话题焦点`）
  - **📰 纸上日报视图**：双栏报纸排版风格，适合晨间速读与打印导出 PDF
  - **📄 Markdown 原文视图**：支持一键复制完整 Markdown 原文
  - **🔗 资源链接库 / 📋 待办与决策 / 🕸️ 社交图谱 / 🎁 群聊 Wrapped**：四个专题视图，对应生态分析模块的结果展示
- **Claude & 莫奈双美学 GUI 客户端与内置阅读视窗（`gui_app.py`）**：
  - 界面全面重构为 Anthropic 暖色极简设计体系（暖象牙白底色、赤陶珊瑚色核心操作按钮、圆角卡片与精巧边框）
  - 新增 **`📖 Claude 视窗` 与 `🌸 莫奈纸雕视窗`**：桌面端原生内置独立阅读窗口（`ClaudeReaderWindow`），支持在 Claude 暖调与莫奈法式纸雕风格间一键实时切换，左侧群列表导航 + 实时搜索，右侧沉浸速读画布，支持一键在浏览器中打开对应沉浸视图（`?view=monet` / `?view=claude`）与一键复制 Markdown。
- 逐日 / 逐时分布、参与人数、活跃时长、消息类型构成
- 关键词提取（n-gram，无需分词库）、发言榜、被 @ 榜
- 与上一个等长窗口的趋势对比
- **重点速览**：自动挑出通知/公告/@全体/长文/转发
- **FTS5 全文检索与多关键词检索**：`index.db` 自动维护 `messages_fts`（FTS5 虚拟表），`--search` 支持空格分隔的多关键词组合检索，并在环境不支持 FTS5 时平滑回退 `LIKE`
- **私聊报告模式**：`ntqq_report.py --c2c` 或 `--contact <QQ号或昵称>` 独立查询私聊会话与提问（`--ask`）
- 群名或群号模糊匹配、跨群关键词检索

### 图片层（不用点开也能拿到）
三级取法，默认走第二级：

1. **本机缓存** `nt_data\Pic\` —— 只有你点开/渲染过的图才落盘（实测命中 ~13%），而且多数只是缩略图。
2. **多媒体 CDN（原图）** —— 消息元素里本来就带着地址：`45816` 是 host
   （`multimedia.nt.qq.com.cn`），`45802/45803/45804` 是
   `/download?appid=1407&fileid=…&spec={0,720,198}`，其中 **spec=0 是原图**。
   这条 URL **不带 rkey，直接请求返回 400**；rkey 是 QQ 客户端**进程内存**里的会话凭据，
   用 `ntqq_key.scan_rkeys()` 只读扫出来拼上去即可（同样是
   `OpenProcess` + `ReadProcessMemory`，不注入、不写内存）。
   **需要 QQ 在运行**；rkey 缓存 6 小时。
3. **旧 gchat 兜底** `https://gchat.qpic.cn/gchatpic_new/0/0-0-<MD5大写>/0` ——
   免鉴权，但较新的图大量 404。

- 走 CDN 的每张图**保存前都校验 md5**，不符即判失败，不会把缩略图当原图存下来
- 会自动按文件头 magic 修正扩展名（QQ 经常「叫 .jpg 实为 PNG/GIF」）
- 实测：某群一天 63 张图 **63/63 全部取到、且 md5 与消息声明一致**（旧的单一路径只有 ~35%）

### 关键词库
群聊里有两类词不查就读不懂：**群内黑话**（某个圈子/展会/游戏里的专用简称）和**网络流行语**（每年都会冒出新词）。同一个词在不同群可能意思完全不同，词库为此支持一词多义。
`ntqq_glossary.py` 负责扫描候选、拉历史用法证据、入库、渲染成可读文档；释义由 AI 结合上下文与网络考证后写入（拿不准的标「待确认」）。

---

## 给 AI Agent 用

仓库里的 [SKILL.md](SKILL.md) 是一份可直接放进 Agent 技能目录的说明，
定义了铁律（必须声明数据截止时间、取不到就明说、图片必须报覆盖率）、
标准流程、输出格式、以及 QQ 版本升级后如何重新解析私有表结构。

把它放到你的技能目录（例如 `~/.agents/skills/qq-group-digest/SKILL.md`），
Agent 就能在你说「总结一下 XX 群最近一周」时自动跑通全流程。

---

## 已知限制

| 限制 | 说明 |
|---|---|
| 平台 | Windows（依赖 `%USERPROFILE%\Documents\Tencent Files` 布局与进程内存读取） |
| 版本 | 字段映射按 QQ 9.9.27 实测；QQ 升级后需要按 SKILL.md 的流程重解析（工具会主动报错而不是给错结果） |
| 图片 | 只能拿到本机已落盘 + CDN 未清理的部分；**视频/语音/文件内容无法理解** |
| WAL | 源库是 WAL 模式，最新一小段可能未落盘；报告里的「数据截止」是准的 |
| 隐私 | 解密后的明文库等于完整聊天记录，注意存放位置与清理 |

---

## 致谢 / 参考

本项目的解密算法与字段语义参考了这些优秀项目的公开资料（**代码为本仓库自行实现**）：

- [NapNeko/qq_dump_db](https://github.com/NapNeko/qq_dump_db)（MIT）—— 内存取密钥与 SQLCipher 页格式
- [QQBackup/nt_msg_db_util](https://github.com/QQBackup/nt_msg_db_util)（GPL-3.0）—— `group_msg_table` 字段实测文档、`40800` protobuf 结构、行级容错导出思路
- [QQBackup/QQDecrypt](https://github.com/QQBackup/QQDecrypt) —— 1024 字节自定义头与 SQLCipher PRAGMA 说明

## 许可

MIT，见 [LICENSE](LICENSE)。

## 免责声明

仅用于处理**你自己账号**的聊天数据。请遵守当地法律与平台服务条款，
导出与分享他人聊天内容前请取得相关当事人同意。
