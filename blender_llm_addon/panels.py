"""
UI Panels for Blender LLM Assistant
Provides user interface in the 3D View sidebar.
Author: Suryansh (https://github.com/suryansh00001)"""

import bpy
from bpy.types import Operator, Panel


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
        box.prop(scene, "llm_api_provider", text="Provider")
                # Test config button
        row = box.row()
        row.operator("llm.test_config", text="Test Configuration", icon='INFO')
        row.operator("screen.userpref_show", text="Preferences", icon='PREFERENCES')
                # Show code toggle
        box.prop(scene, "llm_show_code", text="Preview Code Before Execution")
        
        # Prompt Input Section
        layout.separator()
        layout.label(text="Enter Your Command:", icon='TOOL_SETTINGS')
        
        # Multi-line text input for prompt
        box = layout.box()
        box.scale_y = 0.8
        col = box.column(align=True)
        
        # Split the text area into multiple rows for better display
        split = col.split(factor=1.0, align=True)
        split.prop(scene, "llm_prompt", text="")
        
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
        
        # Generated code remains visible even when automatically executed.
        layout.separator()
        self._draw_code_preview(layout, scene)

        layout.separator()
        layout.operator("llm.show_help", text="Help & Examples", icon='HELP')


    def _draw_quick_actions(self, layout):
        """Draw quick action examples"""
        box = layout.box()
        box.label(text="Quick Actions:")
        
        col = box.column(align=True)
        col.scale_y = 0.9
        
        examples = [
            "Create a blue cube at origin",
            "Delete all objects",
            "Add camera looking at origin",
        ]
        
        for example in examples:
            row = col.row(align=True)
            if example == "Delete all objects":
                row.operator("llm.delete_all_objects", text=example, icon='DOT')
            else:
                op = row.operator("llm.send_prompt", text=example, icon='DOT')
                op.quick_prompt = example


    def _draw_code_preview(self, layout, scene):
        """Draw generated code preview section"""
        box = layout.box()
        row = box.row()
        row.label(text="Generated Code:", icon='TEXT')
        
        if scene.llm_response:
            # Show code preview (first few lines)
            code_lines = scene.llm_response.split('\n')
            preview_lines = min(5, len(code_lines))
            
            col = box.column(align=True)
            for i in range(preview_lines):
                if i < len(code_lines):
                    # Truncate long lines
                    line = code_lines[i]
                    if len(line) > 40:
                        line = line[:37] + "..."
                    col.label(text=line)
            
            if len(code_lines) > preview_lines:
                col.label(text=f"... ({len(code_lines) - preview_lines} more lines)")
            
            # Action buttons
            row = box.row(align=True)
            if scene.llm_show_code:
                row.operator("llm.execute_code", text="Execute", icon='PLAY')
            op = row.operator("llm.copy_code", text="Copy", icon='COPYDOWN')
            op.for_chat = False
            row.operator("llm.clear_response", text="Clear", icon='X')
            op = box.operator("llm.copy_code", text="Copy for Chat", icon='COPYDOWN')
            op.for_chat = True
            box.operator("llm.open_response", text="Open Full Response", icon='TEXT')
        else:
            box.label(text="No code generated yet", icon='INFO')


# ============================================================================
# Help dialog
# ============================================================================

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
        settings = columns.column()
        help_column = columns.column()
        safety = columns.column()

        box = settings.box()
        box.label(text="Alternative: Environment Variables", icon='SETTINGS')

        provider = context.scene.llm_api_provider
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

        box.separator()
        col = box.column(align=True)
        col.label(text="Other variables:")
        col.label(text="LLM_TEMPERATURE (0.0-1.0)")
        col.label(text="LLM_MAX_TOKENS (int)")
        col.label(text="LLM_TIMEOUT (seconds)")
        col.label(text="LLM_DEBUG (true/false)")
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
    LLM_OT_ShowHelp,
    LLM_PT_MainPanel,
)


def register():
    """Register all panel classes"""
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    """Unregister all panel classes"""
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
