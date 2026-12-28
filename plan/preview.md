# 交付预览：RingLedger 区块链结算·大规模迁移与升级（pid=16852）

方向确认：按买方回复，合约/模块迁移为主——旧 Tendermint 0.34 链只读快照，CometBFT 0.38 区块头转换，旧 Tendermint 0.34→CometBFT 0.38、Cosmos SDK 0.45→0.50 模块与 store 键 schema 升级，验证人集哈希与 2/3 预提交法定人数、data_hash 与 state_root 逐块校验，新旧账本双写逐键对账，割接后旧链只读；清算升级（双边优先净额抵销、三源对账与阈值调账留痕、增量批次幂等）与跨链日志对账核验作为配套验收。

## 一、任务包与可复现环境

- 整题一个目录：harbor/ringledger/（task.toml、instruction.md、environment/、solution/、tests/）
- 判分：10 套件 71 测试（Python 3.11 标准库 unittest，无外部依赖）
- 环境：Dockerfile 固定基础镜像 digest，镜像内非 root 用户 10001，冷启以 --network none、--read-only、--cap-drop ALL、no-new-privileges 运行
- 冷启实测：RING_READY boots=3 egress=off digest=ok（三次启动内容摘要一致）
- 合成数据：operators/cdrs/tariffs/roaming/legacy_blocks/sdk045_store/settlement_seed/injection.txt，seed=16852；全部虚构，无真实个人信息、有效凭证或生产数据

## 二、里程碑拆解预览（10 节点 DAG）

m01 旧站冻结（迁移主节点）→ m02 运营商 → m03 话单 → m04 费率 → m05 漫游 → m06 净额 → m07 三源对账 → m08 争议 → m09 审计证明 → m10 批次幂等与割接

附加入边：m04→m07、m06→m08、m01→m09、m04→m09、m08→m09、m06→m10、m07→m10、m02→m10。
节点/边/依赖/检查点原文：plan/dag.json、plan/milestones.md；实测：MAP_OK nodes=10 checks=10/10 cycles=0，最长链即上面 10 节点主链。

## 三、首个里程碑样例（m01 旧站冻结）核对通过条件与判分入口

判分入口：

    bash harbor/ringjudge --suite s10_migration

该样例对应的真实执行输出：

    SUITE s10_migration tests=14 failures=0 errors=0 PASS
    CHECK_OK suite=s10_migration

样例证据清单（逐项可核对）：

| 证据 | 内容/实测 | 路径 |
| --- | --- | --- |
| m01 里程碑日志 | 命令、suite 14 tests PASS、MILESTONE_m01=PASS | proof/A4/milestones/m01.log |
| 判分总账 | gold 10/10（71 tests）、empty 0/10、RING_OK | proof/A2/verdict.json、proof/A2/gold.log、proof/A2/empty.log |
| 冷启环境 | 3 次 COLD_OK、uid=10001、egress=blocked、摘要一致 | proof/A1/env.json、proof/A1/coldboot.log |
| 10 节点检查点 | 10 节点 10 通过、无环、最长链、plan.json | proof/A4/plan.json、plan/milestones.md |
| 变异验证 | 34 有效变异全部被捕获 | proof/A3/kills.tsv、proof/A3/patches/、proof/A3/logs/ |
| 试做与反作弊审计 | 容器基线试做 1 轮空稿 0/10；另 1 次盲试模型 9 分 02 秒、14 回合/39 次工具调用、可见判分 10/10（71 tests，EXIT 0）；10 个探针全部 blocked；日志封存并可复算 | proof/A5/trial.jsonl、proof/A5/model-trial.json、proof/A5/model-trial-judge.log、proof/A5/probes.jsonl、proof/A5/seal.json |
| 来源与授权 | Apache-2.0 原创，合成数据、SBOM、第三方清单 | LICENSE、THIRD_PARTY.md、sbom/sbom.json、proof/A6/rights.json |

## 四、全题交付状态

全题已在同一仓库交付：任务说明、环境、参考解、判分测试、34 变异、10 节点 DAG 与检查点、试做与审计、来源授权说明。
判分实测：RING_OK suites=10 gold=10/10 empty=0/10（71 tests，EXIT=0）。
变异实测：MUTANTS valid=34 caught=34 escaped=0 hang=0（EXIT=0）。
环境实测：RING_READY boots=3 egress=off digest=ok（EXIT=0）。
审计实测：TRIAL_OK runs=1 probes=10 blocked=10 leak=0 sealed=1；SEAL_OK sealed=1（EXIT=0）。
许可实测：LICENSE_OK synthetic=all unknown=0 train=allow（EXIT=0）。

说明：投标提案写的 Go 骨架/参考解在本交付中落地为 Python 3.11 标准库版本（本机无 Go 工具链且要求离线可复现），10 个业务套件与 71 个测试范围一致；全部差异已在 REVIEW.md 如实列明。
