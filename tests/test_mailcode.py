"""The one code detector, hub/mailcode.py, on invented mail: one case for each way the old watcher went wrong."""

import sys
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import mailcode

FOOTER = "\n\nExample Inc., Example Street 12, 2800 Sometown\nhttps://example.com/unsubscribe?u=58210394&list=771203\n"


def code(subject, body):
    return mailcode.code(subject, body)


# Codes it must find, exactly.

@pytest.mark.parametrize("subject, body, expected", [
    ("Your sign-in code", "Hi,\n\nYour verification code is:\n\n482913\n\nIt expires in 10 minutes." + FOOTER, "482913"),
    ("Example code: 427 815", "427815\n\nYour login code for Example\n\nLogin to Example https://example.com/l/77", "427815"),
    ("409-117 is your Example code", "Use this code to verify it's you\n\n409-117\n\nDon't share this code.", "409117"),
    ("482913 is your verification code", "482913 is your one-time code for Example.\n\nDo not share it.", "482913"),
    ("Your one-time password", "Your one time password (OTP) for email verification is:\n\n093722\n\nValid for 10 minutes.", "093722"),
    ("Please verify your account", "Use this code to verify your email address.\n\n   AVQ93K   \n\nIf you didn't ask, ignore it.",
     "AVQ93K"),
    ("Sign in", "Your code is AB7-K9Q2.", "AB7K9Q2"),
    ("Your verification code", "Use 739 201 to sign in", "739201"),
])
def test_finds_the_code_in_plain_english_mail(subject, body, expected):
    assert code(subject, body) == expected


def test_a_ten_digit_code_is_read_whole_not_the_digits_of_a_link():
    body = ("Hi example_user, to get back in you can log in without a password, or use this code in the app: "
            "4815162342 Don't share this code with anyone.\nhttps://example.com/accounts/login?uid=4400917&code=99812")
    assert code("Use 4815162342 to log in to Example", body) == "4815162342"


def test_lowercase_hex_codes_after_a_code_label():
    body = ("An action on your account requires verification.\n\nYour verification code is: 3f9a2c7e\n"
            "You can enter the code with or without spaces.\n\nhttps://example.com/verify?key=Ab12Cd34Ef56")
    assert code("Account verification", body) == "3f9a2c7e"


def test_a_code_next_to_expires_keeps_all_its_digits():
    assert code("Example - Verification Code", "Dear user,\n\nHere is your code: 731846\n\nExpires in 15 minutes.") == "731846"


def test_a_code_after_a_date_and_a_time_on_the_lines_above():
    body = ("Did you just sign in on:\n\nExample Browser on Linux\nSometown, Denmark (estimated)\n"
            "Wednesday, Dec 9, 2026\n6:00:38 PM (CET)\n\nIf yes, here is your authorization code:\n\n551234\n\n"
            "It expires in 5 minutes.")
    assert code("Use 551234 to change your account", body) == "551234"


@pytest.mark.parametrize("subject, body, expected", [
    ("Bekræft din e-mail", "Bekræft din e-mail\n\nSkriv koden på siden, hvor du opretter din konto:\n\n604219\n\n"
     "Koden virker i 15 minutter og kan kun bruges én gang.", "604219"),
    ("Brug 284613 til at bekræfte din mailadresse", "Brug denne kode til at afslutte opsætningen:\n\n284613\n\n"
     "Koden udløber om 24 timer.", "284613"),
    ("6614 er din kode", "Brug valideringskoden 6614 til at bekræfte, at du ejer denne mailadresse.", "6614"),
    ("615092 - din Example-loginkode", "Hej!\n\nAngiv denne kode, hvis du vil logge på uden en adgangskode:\n\n615092\n\n"
     "Koden er gyldig i 20 minutter.", "615092"),
    ("Example", "Din engangskode er 482913. Del den ikke med nogen.", "482913"),
])
def test_danish_mail(subject, body, expected):
    assert code(subject, body) == expected


def test_html_only_mail():
    body = ("<#part type=text/html>\n<html><head><style>td{color:#123456}</style></head><body><table>"
            "<tr><td><a href=\"https://example.com/t/88121234\">Example</a></td></tr>"
            "<tr><td>Your verification code</td></tr><tr><td>&nbsp;529814&nbsp;</td></tr>"
            "<tr><td>Any questions? Write to help@example.com</td></tr></table></body></html>")
    assert code("Example verification code", body) == "529814"


def test_a_code_only_in_the_subject():
    assert code("482913 is your Example code", "Welcome back to Example. Enjoy your stay.") == "482913"


def test_a_code_alone_on_its_line_inside_a_table_of_blank_cells():
    body = "|   |\n|        Your code is:   |\n|      |\n|        917260  |\n|  |\nThank you!"
    assert code("Your Example email verification code", body) == "917260"


# Mail that holds numbers but no code: each was once told as a code.

@pytest.mark.parametrize("subject, body", [
    ("New sign-in to your account", "We noticed a new sign-in to your Example account.\n"
     "https://example.com/security?event=48213957&utm_source=mail&code=771203\nIf this was you, you can ignore it."),
    ("Verify your email address", "Click to verify your email: https://example.com/verify/839201?t=55120093\n"
     "Code of conduct: https://example.com/c/1234"),
    ("Your weekly digest", "Top stories this week\n[Read more](https://example.com/n/38219012?ref=code)"),
])
def test_digits_in_links_are_never_a_code(subject, body):
    assert code(subject, body) == ""


@pytest.mark.parametrize("subject, body", [
    ("[example/repo] Fix the sign in code path (PR #4567)",
     "@someone pushed 1 commit.\n\na1b2c3d Fix the login code path\n\nhttps://github.com/example/repo/pull/4567/files/a1b2c3d"),
    ("[example/repo] PR run failed: CI - feat(rooms): join with a code (0c3d9e1)",
     "CI failed for 0c3d9e1 on branch feat/rooms.\nView the run: https://github.com/example/repo/actions/runs/91827364"),
    ("Re: [example/repo] Verification code is never sent (Issue #318)",
     "The verification code step fails at line 1204 of auth.py.\n\nReply to this email directly."),
])
def test_github_numbers_and_hashes_are_never_a_code(subject, body):
    assert code(subject, body) == ""


@pytest.mark.parametrize("body", [
    "Your sign-in code was requested on Monday, Dec 21, 2026.\nIf this wasn't you, change your password.",
    "Sign-in confirmed\n\n2026\n\nThanks for verifying your account.",
    "Your code was used to sign in at 10:43AM UTC.",
    "Login confirmed at 18:21 CEST from a new device.",
    "Verification code requested 2026-12-09 14:02 from Example Browser.",
])
def test_years_and_clock_times_are_never_a_code(body):
    assert code("Sign-in notice", body) == ""


@pytest.mark.parametrize("subject, body", [
    ("Confirm your address", "Please confirm your account.\nExample Street 12\n2800 Sometown\nDenmark"),
    ("Confirm your email", "Confirm the address alex1234@example.com to finish signing in."),
    ("Din vagtplan", "Bekræft dine vagter for uge 50-51 inden fredag."),
    ("Verify your new graphics card", "Thanks for registering your Example RTX 5090. Confirm the serial below."),
    ("Bekræft din e-mail", "Tak! 96\nBekræft din e-mail her: https://example.com/c/96?x=1"),
])
def test_addresses_ranges_and_product_names_are_never_a_code(subject, body):
    assert code(subject, body) == ""


@pytest.mark.parametrize("subject, body", [
    ("Black Friday came early", "Get 20% off with code WINTER25 at checkout."),
    ("A special thank you", "Presale starts now\nOffer code: *TOUR27*\nGet tickets"),
    ("Your account", "Example Bank UAB, registered address: Example ave. 9, number of registration 900000001, FI code 12345."),
    ("Meet and greet", "Microsoft Teams meeting\nJoin:\nMeeting ID: 555 010 202 303\nPasscode: 4815162\nDial in by phone"),
    ("Licenskode - Ordrenummer: 40000123", "Vi har frigivet en licenskode til din ordre 40000123."),
    ("Welcome! Your login details", "You log in with:\nEmail:\nPassword:\ne8x3c0\nWelcome aboard."),
    ("Din nye konto", "Din adgangskode er: Hemmelig42. Skift den efter første login."),
])
def test_coupons_bank_codes_meetings_orders_and_passwords_are_no_login_code(subject, body):
    assert code(subject, body) == ""


def test_a_booking_pin_is_kept_apart_from_login_codes():
    body = ("Example Booking\n   Confirmation: 1234500000\n   PIN: 4821 (Confidential)\n\nThanks! Your apartment in "
            "Sometown is confirmed.\nCheck-in: Fri 12 Mar")
    assert code("Thanks! Your booking is confirmed at Example Studio", body) == ""
    assert mailcode.booking_pin("Thanks! Your booking is confirmed at Example Studio", body) == "4821"
    danish = "Example Booking\n   Bekræftelsesnummer: 9876500000\n   Pinkode: 3170 (Fortrolig)\n\nTak! Din booking er bekræftet."
    assert mailcode.booking_pin("Din booking er bekræftet", danish) == "3170"


def test_a_login_pin_is_a_login_code():
    assert code("Alex, here's your PIN 318274", "Enter this 6-digit code to verify it's you.\n\n318274") == "318274"


@pytest.mark.parametrize("subject, body", [
    ("Your access code", "Your access code is: 482913"),
    ("Sign in", "Use the access code below to sign in.\n\n482913"),
    ("Welcome", "Hi guest,\nYour login PIN: 482913"),
    ("Your PIN", "Your PIN is 4821. Never share it with your host."),
    ("Your code", "Your code is 482913.\nThe key code for the office is on the back of your badge."),
])
def test_a_stay_word_near_a_login_code_does_not_hide_it(subject, body):
    assert code(subject, body) in ("482913", "4821")


@pytest.mark.parametrize("summary", [
    "Code review on PR 1234 requested",
    "Login code valid for 10 minutes",
    "Your Example code expires in 10 min",
    "Code for 2 devices",
    "A sign-in alert from Example",
])
def test_scrub_leaves_ordinary_summaries_alone(summary):
    assert mailcode.scrub(summary, "") == summary


def test_a_summary_never_claims_a_code_the_detector_did_not_find():
    assert mailcode.scrub("Shop verification code 96, confirm your email", "") == "Shop verification code, confirm your email"
    assert mailcode.scrub("Your Example code is 482913", "482913") == "Your Example code is 482913"
    assert mailcode.scrub("Sign-in code 771203 for Example", "") == "Sign-in code for Example"
    assert mailcode.scrub("482913 is your Example code", "") == "That is your Example code"
class TestWhatLetsIn(unittest.TestCase):
    def test_a_code_or_a_subject_that_says_so(self):
        for subject, body in (("G-318274 is your Example verification code", ""), ("Reset your password", "Follow this"), ("Sign-in link for Example", ""), ("Hello", "Your login code is: 318274"),
                              ("Hello", "Your temporary login code is: bunko-lamuf-sapid"), ("Hello", "Your confirmation code is below\n\nXQK-PLM"), ("Hello", "Your code: 4 8 2 1 9 3"), ("Hello", "Here is your sign-in number: 482193")):
            self.assertTrue(mailcode.lets_in(subject, body), subject)
        for subject, body in (("Sale", "Your code: SAVE20 gives 20% off at checkout"), ("Your bank", "We never ask for your security code or password."), ("Order", "Your order number is: 123456")):
            self.assertFalse(mailcode.lets_in(subject, body), subject)
        self.assertFalse(mailcode.lets_in("Your parcel is on its way", "If you did not place this order, change your password at https://shop.example/account"))

    def test_a_mail_is_read_without_the_links_that_let_somebody_in(self):
        for body in ("Here is your link to sign in: https://x.example/a?token=abc", "Use this to reach your account: https://x.example/magic/4kd93jdk", "Continue: https://x.example/v/a8f3k2l9d0s7f6g5h4j3k2",
                     "It comes on Friday. Did you not order? Change your password at https://shop.example/account"):
            self.assertNotIn("https://", mailcode.shut(body), body)
            self.assertIn("(a link, left out)", mailcode.shut(body))
        self.assertIn("It comes on Friday", mailcode.shut("It comes on Friday, see https://shop.example/account and change your password"))
        self.assertEqual(mailcode.shut("The programme: https://club.example/spring"), "The programme: https://club.example/spring")

        for body, kept in (("Click to log in:\nexample.com/reset?token=abc", "Click to log in:"), ("Activate here: www.example.com/activate?token=abc123", "Activate here:"),
                           ("https://x.example/a\n?token=abc123def", "")):
            self.assertNotIn("abc", mailcode.shut(body))
            self.assertIn(kept, mailcode.shut(body))
        self.assertEqual(mailcode.shut("See www.example.com/menu and read/write on 12/24"), "See www.example.com/menu and read/write on 12/24")

    def test_a_code_the_hub_told_him_is_no_word_of_a_turn(self):
        told = {"text": "Example: 318274 is your Example login code. Code 318 274.", "meta": {"objects": [{"kind": "mail", "code": "318274"}]}}
        self.assertEqual(mailcode.hidden(told), "Example: (left out) is your Example login code. Code (left out).")
        self.assertEqual(mailcode.hidden({"text": "Tea at 318274", "meta": None}), "Tea at 318274")


