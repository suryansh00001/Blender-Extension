"""
UI Panels for Blender LLM Assistant
Provides user interface in the 3D View sidebar.
Author: Suryansh (https://github.com/suryansh00001)"""

import bpy
from bpy.types import Menu, Operator, Panel
from . import operators, settings


# ============================================================================
# Main Panel
# ============================================================================

class LLM_PT_MainPanel(Panel):
    """Main panel for LLM Assistant in 3D View sidebar"""
    bl_label = "LLM Assistant"
    bl_idname = "LLM_PT_main_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'LLM'
    
    def draw(self, context):
        layout = self.layout
        scene = context.scene
        
        # Header with icon
        box = layout.box()
        row = box.row()
        row.label(text="AI-Powered Blender Assistant", icon='COMMUNITY')
        
        # API Provider Selection
        layout.separator()
        box = layout.box()
        box.label(text="Configuration:", icon='SETTINGS')
        try:
            provider_label = settings.PROVIDERS[operators.api_provider(context)]
        except settings.SettingsError:
            provider_label = "Settings unavailable"
        box.menu("LLM_MT_api_provider", text=f"Provider: {provider_label}")
                # Test config button
        row = box.row()
        row.operator("llm.test_config", text="Test Configuration", icon='INFO')
        row.operator("screen.userpref_show", text="Preferences", icon='PREFERENCES')
        # Prompt Input Section
        layout.separator()
        layout.label(text="Prompt", icon='TOOL_SETTINGS')
        row = layout.row(align=True)
        if hasattr(row, "textbox"):
            row.textbox(scene, "llm_prompt", text="", initial_visible_lines=4)
        else:
            row.prop(scene, "llm_prompt", text="")
        buttons = row.column(align=True)
        buttons.operator("llm.edit_prompt", text="", icon='FULLSCREEN_ENTER')
        buttons.operator("llm.clear_prompt", text="", icon='ADD')
        layout.prop(scene, "llm_show_code", text="Preview Code Before Execution")

        # Action buttons row
        row = layout.row(align=True)
        row.scale_y = 1.5
        
        # Main action button
        if scene.llm_show_code:
            op = row.operator("llm.send_prompt", text="Generate Code", icon='PLAY')
        else:
            op = row.operator("llm.send_prompt", text="Generate & Execute", icon='PLAY')
        op.quick_prompt = ""
        
        # Clear button
        row.operator("llm.clear_prompt", text="", icon='X')
        
        # Quick action examples
        layout.separator()
        self._draw_quick_actions(layout)
        
        layout.separator()
        row = layout.row(align=True)
        row.operator("llm.open_response", text="Generated Code", icon='TEXT')
        row.menu("LLM_MT_response_actions", text="", icon='DOWNARROW_HLT')

        layout.separator()
        layout.operator("llm.show_help", text="Help & Examples", icon='HELP')


    def _draw_quick_actions(self, layout):
        row = layout.row(align=True)
        row.menu("LLM_MT_quick_actions", text="Quick Actions", icon='DOWNARROW_HLT')
        row.operator("llm.edit_prompt", text="", icon='ADD')
        row.menu("LLM_MT_remove_quick_action", text="", icon='REMOVE')


class LLM_MT_ResponseActions(Menu):
    bl_label = "Response Actions"
    bl_idname = "LLM_MT_response_actions"

    def draw(self, context):
        scene = context.scene
        if scene.llm_response:
            if scene.llm_show_code:
                self.layout.operator("llm.execute_code", text="Execute", icon='PLAY')
            op = self.layout.operator("llm.copy_code", text="Copy", icon='COPYDOWN')
            op.for_chat = False
            op = self.layout.operator("llm.copy_code", text="Copy for Chat", icon='COPYDOWN')
            op.for_chat = True
            self.layout.operator("llm.clear_response", text="Clear", icon='X')
        else:
            self.layout.label(text="No code generated yet", icon='INFO')


def draw_response_save(self, context):
    text = context.space_data.text
    if text is not None and text.get(operators.RESPONSE_TEXT_TAG, False):
        row = self.layout.row(align=True)
        row.operator_context = 'INVOKE_DEFAULT'
        row.operator("text.save_as", text="Save Code As", icon='FILE_TICK')


class LLM_OT_EditPrompt(Operator):
    """Edit the prompt in a larger window"""
    bl_idname = "llm.edit_prompt"
    bl_label = "Expanded Prompt"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        context.scene.llm_prompt_draft = context.scene.llm_prompt
        context.scene.llm_quick_action_key_draft = context.scene.llm_quick_action_key
        if bpy.app.version >= (4, 5, 0):
            return context.window_manager.invoke_props_dialog(
                self, width=700, confirm_text="Close"
            )
        return context.window_manager.invoke_props_dialog(self, width=700)

    def execute(self, context):
        context.scene.llm_prompt = context.scene.llm_prompt_draft
        context.scene.llm_quick_action_key = context.scene.llm_quick_action_key_draft
        return {'FINISHED'}

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        row = layout.row()
        row.alignment = 'LEFT'
        row.operator_context = 'INVOKE_DEFAULT'
        row.operator("llm.new_expanded_prompt", text="New", icon='ADD')
        row.operator("llm.remove_expanded_quick_action", text="Delete", icon='TRASH')
        layout.prop(scene, "llm_quick_action_key_draft", text="Quick Action Key")
        layout.label(text="Prompt")
        if hasattr(layout, "textbox"):
            layout.textbox(scene, "llm_prompt_draft", text="", initial_visible_lines=12)
        else:
            layout.prop(scene, "llm_prompt_draft", text="Prompt")
            layout.label(text="Multiline editing requires Blender 5.2 or newer", icon='INFO')
        layout.prop(scene, "llm_show_code", text="Preview Code Before Execution")
        row = layout.row(align=True)
        row.operator("llm.save_expanded_prompt_as_quick_action", icon='ADD')
        label = "Generate Code" if scene.llm_show_code else "Generate & Execute"
        row.operator("llm.send_expanded_prompt", text=label, icon='PLAY')
        if hasattr(row, "template_popup_confirm"):
            row.operator_context = 'EXEC_DEFAULT'
            row.template_popup_confirm(
                self.bl_idname, text="Close", cancel_text="Cancel", icon='CHECKMARK'
            )


# ============================================================================
# Help dialog
# ============================================================================

class LLM_MT_APIProvider(Menu):
    bl_label = "API Provider"
    bl_idname = "LLM_MT_api_provider"

    def draw(self, context):
        try:
            selected = operators.api_provider(context)
        except settings.SettingsError as error:
            self.layout.label(text=str(error), icon='ERROR')
            return
        for provider, label in settings.PROVIDERS.items():
            icon = 'RADIOBUT_ON' if selected == provider else 'RADIOBUT_OFF'
            op = self.layout.operator("llm.set_provider", text=label, icon=icon)
            op.provider = provider


class LLM_MT_QuickActions(Menu):
    bl_label = "Quick Actions"
    bl_idname = "LLM_MT_quick_actions"

    def draw(self, context):
        try:
            actions = operators.quick_actions(context)
        except settings.SettingsError as error:
            self.layout.label(text=str(error), icon='ERROR')
            return
        if not actions:
            self.layout.label(text="No quick actions")
        for key in actions:
            op = self.layout.operator("llm.load_quick_action", text=key)
            op.key = key


class LLM_MT_RemoveQuickAction(Menu):
    bl_label = "Remove Quick Action"
    bl_idname = "LLM_MT_remove_quick_action"

    def draw(self, context):
        try:
            actions = operators.quick_actions(context)
        except settings.SettingsError as error:
            self.layout.label(text=str(error), icon='ERROR')
            return
        if not actions:
            self.layout.label(text="No quick actions")
        for key in actions:
            op = self.layout.operator("llm.remove_quick_action", text=key)
            op.key = key


class LLM_OT_ShowHelp(Operator):
    """Show help, examples, and environment-variable configuration"""
    bl_idname = "llm.show_help"
    bl_label = "Help & Examples"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=900)

    def execute(self, context):
        return {'FINISHED'}

    def draw(self, context):
        layout = self.layout
        columns = layout.row(align=True)
        settings_column = columns.column()
        help_column = columns.column()
        safety = columns.column()

        box = settings_column.box()
        box.label(text="Alternative: Environment Variables", icon='SETTINGS')

        try:
            provider = operators.api_provider(context)
        except settings.SettingsError as error:
            box.label(text=str(error), icon='ERROR')
            provider = None
        col = box.column(align=True)
        if provider == 'OPENAI':
            col.label(text="Required: OPENAI_API_KEY")
            col.label(text="Optional: OPENAI_MODEL")
        elif provider == 'ANTHROPIC':
            col.label(text="Required: ANTHROPIC_API_KEY")
            col.label(text="Optional: ANTHROPIC_MODEL")
        elif provider == 'GEMINI':
            col.label(text="Required: GEMINI_API_KEY")
            col.label(text="Optional: GEMINI_MODEL")
        elif provider == 'CUSTOM':
            col.label(text="Required: CUSTOM_API_KEY")
            col.label(text="Required: CUSTOM_API_ENDPOINT")
            col.label(text="Optional: CUSTOM_MODEL")

        box.separator()
        col = box.column(align=True)
        col.label(text="Other variables:")
        col.label(text="LLM_TEMPERATURE (0.0-1.0)")
        col.label(text="LLM_MAX_TOKENS (int)")
        col.label(text="LLM_TIMEOUT (seconds)")
        col.label(text="LLM_DEBUG (true/false)")
        box.label(text="Also configurable in Preferences")
        box.label(text="Restart Blender after setting", icon='ERROR')
        box.label(text="environment variables")

        box = help_column.box()
        box.label(text="Usage Tips:", icon='HELP')
        
        col = box.column(align=True)
        col.label(text="Use natural language commands")
        col.label(text="Be specific about properties")
        col.label(text="Enable 'Preview Code' for safety")
        col.label(text="Check console for errors")
        
        # Example prompts
        box = help_column.box()
        box.label(text="Example Prompts:", icon='COMMUNITY')
        
        examples = [
            "Create a red sphere",
            "Add a subdivision modifier",
            "Delete all cubes",
            "Scale selected object by 2",
            "Create camera at (0,0,10)",
            "Add sun light at 45 degrees",
            "Create material with emission",
            "Duplicate selected 5 times",
        ]
        
        col = box.column(align=True)
        for example in examples:
            col.label(text=example)
        
        # Safety notes
        box = safety.box()
        box.label(text="Safety Notes:", icon='ERROR')
        
        col = box.column(align=True)
        col.label(text="AI-generated code is validated")
        col.label(text="File/network access blocked")
        col.label(text="Only Blender operations allowed")
        col.label(text="Review code in preview mode")
        col.label(text="Save your work before use")


# ============================================================================
# Registration
# ============================================================================

classes = (
    LLM_MT_APIProvider,
    LLM_MT_QuickActions,
    LLM_MT_RemoveQuickAction,
    LLM_MT_ResponseActions,
    LLM_OT_EditPrompt,
    LLM_OT_ShowHelp,
    LLM_PT_MainPanel,
)


def register():
    """Register all panel classes"""
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.TEXT_HT_header.append(draw_response_save)


def unregister():
    """Unregister all panel classes"""
    bpy.types.TEXT_HT_header.remove(draw_response_save)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
