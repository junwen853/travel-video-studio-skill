# Reference Batch Profile Engine

Use this reference when the user supplies multiple creator/reference videos, especially the four `叽叽歪歪的平行世界` videos plus a Malta final. The goal is to learn reusable rhythm, opening, transition, audio, caption, and ending patterns without copying assets.

## Run

Analyze a reference folder:

```bash
python3 <skill-dir>/scripts/prepare_reference_batch_profile.py \
  --reference-dir <folder-with-reference-videos> \
  --package-dir <package> \
  --timeline-strip-seconds 2
```

Analyze explicit files:

```bash
python3 <skill-dir>/scripts/prepare_reference_batch_profile.py \
  --reference /path/to/reference-1.mp4 \
  --reference /path/to/reference-2.mp4 \
  --package-dir <package>
```

Outputs under `<package>/reference/`:

- `reference_batch_profile.json`
- `reference_batch_profile.md`
- compatibility copy: `reference_analysis.json`
- per-video analyses under `reference_items/`

Then run the full-review closure gate:

```bash
python3 <skill-dir>/scripts/prepare_reference_review_repair_plan.py --package-dir <package> --json
```

Read `references/reference-review-completeness-contract.md` before closing rows. Every per-video analysis must have >=95% full-decode/timeline coverage, ordered timeline sheets, complete boundary-candidate sheets, and whole-film audio evidence before the human decision can close. The gate must return `ready_no_reference_review_repairs_needed` before reference-profile application, reference-transition-profile, final QA, V14 baseline, or Skill maturity can be treated as handoff-ready.

## What It Measures

The batch profile aggregates:

- total and average reference duration
- frame rate set
- scene-cut shot count
- average, median, p10, and p90 shot lengths
- short-shot and long-breathing-shot counts
- audio loudness and silence evidence
- sampled frame worksheet rows
- full-decode scene-score coverage, ordered timeline sheets, boundary-candidate sheets, and whole-film waveform/spectrogram evidence
- non-copying usage contract
- downstream style targets for rhythm, transition, transition family balance, opening, and ending

## Acceptance Bar

Pass only when:

- at least two reference videos are analyzed for a true batch profile
- per-video analysis JSON exists or is freshly generated
- aggregate `pacingProfile.status` and `audioProfile.status` are `analyzed`
- `sampleFrames` carries enough worksheet rows for visual review
- every per-video `fullTimelineReview` evidence pack is ready for mandatory human beginning-to-end review
- the profile is explicitly non-copying
- `reference_review_repair_plan/reference_review_repair_plan.json` returns `ready_no_reference_review_repairs_needed`

Reject:

- using only a few random screenshots as "learning"
- leaving full-film reference review rows open
- copying reference titles, subtitles, branding, music, or footage
- running reference-style audits without a local reference profile when the user supplied references

## Workflow Position

Run this before `prepare_chapter_arc_plan.py`, `prepare_edit_rhythm_plan.py`, `audit_reference_style_alignment.py`, and `prepare_reference_style_repair_plan.py`. Immediately after this profile, run `prepare_reference_review_repair_plan.py` and close all full-film review rows. After the downstream story/rhythm/creator/transition/caption/audio/style artifacts exist, run `audit_reference_profile_application_contract.py`, `audit_reference_transition_profile_contract.py`, and `audit_chapter_story_spine_contract.py`, and read `references/reference-review-completeness-contract.md`, `references/reference-profile-application-contract.md`, `references/reference-transition-profile-contract.md`, and `references/chapter-story-spine-contract.md` so the profile is proven fully reviewed and applied rather than left as unused analysis. The generated `reference_analysis.json` compatibility file lets existing rhythm/style scripts use the batch targets without special handling.
