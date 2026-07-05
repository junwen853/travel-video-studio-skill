# CapCut/Jianying Draft Automation Notes

Use this reference when the user asks whether Jianying/CapCut can be automated without Computer Use.

## Evidence

- `capcut-cli`: https://github.com/renezander030/capcut-cli
  - Unofficial CLI/library for local CapCut/JianYing draft stores.
  - Reads/writes local draft JSON and exposes commands such as `info`, `lint`, `add-video`, `add-audio`, `import-srt`, `compile`, `diagnose`, and `decrypt`.
  - Its docs say CapCut/JianYing projects are local JSON, but newer versions may use multiple timeline files such as `draft_content.json`, `draft_info.json`, `draft_meta_info.json`, and `template-2.tmp`.
  - Its JianYing encryption policy is detect-only: JianYing 6.0+ encrypted `draft_content.json` should be detected and explained, not decrypted by default.
- `pyCapCut`: https://github.com/GuanYixuan/pyCapCut
  - Python package for generating CapCut drafts, adding local video/audio/text, importing SRT, and adding transitions/effects.
  - The README states Linux/macOS can install and generate drafts, but generated drafts still need Windows CapCut for export.
- `pyJianYingDraft`: https://github.com/GuanYixuan/pyJianYingDraft
  - Python package for Jianying draft generation and template editing.
  - The README warns Jianying 6+ `draft_content.json` is usually no longer plaintext JSON; default template loading supports plaintext, with an optional fallback loader for users who legally have one.
  - The README says macOS/Linux support draft generation and template mode, but automatic export is Windows-only and limited by Jianying version.
- `JianyingDraft.PY`: https://github.com/notinmood/JianyingDraft.PY
  - Python implementation for generating Jianying drafts from media/resource files.
  - Treat as an additional local draft-generation candidate; it is not proof of no-GUI final export on macOS.
- `CapCutAPI`: https://github.com/tamedpanda/CapCutAPI
  - Community HTTP/API-style project that can inform a backend draft-generation experiment.
  - Treat it as a candidate source, not proof of local app export.
- `capcut-mcp-back`: https://github.com/MigueDuque/capcut-mcp-back
  - REST API backend candidate for CapCut draft creation, media tracks, text overlays, effects, and keyframes.
  - Treat as a backend/draft experiment candidate; require local output proof before using it in a delivery chain.
- `CapCut-Mate-API`: https://github.com/SamuraiAIOSS/CapCut-Mate-API
  - Community project oriented around CapCut API/cloud-render style workflows.
  - Treat it as a separate cloud/API render experiment requiring credentials, output MP4 evidence, and normal render QA.
- `jianying-editor-skill`: https://github.com/JGP-Tech/jianying-editor-skill
  - Agent skill/reference for Jianying draft automation patterns.
  - Treat platform/version-specific export claims as unverified until proven on the current machine.
- `capcut-export`: https://github.com/cooperka/capcut-export
  - Draft media inspection/extraction style utility.
  - Useful for handoff/debugging, not a final-render backend.

## Skill Policy

- Prefer DaVinci Resolve for fully automated finishing and final export.
- Treat CapCut/Jianying local draft automation as an experimental non-GUI preparation path, not a proven final-render path.
- Run `scripts/audit_jianying_capcut_draft_automation.py` before trying local draft automation.
- Only consider local draft automation ready when a compatible tool is available and either a draft root exists for new draft creation or at least one plaintext draft timeline is readable.
- Require `toolCandidateCount`, `cloudRenderCandidateCount`, `macosNoGuiFinalExportStillUnverified=true`, `requiresSeparateCloudRenderExperiment=true`, and `claimsFinalCapcutBackendAutomation=false` when judging whether GitHub/community tools changed the CapCut/Jianying path.
- Treat cloud/API render candidates as a separate experiment: credentials must be approved, the export must be ffprobe-readable, and the normal rendered-watchdown/client QA chain must pass before it can compete with DaVinci Resolve.
- Use `--require-plaintext-template` before modifying or learning from an existing draft/template; opaque Jianying 6+ draft files are not acceptable template evidence.
- Run `scripts/run_no_material_capcut_draft_automation_smoke.py` after changing draft automation logic; it must prove `goodPlaintextDraftExperimentReady=true`, `opaqueDraftTrapBlocked=true`, `encryptedDraftDetectedNotModified=true`, `directDraftExportStillUnverified=true`, and `claimsFinalCapcutDraftAutomation=false`.
- Never blindly modify encrypted/opaque Jianying drafts. Detect and report them.
- Never claim Jianying/CapCut in-app TTS or final export from draft JSON evidence alone. A final claim still needs real app/export proof and normal video QA.
