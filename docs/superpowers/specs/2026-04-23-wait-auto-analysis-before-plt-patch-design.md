# PLT Patcher Auto-Analysis Wait Design

## 背景

`plt_patcher.py` 当前在 UI ready 后，如果 `autostart` 启用，会从 `PltPatcherUIHooks.ready_to_run()` 直接调用 `self.plugin.run(0)`。`ready_to_run()` 只能说明 IDA UI 已进入可运行状态，不保证 IDA 自动分析已经完成。

当 `patch_plt()` 在自动分析未完成时执行，可能在写入 `.got.plt` 并调用 `idaapi.add_dref()` 时触发如下错误：

```text
bad call add_dref (from = xxxx, to = xxxx): no defined item at `from`
```

根因是 `.got.plt` 相关地址尚未被 IDA 定义为可安全添加 data reference 的 item。修复方向不是改变 PLT patch 主逻辑，而是在进入 patch 前保证 IDA 自动分析完成。

## 目标

- 在执行 `patch_plt()` 前等待 IDA 自动分析完成。
- 同时覆盖 `autostart` 和用户手动执行菜单两条入口。
- 兼容 IDA 7.0 与当前 IDA 版本。
- 保持 `patch_plt()` 的核心 PLT/GOT 修补逻辑不变。
- 避免引入异步状态机、timer 或多次触发保护等额外复杂度。

## 非目标

- 不重构 `patch_plt()` 的重定位解析、extern 查找或 thunk 标记逻辑。
- 不改变 `autostart` 配置的读写语义。
- 不新增第三方依赖。
- 不新增后台 timer 或 `IDB_Hooks.auto_empty` 事件驱动流程。
- 不为 IDA 6.x 提供兼容。

## API 兼容性

本设计使用 `ida_auto` 模块中的自动分析 API：

- `ida_auto.auto_is_ok()`
- `ida_auto.auto_wait()`

Hex-Rays 官方 IDAPython 文档将这些函数列为正式 API。Hex-Rays IDA 7.4 迁移指南说明，新的 `ida_*` API 自 IDA 7.0 起已经内置，因此该设计满足仓库 README 中的 IDA 7.7 与 9.0 测试范围，也覆盖本次明确关心的 IDA 7.0。

## 运行时行为

新增一个小型等待函数，例如 `_wait_for_auto_analysis()`：

1. 调用 `ida_auto.auto_is_ok()` 检查自动分析是否已经完成。
2. 如果已经完成，直接返回，不输出额外等待日志。
3. 如果尚未完成，打印等待提示。
4. 调用 `ida_auto.auto_wait()`，阻塞直到 IDA 自动分析完成。
5. 返回后由调用方继续执行 `patch_plt()`。

`PltPatcher.run()` 成为统一入口：

1. 打印现有开始日志。
2. 调用 `_wait_for_auto_analysis()`。
3. 调用 `patch_plt()`。
4. 打印现有完成日志。

`PltPatcherUIHooks.ready_to_run()` 继续只负责：

- 挂载配置菜单。
- 在 `autostart` 启用时调用 `self.plugin.run(0)`。
- 解除 UI hook。

这样 autostart 和手动菜单都经过同一条等待路径，避免两个入口行为分裂。

## 错误处理

`ida_auto.auto_wait()` 是 IDA 自动分析流程的标准等待点，正常情况下不需要额外恢复逻辑。若 IDA 内部分析失败或用户环境异常，等待函数不吞掉异常，保持问题可见，避免误报 patch 成功。

等待期间会阻塞当前执行入口。对于 autostart，这是期望行为，因为 patch 依赖分析完成；对于手动执行，这是安全优先的行为，避免用户在分析未完成时手动触发同类错误。

## 实现范围

预计只修改 `plt_patcher.py`：

- 新增 `import ida_auto`。
- 新增 `_wait_for_auto_analysis()`。
- 修改 `PltPatcher.run()`，在 `patch_plt()` 前调用等待函数。

不修改 `README.md`，因为本次行为属于内部执行时序修复，不改变插件安装方式或用户可见配置模型。

## 验证策略

本改动属于局部 bug 修复，采用定向验证：

- 静态检查确认 `ida_auto` 已导入且等待函数只在 `run()` 中调用。
- 在 IDA 中打开 ELF64 样本并启用 autostart，确认自动分析未完成时不会提前进入 `patch_plt()`。
- 在 IDA 中手动执行 `Edit -> Plugins -> Patch Plt Section`，确认手动入口同样会等待自动分析完成。
- 确认自动分析已完成时，手动执行不会产生额外明显等待。

若当前开发环境无法直接启动 IDA，则交付说明中必须明确未做运行时验证，只报告静态检查结果。

## 已确认决策

- 等待逻辑覆盖 autostart 与手动菜单两个入口。
- 使用 `ida_auto.auto_is_ok()` 与 `ida_auto.auto_wait()`。
- 兼容目标包含 IDA 7.0。
- 不采用 `IDB_Hooks.auto_empty` 或 timer 轮询方案。
- 不改变 `patch_plt()` 主逻辑。
