import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx
from fastapi.testclient import TestClient

from hub import brainlist, brains, components, db, devices, llm, models, server, settings

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
LEVELS = ["low", "medium", "high", "xhigh", "max"]
CLI = [
    {"value": "default", "resolvedModel": "claude-opus-5-6", "displayName": "Default", "supportedEffortLevels": LEVELS},
    {"value": "opus", "resolvedModel": "claude-opus-5-6", "displayName": "Opus 5.6", "supportedEffortLevels": LEVELS},
    {"value": "fable", "resolvedModel": "claude-fable-5-2", "displayName": "Fable 5.2", "supportedEffortLevels": LEVELS},
    {"value": "haiku", "resolvedModel": "claude-haiku-5-5", "displayName": "Haiku 5.5", "supportedEffortLevels": LEVELS},
    {"value": "claude-opus-4-6", "resolvedModel": "claude-opus-4-6", "displayName": "Opus 4.6", "overflow": True,
     "supportedEffortLevels": ["low", "medium", "high", "max"]},
]
OPENROUTER = {"data": [
    {"id": "example/thinker", "name": "Example: Thinker", "supported_parameters": ["tools", "reasoning"],
     "reasoning": {"supported_efforts": ["high", "medium", "low"], "default_effort": "medium"}},
    {"id": "example/plain", "name": "Example: Plain", "supported_parameters": ["tools", "temperature"]},
    {"id": "example/no-tools", "name": "Example: No tools", "supported_parameters": ["temperature"]},
]}


def reply(status=200, body=None, text=None):
    request = httpx.Request("GET", "https://api.example.com")
    return httpx.Response(status, request=request, **({"text": text} if text is not None else {"json": body or {}}))


ANSWER = {"choices": [{"message": {"content": "ready"}}]}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        brainlist._claude.update(at=0.0, of=None, models=[], ok=False)
        brainlist._listed.clear()
        for target, name, value in ((server, "get_config", mock.Mock(return_value={"hub_token": TOKEN})),
                                    (devices, "get_config", mock.Mock(return_value={"hub_token": TOKEN})),
                                    (brains, "executable", lambda name: sys.executable),
                                    (brainlist, "_ask_claude", mock.Mock(return_value=CLI))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def get(self, path, status=200):
        out = self.client.get(path, headers=HEADERS)
        self.assertEqual(out.status_code, status, out.text)
        return out.json()

    def put(self, path, status=200, **body):
        out = self.client.put(path, headers=HEADERS, json=body)
        self.assertEqual(out.status_code, status, out.text)
        return out.json()


class TestLists(Case):
    def test_every_route_needs_a_token(self):
        for path in ("/v1/brain", "/v1/brain/choices", "/v1/brain/models/claude"):
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.put("/v1/brain", json={"model": "claude-fable-5-2"}).status_code, 403)

    def test_claude_code_tells_its_models_and_levels(self):
        rows = self.get("/v1/brain/models/claude")["models"]
        self.assertEqual([row["id"] for row in rows if row["id"] != "claude-sonnet-5-5"],
                         ["claude-opus-5-6", "claude-fable-5-2", "claude-opus-4-6"])
        last = rows[-1]
        self.assertEqual((last["name"], last["levels"], last["more"]), ("Opus 4.6", ["low", "medium", "high", "max"], True))

    def test_the_model_in_use_is_always_listed(self):
        rows = self.get("/v1/brain/models/claude")["models"]
        self.assertEqual((rows[0]["id"], rows[0]["name"]), ("claude-sonnet-5-5", "Sonnet 5.5"))

    def test_the_list_is_kept_and_read_again_when_asked(self):
        self.get("/v1/brain/models/claude")
        self.get("/v1/brain/models/claude")
        self.assertEqual(brainlist._ask_claude.call_count, 1)
        self.get("/v1/brain/models/claude?refresh=true")
        self.assertEqual(brainlist._ask_claude.call_count, 2)

    def test_a_silent_cli_leaves_the_known_models(self):
        brainlist._ask_claude.return_value = []
        rows = self.get("/v1/brain/models/claude")["models"]
        self.assertIn("claude-opus-5-6", [row["id"] for row in rows])

    def test_a_provider_lists_only_models_that_take_tools(self):
        settings.set_setting("provider.openrouter.api_key", "or-test")
        with mock.patch.object(brainlist.httpx, "get", return_value=reply(body=OPENROUTER)) as get:
            rows = self.get("/v1/brain/models/openrouter")["models"]
        self.assertEqual(get.call_args.args[0], "https://openrouter.ai/api/v1/models")
        self.assertEqual({row["id"]: row["levels"] for row in rows},
                         {"example/plain": [], "example/thinker": ["low", "medium", "high"]})

    def test_a_list_without_details_leaves_out_what_does_not_chat(self):
        rows = brainlist.read_listed([{"id": "models/chat-1"}, {"id": "text-embed-1"}, {"id": "whisper-large"}, {"id": "x-tts"}])
        self.assertEqual([(row["id"], row["levels"]) for row in rows], [("chat-1", ["low", "medium", "high"])])

    def test_a_refused_key_and_a_dead_provider_say_so_without_the_key(self):
        settings.set_setting("provider.openai.api_key", "sk-hidden")
        with mock.patch.object(brainlist.httpx, "get", return_value=reply(401)):
            self.assertEqual(self.get("/v1/brain/models/openai", 400)["detail"], "OpenAI refused the key.")
        with mock.patch.object(brainlist.httpx, "get", side_effect=httpx.ConnectError("sk-hidden")):
            self.assertEqual(self.get("/v1/brain/models/openai", 502)["detail"], "OpenAI could not be reached.")

    def test_a_provider_without_a_key_is_never_asked(self):
        with mock.patch.object(brainlist.httpx, "get") as get:
            self.get("/v1/brain/models/openai", 409)
            self.get("/v1/brain/models/nobody", 404)
        get.assert_not_called()

    def test_the_interfaces_say_what_is_missing_and_never_a_key(self):
        settings.set_setting("provider.openrouter.api_key", "or-hidden")
        settings.set_setting("provider.example.base_url", "https://api.example.com/v1")
        text = self.client.get("/v1/brain/choices", headers=HEADERS).text
        self.assertNotIn("or-hidden", text)
        rows = {row["id"]: row for row in json.loads(text)["interfaces"]}
        self.assertTrue(rows["claude"]["ready"])
        self.assertEqual((rows["default"]["name"], rows["default"]["problem"]), ("Fireworks", "no_key"))
        self.assertTrue(rows["openrouter"]["ready"] and rows["openrouter"]["key_set"])
        self.assertTrue(rows["ollama"]["ready"])
        self.assertEqual((rows["example"]["name"], rows["example"]["key"]), ("Example", "provider.example.api_key"))


    def test_a_wrong_key_is_told_even_when_the_list_is_open(self):
        settings.set_setting("provider.openrouter.api_key", "or-wrong")
        answers = lambda url, **_: reply(401) if url.endswith("/key") else reply(body=OPENROUTER)
        with mock.patch.object(brainlist.httpx, "get", side_effect=answers):
            self.get("/v1/brain/models/openrouter", 400)

    def test_a_provider_under_the_default_address(self):
        settings.set_setting("llm_base_url", "https://api.openai.com/v1")
        settings.set_setting("llm_api_key", "")
        rows = {row["id"]: row for row in brainlist.interfaces()}
        self.assertEqual((rows["default"]["name"], rows["default"]["problem"]), ("OpenAI", "no_key"))
        self.assertNotIn("openai", rows)
        settings.set_setting("brain.backend", "api")
        settings.set_setting("brain.api.provider", "openai")
        self.assertIn("openai", [row["id"] for row in brainlist.interfaces()])

    def test_a_server_of_his_own_may_need_no_key(self):
        settings.set_setting("provider.workshop.base_url", "http://models.example.com:8000/v1")
        self.assertTrue(next(row for row in brainlist.interfaces() if row["id"] == "workshop")["ready"])
        self.assertEqual(llm.resolve_brain("workshop|example"), ("http://models.example.com:8000/v1", "", "example"))
        with self.assertRaises(llm.LLMError):
            llm.resolve_brain("openai|example")

    def test_the_setup_sees_a_brain_on_any_provider(self):
        settings.set_setting("brain.backend", "api")
        settings.set_setting("llm_api_key", "")
        self.assertFalse(components._brain())
        settings.set_setting("brain.api.provider", "ollama")
        self.assertTrue(components._brain())


class TestPick(Case):
    def test_nothing_changes_until_he_picks(self):
        now = self.get("/v1/brain")
        self.assertEqual((now["interface"], now["router"], now["model"], now["effort"]), ("claude", True, "claude-sonnet-5-5", "medium"))

    def decided(self, origin="web"):
        with mock.patch.object(brains.route, "log"):
            return brains.pick_tier("main", "what is on my calendar", None, origin)

    def test_a_picked_model_answers_the_next_line(self):
        self.assertEqual(self.decided().model, "claude-opus-5-6")
        out = self.put("/v1/brain", model="claude-fable-5-2", effort="high")
        self.assertEqual((out["router"], out["name"], out["effort"]), (False, "Fable 5.2", "high"))
        decision = self.decided()
        self.assertEqual((decision.model, decision.effort), ("claude-fable-5-2", "high"))
        aloud = self.decided("spoken aloud at his desk, transcribed by Whisper, the reply is spoken aloud")
        self.assertEqual((aloud.model, aloud.effort, bool(aloud.background)), ("claude-fable-5-2", "high", False))

    def test_auto_comes_back(self):
        self.put("/v1/brain", model="claude-fable-5-2")
        self.assertTrue(self.put("/v1/brain", auto=True)["router"])
        self.assertEqual(self.decided().model, "claude-opus-5-6")

    def test_a_level_alone_is_refused_while_auto_picks_it(self):
        self.put("/v1/brain", 409, effort="high")
        self.put("/v1/brain", auto=False)
        self.assertEqual(self.put("/v1/brain", effort="high")["effort"], "high")

    def test_a_level_the_model_does_not_take(self):
        self.get("/v1/brain/models/claude")
        self.put("/v1/brain", 400, model="claude-opus-4-6", effort="xhigh")
        self.put("/v1/brain", model="claude-opus-5-6", effort="xhigh")
        self.assertEqual(self.put("/v1/brain", model="claude-opus-4-6")["effort"], "high")

    def test_what_is_no_model_is_refused(self):
        for model in ("--dangerous", "a b", "claude-haiku-5-5", "x" * 300):
            self.put("/v1/brain", 400, model=model)
        self.assertTrue(self.get("/v1/brain")["router"])

    def test_a_provider_has_to_answer_before_it_is_kept(self):
        settings.set_setting("provider.openrouter.api_key", "or-test")
        with mock.patch.object(llm.httpx, "post", return_value=reply(500, text="broken")):
            self.assertIn("Nothing was changed", self.put("/v1/brain", 502, interface="openrouter", model="example/thinker")["detail"])
        self.assertEqual(self.get("/v1/brain")["interface"], "claude")
        with mock.patch.object(llm.httpx, "post", return_value=reply(body=ANSWER)) as post:
            out = self.put("/v1/brain", interface="openrouter", model="example/thinker", effort="high")
        self.assertEqual(post.call_args.args[0], "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(post.call_args.kwargs["json"]["reasoning_effort"], "high")
        self.assertEqual((out["interface"], out["backend"], out["model"], out["effort"], out["router"]),
                         ("openrouter", "api", "example/thinker", "high", False))
        self.assertEqual(settings.get("llm_model"), settings.DEFAULTS["llm_model"])

    def test_a_provider_without_a_key_is_refused(self):
        self.put("/v1/brain", 409, interface="openai", model="example")
        self.put("/v1/brain", 400, backend="opencode")

    def test_the_older_switch_still_stores_a_brain_before_its_key(self):
        out = self.put("/v1/brain", backend="api", model="example/thinker", effort="high")
        self.assertEqual((out["backend"], out["interface"], out["model"], out["effort"]), ("api", "default", "example/thinker", "high"))
        self.assertEqual(self.put("/v1/brain", backend="claude")["interface"], "claude")

    def test_a_trial_carries_a_tool(self):
        settings.set_setting("provider.openai.api_key", "oa-test")
        with mock.patch.object(brainlist.httpx, "get", return_value=reply(body={"data": []})), \
                mock.patch.object(llm.httpx, "post", return_value=reply(400, text="tools are not supported")) as post:
            self.put("/v1/brain", 502, interface="openai", model="example")
        self.assertTrue(post.call_args.kwargs["json"]["tools"])

    def test_a_level_is_checked_with_no_list_held(self):
        self.put("/v1/brain", 400, model="claude-opus-4-6", effort="xhigh")
        settings.set_setting("provider.openrouter.api_key", "or-test")
        with mock.patch.object(brainlist.httpx, "get", return_value=reply(body=OPENROUTER)), \
                mock.patch.object(brainlist, "try_out"):
            self.put("/v1/brain", 400, interface="openrouter", model="example/plain", effort="high")
            self.assertEqual(self.put("/v1/brain", interface="openrouter", model="example/plain")["effort"], "")

    def test_a_key_never_reaches_the_log(self):
        with self.assertLogs("hub.brainlist", "WARNING") as logs, mock.patch.object(brainlist, "_levels", return_value=None):
            for key in ("made-up\nkey", "made-up-kæy"):
                settings.set_setting("provider.openai.api_key", key)
                settings.set_setting("provider.openai.base_url", "http://127.0.0.1:9")
                self.put("/v1/brain", 502, interface="openai", model="example")
        self.assertNotIn("made-up", " ".join(logs.output))
        self.assertEqual(llm.headers(" made-up-key\n"), {"Authorization": "Bearer made-up-key"})

    def test_the_picked_provider_runs_the_turn(self):
        settings.set_setting("provider.openrouter.api_key", "or-test")
        with mock.patch.object(brainlist, "try_out"):
            self.put("/v1/brain", interface="openrouter", model="example/thinker")
        seen = {}

        def agent(text, cfg, brain, ctx):
            seen["brain"] = brain
            return "Done.", []

        with mock.patch.object(brains.agent, "run_agent", agent):
            turn = asyncio.run(brains.run_picked("main", "hi", "web"))
        self.assertEqual(seen["brain"], ("https://openrouter.ai/api/v1", "or-test", "example/thinker"))
        self.assertEqual((turn.text, turn.model), ("Done.", "example/thinker"))


class TestParts(Case):
    def test_a_part_declares_the_model_it_runs_on(self):
        from hub.parts.mail import mailstore
        from hub.parts.meals import meals
        from hub.parts.food import pizza

        runs = {"mail.people": (mailstore.DEFAULTS["mail.model.priority"], mailstore.DEFAULTS["mail.effort.priority"]),
                "mail.machines": (mailstore.DEFAULTS["mail.model.default"], mailstore.DEFAULTS["mail.effort.default"]),
                "mail.replies": (mailstore.DEFAULTS["mail.model.reply"], mailstore.DEFAULTS["mail.effort.reply"]),
                "meals.photos": (meals.MODEL, meals.EFFORT), "products.labels": (models.OPUS, models.EFFORT), "food.orders": (pizza.MODEL, pizza.EFFORT),
                "group.added": (models.OPUS, models.EFFORT),
                "orders.judge": (settings.DEFAULTS["orders.judge.model"], settings.DEFAULTS["orders.judge.effort"]),
                "dialogue.mind": (settings.DEFAULTS["dialogue.model"], settings.DEFAULTS["dialogue.effort"]),
                "selftest.fixes": (settings.DEFAULTS["selftest.fix_model"], settings.DEFAULTS["selftest.fix_effort"])}
        declared = {use.id: (use.model, use.effort) for part in components.COMPONENTS for use in part.uses}
        self.assertEqual({pid: (brainlist.ALIASES.get(model, model), effort) for pid, (model, effort) in runs.items()}, declared)

    def test_the_routers_tiers_and_back_to_the_default(self):
        row = self.put("/v1/brain/parts/tier.deep", model="claude-fable-5-2", effort="xhigh")
        self.assertEqual((row["name"], row["effort"], row["default"]["effort"]), ("Fable 5.2", "xhigh", "high"))
        self.assertEqual(brains.route.model_effort("deep"), ("claude-fable-5-2", "xhigh"))
        self.assertEqual(self.put("/v1/brain/parts/tier.deep")["model"], "claude-opus-5-6")
        self.assertEqual(brains.route.model_effort("deep"), ("claude-opus-5-6", "high"))

    def test_mail_keeps_its_model_and_level_apart(self):
        self.put("/v1/brain/parts/mail.people", model="claude-fable-5-2", effort="high")
        self.assertEqual((settings.get("mail.model.priority"), settings.get("mail.effort.priority")), ("claude-fable-5-2", "high"))

    def test_scheduled_tasks_follow_the_chat_until_they_have_their_own(self):
        row = next(r for r in self.get("/v1/brain/choices")["parts"] if r["id"] == "scheduled")
        self.assertEqual((row["model"], row["can_follow"]), (None, True))
        self.put("/v1/brain/parts/scheduled", model="claude-fable-5-2", effort="high")
        with mock.patch.object(brains.route, "log"):
            due = brains.pick_tier("main", "sum up the week", None, brains.SCHEDULED_ORIGIN)
            typed = brains.pick_tier("main", "sum up the week", None, "web")
        self.assertEqual((due.model, due.effort), ("claude-fable-5-2", "high"))
        self.assertEqual(typed.model, "claude-opus-5-6")

    def test_a_schedule_with_its_own_pick_comes_before_the_model_for_all_of_them(self):
        self.put("/v1/brain/parts/scheduled", model="claude-fable-5-2", effort="high")
        with mock.patch.object(brains.route, "log"):
            for on in (True, False):
                with mock.patch.object(brains.route, "enabled", return_value=on):
                    for pick, runs in ((("claude-opus-5-6", "xhigh"), ("claude-opus-5-6", "xhigh")),
                                       (("claude-opus-5-6", ""), ("claude-opus-5-6", "high")),
                                       (("", "low"), ("claude-fable-5-2", "low"))):
                        due = brains.pick_tier("main", "sum up the week", None, brains.SCHEDULED_ORIGIN, pick=pick)
                        self.assertEqual((due.model, due.effort), runs)
        self.put("/v1/brain/parts/scheduled")
        settings.set_setting("brain.backend", "api")
        self.assertEqual([brains.turn_backend(brains.SCHEDULED_ORIGIN, pick) for pick in (None, ("", "high"), ("claude-opus-5-6", ""))],
                         ["api", "api", "claude"])

    def test_a_scheduled_task_with_its_own_model_runs_on_claude_code(self):
        settings.set_setting("brain.backend", "api")
        self.assertEqual(brains.turn_backend(brains.SCHEDULED_ORIGIN), "api")
        self.put("/v1/brain/parts/scheduled", model="claude-fable-5-2")
        self.assertEqual((brains.turn_backend(brains.SCHEDULED_ORIGIN), brains.turn_backend("web")), ("claude", "api"))
        settings.set_setting(brains.SCHEDULED_KEY, "claude-haiku-5-5|high")
        self.assertNotIn("haiku", settings.get(brains.SCHEDULED_KEY))

    def test_an_unknown_part(self):
        self.put("/v1/brain/parts/nothing", 404, model="claude-fable-5-2")


class TestFallbacks(Case):
    def test_a_fallback_is_tried_and_then_answers(self):
        self.assertEqual(self.get("/v1/brain/choices")["fallbacks"], {"failed": None, "signed_out": None})
        settings.set_setting("provider.openrouter.api_key", "or-test")
        with mock.patch.object(llm.httpx, "post", return_value=reply(body=ANSWER)):
            out = self.put("/v1/brain/fallbacks/failed", interface="openrouter", model="example/thinker")["fallbacks"]
        self.assertEqual(out["failed"]["model"], "example/thinker")
        self.assertEqual(out["signed_out"]["name"], "gemini-3.8-flash")
        api = mock.AsyncMock(return_value=brains.Turn(backend="api", text="Hi."))
        with mock.patch.object(brains, "run_api", new=api):
            asyncio.run(brains.run_fallback("main", "hi", "web", brains.Turn(error="claude exited with code 1")))
        self.assertEqual(api.call_args.kwargs["brain"][2], "example/thinker")

    def test_nobody_answers_instead_when_he_says_so(self):
        settings.set_setting("llm_api_key", "fw-test")
        settings.set_setting("provider.openrouter.api_key", "or-test")
        self.assertTrue(brains.fallback_allowed())
        self.put("/v1/brain/fallbacks/failed")
        self.assertEqual(self.put("/v1/brain/fallbacks/signed_out")["fallbacks"], {"failed": None, "signed_out": None})
        self.assertIsNone(asyncio.run(brains.run_fallback("main", "hi", "web", brains.Turn(error="gone"))))

    def test_nobody_answers_a_spent_login_when_only_that_is_off(self):
        settings.set_setting("llm_api_key", "fw-test")
        out = self.put("/v1/brain/fallbacks/signed_out")["fallbacks"]
        self.assertEqual((out["signed_out"], bool(out["failed"])), (None, True))
        api = mock.AsyncMock()
        with mock.patch.object(brains, "run_api", new=api):
            turn = asyncio.run(brains.run_fallback("main", "hi", "web", brains.Turn(error="signed out", auth=True)))
        api.assert_not_called()
        self.assertEqual(turn.text, brains.SIGN_IN_ALONE)

    def test_the_sign_in_note_names_who_answers(self):
        self.assertIn("Gemini is answering", brains.sign_in_note("google/gemini-3.8-flash"))
        self.assertIn("thinker is answering", brains.sign_in_note("example/thinker"))


class TestEffort(Case):
    def chat(self, *replies, **kwargs):
        with mock.patch.object(llm.httpx, "post", side_effect=list(replies)) as post:
            llm.chat([{"role": "user", "content": "hi"}], **kwargs)
        return [call.kwargs["json"].get("reasoning_effort") for call in post.call_args_list]

    def test_the_api_brain_thinks_as_hard_as_he_set_it(self):
        self.assertEqual(self.chat(reply(body=ANSWER)), ["low"])
        settings.set_setting("brain.api.effort", "high")
        self.assertEqual(self.chat(reply(body=ANSWER)), ["high"])

    def test_a_model_without_levels_is_asked_again_without_one(self):
        refused = reply(400, text='{"error":"reasoning_effort is not supported"}')
        with mock.patch.object(llm.httpx, "post", side_effect=[refused, reply(body=ANSWER)]) as post:
            llm.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(post.call_count, 2)
        self.assertNotIn("reasoning_effort", post.call_args.kwargs["json"])

    def test_a_model_that_takes_no_temperature_either(self):
        self.assertEqual(self.chat(reply(400, text="temperature must be 1"), reply(400, text="no reasoning_effort here"),
                                   reply(body=ANSWER)), ["low", "low", None])


if __name__ == "__main__":
    unittest.main()
