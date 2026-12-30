import json
import os
import httpx
from groq import AuthenticationError, NotFoundError, RateLimitError
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from .analyzer import MAX_CONTENT_LENGTH, analyze_writing

SAMPLE = (
    "I walked to town. It is worth noting that trees offer shade in the summer. "
    "We stopped briefly to listen to the birds before continuing towards the library."
)
RESEARCH = {
    "background_questions": ["What background should an introductory reader understand?"],
    "angles_to_explore": ["How might two contrasting approaches compare?"],
    "fact_check_questions": ["What evidence should the author check before publishing?"],
}


class StyleMetricTests(SimpleTestCase):
    def test_original_six_scores_and_descriptive_metrics(self):
        result = analyze_writing(SAMPLE)
        self.assertNotIn("error", result)
        self.assertEqual(result["human_percent"], 34)
        self.assertEqual(result["ai_percent"], 66)
        self.assertEqual(set(result["criteria"]), {"burstiness", "vocabulary_diversity", "hedge_phrases",
            "human_markers", "punctuation_variety", "sentence_uniformity"})
        self.assertEqual(sum(c["weight"] for c in result["criteria"].values()), 100)
        weighted = sum(c["score"] * c["weight"] for c in result["criteria"].values())
        self.assertEqual(result["human_percent"], round(weighted))
        self.assertTrue(all(0 <= c["score"] <= 1 for c in result["criteria"].values()))
        self.assertEqual(result["sentence_count"], 3)
        self.assertEqual(result["metrics"]["filler_phrases"]["value"], 1)
        self.assertEqual(result["metrics"]["personal_voice"]["value"], 2)
        self.assertGreater(result["metrics"]["sentence_variation"]["value"], 0)
        self.assertGreater(result["metrics"]["vocabulary_diversity"]["value"], 0)
        self.assertTrue(result["suggestions"])
        self.assertIn("not probabilities of authorship", result["disclaimer"])

    def test_short_sentence_sample_has_null_spread(self):
        passage = "Here is a longer passage, with many ordinary English words for a single illustrative sentence."
        self.assertIsNone(analyze_writing(passage)["metrics"]["sentence_variation"]["value"])

    def test_reject_invalid_and_oversized_samples(self):
        for value in [None, 12, {}, ["words"], "", " " * 60, "!" * 100,
                      "1234567890 " * 12, "नमस्ते सभी लोगों को यह एक उदाहरण है। " * 5,
                      "word " * (MAX_CONTENT_LENGTH // 5 + 1)]:
            with self.subTest(value=repr(value)[:50]):
                self.assertIn("error", analyze_writing(value))

    def test_latinate_words_and_contractions_are_counted(self):
        text = "I’m visiting the café today and we’re reading a book there before the evening arrives."
        result = analyze_writing(text)
        self.assertNotIn("error", result)
        self.assertEqual(result["metrics"]["personal_voice"]["value"], 2)
        self.assertEqual(result["word_count"], 15)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "folio-ai-tests"}})
class AiEndpointTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def authenticate(self):
        self.client.force_authenticate(user=SimpleNamespace(id=42, username="author", is_authenticated=True))

    def test_analyzer_public_success_and_invalid_types(self):
        route = "/api/ai/analyze-writing/"
        for data in [{"content": 123}, {"content": "!" * 70}, ["invalid"], {"content": "a" * (MAX_CONTENT_LENGTH + 1)}]:
            with self.subTest(data=str(data)[:40]):
                self.assertEqual(self.client.post(route, data, format="json").status_code, 400)
        response = self.client.post(route, {"content": SAMPLE}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["human_percent"] + response.json()["ai_percent"], 100)
        self.assertEqual(len(response.json()["criteria"]), 6)
        self.assertEqual(response.json()["metrics"]["filler_phrases"]["value"], 1)

    def test_analyzer_rate_limit(self):
        for _ in range(30):
            self.assertEqual(self.client.post("/api/ai/analyze-writing/", {"content": SAMPLE}, format="json").status_code, 200)
        self.assertEqual(self.client.post("/api/ai/analyze-writing/", {"content": SAMPLE}, format="json").status_code, 429)

    @patch("ai_app.views.Groq")
    def test_research_requires_login(self, groq):
        response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
        self.assertIn(response.status_code, [401, 403])
        groq.assert_not_called()

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test", "GROQ_MODEL": ""})
    def test_research_returns_unverified_questions(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(RESEARCH)))])
        response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["verification"], "unverified")
        self.assertIn("No web retrieval", payload["disclaimer"])
        self.assertIn("### Background questions", payload["content"])
        self.assertIn("What evidence should", payload["content"])
        self.assertEqual(create.call_args.kwargs["response_format"]["type"], "json_schema")
        self.assertTrue(create.call_args.kwargs["response_format"]["json_schema"]["strict"])
        self.assertEqual(payload["generation"], "model")
        self.assertEqual(create.call_args.kwargs["model"], "openai/gpt-oss-20b")
        self.assertEqual(create.call_args.kwargs["reasoning_effort"], "low")
        self.assertIn("Never write a blog draft", create.call_args.kwargs["messages"][0]["content"])
        self.assertEqual(groq.call_args.kwargs["timeout"], 20.0)

    @patch("ai_app.views.Groq")
    def test_research_malformed_topic_and_missing_key(self, groq):
        self.authenticate()
        for data in [{"topic": 123}, {"topic": 201 * "a"}, {"topic": "   "}, ["invalid"]]:
            self.assertEqual(self.client.post("/api/ai/generate-blog/", data, format="json").status_code, 400)
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
            self.assertEqual(response.status_code, 503)
            self.assertIn("GROQ_API_KEY", response.json()["error"])
        groq.assert_not_called()

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    def test_research_provider_errors_are_actionable_and_redacted(self, groq):
        self.authenticate()
        for exc_class, status_code, expected in [
            (AuthenticationError, 503, "API key"),
            (NotFoundError, 503, "GROQ_MODEL"),
            (RateLimitError, 429, "rate limit"),
        ]:
            with self.subTest(exc_class=exc_class):
                upstream = httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com"))
                groq.return_value.chat.completions.create.side_effect = exc_class(
                    "sensitive provider body", response=upstream, body={"api_key": "do-not-disclose"}
                )
                response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
                self.assertEqual(response.status_code, status_code)
                self.assertIn(expected, response.json()["error"])
                self.assertNotIn("sensitive provider body", response.json()["error"])

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    def test_research_refuses_model_citations_and_hides_provider_error(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        fake = dict(RESEARCH, background_questions=["What can https://invented.example prove?"])
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(fake)))])
        response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["generation"], "mixed")
        self.assertIn("local research checklist", response.json()["disclaimer"])
        self.assertNotIn("invented", response.content.decode())
        create.side_effect = RuntimeError("PROVIDER_SECRET")
        response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("PROVIDER_SECRET", response.content.decode())

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test", "GROQ_MODEL": ""})
    def test_research_normalizes_format_variations_without_discarding_good_questions(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        raw = json.dumps({
            "background_questions": ["1. **What changed in cryptography (2024)?**", "What background matters."],
            "angles_to_explore": ["How do alternatives compare\n in practice?", "What can https://invented.example prove?"],
            "fact_check_questions": ["Which sources establish the timeline"],
            "unexpected": "ignored",
        })
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])
        result = self.client.post("/api/ai/generate-blog/", {"topic": "quantum encryption shift"}, format="json")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["generation"], "model")
        self.assertIn("What changed in cryptography (2024)?", result.json()["content"])
        self.assertIn("What background matters?", result.json()["content"])
        self.assertIn("How do alternatives compare in practice?", result.json()["content"])
        self.assertNotIn("invented.example", result.json()["content"])
        self.assertEqual(create.call_count, 1)

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    def test_research_malformed_model_completion_returns_disclosed_checklist(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        for raw in (None, "{truncated", "not json", json.dumps({"background_questions": []})):
            create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])
            response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["generation"], "template")
            self.assertIn("not AI-generated research", response.json()["disclaimer"])
            self.assertIn("### Background questions", response.json()["content"])
        self.assertEqual(create.call_count, 4)

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test", "GROQ_MODEL": "custom-model"})
    def test_research_custom_model_keeps_json_object_compatibility(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(RESEARCH)))])
        response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(create.call_args.kwargs["response_format"], {"type": "json_object"})

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    def test_research_rate_limit(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(RESEARCH)))])
        for _ in range(5):
            self.assertEqual(self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json").status_code, 200)
        self.assertEqual(self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json").status_code, 429)
        self.assertEqual(create.call_count, 5)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "folio-source-tests"}})
class ResearchSourceTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.route = "/api/ai/research-sources/"
        self.wiki = {"query": {"search": [{
            "pageid": 587,
            "title": "<b>Urban trees</b>",
            "snippet": "<script>Do not return provider snippets</script>",
        }, {"pageid": "https://example.com", "title": "Bad id"}]}}
        self.crossref = {"message": {"items": [{
            "DOI": "10.1234/example?ref=unsafe#fragment",
            "title": ["How <i>trees</i> help cities"],
            "container-title": ["Urban Studies"],
            "published": {"date-parts": [[2024]]},
            "type": "journal-article",
            "URL": "https://untrusted.example",
        }, {"DOI": "javascript:alert(1)", "title": ["Invalid DOI"]}]}}
        self.client.force_authenticate(user=SimpleNamespace(id=44, username="author", is_authenticated=True))

    @staticmethod
    def response(payload, status=200, raw=None):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = status
        response.iter_content.return_value = [json.dumps(payload).encode() if raw is None else raw]
        return response

    @patch("ai_app.research_sources.requests.get")
    def test_source_search_authentication_and_validation(self, request_get):
        response = APIClient().post(self.route, {"topic": "Urban trees"}, format="json")
        self.assertIn(response.status_code, [401, 403])
        self.client.force_authenticate(user=SimpleNamespace(id=44, username="author", is_authenticated=True))
        for data in [{"topic": 123}, {"topic": " "}, {"topic": "a" * 201}, {"topic": "x\ny"}, ["not object"]]:
            self.assertEqual(self.client.post(self.route, data, format="json").status_code, 400)
        request_get.assert_not_called()

    @patch("ai_app.research_sources.requests.get")
    def test_real_metadata_shape_with_only_constructed_links(self, request_get):
        from .research_sources import WIKIPEDIA_API, CROSSREF_API
        request_get.side_effect = [self.response(self.wiki), self.response(self.crossref)]
        response = self.client.post(self.route, {"topic": "Urban trees & shade"}, format="json")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["topic"], "Urban trees & shade")
        self.assertEqual(result["warnings"], [])
        self.assertEqual(len(result["sources"]), 2)
        wiki, paper = result["sources"]
        self.assertEqual(wiki["title"], "Urban trees")
        self.assertEqual(wiki["url"], "https://en.wikipedia.org/?curid=587")
        self.assertEqual(wiki["kind"], "Background")
        self.assertEqual(paper["title"], "How trees help cities")
        self.assertEqual(paper["url"], "https://doi.org/10.1234/example%3Fref%3Dunsafe%23fragment")
        self.assertEqual(paper["kind"], "Scholarly metadata")
        self.assertEqual(paper["description"], "Urban Studies · 2024 · journal article")
        self.assertIn("not verified claims", result["disclaimer"])
        for call, endpoint in zip(request_get.call_args_list, (WIKIPEDIA_API, CROSSREF_API)):
            self.assertEqual(call.args[0], endpoint)
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertEqual(call.kwargs["timeout"], (3, 4))
            self.assertTrue(call.kwargs["stream"])
        self.assertEqual(request_get.call_args_list[0].kwargs["params"]["srsearch"], "Urban trees & shade")
        self.assertEqual(request_get.call_args_list[1].kwargs["params"]["query.bibliographic"], "Urban trees & shade")

    @patch("ai_app.research_sources.requests.get")
    def test_source_partial_failure_and_all_failure(self, request_get):
        from requests.exceptions import Timeout
        request_get.side_effect = [Timeout("private detail"), self.response(self.crossref)]
        response = self.client.post(self.route, {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["warnings"], ["Wikipedia search is temporarily unavailable."])
        self.assertEqual(len(response.json()["sources"]), 1)
        request_get.side_effect = [self.response({}, status=302), self.response({"error": "temporary"})]
        response = self.client.post(self.route, {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private detail", response.content.decode())

    @patch("ai_app.research_sources.requests.get")
    def test_source_limits_and_empty_search(self, request_get):
        from .research_sources import MAX_RESPONSE_BYTES
        request_get.side_effect = [
            self.response({}, raw=b"x" * (MAX_RESPONSE_BYTES + 1)),
            self.response({"message": {"items": []}}),
        ]
        response = self.client.post(self.route, {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [])
        self.assertTrue(response.json()["warnings"])
        request_get.side_effect = [
            self.response({"query": {"search": []}}),
            self.response({"message": {"items": []}}),
        ]
        response = self.client.post(self.route, {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [])
        self.assertEqual(response.json()["warnings"], [])

    @patch("ai_app.research_sources.requests.get")
    def test_source_rate_limit(self, request_get):
        request_get.side_effect = [
            response for _ in range(5)
            for response in (self.response(self.wiki), self.response(self.crossref))
        ]
        for _ in range(5):
            self.assertEqual(self.client.post(self.route, {"topic": "Urban trees"}, format="json").status_code, 200)
        self.assertEqual(self.client.post(self.route, {"topic": "Urban trees"}, format="json").status_code, 429)
        self.assertEqual(request_get.call_count, 10)
