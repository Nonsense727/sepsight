"""Small, local retriever over the Mongolian knowledge base (app/rag/kb/*.md).

The corpus is a few dozen hand-written chunks, so retrieval is deterministic and free:
  score = TF-IDF cosine (character 3-5-grams, works for Cyrillic without a stemmer)
        + 0.35 per tag shared with the alert (SHAP driver base features, NEWS2 parts, level).
Chunk format:  ## [id] title / tags: a, b / source: ... / text
"""
import hashlib
import re
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

KB_DIR = Path(__file__).with_name("kb")


class KB:
    def __init__(self, kb_dir: Path = KB_DIR):
        self.chunks = []
        raw = ""
        for f in sorted(kb_dir.glob("*.md")):
            text = f.read_text(encoding="utf-8")
            raw += text
            for block in text.split("\n## ")[1:]:
                head, *lines = block.strip().split("\n")
                m = re.match(r"\[([\w-]+)\]\s*(.*)", head)
                meta = {"tags": [], "source": ""}
                body = []
                for ln in lines:
                    if ln.startswith("tags:"):
                        meta["tags"] = [t.strip() for t in ln[5:].split(",") if t.strip()]
                    elif ln.startswith("source:"):
                        meta["source"] = ln[7:].strip()
                    elif ln.strip():
                        body.append(ln.strip())
                self.chunks.append({"id": m.group(1), "title": m.group(2), **meta, "text": " ".join(body)})
        self.version = hashlib.sha1(raw.encode()).hexdigest()[:10]
        self.by_id = {c["id"]: c for c in self.chunks}
        self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        self.mat = self.vec.fit_transform([c["title"] + " " + c["text"] for c in self.chunks])

    def retrieve(self, query: str, tags: list[str], k: int = 5, must: list[str] = ()) -> list[dict]:
        sim = cosine_similarity(self.vec.transform([query]), self.mat)[0]
        tagset = set(tags)
        scored = sorted(((sim[i] + 0.35 * len(tagset & set(c["tags"])), c["id"]) for i, c in enumerate(self.chunks)), reverse=True)
        ids = list(dict.fromkeys([*must, *[cid for _, cid in scored]]))[:k]
        return [self.by_id[i] for i in ids]
