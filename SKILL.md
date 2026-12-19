---
name: qq-group-digest
description: 本地解密 QQ 聊天数据库并总结群聊。当用户问「QQ群聊了什么」「总结一下XX群」「今天各群都在聊什么」「现在群里在聊什么」「某关键词在哪个群出现过」或要求统计群消息量/趋势/话题/观点时使用。全程本地、不登录、不联网；也用于查询/更新群聊关键词库。
compatibility: {}
---

# QQ 群聊自动总结

## 一句话

解密本机 `nt_msg.db` → 建滚动索引 → 出报告（可含图片识别）→ 我读报告做语义总结 → 写成 Markdown。

**不登录、不跑协议端、不注入 QQ、不改 QQ 数据。** 只读本地文件 + 读一次 QQ 进程内存拿密钥 + 按 md5 从腾讯 CDN 取图。

## 0. 铁律

1. **每一次输出都必须声明数据截止时间，写在第一句。**
   格式：「**数据截止到 YYYY-MM-DD HH:MM**（距现在 N 分钟）」。
   报告脚本会把这个时间打在标题下方，**照抄，不要自己算**。
2. **取不到数据就明说，绝不编造。**
3. **密钥不写进对话。** 只汇报「校验通过/失败」。
4. **图片必须报覆盖率**：「本窗口图片 N 张，本机可取 X 张，CDN 补到 Y 张，已识别 Z 张」。
5. **凡是可能外传的产出，一律先脱敏**（见第 8 节）。
6. **回答「刚刚 / 刚才 / 现在 / 今天」这类问题前，必须先重跑 `ntqq_build.py` 刷新索引。**
   拿一份几十分钟前的旧索引答「刚刚」等于在赌——**实测已经赌输过一次**：
   索引建于 12:13，而两条关键消息发于 12:18/12:19，于是直接答了「没有」。
7. **不要只看命中的那一条，要看上下文（`--ctx`）。**
   群聊是一来一回的：「核心用户都在 qq 群」+「t群加多了看不过来」单看哪条都不完整，
   合起来才是"嫌群多、看不过来"。**孤立的关键词会骗人。**
8. **不要试图区分「群助手」。** 那个状态**只有服务端有、客户端不落盘**，做不成自动识别
   （排查依据见第 6.5 节）。**2026-10-02 已把这个功能整体删掉**——报告不做任何群排除，
   全部群都看。群变更（新入群/退群/改名）的自动识别仍然有效，见第 6.5 节。

## 1. 目录布局（默认根目录 `<root>`，可用 config.json 的 root 改）

```
<root>\
├─ app\            代码：scripts\  schema\  config.json
├─ data\           解密后的明文库 plain\  +  滚动索引 index.db
├─ keys\           密钥缓存 key_map.json
├─ media\          下载到的图片（按 md5 前两位分子目录）
├─ knowledge\glossary\   关键词库 terms.json + 关键词库.md
├─ output\         总结产出
├─ run\            临时文件
└─ logs\
```

**所有新增产物都放这里，不要写到桌面或别处。** 明文库可随时整目录删除，下次自动重建。

> Windows 冻结发行版的用户配置位于 `%APPDATA%\qq-group-digest\config.json`，不放在程序目录；旧版安装目录内的 `config.json` 会在首次启动时自动迁移且不覆盖已有新配置。上面的 `app\config.json` 仅适用于源码环境，自定义位置可用 `NTQQ_CONFIG` 覆盖。

Python 3.10+，核心依赖 `cryptography`、`pydantic`、`Pillow`（`pip install cryptography pydantic Pillow` 或 `pip install -e .`）；桌面 GUI 另装 `pip install -e ".[gui]"`（`customtkinter`、`psutil`），开发测试另装 `.[dev]`。Protobuf 解码为内置 wire 解码器，无需安装 `protobuf`；**不要装 jieba**（本工具不依赖分词库）。

## 2. 标准流程

```powershell
$env:PYTHONIOENCODING='utf-8'
cd '<repo>'
# 首次使用可运行一键初始化（自动扫描本机 QQ 号与 QQ.exe 并生成 config.json + 目录）
python 'scripts\ntqq_init.py'

# 构建/刷新滚动索引（默认开启增量扫描；强制全量加 --rebuild；构建后删明文库加 --clean-plain）
python 'scripts\ntqq_build.py' --days 30
```

出报告（**加 --out 写到 output\，默认同时生成同名 `.html` 交互式可视化简报；再用 read 分段读 `.md`**）：

```powershell
python 'scripts\ntqq_report.py' --active --hours 6 --brief --max-msgs 40 --out '<root>\output\_tmp.md'
python 'scripts\ntqq_report.py' --class-mode --days 7 --out '...'
python 'scripts\ntqq_report.py' --group <群号> --days 2 --out '...'
python 'scripts\ntqq_report.py' --search <关键词> --days 7 --out '...'
python 'scripts\ntqq_report.py' --search '关键词A 关键词B' --days 7 --out '...'
python 'scripts\ntqq_report.py' --group <群号> --days 7 --structured --out '...'
python 'scripts\ntqq_report.py' --group <群号> --days 7 --links --actions --out '...'
python 'scripts\ntqq_report.py' --group <群号> --days 7 --export obsidian --obsidian-vault 'D:\MyVault'
python 'scripts\ntqq_report.py' --group <群号> --days 30 --social
python 'scripts\ntqq_report.py' --group <群号> --days 365 --wrapped --html '<root>\output\wrapped.html'
python 'scripts\ntqq_media.py' --groups all --days 30 --ocr
python 'scripts\ntqq_report.py' --list-groups
```

> ⚠️ **`--max-msgs` 默认 150，而且非 `--brief` 时取的是「最前 150 条」，还没有任何省略提示。**
> 实测踩过：24 小时窗口有 411 条有效对话，报告只印了最前的 150 条，最后一条停在 12:16，
> 而标题仍写「共 411 条有效对话」——**看起来像完整报告，实际被静默截断**。
> 所以问「今天/最近聊了什么」时**必须二选一**：
> - 明确窗口 + 放开条数：`--since 'YYYY-MM-DD 00:00' --max-msgs 3000`（推荐）
> - 或者只要最近的：`--brief`（它取的是**最后** N 条）
>
> 报告出来后先看最后一条的时间戳是否等于「数据截止」，不等就是被截断了。

### 2.1 直接问一句话（关键词检索）

用户问「XX 群刚才是不是有人在说 YY」「Z 群今天聊 W 了吗」，**用 --ask，不要手工翻报告**：

```powershell
python 'scripts\ntqq_report.py' --ask '某群今天聊某话题了吗'
python 'scripts\ntqq_report.py' --ask '某校的某群是不是有人抱怨消息看不过来' --days 7 --ctx 4
```

**先刷新再问**（见铁律 6）：`ntqq_build.py --days 30` 只要 30 秒，别省这一步。

它会自己完成四件事，并把中间判断**全部打印出来**（要如实转达，不要跳过）：

1. **时间**：识别 刚刚 / 今天 / 昨天 / 本周 / 最近N天。
2. **群名**：缩写靠 config.json 的 group_aliases 展开（如 某校简称 → 学校全称），
   再按**中文最长公共子串**打分（中文权重 ×2，光靠英文缩写蒙不中）。
3. **检索词**：在**结构助词/代词**处断句后取 2/3/4 元组 + 词库里认识的词。
   注意：**绝不切 不/过/来**，否则「看不过来」会碎成「看」「来」。
4. **打分**：IDF 加权覆盖率。群名本身不算检索词（转发块里每条都带群名，会污染结果）；
   只命中 1 个词、或覆盖率 < 0.45 的不算「强相关」。

**回答纪律**：
- **必须先刷新索引**（铁律 6）；索引已建多久要主动说明。
- 强相关为 0 就**说没有，但要带上「数据截止到 X，之后的消息没进来」**，
  不要把一个有时间边界的结论说成绝对结论。
- **每条命中都读一遍 `--ctx` 给的上下文再下判断**（铁律 7）。
  同一个人前一句铺垫、后一句接话，单看中间那句会误判成"不是抱怨"或"是抱怨"。
- 缩写要还原：群友会把 tho 打成 **t**（"t群加多了看不过来"），
  单字母/单字简称靠字面匹配抓不到，**看上下文比配关键词更可靠**。
- 指定群里没找到时脚本会**自动去其他群找相近的**（覆盖率 ≥0.30），提示「可能是你记错群了」——
  这个提示要如实转达，不要吞掉。
- 报告里的「解析出的群 / 检索词 / 被剔除的高频词」要一并说明，用户才知道你查的是什么。

### 2.2 外传前脱敏

```powershell
python 'scripts\ntqq_report.py' --group <群> --days 7 --anonymize --out '...'
```

--ctx N 控制每条命中带几条上下文（默认 3）。**判断语义时调大一点（4~6）**。

--anonymize 做三件事：

| 项 | 处理 |
|---|---|
| 昵称 / 群名片 / 被 @ 的名字 | → 用户A、用户B…（按发言量排序，映射存 knowledge\anonymize\<群号>.json，跨次一致） |
| 只在转发里出现、本群没发过言的人 | → 匿名1、匿名2… |
| QQ 号 / 群号 / 群名 | 发言者本身不含 QQ 号；**群号 → 群1、群2**；**群名（含正文里出现的群名）→ 群N**；正文里的 5–11 位数字 → 【QQ号】 |

产出命名：单群 `output\<群名>_<日期>.md`；多群 `output\全部群_<日期_时分>.md`。

### 2.3 一键初始化、增量索引与持续监听

- **一键初始化（`ntqq_init.py`）**：自动扫描 `%USERPROFILE%\Documents\Tencent Files` 下包含 `nt_qq\nt_db\nt_msg.db` 的账号目录与本机 `QQ.exe` 路径，生成 `config.json` 并创建所需目录结构：
  ```powershell
  python 'scripts\ntqq_init.py'
  python 'scripts\ntqq_init.py' --qq <QQ号> --root 'D:/QQChatCache' --include-c2c --non-interactive
  ```
- **增量索引（默认开启）与强制全量**：`ntqq_build.py` 默认根据上次 `cutoff_ts` 增量扫描新消息（自动回退 1 天覆盖跨午夜或延迟落盘消息），大幅缩短日常刷新耗时；如需强制全量重建加 `--rebuild`：
  ```powershell
  python 'scripts\ntqq_build.py' --days 30              # 默认增量刷新
  python 'scripts\ntqq_build.py' --days 30 --rebuild    # 强制清空并全量重建
  ```
- **持续监听模式（`--watch`）**：后台轮询 `nt_msg.db` 与 `nt_msg.db-wal` 的文件指纹，发现落盘变动即自动增量刷新索引：
  ```powershell
  python 'scripts\ntqq_build.py' --watch --interval 300
  ```

### 2.4 私聊（C2C）物理隔离、FTS5 检索、安全清理与分级日志

- **私聊（C2C）支持（独立表物理隔离）**：私聊数据存储在 `index.db` 的独立表 `c2c_messages` 与 `c2c_groups` 中，**默认不开启且与群聊表 `messages` / `groups` 完全物理隔离**，普通群聊报告绝不会混入私聊记录：
  ```powershell
  python 'scripts\ntqq_build.py' --days 30 --include-c2c
  python 'scripts\ntqq_report.py' --c2c --hours 24 --brief --out '<root>\output\_c2c.md'
  python 'scripts\ntqq_report.py' --contact <QQ号或昵称> --days 7 --out '<root>\output\_contact.md'
  python 'scripts\ntqq_report.py' --c2c --list-groups
  ```
- **FTS5 全文检索与多关键词检索**：`index.db` 内建 `messages_fts`（SQLite FTS5 虚拟表），`--search` 支持空格分隔的多关键词组合检索（如 `--search '关键词A 关键词B'`）；当查询 `c2c_messages` 或环境不支持 FTS5 时自动平滑回退 `LIKE` 子串匹配。
- **Windows DPAPI 密钥本地加密与 `--clean-plain` 明文库清理**：
  - Windows 下 `keys\key_map.json` 与 `data\rkey.json` 中的密钥自动经系统 **DPAPI**（绑定当前登录用户凭据）加密为 `dpapi:<base64>` 格式落盘，且向后兼容旧版明文 hex。
  - 构建完成后可通过 `--clean-plain`（或在 `config.json` 中设 `"clean_plain_after_build": true`）自动删除 `data\plain\` 下的明文数据库副本，仅保留轻量 `index.db`：
    ```powershell
    python 'scripts\ntqq_build.py' --days 30 --clean-plain
    ```
- **分级日志（`logs\qq-digest.log` 与 `--verbose`）**：控制台默认仅打印 `INFO+` 摘要，完整 `DEBUG+` 诊断信息按日滚动写入 `<root>\logs\qq-digest.log`（保留 7 天）；排查异常时可传 `--verbose` 在终端实时查看调试日志。

### 2.5 缺口体检（L1a）与按 seq 主动补缺口（L1b 自建加载器）

当用户要求「不能漏数据」「补一下缺的聊天记录」或体检发现活跃群覆盖率存在大段缺口时，走 `tools\` + `injector\` 自建加载器链路（**不依赖 NapCat 运行时或 LiteLoader 框架，不监听任何端口，跑完自动恢复官方纯净 QQ**）：

```powershell
# 1) L1a 缺口体检（只读 index.db）
python 'tools\gap_audit.py' --days 30 --top 18
python 'tools\coverage_check.py' --days 30 --top 25

# 2) L1b 生成合并扫描段后的缺口表（自动过滤 <5 的服务端跳号噪声、合并邻近碎片、自动估算预算）
python 'tools\gap_plan.py' --days 30
#    产出：injector\out\fill-plan.json

# 3) 一键独立加载器注入取回（备份 6 文件 SHA256 -> 注入 selfloader.mjs -> 按 seq 翻页拉取 -> 拆解复检 -> 重启官方 QQ）
powershell -ExecutionPolicy Bypass -File 'injector\run_selfloader.ps1'

# 4) 收尾三步（或直接跑 tools\refill_finish.ps1）：重建索引 -> 合并兜底副本 -> 验收覆盖率 -> 安全清理副本
python 'scripts\ntqq_build.py' --window 30d --source stream
python 'tools\import_filled.py'
python 'tools\coverage_check.py' --days 30 --top 25
python 'tools\purge_filled.py'
```

**关键机制（已固化在 `injector\selfloader.mjs` 与 `tools\` 中）**：
- **`session.init` 4 参契约**：顺序为「先 `quickLoginWithUin` 登录拿 `uin/uid`，后调 `session.init(siCfg, new Qae(), new Hae(), otel)`」（三类共 12 个固定回调方法名，详见 `docs\SELFLOADER-SESSION-INIT.md`）。
- **左端起手 + 真实游标翻页**：从每个扫描段最左端起调 `getMsgsBySeqAndCount(peer, cursor, count, false, true)`，`count` 在 `[320, 799]` 随机、间隔在 `2~9s` 随机，每次取回后按 `cursor = max(msgSeq) + 1` 推进。
- **双保险落盘 + 子区间过滤**：除 QQ 内核自己写回 `nt_msg.db` 外，`selfloader.mjs` 按 `gap_plan.py` 附带的 `holes` 缺口子区间过滤写出 `filled-messages.jsonl`，再由 `import_filled.py` 用确定性负整数主键 `-(group * 10^9 + seq)` 幂等并入 `index.db`。
- **用完即删**：`purge_filled.py` 先校验「副本 ⊆ 索引」，确认无任何独占记录后才删除副本文件。

### 2.6 交互式 HTML 可视化简报与 Claude / 莫奈沉浸阅读视窗

- **零依赖本地离线 HTML 可视化简报（`ntqq_html.py`）**：传 `--out <path>.md` 时默认同名生成 `<path>.html`（支持 `--html <path>.html` 自定义，传 `--no-html` 可关闭），内置 9 种离线视图切换：
  - **✨ Claude 风格视窗（Claude Artifact View）**：基于 Anthropic 品牌色彩与排版美学（暖象牙白 `#FAF9F5`、赤陶珊瑚色 `#D97757`、板岩蓝 `#6A9BCC`、灰绿 `#788C5D` 与经典衬线标题），采用双栏 Artifacts 布局。左侧导航轨提供群聊切换、议题直达与群友画像，右侧画布呈现时段话题叙事、对话气泡流、高光金句与完整阅读体验。
  - **🌸 莫奈纸雕视图（Maison des Mots Art Direction）**：法式洛可可纸雕与手账拼贴美学，模切白边、复古公报报头、右缘书签导航、和纸胶带与火漆印章交互。
  - **🍱 Bento 交互看板**：顶部 5 宫格指标卡、重点通知雷达、24 小时活跃分布图、时段话题聚类卡片与可展开 QQ 原生聊天气泡抽屉。
  - **📰 纸上日报视图**：双栏报纸排版，适合晨间速读与打印导出 PDF。
  - **📄 Markdown 原文视图**：支持一键复制完整 Markdown 原文。
  - **🔗 资源链接库 / 📋 待办与决策 / 🕸️ 社交图谱 / 🎁 群聊 Wrapped**：四个专题视图，对应生态分析模块的结果展示。
- **Claude & 莫奈双美学 GUI 客户端与内置阅读视窗（`gui_app.py`）**：
  - 界面全面重构为 Anthropic 暖色极简设计体系（暖象牙白底色、赤陶珊瑚色核心操作按钮、圆角卡片与精巧边框）。
  - 原生内置独立阅读视窗 **`📖 Claude 风格阅读视窗`**（`ClaudeReaderWindow`），支持在 Claude 暖调与莫奈法式纸雕风格间切换，左侧群列表导航 + 实时搜索，右侧沉浸速读画布，支持一键在浏览器中打开对应沉浸视图（`?view=monet` / `?view=claude`）与一键复制 Markdown。

## 3. QQ 要不要开着？

- **第一次运行**或密钥缓存失效时：**必须 QQ 已登录并正在运行**（密钥只在进程内存）。
- **缓存有效时完全不需要 QQ**：脚本先用 page1 HMAC 校验，通过就跳过内存扫描。
- 密钥跨 QQ 重启是否仍有效**尚未实测**，工具会自动判断，不要凭猜回答。

## 4. 图片：不用点开也能拿到

**实测结论**：群图有三级取法，**默认走第 2 级**，实测 **63/63 = 100% 且逐张 md5 与消息声明一致**：

1. 本机 `nt_data\Pic\`：只有你点开/渲染过的图才落盘（实测命中 ~13%），
   而且**多数只是缩略图**——实测 16 张本机图里 15 张 md5 与消息声明不符。
2. **多媒体 CDN（主力，原图）**：消息元素 `40800` 里就存着
   `45816` = host（`multimedia.nt.qq.com.cn`）与 `45802/45803/45804` = `/download?appid=1407&fileid=…&spec={0,720,198}`，
   **spec=0 是原图**。但这条 URL **不带 rkey，直接请求返回 HTTP 400**。
   rkey 是 QQ 客户端**进程内存**里的会话凭据 → `ntqq_key.scan_rkeys()` 只读扫出来，
   拼成 `https://<host><path>&rkey=<rkey>` 即可（元素里 `45518` 声明有效期 31 天）。
3. 旧 gchat 兜底：`https://gchat.qpic.cn/gchatpic_new/0/0-0-<MD5大写>/0`，免鉴权但较新的图大量 404。

```powershell
python 'scripts\ntqq_media.py' --groups <群号,群号> --days 30 --workers 4
```

- **前提：QQ 必须在运行**（rkey 只在内存里）；`ntqq_media.py` 会自动识别并缓存 6 小时。
- 默认顺序 = 多媒体 CDN → 本机 Pic → gchat；想要「快但可能是缩略图」加 `--prefer-local`。
- 走 CDN 的每张图**保存前都校验 md5**，不符即判失败，不会把缩略图当原图存下来。
- **按文件头 magic 修正扩展名**（QQ 常「叫 .jpg 实为 PNG/GIF」）。
- 输出 `media\manifest.jsonl`：md5 / 来源(`db`/`local`/`ok`) / 路径 / 群 / 发送者 / 时间。

**哪些图必须识**（优先级从高到低）：
1. 出现在 @全体成员 / 通知 / 公告 附近的图
2. 文件 > 100KB（截图通常大，表情包小）
3. 同一 md5 只出现 1 次（反复出现的必是万用表情包，可跳过）
4. 转发消息里的图

纯表情包可跳过，但**必须报覆盖率**。

## 5. 关键词库（knowledge\glossary\）

群聊里有两类词必须理解才能读懂内容：**群内黑话**（某个圈子/展会/游戏里的专用简称，出了这个圈子没人懂）和**网络流行语**（每年都会冒出新词，含义还可能反转）。

```powershell
python 'scripts\ntqq_glossary.py' --scan --days 60 --top 60
python 'scripts\ntqq_glossary.py' --context X --limit 15
python 'scripts\ntqq_glossary.py' --apply <draft.json>
python 'scripts\ntqq_glossary.py' --list
```

**编写流程**：
1. `--scan` 拿候选；`--context` 拿证据（时间/群/发言人/上下文）。
2. 网络流行语去**网上搜**确认出处与含义，不要凭印象编。
3. 汇总成 draft.json（term/type/meaning/origin/groups/evidence），`--apply` 入库。
4. **拿不准的写「待确认」并说明依据。**

**更新时机**：每次总结顺手跑一次 `--scan`，发现新词就补。

**⚠️ 同一个词在不同群可能意思完全不同**，必须结合群和上下文判断。
同一个词完全可能在一个群指某个产品、在另一个群指某个人、在第三个群指某种食材——这三种情况本工具都实测遇到过。
词库用 `meanings` 数组存多义（每条带 scope / meaning / origin / groups / evidence）。
`--context <词>` 会先打印「按群分布」，先看分布再判断该用哪个义项。

## 6. 输出格式

五件事：**聊了什么 / 聊了多少多久 / 话题关键词 / 观点与结论 / 量化与趋势**。

- **重点速览**（通知/公告/@全体/报名截止/考试安排/资料分享）**单独成节排在最前**。
- **班群格外详细**：篇幅不设上限，逐条写「谁、何时、说了什么、结论是什么」；学校事务逐条列；涉及用户的 @ 单独高亮；昵称原文保留。班群号写在 config.json 的 class_groups。
- **多群场景**：每个有对话的群都要回答到「主要聊了什么」，按热度排序。
- **转发消息必须展开**。字段结构**分两层，别再搞错**（2026-10-02 踩过，见下）：
  - `group_msg_table."40900"` 是 repeated，**每条子记录 = 一条被转发的原始消息**；
  - 但子记录的 `40800` **本身又是 repeated**，它的每个**叶子条目**才是消息段：
    `45002=1` 文本→正文在 `45101`；`45002=2` 图片→正文在 `45402`（文件名）；
    `45002=7` 引用→**没有正文**，正文在兄弟条目里。
  - ⚠️ **坑**：旧版写成 `f.get(40800)[0]` 再丢给 `decode_body`，取到的往往是「类型 7 的引用段」
    或「类型 2 的图片段」，于是**转发正文整段丢失**——实测某 60 条聚合转发解出 10 条、
    **条条 text 为空**，而原文其实是完整的；报告里表现为一堆 `[时间] 昵称: ` 后面空着。
    正确做法在建 `forward_text()`（`ntqq_core.py`）：遍历 `f[40800]` 的**全部**叶子条目取文本。
  - 判断有没有踩到：抽一条 `转发聊天记录 N 条` 的行，后面若**全是空的昵称+冒号**，就是这个问题。
  - **每条转发正文的截断长度也已放宽**：`format_forward(per_line=...)` 早期是 140 字符，
    实测今天 47 个群的报告里有 **81 处转发正文被 `…` 砍掉**（转发是这些群的主力形式），
    已改成 **400**；索引体积从 **92 MB → 102 MB（+11%）**。
  - ⚠️ 报告渲染层（`block()`）还会对整行做 **250 字符的显示截断**，所以**要拿完整转发正文，
    请直接读 `index.db` 的 `messages.text`，不要从报告里抠**。
  - **实测修复效果**（同一批 4000 条转发消息 / 5310 条转发子条目）：
    修复前正文非空 **0 条（0.0%）**，修复后 **5099 条（96.0%）**。
  - 剩下约 3% 仍为空：那些叶子条目的 `45002=10`（新版嵌套转发/卡片），
    **本地库里确实没有内容**（连子 `40800`/`40900` 都没有），属于数据缺失、不是解析问题，
    遇到时照实说「内容不可知」，不要猜。

## 6.5 群变更登记：新入群 / 已退群 / 改名

工具：`scripts\ntqq_group_state.py`，文件 `run\group_registry.json`（长期登记表）+ `run\group_snapshot.json`（每次扫描的现状）。

### 先说结论：「群助手」做不了，已整体删除

**2026-10-02 已把「群助手」分类功能从代码里删掉**（用户决定：不能自动识别就没意义，
不做人工维护）。以下是当初的排查依据，留档避免以后重复踩——**不要再试图推断它**：

| 查了什么 | 结果 |
|---|---|
| `group_info.db` 的 `group_list` 全部 53 列 | 每列取值分布都对不上折叠选择 |
| `group_detail_info_ver1`（118 列）、`group_ext_list`（35 列） | 同上，没有能当折叠标志的列 |
| `nt_msg.db` 的 `hidden_session_storage_table_v1` | 空表 |
| `nt_msg.db` 的 `service_assistant_contact` | 空表（那是「服务号」，名字像但不是） |
| `nt_msg.db` 的 `recent_contact_v3_table` | 本机只存了 **1** 个群，不是会话列表 |
| `nt_qq` 目录下 **64162 个文件** 搜 `群助手`/`groupAssist`/`foldGroup` | **0 命中**（mmkv 只有 4096 字节，装不下 161 个群的分类） |

结论：**「收进群助手」只有服务端有，客户端不落盘，本地读不出来。** 报告因此**不做任何群排除**。

### 用法

```powershell
cd '<repo>'
$py = 'python'

python scripts\ntqq_group_state.py --scan           # 扫描 + 差分（report/build 里也会自动跑）
python scripts\ntqq_group_state.py --list           # 列出登记表里的全部群
python scripts\ntqq_group_state.py --list --in-group  # 只看当前在群的
python scripts\ntqq_group_state.py --left 123456789   # 手工补记一个已退的群（也吃群名子串）
```

### 自动识别怎么工作

依据是本机 `group_info.db` 的 `group_list`（= 当前已加入的群）+ `group_detail_info_ver1`（含历史群）：

| 情况 | 判定 |
|---|---|
| 群号首次出现在 `group_list` | 🆕 **新入群** |
| 群号从两张表里都消失 | 🚪 **已退群**（记 `left_ts`） |
| 退群后又出现 | ↩ **回归**（清掉 `left_ts`） |
| 群名变了 | ✏ **改名** |
| 只在 `group_detail_info_ver1` 里 | 记为「不在群」的历史群，**不算新加群** |

**首次运行只建基线，不报「新入群」**（否则一上来就把已有 161 个群全报一遍）。
**防呆**：一次扫描如果「在群数」掉到登记表的一半以下，判为疑似 `group_info.db` 没读出来，
**挂起退群判定**（宁可漏报，也不要几百条假「退群」），并在报告里打警告。

### 报告里的开关

`ntqq_report.py` **不做任何群排除**，全部群都看。群变更提醒默认输出：

```powershell
--no-group-state    # 不输出「群变更」（新入群/退群/改名）段落
```

报告头部会印出：🆕 新入群、🚪 本次判定退群、✏ 改名、以及疑似快照异常时的警告。

### 测试

行为夹具（8 个场景、19 条断言，含快照损坏防呆）：

```powershell
python 'tests\test_groups.py'
```

它把路径常量指到临时目录、自己造 `group_info.db` 夹具，**不碰真实登记表**。


## 7. 版本漂移后重新解析私有表结构

`ntqq_build.py` 每次比对 `sqlite_master` 与 `schema/ntqq-<版本>.json` 的 structure；
不一致会 **exit 3** 并写出 `run/schema_report.md`，**不产出任何总结**。

处理：读报告 → 对候选列抽样（类型/基数/极值/是否秒级时间戳/是否命中群号）→ 按判据重推映射 → 写新 schema 文件 → **跑冒烟用例**（某活跃群最近 100 条：时间合理、群号正确、正文非空 > 50%）通过才保留。

## 8. 外传脱敏规则（重要，改代码/文档时也要遵守）

**本地自用的一份不用管，可以带真名真号。**
**只要可能外传——发给别人、打包给别人、传 GitHub、贴到任何地方——就必须脱敏，无一例外。**

### 8.1 产出脱敏
跑 --anonymize（见 2.2）。最低要求：

1. **昵称一律换代号**，代号表只存本地。
2. **QQ 号一律不出现**，**包括群号**（群号也是 QQ 号）。
3. 转发块里的**原作者名**也要换（他们常常没在本群发过言，最容易漏）。
4. 脱敏后**必须复检**：`re.findall(r'(?<!\d)[1-9]\d{5,10}(?!\d)', 文本)` 应为空
   （唯一可放行的是「扫描行数」这类计数，要人工确认不是号）。

### 8.2 打包/文档脱敏（踩过坑）
往包里同步代码、写 README/SKILL 时，**除了 QQ 号、群名、群号、本机用户名、绝对路径，
还要清掉「具体关键词举例」**——曾经在 SKILL.md 里拿真实词条（连同一个多义词的三层含义）当例子，
等于把词库内容带了出去。

**同步清单（每次都要跑一遍）**：
- [ ] QQ 号 → 占位符
- [ ] 真实群名 / 群号 → 占位符
- [ ] 本机用户名 / GitHub 用户名 → 无
- [ ] `<用户目录>` 绝对路径 → 无
- [ ] **词库里的具体词条不要在文档里当例子**（要说就抽象成「某产品 / 某人 / 某食材」）
- [ ] 聊天内容、总结 md、密钥文件 **根本不打包**
- [ ] 改完**抓线上 raw 内容再扫一遍**，不要只看本地

### 8.3 反面教材（都真实发生过）
- 在 README.md / SKILL.md 里用真实词条举例 → 外传即泄漏。
- 用 `git reset --hard origin/main` 前没确认 `git fetch` 成功 → 用过期引用把**脱敏过的文件回退成未脱敏版**。
  **先确认 fetch 退出码再 reset。**

## 9. 已知限制

| 限制 | 说明 |
|---|---|
| 图片 | 本机已落盘 + CDN 未清理的部分（约 80%+）；视频/语音无法理解 |
| 视频/语音/文件 | 只能拿到文件名 |
| WAL | 源库是 WAL 模式，最新一小段可能未落盘；以报告的「数据截止」为准 |
| 损坏页 | 脚本自动重解密重试 3 轮，仍失败按天补取并在报告顶部标「⚠ 数据缺口」 |
| 昵称 | 群名片 → 全局昵称 → QQ 号 → 「未知」 |
| 账号风险 | 极低：不登录，只在取图时访问腾讯 CDN |
