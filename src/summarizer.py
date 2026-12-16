"""AI summarization (fine-tuned BART), long-document chunking, and key information extraction."""

import os
import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

MODEL_DIR = Path(
    os.environ.get(
        "MODEL_PATH", str(Path(__file__).resolve().parent.parent / "bart-base")
    )
)

LENGTH_PRESETS: Dict[str, Tuple[int, int]] = {
    "short": (20, 65),
    "medium": (45, 130),
    "long": (90, 220),
}

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "could", "did", "do", "does",
    "doing", "down", "during", "each", "few", "for", "from", "further", "had",
    "has", "have", "having", "he", "her", "here", "hers", "herself", "him",
    "himself", "his", "how", "i", "if", "in", "into", "is", "it", "its", "itself",
    "just", "me", "more", "most", "my", "myself", "no", "nor", "not", "now", "of",
    "off", "on", "once", "only", "or", "other", "our", "ours", "ourselves", "out",
    "over", "own", "same", "she", "should", "so", "some", "such", "than", "that",
    "the", "their", "theirs", "them", "themselves", "then", "there", "these",
    "they", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "whom", "why", "will", "with", "would", "you", "your", "yours", "yourself",
    "yourselves", "also", "may", "might", "must", "shall", "use", "using", "used",
    "one", "two", "three", "first", "second", "many", "much", "well", "like",
}

_tokenizer = None
_model = None


def get_model_and_tokenizer():
    """Lazy-load the fine-tuned BART model and tokenizer from ./bart-base."""
    global _tokenizer, _model
    if _tokenizer is None or _model is None:
        if not MODEL_DIR.exists():
            raise FileNotFoundError(
                f"Model directory not found at {MODEL_DIR}. Expected fine-tuned bart-base weights."
            )
        _tokenizer = AutoTokenizer.from_pretrained(str(MODEL_DIR))
        _model = AutoModelForSeq2SeqLM.from_pretrained(str(MODEL_DIR))
        _model.eval()
    return _tokenizer, _model


def split_sentences(text: str) -> List[str]:
    """Split text into clean sentences without requiring external NLTK corpora downloads."""
    raw = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [s.strip() for s in raw if len(s.strip()) > 3]


def chunk_text_by_tokens(
    text: str, tokenizer, max_chunk_tokens: int = 450, overlap_tokens: int = 40
) -> List[str]:
    """Split long text into overlapping token chunks so BART never drops tail content."""
    token_ids = tokenizer.encode(text, add_special_tokens=False)
    if len(token_ids) <= max_chunk_tokens:
        return [text]

    chunks: List[str] = []
    step = max(1, max_chunk_tokens - overlap_tokens)
    for start in range(0, len(token_ids), step):
        window = token_ids[start : start + max_chunk_tokens]
        chunk_str = tokenizer.decode(window, skip_special_tokens=True).strip()
        if chunk_str:
            chunks.append(chunk_str)
        if start + max_chunk_tokens >= len(token_ids):
            break
    return chunks


def _generate_raw_summary(text: str, min_len: int, max_len: int) -> str:
    """Run BART beam-search generation on a single chunk without expanding short text."""
    tokenizer, model = get_model_and_tokenizer()
    inputs = tokenizer(
        text,
        max_length=512,
        truncation=True,
        return_tensors="pt",
    )
    input_len = int(inputs["input_ids"].shape[1])

    # Strictly cap output below input length so the model never pads/hallucinates extra words
    effective_max = max(10, min(max_len, int(input_len * 0.75)))
    effective_min = min(min_len, max(4, int(effective_max * 0.4)))

    with torch.no_grad():
        summary_ids = model.generate(
            inputs["input_ids"],
            num_beams=4,
            max_length=effective_max,
            min_length=effective_min,
            no_repeat_ngram_size=3,
            early_stopping=True,
        )
    return tokenizer.decode(summary_ids[0], skip_special_tokens=True).strip()


def extract_key_terms(text: str, top_k: int = 10) -> List[str]:
    """Extract top key terms (unigrams + meaningful bigrams) grounded in the source text."""
    words = re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{2,}\b", text)
    filtered = [w.lower() for w in words if w.lower() not in STOPWORDS]
    if not filtered:
        return []

    unigram_counts = Counter(filtered)
    bigram_counts = Counter(
        f"{filtered[i]} {filtered[i + 1]}"
        for i in range(len(filtered) - 1)
        if filtered[i] != filtered[i + 1]
    )

    scores: Dict[str, float] = {}
    for term, count in unigram_counts.items():
        scores[term] = float(count)
    for bigram, count in bigram_counts.items():
        if count >= 2:
            scores[bigram] = count * 1.8

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    selected: List[str] = []
    for term, _ in ranked:
        if any(term in existing and term != existing for existing in selected):
            continue
        selected.append(term)
        if len(selected) >= top_k:
            break
    return selected


def extract_key_points(text: str, max_points: int = 5) -> List[str]:
    """Select the highest-scoring extractive key sentences grounded in the source text."""
    sentences = split_sentences(text)
    if not sentences:
        return []
    if len(sentences) <= max_points:
        return sentences

    words = re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{2,}\b", text.lower())
    freq = Counter(w for w in words if w not in STOPWORDS)
    if not freq:
        return sentences[:max_points]

    scored: List[Tuple[int, float, str]] = []
    for idx, sent in enumerate(sentences):
        sent_words = re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{2,}\b", sent.lower())
        content_words = [w for w in sent_words if w not in STOPWORDS]
        if len(content_words) < 3:
            continue
        score = sum(freq[w] for w in content_words) / (len(content_words) ** 0.5)
        scored.append((idx, score, sent))

    top_scored = sorted(scored, key=lambda item: -item[1])[:max_points]
    # Preserve original document order for readability
    ordered = sorted(top_scored, key=lambda item: item[0])
    return [item[2] for item in ordered]


def format_summary(
    raw_summary: str,
    key_points: List[str],
    style: str,
    chunks_used: int,
) -> str:
    """Format the generated summary according to the requested style."""
    style = style.lower().strip()
    sentences = split_sentences(raw_summary)

    if style == "bullets":
        lines = [f"- {s}" for s in (sentences or [raw_summary])]
        return "\n".join(lines)

    if style == "headings":
        overview = raw_summary
        highlights = key_points[:4] if key_points else sentences
        bullet_block = "\n".join(f"- {pt}" for pt in highlights)
        parts = [
            "### Overview",
            overview,
            "",
            "### Key Takeaways",
            bullet_block,
        ]
        if chunks_used > 1:
            parts.append(f"\n_Processed across {chunks_used} document chunks._")
        return "\n".join(parts)

    return raw_summary


def summarize_document(
    text: str,
    length_option: str = "medium",
    style_option: str = "headings",
) -> dict:
    """Summarize text (with chunking for long inputs) and extract key terms & key points."""
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Input text cannot be empty.")

    length_key = length_option.lower().strip()
    if length_key not in LENGTH_PRESETS:
        length_key = "medium"
    min_len, max_len = LENGTH_PRESETS[length_key]

    orig_words = len(cleaned.split())
    tokenizer, _ = get_model_and_tokenizer()
    chunks = chunk_text_by_tokens(cleaned, tokenizer)

    # Guard against tiny inputs (< 15 words): return directly instead of forcing BART to hallucinate
    if orig_words < 15:
        combined_summary = cleaned
        formatted_summary = cleaned
    elif len(chunks) == 1:
        combined_summary = _generate_raw_summary(chunks[0], min_len, max_len)
        key_points = extract_key_points(cleaned, max_points=5)
        formatted_summary = format_summary(
            combined_summary, key_points, style_option, len(chunks)
        )
    else:
        chunk_summaries = [
            _generate_raw_summary(chunk, max(15, min_len // 2), max(45, max_len // 2))
            for chunk in chunks
        ]
        merged = " ".join(chunk_summaries)
        # Iteratively reduce if combined chunk summaries still exceed BART's 512-token window
        while len(tokenizer.encode(merged, add_special_tokens=False)) > 480:
            sub_chunks = chunk_text_by_tokens(merged, tokenizer, max_chunk_tokens=450)
            if len(sub_chunks) <= 1:
                break
            merged = " ".join(
                _generate_raw_summary(sc, max(15, min_len // 2), max(45, max_len // 2))
                for sc in sub_chunks
            )
        combined_summary = _generate_raw_summary(merged, min_len, max_len)
        key_points = extract_key_points(cleaned, max_points=5)
        formatted_summary = format_summary(
            combined_summary, key_points, style_option, len(chunks)
        )

    key_terms = extract_key_terms(cleaned, top_k=10)
    if orig_words < 15:
        key_points = extract_key_points(cleaned, max_points=5)

    sum_words = len(combined_summary.split())
    reduction = (
        round((1 - (sum_words / orig_words)) * 100, 1) if orig_words > 0 else 0.0
    )

    return {
        "summary": formatted_summary,
        "raw_summary": combined_summary,
        "key_terms": key_terms,
        "key_points": key_points,
        "chunks_processed": len(chunks),
        "word_count_original": orig_words,
        "word_count_summary": sum_words,
        "compression_percent": max(0.0, reduction),
    }
