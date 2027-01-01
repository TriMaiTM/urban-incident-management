from datetime import datetime, timezone
import logging
import os
from uuid import uuid4
import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, get_password_hash, verify_password
from app.models.incident import Incident
from app.models.user import User
from app.schemas.auth import (
    GoogleLoginIn,
    PasswordChangeIn,
    TokenOut,
    UserLoginIn,
    UserOut,
    UserProfileUpdateIn,
    UserRegisterIn,
    UserShiftUpdateIn,
)

router = APIRouter(prefix="/auth", tags=["Authentication & Profile"])
logger = logging.getLogger(__name__)


@router.post(
    "/register",
    response_model=TokenOut,
    status_code=status.HTTP_201_CREATED,
    summary="Đăng ký tài khoản công dân mới"
)
async def register(
    body: UserRegisterIn,
    db: AsyncSession = Depends(get_db)
):
    """
    Đăng ký tài khoản mới bằng Email hoặc Số điện thoại + Mật khẩu.
    Mặc định vai trò của người dùng tạo mới là CITIZEN.
    """
    # 1. Kiểm tra trùng email (không phân biệt hoa/thường)
    normalized_email = body.email.strip().lower() if body.email else None
    normalized_phone = body.phone.strip() if body.phone else None

    if normalized_email:
        existing_email = await db.execute(
            select(User).where(func.lower(User.email) == normalized_email)
        )
        if existing_email.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Email '{normalized_email}' đã được đăng ký trong hệ thống."
            )

    # 2. Kiểm tra trùng số điện thoại
    if normalized_phone:
        existing_phone = await db.execute(select(User).where(User.phone == normalized_phone))
        if existing_phone.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Số điện thoại '{normalized_phone}' đã được đăng ký trong hệ thống."
            )

    # 3. Tạo người dùng mới
    new_user = User(
        id=uuid4(),
        email=normalized_email,
        phone=normalized_phone,
        full_name=body.full_name.strip(),
        password_hash=get_password_hash(body.password),
        auth_provider="LOCAL",
        role="CITIZEN"
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    # 4. Cấp phát JWT token
    token = create_access_token(subject=new_user.id, role=new_user.role)
    expires_in_seconds = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60

    return TokenOut(
        access_token=token,
        token_type="bearer",
        expires_in_seconds=expires_in_seconds,
        user=UserOut.model_validate(new_user)
    )


@router.post(
    "/login",
    response_model=TokenOut,
    summary="Đăng nhập bằng Email/SĐT và Mật khẩu"
)
async def login(
    body: UserLoginIn,
    db: AsyncSession = Depends(get_db)
):
    """
    Đăng nhập bằng Email hoặc Số điện thoại kết hợp với Mật khẩu.
    Trả về JWT Bearer token và thông tin vai trò của người dùng.
    """
    username = body.username.strip()
    username_lower = username.lower()
    stmt = select(User).where(
        or_(func.lower(User.email) == username_lower, User.phone == username)
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user or not user.password_hash or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Thông tin đăng nhập không chính xác (sai email/số điện thoại hoặc mật khẩu)."
        )

    if getattr(user, "is_locked", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản của bạn đã bị khóa bởi quản trị viên."
        )

    token = create_access_token(subject=user.id, role=user.role)
    expires_in_seconds = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60

    return TokenOut(
        access_token=token,
        token_type="bearer",
        expires_in_seconds=expires_in_seconds,
        user=UserOut.model_validate(user)
    )


@router.post(
    "/google",
    response_model=TokenOut,
    summary="Đăng nhập một chạm bằng Google OAuth 2.0"
)
async def login_with_google(
    body: GoogleLoginIn,
    db: AsyncSession = Depends(get_db)
):
    """
    Xác thực Google ID Token nhận từ frontend Google Sign-In SDK.
    Tự động tạo tài khoản mới nếu email chưa từng đăng ký.
    """
    token_str = body.id_token.strip()

    # Only allow mock_google_token inside automated pytest runs (never in dev/prod runtime)
    if os.getenv("PYTEST_CURRENT_TEST") and token_str.startswith("mock_google_token:"):
        mock_email = token_str.split(":", 1)[1].strip().lower()
        google_email = mock_email
        google_name = mock_email.split("@")[0].replace(".", " ").capitalize()
        google_picture = "https://lh3.googleusercontent.com/a/default-user"
    else:
        # Verify token directly with Google tokeninfo endpoint using safe query params
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(
                    "https://oauth2.googleapis.com/tokeninfo",
                    params={"id_token": token_str},
                )
                if res.status_code != 200:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Google ID Token không hợp lệ hoặc đã hết hạn."
                    )
                payload = res.json()
                configured_client_id = (settings.GOOGLE_CLIENT_ID or "").strip()
                if not configured_client_id or configured_client_id.lower().startswith("your_"):
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Máy chủ chưa cấu hình GOOGLE_CLIENT_ID hợp lệ để xác thực Google OAuth.",
                    )
                if payload.get("aud") != configured_client_id:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Google ID Token không khớp ứng dụng đã đăng ký (aud mismatch).",
                    )
                email_verified = payload.get("email_verified")
                if email_verified not in (True, "true", "True"):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Địa chỉ email Google chưa được xác minh."
                    )
                raw_email = payload.get("email")
                google_email = raw_email.strip().lower() if isinstance(raw_email, str) else None
                google_name = payload.get("name") or google_email
                google_picture = payload.get("picture")
        except httpx.RequestError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Không thể kết nối đến máy chủ Google để xác thực. Vui lòng thử lại sau."
            )

    if not google_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google Token không chứa thông tin địa chỉ email."
        )

    # Kiểm tra xem user đã tồn tại theo email chưa
    stmt = select(User).where(func.lower(User.email) == google_email)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        user = User(
            id=uuid4(),
            email=google_email,
            full_name=google_name,
            auth_provider="GOOGLE",
            role="CITIZEN",
            avatar_url=google_picture
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    else:
        if getattr(user, "is_locked", False):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản của bạn đã bị khóa bởi quản trị viên."
            )
        if user.auth_provider == "LOCAL" and user.role in {"ADMIN", "DISPATCHER", "TECHNICIAN"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản cán bộ nội bộ bắt buộc đăng nhập bằng mật khẩu."
            )
        # Cập nhật avatar mới nếu có
        if google_picture and not user.avatar_url:
            user.avatar_url = google_picture
            await db.commit()
            await db.refresh(user)

    token = create_access_token(subject=user.id, role=user.role)
    expires_in_seconds = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60

    return TokenOut(
        access_token=token,
        token_type="bearer",
        expires_in_seconds=expires_in_seconds,
        user=UserOut.model_validate(user)
    )


@router.get(
    "/me",
    response_model=UserOut,
    summary="Lấy thông tin tài khoản hiện tại"
)
async def get_my_profile(
    current_user: User = Depends(get_current_user)
):
    """
    Trả về thông tin hồ sơ và vai trò của người dùng đang đăng nhập dựa trên JWT Bearer token.
    """
    return UserOut.model_validate(current_user)


@router.patch(
    "/me",
    response_model=UserOut,
    summary="Cập nhật hồ sơ cá nhân của người dùng đang đăng nhập"
)
async def update_my_profile(
    body: UserProfileUpdateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserOut:
    """Cập nhật họ tên, số điện thoại hoặc ảnh đại diện của tài khoản hiện tại."""
    if body.phone is not None and body.phone.strip() != (current_user.phone or ""):
        clean_phone = body.phone.strip()
        existing_phone = await db.execute(
            select(User).where(User.phone == clean_phone, User.id != current_user.id)
        )
        if existing_phone.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Số điện thoại '{clean_phone}' đã được sử dụng bởi tài khoản khác.",
            )
        current_user.phone = clean_phone

    if body.full_name is not None and body.full_name.strip():
        current_user.full_name = body.full_name.strip()

    if body.avatar_url is not None:
        current_user.avatar_url = body.avatar_url.strip() or None

    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    return UserOut.model_validate(current_user)


@router.post(
    "/change-password",
    status_code=status.HTTP_200_OK,
    summary="Đổi mật khẩu tài khoản hiện tại"
)
async def change_my_password(
    body: PasswordChangeIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Xác minh mật khẩu hiện tại và cập nhật mật khẩu mới cho người dùng đang đăng nhập."""
    if not current_user.password_hash or not verify_password(body.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không chính xác.",
        )

    current_user.password_hash = get_password_hash(body.new_password)
    db.add(current_user)
    await db.commit()
    return {"message": "Đổi mật khẩu thành công."}


@router.patch(
    "/shift",
    response_model=UserOut,
    summary="Cập nhật trạng thái nhận ca / kết thúc ca trực của cán bộ hiện trường",
)
async def update_my_shift(
    body: UserShiftUpdateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["TECHNICIAN", "DISPATCHER", "ADMIN"])),
) -> UserOut:
    """Lưu trạng thái nhận ca/kết thúc ca trực thật vào PostgreSQL để IOC theo dõi."""
    if not body.is_on_shift and current_user.role == "TECHNICIAN":
        active_res = await db.execute(
            select(func.count(Incident.id)).where(
                Incident.assigned_technician_id == current_user.id,
                Incident.status == "IN_PROGRESS",
            )
        )
        if int(active_res.scalar_one() or 0) > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bạn đang xử lý sự cố (IN_PROGRESS). Vui lòng hoàn thành nghiệm thu hoặc trả phiếu về IOC trước khi kết thúc ca.",
            )

    current_user.is_on_shift = body.is_on_shift
    current_user.shift_started_at = datetime.now(timezone.utc) if body.is_on_shift else None
    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    logger.info(
        "Shift updated: user_id=%s email=%s is_on_shift=%s shift_started_at=%s",
        current_user.id,
        current_user.email,
        current_user.is_on_shift,
        current_user.shift_started_at.isoformat() if current_user.shift_started_at else None,
    )
    return UserOut.model_validate(current_user)

