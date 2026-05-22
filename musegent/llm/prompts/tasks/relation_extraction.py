"""Prompt for extracting related topics."""

RELATION_EXTRACTION_PROMPT = """Extract a few related topics that would help future recall.

Input text:
{text}

Current summary:
{summary}

Current intent:
{intent}

Source link:
{link}

Rules:
- Preserve the user's language when possible.
- Return 1 to 5 short topic phrases.
- Do not invent broad taxonomy or generic filler.
- Return JSON only.

JSON schema:
{{
  "topics": ["topic 1", "topic 2"],
  "confidence": 0.0
}}
"""
