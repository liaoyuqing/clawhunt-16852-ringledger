# SPDX-License-Identifier: Apache-2.0
"""Settlement period book (starter)."""


class PeriodBook:
    def __init__(self):
        self.periods = {}

    def is_closed(self, period):
        raise NotImplementedError("PeriodBook.is_closed")

    def post(self, period, entry):
        raise NotImplementedError("PeriodBook.post")

    def close(self, period, at):
        raise NotImplementedError("PeriodBook.close")

    def reopen(self, period, at):
        raise NotImplementedError("PeriodBook.reopen")

    def entries(self, period):
        raise NotImplementedError("PeriodBook.entries")

    def find(self, entry_id):
        raise NotImplementedError("PeriodBook.find")

    def reverse(self, period, original_id, reason, at):
        raise NotImplementedError("PeriodBook.reverse")
