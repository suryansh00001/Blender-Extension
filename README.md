<div align="center">

# Blender LLM Assistant

  <img src="demo/image2.png" alt="Blender LLM Assistant Banner" width="100%"/>
  
  <h3>Talk to Blender. Watch it create.</h3>
  <p>AI-powered Python code generation for Blender artists and developers.</p>

[![Blender](https://img.shields.io/badge/Blender-3.0%2B-orange?logo=blender)](https://www.blender.org/)
[![Python](https://img.shields.io/badge/Python-3.9%2B-blue?logo=python)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[Installation](#installation) • [Quick Start](#quick-start) • [Examples](#examples) • [Troubleshooting](#troubleshooting)

</div>

---

## Demo Video

https://github.com/suryansh00001/Blender-Extension/raw/main/demo/video.mp4

*Watch the addon in action - from prompt to execution*

---

## Screenshot

<div align="center">
  <img src="demo/image.png" alt="Blender LLM Assistant Interface" width="800"/>
  <p><em>Natural language interface directly in Blender's 3D Viewport</em></p>
</div>

---

## What is this?

Type what you want in plain English → AI generates Python code → Blender executes it instantly.

**Examples:**
- "Create a blue sphere at (0, 0, 2)" → Blue sphere appears
- "Add subdivision modifier with 3 levels" → Modifier applied
- "Delete all cubes" → Scene cleaned

No coding required. No documentation needed. Just describe what you want.

---

## Features

**Responsive requests**
- LLM network requests run in a background worker; viewport input passes through.
- Press Escape while waiting to discard the request. This does not abort the
  underlying HTTP call; late replies are ignored and the configured timeout applies.
- Preview mode and manual execution remain available. Validation and Blender code
  execution run on the main thread and can still block for expensive scripts.
- Restart Blender after replacing addon Python files to ensure the new code loads.
- Earlier timer-test and async-job notes are preserved in
  `archive\misplaced-home-2026-12-23`; they contain superseded or incorrect
  instructions and should not be used to install or run the addon.

**Multi-AI Support**  
OpenAI GPT-4 • Anthropic Claude • Google Gemini • Custom APIs

**Safe & Secure**  
- Code validation before execution
- Blocks file system access
- Blocks network operations  
- Preview mode available

**Built for Blender**  
- Native UI integration
- Works in 3D Viewport sidebar
- One-click execution
- API keys stored securely

---

## Installation

**1. Get an API Key**

Choose one provider (Gemini has a free tier):
- [Google Gemini](https://makersuite.google.com/app/apikey) - **FREE tier**
- [OpenAI](https://platform.openai.com/api-keys) - Most powerful
- [Anthropic](https://console.anthropic.com/) - Claude models

**2. Download & Install**

```bash
# Download
git clone https://github.com/suryansh00001/Blender-Extension.git
```

Or download `blender_llm_addon.zip` from releases.

**3. Install in Blender**

1. Open Blender
2. Edit → Preferences → Add-ons
3. Click "Install..." → Select `blender_llm_addon.zip`
4. Enable "Blender LLM Assistant"
5. Expand addon → Paste your API key
6. Done!

If upgrading from an installation named `addon`, disable and remove the old
installation, then enable `blender_llm_addon` and re-enter its API settings.
Blender stores preferences separately for each addon package name.

---

## Quick Start

**Step 1:** Press `N` in 3D Viewport  
**Step 2:** Find "LLM" tab  
**Step 3:** Select your AI provider  
**Step 4:** Type: "Create a red cube"  
**Step 5:** Click "Generate & Execute"  
**Step 6:** ✨ Magic!

Select **Help & Examples** to open usage tips and environment-variable
configuration in a separate dialog. API preferences remain available from the
main panel.

On Blender 5.2 or newer, the **Prompt** box supports multiple lines; use
Shift+Enter to insert a line break. Use the expand button beside it to edit in
a larger dialog. The **New Prompt** button below it clears the main prompt and
key without deleting saved Quick Actions. In the expanded dialog, **New** clears
its draft key and prompt without deleting saved Quick Actions. **Delete** removes
the saved action matching the draft key after confirmation; it leaves the draft
unchanged. **Close** applies the draft to the prompt, while **Cancel** discards
unsaved edits; generate or save a Quick Action from the bottom row.
The preview toggle is in the prompt area and the expanded dialog. Older Blender
versions retain single-line input because their interface API has no multiline
textbox; versions without customizable dialog buttons use the default footer.

Choose a Quick Action by key from the dropdown to load its key and prompt into
the prompt editor. To save the current prompt as a Quick Action, press **+** to
open the expanded prompt editor, enter a key, and select **Save Prompt as Quick
Action**. Loading an existing action fills its key in the expanded editor;
saving with the same key updates that action. Keys are required, are limited to
80 characters, and are not sent to the LLM. The same prompt can be saved under
multiple distinct keys. Use **−** to remove an action. Existing prompt-only actions
receive generated keys on upgrade. Clearing the prompt also clears its key.
Quick actions and the selected API provider are saved immediately in Blender's configuration
directory, independently of Blender's automatic preference-saving setting.

Select **Generated Code** in the LLM sidebar to open the complete latest response
in a separate, resizable Text Editor window with scrolling, leaving your current
workspace unchanged. The adjacent arrow opens the response actions menu in the
3D View, where Blender operations can use that context. Each opening creates a
separate text block; edits there do not change the code used by the addon's
**Execute** or **Copy** actions. Use **Save Code As** in the Text Editor header
to save the displayed text, including edits, as a file. Enable **Preview Code
Before Execution** to review the response before running it.

Use **Copy** to paste plain Python into an editor. Use **Copy for Chat** when
sharing in a Markdown-aware chat; it adds a code fence so comments and
indentation remain visible.

---

## Examples

| What You Type | What Happens |
|---------------|--------------|
| "Create a blue sphere" | Blue sphere at origin |
| "Delete all cubes" | Removes all cube objects |
| "Add camera at (10, -10, 5)" | Camera looking at origin |
| "Subdivide selected 3 times" | Adds subdivision modifier |
| "Make it metallic gold" | Applies gold material |
| "Create 8 spheres in a circle" | Circular array of spheres |

**More Examples:**
- "Animate selected rotating 360 degrees over 120 frames"
- "Create a procedural tree with 5 branches"
- "Apply glass material with roughness 0.1"
- "Organize all cubes into a collection"
- "Set up 3-point lighting"

---

## Troubleshooting

### "API key not configured"
→ Edit → Preferences → Add-ons → Expand addon → Enter API key

### "requests module not found"  
→ Install in Blender's Python:
```bash
"C:\Program Files\Blender Foundation\Blender 4.4\4.4\python\bin\python.exe" -m pip install requests
```

### Panel not showing
→ Press `N` in 3D Viewport (not other editors)

### Code not executing
→ Enable preview mode → Check console for errors

### Still broken?
→ Click "Test Configuration" → Check console output → [Open issue](https://github.com/suryansh00001/Blender-Extension/issues)

**Common Error Messages:**
- "Import blocked: os" - This is normal! Security feature blocking unsafe code
- "Connection timeout" - Check internet connection or try different provider
- "Request timed out" - Check the API server or increase Timeout in addon
  preferences. The request is cancelled; no generated code is executed.
- "Invalid API key" - Verify key is correct and has credits remaining

---

## Security & Safety

This addon is designed with security-first principles:

### What's Blocked
- **File System:** Cannot read/write files (blocks `os`, `open`, `shutil`, `pathlib`)
- **Network:** Cannot make HTTP requests (blocks `requests`, `urllib`, `socket`)
- **System:** Cannot execute shell commands (blocks `subprocess`, `sys`)
- **Code Execution:** Cannot use `eval()`, `exec()`, or dynamic imports

### What's Allowed
- **Blender API:** Full access to `bpy`, `mathutils`, `bmesh`
- **3D Operations:** Create, modify, delete objects and scenes
- **Materials:** Shader nodes, textures, materials
- **Animation:** Keyframes, curves, constraints
- **Math:** Standard math operations and calculations

### Security Layers
1. **AST Validation** - Code is parsed and analyzed before execution
2. **Import Restrictions** - Only safe modules can be imported
3. **Safe Namespace** - Restricted builtins and globals
4. **Preview Mode** - Review code before execution (recommended)

**⚠️ User Responsibility:** Always use preview mode when testing new commands. Back up important projects before experimenting.

---

## Documentation

### API Provider Comparison

| Provider | Speed | Cost | Best For |
|----------|-------|------|----------|
| **Gemini Flash** | ⚡ Fastest | **FREE** | Quick tasks, testing |
| **Gemini Pro** | Fast | **FREE** | Complex operations |
| **GPT-4** | Medium | $$$ | Most reliable |
| **Claude** | Medium | $$ | Creative tasks |

### Configuration

**API Keys:** Store in Blender preferences or environment variables  
**Preview Mode:** Review code before execution  
**Models and request settings:** Configure in Blender preferences.
Provider key, model, and endpoint fields take precedence over their environment
variables when populated. `LLM_TEMPERATURE`, `LLM_MAX_TOKENS`, `LLM_TIMEOUT`,
and `LLM_DEBUG` override the corresponding request preferences when set.
Debug logging can include prompts and generated code.
The timeout applies to connecting and to inactivity while reading a response,
not the total time a request may take. **Test Configuration** shows the effective
timeout and debug setting but does not contact the API. To exercise a timeout,
send an LLM prompt.

**Environment Variables (optional):**
```bash
export OPENAI_API_KEY="sk-your-key"
export GEMINI_API_KEY="your-key"
export ANTHROPIC_API_KEY="sk-ant-your-key"
```

### Project Structure

```
blender_llm_addon/
├── __init__.py          # Registration & preferences
├── operators.py         # User actions
├── panels.py            # UI interface
├── llm_client.py        # API communication
├── executor.py          # Safe code execution
├── config.py            # Settings management
└── prompts/             # AI instructions
```

**Requirements:** Blender 3.0+ • Python 3.9+ • Internet connection

---

## Contributing

Found a bug? Have an idea? Contributions are welcome!

### How to Contribute

1. **Fork** the repository
2. **Create** a feature branch: `git checkout -b feature/amazing-feature`
3. **Make** your changes and test thoroughly in Blender
4. **Commit** with clear messages: `git commit -m 'Add amazing feature'`
5. **Push** to your branch: `git push origin feature/amazing-feature`
6. **Open** a Pull Request with description of changes

### Contribution Ideas

**Easy (Good First Issues):**
- Documentation improvements
- Example prompts and use cases
- UI text and error message improvements
- Bug fixes with clear reproduction

**Medium:**
- New operator features
- UI/UX enhancements
- Better error handling
- Performance optimizations

**Advanced:**
- New LLM provider integrations
- Local LLM support (Ollama, LM Studio)
- Context memory system
- Multi-step workflow engine

### Code Guidelines

- Follow PEP 8 style for Python code
- Add docstrings to new functions
- Test in multiple Blender versions if possible
- Keep security features intact
- Update documentation for new features

### Reporting Issues

When opening an issue, include:
- Blender version (`Help` → `About Blender`)
- Operating system and version
- AI provider being used
- Complete error message from console
- Steps to reproduce the problem
- Expected vs actual behavior

---

## Roadmap & Future Plans

### Upcoming Releases

**v1.1 (Q2 2026)**
- Local LLM support (Ollama, LM Studio)
- Code history and favorites system
- Batch operations for multiple objects
- Custom keyboard shortcuts
- Improved error messages

**v1.2 (Q3 2026)**
- Multi-step workflow builder
- Template library for common tasks
- Voice input support
- CVersion History

### v1.0.0 (January 20, 2026) - Initial Release

**Features:**
- Multi-provider LLM support (OpenAI, Anthropic, Gemini, Custom)
- Natural language to Python code generation
- Code preview mode with execution control
- Comprehensive security validation system
- API key management in Blender preferences
- Quick actions (copy, clear, test configuration)
- Production-grade system prompts
- Native UI integration in 3D Viewport

**Security:**
- AST-based code validation
- Import restrictions (whitelist/blacklist)
- Safe execution environment
- Blocks file system, network, and system operations

**Documentation:**
- Complete README with examples
- Installation and setup guides
- Troubleshooting section
- Security documentation

### Long-term Vision

Transform this into a true conversational AI assistant where you can:
- Have natural conversations about your 3D work
- Refine results through dialogue ("make it bigger", "change the color")
- Get suggestions and creative ideas from the AI
- Build complex scenes step-by-step with guidance
- Learn Blender through interactive teaching

**Community Features:**
- Shared prompt library
- User-contributed templates
- Video tutorials and examples
- Plugin marketplace for extensions

Want to contribute to these features? Check the [Contributing](#contributing) section!

---

## Changelog

**v1.0.0 (2026-01-20)** - Initial release  
- Multi-provider LLM support (OpenAI, Anthropic, Gemini, Custom)
- Natural language to Python code generation
- Code preview mode
- Security validation system
- API key management in preferences

Full history: [CHANGELOG.md](CHANGELOG.md)

---

## License

MIT License - Free to use, modify, distribute.

```
Copyright (c) 2026 Suryansh
```

See [LICENSE](LICENSE) for full text.

---

## About

**Author & Creator:** [Suryansh](https://github.com/suryansh00001)

A developer passionate about AI, 3D graphics, and making powerful tools accessible to everyone. This project was built from scratch to bridge the gap between natural language and Blender's Python API.

**Connect:**
- GitHub: [@suryansh00001](https://github.com/suryansh00001)
- Repository: [Blender-Extension](https://github.com/suryansh00001/Blender-Extension)

**Special Thanks:** Blender Foundation • OpenAI • Anthropic • Google • All contributors

---

## Links

[Report Bug](https://github.com/suryansh00001/Blender-Extension/issues) • [Request Feature](https://github.com/suryansh00001/Blender-Extension/issues) • [Discussions](https://github.com/suryansh00001/Blender-Extension/discussions) • [Wiki](https://github.com/suryansh00001/Blender-Extension/wiki)

---

**⭐ Star this repo if you find it useful!**

*Made with ❤️ by Suryansh for the Blender community*

© 2026 Suryansh. Licensed under MIT.
