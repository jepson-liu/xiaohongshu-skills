# 分册：CLI 与 Python 核心

[返回文档门户](./README.md) | [总册](./总册-系统架构.md)

## 1. 入口：`scripts/cli.py`

- **程序名**：argparse `prog="xhs-cli"`。
- **全局参数**：`--bridge-url`（默认 `ws://localhost:9333`）。
- **输出**：`_output(data, exit_code)` → `print(json.dumps(..., ensure_ascii=False, indent=2))` 后 `sys.exit`。
- **标准流编码**：在支持的 Python 版本上对 `stdout`/`stderr` 执行 `reconfigure(encoding="utf-8")`，减轻 Windows 控制台中文乱码。
- **异常兜底**：`main()` 中除子命令外的未捕获异常 → `{"success": false, "error": "..."}`，**退出码 2**。

## 2. 退出码约定

| 码 | 含义 |
|----|------|
| 0 | 成功 |
| 1 | 未登录或需登录（部分认证类子命令） |
| 2 | 错误 / 异常 |

各子命令可在 `_output(..., exit_code=1)` 中显式返回 1（如未登录且返回二维码场景）。

## 3. 连接就绪：`_ensure_bridge_ready`

流程概要：

1. 构造 `BridgePage(bridge_url)`。
2. 若 `is_server_running()` 为假：在独立进程中启动 `scripts/bridge_server.py`（Windows 使用 `CREATE_NEW_CONSOLE`），轮询约 10 次、每次 1s。
3. 若 `is_extension_connected()` 为真：结束。
4. 否则调用 `_open_chrome()`（Windows 下按常见路径查找 `chrome.exe`；其他 OS 尝试 `open`/`google-chrome`/`chromium-browser`），再轮询约 20 次等待扩展连接。

`_connect` 返回 `(_DummyBrowser(), BridgePage(...))`：`browser` 为空操作占位，与历史 CDP 代码路径兼容。

## 4. 子命令全表与参数

以下与 `scripts/cli.py` 中 `build_parser()` 一致。

### 认证 / 会话

| 子命令 | 说明 | 主要参数 |
|--------|------|----------|
| `check-login` | 检查登录状态；未登录可能返回二维码信息 | — |
| `login` | 扫码登录，阻塞等待 | — |
| `get-qrcode` | 获取登录二维码（非阻塞） | — |
| `wait-login` | 配合 `get-qrcode` 等待扫码完成 | `--timeout`（默认 120s） |
| `phone-login` | 手机号 + 验证码（交互式） | `--phone`（必填）, `--code`（可选） |
| `send-code` | 分步登录：发送验证码 | `--phone`（必填） |
| `verify-code` | 分步登录：提交验证码 | `--code`（必填） |
| `delete-cookies` | 退出登录（清 Cookie 流程） | — |

### 浏览 / 发现

| 子命令 | 说明 | 主要参数 |
|--------|------|----------|
| `list-feeds` | 首页推荐 Feed | — |
| `search-feeds` | 搜索 | `--keyword`（必填）, `--sort-by`, `--note-type`, `--publish-time`, `--search-scope`, `--location` |
| `get-feed-detail` | 笔记详情 | `--feed-id`, `--xsec-token`（必填）, `--load-all-comments`, `--click-more-replies`, `--max-replies-threshold`, `--max-comment-items`, `--scroll-speed` |
| `user-profile` | 用户主页 | `--user-id`, `--xsec-token`（必填） |

### 互动

| 子命令 | 说明 | 主要参数 |
|--------|------|----------|
| `post-comment` | 评论 | `--feed-id`, `--xsec-token`, `--content`（必填） |
| `reply-comment` | 回复 | `--feed-id`, `--xsec-token`, `--content`（必填）, `--comment-id`, `--user-id` |
| `like-feed` | 点赞/取消 | `--feed-id`, `--xsec-token`, `--unlike` |
| `favorite-feed` | 收藏/取消 | `--feed-id`, `--xsec-token`, `--unfavorite` |

### 发布

| 子命令 | 说明 | 主要参数 |
|--------|------|----------|
| `publish` | 一步图文发布 | `--title-file`, `--content-file`, `--images`（1+）, `--tags`, `--schedule-at`, `--original`, `--visibility` |
| `publish-video` | 一步视频发布 | `--title-file`, `--content-file`, `--video`, `--tags`, `--schedule-at`, `--visibility` |
| `fill-publish` | 仅填图文表单 | 同 `publish` 中文件/图/标签等 |
| `fill-publish-video` | 仅填视频表单 | 同 `publish-video` |
| `click-publish` | 点击发布按钮 | — |
| `save-draft` | 存草稿 | — |
| `long-article` | 长文：填写 + 排版 | `--title-file`, `--content-file`, `--images`（可选多个） |
| `select-template` | 长文选择模板 | `--name`（必填） |
| `next-step` | 长文下一步 + 描述 | `--content-file`（必填） |

## 5. 辅助模块（与 CLI 的关系）

### `scripts/image_downloader.py`

- `process_images(images, save_dir)`：`cli.py` 在部分发布流程中调用；**http(s) 图片 URL** 会下载到本地（默认 `~/.xhs/images`），使用 **SHA256** 前缀做缓存去重；本地已有路径校验存在后转绝对路径。
- `is_image_url`：判断是否为 URL。

### `scripts/title_utils.py`

- 被 `scripts/xhs/publish.py` 引用：`calc_title_length` / `truncate_title`，按小红书 **UTF-16 码元**规则估算标题长度（`MAX_TITLE_LENGTH = 20`）。

### `scripts/run_lock.py`

- `RunLock`：基于 `O_CREAT|O_EXCL` 文件锁，默认路径 `~/.xhs/run.lock`，支持陈旧锁检测（PID 不存在则强制释放）。
- **说明**：当前 `cli.py` **未**引用 `RunLock`；若需防止多进程同时操作浏览器，可在上层脚本或未来 CLI 中集成。README 项目结构中仍列出该文件。

## 6. 运行方式提示

- 工作目录通常需能解析 `scripts/` 与包路径；实践上与 README 一致：在仓库根执行  
  `python scripts/cli.py ...`  
  或使用 `uv run` 等按项目约定的方式。
- 扩展必须先加载于 Chrome，且 Bridge 服务端口与 `--bridge-url` 一致。

---

[分册-Bridge与浏览器扩展.md](./分册-Bridge与浏览器扩展.md) · [分册-领域模块与数据模型.md](./分册-领域模块与数据模型.md)
