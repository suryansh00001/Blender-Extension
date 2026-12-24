"""
LLM Client for Blender LLM Assistant
Handles communication with various LLM API providers.
Author: Suryansh (https://github.com/suryansh00001)"""

import os
import json
from typing import Optional, Dict, Any
from . import config


# ============================================================================
# Custom Exceptions
# ============================================================================

class LLMAPIError(Exception):
    """Raised when LLM API request fails"""
    pass


# ============================================================================
# HTTP Client
# ============================================================================

try:
    import requests
    HTTP_CLIENT = 'requests'
except ImportError:
    requests = None
    HTTP_CLIENT = None
    print("[LLM Addon] Warning: 'requests' module not found. Install via: pip install requests")


# ============================================================================
# System Prompt Management
# ============================================================================

def load_system_prompt() -> str:
    """
    Load the system prompt from prompts/system_prompt.txt
    
    Returns:
        System prompt string
        
    Raises:
        LLMAPIError: If system prompt file cannot be loaded
    """
    try:
        # Get addon directory (same directory as this file)
        addon_dir = os.path.dirname(os.path.abspath(__file__))
        prompt_path = os.path.join(addon_dir, config.PROMPTS_DIR, config.SYSTEM_PROMPT_FILE)
        
        if config.DEBUG_MODE:
            print(f"[DEBUG] Loading system prompt from: {prompt_path}")
        
        with open(prompt_path, 'r', encoding='utf-8') as f:
            content = f.read().strip()
        
        if not content:
            raise LLMAPIError("System prompt file is empty")
        
        return content
    
    except FileNotFoundError:
        raise LLMAPIError(
            f"System prompt file not found at: {prompt_path}\n"
            f"Please ensure prompts/system_prompt.txt exists in the addon directory."
        )
    
    except Exception as e:
        raise LLMAPIError(f"Failed to load system prompt: {str(e)}")


# ============================================================================
# API Request Functions
# ============================================================================

def send_to_llm(
    user_prompt: str,
    api_provider: str,
    api_config: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Send a prompt to the LLM API and return generated Blender Python code.
    
    Args:
        user_prompt: User's natural language prompt
        api_provider: API provider identifier (OPENAI, ANTHROPIC, CUSTOM)
        api_config: Configuration captured on the main thread for worker calls.
            If omitted, configuration is read from Blender preferences.
    
    Returns:
        Generated Blender Python code as string
        
    Raises:
        LLMAPIError: If API request fails or returns invalid response
    """
    if not HTTP_CLIENT:
        raise LLMAPIError(
            "HTTP client not available. Install requests: pip install requests"
        )
    
    if api_config is None:
        if not config.is_api_configured(api_provider):
            raise LLMAPIError(f"API provider '{api_provider}' is not properly configured")
        api_config = config.get_config_dict(api_provider)

    if not api_config.get('api_key'):
        raise LLMAPIError(f"API provider '{api_provider}' has no API key")
    if api_provider == config.APIProvider.CUSTOM and not api_config.get('endpoint'):
        raise LLMAPIError("Custom API endpoint is not configured")
    
    # Load system prompt
    system_prompt = load_system_prompt()
    
    if config.DEBUG_MODE:
        print(f"[DEBUG] API provider: {api_provider}, model: {api_config['model']}")
        print(f"[DEBUG] User prompt: {user_prompt[:100]}...")
    
    # Route to appropriate API handler
    if api_provider == config.APIProvider.OPENAI:
        return _call_openai_api(system_prompt, user_prompt, api_config)
    
    elif api_provider == config.APIProvider.ANTHROPIC:
        return _call_anthropic_api(system_prompt, user_prompt, api_config)
    
    elif api_provider == config.APIProvider.GEMINI:
        return _call_gemini_api(system_prompt, user_prompt, api_config)
    
    elif api_provider == config.APIProvider.CUSTOM:
        return _call_custom_api(system_prompt, user_prompt, api_config)
    
    else:
        raise LLMAPIError(f"Unsupported API provider: {api_provider}")


# ============================================================================
# OpenAI API Implementation
# ============================================================================

def _call_openai_api(system_prompt: str, user_prompt: str, api_config: Dict[str, Any]) -> str:
    """
    Call OpenAI API (GPT-4, GPT-3.5-turbo, etc.)
    
    Args:
        system_prompt: System instructions
        user_prompt: User's prompt
        api_config: Configuration dictionary
    
    Returns:
        Generated code string
        
    Raises:
        LLMAPIError: If API call fails
    """
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f"Bearer {api_config['api_key']}",
    }
    
    payload = {
        'model': api_config['model'],
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
        'temperature': api_config['temperature'],
        'max_tokens': api_config['max_tokens'],
    }
    
    try:
        if config.DEBUG_MODE:
            print(f"[DEBUG] Calling OpenAI API: {api_config['endpoint']}")
            print(f"[DEBUG] Model: {api_config['model']}")
        
        response = requests.post(
            api_config['endpoint'],
            headers=headers,
            json=payload,
            timeout=api_config['timeout']
        )
        
        response.raise_for_status()
        data = response.json()
        
        if config.DEBUG_MODE:
            print(f"[DEBUG] OpenAI response status: {response.status_code}")
        
        # Extract generated content
        if 'choices' not in data or len(data['choices']) == 0:
            raise LLMAPIError("OpenAI API returned empty response")
        
        content = data['choices'][0]['message']['content']
        
        # Clean and validate response
        code = _extract_code(content)
        
        return code
    
    except requests.exceptions.Timeout:
        raise LLMAPIError(f"Request timed out after {api_config['timeout']} seconds")
    
    except requests.exceptions.HTTPError as e:
        error_msg = f"OpenAI API error: {e.response.status_code}"
        try:
            error_data = e.response.json()
            if 'error' in error_data:
                error_msg += f" - {error_data['error'].get('message', '')}"
        except:
            pass
        raise LLMAPIError(error_msg)
    
    except requests.exceptions.RequestException as e:
        raise LLMAPIError(f"Network error: {str(e)}")
    
    except Exception as e:
        raise LLMAPIError(f"Unexpected error calling OpenAI API: {str(e)}")


# ============================================================================
# Anthropic API Implementation
# ============================================================================

def _call_anthropic_api(system_prompt: str, user_prompt: str, api_config: Dict[str, Any]) -> str:
    """
    Call Anthropic API (Claude models)
    
    Args:
        system_prompt: System instructions
        user_prompt: User's prompt
        api_config: Configuration dictionary
    
    Returns:
        Generated code string
        
    Raises:
        LLMAPIError: If API call fails
    """
    headers = {
        'Content-Type': 'application/json',
        'x-api-key': api_config['api_key'],
        'anthropic-version': '2023-06-01',
    }
    
    payload = {
        'model': api_config['model'],
        'max_tokens': api_config['max_tokens'],
        'temperature': api_config['temperature'],
        'system': system_prompt,
        'messages': [
            {'role': 'user', 'content': user_prompt},
        ],
    }
    
    try:
        if config.DEBUG_MODE:
            print(f"[DEBUG] Calling Anthropic API: {api_config['endpoint']}")
            print(f"[DEBUG] Model: {api_config['model']}")
        
        response = requests.post(
            api_config['endpoint'],
            headers=headers,
            json=payload,
            timeout=api_config['timeout']
        )
        
        response.raise_for_status()
        data = response.json()
        
        if config.DEBUG_MODE:
            print(f"[DEBUG] Anthropic response status: {response.status_code}")
        
        # Extract generated content
        if 'content' not in data or len(data['content']) == 0:
            raise LLMAPIError("Anthropic API returned empty response")
        
        content = data['content'][0]['text']
        
        # Clean and validate response
        code = _extract_code(content)
        
        return code
    
    except requests.exceptions.Timeout:
        raise LLMAPIError(f"Request timed out after {api_config['timeout']} seconds")
    
    except requests.exceptions.HTTPError as e:
        error_msg = f"Anthropic API error: {e.response.status_code}"
        try:
            error_data = e.response.json()
            if 'error' in error_data:
                error_msg += f" - {error_data['error'].get('message', '')}"
        except:
            pass
        raise LLMAPIError(error_msg)
    
    except requests.exceptions.RequestException as e:
        raise LLMAPIError(f"Network error: {str(e)}")
    
    except Exception as e:
        raise LLMAPIError(f"Unexpected error calling Anthropic API: {str(e)}")


# ============================================================================
# Google Gemini API Implementation
# ============================================================================

def _call_gemini_api(system_prompt: str, user_prompt: str, api_config: Dict[str, Any]) -> str:
    """
    Call Google Gemini API
    
    Args:
        system_prompt: System instructions
        user_prompt: User's prompt
        api_config: Configuration dictionary
    
    Returns:
        Generated code string
        
    Raises:
        LLMAPIError: If API call fails
    """
    # Gemini uses model name in URL and API key as query parameter
    model = api_config['model']
    base_endpoint = api_config['endpoint']
    url = f"{base_endpoint}/{model}:generateContent?key={api_config['api_key']}"
    
    headers = {
        'Content-Type': 'application/json',
    }
    
    # Gemini uses a different format - combine system and user prompts
    combined_prompt = f"{system_prompt}\n\nUser request: {user_prompt}"
    
    payload = {
        'contents': [{
            'parts': [{
                'text': combined_prompt
            }]
        }],
        'generationConfig': {
            'temperature': api_config['temperature'],
            'maxOutputTokens': api_config['max_tokens'],
        }
    }
    
    try:
        if config.DEBUG_MODE:
            print(f"[DEBUG] Calling Gemini API: {base_endpoint}")
            print(f"[DEBUG] Model: {model}")
        
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=api_config['timeout']
        )
        
        response.raise_for_status()
        data = response.json()
        
        if config.DEBUG_MODE:
            print(f"[DEBUG] Gemini response status: {response.status_code}")
        
        # Extract generated content
        if 'candidates' not in data or len(data['candidates']) == 0:
            raise LLMAPIError("Gemini API returned empty response")
        
        candidate = data['candidates'][0]
        if 'content' not in candidate or 'parts' not in candidate['content']:
            raise LLMAPIError("Gemini API returned invalid response format")
        
        content = candidate['content']['parts'][0]['text']
        
        # Clean and validate response
        code = _extract_code(content)
        
        return code
    
    except requests.exceptions.Timeout:
        raise LLMAPIError(f"Request timed out after {api_config['timeout']} seconds")
    
    except requests.exceptions.HTTPError as e:
        error_msg = f"Gemini API error: {e.response.status_code}"
        try:
            error_data = e.response.json()
            if 'error' in error_data:
                error_msg += f" - {error_data['error'].get('message', '')}"
        except:
            pass
        raise LLMAPIError(error_msg)
    
    except requests.exceptions.RequestException as e:
        raise LLMAPIError(f"Network error: {str(e)}")
    
    except Exception as e:
        raise LLMAPIError(f"Unexpected error calling Gemini API: {str(e)}")


# ============================================================================
# Custom API Implementation
# ============================================================================

def _call_custom_api(system_prompt: str, user_prompt: str, api_config: Dict[str, Any]) -> str:
    """
    Call custom API endpoint (OpenAI-compatible format)
    
    Args:
        system_prompt: System instructions
        user_prompt: User's prompt
        api_config: Configuration dictionary
    
    Returns:
        Generated code string
        
    Raises:
        LLMAPIError: If API call fails
    """
    if not api_config['endpoint']:
        raise LLMAPIError("Custom API endpoint not configured")
    
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f"Bearer {api_config['api_key']}",
    }
    
    # Use OpenAI-compatible format
    payload = {
        'model': api_config['model'],
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
        'temperature': api_config['temperature'],
        'max_tokens': api_config['max_tokens'],
    }
    
    try:
        if config.DEBUG_MODE:
            print(f"[DEBUG] Calling Custom API: {api_config['endpoint']}")
        
        response = requests.post(
            api_config['endpoint'],
            headers=headers,
            json=payload,
            timeout=api_config['timeout']
        )
        
        response.raise_for_status()
        data = response.json()
        
        # Try OpenAI format first
        if 'choices' in data and len(data['choices']) > 0:
            content = data['choices'][0]['message']['content']
        # Fallback to simple response format
        elif 'response' in data:
            content = data['response']
        elif 'content' in data:
            content = data['content']
        else:
            raise LLMAPIError("Custom API returned unrecognized response format")
        
        code = _extract_code(content)
        return code
    
    except requests.exceptions.Timeout:
        raise LLMAPIError(f"Request timed out after {api_config['timeout']} seconds")
    
    except requests.exceptions.RequestException as e:
        raise LLMAPIError(f"Network error: {str(e)}")
    
    except Exception as e:
        raise LLMAPIError(f"Unexpected error calling Custom API: {str(e)}")


# ============================================================================
# Code Extraction and Cleaning
# ============================================================================

def _extract_code(response_text: str) -> str:
    """
    Extract Python code from LLM response.
    Removes markdown code blocks, explanations, and cleans the output.
    
    Args:
        response_text: Raw response from LLM
    
    Returns:
        Clean Python code string
        
    Raises:
        LLMAPIError: If no valid code found
    """
    if not response_text or not response_text.strip():
        raise LLMAPIError("LLM returned empty response")
    
    code = response_text.strip()
    
    # Remove markdown code blocks
    if '```python' in code:
        # Extract code between ```python and ```
        parts = code.split('```python')
        if len(parts) > 1:
            code = parts[1].split('```')[0].strip()
    elif '```' in code:
        # Extract code between ``` and ```
        parts = code.split('```')
        if len(parts) >= 3:
            code = parts[1].strip()
    
    # Remove common prefixes from explanations
    lines = code.split('\n')
    clean_lines = []
    skip_next = False
    
    for line in lines:
        stripped = line.strip().lower()
        
        # Skip explanation lines
        if any(stripped.startswith(prefix) for prefix in [
            'here', 'this code', 'the code', 'explanation:', 'note:',
            'this script', 'here\'s', 'i\'ve', 'i\'ll', 'let me'
        ]):
            skip_next = True
            continue
        
        # Skip empty lines after explanations
        if skip_next and not line.strip():
            skip_next = False
            continue
        
        skip_next = False
        clean_lines.append(line)
    
    code = '\n'.join(clean_lines).strip()
    
    # Validate that we have some Python code
    if not code:
        raise LLMAPIError("No valid Python code found in LLM response")
    
    # Check for basic Python syntax indicators
    if not any(keyword in code for keyword in ['import ', 'bpy.', 'def ', 'class ', '=']):
        raise LLMAPIError("Response does not appear to contain valid Python code")
    
    if config.DEBUG_MODE:
        print(f"[DEBUG] Extracted code ({len(code)} chars):")
        print(code[:500] + ('...' if len(code) > 500 else ''))
    
    return code
