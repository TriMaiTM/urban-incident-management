"""Service for managing temporary Facebook Messenger sessions and Graph API messaging."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import math
import os
import re
import urllib.parse
import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class MessengerSession:
    """In-memory representation of an ongoing incident report session from Facebook Messenger."""

    psid: str
    image_url: str | None = None
    lat: float | None = None
    long: float | None = None
    text: str | None = None
    pending_lat: float | None = None
    pending_long: float | None = None
    pending_address: str | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def is_expired(self, ttl_seconds: int = 900) -> bool:
        """Check if the session has expired past the given TTL in seconds (default: 15 minutes)."""
        now = datetime.now(timezone.utc)
        updated = self.updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        return (now - updated).total_seconds() > ttl_seconds

    def is_complete(self) -> bool:
        """Check whether the session has both an incident image URL and GPS coordinates."""
        return bool(self.image_url) and self.lat is not None and self.long is not None


class MessengerSessionManager:
    """Manager for tracking multi-step citizen incident reports from Facebook Messenger."""

    def __init__(self) -> None:
        self._sessions: dict[str, MessengerSession] = {}
        self._ticket_timestamps: dict[str, list[datetime]] = {}

    def get_session(self, psid: str) -> MessengerSession | None:
        """Get an existing active session for a PSID, or None if not found or expired."""
        session = self._sessions.get(psid)
        if session is not None and session.is_expired():
            self._sessions.pop(psid, None)
            return None
        return session

    def get_or_create_session(self, psid: str) -> MessengerSession:
        """Get an existing active session or create a new one if missing or expired."""
        session = self._sessions.get(psid)
        if session is not None and not session.is_expired():
            return session
        new_session = MessengerSession(psid=psid)
        self._sessions[psid] = new_session
        return new_session

    def update_image(self, psid: str, image_url: str) -> MessengerSession:
        """Update or set the incident image URL for the PSID session."""
        session = self.get_or_create_session(psid)
        session.image_url = image_url
        session.updated_at = datetime.now(timezone.utc)
        return session

    def update_location(self, psid: str, lat: float, long: float) -> MessengerSession:
        """Update or set the incident GPS coordinates for the PSID session."""
        session = self.get_or_create_session(psid)
        session.lat = lat
        session.long = long
        session.updated_at = datetime.now(timezone.utc)
        return session

    def update_text(self, psid: str, text: str) -> MessengerSession:
        """Update or set optional incident description text for the PSID session."""
        session = self.get_or_create_session(psid)
        session.text = text
        session.updated_at = datetime.now(timezone.utc)
        return session

    def clear_session(self, psid: str) -> None:
        """Clear and remove a PSID session after successful ticket creation or cancellation."""
        self._sessions.pop(psid, None)

    def set_pending_location(
        self, psid: str, lat: float, long: float, address: str
    ) -> MessengerSession:
        """Store a forward-geocoded candidate location awaiting citizen confirmation."""
        session = self.get_or_create_session(psid)
        session.pending_lat = lat
        session.pending_long = long
        session.pending_address = address
        session.updated_at = datetime.now(timezone.utc)
        return session

    def confirm_pending_location(self, psid: str) -> MessengerSession | None:
        """Promote pending geocoded location into confirmed session coordinates."""
        session = self.get_session(psid)
        if session is None or session.pending_lat is None or session.pending_long is None:
            return None
        session.lat = session.pending_lat
        session.long = session.pending_long
        session.pending_lat = None
        session.pending_long = None
        session.updated_at = datetime.now(timezone.utc)
        return session

    def clear_pending_location(self, psid: str) -> None:
        """Clear any pending geocoded candidate location."""
        session = self.get_session(psid)
        if session is not None:
            session.pending_lat = None
            session.pending_long = None
            session.pending_address = None
            session.updated_at = datetime.now(timezone.utc)

    def is_rate_limited(
        self, psid: str, max_tickets: int = 3, window_seconds: int = 600
    ) -> bool:
        """Check whether a PSID has reached the sliding-window ticket submission limit."""
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=window_seconds)
        recent = [ts for ts in self._ticket_timestamps.get(psid, []) if ts >= cutoff]
        if recent:
            self._ticket_timestamps[psid] = recent
        else:
            self._ticket_timestamps.pop(psid, None)
        return len(recent) >= max_tickets

    def record_ticket_submission(self, psid: str) -> None:
        """Record a completed ticket submission timestamp for rate limiting."""
        now = datetime.now(timezone.utc)
        self._ticket_timestamps.setdefault(psid, []).append(now)

    def clear_rate_limits(self) -> None:
        """Clear all recorded per-PSID rate limit timestamps (useful in tests)."""
        self._ticket_timestamps.clear()

    def cleanup_expired_sessions(self, ttl_seconds: int = 900) -> int:
        """Remove all expired sessions from memory and return the count of purged sessions."""
        expired_psids = [
            psid for psid, session in self._sessions.items()
            if session.is_expired(ttl_seconds)
        ]
        for psid in expired_psids:
            self._sessions.pop(psid, None)
        return len(expired_psids)


messenger_session_manager = MessengerSessionManager()


async def send_facebook_message(
    psid: str,
    text: str,
    page_token: str | None = None,
    client: httpx.AsyncClient | None = None,
    *,
    quick_replies: list[tuple[str, str]] | None = None,
    buttons: list[dict[str, str]] | None = None,
) -> bool:
    """Send a response message to a Facebook Messenger user via Meta Send API.

    Supports plain text, optional Quick Replies, and optional Button Template (1-3 buttons).
    Returns True if the message was successfully dispatched (status 200), False otherwise.
    Never raises an unhandled exception to prevent crashing the webhook pipeline.
    """
    token = page_token or settings.FACEBOOK_PAGE_ACCESS_TOKEN
    if not token:
        logger.warning(
            "FACEBOOK_PAGE_ACCESS_TOKEN is not configured; skipping message delivery to PSID %s",
            psid,
        )
        return False

    if buttons:
        message_body: dict[str, object] = {
            "attachment": {
                "type": "template",
                "payload": {
                    "template_type": "button",
                    "text": text[:640],
                    "buttons": buttons[:3],
                },
            }
        }
    else:
        message_body = {"text": text}

    if quick_replies:
        message_body["quick_replies"] = [
            {
                "content_type": "text",
                "title": title[:20],
                "payload": payload,
            }
            for title, payload in quick_replies[:13]
        ]

    url = "https://graph.facebook.com/v21.0/me/messages"
    payload = {
        "recipient": {"id": psid},
        "message": message_body,
        "messaging_type": "RESPONSE",
    }
    params = {"access_token": token}

    try:
        if client is not None:
            response = await client.post(url, json=payload, params=params)
        else:
            async with httpx.AsyncClient(timeout=15.0) as internal_client:
                response = await internal_client.post(url, json=payload, params=params)

        if response.status_code == 200:
            logger.info("Successfully dispatched Facebook message to PSID %s", psid)
            return True

        logger.error(
            "Facebook Send API returned non-200 status %s for PSID %s: %s",
            response.status_code,
            psid,
            response.text,
        )
        return False
    except Exception as exc:
        logger.exception("Failed to send Facebook message to PSID %s: %s", psid, exc)
        return False


async def download_image_bytes(
    image_url: str,
    timeout: float = 15.0,
    client: httpx.AsyncClient | None = None,
) -> bytes:
    """Download image binary bytes from a public or signed URL.

    Raises:
        httpx.HTTPError: If the HTTP request fails or returns an error status code.
        ValueError: If the downloaded response content is empty.
    """
    if client is not None:
        response = await client.get(image_url, timeout=timeout)
    else:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as internal_client:
            response = await internal_client.get(image_url)

    response.raise_for_status()
    if not response.content:
        raise ValueError(f"Downloaded image content from {image_url} is empty.")
    return response.content


def _normalize_and_validate_coordinates(a: float, b: float) -> tuple[float, float] | None:
    """Validate coordinate numbers and normalize to (lat, long) order.

    Rules:
    - If a in [8.0, 24.0] and b in [102.0, 112.0]: lat = a, long = b (Vietnam geobounds).
    - If b in [8.0, 24.0] and a in [102.0, 112.0]: lat = b, long = a (automatically swapped).
    - If outside Vietnam but valid global WGS84 (-90 <= a <= 90 and -180 <= b <= 180):
      lat = a, long = b.
    - Otherwise returns None.
    """
    if not (math.isfinite(a) and math.isfinite(b)):
        return None

    # Vietnam Geobounds check (lat ~8.0-24.0, long ~102.0-112.0)
    if 8.0 <= a <= 24.0 and 102.0 <= b <= 112.0:
        return (a, b)
    if 8.0 <= b <= 24.0 and 102.0 <= a <= 112.0:
        return (b, a)

    # Global WGS84 bounds check
    if -90.0 <= a <= 90.0 and -180.0 <= b <= 180.0:
        return (a, b)

    return None


def extract_coordinates_from_text(text: str) -> tuple[float, float] | None:
    """Extract and validate GPS coordinates (lat, long) from free-form text, Apple Maps, or Google Maps URLs.

    Supports:
    - Apple Maps URLs (query parameters ll=, sll=, q=)
    - Google Maps URLs (query parameters q=, ll=, daddr=, etc., and path pattern @lat,long)
    - Labeled coordinates in English (lat/lon) and Vietnamese (vĩ độ/kinh độ)
    - Raw decimal number pairs separated by comma, semicolon, or whitespace

    Automatically swaps (long, lat) to (lat, long) if coordinates fall within Vietnam geobounds.
    Returns (lat, long) tuple of floats, or None if no valid coordinates are found.
    """
    if not text or not str(text).strip():
        return None

    unquoted = urllib.parse.unquote(text)

    # Pattern 1: Apple Maps URL (maps.apple.com with query params ll=, sll=, q=)
    if "maps.apple.com" in unquoted:
        for param in ("ll", "sll", "q"):
            match = re.search(
                rf"[?&]{param}=(-?\d+(?:\.\d+)?)[,;+ ]+(-?\d+(?:\.\d+)?)",
                unquoted,
            )
            if match:
                coords = _normalize_and_validate_coordinates(
                    float(match.group(1)), float(match.group(2))
                )
                if coords is not None:
                    return coords

    # Pattern 2: Google Maps URL (query params q=, ll=, daddr=, etc., or @lat,long path)
    if any(domain in unquoted for domain in ("google.com/maps", "maps.google.com", "goo.gl")):
        for param in ("q", "ll", "daddr", "query", "destination", "saddr"):
            match = re.search(
                rf"[?&]{param}=(?:loc:)?(-?\d+(?:\.\d+)?)[,;+ ]+(-?\d+(?:\.\d+)?)",
                unquoted,
            )
            if match:
                coords = _normalize_and_validate_coordinates(
                    float(match.group(1)), float(match.group(2))
                )
                if coords is not None:
                    return coords

    # Standalone @lat,long (e.g., copied directly from a Google Maps URL)
    standalone_at = re.search(r"@(-?\d+(?:\.\d+)?)[,;+ ]+(-?\d+(?:\.\d+)?)", unquoted)
    if standalone_at:
        coords = _normalize_and_validate_coordinates(
            float(standalone_at.group(1)), float(standalone_at.group(2))
        )
        if coords is not None:
            return coords

    # Pattern 3: Labeled coordinates (English & Vietnamese prefixes)
    lat_match = re.search(
        r"(?i)\b(?:vĩ\s*độ|vi\s*do|vi\s*độ|vĩ\s*do|lat(?:itude)?)\s*[:=]?\s*(?:là|is)?\s*(-?\d+(?:\.\d+)?)",
        unquoted,
    )
    long_match = re.search(
        r"(?i)\b(?:kinh\s*độ|kinh\s*do|long(?:itude)?|lon|lng)\s*[:=]?\s*(?:là|is)?\s*(-?\d+(?:\.\d+)?)",
        unquoted,
    )
    if lat_match and long_match:
        coords = _normalize_and_validate_coordinates(
            float(lat_match.group(1)), float(long_match.group(1))
        )
        if coords is not None:
            return coords

    # Pattern 4: Raw decimal coordinate pairs (e.g., "16.0611, 108.2208" or "16.0611; 108.2208")
    raw_matches = re.finditer(
        r"(?<![\w.-])(-?\d+\.\d+)\s*[,; \t/|]+\s*(-?\d+\.\d+)(?![\w.-])",
        unquoted,
    )
    for rm in raw_matches:
        coords = _normalize_and_validate_coordinates(
            float(rm.group(1)), float(rm.group(2))
        )
        if coords is not None:
            return coords

    return None


async def configure_messenger_profile(
    page_token: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> tuple[bool, str]:
    """Configure Get Started button, greeting text, and Persistent Menu via Meta Graph API."""
    token = page_token or settings.FACEBOOK_PAGE_ACCESS_TOKEN
    if not token:
        return False, "FACEBOOK_PAGE_ACCESS_TOKEN is not configured."

    url = "https://graph.facebook.com/v21.0/me/messenger_profile"
    body = {
        "get_started": {"payload": "GET_STARTED"},
        "greeting": [
            {
                "locale": "default",
                "text": (
                    "Chào bạn! Tổng đài sự cố đô thị Đà Nẵng sẵn sàng hỗ trợ. "
                    "Gửi ảnh hiện trường và vị trí để bên mình tiếp nhận xử lý nhanh nhé."
                ),
            }
        ],
        "persistent_menu": [
            {
                "locale": "default",
                "composer_input_disabled": False,
                "call_to_actions": [
                    {
                        "type": "postback",
                        "title": "Báo sự cố mới",
                        "payload": "REPORT_NEW",
                    },
                    {
                        "type": "postback",
                        "title": "Tra cứu mã phiếu",
                        "payload": "TRACK_TICKET",
                    },
                    {
                        "type": "postback",
                        "title": "Hướng dẫn gửi vị trí",
                        "payload": "GUIDE_LOCATION",
                    },
                ],
            }
        ],
    }
    params = {"access_token": token}

    try:
        if client is not None:
            response = await client.post(url, json=body, params=params)
        else:
            async with httpx.AsyncClient(timeout=15.0) as internal_client:
                response = await internal_client.post(url, json=body, params=params)

        if response.status_code == 200:
            return True, response.text
        return False, f"HTTP {response.status_code}: {response.text}"
    except Exception as exc:
        return False, str(exc)


_TICKET_CODE_RE = re.compile(r"\b(DN-\d{6}-[A-Z0-9]{4})\b", re.IGNORECASE)


def extract_ticket_code(text: str | None) -> str | None:
    """Extract a Da Nang ticket code (DN-YYYYMM-XXXX) from free-form Messenger text."""
    if not text:
        return None
    match = _TICKET_CODE_RE.search(text.strip())
    return match.group(1).upper() if match else None


async def reverse_geocode_danang(
    lat: float,
    lng: float,
    fallback_district: str | None = None,
) -> str:
    """Reverse geocode (lat, lng) to a readable Da Nang street address with safe fallback."""
    fallback = (
        f"{fallback_district}, Đà Nẵng"
        if fallback_district
        else f"Đà Nẵng (GPS: {lat:.5f}, {lng:.5f})"
    )
    if os.getenv("PYTEST_CURRENT_TEST"):
        return fallback

    goong_key = (settings.GOONG_API_KEY or "").strip()
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            if goong_key and not goong_key.lower().startswith("your_"):
                res = await client.get(
                    "https://rsapi.goong.io/Geocode",
                    params={"latlng": f"{lat},{lng}", "api_key": goong_key},
                )
                if res.status_code == 200:
                    results = res.json().get("results") or []
                    if results and isinstance(results[0].get("formatted_address"), str):
                        addr = results[0]["formatted_address"].strip()
                        if addr:
                            return addr

            nom_res = await client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "accept-language": "vi"},
                headers={"User-Agent": "danang-urban-incident-platform/1.0"},
            )
            if nom_res.status_code == 200:
                data = nom_res.json()
                display = data.get("display_name")
                if isinstance(display, str) and display.strip():
                    parts = [p.strip() for p in display.split(",") if p.strip()]
                    return ", ".join(parts[:4])
    except Exception as exc:
        logger.warning("Reverse geocoding failed for (%s, %s): %s", lat, lng, exc)

    return fallback


_HOUSE_NUMBER_ADDR_RE = re.compile(r"^\d+[a-zA-Z]?(?:/\d+)?\s+\S+")
_DANANG_ADDR_KEYWORDS: tuple[str, ...] = (
    "đường",
    "duong",
    "phố",
    "kiệt",
    "kiet",
    "hẻm",
    "hem",
    "ngõ",
    "ngo",
    "phường",
    "p.",
    "quận",
    "q.",
    "huyện",
    "cầu ",
    "ngã tư",
    "nút giao",
    "tổ ",
    "hải châu",
    "hai chau",
    "thanh khê",
    "thanh khe",
    "sơn trà",
    "son tra",
    "cẩm lệ",
    "cam le",
    "ngũ hành sơn",
    "ngu hanh son",
    "liên chiểu",
    "lien chieu",
    "hòa vang",
    "hoa vang",
    "hòa xuân",
    "hoa xuan",
    "hòa cường",
    "hoa cuong",
    "mỹ an",
    "my an",
    "an hải",
    "an hai",
)


def looks_like_danang_address(text: str | None) -> bool:
    """Heuristic check for whether free-form Messenger text looks like a Da Nang street address."""
    if not text:
        return False
    clean = text.strip()
    if len(clean) < 6:
        return False
    if _HOUSE_NUMBER_ADDR_RE.match(clean):
        return True
    lowered = clean.lower()
    return any(kw in lowered for kw in _DANANG_ADDR_KEYWORDS)


def _in_danang_bounds(lat: float, lon: float) -> bool:
    return 15.9 <= lat <= 16.3 and 107.8 <= lon <= 108.4


async def forward_geocode_danang(address: str) -> tuple[float, float, str] | None:
    """Forward geocode a Da Nang street address to (lat, lon, formatted_address)."""
    clean = address.strip()
    if not clean or os.getenv("PYTEST_CURRENT_TEST"):
        return None

    query = clean if "đà nẵng" in clean.lower() or "da nang" in clean.lower() else f"{clean}, Đà Nẵng"
    goong_key = (settings.GOONG_API_KEY or "").strip()

    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            if goong_key and not goong_key.lower().startswith("your_"):
                res = await client.get(
                    "https://rsapi.goong.io/Geocode",
                    params={"address": query, "api_key": goong_key},
                )
                if res.status_code == 200:
                    results = res.json().get("results") or []
                    if results:
                        first = results[0]
                        loc = (first.get("geometry") or {}).get("location") or {}
                        lat_v = loc.get("lat")
                        lng_v = loc.get("lng")
                        fmt = first.get("formatted_address")
                        if (
                            isinstance(lat_v, (int, float))
                            and isinstance(lng_v, (int, float))
                            and _in_danang_bounds(float(lat_v), float(lng_v))
                        ):
                            label = fmt.strip() if isinstance(fmt, str) and fmt.strip() else query
                            return float(lat_v), float(lng_v), label

            nom_res = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={
                    "format": "jsonv2",
                    "limit": 1,
                    "countrycodes": "vn",
                    "viewbox": "107.8,16.3,108.4,15.9",
                    "bounded": 1,
                    "accept-language": "vi",
                    "q": query,
                },
                headers={"User-Agent": "danang-urban-incident-platform/1.0"},
            )
            if nom_res.status_code == 200:
                items = nom_res.json() or []
                if items:
                    first = items[0]
                    lat_v = float(first["lat"])
                    lon_v = float(first["lon"])
                    if _in_danang_bounds(lat_v, lon_v):
                        display = first.get("display_name")
                        if isinstance(display, str) and display.strip():
                            parts = [p.strip() for p in display.split(",") if p.strip()]
                            label = ", ".join(parts[:4])
                        else:
                            label = query
                        return lat_v, lon_v, label
    except Exception as exc:
        logger.warning("Forward geocoding failed for '%s': %s", clean, exc)

    return None
