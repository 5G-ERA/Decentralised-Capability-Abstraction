# Material from earlier drafts:

This folder keeps the code, documents and records of earlier drafts of the manuscript, which framed the work
differently. The current paper does not use this material, its code in `../section_vi_v4/` does not import it, and it
is kept for the record without maintenance. For the paper and its reproduction, see the
[repository README](../README.md).

Until 2 January 2027 these files were at the root of the repository, where earlier commits and tags still have them.
Run the commands of [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) from this folder.

## What the drafts contained:

Those drafts described a governance layer and reported a boundary-region campaign recorded with a simulated SUMMIT XL
over a real network. The documents in `protocol/`, the campaign logs and kits in `experiments/`, `ros2_bridge/README.md`,
the dated development reports under `section_vi_v2/results/` and `section_vi_v3/results/`, and those under
`../section_vi_v4/results/` other than the files named in the repository README, describe those earlier stages: their
titles, section numbers and claims are not those of the current paper.

![The earlier boundary-region campaign: two edges serve one corridor from opposite ends, and their modelled signals cross at about 0.58 in the boundary region](docs/figures/scenario.png)

*The earlier boundary-region campaign, not the demonstration of Section V. It ran over a real network, but the signal
of each edge is a radial model stored in the recorded streams, not a radio measurement (`ros2_bridge/README.md`).
**Left:** two edges serve one corridor from opposite ends. **Right:** their signals along a clean crossing. The edge
names, the protection floor and the phrase "neither is strictly valid" belong to that campaign's protocol, not to the
paper. Regenerate it from this folder with `python3 experiments/make_scenario_figure.py`.*

## Files:

| Path | What it was |
|---|---|
| `experiments/`, `protocol/`, `ros2_bridge/` | The boundary-region campaign: recorded streams, protocol and ROS 2 nodes |
| `dca/`, `tests/`, `pyproject.toml` | The original governance library (Regret–Risk contract) |
| `section_vi_v2/`, `section_vi_v3/` | Superseded engines |
| `paper/`, `docs/` | Algorithm floats and reports for earlier drafts |
| [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) | How to reproduce those earlier studies |

In the campaign's logs and scripts, the local-network addresses of the machines and the hardware addresses of their
network adapters have been replaced by documentation values (`192.0.2.0/24`, RFC 5737, and locally administered MAC
addresses), consistently across files.

## Related repositories:

Related 5G-ERA repositories, used by the earlier campaign:

- Simulation: [SUMMIT_XL_SWTICHOVER](https://github.com/adrianLIrobotics/SUMMIT_XL_SWTICHOVER)
- Relay: [relay_network_application](https://github.com/5G-ERA/relay_network_application)
- Semantic signal map (IROS'23): [signalQualityNetworkApplicationRos2](https://github.com/5G-ERA/signalQualityNetworkApplicationRos2)
- Middleware: [middleware](https://github.com/5G-ERA/middleware)
