# xiaohongshu-skills 技术文档

本目录为工程**架构与实现**向技术说明，与仓库根目录 [README.md](../README.md)（用户安装与使用）及 [CLAUDE.md](../CLAUDE.md)（开发约定）分工如下：

| 文档 | 读者 | 侧重点 |
|------|------|--------|
| [README.md](../README.md) | 最终用户、Agent 使用者 | 安装、扩展、CLI 示例、功能表 |
| [CLAUDE.md](../CLAUDE.md) | 贡献者 | Git 工作流、命令、规范、子命令与 MCP 对照 |
| **docs/** | 架构师、深度维护者 | 组件职责、数据流、Bridge 协议、模块映射、扩展方式 |

## 阅读顺序建议

1. **[总册-系统架构.md](./总册-系统架构.md)** — 系统边界、全景图、术语与分册索引（必读）
2. **[分册-Bridge与浏览器扩展.md](./分册-Bridge与浏览器扩展.md)** — WebSocket、扩展权限与命令路由
3. **[分册-CLI与Python核心.md](./分册-CLI与Python核心.md)** — `cli.py`、环境就绪、子命令全表
4. **[分册-领域模块与数据模型.md](./分册-领域模块与数据模型.md)** — `scripts/xhs/` 能力与类型/异常
5. **[分册-Skills与Agent集成.md](./分册-Skills与Agent集成.md)** — `SKILL.md` 与 CLI 的对应关系
6. **[分册-开发与扩展指南.md](./分册-开发与扩展指南.md)** — 新增能力时的协作清单

文档以仓库内代码为单一事实来源；若与旧版 SKILL 示例或外部说明冲突，以 `scripts/` 与 `extension/` 为准。
