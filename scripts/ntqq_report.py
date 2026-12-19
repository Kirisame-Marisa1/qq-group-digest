#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 cached/index.db 生成报告：单群 / 多群汇总 / 关键词检索 / 群友发言专报。

用法示例：
  ntqq_report.py --active --hours 6 --brief
  ntqq_report.py --group <群号> --hours 48
  ntqq_report.py --search <关键词> --days 7
  ntqq_report.py --member <群友昵称> --days 30
"""
import argparse, bisect, contextlib, json, math, os, re, sqlite3, sys
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ntqq_core import (open_index, now_ts, fmt, parse_when, log, log_debug, log_warn, set_log_level,
                       APP, OUTPUT, ensure_dirs, KNOW, GLOSSARY, TZ, MEDIA, AT_MENTION_RE,
                       row_to_dict, validate_sql_ident)

SYS_KINDS = ('system', 'empty')
MEDIA_KINDS = ('image', 'sticker', 'audio')
NOISE_CHARS = set('的了是我你他她它们这那有和就不都也还很太吧呢吗啊哦嗯么什怎为以所以但而且如果因为可以没有一个是 在会要能对上下来去个之与及等把被让给')
BARS = '▁▂▃▄▅▆▇█'
KW_SAMPLE_CAP = 20000
HEXONLY = re.compile(r'^[0-9A-Fa-f]{2,8}[A-Za-z0-9]{0,4}$')
FILELIKE = re.compile(r'\.(jpg|jpeg|png|gif|webp|bmp|mp4|mp3|amr|silk|zip|rar|7z|pdf|docx?|xlsx?|txt)$', re.I)
RE_FWD = re.compile(r'\[转发聊天记录[^\]]*\]')
RE_RUN = re.compile(r'[\u4e00-\u9fffA-Za-z0-9]{2,}')
AT_NAME = AT_MENTION_RE
RE_CJK_RUN = re.compile(r'[\u4e00-\u9fff]{2,}')
RE_ALNUM_RUN = re.compile(r'[A-Za-z0-9]{2,}')


def bar(v, mx, width=10):
    if not mx or not v:
        return ''
    return '█' * max(1, int(round(v / mx * width)))


def keywords(texts, min_count=3, topk=20):
    texts = texts[:KW_SAMPLE_CAP]
    cnt = Counter()
    for t in texts:
        if not t:
            continue
        if '[' in t:
            t = RE_FWD.sub(' ', t)
        for run in RE_RUN.findall(t):
            if FILELIKE.search(run):
                continue
            L = min(len(run), 80)
            for n in (2, 3, 4, 5, 6):
                if n > L:
                    break
                for i in range(L - n + 1):
                    g = run[i:i + n]
                    if g[0] in NOISE_CHARS and g[-1] in NOISE_CHARS:
                        if n == 2 or all(c in NOISE_CHARS for c in g):
                            continue
                    c0, c1 = g[0], g[1]
                    has_cjk = ('\u4e00' <= c0 <= '\u9fff') or ('\u4e00' <= c1 <= '\u9fff')
                    if not has_cjk:
                        if n > 2 and any('\u4e00' <= c <= '\u9fff' for c in g[2:]):
                            has_cjk = True
                        else:
                            if HEXONLY.match(g) or g.isdigit() or n < 3:
                                continue
                    cnt[g] += 1
    cand = sorted(((g, c) for g, c in cnt.items() if c >= min_count),
                  key=lambda x: (-x[1] * (1 + 0.45 * (len(x[0]) - 2)), -len(x[0]), x[0]))
    kept = []
    for g, c in cand:
        if any(g in k and cnt[k] >= c for k, _ in kept):
            continue
        kept.append((g, c))
        if len(kept) >= topk:
            break
    return kept


NOTICE_RE = re.compile(r'通知|公告|全体成员|@全体|报名|截止|考试|安排|开会|班会|答辩|选课|放假|调休|'
                         r'地点|时间|务必|重要|请大家|记得|提交|作业|补考|重修|会议|签到|统计|填表|接龙')


def focus_block(rows, title='重点速览（通知 / 公告 / 长文 / 转发）', top=40, anon=None):
    """挑出最像「通知、公告、需要知道的事」的消息。"""
    anonymized = anon is not None
    scored = []
    for r in rows:
        t = (r['text'] or '').strip()
        if not t:
            continue
        s = 0
        if len(t) >= 80:
            s += 2
        if len(t) >= 200:
            s += 2
        if NOTICE_RE.search(t):
            s += 3
        if '@全体' in t or '全体成员' in t:
            s += 3
        if '[转发聊天记录' in t:
            s += 2
        if r['kind'] == 'forward':
            s += 1
        if s <= 1:
            continue
        scored.append((s, r['ts'], r))
    if not scored:
        return ''
    scored.sort(key=lambda x: (-x[0], -x[1]))
    L = ['## ' + title, '']
    for s, ts, r in scored[:top]:
        t = (r['text'] or '').replace(chr(10), ' ⏎ ')
        if len(t) > 600:
            t = t[:600] + '…'
        gm = (anon or {}).get(r['group_code'], {})
        if anonymized:
            who = anon_unknown(r['sender_name'] or '', gm)
            t = mask_names(t, _row_mask_map(gm, r['group_code'], _row_field(r, 'group_name')))
            g_disp = ANON_LABELS.get(r['group_code'], '会话')
        else:
            who = r['sender_name']
            g_disp = _row_field(r, 'group_name') or r['group_code']
        L.append('- **%s** [%s] %s (%s)' % (fmt(ts, '%m-%d %H:%M'), g_disp,
                                            who, '重要度 %d' % s))
        L.append('  > ' + t)
    L.append('')
    return chr(10).join(L) + chr(10)


def block(code, name, rows, max_msgs, show_media=False, prev_n=None, brief=False, anon=None):
    anonymized = anon is not None
    anon = anon or {}
    text_map = _row_mask_map(anon, code, _row_field(rows[0], 'group_name') if rows else '')

    def nm(x):
        return anon_unknown(x, anon) if anonymized else x

    def mk(text):
        return mask_names(text, text_map) if anonymized else text

    conv = [r for r in rows if r['kind'] not in SYS_KINDS]
    ts = [r['ts'] for r in rows]
    if not ts:
        return '', 0
    t0, t1 = min(ts), max(ts)
    people = Counter(nm(r['sender_name']) for r in conv if r['sender_name'] not in (None, '', '未知', '系统'))
    day = Counter(r['day'] for r in rows)
    hour = Counter(r['hour'] for r in rows if r['hour'] >= 0)
    bucket = set(r['ts'] // 600 for r in rows)
    kinds = Counter(r['kind'] for r in conv)
    ats = Counter()
    for r in conv:
        t = mk(r['text']) or ''
        if '@' in t:
            for m in AT_NAME.findall(t):
                ats[m] += 1
    L = []
    code_disp = code_label(code) if (not anonymized or code in ANON_LABELS) else '会话'
    L.append('## %s (%s)' % (name or '未知群', code_disp))
    L.append('')
    L.append('- 共 %d 条消息，其中有效对话 **%d 条**，参与 %d 人，时段 %s ~ %s'
             % (len(rows), len(conv), len(people), fmt(t0, '%m-%d %H:%M'), fmt(t1, '%m-%d %H:%M')))
    L.append('- 时间跨度 %.1f 小时，其中有消息的时间约 %d 分钟'
             % ((t1 - t0) / 3600.0, len(bucket) * 10))
    if prev_n is not None:
        d = len(rows) - prev_n
        L.append('- 与上一个等长窗口相比 %s（%+d 条）' % ('↑' if d > 0 else ('↓' if d < 0 else '→'), d))
    if kinds:
        L.append('- 内容构成: %s' % ', '.join('%s=%d' % (k, v) for k, v in kinds.most_common()))
    src = sum(1 for r in rows if r['kind'] in SYS_KINDS)
    if src:
        L.append('- 另有系统/通知 %d 条（未计入）' % src)
    ds = sorted(day)
    L.append('- 逐日: ' + '  '.join('%s %s%d' % (d[5:], bar(day[d], max(day.values()), 6), day[d]) for d in ds))
    L.append('- 逐时: ' + ' '.join('%02d' % h for h in range(24)))
    L.append('        ' + ' '.join(bar(hour.get(h, 0), max(hour.values()) if hour else 1, 1) or '·' for h in range(24)))
    if people:
        L.append('- 发言最多: ' + ', '.join('%s(%d)' % (n, c) for n, c in people.most_common(15)))
    if ats:
        L.append('- 被 @ 最多: ' + ', '.join('%s(%d)' % (n, c) for n, c in ats.most_common(8)))
    kws = keywords([mk(r['text']) for r in conv if r['text']])
    if kws:
        L.append('- 高频词: ' + ', '.join('%s(%d)' % (g, c) for g, c in kws))
    L.append('')

    show = [r for r in conv if show_media or r['kind'] not in MEDIA_KINDS]
    omitted = len(conv) - len(show)
    if show:
        if brief:
            show = show[-min(max_msgs, len(show)):]
        else:
            show = show[:max_msgs]
        L.append('### 对话原文（%s共 %d 条有效对话%s）'
                 % ('最近 ' if brief else '', len(conv),
                    '，已省略图片/表情 %d 条' % omitted if omitted > 0 else ''))
        L.append('')
        for r in show:
            t = mk(r['text'] or '').replace('\n', ' ⏎ ')
            if len(t) > 300:
                t = t[:300] + '…'
            if not t:
                continue
            if r['kind'] != 'text':
                t = '[' + r['kind'] + '] ' + t
            L.append('%s %s: %s' % (fmt(r['ts'], '%m-%d %H:%M'), nm(r['sender_name']), t))
        L.append('')
    return '\n'.join(L), len(conv)


# ── 自然语言提问（关键词检索） ─────────────────────────────────────────────
# 只在「结构助词/代词」处断句，绝不切 不/过/来 —— 否则「看不过来」会碎成「看」「来」
PARTICLE = set('的了是吗呢吧啊哦嗯呀嘛着我你他她它们这那有在')
ASK_STOP = ['是不是', '有没有', '有没有人', '刚刚', '刚才', '今天', '昨天', '最近', '现在', '这几天',
            '这个', '那个', '有人', '请问', '帮我', '查一下', '看看', '谁', '什么', '怎么', '为啥',
            '为什么', '是不是有人', '在不在', '聊过', '聊了', '说过', '提到', '关于', '一下', '吗', '呢', '吧']
ANON_DIR = os.path.join(KNOW, 'anonymize')


def parse_time_hint(q, default_days=7):
    now = now_ts()
    if any(k in q for k in ('刚刚', '刚才', '方才')):
        return now - 2 * 3600, '刚刚（近 2 小时）'
    if '今天' in q or '今日' in q:
        d = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        return int(d.timestamp()), '今天'
    if '昨天' in q or '昨日' in q:
        d = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
        return int(d.timestamp()), '昨天起'
    if '这周' in q or '本周' in q or '这个星期' in q:
        d = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        return int((d - timedelta(days=d.weekday())).timestamp()), '本周'
    if '最近' in q or '这几天' in q:
        return now - int(default_days * 86400), '最近 %d 天' % default_days
    return now - int(default_days * 86400), '最近 %d 天（未指定时间）' % default_days


def _lcs_len(a, b):
    """最长公共子串长度（群名匹配用）。"""
    if not a or not b:
        return 0
    best = 0
    prev = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def resolve_group(idx, q, topn=4, grp_table='groups'):
    """从问句猜群：先做别名展开，再按最长公共子串打分。"""
    grp_table = validate_sql_ident(grp_table)
    aliases = load_aliases()
    qq = q
    for k, v in aliases.items():
        if k in qq:
            qq = qq.replace(k, v)
    rows = idx.execute('SELECT group_code, group_name FROM "%s" WHERE group_name IS NOT NULL' % grp_table).fetchall()
    scored = []
    for code, name in rows:
        if not name:
            continue
        cjk_q = ''.join(c for c in qq if '\u4e00' <= c <= '\u9fff')
        cjk_n = ''.join(c for c in name if '\u4e00' <= c <= '\u9fff')
        a = _lcs_len(cjk_q, cjk_n)          # 中文连续命中
        b = _lcs_len(qq, name) - a          # 英文/数字连续命中
        # 中文权重高：靠 "tho" 蒙对不算数；「东方」「同好」这类通用词也要求连续 3 字以上才算
        s = a * 2 + max(0, b)
        if a >= 3:
            s += 2
        if s > 0:
            scored.append((s, code, name))
    scored.sort(reverse=True)
    return scored[:topn]


def load_aliases():
    try:
        with open(os.path.join(APP, 'config.json'), encoding='utf-8') as fh:
            return json.load(fh).get('group_aliases', {})
    except Exception:
        return {}


def extract_keywords(q):
    known = []
    try:
        with open(os.path.join(GLOSSARY, 'terms.json'), encoding='utf-8') as fh:
            store = json.load(fh)
        for t in store.get('terms', {}):
            if t.lower() in q.lower():
                known.append(t)
    except Exception as e:
        log_debug('读取词库 terms.json 失败: %r' % e)
    clean = q
    for k, v in load_aliases().items():
        clean = clean.replace(k, v)
    for s in ASK_STOP:
        clean = clean.replace(s, ' ')
    # 在结构助词处断开，再在每段内取 2/3/4 元组
    clean = ''.join((' ' if c in PARTICLE else c) for c in clean)
    grams = set()
    for run in RE_CJK_RUN.findall(clean):
        for L in (2, 3, 4):
            for i in range(len(run) - L + 1):
                grams.add(run[i:i + L])
    for run in RE_ALNUM_RUN.findall(clean):
        if not run.isdigit():
            grams.add(run.lower())
    return known, sorted(grams, key=lambda x: -len(x))


def search_messages(idx, query, t0, t1, msg_table='messages'):
    """检索消息：对群消息优先尝试 FTS5 全文检索（支持布尔/多词查询），再与多关键词 LIKE 合并去重。"""
    q = (query or '').strip()
    if not q:
        return []
    seen_ids = set()
    out = []

    # 1. 若检索群消息，先尝试 FTS5 全文匹配（对英文词、数字、布尔表达式极快）
    if msg_table == 'messages':
        try:
            fts_sql = ('SELECT m.* FROM messages_fts f JOIN messages m ON f.rowid = m.msg_id '
                       'WHERE messages_fts MATCH ? AND m.ts>=? AND m.ts<=? ORDER BY m.ts')
            for r in idx.execute(fts_sql, (q, t0, t1)).fetchall():
                mid = r['msg_id']
                if mid not in seen_ids:
                    seen_ids.add(mid)
                    out.append(r)
        except sqlite3.OperationalError as e:
            log_debug('FTS5 查询未命中或语法回退 LIKE: %s' % e)

    # 2. 中文子串/多词 AND LIKE 匹配（无需分词库即可命中任意连续汉字片段）
    terms = [t for t in q.split() if t.upper() not in ('AND', 'OR', 'NOT')]
    if not terms:
        terms = [q]
    like_clauses = ' AND '.join('text LIKE ?' for _ in terms)
    params = [t0, t1] + ['%' + t.strip('"') + '%' for t in terms]
    like_sql = 'SELECT * FROM %s WHERE ts>=? AND ts<=? AND %s ORDER BY ts' % (msg_table, like_clauses)
    for r in idx.execute(like_sql, params).fetchall():
        mid = r['msg_id']
        if mid not in seen_ids:
            seen_ids.add(mid)
            out.append(r)

    # 3. 关联检索图片 OCR 识别文本（本地 WinRT 识图）；media 表只索引群消息，C2C 不参与
    if msg_table == 'messages':
        try:
            from ntqq_ocr import search_ocr_text
            ocr_hits = search_ocr_text(idx, q)
            if ocr_hits:
                hit_md5s = [h["md5"] for h in ocr_hits]
                placeholders = ",".join("?" for _ in hit_md5s)
                media_sql = "SELECT msg_id, md5 FROM media WHERE md5 IN (" + placeholders + ")"
                md5_map = {row["md5"]: row["msg_id"] for row in idx.execute(media_sql, hit_md5s).fetchall()}
                if md5_map:
                    mids = list(md5_map.values())
                    m_placeholders = ",".join("?" for _ in mids)
                    ocr_msg_sql = "SELECT * FROM " + msg_table + " WHERE msg_id IN (" + m_placeholders + ") AND ts>=? AND ts<=?"
                    for r in idx.execute(ocr_msg_sql, mids + [t0, t1]).fetchall():
                        mid = r["msg_id"]
                        if mid not in seen_ids:
                            seen_ids.add(mid)
                            ocr_info = next((h for h in ocr_hits if md5_map.get(h["md5"]) == mid), None)
                            r_dict = dict(r)
                            snippet = ocr_info["ocr_text"].replace("\n", " ")[:40] if ocr_info else ""
                            r_dict["text"] = (r_dict.get("text") or "") + ' [📷 识图命中: "%s"]' % snippet
                            out.append(r_dict)
        except Exception as e:
            log_debug("OCR 联动检索跳过: %s" % e)

    out.sort(key=lambda r: r['ts'])
    return out


def ask(idx, q, t0, t1, group_codes=None, limit=40, msg_table='messages', grp_table='groups'):
    known, grams = extract_keywords(q)
    kws = list(dict.fromkeys(known + grams))
    # 群名本身不算检索词（转发块里每条都带群名，会把结果全污染）
    excl = []
    if group_codes:
        for c in group_codes:
            r = idx.execute('SELECT group_name FROM %s WHERE group_code=?' % grp_table, (c,)).fetchone()
            if r and r[0]:
                excl.append(r[0])
    if excl:
        kws = [k for k in kws if not any(k in n for n in excl)]
    where = 'ts>=? AND ts<=?'
    params = [t0, t1]
    if group_codes:
        where += ' AND group_code IN (%s)' % ','.join('?' * len(group_codes))
        params += list(group_codes)
    rows = idx.execute('SELECT * FROM %s WHERE %s ORDER BY group_code, ts' % (msg_table, where), params).fetchall()
    n = max(1, len(rows))
    def clean_meta(t):
        if not t:
            return ''
        if '[' in t:
            t = RE_FWD.sub(' ', t)
        for n in excl:
            t = t.replace(n, ' ')
        return t.lower()
    texts = [clean_meta(r['text']) for r in rows]
    df = {}
    for k in kws:
        kl = k.lower()
        df[k] = sum(1 for t in texts if kl in t)
    # IDF 加权：越罕见的词权重越高；「tho」「东方」这类背景词自动变轻
    idf = {k: math.log((n + 1.0) / (df[k] + 1.0)) for k in kws}
    live = {k: idf[k] for k in kws if df[k] > 0}
    tot = sum(live.values()) or 1.0
    dropped = [k for k in kws if df[k] >= n * 0.5]
    scored = []
    for i, (r, tl) in enumerate(zip(rows, texts)):
        hit = [k for k in live if k.lower() in tl]
        if not hit:
            continue
        low = set(h.lower() for h in hit)
        if len(low) < 2:
            continue
        w = sum(idf[k] for k in hit)
        scored.append((round(w / tot, 3), len(low), r['ts'], r, hit, i))
    scored.sort(key=lambda x: (-x[0], -x[2]))
    return kws, known, scored, dropped, n, rows


def anon_code(n):
    s = ''
    while n > 0:
        n, rem = divmod(n - 1, 26)
        s = chr(65 + rem) + s
    return s


def build_anon(idx, codes=None, msg_table='messages'):
    """昵称 -> 稳定代号（按发言量排序，存本地，跨次一致）。"""
    os.makedirs(ANON_DIR, exist_ok=True)
    out = {}
    q = 'SELECT DISTINCT group_code FROM %s' % msg_table
    for (code,) in idx.execute(q):
        if codes and code not in codes:
            continue
        p = os.path.join(ANON_DIR, '%s.json' % code)
        m = {}
        if os.path.exists(p):
            try:
                with open(p, encoding='utf-8') as fh:
                    m = json.load(fh)
            except Exception as e:
                log_debug('读脱敏映射 %s 失败: %r' % (p, e))
                m = {}
        used = set(m.values())
        n = 1
        sql = ("SELECT sender_name, COUNT(*) c FROM %s WHERE group_code=? "
               "AND sender_name NOT IN ('系统','未知','') GROUP BY sender_name ORDER BY c DESC" % msg_table)
        for name, c in idx.execute(sql, (code,)):
            if name and name not in m:
                while ('用户' + anon_code(n)) in used:
                    n += 1
                m[name] = '用户' + anon_code(n)
                used.add(m[name])
        if m:
            with open(p, 'w', encoding='utf-8') as fh:
                json.dump(m, fh, ensure_ascii=False, indent=1)
        out[code] = m
    return out


QQNUM = re.compile(r'(?<!\d)\d{5,11}(?!\d)')
FWD_NAME = re.compile(r'(\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}\]\s*)([^:\n]{1,24})(:)')
AT_NAME = re.compile(r'@([^\s@|]{1,16})')
_ANON_EXTRA = {}
_ANON_CTR = [0]
ANON_LABELS = {}          # 群号 -> 群N（脱敏时用）


def code_label(code):
    """脱敏模式下把群号换成「群N」，否则原样返回。"""
    return ANON_LABELS.get(code, code)


def _assign_group_labels(codes, is_c2c=False, sort=False):
    """为会话分配稳定且不重复的「群N / 私聊N」标签。"""
    seq = sorted(set(codes), key=lambda x: str(x)) if sort else list(dict.fromkeys(codes))
    used = set(ANON_LABELS.values())
    n = 1
    for code in seq:
        if code in ANON_LABELS:
            continue
        while True:
            label = ('私聊%d' if is_c2c else '群%d') % n
            n += 1
            if label not in used:
                break
        ANON_LABELS[code] = label
        used.add(label)


def _merge_name_maps(anon_map):
    """把按群分开的昵称映射合并成单张映射，供提问/范围等无群上下文文本使用。"""
    merged = {}
    for code in sorted(anon_map or {}, key=lambda x: str(x)):
        for name, label in (anon_map.get(code) or {}).items():
            if name:
                merged.setdefault(name, label)
    return merged


def _context_mask_map(idx, grp_table, anon_map, is_c2c=False):
    """构造用于查询词/范围等自由文本的脱敏映射（昵称 + 群名）。"""
    merged = _merge_name_maps(anon_map)
    try:
        rows = idx.execute('SELECT group_code, group_name FROM "%s"' % validate_sql_ident(grp_table)).fetchall()
    except sqlite3.Error:
        rows = []
    for r in rows:
        gname = r['group_name'] if isinstance(r, sqlite3.Row) else r[1]
        gcode = r['group_code'] if isinstance(r, sqlite3.Row) else r[0]
        if gname:
            label = code_label(gcode) if gcode in ANON_LABELS else ('私聊' if is_c2c else '群聊')
            merged[gname] = label
    return merged


def _row_mask_map(gm, group_code, group_name):
    """在成员映射基础上补充当前群名，避免正文提到本群名时泄露。"""
    merged = dict(gm or {})
    if group_name:
        merged[group_name] = code_label(group_code) if group_code in ANON_LABELS else '会话'
    return merged


def _row_field(r, key, default=''):
    try:
        value = r[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if value is None else value


def anon_unknown(name, gm):
    """本群映射里没有的名字（多见于转发的原作者）也发一个代号。"""
    name = (name or '').strip()
    if not name:
        return name
    if gm.get(name):
        return gm[name]
    if name in gm.values() or name in _ANON_EXTRA.values():
        return name
    if name not in _ANON_EXTRA:
        _ANON_CTR[0] += 1
        _ANON_EXTRA[name] = '匿名%d' % _ANON_CTR[0]
    return _ANON_EXTRA[name]


def mask_names(text, gm):
    if not text:
        return text
    gm = gm or {}
    keys = sorted((k for k in gm if k), key=len, reverse=True)
    if keys:
        pattern = re.compile('|'.join(re.escape(k) for k in keys))
        text = pattern.sub(lambda m: gm[m.group(0)], text)
    text = FWD_NAME.sub(lambda m: m.group(1) + anon_unknown(m.group(2), gm) + m.group(3), text)
    text = AT_NAME.sub(lambda m: '@' + anon_unknown(m.group(1), gm), text)
    return scrub(text)


def scrub(text):
    if not text:
        return text
    return QQNUM.sub('【QQ号】', text)


# ── 群友个人发言专报 ────────────────────────────────────────────────────────
AT_RE = re.compile(r'@([^\s@|]{1,24})')


def _clip(s, n=1200):
    s = s or ''
    return s if len(s) <= n else s[:n] + '…[+%d字]' % (len(s) - n)


def member_report(idx, out, who, t0, t1, group_spec=None, exact=False, ctx=2,
                  max_lines=0, detail_top=5, all_matches=False,
                  msg_table='messages', grp_table='groups',
                  anon_map=None, anonymized=False):
    """某位群友的发言专报：概览 + 逐条原文（正文不截断，可选带上文）。

    who        : 昵称（默认子串匹配，exact=True 时完全相等）
    group_spec : 限定群（群号或群名片段）的列表；None = 全部群
    ctx        : 每条发言前带几条其他人的上文（0 = 不带）
    max_lines  : 最多印多少条自己的发言（0 = 不限）
    anon_map   : --anonymize 时的 {群号: {昵称: 代号}} 映射
    """
    anon_map = anon_map or {}

    def _gm_for(code):
        return anon_map.get(code, {}) or {}

    def _disp_name(name, code=None):
        if not anonymized:
            return name
        gm = _gm_for(code) if code is not None else {}
        if not gm and name:
            for c in sorted(anon_map, key=lambda x: str(x)):
                if name in (anon_map.get(c) or {}):
                    gm = anon_map[c]
                    break
        return anon_unknown(name, gm)

    def _group_disp(r):
        if anonymized:
            return code_label(r['group_code']) if r['group_code'] in ANON_LABELS else '会话'
        return r['group_name'] or str(r['group_code'])

    out.append('## 群友发言：%s' % ('目标群友' if anonymized else who))
    out.append('')
    where = 'sender_name %s ? AND ts>=? AND ts<=?' % ('=' if exact else 'LIKE')
    params = [who if exact else '%' + who + '%', t0, t1]

    codes = None
    if group_spec:
        codes = []
        for g in idx.execute('SELECT group_code, group_name FROM %s' % grp_table):
            for s in group_spec:
                s = (s or '').strip()
                if not s:
                    continue
                if str(g['group_code']) == s or (g['group_name'] and s in g['group_name']) or s in str(g['group_code']):
                    if g['group_code'] not in codes:
                        codes.append(g['group_code'])
        if not codes:
            out.append('- ⚠ 没匹配到群 %s；用 `--list-groups` 看群名/群号。'
                       % ('（已脱敏）' if anonymized else group_spec))
            return {'matched': 0, 'n': 0}
        where += ' AND group_code IN (%s)' % ','.join('?' * len(codes))
        params += codes

    rows = idx.execute('SELECT * FROM %s WHERE %s ORDER BY ts' % (msg_table, where), params).fetchall()
    if codes:
        spec_disp = '、'.join(
            (code_label(c) if c in ANON_LABELS else '会话') if anonymized else str(c)
            for c in codes)
        spec_text = '；限定群 %s' % spec_disp
    else:
        spec_text = '（全部群）'
    out.append('- 查询窗口: %s ~ %s%s'
               % (fmt(t0, '%Y-%m-%d %H:%M'), fmt(t1, '%Y-%m-%d %H:%M'),
                  spec_text))
    if not rows:
        out.append('')
        out.append('> 窗口内没有该昵称的发言。放宽窗口（`--days`/`--since`）或换昵称片段再试。')
        return {'matched': 0, 'n': 0}

    by = {}
    for r in rows:
        by.setdefault(r['sender_name'], []).append(r)
    out.append('- 命中 **%d 个昵称**，合计 **%d 条**' % (len(by), len(rows)))
    out.append('')
    if len(by) > 1:
        out.append('| 昵称 | 条数 | 首发 | 末次 | 主要群 |')
        out.append('|---|---|---|---|---|')
        for nm, rs in sorted(by.items(), key=lambda x: -len(x[1])):
            nm_disp = _disp_name(nm, rs[0]['group_code'])
            gl = Counter(_group_disp(r) for r in rs)
            out.append('| %s | %d | %s | %s | %s |' % (
                nm_disp, len(rs), fmt(min(r['ts'] for r in rs), '%m-%d %H:%M'),
                fmt(max(r['ts'] for r in rs), '%m-%d %H:%M'),
                '、'.join('%s(%d)' % (k, v) for k, v in gl.most_common(3))))
        out.append('')
        out.append('> 命中多个昵称说明它们**不是同一个人**，下面逐个给出概览与原文。')
        out.append('')

    order = sorted(by.items(), key=lambda x: -len(x[1]))
    if len(order) > detail_top and not all_matches:
        out.append('> 命中 %d 个昵称，默认只展开条数最多的前 %d 个；要全部展开加 --all-matches，'
                   '用更长的昵称片段或 --exact 可以一次命中一个。' % (len(order), detail_top))
        out.append('')
        order = order[:detail_top]

    for nm, rs in order:
        nm_disp = _disp_name(nm, rs[0]['group_code'])
        conv = [r for r in rs if r['kind'] not in SYS_KINDS]
        days = sorted({r['day'] for r in rs})
        out.append('### %s · 概览' % nm_disp)
        out.append('')
        out.append('- 发言 **%d 条**（有效对话 %d），覆盖 **%d 天**（%s）'
                   % (len(rs), len(conv), len(days), '、'.join(days[:24])))
        out.append('- 内容构成: ' + ', '.join('%s=%d' % (k, v)
                   for k, v in Counter(r['kind'] for r in rs).most_common()))
        hd = Counter(r['hour'] for r in rs)
        mx = max(hd.values()) if hd else 1
        out.append('- 活跃时段（时:条数）:')
        for h in range(24):
            if hd.get(h):
                out.append('    %02d时 %-12s %d' % (h, bar(hd[h], mx, 12), hd[h]))
        ats = Counter()
        for r in conv:
            gm = _gm_for(r['group_code'])
            text_map = _row_mask_map(gm, r['group_code'], r['group_name'])
            t = mask_names(r['text'] or '', text_map) if anonymized else (r['text'] or '')
            if '@' in t:
                for m in AT_RE.findall(t):
                    ats[anon_unknown(m.strip(), gm) if anonymized else m.strip()] += 1
        if ats:
            out.append('- @ 过的人: ' + '、'.join('%s(%d)' % (k, v) for k, v in ats.most_common(10)))
        safe = nm.replace('%', '').replace('_', '')
        if safe:
            gcodes = sorted({r['group_code'] for r in rs})
            q = 'SELECT * FROM %s WHERE ts>=? AND ts<=? AND sender_name<>? AND text LIKE ?' % msg_table
            pp = [t0, t1, nm, '%' + safe + '%']
            if gcodes:
                q += ' AND group_code IN (%s)' % ','.join('?' * len(gcodes))
                pp += gcodes
            be = idx.execute(q, pp).fetchall()
            if be:
                if anonymized:
                    senders = Counter(_disp_name(r['sender_name'] or '', r['group_code']) for r in be)
                else:
                    senders = Counter(r['sender_name'] for r in be)
                out.append('- 被别人 @/提到 **%d 次**，主要来自: %s' % (len(be),
                           '、'.join('%s(%d)' % (k, v)
                                     for k, v in senders.most_common(8))))
        kw_texts = [mask_names(r['text'] or '', _row_mask_map(_gm_for(r['group_code']), r['group_code'], r['group_name']))
                    if anonymized else (r['text'] or '')
                    for r in conv if r['text']]
        kw = keywords(kw_texts, min_count=3, topk=15)
        if kw:
            out.append('- 高频词: ' + ', '.join('%s(%d)' % (k, v) for k, v in kw))
        out.append('')

        out.append('### %s · 逐条原文（正文不截断%s）'
                   % (nm_disp, ('，每条带 %d 条上文' % ctx) if ctx else ''))
        out.append('')
        cache, shown, curday, last_ctx = {}, 0, None, set()
        for r in rs:
            if r['day'] != curday:
                curday = r['day']
                out.append('**%s**' % curday)
                out.append('')
            if ctx:
                code = r['group_code']
                if code not in cache:
                    cache[code] = idx.execute(
                        'SELECT ts, sender_name, text, kind FROM %s WHERE group_code=? AND ts>=? AND ts<=? ORDER BY ts'
                        % msg_table,
                        (code, t0 - 3600, t1)).fetchall()
                arr = cache[code]
                tss = [x['ts'] for x in arr]
                i = bisect.bisect_left(tss, r['ts'])
                cur_ctx = [p for p in arr[max(0, i - ctx):i]
                           if (p['text'] or '').strip() and p['kind'] not in SYS_KINDS]
                for p in cur_ctx:
                    # 连续两条自己的发言，上文大量重叠——只印上一轮没印过的那几条
                    if (p['ts'], p['sender_name']) in last_ctx:
                        continue
                    if anonymized:
                        p_sender = _disp_name(p['sender_name'] or '', code)
                        p_text = _clip(mask_names(p['text'] or '', _row_mask_map(_gm_for(code), code, r['group_name'])), 200)
                    else:
                        p_sender = p['sender_name']
                        p_text = _clip(p['text'], 200)
                    out.append('    ↳ %s %s: %s'
                               % (fmt(p['ts'], '%H:%M'), p_sender, p_text))
                last_ctx = {(p['ts'], p['sender_name']) for p in cur_ctx}
            loc = '' if (len(by) == 1 and not codes) else '[%s] ' % _group_disp(r)
            if (r['text'] or '').strip():
                body = (_clip(mask_names(r['text'] or '', _row_mask_map(_gm_for(r['group_code']), r['group_code'], r['group_name'])))
                        if anonymized else _clip(r['text']))
            else:
                body = '[%s]' % r['kind']
            out.append('%s %s%s: %s' % (fmt(r['ts'], '%m-%d %H:%M'), loc, nm_disp, body))
            shown += 1
            if max_lines and shown >= max_lines:
                out.append('')
                out.append('> 已达 --max-msgs 上限（%d 条），后面的没印；调大 --max-msgs 或收窄窗口。' % max_lines)
                break
        out.append('')

    return {'matched': len(by), 'n': len(rows),
            'names': [{'name': _disp_name(nm, rs[0]['group_code']) if anonymized else nm, 'n': len(rs)}
                      for nm, rs in sorted(by.items(), key=lambda x: -len(x[1]))]}


def build_argument_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""
    ap = argparse.ArgumentParser()
    ap.add_argument('--ask', default=None, help='自然语言提问，例如「某群今天聊某话题了吗」')
    ap.add_argument('--ctx', type=int, default=3, help='--ask / --member 时每条命中前带几条上下文（默认 3；--member 传 0 可关掉）')
    ap.add_argument('--anonymize', action='store_true', help='昵称->代号，并抹掉 QQ 号（外传用）')
    ap.add_argument('--active', action='store_true')
    ap.add_argument('--group', action='append', default=[])
    ap.add_argument('--c2c', action='store_true', help='查询私聊记录（与群聊完全隔离，需先 ntqq_build.py --include-c2c）')
    ap.add_argument('--contact', action='append', default=[], help='指定私聊联系人 QQ 号或昵称片段（自动开启 --c2c）')
    ap.add_argument('--search', default=None)
    ap.add_argument('--member', default=None,
                    help='某位群友的昵称（默认子串匹配）。输出「概览 + 逐条原文」，正文不截断；'
                         '配合 --group 限定群、--exact 精确匹配、--days/--since 限定窗口')
    ap.add_argument('--exact', action='store_true', help='--member 时要求昵称完全相等')
    ap.add_argument('--all-matches', action='store_true',
                    help='--member 命中多个昵称时全部展开（默认只展开条数最多的前 5 个）')
    ap.add_argument('--list-groups', action='store_true')
    ap.add_argument('--since'); ap.add_argument('--until')
    ap.add_argument('--hours', type=float); ap.add_argument('--days', type=float)
    ap.add_argument('--max-msgs', type=int, default=None,
                    help='最多印多少条（群报告默认 150；--member 模式默认为不限，只在显式指定时才截断）')
    ap.add_argument('--max-chars', type=int, default=200000,
                    help='整份报告的全局字符上限（不是每行！）。超出即把整篇从尾巴截断并附一行标记；默认 %(default)s。')
    ap.add_argument('--min-conv', type=int, default=1)
    ap.add_argument('--show-media', action='store_true', help='正文里也列出图片/表情/语音')
    ap.add_argument('--brief', action='store_true', help='每群只输出最近的原文，适合多群速览')
    ap.add_argument('--out', default=None, help='把报告写入文件（默认同时生成同名 .html 交互式可视化简报）')
    ap.add_argument('--html', default=None, help='把交互式可视化简报写入指定 HTML 路径')
    ap.add_argument('--no-html', action='store_true', help='传 --out 时不自动生成同名 .html 可视化简报')
    ap.add_argument('--json', default=None)
    ap.add_argument('--class-mode', action='store_true', help='班群模式：重点速览 + 不限篇幅逐条')
    ap.add_argument('--no-focus', action='store_true', help='不输出重点速览')
    ap.add_argument('--media-list', default=None, help='把窗口内图片候选写成 TSV')
    ap.add_argument('--no-group-state', action='store_true',
                    help='不在报告里输出「群变更」（新入群/退群/改名）段落')
    ap.add_argument('--links', action='store_true', help='在报告中提取并输出「群内资源与链接合辑」')
    ap.add_argument('--actions', action='store_true', help='在报告中提取并输出「待办事项与决议雷达」')
    ap.add_argument('--export', choices=['obsidian'], default=None, help='导出格式规范，例如 obsidian')
    ap.add_argument('--obsidian-vault', default=None, help='指定导出到 Obsidian 库的目录路径')
    ap.add_argument('--social', action='store_true', help='分析并输出「群聊社交互动网络分析」')
    ap.add_argument('--wrapped', action='store_true', help='生成「群聊时光机 / 回忆录」')
    ap.add_argument('--structured', action='store_true', default=False,
                    help='采用模块 5 规范：4 大标准化板块（热点/资源/金句/微画像）与 [Ref: #seq] 溯源锚点')
    ap.add_argument('--verbose', action='store_true', help='显示调试日志')
    return ap


def resolve_report_time_window(a: argparse.Namespace, now: int) -> Tuple[int, int, int]:
    """解析报告时间窗口 (t0, t1, span)。"""
    if a.since:
        t0 = parse_when(a.since)
    elif a.hours is not None:
        t0 = now - int(max(0.0, a.hours) * 3600)
    elif a.days is not None:
        t0 = now - int(max(0.0, a.days) * 86400)
    else:
        t0 = now - 6 * 3600
    t1 = parse_when(a.until) if a.until else now
    span = max(60, t1 - t0)
    return t0, t1, span


def handle_list_groups(idx: sqlite3.Connection, grp_table: str,
                       anonymize: bool = False, is_c2c: bool = False) -> None:
    """输出群组或联系人列表。"""
    grp_table = validate_sql_ident(grp_table)
    rows = idx.execute('SELECT * FROM "%s" ORDER BY n DESC' % grp_table).fetchall()
    if anonymize:
        _assign_group_labels([g['group_code'] for g in rows], is_c2c=is_c2c)
        for g in rows:
            print('%s  %-30s %6d 条  %s ~ %s' % (code_label(g['group_code']), '（已脱敏）', g['n'],
                  fmt(g['first_ts'], '%m-%d %H:%M'), fmt(g['last_ts'], '%m-%d %H:%M')))
        return
    for g in rows:
        print('%s  %-30s %6d 条  %s ~ %s' % (g['group_code'], (g['group_name'] or '-')[:30], g['n'],
              fmt(g['first_ts'], '%m-%d %H:%M'), fmt(g['last_ts'], '%m-%d %H:%M')))


def _sanitize_row_dict(r, anon_map, is_anon):
    d = row_to_dict(r)
    if not is_anon:
        return d
    code = d.get('group_code')
    gm = anon_map.get(code, {})
    sname = d.get('sender_name') or ''
    if sname:
        d['sender_name'] = anon_unknown(sname, gm)
    txt = d.get('text') or ''
    if txt:
        d['text'] = mask_names(txt, _row_mask_map(gm, code, d.get('group_name')))
    d['group_name'] = code_label(code) if code in ANON_LABELS else '会话'
    d['sender_qq'] = ''
    d['sender_uid'] = ''
    return d


def run_report(a: argparse.Namespace) -> Optional[dict]:
    """主报表执行与分发引擎。"""
    if a.verbose:
        set_log_level(True)
    if a.contact:
        a.c2c = True
        a.group.extend(a.contact)
    msgs_given = a.max_msgs is not None
    if a.max_msgs is None:
        a.max_msgs = 150

    md_out = a.out
    html_out = a.html
    if a.out and a.out.lower().endswith(('.html', '.htm')):
        if not a.no_html:
            html_out = a.html or a.out
        md_out = None
    elif a.out and not a.no_html and not html_out:
        html_out = os.path.splitext(a.out)[0] + '.html'

    msg_table = validate_sql_ident('c2c_messages' if a.c2c else 'messages')
    grp_table = validate_sql_ident('c2c_groups' if a.c2c else 'groups')

    with contextlib.closing(open_index()) as idx:
        idx.row_factory = sqlite3.Row
        return _run_report_with_idx(a, idx, msg_table, grp_table, msgs_given, md_out, html_out)


def _run_report_with_idx(a: argparse.Namespace, idx: sqlite3.Connection, msg_table: str, grp_table: str,
                         msgs_given: bool, md_out: Optional[str], html_out: Optional[str]) -> Optional[dict]:
    ANON_LABELS.clear()
    _ANON_EXTRA.clear()
    _ANON_CTR[0] = 0

    def meta(k, d='0'):
        r = idx.execute('SELECT value FROM meta WHERE key=?', (k,)).fetchone()
        return r[0] if r else d

    cutoff = int(meta('cutoff_ts') or 0)
    built = int(meta('built_at') or 0)
    scan_rows = meta('scan_rows'); errs = meta('read_errors')
    src_mode = meta('source_mode', '')
    bad_days = json.loads(meta('bad_days', '[]') or '[]')

    if a.list_groups:
        handle_list_groups(idx, grp_table, anonymize=a.anonymize, is_c2c=a.c2c)
        return None

    now = now_ts()
    t0, t1, span = resolve_report_time_window(a, now)

    out: List[str] = []
    state_lines: List[str] = []
    if not a.no_group_state and not a.c2c:
        def _state_group(r):
            if a.anonymize:
                return '某群(【群号】)'
            return '%s(%s)' % (r.get('name') or '?', r['code'])

        try:
            import ntqq_group_state as GS
            sres = GS.scan()
            if not sres.get('ok'):
                state_lines.append('> ⚠ 群变更未生效：%s'
                                   % ('（详情已隐藏）' if a.anonymize else sres.get('reason')))
            else:
                if sres.get('suspect_snapshot'):
                    state_lines.append('> ⚠ 本次读到的群数异常偏少，已挂起退群判定（疑似 group_info.db 未读出）')
                if sres['new']:
                    state_lines.append('> 🆕 **新入群 %d 个**：%s'
                                       % (len(sres['new']),
                                          '、'.join(_state_group(r) for r in sres['new'][:10])))
                if sres['returned']:
                    state_lines.append('> ↩ 退群后又回来 %d 个：%s'
                                       % (len(sres['returned']),
                                          '、'.join(_state_group(r) for r in sres['returned'][:10])))
                if sres['left']:
                    state_lines.append('> 🚪 本次判定已退群 %d 个：%s'
                                       % (len(sres['left']),
                                          '、'.join(_state_group(r) for r in sres['left'][:10])))
                if sres['renamed']:
                    if a.anonymize:
                        renamed_txt = '、'.join('某群→某群' for _c, _a, _b in sres['renamed'][:6])
                    else:
                        renamed_txt = '、'.join('%s→%s' % (a_, b_) for _c, a_, b_ in sres['renamed'][:6])
                    state_lines.append('> ✏ 群名变更 %d 个：%s'
                                       % (len(sres['renamed']), renamed_txt))
        except Exception as e:
            state_lines.append('> ⚠ 群变更读取失败' + ('' if a.anonymize else '：%r' % e))

    if not a.no_group_state and not a.c2c:
        for ln in state_lines:
            out.append(ln)
        if state_lines:
            out.append('')

    src_mode_label = {'sql': '全盘解密（默认/快）', 'stream': '按需解密（备选/慢）', 'snap': '一致快照'}.get(src_mode, src_mode or '未记录')
    member_display = ('目标群友' if a.anonymize else a.member) if a.member else None
    if a.member:
        out.append('# QQ 群友发言专报 · %s' % member_display)
    else:
        out.append('# QQ 私聊报告' if a.c2c else '# QQ 群聊报告')
    out.append('')

    if bad_days and not a.c2c:
        out.append('> ⚠ **数据缺口**：以下日期解密读取受损，可能遗漏消息：%s'
                   % ', '.join(d.replace('group_msg_', '') for d in bad_days))
        out.append('>   （可能是这几天 QQ 写入非常活跃。其余日期完整。）')
        out.append('')

    if not a.member:
        out.append('- 报告窗口：`%s ~ %s`（共 %s）' % (fmt(t0, '%Y-%m-%d %H:%M'), fmt(t1, '%Y-%m-%d %H:%M'),
                                                ('%g 小时' % (span / 3600)) if span < 86400 else ('%g 天' % (span / 86400))))
        cutoff_warn = ''
        if cutoff and (t1 - cutoff) > 300:
            cutoff_warn = '  ⚠ **数据截止比窗口早 %d 分钟**（WAL 尚未落盘，最新一小段可能未进入索引）' % ((t1 - cutoff) // 60)
        out.append('- 数据截止：`%s`（索引构建于 `%s`）%s' % (fmt(cutoff, '%Y-%m-%d %H:%M') if cutoff else '未知',
                                                    fmt(built, '%m-%d %H:%M') if built else '未知',
                                                    cutoff_warn))
        out.append('- 数据来源：`%s`（扫描 %s 行%s）' % (src_mode_label, scan_rows,
                                                ('，跳过 %s 损坏行' % errs) if int(errs or 0) else ''))

    result = {'t0': t0, 't1': t1, 'groups': [], 'cutoff_ts': cutoff, 'built_at': built}
    html_mode = 'digest'
    html_extra = {}
    prepared = []
    allrows = []
    ANON = {}

    win_str = '%s ~ %s' % (fmt(t0, '%Y-%m-%d %H:%M'), fmt(t1, '%Y-%m-%d %H:%M'))
    cut_str = fmt(cutoff, '%Y-%m-%d %H:%M') if cutoff else '未知'
    meta_info = {
        'title': ('QQ 私聊报告' if a.c2c else 'QQ 群聊报告') if not a.member else ('QQ 群友发言专报 · %s' % member_display),
        'window_text': win_str,
        'window_str': win_str,
        'span_text': ('%g 小时' % (span / 3600)) if span < 86400 else ('%g 天' % (span / 86400)),
        'cutoff_text': cut_str,
        'cutoff_str': cut_str,
        'built_text': fmt(built, '%m-%d %H:%M') if built else '未知',
        'src_mode': src_mode_label,
        'scan_rows': scan_rows,
        'read_errors': errs,
        'is_c2c': bool(a.c2c),
        'anonymized': bool(a.anonymize),
        'class_mode': bool(a.class_mode),
        'bad_days': bad_days,
        'state_lines': [(scrub(ln.lstrip('> ').strip()) if a.anonymize else ln.lstrip('> ').strip()) for ln in state_lines],
    }

    if a.ask:
        a_t0, label = parse_time_hint(a.ask, a.days if a.days is not None else 7)
        if a.hours is not None:
            a_t0 = now - int(max(0.0, a.hours) * 3600); label = '近 %g 小时' % a.hours
        if a.days is not None:
            a_t0 = now - int(max(0.0, a.days) * 86400); label = '近 %g 天' % a.days
        cand = resolve_group(idx, a.ask, grp_table=grp_table)
        gcodes = None; gdesc = '全部私聊' if a.c2c else '全部群'
        if a.group:
            picked = []
            for s in a.group:
                for r in idx.execute('SELECT group_code, group_name FROM "%s"' % grp_table):
                    if str(r[0]) == s or (r[1] and s in r[1]):
                        picked.append(r[0])
            if picked:
                gcodes = list(dict.fromkeys(picked))
                gdesc = '、'.join(str(c) for c in gcodes)
        elif cand:
            gcodes = [c for c, _ in cand[:2]]
            gdesc = '、'.join(n or str(c) for c, n in cand[:2])

        ask_limit = a.max_msgs if msgs_given else 40
        kws, known, scored, _dropped, _n_total, raw_ask_rows = ask(
            idx, a.ask, a_t0, t1, group_codes=gcodes, limit=ask_limit,
            msg_table=msg_table, grp_table=grp_table
        )
        ctx_n = max(0, int(getattr(a, 'ctx', 3) or 0))
        ask_anon = build_anon(idx, set(gcodes or []), msg_table=msg_table) if a.anonymize else {}
        if a.anonymize:
            _assign_group_labels(gcodes or ask_anon.keys(), a.c2c, sort=True)
        hits = []
        for _score, _cnt, _ts, r, _hit_kws, row_idx in scored[:ask_limit]:
            gc = r['group_code']
            before = []
            after = []
            if ctx_n > 0:
                b_i = row_idx - 1
                while b_i >= 0 and len(before) < ctx_n and raw_ask_rows[b_i]['group_code'] == gc:
                    if (raw_ask_rows[b_i]['text'] or '').strip():
                        before.append(raw_ask_rows[b_i])
                    b_i -= 1
                before.reverse()
                a_i = row_idx + 1
                while a_i < len(raw_ask_rows) and len(after) < ctx_n and raw_ask_rows[a_i]['group_code'] == gc:
                    if (raw_ask_rows[a_i]['text'] or '').strip():
                        after.append(raw_ask_rows[a_i])
                    a_i += 1
            r_d = _sanitize_row_dict(r, ask_anon, a.anonymize)
            r_d['before'] = [_sanitize_row_dict(x, ask_anon, a.anonymize) for x in before]
            r_d['after'] = [_sanitize_row_dict(x, ask_anon, a.anonymize) for x in after]
            hits.append(r_d)

        html_mode = 'ask'
        if a.anonymize:
            if gcodes:
                gdesc_disp = '、'.join(code_label(c) if c in ANON_LABELS else '会话' for c in gcodes)
            else:
                gdesc_disp = '全部私聊' if a.c2c else '全部群'
            ctx_map = _context_mask_map(idx, grp_table, ask_anon, a.c2c)
            q_disp = mask_names(a.ask, ctx_map)
            q_clean = q_disp
        else:
            gdesc_disp = gdesc
            q_disp = a.ask
            q_clean = ' / '.join(kws[:10]) if kws else a.ask

        def _hit_group(r):
            if a.anonymize:
                return code_label(r['group_code']) if r['group_code'] in ANON_LABELS else '会话'
            return r.get('group_name') or str(r.get('group_code'))

        out.append('## 提问: %s' % q_disp)
        out.append('- 解析范围: `%s` (%s)' % (gdesc_disp, label))
        out.append('- 关键词: `%s`' % q_clean)
        out.append('- 命中消息: **%d 条**' % len(hits))
        out.append('')
        if not hits:
            out.append('> 没有找到相关记录。你可以尝试：')
            out.append('> - 换用更简短的关键词，比如用「报销」替代「怎么报销发票」；')
            out.append('> - 用 `--group <群号/群名>` 指定要查的群；')
            out.append('> - 用 `--days 30` 放大时间范围。')
        else:
            byg = Counter(_hit_group(r) for r in hits)
            out.append('- 分布: ' + ', '.join('%s(%d)' % (k, v) for k, v in byg.most_common(5)))
            out.append('')
            ask_items = []
            for r in hits:
                g_disp = _hit_group(r)
                out.append('### [%s] %s %s' % (g_disp, fmt(r['ts'], '%m-%d %H:%M'), r.get('sender_name') or '未知'))
                for br in r['before']:
                    out.append('  - *%s %s: %s*' % (fmt(br['ts'], '%H:%M'), br.get('sender_name') or '未知', (br.get('text') or '')[:120]))
                out.append('  **%s**' % (r.get('text') or ''))
                for ar in r['after']:
                    out.append('  - *%s %s: %s*' % (fmt(ar['ts'], '%H:%M'), ar.get('sender_name') or '未知', (ar.get('text') or '')[:120]))
                out.append('')
                ask_items.append({
                    'time': fmt(r['ts'], '%m-%d %H:%M'),
                    'group': g_disp,
                    'sender': r.get('sender_name') or '未知',
                    'text': r.get('text') or '',
                    'before': [{'time': fmt(x['ts'], '%H:%M'), 'sender': x.get('sender_name') or '未知', 'text': (x.get('text') or '')[:120]} for x in r['before']],
                    'after': [{'time': fmt(x['ts'], '%H:%M'), 'sender': x.get('sender_name') or '未知', 'text': (x.get('text') or '')[:120]} for x in r['after']],
                })
            html_extra = {
                'query': q_disp,
                'scope': gdesc_disp,
                'time_label': label,
                'matched_count': len(hits),
                'summary_cards': [
                    {'label': '提问内容', 'value': q_disp[:18] + ('...' if len(q_disp) > 18 else ''), 'sub': q_clean},
                    {'label': '检索范围', 'value': gdesc_disp[:16] + ('...' if len(gdesc_disp) > 16 else ''), 'sub': label},
                    {'label': '命中消息', 'value': '%d 条' % len(hits), 'sub': '涉及 %d 个会话' % len(byg)},
                ],
                'items': ask_items,
            }

        result['ask'] = {'q': q_disp, 'scope': gdesc_disp, 'label': label, 'n': len(hits)}
        text = '\n'.join(out)
        if a.anonymize:
            text = scrub(text)
        if md_out:
            with open(md_out, 'w', encoding='utf-8') as f:
                f.write(text)
            log('[out] %s (%d 字符)' % (md_out, len(text)))
        elif not html_out:
            print(text)

        if html_out:
            try:
                from ntqq_html import build_generic_payload, render_html_report
                p = build_generic_payload('ask', meta_info, text, extra=html_extra)
                html_str = render_html_report(p)
                with open(html_out, 'w', encoding='utf-8') as f:
                    f.write(html_str)
                log('[html] %s (%.1f KB)' % (html_out, len(html_str.encode('utf-8')) / 1024.0))
            except Exception as e:
                log_warn('[html] 生成提问可视化简报失败: %r' % e)
        return result

    if a.media_list:
        p = a.media_list
        media_rows = idx.execute(
            'SELECT msg_id, ts, day, group_code, group_name, sender_name, declared_size, md5, host, path '
            'FROM media WHERE ts>=? AND ts<=? ORDER BY ts', (t0, t1)
        ).fetchall()
        media_anon = {}
        if a.anonymize:
            media_anon = build_anon(idx, {r['group_code'] for r in media_rows}, msg_table=msg_table)
            _assign_group_labels({r['group_code'] for r in media_rows}, a.c2c, sort=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write('msg_id\tts\tday\tgroup_code\tgroup_name\tsender_name\tdeclared_size\tmd5\thost\tpath\n')
            for r in media_rows:
                vals = {k: r[k] for k in (
                    'msg_id', 'ts', 'day', 'group_code', 'group_name', 'sender_name', 'declared_size', 'md5', 'host', 'path'
                )}
                if a.anonymize:
                    code = r['group_code']
                    gm = media_anon.get(code, {})
                    label = code_label(code) if code in ANON_LABELS else '会话'
                    vals['group_code'] = label
                    vals['group_name'] = label
                    vals['sender_name'] = anon_unknown(r['sender_name'] or '', gm)
                f.write('\t'.join(str(vals[k] or '') for k in (
                    'msg_id', 'ts', 'day', 'group_code', 'group_name', 'sender_name', 'declared_size', 'md5', 'host', 'path'
                )) + '\n')
        log('[media] 候选写入 %s' % p)

    cfg_class_groups = set()
    try:
        with open(os.path.join(APP, 'config.json'), encoding='utf-8') as fh:
            cfg_class_groups = set(int(x) for x in json.load(fh).get('class_groups', []) if str(x).isdigit())
    except Exception:
        cfg_class_groups = set()

    if a.search:
        html_mode = 'search'
        rows = search_messages(idx, a.search, t0, t1, msg_table=msg_table)
        s_anon = build_anon(idx, {r['group_code'] for r in rows}, msg_table=msg_table) if a.anonymize else {}
        if a.anonymize:
            _assign_group_labels({r['group_code'] for r in rows}, a.c2c, sort=True)
            q_disp = mask_names(a.search, _context_mask_map(idx, grp_table, s_anon, a.c2c))
        else:
            q_disp = a.search
        conv = [r for r in rows if r['kind'] not in SYS_KINDS]
        out.append('## 关键词: %r （共 %d 条，有效对话 %d 条）' % (q_disp, len(rows), len(conv)))
        out.append('')
        names = {r['group_code']: (code_label(r['group_code']) if a.anonymize else r['group_name']) for r in rows}
        byg = Counter(r['group_code'] for r in rows)
        out.append('- 分布: ' + ', '.join('%s(%s)=%d' % (names.get(c) or '-', code_label(c), v) for c, v in byg.most_common(20)))
        out.append('')
        s_items = []
        for r in rows[:a.max_msgs]:
            rd = _sanitize_row_dict(r, s_anon, a.anonymize)
            g_disp = names.get(r['group_code']) or code_label(r['group_code'])
            out.append('%s [%s] %s: %s' % (fmt(rd['ts'], '%m-%d %H:%M'), g_disp,
                                           rd.get('sender_name') or '未知', (rd.get('text') or '')[:200]))
            s_items.append({
                'time': fmt(rd['ts'], '%m-%d %H:%M'),
                'sender': '%s [%s]' % (rd.get('sender_name') or '未知', g_disp),
                'kind': rd.get('kind') or 'text',
                'text': (rd.get('text') or '')[:360],
                'is_notice': False,
            })
        result['n'] = len(rows)
        html_extra = {
            'summary_cards': [
                {'label': '检索关键词', 'value': q_disp, 'sub': 'FTS5 全文 + 子串匹配'},
                {'label': '命中消息数', 'value': '%d 条' % len(rows), 'sub': '其中有效对话 %d 条' % len(conv)},
                {'label': '涉及群聊数', 'value': '%d 个' % len(byg), 'sub': ''},
            ],
            'items': s_items,
        }
    elif a.member:
        html_mode = 'member'
        member_anon = {}
        if a.anonymize:
            member_anon = build_anon(idx, None, msg_table=msg_table)
            _assign_group_labels(member_anon.keys(), a.c2c, sort=True)
        mres = member_report(idx, out, a.member, t0, t1,
                             group_spec=a.group, exact=a.exact, ctx=a.ctx,
                             max_lines=(a.max_msgs if msgs_given else 0),
                             all_matches=a.all_matches,
                             msg_table=msg_table, grp_table=grp_table,
                             anon_map=member_anon, anonymized=a.anonymize)
        result['member'] = mres
        html_extra = {
            'summary_cards': [
                {'label': '目标群友', 'value': member_display, 'sub': '精确匹配' if a.exact else '昵称子串匹配'},
                {'label': '命中昵称数', 'value': '%d 个' % mres.get('matched', 0), 'sub': ''},
                {'label': '累计发言量', 'value': '%d 条' % mres.get('n', 0), 'sub': ''},
            ],
            'items': [],
        }
    else:
        if a.class_mode and not a.c2c:
            cg = sorted(cfg_class_groups)
            if not a.group and cg:
                a.group = [str(x) for x in cg]
        if a.group:
            allg = idx.execute('SELECT group_code, group_name FROM "%s" ORDER BY group_code' % grp_table).fetchall()
            targets = []
            for s in a.group:
                s = s.strip()
                for r in allg:
                    if str(r['group_code']) == s or (r['group_name'] and s in r['group_name']) or s in str(r['group_code']):
                        if (r['group_code'], r['group_name']) not in targets:
                            targets.append((r['group_code'], r['group_name']))
            if not targets:
                log('未找到匹配的对象（--list-groups 可查看全部）')
                return None
        else:
            targets = [(r['group_code'], r['group_name']) for r in idx.execute(
                'SELECT group_code, group_name FROM "%s" WHERE last_ts>=? ORDER BY n DESC' % grp_table, (t0,))]

        ANON = build_anon(idx, set(c for c, _ in targets), msg_table=msg_table) if a.anonymize else {}
        if a.anonymize:
            _assign_group_labels([c for c, _ in targets], a.c2c, sort=False)

        for code, name in targets:
            rows = idx.execute('SELECT * FROM "%s" WHERE group_code=? AND ts>=? AND ts<=? ORDER BY ts' % msg_table,
                               (code, t0, t1)).fetchall()
            if not rows:
                continue
            nconv = sum(1 for r in rows if r['kind'] not in SYS_KINDS)
            if nconv < a.min_conv:
                continue
            prev = idx.execute('SELECT COUNT(*) FROM "%s" WHERE group_code=? AND ts>=? AND ts<?' % msg_table,
                               (code, t0 - span, t0)).fetchone()[0]
            prepared.append((nconv, len(rows), code, name, rows, prev))
        prepared.sort(key=lambda x: -x[0])
        cur_total = sum(x[1] for x in prepared)
        prev_total = sum(x[5] or 0 for x in prepared)
        meta_info['cur_n'] = cur_total
        meta_info['prev_n'] = prev_total
        meta_info['delta'] = cur_total - prev_total

        out.append('- 发生真实对话的%s **%d 个**' % ('联系人' if a.c2c else '群', len(prepared)))
        out.append('')
        if prepared:
            out.append('| %s | 有效对话 | 总消息 | 人数 | 最后一条 |' % ('联系人' if a.c2c else '群'))
            out.append('|---|---|---|---|---|')
            for nconv, ntot, code, name, rows, _ in prepared:
                np = len(set(r['sender_name'] for r in rows if r['sender_name'] not in ('系统', '未知')))
                disp_name = code_label(code) if a.anonymize else (name or '-')
                out.append('| %s (%s) | %d | %d | %d | %s |' % (disp_name, code_label(code), nconv, ntot, np,
                                                           fmt(max(r['ts'] for r in rows), '%m-%d %H:%M')))
            out.append('')
        if not a.no_focus and not a.c2c:
            for _, _, _, _, rows, _ in prepared:
                allrows.extend(rows)
            fb = focus_block(allrows, top=(60 if a.class_mode else 25),
                             anon=ANON if a.anonymize else None)
            if fb:
                out.append(fb)
                if a.class_mode:
                    out.append('> （上表只收录重要通知 / 转发 >= 2条的消息群组）')
                    out.append('')

        def _render_single_group(item):
            nconv, ntot, code, name, rows, prev = item
            disp_name = code_label(code) if a.anonymize else name
            if getattr(a, 'structured', False):
                from ntqq_segmenter import ConversationSegmenter
                from ntqq_report_schema import build_structured_report, render_markdown
                dict_rows = [_sanitize_row_dict(r, ANON, a.anonymize) for r in rows]
                segmenter = ConversationSegmenter()
                clusters = segmenter.segment_messages(dict_rows)
                rep = build_structured_report(dict_rows, clusters, disp_name or f"群_{code}", code)
                txt = render_markdown(rep)
                extra = clusters
            else:
                txt, _ = block(code, disp_name, rows, a.max_msgs, a.show_media, prev, a.brief,
                               anon=ANON.get(code) if a.anonymize else None)
                extra = None
            g_meta = {
                'code': code_label(code) if a.anonymize else code,
                'name': disp_name,
                'conv': nconv,
                'n': ntot,
                'first': min(r['ts'] for r in rows),
                'last': max(r['ts'] for r in rows),
            }
            return (txt, g_meta, extra)

        if len(prepared) > 1:
            from concurrent.futures import ThreadPoolExecutor
            workers = min(8, os.cpu_count() or 4)
            with ThreadPoolExecutor(max_workers=workers) as executor:
                rendered_groups = list(executor.map(_render_single_group, prepared))
        else:
            rendered_groups = [_render_single_group(item) for item in prepared]

        for txt, g_meta, extra in rendered_groups:
            out.append(txt)
            result['groups'].append(g_meta)
            if extra is not None and getattr(a, 'structured', False):
                try:
                    from ntqq_summary_tree import build_and_save_micro_digests
                    build_and_save_micro_digests(idx, extra)
                except Exception as e:
                    log_debug('保存 micro_digests 异常: %s' % e)

        sanitized_all = [_sanitize_row_dict(r, ANON, a.anonymize) for item in prepared for r in item[4]]

        inc_links = getattr(a, 'links', False) or getattr(a, 'brief', False)
        if inc_links:
            from ntqq_links import extract_links_and_resources, format_links_markdown
            links_extracted = extract_links_and_resources(sanitized_all)
            if links_extracted:
                out.append(format_links_markdown(links_extracted))

        inc_actions = getattr(a, 'actions', False) or getattr(a, 'class_mode', False) or getattr(a, 'brief', False)
        if inc_actions:
            from ntqq_action_items import extract_action_items_and_decisions, format_action_items_markdown
            act_data = extract_action_items_and_decisions(sanitized_all)
            if act_data.get('actions') or act_data.get('decisions'):
                out.append(format_action_items_markdown(act_data))

        inc_social = getattr(a, 'social', False) or getattr(a, 'brief', False)
        if inc_social:
            from ntqq_social import build_social_graph, format_social_graph_markdown
            soc_graph = build_social_graph(sanitized_all)
            if soc_graph.get('nodes'):
                out.append(format_social_graph_markdown(soc_graph))

        if getattr(a, 'wrapped', False):
            from ntqq_wrapped import build_chat_wrapped, format_wrapped_markdown
            p_name = '群聊时光机'
            wrapped_data = build_chat_wrapped(sanitized_all, period_name=p_name)
            out.append(format_wrapped_markdown(wrapped_data))
            if html_out:
                html_mode = 'wrapped'
                html_extra = wrapped_data

    text = '\n'.join(out)
    if a.anonymize:
        text = scrub(text)
    if len(text) > a.max_chars:
        text = text[:a.max_chars] + '\n\n...[已按 --max-chars 截断]\n'
    if md_out:
        with open(md_out, 'w', encoding='utf-8') as f:
            f.write(text)
        log('[out] %s (%d 字符, %d 行)' % (md_out, len(text), text.count('\n')))
    elif not html_out:
        print(text)

    if html_out:
        try:
            from ntqq_html import build_digest_payload, build_generic_payload, render_html_report
            if html_mode == 'digest':
                payload = build_digest_payload(
                    meta_info=meta_info,
                    prepared=prepared,
                    focus_rows=allrows,
                    fmt_fn=fmt,
                    kw_fn=keywords,
                    anon_map=ANON,
                    anon_unknown_fn=anon_unknown,
                    mask_names_fn=mask_names,
                    code_label_fn=code_label,
                    scrub_fn=scrub,
                    class_groups=cfg_class_groups,
                    max_msgs=a.max_msgs,
                    show_media=a.show_media,
                    brief=a.brief,
                    markdown_text=text,
                )
            else:
                payload = build_generic_payload(html_mode, meta_info, text, extra=html_extra)
            html_str = render_html_report(payload)
            with open(html_out, 'w', encoding='utf-8') as f:
                f.write(html_str)
            log('[html] %s (%.1f KB)' % (html_out, len(html_str.encode('utf-8')) / 1024.0))

            if allrows and not getattr(a, 'wrapped', False):
                try:
                    from ntqq_wrapped import build_chat_wrapped, render_wrapped_html
                    wrapped_path = html_out.replace('简报', 'Wrapped') if '简报' in html_out else (os.path.splitext(html_out)[0] + '_wrapped.html')
                    w_title = meta_info.get('window_str') or '本期简报'
                    w_rows = [_sanitize_row_dict(r, ANON, a.anonymize) for r in allrows]
                    w_data = build_chat_wrapped(w_rows, period_name=w_title)
                    w_html = render_wrapped_html(w_data)
                    with open(wrapped_path, 'w', encoding='utf-8') as wf:
                        wf.write(w_html)
                    log('[wrapped] 伴生全屏回顾报告已生成: %s' % wrapped_path)
                except Exception as ex:
                    log_debug('[wrapped] 伴生生成跳过: %s' % ex)
        except Exception as e:
            log_warn('[html] 生成可视化 HTML 简报失败: %r' % e)

    if getattr(a, 'export', None) == 'obsidian' or getattr(a, 'obsidian_vault', None):
        try:
            from ntqq_obsidian import export_to_obsidian
            from ntqq_links import extract_links_and_resources
            from ntqq_action_items import extract_action_items_and_decisions
            vault_dir = a.obsidian_vault or os.path.join(OUTPUT, 'obsidian')
            for nconv, ntot, code, name, rows, _ in prepared:
                obs_rows = [_sanitize_row_dict(r, ANON, a.anonymize) for r in rows]
                disp_name = code_label(code) if a.anonymize else (name or str(code))
                disp_id = str(code_label(code)) if a.anonymize else str(code)
                conv = [r for r in obs_rows if r.get('kind') not in SYS_KINDS]
                ts_list = [r['ts'] for r in obs_rows]
                first_ts = min(ts_list) if ts_list else 0
                last_ts = max(ts_list) if ts_list else 0
                kws = [w for w, _ in keywords([r.get('text') for r in conv if r.get('text')], min_count=2, topk=10)]
                act_res = extract_action_items_and_decisions(obs_rows)
                links_res = extract_links_and_resources(obs_rows)
                dialogues = [
                    {
                        'sender': r.get('sender_name') or '群友',
                        'time': fmt(r['ts'], '%H:%M'),
                        'text': r.get('text') or ''
                    }
                    for r in conv[:30]
                ]
                obs_payload = {
                    'title': f'QQ群聊简报 - {disp_name}',
                    'group_id': disp_id,
                    'group_name': disp_name,
                    'date_str': fmt(last_ts, '%Y-%m-%d') if last_ts else '',
                    'period_str': f"{fmt(first_ts, '%m-%d %H:%M')} ~ {fmt(last_ts, '%m-%d %H:%M')}" if first_ts else '',
                    'total_messages': len(obs_rows),
                    'active_members': len(set(r.get('sender_name') for r in conv if r.get('sender_name'))),
                    'summary': f'统计时段内共收到 {len(obs_rows)} 条消息，产生 {len(conv)} 条有效对话。',
                    'keywords': kws,
                    'actions': act_res.get('actions', []),
                    'decisions': act_res.get('decisions', []),
                    'dialogues': dialogues,
                    'links': links_res,
                }
                exported_path = export_to_obsidian(obs_payload, vault_dir)
                log(f'[obsidian] 导出 Obsidian 笔记: {exported_path}')
        except Exception as e:
            log_warn(f'[obsidian] 导出异常: {e}')

    if a.json:
        result['text'] = text
        if html_out:
            result['html'] = html_out
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

    return result


def main():
    ap = build_argument_parser()
    a = ap.parse_args()
    run_report(a)


def generate_structured_digest(group_code: int, rows: Optional[List[Dict[str, Any]]] = None, group_name: str = "") -> str:
    """生成单群的模块 5 标准化 4 大板块可溯源报告 Markdown。"""
    from ntqq_segmenter import ConversationSegmenter
    from ntqq_report_schema import build_structured_report, render_markdown
    segmenter = ConversationSegmenter()
    clusters = segmenter.segment_messages(rows or [])
    rep = build_structured_report(rows or [], clusters, group_name or f"群_{group_code}", group_code)
    return render_markdown(rep)


if __name__ == '__main__':
    main()
