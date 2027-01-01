# Package 1: Backend Hardening, Decree 13 Privacy, State Machine Integrity & Real Technician Shifts

- **Branch:** `feat/package-1-backend-hardening`
- **Status:** Completed (Reviewer `STATUS: PASS`)

## Goal
Eliminate critical backend crashes, security holes, Decree 13/2023/ND-CP privacy leaks, state-machine deadlocks/races, and fake/unrealistic shift & team seeding before thesis defense (09/01/2027).

## Scope (Allowed Files)
- `backend/app/core/config.py`
- `backend/app/models/user.py`
- `backend/app/schemas/auth.py`
- `backend/app/schemas/incident.py`
- `backend/app/services/trust_verifier.py`
- `backend/app/services/rewards.py`
- `backend/app/api/v1/endpoints/auth.py`
- `backend/app/api/v1/endpoints/departments.py`
- `backend/app/api/v1/endpoints/users.py`
- `backend/app/api/v1/endpoints/rewards.py`
- `backend/app/api/v1/endpoints/incidents.py`
- `backend/app/api/open311.py`
- `backend/scripts/init_db.py`
- `backend/scripts/seed_data.py`
- `backend/tests/*` (affected tests + new `test_package1_hardening.py`)

## Non-goals (Off-limits in Package 1)
- No Frontend changes (scheduled for Package 2 & 3)
- No YOLOv8n-ONNX training/integration (scheduled for Package 4)
- No destructive DB operations or overwriting existing user passwords/GIS polygons
- Do not touch untracked `docs/report/*` or `Diagram*.mdj`

## Steps
- [x] **Step 1.1:** Fix `departments.py` `User.is_active` crash, harden `auth.py` Google OAuth & `PATCH /auth/shift`, add `is_on_shift`/`shift_started_at` to `User` + `init_db.py`, harden `users.py` self-demotion & `department_id` clear, seed 5 missing UBND districts + 6 department technicians in `seed_data.py`.
- [x] **Step 1.2:** Harden Decree 13 privacy (`_apply_incident_detail_privacy` stripping `ai_classification_raw` internals & `citizen_contact`, applied on `POST /incidents`, generic error messages), Open311 `media_url`/SLA/active category validation, Rewards `CITIZEN`-only + masked names + VN UTC+7 daily cap + `FOR UPDATE` double-spend lock.
- [x] **Step 1.3:** Fix AI triage race (`status == "SUBMITTED"`), respect `Category.default_sla_hours`, prevent citizen `EMERGENCY` override, remove `IN_PROGRESS` deadlock + add Technician return-to-IOC (`ASSIGNED`/`IN_PROGRESS` → `TRIAGED` with mandatory note), require NEW `AFTER_PROOF` after `REOPENED` + unique filename, verify `AFTER_PROOF` EXIF GPS & block `BEFORE_ORIGINAL` hash reuse, fix Trust Score (`baseline=60`, drop `TRIAGED`, VN EXIF timezone, self-cancel excluded from spam penalty), technician dept filtering & IDs on `list_incidents`, harden `vote-duplicate`, fix default `GEMINI_VISION_MODEL`.
- [x] **Step 1.4:** Add `backend/tests/test_package1_hardening.py`, update affected tests, run `py -m compileall -q app` + `py -m pytest`, pass independent `reviewer` subagent audit (`STATUS: PASS`), commit on working branch.
