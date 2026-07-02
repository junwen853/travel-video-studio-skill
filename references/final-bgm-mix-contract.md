# Final BGM Mix Contract

Use this after `verify_render_delivery.py`, `audit_bgm_audio_contract.py`, and `audit_bgm_musicality_contract.py` when the exported MP4 must prove that BGM survived the final render.

## Command

```bash
python3 <skill-dir>/scripts/audit_final_bgm_mix_contract.py --package-dir <package>
```

The audit writes:

- `final_bgm_mix_contract_audit.json`
- `final_bgm_mix_contract_audit.md`

## What It Blocks

- final MP4 files with no audio stream or missing inferred render
- final renders where BGM is only present in manifests, Resolve rows, or source beds but is quiet/missing in the MP4
- opening, title, scenic bridge, transition, or ending windows with inaudible BGM
- final mixes that collapse into hum, sine-like tone, one-band audio, or mostly silent beds
- packages that skipped the upstream BGM/audio or BGM musicality contracts

## Repair Order

1. Re-run `audit_bgm_audio_contract.py` and `audit_bgm_musicality_contract.py`; fix upstream BGM manifest, A3 cue, asset ledger, or source-bed musicality blockers first.
2. Inspect the `sampleWindows` and `summary.nonAudibleFocusWindows` rows to find the quiet title/bridge/scenic sections.
3. Repair Resolve audio routing or BGM bed duration so the A3 music bed covers the full render and focus windows.
4. If `summary.humRiskWindowRatio` is above the accepted threshold, replace the bed with real named music or rebuild the bed from approved local music tracks.
5. Re-render the MP4, then rerun this audit before final QA, V14 baseline, Skill maturity, or external handoff.

## Safety

This audit only reads the final MP4, package JSON, and Resolve blueprint. It decodes short audio windows with ffmpeg and does not write Resolve, queue renders, download assets, or modify source footage.
