## Per-pair results

| Host | Workload | Rep | Order | Pass B/T | Total tokens B → T (Δ%) | Uncached input B → T (Δ%) | Output B → T | Tool calls B → T | LC calls (recall) | Wall s B → T |
|---|---|---|---|---|---|---|---|---|---|---|
| claude | debug | 1 | T→B | ✔/✔ | 209,593 → 183,231 (-12.6%) | 14 → 12 (-14.3%) | 2,599 → 2,464 | 6 → 5 | 2 (1) | 26.5 → 26.5 |
| claude | debug | 2 | T→B | ✔/✔ | 159,015 → 251,720 (+58.3%) | 12 → 16 (+33.3%) | 1,962 → 2,895 | 5 → 7 | 1 (0) | 20.9 → 30.0 |
| claude | explore | 1 | T→B | ✔/✔ | 857,680 → 708,149 (-17.4%) | 30 → 25 (-16.7%) | 15,356 → 13,650 | 15 → 13 | 2 (0) | 123.3 → 108.4 |
| claude | explore | 2 | excluded: provider_usage_limit_429 | | | | | | | |
| claude | implement | 1 | T→B | ✔/✔ | 692,392 → 493,431 (-28.7%) | 27 → 21 (-22.2%) | 20,088 → 20,035 | 13 → 12 | 2 (0) | 163.2 → 159.2 |
| claude | implement | 2 | excluded: provider_usage_limit_429 | | | | | | | |
| codex | debug | 1 | T→B | ✔/✔ | 186,185 → 310,643 (+66.8%) | 24,823 → 56,995 (+129.6%) | 850 → 1,488 | 9 → 28 | 23 (1) | 25.8 → 43.4 |
| codex | debug | 2 | T→B | ✔/✔ | 143,320 → 235,327 (+64.2%) | 20,864 → 31,556 (+51.2%) | 728 → 1,147 | 8 → 19 | 16 (1) | 24.3 → 35.2 |
| codex | explore | 1 | T→B | ✔/✔ | 344,597 → 348,930 (+1.3%) | 29,996 → 35,432 (+18.1%) | 5,609 → 6,042 | 14 → 18 | 7 (0) | 124.9 → 136.1 |
| codex | explore | 2 | B→T | ✔/✔ | 348,881 → 453,430 (+30.0%) | 33,875 → 39,669 (+17.1%) | 7,806 → 6,465 | 15 → 35 | 25 (0) | 170.4 → 153.4 |
| codex | implement | 1 | T→B | ✔/✔ | 290,110 → 426,765 (+47.1%) | 41,960 → 35,168 (-16.2%) | 9,942 → 9,901 | 15 → 31 | 22 (0) | 213.4 → 215.4 |
| codex | implement | 2 | B→T | ✔/✔ | 355,383 → 555,055 (+56.2%) | 28,770 → 46,034 (+60.0%) | 11,093 → 11,357 | 15 → 41 | 29 (0) | 241.8 → 251.8 |

## Per-workload comparison (valid pairs, summed over repetitions)

| Host | Workload | Pairs | Pass B/T | Total tokens B → T (Δ%) | Excl. cache reads B → T (Δ%) | Tool calls Δ% | Wall Δ% |
|---|---|---|---|---|---|---|---|
| claude | debug | 2 | 2/2 | 368,608 → 434,951 (+18.0%) | 46,586 → 62,098 (+33.3%) | +9.1% | +19.2% |
| claude | explore | 1 | 1/1 | 857,680 → 708,149 (-17.4%) | 69,272 → 73,726 (+6.4%) | -13.3% | -12.1% |
| claude | implement | 1 | 1/1 | 692,392 → 493,431 (-28.7%) | 71,063 → 68,152 (-4.1%) | -7.7% | -2.5% |
| codex | debug | 2 | 2/2 | 329,505 → 545,970 (+65.7%) | 47,265 → 91,186 (+92.9%) | +176.5% | +57.1% |
| codex | explore | 2 | 2/2 | 693,478 → 802,360 (+15.7%) | 77,286 → 87,608 (+13.4%) | +82.8% | -1.9% |
| codex | implement | 2 | 2/2 | 645,493 → 981,820 (+52.1%) | 91,765 → 102,460 (+11.7%) | +140.0% | +2.6% |

## Per-host aggregates (sums over valid pairs of each arm)

### claude

| Metric | Baseline | Treatment | Change |
|---|---|---|---|
| Trials passed | 4/4 | 4/4 | |
| input_tokens | 1,878,675 | 1,597,487 | -15.0% |
| uncached_input_tokens | 83 | 74 | -10.8% |
| cached_input_tokens | 1,731,759 | 1,432,555 | -17.3% |
| cache_creation_input_tokens | 146,833 | 164,858 | +12.3% |
| output_tokens | 40,005 | 39,044 | -2.4% |
| reasoning_output_tokens | 6,914 | 7,167 | +3.7% |
| total_tokens | 1,918,680 | 1,636,531 | -14.7% |
| non_cache_read_tokens | 186,921 | 203,976 | +9.1% |
| total tokens per correct solution | 479,670 | 409,133 | |
| uncached input + output per correct solution | 10,022 | 9,780 | |
| tool calls | 39 | 37 | -5.1% |
| wall seconds | 334.0 | 324.1 | -3.0% |
| trials using LeanContext | 0 | 4 | |
| LeanContext calls | 0 | 7 | |
| median per-pair total-token change | | | -15.0% |
| median per-pair change excluding cache reads | | | +10.1% |
| trials blocked by provider usage limit (excluded with their pair) | | | 4 |
| pairs where treatment used fewer total tokens | | | 3/4 |

LeanContext local ledger (claude treatment, payload bytes, not provider tokens): 7 events; captured 60,899 B → emitted 13,808 B; gross avoided 47,091 B; recovery 1 calls / 399 B; net avoided 46,692 B; automatic diagnostic baselines 0; deduplicated evidence 0; source-context captures 0 (net 0 B).

### codex

| Metric | Baseline | Treatment | Change |
|---|---|---|---|
| Trials passed | 6/6 | 6/6 | |
| input_tokens | 1,632,448 | 2,293,750 | +40.5% |
| uncached_input_tokens | 180,288 | 244,854 | +35.8% |
| cached_input_tokens | 1,452,160 | 2,048,896 | +41.1% |
| cache_creation_input_tokens | 0 | 0 | unknown |
| output_tokens | 36,028 | 36,400 | +1.0% |
| reasoning_output_tokens | 5,032 | 5,781 | +14.9% |
| total_tokens | 1,668,476 | 2,330,150 | +39.7% |
| non_cache_read_tokens | 216,316 | 281,254 | +30.0% |
| total tokens per correct solution | 278,079 | 388,358 | |
| uncached input + output per correct solution | 36,053 | 46,876 | |
| tool calls | 76 | 172 | +126.3% |
| wall seconds | 800.5 | 835.4 | +4.4% |
| trials using LeanContext | 0 | 6 | |
| LeanContext calls | 0 | 122 | |
| median per-pair total-token change | | | +51.7% |
| median per-pair change excluding cache reads | | | +30.2% |
| trials blocked by provider usage limit (excluded with their pair) | | | 0 |
| pairs where treatment used fewer total tokens | | | 0/6 |

LeanContext local ledger (codex treatment, payload bytes, not provider tokens): 85 events; captured 73,044 B → emitted 24,662 B; gross avoided 48,382 B; recovery 2 calls / 33,742 B; net avoided 14,640 B; automatic diagnostic baselines 0; deduplicated evidence 0; source-context captures 72 (net 0 B).

