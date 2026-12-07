import hashlib
import logging
import math
from pathlib import Path
from typing import Any, List
import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.config import settings

logger = logging.getLogger("mediagent.rag")


class LocalClinicalFallbackEmbedding(EmbeddingFunction):
    """Lightweight deterministic trigram+token hashing embedding used only if ONNX/HF embeddings are unavailable offline."""

    def __init__(self, dims: int = 384):
        self.dims = dims

    def __call__(self, input: Documents) -> Embeddings:
        vectors: Embeddings = []
        for doc in input:
            vec = [0.0] * self.dims
            tokens = (doc or "").lower().split()
            for tok in tokens:
                h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16)
                idx = h % self.dims
                vec[idx] += 1.0
                if len(tok) >= 4:
                    for i in range(len(tok) - 2):
                        tri = tok[i : i + 3]
                        th = int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16)
                        vec[th % self.dims] += 0.35
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


class MedicalRAGService:
    """Handles PDF extraction, LangChain text splitting, ChromaDB indexing, and patient-scoped retrieval."""

    def __init__(self):
        self.client = chromadb.PersistentClient(path=str(settings.chroma_path))
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=750,
            chunk_overlap=120,
            separators=["\n\n", "\n", ". ", " ", ""],
        )
        self.embedding_backend = "chromadb_default"
        try:
            self.collection = self.client.get_or_create_collection(
                name="mediagent_medical_records",
                metadata={"hnsw:space": "cosine"},
            )
            # Probe once to verify default ONNX embedding model is usable locally
            if self.collection.count() == 0:
                self.collection.query(query_texts=["health check"], n_results=1)
        except Exception as exc:
            logger.warning("Default Chroma embedding unavailable (%s); using local deterministic fallback.", exc)
            self.embedding_backend = "local_hash_fallback"
            self.collection = self.client.get_or_create_collection(
                name="mediagent_medical_records_local",
                embedding_function=LocalClinicalFallbackEmbedding(),
                metadata={"hnsw:space": "cosine"},
            )

    def extract_pdf_text(self, pdf_path: Path) -> str:
        reader = PdfReader(str(pdf_path))
        pages: List[str] = []
        for idx, page in enumerate(reader.pages):
            txt = page.extract_text() or ""
            if txt.strip():
                pages.append(f"[Page {idx + 1}]\n{txt.strip()}")
        return "\n\n".join(pages).strip()

    def index_report(
        self,
        patient_id: int,
        report_id: int,
        title: str,
        report_type: str,
        text_content: str,
    ) -> int:
        if not text_content.strip():
            return 0
        chunks = self.splitter.split_text(text_content)
        if not chunks:
            return 0

        ids = [f"patient_{patient_id}_report_{report_id}_chunk_{i}" for i in range(len(chunks))]
        metadatas = [
            {
                "patient_id": int(patient_id),
                "report_id": int(report_id),
                "title": title,
                "report_type": report_type,
                "chunk_index": i,
            }
            for i in range(len(chunks))
        ]
        self.collection.upsert(ids=ids, documents=chunks, metadatas=metadatas)
        return len(chunks)

    def retrieve_patient_context(
        self,
        patient_id: int,
        query: str,
        top_k: int = 5,
    ) -> List[dict[str, Any]]:
        total = self.collection.count()
        if total == 0:
            return []
        try:
            res = self.collection.query(
                query_texts=[query],
                n_results=min(top_k, total),
                where={"patient_id": int(patient_id)},
            )
        except Exception as exc:
            logger.warning("Chroma query failed for patient %s: %s", patient_id, exc)
            return []

        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        results: List[dict[str, Any]] = []
        for i, doc in enumerate(docs):
            meta = metas[i] if i < len(metas) else {}
            dist = dists[i] if i < len(dists) else None
            results.append(
                {
                    "text": doc,
                    "title": meta.get("title", "Medical Report"),
                    "report_id": meta.get("report_id"),
                    "report_type": meta.get("report_type", ""),
                    "chunk_index": meta.get("chunk_index", 0),
                    "relevance_score": round(max(0.0, 1.0 - float(dist)), 3) if dist is not None else 0.75,
                }
            )
        return results

    def stats(self) -> dict[str, Any]:
        return {
            "collection_name": self.collection.name,
            "indexed_chunks": self.collection.count(),
            "embedding_backend": self.embedding_backend,
            "persist_dir": str(settings.chroma_path),
        }


rag_service = MedicalRAGService()
