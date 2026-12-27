import base64
import hashlib
import io
from urllib.parse import urlsplit

import requests
import torch
import torch.nn.functional as F
from PIL import Image, ImageOps
from transformers import (AutoModel, AutoModelForSequenceClassification, AutoTokenizer,
                          AutoProcessor, Qwen3VLModel)


def image_from(source, cache):
    if source.startswith("data:image/"):
        raw = base64.b64decode(source.split(",", 1)[1], validate=True)
    else:
        # Only the demo catalog host is allowed. User uploads arrive as data URIs.
        u = urlsplit(source)
        if u.scheme != "https" or u.netloc != "images.unsplash.com":
            raise ValueError("unsupported remote image host")
        cache.mkdir(exist_ok=True)
        target = cache / hashlib.sha256(source.encode()).hexdigest()
        if target.exists():
            raw = target.read_bytes()
        else:
            with requests.get(source, stream=True, timeout=8, allow_redirects=False) as r:
                if r.status_code != 200:
                    raise ValueError("catalog image unavailable")
                raw = r.raw.read(12 * 1024**2 + 1)
            if len(raw) > 12 * 1024**2:
                raise ValueError("oversized image")
            Image.open(io.BytesIO(raw)).verify()
            target.write_bytes(raw)
    with Image.open(io.BytesIO(raw)) as im:
        if im.width * im.height > 24000000:
            raise ValueError("oversized image")
        return ImageOps.exif_transpose(im).convert("RGB")


def load(models):
    torch.set_num_threads(4)
    text_dir = models / "BAAI/bge-m3"
    rank_dir = models / "BAAI/bge-reranker-v2-m3"
    vision_dir = models / "Qwen/Qwen3-VL-Embedding-2B"
    options = dict(local_files_only=True, dtype=torch.float16)
    tok = AutoTokenizer.from_pretrained(text_dir, local_files_only=True)
    enc = AutoModel.from_pretrained(text_dir, **options).eval().cuda()
    rtok = AutoTokenizer.from_pretrained(rank_dir, local_files_only=True)
    ranker = AutoModelForSequenceClassification.from_pretrained(rank_dir, **options).eval().cuda()
    processor = AutoProcessor.from_pretrained(vision_dir, local_files_only=True)
    vision = Qwen3VLModel.from_pretrained(vision_dir, local_files_only=True,
                                         dtype=torch.bfloat16).eval().cuda()

    def embed_image(im):
        im.thumbnail((768, 768))
        messages = [{"role": "system", "content": "Represent the user's input."},
                    {"role": "user", "content": [{"type": "image"}]}]
        prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = processor(text=[prompt], images=[im], return_tensors="pt",
                           add_special_tokens=False).to("cuda")
        inputs["pixel_values"] = inputs["pixel_values"].bfloat16()
        hidden = vision(**inputs, use_cache=False).last_hidden_state
        return F.normalize(hidden[:, -1, :512].float())[0].tolist()

    @torch.inference_mode()
    def infer(path, body):
        if path == "/v1/embeddings":
            texts = body["input"]
            if not isinstance(texts, list) or not 1 <= len(texts) <= 10:
                raise ValueError("invalid batch")
            inputs = tok(texts, padding=True, truncation=True, max_length=1024, return_tensors="pt").to("cuda")
            vectors = F.normalize(enc(**inputs).last_hidden_state[:, 0].float()).tolist()
            return {"data": [{"index": i, "embedding": v} for i, v in enumerate(vectors)]}
        if path == "/api/v1/services/rerank/text-rerank/text-rerank":
            docs, query = body["input"]["documents"], body["input"]["query"]
            scores = []
            for start in range(0, len(docs), 8):
                batch = docs[start:start+8]
                inputs = rtok([query] * len(batch), batch, padding=True, truncation=True,
                              max_length=512, return_tensors="pt").to("cuda")
                scores.extend(ranker(**inputs).logits.float().view(-1).sigmoid().tolist())
            order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
            top = order[:body["parameters"]["top_n"]]
            return {"output": {"results": [{"index": i, "relevance_score": scores[i]} for i in top]}}
        if path == "/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding":
            source = body["input"]["contents"][0]["image"]
            vector = embed_image(image_from(source, models.parent / "catalog-cache"))
            return {"output": {"embeddings": [{"embedding": vector}]}}
        raise ValueError("unknown route")

    with torch.inference_mode():
        embed_image(Image.new("RGB", (128, 128)))
    return infer
