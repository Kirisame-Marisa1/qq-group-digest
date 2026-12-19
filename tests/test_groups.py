#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""群变更登记行为夹具：8 个场景、19 条断言。

所有场景都在临时目录里自造 group_info.db，并把 ntqq_group_state 的
PLAIN/RUN/REGISTRY/SNAPSHOT 常量临时指过去，不触碰真实登记表与快照。
"""
import contextlib
import json
import os
import sqlite3
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'scripts'))

import ntqq_group_state as GS  # noqa: E402

_CHECK_COUNT = 0
_SCENARIO_COUNT = 0


def check(cond, msg):
    global _CHECK_COUNT
    _CHECK_COUNT += 1
    if not cond:
        raise AssertionError(msg)


def write_group_db(env, group_list, group_detail=None):
    """重写临时 plain/group_info.db 的 group_list / group_detail_info_ver1 两张表。"""
    con = sqlite3.connect(env['db'])
    try:
        con.execute('DROP TABLE IF EXISTS "group_list"')
        con.execute('DROP TABLE IF EXISTS "group_detail_info_ver1"')
        con.execute('CREATE TABLE "group_list" ("60001" INTEGER, "60007" TEXT)')
        con.execute('CREATE TABLE "group_detail_info_ver1" ("60001" INTEGER, "60007" TEXT)')
        con.executemany(
            'INSERT INTO "group_list" ("60001","60007") VALUES (?,?)',
            list(group_list.items()))
        con.executemany(
            'INSERT INTO "group_detail_info_ver1" ("60001","60007") VALUES (?,?)',
            list((group_detail or {}).items()))
        con.commit()
    finally:
        con.close()


@contextlib.contextmanager
def temp_env():
    """把 GS 的路径常量指向独立临时目录，结束后恢复原值。"""
    names = ('PLAIN', 'RUN', 'REGISTRY', 'SNAPSHOT', 'ensure_dirs')
    old = {name: getattr(GS, name) for name in names}
    with tempfile.TemporaryDirectory(prefix='qq_group_state_') as tmp:
        plain = os.path.join(tmp, 'plain')
        run = os.path.join(tmp, 'run')
        os.makedirs(plain)
        os.makedirs(run)
        GS.PLAIN = plain
        GS.RUN = run
        GS.REGISTRY = os.path.join(run, 'group_registry.json')
        GS.SNAPSHOT = os.path.join(run, 'group_snapshot.json')
        GS.ensure_dirs = lambda: (
            os.makedirs(GS.PLAIN, exist_ok=True),
            os.makedirs(GS.RUN, exist_ok=True),
        )
        try:
            yield {'tmp': tmp, 'plain': plain, 'run': run,
                   'db': os.path.join(plain, 'group_info.db')}
        finally:
            for name, val in old.items():
                setattr(GS, name, val)


def test_first_scan_is_baseline_only():
    with temp_env() as env:
        write_group_db(env, {1001: '一群', 1002: '二群'})
        res = GS.scan()
        check(res['ok'] and res['first_ever'] is True,
              '首次扫描应标记 first_ever')
        check(res['new'] == [] and res['left'] == []
              and len(res['registry']['groups']) == 2,
              '首次扫描只建基线，不报新入群/退群')
        with open(GS.SNAPSHOT, encoding='utf-8') as fh:
            snap = json.load(fh)
        check(snap['live_count'] == 2 and snap['in_group'] == 2,
              '快照应记录 2 个在群')


def test_new_group_after_baseline():
    with temp_env() as env:
        write_group_db(env, {1001: '一群'})
        GS.scan()
        write_group_db(env, {1001: '一群', 1003: '三群'})
        res = GS.scan()
        check([r['code'] for r in res['new']] == [1003],
              '新增群应进入 new')
        rec = res['registry']['groups']['1003']
        check(rec['in_member_list'] is True and rec['left_ts'] == 0,
              '新群应登记为在群')


def test_left_group_detected():
    with temp_env() as env:
        write_group_db(env, {1001: '一群', 1002: '二群'})
        GS.scan()
        write_group_db(env, {1001: '一群'})
        res = GS.scan()
        check([r['code'] for r in res['left']] == [1002],
              '从两张表消失的群应判退群')
        rec = res['registry']['groups']['1002']
        check(rec['in_member_list'] is False and rec['left_ts'] > 0,
              '退群应记 left_ts 且不再在群')


def test_return_after_leaving():
    with temp_env() as env:
        write_group_db(env, {1001: '一群', 1002: '二群'})
        GS.scan()
        write_group_db(env, {1001: '一群'})
        GS.scan()
        write_group_db(env, {1001: '一群', 1002: '二群'})
        res = GS.scan()
        check([r['code'] for r in res['returned']] == [1002],
              '退群后重新出现应判回归')
        rec = res['registry']['groups']['1002']
        check(rec['in_member_list'] is True and rec['left_ts'] == 0,
              '回归应清掉 left_ts')


def test_rename_detected():
    with temp_env() as env:
        write_group_db(env, {1001: '旧群名'})
        GS.scan()
        write_group_db(env, {1001: '新群名'})
        res = GS.scan()
        check(res['renamed'] == [(1001, '旧群名', '新群名')],
              '群名变化应进入 renamed')
        check(res['registry']['groups']['1001']['name'] == '新群名',
              '登记表应更新群名')


def test_detail_only_group_is_history():
    with temp_env() as env:
        write_group_db(env, {1001: '一群'})
        GS.scan()
        write_group_db(env, {1001: '一群'}, group_detail={1004: '历史群'})
        res = GS.scan()
        rec = res['registry']['groups'].get('1004')
        check(rec is not None and not any(r['code'] == 1004 for r in res['new']),
              '只在 detail 表的群不算新入群')
        check(rec is not None and rec['in_member_list'] is False
              and rec['left_ts'] > 0,
              '历史群应记为不在群')
        check('🆕 新入群' not in '\n'.join(GS.summarize(res)),
              '摘要不应出现新入群段落')


def test_snapshot_corruption_guard():
    with temp_env() as env:
        write_group_db(env, {1001: '一群', 1002: '二群', 1003: '三群', 1004: '四群'})
        GS.scan()
        write_group_db(env, {1001: '一群'})
        res = GS.scan()
        check(res['suspect_snapshot'] is True,
              '在群数骤降过半应标记 suspect_snapshot')
        still_in = all(res['registry']['groups'][str(code)]['in_member_list']
                       for code in (1001, 1002, 1003, 1004))
        summary = '\n'.join(GS.summarize(res))
        check(res['left'] == [] and still_in and '挂起退群判定' in summary,
              '疑似快照损坏时应挂起退群判定且不改登记')


def test_manual_mark_left():
    with temp_env() as env:
        write_group_db(env, {1001: '一群', 1002: '二群'})
        GS.scan()
        reg = GS.load_registry()
        hits = GS.mark_left(reg, '二群')
        rec = reg['groups']['1002']
        check(bool(hits) and [h[0] for h in hits] == [1002]
              and rec['in_member_list'] is False and rec['left_ts'] > 0,
              '--left 按群名子串应命中并标记已退')
        reloaded = GS.load_registry()
        check(reloaded['groups']['1002']['in_member_list'] is False
              and reloaded['groups']['1002']['left_ts'] > 0,
              '手工标记应持久化到登记表')
        check(GS.mark_left(reloaded, '不存在') is None,
              '未知群应返回 None')


SCENARIOS = [
    test_first_scan_is_baseline_only,
    test_new_group_after_baseline,
    test_left_group_detected,
    test_return_after_leaving,
    test_rename_detected,
    test_detail_only_group_is_history,
    test_snapshot_corruption_guard,
    test_manual_mark_left,
]


def main():
    global _SCENARIO_COUNT
    failed = 0
    for fn in SCENARIOS:
        _SCENARIO_COUNT += 1
        try:
            fn()
            print('[PASS] %s' % fn.__name__)
        except Exception as e:
            failed += 1
            print('[FAIL] %s: %s' % (fn.__name__, e))
    print('')
    print('%d 个场景，%d 条断言，失败 %d 个场景'
          % (_SCENARIO_COUNT, _CHECK_COUNT, failed))
    if _SCENARIO_COUNT != 8 or _CHECK_COUNT != 19:
        print('[FAIL] 文档声称 8 个场景 / 19 条断言，与实际不符，请同步更新 SKILL.md')
        return 1
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
