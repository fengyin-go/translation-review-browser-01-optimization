# AI 翻译质量核验台

AI 自动核验翻译质量并标注错误类型，支持人工审校与术语一致性管理。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 译文登记 | `trans_entry` | 译文登记 | 原文编号、译文语种、提交日期 |
| 术语字典 | `term_dict` | 术语字典 | 术语原文、术语译文、适用领域 |
| 质量规则 | `quality_rule` | 质量规则 | 规则名称、适用语种、扣分权重 |
| 错误标注 | `error_mark` | 错误标注 | 译文编号、错误类型、错误片段 |
| 核验记录 | `verify_log` | 核验记录 | 核验编号、核验人员、核验日期 |
| 核验批次 | `verify_batch` | 核验批次 | 批次编号、进入日期、语种范围 |
| 原文参照 | `source_ref` | 原文参照 | 译文编号、原文段落、对齐状态 |
| 修正建议 | `fix_proposal` | 修正建议 | 错误编号、修正方案、影响范围 |
| 审校流程 | `proofread` | 审校流程 | 审校阶段、审校人员、截止日期 |
| 质量统计 | `quality_stat` | 质量统计 | 统计周期、错误分布、合格率 |
| 术语管理 | `term_mgmt` | 术语管理 | 术语编号、更新日期、变更说明 |
| 语种配置 | `lang_config` | 语种配置 | 语种标识、语种名称、默认审校 |
| 归档管理 | `archive3` | 归档管理 | 归档编号、归档日期、语种范围 |
| 通知模板 | `notify_tmpl3` | 通知模板 | 模板名称、通知类型、触发条件 |
| 访问控制 | `perm_cfg3` | 访问控制 | 角色名称、模块范围、数据边界 |
| 操作日志 | `tq_op_log` | 操作日志 | 操作用户、操作模块、操作时间 |
| 规则版本 | `rule_ver3` | 规则版本 | 版本编号、生效日期、变更说明 |
| 发布审核 | `pub_audit` | 发布审核 | 待发布项、审核意见、审核人员 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 原文参照长文浏览与句段审校（专项增强）

`/source_ref`（原文参照）与 `/proofread`（审校流程）使用专用工作台，其余 16 个模块仍共享通用表格工作台。

- **长文折叠性能**：列表只返回摘要与短预览，折叠记录行在 1050×720 视口下高度约 168px（验收上限 280px），
  160000 字符原文（种子记录 `T-LONG-160000`，40 段 × 4000 字）不进入折叠 DOM。
  在行内输入**段号**点“按段号展开”，经 `GET /api/source-review/documents/{tid}/paragraphs/{n}` 懒加载该段全文；
  关闭展开后可继续办理相邻记录。通用资源接口登记的超长行也会在前端按句界自动分段，或用
  `POST /api/source-review/adopt-source-ref/{id}` 接纳为正式工作台文档。
- **句段选择与回写**：在原文参照工作台选择句段、填写原处批注并“提交审校/确认对齐”，
  结果与批注按 `(译文编号, 稳定句段 UID)` 持久化到 SQLite，并回写审校待办
  （`GET /api/source-review/todo`，同时镜像到 `proofread` 模块行 `PROO-TODO-{译文编号}`）。
  跨页面、刷新后均可按译文编号继续；提交带 `request_id` 且服务端另有语义逻辑去重键，
  中断重试同一份确认只记一次，批注只绑定句段身份，不会挂到相同文句的另一段。
- **T-41 换版对账场景**：种子译文 `T-41` 共 9 个小节，第三小节（稳定身份 `T41-SEC-03`）与
  第八小节（`T41-SEC-08`）各有一句完全相同的原句，但对应译文不同。先在第三小节批注句段
  `T41-SEG-03-02`，再调用 `POST /api/source-review/documents/T-41/swap-sections`
  （或工作台内“作者换版：交换第三、八小节”）交换段号 3/8 生成 v2。对账按证据分级：
  稳定句段/小节 ID → 原文-译文对齐对 → 唯一原文 → 仅相同文句（多义）。
  T-41 凭稳定身份与不同配对译文核实归属，批注随小节迁移到新段号 8，可在新版继续核对；
  若只有相同文句、归属不可核实，则旧批注保留在旧版（`legacy`），新版候选句段置为
  `needs_reconfirm`（待重新确认），绝不会凭相同原句自动关闭另一小节。
- **审校复查**：`/proofread?tid=T-41` 按译文编号列出待办，展示原文段号/译文段号、原处批注与对账说明，
  支持“确认核对无误 / 回复批注并归档 / 对新版项重新确认”，状态全部持久化。
- **场景重置**：`POST /api/source-review/scenario/reset` 可把 T-41 恢复到 v1、长文记录恢复就绪，供复测。

核心接口（前缀 `/api/source-review`）：

```text
GET  /documents                         文档摘要列表（不含长全文）
PUT  /documents                         写入任意文档结构（测试/外部准备场景）
GET  /documents/{tid}                   文档当前（或指定）版本 + 句段状态 + 对账记录
GET  /documents/{tid}/paragraphs/{n}    按段号懒加载完整段落
POST /documents/{tid}/swap-sections      交换两个段号所在小节并执行对账
GET  /todo?translation_id=&status=      审校待办
POST /segments/submit                   句段提交/批注/确认（幂等）
POST /items/handle                      审校复查：confirm/reply/reconfirm（幂等）
POST /adopt-source-ref/{entry_id}       接纳通用 source_ref 行并分段
POST /scenario/reset                    重置验收场景
```

## 工作台使用

分类器在本机用带标签的反馈样本构建 TF-IDF 向量，按余弦相似度寻找邻近样本。样本不足或类别分数接近时转人工复核，复核记录会进入后续预测。无需模型密钥。
