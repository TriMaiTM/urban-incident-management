import asyncio
import json
import os
import sys
from uuid import uuid4

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Add backend directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import delete, select
from geoalchemy2.shape import from_shape
from shapely.geometry import shape

from app.core.database import AsyncSessionLocal, engine
from app.models.category import Category
from app.models.department import Department
from app.models.user import User
from app.models.zone import SystemZone


async def seed_all_data():
    print("Starting data seeding for Danang Core Urban Incident Platform...\n")
    async with AsyncSessionLocal() as session:
        # 1. Seed 7 District System Zones of Da Nang (HC, TK, ST, CL, NHS, LC, HV)
        districts_geojson_path = os.path.join(
            os.path.dirname(__file__), "..", "data", "danang_districts_boundary.geojson"
        )
        with open(districts_geojson_path, "r", encoding="utf-8") as f:
            geojson_data = json.load(f)

        # Remove legacy single umbrella DANANG_CORE record if present so per-district toggle works
        await session.execute(delete(SystemZone).where(SystemZone.id == "DANANG_CORE"))

        for feature in geojson_data["features"]:
            props = feature["properties"]
            geom_shape = shape(feature["geometry"])
            wkb_geom = from_shape(geom_shape, srid=4326)

            existing_zone = await session.execute(
                select(SystemZone).where(SystemZone.id == props["zone_id"])
            )
            zone_obj = existing_zone.scalar_one_or_none()

            bounding_box = {
                "min_lon": props["min_lon"],
                "min_lat": props["min_lat"],
                "max_lon": props["max_lon"],
                "max_lat": props["max_lat"],
            }
            default_active = bool(props.get("is_active", True))

            if not zone_obj:
                zone_obj = SystemZone(
                    id=props["zone_id"],
                    name=props["name"],
                    boundary=wkb_geom,
                    is_active=default_active,
                    bounding_box=bounding_box,
                    description=props["description"],
                )
                session.add(zone_obj)
                print(f"1. [CREATED] District SystemZone: {props['name']} ({props['zone_id']})")
            else:
                print(f"1. [KEPT] Existing District SystemZone: {zone_obj.name} ({zone_obj.id})")

        # 2. Seed Departments
        dept_data = [
            {"code": "SGTVT_DN", "name": "Sở Giao thông Vận tải TP. Đà Nẵng", "level": "CITY_DEPT", "email": "sgtvt@danang.gov.vn", "phone": "02363822058"},
            {"code": "CTN_DN", "name": "Công ty Thoát nước và Xử lý nước thải Đà Nẵng", "level": "UTILITY_COMPANY", "email": "thoatnuoc@danang.gov.vn", "phone": "02363821043"},
            {"code": "CCX_DN", "name": "Công ty Công viên - Cây xanh Đà Nẵng", "level": "UTILITY_COMPANY", "email": "cayxanh@danang.gov.vn", "phone": "02363822180"},
            {"code": "CMT_DN", "name": "Công ty Cổ phần Môi trường Đô thị Đà Nẵng", "level": "UTILITY_COMPANY", "email": "moitruong@danang.gov.vn", "phone": "02363822245"},
            {"code": "CCS_DN", "name": "Công ty Quản lý Vận hành Chiếu sáng Công cộng", "level": "UTILITY_COMPANY", "email": "chieusang@danang.gov.vn", "phone": "02363822555"},
            {"code": "UBND_HC", "name": "Ủy ban Nhân dân Quận Hải Châu", "level": "DISTRICT_GOV", "email": "haichau@danang.gov.vn", "phone": "02363821234"},
            {"code": "UBND_TK", "name": "Ủy ban Nhân dân Quận Thanh Khê", "level": "DISTRICT_GOV", "email": "thanhkhe@danang.gov.vn", "phone": "02363821567"},
            {"code": "UBND_ST", "name": "Ủy ban Nhân dân Quận Sơn Trà", "level": "DISTRICT_GOV", "email": "sontra@danang.gov.vn", "phone": "02363844340"},
            {"code": "UBND_CL", "name": "Ủy ban Nhân dân Quận Cẩm Lệ", "level": "DISTRICT_GOV", "email": "camle@danang.gov.vn", "phone": "02363676579"},
            {"code": "UBND_NHS", "name": "Ủy ban Nhân dân Quận Ngũ Hành Sơn", "level": "DISTRICT_GOV", "email": "nguhanhson@danang.gov.vn", "phone": "02363836115"},
            {"code": "UBND_LC", "name": "Ủy ban Nhân dân Quận Liên Chiểu", "level": "DISTRICT_GOV", "email": "lienchieu@danang.gov.vn", "phone": "02363842228"},
            {"code": "UBND_HV", "name": "Ủy ban Nhân dân Huyện Hòa Vang", "level": "DISTRICT_GOV", "email": "hoavang@danang.gov.vn", "phone": "02363846118"},
        ]

        dept_map = {}
        for d in dept_data:
            existing = await session.execute(select(Department).where(Department.code == d["code"]))
            dept_obj = existing.scalar_one_or_none()
            if not dept_obj:
                dept_obj = Department(
                    id=uuid4(),
                    code=d["code"],
                    name=d["name"],
                    level=d["level"],
                    contact_email=d["email"],
                    contact_phone=d["phone"]
                )
                session.add(dept_obj)
                print(f"2. [CREATED] Department: {d['name']}")
            dept_map[d["code"]] = dept_obj

        await session.flush()

        # 3. Seed Incident Categories
        cat_data = [
            {"code": "ROAD_DAMAGE", "name": "Hư hỏng mặt đường / Ổ gà / Lún sụt", "sla": 48, "dept": "SGTVT_DN"},
            {"code": "FLOODING", "name": "Ngập úng đô thị / Tắc cống rãnh", "sla": 12, "dept": "CTN_DN"},
            {"code": "FALLEN_TREE", "name": "Cây xanh gãy đổ / Nguy cơ ngã", "sla": 4, "dept": "CCX_DN"},
            {"code": "GARBAGE", "name": "Rác thải ứ đọng / Điểm tập kết rác tự phát", "sla": 12, "dept": "CMT_DN"},
            {"code": "STREETLIGHT", "name": "Đèn chiếu sáng công cộng hỏng", "sla": 24, "dept": "CCS_DN"},
            {"code": "OTHER", "name": "Sự cố trật tự / Hạ tầng đô thị khác", "sla": 48, "dept": "UBND_HC"},
        ]

        for c in cat_data:
            existing = await session.execute(select(Category).where(Category.code == c["code"]))
            cat_obj = existing.scalar_one_or_none()
            dept_id = dept_map.get(c["dept"]).id if c["dept"] in dept_map else None

            if not cat_obj:
                cat_obj = Category(
                    id=uuid4(),
                    code=c["code"],
                    name=c["name"],
                    default_sla_hours=c["sla"],
                    default_department_id=dept_id
                )
                session.add(cat_obj)
                print(f"3. [CREATED] Category: {c['name']} (SLA: {c['sla']}h)")
            else:
                cat_obj.default_sla_hours = c["sla"]
                cat_obj.default_department_id = dept_id

        # 4. Seed 4 Demo Users with Hashed Passwords
        from app.core.security import get_password_hash
        default_pwd_hash = get_password_hash("Password123@")

        users_to_seed = [
            {
                "email": "admin@danang.gov.vn",
                "phone": "0905000001",
                "full_name": "Quản Trị Viên Trung Tâm IOC Đà Nẵng",
                "role": "ADMIN",
                "dept": "UBND_HC"
            },
            {
                "email": "dispatcher@danang.gov.vn",
                "phone": "0905000002",
                "full_name": "Điều Phối Viên Tổng Đài 1022 Đà Nẵng",
                "role": "DISPATCHER",
                "dept": "UBND_HC"
            },
            {
                "email": "tech.thoatnuoc@danang.gov.vn",
                "phone": "0905000003",
                "full_name": "Kỹ Thuật Viên Thoát Nước (CTN_DN)",
                "role": "TECHNICIAN",
                "dept": "CTN_DN"
            },
            {
                "email": "tech.gtvt@danang.gov.vn",
                "phone": "0905000011",
                "full_name": "Kỹ Thuật Viên Cầu Đường (SGTVT_DN)",
                "role": "TECHNICIAN",
                "dept": "SGTVT_DN"
            },
            {
                "email": "tech.cayxanh@danang.gov.vn",
                "phone": "0905000012",
                "full_name": "Kỹ Thuật Viên Cây Xanh (CCX_DN)",
                "role": "TECHNICIAN",
                "dept": "CCX_DN"
            },
            {
                "email": "tech.moitruong@danang.gov.vn",
                "phone": "0905000013",
                "full_name": "Kỹ Thuật Viên Môi Trường (CMT_DN)",
                "role": "TECHNICIAN",
                "dept": "CMT_DN"
            },
            {
                "email": "tech.chieusang@danang.gov.vn",
                "phone": "0905000014",
                "full_name": "Kỹ Thuật Viên Chiếu Sáng (CCS_DN)",
                "role": "TECHNICIAN",
                "dept": "CCS_DN"
            },
            {
                "email": "tech.haichau@danang.gov.vn",
                "phone": "0905000015",
                "full_name": "Kỹ Thuật Viên Trật Tự Đô Thị (UBND_HC)",
                "role": "TECHNICIAN",
                "dept": "UBND_HC"
            },
            {
                "email": "tech.thanhkhe@danang.gov.vn",
                "phone": "0905000016",
                "full_name": "Đội Quy tắc Đô thị (UBND_TK)",
                "role": "TECHNICIAN",
                "dept": "UBND_TK"
            },
            {
                "email": "tech.sontra@danang.gov.vn",
                "phone": "0905000017",
                "full_name": "Đội Quy tắc Đô thị (UBND_ST)",
                "role": "TECHNICIAN",
                "dept": "UBND_ST"
            },
            {
                "email": "tech.camle@danang.gov.vn",
                "phone": "0905000018",
                "full_name": "Đội Quy tắc Đô thị (UBND_CL)",
                "role": "TECHNICIAN",
                "dept": "UBND_CL"
            },
            {
                "email": "tech.nguhanhson@danang.gov.vn",
                "phone": "0905000019",
                "full_name": "Đội Quy tắc Đô thị (UBND_NHS)",
                "role": "TECHNICIAN",
                "dept": "UBND_NHS"
            },
            {
                "email": "tech.lienchieu@danang.gov.vn",
                "phone": "0905000020",
                "full_name": "Đội Quy tắc Đô thị (UBND_LC)",
                "role": "TECHNICIAN",
                "dept": "UBND_LC"
            },
            {
                "email": "tech.hoavang@danang.gov.vn",
                "phone": "0905000021",
                "full_name": "Đội Quy tắc Đô thị (UBND_HV)",
                "role": "TECHNICIAN",
                "dept": "UBND_HV"
            },
            {
                "email": "citizen@danang.gov.vn",
                "phone": "0905000004",
                "full_name": "Nguyễn Văn Công Dân Đà Nẵng",
                "role": "CITIZEN",
                "dept": None
            },
        ]

        for u in users_to_seed:
            existing_user = await session.execute(
                select(User).where(User.email == u["email"])
            )
            user_obj = existing_user.scalar_one_or_none()
            user_dept_id = dept_map.get(u["dept"]).id if u["dept"] and u["dept"] in dept_map else None

            if not user_obj:
                user_obj = User(
                    id=uuid4(),
                    email=u["email"],
                    phone=u["phone"],
                    full_name=u["full_name"],
                    password_hash=default_pwd_hash,
                    auth_provider="LOCAL",
                    role=u["role"],
                    department_id=user_dept_id
                )
                session.add(user_obj)
                print(f"4. [CREATED] User: {u['email']} (Role: {u['role']})")
            else:
                print(f"4. [KEPT] Existing User: {u['email']} (Role: {user_obj.role})")

        await session.commit()
        print("\nAll seed data committed successfully!")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_all_data())
