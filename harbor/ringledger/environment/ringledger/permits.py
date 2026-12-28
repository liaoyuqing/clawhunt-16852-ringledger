# SPDX-License-Identifier: Apache-2.0
"""Consortium membership: signed operator certificates and role checks (starter)."""
from .common import RingError

VALID_ROLES = {"validator", "proposer", "precommit", "observer", "clearing"}


def sign_certificate(consortium_key, payload):
    raise NotImplementedError("sign_certificate")


class OperatorRegistry:
    def __init__(self, consortium_key):
        self.consortium_key = consortium_key
        self.operators = {}

    def enroll(self, op):
        raise NotImplementedError("OperatorRegistry.enroll")

    def revoke(self, op_id):
        raise NotImplementedError("OperatorRegistry.revoke")

    def authorize(self, op_id, role, alliance, epoch=None):
        raise NotImplementedError("OperatorRegistry.authorize")
