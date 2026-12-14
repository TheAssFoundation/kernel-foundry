# SPDX-License-Identifier: GPL-2.0-only
"""Extract, never evaluate, all upstream Linux KUnit math table entries."""
from pathlib import Path
import hashlib
import json
import re


def number(item):
    if item == "U64_MAX":
        return (1 << 64) - 1
    if not re.fullmatch(r"(0|[1-9][0-9]*)(ULL)?", item):
        raise ValueError(f"unrecognized KUnit integer: {item}")
    return int(item.removesuffix("ULL"))


def vectors():
    receipts = {}
    out = ["/* Linux 7.3.8 lib/math/tests KUnit vectors, GPL-2.0-only */",
           "static int __init check_upstream_vectors(void)", "{"]
    for symbol, count, arity in [("int_pow", 9, 2), ("int_sqrt", 21, 1)]:
        path = Path(f"linux-7.3.8/lib/math/tests/{symbol}_kunit.c")
        data = path.read_bytes()
        block = data.decode().split("params[] = {", 1)[1].split("};", 1)[0]
        rows = block.strip().splitlines()
        if len(rows) != count:
            raise ValueError(f"{symbol}: unexpected number of upstream vectors")
        for row in rows:
            match = re.fullmatch(r'\s*\{\s*([^"]+),\s*"[^"]*"\s*},\s*', row)
            if not match:
                raise ValueError(f"unrecognized KUnit row: {row}")
            numbers = [number(n.strip()) for n in match[1].split(",")]
            if len(numbers) != arity + 1 or any(n >= 1 << 64 for n in numbers):
                raise ValueError(f"unrecognized KUnit arguments: {row}")
            if arity == 2 and numbers[1] >= 1 << 32:
                raise ValueError("oversized exponent")
            args = ", ".join(f"{n}ULL" for n in numbers[:-1])
            out.extend([f"\tif ({symbol}({args}) != {numbers[-1]}ULL)", "\t\treturn -1;"])
        receipts[symbol] = {"path": str(path), "count": count,
                            "sha256": hashlib.sha256(data).hexdigest()}
    out.extend(["\treturn 0;", "}", ""])
    path = Path("linux-7.3.8/lib/math/foundry_vectors.h")
    with path.open("x") as header:
        header.write("\n".join(out))
    with Path("vectors.json").open("x") as receipt:
        json.dump(receipts, receipt, indent=2)


if __name__ == "__main__":
    vectors()
