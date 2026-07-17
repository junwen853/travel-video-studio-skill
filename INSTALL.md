# Install Travel Video Studio Skill

This is a portable Agent Skill. Install it into Codex, Claude Code, Hermes, OpenClaw, or another local agent's skill directory, then start a new thread/session if the skill list does not refresh.

## Install With The Cross-Agent Installer

From this repository:

```bash
python3 scripts/install_for_agent.py --agent codex
python3 scripts/install_for_agent.py --agent claude-code
python3 scripts/install_for_agent.py --agent hermes
python3 scripts/install_for_agent.py --agent openclaw
python3 scripts/install_for_agent.py --agent lobster
```

Install into every known user-level target:

```bash
python3 scripts/install_for_agent.py --agent all
```

Install into a project-local Claude Code target:

```bash
python3 scripts/install_for_agent.py \
  --agent claude-code \
  --scope project \
  --project-dir /path/to/project
```

Use a custom target if your runtime stores skills somewhere else:

```bash
python3 scripts/install_for_agent.py \
  --agent claude-code \
  --target /custom/skills/travel-video-studio
```

## Install From Release

```bash
mkdir -p ~/.codex/skills/travel-video-studio
curl -L -o /tmp/travel-video-studio-skill-v0.1.201.zip \
  https://github.com/junwen853/travel-video-studio-skill/releases/download/v0.1.201/travel-video-studio-skill-v0.1.201.zip
unzip -oq /tmp/travel-video-studio-skill-v0.1.201.zip -d ~/.codex/skills/travel-video-studio
```

## Install From Source

```bash
git clone https://github.com/junwen853/travel-video-studio-skill.git ~/.codex/skills/travel-video-studio
```

Update later with:

```bash
cd ~/.codex/skills/travel-video-studio
git pull
```

## Install From A Local Checkout

From this repository:

```bash
python3 scripts/install_into_plugin.py
```

The default target is:

```text
~/.codex/skills/travel-video-studio
```

Use a custom target if needed:

```bash
python3 scripts/install_into_plugin.py \
  --target "$CODEX_HOME/skills/travel-video-studio"
```

## Configure Project Defaults

Optional but useful:

```bash
export VIDEO_CLAW_STUDIO_DIR="$HOME/Pictures/Video-make/video-claw-studio"
export TRAVEL_VIDEO_REFERENCE="/path/to/reference-travel-film.mp4"
```

`VIDEO_CLAW_STUDIO_DIR` lets helper scripts find your default VideoClaw Studio app or project root. `TRAVEL_VIDEO_REFERENCE` is only used when you explicitly run reference analysis.

## Optional Jianying Native Runtime

The core Skill installs without third-party Python packages. When a task explicitly needs Jianying-native transitions, effects, filters, or Jianying TTS/export, prepare the pinned runtime in an isolated directory:

```bash
python3 ~/.codex/skills/travel-video-studio/scripts/prepare_capcut_jianying_tooling_bootstrap.py \
  --output-dir /tmp/travel-video-studio-jianying-tooling \
  --overwrite \
  --json
python3 -m venv /tmp/travel-video-studio-jianying-tooling/sandbox/python_venv
/tmp/travel-video-studio-jianying-tooling/sandbox/python_venv/bin/python -m pip install \
  pyCapCut==0.0.3 pyJianYingDraft==0.3.0 websockets==15.0.1 truststore==0.10.4
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_jianying_native_roundtrip_smoke.py \
  --output-dir /tmp/travel-video-studio-jianying-native-roundtrip \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_jianying_homeward_story_smoke.py \
  --output-dir /tmp/travel-video-studio-jianying-homeward-story \
  --overwrite \
  --json
```

The native builder is portable, but app paths, draft roots, local SAMI device identifiers, cached voices, and paid entitlements are machine-specific. Each machine must rerun `audit_jianying_capcut_state.py` and `audit_jianying_resource_entitlements.py`; never copy a prior machine's TTS/export proof. When exact Jianying narration is requested, `generate_jianying_sami_tts.py` can prepare a no-fallback audio manifest from viewer-facing SRT, but the draft must still be opened, played, and heard in Jianying. If the local SAMI path is unavailable, use in-app TTS through the smallest GUI boundary and remain blocked until the same playback proof exists. Subtitle files remain viewer-facing and do not enable narration unless the edit specification explicitly sets `tts.enabled=true`.

The native roundtrip is deliberately split into three auditable steps: build with `build_jianying_native_draft.py`, inspect with `audit_jianying_native_draft.py`, and record real open/save/playback evidence with `record_jianying_gui_proof.py`. Run the no-material editor smoke after installation and require `audienceCaptionTechnicalMetaTrapBlocked=true`; captions that describe muting, music placement, transitions, exports, or editing work are internal notes and must never become viewer subtitles or TTS.

## Verify

```bash
python3 ~/.codex/skills/travel-video-studio/scripts/run_skill_release_audit.py \
  --skill-dir ~/.codex/skills/travel-video-studio \
  --expected-version v0.1.201 \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_full_editor_drill.py \
  --skill-dir ~/.codex/skills/travel-video-studio \
  --output-dir /tmp/travel-video-studio-full-editor-drill \
  --expected-version v0.1.201 \
  --overwrite \
  --apply-resolve-all \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_full_editor_drill.py \
  --skill-dir ~/.codex/skills/travel-video-studio \
  --output-dir /tmp/travel-video-studio-full-editor-drill-jianying-required \
  --expected-version v0.1.201 \
  --overwrite \
  --apply-resolve-all \
  --require-jianying-installed \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_editor_delivery_matrix.py \
  --output-dir /tmp/travel-video-studio-editor-matrix \
  --overwrite \
  --apply-resolve-all \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_editor_smoke.py \
  --output-dir /tmp/travel-video-studio-editor-smoke \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_multicamera_drone_smoke.py \
  --output-dir /tmp/travel-video-studio-multicamera-drone \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_xinjiang_edit_smoke.py \
  --output-dir /tmp/travel-video-studio-xinjiang-edit \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_final_render_quality_bundle_smoke.py \
  --output-dir /tmp/travel-video-studio-final-render-bundle \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/audit_final_render_quality_bundle.py \
  --package-dir /path/to/delivery-package \
  --output /path/to/final.mp4 \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_whole_film_satisfaction_smoke.py \
  --output-dir /tmp/travel-video-studio-whole-film-satisfaction \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_one_shot_autonomy_smoke.py \
  --output-dir /tmp/travel-video-studio-one-shot-autonomy \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_forward_test_smoke.py \
  --skill-dir ~/.codex/skills/travel-video-studio \
  --output-dir /tmp/travel-video-studio-forward-test-smoke \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_transition_smoothness_smoke.py \
  --output-dir /tmp/travel-video-studio-transition-smoothness \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_reference_full_timeline_smoke.py \
  --output-dir /tmp/travel-video-studio-reference-full-timeline \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_jianying_homeward_story_smoke.py \
  --output-dir /tmp/travel-video-studio-jianying-homeward-story \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_music_pacing_smoke.py \
  --output-dir /tmp/travel-video-studio-music-pacing \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_bgm_musicality_smoke.py \
  --output-dir /tmp/travel-video-studio-bgm-musicality \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_cover_title_composition_smoke.py \
  --output-dir /tmp/travel-video-studio-cover-title \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_viewer_friction_smoke.py \
  --output-dir /tmp/travel-video-studio-viewer-friction \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_rendered_watchdown_smoke.py \
  --output-dir /tmp/travel-video-studio-rendered-watchdown \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_capcut_draft_automation_smoke.py \
  --output-dir /tmp/travel-video-studio-capcut-draft-smoke \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/prepare_capcut_jianying_tooling_bootstrap.py \
  --output-dir /tmp/travel-video-studio-capcut-tooling \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_capcut_tooling_bootstrap_smoke.py \
  --output-dir /tmp/travel-video-studio-capcut-tooling-smoke \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_no_material_jianying_native_roundtrip_smoke.py \
  --output-dir /tmp/travel-video-studio-jianying-native-roundtrip \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_jianying_gui_tts_export_smoke.py \
  --output-dir /tmp/travel-video-studio-jianying-gui-smoke \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/prepare_jianying_gui_verification_pack.py \
  --skill-dir ~/.codex/skills/travel-video-studio \
  --output-dir /tmp/travel-video-studio-jianying-gui-pack \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_resolve_render_export_smoke.py \
  --output-dir /tmp/travel-video-studio-resolve-render-export \
  --overwrite \
  --apply \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_resolve_render_export_smoke.py \
  --output-dir /tmp/travel-video-studio-resolve-render-export-4k \
  --overwrite \
  --apply \
  --quality-profile delivery-4k \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/audit_resolve_writeability_state.py \
  --output-dir /tmp/travel-video-studio-resolve-writeability \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/audit_jianying_capcut_state.py \
  --output-dir /tmp/travel-video-studio-jianying-state \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/audit_jianying_capcut_draft_automation.py \
  --output-dir /tmp/travel-video-studio-capcut-draft-automation \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_resolve_live_write_smoke.py \
  --output-dir /tmp/travel-video-studio-resolve-live-smoke \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_resolve_delivery_structure_smoke.py \
  --output-dir /tmp/travel-video-studio-resolve-structure-smoke \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_resolve_render_readiness_smoke.py \
  --output-dir /tmp/travel-video-studio-resolve-render-readiness \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/create_skill_benchmark_fixture.py \
  --output-dir /tmp/travel-video-studio-benchmark \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/audit_editor_integration_contract.py \
  --output-dir /tmp/travel-video-studio-benchmark/editor_integration \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/audit_jianying_capcut_state.py \
  --output-dir /tmp/travel-video-studio-benchmark/jianying_state \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/prepare_jianying_handoff_package.py \
  --source-dir /tmp/travel-video-studio-benchmark/source_media_read_only \
  --subtitle-file /tmp/travel-video-studio-benchmark/viewer_subtitles.srt \
  --text-file /tmp/travel-video-studio-benchmark/text_only_narration_export.txt \
  --output-dir /tmp/travel-video-studio-benchmark/jianying_handoff \
  --overwrite \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/audit_jianying_handoff_contract.py \
  --handoff-dir /tmp/travel-video-studio-benchmark/jianying_handoff \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/audit_jianying_tts_export_readiness.py \
  --handoff-dir /tmp/travel-video-studio-benchmark/jianying_handoff \
  --json
python3 ~/.codex/skills/travel-video-studio/scripts/run_jianying_gui_tts_export_smoke.py \
  --handoff-dir /tmp/travel-video-studio-benchmark/jianying_handoff \
  --output-dir /tmp/travel-video-studio-benchmark/jianying_gui_smoke \
  --overwrite \
  --json
python3 -m py_compile ~/.codex/skills/travel-video-studio/scripts/*.py
test -f ~/.codex/skills/travel-video-studio/scripts/create_skill_benchmark_fixture.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_editor_integration_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_resolve_writeability_state.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_jianying_capcut_state.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_jianying_capcut_draft_automation.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_jianying_handoff_package.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_jianying_handoff_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_jianying_tts_export_readiness.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_jianying_gui_tts_export_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_jianying_gui_verification_pack.py
test -f ~/.codex/skills/travel-video-studio/scripts/fill_jianying_gui_proof_fields.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_editor_delivery_matrix.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_full_editor_drill.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_editor_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_transition_smoothness_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_music_pacing_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_bgm_musicality_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_cover_title_composition_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_viewer_friction_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_one_shot_autonomy_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_no_material_forward_test_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_resolve_live_write_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_resolve_delivery_structure_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_resolve_render_readiness_smoke.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_rhythm_recut_application_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_effect_motion_application_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_bgm_musicality_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_final_bgm_mix_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_v012_baseline_regression.py
test -f ~/.codex/skills/travel-video-studio/scripts/run_skill_release_audit.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_reference_profile_application_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_reference_transition_profile_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_large_source_unattended_readiness_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_transition_reference_candidates.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_transition_reference_selection.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_transition_preview_packet.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_preview_quality_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_transition_audition_packet.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_audition_quality_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_audition_visual_proof_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_audition_role_integrity_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_motion_direction_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_motion_accent_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_transition_motion_accent_repair_plan.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_transition_flow_repair_plan.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_title_typography_repair_plan.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_cutpoint_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_action_anchor_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_sensory_continuity_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_storyboard_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_breathing_room_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_scene_flow_arc_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_final_cut_smoothness_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_continuity_rehearsal_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_pacing_watchability_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_narrative_adjacency_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_motif_coherence_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_viewer_orientation_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_scene_settlement_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_source_coverage_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_effect_recipe_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_rendered_transition_proof_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/prepare_unattended_repair_queue.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_chapter_story_spine_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_shot_flow_continuity_contract.py
test -f ~/.codex/skills/travel-video-studio/scripts/audit_transition_bridge_visual_evidence_contract.py
test -f ~/.codex/skills/travel-video-studio/references/rendered-transition-proof-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-source-coverage-contract.md
test -f ~/.codex/skills/travel-video-studio/references/reference-profile-application-contract.md
test -f ~/.codex/skills/travel-video-studio/references/reference-transition-profile-contract.md
test -f ~/.codex/skills/travel-video-studio/references/bgm-musicality-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-effect-recipe-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-reference-candidate-engine.md
test -f ~/.codex/skills/travel-video-studio/references/transition-reference-selection-engine.md
test -f ~/.codex/skills/travel-video-studio/references/chapter-story-spine-contract.md
test -f ~/.codex/skills/travel-video-studio/references/shot-flow-continuity-contract.md
test -f ~/.codex/skills/travel-video-studio/references/large-source-unattended-readiness-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-preview-packet-engine.md
test -f ~/.codex/skills/travel-video-studio/references/transition-preview-quality-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-audition-packet-engine.md
test -f ~/.codex/skills/travel-video-studio/references/transition-audition-quality-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-audition-visual-proof-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-audition-role-integrity-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-motion-direction-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-motion-accent-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-cutpoint-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-action-anchor-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-sensory-continuity-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-storyboard-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-breathing-room-contract.md
test -f ~/.codex/skills/travel-video-studio/references/scene-flow-arc-contract.md
test -f ~/.codex/skills/travel-video-studio/references/final-cut-smoothness-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-continuity-rehearsal-contract.md
test -f ~/.codex/skills/travel-video-studio/references/pacing-watchability-contract.md
test -f ~/.codex/skills/travel-video-studio/references/narrative-adjacency-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-motif-coherence-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-viewer-orientation-contract.md
test -f ~/.codex/skills/travel-video-studio/references/transition-scene-settlement-contract.md
test -f ~/.codex/skills/travel-video-studio/references/unattended-repair-queue-engine.md
test -f ~/.codex/skills/travel-video-studio/references/transition-bridge-visual-evidence-contract.md
python3 ~/.codex/skills/travel-video-studio/scripts/check_project_state.py \
  --project-dir "$VIDEO_CLAW_STUDIO_DIR"
```

When `run_no_material_full_editor_drill.py --apply-resolve-all` passes, its top-level summary should include `releaseAuditStatus`, `editorMatrixStatus`, `noMaterialDrillStageStatuses`, `noMaterialDrillStageBlockerCounts`, `noMaterialDrillStageWarningCounts`, `badTransitionTrapBlocked`, `smoothImportantTransitionsHaveBridgeOrMatch`, `claimsFinalTransitionSmoothness=false`, `badMusicPacingTrapBlocked`, `importantCutsLandOnBgmHitOrPhrase`, `noHumOrPlaceholderBgm`, `claimsFinalMusicPacing=false`, `goodBgmMusicalityPassed`, `badBgmMusicalityTrapBlocked`, `badBgmMusicalityRejectedAsHumTone`, `humanListenStillRequiredForFinalBgm`, `claimsFinalBgmMusicality=false`, `badCoverTitleTrapBlocked`, `noDuplicateOrGhostedTitle`, `noRouteDateInternalOverlay`, `titleSubtitleSafeZonePassed`, `claimsFinalCoverTitle=false`, `badViewerFrictionTrapBlocked`, `viewerFacingCaptionsPassed`, `noInternalWorkflowText`, `noBlackSlateOpeningOrEnding`, `bridgeContinuityPassed`, `claimsFinalViewerFriction=false`, `badRenderedWatchdownTrapBlocked`, `goodFrameSamplesNonblank`, `goodAudioNotHumLike`, `claimsFinalRenderedWatchdown=false`, `finalRenderQualityBundleSmokeStatus`, `goodFinalRenderQualityBundlePassed`, `badFinalRenderQualityBundleTrapBlocked`, `goodFinalRenderQualityBundleReady`, `finalRenderQualityBundleReady`, `requiresRenderReportBundle`, `claimsDaVinciLevelWithoutBundle=false`, `claimsFinalRenderQualityFromNoMaterial=false`, `wholeFilmSatisfactionSmokeStatus`, `goodWholeFilmSatisfactionPassed`, `badWholeFilmSatisfactionTrapBlocked`, `goodRequiredWholeFilmReportCount`, `claimsReferenceLevelWithoutWholeFilmGate=false`, `claimsWholeFilmSatisfactionFromNoMaterial=false`, `oneShotAutonomySmokeStatus`, `goodOneShotAutonomyPassed`, `badOneShotAutonomyTrapBlocked`, `requiresRawFolderToFinalChain=true`, `requiresNoExtraDiagnosis=true`, `requiresResolveBlueprintPreflight=true`, `claimsOneShotV14FromNoMaterial=false`, `claimsDaVinciLevelFirstRunFromNoMaterial=false`, `forwardTestSmokeStatus`, `goodForwardTestContractPassed`, `badForwardTestTrapBlocked`, `requiresKnownGoodRenderedPackage`, `requiresMatchedBlockedProject`, `requiresUnknownMountedRoot`, `requiresBlockedProjectRecoveryPlan`, `claimsCrossTripGeneralizationFromNoMaterial=false`, `claimsFutureTripPerfectionFromNoMaterial=false`, `goodPlaintextDraftExperimentReady`, `opaqueDraftTrapBlocked`, `encryptedDraftDetectedNotModified`, `directDraftExportStillUnverified`, `toolCandidateCount`, `cloudRenderCandidateCount`, `cloudRenderVerified=false`, `cutcliCloudRenderVerified=false`, `claimsCutcliCloudRender=false`, `macosNoGuiFinalExportStillUnverified`, `requiresSeparateCloudRenderExperiment`, `claimsFinalCapcutBackendAutomation=false`, `claimsFinalCapcutDraftAutomation=false`, `directDraftAutomationReady`, `directDraftExportVerified`, `requiresGuiForFinalCapCutExport`, `resolveLiveWriteReadbackIdentityAccepted`, `resolveLiveWriteReadbackSourcePathsMatch`, `resolveDeliveryStructureReadbackIdentityAccepted`, `resolveDeliveryStructureReadbackSourcePathsMatch`, `resolveRenderSettingsApplied`, `resolveSetRenderSettingsAccepted`, `resolveRenderStructurePrerequisiteReadbackIdentityAccepted`, and `resolveRenderStructurePrerequisiteSourcePathsMatch`. Treat missing or false values as a stage-summary, transition-smoothness, music-pacing, BGM-musicality, cover/title, viewer-friction, rendered-watchdown, final-render bundle, whole-film satisfaction, one-shot autonomy, forward-test contract, CapCut/Jianying draft/cloud automation, or Resolve proof regression even if nested reports are present.

The tooling bootstrap is a separate pre-install gate. `prepare_capcut_jianying_tooling_bootstrap.py` must report `toolingBootstrapReady`, `safeThrowawayExperimentReady`, `temporaryInstallPlanPrepared`, `postInstallProofCommandsPrepared`, `downloadOrInstallRan=false`, `realDraftModificationAllowed=false`, and `requiresDaVinciDefaultFinish=true`; `run_no_material_capcut_tooling_bootstrap_smoke.py` must additionally report `missingToolTrapBlocked=true`. These fields prove the install/probe plan is portable and sandboxed, not that CapCut/Jianying final export is already available.

The handoff package includes `gui_smoke_checklist.json` and `Jianying_GUI_SMOKE_CHECKLIST.md` for the GUI operator to fill during real import, in-app TTS, and export testing. Prefer `fill_jianying_gui_proof_fields.py --apply` after the real GUI export instead of manually editing the checklist. For non-GUI local draft automation, read `references/capcut-jianying-draft-automation.md` and require the draft audit to expose `directDraftAutomationReady`, `directDraftExportVerified=false`, `toolCandidateCount`, `cloudRenderCandidateCount`, `cloudRenderVerified=false`, `cutcliCloudRenderVerified=false`, `claimsCutcliCloudRender=false`, `macosNoGuiFinalExportStillUnverified=true`, `requiresSeparateCloudRenderExperiment=true`, `claimsFinalCapcutBackendAutomation=false`, and `requiresGuiForFinalCapCutExport=true`; plaintext draft readiness is only permission for a throwaway draft-generation experiment, cloud/API/cutcli cloud candidates need a separate credential-safe render experiment with ffprobe-readable MP4 proof, and neither is proof of in-app TTS or final export. The no-material smoke, matrix, and focused Jianying smoke expose `readyForGuiTtsExportSmoke`, `blockedByMissingApp`, `jianyingInstalledRequired`, `jianyingBlockedByMissingApp`, `jianyingHandoffOnlyNotGuiProof`, `claimsJianyingTtsOrExport`, `jianyingClaimsTtsOrExport`, `audienceCaptionBadProbeBlocked`, `bgmHumTrapBlocked`, `bgmHumTrapRejectedAsHumTone`, `guiProofPendingFields`, `proofStatus=completed_gui_proof`, proof-path checks including `postExportAuditJson`, `appPathMatchesStateApplication`, `postExportProofIdentity`, `currentAuditJsonWillBeWritten`, `currentAuditJsonMatchesChecklist`, `acceptedByCurrentRun`, `exportFileMatchesChecklist`, `exportFileIsPreparedInput`, `jianyingCurrentAuditBootstrapTrapBlocked`, `jianyingCurrentAuditBootstrapAcceptedByCurrentRun`, package-local checklist binding, a false GUI export-origin trap, a no-file GUI export-origin trap, a stale manifest copied-handoff trap, a fake completed GUI proof trap, a proof-filler source-input trap, and a current-audit bootstrap trap; pending fields must be empty, proof paths must exist or `postExportAuditJson` must match the current `--output-dir/jianying_tts_export_readiness_audit.json`, the app path must match a recognized state audit app, the manifest checklist path must match the current handoff folder, clean viewer-facing subtitles/TXT must pass through `audit_audience_caption_contract.py`, the bad-caption fixture must block, the procedural sine-hum BGM fixture must block through `audit_bgm_musicality_contract.py`, and the supplied export must match the checklist `exportFile` while not being source/handoff input media before a Jianying/CapCut TTS/export claim is valid. App detection checks common CapCut/Jianying/剪映 bundle names in system and user Applications folders, then uses Spotlight as a fallback. After a real Jianying/CapCut GUI export, let the proof filler set checklist `postExportAuditJson` to the planned output file and rerun `run_jianying_gui_tts_export_smoke.py` or `audit_jianying_tts_export_readiness.py` with `--export-file <mp4> --export-origin gui --output-dir <audit-dir>`; the first valid run may pass through `acceptedByCurrentRun` and then writes the durable audit JSON for later reuse. Do not use `--export-origin gui` for a synthetic fixture, Resolve export, arbitrary MP4, copied handoff with stale manifest paths, fake completed GUI proof, editor-facing captions, hum-like placeholder BGM, source/handoff input media, unaudited cloud-render result, or without an export file.

Do not run Resolve `--apply` smoke tests in parallel. Resolve scripting is stateful; use the report's `readbackIdentityProof` and `sourcePathsMatch` fields to confirm the readback project/timeline/source media belongs to the current throwaway apply. For render-readiness apply tests, also require `resolveStructurePrerequisiteSourcePathsMatch=true` before trusting render-settings readback. Run `run_resolve_render_export_smoke.py --apply` only when you explicitly want a short synthetic Resolve render queued, started, ffprobe-read, and sampled; it must expose `renderStarted=true`, `renderCompleted=true`, and `claimsFinalRender=false`. Add `--quality-profile delivery-4k` when the high-quality Resolve export path must be proven; it must report `qualityProfile=delivery-4k`, `renderVideoQuality>=80000`, output width/height at least 3840x2160, and output FPS at least 59.

Use in Codex:

```text
Use $travel-video-studio to inspect /Volumes/TravelDrive/MyTrip.
Do not modify source media. Build a route-aware DaVinci delivery package
with BGM-only audio, TXT/SRT captions, scenic bridges, and final V14 QA.
```
