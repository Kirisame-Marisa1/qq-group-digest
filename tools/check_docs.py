#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档与配置一致性检查（本地与 CI 门禁）。

用法：python tools/check_docs.py
返回码：0 全部通过；1 存在文档漂移。
"""
import glob
import json
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, 'scripts')
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)


def _read(rel_path):
    with open(os.path.join(BASE_DIR, rel_path), encoding='utf-8') as fh:
        return fh.read()


def _strip_code(text):
    text = re.sub(r'```.*?```', '', text, flags=re.S)
    text = re.sub(r'~~~.*?~~~', '', text, flags=re.S)
    return text


def _check_config_docs(problems):
    example = json.loads(_read('config.example.json'))
    example.pop('_note', None)
    import ntqq_core
    default_keys = set(ntqq_core.DEFAULT_CONFIG)
    example_keys = set(example)
    if example_keys != default_keys:
        only_example = sorted(example_keys - default_keys)
        only_default = sorted(default_keys - example_keys)
        problems.append(
            'config.example.json 与 DEFAULT_CONFIG 键不一致：仅示例=%s；仅默认=%s'
            % (only_example, only_default)
        )

    cfg_doc = _read('docs/CONFIG.md')
    match = re.search(r'##\s*最小示例\s*```json\s*(\{.*?\})\s*```', cfg_doc, re.S)
    if not match:
        problems.append('docs/CONFIG.md 缺少「最小示例」JSON 代码块')
    else:
        try:
            doc_example = json.loads(match.group(1))
        except Exception as exc:
            problems.append('docs/CONFIG.md 最小示例不是合法 JSON: %s' % exc)
        else:
            if set(doc_example) != example_keys:
                problems.append(
                    'docs/CONFIG.md 最小示例与 config.example.json 键不一致：%s'
                    % sorted(set(doc_example) ^ example_keys)
                )

    for key in sorted(example_keys):
        if not re.search(r'^\|\s*`%s`\s*\|' % re.escape(key), cfg_doc, re.M):
            problems.append('docs/CONFIG.md 配置总表缺少键 `%s`' % key)

    if 'docs/CONFIG.md' not in _read('README.md'):
        problems.append('README.md 未链接 docs/CONFIG.md')


def _project_deps():
    text = _read('pyproject.toml')
    match = re.search(
        r'^\[project\][\s\S]*?^dependencies\s*=\s*\[([\s\S]*?)\]', text, re.M)
    if not match:
        return []
    deps = []
    for spec in re.findall(r'["\']([^"\']+)["\']', match.group(1)):
        name = re.split(r'[<>=!~;\[\s]', spec.strip(), maxsplit=1)[0]
        if name:
            deps.append(name)
    return deps


def _check_dependencies(problems):
    deps = _project_deps()
    if not deps:
        problems.append('pyproject.toml 未解析到 [project].dependencies')
        return
    readme = _read('README.md')
    skill = _read('SKILL.md')
    for dep in deps:
        if dep.lower() not in readme.lower():
            problems.append('README.md 安装/依赖说明缺少核心依赖 `%s`' % dep)
        if dep.lower() not in skill.lower():
            problems.append('SKILL.md 依赖说明缺少核心依赖 `%s`' % dep)
    stale = [
        ('SKILL.md', skill, '需 `cryptography` 与 `protobuf` 两个包'),
        ('SKILL.md', skill, '只需 `cryptography`'),
        ('README.md', readme, '只需 `cryptography`'),
    ]
    for path, text, phrase in stale:
        if phrase in text:
            problems.append('%s 仍包含过期依赖表述: %s' % (path, phrase))


def _markdown_files():
    files = []
    for path in glob.glob(os.path.join(BASE_DIR, '**', '*.md'), recursive=True):
        rel = os.path.relpath(path, BASE_DIR).replace('\\', '/')
        parts = rel.split('/')
        if any(p in ('.git', '.pytest_cache', '__pycache__', 'build', 'dist',
                     'release_pkg', '.agents', 'node_modules') for p in parts):
            continue
        files.append(rel)
    return sorted(files)


def _check_markdown_links(problems):
    for rel in _markdown_files():
        text = _strip_code(_read(rel))
        for match in re.finditer(r'!?\[[^\]]*\]\(([^)]+)\)', text):
            target = match.group(1).strip()
            if target.startswith('<') and target.endswith('>'):
                target = target[1:-1].strip()
            target = target.split('#', 1)[0].split('?', 1)[0].strip()
            if (not target or target.startswith('/')
                    or re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', target)):
                continue
            if '<' in target or '>' in target:
                continue
            resolved = os.path.normpath(
                os.path.join(BASE_DIR, os.path.dirname(rel), target))
            if not os.path.exists(resolved):
                problems.append('%s 相对链接目标不存在: %s' % (rel, target))


def _check_skill_structure(problems):
    skill = _read('SKILL.md')

    if 'run/test_groups.py' in skill:
        problems.append(
            'SKILL.md 仍引用未入库路径 run/test_groups.py（应指向 tests/test_groups.py）')

    path_pat = re.compile(
        r'`((?:scripts|tests|docs|tools|schema|gui)[\\/][^`\s]+?'
        r'\.(?:py|md|json|html|ps1|toml|spec|mjs|js))`')
    for match in path_pat.finditer(skill):
        raw = match.group(1)
        if any(ch in raw for ch in '<>*{}'):
            continue
        rel = raw.replace('\\', '/')
        if not os.path.exists(os.path.join(BASE_DIR, rel)):
            problems.append('SKILL.md 引用的仓库路径不存在: %s' % raw)

    heads = re.findall(r'^## (\d+(?:\.\d+)?)(?:\.|\s)', skill, re.M)
    if heads:
        values = [float(h) for h in heads]
        if values != sorted(values):
            problems.append('SKILL.md 顶层章节编号顺序错乱: %s' % ', '.join(heads))
        ints = sorted({int(v) for v in values})
        if ints != list(range(0, ints[-1] + 1)):
            problems.append('SKILL.md 顶层章节编号不连续: %s' % ', '.join(heads))
        refs = set(re.findall(r'第\s*(\d+(?:\.\d+)?)\s*节', skill))
        missing = sorted(refs - set(heads))
        if missing:
            problems.append('SKILL.md 交叉引用指向不存在的章节: %s' % ', '.join(missing))

    sub_heads = re.findall(r'^### (\d+)\.(\d+)(?:\.|\s)', skill, re.M)
    groups = {}
    for major, minor in sub_heads:
        groups.setdefault(major, []).append(int(minor))
    for major, minors in sorted(groups.items(), key=lambda kv: int(kv[0])):
        labels = ', '.join('%s.%d' % (major, m) for m in minors)
        if minors != sorted(minors):
            problems.append('SKILL.md %s.x 子章节编号顺序错乱: %s' % (major, labels))
        if sorted(minors) != list(range(1, len(minors) + 1)):
            problems.append('SKILL.md %s.x 子章节编号不连续: %s' % (major, labels))

    plain = _strip_code(skill)
    seen = set()
    for para in re.split(r'\n\s*\n', plain):
        norm = re.sub(r'\s+', ' ', para.strip())
        if len(norm) < 60:
            continue
        if norm in seen:
            problems.append('SKILL.md 存在重复长段落: %s...' % norm[:60])
        seen.add(norm)


def _check_architecture(problems):
    text = _read('docs/ARCHITECTURE.md')
    for token in ('rkey', '多媒体 CDN', 'gchat', 'OCR', '40900', 'forward_text'):
        if token not in text:
            problems.append('docs/ARCHITECTURE.md 缺少关键内容: %s' % token)


def _check_cli_docs(problems):
    build = _read('scripts/ntqq_build.py')
    match = re.search(r"add_argument\('--source'[^\n]*?choices=\(([^)]*)\)", build)
    if not match:
        problems.append('scripts/ntqq_build.py 未解析到 --source 的可选值')
        return
    choices = set(re.findall(r"'([^']+)'", match.group(1)))
    for rel in ('README.md', 'SKILL.md', 'docs/ARCHITECTURE.md', 'docs/CONFIG.md'):
        for value in re.findall(r'--source\s+([A-Za-z0-9_-]+)', _read(rel)):
            if value not in choices:
                problems.append(
                    '%s 引用了不存在的 --source 取值 `%s`（可选: %s）'
                    % (rel, value, ', '.join(sorted(choices))))


def check_all():
    problems = []
    _check_config_docs(problems)
    _check_dependencies(problems)
    _check_markdown_links(problems)
    _check_skill_structure(problems)
    _check_architecture(problems)
    _check_cli_docs(problems)
    return problems


def main():
    problems = check_all()
    if problems:
        print('[FAIL] 文档一致性检查发现 %d 个问题:' % len(problems))
        for item in problems:
            print('  - ' + item)
        return 1
    print('[OK] 文档一致性检查通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
