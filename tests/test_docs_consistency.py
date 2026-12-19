#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档与配置一致性测试：直接复用 tools/check_docs.py 的门禁逻辑。"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import check_docs  # noqa: E402


class TestDocsConsistency(unittest.TestCase):

    def test_docs_and_config_match_code(self):
        problems = check_docs.check_all()
        self.assertEqual(problems, [], '\n'.join(problems))


if __name__ == '__main__':
    unittest.main()
