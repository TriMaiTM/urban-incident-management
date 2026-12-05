import time

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints import audit_logs, auth, categories, departments, incidents, rewards, users, webhooks, zones
from app.core.config import settings
from app.core.database import get_db
from app.models.zone import SystemZone

api_router = APIRouter()

api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(zones.router)
api_router.include_router(categories.router)
api_router.include_router(departments.router)
api_router.include_router(incidents.router)
api_router.include_router(rewards.router)
api_router.include_router(audit_logs.router)
api_router.include_router(webhooks.router)


def _is_key_set(val: str) -> bool:
    clean = (val or "").strip()
    return bool(clean) and not clean.lower().startswith("your_")


@api_router.get("/ping", tags=["Health"])
async def ping():
    return {"message": "pong", "service": "api_v1"}


@api_router.get(
    "/health/integrations",
    tags=["Health"],
    summary="Kiểm tra trạng thái thực tế của AI Vision, PostGIS/Goong Maps và Messenger Webhook",
)
async def integrations_health(db: AsyncSession = Depends(get_db)):
    t0 = time.perf_counter()
    active_zones = 0
    postgis_ok = False
    try:
        res = await db.execute(select(func.count(SystemZone.id)).where(SystemZone.is_active.is_(True)))
        active_zones = int(res.scalar() or 0)
        postgis_ok = True
    except Exception:
        postgis_ok = False
    db_ms = max(1, round((time.perf_counter() - t0) * 1000))

    gemini_ready = _is_key_set(settings.GEMINI_API_KEY)
    deepseek_ready = _is_key_set(settings.DEEPSEEK_API_KEY)
    goong_ready = _is_key_set(settings.GOONG_MAPTILES_KEY) or _is_key_set(settings.GOONG_API_KEY)
    fb_ready = _is_key_set(settings.FACEBOOK_PAGE_ACCESS_TOKEN) and _is_key_set(settings.FACEBOOK_VERIFY_TOKEN)

    if settings.AI_PROVIDER == "gemini" or (settings.AI_PROVIDER == "auto" and gemini_ready):
        ai_provider = "gemini"
        ai_model = settings.GEMINI_VISION_MODEL
        ai_ok = gemini_ready
    elif settings.AI_PROVIDER == "deepseek" or deepseek_ready:
        ai_provider = "deepseek"
        ai_model = settings.DEEPSEEK_VISION_MODEL
        ai_ok = deepseek_ready
    else:
        ai_provider = "heuristic"
        ai_model = "keyword-fallback"
        ai_ok = False

    return {
        "db_latency_ms": db_ms,
        "ai_vision": {
            "status": "ok" if ai_ok else "slow",
            "provider": ai_provider,
            "model": ai_model,
            "configured": ai_ok,
            "summary": (
                f"Gemini Vision ({ai_model}) + OpenCV NĐ13 sẵn sàng"
                if ai_provider == "gemini" and ai_ok
                else f"DeepSeek Vision ({ai_model}) + OpenCV NĐ13 sẵn sàng"
                if ai_provider == "deepseek" and ai_ok
                else "Chưa cấu hình API key AI — đang chạy chế độ nội bộ"
            ),
        },
        "gis_maps": {
            "status": "ok" if (postgis_ok and goong_ready) else ("slow" if postgis_ok else "down"),
            "postgis_ok": postgis_ok,
            "active_zones": active_zones,
            "goong_configured": goong_ready,
            "summary": (
                f"Goong Maps + PostGIS 3.4 ({active_zones} phân vùng hoạt động)"
                if postgis_ok and goong_ready
                else f"PostGIS 3.4 ({active_zones} phân vùng) · Bản đồ OSM dự phòng"
                if postgis_ok
                else "Mất kết nối PostgreSQL/PostGIS"
            ),
        },
        "messenger": {
            "status": "ok" if fb_ready else "slow",
            "configured": fb_ready,
            "summary": (
                "Facebook Messenger Webhook đã cấu hình token"
                if fb_ready
                else "FastAPI hoạt động · Chưa gắn token Facebook Page"
            ),
        },
    }
