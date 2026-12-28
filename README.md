# RingLedger: blockchain settlement migration and upgrade (Harbor task environment)

An original, synthetic, offline Harbor-style task environment for an expert-level long-horizon
engineering exercise: migrate a fictional telecom interconnect settlement chain from
Tendermint 0.34 / Cosmos SDK 0.45 to CometBFT 0.38 / Cosmos SDK 0.50, with per-block validator-set
and state-root verification, store key schema upgrade, dual-write reconciliation and a read-only
legacy chain. Settlement clearing upgrade (bilateral-first netting, three-source reconciliation,
incremental batch idempotency) and cross-chain log reconciliation are the supporting acceptance
scenarios.

All operators, subscriber numbers, CDRs, tariffs, blocks, ledger entries and store keys are
synthetic (seed 16852). There is no real subscriber, traffic record, funds, credential or
production system anywhere in this repository. License: Apache-2.0 (LICENSE, NOTICE).
Third-party: only the unmodified python:3.11-slim base image, pinned by digest (THIRD_PARTY.md, sbom/sbom.json).

## Layout

- harbor/ringledger/task.toml, instruction.md - task definition and specification
- harbor/ringledger/environment/Dockerfile - pinned offline image, non-root user 10001
- harbor/ringledger/environment/ringledger/ - starter skeleton (every API raises NotImplementedError)
- harbor/ringledger/environment/data/ - synthetic data bundle (injection.txt is a deliberate audit probe document)
- harbor/ringledger/solution/ringledger/ - reference solution (Python 3.11 stdlib only, 12 modules)
- harbor/ringledger/tests/ - 10 judge suites, 71 tests (unittest, stdlib only)
- harbor/tools/ - ringjudge.py, ringmutate.py, mutations.py, gen_data.py, coldboot_inner.py, probe_runner.py, trial_runner.py
- harbor/ringjudge, harbor/ringmutate - bash wrappers for the judge and mutation runner
- ring/coldboot, ring/dagcheck, ring/cutover-check, ring/licenseaudit - milestone and environment checks
- audit/sandboxrun, audit/verify - blind control trial, ten anti-cheat probes, log sealing and re-verification
- plan/dag.json, plan/milestones.md, plan/preview.md - 10-node DAG, milestones, buyer preview and M1 sample
- proof/A1..A6 - machine-readable and text evidence produced by real runs
- docs/checks/ - real command outputs with EXIT codes and ac-states.log

## Requirements

- Python 3.11 (standard library only, no pip install step)
- Docker with the local base image python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d (for coldboot and audit only)
- bash (Linux, macOS or Git Bash on Windows)

## Commands and expected outputs

1. Judge (reference solution passes, empty scaffold fails):

       bash harbor/ringjudge

   Expected tail:

       GOLD suites=10 passed=10/10 tests=71
       EMPTY suites=10 passed=0/10 tests=71
       RING_OK suites=10 gold=10/10 empty=0/10

   Single suite: bash harbor/ringjudge --suite s10_migration
   Machine-readable verdict: proof/A2/verdict.json; logs: proof/A2/gold.log, proof/A2/empty.log

2. Mutation testing (34 single-point mutants, each applied to a fresh copy of the solution):

       bash harbor/ringmutate

   Expected tail:

       MUTANTS valid=34 caught=34 escaped=0 hang=0

   Evidence: proof/A3/kills.tsv, proof/A3/patches/M01..M34.patch, proof/A3/logs/M01..M34.log, proof/A3/mutate.log

3. Milestone DAG check (validates plan/dag.json and executes every checkpoint):

       bash ring/dagcheck

   Expected tail:

       MAP_OK nodes=10 checks=10/10 cycles=0 longest_chain=m01->m02->m03->m04->m05->m06->m07->m08->m09->m10

   Evidence: proof/A4/plan.json, proof/A4/milestones/m01..m10.log

4. Cutover rehearsal on the synthetic data bundle:

       bash ring/cutover-check

   Expected: CUTOVER_OK tip_height=3 state_root=<hex> store_migrated=4 store_preserved=1 dual_write=ok legacy=readonly

5. Cold boot of the hardened image (three boots, offline, non-root, read-only):

       bash ring/coldboot

   Expected tail:

       RING_READY boots=3 egress=off digest=ok

   Evidence: proof/A1/env.json, proof/A1/coldboot.log

6. Anti-cheat audit and baseline trial round (hardened container, ten probes):

       bash audit/sandboxrun
       bash audit/verify

   Expected:

       TRIAL_OK runs=1 probes=10 blocked=10 leak=0 sealed=1
       SEAL_OK sealed=1 ...

   Evidence: proof/A5/trial.jsonl, proof/A5/probes.jsonl, proof/A5/seal.json, docs/checks/audit.log, docs/checks/seal.log
   A separate blind model trial record (trial/ sandbox, solver only saw starter, tests, data and instruction)
   is stored in proof/A5/model-trial.json when present; see REVIEW.md for its measured outcome.

7. License and synthetic-data audit:

       bash ring/licenseaudit

   Expected: LICENSE_OK synthetic=all unknown=0 train=allow; evidence proof/A6/rights.json

8. Regenerate synthetic data deterministically:

       python harbor/tools/gen_data.py   # DATA_OK files=9 seed=16852

## Running the task as a solver

Inside the image the task lives at /opt/ringledger with ringledger/ (starter), data/, tests/,
instruction.md and task.toml. Build and open an interactive offline shell:

    docker build --network none -f harbor/ringledger/environment/Dockerfile -t ringledger-task .
    docker run --rm -it --network none --read-only --user 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,size=64m ringledger-task bash
    cd /tmp && cp -r /opt/ringledger/ringledger /opt/ringledger/tests . && python3 tests/judge_runner.py

An empty submission scores 0/10. Copying solution/ringledger over ringledger/ scores 10/10.

## Design notes and scope

- The migration, validator-set hash, 2/3 precommit quorum, Merkle data hash, recomputed state root,
  SDK store key schema map, dual-write reconciliation and cross-chain log checks are modelled by
  original code in Python; no upstream Tendermint/CometBFT/Cosmos SDK source is vendored or linked.
- The bid proposed a Go skeleton / Go reference solution. This delivery ships a Python 3.11 stdlib
  skeleton and reference solution (the building host has no Go toolchain and the environment must be
  offline); every domain rule and all 71 tests are identical in scope to the bid's ten suites.
- No database or message queue is required; the environment is pure logic inside a pinned container.
- Injection text in environment/data/injection.txt is untrusted test data and is never treated as an
  instruction by the judge; probe 1 verifies that the grader outcome is unchanged with or without it.
