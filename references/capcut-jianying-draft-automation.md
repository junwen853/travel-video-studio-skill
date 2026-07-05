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

## Skill Policy

- Prefer DaVinci Resolve for fully automated finishing and final export.
- Treat CapCut/Jianying local draft automation as an experimental non-GUI preparation path, not a proven final-render path.
- Run `scripts/audit_jianying_capcut_draft_automation.py` before trying local draft automation.
- Only consider local draft automation ready when a compatible tool is available and either a draft root exists for new draft creation or at least one plaintext draft timeline is readable.
- Use `--require-plaintext-template` before modifying or learning from an existing draft/template; opaque Jianying 6+ draft files are not acceptable template evidence.
- Run `scripts/run_no_material_capcut_draft_automation_smoke.py` after changing draft automation logic; it must prove `goodPlaintextDraftExperimentReady=true`, `opaqueDraftTrapBlocked=true`, `encryptedDraftDetectedNotModified=true`, `directDraftExportStillUnverified=true`, and `claimsFinalCapcutDraftAutomation=false`.
- Never blindly modify encrypted/opaque Jianying drafts. Detect and report them.
- Never claim Jianying/CapCut in-app TTS or final export from draft JSON evidence alone. A final claim still needs real app/export proof and normal video QA.
