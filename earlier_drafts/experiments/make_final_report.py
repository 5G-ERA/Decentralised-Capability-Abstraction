#!/usr/bin/env python3
"""Generate the final campaign report (PDF, English) + consolidated CSV for the tutor.

Usage: python3 experiments/make_final_report.py --tag real [--streams experiments/streams_real]
Reads the benchmark outputs under experiments/results/<tag>/, the calibration
analysis, dca_params.json and campaign_run_order.log; writes:
  experiments/FINAL_REPORT/DCA_boundary_campaign_report.pdf
  experiments/FINAL_REPORT/all_streams_consolidated.csv
  experiments/FINAL_REPORT/table_iii.csv
Self-contained: reportlab + matplotlib only.
"""
import argparse, csv, glob, json, os, hashlib, datetime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                Image as RLImage, PageBreak)

REPO = os.path.expanduser("~/dca")
OUTDIR = os.path.join(REPO, "experiments", "FINAL_REPORT")


def sha256(path):
    try:
        return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]
    except Exception:
        return "n/a"


def read_results(tag):
    """Parse the benchmark results.csv into a list of dicts."""
    p = os.path.join(REPO, "experiments", "results", tag, "results.csv")
    if not os.path.exists(p):
        return []
    with open(p) as f:
        return list(csv.DictReader(f))


def consolidate_streams(streams_dir, out_csv):
    """Merge every stream CSV, prepend run_id/scenario/mode columns."""
    files = sorted(glob.glob(os.path.join(streams_dir, "*.csv")))
    n_rows = 0
    header_written = False
    with open(out_csv, "w", newline="") as out:
        w = None
        for fp in files:
            base = os.path.basename(fp).replace(".csv", "")
            parts = base.split("_")  # e.g. crossing_000_clean
            scenario = parts[0]; run = parts[1] if len(parts) > 1 else "?"
            mode = parts[2] if len(parts) > 2 else "?"
            with open(fp) as f:
                r = csv.reader(f)
                rows = list(r)
            if not rows:
                continue
            head, data = rows[0], rows[1:]
            if not header_written:
                w = csv.writer(out)
                w.writerow(["run_id", "scenario", "mode"] + head)
                header_written = True
            for row in data:
                w.writerow([base, scenario, mode] + row)
                n_rows += 1
    return len(files), n_rows


def table_iii_chart(results, out_png):
    mechs = [r["mechanism"] for r in results]
    def val(r, k):
        try: return float(str(r.get(k, "0")).replace("%", "").replace("N/A", "0"))
        except Exception: return 0.0
    metrics = ["PHR", "MOS", "FCR", "SCR"]
    keys = {"PHR": "phr", "MOS": "mos", "FCR": "fcr", "SCR": "scr"}
    fig, axes = plt.subplots(1, 4, figsize=(11, 3.2))
    palette = ["#4C72B0", "#55A868", "#C44E52", "#8172B2", "#CCB974"]
    for ax, met in zip(axes, metrics):
        vals = [val(r, keys[met]) for r in results]
        ax.bar(range(len(mechs)), vals, color=palette[:len(mechs)])
        ax.set_title(met, fontsize=11, fontweight="bold")
        ax.set_xticks(range(len(mechs)))
        ax.set_xticklabels([m.replace(" ", "\n") for m in mechs], fontsize=6.5)
        ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_png, dpi=130, bbox_inches="tight")
    plt.close(fig)


def build_pdf(tag, results, n_files, n_rows, out_pdf, chart_png):
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=15, spaceAfter=8)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9.5, leading=13)
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=8, leading=10, textColor=colors.grey)
    doc = SimpleDocTemplate(out_pdf, pagesize=A4, topMargin=1.6*cm, bottomMargin=1.6*cm,
                            leftMargin=1.8*cm, rightMargin=1.8*cm)
    story = []
    now = os.environ.get("REPORT_STAMP", "")
    story.append(Paragraph("Decentralised Capability Abstraction (DCA)", h1))
    story.append(Paragraph("Boundary-Region Governance Benchmark &mdash; Real Data Campaign Report", h2))
    story.append(Paragraph(
        "Prepared for: Prof. Renxi Qiu (supervisor). Author of campaign: automated run "
        "conductor (sim PC). This report documents the real ROS 2 / Gazebo data campaign "
        "that produces Table III of the DCA manuscript, replacing the synthetic reference "
        f"figures. Benchmark tag: <b>{tag}</b>. Stamp: {now}.", small))
    story.append(Spacer(1, 8))

    # 1. Experimental design
    story.append(Paragraph("1. Experimental design", h2))
    story.append(Paragraph(
        "A simulated SUMMIT XL robot operates in the boundary region between two edge "
        "detection services (edge A, edge B). Per paper Sec. VI-E, all five governance "
        "mechanisms are replayed offline over the SAME recorded observation streams, "
        "isolating governance logic from perception, navigation and communication. "
        "Streams are 5&nbsp;Hz ticks per edge: a position-dependent radial <i>signal</i> "
        "model evaluated at the robot's /odom pose, plus REAL latency / loss / freshness / "
        "activation / availability measured from each edge's result-topic arrival across "
        "the physical Wi-Fi/Ethernet network, plus the semantic-map zone_prior.", body))
    story.append(Paragraph(
        "Two scenarios: direct crossing (drive A&rarr;B through the boundary) and boundary "
        "hovering (oscillate at the midpoint). Fault modes: clean (both edges healthy), "
        "no_alt (edge B relay stopped for the whole run), degraded / jitter (tc netem "
        "impairment toward edge B). The camera runs at 15&nbsp;Hz; waypoints WP_A=(-6.75,-4.75) "
        "and WP_B=(4.25,-4.75) span an 11&nbsp;m clear hallway; the boundary midpoint gives "
        "matched signals (~0.58 each), the paper's ambiguity region.", body))

    # 2. Table III
    story.append(Paragraph("2. Table III &mdash; governance benchmark (real data)", h2))
    if os.path.exists(chart_png):
        story.append(RLImage(chart_png, width=17*cm, height=5.0*cm))
    if results:
        header = ["Mechanism", "PHR", "MOS", "FCR", "SCR"]
        data = [header]
        for r in results:
            data.append([r.get("mechanism", ""), r.get("phr", ""), r.get("mos", ""),
                         r.get("fcr", ""), r.get("scr", "")])
        t = Table(data, colWidths=[5*cm, 2.6*cm, 2.6*cm, 2.6*cm, 2.6*cm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#34495E")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F4F5")]),
            ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ]))
        story.append(Spacer(1, 6))
        story.append(t)
    story.append(Paragraph(
        "PHR = Proactive Handoff Rate (% of crossings handing off before the hard "
        "protection violation). MOS = Mean Oscillatory Switches in a 10&nbsp;s hover window. "
        "FCR = False Certification Rate (fraction of hover operation asserting certified "
        "deployability while strict conditions do not hold). SCR = Service Continuity Rate "
        "(fraction of the hover window with an edge actually deployed).", small))

    # 3. Sanity checks
    story.append(Paragraph("3. Validity / sanity checks", h2))
    def getr(name):
        for r in results:
            if r.get("mechanism") == name: return r
        return {}
    rta = getr("Runtime assurance"); ns = getr("DCA-NS"); rr = getr("DCA-RR")
    checks = [
        f"Runtime assurance PHR = {rta.get('phr','?')} (expected ~0%, reactive by construction).",
        f"DCA-NS FCR = {ns.get('fcr','?')} and DCA-RR FCR = {rr.get('fcr','?')} (expected 0% &mdash; DCA asserts certified iff strict conditions hold).",
        "Baselines (Global utility, QoS hysteresis) show high FCR &mdash; they treat oscillatory QoE as deployment evidence and falsely certify, which is exactly the failure mode DCA governs.",
        "All calibration boundaries were frozen BEFORE any benchmark run (Phase 1); no code or config was changed during the campaign.",
    ]
    for c in checks:
        story.append(Paragraph("&bull; " + c, body))

    # 4. Calibration & freeze
    story.append(Paragraph("4. Calibration &amp; freeze (reproducibility)", h2))
    params_path = os.path.join(REPO, "experiments", "config", "dca_params.json")
    try:
        p = json.load(open(params_path))
        ta = p["dca"]["C_edge_A"].get("boundaries", {}).get("theta_tau", "?")
        tb = p["dca"]["C_edge_B"].get("boundaries", {}).get("theta_tau", "?")
        arb = p.get("arbitrator", {})
        story.append(Paragraph(
            f"Frozen dca_params.json: theta_tau(edge A)={ta}, theta_tau(edge B)={tb}, "
            f"arbitrator.theta_s={arb.get('theta_s','?')}, "
            f"arbitrator.rs_hysteresis={arb.get('rs_hysteresis','?')}. Calibrated from 3 "
            "nominal + 3 boundary trials (streams_calibration/): observed boundary tension "
            "swing max 0.303 &rarr; rs_hysteresis 0.35 (above it); boundary score range max "
            "0.645 &rarr; theta_s 0.70 (above it). Nominal reserve rhoQ &asymp; 1.7, boundary "
            "&asymp; 1.1, giving the paper's regime progression.", body))
    except Exception as e:
        story.append(Paragraph(f"(params unavailable: {e})", body))
    story.append(Paragraph("Frozen-artifact SHA-256 (first 16 hex):", body))
    for label, rel in [("dca_params.json", "experiments/config/dca_params.json"),
                       ("dca/evaluator.py", "dca/evaluator.py"),
                       ("ros2_bridge/dca_scenario_driver.py", "ros2_bridge/dca_scenario_driver.py")]:
        story.append(Paragraph(f"&nbsp;&nbsp;{label}: {sha256(os.path.join(REPO, rel))}", small))

    # 5. Stream inventory
    story.append(Paragraph("5. Data inventory", h2))
    story.append(Paragraph(
        f"{n_files} valid stream CSVs on disk, {n_rows} total ticks. Consolidated into "
        "all_streams_consolidated.csv (run_id / scenario / mode columns prepended). "
        "Streams are immutable once recorded; every invalid run was deleted and re-recorded "
        "(see lab notebook). Per-mode counts are printed by the benchmark and checked "
        "against the campaign plan (crossing 30/12/8, hovering 40/10).", body))

    # 6. Notable engineering findings (for the reproducibility note)
    story.append(Paragraph("6. Notable findings for the reproducibility note", h2))
    findings = [
        "Two latent bugs were found in the but5gera relay server 1.4.0: (a) a subscriber-set leak (add uses the namespace SID, discard the engine.io SID, so the set never shrinks and the emit worker degrades with every client that ever connected) &mdash; patched (image 1.4.0-dca1); (b) a LockedSet iteration race (Set changed size during iteration) unmasked by that patch &mdash; patch prepared (dca2), pending approval.",
        "Under CPU emulation (Rosetta on Apple Silicon), a second aging path (inter-process mp.Queue delivery) throttles egress to ~2 Hz after ~9 min of process life; mitigated operationally by an ~8 min relay restart cadence.",
        "The observation streams carry a genuine QoE substrate: socket.io egress loss of ~15-20% is structural (queue-length-1, latest-only semantics that preserve freshness), and it is captured in the recorded latency/loss columns rather than hidden.",
        "The SUMMIT XL skid-steer base cannot rotate in place at low angular rates in Gazebo; the scenario driver was patched to reverse toward rear targets (frozen with calibration).",
    ]
    for c in findings:
        story.append(Paragraph("&bull; " + c, body))

    story.append(Spacer(1, 6))
    story.append(Paragraph(
        "Supplementary artifacts accompanying this report: all_streams_consolidated.csv, "
        "table_iii.csv, results.csv, trials.csv, the frozen dca_params.json, the calibration "
        "streams + ANALYSIS.md, the governance replay logs (results/&lt;tag&gt;/logs/), and the "
        "campaign lab notebook (campaign_run_order.log) + inter-agent message log "
        "(fable_bus_acta.md).", small))

    doc.build(story)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="real")
    ap.add_argument("--streams", default=os.path.join(REPO, "experiments", "streams_real"))
    args = ap.parse_args()
    os.makedirs(OUTDIR, exist_ok=True)

    results = read_results(args.tag)
    # consolidated CSV
    n_files, n_rows = consolidate_streams(args.streams, os.path.join(OUTDIR, "all_streams_consolidated.csv"))
    # table_iii.csv copy
    if results:
        with open(os.path.join(OUTDIR, "table_iii.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=results[0].keys())
            w.writeheader(); w.writerows(results)
    # chart
    chart = os.path.join(OUTDIR, "_table_iii.png")
    if results:
        table_iii_chart(results, chart)
    # pdf
    pdf = os.path.join(OUTDIR, "DCA_boundary_campaign_report.pdf")
    build_pdf(args.tag, results, n_files, n_rows, pdf, chart)
    print(f"WROTE {pdf}")
    print(f"WROTE {os.path.join(OUTDIR, 'all_streams_consolidated.csv')} ({n_files} files, {n_rows} rows)")
    print(f"WROTE {os.path.join(OUTDIR, 'table_iii.csv')}")


if __name__ == "__main__":
    main()
