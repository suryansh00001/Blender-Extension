"""Persistence for the selected provider and quick actions."""

import json
import os
from pathlib import Path
import tempfile

import bpy


PROVIDERS = {
    'OPENAI': "OpenAI",
    'ANTHROPIC': "Anthropic",
    'GEMINI': "Google Gemini",
    'CUSTOM': "Custom",
}
MAX_QUICK_ACTION_KEY_LENGTH = 80

_cached_settings = None


class SettingsError(Exception):
    """The addon settings could not be read or saved."""


def legacy_quick_actions(prompts):
    actions = {}
    for prompt in prompts:
        if not isinstance(prompt, str) or not prompt.strip():
            raise SettingsError("Invalid addon settings: invalid quick actions")
        label = " ".join(prompt.split())
        if len(label) > MAX_QUICK_ACTION_KEY_LENGTH:
            label = label[:MAX_QUICK_ACTION_KEY_LENGTH - 3] + "..."
        key = label
        suffix_number = 2
        while key in actions:
            suffix = f" ({suffix_number})"
            key = label[:MAX_QUICK_ACTION_KEY_LENGTH - len(suffix)] + suffix
            suffix_number += 1
        actions[key] = prompt
    return actions


def _settings_path():
    try:
        directory = bpy.utils.user_resource('CONFIG', create=True)
    except (OSError, RuntimeError) as error:
        raise SettingsError(f"Could not access Blender's configuration directory: {error}") from error
    if not directory:
        raise SettingsError("Blender's configuration directory is unavailable")
    return Path(directory) / "blender_llm_assistant.json"


def _read_settings():
    global _cached_settings
    if _cached_settings is not None:
        return _cached_settings
    path = _settings_path()
    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as error:
        raise SettingsError(f"Could not read addon settings: {error}") from error
    if not isinstance(data, dict):
        raise SettingsError("Invalid addon settings: expected an object")
    provider = data.get("provider")
    actions = data.get("quick_actions")
    if provider is not None and (not isinstance(provider, str) or provider not in PROVIDERS):
        raise SettingsError("Invalid addon settings: unknown provider")
    if isinstance(actions, list):
        if any(not isinstance(action, str) or not action.strip() for action in actions):
            raise SettingsError("Invalid addon settings: invalid quick actions")
        data["quick_actions"] = legacy_quick_actions(actions)
    elif actions is not None and (
        not isinstance(actions, dict)
        or any(
            not isinstance(key, str) or not key.strip() or key != key.strip()
            or "\n" in key or "\r" in key or len(key) > MAX_QUICK_ACTION_KEY_LENGTH
            or not isinstance(prompt, str) or not prompt.strip()
            for key, prompt in actions.items()
        )
    ):
        raise SettingsError("Invalid addon settings: invalid quick actions")
    _cached_settings = data
    return data


def _save_setting(key, value):
    global _cached_settings
    data = dict(_read_settings())
    data[key] = value
    path = _settings_path()
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=".blender_llm_", suffix=".tmp", delete=False,
        ) as file:
            temp_path = file.name
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
        temp_path = None
    except (OSError, UnicodeError) as error:
        raise SettingsError(f"Could not save addon settings: {error}") from error
    finally:
        if temp_path is not None:
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass
            except OSError as error:
                raise SettingsError(f"Could not remove temporary addon settings: {error}") from error
    _cached_settings = data


def get_provider():
    return _read_settings().get("provider")


def save_provider(provider):
    if provider not in PROVIDERS:
        raise SettingsError("Unknown API provider")
    _save_setting("provider", provider)


def get_quick_actions():
    actions = _read_settings().get("quick_actions")
    return None if actions is None else dict(actions)


def save_quick_actions(actions):
    _save_setting("quick_actions", dict(actions))
