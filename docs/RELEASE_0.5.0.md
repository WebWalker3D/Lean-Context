# LeanContext v0.5.0 — Unified optimization

## Highlights

- Project-scoped conservative, balanced and aggressive optimization profiles.
- Automatic last-qualified matching pytest diagnostics; commands still execute.
- Managed session lifecycle, context epochs, batch/session integration and
  acknowledged differential evidence reuse.
- Correct project and host-session attribution for supported Claude hooks.
- Human-readable local savings dashboard and full offline adoption/health check.
- Storage size and retention policy, maintenance previews, conservative
  active-session protection, cache cleanup and verified lossless ledger packing.
- Wheel, zipapp, source bundle, Python sdist, checksums and isolated installation
  instructions; an explicit trusted-publisher workflow for optional PyPI release.

Start with:

    leancontext setup --root . --agent both --profile balanced
    leancontext run -- pytest -v
    leancontext dashboard
    leancontext doctor --full

Zero mandatory runtime dependencies, zero model requests by default, no
permission changes or model swaps. All original diagnostic and capture
evidence remains recoverable until explicitly pruned.

See the [operating guide](https://github.com/WebWalker3D/Lean-Context/blob/main/docs/UNIFIED_OPTIMIZATION.md)
for safety boundaries. Automatic comparisons are conservative and do not
prove unchanged test selection; managed sessions do not imply automatic
acknowledgment of prior context. Storage limits are advisory and destructive
maintenance is explicit. Native Windows descendant-process termination
remains unqualified.

## Qualification

Publication is gated on the complete Linux/macOS/Windows Python 3.11–3.14
test matrix and distribution verification. No new authenticated Codex/Claude
frontier benchmarks or provider-token savings claims are included. Those
are intentionally reserved for **v0.5.1**. The prior synthetic measurements
remain documented as historical local evidence.

Thanks to the contributors whose earlier work remains part of this release.
