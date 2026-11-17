"""Offline contract tests using verbatim native Hermes renderer/first-contact snippets.

No model, sockets, environment files, credentials or real conversations are used.
See fixtures/native_messages/provenance.json for original source fingerprints.
"""
import asyncio
import builtins
from contextlib import suppress
import copy
import enum
import importlib.util
import json
import logging
from pathlib import Path
import shutil
import sys
import tempfile
import types
import typing
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures/native_messages"
spec = importlib.util.spec_from_file_location("native_messages_overlay", HERE / "native_messages_overlay.py")
overlay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(overlay)


class NativeMessagesTests(unittest.TestCase):
    def test_native_runtime_yaml_adapter_without_generic_yaml_package(self):
        real_import=builtins.__import__
        def native_import(name,*args,**kwargs):
            if name=='yaml':raise ModuleNotFoundError("No module named 'yaml'",name='yaml')
            if name=='hermes_yaml':return overlay.yaml
            return real_import(name,*args,**kwargs)
        spec=importlib.util.spec_from_file_location('native_yaml_overlay',HERE/'native_messages_overlay.py')
        module=importlib.util.module_from_spec(spec)
        with patch('builtins.__import__',side_effect=native_import):spec.loader.exec_module(module)
        module.install(self.root)
        self.assertIn('Você já pode conversar', (self.root/'locales/pt.yaml').read_text())
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "image"
        for directory in ("agent", "gateway", "locales", "hermes_cli"):
            (self.root / directory).mkdir(parents=True)
        for name, target in (("i18n.py", "agent/i18n.py"), ("status_phrases.py", "gateway/status_phrases.py"),
                             ("en.yaml", "locales/en.yaml"), ("pt.yaml", "locales/pt.yaml"),
                             ("config_defaults.py", "hermes_cli/config_defaults.py")):
            shutil.copyfile(FIXTURE / name, self.root / target)
        self.originals = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.home = "default"
        self.languages = {}
        self.secrets = {}
        self.profile_catalogs = {}
        self.secret_module = types.ModuleType("agent.secret_scope")
        self.secret_module.UnscopedSecretError = type("UnscopedSecretError", (Exception,), {})
        self.secret_module.get_secret = lambda key: self.secrets.get((self.home, key))

    def renderer(self):
        overlay.install(self.root)
        defaults = {}
        exec((self.root / "hermes_cli/config_defaults.py").read_text(), defaults)
        self.assertEqual(defaults["DEFAULT_CONFIG"]["voice"]["language"], "en")
        namespace = dict(Any=typing.Any, logger=logging.getLogger(__name__), os=types.SimpleNamespace(environ={}),
                         _current_home=lambda: self.home,
                         _normalize_lang=lambda value, home: {"pt-br": "pt", "pt": "pt", "en": "en"}.get(value, "en"),
                         _config_language_cached=lambda home: self.languages.get(home, defaults["DEFAULT_CONFIG"]["display"]["language"]))
        def catalog(language, home):
            result = overlay.flatten(overlay.yaml.safe_load((self.root / "locales" / f"{language}.yaml").read_text()))
            result.update(self.profile_catalogs.get((home, language), {}))
            return result
        namespace["_load_catalog"] = catalog
        exec(compile((self.root / "agent/i18n.py").read_text(), "native_i18n.py", "exec"), namespace)
        return namespace

    def test_build_idempotent_and_reference_source_immutable(self):
        fixture_before = {p.name: p.read_bytes() for p in FIXTURE.iterdir() if p.is_file()}
        overlay.install(self.root)
        first = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        overlay.install(self.root)
        second = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(first, second)
        self.assertEqual(self.originals["locales/en.yaml"], second["locales/en.yaml"])
        self.assertEqual(fixture_before, {p.name: p.read_bytes() for p in FIXTURE.iterdir() if p.is_file()})
        for name in ("Dockerfile", "Dockerfile.release"):
            self.assertIn("/opt/platform/deploy/tenants/native_messages_overlay.py", (HERE / name).read_text())

    def test_incompatible_layout_or_placeholders_fail_before_writes(self):
        path = self.root / "gateway/status_phrases.py"
        path.write_text(path.read_text().replace(overlay.STATUS_BEFORE, "    catalog = {}"))
        with self.assertRaisesRegex(ValueError, "incompatible_status"):
            overlay.install(self.root)
        self.assertEqual((self.root / "agent/i18n.py").read_bytes(), self.originals["agent/i18n.py"])
        shutil.copyfile(FIXTURE / "status_phrases.py", path)
        invalid = Path(self.temp.name) / "invalid.json"
        invalid.write_text(json.dumps({"gateway.notify.no_home_channel": "Omitiu comando {wrong}"}))
        with self.assertRaisesRegex(ValueError, "incompatible_placeholders"):
            overlay.install(self.root, invalid)
        self.assertEqual((self.root / "agent/i18n.py").read_bytes(), self.originals["agent/i18n.py"])
        for value in ("Mensagem com {", "Mensagem {platform!r}", "Mensagem {platform:unknown}"):
            invalid.write_text(json.dumps({"gateway.notify.no_home_channel": value}))
            with self.assertRaisesRegex(ValueError, "invalid_placeholder_format"):
                overlay.install(self.root, invalid)
            self.assertEqual((self.root / "agent/i18n.py").read_bytes(), self.originals["agent/i18n.py"])

    def test_default_pt_profile_language_and_profile_catalog_precedence(self):
        renderer = self.renderer()
        with patch.dict(sys.modules, {"agent.secret_scope": self.secret_module}):
            t = renderer["t"]
            self.assertIn("Você já pode conversar comigo por aqui.", t("gateway.notify.no_home_channel", platform="WhatsApp", sethome_cmd="/sethome"))
            self.home = "another-profile"
            self.assertEqual(renderer["get_language"](), "pt")
            self.languages[self.home] = "en"
            self.assertEqual(t("gateway.startup.online"), json.loads((FIXTURE / "en.yaml").read_text())["gateway.startup.online"])
            self.secrets[(self.home, "HERMES_LANGUAGE")] = "pt-br"
            self.profile_catalogs[(self.home, "pt")] = {"gateway.startup.online": "Idioma do perfil respeitado."}
            self.assertEqual(t("gateway.startup.online"), "Idioma do perfil respeitado.")
            self.assertEqual(renderer["DEFAULT_LANGUAGE"], "en")
            pt_path = self.root / "locales/pt.yaml"
            pt_catalog = json.loads(pt_path.read_text())
            del pt_catalog["gateway.startup.db_unavailable"]
            pt_path.write_text(json.dumps(pt_catalog))
            self.assertEqual(t("gateway.startup.db_unavailable"), json.loads((FIXTURE / "en.yaml").read_text())["gateway.startup.db_unavailable"])

    def test_native_first_contact_notice_is_human_before_llm_without_setting_destination(self):
        renderer = self.renderer()
        platform = enum.Enum("Platform", dict(WHATSAPP="whatsapp", LOCAL="local", WEBHOOK="webhook", SLACK="slack"))
        native_run = types.ModuleType("gateway.run")
        native_run._gateway_config_home = lambda: Path(self.temp.name)
        native_run._home_target_env_var = lambda name: "WHATSAPP_HOME_CHANNEL"
        native_run._load_gateway_config = lambda: {}
        namespace = dict(suppress=suppress, os=types.SimpleNamespace(getenv=lambda key: ""),
                         logger=logging.getLogger(__name__), Platform=platform, t=renderer["t"])
        exec(compile((FIXTURE / "run_turn_prepare.py").read_text(), "native_first_contact.py", "exec"), namespace)
        delivered = []
        config = {}
        async def notice(source, text):
            delivered.append(text)
        async def has_sessions():
            return True
        runner = types.SimpleNamespace(config=types.SimpleNamespace(get_home_channel=lambda p: config.get(p)),
                                       async_session_store=types.SimpleNamespace(has_any_sessions=has_sessions),
                                       _deliver_platform_notice=notice)
        source = types.SimpleNamespace(platform=platform.WHATSAPP, chat_type="group", profile="default")
        with patch.dict(sys.modules, {"gateway.run": native_run, "agent.secret_scope": self.secret_module}):
            async def turn():
                await namespace["_hmwa_first_contact_notes"](runner, source, [], [])
                delivered.append("FAKE_LLM_RESPONSE")
            asyncio.run(turn())
            self.assertEqual(len(delivered), 2)
            self.assertIn("O responsável pelo agente pode definir depois", delivered[0])
            self.assertNotIn("/sethome", delivered[0])
            self.assertEqual(delivered[1], "FAKE_LLM_RESPONSE")
            self.assertEqual(config, {})
            for history, internal in ((["prior message"], False), ([], True)):
                delivered.clear()
                asyncio.run(namespace["_hmwa_first_contact_notes"](runner, source, history, [], internal))
                self.assertEqual(delivered, [])
            config[platform.WHATSAPP] = "preexisting-destination"
            asyncio.run(namespace["_hmwa_first_contact_notes"](runner, source, [], []))
            self.assertEqual(delivered, [])
            self.assertEqual(config[platform.WHATSAPP], "preexisting-destination")

    def test_public_failures_stay_clear_without_raw_details_and_user_payloads_are_preserved(self):
        renderer = self.renderer()
        with patch.dict(sys.modules, {"agent.secret_scope": self.secret_module}):
            t = renderer["t"]
            self.assertIn("precisa ser autorizada novamente", t("gateway.errors.auth_failed"))
            self.assertIn("quem administra o agente", t("gateway.errors.auth_failed"))
            path = "/tmp/user file $(command).txt"
            corrupt = t("gateway.startup.db_corrupt", profile_arg="-p test ", db_path=path, backups_dir="/backups")
            self.assertIn("mensagens podem não ser salvas", corrupt)
            self.assertIn("quem administra o agente", corrupt)
            self.assertNotIn(path, corrupt)
            self.assertNotIn("--inspect-only", corrupt)
            command = "printf 'No home channel is set'\ncat 'meu arquivo.txt'\n/sethome"
            approval = t("gateway.exec_approval.text_body", heading="Aprovação", command=command,
                         reason_label="Motivo", reason="Verificar")
            self.assertIn(command, approval)
            detail = "SDK_ERROR 503: No home channel is set /user/data.json"
            error = t("gateway.notify.turn_error_detailed", error_type="SDK", error_detail=detail)
            self.assertIn("Não consegui concluir", error)
            self.assertIn("quem administra o agente", error)
            self.assertNotIn(detail, error)
            self.assertNotIn("SDK", error)
            self.assertNotIn(detail, t("gateway.set_home.save_failed", error=detail))
            home = t("gateway.set_home.success", name="Meu grupo", chat_id="INTERNAL_CHAT_ID")
            self.assertIn("**Meu grupo**", home)
            self.assertNotIn("INTERNAL_CHAT_ID", home)
            for key in ("gateway.errors.provider_kept_failing", "gateway.errors.generic_failed"):
                self.assertIn("quem administra o agente", t(key))
                self.assertNotIn("hermes logs", t(key))
            self.assertEqual(t("gateway.notify.plain_fallback_prefix", content=command).split("\n\n", 1)[1], command)

    def test_native_format_ignores_omitted_placeholders_without_reading_private_values(self):
        renderer = self.renderer()
        class PrivateValue:
            def __format__(self, _):
                raise AssertionError("The public message must not format the private value")
        with patch.dict(sys.modules, {"agent.secret_scope": self.secret_module}):
            private = PrivateValue()
            self.assertEqual(renderer["t"]("gateway.set_home.success", name="Meu grupo", chat_id=private),
                             "Combinado: os avisos e resultados de rotinas vão para **Meu grupo**.")
            self.assertIn("Não consegui concluir", renderer["t"]("gateway.notify.turn_error_detailed", error_type=private, error_detail=private))
            self.assertIn("armazenamento", renderer["t"]("gateway.startup.db_unavailable", cause=private, action=private))

    def test_native_generic_status_pt_while_explicit_profile_status_wins(self):
        renderer = self.renderer()
        module = types.ModuleType("agent.i18n")
        module.get_language, module.t = renderer["get_language"], renderer["t"]
        fallback = {"status": ["still on it"], "generic": ["one sec"]}
        def merge_config(catalog, section, **kwargs):
            value = section.get("phrases", {}) if isinstance(section, dict) else {}
            catalog.update(value)
        namespace = dict(Mapping=typing.Mapping, Any=typing.Any, _DEFAULT_PHRASES=fallback,
                         _copy_catalog=copy.deepcopy, get_hermes_home=lambda: Path(self.temp.name),
                         _merge_phrase_paths=lambda *a, **k: None, _CONVENTIONAL_RELATIVE_PATHS=(),
                         _CONFIG_KEYS=("generic_status_phrases", "status_phrases"), _merge_phrase_config=merge_config)
        exec(compile((self.root / "gateway/status_phrases.py").read_text(), "native_status.py", "exec"), namespace)
        with patch.dict(sys.modules, {"agent.i18n": module, "agent.secret_scope": self.secret_module}):
            catalog = namespace["resolve_status_phrase_catalog"]({}, "whatsapp")
            self.assertEqual(catalog["generic"][0], "Estou verificando.")
            self.assertEqual(len(catalog["status"]), 3)
            custom = {"display": {"status_phrases": {"phrases": {"status": ["Minha frase escolhida"]}}}}
            self.assertEqual(namespace["resolve_status_phrase_catalog"](custom, "whatsapp")["status"], ["Minha frase escolhida"])
            self.languages[self.home] = "en"
            self.assertEqual(namespace["resolve_status_phrase_catalog"]({}, "whatsapp"), fallback)


if __name__ == "__main__":
    unittest.main()
