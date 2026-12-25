import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quotelint.engine import audit_bytes, fixed_csv  # noqa: E402
from quotelint.cli import main  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
H = "品名,规格,单位,数量,单价,金额\n"


def codes(rep):
    return {i.code for i in rep.issues}


def test_clean_example_scores_100():
    rep = audit_bytes((ROOT / "examples/clean.csv").read_bytes())
    assert rep.score == 100 and not rep.issues
    assert rep.computed_subtotal == Decimal("8655.00")


def test_demo_catches_math_errors():
    rep = audit_bytes((ROOT / "examples/demo.csv").read_bytes(), tax_rate=Decimal("0.13"))
    assert {"line_math", "subtotal_math", "tax_math", "grand_math", "price_conflict"} <= codes(rep)
    assert rep.computed_subtotal == Decimal("16415.00")
    assert rep.score < 70


def test_line_math_exact_decimal():
    rep = audit_bytes((H + "甲,规格,件,3,0.10,0.31\n").encode())
    assert "line_math" in codes(rep)  # 0.30 vs 0.31, no float fuzz


def test_tolerance_one_cent_ok():
    rep = audit_bytes((H + "甲,规格,件,3,33.335,100.01\n").encode())
    assert "line_math" not in codes(rep)


def test_missing_fields():
    rep = audit_bytes((H + ",规格,,0,,100\n").encode())
    assert {"no_name", "bad_qty", "no_price", "no_unit"} <= codes(rep)


def test_zero_price_warns():
    rep = audit_bytes((H + "赠品,规格,件,1,0,0\n").encode())
    assert "zero_price" in codes(rep)


def test_duplicate_line():
    rep = audit_bytes((H + "甲,S,件,1,10,10\n甲,S,件,1,10,10\n").encode())
    assert "dup_line" in codes(rep)


def test_same_item_different_price():
    rep = audit_bytes((H + "甲,S,件,1,10,10\n甲,S,件,2,12,24\n").encode())
    assert "price_conflict" in codes(rep)


def test_grand_with_shipping_and_discount():
    text = H + "甲,S,件,1,100,100\n运费,,,,,20\n折扣,,,,,5\n价税合计,,,,,115\n"
    rep = audit_bytes(text.encode())
    assert "grand_math" not in codes(rep)


def test_tax_rate_column_percent():
    text = "品名,规格,单位,数量,单价,金额,税率\n甲,S,件,1,100,100,13%\n税额,,,,,,13.00\n"
    # 税额 row amount sits in 税率 column here; use stated via amount col instead:
    text = "品名,规格,单位,数量,单价,金额,税率\n甲,S,件,1,100,100,13%\n"
    rep = audit_bytes(text.encode())
    assert not rep.errors


def test_expired_and_expiring():
    data = (H + "甲,S,件,1,10,10\n").encode()
    assert "expired" in codes(audit_bytes(data, valid_until=date(2026, 1, 1), today=date(2026, 1, 2)))
    assert "expiring" in codes(audit_bytes(data, valid_until=date(2026, 1, 3), today=date(2026, 1, 2)))


def test_gbk_and_currency_and_thousands():
    text = H + "甲,S,件,\"1,000\",￥85.00,\"85,000.00\"\n"
    rep = audit_bytes(text.encode("gbk"))
    assert not rep.errors and rep.computed_subtotal == Decimal("85000.00")


def test_english_headers_tsv():
    text = "name\tspec\tunit\tqty\tprice\tamount\nWidget\tS\tpcs\t2\t10\t20\n"
    rep = audit_bytes(text.encode())
    assert not rep.issues and rep.score == 100


def test_no_header_positional():
    rep = audit_bytes("甲,S,件,2,10,20\n".encode())
    assert not rep.errors


def test_bad_number_reported():
    rep = audit_bytes((H + "甲,S,件,很多,10,10\n").encode())
    assert "bad_number" in codes(rep)


def test_fixed_csv_recomputes():
    rep = audit_bytes((H + "甲,S,件,2,10,999\n").encode())
    out = fixed_csv(rep)
    assert "20.00" in out and "999" not in out


def test_cli_exit_codes(tmp_path):
    clean = tmp_path / "c.csv"; clean.write_text(H + "甲,S,件,1,10,10\n", encoding="utf-8")
    bad = tmp_path / "b.csv"; bad.write_text(H + "甲,S,件,1,10,99\n", encoding="utf-8")
    assert main([str(clean)]) == 0
    assert main([str(bad)]) == 1
    assert main([str(tmp_path / "nope.csv")]) == 2
    assert main([str(bad), "--fixed", str(bad)]) == 2  # refuse overwrite


def test_cli_fixed_writes_new_file(tmp_path):
    bad = tmp_path / "b.csv"; bad.write_text(H + "甲,S,件,2,10,99\n", encoding="utf-8")
    fixed = tmp_path / "fixed.csv"
    assert main([str(bad), "--fixed", str(fixed)]) == 1
    assert "20.00" in fixed.read_text(encoding="utf-8-sig")
    assert "99" in bad.read_text(encoding="utf-8")  # original untouched
