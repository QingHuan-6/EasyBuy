"""Document normalization, FAQ recognition and overlapping chunk generation."""

import html
import ipaddress
import json
import re
import socket
from urllib.parse import urlsplit

import urllib3

from app.core.errors import fail, require


def fetch(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ("http", "https")
        or parsed.username
        or not parsed.hostname
        or parsed.port not in (None, 80, 443)
    ):
        fail("parse_ingestion_failed", "请提供公开网页地址")
    host = parsed.hostname.encode("idna").decode()
    tls = parsed.scheme == "https"
    port = parsed.port or (443 if tls else 80)
    try:
        address = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0][4][0]
        ip = ipaddress.ip_address(address)
        if not ip.is_global or ip.is_multicast:
            fail("parse_ingestion_failed", "仅支持公网地址")
        # Bind the connection to the checked address while retaining TLS hostname checks.
        pool = (
            urllib3.HTTPSConnectionPool(
                address, port, server_hostname=host, assert_hostname=host
            )
            if tls
            else urllib3.HTTPConnectionPool(address, port)
        )
        with pool:
            path = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
            with pool.urlopen(
                "GET",
                path,
                headers={"Host": host, "User-Agent": "xzxg-shop-rag-ingest/1.0"},
                preload_content=False,
                redirect=False,
                retries=False,
                timeout=8,
            ) as response:
                if not 200 <= response.status < 300:
                    fail("parse_ingestion_failed", "无法读取网页")
                data = response.read(2097153)
                if len(data) > 2097152:
                    fail("parse_ingestion_failed", "文档过大")
                return data.decode("utf8", "replace")
    except (OSError, urllib3.exceptions.HTTPError):
        fail("parse_ingestion_failed", "无法读取网页")


def flatten(value, key=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from flatten(v, key + "." + k if key else k)
    elif isinstance(value, list):
        for n, v in enumerate(value):
            yield from flatten(v, f"{key}[{n}]")
    elif value is not None and str(value).strip():
        yield (
            key + ": " + (str(value).lower() if isinstance(value, bool) else str(value))
        )


def parse(b):
    raw = next(
        (b[k] for k in ("content", "html", "json_text") if (b.get(k) or "").strip()), ""
    )
    source = (b.get("source_type") or "").strip().lower()
    url = (b.get("source_url") or "").strip()
    if not raw and url:
        raw = fetch(url)
        if source in ("", "text"):
            if url.lower().endswith((".json", ".jsonl")):
                source = "json"
            elif re.search("<html|<body", raw, re.I):
                source = "html"
    kind = "unstructured_note"
    if source in ("html", "web", "page") or (not source and b.get("html")):
        raw = html.unescape(
            re.sub(
                r"<[^>]+>",
                "\n",
                re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", "\n", raw),
            )
        )
        kind = "web_article"
    elif source in ("json", "jsonl") or (not source and b.get("json_text")):
        try:
            raw = "\n".join(flatten(json.loads(raw)))
        except json.JSONDecodeError:
            pass
        kind = "structured_note"
    raw = "\n".join(
        re.sub(r"[ \t\f\v]+", " ", s.strip()) for s in raw.splitlines() if s.strip()
    )[:120000]
    require(raw, "parse_ingestion_failed", "empty parsed text", 400)
    return (b.get("title") or "").strip() or raw.splitlines()[0][:80], raw, kind


def split_block(text):
    chunks = [text]
    if len(text) > 800:
        for sep in "。？！；\n，、":
            if sep not in text:
                continue
            chunks = []
            current = ""
            for part in text.split(sep):
                if not part.strip():
                    continue
                part = part.strip() + ("" if sep == "\n" else sep)
                if current and len(current) + len(part) > 800:
                    chunks.append(current.strip())
                    current = current.strip()
                    if len(current) > 100:
                        current = current[-100:] + "\n"
                current += part
            if current:
                chunks.append(current.strip())
            break
    for chunk in chunks:
        while len(chunk) > 800:
            yield chunk[:800].strip()
            chunk = chunk[700:]
        if chunk.strip():
            yield chunk.strip()


def split(title, raw, kind):
    clean = re.sub(
        r"\n{3,}", "\n\n", "\n".join(s.strip() for s in raw.splitlines())
    ).strip()
    blocks = []
    if kind == "faq":
        pair = []
        for s in clean.splitlines() + ["Q:"]:
            if s.startswith(("Q:", "问：", "问题：")):
                if len(pair) > 1:
                    blocks.append("\n".join(pair))
                pair = [s]
            elif s and pair:
                pair.append(s)
        if blocks:
            title += " / FAQ"
    if not blocks:
        blocks = clean.split("\n\n")
    # 保存完整片段供关键词和向量索引使用。展示长度由检索出口控制。
    return [(title, x) for block in blocks for x in split_block(block)] or [
        (title, clean)
    ]
