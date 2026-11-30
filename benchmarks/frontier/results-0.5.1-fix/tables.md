## Per-pair results

| Host | Workload | Rep | Order | Pass B/T | Total tokens B → T (Δ%) | Uncached input B → T (Δ%) | Output B → T | Tool calls B → T | LC calls (recall) | Wall s B → T |
|---|---|---|---|---|---|---|---|---|---|---|
| claude | debug | 1 | B→T | ✔/✔ | 187,112 → 240,508 (+28.5%) | 14 → 16 (+14.3%) | 2,307 → 2,464 | 6 → 7 | 1 (0) | 24.5 → 26.4 |
| claude | debug | 2 | T→B | ✔/✔ | 209,236 → 220,742 (+5.5%) | 16 → 14 (-12.5%) | 2,288 → 2,515 | 7 → 7 | 1 (0) | 24.8 → 25.8 |
| codex | debug | 1 | T→B | ✔/✔ | 142,379 → 177,959 (+25.0%) | 43,174 → 24,442 (-43.4%) | 773 → 941 | 8 → 8 | 2 (0) | 29.7 → 31.8 |
| codex | debug | 2 | T→B | ✔/✔ | 140,416 → 136,125 (-3.1%) | 38,891 → 19,234 (-50.5%) | 789 → 795 | 8 → 9 | 1 (0) | 26.8 → 26.8 |

## Per-workload comparison (valid pairs, summed over repetitions)

| Host | Workload | Pairs | Pass B/T | Total tokens B → T (Δ%) | Excl. cache reads B → T (Δ%) | Tool calls Δ% | Wall Δ% |
|---|---|---|---|---|---|---|---|
| claude | debug | 2 | 2/2 | 396,348 → 461,250 (+16.4%) | 41,290 → 55,947 (+35.5%) | +7.7% | +5.9% |
| codex | debug | 2 | 2/2 | 282,795 → 314,084 (+11.1%) | 83,627 → 45,412 (-45.7%) | +6.2% | +3.9% |

## Per-host aggregates (sums over valid pairs of each arm)

### claude

| Metric | Baseline | Treatment | Change |
|---|---|---|---|
| Trials passed | 2/2 | 2/2 | |
| input_tokens | 391,753 | 456,271 | +16.5% |
| uncached_input_tokens | 30 | 30 | +0.0% |
| cached_input_tokens | 355,058 | 405,303 | +14.2% |
| cache_creation_input_tokens | 36,665 | 50,938 | +38.9% |
| output_tokens | 4,595 | 4,979 | +8.4% |
| reasoning_output_tokens | 493 | 779 | +58.0% |
| total_tokens | 396,348 | 461,250 | +16.4% |
| non_cache_read_tokens | 41,290 | 55,947 | +35.5% |
| total tokens per correct solution | 198,174 | 230,625 | |
| uncached input + output per correct solution | 2,312 | 2,504 | |
| tool calls | 13 | 14 | +7.7% |
| wall seconds | 49.3 | 52.2 | +5.9% |
| trials using LeanContext | 0 | 2 | |
| LeanContext calls | 0 | 2 | |
| median per-pair total-token change | | | +17.0% |
| median per-pair change excluding cache reads | | | +36.4% |
| trials blocked by provider usage limit (excluded with their pair) | | | 0 |
| pairs where treatment used fewer total tokens | | | 0/2 |

LeanContext local ledger (claude treatment, payload bytes, not provider tokens): 2 events; captured 58,528 B → emitted 43,460 B; gross avoided 15,068 B; recovery 0 calls / 0 B; net avoided 15,068 B; automatic diagnostic baselines 0; deduplicated evidence 0; source-context captures 0 (net 0 B).

### codex

| Metric | Baseline | Treatment | Change |
|---|---|---|---|
| Trials passed | 2/2 | 2/2 | |
| input_tokens | 281,233 | 312,348 | +11.1% |
| uncached_input_tokens | 82,065 | 43,676 | -46.8% |
| cached_input_tokens | 199,168 | 268,672 | +34.9% |
| cache_creation_input_tokens | 0 | 0 | unknown |
| output_tokens | 1,562 | 1,736 | +11.1% |
| reasoning_output_tokens | 0 | 64 | unknown |
| total_tokens | 282,795 | 314,084 | +11.1% |
| non_cache_read_tokens | 83,627 | 45,412 | -45.7% |
| total tokens per correct solution | 141,398 | 157,042 | |
| uncached input + output per correct solution | 41,814 | 22,706 | |
| tool calls | 16 | 17 | +6.2% |
| wall seconds | 56.4 | 58.6 | +3.9% |
| trials using LeanContext | 0 | 2 | |
| LeanContext calls | 0 | 3 | |
| median per-pair total-token change | | | +10.9% |
| median per-pair change excluding cache reads | | | -45.9% |
| trials blocked by provider usage limit (excluded with their pair) | | | 0 |
| pairs where treatment used fewer total tokens | | | 1/2 |

LeanContext local ledger (codex treatment, payload bytes, not provider tokens): 3 events; captured 61,880 B → emitted 44,758 B; gross avoided 17,122 B; recovery 0 calls / 0 B; net avoided 17,122 B; automatic diagnostic baselines 0; deduplicated evidence 0; source-context captures 0 (net 0 B).

