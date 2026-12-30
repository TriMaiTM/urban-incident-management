# Package 3 Plan: Clean Test Tickets + IOC Dispatcher, Field Technician & Admin

## Goal
Clean the 2 leftover E2E test incidents (`DN-202612-7WUJ`, `DN-202612-UMFI`) with broken temp images, document Google OAuth & Dev Menu env keys in `frontend/.env.example`, and harden all IOC Dispatcher, Field Technician, Admin, and Open311 screens to run on real persisted backend data with zero fake delays/GPS/mocks and clean ESLint checks.

## Scope
- **Step 3.0 — Prep:** Delete `DN-202612-7WUJ` & `DN-202612-UMFI` from live DB, update `frontend/.env.example`, create branch `feat/package-3-ioc-tech-admin`.
- **Step 3.1 — IOC Dispatcher:** `backend-api.ts`, `CommandCenterScreen.tsx`, `VerifyScreen.tsx`, `FieldUnitsScreen.tsx`, `SlaWatchScreen.tsx`, `IncidentsScreen.tsx`.
- **Step 3.2 — Field Technician:** `technicianData.ts`, `TaskListScreen.tsx`, `TaskDetailScreen.tsx`, `TaskResolveScreen.tsx`, `TechnicianHistoryScreen.tsx`, `TechnicianProfileScreen.tsx`.
- **Step 3.3 — Admin & Open311:** `SettingsScreen.tsx`, `UsersScreen.tsx`, `AnalyticsScreen.tsx`, `AuditLogsScreen.tsx`, `Open311Screen.tsx`, `SystemSettingsScreen.tsx` (lint-only fix).
- **Step 3.4 — Verification, Reviewer Gate & Commit:** `npx tsc --noEmit`, `npx eslint <modified files> --quiet`, `npm run build`, independent `reviewer` subagent `STATUS: PASS`, commit on `feat/package-3-ioc-tech-admin`.

## Non-Goals (Strictly Off-Limits)
- Backend API / DB schema / seed files (completed in Package 1).
- Custom YOLOv8n-ONNX anonymization model (Package 4).
- Untracked thesis artifacts (`docs/report/*`, `Diagram.mdj`, `Diagram_EN.mdj`).
- GIS polygon drawing logic inside `SystemSettingsScreen.tsx` / `GoongBentoMap.tsx`.

## Allowed Files
- `docs/plans/package-3-ioc-tech-admin.md`
- `frontend/.env.example`
- `frontend/src/lib/backend-api.ts`
- `frontend/src/screens/CommandCenterScreen.tsx`
- `frontend/src/screens/VerifyScreen.tsx`
- `frontend/src/screens/FieldUnitsScreen.tsx`
- `frontend/src/screens/SlaWatchScreen.tsx`
- `frontend/src/screens/IncidentsScreen.tsx`
- `frontend/src/screens/technicianData.ts`
- `frontend/src/screens/TaskListScreen.tsx`
- `frontend/src/screens/TaskDetailScreen.tsx`
- `frontend/src/screens/TaskResolveScreen.tsx`
- `frontend/src/screens/TechnicianHistoryScreen.tsx`
- `frontend/src/screens/TechnicianProfileScreen.tsx`
- `frontend/src/screens/SettingsScreen.tsx`
- `frontend/src/screens/UsersScreen.tsx`
- `frontend/src/screens/AnalyticsScreen.tsx`
- `frontend/src/screens/AuditLogsScreen.tsx`
- `frontend/src/screens/Open311Screen.tsx`
- `frontend/src/screens/SystemSettingsScreen.tsx`

## Steps
- [x] **Step 3.0:** Clean leftover E2E test tickets (`DN-202612-7WUJ`, `DN-202612-UMFI`), update `frontend/.env.example`, branch `feat/package-3-ioc-tech-admin`.
- [x] **Step 3.1:** Harden IOC Dispatcher screens (`CommandCenterScreen`, `VerifyScreen`, `FieldUnitsScreen`, `SlaWatchScreen`, `IncidentsScreen`) & `backend-api.ts` types.
- [x] **Step 3.2:** Harden Field Technician screens (`technicianData`, `TaskListScreen`, `TaskDetailScreen`, `TaskResolveScreen`, `TechnicianHistoryScreen`, `TechnicianProfileScreen`).
- [x] **Step 3.3:** Harden Admin & Open311 screens (`SettingsScreen`, `UsersScreen`, `AnalyticsScreen`, `AuditLogsScreen`, `Open311Screen`, `SystemSettingsScreen` lint fix).
- [x] **Step 3.4:** Verify (`tsc`, `eslint --quiet` on modified files, `npm run build`), pass independent `reviewer` subagent (`STATUS: PASS`), commit on `feat/package-3-ioc-tech-admin`.

## Handoff
- **Done:** Deleted `DN-202612-7WUJ` & `DN-202612-UMFI` from Docker PostgreSQL (9 seeded incidents remain); updated `frontend/.env.example`; hardened all IOC Dispatcher, Field Technician, Admin & Open311 screens (`reviewer` re-audit: `STATUS: PASS`).
- **Checks:** `npx tsc --noEmit` (exit 0), `npx eslint <18 Package 3 files> --quiet` (exit 0), `npm run build` (exit 0, 35/35 routes).
- **Non-blocking nits:** Move `failed` banner inside Category card in `SettingsScreen.tsx`; keep `FieldUnitsScreen.tsx` selectable list strictly `actionable` when empty.
- **Next step:** Proceed to Package 4 (custom YOLOv8n-ONNX `face` + `vn_license_plate` local anonymization tier in `backend/app/services/anonymizer.py`).

## Verification Commands
```powershell
cd d:\HK10\DATN\frontend
npx tsc --noEmit
npx eslint <modified Package 3 files> --quiet
npm run build
```

## Risks
- `apiListUsers` may return HTTP 403 for `DISPATCHER` role when loading technicians in `CommandCenterScreen.tsx` — degrade gracefully to department-only dispatch.
- Live geolocation API may be denied in desktop browsers — `TaskResolveScreen.tsx` must surface a clear retry/permission notice instead of fabricating coordinates.
