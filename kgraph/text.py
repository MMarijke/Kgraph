"""Tokenisation helpers shared by tagging, similarity and search."""
from __future__ import annotations

import re

STOPWORDS = frozenset(
    """
    a about above after again against all also am an and any are as at be because been before being
    below between both but by can could did do does doing down during each few for from further had
    has have having he her here hers him his how i if in into is it its itself just me more most my
    no nor not now of off on once only or other our out over own same she should so some such than
    that the their them then there these they this those through to too under until up very was we
    were what when where which while who whom why will with would you your yours may might must shall
    however thus therefore etc eg ie via per within without among upon whether often many much one two
    three use used using uses make makes made like likely see seen get gets given gives show shows
    shown including include includes called known well way ways thing things new first second
    example examples don doesn isn didn won can't cannot every both either neither yet still even
    because since although though while whereas rather quite another across along around toward
    towards later earlier far near largely mostly mainly especially typically usually generally
    end step steps single talk scale scales note notes best
    """.split()
)

TOKEN_RE = re.compile(r"[a-z0-9]+")


def stem(word: str) -> str:
    """A deliberately tiny stemmer: only folds plurals (neurons -> neuron)."""
    n = len(word)
    if n > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if n > 5 and word.endswith("sses"):
        return word[:-2]
    if n > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokens(text: str, min_len: int = 2) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if len(t) >= min_len]


def content_stems(text: str) -> list[str]:
    """Stemmed tokens with stopwords, very short tokens and numbers removed."""
    return [
        stem(t)
        for t in TOKEN_RE.findall(text.lower())
        if len(t) >= 3 and t not in STOPWORDS and not t.isdigit()
    ]
