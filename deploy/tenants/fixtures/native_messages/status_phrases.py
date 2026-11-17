from __future__ import annotations

def resolve_status_phrase_catalog(user_config: Mapping[str, Any] | None,
                                  platform_key: str | None = None) -> dict[str, list[str]]:
    """Resolve built-in + user-configured generic status phrases. Order mirrors gateway display
    settings: built-ins, conventional profile-relative user files, global
    ``display.status_phrases`` (or legacy alias ``generic_status_phrases``), then
    ``display.platforms.<platform>.status_phrases``."""
    catalog = _copy_catalog(_DEFAULT_PHRASES)
    hermes_home = get_hermes_home()
    _merge_phrase_paths(catalog, list(_CONVENTIONAL_RELATIVE_PATHS), base_dir=hermes_home)
    display = (user_config or {}).get("display") if isinstance(user_config, Mapping) else None
    if not isinstance(display, Mapping):
        return catalog
    sections, platforms = [display], display.get("platforms")
    if platform_key and isinstance(platforms, Mapping) and isinstance(platforms.get(platform_key), Mapping):
        sections.append(platforms[platform_key])
    for section in sections:
        for key in _CONFIG_KEYS:
            _merge_phrase_config(catalog, section.get(key), base_dir=hermes_home)
    return catalog
