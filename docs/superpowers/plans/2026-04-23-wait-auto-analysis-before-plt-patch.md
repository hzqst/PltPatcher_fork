# PLT Patcher Auto-Analysis Wait Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ensure `patch_plt()` only runs after IDA auto-analysis has completed, for both autostart and manual execution.

**Architecture:** Keep the plugin as a single-file IDAPython plugin and fix the bug at the execution boundary instead of changing PLT patch internals. Add a small `ida_auto`-based wait helper and call it from the unified `PltPatcher.run()` entry so both launch paths share the same timing guarantee.

**Tech Stack:** IDAPython, `ida_auto`, existing `idaapi` / `ida_kernwin` plugin hooks, Python standard library.

---

## File Structure

- Modify: `plt_patcher.py`
  - Add `ida_auto` import.
  - Add a focused `_wait_for_auto_analysis()` helper.
  - Update `PltPatcher.run()` to wait before calling `patch_plt()`.
- Reference: `docs/superpowers/specs/2026-04-23-wait-auto-analysis-before-plt-patch-design.md`
  - Use as the accepted design source.

No new runtime modules or test files are needed. The repository already keeps plugin logic in `plt_patcher.py`, and this fix is small enough to stay within that boundary.

## Task 1: Add Auto-Analysis Wait Helper

**Files:**
- Modify: `plt_patcher.py:9-13`
- Modify: `plt_patcher.py:126-140`

- [ ] **Step 1: Add the `ida_auto` import**

Replace the current import block:

```python
import idc
import idaapi
import idautils
import ida_segment
import ida_kernwin
```

with:

```python
import idc
import idaapi
import ida_auto
import idautils
import ida_segment
import ida_kernwin
```

- [ ] **Step 2: Add the wait helper before `get_dynamic_struct()`**

Insert this helper immediately before `def get_dynamic_struct():`:

```python
def _wait_for_auto_analysis():
	if ida_auto.auto_is_ok():
		return

	print("[PltPatcher] Waiting for IDA auto-analysis to finish...")
	ida_auto.auto_wait()
```

- [ ] **Step 3: Verify helper boundaries by reading the code**

Confirm these outcomes in the edited file:

- The helper only depends on `ida_auto`.
- The helper does not use timers, hooks, or extra plugin state.
- The helper prints a wait message only when auto-analysis is still running.
- The helper returns immediately when auto-analysis is already complete.

## Task 2: Gate `patch_plt()` Through the Unified Run Entry

**Files:**
- Modify: `plt_patcher.py:283-288`

- [ ] **Step 1: Update `PltPatcher.run()` to wait before patching**

Replace:

```python
def run(self, arg):
	print('Starting patching plt section...')

	patch_plt()

	print('Plt patcher finished.')
```

with:

```python
def run(self, arg):
	print('Starting patching plt section...')

	_wait_for_auto_analysis()
	patch_plt()

	print('Plt patcher finished.')
```

- [ ] **Step 2: Confirm both launch paths now share the wait logic**

Run:

```bash
rg -n "def run\\(|_wait_for_auto_analysis\\(|self\\.plugin\\.run\\(0\\)|patch_plt\\(" plt_patcher.py
```

Expected:

- One helper definition for `_wait_for_auto_analysis()`
- One `run()` method that calls `_wait_for_auto_analysis()` before `patch_plt()`
- `PltPatcherUIHooks.ready_to_run()` still calls `self.plugin.run(0)`
- No new direct autostart-to-`patch_plt()` path is introduced

- [ ] **Step 3: Confirm scope stayed narrow**

Inspect the edited sections and verify:

- `ready_to_run()` still only attaches the menu, optionally calls `run(0)`, and unhooks.
- `patch_plt()` logic stays unchanged.
- No autostart config code is modified.

## Task 3: Perform Focused Verification

**Files:**
- Modify: `plt_patcher.py`

- [ ] **Step 1: Run a syntax-only compile check**

Run:

```bash
python3 -m py_compile plt_patcher.py
```

Expected: command exits with status `0` and prints no output.

- [ ] **Step 2: Inspect the focused diff**

Run:

```bash
git diff -- plt_patcher.py
```

Expected diff characteristics:

- Adds `ida_auto`
- Adds only one small wait helper
- Updates only `run()` to call the helper before `patch_plt()`
- Does not change relocation parsing, extern creation, thunk marking, or config persistence

- [ ] **Step 3: Manually verify autostart behavior in IDA**

Manual check in IDA:

1. Open an `ELF64` sample where auto-analysis is still active.
2. Keep `autostart` enabled.
3. Confirm the plugin prints the normal start log.
4. Confirm the plugin waits for analysis completion before entering `patch_plt()`.
5. Confirm the previous `bad call add_dref ... no defined item at 'from'` error no longer occurs in this scenario.

- [ ] **Step 4: Manually verify menu-triggered behavior in IDA**

Manual check in IDA:

1. Open an `ELF64` sample and trigger `Edit -> Plugins -> Patch Plt Section` before analysis finishes.
2. Confirm the same wait path is used.
3. After analysis completes, confirm patching proceeds normally.
4. Repeat once after analysis is already complete and confirm there is no extra visible wait message.

## Notes for Execution

- Keep this fix surgical; do not refactor `patch_plt()`.
- Do not add `IDB_Hooks.auto_empty`, timers, or background state.
- Do not modify `README.md` in this patch.
- Do not commit automatically. If the user explicitly asks for a commit, use:

```bash
git add plt_patcher.py docs/superpowers/specs/2026-04-23-wait-auto-analysis-before-plt-patch-design.md docs/superpowers/plans/2026-04-23-wait-auto-analysis-before-plt-patch.md
git commit -m "fix: 等待自动分析完成后再执行 PLT patch"
```
