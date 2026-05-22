"""Prompt for minimal content understanding."""

CONTENT_UNDERSTANDING_PROMPT = """Extract the smallest useful summary of the captured content.

Input text:
{text}

Source link:
{link}

Rules:
- Preserve the user's language when possible.
- Do not invent facts that are not present in the input.
- Keep the summary concise and concrete.
- Return JSON only.

JSON schema:
{{
  "summary": "short summary",
  "confidence": 0.0
}}
"""
