"""
Configuration management for Blender LLM Assistant
Handles API keys, model settings, and environment variable overrides.
Author: Suryansh (https://github.com/suryansh00001)"""

import os
from typing import Optional, Dict, Any


# ============================================================================
# API Provider Configuration
# ============================================================================

class APIProvider:
    """Constants for API provider identifiers"""
    OPENAI = 'OPENAI'
    ANTHROPIC = 'ANTHROPIC'
    GEMINI = 'GEMINI'
    CUSTOM = 'CUSTOM'


# Environment variable names for API keys
ENV_OPENAI_KEY = 'OPENAI_API_KEY'
ENV_ANTHROPIC_KEY = 'ANTHROPIC_API_KEY'
ENV_GEMINI_KEY = 'GEMINI_API_KEY'
ENV_CUSTOM_KEY = 'CUSTOM_API_KEY'
ENV_CUSTOM_ENDPOINT = 'CUSTOM_API_ENDPOINT'

# Fallback environment variable (legacy support)
ENV_GENERIC_KEY = 'LLM_API_KEY'


# ============================================================================
# Model Configuration
# ============================================================================

# Default models for each provider
DEFAULT_MODELS = {
    APIProvider.OPENAI: 'gpt-4',
    APIProvider.ANTHROPIC: 'claude-3-5-sonnet-20241022',
    APIProvider.GEMINI: 'gemini-1.5-pro',
    APIProvider.CUSTOM: 'custom-model',
}

# Model overrides via environment variables
ENV_OPENAI_MODEL = 'OPENAI_MODEL'
ENV_ANTHROPIC_MODEL = 'ANTHROPIC_MODEL'
ENV_GEMINI_MODEL = 'GEMINI_MODEL'
ENV_CUSTOM_MODEL = 'CUSTOM_MODEL'


# ============================================================================
# API Endpoints
# ============================================================================

API_ENDPOINTS = {
    APIProvider.OPENAI: 'https://api.openai.com/v1/chat/completions',
    APIProvider.ANTHROPIC: 'https://api.anthropic.com/v1/messages',
    APIProvider.GEMINI: 'https://generativelanguage.googleapis.com/v1beta/models',
    APIProvider.CUSTOM: None,  # Must be set via environment variable
}


# ============================================================================
# Request Configuration
# ============================================================================

# Temperature (0.0 = deterministic, 1.0 = creative)
DEFAULT_TEMPERATURE = 0.3  # Lower for code generation reliability
ENV_TEMPERATURE = 'LLM_TEMPERATURE'

# Max tokens for response
DEFAULT_MAX_TOKENS = 40960
ENV_MAX_TOKENS = 'LLM_MAX_TOKENS'

# Request timeout in seconds
DEFAULT_TIMEOUT = 600
ENV_TIMEOUT = 'LLM_TIMEOUT'

# Enable debug logging
DEBUG_MODE = os.environ.get('LLM_DEBUG', 'false').lower() in ('true', '1', 'yes')


# ============================================================================
# System Prompt Configuration
# ============================================================================

# Path to system prompt file (relative to addon root directory)
SYSTEM_PROMPT_FILE = 'system_prompt.txt'
PROMPTS_DIR = 'prompts'  # Now inside addon folder


# ============================================================================
# API Configuration Functions
# ============================================================================

def get_api_key(provider: str) -> Optional[str]:
    """
    Get API key for the specified provider.
    Checks Blender preferences first, then falls back to environment variables.
    
    Args:
        provider: API provider identifier (OPENAI, ANTHROPIC, CUSTOM)
    
    Returns:
        API key string or None if not configured
    """
    # Try to get from Blender preferences first
    try:
        import bpy
        addon_prefs = bpy.context.preferences.addons.get(__package__)
        if addon_prefs and hasattr(addon_prefs, 'preferences'):
            prefs = addon_prefs.preferences
            if provider == APIProvider.OPENAI:
                key = prefs.openai_api_key
                if key and key.strip():
                    return key.strip()
            elif provider == APIProvider.ANTHROPIC:
                key = prefs.anthropic_api_key
                if key and key.strip():
                    return key.strip()
            elif provider == APIProvider.GEMINI:
                key = prefs.gemini_api_key
                if key and key.strip():
                    return key.strip()
            elif provider == APIProvider.CUSTOM:
                key = prefs.custom_api_key
                if key and key.strip():
                    return key.strip()
    except Exception as e:
        if DEBUG_MODE:
            print(f"[DEBUG] Could not read preferences: {e}")
        pass  # Blender context not available, fall back to env vars
    
    # Fall back to environment variables
    if provider == APIProvider.OPENAI:
        return os.environ.get(ENV_OPENAI_KEY) or os.environ.get(ENV_GENERIC_KEY)
    
    elif provider == APIProvider.ANTHROPIC:
        return os.environ.get(ENV_ANTHROPIC_KEY) or os.environ.get(ENV_GENERIC_KEY)
    
    elif provider == APIProvider.GEMINI:
        return os.environ.get(ENV_GEMINI_KEY) or os.environ.get(ENV_GENERIC_KEY)
    
    elif provider == APIProvider.CUSTOM:
        return os.environ.get(ENV_CUSTOM_KEY) or os.environ.get(ENV_GENERIC_KEY)
    
    return None


def get_model_name(provider: str) -> str:
    """
    Get model name for the specified provider.
    Checks Blender preferences, then environment variables, then defaults.
    
    Args:
        provider: API provider identifier
    
    Returns:
        Model name string
    """
    # Try Blender preferences first
    try:
        import bpy
        addon_prefs = bpy.context.preferences.addons.get(__package__)
        if addon_prefs and hasattr(addon_prefs, 'preferences'):
            prefs = addon_prefs.preferences
            if provider == APIProvider.OPENAI:
                model = prefs.openai_model
                if model and model.strip():
                    return model.strip()
            elif provider == APIProvider.ANTHROPIC:
                model = prefs.anthropic_model
                if model and model.strip():
                    return model.strip()
            elif provider == APIProvider.GEMINI:
                model = prefs.gemini_model
                if model and model.strip():
                    return model.strip()
            elif provider == APIProvider.CUSTOM:
                model = prefs.custom_model
                if model and model.strip():
                    return model.strip()
    except:
        pass
    
    # Fall back to environment variables
    if provider == APIProvider.OPENAI:
        return os.environ.get(ENV_OPENAI_MODEL, DEFAULT_MODELS[APIProvider.OPENAI])
    
    elif provider == APIProvider.ANTHROPIC:
        return os.environ.get(ENV_ANTHROPIC_MODEL, DEFAULT_MODELS[APIProvider.ANTHROPIC])
    
    elif provider == APIProvider.GEMINI:
        return os.environ.get(ENV_GEMINI_MODEL, DEFAULT_MODELS[APIProvider.GEMINI])
    
    elif provider == APIProvider.CUSTOM:
        return os.environ.get(ENV_CUSTOM_MODEL, DEFAULT_MODELS[APIProvider.CUSTOM])
    
    return DEFAULT_MODELS.get(provider, 'gpt-4')


def get_api_endpoint(provider: str) -> Optional[str]:
    """
    Get API endpoint URL for the specified provider.
    Checks Blender preferences first for custom endpoints.
    
    Args:
        provider: API provider identifier
    
    Returns:
        API endpoint URL or None
    """
    if provider == APIProvider.CUSTOM:
        # Try Blender preferences first
        try:
            import bpy
            addon_prefs = bpy.context.preferences.addons.get(__package__)
            if addon_prefs and hasattr(addon_prefs, 'preferences'):
                endpoint = addon_prefs.preferences.custom_api_endpoint
                if endpoint and endpoint.strip():
                    return endpoint.strip()
        except:
            pass
        
        # Fall back to environment variable
        return os.environ.get(ENV_CUSTOM_ENDPOINT)
    
    return API_ENDPOINTS.get(provider)


def get_temperature() -> float:
    """
    Get temperature setting for LLM requests.
    
    Returns:
        Temperature value (0.0 to 1.0)
    """
    try:
        temp = float(os.environ.get(ENV_TEMPERATURE, DEFAULT_TEMPERATURE))
        return max(0.0, min(1.0, temp))  # Clamp between 0 and 1
    except ValueError:
        return DEFAULT_TEMPERATURE


def get_max_tokens() -> int:
    """
    Get maximum tokens setting for LLM responses.
    
    Returns:
        Max tokens integer
    """
    try:
        return int(os.environ.get(ENV_MAX_TOKENS, DEFAULT_MAX_TOKENS))
    except ValueError:
        return DEFAULT_MAX_TOKENS


def get_timeout() -> int:
    """
    Get request timeout in seconds.
    
    Returns:
        Timeout value in seconds
    """
    try:
        return int(os.environ.get(ENV_TIMEOUT, DEFAULT_TIMEOUT))
    except ValueError:
        return DEFAULT_TIMEOUT


def is_api_configured(provider: str) -> bool:
    """
    Check if the specified API provider is properly configured.
    
    Args:
        provider: API provider identifier
    
    Returns:
        True if configured, False otherwise
    """
    api_key = get_api_key(provider)
    
    if not api_key:
        return False
    
    # For custom provider, also check endpoint
    if provider == APIProvider.CUSTOM:
        endpoint = get_api_endpoint(provider)
        return endpoint is not None
    
    return True


def get_config_dict(provider: str) -> Dict[str, Any]:
    """
    Get complete configuration dictionary for the specified provider.
    
    Args:
        provider: API provider identifier
    
    Returns:
        Dictionary containing all configuration values
    """
    return {
        'provider': provider,
        'api_key': get_api_key(provider),
        'model': get_model_name(provider),
        'endpoint': get_api_endpoint(provider),
        'temperature': get_temperature(),
        'max_tokens': get_max_tokens(),
        'timeout': get_timeout(),
        'debug': DEBUG_MODE,
    }


def print_config_instructions(provider: str) -> None:
    """
    Print configuration instructions to console.
    
    Args:
        provider: API provider identifier
    """
    print("\n" + "=" * 70)
    print("BLENDER LLM ASSISTANT - CONFIGURATION REQUIRED")
    print("=" * 70)
    
    if provider == APIProvider.OPENAI:
        print(f"\nOpenAI API key not found.")
        print(f"\n📌 RECOMMENDED: Set in Blender UI")
        print(f"   Edit → Preferences → Add-ons → LLM Assistant → Configure")
        print(f"\n🔧 Alternative: Use environment variables")
        print(f"  Windows (PowerShell): $env:{ENV_OPENAI_KEY} = 'sk-...'")
        print(f"  Linux/Mac:            export {ENV_OPENAI_KEY}='sk-...'")
        print(f"\n🔑 Get your API key from: https://platform.openai.com/api-keys")
    
    elif provider == APIProvider.ANTHROPIC:
        print(f"\nAnthropic API key not found.")
        print(f"\nSet your API key using:")
        print(f"  Windows (PowerShell): $env:{ENV_ANTHROPIC_KEY} = 'sk-ant-...'")
        print(f"  Linux/Mac:            export {ENV_ANTHROPIC_KEY}='sk-ant-...'")
        print(f"\nOr use the generic variable:")
        print(f"  Windows (PowerShell): $env:{ENV_GENERIC_KEY} = 'sk-ant-...'")
        print(f"  Linux/Mac:            export {ENV_GENERIC_KEY}='sk-ant-...'")
        print(f"\nGet your API key from: https://console.anthropic.com/")
    
    elif provider == APIProvider.CUSTOM:
        print(f"\nCustom API configuration incomplete.")
        print(f"\nSet your API key and endpoint using:")
        print(f"  Windows (PowerShell):")
        print(f"    $env:{ENV_CUSTOM_KEY} = 'your-api-key'")
        print(f"    $env:{ENV_CUSTOM_ENDPOINT} = 'https://your-api.com/endpoint'")
        print(f"  Linux/Mac:")
        print(f"    export {ENV_CUSTOM_KEY}='your-api-key'")
        print(f"    export {ENV_CUSTOM_ENDPOINT}='https://your-api.com/endpoint'")
    
    print("\nNote: You must restart Blender after setting environment variables.")
    print("=" * 70 + "\n")


def print_debug_config(provider: str) -> None:
    """
    Print current configuration for debugging (hides API key).
    
    Args:
        provider: API provider identifier
    """
    if not DEBUG_MODE:
        return
    
    config = get_config_dict(provider)
    
    print("\n[DEBUG] Current Configuration:")
    print(f"  Provider: {config['provider']}")
    print(f"  Model: {config['model']}")
    print(f"  Endpoint: {config['endpoint']}")
    print(f"  Temperature: {config['temperature']}")
    print(f"  Max Tokens: {config['max_tokens']}")
    print(f"  Timeout: {config['timeout']}s")
    print(f"  API Key: {'*' * 10 if config['api_key'] else 'NOT SET'}")
    print()
