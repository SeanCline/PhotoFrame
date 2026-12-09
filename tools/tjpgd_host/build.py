"""Compile the host TJpgDec library with zig's C compiler (pip install ziglang)."""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from tjpgd import LIB_PATH  # noqa: E402


def main():
    cmd = [sys.executable, "-m", "ziglang", "cc", "-shared", "-O2", "-o", LIB_PATH,
           os.path.join(HERE, "shim.c"), os.path.join(HERE, "tjpgd.c")]
    subprocess.check_call(cmd, cwd=HERE)
    print("built", LIB_PATH)


if __name__ == "__main__":
    main()
