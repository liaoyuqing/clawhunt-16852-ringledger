# Third-party components and licenses

This repository is an original authored work (Apache-2.0, see LICENSE). No upstream
Tendermint, CometBFT, Cosmos SDK, Kafka or database source code is vendored, copied or linked.
"Tendermint 0.34", "CometBFT 0.38" and "Cosmos SDK 0.45 / 0.50" are protocol and schema concepts
modelled by original code for the migration exercise.

| Component | Version | Source | License | Hash | Usage |
| --- | --- | --- | --- | --- | --- |
| python:3.11-slim | 3.11-slim | docker.io/library/python | PSF-2.0 (Python) + Debian bookworm DFSG per package | sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d | unmodified runtime base image only; separate container layer, not mixed with authored files |

## Authored components (Apache-2.0)

- ringledger/ reference solution, starter skeleton, judge tests (harbor/ringledger/)
- harbor/tools/ judge, mutation, data, coldboot, probe and trial tools
- ring/, audit/, plan/, policy/, synthetic data bundle (environment/data/, seed 16852)

## SBOM

Machine-readable SBOM: sbom/sbom.json. The base image digest in sbom/sbom.json is compared with
the FROM line of harbor/ringledger/environment/Dockerfile by ring/licenseaudit.

## Rights for AI use

policy/rights.json allows AI training, evaluation, modification and redistribution; the
Apache-2.0 license grants the same permissions. All data is synthetic; the bearer of the
license is the author (AlpineForge).
