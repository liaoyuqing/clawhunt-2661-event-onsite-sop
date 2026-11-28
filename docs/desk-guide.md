# 签到台工作说明

- SOP 编号：S1-SOP-005　编制日期：2026-11-28
- 涉及角色：签到台主班、签到台副班、场内引导、现场执行负责人
- 数据规则：签到台的一切登记动作必须在系统内完成；纸质兜底表只在系统不可用时启用，且必须在恢复后 24 小时内补录

## 岗位速查

| 动作 | 系统字段 |
| --- | --- |
| 开台（活动开始前 90 分钟） | event_sessions.checkin_opened_at；event_sessions.expected_count |
| 扫码签到（主通道） | event_checkins.member_id；event_checkins.method；event_checkins.checked_in_at |
| 手动补签（异常通道） | event_checkins.method；event_checkins.caused_by_code；event_checkins.operator_id |
| 现场对接请求登记 | match_requests.source；match_requests.requester_id；match_requests.expectation；match_requests.assigned_to |
| 拍照与素材登记 | event_media.session_id；event_media.consent；event_media.photographer |
| 关台与核对（活动结束后 2 小时） | event_sessions.checkin_closed_at；event_summaries.checkin_diff |
| 断网兜底（仅系统不可用时启用） | event_checkins.source；event_checkins.backfill_batch_id |

## 分步说明

### D1　开台（活动开始前 90 分钟）

1. 主班用签到台账号登录签到页，确认页头显示「本场签到中」与实时已签到人数
2. 副班检查备用热点、扫码枪电量、打印机纸量，异常按突发情况 E3 处理
3. 主班在系统内点开台，写入 checkin_opened_at，并口头复述当前应到人数

系统字段：event_sessions.checkin_opened_at；event_sessions.expected_count

### D2　扫码签到（主通道）

1. 会员出示报名二维码，主班扫码，屏幕弹出会员姓名与企业名
2. 主班口头核对姓名，确认后点「签到成功」，系统写入 method=qr_scan
3. 签到成功页显示座位区与议程二维码，会员凭此入场
4. 扫码失败三次的转手动补签，不得让会员在入口自行尝试

系统字段：event_checkins.member_id；event_checkins.method；event_checkins.checked_in_at

### D3　手动补签（异常通道）

1. 凭报名手机号后四位或企业名在系统内检索，命中后核对姓名与企业
2. 点「手动补签」，method=manual，必填迟到原因码 caused_by_code（如 traffic_delay、schedule_change）
3. 系统自动记补签操作人 operator_id 与补签时间，两项不得留空
4. 补签完成后向会员复述座位区，并在纸质兜底表留一行仅作交叉核对
5. 检索不到会员时新建临时访客记录，标 guest=true，活动后由会员运营认领合并

系统字段：event_checkins.method；event_checkins.caused_by_code；event_checkins.operator_id

### D4　现场对接请求登记

1. 会员提出对接诉求时，场内引导当场在系统新建 match_request，source=on_site
2. 必填提出方会员、期望对象类型（行业、规模、合作方式）、诉求摘要（不超过 200 字）
3. 当场可匹配的，直接在同一条记录里指定受理人 assigned_to 与受理时间
4. 当场无法匹配的，状态置 pending，承诺 3 个工作日内首次跟进
5. 涉及投诉或纠纷的，标 type=dispute，按突发情况 E5 处理

系统字段：match_requests.source；match_requests.requester_id；match_requests.expectation；match_requests.assigned_to

### D5　拍照与素材登记

1. 每个环节至少 3 张横构图，拍摄前确认画面内无工牌、无屏幕上的会员信息
2. 人物特写当场口头征得同意，在素材登记里标 consent=true；拒绝的镜头不采用
3. 素材当日上传并在 event_media 登记环节、 photographer、consent 三项

系统字段：event_media.session_id；event_media.consent；event_media.photographer

### D6　关台与核对（活动结束后 2 小时）

1. 主班在系统内点关台，写入 checkin_closed_at
2. 副班导出已签到名单，与纸质兜底表逐行核对，差异逐条写明原因
3. 差异条目不得直接抹平，无法解释的单独列出交现场执行负责人复核
4. 核对结论随现场小结一起归档进 event_summaries

系统字段：event_sessions.checkin_closed_at；event_summaries.checkin_diff

### D7　断网兜底（仅系统不可用时启用）

1. 先切备用热点；仍不可用时才启用纸质兜底表
2. 纸质表只登记姓名、企业、到场时间、座位区四项，编号连续
3. 网络恢复后 24 小时内逐条补录，补录记录标 source=offline_backfill
4. 补录完成后核对系统人数与纸面人数，差异按 D6 处理

系统字段：event_checkins.source；event_checkins.backfill_batch_id

## 禁止事项

- 不得只把签到记在纸质表上而不录入系统
- 不得由会员自行在签到页点「已到场」代替签到台核对
- 不得口头承诺补名额或改期，任何承诺必须在系统内留记录
- 不得在素材里保留未取得同意的会员特写
