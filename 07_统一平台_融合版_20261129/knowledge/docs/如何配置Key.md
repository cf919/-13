# 如何配置大模型 Key（D4）

> 现状：线上 `121.36.39.46` **已配置 DeepSeek**（`deepseek-chat`），页脚显示 `引擎：llm（deepseek-chat）`。
> 下面四步配好并重启，就会变成 `引擎：llm（模型名）`。

## 一、你需要什么

一个 **OpenAI 兼容**接口的 Key（`POST {BASE_URL}/chat/completions` + `Authorization: Bearer`）。常见选择：

| 提供方 | BASE_URL | MODEL 示例 | 备注 |
|---|---|---|---|
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` | 本项目实测可用，1.5 s/题 |
| 智谱 | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | 免费额度较多 |
| 月之暗面 | `https://api.moonshot.cn/v1` | `moonshot-v1-8k` | |
| 通义（兼容模式） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | **国内服务器直连不通**（实测超时），需中转 |

## 二、配置（服务器上）

```bash
ssh root@121.36.39.46
cd /opt/tea-platform
cp .env .env.bak

# 四个变量，按你的提供方替换
sed -i 's|^TEA_LLM=.*|TEA_LLM=1|'                            .env
sed -i 's|^TEA_LLM_API_KEY=.*|TEA_LLM_API_KEY=sk-你的key|'    .env
sed -i 's|^TEA_LLM_BASE_URL=.*|TEA_LLM_BASE_URL=https://api.deepseek.com/v1|' .env
sed -i 's|^TEA_LLM_MODEL=.*|TEA_LLM_MODEL=deepseek-chat|'     .env
sed -i 's|^TEA_LLM_TIMEOUT_S=.*|TEA_LLM_TIMEOUT_S=12|'        .env

systemctl restart tea-platform
```

> `config.py` 只在进程启动时读 `.env`，**改完必须重启**。
> 也可以用 `nano .env` 手动改，效果一样。

## 三、验证

```bash
curl -s -X POST http://127.0.0.1/api/agent/ask \
  -H 'Content-Type: application/json' \
  -d '{"q":"最新快照有多少条报价"}' \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print(d['engine']);print([l for l in d['answer'].split(chr(10)) if l.startswith('引擎')])"
```

期望：

```
llm
['引擎：llm（deepseek-chat）']
```

页脚括号里就是 `.env` 里 `TEA_LLM_MODEL` 的值——填 `gpt-4o-mini` 就显示 `gpt-4o-mini`。

再跑一遍 32 题回归：

```bash
cd /opt/tea-platform && .venv/bin/python knowledge/eval/agent_eval.py | tail -20
```

期望 `passed: true`、`completion_rate 1.0`，且 `details[].engine` 为 `llm`。

## 四、关闭 / 换模型

- **关闭**：把 `TEA_LLM_API_KEY=` 清空（或 `TEA_LLM=0`），重启 → 回到 `引擎：local`。
- **换模型**：只改 `TEA_LLM_MODEL`（和必要时 `BASE_URL`、`API_KEY`），重启。
- **换提供方**：三个一起改（BASE_URL / MODEL / API_KEY），Key 不通用。

## 五、常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 页脚 `引擎：local（回退原因：未配置 TEA_LLM_API_KEY）` | Key 没读到 | 检查 `.env` 有没有多余空格/引号；确认重启过 |
| `LLM 不可达/超时（URLError）` | 服务器连不上该域名 | 换国内可达的中转（OpenAI 官方直连实测不通） |
| `LLM 不可达/超时（HTTPError）` | 模型名错、Key 无效、余额不足 | 核对 `MODEL` 与提供方文档；看返回码 400/401/429 |
| `LLM 输出含事实外数字 …，已回退` | 模型自己算了数或编了数 | 守卫在防错，属正常；换更强模型或降低温度 |
| 回答变慢（>5 s/题） | 模型/网络慢 | 调大 `TEA_LLM_TIMEOUT_S`，或换 `flash/mini` 类小模型 |

## 六、安全

- Key **只放服务器 `/opt/tea-platform/.env`**，不要写进代码、不要提交 git、不要放进交付包。
- 不要发到群聊/文档里；一旦泄露，去服务商后台重置。
- 本项目 2026-12-08 配置并验证过 DeepSeek；中途按要求撤下过一次，随后又填回。Key 只存在服务器 `.env`，本地脚本与备份已清理。
