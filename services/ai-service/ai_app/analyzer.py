"""Validated writing-style analysis and the original Folio scoring heuristic."""

import math
import re
import unicodedata

from .style_scores import original_style_scores

# Match the article/draft content cap so a whole published post can be analyzed.
MAX_CONTENT_LENGTH = 100_000
MIN_CONTENT_LENGTH = 50
MIN_WORDS = 10
DISCLAIMER = (
    "These percentages are Folio's original weighted style heuristics, not probabilities of authorship "
    "or a measure of how much text was written by AI. They are not proof of authorship, "
    "originality or writing quality. Scores vary with genre, sample length and language."
)

FILLER_PHRASES = (
    "it is worth noting", "it is important to note", "it should be noted",
    "in today's world", "first and foremost", "needless to say",
    "with that being said", "at the end of the day", "when it comes to",
    "in this article", "in this blog post", "in this essay",
)
PERSONAL_PRONOUNS = {"i", "me", "my", "mine", "myself", "we", "us", "our", "ours", "ourselves"}
WORD_PATTERN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", flags=re.UNICODE)
# A delimiter run can only match as a whole. Avoid retrying at every position
# of a long punctuation run that is not followed by whitespace.
SENTENCE_PATTERN = re.compile(r"(?<![.!?])[.!?]+(?:[\s\"”’]+|$)|\n{2,}")
PUNCTUATION_TYPES = {".", ",", ";", ":", "?", "!", "—", "…"}


def get_words(text):
    return WORD_PATTERN.findall(text.lower().replace("’", "'"))


def get_sentences(text):
    # Practical approximation: abbreviations and headings may skew sentence counts.
    return [part for part in SENTENCE_PATTERN.split(text.strip()) if get_words(part)]


def count_phrases(text):
    counts = {}
    for phrase in FILLER_PHRASES:
        count = len(re.findall(rf"(?<!\w){re.escape(phrase)}(?!\w)", text))
        if count:
            counts[phrase] = count
    return counts


def metric(label, value, unit, description):
    return {"label": label, "value": value, "unit": unit, "description": description}


def analyze_writing(text):
    if not isinstance(text, str):
        return {"error": "Content must be a text string."}
    # Bound both raw and trimmed inputs before doing any regex work.
    if len(text) > MAX_CONTENT_LENGTH:
        return {"error": f"Content must be at most {MAX_CONTENT_LENGTH:,} characters."}

    text = text.strip()
    if len(text) < MIN_CONTENT_LENGTH:
        return {"error": f"Enter at least {MIN_CONTENT_LENGTH} characters of prose."}

    letters = [letter for letter in text if letter.isalpha()]
    if not letters:
        return {"error": "Enter prose containing words, not only punctuation or numbers."}
    # The lexical metrics are English-oriented. Avoid reporting spurious zeroes for
    # unsupported writing systems; this is a script check, not language detection.
    latin_letters = sum(unicodedata.name(letter, "").startswith("LATIN") for letter in letters)
    if latin_letters / len(letters) < 0.8:
        return {"error": "This analyzer currently supports English (Latin-script) prose."}

    words = get_words(text)
    word_count = len(words)
    if word_count < MIN_WORDS:
        return {"error": f"Enter at least {MIN_WORDS} words of prose."}

    sentences = get_sentences(text)
    sentence_lengths = [len(get_words(sentence)) for sentence in sentences]
    sentence_count = len(sentences)
    mean_length = sum(sentence_lengths) / sentence_count if sentence_count else 0
    variation = None
    if sentence_count >= 3:
        variance = sum((length - mean_length) ** 2 for length in sentence_lengths) / sentence_count
        variation = math.sqrt(variance)

    lexical_diversity = 100 * len(set(words)) / word_count
    normalized = " ".join(text.lower().replace("’", "'").split())
    fillers = count_phrases(normalized)
    filler_count = sum(fillers.values())
    pronoun_count = sum(word.split("'")[0] in PERSONAL_PRONOUNS for word in words)
    punctuation_count = len(set(text) & PUNCTUATION_TYPES)

    suggestions = []
    if word_count < 100:
        suggestions.append("For a more representative picture of your style, try a longer passage of at least 100 words.")
    if any(length > 35 for length in sentence_lengths):
        suggestions.append("Review sentences over 35 words; split them if separating ideas improves clarity.")
    if variation is not None and variation < 3:
        suggestions.append("Sentence lengths are similar. Consider changing the rhythm if it suits your audience.")
    if fillers:
        suggestions.append(
            "Consider whether these stock transitions add meaning: " + ", ".join(sorted(fillers)) + "."
        )
    if pronoun_count:
        suggestions.append("Your passage uses first-person language. Keep it where your perspective is useful.")
    if not suggestions:
        suggestions.append("Read the passage aloud; check whether each sentence advances your main idea.")

    heuristic = original_style_scores(text)
    return {
        "human_percent": heuristic["human_percent"],
        "ai_percent": heuristic["ai_percent"],
        "verdict": heuristic["verdict"],
        "verdict_color": heuristic["verdict_color"],
        "criteria": heuristic["metrics"],
        "word_count": word_count,
        "sentence_count": sentence_count,
        "metrics": {
            "sentence_length": metric(
                "Average sentence length", round(mean_length, 1), "words",
                "Estimated words per sentence; useful for reviewing pace and readability.",
            ),
            "sentence_variation": metric(
                "Sentence length spread", round(variation, 1) if variation is not None else None, "words",
                "Standard deviation of sentence length; available for at least three sentences.",
            ),
            "vocabulary_diversity": metric(
                "Unique-word share", round(lexical_diversity, 1), "%",
                "Distinct words divided by all words; strongly influenced by sample length.",
            ),
            "filler_phrases": metric(
                "Stock transitions", filler_count, "matches",
                "Matches from a small list of common English transition phrases.",
            ),
            "personal_voice": metric(
                "First-person pronouns", pronoun_count, "words",
                "Occurrences of first-person pronouns (including contractions), not a quality score.",
            ),
            "punctuation_variety": metric(
                "Punctuation types", punctuation_count, "types",
                "Distinct common punctuation marks used, not a measure of authorship.",
            ),
        },
        "suggestions": suggestions,
        "disclaimer": DISCLAIMER,
    }
