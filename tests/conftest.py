"""测试引导：把仓库根目录放进 ``sys.path``，让 ``lib.*`` 与 ``main`` 可导入。"""

import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent

for entry in (str(ROOT), str(TESTS)):
    if entry not in sys.path:
        sys.path.insert(0, entry)


@pytest.fixture(scope="session")
def lib():
    """``lib`` 包，供需要整体访问的测试使用。"""
    import lib as package

    return package
