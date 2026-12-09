"""Topic candidates from the user's question: n-grams ranked by embedding similarity + MMR."""

from __future__ import annotations

import re

import numpy as np

from .embeddings import Embedder

STOPWORDS = set("""
a al algo algún alguna alguno ante como con cual cuál cuando cuándo de del desde donde dónde e el
ella ellas ellos en entre era es esa ese eso esta este esto estos estas fue ha hay la las le les lo
los me mi mis muy más no nos o para pero por que qué se si sí sin sobre su sus te tengo tienes tu tú
un una uno unos unas y ya yo
the a an and or of to in on at for with is are was be do does my me i you your what which when where
""".split())

WORD = re.compile(r"[\wáéíóúüñÁÉÍÓÚÜÑ]+", re.UNICODE)


def ngrams(text: str, n_max: int = 4, n_min: int = 1) -> list[str]:
    words = WORD.findall(text.lower())
    out = []
    for n in range(n_min, n_max + 1):
        for i in range(len(words) - n + 1):
            g = words[i:i + n]
            if g[0] in STOPWORDS or g[-1] in STOPWORDS:
                continue
            out.append(" ".join(g))
    return list(dict.fromkeys(out))


def mmr(query_vec: np.ndarray, cand_vecs: np.ndarray, k: int, lam: float) -> list[int]:
    rel = cand_vecs @ query_vec
    chosen: list[int] = []
    rest = list(range(len(cand_vecs)))
    while rest and len(chosen) < k:
        if not chosen:
            best = max(rest, key=lambda i: rel[i])
        else:
            sims = cand_vecs[rest] @ cand_vecs[chosen].T
            scores = lam * rel[rest] - (1 - lam) * sims.max(axis=1)
            best = rest[int(np.argmax(scores))]
        chosen.append(best)
        rest.remove(best)
    return chosen


def topic_candidates(question: str, embedder: Embedder, k: int = 8, lam: float = 0.75) -> list[str]:
    """Phrases of the question (1 to 5 words) closest to it. The best phrase of every length is always kept, so a
    short name ("clínica norte") and a long description ("cita con la dra vélez") are both choosable; MMR fills
    the rest with diverse phrases."""
    grams = ngrams(question, n_max=5)
    if not grams:
        return []
    vecs = embedder.embed([question] + grams, "document")
    rel = vecs[1:] @ vecs[0]
    best_per_size: dict[int, int] = {}
    for i, g in enumerate(grams):
        n = len(g.split())
        if n not in best_per_size or rel[i] > rel[best_per_size[n]]:
            best_per_size[n] = i
    keep = list(best_per_size.values())
    rest = [i for i in range(len(grams)) if i not in keep]
    if rest and len(keep) < k:
        sub = mmr(vecs[0], vecs[1:][rest], k - len(keep), lam)
        keep += [rest[j] for j in sub]
    return [grams[i] for i in sorted(keep, key=lambda i: -rel[i])]


FRAGMENT_SIZES = {"short": (1, 2), "medium": (3, 4), "long": (5, 8)}  # the engine's cap is the "long" maximum


def fragment_candidates(text: str, criterion: str, embedder: Embedder, size: str, k: int = 8,
                        lam: float = 0.7) -> list[str]:
    """Fragments of a finding, of the size the System One chose, closest to the criterion (diverse via MMR)."""
    n_min, n_max = FRAGMENT_SIZES[size]
    grams = ngrams(text, n_max=n_max, n_min=n_min)
    if not grams:
        return []
    vecs = embedder.embed([criterion] + grams, "document")
    return [grams[i] for i in mmr(vecs[0], vecs[1:], k, lam)]
