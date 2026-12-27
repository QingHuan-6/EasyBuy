"""构建案例索引，支持本地服务或单独加载本机已有的 BGE-M3 权重。"""

import argparse
from pathlib import Path

from app.agent.case_router.index import TEXTS, save


def offline():
    import torch
    from transformers import AutoModel, AutoTokenizer

    path = Path(__file__).resolve().parents[3] / "xzxg-local/models/BAAI/bge-m3"
    torch.set_num_threads(4)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = (
        AutoModel.from_pretrained(
            path,
            local_files_only=True,
            dtype=torch.float16 if device == "cuda" else torch.float32,
        )
        .eval()
        .to(device)
    )

    @torch.inference_mode()
    def encode(batch):
        inputs = tokenizer(
            batch, padding=True, truncation=True, max_length=1024, return_tensors="pt"
        ).to(device)
        return torch.nn.functional.normalize(
            model(**inputs).last_hidden_state[:, 0].float()
        ).tolist()

    return encode


def service(batch):
    from app.rag.vectors import GPU, post

    result = post(GPU + "/v1/embeddings", {"input": batch})["data"]
    if [r["index"] for r in result] != list(range(len(batch))):
        raise ValueError("unexpected embedding order")
    return [r["embedding"] for r in result]


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--offline", action="store_true")
    encode = offline() if cli.parse_args().offline else service
    rows = []
    for pos in range(0, len(TEXTS), 8):
        rows.extend(encode(TEXTS[pos : pos + 8]))
    save(rows)
    print("BGE-M3 cases", len(rows))
