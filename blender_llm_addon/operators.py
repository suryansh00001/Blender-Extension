"""
Operators for Blender LLM Assistant.
Network requests run in a worker; Blender operations stay on the main thread.
Author: Suryansh (https://github.com/suryansh00001)
"""

import re
import threading
import traceback
from queue import Empty, Queue

import bpy
from bpy.props import BoolProperty, StringProperty
from bpy.types import Operator
from . import llm_client, executor, config, settings


_active_operator = None
RESPONSE_TEXT_TAG = "llm_generated_response"

DEFAULT_QUICK_ACTIONS = (
    "Create a blue cube at origin",
    "Add camera looking at origin",
)


def _quick_action_preferences(context):
    addon = context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def quick_actions(context):
    saved = settings.get_quick_actions()
    if saved is not None:
        return saved
    prefs = _quick_action_preferences(context)
    if prefs is None or not prefs.quick_actions_initialized:
        return settings.legacy_quick_actions(DEFAULT_QUICK_ACTIONS)
    return settings.legacy_quick_actions(action.prompt for action in prefs.quick_actions)


def api_provider(context):
    return settings.get_provider() or context.scene.llm_api_provider


class LLM_OT_SetProvider(Operator):
    """Select and save the API provider"""
    bl_idname = "llm.set_provider"
    bl_label = "Select API Provider"
    bl_options = {'INTERNAL'}

    provider: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        try:
            settings.save_provider(self.provider)
        except settings.SettingsError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        context.scene.llm_api_provider = self.provider
        self.report({'INFO'}, f"API provider set to {settings.PROVIDERS[self.provider]}")
        return {'FINISHED'}


def _save_quick_action(operator, context, key, prompt):
    prefs = _quick_action_preferences(context)
    if prefs is None:
        operator.report({'ERROR'}, "Enable the addon to save quick actions")
        return {'CANCELLED'}
    key = key.strip()
    if not key:
        operator.report({'WARNING'}, "Enter a key for the quick action")
        return {'CANCELLED'}
    if "\n" in key or "\r" in key or len(key) > settings.MAX_QUICK_ACTION_KEY_LENGTH:
        operator.report({'WARNING'}, "Quick action keys must be a single line of at most 80 characters")
        return {'CANCELLED'}
    prompt = prompt.strip()
    if not prompt:
        operator.report({'WARNING'}, "Enter a prompt for the quick action")
        return {'CANCELLED'}
    try:
        actions = quick_actions(context)
        if actions.get(key) == prompt:
            operator.report({'INFO'}, "Quick action is unchanged")
            return {'FINISHED'}
        updated = key in actions
        actions[key] = prompt
        settings.save_quick_actions(actions)
    except settings.SettingsError as error:
        operator.report({'ERROR'}, str(error))
        return {'CANCELLED'}
    operator.report({'INFO'}, "Quick action updated" if updated else "Quick action added")
    return {'FINISHED'}


class LLM_OT_SavePromptAsQuickAction(Operator):
    """Save the current prompt as a quick action"""
    bl_idname = "llm.save_prompt_as_quick_action"
    bl_label = "Save Prompt as Quick Action"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        return _save_quick_action(
            self, context, context.scene.llm_quick_action_key, context.scene.llm_prompt
        )


class LLM_OT_SaveExpandedPromptAsQuickAction(Operator):
    """Save the expanded prompt as a quick action"""
    bl_idname = "llm.save_expanded_prompt_as_quick_action"
    bl_label = "Save Prompt as Quick Action"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        scene = context.scene
        result = _save_quick_action(
            self, context, scene.llm_quick_action_key_draft, scene.llm_prompt_draft
        )
        if result == {'FINISHED'}:
            scene.llm_quick_action_key = scene.llm_quick_action_key_draft
            scene.llm_prompt = scene.llm_prompt_draft
        return result


class LLM_OT_LoadQuickAction(Operator):
    """Load a quick action into the prompt for editing"""
    bl_idname = "llm.load_quick_action"
    bl_label = "Load Quick Action"
    bl_options = {'INTERNAL'}

    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        try:
            actions = quick_actions(context)
        except settings.SettingsError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        if self.key not in actions:
            self.report({'WARNING'}, "Quick action no longer exists")
            return {'CANCELLED'}
        context.scene.llm_quick_action_key = self.key
        context.scene.llm_prompt = actions[self.key]
        self.report({'INFO'}, "Quick action loaded into prompt")
        return {'FINISHED'}


def _remove_quick_action(operator, context, key):
    if _quick_action_preferences(context) is None:
        operator.report({'ERROR'}, "Enable the addon to save quick actions")
        return {'CANCELLED'}
    try:
        actions = quick_actions(context)
        if key not in actions:
            operator.report({'WARNING'}, "Quick action no longer exists")
            return {'CANCELLED'}
        del actions[key]
        settings.save_quick_actions(actions)
    except settings.SettingsError as error:
        operator.report({'ERROR'}, str(error))
        return {'CANCELLED'}
    operator.report({'INFO'}, "Quick action removed")
    return {'FINISHED'}


class LLM_OT_RemoveQuickAction(Operator):
    """Remove a saved quick action"""
    bl_idname = "llm.remove_quick_action"
    bl_label = "Remove Quick Action"
    bl_options = {'INTERNAL'}

    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        return _remove_quick_action(self, context, self.key)


class LLM_OT_RemoveExpandedQuickAction(Operator):
    """Delete the Quick Action identified by the expanded editor's key"""
    bl_idname = "llm.remove_expanded_quick_action"
    bl_label = "Delete Quick Action"
    bl_options = {'INTERNAL'}

    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        self.key = context.scene.llm_quick_action_key_draft.strip()
        if not self.key:
            self.report({'WARNING'}, "Enter a quick action key to delete")
            return {'CANCELLED'}
        if _quick_action_preferences(context) is None:
            self.report({'ERROR'}, "Enable the addon to save quick actions")
            return {'CANCELLED'}
        try:
            if self.key not in quick_actions(context):
                self.report({'WARNING'}, "Quick action does not exist")
                return {'CANCELLED'}
        except settings.SettingsError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        if bpy.app.version >= (4, 5, 0):
            return context.window_manager.invoke_props_dialog(
                self, width=500, confirm_text="Delete"
            )
        return context.window_manager.invoke_props_dialog(self, width=500)

    def draw(self, context):
        self.layout.label(text="Delete this saved Quick Action?", icon='ERROR')
        self.layout.label(text=self.key)

    def execute(self, context):
        return _remove_quick_action(self, context, self.key)


def _generate_code(results, prompt, provider, api_config):
    """Publish to a request-local queue without accessing Blender state."""
    try:
        code = llm_client.send_to_llm(
            user_prompt=prompt, api_provider=provider, api_config=api_config
        )
        if not isinstance(code, str) or not code.strip():
            raise llm_client.LLMAPIError("LLM returned empty code")
        results.put((code, None))
    except llm_client.LLMAPIError as error:
        results.put((None, str(error)))
    except Exception as error:
        traceback.print_exc()
        results.put((None, str(error)))


def _execute_code(operator, context, code):
    try:
        executor.execute_code(code, context)
        operator.report({'INFO'}, "Code executed successfully")
        return {'FINISHED'}
    except executor.CodeValidationError as error:
        operator.report({'ERROR'}, f"Code Validation Failed: {error}")
    except executor.CodeExecutionError as error:
        operator.report({'ERROR'}, f"Execution Error: {error}")
    except Exception as error:
        traceback.print_exc()
        operator.report({'ERROR'}, f"Unexpected error: {error}")
    return {'CANCELLED'}


class LLM_OT_SendPrompt(Operator):
    """Generate code without consuming viewport navigation events"""
    bl_idname = "llm.send_prompt"
    bl_label = "Generate & Execute"
    bl_description = "Generate code in the background; Escape discards the request"
    bl_options = {'REGISTER', 'UNDO'}

    quick_prompt: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    _timer = None

    def cancel(self, context):
        global _active_operator
        if self._timer is not None:
            self._window_manager.event_timer_remove(self._timer)
            self._timer = None
        if _active_operator is self:
            _active_operator = None

    def modal(self, context, event):
        if event.type == 'ESC' and event.value == 'PRESS':
            self.cancel(context)
            self.report({'INFO'}, "Request cancelled; any late response will be ignored")
            return {'CANCELLED'}

        # RUNNING_MODAL alone consumes mouse/keyboard events, blocking navigation.
        if event.type != 'TIMER':
            return {'PASS_THROUGH'}

        try:
            code, error = self._results.get_nowait()
        except Empty:
            return {'PASS_THROUGH'}

        try:
            if error is not None:
                self.report({'ERROR'}, f"LLM Error: {error}")
                return {'CANCELLED'}

            if context.scene != self._scene:
                self.report({'ERROR'}, "Scene changed; generated code was not executed")
                return {'CANCELLED'}

            self._scene.llm_response = code
            if self._show_code:
                self.report({'INFO'}, "Code generated. Review it and click Execute Code.")
                return {'FINISHED'}

            return _execute_code(self, context, code)
        except Exception as error:
            traceback.print_exc()
            self.report({'ERROR'}, f"Unexpected error: {error}")
            return {'CANCELLED'}
        finally:
            self.cancel(context)

    def execute(self, context):
        global _active_operator
        if _active_operator is not None:
            self.report({'WARNING'}, "A request is already running; Escape cancels it")
            return {'CANCELLED'}

        scene = context.scene
        prompt = (self.quick_prompt or scene.llm_prompt).strip()
        if not prompt:
            self.report({'WARNING'}, "Please enter a prompt")
            return {'CANCELLED'}
        if context.window is None:
            self.report({'ERROR'}, "Run this operator from a Blender window")
            return {'CANCELLED'}

        try:
            provider = api_provider(context)
            if not config.is_api_configured(provider):
                self.report({'ERROR'}, "API key not configured. Check the system console.")
                config.print_config_instructions(provider)
                return {'CANCELLED'}

            # Preferences are Blender data: snapshot them before starting the worker.
            api_config = config.get_config_dict(provider)
            if api_config.get('debug', False):
                print(f"[DEBUG] Request provider: {provider}; "
                      f"connect/read timeout: {api_config['timeout']} seconds")
            self._scene = scene
            self._show_code = scene.llm_show_code
            self._results = Queue()
            self._window_manager = context.window_manager
            self._timer = self._window_manager.event_timer_add(
                0.1, window=context.window
            )
            self._window_manager.modal_handler_add(self)
            _active_operator = self
            threading.Thread(
                target=_generate_code,
                args=(self._results, prompt, provider, api_config),
                daemon=True,
            ).start()
        except settings.SettingsError as error:
            self.cancel(context)
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        except Exception as error:
            self.cancel(context)
            traceback.print_exc()
            self.report({'ERROR'}, f"Could not start LLM request: {error}")
            return {'CANCELLED'}

        self.report({'INFO'}, "Waiting for LLM... Navigate normally; Escape cancels")
        return {'RUNNING_MODAL'}


class LLM_OT_SendExpandedPrompt(Operator):
    """Save the expanded prompt and start generation"""
    bl_idname = "llm.send_expanded_prompt"
    bl_label = "Generate & Execute"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        context.scene.llm_prompt = context.scene.llm_prompt_draft
        context.scene.llm_quick_action_key = context.scene.llm_quick_action_key_draft
        try:
            result = bpy.ops.llm.send_prompt('INVOKE_DEFAULT')
        except RuntimeError as error:
            self.report({'ERROR'}, f"Could not start LLM request: {error}")
            return {'CANCELLED'}
        if 'RUNNING_MODAL' in result or 'FINISHED' in result:
            return {'FINISHED'}
        return result


class LLM_OT_ExecuteCode(Operator):
    """Validate and execute the code shown in the preview"""
    bl_idname = "llm.execute_code"
    bl_label = "Execute Code"
    bl_description = "Execute the generated code shown in the response box"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if _active_operator is not None:
            self.report({'WARNING'}, "Wait for the current request or cancel it first")
            return {'CANCELLED'}
        code = context.scene.llm_response.strip()
        if not code:
            self.report({'WARNING'}, "No code to execute. Generate code first.")
            return {'CANCELLED'}
        return _execute_code(self, context, code)


class LLM_OT_ClearPrompt(Operator):
    bl_idname = "llm.clear_prompt"
    bl_label = "New Prompt"
    bl_description = "Clear the prompt and quick action key"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        context.scene.llm_prompt = ""
        context.scene.llm_quick_action_key = ""
        return {'FINISHED'}


class LLM_OT_NewExpandedPrompt(Operator):
    """Clear the expanded prompt and quick action key drafts"""
    bl_idname = "llm.new_expanded_prompt"
    bl_label = "New"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        context.scene.llm_prompt_draft = ""
        context.scene.llm_quick_action_key_draft = ""
        return {'FINISHED'}


class LLM_OT_ClearResponse(Operator):
    bl_idname = "llm.clear_response"
    bl_label = "Clear Code"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        context.scene.llm_response = ""
        return {'FINISHED'}


class LLM_OT_CopyCode(Operator):
    bl_idname = "llm.copy_code"
    bl_label = "Copy Code"
    bl_description = "Copy code as plain text or as a Markdown code block"
    bl_options = {'INTERNAL'}

    for_chat: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        code = context.scene.llm_response
        if not code:
            self.report({'WARNING'}, "No code to copy")
            return {'CANCELLED'}
        if self.for_chat:
            longest = max((len(match.group()) for match in re.finditer(r"`+", code)), default=0)
            fence = "`" * max(3, longest + 1)
            separator = "" if code.endswith("\n") else "\n"
            code = f"{fence}python\n{code}{separator}{fence}"
        context.window_manager.clipboard = code
        self.report({'INFO'}, "Code copied for chat" if self.for_chat else "Code copied to clipboard")
        return {'FINISHED'}


class LLM_OT_OpenResponse(Operator):
    """Open a copy of the latest response in a separate Text Editor window"""
    bl_idname = "llm.open_response"
    bl_label = "Open Full Response"
    bl_description = "Open a copy of the latest response in a separate Text Editor window"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        code = context.scene.llm_response
        if not code:
            self.report({'WARNING'}, "No response to open")
            return {'CANCELLED'}
        if context.area is None or context.window is None:
            self.report({'ERROR'}, "Open the response from a Blender window")
            return {'CANCELLED'}

        original_screen = context.window.screen
        windows_before = list(context.window_manager.windows)
        try:
            result = bpy.ops.wm.window_new('INVOKE_DEFAULT')
        except RuntimeError as error:
            self.report({'ERROR'}, f"Could not open response window: {error}")
            return {'CANCELLED'}
        new_windows = [window for window in context.window_manager.windows
                       if window not in windows_before]
        if 'FINISHED' not in result or len(new_windows) != 1:
            self.report({'ERROR'}, "Could not open a separate response window")
            return {'CANCELLED'}
        screen = new_windows[0].screen
        if screen is None or screen == original_screen or not screen.areas:
            self.report({'ERROR'}, "Could not find a separate editor for the response")
            return {'CANCELLED'}

        text = bpy.data.texts.new("LLM Response.py")
        text[RESPONSE_TEXT_TAG] = True
        text.write(code)
        text.cursor_set(0, character=0)
        area = screen.areas[0]
        area.type = 'TEXT_EDITOR'
        area.spaces.active.text = text
        area.spaces.active.top = 0
        return {'FINISHED'}


class LLM_OT_TestConfig(Operator):
    bl_idname = "llm.test_config"
    bl_label = "Test Configuration"

    def execute(self, context):
        try:
            provider = api_provider(context)
        except settings.SettingsError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        if not config.is_api_configured(provider):
            self.report({'ERROR'}, f"{provider} API is not configured; check the console")
            config.print_config_instructions(provider)
            return {'CANCELLED'}
        try:
            request_settings = config.get_config_dict(provider)
        except ValueError as error:
            self.report({'ERROR'}, f"Invalid configuration: {error}")
            return {'CANCELLED'}
        debug = "on" if request_settings['debug'] else "off"
        message = (f"{provider} configured; timeout {request_settings['timeout']}s; "
                   f"debug {debug}; no request sent")
        if request_settings['debug']:
            print(f"[DEBUG] {message}")
        self.report({'INFO'}, message)
        return {'FINISHED'}


classes = (
    LLM_OT_SetProvider,
    LLM_OT_SavePromptAsQuickAction,
    LLM_OT_SaveExpandedPromptAsQuickAction,
    LLM_OT_LoadQuickAction,
    LLM_OT_RemoveQuickAction,
    LLM_OT_RemoveExpandedQuickAction,
    LLM_OT_SendPrompt,
    LLM_OT_SendExpandedPrompt,
    LLM_OT_ExecuteCode,
    LLM_OT_ClearPrompt,
    LLM_OT_NewExpandedPrompt,
    LLM_OT_ClearResponse,
    LLM_OT_CopyCode,
    LLM_OT_OpenResponse,
    LLM_OT_TestConfig,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    if _active_operator is not None:
        _active_operator.cancel(bpy.context)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
