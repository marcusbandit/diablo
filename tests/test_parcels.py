import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import duty, events, lockguard, settings, turnnotes
from hub.parts.mail import mailack, mailbox
from hub.parts.parcels import parcels
from hub.parts.mail import mail as mail_module
from hub.parts.parcels import panel as parcel_module
from tests.test_mailbox import MailCase, passing

GLS_SENDER = "GLS <noreply@gls-group.eu>"
GLS_SUBJECT = "Vi leverer snart din pakke fra Example Shop ApS"
GLS_BODY = ("Hej Alex Example\n\nVi glæder os til at levere din pakke 029400000001 (https://gls-group.eu/track/ABCD1234) "
            "fra Example Shop ApS, som vil blive sendt så snart vi modtager den.\n\n"
            "Din lokale GLS-chauffør leverer pakken til: Alex Example, Example Street 1, 1234 Sometown\n\n"
            "Hvis pakken ikke kunne leveres, kan du ringe til os på 70 00 00 00.")
SHOP_SUBJECT = "Din ordre #DK000000001 er på vej"
SHOP_BODY = ("Hej Alex,\n\nGode nyheder! Din ordre #DK000000001 er på vej. Din pakke er overdraget til transportøren.\n\n"
             "Transportør:\nGLS\n\nSporingsnummer:\n[029400000002](https://track.shipmondo.com/gls/029400000002)\n\n"
             "Example Shop ApS\nExample Street 1\n1234 Sometown\n[70 00 00 00](tel:+4570000000)")


def gls_reply(info, text="", retour=False, status=200):
    body = {"tuStatus": [{"progressBar": {"level": 50, "statusInfo": info, "statusText": text, "retourFlag": retour},
                          "tuNo": "ABCD1234"}]}
    reply = mock.Mock(status_code=status)
    reply.json.return_value = body
    reply.raise_for_status.return_value = None
    return reply


class TestDetect(unittest.TestCase):
    def test_a_carriers_own_mail_gives_the_number_the_shop_and_shipped(self):
        found = parcels.detect("noreply@gls-group.eu", "GLS", GLS_SUBJECT, GLS_BODY)
        self.assertEqual(found, [{"carrier": "gls", "number": "029400000001", "shop": "Example Shop ApS", "state": "shipped"}])

    def test_a_shops_shipped_mail_takes_the_carrier_and_tracking_number_and_never_the_order_number(self):
        found = parcels.detect("info@shop.example", "Example Shop", SHOP_SUBJECT, SHOP_BODY)
        self.assertEqual(found, [{"carrier": "gls", "number": "029400000002", "shop": "Example Shop", "state": "shipped"}])

    def test_an_english_notice_with_a_postnord_item_number(self):
        found = parcels.detect("orders@shop.example", "Example Store", "Your order has shipped",
                               "Good news, your order from Example Store has shipped with PostNord.\n"
                               "Tracking number: RR123456789DK")
        self.assertEqual(found, [{"carrier": "postnord", "number": "RR123456789DK", "shop": "Example Store", "state": "shipped"}])

    def test_a_lookalike_carrier_that_failed_dmarc_is_not_a_parcel(self):
        self.assertEqual(parcels.detect("noreply@postnord.dk", "PostNord", "Din pakke kunne ikke leveres",
                                        "Pakkenummer 00370000000000000001. Betal 25 kr.", verified=False), [])

    def test_an_order_confirmation_without_tracking_is_not_a_parcel(self):
        self.assertEqual(parcels.detect("info@shop.example", "Example Shop", "Tak for din bestilling #DK000000001",
                                        "Ordrenummer: DK000000001\nVi sender den snarest med GLS."), [])

    def test_a_tracking_number_with_no_carrier_anywhere_is_left_alone(self):
        self.assertEqual(parcels.detect("info@shop.example", "Example Shop", "Your order is on its way",
                                        "Tracking number: 123456789012"), [])

    def test_what_a_mail_says_might_happen_is_not_a_delivery_problem(self):
        found = parcels.detect("info@shop.example", "Example Shop", "Ordre 1234",
                               "Vi har sendt din pakke med GLS. Sporingsnummer: 029400000005.\n"
                               "I perioder kan levering være forsinket. Hvis pakken ikke kunne leveres, ring til os.")
        self.assertEqual(found[0]["state"], "shipped")
        found = parcels.detect("info@shop.example", "Example Shop", "Ordre 1234",
                               "Din pakke kunne ikke leveres. Sporingsnummer: 029400000005, GLS.")
        self.assertEqual(found[0]["state"], "problem")

    def test_the_verb_bring_is_not_a_carrier(self):
        self.assertEqual(parcels.detect("info@shop.example", "Example Shop", "Your order is on its way",
                                        "Tracking number: 123456789012\nWe hope to bring you more soon."), [])
        self.assertEqual(parcels.detect("info@shop.example", "Example Shop", "Your order is on its way",
                                        "Sent with Bring. Tracking number: 123456789012")[0]["carrier"], "bring")

    def test_a_tracking_link_number_that_looks_like_a_date_is_still_a_parcel(self):
        self.assertEqual(parcels.numbers("Track it: https://gls-group.eu/track?match=201234567890"), [("gls", "201234567890")])
        self.assertEqual(parcels.numbers("Pakkenummer 20261130141500"), [])

    def test_the_states_the_words_name(self):
        cases = {
            "Din pakke er leveret": "delivered",
            "Your parcel has been delivered": "delivered",
            "Your parcel will be delivered tomorrow": "shipped",
            "Pakken er ude til levering": "out_for_delivery",
            "Your parcel is out for delivery": "out_for_delivery",
            "Din pakke er klar til afhentning": "pickup",
            "We could not deliver your parcel: delivery attempt failed": "problem",
            "Din pakke kunne ikke leveres": "problem",
            "Din ordre er på vej": "shipped",
            "Pakken er i transit": "in_transit",
            "Kvittering fra Example Shop": "",
        }
        for text, state in cases.items():
            self.assertEqual(parcels.state_of(text), state, text)

    def test_a_parcel_moves_forward_only_and_a_problem_can_come_any_time_before_delivery(self):
        self.assertTrue(parcels.moves("shipped", "out_for_delivery"))
        self.assertFalse(parcels.moves("out_for_delivery", "shipped"))
        self.assertTrue(parcels.moves("in_transit", "problem"))
        self.assertTrue(parcels.moves("problem", "in_transit"))
        self.assertFalse(parcels.moves("problem", "shipped", top=parcels.RANK["in_transit"]))
        self.assertTrue(parcels.moves("problem", "delivered", top=parcels.RANK["in_transit"]))
        self.assertFalse(parcels.moves("delivered", "problem"))
        self.assertFalse(parcels.moves("shipped", "shipped"))


class ParcelCase(MailCase):
    def setUp(self):
        super().setUp()
        settings.set_setting("mail.quiet_hours", "0-0")
        self.told = []
        self.screens = []
        self.published = []
        deliver = mock.patch("hub.deliver.deliver", side_effect=self.fake_deliver)
        deliver.start()
        self.addCleanup(deliver.stop)
        publish = mock.patch.object(events, "publish", side_effect=self.fake_publish)
        publish.start()
        self.addCleanup(publish.stop)

    async def fake_deliver(self, text, kind="report", **kwargs):
        self.told.append((text, kind, kwargs))
        return {"id": len(self.told), "telegram": False, "repeat": False}

    def fake_publish(self, event):
        self.published.append(event)
        if event.get("kind") == "screen":
            self.screens.append(event)

    def gls_mail(self, account="home", uid=2, number="029400000001", subject=GLS_SUBJECT, body=None):
        self.inbox.add(account, uid, GLS_SENDER, subject, body or GLS_BODY.replace("029400000001", number),
                       auth=passing("noreply@gls-group.eu"), msgid=f"<gls{account}{uid}@example.com>", extra="List-Unsubscribe: <https://gls.example/u>\n")
        self.verdicts[subject] = {"category": "orders", "summary": "A parcel is on its way"}


class TestFromMail(ParcelCase):
    def test_a_shipping_mail_in_either_inbox_records_the_parcel_and_tells_owner_once(self):
        self.baseline()
        self.gls_mail("home", 2)
        self.inbox.add("work", 2, "Example Shop <info@shop.example>", SHOP_SUBJECT,
                       SHOP_BODY.replace("029400000002", "029400000001"), auth=passing("info@shop.example"))
        self.verdicts[SHOP_SUBJECT] = {"category": "orders", "summary": "Order shipped"}
        self.poll()
        rows = parcels.query("SELECT * FROM parcels")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["carrier"], rows[0]["number"], rows[0]["shop"], rows[0]["state"]),
                         ("gls", "029400000001", "Example Shop ApS", "shipped"))
        self.assertEqual(len(self.told), 1)
        text, kind, extra = self.told[0]
        self.assertEqual(kind, "parcel")
        self.assertIn("Example Shop ApS", text)
        self.assertIn("find-pakke?match=029400000001", text)
        self.assertEqual(len(self.screens), 1)
        card = self.screens[0]["card"]
        self.assertEqual((card["title"], card["big"]), ("Parcel from Example Shop ApS", "Shipped"))
        self.assertIn("GLS 029400000001", card["lines"])

    def test_two_parcels_in_one_order_are_two_parcels(self):
        self.baseline()
        self.gls_mail("home", 2, "029400000001")
        self.gls_mail("home", 3, "029400000002")
        self.poll()
        self.assertEqual([r["number"] for r in parcels.query("SELECT number FROM parcels ORDER BY id")],
                         ["029400000001", "029400000002"])

    def test_mail_in_spam_or_promotions_never_makes_a_parcel(self):
        self.baseline()
        self.inbox.add("home", 2, "Example Shop <info@shop.example>", SHOP_SUBJECT, SHOP_BODY, auth=passing("info@shop.example"))
        self.verdicts[SHOP_SUBJECT] = {"category": "promotions"}
        self.poll()
        self.assertEqual(parcels.query("SELECT * FROM parcels"), [])

    def test_a_parcel_mail_that_fails_never_breaks_the_mail(self):
        self.baseline()
        self.gls_mail("home", 2)
        with mock.patch.object(parcels, "detect", side_effect=RuntimeError("bad regex")):
            self.poll()
        self.assertEqual(len(mailbox.recent()), 1)


class TestPolling(ParcelCase):
    def setUp(self):
        super().setUp()
        self.now = time.time()
        parcels.record("gls", "029400000001", "Example Shop ApS", "shipped", now=self.now - 7200)
        parcels.write("UPDATE steps SET told = ?, spoken = ?", (self.now, self.now))

    def run_tick(self, reply, at):
        return self.go(parcels.tick(now=at, get=lambda url, **kw: reply))

    def test_a_carrier_change_is_told_and_the_parcel_is_not_asked_again_within_the_hour(self):
        self.assertEqual(self.run_tick(gls_reply("INDELIVERY", "på vej til levering"), self.now), 1)
        row = parcels.query("SELECT * FROM parcels")[0]
        self.assertEqual(row["state"], "out_for_delivery")
        self.assertIn("out for delivery", self.told[-1][0])
        self.assertEqual(self.screens[-1]["card"]["big"], "Out for delivery")
        self.assertEqual(parcels.due(self.now + 1800), [])
        self.assertEqual(len(parcels.due(self.now + 3600)), 1)

    def test_on_the_way_goes_on_the_timeline_without_a_word(self):
        self.run_tick(gls_reply("INTRANSIT"), self.now)
        self.assertEqual(parcels.query("SELECT state FROM parcels")[0]["state"], "in_transit")
        self.assertEqual(self.told, [])

    def test_delivered_closes_the_parcel_and_polling_stops(self):
        self.run_tick(gls_reply("DELIVERED"), self.now)
        self.assertIn("delivered", self.told[-1][0])
        self.assertEqual(parcels.due(self.now + 7 * 86400), [])

    def test_a_returned_parcel_is_a_delivery_problem(self):
        self.run_tick(gls_reply("INTRANSIT", "Pakken returneres", retour=True), self.now)
        self.assertEqual(parcels.query("SELECT state FROM parcels")[0]["state"], "problem")
        self.assertIn("delivery problem", self.told[-1][0])

    def test_a_number_the_carrier_does_not_know_yet_changes_nothing(self):
        self.run_tick(gls_reply("", status=404), self.now)
        self.assertEqual(parcels.query("SELECT state, poll_error FROM parcels")[0], {"state": "shipped", "poll_error": ""})

    def test_a_carrier_that_fails_is_asked_again_an_hour_later(self):
        def broken(url, **kw):
            raise OSError("no route")

        self.go(parcels.tick(now=self.now, get=broken))
        self.assertEqual(parcels.query("SELECT poll_error FROM parcels")[0]["poll_error"], "no route")
        self.assertEqual(len(parcels.due(self.now + 3600)), 1)

    def test_a_carrier_without_a_key_is_never_asked_and_says_so(self):
        parcels.record("postnord", "RR123456789DK", "Example Store", now=self.now)
        with mock.patch.object(parcels, "localkey", return_value=""):
            self.go(parcels.tick(now=self.now, get=lambda url, **kw: self.fail("asked postnord")))
        row = parcels.query("SELECT * FROM parcels WHERE carrier = 'postnord'")[0]
        self.assertEqual(row["poll_error"], "no key for this carrier")

    def test_nothing_is_told_in_quiet_hours_and_the_newest_state_waits_for_morning(self):
        with mock.patch.object(parcels, "quiet", return_value=True):
            self.run_tick(gls_reply("INDELIVERY"), self.now)
        self.assertEqual(self.told, [])
        self.go(parcels.announce(self.now + 60))
        self.assertEqual(len(self.told), 1)
        self.go(parcels.announce(self.now + 120))
        self.assertEqual(len(self.told), 1)

    def test_a_late_shipped_mail_never_undoes_a_delivery_problem(self):
        self.run_tick(gls_reply("INTRANSIT", retour=True), self.now)
        told = len(self.told)
        parcels.record("gls", "029400000001", state="shipped", source="mail", now=self.now + 60)
        self.go(parcels.announce(self.now + 60))
        self.assertEqual(parcels.query("SELECT state FROM parcels")[0]["state"], "problem")
        self.assertEqual(len(self.told), told)

    def test_a_stale_parcel_opens_again_when_a_mail_names_it(self):
        parcels.write("UPDATE parcels SET closed = 'stale'")
        parcels.record("gls", "029400000001", state="shipped", source="mail", now=self.now)
        self.assertEqual(len(parcels.due(self.now)), 1)

    def test_a_parcel_that_never_moves_is_given_up(self):
        parcels.write("UPDATE parcels SET updated = ?", (self.now - 31 * 86400,))
        self.go(parcels.tick(now=self.now, get=lambda url, **kw: self.fail("asked gls")))
        self.assertEqual(parcels.query("SELECT closed FROM parcels")[0]["closed"], "stale")


class TestVoiceAndDesk(ParcelCase):
    def setUp(self):
        super().setUp()
        self.now = time.time()
        parcels.record("gls", "029400000001", "Example Shop ApS", "shipped", now=self.now - 600)
        parcels.record("gls", "029400000001", state="out_for_delivery", source="carrier", now=self.now - 60)

    def test_his_next_turn_names_the_parcel_once(self):
        text, ids = parcels.note_for_turn(self.now)
        self.assertIn("Example Shop ApS (GLS): out for delivery", text)
        self.assertNotIn("029400000001", text)
        self.assertEqual(len(ids), 1)
        self.assertEqual(parcels.note_for_turn(self.now), ("", []))
        parcels.heard(ids, self.now)
        self.assertEqual(parcels.note_for_turn(self.now + 3600), ("", []))

    def test_a_failed_turn_gives_the_parcel_back(self):
        _, ids = parcels.note_for_turn(self.now)
        parcels.unheard(ids)
        self.assertTrue(parcels.note_for_turn(self.now)[0])

    def test_the_turn_note_carries_mail_and_parcels_and_hands_each_back_to_its_store(self):
        standby = mock.patch.object(duty, "is_standby", return_value=False)
        standby.start()
        self.addCleanup(standby.stop)
        news = turnnotes.news("main", False, lockguard.Guard())
        self.assertIn("parcels that moved", news.text)
        self.assertEqual(len(news.found), 1)
        news.heard(True)
        self.assertEqual(parcels.note_for_turn(self.now + 3600), ("", []))
        self.assertEqual(turnnotes.news("main", False, lockguard.Guard(restricted=True)).text, "")

    def test_one_card_per_parcel_with_its_timeline(self):
        parcels.record("gls", "029400000002", "Other Shop", now=self.now)
        self.assertEqual(parcel_module.call("parcels_show", {}), "Shown 2 on his desktop.")
        cards = [event["card"] for event in self.screens]
        self.assertEqual([c["title"] for c in cards], ["Parcel from Other Shop", "Parcel from Example Shop ApS"])
        self.assertEqual(cards[1]["big"], "Out for delivery")
        self.assertEqual([line.split(",")[0] for line in cards[1]["lines"][:2]], ["Shipped", "Out for delivery"])

    def test_more_than_three_parcels_open_the_central_card_with_a_section_each(self):
        for n in range(2, 6):
            parcels.record("gls", f"02940000000{n}", f"Shop {n}", now=self.now)
        parcels.show(parcels.recent(now=self.now), self.now)
        event = self.screens[-1]
        self.assertEqual(event["size"], "large")
        self.assertEqual(len(event["card"]["sections"]), 5)
        road = next(s for s in event["card"]["sections"] if "Example Shop" in s["title"])["items"]
        self.assertEqual([(i["text"], i["done"]) for i in road],
                         [("Shipped", True), ("On the way", True), ("Out for delivery", True), ("Delivered", False)])

    def test_the_mail_panel_and_the_tool_list_the_parcels(self):
        blocks = mail_module.panel({"id": "mail"})
        listed = next(b for b in blocks if b.get("title") == "Parcels")
        self.assertEqual(listed["items"][0]["detail"], "Out for delivery")
        self.assertIn("#1 from Example Shop ApS, GLS 029400000001: out for delivery", parcel_module.call("parcels", {}))

    def test_stop_tracking_never_forgets_another_parcel(self):
        parcels.record("gls", "029400000021", "Shop 21", now=self.now)
        self.assertEqual(parcel_module.act("forget", {"id": 1}), "No longer followed.")
        with self.assertRaises(Exception):
            parcel_module.act("forget", {"id": 1})
        self.assertEqual(parcels.forget("1"), [])
        self.assertEqual(parcels.forget("shop 2"), [])
        self.assertEqual(len(parcels.recent(now=self.now)), 1)
        self.assertIn({"kind": "panel", "modules": ["mail", "parcels"]}, self.published)

    def test_times_are_local_time(self):
        import datetime as dt
        moment = dt.datetime(2026, 11, 30, 9, 30, tzinfo=parcels.ZONE).timestamp()
        self.assertEqual(parcels.when(moment, moment), "09:30")

    def test_a_parcel_he_is_done_with_never_comes_up_again(self):
        self.assertIn("No longer followed", parcel_module.call("parcel_forget", {"parcel": "example shop"}))
        self.assertEqual(parcels.note_for_turn(self.now), ("", []))
        self.assertEqual(parcels.due(self.now + 86400), [])
        self.assertEqual(parcel_module.call("parcels", {}), "No parcels on the way.")


class TestImportantMailOnTheDesk(ParcelCase):
    def test_important_mail_shows_beside_the_orb_and_seen_mail_does_not(self):
        self.baseline()
        self.inbox.add("home", 2, "office@school.example", "Exam registration")
        self.verdicts["Exam registration"] = {"category": "school", "important": True, "summary": "Register for exams by Friday"}
        self.poll()
        card = self.screens[-1]["card"]
        self.assertEqual(card["title"], "Important mail")
        self.assertIn("Register for exams by Friday", card["lines"])
        row = mailbox.recent()[0]
        mailack.mark([row], "acknowledged")
        self.assertFalse(mailbox.desk_card(row))


if __name__ == "__main__":
    unittest.main()
