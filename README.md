# 会员空间平台 · 活动现场执行 SOP（S1-SOP-005 现场部分）

活动全流程 SOP 的**现场执行**部分：报名审核与候补处理、T-1 提醒、现场签到（扫码与手动补签）、
现场对接请求记录、拍照与素材收集、突发情况处理。产出三份可交付文档 + 一套自动校验。

- 现场执行清单（按时间顺序、可勾选）：[`docs/checklist.md`](docs/checklist.md)
- 签到台工作说明：[`docs/desk-guide.md`](docs/desk-guide.md)
- 突发情况处理表：[`docs/incidents.md`](docs/incidents.md)

## 1. 单源设计

文档不手写，`sop/*.yaml` 是唯一数据源，Markdown 由脚本生成：

| 数据源 | 生成物 | 内容 |
| --- | --- | --- |
| `sop/checklist.yaml` | `docs/checklist.md` | 18 项现场执行清单，10 个时间锚点，每项带责任人与系统落点 |
| `sop/desk_guide.yaml` | `docs/desk-guide.md` | 签到台 7 节 28 步，含扫码、手动补签、对接登记、断网兜底 |
| `sop/incidents.yaml` | `docs/incidents.md` | 5 类突发情况，20 个处置步骤 |

这样改一处时间或字段，文档与校验一起跟着变，不会出现「文档说 18 项、数据只有 16 项」。

## 2. 依赖与运行环境

只需要 Python 3.11+ 与三个纯 Python 包，**不需要数据库、不需要网络、不需要任何密钥**：

```bash
python -m venv .venv
.venv/Scripts/activate        # macOS / Linux 用 source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` 里的包：PyYAML（读 yaml）、pytest（测试）、fastapi + httpx（接口桩与它的测试客户端）。
接口桩是**内存实现**，进程退出即清空，不读写任何外部数据。

## 3. 逐条运行与预期输出

```bash
python scripts/verify_sop.py
```

预期输出（真实跑出来的原文）：

```text
== 活动现场 SOP 校验 ==
执行清单：18 项 / 10 个时间锚点
时间跨度：-4320 分钟 至 1440 分钟（相对开场）
突发情况：5 种 / 20 个处置步骤
签到台说明：7 节 / 28 个步骤 / 19 个系统字段
纸面替代表述命中：0 处
占位符命中：0 处

RESULT: PASS
```

退出码 0 表示三条验收标准都过；有违规项时退出码 1 并逐条打印 `[X]` 原因（见 `tests/test_sop.py` 的负例）。

```bash
python scripts/render.py            # 由 yaml 重新生成 docs/*.md
python scripts/render.py --check    # 只校验 docs 与 yaml 是否一致
```

预期：`文档与 yaml 一致：checklist.md, desk-guide.md, incidents.md`。

```bash
python -m pytest tests
```

预期：`37 passed`，两个文件分别是 `tests/test_sop.py`（24 例，含 9 条故意做坏的负例）
与 `tests/test_stub_contract.py`（13 例，验证 SOP 写的字段名与调用顺序）。

```bash
python stubs/event_api.py           # 不起 HTTP，直接跑最小自检
uvicorn stubs.event_api:app --port 8000   # 需要真实 HTTP 时起接口桩
```

预期：`stub selfcheck OK`。

## 4. 三条验收标准的对应证据

| 验收标准 | 数据位置 | 自动校验 |
| --- | --- | --- |
| 1. 执行清单按时间排序，不少于 15 项 | `sop/checklist.yaml` 的 18 项 | `verify_sop.check_checklist`：项数 ≥ 15、`seq` 连续、锚点解析成分钟偏移后单调不减 |
| 2. 突发情况不少于 3 种，每种写明处理步骤 | `sop/incidents.yaml` 的 5 类 | `verify_sop.check_incidents`：类数 ≥ 3、每类步骤 ≥ 3 且编号 1..n 连续、每步有动作与执行人 |
| 3. 签到与现场对接请求都在系统中记录 | 清单每项的 `system_record`、签到台说明的 `system_fields` | `verify_sop.check_wording` 扫「只记在纸上」类表述（命中必须为 0）+ `check_desk_guide` 断言 `event_checkins` 与 `match_requests` 都在 |

## 5. 时间锚点约定

`parse_anchor` 把锚点解析成「相对开场的分钟偏移」，清单的排序就是对这个偏移排序，
所以「按时间排序」是可机检的，不靠人眼看：

| 写法 | 含义 | 偏移 |
| --- | --- | --- |
| `T-3` / `T-2` / `T-1` | 活动前 N 天 | -4320 / -2880 / -1440 |
| `T0-90min` | 开场前 90 分钟 | -90 |
| `T0` | 开场 | 0 |
| `T0+10min` / `T0+30min` / `T0+120min` | 开场后 N 分钟 | 10 / 30 / 120 |
| `T+4h` / `T+1d` | 活动结束后 N 小时 / 天 | 240 / 1440 |

## 6. 与其他工单的对接点（本单用接口桩先行）

清单与签到台说明里出现的系统落点属于其他工单，本单先用 `stubs/event_api.py` 把**字段口径**钉住：

| 落点 | 接口桩端点 | 关键字段 |
| --- | --- | --- |
| `event_sessions` | `POST /events/{id}/checkin/open`、`/close` | `checkin_opened_at`、`checkin_closed_at`、`expected_count` |
| `event_checkins` | `POST /checkins` | `method`(qr_scan/manual)、`caused_by_code`、`operator_id`、`source`(live/offline_backfill)、`backfill_batch_id`、`is_test` |
| `match_requests` | `POST /match-requests` | `source`(on_site)、`type`(match/dispute)、`expectation`、`assigned_to`、`status` |
| 到场率 | `GET /events/{id}/checkins/summary` | `checked_in`、`attendance_rate`、`by_method`、`backfilled` |

正式实现替换接口桩时，只要保持这些字段名，SOP 文档不需要改。
接口桩不涉及金额字段，也不落任何真实数据；示例里的会员与操作人全部是虚构串。

## 7. 仓库结构

```text
sop/           数据源 yaml（checklist / desk_guide / incidents）
docs/          由 yaml 生成的 Markdown，交付给人看的三份文档
scripts/       verify_sop.py（校验）、render.py（渲染）
stubs/         event_api.py（内存接口桩）
tests/         37 个用例，含故意做坏的负例
reports/       真实跑出来的日志（pytest / verify / render / stub / env）
```

## 8. 已知边界

- 本单只写**现场执行**部分，报名页、审核后台、提醒模板的界面实现属于其他工单，这里只定义它们的调用时点与落库字段。
- 接口桩是内存实现，没有持久化与并发控制，只用于固定字段口径，不能当生产服务用。
- 到场率、补签数等指标在接口桩里由内存表实时算，量产实现需要改成数据库聚合。
- 文档语言为简体中文，与需求原文一致；未附英文版。
