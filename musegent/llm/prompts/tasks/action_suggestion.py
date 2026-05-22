"""Prompt for suggesting next actions."""

ACTION_SUGGESTION_PROMPT = """Suggest lightweight next actions that naturally follow from this capture.

Input text:
{text}

Current summary:
{summary}

Current intent:
{intent}

Current context:
{context}

Source link:
{link}

Rules:
- Preserve the user's language when possible.
- Return 1 to 3 actions.
- Keep actions concrete and low-overhead.
- Do not force actions if none are justified.
- Return JSON only.

JSON schema:
{{
  "actions": ["action 1", "action 2"],
  "confidence": 0.0
}}
"""
