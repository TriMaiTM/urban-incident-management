"""Gemini Vision API classifier (OpenAI-compatible endpoint) with repair plan and NĐ13 privacy boxes."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import httpx

from app.core.config import settings
from app.services.deepseek_vision import (
    DEFAULT_FALLBACK_CATEGORY,
    DEFAULT_FALLBACK_DEPARTMENT,
    DEFAULT_FALLBACK_PRIORITY,
    DEFAULT_VALID_CATEGORIES,
    DEFAULT_VALID_DEPARTMENTS,
    VALID_PRIORITIES,
    DeepSeekVisionResult,
    _default_repair_plan,
    _extract_json_object,
    _extract_message_text,
    _heuristic_classify,
    encode_image_to_base64,
)

logger = logging.getLogger(__name__)

_CATEGORY_TO_DEPARTMENT: dict[str, str] = {
    "ROAD_DAMAGE": "SGTVT_DN",
    "FLOODING": "CTN_DN",
    "FALLEN_TREE": "CCX_DN",
    "GARBAGE": "CMT_DN",
    "STREETLIGHT": "CCS_DN",
    "OTHER": "UBND_HC",
}

SYSTEM_PROMPT = """Bạn là hệ thống AI phân loại sự cố hạ tầng đô thị tại TP. Đà Nẵng (Việt Nam) tuân thủ Nghị định 13/2023/NĐ-CP.
Nhiệm vụ: Phân tích ảnh hiện trường (và mô tả nếu có), sau đó CHỈ trả về một JSON object hợp lệ (không markdown, không giải thích thừa) gồm đúng các trường sau:
- "category_code": một trong các mã danh mục hợp lệ được cung cấp.
  * ROAD_DAMAGE: ổ gà, hố sụt, nứt/hỏng mặt đường, vỉa hè hư hỏng, nắp cống vỡ.
  * FLOODING: đường ngập nước, tắc cống thoát nước, nước tràn mặt đường.
  * FALLEN_TREE: cây xanh gãy đổ, cành cây lớn rơi chắn đường/vỉa hè.
  * GARBAGE: bãi rác tự phát, rác thải sinh hoạt chất đống tràn ra đường, mất vệ sinh.
  * STREETLIGHT: đèn đường hỏng/gãy/rơi chao đèn, trụ đèn nghiêng/đứt dây, đường tối do tắt đèn.
  * OTHER: sự cố đô thị khác HOẶC ảnh giao thông/đường phố bình thường KHÔNG có sự cố rõ ràng.
- "priority": một trong ["LOW", "NORMAL", "HIGH", "EMERGENCY"].
  * Nếu ảnh bình thường không có sự cố -> "category_code": "OTHER", "priority": "LOW".
  * Nếu có nguy cơ tai nạn nghiêm trọng, điện giật, cây đổ chắn hết đường, ngập sâu -> "EMERGENCY" hoặc "HIGH".
- "suggested_department_code": mã đơn vị xử lý phù hợp nhất trong danh sách hợp lệ.
- "summary_vi": tóm tắt ngắn gọn 1 câu bằng tiếng Việt mô tả đúng những gì nhìn thấy trong ảnh.
- "hazard_warning": cảnh báo an toàn ngắn gọn bằng tiếng Việt (hoặc null nếu không nguy hiểm).
- "confidence": số thực từ 0.0 đến 1.0 thể hiện mức độ tự tin.
- "repair_steps": mảng 3-4 bước khắc phục ngắn gọn bằng tiếng Việt cho đội kỹ thuật hiện trường.
- "repair_materials": mảng 2-4 vật tư/thiết bị cụ thể cần mang theo bằng tiếng Việt.
- "is_authentic_scene": boolean — true nếu là ảnh chụp thật ngoài hiện trường; false nếu là ảnh chụp màn hình điện thoại, ảnh lấy từ báo mạng có logo/chữ chèn, ảnh selfie/không phải hạ tầng đô thị, hoặc ảnh dựng/AI tạo.
- "authenticity_note": lý do ngắn gọn bằng tiếng Việt nếu is_authentic_scene là false (hoặc null nếu ảnh bình thường).
- "privacy_boxes": mảng tọa độ chuẩn hóa 0..1000 CHỈ dành cho 2 đối tượng duy nhất: (1) khuôn mặt người nhìn rõ ("label": "face") và (2) tấm biển số xe máy/ô tô nhìn rõ ("label": "plate") theo dạng [{"label": "face"|"plate", "box_2d": [ymin, xmin, ymax, xmax]}].
  * YÊU CẦU BẮT BUỘC: Khoanh THẬT SÁT đúng khuôn mặt hoặc đúng tấm biển số xe. TUYỆT ĐỐI KHÔNG khoanh cả thân người, không khoanh cả chiếc xe, không khoanh biển báo giao thông, biển quảng cáo hay bất kỳ vật thể nào khác. Nếu không nhìn thấy mặt người hoặc biển số xe thì trả về []."""


def _normalize_gemini_result(
    raw_data: dict[str, object],
    valid_categories: list[str],
    valid_departments: list[str],
    fallback_category: str,
    fallback_dept: str,
) -> DeepSeekVisionResult:
    cat = str(raw_data.get("category_code", "")).strip().upper()
    if cat not in valid_categories:
        cat = fallback_category

    prio = str(raw_data.get("priority", "")).strip().upper()
    if prio not in VALID_PRIORITIES:
        prio = DEFAULT_FALLBACK_PRIORITY

    dept = str(raw_data.get("suggested_department_code", "")).strip().upper()
    if dept not in valid_departments:
        mapped = _CATEGORY_TO_DEPARTMENT.get(cat, fallback_dept)
        dept = mapped if mapped in valid_departments else fallback_dept

    summary_vi = str(raw_data.get("summary_vi", "")).strip()
    if not summary_vi:
        summary_vi = f"Phát hiện sự cố nhóm {cat} từ ảnh hiện trường."

    hazard_raw = raw_data.get("hazard_warning")
    hazard_warning = str(hazard_raw).strip() if hazard_raw not in (None, "", "null") else None

    try:
        confidence = float(raw_data.get("confidence", 0.85))  # type: ignore[arg-type]
        confidence = max(0.0, min(1.0, round(confidence, 4)))
    except (TypeError, ValueError):
        confidence = 0.85

    default_steps, default_mats = _default_repair_plan(cat)
    raw_steps = raw_data.get("repair_steps")
    repair_steps = (
        [str(s).strip() for s in raw_steps if str(s).strip()][:6]
        if isinstance(raw_steps, list) and any(str(s).strip() for s in raw_steps)
        else default_steps
    )
    raw_mats = raw_data.get("repair_materials")
    repair_materials = (
        [str(m).strip() for m in raw_mats if str(m).strip()][:6]
        if isinstance(raw_mats, list) and any(str(m).strip() for m in raw_mats)
        else default_mats
    )

    result: dict[str, object] = {
        "category_code": cat,
        "priority": prio,
        "suggested_department_code": dept,
        "summary_vi": summary_vi,
        "hazard_warning": hazard_warning,
        "confidence": confidence,
        "repair_steps": repair_steps,
        "repair_materials": repair_materials,
    }

    raw_auth = raw_data.get("is_authentic_scene")
    if isinstance(raw_auth, bool):
        result["is_authentic_scene"] = raw_auth
    auth_note_raw = raw_data.get("authenticity_note")
    if auth_note_raw not in (None, "", "null"):
        result["authenticity_note"] = str(auth_note_raw).strip()

    raw_boxes = raw_data.get("privacy_boxes")
    if isinstance(raw_boxes, list):
        valid_boxes = [
            b
            for b in raw_boxes
            if isinstance(b, dict)
            and isinstance(b.get("box_2d"), list)
            and len(b["box_2d"]) == 4
        ]
        if valid_boxes:
            result["privacy_boxes"] = valid_boxes

    return result  # type: ignore[return-value]


async def classify_incident_image_gemini(
    image_path: Path | str,
    description: str,
    allowed_category_codes: list[str] | None = None,
    allowed_department_codes: list[str] | None = None,
    raise_on_error: bool = False,
) -> DeepSeekVisionResult:
    """Classify an urban incident image using Gemini Vision (OpenAI-compatible API)."""
    valid_categories = (
        [c.upper() for c in allowed_category_codes if c]
        if allowed_category_codes
        else DEFAULT_VALID_CATEGORIES
    )
    valid_departments = (
        [d.upper() for d in allowed_department_codes if d]
        if allowed_department_codes
        else DEFAULT_VALID_DEPARTMENTS
    )
    fallback_category = (
        DEFAULT_FALLBACK_CATEGORY
        if DEFAULT_FALLBACK_CATEGORY in valid_categories
        else valid_categories[0]
    )
    fallback_dept = (
        DEFAULT_FALLBACK_DEPARTMENT
        if DEFAULT_FALLBACK_DEPARTMENT in valid_departments
        else valid_departments[0]
    )

    if not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY.startswith("your_"):
        if raise_on_error:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        logger.warning("GEMINI_API_KEY not set; falling back to heuristic classification.")
        return _heuristic_classify(
            description=description,
            valid_categories=valid_categories,
            valid_departments=valid_departments,
            fallback_category=fallback_category,
            fallback_dept=fallback_dept,
        )

    data_uri = encode_image_to_base64(image_path)
    user_text = (
        f"Danh mục hợp lệ: {', '.join(valid_categories)}\n"
        f"Đơn vị hợp lệ: {', '.join(valid_departments)}\n"
        f"Mô tả từ người dân: {description.strip() or '(Không có mô tả)'}\n"
        "Hãy phân tích ảnh, đề xuất bước khắc phục/vật tư, đánh dấu privacy_boxes (mặt & biển số xe nếu có) và trả về JSON."
    )

    base_url = settings.GEMINI_BASE_URL.rstrip("/")
    endpoint = f"{base_url}/chat/completions"
    payload = {
        "model": settings.GEMINI_VISION_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
    }
    headers = {
        "Authorization": f"Bearer {settings.GEMINI_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        body: dict[str, object] | None = None
        last_exc: Exception | None = None
        async with httpx.AsyncClient(timeout=30.0) as client:
            for attempt in range(3):
                try:
                    resp = await client.post(endpoint, json=payload, headers=headers)
                    if resp.status_code in (429, 503) and attempt < 2:
                        logger.warning(
                            "Gemini Vision transient HTTP %s (attempt %d/3); retrying...",
                            resp.status_code,
                            attempt + 1,
                        )
                        await asyncio.sleep(1.0 * (attempt + 1))
                        continue
                    resp.raise_for_status()
                    body = resp.json()
                    break
                except httpx.HTTPStatusError as exc:
                    last_exc = exc
                    if exc.response.status_code in (429, 503) and attempt < 2:
                        await asyncio.sleep(1.0 * (attempt + 1))
                        continue
                    raise
        if body is None:
            raise last_exc or RuntimeError("Gemini Vision returned empty response")

        content_text = _extract_message_text(body)
        if not content_text:
            raise ValueError("Empty content in Gemini Vision response")
        parsed = _extract_json_object(content_text)

        return _normalize_gemini_result(
            raw_data=parsed,
            valid_categories=valid_categories,
            valid_departments=valid_departments,
            fallback_category=fallback_category,
            fallback_dept=fallback_dept,
        )
    except Exception as exc:
        logger.warning("Gemini Vision API error: %s", exc)
        if raise_on_error:
            raise RuntimeError(f"Gemini Vision API failed: {exc}") from exc
        return _heuristic_classify(
            description=description,
            valid_categories=valid_categories,
            valid_departments=valid_departments,
            fallback_category=fallback_category,
            fallback_dept=fallback_dept,
        )
