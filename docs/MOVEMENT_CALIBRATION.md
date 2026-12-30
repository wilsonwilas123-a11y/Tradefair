# Movement scoring calibration record

**Status: NOT CALIBRATED.** The movement scorer runs in log-only mode
(`MOVEMENT_SCORING_CALIBRATED=False`). Nothing in this file has been completed for a real
calibration pass yet. The startup check (`movement_calibration_problem` in
`backend/app/core/config.py`) reads the block below and refuses to enforce unless every
field is filled in honestly.

## Why enforcement waits for this

The scorer's thresholds were set against synthetic pointer traces (a human-like and a
scripted set produced by our own harness). Synthetic data cannot show how real people
drag, so a threshold chosen from it can reject real users. Enforcement is allowed only
after a documented pass on real sessions.

## Trigger: when enforcement may be switched on

All of these must hold. The startup check verifies the ones marked (checked).

1. A dataset of at least `MOVEMENT_CALIBRATION_MIN_SESSIONS` (default **300**) real human
   sessions, from real devices, collected through the production challenge page.
   (checked: the count below)
2. The dataset is recorded with a reference name that matches `MOVEMENT_CALIBRATION_DATASET`.
   (checked)
3. The score distributions for human and non-human sessions were reviewed by a named
   person, and the thresholds were set from that review. (checked: attestations below)
4. The calibration date matches `MOVEMENT_CALIBRATION_DATE` in config.
   (checked)
5. Real-device WebView testing is done for the app clients, which is a tracked TODO and
   is not verified by this check. Do not enable enforcement in the app until it is.

If the real-session count drops below the minimum, or a new dataset replaces this one,
the record must be updated and the date changed. Enforcement stays off until then.

## Procedure (for the calibration pass)

1. Export pointer telemetry for completed challenges from the `tradefair.movement` log
   (fields `calibrated=`, `human=`, `score=`, `samples=`, `reasons=`) for real sessions.
   Record how many sessions were real people, not scripts.
2. Review the score distribution for real humans and for the scripted set separately.
   Note the overlap. A threshold is acceptable only if real humans clear it at the rate
   agreed with the owner, and the scripted set does not.
3. Set `HUMAN_THRESHOLD` (and any shape check) in `backend/app/core/movement.py` from
   that data. Do not edit thresholds in the same change that flips the flag.
4. Fill in the block below. Commit the record in a change of its own.
5. Set `MOVEMENT_SCORING_CALIBRATED=true`, `MOVEMENT_CALIBRATION_DATASET` and
   `MOVEMENT_CALIBRATION_DATE` (the same values as this record), then restart. Production
   refuses to start if any check fails.

**Deployment note.** The backend image is built from `backend/` only (see
`backend/Dockerfile`), so this file is not in the image by default. Either copy the
completed record into the backend tree and set `MOVEMENT_CALIBRATION_DOC` to its path
inside the image, or set `MOVEMENT_CALIBRATION_DOC` to an absolute path that exists on the
host. Confirm this before flipping the flag in production, or the app will refuse to start.

## Record

<!-- calibration-record:start -->
- Dataset reference:
- Calibration date (ISO):
- Real human sessions in dataset:
- Other sessions in dataset (scripted, bot, synthetic):
- Score distributions reviewed (yes/no): no
- Thresholds set from this dataset (yes/no): no
- Reviewer:
- Notes:
<!-- calibration-record:end -->
