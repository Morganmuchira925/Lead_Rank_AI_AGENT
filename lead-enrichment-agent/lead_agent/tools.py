"""Function tools for the scorer agent.

Two rules that matter more than they look:

1. Every tool returns a dict with a "status" key. The model reads the return
   value, so failures must come back as readable text, never as an exception.
2. The docstring IS the tool specification. Gemini decides when and how to call
   this function by reading the docstring and type hints. Write it like a brief
   to a new colleague, not like a note to yourself.
"""

from . import cache


def save_row(company: str, score: int, reasoning: str, sources: str) -> dict:
    """Saves one scored company. Call this exactly once per company, at the end.

    Args:
        company (str): The company name exactly as it was given to you.
        score (int): Fit score from 0 to 100 against the ideal customer profile.
        reasoning (str): Two or three sentences citing the specific facts that
            drove the score. Must name which facts were missing, if any.
        sources (str): Semicolon-separated list of the URLs the evidence came
            from. Must not be empty.

    Returns:
        dict: status "success" with the saved company name, or status "error"
            with an error_message explaining what to fix.
    """
    if not company or not company.strip():
        return {"status": "error", "error_message": "company was empty"}

    try:
        score_int = int(score)
    except (TypeError, ValueError):
        return {
            "status": "error",
            "error_message": f"score must be an integer 0-100, got {score!r}",
        }

    if not 0 <= score_int <= 100:
        return {
            "status": "error",
            "error_message": f"score must be between 0 and 100, got {score_int}",
        }

    if not sources or "http" not in sources:
        return {
            "status": "error",
            "error_message": (
                "sources must contain at least one URL from the research. "
                "A score with no traceable source is not acceptable. "
                "Re-read the research findings and extract the URLs."
            ),
        }

    if not reasoning or len(reasoning.strip()) < 40:
        return {
            "status": "error",
            "error_message": "reasoning is too short; write 2-3 specific sentences",
        }

    cache.upsert_result(
        company=company.strip(),
        score=score_int,
        reasoning=reasoning.strip(),
        sources=sources.strip(),
    )
    return {"status": "success", "saved": company.strip(), "score": score_int}
