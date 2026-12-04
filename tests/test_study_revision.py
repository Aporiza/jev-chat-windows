import copy
import json
import queue
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from core.evaluation import DataError, export_csv, load_events, metrics, validate
from core.research import ResearchSession as ProductionSession
from core.study import GOALS, STYLES, digest, load_task_set, make_profile, parse_task_set, validate_profile
from study_support import TASKS, ResearchSession, config, selected_generation
import test_reliability


class ManifestProfileTests(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(TASKS.read_text(encoding="utf-8"))

    def test_strict_manifest_rejects_free_text_secrets_duplicates_and_fake_synthetic(self):
        mutations = [lambda d: d.update(key="secret"),
                     lambda d: d.update(task_set_version="=private"),
                     lambda d: d.update(synthetic=False),
                     lambda d: d["tasks"][0].update(case_id="someone@example.com"),
                     lambda d: d["tasks"][0].update(goal="private arbitrary goal"),
                     lambda d: d["tasks"][0].update(style="private style"),
                     lambda d: d["tasks"][0].update(base_url="secret"),
                     lambda d: d["tasks"].append(dict(d["tasks"][0]))]
        for mutate in mutations:
            data = copy.deepcopy(self.raw)
            mutate(data)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                parse_task_set(data)

    def test_frozen_120_import_validates_30_90_without_claiming_collected_data(self):
        # 仅内存构造校验测试，不写入仓库，不视为已收集样本。
        data = copy.deepcopy(self.raw)
        data.update(kind="frozen_120", synthetic=False, task_set_version="TS-0120")
        data["tasks"] = [dict(self.raw["tasks"][i % 4], case_id=f"CASE-{i+1:04d}",
                              split="dev" if i < 30 else "test") for i in range(120)]
        parsed = parse_task_set(data)
        self.assertEqual(len(parsed.tasks), 120)
        self.assertEqual(sum(t.split == "test" for t in parsed.tasks), 90)
        data["tasks"][0]["split"] = "test"
        with self.assertRaises(ValueError):
            parse_task_set(data)

    def test_manifest_duplicate_json_fields_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "tasks.json")
            path.write_text('{"schema":1,"schema":1}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_task_set(path)

    def test_profile_stable_and_ignores_secrets_endpoint_and_model_free_text(self):
        a = make_profile(config(), "MODEL-0001", "REV-0001")
        b = make_profile(replace(config(), llm_key="different secret", jev_key="another secret",
                                 draft_base_url="https://private/?token=secret", draft_model="private raw model"),
                         "MODEL-0001", "REV-0001")
        self.assertEqual(a, b)
        self.assertEqual(digest(a), digest(b))
        self.assertNotIn("private", json.dumps(a))
        self.assertNotIn("key", json.dumps(a))
        self.assertNotIn("base_url", json.dumps(a))
        self.assertNotEqual(digest(a), digest(make_profile(config(), "MODEL-0001", "REV-0002")))
        self.assertNotEqual(digest(a), digest(make_profile(replace(config(), context=12), "MODEL-0001", "REV-0001")))

    def test_profile_rejects_sensitive_free_text_and_unknown_fields(self):
        with self.assertRaises(ValueError):
            make_profile(config(), "sk-secret", "REV-0001")
        data = make_profile(config(), "MODEL-0001", "REV-0001")
        data["base_url"] = "private"
        with self.assertRaises(ValueError):
            validate_profile(data)


class TrialAttributionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = ResearchSession(self.tmp.name)
        self.s.start(True, config(), "CAB")

    def test_production_requires_manifest_and_explicit_profile_registration(self):
        with self.assertRaises(ValueError):
            ProductionSession(self.tmp.name).start(True, config())
        with self.assertRaises(ValueError):
            ProductionSession(self.tmp.name).start(True, config(), task_set=load_task_set(TASKS))

    def test_baseline_is_task_defined_not_normal_preferences_and_correction_never_leaks(self):
        s = self.s
        s.begin_trial("SYN-0001")
        self.assertEqual(s.trial_settings().goal, GOALS["schedule"])
        self.assertEqual(s.trial_settings().style, STYLES["neutral"])
        s.correct("private correction", "private tone")
        self.assertEqual(s.trial_settings().goal, "private correction")
        s.end_trial()
        s.begin_trial("SYN-0002")
        self.assertEqual(s.trial_settings().goal, GOALS["clarify"])
        self.assertEqual(s.trial_settings().style, STYLES["polite"])
        self.assertEqual(s.trial_settings().relationship, "colleagues")
        rows = load_events(s.path)
        starts = [r for r in rows if r["event"] == "trial_start"]
        self.assertEqual([r["case_id"] for r in starts], ["SYN-0001", "SYN-0002"])
        self.assertEqual([r["position"] for r in starts], [1, 2])
        self.assertNotIn("private", s.path.read_text(encoding="utf-8"))

    def test_b_c_same_task_has_same_baseline(self):
        self.s.set_condition("B")
        self.s.begin_trial("SYN-0002")
        b = self.s.trial_settings()
        self.s.set_condition("C")
        self.s.begin_trial("SYN-0002")
        c = self.s.trial_settings()
        self.assertEqual(replace(b, condition="C"), c)

    def test_wrong_first_generation_corrected_second_adopted_not_error_adoption(self):
        s = self.s
        s.begin_trial()
        first = selected_generation(s)
        s.correct("目标", "语气")
        second = selected_generation(s, index=1)
        s.confirm(True, True, False, generation_id=second, candidate_index=1, final_content="verbatim")
        rows = load_events(s.path)
        outcome = next(r for r in rows if r["event"] == "outcome")
        self.assertNotEqual(first, outcome["generation_id"])
        self.assertEqual(outcome["generation_id"], second)
        self.assertIs(outcome["suggestion_error"], False)
        stat = metrics(rows)["conditions"]["C"]["self_reported_error_adoption_rate"]
        self.assertEqual(stat["denominator"], 0)

    def test_stale_candidate_or_no_selection_results_in_unknown(self):
        s = self.s
        s.begin_trial()
        old = selected_generation(s)
        new = s.begin_generation()
        s.end_generation(new, "complete", 2)
        self.assertFalse(s.candidate_event("copy", old, 0))
        s.confirm(True, True, True, generation_id=old, candidate_index=0, final_content="verbatim")
        outcome = next(r for r in load_events(s.path) if r["event"] == "outcome")
        self.assertIsNone(outcome["generation_id"])
        self.assertIsNone(outcome["adopted"])
        self.assertIsNone(outcome["suggestion_error"])

    def test_edited_actual_content_does_not_inherit_original_error_label(self):
        s = self.s
        s.begin_trial()
        gid = selected_generation(s)
        s.confirm(True, True, True, generation_id=gid, candidate_index=0, final_content="edited")
        rows = load_events(s.path)
        outcome = next(r for r in rows if r["event"] == "outcome")
        self.assertEqual(outcome["final_content"], "edited")
        self.assertIsNone(outcome["suggestion_error"])
        self.assertEqual(metrics(rows)["conditions"]["C"]["missing_error_assessment"], 1)

    def test_validator_rejects_outcome_from_previous_generation(self):
        s = self.s
        s.begin_trial()
        old = selected_generation(s)
        new = selected_generation(s)
        s.confirm(True, True, False, generation_id=new, candidate_index=0, final_content="verbatim")
        rows = load_events(s.path)
        next(r for r in rows if r["event"] == "outcome")["generation_id"] = old
        with self.assertRaises(DataError):
            validate(rows)

    def test_order_deviation_unclosed_and_manifest_audit(self):
        s = self.s  # 预分配 CAB，实际 C -> B
        s.begin_trial()
        s.end_trial()
        s.set_condition("B")
        s.begin_trial("SYN-0002")
        s.begin_generation()
        rows = load_events(s.path)
        validate(rows, load_task_set(TASKS))
        qc = metrics(rows)["qc"]
        self.assertEqual(qc["order_deviation"], 1)
        self.assertEqual(qc["unclosed_sessions"], 1)
        self.assertEqual(qc["unclosed_trials"], 1)
        self.assertEqual(qc["unclosed_generations"], 1)
        self.assertEqual([x["condition"] for x in qc["actual_order"][s.session]], ["C", "B"])
        changed = json.loads(TASKS.read_text(encoding="utf-8"))
        changed["tasks"][0]["goal"] = "boundary"
        with self.assertRaises(DataError):
            validate(rows, parse_task_set(changed))

    def test_sequence_gap_error_explicit_and_case_cannot_change_mid_trial(self):
        s = self.s
        s.begin_trial()
        s.confirm(True)
        rows = load_events(s.path)
        with self.assertRaisesRegex(DataError, "sequence 缺口"):
            validate(rows[:1] + rows[2:])
        rows[2]["case_id"] = "SYN-0002"
        with self.assertRaises(DataError):
            validate(rows)

    def test_cli_sequence_gap_reports_reason_and_manifest_verification(self):
        import contextlib
        import io
        from tools.evaluate import main
        self.s.begin_trial()
        self.s.confirm(True)
        with patch("sys.argv", ["evaluate", "--input", str(self.s.path), "--tasks", str(TASKS)]), \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            main()
        self.assertTrue(json.loads(stdout.getvalue())["qc"]["task_manifest_verified"])
        rows = load_events(self.s.path)
        self.s.path.write_text("\n".join(json.dumps(r) for r in rows[:1] + rows[2:]) + "\n", encoding="utf-8")
        with patch("sys.argv", ["evaluate", "--input", str(self.s.path)]), \
                contextlib.redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as error:
            main()
        self.assertEqual(error.exception.code, 2)
        self.assertIn("sequence 缺口", stderr.getvalue())

    def test_profile_registry_hash_and_csv_contains_task_and_outcome_identifiers(self):
        s = self.s
        s.begin_trial()
        gid = selected_generation(s)
        s.confirm(True, True, True, generation_id=gid, candidate_index=0, final_content="verbatim")
        rows = load_events(s.path)
        self.assertEqual(digest(rows[0]["profile_data"]), rows[0]["profile"])
        path = Path(self.tmp.name, "export.csv")
        export_csv(rows, path)
        for field in ("case_id", "task_set_version", "block", "position", "generation_id", "final_content"):
            self.assertIn(field, path.read_text(encoding="utf-8-sig").splitlines()[0])
        rows[0]["profile_data"]["revision_ref"] = "REV-0002"
        with self.assertRaises(DataError):
            validate(rows)


class CaptureBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.harness = test_reliability.ApplicationTests()
        self.harness.setUp()
        self.app = self.harness.app
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app.research = ResearchSession(self.tmp.name)
        self.app.generation_trials.clear()
        self.app.fill_results = queue.Queue()
        self.app.q.close = Mock()
        self.addCleanup(lambda: setattr(self.app, "research", ResearchSession(self.tmp.name)))

    def prepare(self):
        app = self.app
        cached = self.harness.generate()
        app.research.start(True, config(), "CAB")
        app.research.begin_trial()
        app.research.correct("private correction", "private tone")
        gid = selected_generation(app.research)
        cached.update(research_token=(app.research.session, app.research.trial), generation_id=gid)
        return cached, app.state["version"]

    def test_pause_change_chat_resume_aborts_and_rejects_old_results_copy_fill(self):
        app = self.app
        cached, version = self.prepare()
        app.on_toggle_capture(False)
        self.assertIsNone(app.research.trial)
        self.assertIsNone(app.research.goal)
        self.assertIsNone(app.chat_of("A")["result"])
        app.ov.set_research_state.assert_called()
        app.state["session"] += 1
        app.capture_on.set()
        app.child = Mock()
        self.harness.frame("B", "baseline", visible=[("her", None, "新任务")])
        self.assertFalse(app.research.model_allowed)
        app.research.begin_trial("SYN-0002")
        self.assertEqual(app.research.trial_settings().goal, GOALS["clarify"])
        app.results.put(("ok", cached, version))
        app.fill_results.put((cached, True, 0))
        app.research_event("copy", cached, candidate_index=0)
        app.tick()
        self.assertFalse(app.can_fill(cached))
        self.assertIsNone(app.chat_of("B")["result"])
        rows = load_events(app.research.path)
        self.assertEqual(sum(r["event"] == "trial_end" and r["status"] == "aborted" for r in rows), 1)
        self.assertFalse(any(r["event"] in ("copy", "fill") for r in rows))

    def test_same_chat_resume_still_requires_explicit_trial_start(self):
        app = self.app
        self.prepare()
        app.clear_capture()
        app.capture_on.set()
        app.child = Mock()
        self.harness.frame("A", "baseline", visible=[("her", None, "同聊天")])
        self.assertIsNone(app.research.trial)
        self.assertFalse(app.research.model_allowed)

    def test_child_dead_packet_aborts_active_trial(self):
        app = self.app
        self.prepare()
        app.q.put(("dead", "采集停止"))
        app.drain()
        self.assertIsNone(app.research.trial)
        self.assertIsNone(app.research.style)
        self.assertEqual(app.state["chat"], "")

    def test_process_exit_without_packet_aborts_and_closes_inflight_generation(self):
        app = self.app
        _, version = self.prepare()
        gid = app.research.begin_generation()
        app.generation_trials[version] = (app.research.session, app.research.trial, gid)
        app.child.is_alive.return_value = False
        app.drain()
        self.assertIsNone(app.research.trial)
        rows = load_events(app.research.path)
        self.assertEqual(metrics(rows)["qc"]["unclosed_generations"], 0)
        app.results.put(("ok", {"candidates": ["late"]}, version))
        app.tick()
        self.assertIsNone(app.chat_of("A")["result"])


if __name__ == "__main__":
    unittest.main()