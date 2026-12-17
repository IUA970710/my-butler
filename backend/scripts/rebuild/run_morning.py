# -*- coding: utf-8 -*-
"""兼容入口（已并入保障程序，保留以免旧调用方失效）。

所有调度逻辑现在都在 guard/guard.py + guard/jobs.json 里，本文件只做参数翻译：
    python run_morning.py              → guard.py --due
    python run_morning.py --force      → guard.py --due --force
    python run_morning.py --dry        → guard.py --due --dry
    python run_morning.py --etf-only   → guard.py --due etf
    python run_morning.py --weather-only → guard.py --due weather

新代码请直接调用 guard/guard.py，不要再往这里加逻辑。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'guard'))

import guard  # noqa: E402


def translate(argv):
    out = ['--due']
    for a in argv:
        if a == '--etf-only':
            out.append('etf')
        elif a == '--weather-only':
            out.append('weather')
        else:
            out.append(a)
    return out


if __name__ == '__main__':
    sys.exit(guard.main(translate(sys.argv[1:])))
