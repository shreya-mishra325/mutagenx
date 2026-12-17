# Architectural decision records

These records explain the architectural choices visible in MutagenX `0.1.0a1`.

| Record | Subject | Evidence |
| --- | --- | --- |
| [0001](0001-immutable-traces.md) | Immutable traces | Value types and editing methods |
| [0002](0002-ordered-dependency-graphs.md) | Ordered dependency graphs | Recorded edge constraints and deletion |
| [0003](0003-metamorphic-verification.md) | Metamorphic verification | Detector relations and outcomes |
| [0004](0004-dependency-aware-reduction.md) | Dependency-aware reduction | Paired regeneration and greedy search |
| [0005](0005-deterministic-core.md) | Deterministic core | Built-in generation and evaluation order |

## Provenance

Records 0001–0005 are retrospective. The initial repository commit `0284619` contains the implementation, [design notes](../../DESIGN.md) and [audit](../../AUDIT.md). The [project overview](../../README.md) also describes the implemented design. These sources establish behavior and some intent. They do not establish a historical comparison of alternatives or a formal approval process.

Each record identifies its evidence. The alternatives and reconstructed rationale are present-day analysis. No performance comparison is implied.

## Adding a record

Use the next four-digit number and a short descriptive filename. State the status, context, decision, alternatives, rationale, consequences and implementation references. Identify proposals explicitly. When replacing a decision, link the new record and mark the earlier one as superseded so its original reasoning remains available. Update this index.
