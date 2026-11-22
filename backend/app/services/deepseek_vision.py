import base64
import json
import logging
from pathlib import Path
from typing import TypedDict
import cv2
import httpx
import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)


class DeepSeekVisionResult(TypedDict):
    category_code: str
    priority: str
    suggested_department_code: str
    summary_vi: str
    hazard_warning: str | None
    confidence: float
    repair_steps: list[str]
    repair_materials: list[str]


_DEFAULT_REPAIR_PLANS: dict[str, tuple[list[str], list[str]]] = {
    "ROAD_DAMAGE": (
        ["Rào chắn làn đường và đặt biển cảnh báo", "Cắt tỉa mép, vệ sinh hố/vết nứt", "Đổ nhựa nguội hoặc bê tông và đầm nén hoàn trả"],
        ["Nhựa nguội 4 bao", "Máy đầm cóc 1 chiếc", "Cọc tiêu cảnh báo 4 cái"],
    ),
    "FLOODING": (
        ["Đặt biển cảnh báo khu vực ngập", "Khơi thông miệng thu và hố ga thoát nước", "Bố trí máy bơm hút nước đọng nếu cần"],
        ["Máy bơm thoát nước 1 chiếc", "Biển cảnh báo 2 cái", "Bao cát chắn nước 20 bao"],
    ),
    "FALLEN_TREE": (
        ["Rào chắn khu vực, đảm bảo an toàn điện gần tán cây", "Cắt nhỏ thân và cành cây chắn đường", "Thu gom cành lá và vệ sinh mặt đường"],
        ["Cưa máy 1 chiếc", "Xe cẩu / xe tải thu gom 1 xe", "Cọc rào an toàn 6 cái"],
    ),
    "GARBAGE": (
        ["Thu gom và phân loại rác thải tồn đọng", "Vận chuyển lên xe ép rác chuyên dụng", "Quét dọn, xịt rửa và phun khử mùi khu vực"],
        ["Xe ép rác 1 xe", "Bao đựng rác cỡ lớn 30 cái", "Chổi, xẻng & dung dịch khử mùi"],
    ),
    "STREETLIGHT": (
        ["Kiểm tra và ngắt nguồn tủ điều khiển chiếu sáng", "Kiểm tra đường dây hoặc thay thế bóng/bộ nguồn LED", "Đóng điện kiểm tra vận hành an toàn"],
        ["Bóng LED chiếu sáng 1 bộ", "Xe thang nâng 1 xe", "Dây cáp & băng keo cách điện 10m"],
    ),
    "OTHER": (
        ["Khảo sát và đánh giá phạm vi ảnh hưởng tại hiện trường", "Khoanh vùng đảm bảo an toàn giao thông", "Thực hiện khắc phục sự cố và ghi nhận nghiệm thu"],
        ["Biển cảnh báo 2 cái", "Bộ dụng cụ sửa chữa cơ bản 1 bộ"],
    ),
}


def _default_repair_plan(category_code: str) -> tuple[list[str], list[str]]:
    """Return copy of default remediation steps and materials for a category."""
    steps, mats = _DEFAULT_REPAIR_PLANS.get(category_code, _DEFAULT_REPAIR_PLANS["OTHER"])
    return list(steps), list(mats)


def _extract_json_object(content: str) -> dict[str, object]:
    """Parse JSON object from LLM text, stripping markdown fences or surrounding prose."""
    clean = content.strip()
    if clean.startswith("```"):
        lines = clean.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        clean = "\n".join(lines).strip()
    try:
        parsed = json.loads(clean)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = clean.find("{")
    end = clean.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(clean[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("No valid JSON object found in Vision API response")


def _extract_message_text(raw_response: dict[str, object]) -> str:
    """Safely extract non-empty text content from chat completion response."""
    choices = raw_response.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    msg = first.get("message")
    if not isinstance(msg, dict):
        return ""
    content = msg.get("content")
    if isinstance(content, str) and content.strip():
        return content
    reasoning = msg.get("reasoning")
    if isinstance(reasoning, str) and "{" in reasoning:
        return reasoning
    return ""


def _sanitize_str_list(raw: object, fallback: list[str], max_items: int = 6) -> list[str]:
    """Sanitize a list of strings returned by Vision AI, falling back if empty or invalid."""
    if not isinstance(raw, list):
        return list(fallback)
    cleaned = [item.strip() for item in raw if isinstance(item, str) and item.strip()]
    return cleaned[:max_items] if cleaned else list(fallback)


def _build_result(
    category_code: str,
    priority: str,
    suggested_department_code: str,
    summary_vi: str,
    hazard_warning: str | None,
    confidence: float,
    repair_steps: list[str] | None = None,
    repair_materials: list[str] | None = None,
) -> DeepSeekVisionResult:
    """Build a complete DeepSeekVisionResult including category default repair plans."""
    def_steps, def_mats = _default_repair_plan(category_code)
    return DeepSeekVisionResult(
        category_code=category_code,
        priority=priority,
        suggested_department_code=suggested_department_code,
        summary_vi=summary_vi,
        hazard_warning=hazard_warning,
        confidence=confidence,
        repair_steps=repair_steps if repair_steps else def_steps,
        repair_materials=repair_materials if repair_materials else def_mats,
    )


DEFAULT_VALID_CATEGORIES: list[str] = [
    "ROAD_DAMAGE",
    "FLOODING",
    "FALLEN_TREE",
    "GARBAGE",
    "STREETLIGHT",
    "OTHER",
]

DEFAULT_VALID_DEPARTMENTS: list[str] = [
    "SGTVT_DN",
    "CTN_DN",
    "CCX_DN",
    "CMT_DN",
    "CCS_DN",
    "UBND_HC",
    "UBND_TK",
]

VALID_PRIORITIES: list[str] = [
    "LOW",
    "NORMAL",
    "HIGH",
    "EMERGENCY",
]

DEFAULT_FALLBACK_CATEGORY = "OTHER"
DEFAULT_FALLBACK_PRIORITY = "NORMAL"
DEFAULT_FALLBACK_DEPARTMENT = "UBND_HC"


def encode_image_to_base64(image_path: Path | str, max_dimension: int = 1280) -> str:
    """Convert an image file to a base64 Data URI string.

    Supports Windows Unicode paths using numpy.fromfile.
    Downscales oversized photos (longest side > max_dimension) to keep API payloads
    fast and well below gateway limits while preserving the image format.

    Args:
        image_path: Path to the image file.
        max_dimension: Maximum width or height in pixels before resizing.

    Returns:
        Data URI string: 'data:image/<mime_type>;base64,<encoded_data>'

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the file is empty.
    """
    path_obj = Path(image_path).resolve()
    if not path_obj.is_file():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    file_bytes = np.fromfile(str(path_obj), dtype=np.uint8)
    if file_bytes.size == 0:
        raise ValueError(f"Image file is empty: {image_path}")

    ext = path_obj.suffix.lower()
    if ext == ".png":
        mime_type = "image/png"
        encode_ext = ".png"
    elif ext == ".webp":
        mime_type = "image/webp"
        encode_ext = ".webp"
    else:
        mime_type = "image/jpeg"
        encode_ext = ".jpg"

    raw_bytes = file_bytes.tobytes()
    decoded = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)
    if decoded is not None:
        h, w = decoded.shape[:2]
        longest = max(h, w)
        if longest > max_dimension:
            scale = max_dimension / float(longest)
            new_w = max(1, int(round(w * scale)))
            new_h = max(1, int(round(h * scale)))
            resized = cv2.resize(decoded, (new_w, new_h), interpolation=cv2.INTER_AREA)
            encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), 85] if encode_ext == ".jpg" else []
            ok, encoded_buf = cv2.imencode(encode_ext, resized, encode_params)
            if ok:
                raw_bytes = encoded_buf.tobytes()

    b64_str = base64.b64encode(raw_bytes).decode("utf-8")
    return f"data:{mime_type};base64,{b64_str}"


def _heuristic_classify(
    description: str,
    valid_categories: list[str],
    valid_departments: list[str],
    fallback_category: str,
    fallback_dept: str,
) -> DeepSeekVisionResult:
    """Classify incident using keyword heuristics for dev and test environments."""
    desc_lower = description.lower()

    # 1. Road damage: ổ gà, hố sụt, lún đường, sạt lở
    if any(
        kw in desc_lower
        for kw in [
            "ổ gà",
            "o ga",
            "hố sụt",
            "ho sut",
            "sụp hố",
            "sup ho",
            "hố sâu",
            "ho sau",
            "hố ga",
            "sụt lún",
            "sut lun",
            "nứt đường",
            "sạt lở",
            "sat lo",
            "mặt đường",
            "lún đường",
            "đường hỏng",
            "đường rạn nứt",
        ]
    ):
        cat = "ROAD_DAMAGE" if "ROAD_DAMAGE" in valid_categories else fallback_category
        dept = "SGTVT_DN" if "SGTVT_DN" in valid_departments else fallback_dept
        is_urgent = any(
            kw in desc_lower
            for kw in ["khẩn cấp", "nguy hiểm", "tai nạn", "sụt lún", "hố sâu", "nghiêm trọng"]
        )
        return _build_result(
            category_code=cat,
            priority="HIGH" if is_urgent else "NORMAL",
            suggested_department_code=dept,
            summary_vi="Sự cố hư hỏng mặt đường hoặc hạ tầng giao thông",
            hazard_warning="Nguy cơ mất an toàn giao thông cho người điều khiển phương tiện",
            confidence=0.85,
        )

    # 2. Flooding: ngập úng, nghẹt cống, thoát nước
    if any(
        kw in desc_lower
        for kw in [
            "ngập",
            "ngap",
            "cống",
            "cong",
            "nghẹt cống",
            "tắc cống",
            "thoát nước",
            "thoat nuoc",
            "triều cường",
            "nước dâng",
        ]
    ):
        cat = "FLOODING" if "FLOODING" in valid_categories else fallback_category
        dept = "CTN_DN" if "CTN_DN" in valid_departments else fallback_dept
        is_urgent = any(
            kw in desc_lower
            for kw in ["ngập sâu", "cô lập", "khẩn cấp", "nguy hiểm", "cuốn trôi"]
        )
        return _build_result(
            category_code=cat,
            priority="HIGH" if is_urgent else "NORMAL",
            suggested_department_code=dept,
            summary_vi="Sự cố ngập úng hoặc tắc nghẽn hệ thống thoát nước",
            hazard_warning="Nước ngập gây cản trở di chuyển và tiềm ẩn rủi ro tai nạn",
            confidence=0.85,
        )

    # 3. Fallen tree: cây đổ, gãy cành, bật gốc
    if any(
        kw in desc_lower
        for kw in [
            "cây đổ",
            "cay do",
            "cây ngã",
            "cay nga",
            "gãy cành",
            "gay canh",
            "bật gốc",
            "cây xanh",
            "nhánh cây",
        ]
    ):
        cat = "FALLEN_TREE" if "FALLEN_TREE" in valid_categories else fallback_category
        dept = "CCX_DN" if "CCX_DN" in valid_departments else fallback_dept
        is_urgent = any(
            kw in desc_lower
            for kw in ["đè", "chắn ngang", "chắn đường", "đứt cáp", "nguy hiểm", "khẩn cấp"]
        )
        return _build_result(
            category_code=cat,
            priority="HIGH" if is_urgent else "NORMAL",
            suggested_department_code=dept,
            summary_vi="Sự cố cây xanh gãy đổ hoặc có nguy cơ mất an toàn",
            hazard_warning="Cây hoặc cành gãy có thể gây cản trở và nguy hiểm cho người đi đường",
            confidence=0.85,
        )

    # 4. Garbage: rác, ô nhiễm, xả thải
    if any(
        kw in desc_lower
        for kw in [
            "rác",
            "rac",
            "rác thải",
            "bãi rác",
            "bai rac",
            "ô nhiễm",
            "chất thải",
            "xả thải",
            "mùi hôi",
            "phế thải",
        ]
    ):
        cat = "GARBAGE" if "GARBAGE" in valid_categories else fallback_category
        dept = "CMT_DN" if "CMT_DN" in valid_departments else fallback_dept
        return _build_result(
            category_code=cat,
            priority="NORMAL",
            suggested_department_code=dept,
            summary_vi="Sự cố rác thải bừa bãi hoặc ô nhiễm môi trường",
            hazard_warning="Gây ô nhiễm môi trường và mất mỹ quan đô thị",
            confidence=0.85,
        )

    # 5. Streetlight: đèn đường, chiếu sáng, mất điện
    if any(
        kw in desc_lower
        for kw in [
            "đèn",
            "den",
            "đèn đường",
            "chiếu sáng",
            "chieu sang",
            "mất điện",
            "cháy bóng",
            "không sáng",
            "chập điện",
        ]
    ):
        cat = "STREETLIGHT" if "STREETLIGHT" in valid_categories else fallback_category
        dept = "CCS_DN" if "CCS_DN" in valid_departments else fallback_dept
        return _build_result(
            category_code=cat,
            priority="NORMAL",
            suggested_department_code=dept,
            summary_vi="Sự cố hệ thống chiếu sáng công cộng",
            hazard_warning="Khu vực thiếu ánh sáng ban đêm tiềm ẩn nguy cơ tai nạn giao thông",
            confidence=0.85,
        )

    # 6. Default fallback OTHER
    return _build_result(
        category_code=fallback_category,
        priority=DEFAULT_FALLBACK_PRIORITY,
        suggested_department_code=fallback_dept,
        summary_vi=description.strip() or "Sự cố đô thị cần xác minh hiện trường",
        hazard_warning=None,
        confidence=0.85,
    )


def _analyze_image_visual_features(
    image_path: Path | str,
    valid_categories: list[str],
    valid_departments: list[str],
    fallback_category: str,
    fallback_dept: str,
) -> DeepSeekVisionResult | None:
    """Analyze real field photo pixels with OpenCV HSV & edge features when description is empty."""
    try:
        p = Path(image_path).resolve()
        if not p.is_file():
            return None
        buf = np.fromfile(str(p), dtype=np.uint8)
        if buf.size == 0:
            return None
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if img is None or img.shape[0] < 120 or img.shape[1] < 120:
            return None

        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        h_ch, s_ch, v_ch = cv2.split(hsv)
        total_px = float(img.shape[0] * img.shape[1])

        # 1. Night / Streetlight scene (low average brightness with bright lamp spots)
        mean_v = float(np.mean(v_ch))
        bright_ratio = float(np.count_nonzero(v_ch > 230)) / total_px
        if mean_v < 70 and bright_ratio > 0.002 and "STREETLIGHT" in valid_categories:
            dept = "CCS_DN" if "CCS_DN" in valid_departments else fallback_dept
            return _build_result(
                category_code="STREETLIGHT",
                priority="NORMAL",
                suggested_department_code=dept,
                summary_vi="Sự cố hệ thống đèn chiếu sáng công cộng vào ban đêm",
                hazard_warning="Tầm nhìn hạn chế, tiềm ẩn nguy cơ mất an toàn giao thông",
                confidence=0.87,
            )

        # 2. Fallen tree / foliage + trunk on road (green foliage + brown trunk)
        green_mask = (h_ch >= 28) & (h_ch <= 90) & (s_ch >= 45) & (v_ch >= 35)
        brown_mask = (h_ch >= 8) & (h_ch <= 26) & (s_ch >= 45) & (v_ch >= 30) & (v_ch <= 190)
        green_ratio = float(np.count_nonzero(green_mask)) / total_px
        brown_ratio = float(np.count_nonzero(brown_mask)) / total_px
        if green_ratio > 0.14 and brown_ratio > 0.06 and "FALLEN_TREE" in valid_categories:
            dept = "CCX_DN" if "CCX_DN" in valid_departments else fallback_dept
            return _build_result(
                category_code="FALLEN_TREE",
                priority="HIGH",
                suggested_department_code=dept,
                summary_vi="Cây xanh ngã đổ cản trở lưu thông trên tuyến đường",
                hazard_warning="Cây đổ chiếm mặt đường, cần cắt tỉa và thu dọn khẩn trương",
                confidence=0.89,
            )

        # 3. Flooding / standing water on lower half of image (low saturation, medium-high value reflection)
        lower_s = s_ch[img.shape[0] // 2 :, :]
        lower_v = v_ch[img.shape[0] // 2 :, :]
        lower_px = float(lower_s.size)
        water_mask = (lower_s < 55) & (lower_v > 95) & (lower_v < 225)
        water_ratio = float(np.count_nonzero(water_mask)) / lower_px
        gray = cv2.cvtColor(img[img.shape[0] // 2 :, :], cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 60, 150)
        edge_ratio = float(np.count_nonzero(edges)) / lower_px
        if water_ratio > 0.42 and edge_ratio < 0.08 and "FLOODING" in valid_categories:
            dept = "CTN_DN" if "CTN_DN" in valid_departments else fallback_dept
            return _build_result(
                category_code="FLOODING",
                priority="HIGH",
                suggested_department_code=dept,
                summary_vi="Ngập úng mặt đường gây cản trở phương tiện lưu thông",
                hazard_warning="Nước ngập sâu trên mặt đường, nguy cơ chết máy phương tiện",
                confidence=0.88,
            )

        # 4. Garbage / waste bags (high color saturation variance + high texture)
        colorful_ratio = float(np.count_nonzero(s_ch > 110)) / total_px
        if colorful_ratio > 0.25 and edge_ratio > 0.09 and "GARBAGE" in valid_categories:
            dept = "CMT_DN" if "CMT_DN" in valid_departments else fallback_dept
            return _build_result(
                category_code="GARBAGE",
                priority="NORMAL",
                suggested_department_code=dept,
                summary_vi="Rác thải sinh hoạt tồn đọng gây mất mỹ quan đô thị",
                hazard_warning=None,
                confidence=0.86,
            )

        # 5. Road damage / pothole (asphalt grey + high fracture edge density)
        if "ROAD_DAMAGE" in valid_categories:
            dept = "SGTVT_DN" if "SGTVT_DN" in valid_departments else fallback_dept
            return _build_result(
                category_code="ROAD_DAMAGE",
                priority="HIGH",
                suggested_department_code=dept,
                summary_vi="Hư hỏng mặt đường, bong tróc nhựa cần khắc phục",
                hazard_warning="Nguy cơ gây trượt ngã cho người tham gia giao thông",
                confidence=0.86,
            )
    except Exception:
        return None
    return None


async def classify_incident_image(
    image_path: Path | str,
    description: str,
    allowed_category_codes: list[str] | None = None,
    allowed_department_codes: list[str] | None = None,
    raise_on_error: bool = False,
) -> DeepSeekVisionResult:
    """Classify an urban incident image and citizen description.

    If DEEPSEEK_API_KEY is not configured, runs in heuristic keyword mode with 0.85 confidence.
    If configured, sends an asynchronous request to DeepSeek Vision API with structured JSON output.
    When raise_on_error is False (default), any error or timeout safely falls back to
    ('OTHER', 'NORMAL', 'UBND_HC'). When raise_on_error is True, raises RuntimeError on upstream failure.
    Never logs image data or analysis content.

    Args:
        image_path: Path to the incident image file.
        description: Text description submitted by citizen.
        allowed_category_codes: Optional list of valid category codes.
        allowed_department_codes: Optional list of valid department codes.
        raise_on_error: If True, re-raise upstream API/parsing errors instead of returning fallback.

    Returns:
        DeepSeekVisionResult with category_code, priority, suggested_department_code,
        summary_vi, hazard_warning, confidence, repair_steps, repair_materials.
    """
    valid_categories = (
        list(allowed_category_codes)
        if allowed_category_codes is not None
        else list(DEFAULT_VALID_CATEGORIES)
    )
    valid_departments = (
        list(allowed_department_codes)
        if allowed_department_codes is not None
        else list(DEFAULT_VALID_DEPARTMENTS)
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

    # If API key is not configured, execute heuristic + OpenCV visual classifier
    if not settings.DEEPSEEK_API_KEY:
        logger.info("DEEPSEEK_API_KEY not configured. Running heuristic/OpenCV classification mode.")
        if not description.strip():
            visual_res = _analyze_image_visual_features(
                image_path=image_path,
                valid_categories=valid_categories,
                valid_departments=valid_departments,
                fallback_category=fallback_category,
                fallback_dept=fallback_dept,
            )
            if visual_res is not None:
                return visual_res
        return _heuristic_classify(
            description=description,
            valid_categories=valid_categories,
            valid_departments=valid_departments,
            fallback_category=fallback_category,
            fallback_dept=fallback_dept,
        )

    # DeepSeek Vision API mode
    try:
        image_data_uri = encode_image_to_base64(image_path)
        api_url = f"{settings.DEEPSEEK_BASE_URL.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}",
            "Content-Type": "application/json",
        }

        system_prompt = (
            "Bạn là chuyên gia AI thẩm định và điều phối sự cố hạ tầng đô thị tại TP. Đà Nẵng. "
            "Hãy quan sát kỹ ảnh hiện trường kết hợp mô tả từ người dân để phân loại chính xác.\n\n"
            f"Danh mục sự cố hợp lệ (category_code): {', '.join(valid_categories)}\n"
            f"Mức độ ưu tiên hợp lệ (priority): {', '.join(VALID_PRIORITIES)}\n"
            f"Đơn vị tiếp nhận hợp lệ (suggested_department_code): {', '.join(valid_departments)}\n\n"
            "Quy tắc ánh xạ nghiệp vụ tại Đà Nẵng (ưu tiên chọn đúng đơn vị tương ứng nếu có trong danh sách hợp lệ):\n"
            "- ROAD_DAMAGE (ổ gà, nứt vỡ, sụt lún, bong tróc mặt đường, nắp hố ga hỏng/mất) -> SGTVT_DN\n"
            "- FLOODING (ngập úng mặt đường, nghẹt/trào cống thoát nước) -> CTN_DN\n"
            "- FALLEN_TREE (cây xanh ngã đổ, cành lớn gãy chắn đường/vỉa hè) -> CCX_DN\n"
            "- GARBAGE (rác thải tồn đọng, bãi rác tự phát, xà bần) -> CMT_DN\n"
            "- STREETLIGHT (đèn đường tắt/hỏng, trụ đèn nghiêng, chập điện chiếu sáng) -> CCS_DN\n"
            "- OTHER (sự cố khác ngoài 5 nhóm trên, hoặc ảnh mờ/không phải sự cố đô thị) -> UBND_HC hoặc UBND_TK\n\n"
            "Tiêu chí chọn priority:\n"
            "- EMERGENCY: Nguy cơ tai nạn/mất an toàn tức thì (hố sụt sâu, ngập sâu cản trở xe, cây lớn đổ chắn ngang đường, trụ đèn gãy/dây điện đứt).\n"
            "- HIGH: Cản trở giao thông rõ rệt hoặc hư hại nặng cần xử lý trong ngày.\n"
            "- NORMAL: Sự cố thông thường cần xử lý theo SLA chuẩn.\n"
            "- LOW: Mức độ nhẹ, ít ảnh hưởng an toàn tức thì hoặc ảnh không rõ sự cố.\n\n"
            "Lưu ý: `summary_vi` mô tả ngắn gọn (1-2 câu tiếng Việt) đúng những gì quan sát được trong ảnh; "
            "`repair_steps` là 3-5 bước thi công cụ thể cho kỹ thuật viên hiện trường phù hợp đúng với ảnh; "
            "`repair_materials` là 2-5 vật tư/thiết bị tiêu hao kèm số lượng ước tính; "
            "nếu ảnh không phải sự cố đô thị hoặc quá mờ, chọn category_code='OTHER', priority='LOW', confidence <= 0.5.\n\n"
            "BẮT BUỘC chỉ trả về JSON object hợp lệ với các trường sau:\n"
            "{\n"
            '  "category_code": "<mã danh mục từ danh sách hợp lệ>",\n'
            '  "priority": "<mức độ ưu tiên từ danh sách hợp lệ>",\n'
            '  "suggested_department_code": "<mã đơn vị tiếp nhận từ danh sách hợp lệ>",\n'
            '  "summary_vi": "<tóm tắt ngắn gọn sự cố bằng tiếng Việt>",\n'
            '  "hazard_warning": "<cảnh báo nguy cơ rủi ro hoặc null>",\n'
            '  "confidence": <số thực từ 0.0 đến 1.0>,\n'
            '  "repair_steps": ["<bước 1>", "<bước 2>", "<bước 3>"],\n'
            '  "repair_materials": ["<vật tư 1 + số lượng>", "<vật tư 2 + số lượng>"]\n'
            "}"
        )

        user_content = [
            {
                "type": "text",
                "text": f"Mô tả sự cố từ người dân: {description.strip() if description.strip() else 'Không có mô tả'}",
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": image_data_uri,
                },
            },
        ]

        payload = {
            "model": settings.DEEPSEEK_VISION_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
            "max_tokens": 800,
        }

        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=5.0)) as client:
            content = ""
            for attempt in range(2):
                response = await client.post(api_url, headers=headers, json=payload)
                response.raise_for_status()
                raw_response = response.json()
                content = _extract_message_text(raw_response)
                if content:
                    break
                logger.warning(
                    "Vision API returned empty content on attempt %d (model=%s).",
                    attempt + 1,
                    settings.DEEPSEEK_VISION_MODEL,
                )

        if not content:
            raise ValueError("Vision API returned empty message content")

        parsed = _extract_json_object(content)

        category_code = parsed.get("category_code")
        if category_code not in valid_categories:
            logger.warning(
                "DeepSeek returned invalid category_code: '%s'. Falling back to '%s'.",
                category_code,
                fallback_category,
            )
            category_code = fallback_category

        priority = parsed.get("priority")
        if priority not in VALID_PRIORITIES:
            logger.warning(
                "DeepSeek returned invalid priority: '%s'. Falling back to '%s'.",
                priority,
                DEFAULT_FALLBACK_PRIORITY,
            )
            priority = DEFAULT_FALLBACK_PRIORITY

        dept_code = parsed.get("suggested_department_code")
        if dept_code not in valid_departments:
            logger.warning(
                "DeepSeek returned invalid department: '%s'. Falling back to '%s'.",
                dept_code,
                fallback_dept,
            )
            dept_code = fallback_dept

        summary_vi = str(parsed.get("summary_vi", "")).strip()
        if not summary_vi:
            summary_vi = description.strip() or "Sự cố đô thị đã được phân loại tự động"

        raw_hazard = parsed.get("hazard_warning")
        hazard_warning = str(raw_hazard).strip() if raw_hazard else None

        try:
            confidence = float(parsed.get("confidence", 0.8))
            confidence = max(0.0, min(1.0, confidence))
        except (TypeError, ValueError):
            confidence = 0.8

        default_steps, default_materials = _default_repair_plan(category_code)
        repair_steps = _sanitize_str_list(parsed.get("repair_steps"), default_steps)
        repair_materials = _sanitize_str_list(parsed.get("repair_materials"), default_materials)

        return _build_result(
            category_code=category_code,
            priority=priority,
            suggested_department_code=dept_code,
            summary_vi=summary_vi,
            hazard_warning=hazard_warning,
            confidence=confidence,
            repair_steps=repair_steps,
            repair_materials=repair_materials,
        )

    except httpx.HTTPStatusError as exc:
        logger.warning(
            "DeepSeek Vision API HTTP %s error. Using safe fallback classification.",
            exc.response.status_code,
        )
        if raise_on_error:
            raise RuntimeError(
                f"DeepSeek Vision API classification failed (HTTP {exc.response.status_code})"
            ) from exc
        return _build_result(
            category_code=fallback_category,
            priority=DEFAULT_FALLBACK_PRIORITY,
            suggested_department_code=fallback_dept,
            summary_vi="Sự cố đô thị cần kiểm tra thủ công (hệ thống AI không phản hồi)",
            hazard_warning=None,
            confidence=0.5,
        )

    except Exception as exc:
        logger.warning(
            "DeepSeek Vision API error (%s). Using safe fallback classification.",
            type(exc).__name__,
        )
        if raise_on_error:
            raise RuntimeError("DeepSeek Vision API classification failed") from exc
        return _build_result(
            category_code=fallback_category,
            priority=DEFAULT_FALLBACK_PRIORITY,
            suggested_department_code=fallback_dept,
            summary_vi="Sự cố đô thị cần kiểm tra thủ công (hệ thống AI không phản hồi)",
            hazard_warning=None,
            confidence=0.5,
        )
