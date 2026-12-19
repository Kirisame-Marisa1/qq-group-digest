# -*- coding: utf-8 -*-
"""Resolve the user configuration path for development and frozen releases."""

import os
import shutil
import tempfile


APP_CONFIG_DIRNAME = "qq-group-digest"


def user_config_dir(environ=None):
    """Return the per-user directory used by installed releases."""
    env = os.environ if environ is None else environ
    base = (env.get("APPDATA") or env.get("XDG_CONFIG_HOME") or "").strip()
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, APP_CONFIG_DIRNAME)


def _atomic_copy(src, dst):
    parent = os.path.dirname(os.path.abspath(dst))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".config_", suffix=".tmp", dir=parent)
    os.close(fd)
    try:
        shutil.copy2(src, tmp_path)
        os.replace(tmp_path, dst)
    except BaseException:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise


def migrate_legacy_config(legacy_path, target_path):
    """Copy a legacy in-place config once, without overwriting a newer config."""
    if not legacy_path or not os.path.isfile(legacy_path):
        return False
    if os.path.exists(target_path):
        return False
    try:
        _atomic_copy(legacy_path, target_path)
        return True
    except OSError:
        return False


def resolve_config_path(app_dir, frozen, environ=None):
    """Resolve config path and migrate the legacy release-local config once.

    Priority:
      1. ``NTQQ_CONFIG`` environment override (portable/custom deployments)
      2. repository ``config.json`` in development mode
      3. ``%APPDATA%/qq-group-digest/config.json`` in frozen releases
    """
    env = os.environ if environ is None else environ
    override = str(env.get("NTQQ_CONFIG") or "").strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))

    legacy = os.path.join(app_dir, "config.json")
    if not frozen:
        return legacy

    target = os.path.join(user_config_dir(env), "config.json")
    if migrate_legacy_config(legacy, target):
        return target
    if not os.path.exists(target) and os.path.isfile(legacy):
        return legacy
    return target
