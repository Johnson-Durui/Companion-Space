# Rules of the model services

For maintainers. Every preset in [`services/api/app/llm/presets.json`](../services/api/app/llm/presets.json) relies on what a vendor says about its own service. This page lists those statements, where they stand and when they were read. **All were read on 23 December 2026.**

The tests do not call any service. [`services/api/tests/fakes/model_services.json`](../services/api/tests/fakes/model_services.json) holds the same rules in a form that a stand-in applies, so a preset that breaks a rule fails in the tests.

**Before each release** open every address again, correct this page, the stand-in and the presets, and enter newly announced endings under `ending` in the presets. A learner who uses such a model then sees the date and the replacement in the settings. The app never changes a chosen model by itself.

## What a request may contain

| Service | Rule that the app depends on | Read at |
|---|---|---|
| Anthropic | Claude 4.7 and later take no `temperature` but 1. Older ones take none but 1 while thinking. `max_tokens` covers thinking and answer. Sonnet 5.6 always thinks; `output_config.effort` sets how much. | [thinking](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration), [effort](https://platform.claude.com/docs/en/build-with-claude/effort) |
| OpenAI | Models that reason refuse `max_tokens` and want `max_completion_tokens`, which covers reasoning and answer. OpenAI advises to reserve at least 25,000 tokens. `reasoning_effort: none` switches reasoning off for GPT-6 Luna, but is refused by GPT-6 Astra, 6.1 Sol and the 6.2 models. | [chat](https://developers.openai.com/api/docs/api-reference/chat/create), [reasoning](https://developers.openai.com/api/docs/guides/reasoning), [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) |
| Google Gemini | `maxOutputTokens` includes thoughts. 2.5 models take `thinkingBudget`, later ones `thinkingLevel`; both together are refused. Sampling settings are deprecated from 3.5 on. The present speech models speak the whole text and take directions in `speech_metadata.style`. | [thinking](https://aistudio.google.com/docs/thinking), [troubleshooting](https://aistudio.google.com/docs/troubleshooting), [speech](https://aistudio.google.com/docs/models/gemini-3.8-flash-tts) |
| Kimi | K3 models always think, take only temperature 1 and count thinking against the limit; at least 16,000 tokens are advised. | [thinking models](https://platform.kimi.com/docs/guide/use-thinking-models), [chat](https://platform.kimi.com/docs/api/chat) |
| DeepSeek | Thinks unless `thinking.type` is `disabled`. Ignores the temperature while thinking. That thinking counts against `max_tokens` follows from its default limits; it is not stated in words. | [thinking mode](https://api-docs.deepseek.com/guides/thinking_mode), [chat](https://api-docs.deepseek.com/api/create-chat-completion) |
| Alibaba Model Studio | Qwen 3.8 and 4 think unless `enable_thinking` is false. For `qwen4-max` the limit covers thinking. | [deep thinking](https://www.alibabacloud.com/help/en/model-studio/deep-thinking), [chat](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions) |
| Volcengine Ark | Seed 2.1 thinks unless `thinking.type` is `disabled`. `max_tokens` does not cover the thinking of these two models. | [parameters](https://ark.volcengine.com/region:cn-beijing/docs/model-parameter-support), [chat](https://ark.volcengine.com/region:cn-beijing/docs/chat-api) |
| BigModel | `thinking.type` is `enabled` or `disabled`. Its pages do not say clearly whether `glm-4.7-flash` can switch thinking off. | [chat](https://docs.bigmodel.cn/api-reference/%E6%A8%A1%E5%9E%8B-api/%E5%AF%B9%E8%AF%9D%E8%A1%A5%E5%85%A8), [thinking](https://docs.bigmodel.cn/cn/guide/capabilities/thinking-mode) |
| SiliconFlow | `stream_options` is not among the documented settings. The app asks for it once to count tokens, and leaves it out when it is refused. | [chat](https://docs.siliconflow.cn/docs/api/chat-completions-post) |
| OpenRouter | Thinking counts against `max_tokens` for most models; an answer cut short in its thoughts is empty and ends with `length`. | [reasoning](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens), [parameters](https://openrouter.ai/docs/api-reference/parameters) |
| Ollama, LM Studio | Ollama documents `stream_options` and counts thinking against the limit. LM Studio documents neither. | [Ollama](https://docs.ollama.com/api/openai-compatibility), [LM Studio](https://lmstudio.ai/docs/developer/openai-compat/chat-completions) |

What is not in this table is not assumed: when a service refuses a setting, the app reads which one, leaves it out from then on and says so in the connection test.

## Models that end

| Model | Ends | Instead | Read at |
|---|---|---|---|
| OpenAI `gpt-4.1-mini`, `gpt-4.1`, `gpt-4o`, `gpt-4o-mini` | 14 January 2027 | `gpt-6-luna` | [deprecations](https://developers.openai.com/api/docs/deprecations) |
| Gemini `gemini-2.5-flash-preview-tts`, `gemini-2.5-pro-preview-tts` | 30 January 2027 | `gemini-3.8-flash-tts` | [deprecations](https://aistudio.google.com/docs/deprecations) |
| Anthropic `claude-opus-4-5` | 22 January 2027 | `claude-opus-5-6` | [deprecations](https://platform.claude.com/docs/en/about-claude/model-deprecations) |
| Anthropic `claude-sonnet-4-5` | ended 30 November 2026 | `claude-sonnet-5-6` | same page |
| Copilot `claude-sonnet-4.5`, `claude-sonnet-4.6` | ended 1 September 2026 | Copilot names Claude Sonnet 5; the preset uses the default model of its command line, `claude-sonnet-5.5` | [changelog](https://blog.github.com/changelog/2026-08-31-selected-github-copilot-models-deprecated/), [command line](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference) |

No ending is announced for the models that the presets use. Anthropic keeps `claude-sonnet-5-6` until 21 December 2027 at least. The pages above name no ending for the models of the other presets.

## Programs of a subscription

| Program | Note | Read at |
|---|---|---|
| Gemini CLI | Google moved free accounts and Google One to Antigravity on 18 June 2026. `pro` and `flash` stand for the present models. | [docs](https://geminicli.com/docs/), [reference](https://geminicli.com/docs/cli/cli-reference/) |
| Claude Code | `sonnet`, `opus` and `haiku` stand for the present models. | [model configuration](https://code.claude.com/docs/en/model-config) |
| Codex | `gpt-6.2-astra` is still offered; `gpt-6.3-astra` is recommended. | [models](https://learn.chatgpt.com/docs/models) |
| Antigravity | Its pages list no model names, so the names in the preset are not confirmed there. `agy models` shows the present ones. | [reference](https://antigravity.google/docs/cli/reference.md) |
