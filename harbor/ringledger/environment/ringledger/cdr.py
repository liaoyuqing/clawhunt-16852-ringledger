# SPDX-License-Identifier: Apache-2.0
"""CDR normalisation (starter)."""


def normalize_number(raw):
    raise NotImplementedError("normalize_number")


def operator_of(number, prefixes):
    raise NotImplementedError("operator_of")


def parse_offset(tz_text):
    raise NotImplementedError("parse_offset")


def normalize_cdr(raw, prefixes, operator_tz):
    raise NotImplementedError("normalize_cdr")


def normalize_batch(raws, prefixes, operator_tz, seen_keys=None):
    raise NotImplementedError("normalize_batch")
