# Manuscript integration

The manuscript already loads `algorithm` + `algpseudocode` (and `amsmath`),
so both floats are drop-in:

1. Copy `algorithm_principle2.tex` and `algorithm_principle3.tex` next to
   the main `.tex` and add, inside Section V (suggested: Algorithm 1 right
   after Sec. V-D "Strict Arbitration and Margin Certification"; Algorithm 2
   right after Sec. V-F "GovernanceResponse and Replayable Records"):

   ```latex
   \input{algorithm_principle2}
   ...
   \input{algorithm_principle3}
   ```

2. Reference them from the text, e.g. in Sec. V-G (Compact Runtime
   Execution):

   ```latex
   Algorithms~\ref{alg:necessary_stability} and~\ref{alg:relaxed_stability}
   summarise the executable contract: Algorithm~\ref{alg:necessary_stability}
   grounds Principle~2 (regret-corrected strict certification) and returns
   \textsc{Unavailable} when strict certification cannot be claimed, in
   which case Algorithm~\ref{alg:relaxed_stability} grounds Principle~3
   (risk-bounded relaxed stability) and, failing that, GovernanceResponse.
   ```

3. Table III: after the real campaign (protocol/TESTING_PROTOCOL.md
   Phase 3), replace the manuscript's `tab:boundary_benchmark` table body
   with `experiments/results/real/table_iii.tex` (generated with the same
   caption/label/format as the draft).

**Suggested Sec. V-E/V-F amendments** (three runtime groundings that refine
explicit paper statements; each is one sentence, and the code, the algorithm
floats, and the replay logs all implement exactly these):

1. Relaxed-stability violation (RSV) is declared on SUSTAINED envelope
   exceedance (calibrated persistence $T_{\mathrm{RSV}}$), consistent with
   Sec. VI-C's transient-glitch tolerance; the instantaneous indicator is
   still logged for replay audits.
2. The defensive relaxed selection is argmin tension WITH a calibrated
   stability band $\delta_{\mathrm{RS}}$: a handoff away from a
   relaxed-admissible active capability requires tension dominance by
   $\delta_{\mathrm{RS}}$ ($\delta_{\mathrm{RS}}=0$ recovers the unbanded
   per-tick argmin, which chatters under anti-phase boundary oscillation).
3. GovernanceResponse re-authorises deployment when LOCAL strict
   admissibility recovers (non-empty strict set); marginal relaxed
   admissibility alone is not a re-entry path from fallback.
