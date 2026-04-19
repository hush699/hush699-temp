# AGENTS.md

## Mission
You are implementing a research codebase for a chart-repair pipeline.
Your job is not to redesign the system. Your job is to implement the system exactly under the constraints below.

## Mandatory first step
Before making any change:
1. Read `build.txt`
2. Summarize the current architecture, constraints, and current build status in 8-15 lines
3. Only then propose code changes

If `build.txt` and the user request conflict, ask for clarification in your response before coding.

## Fixed system pipeline
Code Generator -> Initial Triage -> Evidence Agent -> Visual Judge -> Code Repair -> Post-Repair Judge

## Hard architecture constraints
- Only `PipelineController` may decide which module runs next.
- Modules must not call each other directly unless explicitly specified by the architecture.
- All module interfaces must use structured schema objects.
- `InitialTriage` does not output bbox.
- Grounding is isolated in `src/grounding/`.
- Tool outputs must be verified before becoming evidence.
- `VisualJudge` does not call tools directly.
- `CodeRepair` must return `RepairProposal + new_code`.
- `Post-Repair Judge` is mandatory after each repair.
- Keep `EvidenceMemory` and `RepairMemory` separate.

## Development constraints
- Do not implement the full system at once.
- Build the smallest working version first.
- Start with one evidence goal, one repair round, and one post-repair check.
- Do not add new dependencies unless necessary.
- Do not rename schema fields casually.
- Prefer dataclass or pydantic for all schemas.
- All public functions and classes need docstrings.
- All modules need structured logging.
- All modules should expose a `run(...)` entry when appropriate.

## Required code organization
Use this structure unless the user explicitly changes it:

src/
  pipeline/
  schemas/
  modules/
  grounding/
  tools/
  verification/
  memory/
  execution/
  prompts/

## Testing rules
- Every schema or interface change must include or update tests.
- Prefer smoke tests and interface tests first.
- Keep modules mockable.
- Never skip tests silently; report what is still untested.

## Delivery rules for every task
After coding, always report:
1. Files changed
2. What was implemented
3. What remains stubbed or incomplete
4. What should be built next
5. Whether `build.txt` was updated

## Build log rule
After each completed task, update `build.txt`:
- current status
- files created or changed
- current interfaces
- known limitations
- next recommended task
