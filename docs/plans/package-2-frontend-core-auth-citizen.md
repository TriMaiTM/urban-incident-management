# Package 2 Plan: Frontend Core, Real Auth & Citizen Flows

## Goal
Harden the frontend core layer (controlled inputs, route guard, navigation, API error/session handling, coordinate projection, and ticket store), replace all fake/mock authentication flows with real backend authentication and real Google Identity Services SDK, and fix all data/scoping/UX bugs across citizen-facing screens so the platform runs end-to-end on real data.

## Scope
- **Step 2.1 — Core UI, Route Guard, Nav, API & Ticket Store:** `InputField` controlled mode, `DevMenu` gating & session validation in `ClientRouteShell`, real user identity in `TopPillNav` & `currentRole` spoofing fix in `nav.tsx`, 422/401/shift/filter hardening in `backend-api.ts`, coordinate alignment & safe `getTicket` / error-propagating mutations in `tickets.ts`.
- **Step 2.2 — Real Auth Screens:** `LoginScreen`, `RegisterScreen`, `ForgotPasswordScreen`, `ProfileScreen`, `AuthShell` (zero fake OTP, zero mock Google token, zero silent catches).
- **Step 2.3 — Citizen Flows:** `CitizenShell`, `citizenData`, `HomeScreen`, `ReportScreen`, `MyReportsScreen`, `ReportDetailScreen`, `TrackingScreen`, `FeedbackScreen`, `NotificationsScreen`, `IncidentListScreen`, `LeaderboardScreen`, `ExceptionScreens`.
- **Step 2.4 — Verification, Reviewer Audit & Commit:** `npx tsc --noEmit`, `npm run lint`, `npm run build`, independent `reviewer` subagent `STATUS: PASS`, commit on `feat/package-2-frontend-core-auth-citizen`.

## Non-Goals (Strictly Off-Limits)
- Backend API / DB / seed / test files (completed in Package 1).
- IOC Dispatcher, Field Technician, and Admin screens (Package 3) — minimal null-guards only if `getTicket(id)` returning `Ticket | undefined` requires it for typecheck.
- Custom YOLOv8n-ONNX anonymization model (Package 4).
- Untracked thesis artifacts (`docs/report/*`, `Diagram.mdj`, `Diagram_EN.mdj`).

## Allowed Files
- `docs/plans/package-2-frontend-core-auth-citizen.md`
- `frontend/src/components/data.tsx`
- `frontend/src/components/ClientRouteShell.tsx`
- `frontend/src/components/DevMenu.tsx`
- `frontend/src/app/leaderboard/page.tsx`
- `frontend/src/components/nav.tsx`
- `frontend/src/lib/backend-api.ts`
- `frontend/src/data/tickets.ts`
- `frontend/src/components/GoongBentoMap.tsx` (read/export bounds only if needed)
- `frontend/src/screens/auth/LoginScreen.tsx`
- `frontend/src/screens/auth/RegisterScreen.tsx`
- `frontend/src/screens/auth/ForgotPasswordScreen.tsx`
- `frontend/src/screens/auth/ProfileScreen.tsx`
- `frontend/src/screens/auth/AuthShell.tsx`
- `frontend/src/screens/citizen/CitizenShell.tsx`
- `frontend/src/screens/citizen/citizenData.ts`
- `frontend/src/screens/HomeScreen.tsx`
- `frontend/src/screens/citizen/ReportScreen.tsx`
- `frontend/src/screens/citizen/MyReportsScreen.tsx`
- `frontend/src/screens/citizen/ReportDetailScreen.tsx`
- `frontend/src/screens/citizen/TrackingScreen.tsx`
- `frontend/src/screens/citizen/FeedbackScreen.tsx`
- `frontend/src/screens/citizen/NotificationsScreen.tsx`
- `frontend/src/screens/citizen/IncidentListScreen.tsx`
- `frontend/src/screens/citizen/LeaderboardScreen.tsx`
- `frontend/src/screens/citizen/ExceptionScreens.tsx`
- Any minimal null-guard caller of `getTicket(id)` strictly required to satisfy `tsc --noEmit`.

## Steps
- [x] **Step 2.1:** Harden Frontend core UI (`InputField`), `ClientRouteShell`/`DevMenu`, `nav.tsx`, `backend-api.ts`, and `tickets.ts`.
- [x] **Step 2.2:** Replace mock/fake Auth flows with real credentials & Google Identity Services SDK (`LoginScreen`, `RegisterScreen`, `ForgotPasswordScreen`, `ProfileScreen`, `AuthShell`).
- [x] **Step 2.3:** Fix all Citizen screens (`CitizenShell`, `citizenData`, `HomeScreen`, `ReportScreen`, `MyReportsScreen`, `ReportDetailScreen`, `TrackingScreen`, `FeedbackScreen`, `NotificationsScreen`, `IncidentListScreen`, `LeaderboardScreen`, `ExceptionScreens`).
- [x] **Step 2.4:** Verify with `npx tsc --noEmit`, `npx eslint <26 Package 2 files> --quiet`, `npm run build`, pass independent `reviewer` subagent audit (`STATUS: PASS`), and commit on `feat/package-2-frontend-core-auth-citizen`.

## Handoff
- **Done:** All 4 steps verified and approved (`reviewer` re-audit: `STATUS: PASS`).
- **Checks:** `npx tsc --noEmit` (exit 0), `npx eslint <26 Package 2 files> --quiet` (exit 0), `npm run build` (exit 0, 35/35 routes).
- **Pre-existing lint note:** Full `npm run lint` reports pre-existing errors in untouched Package 3 files (`AnalyticsScreen`, `AuditLogsScreen`, `CommandCenterScreen`, `FieldUnitsScreen`, `GoongBentoMap`, `IncidentsScreen`, `Open311Screen`, `SlaWatchScreen`, `SystemSettingsScreen`, `UsersScreen`).
- **Follow-up / Next step:** Proceed to Package 3 (IOC Dispatcher, Field Technician, and Admin screens).
- **Env note:** Set `NEXT_PUBLIC_GOOGLE_CLIENT_ID` in `frontend/.env.local` to enable the real Google Sign-In button; `NEXT_PUBLIC_ENABLE_DEV_MENU` defaults off so `DevMenu` and demo quick-fill buttons remain hidden.

## Verification Commands
```powershell
cd d:\HK10\DATN\frontend
npx tsc --noEmit
npm run lint
npm run build
```

## Risks
- React 19 ESLint hooks rules (`react-hooks/set-state-in-effect`, `react-hooks/exhaustive-deps`) when syncing controlled states and auth listeners.
- SSR/prerender safety for `window`, `document`, and `localStorage` during `npm run build`.
- Changing `getTicket(id)` return type to `Ticket | undefined` may surface callers in IOC/Tech/Admin screens requiring minimal null-guards.
