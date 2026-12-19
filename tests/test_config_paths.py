# -*- coding: utf-8 -*-
"""Tests for separating installed-release settings from program files."""

import json
import os
import zipfile
from io import BytesIO

import pytest

from ntqq_config_path import resolve_config_path, user_config_dir
from tools.assemble_release import validate_release_config_archive


def _write_config(path, account):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"account": account, "root": "D:/QQChatCache"}, ensure_ascii=False),
        encoding="utf-8",
    )


def test_dev_mode_uses_repository_config(tmp_path):
    app_dir = tmp_path / "repo"
    env = {"APPDATA": str(tmp_path / "appdata")}
    assert resolve_config_path(str(app_dir), frozen=False, environ=env) == str(
        app_dir / "config.json"
    )


def test_frozen_mode_migrates_legacy_config_once(tmp_path):
    app_dir = tmp_path / "gui_app-win64"
    appdata = tmp_path / "appdata"
    env = {"APPDATA": str(appdata)}
    legacy = app_dir / "config.json"
    target = appdata / "qq-group-digest" / "config.json"
    _write_config(legacy, "123456")

    resolved = resolve_config_path(str(app_dir), frozen=True, environ=env)

    assert resolved == str(target)
    assert target.is_file()
    assert json.loads(target.read_text(encoding="utf-8"))["account"] == "123456"
    assert legacy.is_file()

    _write_config(legacy, "654321")
    assert resolve_config_path(str(app_dir), frozen=True, environ=env) == str(target)
    assert json.loads(target.read_text(encoding="utf-8"))["account"] == "123456"


def test_frozen_mode_never_overwrites_existing_user_config(tmp_path):
    app_dir = tmp_path / "gui_app-win64"
    appdata = tmp_path / "appdata"
    env = {"APPDATA": str(appdata)}
    legacy = app_dir / "config.json"
    target = appdata / "qq-group-digest" / "config.json"
    _write_config(legacy, "111111")
    _write_config(target, "222222")

    assert resolve_config_path(str(app_dir), frozen=True, environ=env) == str(target)
    assert json.loads(target.read_text(encoding="utf-8"))["account"] == "222222"


def test_ntqq_config_override_wins_in_frozen_mode(tmp_path):
    app_dir = tmp_path / "gui_app-win64"
    appdata = tmp_path / "appdata"
    custom = tmp_path / "portable" / "settings.json"
    env = {"APPDATA": str(appdata), "NTQQ_CONFIG": str(custom)}
    _write_config(app_dir / "config.json", "123456")

    assert resolve_config_path(str(app_dir), frozen=True, environ=env) == str(custom)
    assert not (appdata / "qq-group-digest" / "config.json").exists()


def test_user_config_dir_uses_appdata(tmp_path):
    env = {"APPDATA": str(tmp_path / "appdata")}
    assert user_config_dir(env) == str(tmp_path / "appdata" / "qq-group-digest")


def _release_zip(files):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    buf.seek(0)
    return zipfile.ZipFile(buf)


def test_release_config_archive_rejects_user_config():
    with _release_zip({
        "config.json": json.dumps({"account": "123456"}),
        "config.example.json": json.dumps({"account": "YOUR_QQ"}),
    }) as zf:
        with pytest.raises(ValueError, match="不应包含 config.json"):
            validate_release_config_archive(zf)


def test_release_config_archive_requires_sanitized_template():
    with _release_zip({"config.example.json": json.dumps({"account": "123456"})}) as zf:
        with pytest.raises(ValueError, match="非脱敏账号"):
            validate_release_config_archive(zf)


def test_release_config_archive_accepts_template_only():
    with _release_zip({"config.example.json": json.dumps({"account": "YOUR_QQ"})}) as zf:
        assert validate_release_config_archive(zf)["account"] == "YOUR_QQ"
