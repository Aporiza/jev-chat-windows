import copy
import json
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import settings
from core import engine, judge
from core.evaluation import export_csv, load_events, metrics, validate
from core.jev_client import JevError
from study_support import ResearchSession, confirm_selected, selected_generation
import test_reliability


def judgment(**changes):
    value = {"action": "make_plan", "uncertain": False,
             "evidence": [{"message": 1, "quote": "明天见"}], "best_index": None}
    value.update(changes)
    return json.dumps(value, ensure_ascii=False)


class JudgeTests(unittest.TestCase):
    messages = [{"from": "her", "text": "我们明天见"}]

    def test_verified_evidence_has_no_psychological_probabilities(self):
        result = judge.parse_judgment(judgment(best_index=1), self.messages, ["甲", "乙"])
        self.assertEqual(result["answers"]["best_reply"], {"choice": "reply_b"})
        self.assertEqual(result["evidence"][0]["quote"], "明天见")
        self.assertNotIn("confidence", json.dumps(result))
        self.assertNotIn("probabilities", json.dumps(result))

    def test_malformed_schema_quotes_and_indices_are_rejected(self):
        invalid = ["not json", "[]", "{}", "```json\n{}\n```",
                   judgment(action="mind_reading"), judgment(uncertain="false"),
                   judgment(best_index=True), judgment(best_index=9), judgment(evidence=[]),
                   judgment(evidence=[{"message": 2, "quote": "明天见"}]),
                   judgment(evidence=[{"message": True, "quote": "明天见"}]),
                   judgment(evidence=[{"message": 1, "quote": "你很生气"}]),
                   judgment(evidence=[{"message": 1, "quote": " "}]),
                   judgment(confidence=0.99), '{"action":"clarify","action":"make_plan"}']
        for raw in invalid:
            with self.subTest(raw=raw), self.assertRaises(JevError):
                judge.parse_judgment(raw, self.messages, ["甲", "乙"])

    def test_uncertainty_never_recommends_a_candidate(self):
        result = judge.parse_judgment(judgment(uncertain=True, best_index=0), self.messages, ["甲"])
        self.assertNotIn("best_reply", result["answers"])

    def test_generic_explicit_boundary_skips_draft(self):
        with patch.object(judge, "chat", return_value=judgment(action="respect_boundary")), \
                patch.object(engine, "draft_candidates") as draft:
            result = engine.analyze([("her", "明天见")], "friends", llm_key="dummy")
        self.assertEqual(result["status"], "boundary")
        draft.assert_not_called()

    def test_initial_uncertainty_cannot_be_overridden_by_later_ranking(self):
        with patch.object(judge, "chat", side_effect=[judgment(uncertain=True), judgment(best_index=0)]), \
                patch.object(engine, "draft_candidates", return_value=["甲", "乙"]):
            result = engine.analyze([("her", "明天见")], "friends", llm_key="dummy")
        self.assertEqual(result["status"], "uncertain")
        self.assertIsNone(result["best_index"])

    def test_generic_reply_index_is_bounded_even_for_external_callers(self):
        with self.assertRaises(JevError):
            judge.parse_judgment(judgment(best_index=3), self.messages, ["a", "b", "c", "d"])

    def test_generic_judge_reuses_llm_without_jev(self):
        with patch.object(judge, "chat", side_effect=[judgment(), judgment(best_index=1)]) as chat, \
                patch.object(engine, "ask") as jev, \
                patch.object(engine, "draft_candidates", return_value=["甲", "乙", "丙"]):
            result = engine.analyze([("her", "我们明天见")], "friends", llm_key="dummy",
                                    provider="custom_openai", model="test-model", base_url="https://example.invalid/v1")
        jev.assert_not_called()
        self.assertEqual(chat.call_args.args[:4], ("openai", "https://example.invalid/v1", "dummy", "test-model"))
        self.assertEqual(result["best_index"], 1)
        self.assertEqual(result["scores"], [None, None, None])

    def test_errors_and_unreliable_evidence_conservatively_degrade(self):
        for response in (RuntimeError("private request"), "broken json", judgment(evidence=[])):
            with self.subTest(response=response), \
                    patch.object(judge, "chat", side_effect=response if isinstance(response, Exception) else None,
                                 return_value=response), \
                    patch.object(engine, "draft_candidates", return_value=["请再确认", "先等等"]):
                result = engine.analyze([("her", "我们明天见")], "friends", llm_key="dummy")
                self.assertEqual(result["status"], "uncertain")
                self.assertIsNone(result["best_index"])
                self.assertTrue(result["explanation"]["warning"])
                self.assertNotIn("private request", json.dumps(result))

    def test_generic_deadline_and_cancellation(self):
        for cancelled in (False, True):
            release, entered = threading.Event(), threading.Event()
            def blocked(*args, **kwargs):
                entered.set()
                release.wait(1)
                return {}
            try:
                with patch.object(engine, "ask_llm", side_effect=blocked), \
                        patch.object(engine, "draft_candidates") as draft:
                    started = time.monotonic()
                    with self.assertRaises(engine.ObsoleteAnalysis if cancelled else JevError):
                        engine.analyze([("her", "我们明天见")], "friends", timeout=0.03,
                                       is_current=lambda: not (cancelled and entered.is_set()))
                    self.assertLess(time.monotonic() - started, 0.7)
                    draft.assert_not_called()
            finally:
                release.set()

    def test_manual_engine_never_calls_any_model(self):
        with patch.object(engine, "ask") as jev, patch.object(engine, "ask_llm") as generic, \
                patch.object(engine, "draft_candidates") as draft:
            result = engine.analyze([], "", condition="A")
        self.assertEqual(result["status"], "manual")
        for mock in (jev, generic, draft):
            mock.assert_not_called()

    def test_b_c_have_identical_initial_model_inputs(self):
        calls = []
        with patch.object(judge, "chat", side_effect=lambda *a, **kw: (calls.append((a, kw)) or judgment())), \
                patch.object(engine, "draft_candidates", return_value=["甲"]) as draft:
            for condition in ("B", "C"):
                engine.analyze([("her", "我们明天见")], "friends", condition=condition, llm_key="dummy")
        self.assertEqual(calls[0][0], calls[1][0])
        for key in ("temperature", "max_tokens", "thinking", "extra_body"):
            self.assertEqual(calls[0][1][key], calls[1][1][key])
        for key in ("model", "provider", "style", "goal", "guidance", "thinking"):
            self.assertEqual(draft.call_args_list[0].kwargs[key], draft.call_args_list[1].kwargs[key])

    def test_settings_without_jev_never_reads_jev_key(self):
        def read(env, data=None):
            self.assertEqual(env, settings.LLM_ENV)
            return "dummy"
        with patch.object(settings, "_config", return_value={}), \
                patch.object(settings, "_get_key", side_effect=read):
            self.assertTrue(settings.has_key())
            config = settings.analysis_settings("")
            self.assertEqual(config.judge_backend, "llm")
            self.assertEqual(config.llm_key, "dummy")
            self.assertEqual(config.jev_key, "")


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 10
        self.session = ResearchSession(self.tmp.name, clock=lambda: self.now, wall=lambda: 1000 + self.now)

    def test_default_off_requires_explicit_opt_in(self):
        self.assertFalse(self.session.emit("copy", text="private"))
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])
        with self.assertRaises(ValueError):
            self.session.start(False, None)

    def test_lifecycle_correction_and_strict_metadata_privacy(self):
        s = self.session
        s.start(True, object(), "CAB")
        self.assertFalse(s.model_allowed)
        s.begin_trial()
        self.assertTrue(s.model_allowed)
        s.correct("private goal", "private style")
        gid = selected_generation(s, index=1)
        s.candidate_event("copy", gid, 1, text="private chat", raw="private model", key="private key")
        s.candidate_event("copy", gid, 1, status=["private exception"], count="private")
        s.candidate_event("fill", gid, 1, status="ok", exception="private exception")
        self.now += 5
        s.confirm(True, False, True, generation_id=gid, candidate_index=1, final_content="not_used")
        s.stop()
        text = s.path.read_text(encoding="utf-8")
        self.assertNotIn("private", text)
        self.assertIsNone(s.goal)
        self.assertEqual(metrics(load_events(s.path))["conditions"]["C"]["corrections"], 1)

    def test_condition_switch_aborts_trial_and_clears_corrections(self):
        s = self.session
        s.start(True, None, "CAB")
        s.begin_trial()
        s.correct("secret", "secret")
        old = s.generation
        s.set_condition("A")
        self.assertGreater(s.generation, old)
        self.assertIsNone(s.trial)
        self.assertIsNone(s.goal)
        s.begin_trial()
        self.assertFalse(s.model_allowed)
        s.confirm(None, True, True)
        rows = load_events(s.path)
        outcome = next(r for r in reversed(rows) if r["event"] == "outcome")
        self.assertIsNone(outcome["adopted"])

    def test_logging_failure_never_raises_and_does_not_report_success(self):
        blocker = Path(self.tmp.name, "not-a-directory")
        blocker.write_text("x")
        s = ResearchSession(blocker)
        s.start(True, None)
        s.begin_trial()
        self.assertFalse(s.emit("manual_edit"))
        self.assertTrue(s.error)
        s.confirm(True)
        s.stop()

    def test_metrics_denominators_missing_and_copy_fill_not_success(self):
        s = self.session
        s.start(True, None, "BCA")
        s.begin_trial()
        gid = selected_generation(s)
        s.candidate_event("copy", gid, 0)
        s.candidate_event("fill", gid, 0, status="ok")
        self.now += 2
        s.confirm(True, True, True, generation_id=gid, candidate_index=0, final_content="verbatim")
        s.begin_trial()
        self.now += 3
        confirm_selected(s, False, False, True)
        s.begin_trial()
        self.now += 1
        s.end_trial()
        s.begin_trial()  # 模拟程序中断留下开放试次
        s.begin_generation()
        stats = metrics(load_events(s.path))["conditions"]["B"]
        self.assertEqual(stats["success_rate_observed"], {"numerator": 1, "denominator": 2, "value": 0.5})
        self.assertEqual(stats["success_rate_all_started_lower_bound"]["value"], 0.25)
        self.assertEqual(stats["missing_outcome"], 2)
        self.assertEqual(stats["missing_end"], 1)
        self.assertEqual(stats["completion_ms"], {"mean": 2500, "n": 2})
        self.assertEqual(stats["self_reported_error_adoption_rate"]["value"], 0.5)
        self.assertEqual(stats["incomplete_generations"], 1)

    def test_zero_denominator_and_missing_error_labels_are_not_zero_rates(self):
        s = self.session
        s.start(True, None, "CAB")
        s.begin_trial()
        confirm_selected(s, None, None, True)
        stats = metrics(load_events(s.path))["conditions"]["C"]
        self.assertIsNone(stats["success_rate_observed"]["value"])
        self.assertIsNone(stats["self_reported_error_adoption_rate"]["value"])
        self.assertEqual(stats["missing_error_assessment"], 1)

    def test_validator_rejects_sensitive_fields_invalid_order_and_nan(self):
        s = self.session
        s.start(True, None)
        s.begin_trial()
        s.confirm(True)
        rows = load_events(s.path)
        for mutate in (lambda r: r[0].update(text="private"),
                       lambda r: r[1].update(sequence=20),
                       lambda r: r[1].update(timestamp=float("nan")),
                       lambda r: r[2].update(event="generate_start"),
                       lambda r: r[2].update(success="=formula"),
                       lambda r: r[2].update(condition="B")):
            bad = copy.deepcopy(rows)
            mutate(bad)
            with self.assertRaises(ValueError):
                validate(bad)
        export_csv(rows, Path(self.tmp.name, "events.csv"))
        self.assertIn("participant", Path(self.tmp.name, "events.csv").read_text(encoding="utf-8-sig"))

    def test_aborted_trial_cannot_also_count_as_a_success(self):
        self.session.start(True, None)
        self.session.begin_trial()
        self.session.confirm(True)
        rows = load_events(self.session.path)
        next(r for r in rows if r["event"] == "trial_end")["status"] = "aborted"
        with self.assertRaises(ValueError):
            validate(rows)

    def test_truncated_json_is_rejected_instead_of_silently_removed(self):
        path = Path(self.tmp.name, "broken.jsonl")
        path.write_text('{"secret":', encoding="utf-8")
        with self.assertRaises(ValueError) as error:
            load_events(path)
        self.assertNotIn("secret", str(error.exception))

    def test_synthetic_fixture_reproduces_and_is_not_real_data(self):
        from tools.synthetic_demo import sample_events
        path = Path(__file__).parent / "fixtures" / "synthetic-events.jsonl"
        rows = load_events(path)
        self.assertEqual(rows, sample_events())
        stats = metrics(rows)
        self.assertTrue(stats["synthetic"])
        self.assertEqual(stats["conditions"]["C"]["started"], 2)
        self.assertEqual(stats["conditions"]["C"]["missing_outcome"], 1)
        self.assertEqual(stats["conditions"]["C"]["generation_failures"], 1)
        self.assertEqual(stats["conditions"]["B"]["generation_ms"], {"mean": 1400, "n": 1})

    def test_cli_rejects_invalid_data_and_exports_synthetic(self):
        import contextlib
        import io
        from tools.evaluate import main
        fixture = Path(__file__).parent / "fixtures" / "synthetic-events.jsonl"
        csv_path = Path(self.tmp.name, "out.csv")
        with patch("sys.argv", ["evaluate", "--input", str(fixture), "--csv", str(csv_path)]), \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            main()
        self.assertTrue(json.loads(stdout.getvalue())["synthetic"])
        self.assertTrue(csv_path.exists())
        bad = Path(self.tmp.name, "bad.jsonl")
        bad.write_text('{"event":[],"secret":"private"}\n', encoding="utf-8")
        with patch("sys.argv", ["evaluate", "--input", str(bad)]), \
                contextlib.redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as error:
            main()
        self.assertEqual(error.exception.code, 2)
        self.assertNotIn("private", stderr.getvalue())

    def test_synthetic_and_real_must_not_be_mixed(self):
        from tools.synthetic_demo import sample_events
        s = self.session
        s.start(True, None)
        s.begin_trial()
        s.confirm(True)
        rows = load_events(s.path)
        for row in rows:
            row["synthetic"] = False
            if row["case_id"]:
                row["case_id"] = "CASE-0001"
                row["split"] = "test"
        with self.assertRaisesRegex(ValueError, "synthetic"):
            metrics(sample_events() + rows)


class ResearchApplicationTests(unittest.TestCase):
    def setUp(self):
        harness = test_reliability.ApplicationTests()
        harness.setUp()
        self.app = harness.app
        self.harness = harness
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app.research = ResearchSession(self.tmp.name)
        self.app.generation_trials.clear()
        self.app.fill_results = queue.Queue()
        self.addCleanup(lambda: setattr(self.app, "research", ResearchSession(self.tmp.name)))

    def test_condition_switch_clears_all_cached_candidates_and_rejects_late_result(self):
        app = self.app
        cached = self.harness.generate()
        version = app.state["version"]
        app.research.start(True, None, "BCA")
        app.research.begin_trial()
        app.on_research_action("condition", condition="A")
        self.assertIsNone(app.chat_of("A")["result"])
        self.assertFalse(app.can_fill(cached))
        app.results.put(("ok", {"candidates": ["late"]}, version))
        app.tick()
        self.assertIsNone(app.chat_of("A")["result"])

    def test_manual_scheduler_does_not_read_keys_or_start_model_thread(self):
        app = self.app
        self.harness.generate()
        app.research.start(True, None)
        app.research.begin_trial()
        app.state["wanted"] = ("A", 0)
        with patch.object(app.settings, "analysis_settings") as config, \
                patch.object(app.threading, "Thread") as thread:
            app.start_pending()
        config.assert_not_called()
        thread.assert_not_called()

    def test_normal_mode_requires_no_jev_key(self):
        app = self.app
        self.harness.generate()
        app.state["wanted"] = ("A", 0)
        config = Mock(jev_key="", llm_key="dummy", judge_backend="llm", reply_target=False)
        with patch.object(settings, "analysis_settings", return_value=config), \
                patch.object(app.threading, "Thread") as thread:
            app.start_pending()
        thread.assert_called_once()

    def test_old_trial_copy_and_fill_cannot_pollute_new_trial(self):
        app = self.app
        app.research.start(True, None, "BCA")
        app.research.begin_trial()
        old = {"research_token": (app.research.session, app.research.trial)}
        app.research.end_trial()
        app.research.begin_trial()
        app.research_event("copy", old)
        app.research_event("fill", old, status="ok")
        rows = load_events(app.research.path)
        self.assertNotIn("copy", [r["event"] for r in rows])
        self.assertNotIn("fill", [r["event"] for r in rows])

    def test_trial_configuration_frozen_and_correction_is_in_memory_only(self):
        app = self.app
        self.harness.generate()
        with patch.object(settings, "_config", return_value={}), \
                patch.object(settings, "_get_key", return_value="dummy"):
            config = settings.analysis_settings("")
        app.research.start(True, config, "CAB")
        app.research.begin_trial()
        app.research.correct("private correction", "private tone")
        app.state["wanted"] = ("A", 0)
        with patch.object(settings, "analysis_settings", side_effect=AssertionError("must use snapshot")), \
                patch.object(settings, "save") as save, patch.object(app.threading, "Thread") as thread:
            app.start_pending()
        captured = thread.call_args.kwargs["args"][2]
        self.assertEqual(captured.goal, "private correction")
        self.assertEqual(captured.style, "private tone")
        self.assertEqual(captured.draft_model, config.draft_model)
        self.assertEqual(captured.condition, "C")
        self.assertNotEqual(config.goal, captured.goal)
        save.assert_not_called()
        self.assertNotIn("private", app.research.path.read_text(encoding="utf-8"))

    def test_chat_switch_aborts_trial(self):
        app = self.app
        self.harness.generate()
        app.research.start(True, None, "BCA")
        app.research.begin_trial()
        self.harness.frame("B", "baseline", visible=[("her", None, "另一会话")])
        self.assertIsNone(app.research.trial)
        stats = metrics(load_events(app.research.path))
        self.assertEqual(stats["conditions"]["B"]["aborted"], 1)


class OverlayResearchTests(unittest.TestCase):
    def setUp(self):
        # 复用现有无 Qt 的导入桩；只检查方法行为，不冒充真实 Qt 渲染。
        loader = test_reliability.load_with_stubs
        def capture(module, **stubs):
            loaded = loader(module, **stubs)
            if module == "app.overlay":
                self.module = loaded
            return loaded
        with patch.object(test_reliability, "load_with_stubs", side_effect=capture):
            test_reliability.TargetOverlayTests().test_unidentified_speaker_leaves_single_known_member_selectable()
        self.overlay = object.__new__(self.module.Overlay)

    def test_research_blocks_model_list_requests_before_reading_credentials(self):
        overlay = self.overlay
        overlay._research_active = True
        overlay._provider_of = Mock(side_effect=AssertionError("should not inspect model config"))
        with patch.object(self.module.threading, "Thread") as thread:
            overlay._fetch_models(Mock())
        thread.assert_not_called()

    def test_research_blocks_saving_normal_preferences(self):
        overlay = self.overlay
        overlay._research_active = True
        overlay._settings_feedback = Mock()
        with patch.object(settings, "save") as save:
            overlay._save()
        save.assert_not_called()
        overlay._settings_feedback.assert_called_once()

    def test_copy_records_selection_and_copy_but_not_outcome(self):
        overlay = self.overlay
        overlay.cands = ["private candidate"]
        overlay._result = {"research_token": ("session", "trial")}
        overlay.on_research_event = Mock()
        overlay.app = Mock()
        overlay.set_status = Mock()
        overlay._copy(0)
        self.assertEqual([call.args[0] for call in overlay.on_research_event.call_args_list], ["select", "copy"])
        self.assertNotIn("private candidate", str(overlay.on_research_event.call_args_list))


if __name__ == "__main__":
    unittest.main()
