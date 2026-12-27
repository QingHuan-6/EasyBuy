from app.core.errors import require
from app.core.values import js, public, sha, uid
from app.ingest import documents as ingest


def document(d, mid, b, parse):
    require(mid.strip(), "empty_merchant_id", "管理员入库必须指定 merchant_id", 400)
    if parse:
        title, raw, kind = ingest.parse(b)
    else:
        title = (b.get("title") or "").strip()
        raw = (b.get("content") or "").strip()
        require(title and raw, "empty_document", "资料标题和内容不能为空", 400)
        kind = b.get("doc_type") or "product_detail"
    digest = sha(raw)
    existing = d.one(
        "select * from knowledge_documents where merchant_id=%s and content_hash=%s",
        mid,
        digest,
    )
    duplicate = bool(existing and not b.get("force_reindex"))
    if not duplicate:
        docid = uid("doc")
        chunks = ingest.split(title, raw, kind)
        d.insert(
            "knowledge_documents",
            document_id=docid,
            merchant_id=mid,
            title=title,
            doc_type=kind,
            content=raw,
            status="active",
            chunk_count=len(chunks),
            source_url=b.get("source_url", ""),
            content_hash=digest,
            metadata_json=js(b.get("metadata", {})),
        )
        for n, (heading, x) in enumerate(chunks):
            d.insert(
                "knowledge_chunks",
                chunk_id=uid("ck"),
                title=heading,
                snippet=x,
                source=docid,
                sort_order=(n + 1) * 10,
            )
        existing = d.one(
            "select * from knowledge_documents where document_id=%s", docid
        )
    result = public(existing)
    for key in ["metadata_json", "metadata", "updated_at", "content"]:
        result.pop(key, None)
    return (
        dict(document=result, duplicate=duplicate, text_runes=len(raw))
        if parse
        else result
    )
