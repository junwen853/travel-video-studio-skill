# Reference Review Completeness Contract

Use this contract when the user supplies local creator/reference videos and expects the Skill to learn from them. The goal is to force full-film review before the Skill converts reference lessons into rhythm, title, transition, BGM, caption, or ending rules.

## Required Gate

Analyze each reference with full-timeline evidence, then run the repair gate after `prepare_reference_batch_profile.py`:

```bash
python3 <skill-dir>/scripts/analyze_reference_video.py --reference <reference-video> --output-dir <package>/reference/reference_items/<id> --frames 48 --timeline-strip-seconds 2 --json
python3 <skill-dir>/scripts/prepare_reference_review_repair_plan.py --package-dir <package> --json
```

The only delivery-ready status is:

```text
ready_no_reference_review_repairs_needed
```

`ready_with_reference_review_repair_plan` is a repair state. Do not run final QA, V14, Skill maturity, or Resolve handoff as complete while repair rows remain.

## What Counts as Full Review

Before observations can be accepted, every supplied reference analysis must contain:

- at least 95 percent full-decode frame and time coverage
- ordered timeline sheets from opening through ending
- four-frame before/after evidence for every adaptive boundary candidate
- full-film waveform and spectrogram evidence when audio is present
- explicit flags that human review remains required and automated evidence cannot approve learning

Then record concrete observations for:

- full-film timeline strip evidence, not only a few sampled frames
- opening/title construction and first-three-minute promise
- chapter rhythm and shot-function alternation
- transition language, bridge/breath/match balance, and motion restraint
- ending aftertaste
- BGM/audio/caption behavior
- non-copying reusable Skill takeaways

Timeline sheets, boundary sheets, contact sheets, and frame samples are navigation aids. Review every sheet in order, classify every boundary candidate, and play the opening, phase changes, transition/audio decisions, and ending continuously. These artifacts do not prove learning unless the repair row decision fields are completed with specific observations.

## Forbidden Shortcuts

Reject:

- learning from random screenshots or thumbnails only
- treating a frame-by-frame scene-score spike as a separate cut without local-peak grouping and human boundary confirmation
- claiming full review from automated sheets without continuous playback around opening, phase changes, transitions, audio decisions, and ending
- copying reference footage, title wording, subtitles, music, narration, creator branding, or unique story beats
- vague notes such as "more cinematic" or "closer to Bilibili" without evidence fields
- applying reference-style audits when full-film reference review rows are still open

## Workflow Position

The order is:

1. `analyze_reference_video.py` for every reference with full-timeline evidence enabled
2. `prepare_reference_batch_profile.py`
3. `prepare_reference_review_repair_plan.py`
4. review every timeline/boundary sheet and continuous-playback checkpoint
5. close every repair row decision field
6. rerun `prepare_reference_review_repair_plan.py`
7. run `audit_reference_profile_application_contract.py`
8. run `audit_reference_transition_profile_contract.py`
9. run final QA, V14 baseline, and Skill maturity

This makes reference learning reusable: another AI can inspect the repair rows and know exactly which reference-film observations must exist before claiming Parallel World/Malta-level style learning.
