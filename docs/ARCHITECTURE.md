# DanMeok 架构

本文记录 V1.3 发布候选的实现架构。

## 运行与构建
Vanilla JavaScript + Tailwind CSS + Vite。`index.html` 为入口，`style.css` 为样式，`public/js/` 经典脚本及 `public/data/` 下的原始词库及乱序映射静态复制。Cloudflare Pages 根目录 `npm run build`，输出 `dist`，main 自动生产部署。无业务后端。普通朗读优先浏览器语音，失败可尝试 Google TTS（文本外发）；听力使用浏览器语音。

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
  W --> P[学习路径映射]
  UI --> P
  A --> P
  P --> V
  DB --> H[历史聚合 getLearningDays]
  H --> C[首页 / 总览 / 日历]
```

| 路径（public/js 下） | 职责 |
|---|---|
| app.js、home.js | 路由、启动、滚动恢复、首页、日期刷新 |
| learning-paths.js | 等级边界、默认路径、当前位置、下一套、顺序及固定乱序取词、映射加载与校验 |
| learn.js、wrong.js、bookmarks.js | 学习队列、错题专项、收藏 |
| quiz.js、listen.js、assessment.js、assessment-rules.js | 测验视图、生命周期、题目规则 |
| calendar.js、overview.js、wordDetail.js | 历史、筛选、详情及返回上下文 |
| keyboard.js、modals.js、voice.js | 输入、弹窗、播放生命周期 |
| storage/validation.js、database.js、repository.js | 校验、数据库事务、档案读写 |
| storage/business.js、backup.js、archive-ui.js、legacy.js | 业务提交、备份、旧档及异常交互 |

## 学习路径

`vocabulary.json` 保存原始套装、词条和稳定的词汇 ID。初级底层套号 1–90、中级 91–272，用于固定等级归属。界面按等级起始套号换算显示位置。学习历史、复习、收藏、错题和日历仍由词汇 ID 关联。

`DanMeokLearningPaths` 定义等级边界，通过 `initial()`、`current()`、`next()` 和 `words()` 提供默认路径、位置、推进和词条查询。`app.js`、`home.js`、`learn.js`、`modals.js` 用它生成套装统计、新词队列、重练和末套提示。今日测验经 `assessment-rules.js` 取当前套装，再与跨等级到期词合并。今日会话保存 `scope` 中的原模式、映射版本、等级和底层套号供重试使用。

`words()` 按路径解析套号。顺序模式直接读取原始套装，乱序模式按 `shuffled@1` 的有序 ID 索引原始词条。映射按等级分别生成，生成规范、校验及超时见 [固定乱序](FIXED_SHUFFLE.md)。

## 持久化模型
数据库 `danmeok` 的物理版本为 1，逻辑 `schemaVersion` 为 6，备份格式 `danmeok-backup` 的版本为 3。以下为逻辑职责，不是完整字段 schema。

| Store | 职责 |
|---|---|
| meta | `schemaVersion`、`generation`、提交版本 `revision`、`pathRevision`、`learningPath`。路径记录 `mode`、`mappingVersion`、当前 `level` 和两级 `positions` |
| progress | 按稳定词 ID 保存状态、首次学习、复习历史、最近复习、掌握日期及排期 |
| bookmarks | 每词单分类 |
| wrongWords | 错题成员关系 |
| sessions | 按测验类型及错题专项保存会话 |
| preferences | 主题偏好 |

缺少 progress 表示未学；已学状态 `mastered` 与永久状态 `permanent` 为历史实现命名，不应把前者误解为彻底掌握。是否到期从日期推导。历史缺失字段不凭空补齐；已知 lastReviewDate 可作为旧历史依据。

## 写入与生命周期
- repository 提供 initializeProfile、loadActiveProfile、readRecord、commitChanges、replaceProfile、upgradeProfile 等接口。事务完成才宣告成功；记录版本及删除标记防止旧写入复活数据。
- 正式动作在事务内读取最新记录，校验 generation、版本、会话身份及合法状态转换。档案升级、重置和覆盖产生新 generation，旧代次拒写；多标签冲突重新读取。
- 路径写入和完整档案快照读取使用同一个 IndexedDB 写事务。事务内按 `generation` 和 `pathRevision` 校验后写入路径，并读取档案及记录版本。读取失败则回滚。提交成功后应用同一快照，视图身份校验防止旧回调抢占新视图。
- 启动若实际等待乱序映射，等待结束后重读活动档案，按最新代次、提交版本及路径确认映射需求。即使请求失败，最新的顺序档案仍可加载。
- 测验先保存会话再展示，答题提交后反馈；完成时原子提交错题及完成标记，避免重复结算。rulesVersion 2 与 acceptedAnswers 保存拼写判定规则；旧会话兼容性校验，不重新解释已保存成绩。
- 临时练习队列只在内存；离开视图的异步回调不得覆盖新视图。R6-Patch 在学习重入时等待在途提交。
- 损坏核心档案保护性只读；异常测验及错题专项会话隔离，正常档案可导出。旧 localStorage 仅由 legacy 模块读取和授权删除，不再正式写入。

## 备份
完整 JSON 包含词库和路径映射身份、进度、历史、收藏、错题、学习模式、当前等级、两级套装位置、可恢复会话和偏好；排除临时队列、草稿及不可恢复会话。校验文件、记录、词库及版本，预览后整体事务替换；预览过期重新确认。可直接跨模式整档替换，保留备份的游标、日期及有效会话，重新签发代次和会话身份。有效 V1.2 档案以单一事务无损升级到 `sequential@1`，有效格式 2 备份按旧合同校验后转换。旧三字段、四字段及 V1.1 备份在预览前拒绝。V1.1 正式档案可导出留存，用户明确确认后才以空档案原子替换。备份未加密，可能包含拼写答案。

## 历史与测试
getLearningDays 由明确历史日期聚合分类 ID；日历和计数共享来源，不新增事件存储。V1.1 不改变 schema、备份、词库 ID 或复习规则。

测试为 Python + Playwright Chromium，含生产冒烟、存储基础、R1A、R1C2–5、R2–5、R6-Patch 和 V1.2 学习路径专项，及固定乱序、V1.3 档案专项，共 15 个入口。执行命令以当前 README 和测试入口为准；不把历史通过视为每次提交都已重新执行。
