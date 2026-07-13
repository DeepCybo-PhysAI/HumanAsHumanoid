# Video Trim Tool Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local browser tool for side-by-side ego/exo video preview and safe `_trimmed.mp4` generation.

**Architecture:** A dependency-free Python HTTP server in `tools/trim_videos.py` owns video discovery, validation, ffprobe duration lookup, and ffmpeg trim execution. The browser UI is embedded in that script and talks to JSON endpoints. Unit tests in `tests/test_trim_videos.py` cover the pure helper functions before the server is wired together.

**Tech Stack:** Python standard library, `unittest`, `ffmpeg`, `ffprobe`, plain HTML/CSS/JavaScript.

---

### Task 1: Helper Tests

**Files:**
- Create: `tests/test_trim_videos.py`
- Create: `tools/trim_videos.py`

- [ ] **Step 1: Write failing helper tests**

Create `tests/test_trim_videos.py` with tests for discovering paired files, validating time ranges, building output paths, and refusing overwrites.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest tests.test_trim_videos -v`
Expected: fail because `tools.trim_videos` does not exist yet.

- [ ] **Step 3: Implement minimal helper functions**

Create `tools/trim_videos.py` with `VideoPair`, `discover_pairs`, `parse_time`, `validate_range`, `trimmed_output_path`, and `ensure_output_available`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest tests.test_trim_videos -v`
Expected: all helper tests pass.

### Task 2: Local Server And UI

**Files:**
- Modify: `tools/trim_videos.py`
- Test: `tests/test_trim_videos.py`

- [ ] **Step 1: Add failing API tests**

Extend `tests/test_trim_videos.py` to verify API payload helpers serialize pairs and validate trim requests.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest tests.test_trim_videos -v`
Expected: fail because API helper functions are not implemented yet.

- [ ] **Step 3: Implement server, endpoints, and embedded UI**

Add `ThreadingHTTPServer` routes:
- `GET /` serves the UI.
- `GET /api/pairs` returns discovered task pairs and durations.
- `POST /api/trim` validates requested ranges and runs ffmpeg.
- `GET /videos/<path>` serves local video files from `site/videos`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest tests.test_trim_videos -v`
Expected: all tests pass.

### Task 3: Verification

**Files:**
- Verify: `tools/trim_videos.py`
- Verify: `tests/test_trim_videos.py`

- [ ] **Step 1: Syntax check**

Run: `python3 -m py_compile tools/trim_videos.py tests/test_trim_videos.py`
Expected: exit 0.

- [ ] **Step 2: Unit tests**

Run: `python3 -m unittest tests.test_trim_videos -v`
Expected: all tests pass.

- [ ] **Step 3: Server smoke check**

Run the server briefly on a local port and request `/api/pairs`.
Expected: JSON includes the current ego/exo task folders under `site/videos`.
