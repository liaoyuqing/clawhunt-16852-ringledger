# RingLedger: telecom interconnect settlement chain migration and upgrade

## Scenario

RingLedger is a fictional telecom interconnect settlement consortium. Its legacy
settlement chain runs Tendermint 0.34 consensus with Cosmos SDK 0.45 module store keys;
the consortium is migrating to CometBFT 0.38 consensus and Cosmos SDK 0.50 store key
schema while keeping settlement clearing, netting, reconciliation, dispute handling and
audit proofs correct. All data in this task is synthetic (seed 16852): operators,
subscriber numbers, CDRs, tariffs, blocks, ledger entries and credentials are invented.
You work offline, as a non-root user, in a read-only container.

## Task

Implement the Python 3.11 standard-library package in the workspace directory
`ringledger/` (inside the container: `/opt/ringledger/ringledger`). The starter files
define every public name with `NotImplementedError` bodies. Do not add third-party
dependencies and do not modify `tests/`.

Run the visible judge locally:

    python3 tests/judge_runner.py
    python3 tests/judge_runner.py --suite s10_migration

Ten suites must pass: permits, cdr, rating, clearing, netting, recon, dispute, proof,
batch, migration. The judge passes only when every test in every suite passes.

## Module contract

Shared conventions: canonical JSON is `json.dumps(obj, sort_keys=True, separators=(",", ":"))`;
`h(obj)` is SHA-256 hex of its ASCII bytes; integer cents are used everywhere; errors raise
`RingError(code, message)` from `common.py` with the codes named below.

### permits.py - consortium membership

- `sign_certificate(key, payload)` = HMAC-SHA256(key, canonical(payload)) hex.
- `OperatorRegistry(key)`: `enroll(op)` verifies the HMAC signature, subject equals
  `op["id"]`, `op["fingerprint"]` equals the first 16 hex chars of SHA-256(canonical(payload)),
  roles are a non-empty subset of VALID_ROLES, then stores id, alliance, roles, active,
  fingerprint, not_after.
- `revoke(op_id)` marks the operator inactive (UNKNOWN_OPERATOR if absent).
- `authorize(op_id, role, alliance, epoch=None)`: UNAUTHORIZED for unknown/inactive,
  cross-alliance access, or ungranted role; CERT_EXPIRED when epoch > not_after.

### periods.py - settlement period book

- `PeriodBook.post(period, entry)` assigns id `"<period>#0001"` (sequence across entries),
  stamps period and defaults `frozen=False`, `reversal_of=None`, `dispute_case=None`;
  posting into a closed period raises PERIOD_CLOSED.
- `close(period, at)` closes an open period; `reopen` on a closed period raises
  PERIOD_CLOSED; on an open period raises NOT_CLOSED.
- `entries(period)`, `find(entry_id)`; `reverse(period, original_id, reason, at)` appends a
  `kind="reversal"` entry with negated amount, `reversal_of=original_id`, `frozen=False`;
  reversals are allowed after the period is closed.

### cdr.py - CDR normalisation

- `normalize_number(raw)` keeps digits and requires at least 8.
- `operator_of(number, prefixes)`: numbers starting with `9` map to `EXTERNAL`;
  otherwise the longest matching prefix wins; no match raises UNKNOWN_OPERATOR.
- `parse_offset(tz_text)` parses `+HH:MM` / `-HH:MM` (BAD_TZ otherwise).
- `normalize_cdr(raw, prefixes, operator_tz)`: service voice/sms/data; caller/callee
  normalised and mapped; timezone from `raw["tz"]` (UTC prefix stripped) or the caller
  operator default; start converted to UTC; quantity is duration_sec for voice, 1 for
  sms, volume_kb for data (BAD_QUANTITY when <= 0); end_utc = start + duration_sec
  (data: end_utc = start_utc); dedupe key = h({caller, callee, start, service, quantity});
  visited defaults to caller_op; home = caller_op. Bad inputs raise BAD_NUMBER,
  BAD_SERVICE, UNKNOWN_OPERATOR, BAD_TZ or BAD_QUANTITY.
- `normalize_batch(raws, prefixes, operator_tz, seen_keys=None)`: rejects invalid records with
  their error code and duplicates (key already in the shared seen set) with DUPLICATE;
  returns accepted and rejected lists.

### rating.py - rating engine

- Tariff table holds versions: id, service, network_class (onnet/offnet/intl), effective_from,
  tz_offset_min, peak_windows [start_minute, end_minute), tiers [{limit, rate_milli,
  offpeak_rate_milli}]. Rates are milli-cents per unit; cost per portion uses ceiling
  division by 1000 so totals are whole cents.
- `network_class(cdr)`: EXTERNAL on either side -> intl; same operator -> onnet; else offnet.
- `pick_tariff` picks the latest version with effective_from <= time (NO_TARIFF if none).
- `set_tariff_price(table, tariff_id, new_rate_milli, new_offpeak_milli, effective_from, now)`:
  changes take effect at the earliest at 00:00 UTC of the UTC day after `now`, otherwise
  EFFECTIVE_TOO_SOON; appends a version copying base metadata and tiers, updating the first
  tier rates.
- `rate_cdr(cdr, table)`: voice is split at UTC midnight and at each minute boundary so
  peak/off-peak (evaluated in tariff local time) and day-specific tariff versions apply;
  volume tiers accumulate across the whole record (each portion overlapping a tier pays
  ceil(portion * rate / 1000)); voice offpeak uses offpeak_rate_milli; sms is quantity 1 at
  start; data is one segment using rate_milli. Returns record_id, cents, segments
  (start, end, quantity, peak, tariff_id, cents).

### clearing.py, netting.py - roaming and netting

- `settlement_month(utc_iso)` returns YYYY-MM in UTC.
- `clear_roaming(book, cdr, rated, agreements, at)`: non-roaming or EXTERNAL visited returns
  None; agreement key is (visited, home) else NO_AGREEMENT; period is the start month;
  home_cents = round_half_up(visited_cents * fx_milli, 1000); home_share =
  round_half_up(home_cents * return_bps, 10000); visited_share = home_cents - home_share;
  posts a roaming_split entry debtor=visited creditor=home amount=home_share and returns
  period, amounts and entry.
- `compute_netting(book, period)`: ignores frozen entries and non-netting kinds (only
  settlement, roaming_split, reversal, dispute_correction count; adjustments do not).
  Bilateral netting first: for each unordered pair net = payable(a->b) - payable(b->a);
  the larger net direction becomes a bilateral obligation. Then each party's net position
  (receivable minus payable) is offset through the clearing house: positive produces a
  single_sided receivable, negative a single_sided payable of the absolute amount.
  Returns period, bilateral, single_sided, counted_entries, single_sided_total_cents.

### recon.py - three-source reconciliation

- `reconcile(cdrs, rated_map, book, period, tariffs, threshold_cents=0)`: recompute expected
  cents from CDR and tariffs; ledger sum covers settlement and adjustment entries sharing
  the CDR record_id. Status order: missing rated or rated != expected -> rating_mismatch;
  more than one settlement entry -> duplicate; no settlement entry and ledger differs ->
  missing_ledger; ledger equals expected -> ok; else amount_diff with diff_cents.
  missing_ledger posts an adjustment of the expected amount. amount_diff with
  |diff| <= threshold posts an adjustment of -diff; above threshold is flagged. rating_mismatch,
  duplicate and above-threshold differences are flagged. Every adjustment records a trail
  (reason, before_cents, after_cents, expected_cents, threshold_cents). Returns period,
  items, adjustments (ids), flagged, ok (no flagged items), automatic.
- `approve_adjustment(book, period, ref, amount_cents, reason, approver)`: approver required
  (APPROVER_REQUIRED), posts a manual adjustment with trail approver and manual=True.

### dispute.py - disputes and case file

- `open_dispute(book, cases, case_id, entry_ids, reason, at)`: DUPLICATE_CASE if the case
  exists; NOT_FOUND for unknown entries; marks entries frozen with dispute_case and writes
  a first history step (event open, entries, reason, prev GENESIS, hash = h(step without
  hash)); case state open.
- `adjudicate(book, cases, case_id, decisions, adjudicator, at)`: NOT_FOUND / CASE_CLOSED,
  entries must be frozen (NOT_FROZEN). outcome overturn reverses the entry (reversal stays
  frozen and tagged with the case) and posts dispute_correction with new_amount_cents;
  uphold unfreezes the entry. Unknown outcome raises BAD_DECISION. Appends a history step
  linked with prev = previous step hash and sets state closed.
- `verify_case_history(case)`: recomputes the hash chain (prev must link, hash must match).

### proof.py - Merkle, state roots, audit sampling

- Leaf hash = SHA-256(0x00 || canonical(leaf)); node hash = SHA-256(0x01 || left_bytes ||
  right_bytes); odd nodes are promoted unchanged; empty tree root = SHA-256(0x00).
- `merkle_root(leaves)`, `merkle_proof(leaves, index)` (INDEX_OUT_OF_RANGE), `verify_merkle`
  (False for tampered leaf/root or wrong sibling side).
- `state_root(state) = h(state)`; `apply_txs(state, txs)` returns a new state applying
  set/del transactions (BAD_TX otherwise).
- `audit_sample(entries, seed, count)` = sorted random.Random(seed).sample of indices.

### batch.py - incremental settlement batches

- `BatchStore(confirm_depth=2)`: blocks, applied map, seq = -1. `submit(batch)`:
  - same batch_id and same content hash -> {status: duplicate_ignored, height: existing height}
    without adding a block;
  - same batch_id different content -> BATCH_CONFLICT;
  - seq <= current seq -> REPLAY_REJECTED; otherwise appends block {height, batch_id, seq,
    entries, content_hash} and returns {status: applied, height}.
- `rollback(height)`: BAD_HEIGHT outside 1..head-1; height <= head - confirm_depth raises
  CONFIRMED; otherwise removes blocks above height, forgets their batch ids, restores seq to
  the last remaining block's seq (or -1) and returns rolled_back, head, seq.

### migration.py - legacy chain to CometBFT 0.38 and SDK 0.50 store schema

Legacy Tendermint 0.34 block: header {chain_id, height, time, validators_hash,
next_validators_hash, data_hash, app_hash, last_block_id{hash, ...}}, validators, next_validators,
txs, votes [{validator, type, ...}]. A block's validators_hash is
h(sorted([{address, power}])) (order independent). Legacy block hash is
h({chain_id, height, validators_hash, data_hash, app_hash}). data_hash = merkle_root(txs).
app_hash = state_root of the state after applying the block txs to the previous state.

- `verify_legacy_block(legacy, prev_block=None, prev_state=None, expected_validators=None)`
  checks height > 0, both validator hashes, expected_validators two-thirds linkage
  (VALIDATOR_LINK_BROKEN), positive total power (BAD_VALIDATOR_SET), prefix votes: type 2
  only, voter in validator set, no duplicate voter (INVALID_VOTE), precommit power * 3 >=
  total power * 2 (NO_QUORUM), height 1 with genesis parent hash or height = prev + 1 and
  last_block_id.hash = legacy_block_hash(prev header) (HEIGHT_NOT_MONOTONIC / LINK_BROKEN),
  data_hash (DATA_HASH_MISMATCH) and recomputed state root vs app_hash (STATE_ROOT_MISMATCH).
  Returns the new state.
- `upgrade_block(legacy, prev_comet=None, prev_state=None, expected_validators=None)` returns
  {block, state} where block.header has consensus_version "cometbft-0.38", the same hashes,
  app_hash = state root, state_root = state_root(new state), last_block_id.hash =
  comet_block_hash(previous comet block) or the all-zero genesis hash, validators and
  next_validators normalised and sorted by address, commit precommits carrying validator,
  power and type. comet_block_hash(block) = h({chain_id, height, validators_hash, data_hash,
  app_hash, last: header.last_block_id.hash}).
- `migrate_chain(legacy_blocks, genesis_state=None, chain_id=None)` verifies CHAIN_ID_MISMATCH
  when chain_id is given, migrates sequentially enforcing next_validators linkage, and
  returns blocks, height, state, state_root, tip_hash, legacy_read_only True.
- `LegacyChainRO(legacy_blocks)`: height(), blocks(), block(height) (BAD_HEIGHT) return copies;
  write(...) raises READ_ONLY.
- `migrate_store_keys(store)`: keys without "|" of form module/kind/rest map through
  MODULE_RENAMES acc->auth, supply->bank, bank->bank, distr->distribution, staking->staking,
  slashing->slashing, gov->gov, mint->mint to "module|kind|rest|s2" with value {schema: 2,
  module, source_key, payload}. Unknown modules go to "legacy|module|kind|rest|s2" and are
  counted as preserved; migrated counts renamed keys; idempotent is False once any legacy
  key was migrated. Collisions raise KEY_COLLISION; malformed keys BAD_KEY. Keys already
  containing "|" are copied unchanged. Running it again on the output returns an identical
  store with idempotent True.
- `dual_write_reconcile(legacy_entries, new_entries)`: entries have key and amount_cents;
  compares per-key sums; returns ok, missing_in_new, extra_in_new, amount_mismatch.
- `cutover(legacy_blocks, legacy_store, legacy_entries, new_entries, genesis_state=None,
  chain_id=None)`: freezes through LegacyChainRO (write must raise READ_ONLY, else
  LEGACY_NOT_FROZEN), migrates chain and store, reconciles dual write (DUAL_WRITE_MISMATCH
  if divergent), returns cutover True with tip_height, tip_hash, state_root, store_report,
  dual_write, new_store_keys.
- `cross_chain_reconcile(a_log, b_log, bridges)`: verifies merkle_root(entries) == root for
  both logs (LOG_TAMPERED), matches bridges [{transfer_id}] by ref on both logs; returns ok,
  matched, unmatched, amount_mismatch, a_root, b_root.

## Deliverable

Only the package under `ringledger/` is graded. Logs and supplied data stay read-only.
The container has no network access and no package installation step.
