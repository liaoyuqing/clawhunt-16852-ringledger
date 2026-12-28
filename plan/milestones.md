# RingLedger 里程碑拆解（10 节点）

方向：合约/模块迁移为主（Tendermint 0.34→CometBFT 0.38、Cosmos SDK 0.45→0.50 模块与 store 键 schema 升级，验证人集与状态根逐块校验、双写对账、旧链只读）；清算升级（净额抵销、三源对账、增量批次幂等）与跨链对账核验为配套验收场景。

DAG：见 plan/dag.json（10 节点、17 条依赖边，无环）。最长链 = m01→m02→m03→m04→m05→m06→m07→m08→m09→m10。
依赖边：m01→m02, m02→m03, m03→m04, m04→m05, m05→m06, m06→m07, m04→m07, m07→m08, m06→m08, m01→m09, m04→m09, m08→m09, m09→m10, m06→m10, m07→m10, m02→m10。

每个节点由 `bash ring/dagcheck` 实际执行验证命令，结果写入 proof/A4/plan.json 与 proof/A4/milestones/<id>.log；每步记录 UTC 时间戳、等待 ms、token 用量字段（离线判分容器内 token 不可计量时写 null 并注明来源）与产物 SHA-256。

| 里程碑 | 名称 | 依赖 | 验证命令 | 合格线（实测） | 证据路径 | 回应提案 |
| --- | --- | --- | --- | --- | --- | --- |
| m01 | 旧站冻结 + 逐块校验 + store 键/双写 | 无 | bash harbor/ringjudge --suite s10_migration | suite PASS，14 tests，failures=0 errors=0 | proof/A4/milestones/m01.log；proof/A2/verdict.json | AC2 ⑩、AC4 旧站冻结节点 |
| m02 | 运营商许可链入网与角色授权 | m01 | bash harbor/ringjudge --suite s01_permits | suite PASS，7 tests | proof/A4/milestones/m02.log | AC2 ① |
| m03 | 话单/用量归一与去重 | m02 | bash harbor/ringjudge --suite s02_cdr | suite PASS，7 tests | proof/A4/milestones/m03.log | AC2 ② |
| m04 | 忙闲/阶梯/整分计费与次日改价 | m03 | bash harbor/ringjudge --suite s03_rating | suite PASS，8 tests | proof/A4/milestones/m04.log | AC2 ③ |
| m05 | 漫游清分、结算月冻结与冲正 | m04 | bash harbor/ringjudge --suite s04_clearing | suite PASS，5 tests | proof/A4/milestones/m05.log | AC2 ④ |
| m06 | 双边优先净额抵销与单边缺口 | m05 | bash harbor/ringjudge --suite s05_netting | suite PASS，5 tests | proof/A4/milestones/m06.log | AC2 ⑤ |
| m07 | 三源对账、阈值调账留痕与差异归因 | m04, m06 | bash harbor/ringjudge --suite s06_recon | suite PASS，7 tests | proof/A4/milestones/m07.log | AC2 ⑥ |
| m08 | 争议冻结、裁决改判与案件存证链 | m06, m07 | bash harbor/ringjudge --suite s07_dispute | suite PASS，6 tests | proof/A4/milestones/m08.log | AC2 ⑦ |
| m09 | Merkle 证明、状态根与审计抽样复算 | m01, m04, m08 | bash harbor/ringjudge --suite s08_proof | suite PASS，6 tests | proof/A4/milestones/m09.log | AC2 ⑧ |
| m10 | 增量批次幂等与割接演练 | m01, m02, m06, m07, m09 | bash harbor/ringjudge --suite s09_batch && bash ring/cutover-check | s09_batch PASS 6 tests；CUTOVER_OK tip_height=3 dual_write=ok legacy=readonly | proof/A4/milestones/m10.log | AC2 ⑨、AC4 割接节点 |

## 各里程碑检查点（逐笔核对通过条件）

- m01 旧站冻结：LegacyChainRO.write 必抛 READ_ONLY；每块 validators_hash 对排序后的 (address,power) 重算一致、next_validators 与上一块 next_validators 链接、预提交 type=2 且非验证人/重复投票被拒、权重满足 power*3 ≥ total*2；data_hash 等于 txs 的 Merkle 根；app_hash 等于按 txs 重放后的 state_root；store 键 acc→auth、supply→bank、distr→distribution，输出键带 |s2、值 schema=2、未知模块保留在 legacy| 命名空间、冲突 KEY_COLLISION、二次迁移幂等；双写逐键比对金额，割接前差异即 DUAL_WRITE_MISMATCH；跨链日志 Merkle 根校验与 bridge 逐笔匹配。
- m02 运营商：HMAC-SHA256 证书、指纹、联盟隔离、角色集合、吊销、not_after 过期。
- m03 话单：±时区偏移、跨午夜单条保留、去重键含时长/流量、非法号码/未知运营商拒收、外部 9 开头号码归 EXTERNAL。
- m04 费率：峰值窗口（运营商本地时区）、跨 UTC 午夜分段取新版费率、跨分段累计量级阶梯、ceil 到整数分、次日 00:00 UTC 最早生效、当日/过期生效拒绝。
- m05 漫游：fx_milli 与 return_bps 半入取整、归属+拜访份额之和等于 home_cents、结算月按 start_utc 归属、关账后新增分账被拒但冲正允许。
- m06 净额：先逐对双边抵销，再按清算所净头寸生成单边 receivable/payable、冻结分录不计、关账后不可重开。
- m07 对账：缺分录自动补调并写 trail(before=0, after=expected)；|差额|≤threshold 自动调 -diff；超阈值/评级不符/重复结算进入 flagged，ok=false。
- m08 争议：open 冻结并入案件链；改判生成冻结的 reversal + 新 dispute_correction 并计入净额；维持原判解冻；历史 prev/hash 链可复算。
- m09 审计证明：4/5 叶子全量 Merkle 证明通过、篡改叶子/根/方向被拒、状态根随 set/del 改变、同种子抽样可复现并可逐条复算。
- m10 割接：同批同内容 duplicate_ignored 不加块、同 ID 异内容 BATCH_CONFLICT、序号 ≤ 已见 REPLAY_REJECTED、未确认窗口可回滚、超确认深度 CONFIRMED；合成数据整链割接成功且旧链只读。

实测总览：MAP_OK nodes=10 checks=10/10 cycles=0（docs/checks/dagcheck.log，EXIT=0）。
