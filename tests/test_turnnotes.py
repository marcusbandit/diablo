import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import turnnotes
from hub.parts.mail import mailbox
from hub.parts.mail import turns as mail
from hub.parts.parcels import parcels
from hub.parts.parcels import turns as parcel


class TestNews(unittest.TestCase):
    def test_news_says_where_a_strangers_words_in_it_are_from(self):
        told = []
        news = turnnotes.News([("The kettle is on.", told.append), ("Alex Example wrote.", told.append, "a mail you received")])
        self.assertEqual((news.text, news.sources), ("The kettle is on.\nAlex Example wrote.", ["a mail you received"]))
        news.heard("The kettle is on.")
        self.assertEqual(len(told), 2)

    def test_what_comes_from_his_mail_says_so(self):
        for part, owner in ((mail, mailbox), (parcel, parcels)):
            with mock.patch.object(owner, "note_for_turn", return_value=("Alex Example wrote.", [1])):
                self.assertEqual(turnnotes.News([part.news()]).sources, ["a mail you received"])


if __name__ == "__main__":
    unittest.main()
