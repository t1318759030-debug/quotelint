"""QuoteLint engine: local, zero-dependency quotation auditor.

Checks a CSV/TSV quotation before it is sent: line math (qty x price),
stated subtotal/tax/grand-total reconciliation, duplicates, same item at
different prices, missing units, zero/negative values and expiry.
Money uses Decimal; never floats. Read-only by default.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CENT = Decimal("0.01")
TOL = Decimal("0.005")  # amounts are 2dp: a 1-cent diff is a real error

HEADER_ALIASES = {
    "name": {"品名", "产品", "产品名称", "项目", "项目名称", "名称", "货物", "服务", "name", "item", "product", "description"},
    "spec": {"规格", "规格型号", "型号", "spec", "model"},
    "unit": {"单位", "unit"},
    "qty": {"数量", "qty", "quantity", "count"},
    "price": {"单价", "含税单价", "不含税单价", "价格", "price", "unit_price", "unit price"},
    "amount": {"金额", "小计金额", "行金额", "总价", "amount", "line_total", "total"},
    "tax_rate": {"税率", "tax_rate", "tax rate", "vat"},
    "note": {"备注", "说明", "note", "remark"},
}
# Rows whose name is one of these are stated totals, not line items.
TOTAL_KINDS = {
    "小计": "subtotal", "合计": "subtotal", "金额合计": "subtotal", "subtotal": "subtotal",
    "税额": "tax", "增值税": "tax", "tax": "tax",
    "价税合计": "grand", "总计": "grand", "应付合计": "grand", "grand total": "grand", "total": "grand",
    "运费": "shipping", "运输费": "shipping", "shipping": "shipping",
    "折扣": "discount", "优惠": "discount", "discount": "discount",
}
FULLWIDTH = str.maketrans("０１２３４５６７８９．，％￥", "0123456789.,%¥")


@dataclass
class Issue:
    level: str  # error | warn | info
    code: str
    message: str
    row: int | None = None


@dataclass
class Line:
    row: int
    name: str
    spec: str = ""
    unit: str = ""
    qty: Decimal | None = None
    price: Decimal | None = None
    amount: Decimal | None = None
    tax_rate: Decimal | None = None
    note: str = ""
    raw: dict = field(default_factory=dict)

    @property
    def expected(self) -> Decimal | None:
        if self.qty is None or self.price is None:
            return None
        return (self.qty * self.price).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Report:
    lines: list[Line]
    issues: list[Issue]
    stated: dict[str, Decimal]
    computed_subtotal: Decimal
    score: int

    @property
    def errors(self): return [i for i in self.issues if i.level == "error"]
    @property
    def warns(self): return [i for i in self.issues if i.level == "warn"]


def _num(text: str) -> Decimal | None:
    if text is None:
        return None
    s = str(text).translate(FULLWIDTH).strip().replace(",", "").replace("¥", "").replace("元", "").strip()
    if s in ("", "-", "—"):
        return None
    pct = s.endswith("%")
    if pct:
        s = s[:-1]
    try:
        v = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"不是数字: {text!r}")
    return v / 100 if pct else v


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def parse(text: str) -> tuple[list[Line], dict[str, Decimal], list[Issue]]:
    issues: list[Issue] = []
    sample = text[:2048]
    delim = "\t" if sample.count("\t") > sample.count(",") else ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    if not rows:
        return [], {}, [Issue("error", "empty", "文件是空的，没有报价行")]
    header = [c.strip().lower() for c in rows[0]]
    colmap: dict[str, int] = {}
    for idx, h in enumerate(header):
        for field_name, aliases in HEADER_ALIASES.items():
            if h in aliases and field_name not in colmap:
                colmap[field_name] = idx
    has_header = "name" in colmap and ("qty" in colmap or "price" in colmap)
    if not has_header:
        colmap = {"name": 0, "spec": 1, "unit": 2, "qty": 3, "price": 4, "amount": 5}
        data_rows = rows
        first_row_no = 1
    else:
        data_rows = rows[1:]
        first_row_no = 2

    def cell(r, key):
        i = colmap.get(key)
        return r[i].strip() if i is not None and i < len(r) else ""

    lines: list[Line] = []
    stated: dict[str, Decimal] = {}
    for off, r in enumerate(data_rows):
        row_no = first_row_no + off
        name = cell(r, "name")
        kind = TOTAL_KINDS.get(name.strip().lower().replace(" ", "").replace("：", "").replace(":", ""))
        # 'total'/'合计' in amount column position is ambiguous only as a name; treat as stated.
        if kind:
            raw_amt = cell(r, "amount") or (r[-1].strip() if r else "")
            try:
                amt = _num(raw_amt)
            except ValueError:
                amt = None
            if amt is None:
                issues.append(Issue("warn", "total_unreadable", f"第{row_no}行「{name}」金额读不出：{raw_amt!r}", row_no))
            else:
                stated[kind] = abs(amt) if kind == "discount" else amt
            continue
        line = Line(row=row_no, name=name, spec=cell(r, "spec"), unit=cell(r, "unit"),
                    note=cell(r, "note"), raw={k: cell(r, k) for k in colmap})
        for key in ("qty", "price", "amount", "tax_rate"):
            raw = cell(r, key)
            if raw == "":
                continue
            try:
                setattr(line, key, _num(raw))
            except ValueError:
                issues.append(Issue("error", "bad_number", f"第{row_no}行 {key} 不是数字：{raw!r}", row_no))
        # tax_rate given as 13 (meaning 13%) -> normalize, but 0.13 stays.
        if line.tax_rate is not None and line.tax_rate > 1:
            line.tax_rate = line.tax_rate / 100
        lines.append(line)
    return lines, stated, issues


def audit(lines, stated, parse_issues=(), *, tax_rate=None, valid_until=None, today=None) -> Report:
    issues = list(parse_issues)
    today = today or date.today()
    if not lines:
        issues.append(Issue("error", "no_lines", "没有报价明细行"))
    seen: dict[tuple, Line] = {}
    price_by_item: dict[tuple, set] = {}
    computed = Decimal("0")
    for ln in lines:
        tag = f"第{ln.row}行「{ln.name or '(无品名)'}」"
        if not ln.name:
            issues.append(Issue("error", "no_name", f"第{ln.row}行没有品名", ln.row))
        if ln.qty is None:
            issues.append(Issue("error", "no_qty", f"{tag}缺数量", ln.row))
        elif ln.qty <= 0:
            issues.append(Issue("error", "bad_qty", f"{tag}数量为 {ln.qty}，应大于 0", ln.row))
        if ln.price is None:
            issues.append(Issue("error", "no_price", f"{tag}缺单价", ln.row))
        elif ln.price < 0:
            issues.append(Issue("error", "bad_price", f"{tag}单价为负数 {ln.price}", ln.row))
        elif ln.price == 0:
            issues.append(Issue("warn", "zero_price", f"{tag}单价为 0，是赠品请在备注写明", ln.row))
        if not ln.unit:
            issues.append(Issue("warn", "no_unit", f"{tag}缺单位（张/㎡/套…），客户容易误解数量口径", ln.row))
        exp = ln.expected
        if exp is not None:
            computed += exp
            if ln.amount is None:
                issues.append(Issue("warn", "no_amount", f"{tag}缺金额，应为 {exp}", ln.row))
            elif abs(ln.amount - exp) > TOL:
                issues.append(Issue("error", "line_math",
                    f"{tag}金额算错：{ln.qty} × {ln.price} = {exp}，表里写 {ln.amount}，差 {ln.amount - exp}", ln.row))
        key = (ln.name, ln.spec, ln.qty, ln.price)
        if ln.name and key in seen:
            issues.append(Issue("warn", "dup_line", f"{tag}与第{seen[key].row}行完全重复（同品名/规格/数量/单价）", ln.row))
        elif ln.name:
            seen[key] = ln
        if ln.name and ln.price is not None:
            price_by_item.setdefault((ln.name, ln.spec), set()).add(ln.price)
    for (name, spec), prices in price_by_item.items():
        if len(prices) > 1:
            issues.append(Issue("warn", "price_conflict",
                f"「{name}{(' ' + spec) if spec else ''}」出现多个单价：{', '.join(str(p) for p in sorted(prices))}，确认不是笔误"))
    computed = computed.quantize(CENT)
    if "subtotal" in stated and abs(stated["subtotal"] - computed) > TOL:
        issues.append(Issue("error", "subtotal_math",
            f"小计对不上：明细复算 {computed}，表里写 {stated['subtotal']}，差 {stated['subtotal'] - computed}"))
    rate = tax_rate
    if rate is not None and rate > 1:
        rate = rate / 100
    rates = {ln.tax_rate for ln in lines if ln.tax_rate is not None}
    if len(rates) > 1:
        issues.append(Issue("info", "multi_tax_rate", f"明细里有多个税率：{', '.join(str(r) for r in sorted(rates))}"))
    expected_tax = None
    if rate is not None:
        expected_tax = (computed * rate).quantize(CENT, rounding=ROUND_HALF_UP)
    elif rates and len(rates) == 1:
        expected_tax = (computed * next(iter(rates))).quantize(CENT, rounding=ROUND_HALF_UP)
    if "tax" in stated and expected_tax is not None and abs(stated["tax"] - expected_tax) > TOL:
        issues.append(Issue("error", "tax_math",
            f"税额对不上：{computed} 按税率复算应为 {expected_tax}，表里写 {stated['tax']}，差 {stated['tax'] - expected_tax}"))
    if "grand" in stated:
        tax_part = stated.get("tax", expected_tax or Decimal("0"))
        expect_grand = (computed + tax_part + stated.get("shipping", Decimal("0"))
                        - stated.get("discount", Decimal("0"))).quantize(CENT)
        if abs(stated["grand"] - expect_grand) > TOL:
            issues.append(Issue("error", "grand_math",
                f"价税合计对不上：复算 {expect_grand}（小计 {computed} + 税 {tax_part}"
                f" + 运费 {stated.get('shipping', 0)} - 折扣 {stated.get('discount', 0)}），"
                f"表里写 {stated['grand']}，差 {stated['grand'] - expect_grand}"))
    if valid_until is not None:
        if valid_until < today:
            issues.append(Issue("error", "expired", f"报价有效期 {valid_until} 已过期（今天 {today}），发出去前先更新"))
        elif (valid_until - today).days <= 3:
            issues.append(Issue("warn", "expiring", f"报价有效期 {valid_until} 只剩 {(valid_until - today).days} 天"))
    score = max(0, 100 - 12 * len([i for i in issues if i.level == "error"])
                - 4 * len([i for i in issues if i.level == "warn"])
                - 1 * len([i for i in issues if i.level == "info"]))
    return Report(lines=lines, issues=issues, stated=stated, computed_subtotal=computed, score=score)


def audit_bytes(data: bytes, **kw) -> Report:
    lines, stated, issues = parse(_decode(data))
    return audit(lines, stated, issues, **kw)


def parse_date(text: str) -> date:
    text = text.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"日期格式应为 YYYY-MM-DD：{text!r}")


def fixed_csv(report: Report) -> str:
    """Corrected copy: amounts recomputed; stated totals recomputed. Original untouched."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["品名", "规格", "单位", "数量", "单价", "金额", "备注"])
    for ln in report.lines:
        w.writerow([ln.name, ln.spec, ln.unit,
                    "" if ln.qty is None else format(ln.qty.normalize(), "f"),
                    "" if ln.price is None else format(ln.price, "f"),
                    "" if ln.expected is None else format(ln.expected, "f"), ln.note])
    w.writerow(["合计", "", "", "", "", format(report.computed_subtotal, "f"), "QuoteLint 复算"])
    return out.getvalue()
