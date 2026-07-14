# Multicamera Road-Trip Story Engine

Use this reference when a trip mixes DJI Mini-series drone footage, DJI Action footage, phone footage, synchronized dual capture, in-camera speech, dash-mounted driving shots, and user-supplied music.

## Learned Story Principle

The useful lesson from the fully reviewed return-journey reference is spatial and action continuity, not a template effect pack. A watchable travel sequence preserves the viewer's progress through connected actions:

1. leave the room or current place
2. collect luggage or prepare to move
3. enter the vehicle
4. travel through streets or roads
5. arrive and park
6. enter the station, airport, hotel, or destination
7. pass the next real threshold
8. end on departure, arrival, or a quiet aftertaste

Keep doors, hands, luggage, road signs, parking, walking, waiting, tickets, food, weather, and reactions when they explain how one place becomes the next. Do not reduce the film to unrelated landmarks.

## Camera Roles

- Drone: opening scale, destination reveal, chapter establishment, route bridge, geographic reset, and ending aftertaste. Do not use every aerial; prefer shots with a readable reveal, direction, or landing image.
- Action camera: embodied movement, walking, driving, threshold actions, and authentic on-camera speech. Dashcam noise is not dialogue.
- Phone: human reaction, detail, food, quick context, intentional portrait/PiP inserts, and synchronized alternate angles.
- Synchronized dual capture: align first, then choose one primary angle for story clarity. Use the alternate only for reaction, continuity repair, or a deliberately designed dual-view moment.

Embedded camera model metadata beats filenames. A `DJI_*.MP4` filename never proves that the clip is a drone shot.

## Authentic Speech

- Keep approved on-camera speech on A1.
- Keep A2 generated voiceover disabled unless the user explicitly changes the brief.
- Put real music on A3 and duck it about 8 dB around retained speech, with short attack and release ramps.
- Speech timing and caption text are separate decisions. A low-quality Whisper result may identify where speech exists while all recognized words remain blocked from audience captions.
- Only an approved SRT or a transcript file that passes both segment-level and whole-file confidence gates may create subtitle text.
- Opening, title, drone, bridge, and ending clips remain free of accidental camera speech.

## Dashboard Obstruction Repair

For a persistent black or dark lower 15-35 percent:

1. sample the clip across its duration
2. prove the lower obstruction is persistent rather than a naturally dark scene
3. estimate the largest near-peak black band before scenery contaminates the band
4. preserve 16:9 and use equal Resolve Zoom X/Y
5. calculate Tilt against the target timeline height, not the proxy/source height
6. use negative Resolve Tilt to move the enlarged image down and crop the obstructed source region out of frame
7. read every property back from the Resolve timeline
8. audit pixels from the rendered output; API readback alone is insufficient

For a 25 percent obstruction on a 2160-high timeline, the expected starting transform is approximately `ZoomX=ZoomY=1.33333` and `Tilt=-360`. Subject and horizon protection still require final-render inspection.

## Music Placement

Analyze only real local music supplied or approved by the user. Never substitute a sine pad, hum, buzz, diagnostic tone, or beep.

- Opening hook: immediate identity or controlled hard-track energy.
- Drone/scenic reveal: melodic lift, scale, and enough duration to breathe.
- Driving momentum: stronger pulse and clearer beat grid.
- Transition bridge: phrase change, impact, riser, or short rhythmic handoff motivated by the footage.
- Lived-in texture: lower-density music that leaves room for real details.
- Authentic speech: normalized music with one consistent 8 dB duck, not an arbitrary near-mute.
- Ending: calmer or more melodic aftertaste; do not end on the hardest section merely because it scored well elsewhere.

Normalize each selected music segment before role gain and final-bed normalization so quiet masters and loud masters do not create accidental level jumps.

## Transition Grammar

Continuity comes before effects. Prefer action match, direction match, foreground wipe, sound bridge, route bridge, detail insert, clean cut on motion, or a short dissolve. A whip, rotation, or speed ramp is allowed only when real camera movement and the music phrase support it. Never stack flashy transitions to hide missing travel logic.

## Required Commands

```bash
python3 <skill-dir>/scripts/prepare_multicamera_intake_plan.py --project-dir <project> --json
python3 <skill-dir>/scripts/prepare_dashboard_reframe_plan.py --project-dir <project> --json
python3 <skill-dir>/scripts/prepare_sync_sound_plan.py --project-dir <project> --transcript-dir <local-transcripts> --json
python3 <skill-dir>/scripts/run_delivery_workflow.py --project-dir <project> --music-dir <local-music> --music-recursive --transcript-dir <local-transcripts> --json
```

After Resolve apply and final render:

```bash
python3 <skill-dir>/scripts/audit_dashboard_reframe_render.py --blueprint <package>/resolve_timeline_blueprint.json --render <final.mp4> --json
```

Do not claim completion until the source obstruction is proved, Resolve transform write/readback passes, the rendered lower edge is no longer solid black, authentic speech exists only in intended story clips, A3 covers the intended timeline, and the final music has passed both automated musicality checks and an actual listen.
