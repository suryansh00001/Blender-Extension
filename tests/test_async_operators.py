import importlib.util
from pathlib import Path
from queue import Queue
import sys
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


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
        self.bpy = bpy
        self.config = ModuleType("test_addon.config")
        self.config.is_api_configured = Mock(return_value=True)
        self.config.get_config_dict = Mock(return_value={"api_key": "test-key"})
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
        self.ops = load_module("test_addon.operators", "operators.py")
        self.scene = SimpleNamespace(
            llm_prompt="Create a cube", llm_api_provider="OPENAI",
            llm_response="", llm_show_code=False,
        )
        self.wm = SimpleNamespace(
            event_timer_add=Mock(return_value=object()),
            event_timer_remove=Mock(), modal_handler_add=Mock(),
        )
        self.context = SimpleNamespace(
            scene=self.scene, window=object(), window_manager=self.wm,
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
        self.scene.llm_response = "first line\n" + "x" * 100 + "\nlast line\n"
        text = SimpleNamespace(write=Mock())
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
        self.bpy.data.texts.new.assert_called_once_with("LLM Response")
        text.write.assert_called_once_with(self.scene.llm_response)
        self.assertEqual(self.context.area.type, 'VIEW_3D')
        self.assertEqual(new_area.type, 'TEXT_EDITOR')
        self.assertIs(new_area.spaces.active.text, text)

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
        panels.LLM_PT_MainPanel()._draw_code_preview(layout, self.scene)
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
            self.assertEqual("llm.execute_code" in operators, preview)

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
        self.assertEqual(panels.classes, (panels.LLM_OT_ShowHelp, panels.LLM_PT_MainPanel))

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

    def test_quick_actions_pass_their_labels_as_prompts(self):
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
        panels.LLM_PT_MainPanel()._draw_quick_actions(layout)
        self.assertEqual(len(buttons), 3)
        for operator_id, label, button in buttons:
            if label == "Delete all objects":
                self.assertEqual(operator_id, "llm.delete_all_objects")
            else:
                self.assertEqual(operator_id, "llm.send_prompt")
                self.assertEqual(button.quick_prompt, label)

    def test_quick_action_sends_selected_prompt_and_preserves_input(self):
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

    def test_quick_delete_preserves_prompt_and_respects_preview(self):
        self.scene.llm_prompt = "Existing custom prompt"
        self.config.is_api_configured.return_value = False
        for preview in (False, True):
            with self.subTest(preview=preview):
                self.scene.llm_show_code = preview
                self.executor.execute_code.reset_mock()
                operator = self.ops.LLM_OT_DeleteAllObjects()
                self.assertEqual(operator.execute(self.context), {'FINISHED'})
                self.assertEqual(self.scene.llm_prompt, "Existing custom prompt")
                self.assertTrue(self.scene.llm_response)
                self.client.send_to_llm.assert_not_called()
                if preview:
                    self.executor.execute_code.assert_not_called()
                else:
                    self.executor.execute_code.assert_called_once_with(
                        self.scene.llm_response, self.context
                    )

    def test_quick_delete_rejects_concurrent_requests(self):
        first = self.start_request()
        self.assertEqual(
            self.ops.LLM_OT_DeleteAllObjects().execute(self.context), {'CANCELLED'}
        )
        self.wait_for_result(first)
        first.cancel(self.context)
        self.executor.execute_code.assert_not_called()

    def test_quick_delete_validates_code_and_rejects_shared_objects(self):
        self.config.DEBUG_MODE = False
        executor = load_module("test_addon.executor", "executor.py")
        self.executor.execute_code.side_effect = executor.execute_code
        self.executor.CodeExecutionError = executor.CodeExecutionError
        remove = Mock()
        self.bpy.data = SimpleNamespace(objects=SimpleNamespace(remove=remove))
        current = SimpleNamespace()
        other = SimpleNamespace()
        unshared = SimpleNamespace(users_scene=[current])
        shared = SimpleNamespace(users_scene=[current, other])
        self.bpy.context = SimpleNamespace(
            scene=SimpleNamespace(objects=[unshared, shared])
        )
        operator = self.ops.LLM_OT_DeleteAllObjects()
        self.assertEqual(operator.execute(self.context), {'CANCELLED'})
        remove.assert_not_called()
        self.assertIn("shared with other scenes", operator.reports[-1][1])

        self.bpy.context.scene.objects = [unshared]
        self.assertEqual(operator.execute(self.context), {'FINISHED'})
        remove.assert_called_once_with(unshared, do_unlink=True)

    def test_quick_action_works_with_empty_input_and_normal_prompt_still_works(self):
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


if __name__ == "__main__":
    unittest.main()
