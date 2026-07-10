"""Benchmark metrics of paper Sec. VI-F, computed exactly as defined.

  PHR  Proactive Handoff Rate      (direct-crossing trials)
       PHR = (1/N_c) * sum_r 1{ t_handoff^(r) < t_hard^(r) }

  MOS  Mean Oscillatory Switches   (hovering trials)
       MOS = (1/N_h) * sum_r n_switch^(r)  over the 10-second hover window

  FCR  False Certification Rate    (hovering trials)
       FCR = sum_r T_false_cert^(r) / sum_r T_hover^(r)
       where false certification = the mechanism asserts certified
       deployability while the DCA strict-certification conditions are NOT
       satisfied on the same stream.

The DCA strict-certification ground truth (strict_ok(t)) is computed once per
stream by a reference DCA checker and shared by all mechanisms, so FCR is
comparable across mechanisms.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class CrossingTrialResult:
    t_handoff: Optional[float]      # first proactive handoff time (None = never)
    t_hard: Optional[float]         # first hard-envelope violation time (None = never)

    @property
    def proactive(self) -> bool:
        if self.t_hard is None:
            # no hard violation occurred; a handoff is trivially "before" it
            return self.t_handoff is not None
        return self.t_handoff is not None and self.t_handoff < self.t_hard


@dataclass
class HoverTrialResult:
    n_switch: int                   # switch-over events inside the hover window
    t_false_cert: float             # seconds asserting certified while !strict_ok
    t_hover: float                  # hover-window duration (seconds)
    certifies: bool = True          # False for mechanisms that never certify (RTA)
    t_edge: float = 0.0             # seconds with an EDGE capability deployed
                                    # (not fallback/help) inside the window


@dataclass
class BenchmarkResult:
    mechanism: str
    crossing: List[CrossingTrialResult] = field(default_factory=list)
    hovering: List[HoverTrialResult] = field(default_factory=list)

    @property
    def phr(self) -> float:
        if not self.crossing:
            return float("nan")
        return sum(1 for r in self.crossing if r.proactive) / len(self.crossing)

    @property
    def mos(self) -> float:
        if not self.hovering:
            return float("nan")
        return sum(r.n_switch for r in self.hovering) / len(self.hovering)

    @property
    def scr(self) -> float:
        """Service Continuity Ratio: fraction of the hover window in which an
        edge capability was actually deployed.  NOT in the paper's Table III;
        it closes the metric-suite blind spot that PHR/MOS/FCR share — a
        policy that retreats to fallback immediately and never returns scores
        perfectly on all three while delivering zero edge service."""
        if not self.hovering:
            return float("nan")
        tot = sum(r.t_hover for r in self.hovering)
        return (sum(r.t_edge for r in self.hovering) / tot) if tot > 0 else float("nan")

    @property
    def fcr(self) -> Optional[float]:
        """None = N/A (mechanism issues no certificates)."""
        if not self.hovering:
            return None
        if not any(r.certifies for r in self.hovering):
            return None
        tot_hover = sum(r.t_hover for r in self.hovering)
        if tot_hover <= 0:
            return None
        return sum(r.t_false_cert for r in self.hovering) / tot_hover

    def row(self) -> Dict[str, str]:
        fcr = self.fcr
        return {
            "mechanism": self.mechanism,
            "PHR": f"{100.0 * self.phr:.0f}\\%",
            "MOS": f"{self.mos:.1f}",
            "FCR": "N/A$^{\\dagger}$" if fcr is None else f"{100.0 * fcr:.0f}\\%",
            "SCR": f"{100.0 * self.scr:.0f}\\%",
        }


def to_latex_table(results: List[BenchmarkResult], n_trials: int, caption_suffix: str = "",
                   with_scr: bool = False) -> str:
    """Render Table III (paper \\label{tab:boundary_benchmark}) body.
    with_scr=True adds the proposed Service Continuity Ratio column."""
    lines = [
        "\\begin{table}[!t]",
        "\\centering",
        f"\\caption{{Boundary-region governance benchmark over {n_trials} trials{caption_suffix}}}",
        "\\label{tab:boundary_benchmark}",
        "\\scriptsize",
        "\\setlength{\\tabcolsep}{2pt}",
        "\\renewcommand{\\arraystretch}{1.02}",
        "\\begin{tabular}{@{}p{0.32\\columnwidth}cccc@{}}" if with_scr
        else "\\begin{tabular}{@{}p{0.32\\columnwidth}ccc@{}}",
        "\\hline",
        ("\\textbf{Mechanism} & \\textbf{PHR} & \\textbf{MOS} & \\textbf{FCR}"
         " & \\textbf{SCR} \\\\") if with_scr else
        "\\textbf{Mechanism} & \\textbf{PHR} & \\textbf{MOS} & \\textbf{FCR} \\\\",
        "\\hline",
    ]
    for r in results:
        row = r.row()
        cells = f"{row['mechanism']} & {row['PHR']} & {row['MOS']} & {row['FCR']}"
        if with_scr:
            cells += f" & {row['SCR']}"
        lines.append(cells + " \\\\")
    lines += [
        "\\hline",
        "\\end{tabular}",
        "\\par\\smallskip",
        "{\\scriptsize $^{\\dagger}$\\,Runtime assurance does not issue strict"
        " deployability certificates; it monitors hard execution or safety"
        " envelopes. FCR is therefore not applicable.}",
        "\\end{table}",
    ]
    return "\n".join(lines)
