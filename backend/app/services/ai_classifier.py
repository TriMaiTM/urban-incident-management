"""Central AI Vision Router (gemini | deepseek | auto)."""

from __future__ import annotations

from pathlib import Path

from app.core.config import settings
from app.services import deepseek_vision, gemini_vision
from app.services.deepseek_vision import DeepSeekVisionResult


def _has_real_key(value: str) -> bool:
    v = (value or "").strip()
    return bool(v) and not v.lower().startswith("your_")


async def classify_incident_image(
    image_path: Path | str,
    description: str,
    allowed_category_codes: list[str] | None = None,
    allowed_department_codes: list[str] | None = None,
    raise_on_error: bool = False,
) -> DeepSeekVisionResult:
    """Route incident image classification between Gemini Vision and DeepSeek Vision."""
    provider = (settings.AI_PROVIDER or "auto").strip().lower()

    if provider == "gemini":
        return await gemini_vision.classify_incident_image_gemini(
            image_path=image_path,
            description=description,
            allowed_category_codes=allowed_category_codes,
            allowed_department_codes=allowed_department_codes,
            raise_on_error=raise_on_error,
        )

    if provider == "deepseek":
        return await deepseek_vision.classify_incident_image(
            image_path=image_path,
            description=description,
            allowed_category_codes=allowed_category_codes,
            allowed_department_codes=allowed_department_codes,
            raise_on_error=raise_on_error,
        )

    # Auto mode: prefer Gemini if GEMINI_API_KEY is configured, otherwise fall back to DeepSeek/heuristic.
    if _has_real_key(settings.GEMINI_API_KEY):
        return await gemini_vision.classify_incident_image_gemini(
            image_path=image_path,
            description=description,
            allowed_category_codes=allowed_category_codes,
            allowed_department_codes=allowed_department_codes,
            raise_on_error=raise_on_error,
        )

    return await deepseek_vision.classify_incident_image(
        image_path=image_path,
        description=description,
        allowed_category_codes=allowed_category_codes,
        allowed_department_codes=allowed_department_codes,
        raise_on_error=raise_on_error,
    )
