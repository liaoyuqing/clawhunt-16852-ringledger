# SPDX-License-Identifier: Apache-2.0
"""Ten judge suites for the RingLedger migration and settlement lab."""
import copy
import hashlib
import unittest

import fixtures as fx
from ringledger import batch, cdr, clearing, dispute, migration, netting, permits, periods, proof, rating, recon, common
from ringledger.common import RingError


class SuiteBase(unittest.TestCase):
    def code(self, expected, fn, *args, **kwargs):
        with self.assertRaises(RingError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, expected)


class TestSuite01Permits(SuiteBase):
    def setUp(self):
        self.reg = permits.OperatorRegistry(fx.CONSORTIUM_KEY)
        for op in fx.registry_ops():
            self.reg.enroll(op)

    def test_enroll_and_authorize(self):
        op = self.reg.authorize("OP-A", "validator", "alpha")
        self.assertEqual(op["id"], "OP-A")
        self.assertIn("proposer", op["roles"])
        self.assertEqual(op["alliance"], "alpha")

    def test_inactive_operator_rejected(self):
        self.reg.revoke("OP-A")
        self.code("UNAUTHORIZED", self.reg.authorize, "OP-A", "validator", "alpha")

    def test_cross_alliance_rejected(self):
        self.code("UNAUTHORIZED", self.reg.authorize, "OP-C", "validator", "alpha")
        self.code("UNAUTHORIZED", self.reg.authorize, "OP-A", "validator", "beta")

    def test_role_not_granted_rejected(self):
        self.code("UNAUTHORIZED", self.reg.authorize, "OP-D", "proposer", "alpha")

    def test_tampered_certificate_rejected(self):
        op = fx.make_op("OP-A", "alpha", ["validator", "precommit"])
        op["certificate"]["payload"]["roles"].append("proposer")
        reg = permits.OperatorRegistry(fx.CONSORTIUM_KEY)
        self.code("BAD_CERTIFICATE", reg.enroll, op)
        op_sig = fx.make_op("OP-A", "alpha", ["validator", "precommit"])
        op_sig["certificate"]["signature"] = "00" * 32
        self.code("BAD_CERTIFICATE", reg.enroll, op_sig)

    def test_expired_certificate_rejected(self):
        self.reg.authorize("OP-E", "validator", "alpha", epoch=50)
        self.code("CERT_EXPIRED", self.reg.authorize, "OP-E", "validator", "alpha", epoch=101)

    def test_unknown_operator_rejected(self):
        self.code("UNAUTHORIZED", self.reg.authorize, "OP-Z", "validator", "alpha")


class TestSuite02Cdr(SuiteBase):
    def setUp(self):
        self.prefixes = dict(fx.PREFIXES)
        self.tz = dict(fx.OPERATOR_TZ)

    def raw(self, **kw):
        base = {"record_id": "R1", "service": "voice", "caller": "10010000001", "callee": "10020000002",
                "start_local": "2026-01-10T23:30:00", "tz": "+08:00", "duration_sec": 3900}
        base.update(kw)
        return base

    def test_voice_normalized_to_utc(self):
        out = cdr.normalize_cdr(self.raw(), self.prefixes, self.tz)
        self.assertEqual(out["start_utc"], "2026-01-10T15:30:00Z")
        self.assertEqual(out["end_utc"], "2026-01-10T16:35:00Z")
        self.assertEqual(out["caller_op"], "OP-A")
        self.assertEqual(out["callee_op"], "OP-B")
        self.assertEqual(out["quantity"], 3900)
        self.assertEqual(out["duration" if False else "service"], "voice")

    def test_negative_offset_timezone(self):
        out = cdr.normalize_cdr(self.raw(tz="-05:00", start_local="2026-01-10T20:00:00", duration_sec=60), self.prefixes, self.tz)
        self.assertEqual(out["start_utc"], "2026-01-11T01:00:00Z")

    def test_operator_default_timezone(self):
        out = cdr.normalize_cdr({"record_id": "R2", "service": "voice", "caller": "10020000001",
                                 "callee": "10030000001", "start_local": "2026-01-10T20:00:00", "duration_sec": 60},
                                self.prefixes, self.tz)
        self.assertEqual(out["start_utc"], "2026-01-11T01:00:00Z")

    def test_duplicate_rejected(self):
        batch_out = cdr.normalize_batch([self.raw(record_id="R1"), self.raw(record_id="R1-dup")], self.prefixes, self.tz)
        self.assertEqual(len(batch_out["accepted"]), 1)
        self.assertEqual(batch_out["rejected"][0]["reason"], "DUPLICATE")

    def test_dedupe_includes_quantity(self):
        batch_out = cdr.normalize_batch([self.raw(record_id="R1"), self.raw(record_id="R2", duration_sec=3901)], self.prefixes, self.tz)
        self.assertEqual(len(batch_out["accepted"]), 2)
        self.assertEqual(batch_out["rejected"], [])

    def test_longest_prefix_wins(self):
        prefixes = {"100": "OP-Z", "1001": "OP-A", "1002": "OP-B"}
        self.assertEqual(cdr.operator_of("10010000001", prefixes), "OP-A")
        self.assertEqual(cdr.operator_of("10039999999", prefixes), "OP-Z")

    def test_external_and_bad_numbers(self):
        out = cdr.normalize_cdr(self.raw(callee="90000000001", record_id="RX"), self.prefixes, self.tz)
        self.assertEqual(out["callee_op"], "EXTERNAL")
        out2 = cdr.normalize_batch([self.raw(caller="12"), self.raw(caller="77770000001", record_id="RY")], self.prefixes, self.tz)
        reasons = sorted(r["reason"] for r in out2["rejected"])
        self.assertEqual(reasons, ["BAD_NUMBER", "UNKNOWN_OPERATOR"])


class TestSuite03Rating(SuiteBase):
    def setUp(self):
        self.table = fx.base_tariffs()

    def test_peak_window(self):
        res = rating.rate_cdr(fx.make_cdr(callee_op="OP-A", start_utc="2026-01-10T00:00:00Z", quantity=10), self.table)
        self.assertEqual(res["cents"], 30)
        self.assertTrue(all(s["peak"] for s in res["segments"]))

    def test_offpeak_window(self):
        res = rating.rate_cdr(fx.make_cdr(callee_op="OP-A", start_utc="2026-01-10T11:00:00Z", quantity=10), self.table)
        self.assertEqual(res["cents"], 15)
        self.assertTrue(all(not s["peak"] for s in res["segments"]))

    def test_cumulative_tiers_cross_minute_segments(self):
        res = rating.rate_cdr(fx.make_cdr(callee_op="OP-A", start_utc="2026-01-10T00:00:00Z", quantity=100), self.table)
        self.assertEqual([s["quantity"] for s in res["segments"]], [60, 40])
        self.assertEqual([s["cents"] for s in res["segments"]], [180, 80])
        self.assertEqual(res["cents"], 260)

    def test_integer_cent_rounding(self):
        table = fx.flat_rate_tariffs(2500)
        res = rating.rate_cdr(fx.make_cdr(callee_op="OP-A", start_utc="2026-01-10T00:00:00Z", quantity=7), table)
        self.assertEqual(res["cents"], 18)

    def test_midnight_split_and_next_day_price(self):
        newv = rating.set_tariff_price(self.table, "voice-onnet", 2000, 1000, "2026-01-11T00:00:00Z", "2026-01-10T10:00:00Z")
        self.assertEqual(newv["tiers"][0]["rate_milli"], 2000)
        res = rating.rate_cdr(fx.make_cdr(callee_op="OP-A", start_utc="2026-01-10T23:59:55Z", quantity=10), self.table)
        self.assertEqual(len(res["segments"]), 2)
        self.assertEqual([s["cents"] for s in res["segments"]], [8, 10])
        self.assertEqual(res["cents"], 18)
        self.assertFalse(res["segments"][0]["peak"])
        self.assertTrue(res["segments"][1]["peak"])

    def test_price_change_effective_too_soon(self):
        self.code("EFFECTIVE_TOO_SOON", rating.set_tariff_price, self.table, "voice-onnet", 4000, 2000, "2026-01-10T12:00:00Z", "2026-01-10T10:00:00Z")
        self.code("EFFECTIVE_TOO_SOON", rating.set_tariff_price, self.table, "voice-onnet", 4000, 2000, "2026-01-10T23:45:00Z", "2026-01-10T23:30:00Z")

    def test_network_class_and_service_rates(self):
        on = rating.rate_cdr(fx.make_cdr(callee_op="OP-A", start_utc="2026-01-10T00:00:00Z", quantity=10), self.table)
        off = rating.rate_cdr(fx.make_cdr(callee_op="OP-B", start_utc="2026-01-10T00:00:00Z", quantity=10), self.table)
        intl = rating.rate_cdr(fx.make_cdr(callee_op="EXTERNAL", start_utc="2026-01-10T00:00:00Z", quantity=10), self.table)
        self.assertEqual((on["cents"], off["cents"], intl["cents"]), (30, 50, 60))
        sms = rating.rate_cdr(fx.make_cdr(service="sms", callee_op="OP-B", start_utc="2026-01-10T00:00:00Z", quantity=1), self.table)
        self.assertEqual(sms["cents"], 8)
        data = rating.rate_cdr(fx.make_cdr(service="data", callee_op="OP-A", start_utc="2026-01-10T00:00:00Z", quantity=1500), self.table)
        self.assertEqual(data["cents"], 1262)
        data_intl = rating.rate_cdr(fx.make_cdr(service="data", callee_op="EXTERNAL", start_utc="2026-01-10T00:00:00Z", quantity=100), self.table)
        self.assertEqual(data_intl["cents"], 500)

    def test_no_tariff_for_unknown_class_window(self):
        self.code("NO_TARIFF", rating.rate_cdr, fx.make_cdr(callee_op="EXTERNAL", start_utc="2025-12-31T23:00:00Z", quantity=10), self.table)


class TestSuite04Clearing(SuiteBase):
    def setUp(self):
        self.book = periods.PeriodBook()
        self.agreements = {("OP-B", "OP-A"): {"fx_milli": 1500, "return_bps": 3333}}
        self.cdr = fx.make_cdr(record_id="R1", caller_op="OP-A", callee_op="OP-B", start_utc="2026-01-10T00:00:00Z", quantity=10, visited="OP-B")
        self.rated = {"record_id": "R1", "cents": 101, "segments": []}

    def test_fx_round_half_up(self):
        out = clearing.clear_roaming(self.book, self.cdr, self.rated, self.agreements, "2026-02-01T00:00:00Z")
        self.assertEqual(out["home_cents"], 152)

    def test_return_share_rounding_and_entry(self):
        out = clearing.clear_roaming(self.book, self.cdr, self.rated, self.agreements, "2026-02-01T00:00:00Z")
        self.assertEqual(out["home_share"], 51)
        self.assertEqual(out["visited_share"], 101)
        self.assertEqual(out["home_share"] + out["visited_share"], out["home_cents"])
        self.assertEqual(out["entry"]["debtor"], "OP-B")
        self.assertEqual(out["entry"]["creditor"], "OP-A")
        self.assertEqual(out["entry"]["amount_cents"], 51)
        self.assertEqual(out["entry"]["kind"], "roaming_split")
        self.assertEqual(out["period"], "2026-01")

    def test_cross_month_boundary_uses_start_month(self):
        cdr = fx.make_cdr(record_id="R2", caller_op="OP-A", callee_op="OP-B", start_utc="2026-01-31T23:55:00Z", quantity=600, visited="OP-B")
        out = clearing.clear_roaming(self.book, cdr, {"cents": 100}, self.agreements, "2026-02-01T00:00:00Z")
        self.assertEqual(cdr["end_utc"], "2026-02-01T00:05:00Z")
        self.assertEqual(out["period"], "2026-01")

    def test_non_roaming_and_missing_agreement(self):
        local = fx.make_cdr(record_id="R3", caller_op="OP-A", callee_op="OP-B", visited="OP-A")
        self.assertIsNone(clearing.clear_roaming(self.book, local, {"cents": 30}, self.agreements, "2026-02-01T00:00:00Z"))
        cdr_c = fx.make_cdr(record_id="R4", caller_op="OP-A", callee_op="OP-C", visited="OP-C")
        self.code("NO_AGREEMENT", clearing.clear_roaming, self.book, cdr_c, {"cents": 30}, self.agreements, "2026-02-01T00:00:00Z")

    def test_closed_period_rejects_new_split_but_allows_reversal(self):
        out = clearing.clear_roaming(self.book, self.cdr, self.rated, self.agreements, "2026-02-01T00:00:00Z")
        self.book.close("2026-01", "2026-02-01T00:00:00Z")
        cdr2 = fx.make_cdr(record_id="R9", caller_op="OP-A", callee_op="OP-B", start_utc="2026-01-20T00:00:00Z", quantity=10, visited="OP-B")
        self.code("PERIOD_CLOSED", clearing.clear_roaming, self.book, cdr2, {"cents": 101}, self.agreements, "2026-02-02T00:00:00Z")
        rev = self.book.reverse("2026-01", out["entry"]["id"], "late correction", "2026-02-02T00:00:00Z")
        self.assertEqual(rev["amount_cents"], -51)
        self.assertEqual(rev["reversal_of"], out["entry"]["id"])


class TestSuite05Netting(SuiteBase):
    def setUp(self):
        self.book = periods.PeriodBook()
        self.period = "2026-01"

    def post(self, debtor, creditor, amount):
        return self.book.post(self.period, {"kind": "settlement", "debtor": debtor, "creditor": creditor, "amount_cents": amount, "ref": debtor + "-" + creditor})

    def test_bilateral_first(self):
        self.post("OP-A", "OP-B", 100)
        self.post("OP-B", "OP-A", 70)
        out = netting.compute_netting(self.book, self.period)
        self.assertEqual(out["bilateral"], [{"debtor": "OP-A", "creditor": "OP-B", "amount_cents": 30}])
        self.assertEqual({"party": "OP-A", "direction": "payable", "amount_cents": 30} in out["single_sided"], True)
        self.assertEqual({"party": "OP-B", "direction": "receivable", "amount_cents": 30} in out["single_sided"], True)

    def test_bilateral_direction(self):
        self.post("OP-A", "OP-B", 40)
        self.post("OP-B", "OP-A", 100)
        out = netting.compute_netting(self.book, self.period)
        self.assertEqual(out["bilateral"], [{"debtor": "OP-B", "creditor": "OP-A", "amount_cents": 60}])

    def test_multilateral_clearing_house_offset(self):
        self.post("OP-A", "OP-B", 30)
        self.post("OP-B", "OP-C", 20)
        self.post("OP-C", "OP-A", 10)
        out = netting.compute_netting(self.book, self.period)
        self.assertEqual(len(out["bilateral"]), 3)
        ss = {item["party"]: (item["direction"], item["amount_cents"]) for item in out["single_sided"]}
        self.assertEqual(ss["OP-A"], ("payable", 20))
        self.assertEqual(ss["OP-B"], ("receivable", 10))
        self.assertEqual(ss["OP-C"], ("receivable", 10))
        self.assertEqual(out["single_sided_total_cents"], 40)

    def test_frozen_entry_excluded(self):
        e = self.post("OP-A", "OP-B", 50)
        e["frozen"] = True
        out = netting.compute_netting(self.book, self.period)
        self.assertEqual(out["bilateral"], [])
        self.assertEqual(out["single_sided"], [])
        self.assertEqual(out["counted_entries"], 0)

    def test_close_blocks_posting_and_reopen(self):
        e = self.post("OP-A", "OP-B", 50)
        self.book.close(self.period, "2026-02-01T00:00:00Z")
        self.code("PERIOD_CLOSED", self.post, "OP-A", "OP-B", 10)
        self.code("PERIOD_CLOSED", self.book.reopen, self.period, "2026-02-02T00:00:00Z")
        rev = self.book.reverse(self.period, e["id"], "fix", "2026-02-02T00:00:00Z")
        self.assertEqual(rev["amount_cents"], -50)


class TestSuite06Recon(SuiteBase):
    def setUp(self):
        self.table = fx.base_tariffs()
        self.book = periods.PeriodBook()
        self.period = "2026-01"
        self.cdr = fx.make_cdr(record_id="R1", caller_op="OP-A", callee_op="OP-A", start_utc="2026-01-10T00:00:00Z", quantity=10)

    def post_settlement(self, ref, amount):
        return self.book.post(self.period, {"kind": "settlement", "debtor": "OP-A", "creditor": "OP-B", "amount_cents": amount, "ref": ref})

    def test_reconcile_clean(self):
        self.post_settlement("R1", 30)
        out = recon.reconcile([self.cdr], {"R1": 30}, self.book, self.period, self.table, threshold_cents=3)
        self.assertTrue(out["ok"])
        self.assertEqual(out["adjustments"], [])
        self.assertEqual(out["flagged"], [])
        self.assertEqual(out["items"][0]["status"], "ok")
        self.assertEqual(out["items"][0]["ledger_cents"], 30)

    def test_missing_ledger_creates_adjustment_with_trail(self):
        out = recon.reconcile([self.cdr], {"R1": 30}, self.book, self.period, self.table, threshold_cents=3)
        self.assertEqual(out["items"][0]["status"], "missing_ledger")
        self.assertEqual(len(out["adjustments"]), 1)
        self.assertTrue(out["ok"])
        adj = self.book.find(out["adjustments"][0])
        self.assertEqual(adj["kind"], "adjustment")
        self.assertEqual(adj["amount_cents"], 30)
        self.assertEqual(adj["trail"]["reason"], "missing_ledger")
        self.assertEqual(adj["trail"]["before_cents"], 0)
        self.assertEqual(adj["trail"]["after_cents"], 30)
        again = recon.reconcile([self.cdr], {"R1": 30}, self.book, self.period, self.table, threshold_cents=3)
        self.assertTrue(again["ok"])
        self.assertEqual(again["items"][0]["status"], "ok")

    def test_amount_diff_within_threshold_auto_adjusts(self):
        self.post_settlement("R1", 33)
        out = recon.reconcile([self.cdr], {"R1": 30}, self.book, self.period, self.table, threshold_cents=3)
        self.assertEqual(out["items"][0]["status"], "amount_diff")
        self.assertEqual(out["items"][0]["diff_cents"], 3)
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["adjustments"]), 1)
        adj = self.book.find(out["adjustments"][0])
        self.assertEqual(adj["amount_cents"], -3)
        self.assertEqual(adj["trail"]["reason"], "within_threshold")
        self.assertEqual(adj["trail"]["before_cents"], 33)
        self.assertEqual(adj["trail"]["after_cents"], 30)
        again = recon.reconcile([self.cdr], {"R1": 30}, self.book, self.period, self.table, threshold_cents=3)
        self.assertTrue(again["ok"])

    def test_amount_diff_above_threshold_flagged(self):
        self.post_settlement("R1", 35)
        out = recon.reconcile([self.cdr], {"R1": 30}, self.book, self.period, self.table, threshold_cents=3)
        self.assertFalse(out["ok"])
        self.assertEqual(out["adjustments"], [])
        self.assertEqual(out["flagged"][0]["ref"], "R1")
        self.assertEqual(out["flagged"][0]["diff_cents"], 5)

    def test_rating_source_mismatch_flagged(self):
        self.post_settlement("R1", 30)
        out = recon.reconcile([self.cdr], {"R1": 25}, self.book, self.period, self.table, threshold_cents=3)
        self.assertEqual(out["items"][0]["status"], "rating_mismatch")
        self.assertFalse(out["ok"])

    def test_duplicate_ledger_entry_flagged(self):
        self.post_settlement("R1", 30)
        self.post_settlement("R1", 30)
        out = recon.reconcile([self.cdr], {"R1": 30}, self.book, self.period, self.table, threshold_cents=3)
        self.assertEqual(out["items"][0]["status"], "duplicate")
        self.assertFalse(out["ok"])
        self.assertEqual(out["adjustments"], [])

    def test_manual_adjustment_requires_approver(self):
        self.code("APPROVER_REQUIRED", recon.approve_adjustment, self.book, self.period, "R1", -5, "manual", "")
        entry = recon.approve_adjustment(self.book, self.period, "R1", -5, "manual", "OP-C")
        self.assertEqual(entry["trail"]["approver"], "OP-C")
        self.assertTrue(entry["trail"]["manual"])


class TestSuite07Dispute(SuiteBase):
    def setUp(self):
        self.book = periods.PeriodBook()
        self.cases = {}
        self.e1 = self.book.post("2026-01", {"kind": "settlement", "debtor": "OP-A", "creditor": "OP-B", "amount_cents": 100, "ref": "R1"})
        self.e2 = self.book.post("2026-01", {"kind": "settlement", "debtor": "OP-B", "creditor": "OP-C", "amount_cents": 50, "ref": "R2"})

    def test_open_freezes_entries(self):
        case = dispute.open_dispute(self.book, self.cases, "CASE-1", [self.e1["id"]], "overcharge", "2026-02-01T00:00:00Z")
        self.assertTrue(self.e1["frozen"])
        self.assertEqual(self.e1["dispute_case"], "CASE-1")
        self.assertEqual(case["state"], "open")
        self.assertEqual(len(case["history"]), 1)
        self.assertTrue(dispute.verify_case_history(case))

    def test_frozen_entry_excluded_from_netting(self):
        dispute.open_dispute(self.book, self.cases, "CASE-1", [self.e1["id"]], "overcharge", "2026-02-01T00:00:00Z")
        out = netting.compute_netting(self.book, "2026-01")
        self.assertEqual(out["bilateral"], [{"debtor": "OP-B", "creditor": "OP-C", "amount_cents": 50}])

    def test_overturn_creates_reversal_and_correction(self):
        dispute.open_dispute(self.book, self.cases, "CASE-1", [self.e1["id"]], "overcharge", "2026-02-01T00:00:00Z")
        case = dispute.adjudicate(self.book, self.cases, "CASE-1", [{"entry_id": self.e1["id"], "outcome": "overturn", "new_amount_cents": 60}], "OP-C", "2026-02-02T00:00:00Z")
        self.assertEqual(case["state"], "closed")
        entries = self.book.entries("2026-01")
        rev = [e for e in entries if e["kind"] == "reversal"][0]
        corr = [e for e in entries if e["kind"] == "dispute_correction"][0]
        self.assertEqual(rev["amount_cents"], -100)
        self.assertEqual(rev["reversal_of"], self.e1["id"])
        self.assertEqual(rev["dispute_case"], "CASE-1")
        self.assertEqual(corr["amount_cents"], 60)
        self.assertEqual(corr["debtor"], "OP-A")
        self.assertEqual(corr["creditor"], "OP-B")
        self.assertTrue(self.e1["frozen"])
        out = netting.compute_netting(self.book, "2026-01")
        self.assertEqual(out["bilateral"], [{"debtor": "OP-A", "creditor": "OP-B", "amount_cents": 60},
                                            {"debtor": "OP-B", "creditor": "OP-C", "amount_cents": 50}])

    def test_uphold_unfreezes_without_reversal(self):
        dispute.open_dispute(self.book, self.cases, "CASE-1", [self.e1["id"]], "query", "2026-02-01T00:00:00Z")
        case = dispute.adjudicate(self.book, self.cases, "CASE-1", [{"entry_id": self.e1["id"], "outcome": "uphold"}], "OP-C", "2026-02-02T00:00:00Z")
        self.assertFalse(self.e1["frozen"])
        self.assertEqual(case["state"], "closed")
        kinds = [e["kind"] for e in self.book.entries("2026-01")]
        self.assertNotIn("reversal", kinds)
        self.assertNotIn("dispute_correction", kinds)
        out = netting.compute_netting(self.book, "2026-01")
        self.assertEqual(out["bilateral"], [{"debtor": "OP-A", "creditor": "OP-B", "amount_cents": 100},
                                            {"debtor": "OP-B", "creditor": "OP-C", "amount_cents": 50}])

    def test_history_chain_detects_tamper(self):
        dispute.open_dispute(self.book, self.cases, "CASE-1", [self.e1["id"]], "query", "2026-02-01T00:00:00Z")
        case = dispute.adjudicate(self.book, self.cases, "CASE-1", [{"entry_id": self.e1["id"], "outcome": "uphold"}], "OP-C", "2026-02-02T00:00:00Z")
        self.assertEqual(len(case["history"]), 2)
        self.assertTrue(dispute.verify_case_history(case))
        tampered = copy.deepcopy(case)
        tampered["history"][1]["adjudicator"] = "OP-A"
        self.assertFalse(dispute.verify_case_history(tampered))

    def test_closed_case_and_unknown_entry(self):
        dispute.open_dispute(self.book, self.cases, "CASE-1", [self.e1["id"]], "query", "2026-02-01T00:00:00Z")
        self.code("NOT_FOUND", dispute.adjudicate, self.book, self.cases, "CASE-1", [{"entry_id": "missing", "outcome": "uphold"}], "OP-C", "2026-02-02T00:00:00Z")
        dispute.adjudicate(self.book, self.cases, "CASE-1", [{"entry_id": self.e1["id"], "outcome": "uphold"}], "OP-C", "2026-02-02T00:00:00Z")
        self.code("CASE_CLOSED", dispute.adjudicate, self.book, self.cases, "CASE-1", [{"entry_id": self.e1["id"], "outcome": "uphold"}], "OP-C", "2026-02-03T00:00:00Z")


class TestSuite08Proof(SuiteBase):
    def test_merkle_root_matches_fixture(self):
        leaves = [{"a": 1}, {"b": 2}, {"c": 3}, {"d": 4}]
        self.assertEqual(proof.merkle_root(leaves), fx.merkle(leaves))
        leaves5 = leaves + [{"e": 5}]
        self.assertEqual(proof.merkle_root(leaves5), fx.merkle(leaves5))
        self.assertEqual(proof.merkle_root([]), hashlib.sha256(b"\x00").hexdigest())

    def test_all_merkle_proofs_verify(self):
        for n in (4, 5):
            leaves = [{"i": i} for i in range(n)]
            root = proof.merkle_root(leaves)
            for idx in range(n):
                pf = proof.merkle_proof(leaves, idx)
                self.assertTrue(proof.verify_merkle(root, leaves[idx], pf), "index %d of %d" % (idx, n))
            self.code("INDEX_OUT_OF_RANGE", proof.merkle_proof, leaves, n)

    def test_tampered_leaf_or_root_rejected(self):
        leaves = [{"a": 1}, {"b": 2}, {"c": 3}, {"d": 4}]
        root = proof.merkle_root(leaves)
        pf = proof.merkle_proof(leaves, 1)
        self.assertTrue(proof.verify_merkle(root, leaves[1], pf))
        self.assertFalse(proof.verify_merkle(root, {"b": 999}, pf))
        self.assertFalse(proof.verify_merkle("00" * 32, leaves[1], pf))
        bad = copy.deepcopy(pf)
        bad["siblings"][0]["side"] = "right"
        self.assertFalse(proof.verify_merkle(root, leaves[1], bad))

    def test_state_root_and_apply_txs(self):
        state = {"k1": 1, "k2": 2}
        r0 = proof.state_root(state)
        tx = [{"type": "set", "key": "k1", "value": 9}]
        new_state = proof.apply_txs(state, tx)
        self.assertEqual(state["k1"], 1)
        self.assertEqual(new_state["k1"], 9)
        self.assertNotEqual(proof.state_root(new_state), r0)
        new_state2 = proof.apply_txs(new_state, [{"type": "del", "key": "k2"}])
        self.assertNotIn("k2", new_state2)
        self.code("BAD_TX", proof.apply_txs, state, [{"type": "add", "key": "k1", "value": 1}])

    def test_audit_sample_reproducible(self):
        entries = list(range(20))
        s1 = proof.audit_sample(entries, 16852, 5)
        s2 = proof.audit_sample(entries, 16852, 5)
        self.assertEqual(s1, s2)
        self.assertEqual(len(s1), 5)
        self.assertEqual(s1, sorted(s1))
        self.assertTrue(all(0 <= i < 20 for i in s1))
        self.assertEqual(len(proof.audit_sample(entries, 1, 50)), 20)

    def test_audit_sample_recompute_with_merkle_proofs(self):
        entries = [{"ref": "R%d" % i, "cents": 10 * (i + 1)} for i in range(6)]
        root = proof.merkle_root(entries)
        idxs = proof.audit_sample(entries, 16852, 3)
        for idx in idxs:
            pf = proof.merkle_proof(entries, idx)
            self.assertTrue(proof.verify_merkle(root, entries[idx], pf))
            self.assertFalse(proof.verify_merkle(root, {"ref": entries[idx]["ref"], "cents": entries[idx]["cents"] + 1}, pf))


class TestSuite09Batch(SuiteBase):
    def b(self, bid, seq, amount=10):
        return {"batch_id": bid, "seq": seq, "entries": [{"debtor": "OP-A", "creditor": "OP-B", "amount_cents": amount, "ref": bid}]}

    def test_apply_batch(self):
        store = batch.BatchStore(confirm_depth=2)
        res = store.submit(self.b("B1", 0))
        self.assertEqual(res, {"status": "applied", "height": 1})
        self.assertEqual(store.head(), 1)
        self.assertEqual(store.seq, 0)

    def test_idempotent_resubmit(self):
        store = batch.BatchStore(confirm_depth=2)
        store.submit(self.b("B1", 0))
        res = store.submit(self.b("B1", 0))
        self.assertEqual(res, {"status": "duplicate_ignored", "height": 1})
        self.assertEqual(store.head(), 1)
        self.assertEqual(len(store.blocks), 1)

    def test_same_id_different_content_conflicts(self):
        store = batch.BatchStore(confirm_depth=2)
        store.submit(self.b("B1", 0, 10))
        self.code("BATCH_CONFLICT", store.submit, self.b("B1", 0, 99))

    def test_replay_of_sequence_rejected(self):
        store = batch.BatchStore(confirm_depth=2)
        store.submit(self.b("B1", 0))
        self.code("REPLAY_REJECTED", store.submit, self.b("B2", 0))
        self.code("REPLAY_REJECTED", store.submit, self.b("B3", -5))
        self.assertEqual(store.head(), 1)
        self.assertEqual(store.submit(self.b("B2", 1))["status"], "applied")
        self.assertEqual(store.seq, 1)

    def test_rollback_inside_unconfirmed_window(self):
        store = batch.BatchStore(confirm_depth=2)
        for i in range(4):
            store.submit(self.b("B%d" % (i + 1), i))
        out = store.rollback(3)
        self.assertEqual(out, {"rolled_back": 1, "head": 3, "seq": 2})
        res = store.submit(self.b("B4", 3))
        self.assertEqual(res, {"status": "applied", "height": 4})
        self.assertEqual(store.seq, 3)

    def test_rollback_beyond_confirm_depth_rejected(self):
        store = batch.BatchStore(confirm_depth=2)
        for i in range(4):
            store.submit(self.b("B%d" % (i + 1), i))
        self.code("CONFIRMED", store.rollback, 2)
        self.code("BAD_HEIGHT", store.rollback, 4)
        self.assertEqual(store.head(), 4)


class TestSuite10Migration(SuiteBase):
    def test_upgrade_single_block_headers(self):
        chain = fx.build_legacy_chain(heights=4)
        out = migration.migrate_chain(chain["blocks"], chain_id="ringledger-1")
        self.assertEqual(out["height"], 4)
        self.assertEqual(out["state_root"], chain["state_root"])
        for i, blk in enumerate(out["blocks"]):
            self.assertEqual(blk["header"]["consensus_version"], "cometbft-0.38")
            self.assertEqual(blk["header"]["height"], i + 1)
            self.assertEqual(blk["header"]["app_hash"], blk["header"]["state_root"])
            self.assertEqual(blk["txs"], chain["blocks"][i]["txs"])
            self.assertEqual(blk["validators"], fx.norm_validators(chain["blocks"][i]["validators"]))
            self.assertEqual(migration.comet_block_hash(blk), out["tip_hash"] if i == 3 else migration.comet_block_hash(out["blocks"][i]))
        self.assertTrue(out["legacy_read_only"])
        self.assertEqual(out["blocks"][1]["header"]["last_block_id"]["hash"], migration.comet_block_hash(out["blocks"][0]))

    def test_validator_set_hash_order_independent(self):
        unsorted = [{"address": "OP-B", "power": 3}, {"address": "OP-A", "power": 4}, {"address": "OP-C", "power": 2}]
        chain = fx.build_legacy_chain(heights=2, validators=unsorted)
        out = migration.migrate_chain(chain["blocks"])
        self.assertEqual(out["height"], 2)
        self.assertEqual(out["blocks"][0]["header"]["validators_hash"], fx.hash_obj(fx.norm_validators(unsorted)))

    def test_insufficient_quorum_rejected(self):
        votes = [[{"validator": "OP-B", "type": 2, "signature": "synthetic-vote"}]]
        chain = fx.build_legacy_chain(heights=1, votes_for=votes)
        self.code("NO_QUORUM", migration.upgrade_block, chain["blocks"][0], None, {}, None)

    def test_bad_validator_hash_rejected(self):
        chain = fx.build_legacy_chain(heights=1)
        block = copy.deepcopy(chain["blocks"][0])
        block["header"]["validators_hash"] = "00" * 32
        self.code("BAD_VALIDATOR_SET", migration.upgrade_block, block, None, {}, None)
        block2 = copy.deepcopy(chain["blocks"][0])
        block2["votes"].append({"validator": "OP-D", "type": 2, "signature": "synthetic"})
        self.code("INVALID_VOTE", migration.upgrade_block, block2, None, {}, None)

    def test_quorum_counts_only_precommits(self):
        votes = [[{"validator": "OP-A", "type": 1, "signature": "synthetic-vote"}, {"validator": "OP-B", "type": 2, "signature": "synthetic-vote"}]]
        chain = fx.build_legacy_chain(heights=1, votes_for=votes)
        self.code("NO_QUORUM", migration.upgrade_block, chain["blocks"][0], None, {}, None)

    def test_state_root_mismatch_rejected(self):
        chain = fx.build_legacy_chain(heights=1)
        block = copy.deepcopy(chain["blocks"][0])
        block["header"]["app_hash"] = "00" * 32
        self.code("STATE_ROOT_MISMATCH", migration.upgrade_block, block, None, {}, None)

    def test_data_hash_and_linkage_rejected(self):
        chain = fx.build_legacy_chain(heights=1)
        block = copy.deepcopy(chain["blocks"][0])
        block["txs"][0]["value"]["cents"] = 999
        self.code("DATA_HASH_MISMATCH", migration.upgrade_block, block, None, {}, None)
        chain2 = fx.build_legacy_chain(heights=2)
        broken = copy.deepcopy(chain2["blocks"])
        broken[1]["header"]["last_block_id"]["hash"] = "00" * 32
        self.code("LINK_BROKEN", migration.migrate_chain, broken)
        broken2 = copy.deepcopy(chain2["blocks"])
        broken2[1]["header"]["height"] = 3
        self.code("HEIGHT_NOT_MONOTONIC", migration.migrate_chain, broken2)

    def test_next_validators_linkage(self):
        v1 = fx.DEFAULT_VALIDATORS
        v2 = [{"address": "OP-A", "power": 4}, {"address": "OP-C", "power": 5}]
        tx_sets = [[{"type": "set", "key": "a", "value": 1}], [{"type": "set", "key": "a", "value": 2}]]
        votes2 = [[{"validator": "OP-A", "type": 2, "signature": "synthetic"}, {"validator": "OP-B", "type": 2, "signature": "synthetic"}], [{"validator": "OP-A", "type": 2, "signature": "synthetic"}, {"validator": "OP-C", "type": 2, "signature": "synthetic"}]]
        chain = fx.build_legacy_chain(heights=2, validators_per_block=[v1, v2], next_per_block=[v2, v2], tx_sets=tx_sets, votes_per_block=votes2)
        out = migration.migrate_chain(chain["blocks"])
        self.assertEqual(out["height"], 2)
        self.assertEqual(migration.validator_set_hash(out["blocks"][1]["validators"]), migration.validator_set_hash(v2))
        broken = fx.build_legacy_chain(heights=2, validators_per_block=[v1, v1], next_per_block=[v2, v1], tx_sets=tx_sets, votes_per_block=votes2)
        self.code("VALIDATOR_LINK_BROKEN", migration.migrate_chain, broken["blocks"])

    def test_store_key_schema_upgrade(self):
        legacy = {"acc/account/OP-A": {"balance": 100}, "supply/balance/OP-B": {"amount": 55}, "custody/record/1": {"ref": "R1"}}
        new_store, report = migration.migrate_store_keys(legacy)
        self.assertEqual(report["migrated"], 2)
        self.assertEqual(report["preserved"], 1)
        self.assertFalse(report["idempotent"])
        self.assertIn("auth|account|OP-A|s2", new_store)
        self.assertIn("bank|balance|OP-B|s2", new_store)
        self.assertIn("legacy|custody|record|1|s2", new_store)
        self.assertTrue(all(v["schema"] == 2 for v in new_store.values()))
        self.assertEqual(new_store["bank|balance|OP-B|s2"]["payload"], {"amount": 55})
        self.assertEqual(new_store["auth|account|OP-A|s2"]["source_key"], "acc/account/OP-A")
        same, report2 = migration.migrate_store_keys(new_store)
        self.assertEqual(same, new_store)
        self.assertTrue(report2["idempotent"])
        self.assertEqual(report2["migrated"], 0)

    def test_store_key_collision_rejected(self):
        legacy = {"supply/balance/OP-B": {"amount": 1}, "bank/balance/OP-B": {"amount": 2}}
        self.code("KEY_COLLISION", migration.migrate_store_keys, legacy)
        migrated = {"bank|balance|OP-B|s2": {"schema": 2}}
        self.code("KEY_COLLISION", migration.migrate_store_keys, {"supply/balance/OP-B": {}, **migrated})

    def test_dual_write_reconcile(self):
        legacy = [{"key": "2026-01:OP-A:OP-B:settlement", "amount_cents": 120}, {"key": "2026-01:OP-B:OP-C:settlement", "amount_cents": 80}]
        new_ok = [dict(e) for e in legacy]
        out = migration.dual_write_reconcile(legacy, new_ok)
        self.assertTrue(out["ok"])
        new_bad = [{"key": "2026-01:OP-A:OP-B:settlement", "amount_cents": 121}, {"key": "2026-01:OP-B:OP-C:settlement", "amount_cents": 80}]
        out2 = migration.dual_write_reconcile(legacy, new_bad)
        self.assertFalse(out2["ok"])
        self.assertEqual(out2["amount_mismatch"][0]["key"], "2026-01:OP-A:OP-B:settlement")
        self.assertEqual(out2["amount_mismatch"][0]["new_cents"], 121)
        out3 = migration.dual_write_reconcile(legacy, new_ok[:1])
        self.assertFalse(out3["ok"])
        self.assertEqual(out3["missing_in_new"], ["2026-01:OP-B:OP-C:settlement"])

    def test_legacy_chain_read_only(self):
        chain = fx.build_legacy_chain(heights=2)
        ro = migration.LegacyChainRO(chain["blocks"])
        self.assertEqual(ro.height(), 2)
        self.assertEqual(ro.block(2)["header"]["height"], 2)
        self.code("READ_ONLY", ro.write, {"op": "set", "key": "x"})
        self.code("BAD_HEIGHT", ro.block, 3)

    def test_cutover_end_to_end(self):
        chain = fx.build_legacy_chain(heights=3)
        legacy = [{"key": "2026-01:OP-A:OP-B:settlement", "amount_cents": 120}, {"key": "2026-01:OP-B:OP-C:settlement", "amount_cents": 80}]
        new = [dict(e) for e in legacy]
        out = migration.cutover(chain["blocks"], {"acc/account/OP-A": {"balance": 1}}, legacy, new, chain_id="ringledger-1")
        self.assertTrue(out["cutover"])
        self.assertEqual(out["tip_height"], 3)
        self.assertEqual(out["state_root"], chain["state_root"])
        self.assertEqual(out["state_root"], out["dual_write"] and out["state_root"])
        self.assertTrue(out["dual_write"]["ok"])
        self.assertEqual(out["new_store_keys"], 1)
        bad = [{"key": "2026-01:OP-A:OP-B:settlement", "amount_cents": 120}]
        self.code("DUAL_WRITE_MISMATCH", migration.cutover, chain["blocks"], {}, legacy, bad, chain_id="ringledger-1")

    def test_cross_chain_reconcile(self):
        a_entries = [{"ref": "BR-1", "amount_cents": 500}, {"ref": "BR-2", "amount_cents": 700}]
        b_entries = [{"ref": "BR-1", "amount_cents": 500}, {"ref": "BR-2", "amount_cents": 700}]
        a_log = {"entries": a_entries, "root": fx.merkle(a_entries)}
        b_log = {"entries": b_entries, "root": fx.merkle(b_entries)}
        bridges = [{"transfer_id": "BR-1"}, {"transfer_id": "BR-2"}]
        out = migration.cross_chain_reconcile(a_log, b_log, bridges)
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["matched"]), 2)
        tampered = {"entries": a_entries + [{"ref": "BR-3", "amount_cents": 1}], "root": a_log["root"]}
        self.code("LOG_TAMPERED", migration.cross_chain_reconcile, tampered, b_log, bridges)
        b_bad = {"entries": [{"ref": "BR-1", "amount_cents": 500}, {"ref": "BR-2", "amount_cents": 699}], "root": fx.merkle([{"ref": "BR-1", "amount_cents": 500}, {"ref": "BR-2", "amount_cents": 699}])}
        out2 = migration.cross_chain_reconcile(a_log, b_bad, bridges)
        self.assertFalse(out2["ok"])
        self.assertEqual(out2["amount_mismatch"][0]["transfer_id"], "BR-2")
        out3 = migration.cross_chain_reconcile(a_log, b_log, bridges + [{"transfer_id": "BR-9"}])
        self.assertFalse(out3["ok"])
        self.assertEqual(len(out3["unmatched"]), 1)


if __name__ == "__main__":
    unittest.main()
