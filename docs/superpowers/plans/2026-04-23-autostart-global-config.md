# PLT Patcher Autostart Global Config Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the PLT Patcher autostart preference from per-IDB netnode storage to a current-user global config file.

**Architecture:** Keep the plugin as a single-file IDAPython plugin. Replace the netnode-backed preference helpers with a small JSON config layer that resolves the current user's IDA config directory through compatibility fallbacks and degrades to `autostart=True` on failures.

**Tech Stack:** IDAPython, Python standard library `json` and `os`, IDA 7.0 through 9.0+ compatibility APIs.

---

## File Structure

- Modify: `plt_patcher.py`
  - Remove the `ida_netnode` import and per-IDB storage helpers.
  - Add standard library imports for JSON config persistence.
  - Add user config path resolution and autostart read/write helpers.
  - Update the configuration menu prompt to describe current-user global scope.
- Reference: `docs/superpowers/specs/2026-04-23-autostart-global-config-design.md`
  - Use as the accepted design source.

No new runtime module is created. The repo currently keeps plugin code in one file, and this change is small enough to preserve that structure.

## Task 1: Replace Netnode Storage With User Config Helpers

**Files:**
- Modify: `plt_patcher.py:6-25`

- [ ] **Step 1: Update imports**

Replace the top import block:

```python
import idc
import idaapi
import idautils
import ida_segment
import ida_netnode
import ida_kernwin
```

with:

```python
import json
import os

import idc
import idaapi
import idautils
import ida_segment
import ida_kernwin
```

- [ ] **Step 2: Replace netnode constants and helpers**

Replace:

```python
NETNODE_AUTOSTART = "$ plt_patcher.autostart"

def _get_autostart():
	"""Read the autostart preference from the IDB. Defaults to True."""
	node = ida_netnode.netnode(NETNODE_AUTOSTART)
	val = node.altval(0)  # 0 = not set (defaults True), 1 = off, 2 = on
	return val != 1

def _set_autostart(enabled):
	"""Persist the autostart preference into the IDB."""
	node = ida_netnode.netnode(NETNODE_AUTOSTART, 0, True)
	node.altset(0, 1 if not enabled else 2)
```

with:

```python
CONFIG_FILENAME = "plt_patcher.json"
DEFAULT_AUTOSTART = True

def _get_user_idadir():
	for module in (idaapi, globals().get("ida_diskio")):
		if module is None:
			continue
		getter = getattr(module, "get_user_idadir", None)
		if getter is None:
			continue
		try:
			user_dir = getter()
		except Exception as exc:
			print(f"[PltPatcher] Failed to query IDA user directory: {exc}")
			continue
		if user_dir:
			return user_dir

	user_dir = os.environ.get("IDAUSR")
	if user_dir:
		return user_dir

	return os.path.join(os.path.expanduser("~"), ".idapro")

def _get_config_path():
	return os.path.join(_get_user_idadir(), CONFIG_FILENAME)

def _get_autostart():
	"""Read the autostart preference from the current-user config."""
	path = _get_config_path()
	try:
		with open(path, "r", encoding="utf-8") as config_file:
			config = json.load(config_file)
	except FileNotFoundError:
		return DEFAULT_AUTOSTART
	except Exception as exc:
		print(f"[PltPatcher] Failed to read config '{path}': {exc}")
		return DEFAULT_AUTOSTART

	autostart = config.get("autostart")
	if isinstance(autostart, bool):
		return autostart

	print(f"[PltPatcher] Invalid autostart config in '{path}', using default")
	return DEFAULT_AUTOSTART

def _set_autostart(enabled):
	"""Persist the autostart preference into the current-user config."""
	path = _get_config_path()
	try:
		config_dir = os.path.dirname(path)
		if config_dir:
			os.makedirs(config_dir, exist_ok=True)
		with open(path, "w", encoding="utf-8") as config_file:
			json.dump({"autostart": bool(enabled)}, config_file, indent=2)
			config_file.write("\n")
	except Exception as exc:
		print(f"[PltPatcher] Failed to persist autostart config '{path}': {exc}")
		return False

	return True
```

- [ ] **Step 3: Add `ida_diskio` compatibility import**

Add this optional import after `import ida_kernwin`:

```python
try:
	import ida_diskio
except ImportError:
	ida_diskio = None
```

This keeps IDA 7.0 and 9.0+ compatibility without hard-failing if the module is unavailable.

- [ ] **Step 4: Review helper behavior**

Confirm these helper outcomes by reading the code:

- Missing config file returns `DEFAULT_AUTOSTART`.
- Invalid JSON returns `DEFAULT_AUTOSTART` and logs a message.
- Non-boolean `autostart` returns `DEFAULT_AUTOSTART` and logs a message.
- Write failure returns `False` and logs a message.
- No netnode API remains in the config path.

## Task 2: Update Configuration Menu Semantics

**Files:**
- Modify: `plt_patcher.py:32-47`

- [ ] **Step 1: Update the prompt text**

Replace:

```python
result = ida_kernwin.ask_yn(
	1 if current else 0,
	"Auto-patch PLT section when IDA opens this database?"
)
```

with:

```python
result = ida_kernwin.ask_yn(
	1 if current else 0,
	"Auto-patch PLT section when this user opens ELF64 databases?"
)
```

- [ ] **Step 2: Handle failed persistence explicitly**

Replace:

```python
if new_autostart != current:
	self.plugin.autostart = new_autostart
	_set_autostart(new_autostart)
	print(f"[PltPatcher] Autostart {'enabled' if new_autostart else 'disabled'}")
```

with:

```python
if new_autostart != current:
	self.plugin.autostart = new_autostart
	saved = _set_autostart(new_autostart)
	print(f"[PltPatcher] Autostart {'enabled' if new_autostart else 'disabled'}")
	if not saved:
		print("[PltPatcher] Autostart change applies to this session only")
```

- [ ] **Step 3: Confirm unchanged behavior**

Confirm these behavior boundaries by reading the code:

- Canceling the dialog still returns `0`.
- Runtime `self.plugin.autostart` changes immediately after user confirmation.
- A write failure does not block the current session's new setting.
- The manual `Patch Plt Section` action remains unaffected.

## Task 3: Remove Per-IDB References and Verify Static Consistency

**Files:**
- Modify: `plt_patcher.py`

- [ ] **Step 1: Search for old storage references**

Run:

```bash
rg -n "ida_netnode|NETNODE_AUTOSTART|netnode|this database|per-IDB|IDB" plt_patcher.py
```

Expected: no matches for `ida_netnode`, `NETNODE_AUTOSTART`, `netnode`, or `this database`.

- [ ] **Step 2: Compile the plugin for syntax**

Run:

```bash
python3 -m py_compile plt_patcher.py
```

Expected: command exits with status `0` and prints no output.

- [ ] **Step 3: Inspect focused diff**

Run:

```bash
git diff -- plt_patcher.py
```

Expected diff characteristics:

- Removes `ida_netnode`.
- Adds only `json`, `os`, optional `ida_diskio`, and config helper logic.
- Does not change `patch_plt()` behavior.
- Updates only the autostart configuration prompt and persistence path.

## Task 4: Optional Local Stub Verification

**Files:**
- Modify: none

This repository does not include a test suite, and the plugin depends on IDA modules. If explicit verification is requested, use a temporary Python snippet that stubs IDA modules before importing `plt_patcher.py`.

- [ ] **Step 1: Run missing-config default check**

Run:

```bash
tmpdir="$(mktemp -d)" && tmpdir="$tmpdir" python3 - <<'PY'
import os
import sys
import types

tmpdir = os.environ["tmpdir"]

idaapi = types.ModuleType("idaapi")
idaapi.plugin_t = object
idaapi.action_handler_t = object
idaapi.PLUGIN_FIX = 4
idaapi.get_user_idadir = lambda: tmpdir

ida_kernwin = types.ModuleType("ida_kernwin")
ida_kernwin.UI_Hooks = object

for name in ("idc", "idautils", "ida_segment"):
	sys.modules[name] = types.ModuleType(name)
sys.modules["idaapi"] = idaapi
sys.modules["ida_kernwin"] = ida_kernwin

import plt_patcher

assert plt_patcher._get_autostart() is True
print("missing config defaults to true")
PY
```

Expected: prints `missing config defaults to true`.

- [ ] **Step 2: Run persisted false check**

Run:

```bash
tmpdir="$(mktemp -d)" && tmpdir="$tmpdir" python3 - <<'PY'
import json
import os
import sys
import types

tmpdir = os.environ["tmpdir"]

idaapi = types.ModuleType("idaapi")
idaapi.plugin_t = object
idaapi.action_handler_t = object
idaapi.PLUGIN_FIX = 4
idaapi.get_user_idadir = lambda: tmpdir

ida_kernwin = types.ModuleType("ida_kernwin")
ida_kernwin.UI_Hooks = object

for name in ("idc", "idautils", "ida_segment"):
	sys.modules[name] = types.ModuleType(name)
sys.modules["idaapi"] = idaapi
sys.modules["ida_kernwin"] = ida_kernwin

import plt_patcher

with open(os.path.join(tmpdir, "plt_patcher.json"), "w", encoding="utf-8") as config_file:
	json.dump({"autostart": False}, config_file)

assert plt_patcher._get_autostart() is False
print("persisted false is honored")
PY
```

Expected: prints `persisted false is honored`.

- [ ] **Step 3: Run invalid-config fallback check**

Run:

```bash
tmpdir="$(mktemp -d)" && tmpdir="$tmpdir" python3 - <<'PY'
import os
import sys
import types

tmpdir = os.environ["tmpdir"]

idaapi = types.ModuleType("idaapi")
idaapi.plugin_t = object
idaapi.action_handler_t = object
idaapi.PLUGIN_FIX = 4
idaapi.get_user_idadir = lambda: tmpdir

ida_kernwin = types.ModuleType("ida_kernwin")
ida_kernwin.UI_Hooks = object

for name in ("idc", "idautils", "ida_segment"):
	sys.modules[name] = types.ModuleType(name)
sys.modules["idaapi"] = idaapi
sys.modules["ida_kernwin"] = ida_kernwin

import plt_patcher

with open(os.path.join(tmpdir, "plt_patcher.json"), "w", encoding="utf-8") as config_file:
	config_file.write("{")

assert plt_patcher._get_autostart() is True
print("invalid config falls back to true")
PY
```

Expected: prints `invalid config falls back to true`.

## Task 5: Documentation and Handoff

**Files:**
- Modify: none

- [ ] **Step 1: Keep README unchanged**

Do not modify `README.md` in this patch. The accepted spec defines the implementation as a focused `plt_patcher.py` change, and the existing README does not document the current per-IDB autostart behavior.

- [ ] **Step 2: Check final worktree state**

Run:

```bash
git status --short
```

Expected: only intentional files are modified or added.

- [ ] **Step 3: Prepare commit only if requested**

Do not commit automatically. If the user explicitly asks for a commit, use:

```bash
git add plt_patcher.py docs/superpowers/specs/2026-04-23-autostart-global-config-design.md docs/superpowers/plans/2026-04-23-autostart-global-config.md
git commit -m "fix: 将 autostart 改为用户全局配置"
```

## Self-Review

- Spec coverage: the plan covers global current-user config, default `True`, IDA 7.0/9.0+ compatible directory lookup, read/write failure degradation, menu wording, and non-migration of netnode data.
- Scope check: the plan keeps runtime changes focused on `plt_patcher.py`; README remains unchanged.
- Placeholder scan: no implementation step relies on undefined placeholders.
- Type consistency: helper names are consistently `_get_user_idadir()`, `_get_config_path()`, `_get_autostart()`, and `_set_autostart(enabled)`.
