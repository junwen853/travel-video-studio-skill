# Homeward Flight POV Style

Use this profile when a trip chapter follows a practical departure chain such as hotel to car to airport to gate to aircraft. It was distilled from a complete review of a user-provided 6:13 Urumqi-to-Hongqiao homeward film. It is a non-copying story and transition profile, not a template to reproduce shot for shot.

## Review Evidence

- The source was reviewed from opening through ending, including one-second timeline strips, continuous playback, full audio evidence, and before/after frames around every broad boundary candidate.
- Full-decode evidence covered 11,207 of 11,207 proxy frames.
- Human review confirmed about 35 editorial boundaries and 36 shots: average 10.38 seconds, median 10.05 seconds, p10 3.07 seconds, and p90 17.87 seconds.
- About 27 of 35 boundaries used the repeated Jianying `向上` transition, as confirmed by the user who made the edit. That repetition is an observed weakness, not a target.
- The reference relied on source speech/ambience and had no convincing authored BGM bed, viewer-caption system, or clean destination title. Those omissions must not override this Skill's BGM-only, viewer-caption, and clean-title requirements.

## Story Grammar

Build the chapter as an understandable task chain. The viewer should always know the current place, current practical action, and next destination.

| Phase | Useful visual anchor | Viewer purpose |
| --- | --- | --- |
| Leave | room door, suitcase, elevator button | prove departure has begun |
| Handoff | lobby, loading luggage, vehicle door | move from private space to transport |
| Travel | road direction, window motion, vehicle display | compress distance without losing orientation |
| Arrive | airport exterior, parking, trolley | make the location change legible |
| Process | check-in, luggage, security, escalator | turn ordinary logistics into forward progress |
| Threshold | gate sign, boarding pass, jet bridge | show that the route is nearly complete |
| New state | aircraft seat, window, settled luggage | close on a changed state, not an arbitrary last clip |

Prefer action continuity over effect continuity. Hands, luggage, doors, screens, signs, escalators, walking direction, and thresholds are stronger joins than decorative transitions.

## Opening And Ending

- An action-first cold open is allowed: begin on leaving, packing, or a door opening rather than a generic montage.
- Preserve the existing clean-title contract. Place one destination/route title over a high-recognition establishing image within the first 6-12 seconds; never stack a second title, date, route debug text, or ghosted duplicate.
- Keep subtitles out of the title zone and give the title at least 1.2 seconds without competing viewer text.
- End after the traveler reaches a new state, then hold 3-6 seconds of stable visual aftertaste when suitable footage exists. A seat/window/arrival image is stronger than an abrupt cut during movement.

## Transition Policy

The reference's slice effect explains why a phase jump can feel energetic, but its 77 percent repetition is too template-like. Apply this restrained mix instead:

- Clean cut, action match, direction match, or hidden cut: 55-70 percent.
- Physical bridge or short dissolve: 15-30 percent, especially for emotional or location changes.
- Motion accent: no more than 18 percent of visual boundaries, never adjacent, and leave at least five stable boundaries before repeating the family.
- For Jianying, use the user-confirmed free native `向上` transition for about 0.34-0.42 seconds only when the outgoing and landing shots support upward travel or when a major route phase changes on a BGM hit.
- `向下`, `向左`, `向右`, spin, zoom, and split effects are not a palette to cycle through. Direction must follow the two shots.
- Run the native entitlement audit on the current machine even when an asset was free in the verified `pyJianYingDraft==0.3.0` catalog.
- If motion evidence, BGM-hit alignment, title safety, or a stable landing is weak, downgrade to a clean match cut or `叠化`.

Never use a spin, zoom, flash, or slice effect to hide two unrelated weak shots. Never place a motion accent across a clean hero title, subtitle collision, or source-voice leak.

## Audio And Captions

- For a BGM-only brief, mute every camera clip, keep Jianying TTS disabled, and deliver viewer-facing TXT/SRT text only.
- Choose real musical BGM with a clear phrase grid. Use a firmer opening cue for departure, a quieter travel/process middle, and a soft arrival/aftertaste phrase when the music supports it.
- Cut important route-phase changes on a phrase boundary or clear BGM hit. Do not cut every beat.
- Captions describe the travel experience for the audience. They must never report what the editor changed, removed, checked, or delivered.
- Use captions to clarify only the route turns that are not already obvious from signs and action. Keep scenic and title shots visually quiet.

## Jianying Application

Start from `examples/jianying-homeward-pov-edit-spec.example.json` after replacing every placeholder path with selected media, generated clean-title media, real BGM, and viewer SRT. The example intentionally uses one `向上` accent across seven boundaries, two soft dissolves, muted source clips, a full BGM bed, and TTS disabled.

Before final export, require:

1. Native free-asset entitlement audit passes.
2. Motion accents remain at or below 18 percent and are not adjacent.
3. Every motion accent has two-sided movement, a route-phase reason, a BGM hit, and at least 0.8 seconds of stable landing footage.
4. The full title is clean at rendered pixels and viewer subtitles do not overlap it.
5. Source voice is absent for BGM-only delivery, BGM is musical rather than a hum/tone, and a human listen passes.
6. The final exported film is watched from beginning to end; synthetic or draft evidence cannot claim final taste.

## Non-Copying Contract

Learn the task-chain clarity, action anchors, transport compression, threshold shots, and state-change ending. Do not copy the original footage, exact boundary order, repeated slice pattern, speech, branding, or any creator-specific title/music. Preserve stronger existing Skill rules when the reference omits BGM, titles, captions, scenic bridges, or audience polish.
