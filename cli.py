"""QuoteLint CLI. Read-only by default; --fixed writes a new file only."""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .engine import audit_bytes, fixed_csv, parse_date

LEVEL_LABEL = {"error": "错误", "warn": "警告", "info": "提示"}


def render_text(rep, source: str) -> str:
    out = [f"QuoteLint 报价单体检：{source}",
           f"明细 {len(rep.lines)} 行 · 复算小计 {rep.computed_subtotal} · 健康分 {rep.score}/100"]
    if rep.stated:
        out.append("表内合计：" + "，".join(f"{k}={v}" for k, v in rep.stated.items()))
    if not rep.issues:
        out.append("✓ 没发现问题，可以发。")
    for i in rep.issues:
        out.append(f"[{LEVEL_LABEL[i.level]}] {i.message}")
    return "\n".join(out)


def render_md(rep, source: str) -> str:
    out = [f"# 报价单体检报告：{source}", "",
           f"- 明细：{len(rep.lines)} 行", f"- 复算小计：{rep.computed_subtotal}",
           f"- 健康分：{rep.score}/100", ""]
    if not rep.issues:
        out.append("✓ 没发现问题，可以发。")
    for i in rep.issues:
        out.append(f"- **{LEVEL_LABEL[i.level]}** {i.message}")
    return "\n".join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="quotelint", description="QuoteLint 报价单体检（纯本地、零依赖、默认只读）")
    p.add_argument("file", help="报价单 CSV/TSV")
    p.add_argument("--format", choices=("text", "md", "json"), default="text")
    p.add_argument("-o", "--output", help="报告写到文件（默认打印）")
    p.add_argument("--tax-rate", help="税率，如 13%% 或 0.13，用于复算税额")
    p.add_argument("--valid-until", help="报价有效期 YYYY-MM-DD，过期会报错")
    p.add_argument("--fixed", metavar="PATH", help="写一份金额复算修正的副本（拒绝覆盖原文件）")
    args = p.parse_args(argv)

    src = Path(args.file)
    if not src.is_file():
        print(f"文件不存在：{src}", file=sys.stderr)
        return 2
    if args.fixed and Path(args.fixed).resolve() == src.resolve():
        print("拒绝覆盖原文件：--fixed 请给一个新文件名", file=sys.stderr)
        return 2
    kw = {}
    if args.tax_rate:
        s = args.tax_rate.strip().rstrip("%")
        try:
            kw["tax_rate"] = Decimal(s) / 100 if args.tax_rate.strip().endswith("%") else Decimal(s)
        except InvalidOperation:
            print(f"税率读不出：{args.tax_rate!r}", file=sys.stderr)
            return 2
    if args.valid_until:
        try:
            kw["valid_until"] = parse_date(args.valid_until)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 2
    rep = audit_bytes(src.read_bytes(), **kw)
    if args.format == "json":
        text = json.dumps({
            "source": str(src), "lines": len(rep.lines), "score": rep.score,
            "computed_subtotal": str(rep.computed_subtotal),
            "stated": {k: str(v) for k, v in rep.stated.items()},
            "issues": [{"level": i.level, "code": i.code, "row": i.row, "message": i.message}
                       for i in rep.issues]}, ensure_ascii=False, indent=2)
    elif args.format == "md":
        text = render_md(rep, str(src))
    else:
        text = render_text(rep, str(src))
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    if args.fixed:
        Path(args.fixed).write_text(fixed_csv(rep), encoding="utf-8-sig")
        print(f"已写修正副本：{args.fixed}（原文件未改）", file=sys.stderr)
    return 1 if (rep.errors or rep.warns) else 0


if __name__ == "__main__":
    raise SystemExit(main())
