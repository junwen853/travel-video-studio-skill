# Transition Audition Quality Contract

Use this contract immediately after `prepare_transition_audition_packet.py --build-clips` and before `audit_transition_audition_visual_proof_contract.py`, storyboard approval, Resolve apply, final QA, maturity, or V14 baseline claims.

## Command

```bash
python3 <skill-dir>/scripts/audit_transition_audition_quality_contract.py \
  --package-dir <package>
```

The audit reads `transition_audition_packet/transition_audition_packet.json` and writes:

- `transition_audition_quality_contract_audit.json`
- `transition_audition_quality_contract_audit.md`

## Pass Standard

- The audition packet status is `ready_with_transition_audition_packet` or `ready_no_important_transitions`.
- The audition packet report explicitly proves muted generation: `summary.auditionsAreMuted`, `summary.sourceAudioStripped`, `inputs.auditionsAreMuted`, `policy.auditionsAreMuted`, and `policy.sourceAudioStrippedWithFfmpegAn` are all `true`.
- Every important audition row has a package-local MP4 file.
- Every important audition row carries ready `motionExecution` from the transition execution blueprint.
- Every important audition row carries ready `actionAnchor` from the transition execution blueprint.
- Every important audition row carries ready `sensoryContinuity` from the transition execution blueprint.
- The motion execution row has outgoing/bridge-or-motion/landing three-beat choreography, BGM-hit policy, caption/title quiet-zone policy, motion-direction evidence for visible motion effects, cutpoint leave/hit/landing timing, outgoing action, bridge-or-match connector, visual/audio/caption/route-or-mood/landing sensory continuity, stable landing shot, and a Resolve keyframe effect.
- The cutpoint evidence includes concrete BGM cue or phrase proof plus numeric `bgmHitFrameOffset` and `bgmHitToleranceFrames`; `bgmHitAligned=true` alone is not enough.
- `ffprobe` can read each MP4 and find a video stream.
- Each clip meets the minimum duration and resolution.
- Audio streams are blocked by default; auditions are visual transition proof, not BGM or source-audio approval.
- Passing this contract only proves the MP4 is playable; the visual-proof contract must still extract frames and prove endpoint/middle-motion change.

## Repair

If a packet lacks muted-generation policy fields, or if a clip is missing, too short, unreadable, outside the package, contains audio, lacks ready motion execution, lacks motion-direction proof, lacks concrete BGM cue/offset/tolerance proof, lacks cutpoint timing proof, lacks action-anchor proof, lacks sensory-continuity proof, or fails frame-delta proof in the visual contract, rebuild the audition packet after repairing the BGM phrase blueprint, transition execution blueprint, transition cutpoint contract, transition action-anchor contract, transition sensory-continuity contract, transition preview packet, and bridge visual evidence.
