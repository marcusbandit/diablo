"""The hub proves itself to an app before the app says who it is (hub/proof.py)."""

import hashlib
import hmac
import time
import unittest
from unittest import mock

from hub import db, devices, proof
from tests import test_standby
from tests.test_pairing import HEADERS, PairCase

NONCE = "0123456789abcdef" * 2


def marked(secret, who="app", nonce=NONCE):
    key = hashlib.sha256(secret.encode()).hexdigest()
    return hmac.new(key.encode(), f"{who} {nonce}".encode(), hashlib.sha256).hexdigest()


class TestProof(PairCase):
    def ask(self, mark, nonce=NONCE):
        return self.client.get("/v1/proof", params={"nonce": nonce, "mark": mark})

    def paired(self):
        return self.pair(self.mint()["code"]).json()

    def test_the_mark_is_the_one_the_apps_make(self):
        self.assertEqual(marked("token"), "5d44764c5275a74444eab03533cc4511d9170cfce0e38f5f23b57eea3b3afe71")
        self.assertEqual(marked("token", "hub"), "688f38d3f76a32fc9cfe5bca5cc9ac5abccede709d1e659ca1fe661688f300fb")

    def test_a_paired_app_gets_the_mark_only_his_hub_makes(self):
        token = self.paired()["token"]
        response = self.ask(marked(token))
        self.assertEqual((response.status_code, response.json()), (200, {"proof": marked(token, "hub")}))
        self.assertNotEqual(marked(token), marked(token, "hub"))
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("content-length", response.headers)

    def test_a_token_the_hub_never_gave_out_gets_none(self):
        self.paired()
        for mark in (marked("another"), "", "x", "æ", marked("another", "hub")):
            self.assertEqual(self.ask(mark).status_code, 403, mark)

    def test_the_mark_belongs_to_its_number(self):
        token = self.paired()["token"]
        self.assertEqual(self.ask(marked(token), "f" * 32).status_code, 403)
        for nonce in ("", "abc", "Z" * 32, NONCE + "0", NONCE + "\n"):
            self.assertEqual(self.ask(marked(token, nonce=nonce), nonce).status_code, 400, nonce)

    def test_a_revoked_token_still_finds_its_hub_and_opens_nothing(self):
        paired = self.paired()
        self.client.delete(f"/v1/devices/{paired['device']['id']}", headers=HEADERS)
        self.assertEqual(self.ask(marked(paired["token"])).status_code, 200)
        self.assertEqual(self.client.get("/v1/whoami", headers={"X-Diablo-Token": paired["token"]}).status_code, 403)

    def test_the_secret_of_a_watch_counts_while_it_is_good(self):
        secret = self.secret()
        self.assertEqual(self.ask(marked(secret)).json(), {"proof": marked(secret, "hub")})
        self.assertEqual(self.pair(secret).status_code, 200)
        self.assertEqual(self.ask(marked(secret)).status_code, 403)
        late = self.secret()
        with mock.patch.object(devices.time, "time", return_value=time.time() + devices.CODE_TTL_S + 1):
            self.assertEqual(self.ask(marked(late)).status_code, 403)

    def test_a_short_code_gets_no_mark_and_still_pairs(self):
        made = self.client.post("/v1/pair/code?watch=1", headers=HEADERS).json()
        for code in (devices.normalize(made["code"]), devices.normalize(self.mint()["code"])):
            self.assertEqual(self.ask(marked(code)).status_code, 403)
            self.assertEqual(self.pair(code).status_code, 200)

    def test_only_a_watch_gets_a_secret_and_it_pairs_once(self):
        self.assertNotIn("secret", self.mint())
        secret = self.secret()
        self.assertGreaterEqual(len(secret), 43)
        self.assertEqual([self.pair(secret).status_code, self.pair(secret).status_code], [200, 403])

    def test_a_secret_and_the_code_beside_it_pair_one_watch(self):
        for first, second in (("secret", "code"), ("code", "secret")):
            made = self.client.post("/v1/pair/code?watch=1", headers=HEADERS).json()
            self.assertEqual([self.pair(made[first]).status_code, self.pair(made[second]).status_code], [200, 403])

    def secret(self):
        return self.client.post("/v1/pair/code?watch=1", headers=HEADERS).json()["secret"]


class TestStandby(test_standby.Case):
    def setUp(self):
        super().setUp()
        self.config = test_standby.STANDBY_CONFIG

    def test_a_standby_proves_itself_while_the_main_hub_is_up(self):
        db.create_device("Test Fold", devices._hash("token"))
        response = self.client.get(proof.PATH, params={"nonce": NONCE, "mark": marked("token")})
        self.assertEqual(response.json(), {"proof": marked("token", "hub")})


if __name__ == "__main__":
    unittest.main()
