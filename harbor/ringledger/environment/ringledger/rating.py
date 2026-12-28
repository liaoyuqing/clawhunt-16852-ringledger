# SPDX-License-Identifier: Apache-2.0
"""Rating engine (starter)."""


def network_class(cdr):
    raise NotImplementedError("network_class")


def set_tariff_price(table, tariff_id, new_rate_milli, new_offpeak_milli, effective_from, now):
    raise NotImplementedError("set_tariff_price")


def pick_tariff(table, service, network_class_name, at_iso):
    raise NotImplementedError("pick_tariff")


def rate_cdr(cdr, table):
    raise NotImplementedError("rate_cdr")
