# Decision log

Every decision that shapes the system: what was decided, why, and what else was considered. Larger decisions also
have an architecture decision record in `docs/decisions/`. Other documents cite decisions by ID (D01…).

**Status values**

| Status | Meaning |
| --- | --- |
| Accepted | Agreed by the business owner and in use |
| Provisional | In use; to be re-confirmed before the locked test set is scored |
| Proposed | Waiting for sign-off |
| Deferred | Decided later, at the point stated |
| Assumption | A placeholder value with no real figure behind it; tested by sensitivity experiments, not trusted |

## A. Business problem (Phase 0)

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D01 | **Goal:** choose who receives the incentive so that incremental profit at a fixed budget is highest | Only persuadables earn money; sure things, lost causes and do-not-disturbs cost money if contacted | Maximise response rate (pays for sure things); treat everyone (no targeting) | Proposed |
| D02 | **Dataset order:** Hillstrom first, then Criteo | Hillstrom is small and readable, so the method can be checked by eye; Criteo tests scale | Criteo straight away | Proposed |
| D03 | **Economics:** cost per contact, margin per conversion, budget N | The value matrix needs real numbers | — | Open (`configs/economics.yaml`) |
| D04 | **Outcome:** conversion, with visit reported alongside | Conversion drives profit; visit is a denser signal | Visit only | Proposed |
| D05 | **Treatments:** single treatment first; multi-treatment MILP as a stretch goal | Keeps the first pass simple | Multi-treatment from the start | Proposed |
| D06 | **Permanent control group:** 5% of the base, size checked by a power calculation in Phase 10 | Real lift has to be measurable every campaign | No control group (lift can't be measured) | Proposed |
