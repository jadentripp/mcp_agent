import re
import math
from collections import Counter

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

mcp = FastMCP("Text Analysis")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[.!?]+", text) if s.strip()]


def _words(text: str) -> list[str]:
    return re.findall(r"\b[a-zA-Z']+\b", text)


def _syllable_count(word: str) -> int:
    word = word.lower()
    count = len(re.findall(r"[aeiouy]+", word))
    if word.endswith("e") and not word.endswith("le"):
        count = max(1, count - 1)
    return max(1, count)


@mcp.tool
async def analyze_text(
    text: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Perform comprehensive text analysis: word count, sentence count,
    readability scores, average word/sentence length, and vocabulary richness.
    """
    words = _words(text)
    sentences = _sentences(text)
    word_count = len(words)
    sentence_count = max(1, len(sentences))
    syllable_total = sum(_syllable_count(w) for w in words)

    avg_word_len = sum(len(w) for w in words) / max(1, word_count)
    avg_sentence_len = word_count / sentence_count

    # Flesch Reading Ease
    flesch = 206.835 - 1.015 * avg_sentence_len - 84.6 * (syllable_total / max(1, word_count))

    # Flesch-Kincaid Grade Level
    fk_grade = 0.39 * avg_sentence_len + 11.8 * (syllable_total / max(1, word_count)) - 15.59

    unique_words = set(w.lower() for w in words)
    vocabulary_richness = len(unique_words) / max(1, word_count)

    await ctx.info(f"Analyzed {word_count} words across {sentence_count} sentences")
    return {
        "word_count": word_count,
        "sentence_count": sentence_count,
        "character_count": len(text),
        "avg_word_length": round(avg_word_len, 2),
        "avg_sentence_length": round(avg_sentence_len, 2),
        "syllable_count": syllable_total,
        "flesch_reading_ease": round(flesch, 1),
        "flesch_kincaid_grade": round(fk_grade, 1),
        "unique_words": len(unique_words),
        "vocabulary_richness": round(vocabulary_richness, 3),
    }


@mcp.tool
async def word_frequency(
    text: str,
    top_n: int = 20,
    ctx: Context = CurrentContext(),
) -> list[dict]:
    """Get the most frequent words in a text, ignoring common stop words.

    Returns a ranked list of {word, count, percentage} dicts.
    """
    stop_words = frozenset({
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "is", "it", "this", "that", "was", "be",
        "are", "were", "been", "have", "has", "had", "do", "does", "did",
        "will", "would", "could", "should", "may", "might", "can", "shall",
        "not", "no", "so", "as", "if", "its", "i", "you", "he", "she", "we",
        "they", "me", "him", "her", "us", "them", "my", "your", "his",
        "our", "their", "what", "which", "who", "when", "where", "how",
        "all", "each", "every", "both", "few", "more", "most", "other",
        "some", "such", "than", "too", "very", "just", "about",
    })
    words = [w.lower() for w in _words(text) if w.lower() not in stop_words and len(w) > 1]
    total = len(words)
    counter = Counter(words)
    top = counter.most_common(top_n)

    await ctx.info(f"Computed frequency for {total} non-stop words")
    return [
        {"word": w, "count": c, "percentage": round(c / max(1, total) * 100, 2)}
        for w, c in top
    ]


@mcp.tool
async def extract_key_phrases(
    text: str,
    max_phrases: int = 10,
    ctx: Context = CurrentContext(),
) -> list[str]:
    """Extract likely key phrases (2-3 word n-grams) from text using
    frequency-based scoring.
    """
    words = [w.lower() for w in _words(text)]
    stop_words = frozenset({
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "is", "it", "this", "that", "was", "be",
        "are", "were", "been", "have", "has", "had", "do", "does", "did",
    })

    ngrams: Counter = Counter()
    for n in (2, 3):
        for i in range(len(words) - n + 1):
            gram = words[i : i + n]
            if any(w in stop_words for w in [gram[0], gram[-1]]):
                continue
            if any(len(w) <= 1 for w in gram):
                continue
            ngrams[" ".join(gram)] += 1

    top = [phrase for phrase, count in ngrams.most_common(max_phrases) if count >= 2]
    if len(top) < max_phrases:
        extras = [phrase for phrase, count in ngrams.most_common(max_phrases * 2) if phrase not in top]
        top.extend(extras[: max_phrases - len(top)])

    await ctx.info(f"Extracted {len(top)} key phrases")
    return top[:max_phrases]


@mcp.tool
async def compare_texts(
    text_a: str,
    text_b: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Compare two texts by vocabulary overlap, length ratios, and shared key terms."""
    words_a = set(w.lower() for w in _words(text_a))
    words_b = set(w.lower() for w in _words(text_b))
    shared = words_a & words_b
    union = words_a | words_b

    jaccard = len(shared) / max(1, len(union))

    len_a, len_b = len(text_a), len(text_b)
    length_ratio = min(len_a, len_b) / max(1, max(len_a, len_b))

    await ctx.info(f"Compared texts: {len(words_a)} vs {len(words_b)} unique words")
    return {
        "unique_words_a": len(words_a),
        "unique_words_b": len(words_b),
        "shared_words": len(shared),
        "jaccard_similarity": round(jaccard, 3),
        "length_ratio": round(length_ratio, 3),
        "top_shared": sorted(shared)[:20],
    }


@mcp.tool
async def text_to_markdown_summary(
    text: str,
    ctx: Context = CurrentContext(),
) -> str:
    """Generate a structured markdown summary with key statistics and top terms."""
    words = _words(text)
    sentences = _sentences(text)
    counter = Counter(w.lower() for w in words if len(w) > 3)
    top5 = counter.most_common(5)

    lines = [
        "# Text Summary",
        "",
        f"- **Words:** {len(words)}",
        f"- **Sentences:** {len(sentences)}",
        f"- **Characters:** {len(text)}",
        "",
        "## Top Terms",
        "",
    ]
    for word, count in top5:
        lines.append(f"- **{word}** ({count} occurrences)")

    lines.extend(["", "## First Sentence", "", f"> {sentences[0]}" if sentences else "> (empty)"])

    return "\n".join(lines)
