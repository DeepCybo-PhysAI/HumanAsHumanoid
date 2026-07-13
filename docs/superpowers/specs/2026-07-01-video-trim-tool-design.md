# Video Trim Tool Design

## Goal

Build a local helper for manually trimming paired ego/exo videos under `site/videos` while comparing the two views side by side.

## Scope

- Discover task folders in `site/videos`.
- Pair files ending in `_ego.mp4` and `_exo.mp4`.
- Show ego and exo videos side by side in a local browser page.
- Let the user enter independent start and end times for each video.
- Generate new `_trimmed.mp4` outputs in the same folder.
- Never overwrite the source videos.

## Approach

Create a small dependency-free Python HTTP server at `tools/trim_videos.py`. The server will serve a single HTML interface and JSON endpoints for listing video pairs, probing durations, and running ffmpeg trims. Static video files will be served from `site/videos` through the same server so the browser can preview local files reliably.

The UI will use plain HTML, CSS, and JavaScript embedded in the Python file. It will provide a task selector, two synchronized video panes, shared playback controls, time fields for ego/exo, and buttons to copy current playback time into start/end fields. Submitting the trim request calls the backend, which invokes `ffmpeg` with `-ss`, `-to`, and stream copy first.

## Outputs

For input files such as:

- `videos/mofang/mofang_ego.mp4`
- `videos/mofang/mofang_exo.mp4`

The default outputs will be:

- `videos/mofang/mofang_ego_trimmed.mp4`
- `videos/mofang/mofang_exo_trimmed.mp4`

If an output already exists, the tool will return an error and ask the user to delete it or use a different suffix. This keeps accidental overwrites out of the workflow.

## Error Handling

- Missing ffmpeg or ffprobe returns a clear startup/runtime error.
- Missing ego/exo partner files are omitted from the task list.
- Invalid time ranges are rejected before ffmpeg runs.
- ffmpeg failures are reported in the web UI with stderr details.

## Testing

Use Python unit tests for pure helper behavior:

- Discover paired ego/exo videos.
- Parse and validate time ranges.
- Build safe output filenames.
- Refuse to overwrite existing trimmed files.

Use a syntax check for the script and a lightweight server startup smoke check.
