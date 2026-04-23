# MIT License
# 
# Copyright (c) 2025 GAMMACASE
# https://github.com/GAMMACASE/PltPatcher

import json
import os

import idc
import idaapi
import idautils
import ida_auto
import ida_segment
import ida_kernwin

try:
	import ida_diskio
except ImportError:
	ida_diskio = None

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

CONFIG_ACTION_ID = "plt_patcher:configure"
CONFIG_ACTION_LABEL = "PLT Patcher Configuration"

class PltPatcherConfigHandler(idaapi.action_handler_t):
	def __init__(self, plugin):
		idaapi.action_handler_t.__init__(self)
		self.plugin = plugin

	def activate(self, ctx):
		current = self.plugin.autostart
		result = ida_kernwin.ask_yn(
			1 if current else 0,
			"Auto-patch PLT section when this user opens ELF64 databases?"
		)
		if result == -1:  # cancelled
			return 0
		new_autostart = result == 1
		if new_autostart != current:
			self.plugin.autostart = new_autostart
			saved = _set_autostart(new_autostart)
			print(f"[PltPatcher] Autostart {'enabled' if new_autostart else 'disabled'}")
			if not saved:
				print("[PltPatcher] Autostart change applies to this session only")
		return 1

	def update(self, ctx):
		return idaapi.AST_ENABLE_ALWAYS

class PltPatcherUIHooks(ida_kernwin.UI_Hooks):
	"""Defers menu attachment and autostart until the UI is fully ready."""

	def __init__(self, plugin):
		super().__init__()
		self.plugin = plugin

	def ready_to_run(self):
		ida_kernwin.attach_action_to_menu(
			"Edit/Plugins/", CONFIG_ACTION_ID, idaapi.SETMENU_APP
		)
		if self.plugin.autostart:
			print("[PltPatcher] Auto-patching PLT section...")
			self.plugin.run(0)
		self.unhook()

def _wait_for_auto_analysis():
	if ida_auto.auto_is_ok():
		return

	print("[PltPatcher] Waiting for IDA auto-analysis to finish...")
	ida_auto.auto_wait()

def get_dynamic_struct():
	if get_dynamic_struct.dyn_data is None:
		phoff = idaapi.get_qword(idaapi.inf_get_min_ea() + 0x20) + idaapi.inf_get_min_ea()
		phnum = idaapi.get_word(idaapi.inf_get_min_ea() + 0x38)
		phentsize = idaapi.get_word(idaapi.inf_get_min_ea() + 0x36)
		for i in range(phnum):
			p_type = idaapi.get_dword(phoff + phentsize * i)
			if p_type == 2: # PY_DYNAMIC
				dyn_addr = idaapi.get_qword(phoff + phentsize * i + 0x10)
				dyn_size = idaapi.get_qword(phoff + phentsize * i + 0x18)
				get_dynamic_struct.dyn_data = (dyn_addr, dyn_size)

	return get_dynamic_struct.dyn_data
get_dynamic_struct.dyn_data = None

def find_dynamic_entry(search_tag):
	dyn, dyn_size = get_dynamic_struct()
	for i in range(0, dyn_size, 16):
		tag = idaapi.get_qword(dyn + i)
		ptr = idaapi.get_qword(dyn + i + 8)

		if tag == 0 and ptr == 0:
			break
		
		if tag == search_tag:
			return ptr
	return None

def read_string(ea):
	return idaapi.get_strlit_contents(ea, -1, idaapi.STRTYPE_C).decode('utf-8')

def find_func_in_extern(name):
	seg = idaapi.get_segm_by_name("extern")

	if not seg:
		return None
	
	ea = seg.start_ea
	while ea < seg.end_ea:
		if idc.get_func_name(ea) == name:
			return ea
		ea = idc.next_head(ea)
	
	return None

def add_extern_entry(name):
	seg = idaapi.get_segm_by_name("extern")
	
	if not seg:
		return None

	target_ea = seg.end_ea
	idaapi.set_segm_end(seg.start_ea, seg.end_ea + 8, ida_segment.SEGMOD_KEEP)

	idaapi.put_qword(target_ea, 0)

	if idaapi.add_func(target_ea):
		idaapi.set_name(target_ea, name, idaapi.SN_FORCE)
		return target_ea
	
	return None

def patch_plt():
	jmprel = find_dynamic_entry(0x17)
	strtab = find_dynamic_entry(0x5)
	symtab = find_dynamic_entry(0x6)
	relsz = find_dynamic_entry(0x2)

	if jmprel is None:
		print("!!! Failed to find 'DT_JMPREL' in '_DYNAMIC'")
		return
	if strtab is None:
		print("!!! Failed to find 'DT_STRTAB' in '_DYNAMIC'")
		return
	if symtab is None:
		print("!!! Failed to find 'DT_SYMTAB' in '_DYNAMIC'")
		return
	if relsz is None:
		rel_seg = idaapi.getseg(jmprel)
		relsz = rel_seg.end_ea - jmprel

	for i in range(0, relsz, 24):
		got_plt_offs = idaapi.get_qword(jmprel + i)
		type = idaapi.get_dword(jmprel + i + 0x8)
		sym_offs = idaapi.get_dword(jmprel + i + 0xC)

		if type == 7:
			sym_name_offs = idaapi.get_dword(symtab + sym_offs * 0x18)
			func_name = read_string(strtab + sym_name_offs)

			# Attempt to lookup function in case it's already exists
			target_ea = idc.get_name_ea_simple(func_name)

			if target_ea == idc.BADADDR:
				# Do additional lookup in extern segment in case previous lookup failed
				target_ea = find_func_in_extern(func_name)

				# If it's still not found, add new extern entry
				if target_ea is None:
					target_ea = add_extern_entry(func_name)

			idc.set_name(got_plt_offs, f'{func_name}_ptr', idaapi.SN_FORCE)

			if target_ea is not None:
				# Skip if .got.plt entry already points to the target
				if idaapi.get_qword(got_plt_offs) == target_ea:
					continue

				# Patch .got.plt entry to point to extern function
				idaapi.put_qword(got_plt_offs, target_ea)
				idaapi.add_dref(got_plt_offs, target_ea, idaapi.dr_O)

				tinfo = idaapi.tinfo_t()

				# Rename and mark as thunk all references to this plt entry
				for addr in idautils.DataRefsTo(got_plt_offs):
					idaapi.add_cref(addr, target_ea, idaapi.fl_CN)
					ref_func = idaapi.get_func(addr)
					if ref_func:
						idc.set_name(ref_func.start_ea, f'_{func_name}', idaapi.SN_FORCE)
						idc.set_func_flags(ref_func.start_ea, ref_func.flags | idaapi.FUNC_THUNK)

					if idaapi.get_tinfo(tinfo, addr):
						idaapi.set_tinfo(target_ea, tinfo, idaapi.TINFO_DEFINITE)
			else:
				print(f'!!! Failed to find/create {got_plt_offs:x} [{func_name}] function in exports')

class PltPatcher(idaapi.plugin_t):
	flags = idaapi.PLUGIN_FIX
	comment = 'Plt Patcher'
	help = 'Patches plt sections when IDA fails'
	wanted_name = 'Patch Plt Section'

	def init(self):
		if 'ELF64' not in idaapi.get_file_type_name():
			return idaapi.PLUGIN_SKIP

		self.autostart = _get_autostart()

		ida_kernwin.register_action(
			ida_kernwin.action_desc_t(
				CONFIG_ACTION_ID,
				CONFIG_ACTION_LABEL,
				PltPatcherConfigHandler(self),
			)
		)

		self._ui_hooks = PltPatcherUIHooks(self)
		self._ui_hooks.hook()

		if self.autostart:
			print('[PltPatcher] Plugin loaded, PLT will be auto-patched')
		else:
			print('[PltPatcher] Plugin loaded, use Edit -> Plugins -> Patch Plt Section to run manually')

		return idaapi.PLUGIN_KEEP

	def run(self, arg):
		print('Starting patching plt section...')

		_wait_for_auto_analysis()
		patch_plt()

		print('Plt patcher finished.')

	def term(self):
		if hasattr(self, '_ui_hooks'):
			self._ui_hooks.unhook()
		ida_kernwin.unregister_action(CONFIG_ACTION_ID)


def PLUGIN_ENTRY():
	return PltPatcher()
