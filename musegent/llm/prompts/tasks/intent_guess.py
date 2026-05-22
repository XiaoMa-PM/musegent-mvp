"""Prompt for intent guess."""

INTENT_GUESS_PROMPT = """Infer why the user chose to save this item.

Input text:
{text}

Source link:
{link}

Rules:
- Focus on the user's likely motivation, not a restatement of the content.
- Preserve the user's language when possible.
- Be specific but do not fabricate details.
- Return JSON only.

JSON schema:
{{
  "intent": "one-sentence reason this was saved",
  "confidence": 0.0
}}
"""
