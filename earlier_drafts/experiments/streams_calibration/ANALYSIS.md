# Análisis calibración Fase 1 (10-jul, cámara 15 Hz, ritual v2, parche dca1)

nominal: 904 ticks (3x60s, robot en WP_A) | boundary: 903 ticks (3x60s, punto medio)

## describe() por columna (p5/med/p95)

| columna | nom p5 | nom med | nom p95 | bnd p5 | bnd med | bnd p95 |
|---|---|---|---|---|---|---|
| C_edge_A_signal | 1.000 | 1.000 | 1.000 | 0.583 | 0.583 | 0.583 |
| C_edge_A_latency | 0.000 | 0.113 | 0.344 | 0.000 | 0.078 | 0.348 |
| C_edge_A_loss | 0.060 | 0.180 | 0.300 | 0.100 | 0.238 | 0.600 |
| C_edge_A_freshness | 0.006 | 0.135 | 0.273 | 0.006 | 0.114 | 0.276 |
| C_edge_A_activation | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.500 |
| C_edge_A_available | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| C_edge_B_signal | 0.000 | 0.000 | 0.000 | 0.583 | 0.583 | 0.583 |
| C_edge_B_latency | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| C_edge_B_loss | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| C_edge_B_freshness | 0.003 | 0.023 | 0.050 | 0.003 | 0.023 | 0.051 |
| C_edge_B_activation | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| C_edge_B_available | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

## Tensión tau0 (attention [0.35,0.25,0.15,0.15,0.10])

- nominal: tau0_A med=0.072 p95=0.163 max=0.195 ; tau0_B med=0.353 p95=0.358 max=0.369
- boundary: tau0_A med=0.241 p95=0.334 max=0.453 ; tau0_B med=0.149 p95=0.153 max=0.189
- SWING boundary |tauA-tauB|: med=0.092 p95=0.186 p99=0.256 MAX=0.303

## Scores (formula run_benchmark: u=0.15+0.5*fresh+0.3*loss; zeta=0, eps=0.08)

- nominal C_edge_A: S med=0.732 p95=0.854 max=0.908
- nominal C_edge_B: S med=0.267 p95=0.277 max=0.278
- boundary C_edge_A: S med=0.413 p95=0.583 max=0.631
- boundary C_edge_B: S med=0.635 p95=0.644 max=0.645

zone_prior: nominal med=0.0 boundary med=1.0
