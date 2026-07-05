#!/usr/bin/env python3
"""Run portable pre-release audits for the travel-video-studio Skill."""

from __future__ import annotations

import argparse
import importlib.util
import json
import py_compile
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any


REQUIRED_FILES = {
    "skill_entrypoint": "SKILL.md",
    "readme": "README.md",
    "install_guide": "INSTALL.md",
    "parallel_world_reference": "references/parallel-world-vlog-style.md",
    "bilibili_reference": "references/bilibili-travel-style.md",
    "capcut_jianying_draft_automation_reference": "references/capcut-jianying-draft-automation.md",
    "v012_baseline_audit": "scripts/audit_v012_baseline_regression.py",
    "trip_generalization_audit": "scripts/audit_trip_generalization_contract.py",
    "skill_maturity_audit": "scripts/audit_skill_maturity_contract.py",
    "v14_baseline_audit": "scripts/audit_v14_baseline_contract.py",
    "final_qa_suite": "scripts/run_final_qa_suite.py",
    "benchmark_fixture": "scripts/create_skill_benchmark_fixture.py",
    "editor_integration_contract": "scripts/audit_editor_integration_contract.py",
    "resolve_writeability_state": "scripts/audit_resolve_writeability_state.py",
    "jianying_capcut_state": "scripts/audit_jianying_capcut_state.py",
    "jianying_capcut_draft_automation": "scripts/audit_jianying_capcut_draft_automation.py",
    "jianying_handoff": "scripts/prepare_jianying_handoff_package.py",
    "jianying_handoff_contract": "scripts/audit_jianying_handoff_contract.py",
    "jianying_tts_export_readiness": "scripts/audit_jianying_tts_export_readiness.py",
    "jianying_gui_tts_export_smoke": "scripts/run_jianying_gui_tts_export_smoke.py",
    "jianying_gui_verification_pack": "scripts/prepare_jianying_gui_verification_pack.py",
    "jianying_gui_proof_filler": "scripts/fill_jianying_gui_proof_fields.py",
    "audience_caption_contract": "scripts/audit_audience_caption_contract.py",
    "bgm_musicality_contract": "scripts/audit_bgm_musicality_contract.py",
    "final_render_quality_bundle_audit": "scripts/audit_final_render_quality_bundle.py",
    "editor_delivery_matrix": "scripts/run_editor_delivery_matrix.py",
    "no_material_full_editor_drill": "scripts/run_no_material_full_editor_drill.py",
    "no_material_editor_smoke": "scripts/run_no_material_editor_smoke.py",
    "no_material_transition_smoothness_smoke": "scripts/run_no_material_transition_smoothness_smoke.py",
    "no_material_music_pacing_smoke": "scripts/run_no_material_music_pacing_smoke.py",
    "no_material_bgm_musicality_smoke": "scripts/run_no_material_bgm_musicality_smoke.py",
    "no_material_cover_title_composition_smoke": "scripts/run_no_material_cover_title_composition_smoke.py",
    "no_material_viewer_friction_smoke": "scripts/run_no_material_viewer_friction_smoke.py",
    "no_material_rendered_watchdown_smoke": "scripts/run_no_material_rendered_watchdown_smoke.py",
    "no_material_final_render_quality_bundle_smoke": "scripts/run_no_material_final_render_quality_bundle_smoke.py",
    "no_material_whole_film_satisfaction_smoke": "scripts/run_no_material_whole_film_satisfaction_smoke.py",
    "no_material_one_shot_autonomy_smoke": "scripts/run_no_material_one_shot_autonomy_smoke.py",
    "no_material_forward_test_smoke": "scripts/run_no_material_forward_test_smoke.py",
    "no_material_capcut_draft_automation_smoke": "scripts/run_no_material_capcut_draft_automation_smoke.py",
    "resolve_live_write_smoke": "scripts/run_resolve_live_write_smoke.py",
    "resolve_delivery_structure_smoke": "scripts/run_resolve_delivery_structure_smoke.py",
    "resolve_render_readiness_smoke": "scripts/run_resolve_render_readiness_smoke.py",
    "resolve_render_export_smoke": "scripts/run_resolve_render_export_smoke.py",
}

INTEGRATION_TOKENS = {
    "SKILL.md": [
        "run_skill_release_audit.py",
        "audit_v012_baseline_regression.py",
        "audit_trip_generalization_contract.py",
        "before publishing a release",
        "create_skill_benchmark_fixture.py",
        "audit_editor_integration_contract.py",
        "audit_resolve_writeability_state.py",
        "audit_jianying_capcut_state.py",
        "audit_jianying_capcut_draft_automation.py",
        "prepare_jianying_handoff_package.py",
        "audit_jianying_handoff_contract.py",
        "audit_jianying_tts_export_readiness.py",
        "run_jianying_gui_tts_export_smoke.py",
        "prepare_jianying_gui_verification_pack.py",
        "fill_jianying_gui_proof_fields.py",
        "audit_audience_caption_contract.py",
        "audit_bgm_musicality_contract.py",
        "audit_final_render_quality_bundle.py",
        "run_editor_delivery_matrix.py",
        "run_no_material_full_editor_drill.py",
        "run_no_material_editor_smoke.py",
        "run_no_material_transition_smoothness_smoke.py",
        "run_resolve_live_write_smoke.py",
        "run_resolve_delivery_structure_smoke.py",
        "run_resolve_render_readiness_smoke.py",
        "run_resolve_render_export_smoke.py",
        "--export-origin gui",
        "readbackIdentityProof",
        "readbackIdentityAccepted",
        "sourcePathsMatch",
        "resolveStructurePrerequisiteSourcePathsMatch",
        "--apply-resolve-all",
        "gui_smoke_checklist.json",
        "guiSmokeChecklistPrepared",
        "guiProofPendingFields",
        "exportFileMatchesChecklist",
        "completed_gui_proof",
        "postExportAuditJson",
        "currentAuditJsonWillBeWritten",
        "currentAuditJsonMatchesChecklist",
        "acceptedByCurrentRun",
        "false GUI",
        "no-file GUI",
        "fake completed GUI proof",
        "missingExportFileForGuiOrigin",
        "stale manifest",
        "appPathMatchesStateApplication",
        "postExportProofIdentity",
        "currentAuditJsonWillBeWritten",
        "currentAuditJsonMatchesChecklist",
        "jianyingCurrentAuditBootstrapTrapBlocked",
        "jianyingCurrentAuditBootstrapAcceptedByCurrentRun",
        "exportFileIsPreparedInput",
        "checklistPathMatchesLocal",
        "audienceCaptionBadProbeBlocked",
        "bgmHumTrapBlocked",
        "renderStarted",
        "renderCompleted",
        "--quality-profile delivery-4k",
        "qualityProfile=delivery-4k",
        "renderVideoQuality>=80000",
        "directDraftAutomationReady",
        "requiresGuiForFinalCapCutExport",
        "toolCandidateCount",
        "cloudRenderCandidateCount",
        "cloudRenderVerified",
        "cutcliCloudRenderVerified",
        "claimsCutcliCloudRender",
        "macosNoGuiFinalExportStillUnverified",
        "requiresSeparateCloudRenderExperiment",
        "claimsFinalCapcutBackendAutomation",
        "run_no_material_transition_smoothness_smoke.py",
        "run_no_material_music_pacing_smoke.py",
        "run_no_material_bgm_musicality_smoke.py",
        "run_no_material_cover_title_composition_smoke.py",
        "run_no_material_viewer_friction_smoke.py",
        "run_no_material_rendered_watchdown_smoke.py",
        "run_no_material_final_render_quality_bundle_smoke.py",
        "run_no_material_whole_film_satisfaction_smoke.py",
        "run_no_material_one_shot_autonomy_smoke.py",
        "run_no_material_forward_test_smoke.py",
        "run_no_material_capcut_draft_automation_smoke.py",
        "badTransitionTrapBlocked",
        "smoothImportantTransitionsHaveBridgeOrMatch",
        "badMusicPacingTrapBlocked",
        "importantCutsLandOnBgmHitOrPhrase",
        "goodBgmMusicalityPassed",
        "badBgmMusicalityTrapBlocked",
        "badBgmMusicalityRejectedAsHumTone",
        "claimsFinalBgmMusicality",
        "badCoverTitleTrapBlocked",
        "noDuplicateOrGhostedTitle",
        "badViewerFrictionTrapBlocked",
        "claimsFinalViewerFriction",
        "badRenderedWatchdownTrapBlocked",
        "goodFrameSamplesNonblank",
        "goodAudioNotHumLike",
        "claimsFinalRenderedWatchdown",
        "finalRenderQualityBundleReady",
        "claimsDaVinciLevelWithoutBundle",
        "goodWholeFilmSatisfactionPassed",
        "badWholeFilmSatisfactionTrapBlocked",
        "claimsWholeFilmSatisfactionFromNoMaterial",
        "goodOneShotAutonomyPassed",
        "badOneShotAutonomyTrapBlocked",
        "claimsOneShotV14FromNoMaterial",
        "goodForwardTestContractPassed",
        "badForwardTestTrapBlocked",
        "requiresKnownGoodRenderedPackage",
        "requiresMatchedBlockedProject",
        "requiresUnknownMountedRoot",
        "requiresBlockedProjectRecoveryPlan",
        "claimsCrossTripGeneralizationFromNoMaterial",
        "claimsFutureTripPerfectionFromNoMaterial",
        "opaqueDraftTrapBlocked",
        "goodPlaintextDraftExperimentReady",
        "macosNoGuiFinalExportStillUnverified",
        "claimsFinalCapcutBackendAutomation",
        "claimsFinalCapcutDraftAutomation",
    ],
    "README.md": [
        "run_skill_release_audit.py",
        "audit_v012_baseline_regression.py",
        "create_skill_benchmark_fixture.py",
        "audit_editor_integration_contract.py",
        "audit_resolve_writeability_state.py",
        "audit_jianying_capcut_state.py",
        "audit_jianying_capcut_draft_automation.py",
        "prepare_jianying_handoff_package.py",
        "audit_jianying_handoff_contract.py",
        "audit_jianying_tts_export_readiness.py",
        "run_jianying_gui_tts_export_smoke.py",
        "prepare_jianying_gui_verification_pack.py",
        "fill_jianying_gui_proof_fields.py",
        "audit_audience_caption_contract.py",
        "audit_bgm_musicality_contract.py",
        "audit_final_render_quality_bundle.py",
        "run_editor_delivery_matrix.py",
        "run_no_material_full_editor_drill.py",
        "run_no_material_editor_smoke.py",
        "run_no_material_transition_smoothness_smoke.py",
        "run_no_material_music_pacing_smoke.py",
        "run_no_material_bgm_musicality_smoke.py",
        "run_no_material_cover_title_composition_smoke.py",
        "run_no_material_viewer_friction_smoke.py",
        "run_no_material_rendered_watchdown_smoke.py",
        "run_no_material_final_render_quality_bundle_smoke.py",
        "run_no_material_whole_film_satisfaction_smoke.py",
        "run_no_material_one_shot_autonomy_smoke.py",
        "run_no_material_forward_test_smoke.py",
        "run_no_material_capcut_draft_automation_smoke.py",
        "run_resolve_live_write_smoke.py",
        "run_resolve_delivery_structure_smoke.py",
        "run_resolve_render_readiness_smoke.py",
        "run_resolve_render_export_smoke.py",
        "--export-origin gui",
        "readbackIdentityProof",
        "sourcePathsMatch",
        "resolveStructurePrerequisiteSourcePathsMatch",
        "--apply-resolve-all",
        "gui_smoke_checklist.json",
        "guiProofPendingFields",
        "exportFileMatchesChecklist",
        "system and user Applications",
        "completed_gui_proof",
        "false GUI",
        "no-file GUI",
        "fake completed GUI proof",
        "stale manifest",
        "appPathMatchesStateApplication",
        "postExportProofIdentity",
        "currentAuditJsonWillBeWritten",
        "currentAuditJsonMatchesChecklist",
        "jianyingCurrentAuditBootstrapTrapBlocked",
        "jianyingCurrentAuditBootstrapAcceptedByCurrentRun",
        "exportFileIsPreparedInput",
        "audienceCaptionBadProbeBlocked",
        "bgmHumTrapBlocked",
        "renderCompleted",
        "--quality-profile delivery-4k",
        "qualityProfile=delivery-4k",
        "renderVideoQuality>=80000",
        "directDraftAutomationReady",
        "requiresGuiForFinalCapCutExport",
        "toolCandidateCount",
        "cloudRenderCandidateCount",
        "cloudRenderVerified",
        "cutcliCloudRenderVerified",
        "claimsCutcliCloudRender",
        "macosNoGuiFinalExportStillUnverified",
        "requiresSeparateCloudRenderExperiment",
        "claimsFinalCapcutBackendAutomation",
        "badTransitionTrapBlocked",
        "smoothImportantTransitionsHaveBridgeOrMatch",
        "badMusicPacingTrapBlocked",
        "importantCutsLandOnBgmHitOrPhrase",
        "goodBgmMusicalityPassed",
        "badBgmMusicalityTrapBlocked",
        "badBgmMusicalityRejectedAsHumTone",
        "claimsFinalBgmMusicality",
        "badCoverTitleTrapBlocked",
        "noDuplicateOrGhostedTitle",
        "badViewerFrictionTrapBlocked",
        "claimsFinalViewerFriction",
        "badRenderedWatchdownTrapBlocked",
        "goodFrameSamplesNonblank",
        "goodAudioNotHumLike",
        "claimsFinalRenderedWatchdown",
        "finalRenderQualityBundleReady",
        "claimsDaVinciLevelWithoutBundle",
        "goodWholeFilmSatisfactionPassed",
        "badWholeFilmSatisfactionTrapBlocked",
        "claimsWholeFilmSatisfactionFromNoMaterial",
        "goodOneShotAutonomyPassed",
        "badOneShotAutonomyTrapBlocked",
        "claimsOneShotV14FromNoMaterial",
        "goodForwardTestContractPassed",
        "badForwardTestTrapBlocked",
        "requiresKnownGoodRenderedPackage",
        "requiresMatchedBlockedProject",
        "requiresUnknownMountedRoot",
        "requiresBlockedProjectRecoveryPlan",
        "claimsCrossTripGeneralizationFromNoMaterial",
        "claimsFutureTripPerfectionFromNoMaterial",
        "opaqueDraftTrapBlocked",
        "goodPlaintextDraftExperimentReady",
        "macosNoGuiFinalExportStillUnverified",
        "claimsFinalCapcutBackendAutomation",
        "claimsFinalCapcutDraftAutomation",
    ],
    "INSTALL.md": [
        "run_skill_release_audit.py",
        "create_skill_benchmark_fixture.py",
        "audit_editor_integration_contract.py",
        "audit_resolve_writeability_state.py",
        "audit_jianying_capcut_state.py",
        "audit_jianying_capcut_draft_automation.py",
        "prepare_jianying_handoff_package.py",
        "audit_jianying_handoff_contract.py",
        "audit_jianying_tts_export_readiness.py",
        "run_jianying_gui_tts_export_smoke.py",
        "prepare_jianying_gui_verification_pack.py",
        "fill_jianying_gui_proof_fields.py",
        "audit_audience_caption_contract.py",
        "audit_bgm_musicality_contract.py",
        "audit_final_render_quality_bundle.py",
        "run_editor_delivery_matrix.py",
        "run_no_material_full_editor_drill.py",
        "run_no_material_editor_smoke.py",
        "run_no_material_transition_smoothness_smoke.py",
        "run_no_material_music_pacing_smoke.py",
        "run_no_material_bgm_musicality_smoke.py",
        "run_no_material_cover_title_composition_smoke.py",
        "run_no_material_viewer_friction_smoke.py",
        "run_no_material_rendered_watchdown_smoke.py",
        "run_no_material_final_render_quality_bundle_smoke.py",
        "run_no_material_whole_film_satisfaction_smoke.py",
        "run_no_material_one_shot_autonomy_smoke.py",
        "run_no_material_forward_test_smoke.py",
        "run_no_material_capcut_draft_automation_smoke.py",
        "run_resolve_live_write_smoke.py",
        "run_resolve_delivery_structure_smoke.py",
        "run_resolve_render_readiness_smoke.py",
        "run_resolve_render_export_smoke.py",
        "--export-origin gui",
        "readbackIdentityProof",
        "sourcePathsMatch",
        "resolveStructurePrerequisiteSourcePathsMatch",
        "--apply-resolve-all",
        "gui_smoke_checklist.json",
        "guiProofPendingFields",
        "exportFileMatchesChecklist",
        "system and user Applications",
        "completed_gui_proof",
        "false GUI",
        "no-file GUI",
        "fake completed GUI proof",
        "stale manifest",
        "appPathMatchesStateApplication",
        "postExportProofIdentity",
        "currentAuditJsonWillBeWritten",
        "currentAuditJsonMatchesChecklist",
        "acceptedByCurrentRun",
        "jianyingCurrentAuditBootstrapTrapBlocked",
        "jianyingCurrentAuditBootstrapAcceptedByCurrentRun",
        "exportFileIsPreparedInput",
        "audienceCaptionBadProbeBlocked",
        "bgmHumTrapBlocked",
        "renderCompleted",
        "--quality-profile delivery-4k",
        "qualityProfile=delivery-4k",
        "renderVideoQuality>=80000",
        "directDraftAutomationReady",
        "requiresGuiForFinalCapCutExport",
        "toolCandidateCount",
        "cloudRenderCandidateCount",
        "cloudRenderVerified",
        "cutcliCloudRenderVerified",
        "claimsCutcliCloudRender",
        "macosNoGuiFinalExportStillUnverified",
        "requiresSeparateCloudRenderExperiment",
        "claimsFinalCapcutBackendAutomation",
        "badTransitionTrapBlocked",
        "smoothImportantTransitionsHaveBridgeOrMatch",
        "badMusicPacingTrapBlocked",
        "importantCutsLandOnBgmHitOrPhrase",
        "goodBgmMusicalityPassed",
        "badBgmMusicalityTrapBlocked",
        "badBgmMusicalityRejectedAsHumTone",
        "claimsFinalBgmMusicality",
        "badCoverTitleTrapBlocked",
        "noDuplicateOrGhostedTitle",
        "badViewerFrictionTrapBlocked",
        "claimsFinalViewerFriction",
        "badRenderedWatchdownTrapBlocked",
        "goodFrameSamplesNonblank",
        "goodAudioNotHumLike",
        "claimsFinalRenderedWatchdown",
        "finalRenderQualityBundleReady",
        "claimsDaVinciLevelWithoutBundle",
        "goodWholeFilmSatisfactionPassed",
        "badWholeFilmSatisfactionTrapBlocked",
        "claimsWholeFilmSatisfactionFromNoMaterial",
        "goodOneShotAutonomyPassed",
        "badOneShotAutonomyTrapBlocked",
        "claimsOneShotV14FromNoMaterial",
        "goodForwardTestContractPassed",
        "badForwardTestTrapBlocked",
        "requiresKnownGoodRenderedPackage",
        "requiresMatchedBlockedProject",
        "requiresUnknownMountedRoot",
        "requiresBlockedProjectRecoveryPlan",
        "claimsCrossTripGeneralizationFromNoMaterial",
        "claimsFutureTripPerfectionFromNoMaterial",
        "opaqueDraftTrapBlocked",
        "goodPlaintextDraftExperimentReady",
        "macosNoGuiFinalExportStillUnverified",
        "claimsFinalCapcutBackendAutomation",
        "claimsFinalCapcutDraftAutomation",
    ],
    "scripts/audit_skill_maturity_contract.py": [
        "run_skill_release_audit.py",
        "create_skill_benchmark_fixture.py",
        "audit_editor_integration_contract.py",
        "audit_resolve_writeability_state.py",
        "audit_jianying_capcut_state.py",
        "audit_jianying_capcut_draft_automation.py",
        "prepare_jianying_handoff_package.py",
        "audit_jianying_handoff_contract.py",
        "audit_jianying_tts_export_readiness.py",
        "run_jianying_gui_tts_export_smoke.py",
        "prepare_jianying_gui_verification_pack.py",
        "fill_jianying_gui_proof_fields.py",
        "audit_audience_caption_contract.py",
        "audit_bgm_musicality_contract.py",
        "audit_final_render_quality_bundle.py",
        "run_editor_delivery_matrix.py",
        "run_no_material_full_editor_drill.py",
        "run_no_material_editor_smoke.py",
        "run_no_material_transition_smoothness_smoke.py",
        "run_no_material_rendered_watchdown_smoke.py",
        "run_no_material_final_render_quality_bundle_smoke.py",
        "run_no_material_whole_film_satisfaction_smoke.py",
        "run_no_material_one_shot_autonomy_smoke.py",
        "run_no_material_forward_test_smoke.py",
        "run_no_material_capcut_draft_automation_smoke.py",
        "run_no_material_bgm_musicality_smoke.py",
        "run_resolve_live_write_smoke.py",
        "run_resolve_delivery_structure_smoke.py",
        "run_resolve_render_readiness_smoke.py",
        "run_resolve_render_export_smoke.py",
    ],
    "scripts/run_resolve_render_export_smoke.py": [
        "run_resolve_delivery_structure_smoke.build_report",
        "StartRendering",
        "ffprobe",
        "renderStarted",
        "renderCompleted",
        "qualityProfile",
        "delivery-4k",
        "renderVideoQuality",
        "minRenderVideoQuality",
        "minVideoBitrateMbps",
        "createsNewResolveProjectOnly",
        "claimsFinalRender",
        "--apply",
    ],
    "scripts/audit_editor_integration_contract.py": [
        "audit_jianying_capcut_state.build_report",
        "jianyingSearchRoots",
        "jianyingKnownAppNames",
        "jianyingExecutableAppCount",
    ],
    "scripts/run_no_material_editor_smoke.py": [
        "audit_jianying_capcut_draft_automation.build_report",
        "jianyingCapcutDraftAutomationStatus",
        "localDraftAutomationToolAvailable",
        "directDraftAutomationReady",
        "directDraftExportVerified",
        "requiresGuiForFinalCapCutExport",
        "--require-jianying-installed",
        "jianyingInstalledRequired",
        "jianyingBlockedByMissingApp",
        "jianyingHandoffOnlyNotGuiProof",
        "jianyingClaimsTtsOrExport",
        "jianyingSearchRoots",
        "jianyingKnownAppNames",
        "jianyingExecutableAppCount",
        "jianyingFalseGuiClaimTrapBlocked",
        "jianyingFalseGuiNoFileClaimTrapBlocked",
        "jianyingStaleManifestCopyTrapBlocked",
        "jianyingFakeCompletedGuiProofTrapBlocked",
        "jianyingCurrentAuditBootstrapTrapBlocked",
        "jianyingCurrentAuditBootstrapAcceptedByCurrentRun",
        "jianyingCurrentAuditBootstrapWillWrite",
        "jianyingCurrentAuditBootstrapMatchesChecklist",
        "audienceCaptionBadProbeBlocked",
        "audit_audience_caption_contract.build_report",
        "audit_bgm_musicality_contract.build_report",
        "bad_user_report_subtitles.srt",
        "procedural_sine_hum_placeholder",
        "bgmHumTrapBlocked",
        "bgmHumTrapRejectedAsHumTone",
        "export_origin=\"gui\"",
        "export_file=None",
        "fake completed GUI proof trap",
        "copytree",
    ],
    "scripts/run_editor_delivery_matrix.py": [
        "run_no_material_capcut_draft_automation_smoke.build_report",
        "run_no_material_transition_smoothness_smoke.build_report",
        "run_no_material_music_pacing_smoke.build_report",
        "run_no_material_bgm_musicality_smoke.build_report",
        "run_no_material_cover_title_composition_smoke.build_report",
        "run_no_material_viewer_friction_smoke.build_report",
        "run_no_material_rendered_watchdown_smoke.build_report",
        "transitionSmoothnessSmokeStatus",
        "badTransitionTrapBlocked",
        "smoothImportantTransitionsHaveBridgeOrMatch",
        "motionAccentBgmHitPassed",
        "claimsFinalTransitionSmoothness",
        "musicPacingSmokeStatus",
        "badMusicPacingTrapBlocked",
        "importantCutsLandOnBgmHitOrPhrase",
        "claimsFinalMusicPacing",
        "bgmMusicalitySmokeStatus",
        "goodBgmMusicalityPassed",
        "badBgmMusicalityTrapBlocked",
        "badBgmMusicalityRejectedAsHumTone",
        "goodBgmDynamicRangeDb",
        "goodBgmActiveBandCount",
        "goodBgmSingleBandDominance",
        "requiresRealBgmForFinalMusicality",
        "humanListenStillRequiredForFinalBgm",
        "claimsFinalBgmMusicality",
        "coverTitleCompositionSmokeStatus",
        "badCoverTitleTrapBlocked",
        "noDuplicateOrGhostedTitle",
        "claimsFinalCoverTitle",
        "viewerFrictionSmokeStatus",
        "badViewerFrictionTrapBlocked",
        "viewerFacingCaptionsPassed",
        "claimsFinalViewerFriction",
        "renderedWatchdownSmokeStatus",
        "badRenderedWatchdownTrapBlocked",
        "goodFrameSamplesNonblank",
        "goodAudioNotHumLike",
        "claimsFinalRenderedWatchdown",
        "capcutDraftAutomationSmokeStatus",
        "goodPlaintextDraftExperimentReady",
        "opaqueDraftTrapBlocked",
        "encryptedDraftDetectedNotModified",
        "directDraftExportStillUnverified",
        "toolCandidateCount",
        "cloudRenderCandidateCount",
        "cloudRenderVerified",
        "cutcliCloudRenderVerified",
        "claimsCutcliCloudRender",
        "macosNoGuiFinalExportStillUnverified",
        "requiresSeparateCloudRenderExperiment",
        "claimsFinalCapcutBackendAutomation",
        "claimsFinalCapcutDraftAutomation",
        "jianyingCapcutDraftAutomationStatus",
        "localDraftAutomationToolAvailable",
        "directDraftAutomationReady",
        "requiresGuiForFinalCapCutExport",
        "--apply-resolve-all",
        "--require-jianying-installed",
        "apply_resolve_all",
        "jianyingInstalledRequired",
        "jianyingBlockedByMissingApp",
        "jianyingHandoffOnlyNotGuiProof",
        "jianyingClaimsTtsOrExport",
        "jianyingSearchRoots",
        "jianyingKnownAppNames",
        "jianyingExecutableAppCount",
        "jianyingFalseGuiClaimTrapBlocked",
        "jianyingFalseGuiNoFileClaimTrapBlocked",
        "jianyingStaleManifestCopyTrapBlocked",
        "jianyingFakeCompletedGuiProofTrapBlocked",
        "jianyingCurrentAuditBootstrapTrapBlocked",
        "jianyingCurrentAuditBootstrapAcceptedByCurrentRun",
        "audienceCaptionBadProbeBlocked",
        "bgmHumTrapBlocked",
    ],
    "scripts/run_no_material_full_editor_drill.py": [
        "run_skill_release_audit.build_report",
        "run_editor_delivery_matrix.build_report",
        "run_jianying_gui_tts_export_smoke.build_report",
        "prepare_jianying_gui_verification_pack.build_report",
        "fill_jianying_gui_proof_fields.build_report",
        "run_resolve_render_export_smoke.build_report",
        "run_no_material_final_render_quality_bundle_smoke.build_report",
        "run_no_material_whole_film_satisfaction_smoke.build_report",
        "run_no_material_one_shot_autonomy_smoke.build_report",
        "run_no_material_forward_test_smoke.build_report",
        "renderedWatchdownSmokeStatus",
        "badRenderedWatchdownTrapBlocked",
        "goodFrameSamplesNonblank",
        "goodAudioNotHumLike",
        "claimsFinalRenderedWatchdown",
        "capcutDraftAutomationSmokeStatus",
        "goodPlaintextDraftExperimentReady",
        "opaqueDraftTrapBlocked",
        "encryptedDraftDetectedNotModified",
        "directDraftExportStillUnverified",
        "toolCandidateCount",
        "cloudRenderCandidateCount",
        "cloudRenderVerified",
        "cutcliCloudRenderVerified",
        "claimsCutcliCloudRender",
        "macosNoGuiFinalExportStillUnverified",
        "requiresSeparateCloudRenderExperiment",
        "claimsFinalCapcutBackendAutomation",
        "claimsFinalCapcutDraftAutomation",
        "--apply-resolve-all",
        "apply_resolve_all",
        "releaseAuditStatus",
        "editorMatrixStatus",
        "noMaterialDrillStageStatuses",
        "noMaterialDrillStageBlockerCounts",
        "noMaterialDrillStageWarningCounts",
        "transitionSmoothnessSmokeStatus",
        "badTransitionTrapBlocked",
        "smoothImportantTransitionsHaveBridgeOrMatch",
        "claimsFinalTransitionSmoothness",
        "musicPacingSmokeStatus",
        "badMusicPacingTrapBlocked",
        "importantCutsLandOnBgmHitOrPhrase",
        "claimsFinalMusicPacing",
        "bgmMusicalitySmokeStatus",
        "goodBgmMusicalityPassed",
        "badBgmMusicalityTrapBlocked",
        "badBgmMusicalityRejectedAsHumTone",
        "goodBgmDynamicRangeDb",
        "goodBgmActiveBandCount",
        "goodBgmSingleBandDominance",
        "requiresRealBgmForFinalMusicality",
        "humanListenStillRequiredForFinalBgm",
        "claimsFinalBgmMusicality",
        "coverTitleCompositionSmokeStatus",
        "badCoverTitleTrapBlocked",
        "noDuplicateOrGhostedTitle",
        "claimsFinalCoverTitle",
        "viewerFrictionSmokeStatus",
        "badViewerFrictionTrapBlocked",
        "viewerFacingCaptionsPassed",
        "claimsFinalViewerFriction",
        "--apply-resolve-render-export",
        "toolchainOnlyNoRealFootage",
        "resolveLiveWriteReadbackIdentityAccepted",
        "resolveLiveWriteReadbackSourcePathsMatch",
        "resolveDeliveryStructureReadbackIdentityAccepted",
        "resolveDeliveryStructureReadbackSourcePathsMatch",
        "resolveRenderSettingsApplied",
        "resolveSetRenderSettingsAccepted",
        "resolveRenderStructurePrerequisiteReadbackIdentityAccepted",
        "resolveRenderStructurePrerequisiteSourcePathsMatch",
        "resolveRenderExportCompleted",
        "finalRenderQualityBundleSmokeStatus",
        "goodFinalRenderQualityBundlePassed",
        "badFinalRenderQualityBundleTrapBlocked",
        "goodFinalRenderQualityBundleReady",
        "requiresRenderReportBundle",
        "claimsDaVinciLevelWithoutBundle",
        "claimsFinalRenderQualityFromNoMaterial",
        "wholeFilmSatisfactionSmokeStatus",
        "goodWholeFilmSatisfactionPassed",
        "badWholeFilmSatisfactionTrapBlocked",
        "goodRequiredWholeFilmReportCount",
        "claimsReferenceLevelWithoutWholeFilmGate",
        "claimsWholeFilmSatisfactionFromNoMaterial",
        "oneShotAutonomySmokeStatus",
        "goodOneShotAutonomyPassed",
        "badOneShotAutonomyTrapBlocked",
        "goodRequiredOneShotReportCount",
        "requiresRawFolderToFinalChain",
        "requiresNoExtraDiagnosis",
        "requiresResolveBlueprintPreflight",
        "claimsOneShotV14FromNoMaterial",
        "claimsDaVinciLevelFirstRunFromNoMaterial",
        "forwardTestSmokeStatus",
        "goodForwardTestContractPassed",
        "badForwardTestTrapBlocked",
        "requiresKnownGoodRenderedPackage",
        "requiresMatchedBlockedProject",
        "requiresUnknownMountedRoot",
        "requiresBlockedProjectRecoveryPlan",
        "claimsCrossTripGeneralizationFromNoMaterial",
        "claimsFutureTripPerfectionFromNoMaterial",
        "--require-jianying-installed",
        "jianyingInstalledRequired",
        "jianyingVerificationPackBlockedByMissingApp",
        "jianyingMissingAppBlocksWhenRequired",
        "jianyingHandoffOnlyNotGuiProof",
        "jianyingGuiVerificationPackStatus",
        "jianyingGuiProofFillerTrapBlocked",
        "jianyingClaimsTtsOrExport",
        "directDraftAutomationReady",
        "requiresGuiForFinalCapCutExport",
        "claimsFinalRender",
        "launchesJianyingOrCapCut",
        "assumesJianyingDirectApi",
    ],
    "scripts/run_no_material_rendered_watchdown_smoke.py": [
        "ffprobe",
        "extract_frame_metrics",
        "audio_metrics",
        "goodRenderedWatchdownPassed",
        "badRenderedWatchdownTrapBlocked",
        "goodFrameSamplesNonblank",
        "goodFrameSamplesLandscape",
        "goodAudioStreamPresent",
        "goodAudioNotHumLike",
        "badBlackFrameTrapBlocked",
        "badPortraitTrapBlocked",
        "badInternalTextTrapBlocked",
        "badHumAudioTrapBlocked",
        "badFinalClaimTrapBlocked",
        "requiresRealRenderWatchdownForFinalQuality",
        "claimsFinalRenderedWatchdown",
        "usesUserFootage",
        "launchesJianyingOrCapCut",
    ],
    "scripts/audit_final_render_quality_bundle.py": [
        "render_delivery_verification.json",
        "visual_audio_style_audit",
        "final_bgm_mix_contract_audit.json",
        "rendered_subtitle_visibility_contract_audit.json",
        "rendered_title_visibility_contract_audit.json",
        "rendered_transition_proof_contract_audit.json",
        "editorial_watchdown_repair_plan",
        "whole_film_satisfaction_contract_audit.json",
        "package_integrity_audit.json",
        "finalRenderQualityBundleReady",
        "requiresActualFinalMp4",
        "outputMatchesRenderVerification",
        "allRequiredReportsPassed",
        "claimsDaVinciLevelWithoutBundle",
    ],
    "scripts/run_no_material_final_render_quality_bundle_smoke.py": [
        "audit_final_render_quality_bundle.build_report",
        "goodFinalRenderQualityBundlePassed",
        "badFinalRenderQualityBundleTrapBlocked",
        "goodFinalRenderQualityBundleReady",
        "goodAllRequiredReportsPassed",
        "goodOutputMatchesRenderVerification",
        "requiresActualFinalMp4",
        "requiresRenderReportBundle",
        "claimsDaVinciLevelWithoutBundle",
        "claimsFinalRenderQualityFromNoMaterial",
        "usesUserFootage",
        "writesResolve",
    ],
    "scripts/run_no_material_whole_film_satisfaction_smoke.py": [
        "audit_whole_film_satisfaction_contract.build_report",
        "goodWholeFilmSatisfactionPassed",
        "badWholeFilmSatisfactionTrapBlocked",
        "goodRequiredWholeFilmReportCount",
        "goodPassedWholeFilmReportCount",
        "requiresCurrentFinalOutputWatchdown",
        "requiresNoOpenUnattendedRepairRows",
        "claimsReferenceLevelWithoutWholeFilmGate",
        "claimsWholeFilmSatisfactionFromNoMaterial",
        "usesUserFootage",
        "writesResolve",
    ],
    "scripts/run_no_material_one_shot_autonomy_smoke.py": [
        "audit_one_shot_autonomy_contract.build_report",
        "goodOneShotAutonomyPassed",
        "badOneShotAutonomyTrapBlocked",
        "goodRequiredOneShotReportCount",
        "goodPassedOneShotReportCount",
        "requiresRawFolderToFinalChain",
        "requiresNoExtraDiagnosis",
        "requiresResolveBlueprintPreflight",
        "claimsOneShotV14FromNoMaterial",
        "claimsDaVinciLevelFirstRunFromNoMaterial",
        "usesUserFootage",
        "writesResolve",
    ],
    "scripts/run_no_material_forward_test_smoke.py": [
        "audit_skill_forward_test_contract.build_report",
        "goodForwardTestContractPassed",
        "badForwardTestTrapBlocked",
        "requiresKnownGoodRenderedPackage",
        "requiresMatchedBlockedProject",
        "requiresUnknownMountedRoot",
        "requiresBlockedProjectRecoveryPlan",
        "claimsCrossTripGeneralizationFromNoMaterial",
        "claimsFutureTripPerfectionFromNoMaterial",
        "writesSyntheticFixtureReportsOnly",
        "copiesSkillToTempReleaseShape",
        "usesUserFootage",
        "writesResolve",
    ],
    "scripts/run_no_material_capcut_draft_automation_smoke.py": [
        "audit_jianying_capcut_draft_automation.build_report",
        "goodPlaintextDraftExperimentReady",
        "opaqueDraftTrapBlocked",
        "plaintextDraftDetected",
        "encryptedDraftDetectedNotModified",
        "directDraftExportStillUnverified",
        "requiresGuiForFinalCapCutExport",
        "toolCandidateCount",
        "cloudRenderCandidateCount",
        "cloudRenderVerified",
        "cutcliAvailableInFixture",
        "cutcliCloudRenderVerified",
        "claimsCutcliCloudRender",
        "macosNoGuiFinalExportStillUnverified",
        "requiresSeparateCloudRenderExperiment",
        "claimsFinalCapcutBackendAutomation",
        "claimsJianyingTtsOrExport",
        "claimsFinalCapcutDraftAutomation",
        "writesSyntheticFixtureDraftsOnly",
        "decryptsDrafts",
        "launchesJianyingOrCapCut",
    ],
    "scripts/run_no_material_transition_smoothness_smoke.py": [
        "badTransitionTrapBlocked",
        "badTransitionTrapBlockerCount",
        "smoothImportantTransitionsHaveBridgeOrMatch",
        "motionAccentRarityPassed",
        "motionAccentBgmHitPassed",
        "motionAccentTitleSafePassed",
        "noBackToBackMotionEffects",
        "noTemplateEffectLanguage",
        "requiresRealFootageForFinalSmoothness",
        "claimsFinalTransitionSmoothness",
    ],
    "scripts/run_no_material_music_pacing_smoke.py": [
        "badMusicPacingTrapBlocked",
        "badMusicPacingTrapBlockerCount",
        "allRowsHaveBgmFileOrSearchBrief",
        "allRowsHaveBeatGridEvidence",
        "importantCutsLandOnBgmHitOrPhrase",
        "scenicBridgesHaveMusicBreath",
        "sourceVoiceMutedForBgmOnly",
        "noHumOrPlaceholderBgm",
        "rhythmVarietyPassed",
        "requiresRealBgmForFinalMusicPacing",
        "claimsFinalMusicPacing",
    ],
    "scripts/run_no_material_bgm_musicality_smoke.py": [
        "audit_bgm_musicality_contract.build_report",
        "goodBgmMusicalityPassed",
        "badBgmMusicalityTrapBlocked",
        "badBgmMusicalityRejectedAsHumTone",
        "goodBgmDynamicRangeDb",
        "goodBgmActiveBandCount",
        "badBgmBadIdentityTerms",
        "requiresRealBgmForFinalMusicality",
        "humanListenStillRequiredForFinalBgm",
        "claimsFinalBgmMusicality",
        "launchesJianyingOrCapCut",
        "usesUserFootage",
    ],
    "scripts/run_no_material_cover_title_composition_smoke.py": [
        "badCoverTitleTrapBlocked",
        "badCoverTitleTrapBlockerCount",
        "singleMainTitleLayer",
        "cleanDestinationTitlePassed",
        "bilingualHierarchyPassed",
        "noDuplicateOrGhostedTitle",
        "noRouteDateInternalOverlay",
        "titleSubtitleSafeZonePassed",
        "scenicEstablishingEvidencePassed",
        "titleContrastAndStrokePassed",
        "noPortraitOpeningRegression",
        "requiresRealFrameProofForFinalCoverTitle",
        "claimsFinalCoverTitle",
    ],
    "scripts/run_no_material_viewer_friction_smoke.py": [
        "badViewerFrictionTrapBlocked",
        "badViewerFrictionTrapBlockerCount",
        "viewerFacingCaptionsPassed",
        "noInternalWorkflowText",
        "noBlackSlateOpeningOrEnding",
        "noPortraitRegression",
        "bgmOnlyNoSourceVoicePassed",
        "noHumPlaceholderBgmPassed",
        "bridgeContinuityPassed",
        "subtitleDensityCuePassed",
        "endingAftertastePassed",
        "requiresRealRenderWatchdownForFinalViewerFriction",
        "claimsFinalViewerFriction",
    ],
    "scripts/audit_jianying_capcut_draft_automation.py": [
        "capcut-cli",
        "cutcli",
        "CapCutAPI",
        "CapCut-Mate-API",
        "jianying-editor-skill",
        "capcut-export",
        "pyCapCut",
        "pyJianYingDraft",
        "draft_content.json",
        "template-2.tmp",
        "encrypted_or_opaque",
        "detectsJianyingEncryptedDrafts",
        "decryptsJianyingDrafts",
        "directDraftAutomationReady",
        "directDraftExportVerified",
        "requiresGuiForFinalCapCutExport",
        "toolRegistry",
        "toolCandidateCount",
        "cloudRenderCandidateCount",
        "cloudRenderVerified",
        "cutcliCloudRenderVerified",
        "claimsCutcliCloudRender",
        "macosNoGuiFinalExportStillUnverified",
        "requiresSeparateCloudRenderExperiment",
        "claimsFinalCapcutBackendAutomation",
        "require_plaintext_template",
        "toolStateSource",
        "plaintextTemplateReady",
    ],
    "scripts/run_jianying_gui_tts_export_smoke.py": [
        "audit_jianying_capcut_state.build_report",
        "prepare_jianying_handoff_package.build_handoff",
        "audit_jianying_handoff_contract.build_report",
        "audit_jianying_tts_export_readiness.build_report",
        "readyForGuiTtsExportSmoke",
        "claimsJianyingTtsOrExport",
        "blockedByMissingApp",
        "exportCountsAsGuiProof",
        "currentAuditJsonWillBeWritten",
        "currentAuditJsonMatchesChecklist",
        "acceptedByCurrentRun",
        "launchesJianyingOrCapCut",
        "assumesJianyingDirectApi",
        "--require-installed",
    ],
    "scripts/prepare_jianying_gui_verification_pack.py": [
        "run_jianying_gui_tts_export_smoke.build_report",
        "POST_EXPORT_AUDIT_COMMANDS.sh",
        "fill_jianying_gui_proof_fields.py",
        "guiProofFillerCommandTemplate",
        "readyForGuiOperator",
        "readyForInstallThenGuiProof",
        "installedAppRequired",
        "blockedByMissingApp",
        "handoffOnlyNotGuiProof",
        "requiresRealGuiExport",
        "claimsJianyingTtsOrExport",
        "launchesJianyingOrCapCut",
        "assumesJianyingDirectApi",
        "--require-installed",
    ],
    "scripts/fill_jianying_gui_proof_fields.py": [
        "audit_jianying_tts_export_readiness.ffprobe_export",
        "state_app_identity_report",
        "handoff_input_identity_report",
        "exportFileIsPreparedInput",
        "completed_gui_proof",
        "writesCompletedProofOnlyWhenValidated",
        "rejectsSourceOrHandoffInputAsExport",
        "run_jianying_gui_tts_export_smoke.build_report",
        "--run-post-export-audit",
    ],
    "scripts/audit_jianying_handoff_contract.py": [
        "GUI smoke checklist path is package-local",
        "checklistPathMatchesLocal",
        "manifestChecklistPathMatchesLocal",
    ],
    "scripts/audit_jianying_tts_export_readiness.py": [
        "completed_gui_proof",
        "proofPathReport",
        "missingOrInvalidPathFields",
        "mismatchedHandoffFields",
        "missingExportFileForGuiOrigin",
        "appPathMatchesStateApplication",
        "postExportProofIdentity",
        "exportFileIsPreparedInput",
    ],
}

DESCRIPTION_TOKENS = [
    "unordered travel footage",
    "DaVinci",
    "SRT captions",
    "BGM cues",
    "Agent Skills-compatible",
]

VERSIONED_DOCS = ["README.md", "INSTALL.md"]


def skill_dir_from_script() -> Path:
    return Path(__file__).resolve().parents[1]


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.exists() else ""


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse_frontmatter(skill_md: Path) -> dict[str, Any]:
    text = read_text(skill_md)
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {"exists": skill_md.exists(), "valid": False, "fields": {}, "error": "missing opening frontmatter delimiter"}
    try:
        end_index = lines[1:].index("---") + 1
    except ValueError:
        return {"exists": skill_md.exists(), "valid": False, "fields": {}, "error": "missing closing frontmatter delimiter"}
    fields: dict[str, str] = {}
    extra_lines: list[str] = []
    for line in lines[1:end_index]:
        stripped = line.strip()
        if not stripped:
            continue
        if ":" not in stripped:
            extra_lines.append(stripped)
            continue
        key, value = stripped.split(":", 1)
        fields[key.strip()] = value.strip()
    allowed = {"name", "description"}
    unexpected = sorted(set(fields) - allowed)
    missing_description_tokens = [token for token in DESCRIPTION_TOKENS if token not in fields.get("description", "")]
    valid = (
        fields.get("name") == "travel-video-studio"
        and bool(fields.get("description"))
        and not unexpected
        and not extra_lines
        and not missing_description_tokens
    )
    return {
        "exists": skill_md.exists(),
        "valid": valid,
        "fields": fields,
        "unexpectedFields": unexpected,
        "extraLines": extra_lines,
        "missingDescriptionTokens": missing_description_tokens,
    }


def add_check(checks: list[dict[str, Any]], name: str, passed: bool, evidence: Any) -> None:
    checks.append({"name": name, "status": "passed" if passed else "blocked", "evidence": evidence})


def check_required_files(skill_dir: Path) -> dict[str, Any]:
    files: dict[str, Any] = {}
    missing: list[str] = []
    for key, rel in REQUIRED_FILES.items():
        path = skill_dir / rel
        exists = path.exists() and path.stat().st_size > 0
        files[key] = {"path": str(path), "exists": exists}
        if not exists:
            missing.append(rel)
    return {"files": files, "missing": missing}


def check_integration_tokens(skill_dir: Path) -> dict[str, Any]:
    results: dict[str, Any] = {}
    missing: list[str] = []
    for rel, tokens in INTEGRATION_TOKENS.items():
        text = read_text(skill_dir / rel)
        token_hits = {token: token in text for token in tokens}
        missing_tokens = [token for token, present in token_hits.items() if not present]
        results[rel] = {"tokens": token_hits, "missing": missing_tokens}
        missing.extend(f"{rel}: {token}" for token in missing_tokens)
    return {"files": results, "missing": missing}


def check_py_compile(skill_dir: Path) -> dict[str, Any]:
    scripts_dir = skill_dir / "scripts"
    errors: list[dict[str, str]] = []
    compiled = 0
    for path in sorted(scripts_dir.glob("*.py")):
        try:
            py_compile.compile(str(path), doraise=True)
            compiled += 1
        except py_compile.PyCompileError as exc:
            errors.append({"file": str(path), "error": str(exc)})
    return {"compiled": compiled, "errors": errors}


def check_expected_version(skill_dir: Path, expected_version: str | None) -> dict[str, Any]:
    if not expected_version:
        return {"skipped": True, "reason": "expected version not provided"}
    version = expected_version if expected_version.startswith("v") else f"v{expected_version}"
    release_pattern = re.compile(r"releases/download/(v\d+\.\d+\.\d+)/travel-video-studio-skill-(v\d+\.\d+\.\d+)\.zip")
    docs: dict[str, Any] = {}
    mismatches: list[dict[str, str]] = []
    missing: list[str] = []
    for rel in VERSIONED_DOCS:
        text = read_text(skill_dir / rel)
        matches = release_pattern.findall(text)
        docs[rel] = {"matches": matches}
        if f"travel-video-studio-skill-{version}.zip" not in text:
            missing.append(f"{rel}: travel-video-studio-skill-{version}.zip")
        for download_version, asset_version in matches:
            if download_version != version or asset_version != version:
                mismatches.append(
                    {
                        "file": rel,
                        "downloadVersion": download_version,
                        "assetVersion": asset_version,
                        "expectedVersion": version,
                    }
                )
    return {
        "skipped": False,
        "expectedVersion": version,
        "docs": docs,
        "missingExpectedAssetText": missing,
        "mismatches": mismatches,
    }


def load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module at {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_v012_audit(skill_dir: Path, output_dir: Path) -> dict[str, Any]:
    module = load_module(skill_dir / "scripts" / "audit_v012_baseline_regression.py", "audit_v012_baseline_regression")
    return module.build_report(skill_dir, output_dir / "v012_baseline_regression")


def run_trip_generalization_audit(skill_dir: Path, output_dir: Path) -> dict[str, Any]:
    module = load_module(skill_dir / "scripts" / "audit_trip_generalization_contract.py", "audit_trip_generalization_contract")
    args = SimpleNamespace(skill_dir=str(skill_dir), output_dir=str(output_dir / "trip_generalization"), json=True)
    return module.build_report(args)


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [
        "# Skill Release Audit",
        "",
        f"Status: `{report['status']}`",
        f"Skill: `{report['skillDir']}`",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(report["summary"], ensure_ascii=False, indent=2),
        "```",
    ]
    if report.get("blockers"):
        lines.extend(["", "## Blockers"])
        lines.extend(f"- {item}" for item in report["blockers"])
    lines.extend(["", "## Checks"])
    for check in report["checks"]:
        lines.append(f"- `{check['status']}` {check['name']}")
    lines.extend(["", "## Safety", "", "```json", json.dumps(report["safety"], ensure_ascii=False, indent=2), "```"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(skill_dir: Path, output_dir: Path, expected_version: str | None = None) -> dict[str, Any]:
    skill_dir = skill_dir.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    checks: list[dict[str, Any]] = []

    metadata = parse_frontmatter(skill_dir / "SKILL.md")
    add_check(checks, "SKILL.md frontmatter is portable and trigger-ready", bool(metadata["valid"]), metadata)

    required_files = check_required_files(skill_dir)
    add_check(checks, "Required release-gate files exist", not required_files["missing"], required_files)

    integration = check_integration_tokens(skill_dir)
    add_check(checks, "Release audit is wired into Skill, docs, and maturity checks", not integration["missing"], integration)

    compile_report = check_py_compile(skill_dir)
    add_check(checks, "All bundled Python scripts compile", not compile_report["errors"], compile_report)

    version_report = check_expected_version(skill_dir, expected_version)
    if not version_report["skipped"]:
        add_check(
            checks,
            "Versioned install docs point at the expected release asset",
            not version_report["missingExpectedAssetText"] and not version_report["mismatches"],
            version_report,
        )

    v012_report = run_v012_audit(skill_dir, output_dir)
    add_check(
        checks,
        "v0.1.2 baseline regression audit passes",
        v012_report.get("status") != "blocked",
        {"status": v012_report.get("status"), "summary": v012_report.get("summary"), "blockers": v012_report.get("blockers")},
    )

    trip_report = run_trip_generalization_audit(skill_dir, output_dir)
    add_check(
        checks,
        "Trip-generalization audit passes",
        trip_report.get("status") != "blocked",
        {"status": trip_report.get("status"), "summary": trip_report.get("summary"), "blockers": trip_report.get("blockers")},
    )

    blockers = [check["name"] for check in checks if check["status"] == "blocked"]
    status = "blocked" if blockers else "passed"
    return {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "skillDir": str(skill_dir),
        "outputDir": str(output_dir),
        "summary": {
            "passed": sum(1 for check in checks if check["status"] == "passed"),
            "blocked": len(blockers),
            "warnings": 0,
            "total": len(checks),
        },
        "checks": checks,
        "blockers": blockers,
        "warnings": [],
        "childReports": {
            "v012BaselineRegression": {
                "status": v012_report.get("status"),
                "summary": v012_report.get("summary"),
            },
            "tripGeneralization": {
                "status": trip_report.get("status"),
                "summary": trip_report.get("summary"),
            },
        },
        "safety": {
            "writesResolve": False,
            "queuesRender": False,
            "downloadsExternalAssets": False,
            "modifiesSourceFootage": False,
            "modifiesSourceDrive": False,
            "requiresNetwork": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run portable Skill-level pre-release audits.")
    parser.add_argument("--skill-dir", default=str(skill_dir_from_script()))
    parser.add_argument("--output-dir")
    parser.add_argument("--expected-version", help="Expected release tag such as v0.1.162; checks versioned README/INSTALL asset URLs when provided.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    skill_dir = Path(args.skill_dir)
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else skill_dir.expanduser().resolve() / "qa" / "skill_release_audit"
    report = build_report(skill_dir, output_dir, args.expected_version)
    write_json(output_dir / "skill_release_audit.json", report)
    write_markdown(output_dir / "skill_release_audit.md", report)
    payload = report if args.json else {"status": report["status"], "summary": report["summary"], "blockers": report["blockers"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
