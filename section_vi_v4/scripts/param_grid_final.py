"""
Rounded grid around the region where the dense search avoided the ceiling, and
Renxi's declared selection rule applied mechanically to it.

Grid (declared before running): window {2, 3, 4, 6} s, half-life {4, 6, 8, 10,
12} s, margin {0, 0.005, 0.01, 0.02, 0.05}, T_K {4, 5, 6, 7, 8} s, p_next
{0.3, 0.5}: 1000 settings.  Development bank, full E-DCA, no language model.

Rule (letter of 29 Nov, 17:01): minimise median regret against the clairvoyant
bound, subject to (1) compliance and full reconstruction equal to 1,
(2) median reversals <= 1, (3) adverse AP-decisive exposure at or above the
activation threshold in every family, (4) S_cal > 0 in at least two families
if any feasible setting achieves it; ties to the setting closest to
frozen_candidate_v1.  The activation threshold has no number: 3 % is used
(the frozen setting's own level is 3.3-3.4 %), and 2 % and 4 % are shown.
'Ceiling avoided' (ours): preference-driven transfers in at least two families.
"""
import itertools, json, sys
sys.path.insert(0, ".")
import param_study as P, edca_core as E
base = P.base_params(); world, B = P.bank(base); P.step2(base, world, B)
frozen = P.frozen_setting(base)
grid = [{"T_R": w, "half_life": float(h), "eps_sw": m, "T_K": float(tk), "p_next": pn}
        for w, h, m, tk, pn in itertools.product((2, 3, 4, 6), (4, 6, 8, 10, 12),
                                                 (0.0, 0.005, 0.01, 0.02, 0.05),
                                                 (4, 5, 6, 7, 8), (0.3, 0.5))]
rows = []
for k, s in enumerate(grid):
    r = P.evaluate(P.params_of(base, s), s["p_next"], world, B)
    r["setting"] = s
    r["distance_to_frozen"] = P.distance(s, frozen)
    rows.append(r)
    if k % 100 == 0:
        print(f"  {k}/{len(grid)}", flush=True)
json.dump(rows, open("../results/param_grid_final.json", "w"))
print("wrote", len(rows))
