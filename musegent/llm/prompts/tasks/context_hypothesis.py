"""Prompt for lightweight context reconstruction."""

CONTEXT_HYPOTHESIS_PROMPT = """Infer the most likely working context around this capture.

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
- Use cautious language when uncertain.
- Do not invent external facts.
- Keep the answer to one concise sentence.
- Return JSON only.

JSON schema:
{{
  "context": "likely working context",
  "confidence": 0.0
}}
"""
