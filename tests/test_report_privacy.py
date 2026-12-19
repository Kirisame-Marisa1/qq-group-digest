# -*- coding: utf-8 -*-
"""Regression tests for report anonymization and C2C OCR isolation."""

import json
import os
import sqlite3
import sys

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import ntqq_core
import ntqq_db
import ntqq_group_state
import ntqq_report


def _insert_group_msg(con, row):
    con.execute(
        """INSERT INTO messages(
            msg_id, seq, ts, day, hour, group_code, group_name, sender_uid,
            sender_qq, sender_name, direction, msg_type, subtype, kind, text, reply_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        row,
    )
    con.commit()


def _insert_c2c_msg(con, row):
    con.execute(
        """INSERT INTO c2c_messages(
            msg_id, ts, day, hour, group_code, group_name, sender_uid,
            sender_qq, sender_name, direction, msg_type, subtype, kind, text, reply_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        row,
    )
    con.commit()


@pytest.fixture
def report_db(tmp_path, monkeypatch):
    con = ntqq_db.open_index(str(tmp_path / "index.db"))
    con.row_factory = sqlite3.Row
    now = ntqq_core.now_ts()
    day = ntqq_core.fmt(now, "%Y-%m-%d")

    con.execute(
        "INSERT INTO groups VALUES (?, ?, ?, ?, ?)",
        (123456, "测试通知群", now - 3600, now, 3),
    )
    _insert_group_msg(con, (
        1, 1001, now - 600, day, 10, 123456, "测试通知群", "u1", 111111, "张三丰",
        0, 1, 0, "text", "测试通知群 今天讨论项目进度和项目计划，联系 54321", None,
    ))
    _insert_group_msg(con, (
        2, 1002, now - 500, day, 10, 123456, "测试通知群", "u2", 222222, "张三",
        0, 1, 0, "text", "@张三丰 明天提交项目报告", None,
    ))
    _insert_group_msg(con, (
        3, 1003, now - 400, day, 10, 123456, "测试通知群", "u3", 333333, "李四",
        0, 1, 0, "text", "收到，项目进度已更新", None,
    ))

    con.execute(
        "INSERT INTO c2c_groups VALUES (?, ?, ?, ?, ?)",
        (654321, "私聊好友", now - 3600, now, 1),
    )
    _insert_c2c_msg(con, (
        1, now - 300, day, 10, 654321, "私聊好友", "u9", 999999, "私聊好友",
        0, 1, 0, "text", "私聊秘密内容", None,
    ))
    con.execute(
        "INSERT INTO media(msg_id, ts, day, group_code, group_name, sender_name, md5, declared_size, host, path) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (1, now - 600, day, 123456, "测试通知群", "张三丰", "md5-collision-001", 10,
         "multimedia.nt.qq.com.cn", "/download"),
    )
    con.execute(
        "INSERT INTO media_ocr(md5, ocr_text, language, updated_at) VALUES (?, ?, ?, ?)",
        ("md5-collision-001", "图片里的独特关键字", "zh-Hans", now),
    )
    con.commit()

    monkeypatch.setattr(ntqq_report, "ANON_DIR", str(tmp_path / "anon"))
    ntqq_report.ANON_LABELS.clear()
    ntqq_report._ANON_EXTRA.clear()
    ntqq_report._ANON_CTR[0] = 0
    try:
        yield con, now, day
    finally:
        con.close()
        ntqq_report.ANON_LABELS.clear()
        ntqq_report._ANON_EXTRA.clear()
        ntqq_report._ANON_CTR[0] = 0


def _run_report(con, argv, md_path, html_path=None, json_path=None):
    args = ntqq_report.build_argument_parser().parse_args(argv)
    if args.max_msgs is None:
        args.max_msgs = 40
    if json_path is not None:
        args.json = str(json_path)
    return ntqq_report._run_report_with_idx(
        args, con, "messages", "groups", False,
        str(md_path), str(html_path) if html_path else None,
    )


def test_mask_names_longest_first_and_scrub_five_digit():
    gm = {"张三": "用户A", "张三丰": "用户B"}
    masked = ntqq_report.mask_names("张三丰和张三都联系 12345，不是 1234", gm)
    assert "用户B" in masked
    assert "用户A" in masked
    assert "张三" not in masked
    assert "用户A丰" not in masked
    assert "12345" not in masked
    assert "【QQ号】" in masked
    assert "1234" in masked


def test_c2c_search_does_not_mix_group_ocr(report_db):
    con, now, _ = report_db
    t0, t1 = now - 3600, now + 60
    group_hits = ntqq_report.search_messages(con, "独特关键字", t0, t1, msg_table="messages")
    assert any(r["msg_id"] == 1 for r in group_hits)
    c2c_hits = ntqq_report.search_messages(con, "独特关键字", t0, t1, msg_table="c2c_messages")
    assert c2c_hits == []


def test_digest_anonymize_markdown_html_json(report_db, tmp_path):
    con, _, _ = report_db
    md_path = tmp_path / "digest.md"
    html_path = tmp_path / "digest.html"
    json_path = tmp_path / "digest.json"
    result = _run_report(
        con,
        ["--group", "123456", "--hours", "24", "--anonymize",
         "--no-group-state", "--out", str(md_path), "--html", str(html_path)],
        md_path, html_path, json_path,
    )
    assert result is not None
    blobs = [
        md_path.read_text(encoding="utf-8"),
        html_path.read_text(encoding="utf-8"),
        json_path.read_text(encoding="utf-8"),
    ]
    for blob in blobs:
        assert "测试通知群" not in blob
        assert "123456" not in blob
        assert "张三丰" not in blob
        assert "张三" not in blob
        assert "李四" not in blob
        assert "54321" not in blob
    assert "群1" in blobs[0]
    assert "用户" in blobs[0]


def test_ask_anonymize_question_scope_html_json(report_db, tmp_path):
    con, _, _ = report_db
    md_path = tmp_path / "ask.md"
    html_path = tmp_path / "ask.html"
    result = _run_report(
        con,
        ["--ask", "测试通知群 今天讨论项目进度", "--group", "123456", "--days", "1",
         "--anonymize", "--no-group-state", "--out", str(md_path), "--html", str(html_path)],
        md_path, html_path,
    )
    assert result is not None
    assert result["ask"]["q"] == "群1 今天讨论项目进度"
    assert result["ask"]["scope"] == "群1"
    blobs = [
        md_path.read_text(encoding="utf-8"),
        html_path.read_text(encoding="utf-8"),
        json.dumps(result, ensure_ascii=False),
    ]
    for blob in blobs:
        assert "测试通知群" not in blob
        assert "123456" not in blob
        assert "张三丰" not in blob
        assert "张三" not in blob
        assert "54321" not in blob


def test_search_anonymize_query(report_db, tmp_path):
    con, _, _ = report_db
    md_path = tmp_path / "search.md"
    html_path = tmp_path / "search.html"
    _run_report(
        con,
        ["--search", "测试通知群 54321", "--days", "1", "--anonymize",
         "--no-group-state", "--out", str(md_path), "--html", str(html_path)],
        md_path, html_path,
    )
    md_text = md_path.read_text(encoding="utf-8")
    html_text = html_path.read_text(encoding="utf-8")
    for blob in (md_text, html_text):
        assert "测试通知群" not in blob
        assert "54321" not in blob
        assert "123456" not in blob
    assert "群1 【QQ号】" in md_text
    assert "群1 【QQ号】" in html_text


def test_member_anonymize_outputs(report_db, tmp_path):
    con, _, _ = report_db
    md_path = tmp_path / "member.md"
    html_path = tmp_path / "member.html"
    json_path = tmp_path / "member.json"
    result = _run_report(
        con,
        ["--member", "张三丰", "--days", "1", "--anonymize",
         "--no-group-state", "--out", str(md_path), "--html", str(html_path)],
        md_path, html_path, json_path,
    )
    assert result is not None
    assert result["member"]["names"][0]["name"].startswith("用户")
    blobs = [
        md_path.read_text(encoding="utf-8"),
        html_path.read_text(encoding="utf-8"),
        json_path.read_text(encoding="utf-8"),
    ]
    for blob in blobs:
        assert "测试通知群" not in blob
        assert "123456" not in blob
        assert "张三丰" not in blob
        assert "张三" not in blob
        assert "54321" not in blob
    assert "目标群友" in blobs[0]
    assert "用户" in blobs[0]


def test_media_list_anonymize(report_db, tmp_path):
    con, _, _ = report_db
    media_path = tmp_path / "media.tsv"
    md_path = tmp_path / "media.md"
    _run_report(
        con,
        ["--media-list", str(media_path), "--anonymize",
         "--no-group-state", "--out", str(md_path), "--no-html"],
        md_path,
    )
    text = media_path.read_text(encoding="utf-8")
    assert "测试通知群" not in text
    assert "张三丰" not in text
    assert "123456" not in text
    assert "群1" in text


def test_list_groups_anonymize(report_db, capsys):
    con, _, _ = report_db
    ntqq_report.handle_list_groups(con, "groups", anonymize=True)
    output = capsys.readouterr().out
    assert "测试通知群" not in output
    assert "123456" not in output
    assert "群1" in output


def test_sanitize_row_dict_clears_identifiers(report_db):
    con, _, _ = report_db
    row = con.execute("SELECT * FROM messages WHERE msg_id=1").fetchone()
    anon_map = {123456: {"张三丰": "用户A"}}
    ntqq_report._assign_group_labels([123456])
    sanitized = ntqq_report._sanitize_row_dict(row, anon_map, True)
    assert sanitized["sender_qq"] == ""
    assert sanitized["sender_uid"] == ""
    assert sanitized["sender_name"] == "用户A"
    assert sanitized["group_name"] == "群1"


def test_anonymize_group_state_lines(report_db, tmp_path, monkeypatch):
    con, _, _ = report_db
    fake_state = {
        "ok": True,
        "new": [{"code": 987654, "name": "秘密新群"}],
        "returned": [{"code": 876543, "name": "秘密回归群"}],
        "left": [{"code": 765432, "name": "秘密旧群"}],
        "renamed": [(123456, "旧秘密群名", "新秘密群名")],
        "suspect_snapshot": False,
    }
    monkeypatch.setattr(ntqq_group_state, "scan", lambda: fake_state)
    md_path = tmp_path / "state.md"
    _run_report(
        con,
        ["--group", "123456", "--hours", "24", "--anonymize",
         "--out", str(md_path), "--no-html"],
        md_path,
    )
    md_text = md_path.read_text(encoding="utf-8")
    for raw in ("秘密新群", "秘密回归群", "秘密旧群", "旧秘密群名", "新秘密群名",
                "987654", "876543", "765432"):
        assert raw not in md_text
    assert "新入群" in md_text
    assert "退群后又回来" in md_text
    assert "已退群" in md_text
    assert "群名变更" in md_text
