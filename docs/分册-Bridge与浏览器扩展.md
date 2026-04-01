# 分册：Bridge 与浏览器扩展

[返回文档门户](./README.md) | [总册](./总册-系统架构.md)

## 1. 角色与连接模型

Bridge 使用**单个** WebSocket 监听端口（默认 **9333**），两类客户端：

| role | 行为 | 实现位置 |
|------|------|----------|
| `extension` | 首条消息声明身份后保持**长连接**；接收带 `id` 的指令并回复 `id` + `result` 或 `error` | `extension/background.js` |
| `cli` | **短连接**：发送一条 `{ role, method, params? }`，收一条 JSON 后断开 | `scripts/xhs/bridge.py` 的 `_call` |

同一时刻 Bridge 期望**至多一个** extension 连接；未连接时 CLI 请求会收到错误提示（见 `bridge_server.py`）。

## 2. 服务端：`BridgeServer`（`scripts/bridge_server.py`）

- 首包 JSON 必须含 `role`，否则忽略。
- `extension`：`self._extension_ws` 保存连接；异步迭代收包，按 `msg.id` 唤醒对应 CLI 侧的 `Future`。
- `cli`：
  - `method == "ping_server"`：不转发，直接返回 `{"result": {"extension_connected": bool}}`。
  - 其余：生成 `uuid` 写入 `msg.id`，转发给 extension，等待回复（`asyncio.wait_for(..., 90.0)`）。
- extension 断开时：未完成请求以 `ConnectionError` 结束。

## 3. 客户端：`BridgePage._call`（`scripts/xhs/bridge.py`）

- 使用 `websockets.sync.client.connect`，`max_size=50*1024*1024`（大 payload，如截图）。
- `recv(timeout=90)`；连接失败抛出 `CDPError`（沿用历史异常名）。
- 响应若含非空 `error` 字段，转为 `CDPError`。

辅助方法：

- `is_server_running()`：发 `ping_server`，能收到带 `result` 的响应即认为服务存活。
- `is_extension_connected()`：`ping_server` 的 `result.extension_connected`。

## 4. `method` 与 Python API 对照

Python `BridgePage` 方法名与发往扩展的 `method` 字符串一致（节选）：

| method | 主要 params | 说明 |
|--------|-------------|------|
| `navigate` | `url` | `chrome.tabs.update` |
| `wait_for_load` | `timeout`（毫秒） | 等待 tab `complete` |
| `wait_dom_stable` | `timeout`, `interval` | 正文 HTML 长度稳定 |
| `evaluate` | `expression` | MAIN world 内 `Function` 执行 |
| `has_element` | `selector` | |
| `wait_for_selector` | `selector`, `timeout` | |
| `get_elements_count` | `selector` | |
| `get_element_text` | `selector` | |
| `get_element_attribute` | `selector`, `attr` | |
| `get_scroll_top` | — | |
| `get_viewport_height` | — | |
| `click_element` | `selector` | MAIN world `domExecutor` |
| `input_text` | `selector`, `text` | |
| `input_content_editable` | `selector`, `text` | |
| `set_file_input` | `selector`, `files`（绝对路径列表） | **Debugger 路径**：`chrome.debugger` + `DOM.setFileInputFiles` |
| `screenshot_element` | `selector`, `padding` | 实现上可走可见区域截图（见扩展） |
| `scroll_by` / `scroll_to` / `scroll_to_bottom` | 坐标或空 | |
| `scroll_element_into_view` / `scroll_nth_element_into_view` | `selector`, `index?` | |
| `press_key` / `type_text` / `mouse_move` / `mouse_click` / `dispatch_wheel_event` | 各对应字段 | |
| `remove_element` / `hover_element` / `select_all_text` | `selector` | |
| `get_cookies` | `domain`（可选） | `chrome.cookies.getAll` |

完整列表以 `scripts/xhs/bridge.py` 与 `extension/background.js` 的 `handleCommand` / `domExecutor` / `mainWorldExecutor` 为准。扩展内若存在尚未在 `BridgePage` 暴露的 `mainWorld` 能力，需在 `bridge.py` 增加包装方法后才能在 Python 侧调用。

**截图**：`screenshot_element` 传入的 `selector`/`padding` 由 Python 侧 API 保留；当前扩展实现为 **`captureVisibleTab` 整页可见区域**，与元素裁剪无关，以 `background.js` 为准。

## 5. 扩展：`manifest.json` 权限与站点

- **permissions**：`tabs`, `cookies`, `scripting`, `alarms`, `debugger`
- **host_permissions**：`https://www.xiaohongshu.com/*`, `https://xiaohongshu.com/*`, `https://creator.xiaohongshu.com/*`, `ws://localhost/*`
- **background**：MV3 `service_worker: background.js`
- **content_scripts**：上述 HTTPS 域注入 `content.js`（`document_idle`）

## 6. `background.js` 命令路由要点

- 连接成功后发送 `JSON.stringify({ role: "extension" })`。
- 使用 `chrome.alarms` 周期性触发重连逻辑，减轻 service worker 休眠影响。
- **MAIN world**：`evaluate`、`wait_dom_stable`、`wait_for_selector`、`has_element`、计数/文本/属性/滚动视口、`get_url` 等走 `cmdEvaluateInMainWorld`（`chrome.scripting.executeScript`, `world: "MAIN"`），以便读取页面内嵌状态。
- **DOM 操作**：`switch` 的 `default` 走 `cmdDomInMainWorld`，在同一 MAIN world 注入 `domExecutor`，包含点击、输入、contenteditable、滚动、键盘鼠标模拟等。
- **`set_file_input`**：单独走 `cmdSetFileInputViaDebugger`，使用 CDP `DOM.setFileInputFiles`，需 **debugger** 权限。
- **Tab 选取**：`getOrOpenXhsTab()` 优先已有小红书/创作者域标签页，否则新建 `https://www.xiaohongshu.com/`。

## 7. `content.js` 说明

`content.js` 在**隔离 world** 中注册 `onMessage`，可执行部分 DOM 命令。当前 `background.js` 的 `handleCommand` **未**使用 `tabs.sendMessage` 将 Bridge 指令转发到 content script；实际 DOM 均在 **MAIN world** 由 `background.js` 注入函数完成。`content.js` 仍随 manifest 加载，可能与历史实现或备用路径相关，**以 `background.js` 现行逻辑为准**。

## 8. 与 CDP 直连模式的关系

`scripts/xhs/cdp.py` 提供基于 Chrome DevTools Protocol 的 `Page` 类。当前 **CLI 仅通过 `BridgePage`** 驱动浏览器；业务模块函数参数类型多为 `cdp.Page`，与 `BridgePage` **结构子类型**兼容（duck typing），无需在业务层区分。

---

[分册-CLI与Python核心.md](./分册-CLI与Python核心.md) · [分册-领域模块与数据模型.md](./分册-领域模块与数据模型.md)
