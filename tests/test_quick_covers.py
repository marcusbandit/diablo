"""A quick answer only answers the question its data covers (voice/quick.py covered).

2026-12-21: "What's the weather like on Christmas Eve?" was answered at once with today's figures.
A question about another day, a time of day, another place or a detail goes on to the hub instead,
which says a short line that it is checking and then looks it up.
"""

import datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import intro
from voice import quick

HOME = {"home_name": "Sometown", "home_lat": 10.0, "home_lon": 20.0,
        "bus_stop_id": "123", "bus_stop_name": "Example Square", "bus_line": "42", "bus_toward": "Centrum"}
FORECAST = {
    "current": {"temperature_2m": 4.4, "apparent_temperature": 1.2, "weather_code": 3, "wind_speed_10m": 5},
    "daily": {"temperature_2m_min": [2.1, -3.2], "temperature_2m_max": [6.3, 1.4],
              "precipitation_probability_max": [20, 80], "weather_code": [3, 71]},
    "hourly": {"time": [], "precipitation_probability": []},
}


class Reply:
    def json(self):
        return FORECAST


def ask(line):
    with mock.patch.object(quick.httpx, "get", return_value=Reply()) as get:
        return quick.answer(line, HOME), get


class TestOtherDays(unittest.TestCase):
    def test_a_named_day_is_never_answered_with_todays_figures(self):
        for line in ("What's the weather like on Christmas Eve?", "What's the weather like on Friday?",
                     "Will it rain on Friday?", "What's the weather on the 24th?", "Diablo, how cold is it on Christmas Day?",
                     "What's the forecast for the weekend?", "What's the weather like next week?",
                     "Is it going to rain tomorrow morning?", "What's the weather tonight?",
                     "How warm is it this afternoon?", "What was the weather yesterday?",
                     "What's the weather today and tomorrow?", "What's the weather like in two days?",
                     "What's the weather now and tomorrow?", "Is it raining now and will it rain tomorrow?",
                     "What's the current temperature and tomorrow's?"):
            said, get = ask(line)
            self.assertIsNone(said, line)
            get.assert_not_called()

    def test_tomorrow_is_answered_with_tomorrows_figures_not_todays(self):
        for line in ("What's the weather like tomorrow?", "Will it rain tomorrow?", "What's the forecast for tomorrow?"):
            (words, card), _ = ask(line)
            self.assertTrue(words.startswith("Tomorrow -3 to 1 degrees"), line)
            self.assertNotIn("4 degrees", words, line)
            self.assertTrue(card["title"].startswith("Tomorrow"), line)


class TestOtherPlacesAndDetails(unittest.TestCase):
    def test_another_place_or_a_detail_the_data_lacks_goes_on(self):
        for line in ("What's the weather in Paris?", "What's the weather like at the cabin?",
                     "Is it warm enough for shorts?", "Will it snow today?", "What's the weather like there?",
                     "What's the UV index today?", "How much rain will we get today?"):
            said, get = ask(line)
            self.assertIsNone(said, line)
            get.assert_not_called()

    def test_the_bus_only_answers_for_now_and_his_own_line(self):
        with mock.patch.object(quick, "bus_answer", return_value=("The 42 comes now.", None)) as bus:
            for line in ("When does the next bus leave tomorrow?", "When is the bus on Friday?",
                         "When does the bus leave at 6?", "When does the 7 leave?", "When's the bus to the airport?"):
                self.assertIsNone(quick.answer(line, HOME), line)
            bus.assert_not_called()
            for line in ("When is the next bus?", "When does the 42 leave?", "When's the bus to Centrum coming?",
                         "When is there a bus?"):
                self.assertIsNotNone(quick.answer(line, HOME), line)

    def test_the_time_only_answers_the_clock(self):
        moment = datetime.datetime(2026, 12, 21, 9, 5)
        self.assertIsNone(quick.answer("What time is it on Christmas Eve?", now=moment))
        self.assertIsNone(quick.answer("What time is it going to be in three hours?", now=moment))
        self.assertEqual(quick.answer("Hey Diablo, what's the time?", now=moment)[0], "It's 09:05.")


class TestNow(unittest.TestCase):
    def test_the_weather_now_here_still_gets_the_figures_at_once(self):
        for line in ("What's the weather now?", "What's the weather like?", "Is it raining?",
                     "How cold is it outside right now?", "What's the temperature outside?",
                     "What\u2019s the weather at home?", "What's the current temperature outside?",
                     "What's the weather looking like?", "What's the weather like out there?"):
            (words, card), get = ask(line)
            self.assertEqual(words, "4 degrees and cloudy.", line)
            self.assertTrue(card["title"].startswith("Now"), line)
            get.assert_called_once()

    def test_a_question_about_today_gets_the_days_range_and_rain_chance(self):
        for line in ("Diablo, what's the weather like today?", "Will it rain today?", "Will it rain?",
                     "How warm will it be today?", "What's today's forecast?", "What's the weather going to be like?"):
            (words, card), _ = ask(line)
            self.assertEqual(words, "Today 2 to 6 degrees, cloudy, rain chance 20 percent.", line)
            self.assertTrue(card["title"].startswith("Today"), line)


class TestBridgeLine(unittest.TestCase):
    """What the hub says first for a question the quick answer leaves: a line naming the subject, never a figure."""

    def test_no_prepared_line_states_a_figure(self):
        for persona, kinds in intro.LINES.items():
            for kind, topics in kinds.items():
                lines = topics if isinstance(topics, list) else [line for each in topics.values() for line in each]
                for line in lines:
                    self.assertNotRegex(line, r"\d|degree|°", (persona, kind, line))

    def test_a_weather_question_about_another_day_gets_a_checking_line_and_the_note_quotes_it(self):
        answer = {intro.KIND: intro.LOOKUP, f"{intro.KIND}_confidence": 0.9,
                  intro.TOPIC: "weather", f"{intro.TOPIC}_confidence": 0.9}
        rng = mock.Mock(random=lambda: 0.99, choice=lambda lines: lines[0])
        with mock.patch.object(intro, "greened", side_effect=lambda line, text, rng: line):
            line = intro.compose("What's the weather like on Christmas Eve?", "diablo", answer, rng=rng)
        self.assertIn(line, intro.LINES["diablo"][intro.LOOKUP]["weather"])
        gate = intro.Gate.__new__(intro.Gate)
        gate.state, gate.said = "spoken", line
        self.assertIn(f"\"{line}\"", gate.note())
        self.assertIn("if it misread him", gate.note())


if __name__ == "__main__":
    unittest.main()
