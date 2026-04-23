# PLT Patcher Autostart Global Config Design

## 背景

`8c87fb50a651a5ff4aac84432e2aee55c944d444` 为 `plt_patcher.py` 增加了 autostart 开关，并通过 IDA netnode 将设置保存到当前 IDB。这个模型对 PltPatcher 不合适，因为该插件通常只需要在打开数据库时执行一次，per-IDB settings 不具备实际产品意义。

本设计将 autostart 设置改为当前机器当前用户范围内全局生效，避免配置随 IDB 分散保存。

## 目标

- 将 `autostart` 从 per-IDB netnode 迁移到当前用户全局配置文件。
- 保持默认行为不变：没有配置或读取失败时默认启用 autostart。
- 同时兼容 IDA 7.0 与 IDA 9.0+。
- 配置层失败不能影响插件加载、手动运行或 PLT patch 主逻辑。

## 非目标

- 不迁移旧 netnode 数据。
- 不新增除 `autostart` 之外的配置项。
- 不拆分 `plt_patcher.py` 为多文件模块。
- 不重构 PLT patch 主逻辑。
- 不引入第三方依赖。

## 配置位置

配置文件放在当前用户的 IDA 用户目录下，文件名建议为 `plt_patcher.json`。该位置符合“当前机器当前用户全局”的语义，并且不会污染单个 IDB。

路径解析通过兼容函数完成，按顺序尝试：

1. `idaapi.get_user_idadir()`
2. `ida_diskio.get_user_idadir()`
3. 基于环境变量或用户目录的保底路径

不硬依赖单个 IDA API，避免 IDA 7.0 与 9.0+ 的模块差异影响插件可用性。

## 配置格式

配置文件使用 JSON，保持单文件、单键值：

```json
{
  "autostart": true
}
```

读取规则：

- 文件不存在时返回默认值 `True`。
- 文件无法读取、JSON 损坏、字段缺失或字段类型非法时返回默认值 `True`。
- 读取失败只打印轻量提示，不阻塞插件初始化。

写入规则：

- 用户通过配置菜单切换 autostart 时写入 `autostart`。
- 写入失败时保留当前 IDA 会话中的内存状态，并打印未能持久化的提示。
- 写入失败不影响手动执行 `Patch Plt Section`。

## 运行时行为

插件初始化流程保持现有边界：

1. 如果当前文件类型不是 `ELF64`，继续返回 `idaapi.PLUGIN_SKIP`。
2. 如果是 `ELF64`，读取当前用户全局 autostart 配置。
3. 注册配置菜单。
4. 挂载 UI hook。
5. `ready_to_run()` 中根据 `self.autostart` 决定是否自动调用 `run(0)`。

配置菜单继续放在 `Edit -> Plugins -> PLT Patcher Configuration`。对话框文案应表达全局语义，例如说明该设置对当前用户打开的所有数据库生效，而不是只对当前数据库生效。

## 错误处理

配置层遵循降级优先原则：

- 读取失败降级为默认启用 autostart。
- 写入失败不回滚本次会话内的开关状态。
- 路径解析失败时使用保底用户目录。
- 所有配置错误只做轻量日志输出，不弹出额外复杂 UI。

主功能与配置功能隔离：配置异常最多影响“下次启动是否记住开关”，不能影响 PLT patch 的执行能力。

## 实现范围

预计只修改 `plt_patcher.py`：

- 删除 `ida_netnode` import。
- 删除 `NETNODE_AUTOSTART`、`_get_autostart()` 与 `_set_autostart()` 的 netnode 实现。
- 新增用户配置路径解析函数。
- 新增 JSON 配置读取函数。
- 新增 JSON 配置写入函数。
- 更新配置菜单文案为当前用户全局语义。
- 保持 PLT patch 核心逻辑不变。

## 验证策略

本改动属于局部行为调整，采用定向验证即可：

- 无配置文件时，读取结果应为 `autostart=True`。
- 配置文件包含 `{"autostart": false}` 时，读取结果应为 `False`。
- 配置文件损坏或字段非法时，读取结果应回退为 `True`。
- 用户切换菜单后，应写入当前用户全局配置文件。
- 配置读写失败不应阻塞插件初始化或手动 patch。

若无法在本地同时验证 IDA 7.0 与 9.0+，实现中应通过兼容路径解析和异常降级降低版本差异风险，并在交付说明中明确实际验证范围。

## 已确认决策

当前设计已确认以下决策：

- 全局范围为当前机器当前用户。
- 配置不存在或损坏时默认启用 autostart。
- 不迁移旧 netnode 数据。
- 使用兼容层处理 IDA 7.0 与 9.0+ 的用户配置目录差异。
