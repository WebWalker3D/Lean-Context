## Per-pair results

| Host | Workload | Rep | Order | Pass B/T | Total tokens B → T (Δ%) | Uncached input B → T (Δ%) | Output B → T | Tool calls B → T | LC calls (recall) | Wall s B → T |
|---|---|---|---|---|---|---|---|---|---|---|
| claude | debug | 1 | T→B | ✔/✔ | 213,622 → 204,035 (-4.5%) | 14 → 13 (-7.1%) | 2,827 → 2,797 | 7 → 12 | 1 (0) | 28.7 → 27.1 |
| claude | debug | 2 | T→B | ✔/✔ | 186,522 → 281,263 (+50.8%) | 14 → 19 (+35.7%) | 2,222 → 2,883 | 6 → 9 | 1 (0) | 23.4 → 29.9 |
| claude | explore | 1 | T→B | ✔/✔ | 516,980 → 511,482 (-1.1%) | 25 → 21 (-16.0%) | 11,525 → 10,757 | 13 → 10 | 1 (0) | 93.8 → 84.9 |
| claude | explore | 2 | T→B | ✔/✔ | 525,817 → 701,741 (+33.5%) | 21 → 30 (+42.9%) | 13,384 → 15,040 | 11 → 16 | 1 (0) | 104.6 → 120.1 |
| claude | implement | 1 | B→T | ✔/✔ | 567,845 → 755,147 (+33.0%) | 23 → 29 (+26.1%) | 19,095 → 21,522 | 13 → 15 | 1 (0) | 148.7 → 172.3 |
| claude | implement | 2 | B→T | ✔/✔ | 584,544 → 557,411 (-4.6%) | 25 → 25 (+0.0%) | 21,586 → 20,129 | 14 → 12 | 2 (0) | 167.8 → 157.7 |
| codex | debug | 1 | B→T | ✔/✔ | 143,134 → 142,746 (-0.3%) | 20,846 → 32,456 (+55.7%) | 816 → 850 | 8 → 8 | 2 (0) | 28.1 → 28.7 |
| codex | debug | 2 | T→B | ✔/✔ | 144,270 → 134,309 (-6.9%) | 21,587 → 34,299 (+58.9%) | 699 → 810 | 8 → 6 | 2 (0) | 24.7 → 29.4 |
| codex | explore | 1 | T→B | ✔/✔ | 277,491 → 284,917 (+2.7%) | 31,880 → 27,492 (-13.8%) | 5,739 → 5,905 | 16 → 13 | 2 (0) | 132.4 → 140.0 |
| codex | explore | 2 | B→T | ✔/✔ | 382,537 → 337,952 (-11.7%) | 36,239 → 34,387 (-5.1%) | 5,690 → 6,605 | 13 → 13 | 1 (0) | 134.1 → 147.9 |
| codex | implement | 1 | B→T | ✔/✔ | 273,511 → 373,423 (+36.5%) | 28,797 → 41,737 (+44.9%) | 9,834 → 9,638 | 11 → 15 | 4 (0) | 214.1 → 221.5 |
| codex | implement | 2 | T→B | ✔/✔ | 308,626 → 357,693 (+15.9%) | 25,595 → 27,872 (+8.9%) | 9,111 → 10,973 | 15 → 13 | 3 (0) | 200.2 → 238.4 |

## Per-workload comparison (valid pairs, summed over repetitions)

| Host | Workload | Pairs | Pass B/T | Total tokens B → T (Δ%) | Excl. cache reads B → T (Δ%) | Tool calls Δ% | Wall Δ% |
|---|---|---|---|---|---|---|---|
| claude | debug | 2 | 2/2 | 400,144 → 485,298 (+21.3%) | 46,682 → 56,572 (+21.2%) | +61.5% | +9.4% |
| claude | explore | 2 | 2/2 | 1,042,797 → 1,213,223 (+16.3%) | 110,564 → 119,904 (+8.4%) | +8.3% | +3.3% |
| claude | implement | 2 | 2/2 | 1,152,389 → 1,312,558 (+13.9%) | 138,438 → 139,833 (+1.0%) | +0.0% | +4.3% |
| codex | debug | 2 | 2/2 | 287,404 → 277,055 (-3.6%) | 43,948 → 68,415 (+55.7%) | -12.5% | +10.0% |
| codex | explore | 2 | 2/2 | 660,028 → 622,869 (-5.6%) | 79,548 → 74,389 (-6.5%) | -10.3% | +8.0% |
| codex | implement | 2 | 2/2 | 582,137 → 731,116 (+25.6%) | 73,337 → 90,220 (+23.0%) | +7.7% | +11.0% |

## Per-host aggregates (sums over valid pairs of each arm)

### claude

| Metric | Baseline | Treatment | Change |
|---|---|---|---|
| Trials passed | 6/6 | 6/6 | |
| input_tokens | 2,524,691 | 2,937,951 | +16.4% |
| uncached_input_tokens | 122 | 137 | +12.3% |
| cached_input_tokens | 2,299,646 | 2,694,770 | +17.2% |
| cache_creation_input_tokens | 224,923 | 243,044 | +8.1% |
| output_tokens | 70,639 | 73,128 | +3.5% |
| reasoning_output_tokens | 11,747 | 12,265 | +4.4% |
| total_tokens | 2,595,330 | 3,011,079 | +16.0% |
| non_cache_read_tokens | 295,684 | 316,309 | +7.0% |
| total tokens per correct solution | 432,555 | 501,846 | |
| uncached input + output per correct solution | 11,794 | 12,211 | |
| tool calls | 64 | 74 | +15.6% |
| wall seconds | 567.0 | 592.0 | +4.4% |
| trials using LeanContext | 0 | 6 | |
| LeanContext calls | 0 | 7 | |
| median per-pair total-token change | | | +15.9% |
| median per-pair change excluding cache reads | | | +13.5% |
| trials blocked by provider usage limit (excluded with their pair) | | | 0 |
| pairs where treatment used fewer total tokens | | | 3/6 |

LeanContext local ledger (claude treatment, payload bytes, not provider tokens): 7 events; captured 63,471 B → emitted 59,520 B; gross avoided 3,951 B; recovery 0 calls / 0 B; net avoided 3,951 B; automatic diagnostic baselines 0; deduplicated evidence 0; source-context captures 0 (net 0 B).

### codex

| Metric | Baseline | Treatment | Change |
|---|---|---|---|
| Trials passed | 6/6 | 6/6 | |
| input_tokens | 1,497,680 | 1,596,259 | +6.6% |
| uncached_input_tokens | 164,944 | 198,243 | +20.2% |
| cached_input_tokens | 1,332,736 | 1,398,016 | +4.9% |
| cache_creation_input_tokens | 0 | 0 | unknown |
| output_tokens | 31,889 | 34,781 | +9.1% |
| reasoning_output_tokens | 5,085 | 6,655 | +30.9% |
| total_tokens | 1,529,569 | 1,631,040 | +6.6% |
| non_cache_read_tokens | 196,833 | 233,024 | +18.4% |
| total tokens per correct solution | 254,928 | 271,840 | |
| uncached input + output per correct solution | 32,806 | 38,837 | |
| tool calls | 71 | 68 | -4.2% |
| wall seconds | 733.6 | 805.9 | +9.9% |
| trials using LeanContext | 0 | 6 | |
| LeanContext calls | 0 | 14 | |
| median per-pair total-token change | | | +1.2% |
| median per-pair change excluding cache reads | | | +22.4% |
| trials blocked by provider usage limit (excluded with their pair) | | | 0 |
| pairs where treatment used fewer total tokens | | | 3/6 |

LeanContext local ledger (codex treatment, payload bytes, not provider tokens): 10 events; captured 71,666 B → emitted 65,522 B; gross avoided 6,144 B; recovery 0 calls / 0 B; net avoided 6,144 B; automatic diagnostic baselines 0; deduplicated evidence 0; source-context captures 0 (net 0 B).

