#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""自动化装配 Windows 64位绿色免安装发行包。

将编译好的 gui_app.exe、_internal、增强版嵌入式 Python 运行时、scripts、schema
与 config.example.json 组装至 release_pkg 目录，并打成 gui_app-win64.zip。
用户配置保存在 %APPDATA%\qq-group-digest，不随程序版本覆盖。
"""

import json
import os
import shutil
import site
import glob
import subprocess
import sys
import sysconfig
import zipfile
import hashlib

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.join(BASE_DIR, "dist", "gui_app")
BUILD_TMP_PYTHON = os.environ.get("BUILD_TMP_PYTHON") or os.path.join(BASE_DIR, "build_tmp", "python")
RELEASE_PKG = os.path.join(BASE_DIR, "release_pkg")
OUTPUT_ZIP = os.path.join(BASE_DIR, "gui_app-win64.zip")


def validate_release_config_archive(zf):
    """Reject user configs and verify the shipped template is sanitized."""
    names = set(zf.namelist())
    if "config.json" in names:
        raise ValueError("发行包不应包含 config.json；用户配置必须保存在程序目录之外")
    if "config.example.json" not in names:
        raise ValueError("发行包缺少 config.example.json 配置模板")
    cfg_text = zf.read("config.example.json").decode("utf-8", errors="replace")
    cfg_obj = json.loads(cfg_text)
    acc = str(cfg_obj.get("account", ""))
    if acc and acc != "YOUR_QQ":
        raise ValueError("压缩包 config.example.json 包含非脱敏账号: %r" % acc)
    return cfg_obj


def _get_site_packages():
    env_sp = os.environ.get("SYS_SITE_PACKAGES")
    if env_sp and os.path.exists(env_sp):
        return env_sp
    try:
        purelib = sysconfig.get_path("purelib")
        if purelib and os.path.exists(purelib):
            return purelib
    except Exception:
        pass
    try:
        sps = site.getsitepackages()
        for sp in sps:
            if os.path.basename(sp).lower() == "site-packages" and os.path.exists(sp):
                return sp
        for sp in sps:
            if os.path.exists(sp):
                return sp
    except Exception:
        pass
    return ""


SYS_SITE_PACKAGES = _get_site_packages()

REQUIRED_PACKAGES = [
    "cryptography",
    "cffi",
    "pycparser",
    "pydantic",
    "pydantic_core",
    "annotated_types",
    "typing_extensions.py",
    "typing_inspection",
    "PIL",
    "psutil",
]

# 顶层原生扩展不在包目录内，需要单独复制（例如 cffi 的 _cffi_backend）。
REQUIRED_EXTENSION_GLOBS = [
    "_cffi_backend*.pyd",
]


def assemble():
    print(">>> 1. 清理并初始化 release_pkg 目录...")
    if os.path.exists(RELEASE_PKG):
        shutil.rmtree(RELEASE_PKG)
    os.makedirs(RELEASE_PKG, exist_ok=True)

    print(">>> 2. 复制 PyInstaller 编译成果 (gui_app.exe & _internal)...")
    shutil.copy2(os.path.join(DIST_DIR, "gui_app.exe"), os.path.join(RELEASE_PKG, "gui_app.exe"))
    shutil.copytree(os.path.join(DIST_DIR, "_internal"), os.path.join(RELEASE_PKG, "_internal"))

    print(">>> 3. 复制 scripts、gui、schema 与配置模板...")
    shutil.copytree(os.path.join(BASE_DIR, "scripts"), os.path.join(RELEASE_PKG, "scripts"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(os.path.join(BASE_DIR, "gui"), os.path.join(RELEASE_PKG, "gui"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(os.path.join(BASE_DIR, "schema"), os.path.join(RELEASE_PKG, "schema"))
    for extra_file in ("gui_app.pyw", "gui_app.py"):
        src_extra = os.path.join(BASE_DIR, extra_file)
        if os.path.exists(src_extra):
            shutil.copy2(src_extra, os.path.join(RELEASE_PKG, extra_file))
    
    cfg_src = os.path.join(BASE_DIR, "config.example.json")
    if not os.path.exists(cfg_src):
        print(f"错误: 缺少配置模板 {cfg_src}")
        sys.exit(1)
    shutil.copy2(cfg_src, os.path.join(RELEASE_PKG, "config.example.json"))

    print(">>> 4. 复制并扩展嵌入式 Python 运行时...")
    target_python = os.path.join(RELEASE_PKG, "python")
    shutil.copytree(BUILD_TMP_PYTHON, target_python)

    target_sp = os.path.join(target_python, "Lib", "site-packages")
    os.makedirs(target_sp, exist_ok=True)

    for item in REQUIRED_PACKAGES:
        src = os.path.join(SYS_SITE_PACKAGES, item)
        dst = os.path.join(target_sp, item)
        if os.path.isdir(src):
            print(f"    + 注入包目录: {item}")
            if os.path.exists(dst):
                shutil.rmtree(dst)
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        elif os.path.isfile(src):
            print(f"    + 注入单文件模块: {item}")
            shutil.copy2(src, dst)
        else:
            print(f"    ! 警告: 未找到 {src}")

    for pattern in REQUIRED_EXTENSION_GLOBS:
        matches = sorted(glob.glob(os.path.join(SYS_SITE_PACKAGES, pattern)))
        if not matches:
            print(f"    ! 警告: 未找到 {os.path.join(SYS_SITE_PACKAGES, pattern)}")
        for src in matches:
            dst = os.path.join(target_sp, os.path.basename(src))
            print(f"    + 注入扩展模块: {os.path.basename(src)}")
            shutil.copy2(src, dst)

    print(">>> 5. 验证独立运行时的导入完整性...")
    py_exe = os.path.join(target_python, "python.exe")
    test_config = os.path.join(RELEASE_PKG, ".self-test-config.json")
    test_env = os.environ.copy()
    test_env["NTQQ_CONFIG"] = test_config
    check_code = """
import sys
for mod in ['cryptography.hazmat.primitives.ciphers', '_cffi_backend', 'cffi', 'pydantic', 'PIL', 'psutil']:
    try:
        m = __import__(mod)
        print(f"  [OK] {mod} -> {getattr(m, '__file__', 'builtin')}")
    except Exception as e:
        print(f"  [FAIL] {mod}: {e}")
        sys.exit(1)
"""
    res = subprocess.run([py_exe, "-c", check_code], capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(res.stdout)
    if res.returncode != 0:
        print("错误: 独立 Python 运行时校验未通过!")
        print(res.stderr)
        sys.exit(1)

    print(">>> 6. 验证各个演进模块脚本在独立运行时下的可执行性...")
    test_scripts = [
        "ntqq_core.py",
        "ntqq_crypto.py",
        "ntqq_db.py",
        "ntqq_init.py",
        "ntqq_build.py",
        "ntqq_report.py",
        "ntqq_html.py",
        "ntqq_key.py",
        "ntqq_decrypt.py",
        "ntqq_slice.py",
        "ntqq_media.py",
        "ntqq_glossary.py",
        "ntqq_group_state.py",
        "ntqq_snapshot.py",
        "ntqq_parser.py",
        "ntqq_vision_filter.py",
        "ntqq_normalizer.py",
        "ntqq_segmenter.py",
        "ntqq_summary_tree.py",
        "ntqq_report_schema.py",
        "ntqq_links.py",
        "ntqq_action_items.py",
        "ntqq_ocr.py",
        "ntqq_social.py",
        "ntqq_wrapped.py",
        "ntqq_obsidian.py",
    ]
    scripts_dir = os.path.join(RELEASE_PKG, "scripts")
    for s in test_scripts:
        script_path = os.path.join(scripts_dir, s)
        r = subprocess.run(
            [py_exe, script_path, "--help"],
            cwd=scripts_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=test_env,
        )
        # 部分脚本没有 --help 也可以 exit 0 或报错参数，只要不是 ImportError 就算通过
        if "ImportError" in r.stderr or "ModuleNotFoundError" in r.stderr:
            print(f"  [FAIL] {s} 存在导入缺失:\n{r.stderr}")
            sys.exit(1)
        else:
            print(f"  [OK] {s} 依赖检查通过")

    tpl_path = os.path.join(RELEASE_PKG, "scripts", "templates", "digest_report.html")
    if not os.path.isfile(tpl_path):
        print(f"错误: 缺少 HTML 模板文件: {tpl_path}")
        sys.exit(1)

    print(">>> 7. 验证打包后的 GUI 应用自检 (--self-test)...")
    res_gui = subprocess.run(
        [os.path.join(RELEASE_PKG, "gui_app.exe"), "--self-test"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=test_env,
    )
    print("GUI 进程输出:")
    print(res_gui.stdout)
    if res_gui.returncode != 0:
        print(f"错误: gui_app.exe --self-test 失败: code={res_gui.returncode}")
        print(res_gui.stderr)
        sys.exit(1)

    smoke_file = os.path.join(RELEASE_PKG, "smoke_result.txt")
    if os.path.exists(smoke_file):
        with open(smoke_file, "r", encoding="utf-8") as f:
            print("自检报告内容:")
            print(f.read().strip())
        os.remove(smoke_file)
    if os.path.exists(test_config):
        os.remove(test_config)

    print(">>> 8. 打包为 zip 发行包...")
    if os.path.exists(OUTPUT_ZIP):
        os.remove(OUTPUT_ZIP)

    with zipfile.ZipFile(OUTPUT_ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for root, dirs, files in os.walk(RELEASE_PKG):
            for file in files:
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, RELEASE_PKG)
                z.write(full_path, rel_path)

    zip_size_mb = os.path.getsize(OUTPUT_ZIP) / (1024 * 1024)
    print(f"✅ 发行包打包完成: {OUTPUT_ZIP} ({zip_size_mb:.2f} MiB)")

    print(">>> 9. 计算 SHA256 哈希值...")
    hasher = hashlib.sha256()
    with open(OUTPUT_ZIP, "rb") as f:
        while chunk := f.read(1024 * 1024):
            hasher.update(chunk)
    sha256_val = hasher.hexdigest().upper()
    print(f"SHA256: {sha256_val}")

    print(">>> 10. 运行 tools/audit_package.py 与压缩包脱敏复检...")
    audit_script = os.path.join(BASE_DIR, "tools", "audit_package.py")
    if os.path.exists(audit_script):
        r_audit = subprocess.run([sys.executable, audit_script, OUTPUT_ZIP], capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r_audit.stdout)
        if r_audit.returncode != 0:
            print("错误: 发行包安全审计执行失败!")
            if r_audit.stderr:
                print(r_audit.stderr)
            sys.exit(1)

    with zipfile.ZipFile(OUTPUT_ZIP, "r") as zf:
        try:
            validate_release_config_archive(zf)
        except (ValueError, json.JSONDecodeError) as e:
            print(f"错误: {e}")
            sys.exit(1)
        print("  [OK] 发行包仅包含脱敏 config.example.json，未携带用户配置")

    print("\n🎉 装配与多重自检全部顺利通过！")


if __name__ == "__main__":
    assemble()
