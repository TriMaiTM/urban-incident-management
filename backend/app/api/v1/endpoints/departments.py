"""Department endpoints for Danang Urban Incident Management Platform."""

from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.department import Department
from app.models.incident import Incident
from app.models.user import User
from app.schemas.incident import DepartmentCreateIn, DepartmentOut, DepartmentUpdateIn

router = APIRouter(prefix="/departments", tags=["Departments & Agencies"])

_DEPARTMENT_STATIONS: dict[str, tuple[float, float, str]] = {
    "SGTVT_DN": (108.2241, 16.0777, "24 Trần Phú, Hải Châu (TTHC TP)"),
    "CTN_DN": (108.2108, 16.0301, "18 Hồ Nguyên Trừng, Hải Châu"),
    "CCX_DN": (108.2417, 16.0472, "141 Ngũ Hành Sơn, Ngũ Hành Sơn"),
    "CMT_DN": (108.2219, 16.0372, "471 Núi Thành, Hải Châu"),
    "CCS_DN": (108.2190, 16.0636, "19 Lê Hồng Phong, Hải Châu"),
    "UBND_HC": (108.2232, 16.0620, "270 Trần Phú, Hải Châu"),
    "UBND_TK": (108.1827, 16.0666, "503 Trần Cao Vân, Thanh Khê"),
    "UBND_ST": (108.2374, 16.0764, "02 Đông Giang, Sơn Trà"),
    "UBND_CL": (108.2044, 16.0157, "40 Ông Ích Đường, Cẩm Lệ"),
    "UBND_NHS": (108.2596, 15.9986, "486 Lê Văn Hiến, Ngũ Hành Sơn"),
    "UBND_LC": (108.1618, 16.0672, "168 Nguyễn Sinh Sắc, Liên Chiểu"),
    "UBND_HV": (108.1518, 16.0008, "TTHC Hòa Vang, QL14B, Hòa Phong"),
}


class FieldUnitOut(BaseModel):
    id: str
    department_id: UUID
    code: str
    name: str
    level: str
    status: Literal["idle", "moving", "working"]
    lng: float
    lat: float
    crew_count: int
    on_shift_count: int = 0
    active_incidents: int
    in_progress_incidents: int
    contact_phone: str | None = None
    note: str


@router.get(
    "/field-units",
    response_model=list[FieldUnitOut],
    summary="Lấy danh sách đội cơ động hiện trường từ dữ liệu đơn vị & phiếu thật",
)
async def get_field_units(
    db: AsyncSession = Depends(get_db),
) -> list[FieldUnitOut]:
    """Tổng hợp trạng thái thực tế của từng đơn vị dựa trên kỹ thuật viên và số phiếu đang xử lý."""
    dept_res = await db.execute(select(Department).order_by(Department.level, Department.name))
    departments = list(dept_res.scalars().all())

    tech_res = await db.execute(
        select(
            User.department_id,
            func.count(User.id),
            func.count(User.id).filter(User.is_on_shift.is_(True)),
        )
        .where(User.role == "TECHNICIAN", User.is_locked.is_(False), User.department_id.is_not(None))
        .group_by(User.department_id)
    )
    tech_counts: dict[UUID, int] = {}
    on_shift_counts: dict[UUID, int] = {}
    for row in tech_res.all():
        tech_counts[row[0]] = int(row[1])
        on_shift_counts[row[0]] = int(row[2])

    inc_res = await db.execute(
        select(Incident.assigned_department_id, Incident.status, func.count(Incident.id))
        .where(
            Incident.assigned_department_id.is_not(None),
            Incident.status.in_(["ASSIGNED", "IN_PROGRESS"]),
        )
        .group_by(Incident.assigned_department_id, Incident.status)
    )
    assigned_map: dict[UUID, int] = {}
    in_progress_map: dict[UUID, int] = {}
    for dept_id, inc_status, cnt in inc_res.all():
        if inc_status == "IN_PROGRESS":
            in_progress_map[dept_id] = int(cnt)
        elif inc_status == "ASSIGNED":
            assigned_map[dept_id] = int(cnt)

    units: list[FieldUnitOut] = []
    for idx, dept in enumerate(departments):
        in_prog = in_progress_map.get(dept.id, 0)
        assigned = assigned_map.get(dept.id, 0)
        active = in_prog + assigned
        if in_prog > 0:
            unit_status: Literal["idle", "moving", "working"] = "working"
            note = f"Đang thi công {in_prog} sự cố"
        elif assigned > 0:
            unit_status = "moving"
            note = f"Đang di chuyển ({assigned} phiếu được giao)"
        else:
            unit_status = "idle"
            note = _DEPARTMENT_STATIONS.get(dept.code, (108.212, 16.067, f"Trạm {dept.name}"))[2]

        lng, lat, _ = _DEPARTMENT_STATIONS.get(
            dept.code,
            (108.195 + (idx % 5) * 0.012, 16.045 + (idx // 5) * 0.012, dept.name),
        )
        units.append(
            FieldUnitOut(
                id=str(dept.id),
                department_id=dept.id,
                code=dept.code,
                name=dept.name,
                level=dept.level,
                status=unit_status,
                lng=lng,
                lat=lat,
                crew_count=tech_counts.get(dept.id, 0),
                on_shift_count=on_shift_counts.get(dept.id, 0),
                active_incidents=active,
                in_progress_incidents=in_prog,
                contact_phone=dept.contact_phone,
                note=note,
            )
        )
    return units


@router.get(
    "",
    response_model=list[DepartmentOut],
    summary="Lấy danh sách các đơn vị tiếp nhận xử lý",
)
@router.get(
    "/",
    response_model=list[DepartmentOut],
    include_in_schema=False,
)
async def get_departments(
    db: AsyncSession = Depends(get_db),
) -> list[DepartmentOut]:
    """
    Truy vấn toàn bộ đơn vị tiếp nhận xử lý tại Đà Nẵng từ CSDL.
    Sắp xếp theo cấp bậc đơn vị (level) và tên đơn vị (name).
    """
    stmt = select(Department).order_by(Department.level, Department.name)
    result = await db.execute(stmt)
    departments = result.scalars().all()
    return list(departments)


@router.post(
    "",
    response_model=DepartmentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Thêm mới đơn vị xử lý sự cố đô thị (Chỉ ADMIN)",
)
@router.post(
    "/",
    response_model=DepartmentOut,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def create_department(
    body: DepartmentCreateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN"])),
) -> DepartmentOut:
    """Quản trị viên thêm mới đơn vị hoặc đội quản lý đô thị."""
    clean_code = body.code.strip().upper()
    existing = await db.execute(select(Department).where(Department.code == clean_code))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Mã đơn vị '{clean_code}' đã tồn tại trong hệ thống.",
        )

    dept = Department(
        id=uuid4(),
        code=clean_code,
        name=body.name.strip(),
        level=body.level.strip().upper(),
        contact_email=body.contact_email.strip() if body.contact_email else None,
        contact_phone=body.contact_phone.strip() if body.contact_phone else None,
    )
    db.add(dept)
    await db.commit()
    await db.refresh(dept)
    return DepartmentOut.model_validate(dept)


@router.patch(
    "/{department_id}",
    response_model=DepartmentOut,
    summary="Cập nhật thông tin đơn vị xử lý (Chỉ ADMIN)",
)
async def update_department(
    department_id: UUID,
    body: DepartmentUpdateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN"])),
) -> DepartmentOut:
    """Quản trị viên cập nhật tên, cấp đơn vị hoặc thông tin liên hệ của đơn vị xử lý."""
    dept = await db.get(Department, department_id)
    if not dept:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy đơn vị với ID '{department_id}'.",
        )

    if body.name is not None and body.name.strip():
        dept.name = body.name.strip()
    if body.level is not None and body.level.strip():
        dept.level = body.level.strip().upper()
    if body.contact_email is not None:
        dept.contact_email = body.contact_email.strip() or None
    if body.contact_phone is not None:
        dept.contact_phone = body.contact_phone.strip() or None

    db.add(dept)
    await db.commit()
    await db.refresh(dept)
    return DepartmentOut.model_validate(dept)

