"""Offline synthetic credentials only. No real environment, registry, config or SDK calls."""
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from app import settings
from core import jev_client, llm
from core.providers import JEV_ENV, LLM_ENV, LEGACY
from core.evaluation import export_csv, load_events
from study_support import ResearchSession, config


class FakeRegistry:
    HKEY_CURRENT_USER, KEY_SET_VALUE, REG_SZ = 1, 2, 3

    def __init__(self):
        self.values = {}
        self.fail_delete = set()
        self.fail_write = False

    def OpenKey(self, *args):
        return self

    CreateKey = OpenKey

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError()
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):
        if self.fail_write:
            raise PermissionError("synthetic-registry-error")
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name in self.fail_delete:
            raise PermissionError("synthetic-registry-error")
        if name not in self.values:
            raise FileNotFoundError()
        del self.values[name]


class ApiSettingsTests(unittest.TestCase):
    def setUp(self):
        self.stack = self.enterContext(ExitStack())
        self.tmp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.path = self.tmp / "config.json"
        self.registry = FakeRegistry()
        self.stack.enter_context(patch.object(settings, "_CONFIG", str(self.path)))
        # Replace the mapping itself: do not inspect/snapshot the developer's environment.
        self.stack.enter_context(patch.object(os, "environ", {}))
        self.stack.enter_context(patch.dict(sys.modules, winreg=self.registry))

    # Python 3.10 compatible (TestCase.enterContext was added in 3.11).
    def enterContext(self, cm):
        value = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        return value

    def seed(self, env=LLM_ENV):
        for name in (env, LEGACY[env]):
            os.environ[name] = "synthetic-inherited-" + name
            self.registry.values[name] = "synthetic-registry-" + name

    def test_install_copy_loss_and_stale_generation(self):
        settings.save(llm_key_text="synthetic-A", api_consent=True)
        original = self.path.read_bytes()
        other = self.tmp / "B" / "config.json"
        other.parent.mkdir()
        other.write_bytes(original)
        with patch.object(settings, "_CONFIG", str(other)):
            with self.subTest(copy=True):
                self.assertFalse(settings.llm_key())
            settings.save(draft_provider_text="openrouter", llm_key_text="synthetic-B", api_consent=True)
            other.unlink()
            with self.subTest(lost=True):
                self.assertFalse(settings.analysis_settings("").llm_key)
        with self.subTest(independent=True):
            self.assertEqual(settings.llm_key(), "synthetic-A")
        settings.save(llm_key_text="synthetic-C", api_consent=True)
        self.path.write_bytes(original)
        self.assertFalse(settings.llm_key())

    def test_rewritten_destination_cannot_rebind_private_slot(self):
        settings.save(draft_provider_text="custom_openai", draft_model_text="synthetic",
                      draft_base_url_text="https://example.invalid/a", llm_key_text="synthetic-a",
                      api_consent=True)
        data = settings._config()
        for url in ("https://example.invalid/b", "http://example.invalid/a"):
            data["draft_base_url"] = url
            data["api_key_state"][LLM_ENV]["destination"][1] = url
            settings._write_config(data)
            self.assertFalse(settings.analysis_settings("").llm_key)
            self.assertFalse(settings.key_for_destination("draft", "custom_openai", url))
        settings.save(delete_llm_key=True)
        self.assertEqual(self.registry.values, {})

    def test_old_state_and_shared_names(self):
        for env in (JEV_ENV, LLM_ENV):
            self.seed(env)
        process, shared = dict(os.environ), dict(self.registry.values)
        settings._write_config({"api_key_state": {LLM_ENV: {"destination": ["deepseek", ""]}}})
        with self.subTest(old=True):
            self.assertFalse(settings.llm_key() or settings.jev_key())
        settings.save(llm_key_text="synthetic-a", jev_key_text="synthetic-b", api_consent=True)
        settings.save(llm_key_text="synthetic-c", jev_provider_text="typesafe", api_consent=True)
        settings.save(delete_llm_key=True)
        self.assertEqual(os.environ, process)
        self.assertEqual(self.registry.values, shared)

    def test_legacy_http_replacement_runtime_and_pure_delete(self):
        url = "http://example.invalid/v1"
        settings._write_config({"draft_provider": "custom_openai", "draft_base_url": url,
                                "draft_model": "synthetic"})
        self.seed()
        with self.subTest(runtime=True):
            self.assertFalse(settings.analysis_settings("").llm_key)
        with self.subTest(save=True), self.assertRaises(settings.ApiConfigurationError):
            settings.save(llm_key_text="synthetic-new", api_consent=True)
        settings.save(delete_llm_key=True)
        self.assertFalse(settings.has_key())

    def test_http_rejected_before_sdk(self):
        sdk = types.SimpleNamespace(OpenAI=Mock(side_effect=RuntimeError()))
        with patch.dict(sys.modules, openai=sdk):
            for call, args in ((llm.chat, ("model", "system", ["turn"])), (llm.list_models, ())):
                with self.subTest(call=call), self.assertRaises(jev_client.JevError):
                    call("openai", "http://example.invalid", "synthetic", *args)
            sdk.OpenAI.assert_not_called()

    def test_consent_rejection_has_no_side_effects(self):
        self.seed()
        before = dict(self.registry.values)
        for changes in ({"llm_key_text": "synthetic-new"}, {"draft_model_text": "synthetic-model"},
                        {"judge_backend_text": "jev"}, {"jev_provider_text": "typesafe"},
                        {"draft_provider_text": "custom_openai", "draft_base_url_text": "https://example.invalid/v1"}):
            with self.subTest(changes=changes), self.assertRaises(settings.ApiConfigurationError):
                settings.save(**changes)
            self.assertFalse(self.path.exists())
            self.assertEqual(self.registry.values, before)

    def test_ordinary_preferences_do_not_read_or_migrate_keys(self):
        with patch.object(self.registry, "QueryValueEx", side_effect=AssertionError("must not read key")):
            settings.save(relationship_text="friends", context_n=12, debug_view_on=True,
                          draft_provider_text="deepseek", draft_model_text=settings.draft_model(),
                          jev_provider_text="openrouter", jev_model_text=settings.jev_model(),
                          judge_backend_text="llm", draft_base_url_text="")
            settings.save_preferences("synthetic-chat", "colleagues", "brief", "schedule")
        self.assertEqual(settings.context(), 12)
        self.assertEqual(self.registry.values, {})

    def test_blank_preserves_bound_key_not_legacy(self):
        self.seed()
        self.assertFalse(settings.llm_key())
        settings.save(llm_key_text="synthetic-bound", api_consent=True)
        old = settings.llm_key()
        settings.save(llm_key_text="   ", context_n=15)
        self.assertEqual(settings.llm_key(), old)
        os.environ.pop(LLM_ENV)
        self.registry.values.pop(LLM_ENV)
        self.assertEqual(settings.llm_key(), "synthetic-bound")

    def test_save_binds_key_and_registry_overrides_stale_process_snapshot(self):
        self.seed()
        settings.save(llm_key_text="synthetic-new", api_consent=True)
        self.assertIn(LEGACY[LLM_ENV], os.environ)
        self.assertIn(LEGACY[LLM_ENV], self.registry.values)
        os.environ[LLM_ENV] = "synthetic-stale-parent"
        self.assertEqual(settings.llm_key(), "synthetic-new")
        self.registry.values.pop(settings._slot(LLM_ENV))
        self.assertEqual(settings.llm_key(), "")
        self.assertNotIn("synthetic-new", self.path.read_text())

    def test_delete_clears_both_slots_and_tombstones_stale_fallback(self):
        for env in (LLM_ENV, JEV_ENV):
            self.seed(env)
        process, shared = dict(os.environ), dict(self.registry.values)
        settings.save(llm_key_text="synthetic-a", jev_key_text="synthetic-b", api_consent=True)
        settings.save(delete_llm_key=True, delete_jev_key=True)
        self.assertEqual(os.environ, process)
        self.assertEqual(self.registry.values, shared)
        for env in (LLM_ENV, JEV_ENV):
            self.seed(env)  # Simulate another old process or stale inherited snapshot.
        self.assertEqual(settings.llm_key(), "")
        self.assertEqual(settings.jev_key(), "")
        settings.save(context_n=20)
        self.assertEqual(settings.llm_key(), "")
        settings.save(llm_key_text="synthetic-replacement", api_consent=True)
        self.assertEqual(settings.llm_key(), "synthetic-replacement")

    def test_deletion_wins_over_typed_replacement_without_consent(self):
        self.seed()
        shared = dict(self.registry.values)
        settings.save(delete_llm_key=True, llm_key_text="synthetic-ignore")
        self.assertFalse(settings.has_llm_key())
        self.assertEqual(self.registry.values, shared)

    def test_destination_change_clears_old_key_even_same_host_different_path(self):
        settings.save(draft_provider_text="custom_openai", draft_model_text="synthetic",
                      draft_base_url_text="https://example.invalid/old", llm_key_text="synthetic-old", api_consent=True)
        settings.save(draft_base_url_text="https://example.invalid/new", api_consent=True)
        self.assertFalse(settings.has_llm_key())
        self.seed()
        self.assertFalse(settings.has_llm_key())
        settings.save(draft_base_url_text="https://example.invalid/old", api_consent=True)
        self.assertFalse(settings.has_llm_key())

    def test_provider_switch_clears_jev_and_draft_independently(self):
        self.seed(LLM_ENV)
        self.seed(JEV_ENV)
        settings.save(llm_key_text="synthetic-a", jev_key_text="synthetic-b", api_consent=True)
        settings.save(jev_provider_text="typesafe", api_consent=True)
        self.assertFalse(settings.has_jev_key())
        self.assertTrue(settings.has_llm_key())
        settings.save(draft_provider_text="openrouter", api_consent=True)
        self.assertFalse(settings.has_llm_key())

    def test_model_change_keeps_key_but_requires_fresh_consent(self):
        settings.save(llm_key_text="synthetic-key", api_consent=True)
        with self.assertRaises(settings.ApiConfigurationError):
            settings.save(draft_model_text="synthetic-next")
        settings.save(draft_model_text="synthetic-next", api_consent=True)
        self.assertEqual(settings.llm_key(), "synthetic-key")

    def test_unsaved_destination_never_gets_stored_key(self):
        self.seed()
        settings.save(llm_key_text="synthetic-bound", api_consent=True)
        self.assertEqual(settings.key_for_destination("draft", "custom_openai", "https://new.invalid"), "")
        self.assertTrue(settings.key_for_destination("draft", "deepseek"))
        settings.save(draft_provider_text="custom_openai", draft_model_text="synthetic",
                      draft_base_url_text="https://example.invalid/v1", llm_key_text="synthetic-key", api_consent=True)
        self.assertEqual(settings.key_for_destination("draft", "custom_openai", "https://example.invalid/v2"), "")

    def test_registry_delete_failure_is_reported_and_cannot_resurrect(self):
        settings.save(llm_key_text="synthetic-bound", api_consent=True)
        self.registry.fail_delete.add(settings._slot(LLM_ENV))
        with self.assertRaises(OSError):
            settings.save(delete_llm_key=True)
        self.assertIn(settings._slot(LLM_ENV), self.registry.values)
        self.assertFalse(settings.has_llm_key())
        self.registry.fail_delete.clear()
        settings.save(delete_llm_key=True)
        self.assertEqual(self.registry.values, {})

    def test_write_failure_keeps_tombstone_and_safe_error(self):
        self.seed()
        self.registry.fail_write = True
        with self.assertRaises(OSError) as error:
            settings.save(llm_key_text="synthetic-sensitive", api_consent=True)
        self.assertNotIn("synthetic-sensitive", str(error.exception))
        self.assertFalse(settings.has_llm_key())

    def test_first_file_failure_does_not_modify_registry_or_destination(self):
        self.seed()
        before = dict(self.registry.values)
        with patch.object(settings.os, "replace", side_effect=OSError()), self.assertRaises(OSError):
            settings.save(draft_provider_text="openrouter", api_consent=True)
        self.assertEqual(self.registry.values, before)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_final_file_failure_blocks_new_key_after_registry_write(self):
        original = settings._write_config
        calls = []

        def fail_final(data):
            calls.append(1)
            if len(calls) == 2:
                raise OSError()
            original(data)

        with patch.object(settings, "_write_config", side_effect=fail_final), self.assertRaises(OSError):
            settings.save(llm_key_text="synthetic-key", api_consent=True)
        self.assertIn("synthetic-key", self.registry.values[settings._slot(LLM_ENV)])
        self.assertFalse(settings.has_llm_key())

    def test_endpoint_validation_prevents_credentials_in_url(self):
        for url in ("http://example.invalid", "https://user:synthetic@example.invalid", "https://x/?key=synthetic",
                    "https://x/#synthetic", "https://x:99999", "https://x\n", "file:///tmp/x"):
            with self.subTest(url=url):
                self.assertFalse(settings.valid_base_url(url))
        self.assertTrue(settings.valid_base_url("https://example.invalid:8443/v1"))

    def test_config_repr_logs_and_research_export_do_not_include_key(self):
        secret = "synthetic-never-export-this-key"
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            settings.save(llm_key_text=secret, api_consent=True)
            snapshot = settings.analysis_settings("")
            session = ResearchSession(self.tmp)
            session.start(True, replace(config(), llm_key=secret, jev_key=secret))
            session.begin_trial()
            session.end_trial()
            session.stop()
            csv = self.tmp / "synthetic.csv"
            export_csv(load_events(session.path), csv)
        self.assertNotIn(secret, repr(snapshot))
        self.assertNotIn(secret, output.getvalue())
        for path in self.tmp.iterdir():
            if path.is_file():
                self.assertNotIn(secret, path.read_text(encoding="utf-8"))

    def test_sdk_exception_with_unsaved_key_is_not_echoed(self):
        sdk = types.SimpleNamespace(OpenAI=Mock(side_effect=RuntimeError("synthetic-unsaved-key")))
        with patch.dict(sys.modules, openai=sdk), self.assertRaises(jev_client.JevError) as error:
            llm.list_models("openai", "https://example.invalid", "synthetic-unsaved-key")
        self.assertNotIn("synthetic-unsaved-key", str(error.exception))


def offline_overlay_type():
    """Load real controller methods under isolated Qt stubs, without constructing a UI."""
    qt_core = dict.fromkeys(("QObject", "QSize", "Qt", "QTimer"), object)
    qt_core["Signal"] = Mock()
    names = ("BodyLabel CardWidget CheckBox ComboBox EditableComboBox FluentIcon HyperlinkButton "
             "IndeterminateProgressBar LineEdit PasswordLineEdit PlainTextEdit PrimaryPushButton PushButton "
             "ScrollArea SpinBox SwitchButton Theme TransparentToolButton setCustomStyleSheet setFont setTheme setThemeColor")
    stubs = {"PySide6.QtCore": types.SimpleNamespace(**qt_core),
             "PySide6.QtGui": types.SimpleNamespace(QColor=object, QFont=object),
             "PySide6.QtWidgets": types.SimpleNamespace(**dict.fromkeys(
                 "QApplication QFrame QHBoxLayout QPushButton QSizeGrip QSizePolicy QStackedWidget QVBoxLayout QWidget".split(), object)),
             "qfluentwidgets": types.SimpleNamespace(**dict.fromkeys(names.split(), object))}
    spec = importlib.util.spec_from_file_location("api_test_overlay", Path(__file__).resolve().parents[1] / "app" / "overlay.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


class ApiOverlayTests(unittest.TestCase):
    def setUp(self):
        self.module = offline_overlay_type()
        self.overlay = object.__new__(self.module.Overlay)
        self.overlay._research_active = False
        self.overlay.apiConsent = Mock()
        self.overlay.apiConsent.isChecked.return_value = True
        self.overlay.baseEdit = Mock()
        self.overlay.baseEdit.text.return_value = "https://example.invalid/new"
        self.group = types.SimpleNamespace(kind="draft", ids=["custom_openai"], providerBox=Mock(),
                                           keyEdit=Mock(), deleteKey=Mock(), status=Mock(), fetchButton=Mock())
        self.group.providerBox.currentIndex.return_value = 0
        self.group.keyEdit.text.return_value = ""
        self.group.deleteKey.isChecked.return_value = False
        self.group.modelBox = Mock()
        self.group.modelBox.text.return_value = "manual"

    def test_late_results_after_reload_endpoint_change_and_new_request(self):
        self.overlay._fetched = Mock()
        self.group.keyEdit.text.return_value = "synthetic"

        def fetch():
            with patch.object(self.module.threading, "Thread") as thread, \
                    patch.object(llm, "list_models", return_value=["model"]):
                self.overlay._fetch_models(self.group)
                thread.call_args.kwargs["target"]()
            return self.overlay._fetched.done.emit.call_args.args

        first = fetch()
        self.overlay._set_group(self.group, "custom_openai", "manual")
        for reason in ("reload", "endpoint", "newer"):
            if reason == "endpoint":
                first = fetch()
                self.overlay.baseEdit.text.return_value = "https://other.invalid"
            elif reason == "newer":
                first = fetch()
                latest = fetch()
            self.group.modelBox.reset_mock()
            self.group.fetchButton.reset_mock()
            self.overlay._models_fetched(*first)
            with self.subTest(reason=reason):
                self.group.modelBox.addItems.assert_not_called()
                self.group.fetchButton.setEnabled.assert_not_called()
        self.overlay._models_fetched(*latest)
        self.group.modelBox.addItems.assert_called_once_with(["model"])

    def test_provider_and_key_invalidation_ignore_late_success_and_failure(self):
        group = self.group
        group.table = self.module.providers.DRAFT_PROVIDERS
        group.ids.append("deepseek")
        group.request_id = 1
        self.overlay._sync_model_fields = Mock()
        for change in ("provider", "key"):
            request = (group, group.request_id, *self.overlay._model_source(group))
            group.modelBox.reset_mock()
            if change == "provider":
                group.providerBox.currentIndex.return_value = 1
                with patch.object(settings, "_config", return_value={}):
                    self.overlay._provider_changed(group)
                group.keyEdit.clear.assert_called_once()
            else:
                self.overlay._invalidate_models(group)
            group.modelBox.clear.assert_called_once()
            group.status.setText.assert_called_with("")
            group.fetchButton.setEnabled.assert_called_with(True)
            group.status.reset_mock()
            group.fetchButton.reset_mock()
            self.overlay._models_fetched(request, ["stale"], "")
            self.overlay._models_fetched(request, [], "stale error")
            group.modelBox.addItems.assert_not_called()
            group.status.setText.assert_not_called()
            group.fetchButton.setEnabled.assert_not_called()

    def test_listing_without_consent_never_reads_key_or_starts_thread(self):
        self.overlay.apiConsent.isChecked.return_value = False
        with patch.object(settings, "key_for_destination") as key, patch.object(self.module.threading, "Thread") as thread:
            self.overlay._fetch_models(self.group)
        key.assert_not_called()
        thread.assert_not_called()
        self.assertIn("发送密钥", self.group.status.setText.call_args.args[0])

    def test_listing_changed_endpoint_does_not_fall_back_to_old_key(self):
        with patch.object(settings, "_config", return_value={"draft_provider": "custom_openai",
                         "draft_base_url": "https://example.invalid/old"}), \
                patch.object(settings, "_get_key", side_effect=AssertionError("must not read old key")), \
                patch.object(self.module.threading, "Thread") as thread:
            self.overlay._fetch_models(self.group)
        thread.assert_not_called()

    def test_listing_explicit_synthetic_key_uses_selected_destination(self):
        self.group.keyEdit.text.return_value = "synthetic-typed"
        self.overlay._list_models = Mock()
        with patch.object(self.module.threading, "Thread") as thread:
            self.overlay._fetch_models(self.group)
            thread.call_args.kwargs["target"]()
        self.overlay._list_models.assert_called_once_with(
            self.group, "custom_openai", "synthetic-typed", "https://example.invalid/new", 1)

    def test_listing_delete_and_research_block_network(self):
        with patch.object(self.module.threading, "Thread") as thread:
            self.group.deleteKey.isChecked.return_value = True
            self.overlay._fetch_models(self.group)
            self.group.deleteKey.isChecked.return_value = False
            self.overlay._research_active = True
            self.overlay._fetch_models(self.group)
        thread.assert_not_called()

    def test_listing_error_and_model_echo_do_not_display_key(self):
        self.overlay._fetched = Mock()
        with patch.object(llm, "list_models", side_effect=RuntimeError("synthetic-unsaved")):
            self.overlay._list_models(self.group, "custom_openai", "synthetic-unsaved", "https://example.invalid", 1)
        self.assertNotIn("synthetic-unsaved", str(self.overlay._fetched.done.emit.call_args))
        with patch.object(llm, "list_models", return_value=["model-safe", "echo-synthetic-unsaved"]):
            self.overlay._list_models(self.group, "custom_openai", "synthetic-unsaved", "https://example.invalid", 2)
        self.assertEqual(self.overlay._fetched.done.emit.call_args.args[1], ["model-safe"])