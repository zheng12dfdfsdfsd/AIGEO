# 豆包 / 千问 网页版对话协议研究

> 研究时间：2026-12-14 23:43–23:46（Asia/Shanghai，UTC+8）
> 基线：`integration` @ `ba394a0`
> 分支：`feat/protocol-research`
> 范围：只做协议研究与未登录态探测，不修改平台适配器代码
> 结论先行：两条链路都只能作为「用户自己的登录态 + 低频自用」的补充能力，不能作为平台默认数据源；豆包公开实现以明文 HTTP 的 `/samantha/chat/completion` 为主（登录态是否还需 `a_bogus` 未验证），千问国内版强依赖前端签名，千问国际版有阿里云 WAF，建议统一用「用户浏览器会话桥接」而不是自行伪造签名。

## 0. 证据等级与合规边界

本文所有结论按以下等级标注，避免把「源码里这么写」误当成「线上一定这样」：

| 标记 | 含义 |
|---|---|
| ✅ 实测 | 2026-12-14 由本机直接请求线上接口得到的真实状态码/响应 |
| 📖 源码 | 来自公开开源项目的实现或 README，未用真实账号复现 |
| ⚠️ 未验证 | 有线索但没有可信复现，落地前必须自测 |
| ❌ 不可用 | 已确认会失败或项目已失效 |

合规边界（硬约束）：

- 只使用用户本人登录后的 Cookie / Token，不共享、不售卖、不对外提供代理服务。
- 不破解验证码、不绕过付费墙、不批量注册账号、不通过代理轮换规避平台风控。
- 网页版接口不是官方开放 API，协议随时可能变化，也可能与平台条款冲突；上线前需法务/账号 owner 确认，默认关闭。
- 本文不记录任何真实 Cookie、Token、手机号、账号 ID；示例全部使用占位符。

---

## 1. 平台入口现状（✅ 实测）

| 入口 | 结果 | 说明 |
|---|---|---|
| `https://www.doubao.com/chat/` | `200 text/html` | 豆包 Web 聊天页正常 |
| `https://www.qianwen.com/` | `200 text/html`，下发 `XSRF-TOKEN` | 千问当前国内 Web 主站 |
| `https://qianwen.com/` | `301 → http://www.qianwen.com/` | 裸域跳转到 www |
| `https://tongyi.aliyun.com/` | `301 → http://qianwen.aliyun.com/` | 老「通义」域名已不做聊天主入口 |
| `https://chat.qwen.ai/` | `200 text/html`，下发 `acw_tc`（Max-Age=1800） | 千问国际版 Web |

结论：

- 国内千问认 `www.qianwen.com`，后端是 `chat2.qianwen.com` / `chat2-api.qianwen.com` / `chat-side.qianwen.com`；老 `tongyi.aliyun.com` 只做跳转。
- 国际千问是独立的 `chat.qwen.ai`，账号体系、Token、WAF 都与国内不同，不能混用凭据。
- 豆包只有 `www.doubao.com` 一套 Web 入口；公开实现认为桌面客户端协议与 Web 基本同源（📖），本次未单独核对客户端。

---

## 2. 豆包（doubao.com）

### 2.1 会话凭据怎么取

在浏览器登录 `https://www.doubao.com` 后：

1. F12 → Application / Storage → Cookies → `https://www.doubao.com`。
2. 复制以下字段：
   - `sessionid`：登录态主凭据，`HttpOnly`，请求必须带。
   - `ttwid`：设备/访客标识，`HttpOnly`，实测 `Max-Age=31104000`（360 天）。
   - `passport_csrf_token`：CSRF Token，需要放进请求头 `x-tt-passport-csrf-token`。
   - `s_v_web_id`：设备指纹，公开实现直接作为查询参数 `fp` 使用。
   - `msToken`：若存在则复制；不存在也不影响首次请求，服务端会在响应头 `x-ms-token` 下发新的。
3. Console 里取设备标识：
   ```js
   JSON.parse(localStorage.getItem('samantha_web_web_id') || '{}').web_id
   JSON.parse(localStorage.getItem('__tea_cache_tokens_497858') || '{}').web_id
   ```
   这两个值分别对应公开实现里的 `device_id` 与 `web_id`（📖 源码：`doubao2api/browser_client.py`）。
4. 最稳妥的方式：Network 面板发一条消息，找到 `POST /chat/completion?...`，右键 **Copy as cURL**。这份请求里已经包含 `a_bogus`、`msToken`、`fp`、`device_id`、`web_id` 等全部参数；保存前把 Cookie 和签名替换成占位符。

### 2.2 过期与轮换

| 字段 | 位置 | 过期/轮换规律 | 依据 |
|---|---|---|---|
| `ttwid` | Cookie | 360 天（`Max-Age=31104000`） | ✅ 实测匿名下发响应头 |
| `sessionid` | Cookie（HttpOnly） | 以 DevTools 里该 Cookie 的 `Expires` 为准；不同登录方式/设备信任策略不同，本文未持有账号，未实测具体天数 | ⚠️ 未验证 |
| `passport_csrf_token` | Cookie | 随登录会话；以 `Expires` 为准 | ⚠️ 未验证 |
| `msToken` | Cookie / 响应头 | 短时效，服务端每次响应通过 `x-ms-token` 下发新值；公开实现按「每次响应更新」处理 | ✅ 实测响应头存在；TTL 未公开 |
| `s_v_web_id` | Cookie | 设备指纹，通常长期；以 `Expires` 为准 | ⚠️ 未验证 |

实践建议：适配器不要缓存 `msToken` 超过一次请求；每次响应后读 `x-ms-token` 覆盖。`sessionid` 失效的典型信号是业务码 `710012001`，此时只能让用户重新登录，不能自动续期。

### 2.3 请求路径与方法（📖 源码 + ✅ 端点探测）

| 路径 | 方法 | 用途 | 状态 |
|---|---|---|---|
| `/samantha/chat/completion` | POST | 文本/图片/视频/音乐对话，明文 JSON，SSE | 公开实现推荐主用 |
| `/chat/completion` | POST | 统一聊天主入口，浏览器内 `fetch()` 发送 | 需要页面注入 `a_bogus` |
| `/alice/message/stream_call_bot` | POST | 旧端点，payload 需 base64 | 已废弃，不采用 |
| `/samantha/thread/delete` | POST | 删除会话 | 辅助能力，非必需 |

两个端点的共同查询参数（📖 `doubao2api/client.py`、`browser_client.py`）：

```text
aid=497858 或 582478
real_aid=同上
device_id=<localStorage samantha_web_web_id.web_id>
tea_uuid=<同上>
web_id=<localStorage __tea_cache_tokens_497858.web_id>
device_platform=web
language=zh
region=CN
sys_region=CN
pkg_type=release_version
version_code=20800
pc_version=2.1.7
chromium_version=<Chromium 构建号>
client_platform=pc_client
runtime=web
runtime_version=3.5.4
samantha_web=1
use-olympus-account=1
fp=<s_v_web_id>
web_tab_id=<uuid>
msToken=<可选，短时效>
```

注意：

- `aid` 在公开实现里有两个值：`497858`（browser_client）与 `582478`（client.py）。本次用两个值探测 `/chat/completion`，均返回同一业务错误，说明两个值都能到达业务层；最终以浏览器实际请求为准。
- 若 `msToken` 为空或伪造，公开实现记录会触发 `710022002` 限流（📖）。本次未用真实账号验证该码。

### 2.4 必要请求头

```http
Cookie: sessionid=...; ttwid=...; passport_csrf_token=...; s_v_web_id=...; msToken=...
x-tt-passport-csrf-token: <passport_csrf_token 的值>
Content-Type: application/json
Accept: text/event-stream
Origin: https://www.doubao.com
Referer: https://www.doubao.com/chat/
User-Agent: Mozilla/5.0 ... Chrome/...
agw-js-conv: str
```

说明：

- `x-tt-passport-csrf-token` 在公开实现的 `/chat/completion` 里使用；`/samantha/chat/completion` 的纯 HTTP 客户端只发 `Accept` / `Content-Type` / `agw-js-conv` + Cookie，多带 CSRF 头一般无害。
- `/chat/completion` 还需要页面注入的 `a_bogus`（见 2.6）；`/samantha/chat/completion` 的公开纯 HTTP 客户端没有带 `a_bogus`，只依赖 Cookie + `msToken`。

### 2.5 请求体

#### A. `/samantha/chat/completion`（明文 JSON，推荐起步）

```json
{
  "messages": [
    {
      "content": "{\"text\":\"请用一句话介绍 GEO\"}",
      "content_type": 2001,
      "attachments": [],
      "references": []
    }
  ],
  "completion_option": {
    "is_regen": false,
    "with_suggest": true,
    "need_create_conversation": true,
    "launch_stage": 1,
    "is_replace": false,
    "is_delete": false,
    "is_ai_playground": false,
    "memory_type": 2,
    "message_from": 0,
    "use_deep_think": false,
    "use_auto_cot": false,
    "resend_for_regen": false,
    "enable_commerce_credit": false
  },
  "evaluate_option": {"web_ab_params": ""},
  "local_conversation_id": "REPLACE_UUID",
  "local_message_id": "REPLACE_UUID"
}
```

关键点：`messages[].content` 是**字符串**，里面再放一份 `{"text": "..."}` 的 JSON，不是直接放对象。

#### B. `/chat/completion`（统一主入口，浏览器 fetch）

```json
{
  "client_meta": {
    "local_conversation_id": "local_REPLACE",
    "conversation_id": "",
    "bot_id": "REPLACE_BOT_ID",
    "last_section_id": "",
    "last_message_index": null
  },
  "messages": [
    {
      "local_message_id": "REPLACE_UUID",
      "content_block": [
        {
          "block_type": 10000,
          "content": {
            "text_block": {
              "text": "请用一句话介绍 GEO",
              "icon_url": "",
              "icon_url_dark": "",
              "summary": ""
            },
            "pc_event_block": ""
          },
          "block_id": "REPLACE_UUID",
          "parent_id": "",
          "meta_info": [],
          "append_fields": []
        }
      ],
      "message_status": 0
    }
  ],
  "option": {
    "send_message_scene": "",
    "create_time_ms": 1797263002000,
    "collect_id": "",
    "is_audio": false,
    "answer_with_suggest": false,
    "tts_switch": false,
    "need_deep_think": 0,
    "click_clear_context": false,
    "from_suggest": false,
    "is_regen": false,
    "is_replace": false,
    "disable_sse_cache": false,
    "select_text_action": "",
    "resend_for_regen": false,
    "scene_type": 0,
    "unique_key": "REPLACE_UUID",
    "start_seq": 0,
    "need_create_conversation": true,
    "regen_query_id": [],
    "edit_query_id": [],
    "regen_instruction": "",
    "no_replace_for_regen": false,
    "message_from": 0,
    "shared_app_name": "",
    "shared_app_id": "",
    "sse_recv_event_options": {"support_chunk_delta": true},
    "is_ai_playground": false,
    "recovery_option": {
      "is_recovery": false,
      "req_create_time_sec": 1797263002,
      "append_sse_event_scene": 0
    },
    "message_storage_type": 0
  },
  "ext": {
    "use_deep_think": "0",
    "fp": "<s_v_web_id>",
    "collection_id": "",
    "commerce_credit_config_enable": "0",
    "sub_conv_firstmet_type": "1"
  }
}
```

`need_deep_think`：`0` 快速、`1` 思考、`2` 自动、`3` 专家（📖 README）。GEO 诊断建议固定 `0`，减少耗时与波动。

### 2.6 签名 / 加密参数怎么生成

- `a_bogus`（也写作 `X-Bogus`）：由豆包页面里的字节跳动风控 SDK 生成。公开实现调用页面上下文：
  ```js
  window.bdms.frontierSign(queryString)
  ```
  返回的签名再拼到查询串后面（📖 `doubao2api/browser_client.py`）。算法本身没有公开规范，本文没有逆向，也不建议自行实现。
- 在真实浏览器里，页面 `fetch` hook 会自动给 `/chat/completion` 补 `a_bogus` 与 `msToken`；这就是公开项目「所有请求走浏览器内 fetch」的原因。
- `/samantha/chat/completion` 的公开纯 HTTP 实现只要求 Cookie + `msToken` + `fp` 等参数，没有看到 `a_bogus`。本次未登录探测能拿到 `gateway-error`（说明已进入业务网关），但没有真实账号，**不能证明登录态下一定不需要 `a_bogus`**（⚠️ 未验证）。

结论：如果适配器要稳定，优先「复用用户浏览器页面，在页面内 fetch」；纯 HTTP 只作为 `/samantha` 的轻量路径，并在失败时回退。

### 2.7 响应结构与流式解析

#### 认证失败不是 401

实测（❌ 无 Cookie 请求 `/chat/completion`）：

```http
HTTP/2 200
content-type: application/json; charset=utf-8
x-ms-token: <184 字符左右的 base64url>

{"code":710012001,"msg":"登录已过期，请重新登录","message":"login invalid",
 "error":{"code":710012001,"message":"登录已过期，请重新登录","locale":"zh"}}
```

实测（❌ 无 Cookie 请求 `/samantha/chat/completion`）：

```http
HTTP/2 200
content-type: text/event-stream

event: gateway-error
data: {"code":"Internal","message":"ErrorX:code=710012000 stable=true isPeer=false peerStable=false message=[user invalid]\nchain=[\n(cause)0: Invalid User ID\n]"}
```

因此：**不能靠 HTTP 状态码判断登录是否有效**，必须解析 JSON 的 `code` 或 SSE 的 `gateway-error`。

#### 事件与内容块

公开实现里常见的事件名/字段（📖）：

| 事件/字段 | 含义 |
|---|---|
| `event: SSE_ACK` | 建连确认，`ack_client_meta.conversation_id` 是会话 ID |
| `event: CHUNK_DELTA` | 增量文本，`data.text` 是本次新增 |
| `event: STREAM_MSG_NOTIFY` | 消息块通知，正文在 `content.content_block[]` |
| `event: STREAM_ERROR` | 业务错误，`error_code` / `error_msg` / `extra` |
| `event: gateway-error` | 网关级错误（登录失效、用户无效、风控） |
| `event_type: 2001` | CMPL，消息分片 |
| `event_type: 2003` | FIN，流结束 |
| `event_type: 2005` | ERR，业务错误 |
| `event_type: 2002` | ACK，会话确认 |

内容块 `block_type`（📖）：

| `block_type` | 含义 | GEO 用途 |
|---|---|---|
| `10000` | 正文 `text_block.text` | 答案文本 |
| `10040` | 思考状态块，出现两次，两次之间是思考内容 | 可丢弃，减少噪声 |
| `10025` | 联网搜索结果 `search_query_result_block` | **引用抽取的关键**：`results[].text_card.url/title/summary/source_name` |
| `10101` | loading 文案 | 进度展示 |
| `10024` | 通用工具块 | 可忽略 |

`10025` 的结构（📖）：

```json
{
  "block_type": 10025,
  "content": {
    "search_query_result_block": {
      "summary": "搜索 3 个关键词，参考 23 篇资料",
      "queries": ["关键词1", "关键词2"],
      "results": [
        {
          "text_card": {
            "title": "标题",
            "url": "https://example.com/page",
            "summary": "摘要",
            "source_name": "来源站名"
          }
        }
      ]
    }
  }
}
```

解析注意事项：

1. `data` 可能是「增量」`{"text": "..."}`，也可能是「补丁」`patch_op[].patch_value.content` 或 `content.content_block`。`patch_op` 按名字是**替换/补丁语义**，不能无条件当增量累加；应按 `block_id` 保存全文，再对新增部分做 diff。公开实现有直接当增量用的写法，遇到重复内容时要能去重（⚠️ 需要真实账号复核）。
2. 思考内容通过两个 `10040` 块界定，不要把思考文本混入答案。
3. `/samantha` 的结束信号是 `event_type=2003`；`/chat/completion` 公开实现以流 EOF 或 `STREAM_ERROR` 结束，没有统一的 `[DONE]`。
4. `x-ms-token` 响应头要保存，用于下一次请求的 `msToken`。

### 2.8 可复现 curl（占位符）

```bash
export DOUBAO_COOKIE='sessionid=REPLACE; ttwid=REPLACE; passport_csrf_token=REPLACE; s_v_web_id=REPLACE; msToken=REPLACE'
export DOUBAO_CSRF='REPLACE'
export DOUBAO_MS_TOKEN='REPLACE'
export DOUBAO_DEVICE_ID='REPLACE'
export DOUBAO_WEB_ID='REPLACE'
export DOUBAO_FP='REPLACE'

curl -N -sS -X POST "https://www.doubao.com/samantha/chat/completion?aid=582478&real_aid=582478&device_platform=web&language=zh&region=CN&sys_region=CN&pkg_type=release_version&version_code=20800&pc_version=2.1.7&client_platform=pc_client&runtime=web&runtime_version=3.5.4&samantha_web=1&use-olympus-account=1&device_id=${DOUBAO_DEVICE_ID}&tea_uuid=${DOUBAO_DEVICE_ID}&web_id=${DOUBAO_WEB_ID}&fp=${DOUBAO_FP}&msToken=${DOUBAO_MS_TOKEN}" \
  -H "Cookie: ${DOUBAO_COOKIE}" \
  -H "x-tt-passport-csrf-token: ${DOUBAO_CSRF}" \
  -H 'Content-Type: application/json' \
  -H 'Accept: text/event-stream' \
  -H 'Origin: https://www.doubao.com' \
  -H 'Referer: https://www.doubao.com/chat/' \
  -H 'agw-js-conv: str' \
  --data '{
    "messages": [
      {
        "content": "{\"text\":\"请用一句话介绍 GEO\"}",
        "content_type": 2001,
        "attachments": [],
        "references": []
      }
    ],
    "completion_option": {
      "is_regen": false,
      "with_suggest": true,
      "need_create_conversation": true,
      "launch_stage": 1,
      "is_replace": false,
      "is_delete": false,
      "is_ai_playground": false,
      "memory_type": 2,
      "message_from": 0,
      "use_deep_think": false,
      "use_auto_cot": false,
      "resend_for_regen": false,
      "enable_commerce_credit": false
    },
    "evaluate_option": {"web_ab_params": ""},
    "local_conversation_id": "REPLACE_UUID",
    "local_message_id": "REPLACE_UUID"
  }'
```

若改用 `/chat/completion`：

- 把 URL 换成 `/chat/completion?aid=497858&...`，body 换成 2.5.B；
- 如果返回 `710022002`，说明 `a_bogus` / `msToken` 没被正确注入，应改为浏览器内 `fetch`，不要继续重试。

---

## 3. 千问（qianwen.com / chat.qwen.ai）

千问有两个独立体系，必须分开接：

| 体系 | 主站 | 后端 | 凭据 |
|---|---|---|---|
| 国内版 | `www.qianwen.com` | `chat2.qianwen.com`、`chat2-api.qianwen.com`、`chat-side.qianwen.com` | Cookie `tongyi_sso_ticket` |
| 国际版 | `chat.qwen.ai` | `chat.qwen.ai/api/v2/*` | `Authorization: Bearer <token>` + Cookie |

### 3.1 国内版：请求路径与方法

| 路径 | 方法 | 用途 |
|---|---|---|
| `https://chat2.qianwen.com/api/v2/chat` | POST | 主对话，SSE |
| `https://chat2-api.qianwen.com/api/v2/session/page/list` | POST | 会话列表 |
| `https://chat2-api.qianwen.com/api/v1/session/delete/batch` | POST | 批量删除会话 |
| `https://chat-side.qianwen.com/api/v2/file/record/delete` | POST | 删除文件记录 |

查询参数（📖 `Chat2API/src/main/proxy/adapters/qwen.ts`）：

```text
biz_id=ai_qwen
chat_client=h5
device=pc
fr=pc
pr=qwen
ut=<设备 ID>
la=zh_CN
tz=Asia/Shanghai
wv=1
ve=1
nonce=<12 位小写字母数字>
timestamp=<毫秒时间戳>
sign=<前端签名>
sign_type=<签名类型>
```

请求头：

```http
Cookie: tongyi_sso_ticket=<登录票据>
Content-Type: application/json
Origin: https://www.qianwen.com
Referer: https://www.qianwen.com/
X-Platform: pc_tongyi
X-DeviceId: <设备 ID>
User-Agent: Mozilla/5.0 ... Chrome/...
```

`X-Platform` / `X-DeviceId` 来自公开实现；CORS 允许头里还包含 `x-xsrf-token`、`Authorization`，是否强校验未验证（⚠️）。

请求体（📖）：

```json
{
  "deep_search": "0",
  "req_id": "REPLACE_32_HEX",
  "model": "Qwen3.7-Max",
  "scene": "chat",
  "session_id": "REPLACE_32_HEX",
  "sub_scene": "chat",
  "temporary": false,
  "messages": [
    {
      "content": "请用一句话介绍 GEO",
      "mime_type": "text/plain",
      "meta_data": {"ori_query": "请用一句话介绍 GEO"}
    }
  ],
  "from": "default",
  "parent_req_id": "0",
  "enable_search": false,
  "biz_data": "{\"entryPoint\":\"tongyigw\"}",
  "scene_param": "first_turn",
  "chat_client": "h5",
  "client_tm": "1797263002000",
  "protocol_version": "v2",
  "biz_id": "ai_qwen"
}
```

### 3.2 国内版：签名是硬门槛（✅ 实测 + 📖 源码）

实测（❌ 无 `tongyi_sso_ticket`、无 `sign`）：

```http
HTTP/2 403
content-type: application/json

{"status":1,"code":"EX015","msg":"签名错误","data":{}}
```

这说明国内版不是「只带 Cookie 就能调」的简单接口。千问前端 `@ali/qianwen-web/4.18.7` 的运行时（`pre.js`）对以下路径显式启用签名（📖 源码）：

```text
/api/v1/session/msg/list
/api/v1/chat/snap
/api/v2/chat
/api/v1/chat/cancel
/ws/v1/web/asr
```

签名流程（📖 源码）：

1. 前端 `sign` 服务为请求生成 `nonce`、`timestamp`；
2. 调用 `getAuthData({data, scene, body})` 得到 `signedHeaders`；
3. 非聊天域还会把 `nonce`、`sign_type`、`timestamp`、`sign` 拼到查询串。

签名算法没有公开规范，本次没有逆向，也不建议自行实现。**可复现的做法**：

- 在浏览器 Network 面板对 `POST /api/v2/chat` 右键 **Copy as cURL**，拿到当次请求的完整 `sign`、`nonce`、`timestamp` 和签名头；
- 或让适配器复用用户浏览器页面（Playwright/CDP）直接在页面上下文发请求，让前端 SDK 自己签名。

注意：`sign` 有时间和随机数，不能长期缓存；公开项目 `Chat2API` 的国内版适配器只带 Cookie + `nonce` + `timestamp`，没有实现 `sign`，与本次实测的 `EX015` 一致，判断其国内链路当前不可直接使用（⚠️ 未用登录态验证，但静态代码与线上错误互证）。

### 3.3 国内版：响应与流式解析

公开实现按 SSE 解析（📖 `Chat2API/src/main/proxy/adapters/qwen.ts`），结构示例（非实测原文，⚠️ 未验证）：

```text
event: message
data: {
  "communication": {"sessionid": "REPLACE", "reqid": "REPLACE"},
  "data": {
    "messages": [
      {
        "mime_type": "text/plain",
        "content": "GEO 是……",
        "status": "complete",
        "meta_data": {
          "multi_load": [
            {"type": "deep_think", "content": {"think_content": "思考过程"}}
          ]
        }
      }
    ]
  }
}

event: complete
```

解析规则：

1. `communication.sessionid` / `reqid` 是要落库的会话与请求 ID。
2. `data.messages[]` 里 `mime_type` 为 `text/plain` 或 `multi_load/iframe` 的 `content` 是正文；公开实现按「长度增长」做 diff，说明它是**累计文本**而不是 token 增量，不能直接拼接。
3. 思考内容在 `meta_data.multi_load[]` 的 `type=deep_think`（或 `multimodal_chat_think`）里的 `content.think_content` / `content.content`。
4. 结束信号：`msg.status` 为 `complete` / `finished`，以及 `event: complete`。
5. 错误：`result.error_code != 0` 时读 `error_msg`；`status`/`code` 可能出现在顶层。

### 3.4 国际版：请求路径与方法

| 路径 | 方法 | 用途 | 实测 |
|---|---|---|---|
| `/api/models` | GET | 模型列表，公开可读 | ✅ `200 application/json` |
| `/api/v2/chats/new` | POST | 创建会话 | 未登录被 WAF 拦截（✅ 见 3.6） |
| `/api/v2/chat/completions?chat_id=...` | POST | 发消息，SSE | ⚠️ 未验证 |
| `/api/v2/chats/{id}` | DELETE | 删除会话 | 📖 |
| `/api/v2/files/getstsToken` | POST | 文件上传 STS | 📖 |

实测模型列表（✅ 2026-12-14）：

```json
{"data":[
  {"id":"qwen3.7-plus","name":"Qwen3.7-Plus"},
  {"id":"qwen3.8-max","name":"Qwen3.8-Max"}
]}
```

创建会话请求（📖）：

```json
{
  "title": "geo-probe",
  "models": ["qwen3.7-plus"],
  "chat_mode": "normal",
  "chat_type": "t2t",
  "timestamp": 1797263002
}
```

响应（📖）：

```json
{"success": true, "data": {"id": "REPLACE_CHAT_ID"}}
```

发消息请求体（📖 `qwen2API` / `Qwen-Reverse`）：

```json
{
  "stream": true,
  "version": "2.1",
  "incremental_output": true,
  "chat_id": "REPLACE_CHAT_ID",
  "chat_mode": "normal",
  "model": "qwen3.7-plus",
  "parent_id": null,
  "messages": [
    {
      "fid": "REPLACE_UUID",
      "parentId": null,
      "childrenIds": ["REPLACE_UUID"],
      "role": "user",
      "content": "请用一句话介绍 GEO",
      "user_action": "chat",
      "files": [],
      "timestamp": 1797263002,
      "models": ["qwen3.7-plus"],
      "chat_type": "t2t",
      "feature_config": {
        "thinking_enabled": false,
        "output_schema": "phase",
        "research_mode": "normal",
        "auto_thinking": false,
        "thinking_mode": "Disabled",
        "thinking_format": "summary",
        "auto_search": false
      },
      "extra": {"meta": {"subChatType": "t2t"}},
      "sub_chat_type": "t2t",
      "parent_id": null
    }
  ],
  "timestamp": 1797263002
}
```

注意：

- `stream=false` 会被上游拒绝（📖 Qwen-Reverse 注释为 live verified），统一按 `stream=true` 发，消费端再决定是否聚合。
- `chat_id` 同时出现在查询串和 body 里，不能只传一个。
- `feature_config` 决定思考/联网；GEO 测量建议关闭思考与自动搜索，保证答案可复现。

请求头（📖）：

```http
Authorization: Bearer <localStorage.token>
Cookie: token=<token>; cnaui=...; aui=...; sca=...; xlly_s=...; cna=...; _bl_uid=...; x-ap=...
Content-Type: application/json
origin: https://chat.qwen.ai
referer: https://chat.qwen.ai/
source: web
version: 0.3.26
x-request-id: <uuid>
bx-v: 2.5.37
bx-ua: <由 baxia 前端按请求生成>
bx-umidtoken: <阿里风控 token>
sec-ch-ua / sec-ch-ua-mobile / sec-ch-ua-platform: <Chrome 客户端提示>
x-accel-buffering: no
```

`version` / `bx-v` / `bx-ua` 是前端版本与风控指纹，公开项目会随前端升级调整（Chat2API 用 `0.2.7`，Qwen-Reverse 用 `0.3.26`）。`bx-ua` 公开实现按「每请求重新生成」处理；复用旧值有被 WAF 拦截的风险（⚠️ 具体判定窗口未验证）。

### 3.5 国际版：响应与流式解析

创建会话/模型列表是普通 JSON；发消息是 SSE，`data:` 里是 JSON，可能有也可能没有 `event:` 名，结束可能是 `[DONE]`，也可能直接 EOF（📖）。

核心字段（📖）：

```text
response.created.response_id     本轮响应 ID
choices[0].delta.phase           think / thinking_summary / answer / image_gen
choices[0].delta.status          typing / finished
choices[0].delta.content         文本增量
choices[0].delta.reasoning       旧版思考增量
choices[0].delta.extra.summary_thought.content[]  思考摘要
usage                            token 用量
```

解析规则：

1. `phase=think` 且 `status!=finished`：思考文本，归入 `reasoning`，不进答案。
2. `phase=thinking_summary`：取 `extra.summary_thought.content` 拼接，作为思考摘要；公开实现按长度 diff 去重。
3. `phase=answer` 或 `phase` 为空：`content` 是答案增量，直接追加。
4. `status=finished` 且 `phase` 为 `answer`/空：结束，读 `delta.finish_reason`，输出 `[DONE]` 语义。
5. 图片生成：`phase=image_gen`，`status=typing` 时 `content` 是图片 URL，`status=finished` 表示结束。
6. 错误：HTTP `401` 是鉴权失败，`429` 是限流，`text/html` 是 WAF 拦截，JSON 里可能是 `{"success":false,"data":{"code":"RateLimited","details":"...","num":7}}`。

### 3.6 国际版：WAF 是主要不确定性（✅ 实测 + 📖）

实测（❌ 未登录直接 POST `/api/v2/chats/new`，没带浏览器 WAF Cookie/指纹头）：

```http
HTTP/2 200
content-type: text/html; charset=utf-8

<!doctype html>
<meta name="aliyun_waf_aa" ...>
... 阿里云滑块验证页 "访问验证 / 请进行验证" ...
```

也就是说：**WAF 拦截时返回的是 HTML，不是 JSON**，不能按业务错误解析。公开项目记录（📖 Qwen-Reverse README，2026 年）：

- `chat.qwen.ai/api/v2` 受 `baxiaCommon.js 2.5.37` 保护；
- 每个请求需要按 `performance.now()` 生成 `bx-ua`，并携带 `acw_tc`、`cna`、`tfstk`、`isg`、`ssxmod_itna`、`x5sec` 等 WAF Cookie；
- 纯 HTTP 客户端会拿到 JS challenge 或 `RGV587_ERROR::SM`（拼图验证码）；
- 单 IP 并发 50 可成功，突发 80 会触发 WAF，冷却约 3–5 分钟。

这些是项目方压测结论，不是本平台的实测；但与我们「一次正常 GET 成功、一次无指纹 POST 直接吃滑块页」的现象一致。

合规提醒：公开项目里有自动解验证码、生成 `bx-ua`、代理轮换的实现，**本平台不采用**。我们只复用用户自己的浏览器会话，遇到验证就停下来让用户处理。

### 3.7 可复现 curl（占位符）

国际版创建会话：

```bash
export QWEN_TOKEN='REPLACE_JWT'
export QWEN_COOKIE='token=REPLACE_JWT; cnaui=REPLACE; aui=REPLACE; sca=REPLACE; x-ap=cn-hongkong'

curl -sS -X POST 'https://chat.qwen.ai/api/v2/chats/new' \
  -H "Authorization: Bearer ${QWEN_TOKEN}" \
  -H "Cookie: ${QWEN_COOKIE}" \
  -H 'Content-Type: application/json' \
  -H 'source: web' \
  -H 'version: 0.3.26' \
  -H 'Origin: https://chat.qwen.ai' \
  -H 'Referer: https://chat.qwen.ai/' \
  -H 'x-request-id: REPLACE_UUID' \
  -H 'bx-v: 2.5.37' \
  --data '{
    "title": "geo-probe",
    "models": ["qwen3.7-plus"],
    "chat_mode": "normal",
    "chat_type": "t2t",
    "timestamp": 1797263002
  }'
```

国际版发消息（把 `REPLACE_CHAT_ID` 换成上一步返回值）：

```bash
curl -N -sS -X POST "https://chat.qwen.ai/api/v2/chat/completions?chat_id=REPLACE_CHAT_ID" \
  -H "Authorization: Bearer ${QWEN_TOKEN}" \
  -H "Cookie: ${QWEN_COOKIE}" \
  -H 'Content-Type: application/json' \
  -H 'Accept: text/event-stream' \
  -H 'source: web' \
  -H 'version: 0.3.26' \
  -H 'Origin: https://chat.qwen.ai' \
  -H 'Referer: https://chat.qwen.ai/' \
  -H 'x-request-id: REPLACE_UUID' \
  -H 'bx-v: 2.5.37' \
  -H 'x-accel-buffering: no' \
  --data '{
    "stream": true,
    "version": "2.1",
    "incremental_output": true,
    "chat_id": "REPLACE_CHAT_ID",
    "chat_mode": "normal",
    "model": "qwen3.7-plus",
    "parent_id": null,
    "messages": [
      {
        "fid": "REPLACE_UUID",
        "parentId": null,
        "childrenIds": ["REPLACE_UUID"],
        "role": "user",
        "content": "请用一句话介绍 GEO",
        "user_action": "chat",
        "files": [],
        "timestamp": 1797263002,
        "models": ["qwen3.7-plus"],
        "chat_type": "t2t",
        "feature_config": {
          "thinking_enabled": false,
          "output_schema": "phase",
          "research_mode": "normal",
          "auto_thinking": false,
          "thinking_mode": "Disabled",
          "thinking_format": "summary",
          "auto_search": false
        },
        "extra": {"meta": {"subChatType": "t2t"}},
        "sub_chat_type": "t2t",
        "parent_id": null
      }
    ],
    "timestamp": 1797263002
  }'
```

国内版（`sign` 必须来自浏览器，不能凭空生成）：

```bash
export QWEN_CN_TICKET='REPLACE'
export QWEN_CN_DEVICE_ID='REPLACE'
export QWEN_CN_NONCE='REPLACE_12_CHARS'
export QWEN_CN_TS='1797263002000'
export QWEN_CN_SIGN='REPLACE_FROM_BROWSER'
export QWEN_CN_SIGN_TYPE='REPLACE'

curl -N -sS -X POST "https://chat2.qianwen.com/api/v2/chat?biz_id=ai_qwen&chat_client=h5&device=pc&fr=pc&pr=qwen&ut=${QWEN_CN_DEVICE_ID}&nonce=${QWEN_CN_NONCE}&timestamp=${QWEN_CN_TS}&sign=${QWEN_CN_SIGN}&sign_type=${QWEN_CN_SIGN_TYPE}" \
  -H "Cookie: tongyi_sso_ticket=${QWEN_CN_TICKET}" \
  -H 'Content-Type: application/json' \
  -H 'Origin: https://www.qianwen.com' \
  -H 'Referer: https://www.qianwen.com/' \
  -H 'X-Platform: pc_tongyi' \
  -H "X-DeviceId: ${QWEN_CN_DEVICE_ID}" \
  --data '{
    "deep_search": "0",
    "req_id": "REPLACE_32_HEX",
    "model": "Qwen3.7-Max",
    "scene": "chat",
    "session_id": "REPLACE_32_HEX",
    "sub_scene": "chat",
    "temporary": false,
    "messages": [
      {
        "content": "请用一句话介绍 GEO",
        "mime_type": "text/plain",
        "meta_data": {"ori_query": "请用一句话介绍 GEO"}
      }
    ],
    "from": "default",
    "parent_req_id": "0",
    "enable_search": false,
    "biz_data": "{\"entryPoint\":\"tongyigw\"}",
    "scene_param": "first_turn",
    "chat_client": "h5",
    "client_tm": "1797263002000",
    "protocol_version": "v2",
    "biz_id": "ai_qwen"
  }'
```

---

## 4. 公开开源实现核对

核对时间：2026-12-14。星数来自 GitHub 搜索结果页，最近提交来自仓库 `pushed_at` / commit atom；版本来自仓库内 `package.json` / `pyproject.toml` / 常量。

| 项目 | 版本 | 最近更新 | 星数 | 覆盖 | 许可证 | 结论 |
|---|---|---:|---:|---|---|---|
| [wangchuxiaoji-oss/doubao2api](https://github.com/wangchuxiaoji-oss/doubao2api) | 0.2.0 | 2026-05-24 | 370 | 豆包 `/chat/completion`、`/samantha/chat/completion`、图片/视频/音乐、浏览器桥接 | Apache-2.0 | **主参考**。错误码 `710012001` / `710012000` / `710022002` / `710022004` 与本次实测/代码一致；纯 HTTP 是否需 `a_bogus` 有分歧，需自测 |
| [Bitsea1/doubao-free-api](https://github.com/Bitsea1/doubao-free-api) | 无版本号（LLM-Red-Team 系 fork） | 2025-12-01 | 226 | 豆包旧版 `sessionid` 直连 | Apache-2.0 | **不推荐主参考**。原作者 `LLM-Red-Team/doubao-free-api` 已 404；协议停留在 2025 年，未覆盖当前 `a_bogus`/`msToken` 细节 |
| [YuJunZhiXue/qwen2API](https://github.com/YuJunZhiXue/qwen2API) | 2.0.0-go | 2026-06-13 | 980 | 仅 `chat.qwen.ai`（国际版） | GPL-3.0 | **国际版主参考**。`/api/v2/chats/new` + `/api/v2/chat/completions` + `delta.phase` 解析与本次线上模型列表一致 |
| [xiaoY233/Chat2API](https://github.com/xiaoY233/Chat2API) | 1.4.0 | 2026-05-28 | 1759 | 国际版 + 国内版 `qianwen.com` | GPL-3.0 | **国际版可参考；国内版不可直接用**。国内适配器缺 `sign`，与实测 `EX015` 互证 |
| [youssefvdel/qwengate](https://github.com/youssefvdel/qwengate) | 0.7.0 | 2026-08-21 | 222 | 仅国际版 | MIT | **限速/错误码参考**。有 `RateLimited data.num`、`FAIL_SYS_USER_VALIDATE`、`chat is in progress` 的成熟处理 |
| [AnonymoDGH/Qwen-Reverse](https://github.com/AnonymoDGH/Qwen-Reverse) | 0.1.6（PyPI 2026-08-14） | 2026-10-27 | 未记录 | 仅国际版，含匿名模式、SSE、文件/图片/视频 | MIT | **WAF 现状参考**。明确记录 2026 年 baxia 2.5.37、`RGV587_ERROR::SM`、并发阈值；但其自动解验证码/`bx-ua` 生成能力本项目不采用 |

补充：

- `LLM-Red-Team/qwen-free-api` 与 `LLM-Red-Team/doubao-free-api` 在 2026-12-14 均返回 404，不能再引用为「仍在维护」的项目（❌）。
- 以上项目全部是「非官方协议」，不能把星数当作稳定性保证；豆包/千问前端每次发版都可能改参数。

---

## 5. 风控特征、限速与重试建议

### 5.1 已知风控信号

| 平台 | 信号 | 含义 | 处理 |
|---|---|---|---|
| 豆包 | `{"code":710012001,"msg":"登录已过期"}` | `sessionid` 失效 | 停止，提示重新登录 |
| 豆包 | `gateway-error` + `710012000 [user invalid]` | 用户无效/凭据错误 | 停止，检查 Cookie 是否来自同一账号 |
| 豆包 | `710022002` | 风控/限流，常见于 `msToken` 为空或伪造 | 停止重试，刷新 `msToken` 或改浏览器桥接 |
| 豆包 | `710022004` | 需要验证码/人机验证 | 硬停止，人工处理；不自动解 |
| 豆包 | 响应头无 `x-ms-token` | 可能未经过风控层或被缓存（⚠️ 经验判断） | 暂停高频请求，先排查请求是否被代理/缓存 |
| 千问国际 | HTTP `401` | Token 失效 | 停止，重新登录/刷新 Token |
| 千问国际 | `{"success":false,"data":{"code":"RateLimited","num":7}}` | 账号级限流，`num` 小时 | 按 `num` 小时禁用该账号 |
| 千问国际 | `"chat is in progress"` | 同一会话并发 | 2–4 秒后重试，不要并发同会话 |
| 千问国际 | `FAIL_SYS_USER_VALIDATE` | 触发验证码 | 停止并切人工，至少冷却 5 分钟 |
| 千问国际 | `text/html` / `RGV587_ERROR::SM` / `F015` / `F011` | 阿里云 WAF / baxia | 停止该 IP 5 分钟以上；不换代理规避 |
| 千问国内 | HTTP `403` + `EX015 签名错误` | 缺签名或签名不匹配 | 重新从浏览器取签名，不能重试同一个 `sign` |
| 千问国内 | `success:false` / 非 0 `code` | 业务错误 | 读 `msg`，区分登录/参数/限流 |

### 5.2 建议限速

保守值（单账号、单平台）：

| 项 | 建议 |
|---|---|
| 并发 | 1（严格串行） |
| 请求间隔 | 10–20 秒 + ±30% 抖动；不要固定周期 |
| 每分钟上限 | ≤ 6 次/账号 |
| 每日上限 | 200–300 次/账号（非官方，按账号风险承受力再下调） |
| 单问题上下文 | 新会话、单轮、关闭联网/思考；不要复用长上下文 |
| 超时 | 连接 10s；首字节 30s；空闲 60s；总时长 180s |

### 5.3 重试策略

- **可重试**：网络超时、连接重置、HTTP 502/503/504、`chat is in progress`（2–4 秒）。
- **不可重试**：401、403 `EX015`、`710012001`、`710012000`、`710022004`、WAF HTML、`FAIL_SYS_USER_VALIDATE`。
- **限流**：`429` / `RateLimited` 按指数退避 30s → 2min → 10min；连续 3 次失败，禁用账号 30–60 分钟。
- **流中断**：如果已经输出过内容，不要重试（会产生重复/拼接错乱）；标记 `truncated=true`，保留已得内容。
- **验证码**：只记录状态并通知用户，不自动重试、不自动求解。
- **会话隔离**：一个 GEO 问题一个新会话；失败重试也新建会话，避免 `chat is in progress`。

---

## 6. 对 GEO 平台适配器的落地建议（本轮不写代码）

### 6.1 接口边界

现有 `app/platforms/base.py` 的 `ChatPlatform` 同时提供 `chat_json()` 和 `ask()`。网页版接口不适合 `chat_json()`：回答是自然语言，不能保证 JSON，强求结构化会引入额外解析失败。建议未来新增独立适配器（例如 `DoubaoWebPlatform` / `QwenWebPlatform`）：

- 只实现 `ask(question) -> PlatformAnswer`；
- `chat_json()` 明确抛 `PlatformUnavailable` 或由上层降级本地规则；
- 配置项只放开关、账号别名、会话文件路径、超时/限速，不把 Cookie/Token 写进环境变量明文。

### 6.2 模式标记

当前契约只有 `external` / `local_heuristic` 两种 mode。网页会话既不是官方 API，也不应该被当成 `external`，否则前端无法区分数据来源。建议在契约评审时新增 `web_session`（或等价枚举），并同步 `openapi.yaml`、Pydantic 模型、前端 `types.ts`；在评审通过前不要私自扩展。

### 6.3 引用抽取

GEO 的 PWC 依赖「答案中被引用的 URL / 位置」。两个平台的可得性不同：

| 平台 | 引用来源 | 可信度 |
|---|---|---|
| 豆包 | `block_type=10025` 的 `results[].text_card.url/title/summary/source_name` | 高，结构化 |
| 千问国际 | 公开客户端没有结构化引用字段；只能从答案 Markdown 链接兜底 | 低，需标注 `citation_source=answer_markdown` |
| 千问国内 | 公开客户端未解析出结构化引用；`messages[].content` 里可能有链接 | 未验证 |

适配器输出必须带 `citation_source`，不要把「答案里出现的链接」当成「模型实际引用」。

### 6.4 可复现性

每次调用记录：平台、模型、账号别名（哈希）、`conversation_id` / `response_id`、问题、答案、引用、`mode`、`latency_ms`、是否截断、错误码。网页版答案受账号、时间、联网开关影响，没有这些字段就无法做趋势对比。

### 6.5 默认关闭

`GEO_PLATFORM` 不增加网页版为默认值；网页版只作为显式开启的补充数据源。没有登录态、触发风控、WAF 拦截时统一降级本地规则，保证「无 Key 全链路可跑」这条硬约束不被破坏。

---

## 7. 未验证清单

以下内容本次没有真实账号，明确未验证，落地前必须逐项自测：

1. 登录态下豆包 `/chat/completion` 是否强制 `a_bogus`；`/samantha` 是否真的不需要。
2. 豆包 `patch_op` 的精确语义（增量还是替换）、`content_block` 文本是否累计。
3. 豆包 `sessionid` / `passport_csrf_token` 的具体有效期。
4. 豆包账号级 RPM/日限额、`710022002` / `710022004` 的触发阈值。
5. 千问国内版 `sign` 的算法与 `signedHeaders` 的具体头名；`X-DeviceId` 是否强校验。
6. 千问国内版登录态下的 SSE 原文、`multi_load` 结构、引用字段。
7. 千问国际版在真实 Token 下的 SSE 原文、`usage` 字段、WAF 放行条件。
8. 千问国际版 `version` / `bx-v` / `bx-ua` 的服务端校验强度与失效窗口。
9. 两个平台在同一账号下的并发/频率上限与封禁时长。
10. 网页版回答与官方 API（豆包 Ark / 千问 DashScope）在同一问题上的差异。

---

## 8. 实测记录

| # | 请求 | 结果 | 等级 |
|---|---|---|---|
| 1 | `GET https://www.doubao.com/chat/` | `200 text/html` | ✅ |
| 2 | `POST https://www.doubao.com/chat/completion?aid=497858&device_platform=web&samantha_web=1`，无 Cookie | `200 application/json`，`code=710012001`，响应头含 `x-ms-token` | ✅ |
| 3 | 同上，`aid=582478` | 同样的 `710012001` | ✅ |
| 4 | `POST https://www.doubao.com/samantha/chat/completion?aid=582478...`，无 Cookie | `200 text/event-stream`，`event: gateway-error`，`710012000 [user invalid]` | ✅ |
| 5 | `GET https://www.qianwen.com/` | `200 text/html`，`Set-Cookie: XSRF-TOKEN=...; Path=/`（无 Max-Age） | ✅ |
| 6 | `GET https://qianwen.com/` | `301 → http://www.qianwen.com/` | ✅ |
| 7 | `GET https://tongyi.aliyun.com/` | `301 → http://qianwen.aliyun.com/` | ✅ |
| 8 | `POST https://chat2.qianwen.com/api/v2/chat?...`，无 Ticket、无 sign | `403 application/json`，`{"status":1,"code":"EX015","msg":"签名错误"}` | ✅ |
| 9 | `POST https://chat2-api.qianwen.com/api/v2/session/page/list?...`，无 Ticket | `200 {"code":0,"msg":"success","success":true}`，无数据 | ✅ |
| 10 | `GET https://chat.qwen.ai/` | `200 text/html`，`Set-Cookie: acw_tc=...; Max-Age=1800` | ✅ |
| 11 | `GET https://chat.qwen.ai/api/models` | `200 application/json`，返回 `qwen3.7-plus`、`qwen3.8-max` | ✅ |
| 12 | `POST https://chat.qwen.ai/api/v2/chats/new`，无浏览器 WAF 头 | `200 text/html`，阿里云滑块验证页 | ✅ |

未做的实测：任何带真实 Cookie/Token 的对话请求、任何验证码处理、任何高频/并发压测。原因是没有用户凭据，且硬约束禁止破解验证码和绕过登录。

---

## 9. 参考

- 豆包协议实现：[doubao2api](https://github.com/wangchuxiaoji-oss/doubao2api)（0.2.0，2026-05-24）
- 豆包旧版实现：[Bitsea1/doubao-free-api](https://github.com/Bitsea1/doubao-free-api)（2025-12-01）
- 千问国际版：[qwen2API](https://github.com/YuJunZhiXue/qwen2API)（2.0.0-go，2026-06-13）
- 千问双版本：[Chat2API](https://github.com/xiaoY233/Chat2API)（1.4.0，2026-05-28）
- 千问限速/错误码：[qwengate](https://github.com/youssefvdel/qwengate)（0.7.0，2026-08-21）
- 千问 WAF 现状：[Qwen-Reverse](https://github.com/AnonymoDGH/Qwen-Reverse)（0.1.6，2026-10-27）
- 方法论来源：仓库根目录 `README.md`（PWC 与可见性定义，§1）
