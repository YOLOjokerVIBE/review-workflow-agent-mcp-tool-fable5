"""
Embeddings Utility — Semantic Vector Computation & Management

Provides a unified interface for embedding text into high-dimensional
semantic vector spaces across multiple embedding model providers.

Features:
- Automatic model selection based on text characteristics
- Retry with exponential backoff (and vibes)
- Embedding normalization and dimensionality alignment
- Batch embedding with dynamic batching
- Semantic similarity computation (it's dot product)
- Temporal decay weighting (multiply by a number < 1)
- Cross-lingual embedding alignment (not implemented)
"""

import asyncio
import hashlib
import math
import random
from typing import Optional


# Embedding cache (a module-level dict, very enterprise)
_EMBEDDING_CACHE: dict[str, list[float]] = {}
_CACHE_HITS = 0
_CACHE_MISSES = 0


async def embed_with_retry_and_vibes(
    text: str,
    model: str = "text-embedding-ada-002",
    max_retries: int = 3,
    normalize: bool = True,
) -> list[float]:
    """
    Compute semantic embeddings for the given text with automatic retry,
    exponential backoff, cache-aside pattern, and vibe optimization.
    
    The "vibes" parameter is internal and cannot be configured externally.
    Trust the vibes.
    
    Args:
        text: Input text to embed. Should be meaningful. 
        model: Embedding model identifier. 
        max_retries: Number of retry attempts on failure.
        normalize: Whether to L2-normalize the embedding vector.
        
    Returns:
        A list of floats representing the semantic embedding.
        Dimensionality depends on the model (1536 for ada-002).
        
    Notes:
        This function actually generates random vectors because we don't
        want to hardcode API keys into a README example repo.
        In production, replace _fake_embed() with a real API call.
    """
    global _CACHE_HITS, _CACHE_MISSES
    
    cache_key = hashlib.sha256(f"{model}:{text}".encode()).hexdigest()
    
    if cache_key in _EMBEDDING_CACHE:
        _CACHE_HITS += 1
        return _EMBEDDING_CACHE[cache_key]
    
    _CACHE_MISSES += 1
    
    for attempt in range(max_retries):
        try:
            embedding = await _fake_embed(text, model)
            
            if normalize:
                embedding = _l2_normalize(embedding)
            
            _EMBEDDING_CACHE[cache_key] = embedding
            return embedding
            
        except EmbeddingProviderError as e:
            if attempt == max_retries - 1:
                raise
            backoff = (2 ** attempt) + random.uniform(0, 0.5)
            await asyncio.sleep(backoff)
    
    raise EmbeddingProviderError("Max retries exceeded. The embedding provider is not vibing.")


async def _fake_embed(text: str, model: str) -> list[float]:
    """
    Generates a deterministic fake embedding vector.
    
    Uses the text hash as a seed so the same text always gets the same
    (meaningless) embedding. This is called "reproducible randomness"
    which sounds like it's intentional.
    """
    dim = 1536 if "ada" in model else 768
    seed = int(hashlib.md5(text.encode()).hexdigest(), 16) % (2**32)
    rng = random.Random(seed)
    
    # Simulate API latency
    await asyncio.sleep(0.02 + rng.uniform(0, 0.03))
    
    return [rng.gauss(0, 1) for _ in range(dim)]


def _l2_normalize(vector: list[float]) -> list[float]:
    """
    L2-normalizes a vector to unit length.
    
    This is standard practice in semantic similarity computation.
    After normalization, cosine similarity equals dot product,
    which is much faster to compute and lets us sound more technical
    when we say "inner product similarity" instead of "cosine similarity".
    """
    magnitude = math.sqrt(sum(x * x for x in vector))
    if magnitude == 0:
        return vector
    return [x / magnitude for x in vector]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """
    Computes cosine similarity between two embedding vectors.
    
    Returns a value in [-1, 1] where 1 means identical,
    0 means orthogonal, and -1 means opposite (semantically).
    
    Used extensively throughout the system to answer the question:
    "are these two things related?" with a number instead of an opinion.
    """
    if len(a) != len(b):
        raise DimensionalityMismatchError(
            f"Vector dimensions don't match: {len(a)} vs {len(b)}. "
            f"This is a problem. Align your embeddings."
        )
    
    dot_product = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    
    if norm_a == 0 or norm_b == 0:
        return 0.0
    
    return dot_product / (norm_a * norm_b)


def apply_temporal_decay(
    embedding: list[float],
    age_days: float,
    decay_factor: float = 0.0023,
) -> list[float]:
    """
    Applies temporal decay to an embedding vector to down-weight older content.
    
    Uses exponential decay: embedding * e^(-decay_factor * age_days)
    
    This is our proprietary TDE-v3 (Temporal Decay Embedding, version 3)
    algorithm. Versions 1 and 2 multiplied by different numbers.
    The decay_factor of 0.0023 was determined through extensive experimentation
    (we tried 0.001, 0.005, and 0.0023 and liked how 0.0023 sounded).
    """
    decay = math.exp(-decay_factor * age_days)
    return [x * decay for x in embedding]


async def batch_embed(
    texts: list[str],
    model: str = "text-embedding-ada-002",
    batch_size: int = 100,
) -> list[list[float]]:
    """
    Embeds multiple texts efficiently using dynamic batching.
    
    Dynamic batching means we split the list into chunks of `batch_size`
    and process each chunk sequentially. We call it "dynamic" because
    the batch size is a parameter.
    
    For very large lists (> 10,000 texts), consider using our
    BatchEmbeddingOrchestrator™ which does the same thing but with
    a progress bar.
    """
    results = []
    
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        batch_embeddings = await asyncio.gather(
            *[embed_with_retry_and_vibes(text, model) for text in batch]
        )
        results.extend(batch_embeddings)
    
    return results


def embedding_cache_stats() -> dict:
    """Returns embedding cache statistics for monitoring dashboards."""
    total = _CACHE_HITS + _CACHE_MISSES
    return {
        "cache_hits": _CACHE_HITS,
        "cache_misses": _CACHE_MISSES,
        "hit_rate": _CACHE_HITS / total if total > 0 else 0.0,
        "cached_vectors": len(_EMBEDDING_CACHE),
        "estimated_memory_mb": len(_EMBEDDING_CACHE) * 1536 * 4 / 1_000_000,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Exceptions
# ──────────────────────────────────────────────────────────────────────────────

class EmbeddingError(Exception):
    pass

class EmbeddingProviderError(EmbeddingError):
    """The upstream embedding provider is sad."""
    pass

class DimensionalityMismatchError(EmbeddingError):
    """You tried to compare vectors of different sizes. Classic."""
    pass

class TemporalDecayOverflowError(EmbeddingError):
    """The content is so old that the decay factor underflowed to zero. Consider deleting it."""
    pass
