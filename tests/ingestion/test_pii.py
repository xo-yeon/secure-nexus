from __future__ import annotations

from securenexus.ingestion.pii import scan_pii


def test_scan_pii_counts_without_values() -> None:
    counts = scan_pii("연락처 010-1234-5678, 900101-1234567, a@b.co")
    assert counts == {"phone": 1, "rrn": 1, "email": 1}


def test_scan_pii_card_requires_luhn() -> None:
    assert scan_pii("4111 1111 1111 1111")["card"] == 1
    assert scan_pii("4111-1111-1111-1111")["card"] == 1
    assert "card" not in scan_pii("1234 5678 9012 3456")


def test_scan_pii_clean_text_returns_empty() -> None:
    assert scan_pii("보스 X 3페이즈 패턴과 ITEM_SWORD_0042 드롭률 안내") == {}
