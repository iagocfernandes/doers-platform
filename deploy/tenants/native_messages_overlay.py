#!/usr/bin/env python3
"""Install the reviewed Doers native-message locale in an IMAGE, never in a live home.

Uses Hermes' keyed i18n renderer. It never inspects chat, model responses, user
commands, authentication, or channel configuration. Existing per-profile
display.language / HERMES_LANGUAGE / locale packs retain native precedence.
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
from string import Formatter

try:
    import yaml
except ModuleNotFoundError as exc:
    if exc.name != 'yaml':
        raise
    import hermes_yaml as yaml  # Native PM runtime provides its reviewed YAML adapter.

HERE = Path(__file__).resolve().parent
DEFAULT_BEFORE = '    return _normalize_lang(env_lang, home) if env_lang else _config_language_cached(home) or DEFAULT_LANGUAGE'
DEFAULT_AFTER = '    return _normalize_lang(env_lang, home) if env_lang else _config_language_cached(home) or "pt"  # Doers default; keep English catalog fallback.'
STATUS_BEFORE = '    catalog = _copy_catalog(_DEFAULT_PHRASES)'
STATUS_AFTER = '''    # Doers changes only the built-in generic status catalog, before profile overrides.
    from agent.i18n import get_language, t
    catalog = (
        {surface: [t(f"doers.status.{surface}.{index}") for index in range(3)]
         for surface in ("status", "generic")}
        if get_language() == "pt" else _copy_catalog(_DEFAULT_PHRASES)
    )'''


def flatten(value, prefix=""):
    result = {}
    for key, item in value.items():
        key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(item, dict):
            result.update(flatten(item, key))
        elif isinstance(item, str):
            result[key] = item
    return result


def fields(text):
    return {field for _, field, _, _ in Formatter().parse(text) if field is not None}


def replace_once(text, before, after, label):
    if text.count(after) == 1 and before not in text:
        return text
    if text.count(before) != 1 or after in text:
        raise ValueError(f"native_messages_incompatible_{label}")
    return text.replace(before, after, 1)


def default_display_language(text):
    """Patch only DEFAULT_CONFIG.display.language; do not change voice/tool languages."""
    def item(node, name):
        if not isinstance(node, ast.Dict):
            raise ValueError("native_messages_incompatible_default_config")
        matches = [value for key, value in zip(node.keys, node.values)
                   if isinstance(key, ast.Constant) and key.value == name]
        if len(matches) != 1:
            raise ValueError("native_messages_incompatible_default_config")
        return matches[0]
    assignments = [node.value for node in ast.parse(text).body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "DEFAULT_CONFIG" for target in node.targets)]
    if len(assignments) != 1:
        raise ValueError("native_messages_incompatible_default_config")
    language = item(item(assignments[0], "display"), "language")
    if not isinstance(language, ast.Constant) or language.value not in ("en", "pt") or language.lineno != language.end_lineno:
        raise ValueError("native_messages_incompatible_default_language")
    if language.value == "pt":
        return text
    lines = text.splitlines(keepends=True)
    line = lines[language.lineno - 1].encode()
    lines[language.lineno - 1] = (line[:language.col_offset] + b'"pt"' + line[language.end_col_offset:]).decode()
    return "".join(lines)


def install(root: Path, messages_path=HERE / "native_messages.pt.json"):
    root = root.resolve(strict=True)
    paths = {
        "i18n": root / "agent/i18n.py",
        "status": root / "gateway/status_phrases.py",
        "defaults": root / "hermes_cli/config_defaults.py",
        "pt": root / "locales/pt.yaml",
        "en": root / "locales/en.yaml",
    }
    for path in paths.values():
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError("native_messages_requires_regular_image_sources")
    messages = json.loads(Path(messages_path).read_text())
    english = flatten(yaml.safe_load(paths["en"].read_text()))
    portuguese = flatten(yaml.safe_load(paths["pt"].read_text()))
    for key, value in messages.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"native_messages_invalid_value:{key}")
        try:
            parts = list(Formatter().parse(value))
        except ValueError as exc:
            raise ValueError(f"native_messages_invalid_placeholder_format:{key}") from exc
        if any(spec or conversion for _, _, spec, conversion in parts):
            raise ValueError(f"native_messages_invalid_placeholder_format:{key}")
        if key.startswith("doers.status."):
            if fields(value):
                raise ValueError(f"native_messages_status_must_be_static:{key}")
        elif key not in english or key not in portuguese or not fields(value) <= fields(english[key]):
            raise ValueError(f"native_messages_incompatible_placeholders:{key}")
    if not {f"doers.status.{surface}.{index}" for surface in ("status", "generic") for index in range(3)} <= messages.keys():
        raise ValueError("native_messages_missing_status_phrases")
    # Preflight every change before writing. A different native layout fails the build.
    updated_i18n = replace_once(paths["i18n"].read_text(), DEFAULT_BEFORE, DEFAULT_AFTER, "i18n")
    updated_status = replace_once(paths["status"].read_text(), STATUS_BEFORE, STATUS_AFTER, "status")
    updated_defaults = default_display_language(paths["defaults"].read_text())
    portuguese.update(messages)
    # JSON is YAML: flattened keys are supported by the native locale loader.
    updated_pt = json.dumps(portuguese, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    for path, content in ((paths["i18n"], updated_i18n), (paths["status"], updated_status),
                          (paths["defaults"], updated_defaults), (paths["pt"], updated_pt)):
        if path.read_text() != content:
            path.write_text(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes-root", type=Path, default=Path("/opt/hermes"))
    args = parser.parse_args()
    install(args.hermes_root)
    print("native_messages_overlay_applied")
