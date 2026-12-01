// Independent replayer for E-DCA meta-decision records (manuscript Definition 3).
//
// Written separately from edca_core.py and replay_mdr.py, in another language.
// It consumes ONLY the persisted records (JSON lines written by
// export_records.py) and the contract file: the declared constants, mapping
// definitions and frozen parameters.  Every mapping function is implemented
// here from its declared definition; nothing is imported from the engine.
//
//   node replay_independent.mjs <contract.json> <records.jsonl> <out.json>
//
// Each input line: {"id": ..., "records": [...]} — one trial's records.
// Output: per trial, the violations found, the level each falsifies
// (selection / grounds / successor, with the attribution rule of Protocol S1)
// and the largest numerical discrepancy compared against the tolerance.
//
// Known limit, declared: a tied draw is checked for consistency with the
// recorded outcome (target = candidates[floor(draw * n)]), not regenerated
// from the seeded stream.  The number of tied records is reported.

import fs from "node:fs";
import readline from "node:readline";

const [contractPath, recordsPath, outPath] = process.argv.slice(2);
const K = JSON.parse(fs.readFileSync(contractPath, "utf8"));
const CAPS = ["local", "edge1", "edge2"];
const TAU = K.tolerance;

// ---- declared mappings, implemented here ---------------------------------
const clip01 = (z) => Math.min(1, Math.max(0, z));
// per-edge published map [peak, slope] and noise bound; a contract written for
// S-base alone carries one map and one bound for both edges
const MAPS = K.maps || { edge1: [K.map_b0, K.map_slope], edge2: [K.map_b0, K.map_slope] };
const NOISE = K.noise || { edge1: K.noise_bound, edge2: K.noise_bound };
function mapMbps(cap, x) {                    // published pre-noise map
  const [b0, slope] = MAPS[cap];
  const d = cap === "edge1" ? x : K.corridor_length - x;
  return Math.max(0, b0 - slope * d);
}
function experienceFromSignal(b) {            // network-service experience
  if (b <= K.signal_floor) return 0;
  if (b >= K.signal_ceiling) return 1;
  return (b - K.signal_floor) / (K.signal_ceiling - K.signal_floor);
}
const prospective = (x, horizon) => (K.lock_s / horizon) * Math.max(0, x - K.q_switch);
const border = (b1, b2) =>
  Math.abs(b1 - b2) / Math.max(b1, b2, K.border_floor) < K.border_rel ? 1 : 0;

let maxErr = 0, maxErrAt = null, comparisons = 0, nonzero = 0;
function near(z, zh, where) {
  const d = Math.abs(z - zh);
  comparisons += 1;
  if (d > 0) nonzero += 1;
  if (d > maxErr) { maxErr = d; maxErrAt = where; }
  return d <= TAU;
}
const sameList = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
const mean = (w) => w.reduce((s, v) => s + v, 0) / w.length;

function replayTrial(records) {
  const P = K.params;
  const v = [];
  const bad = (t, invariant, detail) => v.push({ t, invariant, detail });
  const win = { local: [], edge1: [], edge2: [] };
  const X = { local: P.X0, edge1: P.X0, edge2: P.X0 };
  let lockUntil = -1, lockObsUntil = -1, incumbentChain = null, ties = 0;

  records.forEach((rec, idx) => {
    const t = rec.t;
    // I1 versions and configuration
    if (rec.config_hash !== K.config_hash) bad(t, "version_config", "config hash");
    const ver = rec.versions;
    if (ver.contract !== K.versions.contract || ver.qoe !== K.versions.qoe ||
        ver.map !== K.versions.map || ver.tie_generator !== K.versions.tie_generator)
      bad(t, "version_config", "mapping version");
    for (const [field, want] of [["alpha_X", P.alpha_X], ["W_R", P.W_R], ["eps_sw", P.eps_sw],
                                 ["T_K", P.T_K], ["q_switch", K.q_switch],
                                 ["lock_s", K.lock_s], ["p_next", K.p_next]])
      if (rec[field] !== want) bad(t, "version_config", field + " != frozen value");

    const snap = rec.snap;
    if (snap.t !== t || idx !== t) bad(t, "evidence", "snapshot time != boundary");

    const dec = rec.decision;
    const incumbent = dec.incumbent;
    if (incumbentChain === null) incumbentChain = incumbent;
    if (incumbent !== incumbentChain) bad(t, "authority", "incumbent differs from replayed chain");

    // I2 evidence.  The capability holding authority carries EXECUTED evidence
    // (its own compute quality, 0..1); any other edge carries PREDICTED
    // evidence, which cannot carry an executed compute quality.
    for (const c of CAPS) {
      const e = snap.caps[c];
      if (c === "local") {
        if (!(near(e.q_net, 1, "local q_net") && near(e.q_comp, K.q_local, "local q_comp") &&
              near(e.q_obs, K.q_local, "local q_obs"))) bad(t, "evidence", "local experience");
        continue;
      }
      if (!near(e.b_map, mapMbps(c, snap.x), c + " map")) bad(t, "evidence", c + " map ownership");
      if (!(e.eps >= -NOISE[c] - TAU && e.eps <= NOISE[c] + TAU))
        bad(t, "evidence", c + " noise out of declared bound");
      if (!near(e.b_obs, e.b_map * (1 + e.eps), c + " observation"))
        bad(t, "evidence", c + " noise/observation inconsistent");
      if (!near(e.q_net, experienceFromSignal(e.b_obs), c + " q_net"))
        bad(t, "evidence", c + " q_net recomputation");
      if (c === incumbentChain) {
        if (!(e.q_comp >= -TAU && e.q_comp <= 1 + TAU)) bad(t, "evidence", c + " q_comp out of range");
        if (e.mode !== "executed" && e.mode !== "transition_realised") bad(t, "evidence", c + " evidence mode of the incumbent");
      } else {
        if (!near(e.q_comp, 1, c + " q_comp")) bad(t, "evidence", c + " q_comp");
        if (e.mode !== "shadow") bad(t, "evidence", c + " evidence mode of a non-incumbent");
      }
      if (!near(e.q_obs, Math.min(e.q_net, e.q_comp), c + " q_obs"))
        bad(t, "evidence", c + " overall experience");
    }
    const B = border(snap.caps.edge1.b_map, snap.caps.edge2.b_map);
    if (rec.B !== B || snap.B !== B) bad(t, "risk", "border flag");

    // I3 window
    const qIn = {};
    for (const c of CAPS) {
      qIn[c] = (t <= lockObsUntil && c === incumbentChain) ? K.q_switch : snap.caps[c].q_obs;
      if (!near(rec.q_in[c], qIn[c], c + " window input")) bad(t, "window", c + " window input");
      win[c].push(qIn[c]);
      if (win[c].length > P.W_R) win[c].shift();
      const w = rec.windows[c];
      if (w.length !== win[c].length || w.some((z, i) => Math.abs(z - win[c][i]) > 5e-10))
        bad(t, "window", c + " window members");
      if (!near(rec.qbar[c], mean(win[c]), c + " window mean")) bad(t, "window", c + " window mean");
    }

    // I4 current-experience impact and persisted state
    for (const c of CAPS) {
      const xp = rec.X_prev[c];
      if (!near(xp, X[c], c + " prior X")) bad(t, "regret_sre", c + " prior X breaks continuity");
      const qb = mean(win[c]);
      if (!near(rec.R_Q[c], P.alpha_X * (xp - qb), c + " impact")) bad(t, "regret_sre", c + " impact");
      const xh = clip01((1 - P.alpha_X) * xp + P.alpha_X * qb);
      if (!near(rec.X_real[c], xh, c + " X_real")) bad(t, "regret_sre", c + " X_real recomputation");
      if (!near(rec.persisted_X[c], xh, c + " persisted")) bad(t, "lock_transition", c + " persisted state != X_real");
      X[c] = xh;
    }

    // I5 prospective impact
    for (const c of CAPS) {
      const r = rec.risk[c];
      if (c === incumbent) {
        if (!(near(r.K_base, 0, "incumbent K") && near(r.K_ctx, 0, "incumbent K ctx")))
          bad(t, "risk", "incumbent impact != 0");
        continue;
      }
      const kb = prospective(X[c], P.T_K);
      const kc = K.p_next * B * kb;
      if (!near(r.K_base, kb, c + " K_base")) bad(t, "risk", c + " K_base");
      if (!near(r.K_ctx, kc, c + " K_ctx")) bad(t, "risk", c + " K_ctx");
      if (!near(r.X_dec, clip01(X[c] - kb - kc), c + " X_dec")) bad(t, "risk", c + " X_dec");
    }

    // I6-I8 support, preference, authority, tie
    const locked = t < lockUntil;
    if (dec.locked !== locked) bad(t, "lock_transition", "lock status mismatch");
    if (!locked && !("V" in dec)) {
      bad(t, "authority", "decision fields missing under replayed lock state");
    } else if (!locked) {
      const supported = CAPS.filter((c) => qIn[c] >= K.q_hard);
      if (!sameList(dec.supported, supported)) bad(t, "support", "supported set mismatch");
      const V = {};
      for (const o of CAPS) {
        if (o === incumbent) V[o] = clip01(X[o]);
        else { const kb = prospective(X[o], P.T_K); V[o] = clip01(X[o] - kb - K.p_next * B * kb); }
        if (!near(dec.V[o], V[o], o + " preference")) bad(t, "authority", o + " preference value mismatch");
      }
      const vmax = Math.max(...supported.map((o) => V[o]));
      const winners = supported.filter((o) => V[o] >= vmax - P.tie_tol);
      if (!sameList(dec.winners, winners)) bad(t, "authority", "winner set mismatch");
      const warm = win[incumbentChain].length < P.W_R;
      let target, ground, cands = null;
      if (!supported.includes(incumbent)) { cands = winners; ground = "forced_reselection"; }
      else if (winners.includes(incumbent)) { target = incumbent; ground = "retain_incumbent_winner"; }
      else if (warm) { target = incumbent; ground = "warmup_retention"; }
      else if (vmax <= V[incumbent] + P.eps_sw) { target = incumbent; ground = "margin_retention"; }
      else { cands = winners.filter((o) => o !== incumbent); ground = "transfer"; }
      if (cands) {
        if (cands.length > 1) {
          ties += 1;
          const d = dec.tied_draw;
          if (typeof d !== "number" || d < 0 || d >= 1) bad(t, "tie_replay", "tied draw missing");
          else target = cands[Math.floor(d * cands.length)];
        } else target = cands[0];
      }
      if (dec.target !== target) bad(t, "authority", "authority outcome != declared rule");
      if (dec.ground !== ground) bad(t, "authority", "authority ground mismatch");
      if (!supported.includes(dec.target)) bad(t, "support", "authority to unsupported capability");

      // I9 lock creation and successor
      if (dec.target !== incumbent) {
        const lc = rec.lock_created;
        if (!lc || lc.start !== t || lc.end !== t + K.lock_s || lc.target !== dec.target)
          bad(t, "lock_transition", "transfer without conforming lock");
        incumbentChain = dec.target;
        lockUntil = t + K.lock_s;
        lockObsUntil = t + K.lock_s;
      } else if (rec.lock_created != null) bad(t, "lock_transition", "lock created without transfer");
    } else if (rec.lock_created != null) bad(t, "lock_transition", "lock created during lock freeze");

    const nx = rec.next_state_id;
    if (!nx || nx.trial !== rec.trial_seed || nx.t !== t + 1)
      bad(t, "lock_transition", "successor state identifier mismatch");
  });
  return { violations: v, ties };
}

// ---- attribution to levels (Protocol S1 wording, implemented here) -------
function levelOf(viol) {
  const { invariant: inv, detail: d } = viol;
  if (["version_config", "evidence", "window", "risk"].includes(inv)) return ["grounds", 0];
  if (inv === "regret_sre") return d.includes("continuity") ? ["successor", -1] : ["grounds", 0];
  if (inv === "support" || inv === "tie_replay") return ["selection", 0];
  if (inv === "authority") {
    if (d.includes("incumbent differs")) return ["successor", -1];
    if (d.includes("preference value") || d.includes("ground mismatch")) return ["grounds", 0];
    return ["selection", 0];
  }
  if (d.includes("lock status mismatch")) return ["successor", -1];
  return ["successor", 0];
}

const out = { tolerance: TAU, trials: [], totals: { N: 0, selection: 0, grounds: 0, successor: 0, full: 0, ties: 0 } };
const rl = readline.createInterface({ input: fs.createReadStream(recordsPath), crlfDelay: Infinity });
for await (const line of rl) {
  if (!line.trim()) continue;
  const { id, records } = JSON.parse(line);
  const { violations, ties } = replayTrial(records);
  const n = records.length;
  const ok = { selection: Array(n).fill(true), grounds: Array(n).fill(true), successor: Array(n).fill(true) };
  for (const viol of violations) {
    let [lv, shift] = levelOf(viol);
    let t = viol.t + shift;
    if (t < 0) { lv = "grounds"; t = 0; }
    ok[lv][t] = false;
  }
  const c = { selection: 0, grounds: 0, successor: 0, full: 0 };
  for (let t = 0; t < n; t++) {
    for (const lv of ["selection", "grounds", "successor"]) c[lv] += ok[lv][t] ? 1 : 0;
    c.full += ok.selection[t] && ok.grounds[t] && ok.successor[t] ? 1 : 0;
  }
  out.trials.push({ id, n, clean: violations.length === 0, ...c,
                    broken: ["selection", "grounds", "successor"].filter((lv) => ok[lv].includes(false)),
                    violations: violations.length });
  out.totals.N += n; out.totals.ties += ties;
  for (const k of ["selection", "grounds", "successor", "full"]) out.totals[k] += c[k];
}
out.numerical = { comparisons, nonzero, max_abs_error: maxErr, max_error_at: maxErrAt };
fs.writeFileSync(outPath, JSON.stringify(out, null, 1));
console.log(`independent replayer: ${out.trials.length} trials, N=${out.totals.N}, ` +
  `selection ${out.totals.selection}, grounds ${out.totals.grounds}, successor ${out.totals.successor}, ` +
  `full ${out.totals.full}; clean ${out.trials.filter((x) => x.clean).length}; ` +
  `max |error| ${maxErr.toExponential(3)} over ${comparisons} comparisons (${nonzero} non-zero); ties ${out.totals.ties}`);
