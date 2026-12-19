# DanMeok 架构

V1.1 基线；依据 R0–R6、R6-Patch、V1.1 实施报告及 README 复盘，未重新读取最终源码。具体签名、行号以仓库为准。

## 运行与构建
Vanilla JavaScript + Tailwind CSS + Vite。`index.html` 为入口，`style.css` 为样式，`public/js/` 经典脚本及 `public/data/vocabulary.json` 静态复制。Cloudflare Pages 根目录 `npm run build`，输出 `dist`，main 自动生产部署。无业务后端。普通朗读优先浏览器语音，失败可尝试 Google TTS（文本外发）；听力使用浏览器语音。

## 模块关系
```mermaid
flowchart TD
  UI[页面与键盘] --> B[学习与业务动作]
  UI --> A[测验生命周期]
  B --> R[存储业务适配与 repository]
  A --> R
  R --> V[运行时校验]
  R --> DB[(IndexedDB danmeok)]
  BK[备份与旧档界面] --> R
  BK --> L[旧 localStorage 只读与授权清理]
  W[静态词库] --> V
  W --> UI
  DB --> H[历史聚合 getLearningDays]
  H --> C[首页 / 总览 / 日历]
```

| 路径（public/js 下） | 职责 |
|---|---|
| app.js、home.js | 路由、启动、首页、日期刷新 |
| learn.js、wrong.js、bookmarks.js | 学习队列、错题专项、收藏 |
| quiz.js、listen.js、assessment.js、assessment-rules.js | 测验视图、生命周期、题目规则 |
| calendar.js、overview.js、wordDetail.js | 历史、筛选、详情及返回上下文 |
| keyboard.js、modals.js、voice.js | 输入、弹窗、播放生命周期 |
| storage/validation.js、database.js、repository.js | 校验、数据库事务、档案读写 |
| storage/business.js、backup.js、archive-ui.js、legacy.js | 业务提交、备份、旧档及异常交互 |

## 持久化模型
数据库 `danmeok`，物理版本1、逻辑 schemaVersion 4；备份格式 `danmeok-backup` v1。以下为逻辑职责，不是完整字段 schema。

| Store | 职责 |
|---|---|
| meta | schema、generation、提交版本、当前套装及版本 |
| progress | 按稳定词 ID 保存状态、首次学习、复习历史、最近复习、掌握日期及排期 |
| bookmarks | 每词单分类 |
| wrongWords | 错题成员关系 |
| sessions | 按测验类型及错题专项保存会话 |
| preferences | 主题偏好 |

缺少 progress 表示未学；已学状态 `mastered` 与永久状态 `permanent` 为历史实现命名，不应把前者误解为彻底掌握。是否到期从日期推导。历史缺失字段不凭空补齐；已知 lastReviewDate 可作为旧历史依据。

## 写入与生命周期
- repository 提供 initializeProfile、loadActiveProfile、readRecord、commitChanges、replaceProfile 等接口（历史报告名称）。事务完成才宣告成功；记录版本及删除标记防止旧写入复活数据。
- 正式动作在事务内读取最新记录，校验 generation、版本、会话身份及合法状态转换。档案覆盖产生新 generation；多标签冲突重新读取，不静默覆盖。
- 测验先保存会话再展示，答题提交后反馈；完成时原子提交错题及完成标记，避免重复结算。rulesVersion 2 与 acceptedAnswers 保存拼写判定规则；旧会话兼容性校验，不重新解释已保存成绩。
- 临时练习队列只在内存；离开视图的异步回调不得覆盖新视图。R6-Patch 在学习重入时等待在途提交。
- 损坏核心档案保护性只读；异常测验及错题专项会话隔离，正常档案可导出。旧 localStorage 仅由 legacy 模块读取和授权删除，不再正式写入。

## 备份
完整 JSON 包含词库身份、进度、历史、收藏、错题、当前套装、可恢复会话和偏好；排除临时队列、草稿及不可恢复会话。校验文件、记录、词库及版本，预览后整体事务替换；预览过期重新确认。旧三/四字段备份支持有限兼容；同时提供 ID 与词文本时必须一致。备份未加密，可能包含拼写答案。

## 历史与测试
getLearningDays 由明确历史日期聚合分类 ID；日历和计数共享来源，不新增事件存储。V1.1 不改变 schema、备份、词库 ID 或复习规则。

测试为 Python + Playwright Chromium，含生产冒烟、存储基础、R1A、R1C2–5、R2–5、R6-Patch，共12套。执行命令以当前 README 和测试入口为准；不把历史通过视为每次提交都已重新执行。
