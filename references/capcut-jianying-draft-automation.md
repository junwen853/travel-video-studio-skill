# CapCut/Jianying Draft Automation Notes

Use this reference when the user asks whether Jianying/CapCut can be automated without Computer Use.

## Evidence

- `capcut-cli`: https://github.com/renezander030/capcut-cli
  - Unofficial CLI/library for local CapCut/JianYing draft stores.
  - Reads/writes local draft JSON and exposes commands such as `info`, `lint`, `add-video`, `add-audio`, `import-srt`, `compile`, `diagnose`, and `decrypt`.
  - Current package metadata exposes the local command aliases `capcut` and `capcut-cli`; detect both before claiming local draft tooling is installed.
  - Its docs say CapCut/JianYing projects are local JSON, but newer versions may use multiple timeline files such as `draft_content.json`, `draft_info.json`, `draft_meta_info.json`, and `template-2.tmp`.
  - Its JianYing encryption policy is detect-only: JianYing 6.0+ encrypted `draft_content.json` should be detected and explained, not decrypted by default.
- `cutcli` cookbook: https://github.com/xuliang2024/cutcli-cookbook
  - Cookbook, examples, prompts, and docs for a CapCut/Jianying draft CLI aimed at Cursor, Claude Code, ChatGPT, and MCP agents.
  - The local path creates editable CapCut/Jianying draft folders for the desktop app to open; this is draft-prep proof, not final-render proof.
  - The cookbook documents a `cutcli cloud render` path that uploads a draft and submits it to a cloud renderer. Treat that as a separate credentialed cloud-render experiment requiring API-key approval, returned job/result evidence, ffprobe-readable MP4, and normal render QA before it can compete with DaVinci Resolve.
- `pyCapCut`: https://github.com/GuanYixuan/pyCapCut
  - Python package for generating CapCut drafts, adding local video/audio/text, importing SRT, and adding transitions/effects.
  - The README states Linux/macOS can install and generate drafts, but generated drafts still need Windows CapCut for export.
- `pyJianYingDraft`: https://github.com/GuanYixuan/pyJianYingDraft
  - Python package for Jianying draft generation and template editing.
  - The README warns Jianying 6+ `draft_content.json` is usually no longer plaintext JSON; default template loading supports plaintext, with an optional fallback loader for users who legally have one.
  - The README says macOS/Linux support draft generation and template mode, but automatic export is Windows-only and limited by Jianying version.
  - `0.3.0` is the pinned primary engine for this Skill's native Jianying draft builder.
- `JianyingDraft.PY`: https://github.com/notinmood/JianyingDraft.PY
  - Python implementation for generating Jianying drafts from media/resource files.
  - Treat as an additional local draft-generation candidate; it is not proof of no-GUI final export on macOS.
- `CapCutAPI`: https://github.com/tamedpanda/CapCutAPI
  - Community HTTP/API-style project that can inform a backend draft-generation experiment.
  - Treat it as a candidate source, not proof of local app export.
- `capcut-mcp-back`: https://github.com/MigueDuque/capcut-mcp-back
  - REST API backend candidate for CapCut draft creation, media tracks, text overlays, effects, and keyframes.
  - Treat as a backend/draft experiment candidate; require local output proof before using it in a delivery chain.
- `capcut-mcp-api`: https://github.com/Capsnow467/capcut-mcp-api
  - FastAPI/n8n-oriented CapCut MCP API candidate.
  - Treat as backend draft tooling until a real exported MP4 is audited.
- `capcut-mcp`: https://github.com/fancyboi999/capcut-mcp
  - MCP server candidate for LLM-driven CapCut draft operations.
  - Treat it as a draft/tooling experiment; it is not proof of final app export.
- `cli-anything-capcut`: https://github.com/juliang8507/cli-anything-capcut
  - CapCut/Jianying draft scripting CLI and Claude Code skill candidate built around pyCapCut-style workflows.
  - Treat it as an agent integration candidate; it does not remove the need for app/cloud export proof.
- `capcut-ai-editor`: https://github.com/mrbuslov/capcut-ai-editor
  - MCP-style CapCut project exporter aimed at talking-head automation, subtitle work, and draft handoff.
  - Treat its workflow assumptions as format evidence only; long-form travel delivery still needs normal source, BGM, title, transition, and render QA.
- `capcut-mcp-server-extended`: https://github.com/MigueDuque/capcut-mcp-server-extended
  - Extended MCP server candidate for CapCut tools, presets, and parameterized workflows.
  - Require local draft compatibility proof and ffprobe-readable exported output before delivery use.
- `capcut-draft-info-mcp`: https://github.com/Morfeu333/capcut-mcp
  - MCP server candidate for editing CapCut `draft_info.json` with typed tools, backups, and app-guard behavior.
  - Useful only for compatible plaintext draft experiments; it is not final-render proof.
- `Jianying-CapCut2XML`: https://github.com/Ersiter/Jianying-CapCut2XML
  - Draft-to-FCP7-XML converter candidate for moving Jianying/CapCut draft information toward DaVinci Resolve.
  - Treat it as a handoff bridge to the reliable Resolve path, not as CapCut final export.
- `capcut-project-exporter`: https://github.com/yanghoxom/capcut-project-exporter
  - Windows GUI batch-export helper for CapCut draft segments.
  - Not a macOS no-GUI local export path; use only as platform-specific evidence.
- `CapCut-Mate-API`: https://github.com/SamuraiAIOSS/CapCut-Mate-API
  - Community project oriented around CapCut API/cloud-render style workflows.
  - Treat it as a separate cloud/API render experiment requiring credentials, output MP4 evidence, and normal render QA.
- `CapCutAPI-YYZC`: https://github.com/luhailiang98/CapCutAPI-YYZC
  - FastAPI cloud/API editing candidate with async export claims.
  - Treat it as a credentialed cloud experiment; do not mix it into the local no-GUI CapCut proof path without exported MP4 evidence.
- `jianying-editor-skill`: https://github.com/JGP-Tech/jianying-editor-skill
  - Agent skill/reference for Jianying draft automation patterns.
  - Treat platform/version-specific export claims as unverified until proven on the current machine.
- `capcut-export`: https://github.com/cooperka/capcut-export
  - Draft media inspection/extraction style utility.
  - Useful for handoff/debugging, not a final-render backend.

## Verified macOS Native Roundtrip

The current verified path separates backend work from the unavoidable desktop-app boundary:

1. `audit_jianying_resource_entitlements.py` resolves requested native resources through `pyJianYingDraft==0.3.0` metadata and reads Jianying's local `Cache/ressdk_db/*/rp.db` databases in SQLite read-only mode to classify cached TTS voices.
2. `build_jianying_native_draft.py` creates a new project with copied media, native transitions/effects/filters, BGM, and viewer SRT. It adds the macOS compatibility files expected by the current desktop app and never mutates source media or an opaque existing project.
3. The Jianying desktop app opens and saves that project; the app may then replace plaintext timeline data with opaque/encrypted data and generate cover, backup, timeline, and attachment files. Those current, post-build files are required app-roundtrip signals.
4. If `tts.enabled=true`, use either exact in-app TTS or the prepared Jianying SAMI path. `generate_jianying_sami_tts.py` discovers the current machine's Jianying User Data, requires an exact speaker ID, forbids fallback voices, ffprobes every result, and binds the audio manifest to the current SRT hash. `build_jianying_native_draft.py` rejects stale SRT, wrong voice, missing files, row-count mismatch, source-audio overlap, and a missing real TTS track.
5. `record_jianying_gui_proof.py` records proof only after all expected audio files exist, the exact voice is identified, timeline playback has reached an observed timecode, and the human-listen decision is explicit. Prepared SAMI audio is generation proof, not playback or taste proof.
6. The app exports locally. Proof is accepted only when ffprobe reads both video and audio streams from the exported file.
7. `audit_jianying_native_draft.py --require-app-roundtrip --require-export` ties the build, current project, and export readback together. Add `--require-tts-generated` only when the specification explicitly enables TTS.

This was live-verified on macOS with `/Applications/VideoFusion-macOS.app` version `11.0.12922` and `pyJianYingDraft==0.3.0`. It proves a practical backend-generated Jianying draft plus app TTS/export workflow on that installation. It does not prove a stable no-GUI macOS export API, portability of old proof to another machine, human approval of the selected voice/music, or final travel-film taste.

Use `--media-mode copy` for the reliable desktop roundtrip. Keep free-delivery mode on unless the current account's entitlement is known: the builder blocks VIP native assets by default, and the entitlement audit blocks a VIP preferred voice. The `--allow-vip-assets` and `tts.allowVipVoice=true` overrides are explicit paid-account decisions, never automatic fallbacks.

Subtitle presence alone must not create narration. BGM-only work leaves `tts.enabled` false and exports viewer TXT/SRT only. Spoken narration is opt-in and still requires a human listen gate after playback.

## Skill Policy

- Prefer DaVinci Resolve for generic fully unattended finishing and on machines that have not passed current Jianying roundtrip proof.
- When the user explicitly requests Jianying and the current app, entitlement, native-draft, TTS/playback, and export gates pass, use Jianying as the native-effects/TTS finishing path while keeping only the app-only boundary in GUI control.
- Treat local draft generation as verified preparation, but do not call it no-GUI final export on macOS.
- Treat MCP/HTTP projects as automation surfaces that may create or modify drafts; do not treat them as local macOS export proof until a current exported MP4 is audited.
- Run `scripts/audit_jianying_capcut_draft_automation.py` before trying local draft automation.
- On a new machine, run `scripts/prepare_capcut_jianying_tooling_bootstrap.py` before installing community tools. It prepares an isolated npm prefix, Python venv path, throwaway draft root, pinned install commands, and post-install proof commands without running downloads or installs. The v0.1.199 release pins `capcut-cli@0.13.2`, `pyCapCut==0.0.3`, `pyJianYingDraft==0.3.0`, and `websockets==15.0.1`; refresh these pins from primary package registries in a later release instead of silently using an unknown version.
- For a practical homeward airport chain, read `references/homeward-flight-pov-style.md` and start from `examples/jianying-homeward-pov-edit-spec.example.json`. `build_jianying_native_draft.py` enforces its BGM-only source mute, disabled TTS, viewer subtitle, single clean-title, motion-share, spacing, movement, BGM-hit, title-safety, duration, and landing-hold policy before writing the draft.
- Keep `--include-common-draft-roots` opt-in. The default bootstrap must not scan or modify real user drafts, and `realDraftModificationAllowed` must stay false.
- Only consider local draft automation ready when a compatible tool is available and either a draft root exists for new draft creation or at least one plaintext draft timeline is readable.
- Require `toolCandidateCount`, `cloudRenderCandidateCount`, `cloudRenderVerified=false`, `cutcliCloudRenderVerified=false`, `claimsCutcliCloudRender=false`, `macosNoGuiFinalExportStillUnverified=true`, `requiresSeparateCloudRenderExperiment=true`, and `claimsFinalCapcutBackendAutomation=false` when judging whether GitHub/community tools changed the CapCut/Jianying path.
- Treat cloud/API render candidates as a separate experiment: credentials must be approved, the export must be ffprobe-readable, and the normal rendered-watchdown/client QA chain must pass before it can compete with DaVinci Resolve.
- Use `--require-plaintext-template` before modifying or learning from an existing draft/template; opaque Jianying 6+ draft files are not acceptable template evidence.
- Run `scripts/run_no_material_capcut_draft_automation_smoke.py` after changing draft automation logic; it must prove `goodPlaintextDraftExperimentReady=true`, `opaqueDraftTrapBlocked=true`, `encryptedDraftDetectedNotModified=true`, `directDraftExportStillUnverified=true`, and `claimsFinalCapcutDraftAutomation=false`.
- Run `scripts/run_no_material_capcut_tooling_bootstrap_smoke.py` after changing install/probe/bootstrap behavior; it must prove `toolingBootstrapReady=true`, `safeThrowawayExperimentReady=true`, `missingToolTrapBlocked=true`, `temporaryInstallPlanPrepared=true`, `postInstallProofCommandsPrepared=true`, `downloadOrInstallRan=false`, `realDraftModificationAllowed=false`, and `requiresDaVinciDefaultFinish=true`.
- Run `scripts/run_no_material_jianying_native_roundtrip_smoke.py` after changing native draft, entitlement, TTS, or export proof behavior; it must additionally prove `preparedJianyingSamiTtsAccepted`, `preparedTtsStaleSrtTrapBlocked`, `preparedTtsWrongVoiceTrapBlocked`, `preparedTtsFallbackVoiceForbidden`, `preparedTtsDoesNotClaimPlaybackBeforeProof`, and `preparedTtsPlaybackAndListenVerified`.
- Never blindly modify encrypted/opaque Jianying drafts. Detect and report them.
- Never claim Jianying/CapCut in-app TTS or final export from draft JSON evidence alone. A final claim still needs real app/export proof and normal video QA.
