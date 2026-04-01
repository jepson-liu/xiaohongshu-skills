# 分册：Skills 与 Agent 集成

[返回文档门户](./README.md) | [总册](./总册-系统架构.md)

## 1. 文件布局

| 路径 | 作用 |
|------|------|
| 根目录 `SKILL.md` | 技能集合入口：frontmatter（OpenClaw 等）、**强制**仅用 `python scripts/cli.py` 的声明、意图路由表 |
| `skills/xhs-auth/SKILL.md` | 登录、验证码、清 Cookie |
| `skills/xhs-publish/SKILL.md` | 发布图文/视频/长文、分步发布 |
| `skills/xhs-explore/SKILL.md` | 首页、搜索、详情、用户主页 |
| `skills/xhs-interact/SKILL.md` | 评论、回复、点赞、收藏 |
| `skills/xhs-content-ops/SKILL.md` | 多步骤运营场景的组合指引 |

## 2. 根 `SKILL.md` 路由逻辑（摘要）

按用户意图优先级：

1. 认证 → `xhs-auth`
2. 发布 → `xhs-publish`
3. 搜索/详情/首页/用户 → `xhs-explore`
4. 评论/点赞/收藏等 → `xhs-interact`
5. 竞品分析/热点/批量互动等 → `xhs-content-ops`

全局约束（与 CLAUDE/docs 一致）：操作前 `check-login`、发布/评论需用户确认、**绝对路径**、JSON 输出、控制频率。

## 3. 与 CLI 的对应关系

子技能文档内表格应指向 **`scripts/cli.py` 子命令**（见 [分册-CLI与Python核心.md](./分册-CLI与Python核心.md) 全表）。根 `SKILL.md` 中部分示例与仓库现状可能不一致，编写 Agent 提示词时应以代码为准，例如：

| 根 SKILL 或习惯写法 | 代码事实 |
|---------------------|----------|
| `publish_pipeline.py` | **仓库中不存在**；发布应直接使用 `cli.py publish` / `publish-video` / `fill-publish` 等 |
| `chrome_launcher.py` | **仓库中不存在**；CLI 通过 `_open_chrome` 尝试启动 Chrome |
| `cli.py` 路径 | 文档多写 `python scripts/cli.py`；保持工作目录与 Python 路径可解析 |

建议在维护 SKILL 时删除或替换上述过时引用，**本 docs 不修改根 SKILL**，仅作架构说明。

## 4. OpenClaw frontmatter（根 `SKILL.md`）

YAML 头中包含 `name`、`description`、`version`、`metadata.openclaw`（`requires.bins` 如 `python3`/`uv`、`os` 列表等）。各子技能可有各自 frontmatter，部署时随目录拷贝到 Agent 的 skills 根或子目录。

## 5. Agent 执行边界

根 SKILL 强调：**禁止**使用其他 MCP 工具或其他仓库的小红书自动化实现，**仅**通过本仓库 `python scripts/cli.py` 执行。架构上这与「单一 Bridge + 扩展」路径一致，避免多通道争用浏览器或账号状态。

---

[分册-领域模块与数据模型.md](./分册-领域模块与数据模型.md) · [分册-开发与扩展指南.md](./分册-开发与扩展指南.md)
