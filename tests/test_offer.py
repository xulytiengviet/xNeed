import base64
import json
import unittest

from xneed.x402 import match_offer


def header(challenge):
    return base64.b64encode(json.dumps(challenge).encode()).decode()


class OfferTests(unittest.TestCase):
    def setUp(self):
        self.pins = dict(resource="https://example.invalid/read", network="eip155:84532",
                         asset="test-asset", pay_to="test-payee", amount=8)
        self.term = dict(scheme="exact", network=self.pins["network"], asset="test-asset",
                         amount="8", payTo="test-payee", maxTimeoutSeconds=30, extra={})
        self.challenge = dict(x402Version=2, resource={"url": self.pins["resource"]},
                              accepts=[self.term])

    def test_select_exact_offer(self):
        self.assertEqual(match_offer(header(self.challenge), **self.pins), 0)
        self.challenge["accepts"].insert(0, dict(self.term, amount="9"))
        self.assertEqual(match_offer(header(self.challenge), **self.pins), 1)

    def test_reject_changed_terms(self):
        for change in (dict(asset="other"), dict(network="other"), dict(amount="08"),
                       dict(scheme="upto"), dict(payTo="other"), dict(amount=8),
                       dict(maxTimeoutSeconds=True), dict(maxTimeoutSeconds=301), dict(extra=[])):
            challenge = dict(self.challenge, accepts=[dict(self.term, **change)])
            self.assertIsNone(match_offer(header(challenge), **self.pins))
        for change in (dict(x402Version=2.0), dict(accepts=[self.term]*33),
                       dict(resource={"url": "https://example.invalid/other"})):
            self.assertIsNone(match_offer(header(dict(self.challenge, **change)), **self.pins))
        for bad in ("%%%", "a"*100000, "e30=", header(None)):
            self.assertIsNone(match_offer(bad, **self.pins))
