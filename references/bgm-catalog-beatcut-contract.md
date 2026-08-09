# BGM Catalog Beat-Cut Contract

Use this contract when the user supplies a large music guide in DOCX, CSV, or
JSON, or when a long-form travel edit needs more than a small repeated pool.
It complements `bgm-musicality-contract.md`: musicality proves that a file is
real music; this contract proves that the right versions were turned into a
varied, scene-matched, beat-cut timeline without damaging the approved edit.

## Required Workflow

1. Parse the complete user catalog before selecting tracks. Preserve the source
   row, requested title/version, artist when present, scene category, and notes.
2. Resolve candidates through a lawful or user-authorized online provider. Do
   not scrape protected audio, bypass DRM, or treat an encrypted cache fragment
   as a portable music asset.
3. Reject wrong remixes, DJ edits, instrumental/vocal variants, fragments, and
   similarly named songs unless the user explicitly accepts that substitution.
   Keep rejection reasons in the report.
4. Materialize every approved candidate into a stable project-local asset
   directory and probe each audio file with `ffprobe`. Every track actually
   placed on the timeline must also have provider or locally derived beat-analysis
   evidence; an approved candidate without beat evidence may remain unused.
5. Map music only to approved scenic windows. Preserve authentic speech and
   lived-in sound by default. Drone, pure-scenic Action-camera, and proved
   in-car outward-view windows require near-complete music coverage unless the
   user marks one dry.
6. Cut by musical phrase, not by arbitrary fixed chunks. Start each cue on a
   strong beat/downbeat, put cue boundaries on real picture cuts where possible,
   validate the source range against file duration, and let scenic phrases
   breathe. A short opening hook may be under 20 seconds; body phrases should
   normally run 20-66 seconds.
7. Build an arc inside long hero passages. Forest, canyon, lake, road, and
   mountain sequences should be allowed to move from calm to lift to climax
   instead of looping one excerpt at a flat intensity.
8. Keep variety measurable. For timelines with at least 20 cues, require at
   least `max(12, ceil(cue_count * 0.35))` unique songs, and do not repeat the
   same song within the prior six cues unless the approved pool is exhausted
   and the report records the exception.
9. Duck music under approved viewer narration rather than muting the narration.
   Never place new music over protected authentic source speech.
10. Change only the dedicated BGM track and its private materials. Video, text,
    authentic source audio, user-authored captions, duration, and exact requested
    song overrides must remain structurally equal.

## Audit

```bash
python3 <skill-dir>/scripts/audit_bgm_catalog_beatcut_contract.py \
  --report <bgm-catalog-beatcut-report.json> \
  --json
```

The report should include catalog/resolution/approval counts, a stable library,
cue rows, placement rows, scenic coverage, authentic-audio overlap count,
protected-track invariants, and any deliberate multi-stage hero lift. The audit
probes local files, checks source ranges, derives picture-cut boundaries from the
reported timeline when available, measures song variety and repeat spacing, and
writes JSON plus Markdown evidence next to the input report.

After changing this contract or its audit, run:

```bash
python3 <skill-dir>/scripts/audit_bgm_catalog_beatcut_contract.py --self-test --json
```

The self-test must accept a varied, beat-aligned fixture and block a repeated,
off-beat fixture. Passing either the real audit or self-test does not prove final
music taste. Complete a human listen pass in the target editor at the opening, every major scenic lift,
several narration ducks, and the ending before claiming reference-quality BGM.

## Safety

The audit is read-only. It must not download audio, modify the editor project,
export a film, or write to source-footage volumes.
