from contextlib import nullcontext

from app.ingest.documents import split
from app.rag import knowledge as kb
from app.rag.knowledge_fusion import excerpt, fuse


def test_rrf_preserves_eligibility_and_fallback():
    rows = [{"chunk_id": x} for x in "abc"]
    assert fuse(rows, {}) == rows
    assert [
        r["chunk_id"] for r in fuse(rows, {"removed": 0.99, "b": 0.92})
    ] == ["b", "a", "c"]
    assert fuse([], {"x": 0.9}) == []


def test_document_retains_late_evidence():
    text = "说明文字" * 110 + "保修期限是两年。"
    [(title, body)] = split("保修", text, "product_detail")
    assert body == text
    output = excerpt(body, ["保修期限"])
    assert len(output) == 160 and output in body and "两年" in output
    assert excerpt(body, ["配色"]) == body[:160]
    assert excerpt("短文", []) == "短文"


def test_knowledge_api(monkeypatch):
    rows = [
        dict(
            chunk_id=k,
            title="保修",
            source="doc",
            snippet="介绍" * 120 + "保修期限两年",
        )
        for k in "ab"
    ]

    class Store:
        def all(self, *args):
            return rows.copy()

    monkeypatch.setattr(kb, "db", lambda: nullcontext(Store()))
    monkeypatch.setattr(kb, "products", lambda d: [])
    monkeypatch.setattr(kb, "recall", lambda *args: {"b": 0.98})
    items = kb.knowledge({"query": "保修期限", "top_k": 1})["items"]
    assert len(items) == 1 and items[0]["chunkId"] == "b"
    assert "两年" in items[0]["snippet"]

