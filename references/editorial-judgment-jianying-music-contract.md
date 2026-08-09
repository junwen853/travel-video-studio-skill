# Editorial Judgment and Jianying Music Contract

Use this contract when an automatic first draft risks losing the best moments,
or when the user wants music selected inside Jianying/CapCut instead of an
external placeholder bed. It turns two subjective failures into reviewable
evidence: missed highlights and lazy music reuse.

## Full-Duration Selects Pass

Metadata scores, filenames, sparse sampled frames, and technical quality are
only discovery hints. They must never be the final reason to discard a source
clip. Before first assembly:

1. Run a full-duration temporal scan of every active source video. Record
   temporal coverage, shot boundaries, speech/audio activity, camera motion,
   faces, and scene changes.
2. Create time-ranged candidate windows. Review every candidate in motion with
   sound where applicable. A good moment inside a long, shaky, obstructed, or
   poorly named file can still be the best part of the trip.
3. Score windows on separate axes: visual impact, story value, emotional or
   humorous value, uniqueness, route clarity, human authenticity, and bridge
   usefulness. Do not let resolution or stabilization erase story value.
4. Assign `keep`, `reserve`, or `reject`. A high-value window may be rejected
   only after a second pass, with a concrete reason and a named stronger
   alternate. Never delete the source file.
5. Run an omission challenge after the rough cut. Reopen the strongest unused
   windows, compare them against the timeline, and repair the cut when an unused
   moment is better than the chosen one.
6. Preserve a reversible ledger from source range to final timeline usage. No
   `keep` window may disappear without an explicit editorial exception.

Automatic selection must be conservative. `reject_or_review` means held for
full-duration review, not silently dropped from the candidate pool.

## Jianying Native Music Pass

When the user asks for Jianying music, set the provider to
`jianying_native_catalog`. Search and audition inside the installed editor with
the current signed-in entitlement. If no reliable catalog API or local metadata
path exists, use Computer Use only for search, audition, insertion, trim, and
playback verification; keep media analysis, cue planning, and audits scripted.

For every cue, record:

- exact title, artist when shown, Jianying asset ID, entitlement, and search term
- target scene and timeline range
- why the track fits the place, motion, weather, energy, and chapter arc
- the selected phrase, strong beat or phrase anchor, and picture-cut alignment
- in-app audition approval and timeline playback proof

Use music only in approved scenic windows unless the user explicitly requests a
low bed elsewhere. Drone scenery, pure-scenic Action-camera shots, and proved
in-car outward-view footage normally need music. Face-to-camera speech, meals,
reactions, walking conversation, conflict, frustration, and other authentic
human sound keep original audio and must not be covered by loud BGM.

Do not solve a long film with two or three repeated tracks. For at least 20
cues, use at least `max(12, ceil(cue_count * 0.35))` unique songs. For shorter
cue lists, target at least half as many unique songs as cues. Avoid repeating a
song within the prior six cues unless the approved catalog pool is exhausted
and the exception is written down. Reprises should be story motifs, not filler.

## Required Audit

Write an application report with `sourceRows`, `highlightWindows`,
`timelineUsages`, `omissionChallenge`, `musicCues`, `invariants`, and
`humanListen`, then run:

```bash
python3 <skill-dir>/scripts/audit_editorial_judgment_contract.py \
  --report <editorial-judgment-application.json> \
  --json
```

The audit blocks incomplete source review, unsupported highlight rejection,
missing keep-window usage, deleted source files, non-native music masquerading
as Jianying catalog music, repeated-song laziness, off-phrase cuts, music over
authentic speech, or changes outside the dedicated BGM graph.

After changing this contract or its audit, run:

```bash
python3 <skill-dir>/scripts/audit_editorial_judgment_contract.py --self-test --json
```

The self-test is synthetic. A real delivery still requires full-film playback,
an omission challenge, and a human listen pass in Jianying.

## Safety

- Source footage is read-only. Never delete source files as part of selection.
- Do not modify video, subtitle, narration, transition, color, or authentic
  source-audio tracks while performing a BGM-only correction.
- Do not claim Jianying catalog use from a search plan or local cache alone;
  require exact in-app asset identity plus playback evidence.
