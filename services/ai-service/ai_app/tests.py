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
EVIDENCE = [
    {"id": 1, "title": "Urban tree", "url": "https://en.wikipedia.org/?curid=587",
     "provider": "Wikipedia", "kind": "Encyclopedia introduction", "description": "Background.",
     "evidence": "Trees in urban environments can provide shade and reduce temperatures. Benefits vary by species and placement."},
    {"id": 2, "title": "City trees study", "url": "https://doi.org/10.1234/city",
     "provider": "Crossref", "kind": "Scholarly metadata", "description": "Journal article, 2024.",
     "evidence": ""},
]
RESEARCH = (
    "Urban trees provide shade and can reduce temperatures in built-up areas. [[source:1]]\n\n"
    "## Where planting helps most\n\n"
    "- The cooling effect varies depending on where trees are planted. [[source:1]]"
)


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

    def test_entire_maximum_length_article_is_scored_without_truncation(self):
        from .analyzer import get_words
        from .style_scores import original_style_scores
        self.assertEqual(MAX_CONTENT_LENGTH, 100_000)
        article = (SAMPLE * (MAX_CONTENT_LENGTH // len(SAMPLE) + 1))[:MAX_CONTENT_LENGTH]
        result = analyze_writing(article)
        self.assertNotIn("error", result)
        expected = original_style_scores(article)
        self.assertEqual(result["human_percent"], expected["human_percent"])
        self.assertEqual(result["ai_percent"], expected["ai_percent"])
        self.assertEqual(result["criteria"], expected["metrics"])
        self.assertEqual(result["word_count"], len(get_words(article)))
        self.assertIn("100,000", analyze_writing(article + "x")["error"])

    def test_sentence_split_does_not_retry_every_suffix_of_punctuation_run(self):
        import re
        from .analyzer import SENTENCE_PATTERN
        old_pattern = re.compile(r"[.!?]+(?:[\s\"”’]+|$)|\n{2,}")
        sample = "One sentence... Another one!? \"Quote.\"\n\nNo break!!!word. End!"
        self.assertEqual(SENTENCE_PATTERN.split(sample), old_pattern.split(sample))
        # A long punctuation run followed by a letter is not a sentence delimiter.
        article = SAMPLE + "!" * 70_000 + "word continues normally."
        result = analyze_writing(article)
        self.assertNotIn("error", result)
        self.assertEqual(len(result["criteria"]), 6)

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
        patcher = patch("ai_app.views.collect_evidence", return_value=(EVIDENCE, []))
        self.collect = patcher.start()
        self.addCleanup(patcher.stop)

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

    def test_published_article_length_is_accepted_by_analysis_endpoint(self):
        article = (SAMPLE + " ") * 250
        self.assertGreater(len(article), 20_000)
        response = self.client.post("/api/ai/analyze-writing/", {"content": article}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["word_count"], len(article.split()))
        self.assertEqual(len(response.json()["criteria"]), 6)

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
    def test_research_returns_the_model_answer_without_structured_output(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=RESEARCH))])
        question = "How do urban trees reduce city temperatures?"
        response = self.client.post("/api/ai/generate-blog/", {"topic": question}, format="json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["verification"], "source_linked_not_fact_checked")
        self.assertEqual(payload["content"], RESEARCH.replace("[[source:1]]", "[1](<https://en.wikipedia.org/?curid=587>)"))
        self.assertEqual([source["id"] for source in payload["sources"]], [1])
        self.assertNotIn("evidence", payload["sources"][0])
        self.collect.assert_called_once_with(question)
        user_message = create.call_args.kwargs["messages"][1]["content"]
        self.assertTrue(user_message.startswith(question))
        self.assertIn("Trees in urban environments", user_message)
        self.assertNotIn("City trees study", user_message)
        self.assertNotIn("response_format", create.call_args.kwargs)
        self.assertEqual(create.call_count, 1)
        self.assertEqual(create.call_args.kwargs["model"], "openai/gpt-oss-20b")
        self.assertEqual(create.call_args.kwargs["reasoning_effort"], "low")
        self.assertEqual(create.call_args.kwargs["max_completion_tokens"], 4096)
        system_prompt = create.call_args.kwargs["messages"][0]["content"]
        self.assertIn("Answer the user's actual question directly", system_prompt)
        self.assertIn("concrete developments", system_prompt)
        self.assertIn("competing explanations", system_prompt)
        self.assertIn("no fixed template", system_prompt)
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
    def test_research_provider_error_is_redacted(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        create.side_effect = RuntimeError("PROVIDER_SECRET")
        response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("PROVIDER_SECRET", response.content.decode())

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test", "GROQ_MODEL": ""})
    def test_research_never_drops_prose_for_invalid_or_metadata_only_citations(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        raw = "Urban trees provide shade. [[source:1]]\n\nOther context. [[source:2]]\n\nKeep this sentence. [[source:999]]"
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])
        result = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
        self.assertEqual(result.status_code, 200)
        content = result.json()["content"]
        self.assertIn("Urban trees provide shade. [1](<https://en.wikipedia.org/?curid=587>)", content)
        self.assertIn("Other context.", content)
        self.assertIn("Keep this sentence.", content)
        self.assertNotIn("[[source:", content)
        self.assertEqual([source["id"] for source in result.json()["sources"]], [1])
        self.assertEqual(create.call_count, 1)

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    def test_research_empty_provider_response_returns_clear_error(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        for raw in (None, "", "   "):
            create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])
            response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
            self.assertEqual(response.status_code, 502)
            self.assertIn("Groq returned an empty answer", response.json()["error"])
        self.assertEqual(create.call_count, 3)

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test", "GROQ_MODEL": "custom-model"})
    def test_research_custom_model_uses_free_text_too(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=RESEARCH))])
        response = self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("response_format", create.call_args.kwargs)

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    def test_research_exact_reported_question_survives_irrelevant_search_and_bad_citation(self, groq):
        self.authenticate()
        question = "why did companies shifting to post quantum encrption"
        irrelevant = {
            "id": 2, "title": "Did the Tax Cuts and Jobs Act Reduce Profit Shifting by US Companies?",
            "url": "https://doi.org/10.1234/tax", "provider": "Crossref", "kind": "Scholarly metadata",
            "description": "Tax research.", "evidence": "",
        }
        self.collect.return_value = ([irrelevant], [])
        create = groq.return_value.chat.completions.create
        raw = ("Companies are moving to post-quantum cryptography because future quantum computers "
               "could threaten today's public-key cryptography. [[source:999]]\n\n"
               "**Harvest now, decrypt later:** encrypted data collected today could be decrypted in the future.")
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])
        response = self.client.post("/api/ai/generate-blog/", {"topic": question}, format="json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["generation"], "model")
        self.assertEqual(payload["verification"], "unverified_model_knowledge")
        self.assertIn("Companies are moving to post-quantum cryptography", payload["content"])
        self.assertIn("**Harvest now, decrypt later:**", payload["content"])
        self.assertEqual(payload["sources"], [])
        self.assertIn("model knowledge", payload["disclaimer"])
        self.assertNotIn("Tax Cuts", response.content.decode())
        self.assertEqual(create.call_args.kwargs["messages"][1]["content"], question)
        self.assertEqual(create.call_count, 1)

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    def test_research_still_answers_if_optional_retrieval_crashes(self, groq):
        self.authenticate()
        self.collect.side_effect = RuntimeError("provider details")
        answer = "A mutex is a mutual exclusion lock."
        create = groq.return_value.chat.completions.create
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answer))])
        response = self.client.post("/api/ai/generate-blog/", {"topic": "What is a mutex?"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["content"], answer)
        self.assertEqual(response.json()["sources"], [])
        self.assertNotIn("provider details", response.content.decode())
        self.assertEqual(create.call_count, 1)

    @patch("ai_app.views.Groq")
    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    def test_research_rate_limit(self, groq):
        self.authenticate()
        create = groq.return_value.chat.completions.create
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=RESEARCH))])
        for _ in range(5):
            self.assertEqual(self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json").status_code, 200)
        self.assertEqual(self.client.post("/api/ai/generate-blog/", {"topic": "Urban trees"}, format="json").status_code, 429)
        self.assertEqual(create.call_count, 5)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "folio-source-tests"}})
@patch.dict(os.environ, {"GROQ_API_KEY": ""})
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

    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test", "GROQ_MODEL": ""})
    @patch("ai_app.research_sources.Groq")
    @patch("ai_app.research_sources.requests.get")
    def test_exact_user_question_is_rewritten_and_unrelated_tax_results_are_filtered(self, request_get, groq):
        question = "why did companies shifting to post quantum encrption"
        query = "post-quantum cryptography migration"
        create = groq.return_value.chat.completions.create
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=query))])
        wiki = {"query": {"search": [
            {"pageid": 135, "title": "Post-quantum cryptography"},
            {"pageid": 136, "title": "Harvest now, decrypt later",
             "snippet": "Migration to <span>post-quantum cryptography</span> helps protect data from future decryption."},
        ]}}
        papers = {"message": {"items": [
            {"DOI": "10.1234/tax", "title": ["Did the Tax Cuts and Jobs Act Reduce Profit Shifting by US Multinational Companies?"]},
            {"DOI": "10.1234/pqc", "title": ["Post-quantum cryptography migration in enterprises"]},
            {"DOI": "10.1234/intra", "title": ["Intra-Industry Differences I: Why Companies Differ"]},
        ]}}
        request_get.side_effect = [self.response(wiki), self.response(papers)]
        response = self.client.post(self.route, {"topic": question}, format="json")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["topic"], question)
        self.assertEqual(result["search_query"], query)
        self.assertEqual(len(result["sources"]), 3)
        self.assertEqual({source["title"] for source in result["sources"]},
                         {"Post-quantum cryptography", "Post-quantum cryptography migration in enterprises", "Harvest now, decrypt later"})
        self.assertTrue(all("match_text" not in source for source in result["sources"]))
        self.assertNotIn("Tax Cuts", response.content.decode())
        self.assertEqual(request_get.call_args_list[0].kwargs["params"]["srsearch"], query)
        self.assertEqual(request_get.call_args_list[1].kwargs["params"]["query.bibliographic"], query)
        self.assertEqual(create.call_args.kwargs["messages"][1]["content"], question)
        self.assertNotIn("response_format", create.call_args.kwargs)
        self.assertEqual(create.call_count, 1)

    @patch("ai_app.research_sources.Groq")
    @patch("ai_app.research_sources.requests.get")
    def test_source_lookup_remains_available_without_groq_key(self, request_get, groq):
        request_get.side_effect = [self.response(self.wiki), self.response(self.crossref)]
        response = self.client.post(self.route, {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["search_query"], "Urban trees")
        self.assertEqual(len(response.json()["sources"]), 2)
        groq.assert_not_called()

    @patch.dict(os.environ, {"GROQ_API_KEY": "disposable-test"})
    @patch("ai_app.research_sources.Groq")
    @patch("ai_app.research_sources.requests.get")
    def test_source_lookup_falls_back_if_query_rewrite_fails(self, request_get, groq):
        groq.return_value.chat.completions.create.side_effect = RuntimeError("private provider details")
        request_get.side_effect = [self.response(self.wiki), self.response(self.crossref)]
        response = self.client.post(self.route, {"topic": "Urban trees"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["search_query"], "Urban trees")
        self.assertEqual(len(response.json()["sources"]), 2)
        self.assertNotIn("private provider details", response.content.decode())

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

@patch.dict(os.environ, {"GROQ_API_KEY": ""})
class ResearchEvidenceTests(SimpleTestCase):
    @patch("ai_app.research_brief.get_json")
    def test_provider_extracts_and_abstracts_only(self, get_json):
        from .research_brief import collect_evidence, model_evidence, public_sources
        from .research_sources import WIKIPEDIA_API, CROSSREF_API
        def response(url, params):
            if url == WIKIPEDIA_API:
                self.assertEqual(params["prop"], "extracts")
                return {"query": {"pages": [
                    {"pageid": 587, "title": "Urban trees", "index": 1,
                     "extract": "An urban tree can provide shade and reduce local temperatures depending on site conditions."},
                    {"pageid": "javascript:bad", "title": "bad", "extract": "not evidence"},
                ]}}
            self.assertEqual(url, CROSSREF_API)
            self.assertIn("abstract", params["select"])
            return {"message": {"items": [
                {"DOI": "10.1234/tree", "title": ["Trees and heat"],
                 "abstract": "<jats:p>Vegetation can mitigate urban heat in some locations, but effects vary by climate.</jats:p>"},
                {"DOI": "10.1234/titleonly", "title": ["Tree bibliography"], "container-title": ["Urban Studies"]},
            ]}}
        get_json.side_effect = response
        sources, warnings = collect_evidence("Urban trees")
        self.assertEqual(warnings, [])
        self.assertEqual(len(sources), 3)
        evidence = model_evidence(sources)
        self.assertEqual([record["id"] for record in evidence], [1, 2])
        self.assertNotIn("<jats:p>", evidence[1]["excerpt"])
        links = public_sources(sources)
        self.assertFalse(links[2]["evidence_available"])
        self.assertNotIn("evidence", links[1])
        self.assertEqual(links[0]["url"], "https://en.wikipedia.org/?curid=587")

    @patch("ai_app.research_brief.search_query", return_value="post-quantum cryptography migration")
    @patch("ai_app.research_brief.get_json")
    def test_ai_evidence_uses_same_focused_query_and_filters_unrelated_records(self, get_json, rewrite):
        from .research_brief import collect_evidence, model_evidence
        from .research_sources import WIKIPEDIA_API
        question = "why did companies shifting to post quantum encrption"
        def response(url, params):
            if url == WIKIPEDIA_API:
                self.assertEqual(params["gsrsearch"], "post-quantum cryptography migration")
                return {"query": {"pages": [{"pageid": 135, "title": "Post-quantum cryptography",
                    "extract": "Post-quantum cryptography develops cryptographic algorithms intended to resist quantum attacks."}]}}
            self.assertEqual(params["query.bibliographic"], "post-quantum cryptography migration")
            return {"message": {"items": [
                {"DOI": "10.1234/tax", "title": ["Did the Tax Cuts and Jobs Act Reduce Profit Shifting by US Multinational Companies?"],
                    "abstract": "The underlying analysis concerns the effects of tax policy on multinational companies and the incentive to relocate income."},
            ]}}
        get_json.side_effect = response
        sources, warnings = collect_evidence(question)
        self.assertEqual(warnings, [])
        rewrite.assert_called_once_with(question)
        self.assertEqual([source["title"] for source in sources], ["Post-quantum cryptography"])
        self.assertEqual(len(model_evidence(sources)), 1)

    @patch("ai_app.research_brief.get_json")
    def test_one_provider_outage_preserves_evidence(self, get_json):
        from .research_brief import collect_evidence, model_evidence
        from .research_sources import WIKIPEDIA_API, SourceProviderError
        def response(url, params):
            if url == WIKIPEDIA_API:
                raise SourceProviderError("private provider details")
            return {"message": {"items": [{"DOI": "10.1234/tree", "title": ["Trees"],
                "abstract": "Recent studies investigate the environmental effects of trees in urban locations."}]}}
        get_json.side_effect = response
        sources, warnings = collect_evidence("Urban trees")
        self.assertEqual(len(model_evidence(sources)), 1)
        self.assertEqual(warnings, ["Wikipedia evidence retrieval was temporarily unavailable."])
