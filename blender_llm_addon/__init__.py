"""Blender LLM Assistant - AI-powered code generation for Blender

Author: Suryansh (https://github.com/suryansh00001)
License: MIT | Version: 1.0.0
"""

bl_info = {
    "name": "Blender LLM Assistant",
    "author": "Suryansh",
    "version": (1, 0, 0),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar > LLM",
    "description": "AI-powered assistant for Blender using LLM",
    "category": "3D View",
    "warning": "Executes AI-generated code - use with caution",
    "doc_url": "https://github.com/yourusername/blender-llm-addon",
    "tracker_url": "https://github.com/yourusername/blender-llm-addon/issues",
}

import bpy
from bpy.props import StringProperty, BoolProperty, EnumProperty, FloatProperty, IntProperty, CollectionProperty
from bpy.types import AddonPreferences, PropertyGroup

# Import addon modules
from . import operators
from . import panels
from . import config


# ============================================================================
# Addon Preferences
# ============================================================================

class LLMQuickAction(PropertyGroup):
    prompt: StringProperty(name="Prompt", maxlen=1024)


class LLMAddonPreferences(AddonPreferences):
    """Preferences for LLM Assistant addon - stores API keys securely"""
    bl_idname = __package__
    
    # OpenAI Settings
    openai_api_key: StringProperty(
        name="OpenAI API Key",
        description="Your OpenAI API key (starts with sk-...)",
        default="",
        subtype='PASSWORD',  # Hides the input
    )
    
    openai_model: StringProperty(
        name="OpenAI Model",
        description="Model to use (e.g., gpt-4, gpt-3.5-turbo)",
        default="gpt-4",
    )
    
    # Anthropic Settings
    anthropic_api_key: StringProperty(
        name="Anthropic API Key",
        description="Your Anthropic API key (starts with sk-ant-...)",
        default="",
        subtype='PASSWORD',
    )
    
    anthropic_model: StringProperty(
        name="Anthropic Model",
        description="Model to use (e.g., claude-3-5-sonnet-20241022)",
        default="claude-3-5-sonnet-20241022",
    )
    
    # Google Gemini Settings
    gemini_api_key: StringProperty(
        name="Gemini API Key",
        description="Your Google Gemini API key",
        default="",
        subtype='PASSWORD',
    )
    
    gemini_model: StringProperty(
        name="Gemini Model",
        description="Model to use (e.g., gemini-1.5-pro, gemini-1.5-flash)",
        default="gemini-1.5-pro",
    )
    
    # Custom API Settings
    custom_api_key: StringProperty(
        name="Custom API Key",
        description="API key for custom endpoint",
        default="",
        subtype='PASSWORD',
    )
    
    custom_api_endpoint: StringProperty(
        name="Custom API Endpoint",
        description="Full URL to your custom API endpoint",
        default="",
    )
    
    custom_model: StringProperty(
        name="Custom Model",
        description="Model name for custom endpoint",
        default="custom-model",
    )

    temperature: FloatProperty(
        name="Temperature",
        description="Sampling temperature (overridden by LLM_TEMPERATURE)",
        default=config.DEFAULT_TEMPERATURE,
        min=0.0,
        max=1.0,
    )

    max_tokens: IntProperty(
        name="Max Tokens",
        description="Maximum response tokens (overridden by LLM_MAX_TOKENS)",
        default=config.DEFAULT_MAX_TOKENS,
        min=1,
    )

    timeout: IntProperty(
        name="Timeout (seconds)",
        description="Connection and read-inactivity timeout, not a total time limit (LLM_TIMEOUT overrides)",
        default=config.DEFAULT_TIMEOUT,
        min=1,
    )

    debug: BoolProperty(
        name="Debug Logging",
        description="Log request and generated code details (overridden by LLM_DEBUG)",
        default=False,
    )

    quick_actions: CollectionProperty(type=LLMQuickAction)
    quick_actions_initialized: BoolProperty(default=False)
    
    def draw(self, context):
        """Draw the preferences UI"""
        layout = self.layout
        
        # OpenAI Section
        box = layout.box()
        box.label(text="OpenAI Configuration:", icon='NETWORK_DRIVE')
        box.prop(self, "openai_api_key")
        box.prop(self, "openai_model")
        row = box.row()
        row.label(text="Get your key at: https://platform.openai.com/api-keys", icon='URL')
        
        layout.separator()
        
        # Anthropic Section
        box = layout.box()
        box.label(text="Anthropic Configuration:", icon='NETWORK_DRIVE')
        box.prop(self, "anthropic_api_key")
        box.prop(self, "anthropic_model")
        row = box.row()
        row.label(text="Get your key at: https://console.anthropic.com/", icon='URL')
        
        layout.separator()
        
        # Google Gemini Section
        box = layout.box()
        box.label(text="Google Gemini Configuration:", icon='NETWORK_DRIVE')
        box.prop(self, "gemini_api_key")
        box.prop(self, "gemini_model")
        row = box.row()
        row.label(text="Get your key at: https://makersuite.google.com/app/apikey", icon='URL')
        
        layout.separator()
        
        # Custom API Section
        box = layout.box()
        box.label(text="Custom API Configuration:", icon='NETWORK_DRIVE')
        box.prop(self, "custom_api_key")
        box.prop(self, "custom_api_endpoint")
        box.prop(self, "custom_model")
        
        layout.separator()

        box = layout.box()
        box.label(text="Request Settings:", icon='SETTINGS')
        box.prop(self, "temperature")
        box.prop(self, "max_tokens")
        box.prop(self, "timeout")
        box.prop(self, "debug")
        box.label(text="Debug logs can include prompts and generated code", icon='INFO')

        layout.separator()
        
        # Help text
        box = layout.box()
        box.label(text="Note: Settings are saved in Blender preferences", icon='INFO')
        box.label(text="Provider fields take precedence over environment variables")
        box.label(text="Request environment variables override request settings")


# List of all modules to register
modules = (
    operators,
    panels,
)


def register():
    """Register all addon classes and properties"""
    # Register preferences first
    bpy.utils.register_class(LLMQuickAction)
    bpy.utils.register_class(LLMAddonPreferences)
    
    # Register all modules
    for module in modules:
        module.register()
    
    # Register scene properties for addon state
    bpy.types.Scene.llm_prompt = StringProperty(
        name="Prompt",
        description="Enter your natural language command for Blender",
        default="",
    )

    bpy.types.Scene.llm_quick_action_key = StringProperty(
        name="Quick Action Key",
        description="Name used to save or update a quick action",
        default="",
    )

    bpy.types.Scene.llm_prompt_draft = StringProperty(
        name="Expanded Prompt",
        description="Draft for the expanded prompt editor",
        default="",
        options={'SKIP_SAVE'},
    )

    bpy.types.Scene.llm_quick_action_key_draft = StringProperty(
        name="Quick Action Key",
        description="Draft quick action key for the expanded prompt editor",
        default="",
        options={'SKIP_SAVE'},
    )
    
    bpy.types.Scene.llm_response = StringProperty(
        name="Response",
        description="Generated code from LLM",
        default="",
    )
    
    bpy.types.Scene.llm_show_code = BoolProperty(
        name="Show Generated Code",
        description="Display the generated code before execution",
        default=False,
    )
    
    bpy.types.Scene.llm_api_provider = EnumProperty(
        name="API Provider",
        description="Choose your LLM API provider",
        items=[
            ('OPENAI', "OpenAI", "Use OpenAI API (GPT-4, GPT-3.5)"),
            ('ANTHROPIC', "Anthropic", "Use Anthropic API (Claude)"),
            ('GEMINI', "Google Gemini", "Use Google Gemini API"),
            ('CUSTOM', "Custom", "Use custom API endpoint"),
        ],
        default='OPENAI',
    )
    
    print("Blender LLM Assistant registered successfully")


def unregister():
    """Unregister all addon classes and properties"""
    # Delete scene properties
    del bpy.types.Scene.llm_api_provider
    del bpy.types.Scene.llm_show_code
    del bpy.types.Scene.llm_response
    del bpy.types.Scene.llm_quick_action_key_draft
    del bpy.types.Scene.llm_prompt_draft
    del bpy.types.Scene.llm_quick_action_key
    del bpy.types.Scene.llm_prompt
    
    # Unregister all modules in reverse order
    for module in reversed(modules):
        module.unregister()
    
    # Unregister preferences last
    bpy.utils.unregister_class(LLMAddonPreferences)
    bpy.utils.unregister_class(LLMQuickAction)
    
    print("Blender LLM Assistant unregistered")


if __name__ == "__main__":
    register()
