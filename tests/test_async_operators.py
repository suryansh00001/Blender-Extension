import importlib.util
import json
import os
from pathlib import Path
from queue import Queue
import sys
import tempfile
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch


ADDON = Path(__file__).resolve().parents[1] / "blender_llm_addon"


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, ADDON / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class Operator:
    def __init__(self):
        self.quick_prompt = ""

    def report(self, level, message):
        self.reports = getattr(self, "reports", []) + [(level, message)]


class QuickActions(list):
    def add(self):
        action = SimpleNamespace(prompt="")
        self.append(action)
        return action

    def remove(self, index):
        del self[index]


class AsyncOperatorTests(unittest.TestCase):
    def setUp(self):
        self.main_thread = threading.get_ident()
        package = ModuleType("test_addon")
        package.__path__ = [str(ADDON)]
        bpy = ModuleType("bpy")
        bpy_types = ModuleType("bpy.types")
        bpy_props = ModuleType("bpy.props")
        bpy_props.BoolProperty = Mock()
        bpy_props.StringProperty = Mock()
        bpy_types.Operator = Operator
        bpy_types.Panel = type("Panel", (), {})
        bpy_types.Menu = type("Menu", (), {})
        self.bpy = bpy
        bpy.app = SimpleNamespace(version=(5, 3, 1))
        temp_config = tempfile.TemporaryDirectory(prefix="llm-addon-tests-")
        self.addCleanup(temp_config.cleanup)
        bpy.utils = SimpleNamespace(user_resource=Mock(return_value=temp_config.name))
        self.config = ModuleType("test_addon.config")
        self.config.is_api_configured = Mock(return_value=True)
        self.config.get_config_dict = Mock(return_value={"api_key": "test-key"})
        self.config.get_debug = Mock(return_value=False)
        self.config.print_config_instructions = Mock()
        self.client = ModuleType("test_addon.llm_client")
        self.client.LLMAPIError = type("LLMAPIError", (Exception,), {})
        self.client.send_to_llm = Mock(return_value="bpy.ops.mesh.primitive_cube_add()")
        self.executor = ModuleType("test_addon.executor")
        self.executor.CodeValidationError = type("CodeValidationError", (Exception,), {})
        self.executor.CodeExecutionError = type("CodeExecutionError", (Exception,), {})
        self.executor.execute_code = Mock()
        self.modules = patch.dict(sys.modules, {
            "bpy": bpy, "bpy.types": bpy_types, "bpy.props": bpy_props,
            "test_addon": package,
            "test_addon.config": self.config,
            "test_addon.llm_client": self.client,
            "test_addon.executor": self.executor,
        })
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.settings = load_module("test_addon.settings", "settings.py")
        self.ops = load_module("test_addon.operators", "operators.py")
        self.scene = SimpleNamespace(
            llm_prompt="Create a cube", llm_api_provider="OPENAI",
            llm_prompt_draft="", llm_quick_action_key="", llm_quick_action_key_draft="",
            llm_response="", llm_show_code=False,
        )
        self.wm = SimpleNamespace(
            event_timer_add=Mock(return_value=object()),
            event_timer_remove=Mock(), modal_handler_add=Mock(),
        )
        self.context = SimpleNamespace(
            scene=self.scene, window=object(), window_manager=self.wm,
            preferences=SimpleNamespace(
                addons={"test_addon": SimpleNamespace(preferences=SimpleNamespace(
                    quick_actions=QuickActions(), quick_actions_initialized=False,
                ))}, is_dirty=False,
            ),
        )
        self.timer_event = SimpleNamespace(type="TIMER", value="NOTHING")

    def start_request(self):
        operator = self.ops.LLM_OT_SendPrompt()
        self.assertEqual(operator.execute(self.context), {'RUNNING_MODAL'})
        return operator

    def wait_for_result(self, operator):
        result = operator._results.get(timeout=2)
        operator._results.put(result)

    def test_wait_passes_navigation_and_input_through(self):
        operator = self.ops.LLM_OT_SendPrompt()
        operator._results = Queue()
        for event_type in ("MIDDLEMOUSE", "MOUSEMOVE", "WHEELUPMOUSE", "A", "TIMER"):
            event = SimpleNamespace(type=event_type, value="PRESS")
            self.assertEqual(operator.modal(self.context, event), {'PASS_THROUGH'})

    def test_request_returns_while_network_is_waiting(self):
        started = threading.Event()
        release = threading.Event()
        done = threading.Event()

        def network(**kwargs):
            try:
                self.assertNotEqual(threading.get_ident(), self.main_thread)
                self.assertEqual(kwargs["api_config"], {"api_key": "test-key"})
                started.set()
                if not release.wait(2):
                    raise TimeoutError("Test did not release network worker")
                return "bpy.ops.mesh.primitive_cube_add()"
            finally:
                done.set()

        self.client.send_to_llm.side_effect = network
        operator = self.start_request()
        try:
            self.assertTrue(started.wait(2))
            self.assertFalse(done.is_set())
            self.assertEqual(operator.modal(self.context, self.timer_event), {'PASS_THROUGH'})
            self.config.get_config_dict.assert_called_once_with("OPENAI")
        finally:
            release.set()
            self.assertTrue(done.wait(2))
        self.wait_for_result(operator)
        self.executor.execute_code.side_effect = lambda *args: self.assertEqual(
            threading.get_ident(), self.main_thread
        )
        self.assertEqual(operator.modal(self.context, self.timer_event), {'FINISHED'})
        self.wm.event_timer_remove.assert_called_once()

    def test_consecutive_requests_have_independent_results(self):
        self.client.send_to_llm.side_effect = ["first_code = 1", "second_code = 2"]
        for expected in ("first_code = 1", "second_code = 2"):
            operator = self.start_request()
            self.wait_for_result(operator)
            self.assertEqual(operator.modal(self.context, self.timer_event), {'FINISHED'})
            self.executor.execute_code.assert_called_with(expected, self.context)
        self.assertEqual(self.wm.event_timer_remove.call_count, 2)

    def test_preview_then_manual_execution(self):
        self.scene.llm_show_code = True
        operator = self.start_request()
        self.wait_for_result(operator)
        self.assertEqual(operator.modal(self.context, self.timer_event), {'FINISHED'})
        self.executor.execute_code.assert_not_called()
        self.assertTrue(self.scene.llm_response)
        self.assertEqual(
            self.ops.LLM_OT_ExecuteCode().execute(self.context), {'FINISHED'}
        )
        self.executor.execute_code.assert_called_once_with(
            self.scene.llm_response, self.context
        )

    def test_open_response_creates_full_text_copy(self):
        self.scene.llm_response = "\n".join(f"line {i}: " + "x" * 150 for i in range(20))
        text = MagicMock()
        self.bpy.data = SimpleNamespace(texts=SimpleNamespace(new=Mock(return_value=text)))
        self.context.area = SimpleNamespace(
            type='VIEW_3D', spaces=SimpleNamespace(active=SimpleNamespace(text=None))
        )
        original_screen = SimpleNamespace(areas=[self.context.area], name="original")
        self.context.window = SimpleNamespace(screen=original_screen)
        new_area = SimpleNamespace(
            type='VIEW_3D', spaces=SimpleNamespace(active=SimpleNamespace(text=None))
        )
        new_window = SimpleNamespace(screen=SimpleNamespace(areas=[new_area], name="new"))
        self.wm.windows = [self.context.window]

        def open_window(*args):
            self.wm.windows.append(new_window)
            return {'FINISHED'}

        self.bpy.ops = SimpleNamespace(
            wm=SimpleNamespace(window_new=Mock(side_effect=open_window))
        )

        self.assertEqual(self.ops.LLM_OT_OpenResponse().execute(self.context), {'FINISHED'})
        self.bpy.data.texts.new.assert_called_once_with("LLM Response.py")
        text.__setitem__.assert_called_once_with("llm_generated_response", True)
        text.write.assert_called_once_with(self.scene.llm_response)
        text.cursor_set.assert_called_once_with(0, character=0)
        self.assertEqual(self.context.area.type, 'VIEW_3D')
        self.assertEqual(new_area.type, 'TEXT_EDITOR')
        self.assertIs(new_area.spaces.active.text, text)
        self.assertEqual(new_area.spaces.active.top, 0)

    def test_save_button_appears_only_for_generated_response_text(self):
        panels = load_module("test_addon.panels", "panels.py")
        header = SimpleNamespace(layout=Mock())
        self.context.space_data = SimpleNamespace(text={self.ops.RESPONSE_TEXT_TAG: True})
        panels.draw_response_save(header, self.context)
        row = header.layout.row.return_value
        self.assertEqual(row.operator_context, 'INVOKE_DEFAULT')
        row.operator.assert_called_once_with("text.save_as", text="Save Code As", icon='FILE_TICK')
        for text in (None, {}, {self.ops.RESPONSE_TEXT_TAG: False}):
            header.layout.reset_mock()
            self.context.space_data.text = text
            panels.draw_response_save(header, self.context)
            header.layout.row.assert_not_called()

    def test_open_response_handles_window_creation_failure(self):
        self.scene.llm_response = "code"
        self.context.area = SimpleNamespace(type='VIEW_3D')
        self.context.window = SimpleNamespace(screen=SimpleNamespace(areas=[self.context.area]))
        self.wm.windows = [self.context.window]
        self.bpy.data = SimpleNamespace(texts=SimpleNamespace(new=Mock()))
        self.bpy.ops = SimpleNamespace(
            wm=SimpleNamespace(window_new=Mock(return_value={'CANCELLED'}))
        )

        operator = self.ops.LLM_OT_OpenResponse()
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        self.assertEqual(operator.reports[-1][0], {'ERROR'})
        self.assertEqual(self.context.area.type, 'VIEW_3D')
        self.bpy.data.texts.new.assert_not_called()

    def test_open_response_does_not_change_shared_screen(self):
        self.scene.llm_response = "code"
        self.context.area = SimpleNamespace(type='VIEW_3D')
        screen = SimpleNamespace(areas=[self.context.area])
        self.context.window = SimpleNamespace(screen=screen, name="original")
        self.wm.windows = [self.context.window]
        self.bpy.data = SimpleNamespace(texts=SimpleNamespace(new=Mock()))

        def open_window(*args):
            self.wm.windows.append(SimpleNamespace(screen=screen, name="new"))
            return {'FINISHED'}

        self.bpy.ops = SimpleNamespace(
            wm=SimpleNamespace(window_new=Mock(side_effect=open_window))
        )
        operator = self.ops.LLM_OT_OpenResponse()
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        self.assertEqual(operator.reports[-1][0], {'ERROR'})
        self.assertEqual(self.context.area.type, 'VIEW_3D')
        self.bpy.data.texts.new.assert_not_called()

    def test_open_response_rejects_empty_response_or_missing_area(self):
        operator = self.ops.LLM_OT_OpenResponse()
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        self.assertIn("No response", operator.reports[-1][1])
        self.scene.llm_response = "code"
        self.context.area = None
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        self.assertEqual(operator.reports[-1][0], {'ERROR'})

    def test_copy_code_preserves_comments_and_indentation(self):
        code = "import bpy\n\n# Comment\nif True:\n    print('hello')\n"
        self.scene.llm_response = code
        operator = self.ops.LLM_OT_CopyCode()
        operator.for_chat = False
        self.assertEqual(operator.execute(self.context), {'FINISHED'})
        self.assertEqual(self.wm.clipboard, code)

    def test_copy_for_chat_fences_code_and_preserves_backticks(self):
        for code, expected in (
            ("# Comment\nvalue = 1\n", "```python\n# Comment\nvalue = 1\n```"),
            ("# Comment\nvalue = '```'\n    # Indented comment",
             "````python\n# Comment\nvalue = '```'\n    # Indented comment\n````"),
        ):
            with self.subTest(code=code):
                self.scene.llm_response = code
                operator = self.ops.LLM_OT_CopyCode()
                operator.for_chat = True
                self.assertEqual(operator.execute(self.context), {'FINISHED'})
                self.assertEqual(self.wm.clipboard, expected)

    def test_copy_for_chat_rejects_empty_response(self):
        operator = self.ops.LLM_OT_CopyCode()
        operator.for_chat = True
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        self.assertIn("No code", operator.reports[-1][1])

    def test_response_copy_buttons_select_separate_formats(self):
        panels = load_module("test_addon.panels", "panels.py")
        layout = Mock()
        layout.box.return_value = layout
        layout.column.return_value = layout
        layout.row.return_value = layout
        buttons = []

        def add_operator(operator_id, **kwargs):
            button = SimpleNamespace()
            buttons.append((operator_id, kwargs["text"], button))
            return button

        layout.operator.side_effect = add_operator
        self.scene.llm_response = "# Comment\ncode"
        menu = panels.LLM_MT_ResponseActions()
        menu.layout = layout
        menu.draw(self.context)
        copies = [(label, button.for_chat) for operator_id, label, button in buttons
                  if operator_id == "llm.copy_code"]
        self.assertEqual(copies, [("Copy", False), ("Copy for Chat", True)])

    def test_response_controls_are_visible_in_both_modes(self):
        panels = load_module("test_addon.panels", "panels.py")
        for preview in (False, True):
            self.scene.llm_show_code = preview
            self.scene.llm_response = "code"
            layout = Mock()
            layout.box.return_value = layout
            layout.row.return_value = layout
            layout.column.return_value = layout
            layout.split.return_value = layout
            panel = panels.LLM_PT_MainPanel()
            panel.layout = layout
            panel.draw(self.context)
            operators = [call.args[0] for call in layout.operator.call_args_list]
            self.assertIn("llm.open_response", operators)
            self.assertIn("llm.send_prompt", operators)
            self.assertNotIn("llm.execute_code", operators)
            menus = [call.args[0] for call in layout.menu.call_args_list]
            self.assertIn("LLM_MT_response_actions", menus)

            layout.reset_mock()
            menu = panels.LLM_MT_ResponseActions()
            menu.layout = layout
            menu.draw(self.context)
            operators = [call.args[0] for call in layout.operator.call_args_list]
            self.assertIn("llm.clear_response", operators)
            self.assertEqual("llm.execute_code" in operators, preview)

    def test_prompt_area_has_multiline_input_expand_and_preview_toggle(self):
        panels = load_module("test_addon.panels", "panels.py")
        layout = Mock()
        header = Mock()
        header.row.return_value = header
        configuration = Mock()
        configuration.row.return_value = configuration
        layout.box.side_effect = [header, configuration]
        layout.row.return_value = layout
        panel = panels.LLM_PT_MainPanel()
        panel.layout = layout
        panel.draw(self.context)
        layout.label.assert_any_call(text="Prompt", icon='TOOL_SETTINGS')
        layout.textbox.assert_called_once_with(
            self.scene, "llm_prompt", text="", initial_visible_lines=4
        )
        layout.column.assert_called_once_with(align=True)
        self.assertEqual(layout.column.return_value.operator.call_args_list, [
            call("llm.edit_prompt", text="", icon='FULLSCREEN_ENTER'),
            call("llm.clear_prompt", text="", icon='ADD'),
        ])
        layout.prop.assert_any_call(self.scene, "llm_show_code", text="Preview Code Before Execution")
        self.assertNotIn(
            "llm_quick_action_key", [call.args[1] for call in layout.prop.call_args_list]
        )
        self.assertNotIn(
            "llm.save_prompt_as_quick_action",
            [call.args[0] for call in layout.operator.call_args_list],
        )
        self.assertNotIn("llm_show_code", [call.args[1] for call in configuration.prop.call_args_list])

    def test_expanded_prompt_draft_can_be_saved_or_discarded(self):
        panels = load_module("test_addon.panels", "panels.py")
        self.scene.llm_prompt = "first line\nsecond line"
        self.scene.llm_quick_action_key = "Original key"
        self.wm.invoke_props_dialog = Mock(return_value={'RUNNING_MODAL'})
        editor = panels.LLM_OT_EditPrompt()
        self.assertEqual(editor.invoke(self.context, None), {'RUNNING_MODAL'})
        self.wm.invoke_props_dialog.assert_called_once_with(
            editor, width=700, confirm_text="Close"
        )
        self.assertEqual(self.scene.llm_prompt_draft, self.scene.llm_prompt)
        self.assertEqual(self.scene.llm_quick_action_key_draft, "Original key")
        self.scene.llm_prompt_draft = "edited\n" + "x" * 1500
        self.scene.llm_quick_action_key_draft = "Edited key"
        self.assertEqual(self.scene.llm_prompt, "first line\nsecond line")
        self.assertEqual(self.scene.llm_quick_action_key, "Original key")
        self.assertEqual(editor.execute(self.context), {'FINISHED'})
        self.assertEqual(self.scene.llm_prompt, self.scene.llm_prompt_draft)
        self.assertEqual(self.scene.llm_quick_action_key, "Edited key")

        for preview, label in ((False, "Generate & Execute"), (True, "Generate Code")):
            self.scene.llm_show_code = preview
            editor.layout = Mock()
            new_row = Mock()
            row = Mock()
            editor.layout.row.side_effect = [new_row, row]
            editor.draw(self.context)
            self.assertEqual(editor.layout.method_calls[0], call.row())
            self.assertEqual(new_row.alignment, 'LEFT')
            self.assertEqual(new_row.operator_context, 'INVOKE_DEFAULT')
            self.assertEqual(new_row.operator.call_args_list, [
                call("llm.new_expanded_prompt", text="New", icon='ADD'),
                call("llm.remove_expanded_quick_action", text="Delete", icon='TRASH'),
            ])
            editor.layout.textbox.assert_called_once_with(
                self.scene, "llm_prompt_draft", text="", initial_visible_lines=12
            )
            editor.layout.prop.assert_any_call(
                self.scene, "llm_quick_action_key_draft", text="Quick Action Key"
            )
            self.assertEqual(editor.layout.row.call_args_list, [call(), call(align=True)])
            row.operator.assert_any_call("llm.send_expanded_prompt", text=label, icon='PLAY')
            row.operator.assert_any_call("llm.save_expanded_prompt_as_quick_action", icon='ADD')
            row.template_popup_confirm.assert_called_once_with(
                "llm.edit_prompt", text="Close", cancel_text="Cancel", icon='CHECKMARK'
            )
            self.assertEqual(row.operator_context, 'EXEC_DEFAULT')

    def test_new_expanded_prompt_clears_only_drafts(self):
        self.settings.save_quick_actions({"Original": "Saved prompt"})
        self.scene.llm_prompt = "Current prompt"
        self.scene.llm_quick_action_key = "Original"
        self.scene.llm_prompt_draft = "Unsaved draft"
        self.scene.llm_quick_action_key_draft = "Draft key"

        self.assertEqual(self.ops.LLM_OT_NewExpandedPrompt().execute(self.context), {'FINISHED'})
        self.assertEqual(self.scene.llm_prompt_draft, "")
        self.assertEqual(self.scene.llm_quick_action_key_draft, "")
        self.assertEqual(self.scene.llm_prompt, "Current prompt")
        self.assertEqual(self.scene.llm_quick_action_key, "Original")
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), {"Original": "Saved prompt"})

    def test_expanded_delete_confirms_and_deletes_only_captured_key(self):
        actions = {"First": "Same prompt", "Second": "Same prompt"}
        self.settings.save_quick_actions(actions)
        self.scene.llm_quick_action_key_draft = "First"
        self.scene.llm_prompt_draft = "Edited prompt"
        self.wm.invoke_props_dialog = Mock(return_value={'RUNNING_MODAL'})
        remove = self.ops.LLM_OT_RemoveExpandedQuickAction()

        self.assertEqual(remove.invoke(self.context, None), {'RUNNING_MODAL'})
        self.wm.invoke_props_dialog.assert_called_once_with(
            remove, width=500, confirm_text="Delete"
        )
        remove.layout = Mock()
        remove.draw(self.context)
        remove.layout.label.assert_any_call(text="First")
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), actions)

        self.scene.llm_quick_action_key_draft = "Second"
        self.assertEqual(remove.execute(self.context), {'FINISHED'})
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), {"Second": "Same prompt"})
        self.assertEqual(self.scene.llm_quick_action_key_draft, "Second")
        self.assertEqual(self.scene.llm_prompt_draft, "Edited prompt")

    def test_expanded_delete_rejects_missing_key_and_stale_action(self):
        self.settings.save_quick_actions({"First": "A prompt"})
        self.wm.invoke_props_dialog = Mock(return_value={'RUNNING_MODAL'})
        remove = self.ops.LLM_OT_RemoveExpandedQuickAction()
        for key in (" ", "Missing"):
            self.scene.llm_quick_action_key_draft = key
            self.assertEqual(remove.invoke(self.context, None), {'CANCELLED'})
            self.assertEqual(remove.reports[-1][0], {'WARNING'})
        self.wm.invoke_props_dialog.assert_not_called()

        self.scene.llm_quick_action_key_draft = "First"
        self.assertEqual(remove.invoke(self.context, None), {'RUNNING_MODAL'})
        self.settings.save_quick_actions({})
        self.assertEqual(remove.execute(self.context), {'CANCELLED'})
        self.assertIn("no longer exists", remove.reports[-1][1])

    def test_expanded_delete_preserves_action_if_save_fails(self):
        self.settings.save_quick_actions({"First": "A prompt"})
        self.scene.llm_quick_action_key_draft = "First"
        self.wm.invoke_props_dialog = Mock(return_value={'RUNNING_MODAL'})
        remove = self.ops.LLM_OT_RemoveExpandedQuickAction()
        self.assertEqual(remove.invoke(self.context, None), {'RUNNING_MODAL'})
        with patch.object(self.settings.os, "replace", side_effect=OSError("disk full")):
            self.assertEqual(remove.execute(self.context), {'CANCELLED'})
        self.assertIn("disk full", remove.reports[-1][1])
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), {"First": "A prompt"})

    def test_expanded_prompt_saves_quick_action_from_draft(self):
        self.settings.save_quick_actions({"Example": "Original"})
        self.scene.llm_quick_action_key = "Example"
        self.scene.llm_prompt = "Original"
        self.scene.llm_quick_action_key_draft = "Example"
        self.scene.llm_prompt_draft = "Edited\nprompt"
        save = self.ops.LLM_OT_SaveExpandedPromptAsQuickAction()
        self.assertEqual(save.execute(self.context), {'FINISHED'})
        self.assertEqual(self.ops.quick_actions(self.context), {"Example": "Edited\nprompt"})
        self.assertEqual(self.scene.llm_prompt, "Edited\nprompt")
        self.assertEqual(self.scene.llm_quick_action_key, "Example")
        self.scene.llm_quick_action_key_draft = ""
        self.scene.llm_prompt_draft = "Invalid update"
        self.assertEqual(save.execute(self.context), {'CANCELLED'})
        self.assertEqual(self.scene.llm_prompt, "Edited\nprompt")
        self.assertEqual(self.ops.quick_actions(self.context), {"Example": "Edited\nprompt"})

    def test_expanded_editor_saves_current_prompt_under_new_key(self):
        panels = load_module("test_addon.panels", "panels.py")
        self.scene.llm_prompt = "Current\nprompt"
        self.wm.invoke_props_dialog = Mock(return_value={'RUNNING_MODAL'})
        editor = panels.LLM_OT_EditPrompt()
        self.assertEqual(editor.invoke(self.context, None), {'RUNNING_MODAL'})
        self.assertEqual(self.scene.llm_prompt_draft, "Current\nprompt")
        self.assertEqual(self.scene.llm_quick_action_key_draft, "")
        self.scene.llm_quick_action_key_draft = "My action"
        self.assertEqual(
            self.ops.LLM_OT_SaveExpandedPromptAsQuickAction().execute(self.context), {'FINISHED'}
        )
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context)["My action"], "Current\nprompt")

    def test_selected_action_can_be_edited_and_sent_from_prompt_editor(self):
        panels = load_module("test_addon.panels", "panels.py")
        self.settings.save_quick_actions({"Example key": "Original prompt"})
        load = self.ops.LLM_OT_LoadQuickAction()
        load.key = "Example key"
        self.assertEqual(load.execute(self.context), {'FINISHED'})
        self.wm.invoke_props_dialog = Mock(return_value={'RUNNING_MODAL'})
        editor = panels.LLM_OT_EditPrompt()
        self.assertEqual(editor.invoke(self.context, None), {'RUNNING_MODAL'})
        self.assertEqual(self.scene.llm_quick_action_key_draft, "Example key")
        self.assertEqual(self.scene.llm_prompt_draft, "Original prompt")
        self.scene.llm_prompt_draft = "Edited\nprompt"
        self.assertEqual(
            self.ops.LLM_OT_SaveExpandedPromptAsQuickAction().execute(self.context), {'FINISHED'}
        )
        self.settings._cached_settings = None
        self.assertEqual(load.execute(self.context), {'FINISHED'})
        operator = self.start_request()
        self.wait_for_result(operator)
        self.client.send_to_llm.assert_called_once_with(
            user_prompt="Edited\nprompt", api_provider="OPENAI",
            api_config={"api_key": "test-key"},
        )
        self.assertEqual(operator.modal(self.context, self.timer_event), {'FINISHED'})

    def test_expanded_prompt_generation_uses_saved_draft_and_reports_failures(self):
        self.scene.llm_prompt = "original"
        self.scene.llm_prompt_draft = "line one\nline two"
        self.scene.llm_quick_action_key_draft = "Prompt name"
        send = Mock(return_value={'RUNNING_MODAL'})
        with patch.object(self.bpy, "ops", SimpleNamespace(llm=SimpleNamespace(send_prompt=send)),
                          create=True):
            operator = self.ops.LLM_OT_SendExpandedPrompt()
            self.assertEqual(operator.execute(self.context), {'FINISHED'})
            self.assertEqual(self.scene.llm_prompt, self.scene.llm_prompt_draft)
            self.assertEqual(self.scene.llm_quick_action_key, "Prompt name")
            send.assert_called_once_with('INVOKE_DEFAULT')
            send.return_value = {'CANCELLED'}
            self.assertEqual(operator.execute(self.context), {'CANCELLED'})
            send.side_effect = RuntimeError("Unable to start")
            self.assertEqual(operator.execute(self.context), {'CANCELLED'})
            self.assertIn("Unable to start", operator.reports[-1][1])

    def test_legacy_expanded_prompt_uses_single_line_fallback(self):
        panels = load_module("test_addon.panels", "panels.py")
        self.bpy.app.version = (3, 0, 0)
        self.wm.invoke_props_dialog = Mock(return_value={'RUNNING_MODAL'})
        editor = panels.LLM_OT_EditPrompt()
        self.assertEqual(editor.invoke(self.context, None), {'RUNNING_MODAL'})
        self.wm.invoke_props_dialog.assert_called_once_with(editor, width=700)
        row = SimpleNamespace(operator=Mock())
        editor.layout = SimpleNamespace(prop=Mock(), label=Mock(), operator=Mock(),
                                        row=Mock(return_value=row))
        editor.draw(self.context)
        editor.layout.prop.assert_any_call(self.scene, "llm_prompt_draft", text="Prompt")
        editor.layout.label.assert_any_call(
            text="Multiline editing requires Blender 5.2 or newer", icon='INFO'
        )
        self.assertEqual(row.operator.call_count, 4)

    def test_response_actions_menu_handles_empty_response(self):
        panels = load_module("test_addon.panels", "panels.py")
        layout = Mock()
        menu = panels.LLM_MT_ResponseActions()
        menu.layout = layout
        menu.draw(self.context)
        layout.label.assert_called_once_with(text="No code generated yet", icon='INFO')
        layout.operator.assert_not_called()

    def test_help_button_and_preferences_remain_in_main_panel(self):
        panels = load_module("test_addon.panels", "panels.py")
        layout = Mock()
        layout.box.return_value = layout
        layout.row.return_value = layout
        layout.column.return_value = layout
        layout.split.return_value = layout
        panel = panels.LLM_PT_MainPanel()
        panel.layout = layout
        panel.draw(self.context)
        operators = [call.args[0] for call in layout.operator.call_args_list]
        self.assertIn("llm.show_help", operators)
        self.assertIn("screen.userpref_show", operators)
        self.assertIn(panels.LLM_OT_ShowHelp, panels.classes)
        self.assertIn(panels.LLM_PT_MainPanel, panels.classes)

    def test_help_dialog_shows_selected_provider_and_examples(self):
        panels = load_module("test_addon.panels", "panels.py")
        self.wm.invoke_props_dialog = Mock(return_value={'RUNNING_MODAL'})
        help_operator = panels.LLM_OT_ShowHelp()
        self.assertEqual(help_operator.invoke(self.context, None), {'RUNNING_MODAL'})
        self.wm.invoke_props_dialog.assert_called_once_with(help_operator, width=900)
        for provider, expected in (
            ("OPENAI", "OPENAI_API_KEY"),
            ("ANTHROPIC", "ANTHROPIC_API_KEY"),
            ("GEMINI", "GEMINI_API_KEY"),
            ("CUSTOM", "CUSTOM_API_ENDPOINT"),
        ):
            with self.subTest(provider=provider):
                self.scene.llm_api_provider = provider
                layout = Mock()
                layout.row.return_value = layout
                layout.column.return_value = layout
                layout.box.return_value = layout
                help_operator.layout = layout
                help_operator.draw(self.context)
                labels = [call.kwargs.get("text", "") for call in layout.label.call_args_list]
                self.assertTrue(any(expected in text for text in labels))
                self.assertTrue(any("LLM_TIMEOUT" in text for text in labels))
                self.assertIn("Example Prompts:", labels)
                self.assertIn("Safety Notes:", labels)

    def test_quick_actions_pass_their_labels_as_keys(self):
        panels = load_module("test_addon.panels", "panels.py")
        layout = Mock()
        layout.row.return_value = layout
        panels.LLM_PT_MainPanel()._draw_quick_actions(layout)
        self.assertEqual(
            [call.args[0] for call in layout.menu.call_args_list],
            ["LLM_MT_quick_actions", "LLM_MT_remove_quick_action"],
        )
        layout.operator.assert_called_once_with("llm.edit_prompt", text="", icon='ADD')

        layout.reset_mock()
        buttons = []

        def add_operator(operator_id, **kwargs):
            button = SimpleNamespace()
            buttons.append((operator_id, kwargs["text"], button))
            return button

        layout.operator.side_effect = add_operator
        menu = panels.LLM_MT_QuickActions()
        menu.layout = layout
        menu.draw(self.context)
        self.assertEqual(
            [label for _, label, _ in buttons],
            ["Create a blue cube at origin", "Add camera looking at origin"],
        )
        for operator_id, label, button in buttons:
            self.assertEqual(operator_id, "llm.load_quick_action")
            self.assertEqual(button.key, label)

    def test_save_current_prompt_button_adds_without_changing_input(self):
        panels = load_module("test_addon.panels", "panels.py")
        self.scene.llm_prompt = "Previous prompt"
        layout = Mock()
        layout.box.return_value = layout
        layout.column.return_value = layout
        layout.split.return_value = layout
        layout.row.return_value = layout
        panel = panels.LLM_PT_MainPanel()
        panel.layout = layout
        panel.draw(self.context)
        operators = [call.args[0] for call in layout.operator.call_args_list]
        self.assertNotIn("llm.save_prompt_as_quick_action", operators)
        self.assertNotIn("llm.add_quick_action", operators)

        self.scene.llm_prompt = "  Create a purple sphere  "
        self.scene.llm_quick_action_key = "Purple sphere"
        save = self.ops.LLM_OT_SavePromptAsQuickAction()
        self.assertEqual(save.execute(self.context), {'FINISHED'})
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context)["Purple sphere"], "Create a purple sphere")
        self.assertEqual(self.scene.llm_prompt, "  Create a purple sphere  ")
        self.assertEqual(save.execute(self.context), {'FINISHED'})
        self.assertIn("unchanged", save.reports[-1][1])
        self.scene.llm_prompt = "Create a purple sphere\nAdd a camera"
        self.assertEqual(save.execute(self.context), {'FINISHED'})
        self.settings._cached_settings = None
        self.assertEqual(
            self.ops.quick_actions(self.context)["Purple sphere"],
            "Create a purple sphere\nAdd a camera",
        )
        self.assertEqual(list(self.ops.quick_actions(self.context)).count("Purple sphere"), 1)
        self.scene.llm_prompt = "  "
        self.assertEqual(save.execute(self.context), {'CANCELLED'})
        self.assertEqual(save.reports[-1][0], {'WARNING'})

    def test_quick_actions_add_remove_and_keep_empty_list(self):
        prefs = self.context.preferences.addons["test_addon"].preferences
        defaults = self.settings.legacy_quick_actions(self.ops.DEFAULT_QUICK_ACTIONS)
        self.assertEqual(self.ops.quick_actions(self.context), defaults)
        self.assertFalse(prefs.quick_actions_initialized)

        add = self.ops.LLM_OT_SavePromptAsQuickAction()
        self.scene.llm_quick_action_key = "Sphere"
        self.scene.llm_prompt = "  Create a sphere  "
        self.assertEqual(add.execute(self.context), {'FINISHED'})
        self.assertEqual(
            self.ops.quick_actions(self.context),
            {**defaults, "Sphere": "Create a sphere"},
        )
        self.assertFalse(self.context.preferences.is_dirty)

        remove = self.ops.LLM_OT_RemoveQuickAction()
        for key in self.ops.quick_actions(self.context):
            remove.key = key
            self.assertEqual(remove.execute(self.context), {'FINISHED'})
        self.assertEqual(self.ops.quick_actions(self.context), {})
        self.assertFalse(prefs.quick_actions_initialized)
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), {})

        panels = load_module("test_addon.panels", "panels.py")
        for menu_class in (panels.LLM_MT_QuickActions, panels.LLM_MT_RemoveQuickAction):
            menu = menu_class()
            menu.layout = Mock()
            menu.draw(self.context)
            menu.layout.label.assert_called_once_with(text="No quick actions")
            menu.layout.operator.assert_not_called()

    def test_quick_action_rejects_invalid_keys_and_prompts(self):
        prefs = self.context.preferences.addons["test_addon"].preferences
        add = self.ops.LLM_OT_SavePromptAsQuickAction()
        for key, prompt in (
            (" ", "valid prompt"),
            ("new", "  "),
            ("x" * 81, "valid prompt"),
            ("two\nlines", "valid prompt"),
        ):
            self.scene.llm_quick_action_key = key
            self.scene.llm_prompt = prompt
            self.assertEqual(add.execute(self.context), {'CANCELLED'})
            self.assertEqual(add.reports[-1][0], {'WARNING'})
        self.assertFalse(prefs.quick_actions_initialized)
        self.assertFalse(self.context.preferences.is_dirty)

        remove = self.ops.LLM_OT_RemoveQuickAction()
        remove.key = "Not an action"
        self.assertEqual(remove.execute(self.context), {'CANCELLED'})
        self.assertFalse(prefs.quick_actions_initialized)

    def test_quick_action_management_reports_missing_preferences(self):
        self.context.preferences.addons.clear()
        for operator_class in (self.ops.LLM_OT_SavePromptAsQuickAction, self.ops.LLM_OT_RemoveQuickAction):
            operator = operator_class()
            operator.key = "Sphere"
            operator.prompt = "Create a sphere"
            self.assertEqual(operator.execute(self.context), {'CANCELLED'})
            self.assertEqual(operator.reports[-1][0], {'ERROR'})

    def test_quick_actions_migrate_saved_preferences_and_report_save_failures(self):
        prefs = self.context.preferences.addons["test_addon"].preferences
        prefs.quick_actions_initialized = True
        prefs.quick_actions.add().prompt = "Existing action"
        add = self.ops.LLM_OT_SavePromptAsQuickAction()
        self.scene.llm_quick_action_key = "New"
        self.scene.llm_prompt = "New action"
        self.assertEqual(add.execute(self.context), {'FINISHED'})
        self.settings._cached_settings = None
        self.assertEqual(
            self.ops.quick_actions(self.context),
            {"Existing action": "Existing action", "New": "New action"},
        )

        self.scene.llm_quick_action_key = "Another"
        self.scene.llm_prompt = "Another action"
        with patch.object(self.settings.os, "replace", side_effect=OSError("disk full")):
            self.assertEqual(add.execute(self.context), {'CANCELLED'})
        self.assertIn("disk full", add.reports[-1][1])
        self.settings._cached_settings = None
        self.assertEqual(
            self.ops.quick_actions(self.context),
            {"Existing action": "Existing action", "New": "New action"},
        )

    def test_legacy_prompt_list_migrates_with_distinct_keys(self):
        long_prefix = "A" * 100
        prompts = [long_prefix + "\nFirst", long_prefix + "\nSecond"]
        path = self.settings._settings_path()
        path.write_text(json.dumps({"provider": "CUSTOM", "quick_actions": prompts}), encoding="utf-8")
        actions = self.ops.quick_actions(self.context)
        self.assertEqual(list(actions.values()), prompts)
        self.assertEqual(len(actions), 2)
        self.assertTrue(all(len(key) <= 80 for key in actions))
        self.assertTrue(all("\n" not in key for key in actions))
        self.assertIsInstance(json.loads(path.read_text(encoding="utf-8"))["quick_actions"], list)
        add = self.ops.LLM_OT_SavePromptAsQuickAction()
        self.scene.llm_quick_action_key = "New"
        self.scene.llm_prompt = "New prompt"
        self.assertEqual(add.execute(self.context), {'FINISHED'})
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["provider"], "CUSTOM")
        self.assertEqual(list(data["quick_actions"].values()), prompts + ["New prompt"])
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), data["quick_actions"])

    def test_legacy_empty_action_list_stays_empty(self):
        path = self.settings._settings_path()
        path.write_text('{"quick_actions": []}', encoding="utf-8")
        self.assertEqual(self.ops.quick_actions(self.context), {})
        self.settings.save_provider("CUSTOM")
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), {})

    def test_duplicate_prompts_can_be_saved_under_distinct_keys(self):
        self.settings.save_quick_actions({"Original": "A prompt", "Other": "Other prompt"})
        save = self.ops.LLM_OT_SavePromptAsQuickAction()
        self.scene.llm_quick_action_key = "New"
        self.scene.llm_prompt = "A prompt"
        self.assertEqual(save.execute(self.context), {'FINISHED'})
        self.scene.llm_quick_action_key = "Other"
        self.assertEqual(save.execute(self.context), {'FINISHED'})
        self.scene.llm_quick_action_key_draft = "Expanded"
        self.scene.llm_prompt_draft = "A prompt"
        expanded_save = self.ops.LLM_OT_SaveExpandedPromptAsQuickAction()
        self.assertEqual(expanded_save.execute(self.context), {'FINISHED'})
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context),
                         {"Original": "A prompt", "Other": "A prompt", "New": "A prompt",
                          "Expanded": "A prompt"})

        remove = self.ops.LLM_OT_RemoveQuickAction()
        remove.key = "Original"
        self.assertEqual(remove.execute(self.context), {'FINISHED'})
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context),
                         {"Other": "A prompt", "New": "A prompt", "Expanded": "A prompt"})

    def test_legacy_duplicate_prompts_receive_unique_keys(self):
        path = self.settings._settings_path()
        path.write_text(json.dumps({"quick_actions": ["A prompt", "A prompt"]}), encoding="utf-8")
        self.assertEqual(self.ops.quick_actions(self.context),
                         {"A prompt": "A prompt", "A prompt (2)": "A prompt"})

    def test_failed_quick_action_update_keeps_original_value(self):
        self.settings.save_quick_actions({"Original": "Old prompt"})
        self.scene.llm_quick_action_key = "Original"
        self.scene.llm_prompt = "Updated prompt"
        save = self.ops.LLM_OT_SavePromptAsQuickAction()
        with patch.object(self.settings.os, "replace", side_effect=OSError("disk full")):
            self.assertEqual(save.execute(self.context), {'CANCELLED'})
        self.assertIn("disk full", save.reports[-1][1])
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), {"Original": "Old prompt"})

    def test_clear_prompt_also_clears_quick_action_key(self):
        self.settings.save_quick_actions({"Existing key": "Saved prompt"})
        self.scene.llm_quick_action_key = "Existing key"
        self.assertEqual(self.ops.LLM_OT_ClearPrompt().execute(self.context), {'FINISHED'})
        self.assertEqual(self.scene.llm_prompt, "")
        self.assertEqual(self.scene.llm_quick_action_key, "")
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context), {"Existing key": "Saved prompt"})

    def test_provider_selection_persists_and_is_used_by_requests(self):
        select = self.ops.LLM_OT_SetProvider()
        select.provider = "CUSTOM"
        self.assertEqual(select.execute(self.context), {'FINISHED'})
        self.scene.llm_api_provider = "OPENAI"
        self.settings._cached_settings = None
        self.assertEqual(self.ops.api_provider(self.context), "CUSTOM")
        self.client.send_to_llm.reset_mock()
        operator = self.start_request()
        self.wait_for_result(operator)
        self.client.send_to_llm.assert_called_once_with(
            user_prompt="Create a cube", api_provider="CUSTOM",
            api_config={"api_key": "test-key"},
        )
        self.assertEqual(operator.modal(self.context, self.timer_event), {'FINISHED'})

    def test_provider_selection_reports_write_failure(self):
        select = self.ops.LLM_OT_SetProvider()
        select.provider = "CUSTOM"
        with patch.object(self.settings.os, "replace", side_effect=OSError("disk full")):
            self.assertEqual(select.execute(self.context), {'CANCELLED'})
        self.assertEqual(self.scene.llm_api_provider, "OPENAI")
        self.assertEqual(self.ops.api_provider(self.context), "OPENAI")
        self.assertIn("disk full", select.reports[-1][1])

    def test_provider_menu_uses_persisted_selection(self):
        panels = load_module("test_addon.panels", "panels.py")
        self.settings.save_provider("CUSTOM")
        menu = panels.LLM_MT_APIProvider()
        menu.layout = Mock()
        buttons = []

        def add_operator(operator_id, **kwargs):
            button = SimpleNamespace()
            buttons.append((operator_id, kwargs, button))
            return button

        menu.layout.operator.side_effect = add_operator
        menu.draw(self.context)
        self.assertEqual([button.provider for _, _, button in buttons],
                         list(self.settings.PROVIDERS))
        self.assertEqual([kwargs["icon"] for _, kwargs, button in buttons
                          if button.provider == "CUSTOM"], ['RADIOBUT_ON'])
        self.assertTrue(all(operator_id == "llm.set_provider"
                            for operator_id, _, _ in buttons))

    def test_failed_quick_action_removal_keeps_previous_actions(self):
        add = self.ops.LLM_OT_SavePromptAsQuickAction()
        self.scene.llm_quick_action_key = "New"
        self.scene.llm_prompt = "New action"
        self.assertEqual(add.execute(self.context), {'FINISHED'})
        remove = self.ops.LLM_OT_RemoveQuickAction()
        remove.key = "New"
        with patch.object(self.settings.os, "replace", side_effect=OSError("disk full")):
            self.assertEqual(remove.execute(self.context), {'CANCELLED'})
        self.settings._cached_settings = None
        self.assertEqual(self.ops.quick_actions(self.context)["New"], "New action")
        self.assertIn("disk full", remove.reports[-1][1])

    def test_corrupt_settings_are_reported_without_replacement(self):
        path = self.settings._settings_path()
        path.write_text("{bad json", encoding="utf-8")
        select = self.ops.LLM_OT_SetProvider()
        select.provider = "CUSTOM"
        self.assertEqual(select.execute(self.context), {'CANCELLED'})
        self.assertEqual(select.reports[-1][0], {'ERROR'})
        self.assertEqual(path.read_text(encoding="utf-8"), "{bad json")
        operator = self.ops.LLM_OT_TestConfig()
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        self.assertEqual(operator.reports[-1][0], {'ERROR'})
        panels = load_module("test_addon.panels", "panels.py")
        for cls in (panels.LLM_MT_QuickActions, panels.LLM_MT_RemoveQuickAction,
                    panels.LLM_MT_APIProvider, panels.LLM_OT_ShowHelp):
            widget = cls()
            widget.layout = Mock()
            widget.layout.box.return_value = widget.layout
            widget.layout.row.return_value = widget.layout
            widget.layout.column.return_value = widget.layout
            widget.draw(self.context)
            self.assertTrue(any(
                call.kwargs.get("icon") == 'ERROR'
                for call in widget.layout.label.call_args_list
            ))

    def test_remove_menu_selects_action_by_key(self):
        panels = load_module("test_addon.panels", "panels.py")
        menu = panels.LLM_MT_RemoveQuickAction()
        menu.layout = Mock()
        buttons = []

        def add_operator(operator_id, **kwargs):
            button = SimpleNamespace()
            buttons.append((operator_id, kwargs["text"], button))
            return button

        menu.layout.operator.side_effect = add_operator
        menu.draw(self.context)
        self.assertEqual(len(buttons), 2)
        for operator_id, label, button in buttons:
            self.assertEqual(operator_id, "llm.remove_quick_action")
            self.assertEqual(button.key, label)

    def test_quick_action_menus_display_key_instead_of_long_prompt(self):
        panels = load_module("test_addon.panels", "panels.py")
        prompt = "First line\n" + "x" * 100
        self.settings.save_quick_actions({"Short key": prompt})
        for menu_class in (panels.LLM_MT_QuickActions, panels.LLM_MT_RemoveQuickAction):
            menu = menu_class()
            menu.layout = Mock()
            button = SimpleNamespace()
            menu.layout.operator.return_value = button
            menu.draw(self.context)
            label = menu.layout.operator.call_args.kwargs["text"]
            self.assertEqual(label, "Short key")
            self.assertEqual(button.key, "Short key")

    def test_quick_action_loads_prompt_without_sending_and_allows_editing(self):
        prompt = "Make a sphere\nAdd a blue material"
        self.settings.save_quick_actions({"Sphere key": prompt})
        for preview in (False, True):
            with self.subTest(preview=preview):
                self.client.send_to_llm.reset_mock()
                self.executor.execute_code.reset_mock()
                self.scene.llm_prompt = "Existing custom prompt"
                self.scene.llm_response = "Existing response"
                self.scene.llm_show_code = preview
                load = self.ops.LLM_OT_LoadQuickAction()
                load.key = "Sphere key"
                self.assertEqual(load.execute(self.context), {'FINISHED'})
                self.assertEqual(self.scene.llm_prompt, prompt)
                self.assertEqual(self.scene.llm_quick_action_key, "Sphere key")
                self.assertEqual(self.scene.llm_response, "Existing response")
                self.assertEqual(self.scene.llm_show_code, preview)
                self.client.send_to_llm.assert_not_called()
                self.executor.execute_code.assert_not_called()

                self.scene.llm_prompt += "\nMake it large"
                operator = self.start_request()
                self.wait_for_result(operator)
                self.client.send_to_llm.assert_called_once_with(
                    user_prompt=prompt + "\nMake it large", api_provider="OPENAI",
                    api_config={"api_key": "test-key"},
                )
                self.assertEqual(operator.modal(self.context, self.timer_event), {'FINISHED'})
                if preview:
                    self.executor.execute_code.assert_not_called()
                else:
                    self.executor.execute_code.assert_called_once_with(
                        self.scene.llm_response, self.context
                    )

    def test_loading_missing_quick_action_leaves_prompt_unchanged(self):
        load = self.ops.LLM_OT_LoadQuickAction()
        load.key = "Missing"
        self.assertEqual(load.execute(self.context), {'CANCELLED'})
        self.assertEqual(load.reports[-1][0], {'WARNING'})
        self.assertEqual(self.scene.llm_prompt, "Create a cube")

    def test_prompt_override_sends_selected_value_and_preserves_input(self):
        self.scene.llm_prompt = "Existing custom prompt"
        for preview in (False, True):
            with self.subTest(preview=preview):
                self.client.send_to_llm.reset_mock()
                self.executor.execute_code.reset_mock()
                self.scene.llm_show_code = preview
                operator = self.ops.LLM_OT_SendPrompt()
                operator.quick_prompt = "Create a blue cube at origin"
                self.assertEqual(operator.execute(self.context), {'RUNNING_MODAL'})
                self.wait_for_result(operator)
                self.client.send_to_llm.assert_called_once_with(
                    user_prompt="Create a blue cube at origin", api_provider="OPENAI",
                    api_config={"api_key": "test-key"},
                )
                self.assertEqual(operator.modal(self.context, self.timer_event), {'FINISHED'})
                self.assertEqual(self.scene.llm_response, self.client.send_to_llm.return_value)
                self.assertEqual(self.scene.llm_prompt, "Existing custom prompt")
                if preview:
                    self.executor.execute_code.assert_not_called()
                else:
                    self.executor.execute_code.assert_called_once_with(
                        self.scene.llm_response, self.context
                    )

    def test_prompt_override_works_with_empty_input_and_normal_prompt_still_works(self):
        for input_text, quick_prompt, expected in (
            ("", "Create a blue cube at origin", "Create a blue cube at origin"),
            ("Custom prompt", "", "Custom prompt"),
        ):
            with self.subTest(quick_prompt=quick_prompt):
                self.client.send_to_llm.reset_mock()
                self.scene.llm_prompt = input_text
                operator = self.ops.LLM_OT_SendPrompt()
                operator.quick_prompt = quick_prompt
                self.assertEqual(operator.execute(self.context), {'RUNNING_MODAL'})
                self.wait_for_result(operator)
                self.client.send_to_llm.assert_called_once_with(
                    user_prompt=expected, api_provider="OPENAI",
                    api_config={"api_key": "test-key"},
                )
                self.assertEqual(operator.modal(self.context, self.timer_event), {'FINISHED'})

    def test_cancelled_reply_cannot_contaminate_next_request(self):
        first = self.start_request()
        self.wait_for_result(first)
        old_results = first._results
        escape = SimpleNamespace(type="ESC", value="PRESS")
        self.assertEqual(first.modal(self.context, escape), {'CANCELLED'})
        self.client.send_to_llm.return_value = "new_code = 2"
        second = self.start_request()
        self.wait_for_result(second)
        old_results.put(("stale_code = 1", None))
        self.assertEqual(second.modal(self.context, self.timer_event), {'FINISHED'})
        self.executor.execute_code.assert_called_once_with("new_code = 2", self.context)

    def test_overlapping_request_is_rejected(self):
        first = self.start_request()
        self.assertEqual(
            self.ops.LLM_OT_SendPrompt().execute(self.context), {'CANCELLED'}
        )
        self.wait_for_result(first)
        first.cancel(self.context)

    def test_test_configuration_reports_effective_timeout_and_debug(self):
        self.config.get_config_dict.return_value = {
            "api_key": "test-key", "timeout": 12, "debug": True,
        }
        operator = self.ops.LLM_OT_TestConfig()
        with patch("builtins.print") as debug_print:
            self.assertEqual(operator.execute(self.context), {'FINISHED'})
        self.assertIn("12", operator.reports[-1][1])
        self.assertIn("debug on", operator.reports[-1][1].lower())
        self.assertIn("no request", operator.reports[-1][1].lower())
        self.assertTrue(debug_print.called)
        self.assertNotIn("test-key", str(debug_print.call_args_list))

    def test_test_configuration_reports_invalid_settings(self):
        self.config.get_config_dict.side_effect = ValueError("Invalid LLM_TIMEOUT")
        operator = self.ops.LLM_OT_TestConfig()
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        self.assertIn("LLM_TIMEOUT", operator.reports[-1][1])

    def test_test_configuration_reports_unconfigured_provider(self):
        self.config.is_api_configured.return_value = False
        operator = self.ops.LLM_OT_TestConfig()
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        self.assertEqual(operator.reports[-1][0], {'ERROR'})
        self.config.get_config_dict.assert_not_called()

    def test_empty_response_and_api_error_are_reported_and_cleaned_up(self):
        for result in ("", RuntimeError("Network unavailable")):
            self.client.send_to_llm.side_effect = None
            self.client.send_to_llm.return_value = result
            if isinstance(result, Exception):
                self.client.send_to_llm.side_effect = result
            with patch.object(self.ops.traceback, "print_exc"):
                operator = self.start_request()
                self.wait_for_result(operator)
            self.assertEqual(operator.modal(self.context, self.timer_event), {'CANCELLED'})
            self.assertEqual(operator.reports[-1][0], {'ERROR'})
            self.assertIsNone(self.ops._active_operator)
        self.executor.execute_code.assert_not_called()
        self.assertEqual(self.wm.event_timer_remove.call_count, 2)

    def test_expected_api_error_is_reported_without_traceback(self):
        self.client.send_to_llm.side_effect = self.client.LLMAPIError(
            "Request timed out (connect/read timeout: 1 second)"
        )
        with patch.object(self.ops.traceback, "print_exc") as traceback_print:
            operator = self.start_request()
            self.wait_for_result(operator)
            self.assertEqual(operator.modal(self.context, self.timer_event), {'CANCELLED'})
        traceback_print.assert_not_called()
        self.assertIn("Request timed out", operator.reports[-1][1])
        self.assertEqual(operator.reports[-1][0], {'ERROR'})
        self.assertIsNone(self.ops._active_operator)
        self.wm.event_timer_remove.assert_called_once()
        self.executor.execute_code.assert_not_called()

    def test_unexpected_worker_error_keeps_traceback_and_reports_failure(self):
        self.client.send_to_llm.side_effect = RuntimeError("Unexpected failure")
        with patch.object(self.ops.traceback, "print_exc") as traceback_print:
            operator = self.start_request()
            self.wait_for_result(operator)
            self.assertEqual(operator.modal(self.context, self.timer_event), {'CANCELLED'})
        traceback_print.assert_called_once()
        self.assertIn("Unexpected failure", operator.reports[-1][1])
        self.assertEqual(operator.reports[-1][0], {'ERROR'})
        self.assertIsNone(self.ops._active_operator)

    def test_validation_failure_cleans_up(self):
        self.executor.execute_code.side_effect = self.executor.CodeValidationError("Blocked")
        operator = self.start_request()
        self.wait_for_result(operator)
        self.assertEqual(operator.modal(self.context, self.timer_event), {'CANCELLED'})
        self.assertIn("Code Validation Failed", operator.reports[-1][1])
        self.assertIsNone(self.ops._active_operator)
        self.wm.event_timer_remove.assert_called_once()

    def test_remove_validation_explains_explicit_blender_path(self):
        self.config.DEBUG_MODE = False
        executor = load_module("test_addon.executor", "executor.py")
        executor.validate_code("bpy.data.objects.remove(obj, do_unlink=True)")
        with self.assertRaises(executor.CodeValidationError) as error:
            executor.validate_code("objects = bpy.data.objects\nobjects.remove(obj)")
        self.assertIn("bpy.data.objects.remove(obj, do_unlink=True)", str(error.exception))
        with self.assertRaises(executor.CodeValidationError):
            executor.validate_code("import os\nos.remove('file')")

    def test_client_snapshot_does_not_read_blender_preferences(self):
        self.config.DEBUG_MODE = True
        self.config.APIProvider = SimpleNamespace(
            OPENAI="OPENAI", ANTHROPIC="ANTHROPIC", GEMINI="GEMINI", CUSTOM="CUSTOM",
        )
        self.config.is_api_configured.side_effect = AssertionError("Worker read preferences")
        self.config.get_config_dict.side_effect = AssertionError("Worker read preferences")
        client = load_module("test_addon.llm_client", "llm_client.py")
        snapshot = {"api_key": "test-key", "model": "test-model"}
        with patch.object(client, "HTTP_CLIENT", "requests"), \
                patch.object(client, "load_system_prompt", return_value="System prompt"), \
                patch.object(client, "_call_openai_api", return_value="code = 1") as send:
            self.assertEqual(client.send_to_llm("Prompt", "OPENAI", snapshot), "code = 1")
            send.assert_called_once_with("System prompt", "Prompt", snapshot)

    def test_config_looks_up_preferences_by_package_name(self):
        preferences = SimpleNamespace(
            openai_api_key=" key ", openai_model=" model ",
            custom_api_key=" custom-key ", custom_model=" custom-model ",
            custom_api_endpoint=" https://example.invalid ",
        )
        self.bpy.context = SimpleNamespace(
            preferences=SimpleNamespace(
                addons={"blender_llm_addon": SimpleNamespace(preferences=preferences)}
            )
        )
        config = load_module("blender_llm_addon.config", "config.py")
        self.assertEqual(config.get_api_key("OPENAI"), "key")
        self.assertEqual(config.get_model_name("OPENAI"), "model")
        self.assertEqual(config.get_api_key("CUSTOM"), "custom-key")
        self.assertEqual(config.get_model_name("CUSTOM"), "custom-model")
        self.assertEqual(config.get_api_endpoint("CUSTOM"), "https://example.invalid")

    def test_request_preferences_environment_overrides_and_defaults(self):
        preferences = SimpleNamespace(
            openai_api_key="key", openai_model="model",
            temperature=0.7, max_tokens=1024, timeout=45, debug=True,
        )
        self.bpy.context = SimpleNamespace(
            preferences=SimpleNamespace(
                addons={"blender_llm_addon": SimpleNamespace(preferences=preferences)}
            )
        )
        config = load_module("blender_llm_addon.config", "config.py")
        with patch.dict(os.environ, {}, clear=True):
            settings = config.get_config_dict("OPENAI")
            self.assertEqual(
                tuple(settings[key] for key in ("temperature", "max_tokens", "timeout", "debug")),
                (0.7, 1024, 45, True),
            )
            preferences.timeout = 90
            self.assertEqual(config.get_timeout(), 90)
            with patch.dict(os.environ, {
                "LLM_TEMPERATURE": "0.2", "LLM_MAX_TOKENS": "2048",
                "LLM_TIMEOUT": "120", "LLM_DEBUG": "false",
            }):
                settings = config.get_config_dict("OPENAI")
                self.assertEqual(
                    tuple(settings[key] for key in ("temperature", "max_tokens", "timeout", "debug")),
                    (0.2, 2048, 120, False),
                )
            self.bpy.context.preferences.addons.clear()
            self.assertEqual(
                (config.get_temperature(), config.get_max_tokens(), config.get_timeout(), config.get_debug()),
                (config.DEFAULT_TEMPERATURE, config.DEFAULT_MAX_TOKENS, config.DEFAULT_TIMEOUT, False),
            )

    def test_invalid_request_environment_settings_are_reported(self):
        config = load_module("blender_llm_addon.config", "config.py")
        for name, value, getter in (
            ("LLM_TEMPERATURE", "nan", config.get_temperature),
            ("LLM_TEMPERATURE", "bad", config.get_temperature),
            ("LLM_MAX_TOKENS", "0", config.get_max_tokens),
            ("LLM_TIMEOUT", "-1", config.get_timeout),
            ("LLM_DEBUG", "maybe", config.get_debug),
        ):
            with self.subTest(name=name, value=value), patch.dict(os.environ, {name: value}, clear=True):
                with self.assertRaisesRegex(ValueError, name):
                    getter()

    def test_client_uses_snapshot_settings_in_request(self):
        self.config.APIProvider = SimpleNamespace(
            OPENAI="OPENAI", ANTHROPIC="ANTHROPIC", GEMINI="GEMINI", CUSTOM="CUSTOM",
        )
        self.config.get_config_dict.side_effect = AssertionError("Worker read preferences")
        client = load_module("test_addon.llm_client", "llm_client.py")
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": "code = 1"}}]}
        client.requests = SimpleNamespace(post=Mock(return_value=response))
        snapshot = {
            "api_key": "test-key", "model": "model", "endpoint": "https://example.invalid",
            "temperature": 0.6, "max_tokens": 1234, "timeout": 37, "debug": False,
        }
        with patch.object(client, "HTTP_CLIENT", "requests"), \
                patch.object(client, "load_system_prompt", return_value="system"), \
                patch("builtins.print") as debug_print:
            self.assertEqual(client.send_to_llm("prompt", "OPENAI", snapshot), "code = 1")
            request = client.requests.post.call_args.kwargs
            self.assertEqual(request["json"]["temperature"], 0.6)
            self.assertEqual(request["json"]["max_tokens"], 1234)
            self.assertEqual(request["timeout"], 37)
            debug_print.assert_not_called()
            snapshot["debug"] = True
            self.assertEqual(client.send_to_llm("prompt", "OPENAI", snapshot), "code = 1")
            self.assertTrue(debug_print.called)

    def test_timeout_error_is_clear_for_all_providers(self):
        client = load_module("test_addon.llm_client", "llm_client.py")
        timeout = type("Timeout", (Exception,), {})
        request_error = type("RequestException", (Exception,), {})
        client.requests = SimpleNamespace(
            post=Mock(side_effect=timeout()),
            exceptions=SimpleNamespace(
                Timeout=timeout, HTTPError=type("HTTPError", (request_error,), {}),
                RequestException=request_error,
            ),
        )
        snapshot = {
            "api_key": "test-key", "model": "model", "endpoint": "https://example.invalid",
            "temperature": 0.6, "max_tokens": 1234, "timeout": 1, "debug": False,
        }
        for call in (client._call_openai_api, client._call_anthropic_api,
                     client._call_gemini_api, client._call_custom_api):
            with self.subTest(provider=call.__name__):
                with self.assertRaises(client.LLMAPIError) as error:
                    call("system", "prompt", snapshot)
                self.assertIn("connect/read timeout: 1s", str(error.exception))
                self.assertIn("Preferences", str(error.exception))

    def test_unexpected_api_client_error_is_not_mislabeled(self):
        client = load_module("test_addon.llm_client", "llm_client.py")
        request_error = type("RequestException", (Exception,), {})
        client.requests = SimpleNamespace(
            post=Mock(side_effect=RuntimeError("bug")),
            exceptions=SimpleNamespace(
                Timeout=type("Timeout", (request_error,), {}),
                RequestException=request_error,
            ),
        )
        snapshot = {
            "api_key": "test-key", "model": "model", "endpoint": "https://example.invalid",
            "temperature": 0.6, "max_tokens": 1234, "timeout": 1, "debug": False,
        }
        with self.assertRaisesRegex(RuntimeError, "bug"):
            client._call_custom_api("system", "prompt", snapshot)


if __name__ == "__main__":
    unittest.main()
