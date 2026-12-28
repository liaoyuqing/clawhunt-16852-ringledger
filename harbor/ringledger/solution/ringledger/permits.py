# SPDX-License-Identifier: Apache-2.0
"""Consortium membership: signed operator certificates and role checks."""
import hashlib
import hmac

from .common import RingError, canonical

VALID_ROLES = {"validator", "proposer", "precommit", "observer", "clearing"}


def sign_certificate(consortium_key, payload):
    return hmac.new(consortium_key, canonical(payload).encode("ascii"), hashlib.sha256).hexdigest()


class OperatorRegistry:
    def __init__(self, consortium_key):
        self.consortium_key = consortium_key
        self.operators = {}

    def enroll(self, op):
        cert = op["certificate"]
        payload = cert["payload"]
        expected = sign_certificate(self.consortium_key, payload)
        if not hmac.compare_digest(expected, cert["signature"]):
            raise RingError("BAD_CERTIFICATE", "certificate signature mismatch")
        if payload["operator"] != op["id"]:
            raise RingError("BAD_CERTIFICATE", "certificate subject mismatch")
        fingerprint = hashlib.sha256(canonical(payload).encode("ascii")).hexdigest()[:16]
        if op["fingerprint"] != fingerprint:
            raise RingError("BAD_CERTIFICATE", "fingerprint mismatch")
        roles = set(payload["roles"])
        if not roles or not roles <= VALID_ROLES:
            raise RingError("BAD_CERTIFICATE", "unknown role in certificate")
        self.operators[op["id"]] = {
            "id": op["id"],
            "alliance": payload["alliance"],
            "roles": sorted(roles),
            "active": bool(op.get("active", True)),
            "fingerprint": fingerprint,
            "not_after": payload.get("not_after"),
        }
        return dict(self.operators[op["id"]])

    def revoke(self, op_id):
        if op_id not in self.operators:
            raise RingError("UNKNOWN_OPERATOR", op_id)
        self.operators[op_id]["active"] = False

    def authorize(self, op_id, role, alliance, epoch=None):
        op = self.operators.get(op_id)
        if op is None or not op["active"]:
            raise RingError("UNAUTHORIZED", "operator unknown or inactive")
        if op["alliance"] != alliance:
            raise RingError("UNAUTHORIZED", "cross-alliance access denied")
        if role not in op["roles"]:
            raise RingError("UNAUTHORIZED", "role not granted")
        if epoch is not None and op.get("not_after") is not None and epoch > op["not_after"]:
            raise RingError("CERT_EXPIRED", "certificate expired at epoch")
        return dict(op)
