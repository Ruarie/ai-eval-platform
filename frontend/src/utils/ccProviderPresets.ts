/**
 * 由 cc-switch (MIT License, Copyright (c) 2025 Jason Young) 的
 * src/config/*ProviderPresets.ts (commit 0b7e5cba55721ff6728a46364652ffada203565b)
 * 归一化生成的供应商预设目录。
 *
 * 只保留连接事实（协议/Base URL/默认模型/公开控制台入口），已去除推广与返利查询参数；
 * 原始项目：https://github.com/farion1231/cc-switch
 * 许可证全文见 docs/third-party/cc-switch-MIT.txt。
 */

import type { ProtocolType } from '../api/types.ts'
import type { ProviderLogoKey } from './providerLogo.ts'

export interface CcProviderProtocolPreset {
  base_url: string
  model: string
}

export interface CcProviderPreset {
  id: string
  name: string
  vendor: ProviderLogoKey
  protocols: Partial<Record<ProtocolType, CcProviderProtocolPreset>>
  website_url?: string
  api_key_url?: string
  family?: string
  plan?: string
  region?: string
  category?: string
  requires_oauth?: boolean
  unsupported_reason?: string
  endpoint_candidates?: string[]
}

export const CC_PROVIDER_PRESETS: readonly CcProviderPreset[] = [
  {
    "id": "88api",
    "name": "88API",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.88api.net/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.88api.net/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://88api.net",
    "api_key_url": "https://88api.net/sign-up",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.88api.net/",
      "https://88api.net/",
      "https://api.88api.net/v1",
      "https://88api.net/v1"
    ]
  },
  {
    "id": "9527code",
    "name": "9527CODE",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://9527code.fun/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://9527code.fun/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://9527code.fun/register",
    "api_key_url": "https://9527code.fun",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://9527code.fun/",
      "https://9527code.fit/",
      "https://9527.codes/",
      "https://api.9527.codes/",
      "https://cdn.9527.codes/",
      "https://9527code.fun/v1",
      "https://9527code.fit/v1",
      "https://9527.codes/v1"
    ]
  },
  {
    "id": "agent-plan",
    "name": "火山 Agent Plan",
    "vendor": "volcengine",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://ark.cn-beijing.volces.com/api/plan",
        "model": "ark-code-latest"
      },
      "openai_chat": {
        "base_url": "https://ark.cn-beijing.volces.com/api/plan/v3",
        "model": "ark-code-latest"
      },
      "openai_responses": {
        "base_url": "https://ark.cn-beijing.volces.com/api/plan/v3",
        "model": "ark-code-latest"
      }
    },
    "website_url": "https://www.volcengine.com/activity/agentplan",
    "api_key_url": "https://www.volcengine.com/activity/agentplan",
    "family": "volcengine",
    "plan": "agentPlan",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://ark.cn-beijing.volces.com/api/plan/v3"
    ]
  },
  {
    "id": "coding-plan",
    "name": "火山 Coding Plan",
    "vendor": "volcengine",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://ark.cn-beijing.volces.com/api/coding",
        "model": "ark-code-latest"
      },
      "openai_chat": {
        "base_url": "https://ark.cn-beijing.volces.com/api/coding/v3",
        "model": "ark-code-latest"
      },
      "openai_responses": {
        "base_url": "https://ark.cn-beijing.volces.com/api/coding/v3",
        "model": "ark-code-latest"
      }
    },
    "website_url": "https://www.volcengine.com/activity/codingplan",
    "api_key_url": "https://www.volcengine.com/activity/codingplan",
    "family": "volcengine",
    "plan": "codingPlan",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://ark.cn-beijing.volces.com/api/coding/v3"
    ]
  },
  {
    "id": "preset-138",
    "name": "模力方舟",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://moark.com/anthropic",
        "model": "deepseek-v4.1-flash"
      },
      "openai_chat": {
        "base_url": "https://api.moark.com/v1",
        "model": "deepseek-v4.1-flash"
      },
      "openai_responses": {
        "base_url": "https://moark.com/v1",
        "model": "deepseek-v4.1-flash"
      }
    },
    "website_url": "https://moark.com",
    "api_key_url": "https://moark.com/dashboard/tokens",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://moark.com/anthropic",
      "https://moark.com/v1"
    ]
  },
  {
    "id": "ai",
    "name": "千问AI平台",
    "vendor": "qwen",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://maas.qianwenaiapi.com/apps/anthropic",
        "model": "qwen3.8-max"
      },
      "openai_chat": {
        "base_url": "https://maas.qianwenaiapi.com/compatible-mode/v1",
        "model": "qwen3.8-max"
      },
      "openai_responses": {
        "base_url": "https://maas.qianwenaiapi.com/compatible-mode/v1",
        "model": "qwen3.8-max"
      }
    },
    "website_url": "https://platform.qianwenai.com",
    "api_key_url": "https://platform.qianwenai.com/home/api-keys",
    "family": "qianwen",
    "plan": "payg",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://maas.qianwenaiapi.com/apps/anthropic",
      "https://dashscope.aliyuncs.com/apps/anthropic",
      "https://maas.qianwenaiapi.com/compatible-mode/v1",
      "https://dashscope.aliyuncs.com/compatible-mode/v1"
    ]
  },
  {
    "id": "ai-coding-plan",
    "name": "千问AI平台 Coding Plan",
    "vendor": "qwen",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://coding.dashscope.aliyuncs.com/apps/anthropic",
        "model": "qwen3.7-plus"
      }
    },
    "website_url": "https://bailian.console.aliyun.com",
    "family": "qianwen",
    "plan": "codingPlan",
    "category": "cn_official"
  },
  {
    "id": "ai-token-plan",
    "name": "千问AI平台 Token Plan",
    "vendor": "qwen",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://token-plan.maas.qianwenaiapi.com/apps/anthropic",
        "model": "qwen3.8-max"
      },
      "openai_chat": {
        "base_url": "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1",
        "model": "qwen3.8-max"
      },
      "openai_responses": {
        "base_url": "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1",
        "model": "qwen3.8-max"
      }
    },
    "website_url": "https://platform.qianwenai.com/pricing/token-plan",
    "api_key_url": "https://platform.qianwenai.com/home/api-keys",
    "family": "qianwen",
    "plan": "tokenPlan",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://token-plan.maas.qianwenaiapi.com/apps/anthropic",
      "https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic",
      "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1",
      "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
    ]
  },
  {
    "id": "preset-176",
    "name": "自定义网关",
    "vendor": "openai",
    "protocols": {},
    "unsupported_reason": "自建或自定义网关模板，请在平台手动填写服务 URL、协议和 Model ID"
  },
  {
    "id": "a6api",
    "name": "A6API",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.a6api.vip/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://api.a6api.vip/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.a6api.vip/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.a6api.vip",
    "api_key_url": "https://a6api.vip",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.a6api.vip/v1"
    ]
  },
  {
    "id": "aicodemirror",
    "name": "AICodeMirror",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.aicodemirror.net/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.aicodemirror.net/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.aicodemirror.net",
    "api_key_url": "https://www.aicodemirror.net",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.aicodemirror.net/",
      "https://api.claudecode.net.cn/",
      "https://api.aicodemirror.ai/",
      "https://api.aicodemirror.net/v1",
      "https://api.claudecode.net.cn/v1",
      "https://api.aicodemirror.ai/v1"
    ]
  },
  {
    "id": "aicodewith",
    "name": "AICodeWith",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.aicodewith.ai/",
        "model": "claude-sonnet-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.aicodewith.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://aicodewith.ai",
    "api_key_url": "https://aicodewith.ai/login",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.aicodewith.ai/",
      "https://api.aicodewith.ai/v1",
      "https://api.aicodewith.ai/gemini_cli"
    ]
  },
  {
    "id": "aicoding",
    "name": "AICoding",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.aicoding.inc/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.aicoding.inc/",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://aicoding.inc",
    "api_key_url": "https://aicoding.inc/i/CCSWITCH",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.aicoding.inc/"
    ]
  },
  {
    "id": "aicoming",
    "name": "AIComing",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.aicoming.top/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.aicoming.top/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://aicoming.top",
    "api_key_url": "https://aicoming.top/console",
    "category": "aggregator"
  },
  {
    "id": "aigocode",
    "name": "AIGoCode",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.aigocode.dev/",
        "model": "claude-fable-5-1"
      },
      "openai_responses": {
        "base_url": "https://api.aigocode.dev/",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://aigocode.net",
    "api_key_url": "https://aigocode.net/invite/CC-SWITCH",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.aigocode.dev/",
      "https://api.aigocode.app/"
    ]
  },
  {
    "id": "aihubmix",
    "name": "AiHubMix",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://aihubmix.com/",
        "model": "claude-opus-5-5"
      },
      "openai_chat": {
        "base_url": "https://aihubmix.com/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://aihubmix.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://aihubmix.com",
    "api_key_url": "https://aihubmix.com",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://aihubmix.com/",
      "https://api.aihubmix.com/",
      "https://aihubmix.com/v1",
      "https://api.aihubmix.com/v1"
    ]
  },
  {
    "id": "alltokens",
    "name": "AllTokens",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://alltokens.cc/",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://alltokens.cc/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://alltokens.cc",
    "api_key_url": "https://alltokens.cc",
    "category": "aggregator"
  },
  {
    "id": "alltokens-si",
    "name": "AllTokens SI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://alltokens.si/",
        "model": "claude-sonnet-5.5"
      },
      "openai_chat": {
        "base_url": "https://alltokens.si/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://alltokens.si/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://alltokens.si",
    "api_key_url": "https://alltokens.si/enterprise-register",
    "category": "aggregator"
  },
  {
    "id": "amux",
    "name": "Amux",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.amux.ai/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://api.amux.ai/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.amux.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://amux.ai",
    "api_key_url": "https://amux.ai",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.amux.ai/v1"
    ]
  },
  {
    "id": "apikey-fun",
    "name": "APIKEY.FUN",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.apikey.fan/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.apikey.fan/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://apikey.fan",
    "api_key_url": "https://apikey.fan",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.apikey.fan/",
      "https://api.apikey.fun/",
      "https://slb.apikey.fun/",
      "https://api.apikey.fan/v1",
      "https://api.apikey.fun/v1",
      "https://slb.apikey.fun/v1"
    ]
  },
  {
    "id": "apinebula",
    "name": "APINebula",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://apinebula.cc/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://apinebula.cc/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://apinebula.cc/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://apinebula.cc",
    "api_key_url": "https://apinebula.cc/VjM74M",
    "category": "third_party",
    "endpoint_candidates": [
      "https://apinebula.cc/",
      "https://apinebula.ai/",
      "https://apinebula.cc/v1",
      "https://apinebula.ai/v1"
    ]
  },
  {
    "id": "apione",
    "name": "APIONE",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.apione.ai/",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.apione.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://apione.ai",
    "api_key_url": "https://apione.ai/zh",
    "category": "aggregator"
  },
  {
    "id": "astron-coding-plan",
    "name": "Astron Coding Plan",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://maas-coding-api.cn-huabei-1.xf-yun.com/anthropic",
        "model": "astron-code-latest"
      },
      "openai_responses": {
        "base_url": "https://maas-coding-api.cn-huabei-1.xf-yun.com/v1",
        "model": "astron-code-latest"
      }
    },
    "website_url": "https://maas.xfyun.cn/packageSubscription",
    "api_key_url": "https://maas.xfyun.cn/packageSubscription",
    "family": "astron",
    "plan": "codingPlan",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://maas-coding-api.cn-huabei-1.xf-yun.com/anthropic",
      "https://maas-coding-api.cn-huabei-1.xf-yun.com/v1"
    ]
  },
  {
    "id": "astron-maas",
    "name": "Astron MaaS",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://maas-api.cn-huabei-1.xf-yun.com/anthropic",
        "model": "spark-x2.6"
      }
    },
    "website_url": "https://maas.xfyun.cn",
    "family": "astron",
    "plan": "payg",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://maas-api.cn-huabei-1.xf-yun.com/anthropic"
    ]
  },
  {
    "id": "atlascloud",
    "name": "AtlasCloud",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.atlascloud.ai/",
        "model": "zai-org/glm-5.3"
      },
      "openai_chat": {
        "base_url": "https://api.atlascloud.ai/v1",
        "model": "zai-org/glm-5.3"
      }
    },
    "website_url": "https://www.atlascloud.ai/console/coding-plan",
    "api_key_url": "https://www.atlascloud.ai/console/coding-plan",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.atlascloud.ai/",
      "https://api.atlascloud.ai/v1"
    ]
  },
  {
    "id": "aws-bedrock",
    "name": "AWS Bedrock",
    "vendor": "custom",
    "protocols": {},
    "website_url": "https://aws.amazon.com/bedrock",
    "category": "cloud_provider",
    "unsupported_reason": "需要 AWS Bedrock 原生签名协议，当前平台未支持该协议"
  },
  {
    "id": "aws-bedrock-aksk",
    "name": "AWS Bedrock (AKSK)",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://bedrock-runtime.${aws_region}.amazonaws.com/",
        "model": "global.anthropic.claude-opus-5"
      }
    },
    "website_url": "https://aws.amazon.com/bedrock",
    "family": "aws-bedrock",
    "plan": "aksk",
    "category": "cloud_provider"
  },
  {
    "id": "aws-bedrock-api-key",
    "name": "AWS Bedrock (API Key)",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://bedrock-runtime.${aws_region}.amazonaws.com/",
        "model": "global.anthropic.claude-opus-5"
      }
    },
    "website_url": "https://aws.amazon.com/bedrock",
    "family": "aws-bedrock",
    "plan": "apiKey",
    "category": "cloud_provider"
  },
  {
    "id": "azure-openai",
    "name": "Azure OpenAI",
    "vendor": "openai",
    "protocols": {
      "openai_responses": {
        "base_url": "https://your_resource_name.openai.azure.com/openai",
        "model": "gpt-5.6-sol"
      }
    },
    "website_url": "https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/codex",
    "category": "third_party",
    "endpoint_candidates": [
      "https://your_resource_name.openai.azure.com/openai"
    ]
  },
  {
    "id": "baidu-qianfan",
    "name": "Baidu Qianfan",
    "vendor": "qianfan",
    "protocols": {
      "openai_responses": {
        "base_url": "https://qianfan.baidubce.com/v2",
        "model": "deepseek-v4-flash"
      }
    },
    "website_url": "https://cloud.baidu.com/product/qianfan_modelbuilder",
    "api_key_url": "https://console.bce.baidu.com/qianfan/ais/console/applicationConsole/application",
    "family": "baidu-qianfan",
    "plan": "payg",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://qianfan.baidubce.com/v2"
    ]
  },
  {
    "id": "baidu-qianfan-coding-plan",
    "name": "Baidu Qianfan Coding Plan",
    "vendor": "qianfan",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://qianfan.baidubce.com/anthropic/coding",
        "model": "qianfan-code-latest"
      },
      "openai_chat": {
        "base_url": "https://qianfan.baidubce.com/v2/coding",
        "model": "qianfan-code-latest"
      }
    },
    "website_url": "https://cloud.baidu.com/product/qianfan_modelbuilder",
    "api_key_url": "https://console.bce.baidu.com/qianfan/ais/console/applicationConsole/application",
    "family": "baidu-qianfan",
    "plan": "codingPlan",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://qianfan.baidubce.com/anthropic/coding",
      "https://qianfan.baidubce.com/v2/coding"
    ]
  },
  {
    "id": "baidu-qianfan-token-plan",
    "name": "Baidu Qianfan Token Plan",
    "vendor": "qianfan",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://qianfan.baidubce.com/anthropic/tokenplan/personal",
        "model": "deepseek-v4-flash"
      },
      "openai_chat": {
        "base_url": "https://qianfan.baidubce.com/v2/tokenplan/personal",
        "model": "deepseek-v4-flash"
      }
    },
    "website_url": "https://cloud.baidu.com/product/codingplan.html",
    "api_key_url": "https://console.bce.baidu.com/qianfan/resource/token-plan",
    "family": "baidu-qianfan",
    "plan": "tokenPlan",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://qianfan.baidubce.com/anthropic/tokenplan/personal",
      "https://qianfan.baidubce.com/v2/tokenplan/personal"
    ]
  },
  {
    "id": "bailing",
    "name": "BaiLing",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.ant-ling.com/anthropic",
        "model": "Ling-2.6-1T"
      },
      "openai_chat": {
        "base_url": "https://api.ant-ling.com/v1",
        "model": "Ling-2.6-1T"
      }
    },
    "website_url": "https://developer.ant-ling.com/zh-CN/docs",
    "api_key_url": "https://chat.ant-ling.com/open",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.ant-ling.com/v1"
    ]
  },
  {
    "id": "baseten",
    "name": "Baseten",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://inference.baseten.co/",
        "model": "zai-org/GLM-5.3"
      },
      "openai_chat": {
        "base_url": "https://inference.baseten.co/v1",
        "model": "zai-org/GLM-5.3"
      }
    },
    "website_url": "https://www.baseten.co",
    "api_key_url": "https://app.baseten.co/settings/api_keys",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://inference.baseten.co/",
      "https://inference.baseten.co/v1"
    ]
  },
  {
    "id": "bigmodel-api-key",
    "name": "BigModel API Key",
    "vendor": "zhipu",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://open.bigmodel.cn/api/anthropic",
        "model": "GLM-5.3"
      }
    },
    "website_url": "https://open.bigmodel.cn",
    "api_key_url": "https://open.bigmodel.cn",
    "category": "cn_official"
  },
  {
    "id": "botcf",
    "name": "BotCF",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://botcf.com/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://botcf.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://botcf.com",
    "api_key_url": "https://botcf.com/console/token",
    "category": "aggregator"
  },
  {
    "id": "buytoken",
    "name": "BuyToken",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.buytoken.work/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.buytoken.work/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://buytoken.work",
    "api_key_url": "https://buytoken.work/sign-up",
    "category": "aggregator"
  },
  {
    "id": "byteplus",
    "name": "BytePlus",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://ark.ap-southeast.bytepluses.com/api/coding",
        "model": "ark-code-latest"
      },
      "openai_chat": {
        "base_url": "https://ark.ap-southeast.bytepluses.com/api/coding/v3",
        "model": "ark-code-latest"
      },
      "openai_responses": {
        "base_url": "https://ark.ap-southeast.bytepluses.com/api/coding/v3",
        "model": "ark-code-latest"
      }
    },
    "website_url": "https://www.byteplus.com/en/product/modelark",
    "api_key_url": "https://www.byteplus.com/en/product/modelark",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://ark.ap-southeast.bytepluses.com/api/coding/v3"
    ]
  },
  {
    "id": "ccsub",
    "name": "CCSub",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.ccsub.net/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://www.ccsub.net/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://www.ccsub.net/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.ccsub.net",
    "api_key_url": "https://www.ccsub.net",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://www.ccsub.net/v1"
    ]
  },
  {
    "id": "cherryin",
    "name": "CherryIN",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://open.cherryin.net/",
        "model": "anthropic/claude-sonnet-5.5"
      },
      "openai_responses": {
        "base_url": "https://open.cherryin.net/v1",
        "model": "openai/gpt-6.2-sol"
      }
    },
    "website_url": "https://open.cherryin.ai",
    "api_key_url": "https://open.cherryin.ai/console/token",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://open.cherryin.net/",
      "https://open.cherryin.net/v1"
    ]
  },
  {
    "id": "claude-desktop-official",
    "name": "Claude Desktop Official",
    "vendor": "anthropic",
    "protocols": {},
    "website_url": "https://claude.com/download",
    "category": "official",
    "unsupported_reason": "官方账号登录入口，当前平台仅支持 API Key 协议档"
  },
  {
    "id": "claude-official",
    "name": "Claude Official",
    "vendor": "anthropic",
    "protocols": {},
    "website_url": "https://www.anthropic.com/claude-code",
    "category": "official",
    "unsupported_reason": "官方账号登录入口，当前平台仅支持 API Key 协议档"
  },
  {
    "id": "claudeapi",
    "name": "ClaudeAPI",
    "vendor": "anthropic",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://gw.apito.ai/",
        "model": ""
      }
    },
    "website_url": "https://www.apito.ai",
    "api_key_url": "https://console.apito.ai",
    "category": "aggregator"
  },
  {
    "id": "claudecn",
    "name": "ClaudeCN",
    "vendor": "anthropic",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://claudecn.top/",
        "model": "claude-sonnet-5-5"
      },
      "openai_responses": {
        "base_url": "https://claudecn.top/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://claudecn.top",
    "api_key_url": "https://claudecn.ai",
    "category": "third_party"
  },
  {
    "id": "clinepass",
    "name": "ClinePass",
    "vendor": "custom",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.cline.bot/api/v1",
        "model": "cline-pass/kimi-k3.1-pro"
      }
    },
    "website_url": "https://docs.cline.bot/getting-started/clinepass",
    "api_key_url": "https://app.cline.bot",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.cline.bot/api/v1"
    ]
  },
  {
    "id": "cloudflare-ai-gateway",
    "name": "Cloudflare AI Gateway",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://gateway.ai.cloudflare.com/v1/$%7BACCOUNT_ID%7D/$%7BGATEWAY_ID%7D/anthropic",
        "model": "claude-sonnet-5-5"
      },
      "openai_chat": {
        "base_url": "https://api.cloudflare.com/client/v4/accounts/YOUR_ACCOUNT_ID/ai/v1",
        "model": "openai/gpt-6.1-sol"
      },
      "openai_responses": {
        "base_url": "https://gateway.ai.cloudflare.com/v1/YOUR_ACCOUNT_ID/default/openai",
        "model": "gpt-6.1-sol"
      }
    },
    "website_url": "https://developers.cloudflare.com/ai-gateway",
    "api_key_url": "https://dash.cloudflare.com/profile/api-tokens",
    "category": "cloud_provider"
  },
  {
    "id": "code0",
    "name": "Code0",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://code0.ai/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://code0.ai/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://code0.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://code0.ai",
    "api_key_url": "https://code0.ai",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://code0.ai/v1"
    ]
  },
  {
    "id": "codebuddy-official",
    "name": "CodeBuddy Official",
    "vendor": "custom",
    "protocols": {},
    "website_url": "https://www.codebuddy.ai",
    "category": "official",
    "unsupported_reason": "官方账号登录入口，当前平台仅支持 API Key 协议档"
  },
  {
    "id": "codex",
    "name": "Codex",
    "vendor": "openai",
    "protocols": {
      "openai_responses": {
        "base_url": "https://chatgpt.com/backend-api/codex",
        "model": "gpt-5.6-sol"
      }
    },
    "website_url": "https://openai.com/chatgpt/pricing",
    "category": "third_party",
    "requires_oauth": true,
    "unsupported_reason": "OAuth 账号入口，当前平台仅支持 API Key 协议档"
  },
  {
    "id": "command-code",
    "name": "Command Code",
    "vendor": "custom",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.commandcode.ai/provider",
        "model": "deepseek/deepseek-v4.1-flash"
      },
      "openai_responses": {
        "base_url": "https://api.commandcode.ai/provider/v1",
        "model": "deepseek/deepseek-v4.1-flash"
      }
    },
    "website_url": "https://commandcode.ai",
    "api_key_url": "https://commandcode.ai/settings/keys",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.commandcode.ai/provider",
      "https://api.commandcode.ai/provider/v1"
    ]
  },
  {
    "id": "compshare",
    "name": "Compshare",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.modelverse.cn/",
        "model": "claude-opus-5-5"
      },
      "openai_chat": {
        "base_url": "https://api.modelverse.cn/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.modelverse.cn/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.compshare.cn",
    "api_key_url": "https://www.compshare.cn/coding-plan",
    "family": "compshare",
    "plan": "payg",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.modelverse.cn/",
      "https://api.modelverse.cn/v1"
    ]
  },
  {
    "id": "compshare-coding-plan",
    "name": "Compshare Coding Plan",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://cp.compshare.cn/",
        "model": "claude-opus-5-5"
      },
      "openai_chat": {
        "base_url": "https://cp.compshare.cn/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://cp.compshare.cn/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.compshare.cn",
    "api_key_url": "https://www.compshare.cn/coding-plan",
    "family": "compshare",
    "plan": "codingPlan",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://cp.compshare.cn/",
      "https://cp.compshare.cn/v1"
    ]
  },
  {
    "id": "crazyrouter",
    "name": "CrazyRouter",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://cn.crazyrouter.com/",
        "model": "claude-sonnet-5-5"
      },
      "openai_responses": {
        "base_url": "https://cn.crazyrouter.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.crazyrouter.com",
    "api_key_url": "https://www.crazyrouter.com",
    "category": "third_party",
    "endpoint_candidates": [
      "https://cn.crazyrouter.com/",
      "https://cn.crazyrouter.com/v1"
    ]
  },
  {
    "id": "cubence",
    "name": "Cubence",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.cubence.com/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.cubence.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://cubence.com",
    "api_key_url": "https://cubence.com/signup",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.cubence.com/",
      "https://api-cf.cubence.com/",
      "https://api-dmit.cubence.com/",
      "https://api-bwg.cubence.com/",
      "https://api.cubence.com/v1",
      "https://api-cf.cubence.com/v1",
      "https://api-dmit.cubence.com/v1",
      "https://api-bwg.cubence.com/v1"
    ]
  },
  {
    "id": "custom-openai-compatible",
    "name": "Custom OpenAI-Compatible",
    "vendor": "openai",
    "protocols": {},
    "category": "custom",
    "unsupported_reason": "自建或自定义网关模板，请在平台手动填写服务 URL、协议和 Model ID"
  },
  {
    "id": "deepinfra",
    "name": "DeepInfra",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.deepinfra.com/anthropic",
        "model": "deepseek-ai/DeepSeek-V4.1-Flash-1017"
      },
      "openai_chat": {
        "base_url": "https://api.deepinfra.com/v1/openai",
        "model": "moonshotai/Kimi-K3"
      },
      "openai_responses": {
        "base_url": "https://api.deepinfra.com/v1",
        "model": "deepseek-ai/DeepSeek-V4.1-Flash-1017"
      }
    },
    "website_url": "https://deepinfra.com",
    "api_key_url": "https://deepinfra.com/dash/api_keys",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.deepinfra.com/anthropic",
      "https://api.deepinfra.com/v1"
    ]
  },
  {
    "id": "deepseek",
    "name": "DeepSeek",
    "vendor": "deepseek",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.deepseek.com/anthropic",
        "model": "deepseek-flash"
      },
      "openai_chat": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-flash"
      },
      "openai_responses": {
        "base_url": "https://api.deepseek.com/",
        "model": "deepseek-flash"
      }
    },
    "website_url": "https://platform.deepseek.com",
    "api_key_url": "https://platform.deepseek.com/api_keys",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.deepseek.com/"
    ]
  },
  {
    "id": "digitalocean",
    "name": "DigitalOcean",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://inference.do-ai.run/",
        "model": "openai-gpt-6-1-sol"
      },
      "openai_chat": {
        "base_url": "https://inference.do-ai.run/v1",
        "model": "glm-5.3"
      },
      "openai_responses": {
        "base_url": "https://inference.do-ai.run/v1",
        "model": "openai-gpt-6-1-sol"
      }
    },
    "website_url": "https://www.digitalocean.com/products/ai-platform",
    "api_key_url": "https://cloud.digitalocean.com/model-studio/manage-keys",
    "category": "cloud_provider",
    "endpoint_candidates": [
      "https://inference.do-ai.run/",
      "https://inference.do-ai.run/v1"
    ]
  },
  {
    "id": "dmxapi",
    "name": "DMXAPI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.dmxapi.cn/",
        "model": "claude-opus-5-5"
      },
      "openai_chat": {
        "base_url": "https://www.dmxapi.cn/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://www.dmxapi.cn/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.dmxapi.cn",
    "api_key_url": "https://www.dmxapi.cn",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://www.dmxapi.cn/",
      "https://api.dmxapi.cn/",
      "https://www.dmxapi.cn/v1"
    ]
  },
  {
    "id": "e-flowcode",
    "name": "E-FlowCode",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://e-flowcode.cc/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://e-flowcode.cc/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://e-flowcode.cc",
    "api_key_url": "https://e-flowcode.cc",
    "category": "third_party",
    "endpoint_candidates": [
      "https://e-flowcode.cc/",
      "https://e-flowcode.cc/v1"
    ]
  },
  {
    "id": "fastaitoken",
    "name": "FastAIToken",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.fastaitoken.com/",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://www.fastaitoken.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.fastaitoken.com",
    "api_key_url": "https://www.fastaitoken.com",
    "category": "aggregator"
  },
  {
    "id": "fennoai",
    "name": "FennoAI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.fenno.ai/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://api.fenno.ai/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.fenno.ai/",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://api.fenno.ai",
    "api_key_url": "https://api.fenno.ai",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.fenno.ai/"
    ]
  },
  {
    "id": "fireworks-ai",
    "name": "Fireworks AI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.fireworks.ai/inference",
        "model": "accounts/fireworks/models/glm-5p3"
      },
      "openai_chat": {
        "base_url": "https://api.fireworks.ai/inference/v1",
        "model": "accounts/fireworks/models/glm-5p3"
      },
      "openai_responses": {
        "base_url": "https://api.fireworks.ai/inference/v1",
        "model": "accounts/fireworks/models/glm-5p3"
      }
    },
    "website_url": "https://fireworks.ai",
    "api_key_url": "https://app.fireworks.ai/settings/users/api-keys",
    "category": "cloud_provider",
    "endpoint_candidates": [
      "https://api.fireworks.ai/inference",
      "https://api.fireworks.ai/inference/v1"
    ]
  },
  {
    "id": "fluxa-token-plan",
    "name": "FluxA Token Plan",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.baiduqianfan.ai/anthropic/tokenplan/team",
        "model": "deepseek-v4.1-flash"
      },
      "openai_chat": {
        "base_url": "https://api.baiduqianfan.ai/v2/tokenplan/team",
        "model": "deepseek-v4.1-flash"
      }
    },
    "website_url": "https://agentmarket.fluxapay.xyz",
    "api_key_url": "https://agentmarket.fluxapay.xyz/marketplace/tokenplans",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.baiduqianfan.ai/anthropic/tokenplan/team",
      "https://api.baiduqianfan.ai/v2/tokenplan/team"
    ]
  },
  {
    "id": "gemini",
    "name": "Gemini",
    "vendor": "gemini",
    "protocols": {
      "openai_chat": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-4-carbon"
      }
    },
    "website_url": "https://aistudio.google.com",
    "api_key_url": "https://aistudio.google.com/app/apikey",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://generativelanguage.googleapis.com/v1beta/openai"
    ]
  },
  {
    "id": "gemini-native",
    "name": "Gemini Native",
    "vendor": "gemini",
    "protocols": {},
    "website_url": "https://ai.google.dev/gemini-api",
    "api_key_url": "https://aistudio.google.com/app/apikey",
    "category": "third_party",
    "unsupported_reason": "需要 Gemini 原生协议或 OAuth 登录，当前平台未支持该协议",
    "endpoint_candidates": [
      "https://generativelanguage.googleapis.com/"
    ]
  },
  {
    "id": "genesis",
    "name": "Genesis",
    "vendor": "custom",
    "protocols": {
      "openai_chat": {
        "base_url": "https://token.moi.matrixorigin.cn/",
        "model": "kimi-k3"
      },
      "openai_responses": {
        "base_url": "https://token.moi.matrixorigin.cn/v1",
        "model": "kimi-k3"
      }
    },
    "website_url": "https://genesis.moi.matrixorigin.cn/taas",
    "api_key_url": "https://uc.moi.matrixorigin.cn/account/credentials",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://token.moi.matrixorigin.cn/",
      "https://token.moi.matrixorigin.cn/v1"
    ]
  },
  {
    "id": "github-copilot",
    "name": "GitHub Copilot",
    "vendor": "custom",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.githubcopilot.com/",
        "model": "claude-sonnet-5"
      },
      "openai_responses": {
        "base_url": "https://api.githubcopilot.com/",
        "model": "gpt-6-astra"
      }
    },
    "website_url": "https://github.com/features/copilot",
    "category": "third_party",
    "requires_oauth": true,
    "unsupported_reason": "OAuth 账号入口，当前平台仅支持 API Key 协议档",
    "endpoint_candidates": [
      "https://api.githubcopilot.com/"
    ]
  },
  {
    "id": "google-official",
    "name": "Google Official",
    "vendor": "gemini",
    "protocols": {},
    "website_url": "https://ai.google.dev",
    "api_key_url": "https://aistudio.google.com/apikey",
    "category": "official",
    "unsupported_reason": "需要 Gemini 原生协议或 OAuth 登录，当前平台未支持该协议"
  },
  {
    "id": "grooroute-pro",
    "name": "GrooRoute Pro",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://grooroute.pro/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://grooroute.pro/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://grooroute.pro",
    "api_key_url": "https://grooroute.pro/sign-up",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://grooroute.pro/",
      "https://grooroute.xyz/",
      "https://grooroute.pro/v1",
      "https://grooroute.xyz/v1"
    ]
  },
  {
    "id": "groq",
    "name": "Groq",
    "vendor": "groq",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-120b"
      }
    },
    "website_url": "https://groq.com",
    "api_key_url": "https://console.groq.com/keys",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.groq.com/openai/v1"
    ]
  },
  {
    "id": "hao-ai",
    "name": "hao.ai",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.hao.ai/anthropic",
        "model": "anthropic/claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.hao.ai/v1",
        "model": "openai/gpt-6.2-sol"
      }
    },
    "website_url": "https://hao.ai",
    "api_key_url": "https://hao.ai/invite/DTBZS3OR",
    "category": "aggregator"
  },
  {
    "id": "hugging-face",
    "name": "Hugging Face",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://router.huggingface.co/",
        "model": "zai-org/GLM-5.3:baseten"
      },
      "openai_chat": {
        "base_url": "https://router.huggingface.co/v1",
        "model": "zai-org/GLM-5.3:baseten"
      }
    },
    "website_url": "https://huggingface.co/inference/models",
    "api_key_url": "https://huggingface.co/settings/tokens/new",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://router.huggingface.co/",
      "https://router.huggingface.co/v1"
    ]
  },
  {
    "id": "ikuncode",
    "name": "IKunCode",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.ikuncode.ai/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.ikuncode.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://api.ikuncode.ai",
    "api_key_url": "https://api.ikuncode.ai/console/token",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.ikuncode.ai/",
      "https://api.ikuncode.cc/",
      "https://api.ikuncode.ai/v1",
      "https://api.ikuncode.cc/v1"
    ]
  },
  {
    "id": "jiekou-ai",
    "name": "JieKou AI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.jiekou.ai/anthropic",
        "model": "claude-fable-5-1"
      },
      "openai_chat": {
        "base_url": "https://api.jiekou.ai/openai/v1",
        "model": "claude-fable-5-1"
      }
    },
    "website_url": "https://jiekou.ai",
    "api_key_url": "https://jiekou.ai/settings/key-management",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.jiekou.ai/anthropic",
      "https://api.jiekou.ai/openai/v1"
    ]
  },
  {
    "id": "kimi",
    "name": "Kimi",
    "vendor": "moonshot",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.moonshot.cn/anthropic",
        "model": "kimi-k3.1-pro"
      },
      "openai_chat": {
        "base_url": "https://api.moonshot.cn/v1",
        "model": "kimi-k3.1-pro"
      },
      "openai_responses": {
        "base_url": "https://api.moonshot.cn/v1",
        "model": "kimi-k3.1-pro"
      }
    },
    "website_url": "https://platform.kimi.com",
    "api_key_url": "https://platform.kimi.com/console/api-keys",
    "family": "kimi",
    "plan": "payg",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.moonshot.cn/v1"
    ]
  },
  {
    "id": "kimi-for-coding",
    "name": "Kimi For Coding",
    "vendor": "moonshot",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.kimi.com/coding",
        "model": "kimi-for-coding"
      },
      "openai_chat": {
        "base_url": "https://api.kimi.com/coding/v1",
        "model": "kimi-for-coding"
      },
      "openai_responses": {
        "base_url": "https://api.kimi.com/coding/v1",
        "model": "kimi-for-coding"
      }
    },
    "website_url": "https://www.kimi.com/code",
    "api_key_url": "https://www.kimi.com/code",
    "family": "kimi",
    "plan": "coding",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.kimi.com/coding/v1"
    ]
  },
  {
    "id": "kimi-for-coding-global",
    "name": "Kimi For Coding Global",
    "vendor": "moonshot",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.kimi.ai/coding",
        "model": "kimi-for-coding"
      },
      "openai_chat": {
        "base_url": "https://api.kimi.ai/coding/v1",
        "model": "kimi-for-coding"
      },
      "openai_responses": {
        "base_url": "https://api.kimi.ai/coding/v1",
        "model": "kimi-for-coding"
      }
    },
    "website_url": "https://www.kimi.ai/code",
    "api_key_url": "https://www.kimi.ai/code",
    "family": "kimi",
    "plan": "coding",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.kimi.ai/coding/v1"
    ]
  },
  {
    "id": "kimi-global",
    "name": "Kimi Global",
    "vendor": "moonshot",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.moonshot.ai/anthropic",
        "model": "kimi-k3.1-pro"
      },
      "openai_chat": {
        "base_url": "https://api.moonshot.ai/v1",
        "model": "kimi-k3.1-pro"
      },
      "openai_responses": {
        "base_url": "https://api.moonshot.ai/v1",
        "model": "kimi-k3.1-pro"
      }
    },
    "website_url": "https://platform.kimi.ai",
    "api_key_url": "https://platform.kimi.ai/console/api-keys",
    "family": "kimi",
    "plan": "payg",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.moonshot.ai/v1"
    ]
  },
  {
    "id": "llama-cpp",
    "name": "llama.cpp",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "http://127.0.0.1:9931/",
        "model": "ggml-org/Qwen3-Coder-30B-A3B-Instruct-Q8_0-GGUF"
      },
      "openai_chat": {
        "base_url": "http://127.0.0.1:9931/v1",
        "model": "ggml-org/Qwen3-Coder-30B-A3B-Instruct-Q8_0-GGUF"
      },
      "openai_responses": {
        "base_url": "http://127.0.0.1:9931/v1",
        "model": "ggml-org/Qwen3-Coder-30B-A3B-Instruct-Q8_0-GGUF"
      }
    },
    "website_url": "https://github.com/ggml-org/llama.cpp",
    "category": "local",
    "endpoint_candidates": [
      "http://127.0.0.1:9931/",
      "http://127.0.0.1:8080/",
      "http://127.0.0.1:9931/v1",
      "http://127.0.0.1:8080/v1"
    ]
  },
  {
    "id": "lm-studio",
    "name": "LM Studio",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "http://localhost:1234/",
        "model": "openai/gpt-oss-20b"
      },
      "openai_chat": {
        "base_url": "http://localhost:1234/v1",
        "model": "openai/gpt-oss-20b"
      },
      "openai_responses": {
        "base_url": "http://localhost:1234/v1",
        "model": "openai/gpt-oss-20b"
      }
    },
    "website_url": "https://lmstudio.ai",
    "category": "local",
    "endpoint_candidates": [
      "http://localhost:1234/",
      "http://127.0.0.1:1234/",
      "http://localhost:1234/v1",
      "http://127.0.0.1:1234/v1"
    ]
  },
  {
    "id": "longcat",
    "name": "Longcat",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.longcat.chat/anthropic",
        "model": "LongCat-2.5"
      },
      "openai_chat": {
        "base_url": "https://api.longcat.chat/openai/v1",
        "model": "LongCat-2.5"
      },
      "openai_responses": {
        "base_url": "https://api.longcat.chat/openai/v1",
        "model": "LongCat-2.5"
      }
    },
    "website_url": "https://longcat.chat/platform",
    "api_key_url": "https://longcat.chat/platform/api_keys",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.longcat.chat/openai/v1"
    ]
  },
  {
    "id": "longcat-173",
    "name": "LongCat",
    "vendor": "custom",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.longcat.chat/openai/v1/chat/completions",
        "model": "LongCat-2.5"
      }
    },
    "website_url": "https://longcat.chat/platform",
    "category": "cn_official"
  },
  {
    "id": "meta-model-api",
    "name": "Meta Model API",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.meta.ai/",
        "model": "muse-wonder-1.0"
      },
      "openai_chat": {
        "base_url": "https://api.meta.ai/v1",
        "model": "muse-wonder-1.0"
      },
      "openai_responses": {
        "base_url": "https://api.meta.ai/v1",
        "model": "muse-wonder-1.0"
      }
    },
    "website_url": "https://dev.meta.ai",
    "api_key_url": "https://dev.meta.ai",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.meta.ai/",
      "https://api.meta.ai/v1"
    ]
  },
  {
    "id": "microsoft-foundry",
    "name": "Microsoft Foundry",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://${azure_resource_name}.services.ai.azure.com/anthropic",
        "model": "claude-opus-5-5"
      }
    },
    "website_url": "https://azure.microsoft.com/en-us/products/ai-foundry",
    "api_key_url": "https://ai.azure.com",
    "category": "cloud_provider"
  },
  {
    "id": "micu",
    "name": "Micu",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.micuapi.ai/",
        "model": "claude-fable-5-1"
      },
      "openai_responses": {
        "base_url": "https://www.micuapi.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.micuapi.ai",
    "api_key_url": "https://www.micuapi.ai",
    "category": "third_party",
    "endpoint_candidates": [
      "https://www.micuapi.ai/",
      "https://www.micuapi.ai/v1"
    ]
  },
  {
    "id": "minimax",
    "name": "MiniMax",
    "vendor": "minimax",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.minimax.cn/anthropic",
        "model": "MiniMax-M4"
      },
      "openai_chat": {
        "base_url": "https://api.minimax.cn/v1",
        "model": "MiniMax-M4"
      },
      "openai_responses": {
        "base_url": "https://api.minimax.cn/v1",
        "model": "MiniMax-M4"
      }
    },
    "website_url": "https://platform.minimax.cn",
    "api_key_url": "https://platform.minimax.cn/subscribe/token-plan",
    "family": "minimax",
    "plan": "tokenPlan",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.minimax.cn/v1"
    ]
  },
  {
    "id": "minimax-en",
    "name": "MiniMax en",
    "vendor": "minimax",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.minimax.io/anthropic",
        "model": "MiniMax-M4"
      },
      "openai_chat": {
        "base_url": "https://api.minimax.io/v1",
        "model": "MiniMax-M4"
      },
      "openai_responses": {
        "base_url": "https://api.minimax.io/v1",
        "model": "MiniMax-M4"
      }
    },
    "website_url": "https://platform.minimax.io",
    "api_key_url": "https://platform.minimax.io/subscribe/coding-plan",
    "family": "minimax",
    "plan": "tokenPlan",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.minimax.io/v1"
    ]
  },
  {
    "id": "minimax-pay-as-you-go",
    "name": "MiniMax Pay-as-you-go",
    "vendor": "minimax",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.minimax.cn/anthropic",
        "model": "MiniMax-M4"
      },
      "openai_chat": {
        "base_url": "https://api.minimax.cn/v1",
        "model": "MiniMax-M4"
      },
      "openai_responses": {
        "base_url": "https://api.minimax.cn/v1",
        "model": "MiniMax-M4"
      }
    },
    "website_url": "https://platform.minimax.cn",
    "api_key_url": "https://platform.minimax.cn/user-center/basic-information/interface-key",
    "family": "minimax",
    "plan": "payg",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.minimax.cn/v1"
    ]
  },
  {
    "id": "minimax-pay-as-you-go-en",
    "name": "MiniMax Pay-as-you-go en",
    "vendor": "minimax",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.minimax.io/anthropic",
        "model": "MiniMax-M4"
      },
      "openai_chat": {
        "base_url": "https://api.minimax.io/v1",
        "model": "MiniMax-M4"
      },
      "openai_responses": {
        "base_url": "https://api.minimax.io/v1",
        "model": "MiniMax-M4"
      }
    },
    "website_url": "https://platform.minimax.io",
    "api_key_url": "https://platform.minimax.io/user-center/basic-information/interface-key",
    "family": "minimax",
    "plan": "payg",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.minimax.io/v1"
    ]
  },
  {
    "id": "mistral-ai",
    "name": "Mistral AI",
    "vendor": "mistral",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.mistral.ai/",
        "model": "mistral-large-4"
      }
    },
    "website_url": "https://mistral.ai",
    "api_key_url": "https://chat.mistral.ai/code/extensions",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.mistral.ai/",
      "https://api.mistral.ai/v1"
    ]
  },
  {
    "id": "modelflare",
    "name": "Modelflare",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://modelflare.dev/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://modelflare.dev/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://modelflare.dev/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://modelflare.dev",
    "api_key_url": "https://modelflare.dev/sign-up",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://modelflare.dev/",
      "https://origin.modelflare.dev/",
      "https://modelflare.dev/v1",
      "https://origin.modelflare.dev/v1"
    ]
  },
  {
    "id": "modelgo",
    "name": "ModelGo",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.modelgo.ai/",
        "model": "claude-sonnet-5.5"
      },
      "openai_chat": {
        "base_url": "https://api.modelgo.ai/",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.modelgo.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://modelgo.ai",
    "api_key_url": "https://modelgo.ai",
    "category": "aggregator"
  },
  {
    "id": "modelscope",
    "name": "ModelScope",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api-inference.modelscope.cn/",
        "model": "ZhipuAI/GLM-5.2"
      },
      "openai_chat": {
        "base_url": "https://api-inference.modelscope.cn/v1",
        "model": "ZhipuAI/GLM-5.2"
      }
    },
    "website_url": "https://modelscope.cn",
    "api_key_url": "https://modelscope.cn/my/myaccesstoken",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api-inference.modelscope.cn/v1"
    ]
  },
  {
    "id": "moonshot-kimi",
    "name": "Moonshot Kimi",
    "vendor": "moonshot",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.moonshot.cn/anthropic",
        "model": "kimi-k3.1-pro"
      }
    },
    "website_url": "https://platform.moonshot.cn",
    "api_key_url": "https://platform.moonshot.cn/console/api-keys",
    "category": "cn_official"
  },
  {
    "id": "nebius-token-factory",
    "name": "Nebius Token Factory",
    "vendor": "custom",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.tokenfactory.nebius.com/",
        "model": "zai-org/GLM-5.3"
      },
      "openai_responses": {
        "base_url": "https://api.tokenfactory.nebius.com/v1",
        "model": "zai-org/GLM-5.3"
      }
    },
    "website_url": "https://nebius.com/token-factory",
    "api_key_url": "https://tokenfactory.nebius.com/project/api-keys",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.tokenfactory.nebius.com/",
      "https://api.tokenfactory.nebius.com/v1"
    ]
  },
  {
    "id": "nekocode",
    "name": "NekoCode",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://nekoapi.ai/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://nekoapi.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://nekoapi.ai",
    "api_key_url": "https://nekoapi.ai/token",
    "category": "aggregator"
  },
  {
    "id": "newapi",
    "name": "NewAPI",
    "vendor": "newapi",
    "protocols": {},
    "website_url": "https://www.newapi.pro",
    "unsupported_reason": "自建或自定义网关模板，请在平台手动填写服务 URL、协议和 Model ID"
  },
  {
    "id": "nous-research",
    "name": "Nous Research",
    "vendor": "custom",
    "protocols": {
      "openai_chat": {
        "base_url": "https://inference-api.nousresearch.com/v1",
        "model": "Hermes-4-405B"
      }
    },
    "website_url": "https://nousresearch.com",
    "api_key_url": "https://portal.nousresearch.com",
    "category": "official"
  },
  {
    "id": "novita-ai",
    "name": "Novita AI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.novita.ai/anthropic",
        "model": "zai-org/glm-5.3"
      },
      "openai_chat": {
        "base_url": "https://api.novita.ai/openai/v1",
        "model": "zai-org/glm-5.3"
      }
    },
    "website_url": "https://novita.ai",
    "api_key_url": "https://novita.ai",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.novita.ai/anthropic",
      "https://api.novita.ai/openai/v1"
    ]
  },
  {
    "id": "nvidia",
    "name": "Nvidia",
    "vendor": "nvidia",
    "protocols": {
      "openai_chat": {
        "base_url": "https://integrate.api.nvidia.com/",
        "model": "moonshotai/kimi-k2.6"
      }
    },
    "website_url": "https://build.nvidia.com",
    "api_key_url": "https://build.nvidia.com/settings/api-keys",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://integrate.api.nvidia.com/v1"
    ]
  },
  {
    "id": "oh-my-opencode",
    "name": "Oh My OpenCode",
    "vendor": "custom",
    "protocols": {},
    "website_url": "https://github.com/code-yeongyu/oh-my-openagent",
    "unsupported_reason": "OpenCode 衍生客户端模板，请在平台手动填写服务 URL、协议和 Model ID"
  },
  {
    "id": "oh-my-opencode-slim",
    "name": "Oh My OpenCode Slim",
    "vendor": "custom",
    "protocols": {},
    "website_url": "https://github.com/alvinunreal/oh-my-opencode-slim",
    "unsupported_reason": "OpenCode 衍生客户端模板，请在平台手动填写服务 URL、协议和 Model ID"
  },
  {
    "id": "ollama",
    "name": "Ollama",
    "vendor": "ollama",
    "protocols": {
      "anthropic_messages": {
        "base_url": "http://localhost:11434/",
        "model": "qwen3.5"
      },
      "openai_chat": {
        "base_url": "http://localhost:11434/v1",
        "model": "qwen3.5"
      },
      "openai_responses": {
        "base_url": "http://localhost:11434/v1",
        "model": "gpt-oss:20b"
      }
    },
    "website_url": "https://ollama.com",
    "category": "local",
    "endpoint_candidates": [
      "http://localhost:11434/",
      "http://127.0.0.1:11434/",
      "http://localhost:11434/v1",
      "http://127.0.0.1:11434/v1"
    ]
  },
  {
    "id": "ollama-cloud",
    "name": "Ollama Cloud",
    "vendor": "ollama",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://ollama.com/",
        "model": "glm-5.3"
      },
      "openai_chat": {
        "base_url": "https://ollama.com/v1",
        "model": "glm-5.3"
      },
      "openai_responses": {
        "base_url": "https://ollama.com/v1",
        "model": "glm-5.3"
      }
    },
    "website_url": "https://ollama.com",
    "api_key_url": "https://ollama.com/settings/keys",
    "category": "cloud_provider",
    "endpoint_candidates": [
      "https://ollama.com/",
      "https://ollama.com/v1"
    ]
  },
  {
    "id": "openai-api",
    "name": "OpenAI API",
    "vendor": "openai",
    "protocols": {
      "openai_responses": {
        "base_url": "https://api.openai.com/",
        "model": "gpt-6.1-sol"
      }
    },
    "website_url": "https://platform.openai.com",
    "api_key_url": "https://platform.openai.com/api-keys",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.openai.com/",
      "https://api.openai.com/v1"
    ]
  },
  {
    "id": "openai-official",
    "name": "OpenAI Official",
    "vendor": "openai",
    "protocols": {},
    "website_url": "https://chatgpt.com/codex",
    "category": "official",
    "unsupported_reason": "官方账号登录入口，当前平台仅支持 API Key 协议档"
  },
  {
    "id": "opencode-go",
    "name": "OpenCode Go",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://opencode.ai/zen/go",
        "model": "deepseek-v4.1-flash"
      },
      "openai_chat": {
        "base_url": "https://opencode.ai/zen/go/v1",
        "model": "glm-5.3"
      }
    },
    "website_url": "https://opencode.ai/go",
    "api_key_url": "https://opencode.ai/go",
    "family": "opencode",
    "plan": "coding",
    "category": "third_party",
    "endpoint_candidates": [
      "https://opencode.ai/zen/go",
      "https://opencode.ai/zen/go/v1",
      "https://opencode.ai/inference/go/anthropic"
    ]
  },
  {
    "id": "opencode-zen",
    "name": "OpenCode Zen",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://opencode.ai/zen",
        "model": "claude-sonnet-5-5"
      },
      "openai_responses": {
        "base_url": "https://opencode.ai/zen/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://opencode.ai/zen",
    "api_key_url": "https://opencode.ai/auth",
    "family": "opencode",
    "plan": "payg",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://opencode.ai/zen",
      "https://opencode.ai/zen/v1"
    ]
  },
  {
    "id": "openkodo",
    "name": "OpenKodo",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.openkodo.ai/",
        "model": "deepseek-v4.1-flash-1214"
      },
      "openai_chat": {
        "base_url": "https://api.openkodo.ai/v1",
        "model": "glm-5.3"
      },
      "openai_responses": {
        "base_url": "https://api.openkodo.ai/v1",
        "model": "deepseek-v4.1-flash-1214"
      }
    },
    "website_url": "https://openkodo.ai",
    "api_key_url": "https://openkodo.ai/dashboard/keys",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.openkodo.ai/",
      "https://api.openkodo.ai/v1"
    ]
  },
  {
    "id": "openmodel",
    "name": "OpenModel",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.openmodel.ai/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.openmodel.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.openmodel.ai",
    "api_key_url": "https://www.openmodel.ai",
    "category": "aggregator"
  },
  {
    "id": "openrouter",
    "name": "OpenRouter",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://openrouter.ai/api",
        "model": "anthropic/claude-sonnet-5.5"
      },
      "openai_chat": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "anthropic/claude-opus-5.5"
      },
      "openai_responses": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "openai/gpt-6.2-sol"
      }
    },
    "website_url": "https://openrouter.ai",
    "api_key_url": "https://openrouter.ai/keys",
    "category": "aggregator"
  },
  {
    "id": "ospreyai",
    "name": "OspreyAI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://open.ospreyai.cn/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://open.ospreyai.cn/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://open.ospreyai.cn",
    "api_key_url": "https://open.ospreyai.cn",
    "category": "aggregator"
  },
  {
    "id": "packycode",
    "name": "PackyCode",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.packyapi.net/",
        "model": "claude-sonnet-5-5"
      },
      "openai_responses": {
        "base_url": "https://www.packyapi.net/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.packyapi.net",
    "api_key_url": "https://www.packyapi.net",
    "category": "third_party",
    "endpoint_candidates": [
      "https://www.packyapi.net/",
      "https://www.packyapi.ai/",
      "https://cf.api.fan/",
      "https://slb-v1.api.fan/",
      "https://www.packyapi.com/",
      "https://www.packyapi.net/v1",
      "https://www.packyapi.ai/v1",
      "https://cf.api.fan/v1"
    ]
  },
  {
    "id": "patewayai",
    "name": "PatewayAI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.pateway.ai/",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.pateway.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://pateway.ai",
    "api_key_url": "https://pateway.ai",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.pateway.ai/v1"
    ]
  },
  {
    "id": "pipellm",
    "name": "PIPELLM",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://cc-api.pipellm.ai/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://cc-api.pipellm.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://code.pipellm.ai",
    "api_key_url": "https://code.pipellm.ai/login",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://cc-api.pipellm.ai/v1"
    ]
  },
  {
    "id": "ppio",
    "name": "PPIO",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.ppio.com/anthropic",
        "model": "deepseek/deepseek-v4.1-flash"
      },
      "openai_chat": {
        "base_url": "https://api.ppio.com/openai/v1",
        "model": "deepseek/deepseek-v4.1-flash"
      }
    },
    "website_url": "https://ppio.com",
    "api_key_url": "https://ppio.com/activity/ccswitch",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.ppio.com/anthropic",
      "https://api.ppio.com/openai/v1"
    ]
  },
  {
    "id": "qiniu",
    "name": "Qiniu",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.qnaigc.com/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://api.qnaigc.com/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.qnaigc.com/bypass/openai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://s.qiniu.com/nMvAvy",
    "api_key_url": "https://s.qiniu.com/nMvAvy",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.qnaigc.com/",
      "https://api.modelink.ai/",
      "https://api.qnaigc.com/bypass/openai/v1",
      "https://api.modelink.ai/bypass/openai/v1",
      "https://api.qnaigc.com/bypass/vertex",
      "https://api.modelink.ai/bypass/vertex"
    ]
  },
  {
    "id": "qwen",
    "name": "Qwen",
    "vendor": "qwen",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://dashscope.aliyuncs.com/apps/anthropic",
        "model": "qwen3.8-max"
      }
    },
    "website_url": "https://bailian.console.aliyun.com",
    "api_key_url": "https://bailian.console.aliyun.com",
    "category": "cn_official"
  },
  {
    "id": "qwencloud",
    "name": "QwenCloud",
    "vendor": "qwen",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://ap-southeast-1.maas.qwencloudapi.com/apps/anthropic",
        "model": "qwen3.8-max"
      },
      "openai_chat": {
        "base_url": "https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1",
        "model": "qwen3.8-max"
      },
      "openai_responses": {
        "base_url": "https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1",
        "model": "qwen3.8-max"
      }
    },
    "website_url": "https://home.qwencloud.com",
    "api_key_url": "https://home.qwencloud.com/api-keys",
    "family": "qwencloud",
    "plan": "payg",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://ap-southeast-1.maas.qwencloudapi.com/apps/anthropic",
      "https://dashscope-intl.aliyuncs.com/apps/anthropic",
      "https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1",
      "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    ]
  },
  {
    "id": "qwencloud-for-coding",
    "name": "QwenCloud For Coding",
    "vendor": "qwen",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://coding-intl.dashscope.aliyuncs.com/apps/anthropic",
        "model": "qwen3.7-plus"
      },
      "openai_chat": {
        "base_url": "https://coding-intl.dashscope.aliyuncs.com/v1",
        "model": "qwen3.7-plus"
      }
    },
    "website_url": "https://www.qwencloud.com",
    "api_key_url": "https://home.qwencloud.com/api-keys",
    "family": "qwencloud",
    "plan": "coding",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://coding-intl.dashscope.aliyuncs.com/v1"
    ]
  },
  {
    "id": "qwencloud-token-plan",
    "name": "QwenCloud Token Plan",
    "vendor": "qwen",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://token-plan.maas.qwencloudapi.com/apps/anthropic",
        "model": "qwen3.8-max"
      },
      "openai_chat": {
        "base_url": "https://token-plan.maas.qwencloudapi.com/compatible-mode/v1",
        "model": "qwen3.8-max"
      },
      "openai_responses": {
        "base_url": "https://token-plan.maas.qwencloudapi.com/compatible-mode/v1",
        "model": "qwen3.8-max"
      }
    },
    "website_url": "https://www.qwencloud.com/pricing/token-plan",
    "api_key_url": "https://home.qwencloud.com/api-keys",
    "family": "qwencloud",
    "plan": "tokenPlan",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://token-plan.maas.qwencloudapi.com/apps/anthropic",
      "https://token-plan.ap-southeast-1.maas.aliyuncs.com/apps/anthropic",
      "https://token-plan.maas.qwencloudapi.com/compatible-mode/v1",
      "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
    ]
  },
  {
    "id": "relaxycode",
    "name": "RelaxyCode",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.relaxycode.com/",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://www.relaxycode.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.relaxycode.com",
    "api_key_url": "https://www.relaxycode.com",
    "category": "third_party"
  },
  {
    "id": "rightcode",
    "name": "RightCode",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.rightapi.ai/claude",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://www.rightapi.ai/codex/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.rightapi.ai",
    "api_key_url": "https://www.rightapi.ai",
    "category": "third_party"
  },
  {
    "id": "runapi",
    "name": "RunAPI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://runapi.site/",
        "model": "claude-sonnet-5-5"
      },
      "openai_responses": {
        "base_url": "https://runapi.site/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://runapi.site",
    "api_key_url": "https://runapi.site",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://runapi.site/",
      "https://runapi.host/",
      "https://runapi.co/",
      "https://runapi.site/v1",
      "https://runapi.host/v1",
      "https://runapi.co/v1"
    ]
  },
  {
    "id": "runtoken",
    "name": "RunToken",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.runtoken.ai/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://www.runtoken.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.runtoken.ai",
    "api_key_url": "https://www.runtoken.ai/console/token",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://www.runtoken.ai/",
      "https://fast.runtoken.ai/",
      "https://www.runtoken.ai/v1",
      "https://fast.runtoken.ai/v1"
    ]
  },
  {
    "id": "sambanova",
    "name": "SambaNova",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.sambanova.ai/",
        "model": "MiniMax-M3"
      },
      "openai_chat": {
        "base_url": "https://api.sambanova.ai/v1",
        "model": "MiniMax-M3"
      },
      "openai_responses": {
        "base_url": "https://api.sambanova.ai/v1",
        "model": "MiniMax-M3"
      }
    },
    "website_url": "https://sambanova.ai",
    "api_key_url": "https://cloud.sambanova.ai/apis",
    "category": "cloud_provider",
    "endpoint_candidates": [
      "https://api.sambanova.ai/",
      "https://api.sambanova.ai/v1"
    ]
  },
  {
    "id": "shengsuanyun",
    "name": "Shengsuanyun",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://router.shengsuanyun.com/api",
        "model": "anthropic/claude-sonnet-5.5"
      },
      "openai_chat": {
        "base_url": "https://router.shengsuanyun.com/api/v1",
        "model": "openai/gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://router.shengsuanyun.com/api/v1",
        "model": "openai/gpt-6.2-sol"
      }
    },
    "website_url": "https://www.shengsuanyun.com",
    "api_key_url": "https://www.shengsuanyun.com",
    "category": "aggregator"
  },
  {
    "id": "siliconflow",
    "name": "SiliconFlow",
    "vendor": "siliconflow",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.siliconflow.cn/",
        "model": "deepseek-ai/DeepSeek-V4-Flash"
      },
      "openai_chat": {
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "deepseek-ai/DeepSeek-V4-Flash"
      }
    },
    "website_url": "https://siliconflow.cn",
    "api_key_url": "https://cloud.siliconflow.cn/i/YflgU2Ve",
    "family": "siliconflow",
    "region": "cn",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.siliconflow.cn/v1"
    ]
  },
  {
    "id": "siliconflow-en",
    "name": "SiliconFlow en",
    "vendor": "siliconflow",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.siliconflow.com/",
        "model": "MiniMaxAI/MiniMax-M3"
      },
      "openai_chat": {
        "base_url": "https://api.siliconflow.com/v1",
        "model": "MiniMaxAI/MiniMax-M3"
      }
    },
    "website_url": "https://siliconflow.com",
    "api_key_url": "https://cloud.siliconflow.cn/i/YflgU2Ve",
    "family": "siliconflow",
    "region": "intl",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.siliconflow.com/v1"
    ]
  },
  {
    "id": "soleapi",
    "name": "SoleAPI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://soleapi.com/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://soleapi.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://soleapi.com",
    "api_key_url": "https://soleapi.com/r/ccswitch",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://soleapi.com/",
      "https://soleapi.com/v1"
    ]
  },
  {
    "id": "soruxgpt",
    "name": "SoruxGPT",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://ai.soruxgpt.com/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://ai.soruxgpt.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://ai.soruxgpt.com",
    "api_key_url": "https://ai.soruxgpt.com/console/token",
    "family": "soruxgpt",
    "plan": "payg",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://ai.soruxgpt.com/",
      "https://api-cf.soruxgpt.com/",
      "https://api-host.soruxgpt.com/",
      "https://api-node6.soruxgpt.com/",
      "https://api-node3.soruxgpt.com/",
      "https://ai.soruxgpt.com/v1",
      "https://api-cf.soruxgpt.com/v1",
      "https://api-host.soruxgpt.com/v1"
    ]
  },
  {
    "id": "soruxgpt-coding-plan",
    "name": "SoruxGPT Coding Plan",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://app.soruxgpt.com/api/cc",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://app.soruxgpt.com/api/codex",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://app.soruxgpt.com",
    "family": "soruxgpt",
    "plan": "codingPlan",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://app.soruxgpt.com/api/cc",
      "https://center.soruxgpt.com/api/cc",
      "https://u.soruxgpt.com/api/cc",
      "https://app.soruxgpt.com/api/codex",
      "https://center.soruxgpt.com/api/codex",
      "https://u.soruxgpt.com/api/codex"
    ]
  },
  {
    "id": "soshow",
    "name": "Soshow",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://maas.so-show.com/",
        "model": "claude-sonnet-5"
      },
      "openai_responses": {
        "base_url": "https://maas.so-show.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://aimarket.so-show.com",
    "api_key_url": "https://aimarket.so-show.com/workbench/access-key",
    "category": "aggregator"
  },
  {
    "id": "sssaicode",
    "name": "SSSAiCode",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://node-hk.sssaicodeapi.com/api",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://node-hk.sssaicodeapi.com/api/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://sssaicodeapi.com",
    "api_key_url": "https://sssaicodeapi.com",
    "category": "third_party",
    "endpoint_candidates": [
      "https://node-hk.sssaicodeapi.com/api",
      "https://node-hk.sssaiapi.com/api",
      "https://node-cf.sssaicodeapi.com/api",
      "https://node-hk.sssaicodeapi.com/api/v1",
      "https://node-hk.sssaiapi.com/api/v1",
      "https://node-cf.sssaicodeapi.com/api/v1"
    ]
  },
  {
    "id": "stepfun",
    "name": "StepFun",
    "vendor": "stepfun",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.stepfun.com/step_plan",
        "model": "step-5-preview"
      },
      "openai_chat": {
        "base_url": "https://api.stepfun.com/step_plan/v1",
        "model": "step-3.7-flash"
      }
    },
    "website_url": "https://platform.stepfun.com/step-plan",
    "api_key_url": "https://platform.stepfun.com/interface-key",
    "family": "stepfun",
    "plan": "stepPlan",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.stepfun.com/step_plan",
      "https://api.stepfun.com/step_plan/v1"
    ]
  },
  {
    "id": "stepfun-api",
    "name": "StepFun API",
    "vendor": "stepfun",
    "protocols": {
      "openai_responses": {
        "base_url": "https://api.stepfun.com/v1",
        "model": "step-3.7-flash"
      }
    },
    "website_url": "https://platform.stepfun.com",
    "api_key_url": "https://platform.stepfun.com/interface-key",
    "family": "stepfun",
    "plan": "payg",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.stepfun.com/v1"
    ]
  },
  {
    "id": "stepfun-api-en",
    "name": "StepFun API en",
    "vendor": "stepfun",
    "protocols": {
      "openai_responses": {
        "base_url": "https://api.stepfun.ai/v1",
        "model": "step-3.7-flash"
      }
    },
    "website_url": "https://platform.stepfun.ai",
    "api_key_url": "https://platform.stepfun.ai/interface-key",
    "family": "stepfun",
    "plan": "payg",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.stepfun.ai/v1"
    ]
  },
  {
    "id": "stepfun-en",
    "name": "StepFun en",
    "vendor": "stepfun",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.stepfun.ai/step_plan",
        "model": "step-3.5-flash-2603"
      },
      "openai_chat": {
        "base_url": "https://api.stepfun.ai/step_plan/v1",
        "model": "step-3.7-flash"
      }
    },
    "website_url": "https://platform.stepfun.ai/step-plan",
    "api_key_url": "https://platform.stepfun.ai/interface-key",
    "family": "stepfun",
    "plan": "stepPlan",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.stepfun.ai/step_plan",
      "https://api.stepfun.ai/step_plan/v1"
    ]
  },
  {
    "id": "stepfun-step-plan",
    "name": "StepFun Step Plan",
    "vendor": "stepfun",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.stepfun.com/step_plan/v1",
        "model": "step-3.5-flash"
      }
    },
    "website_url": "https://platform.stepfun.com/docs/zh/step-plan/overview",
    "api_key_url": "https://platform.stepfun.com/interface-key",
    "category": "cn_official"
  },
  {
    "id": "streamlake",
    "name": "StreamLake",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://wanqing.streamlakeapi.com/api/gateway/v1/endpoints/kat-coder-pro-v2.5/claude-code-proxy",
        "model": "kat-coder-pro-v2.5"
      },
      "openai_chat": {
        "base_url": "https://wanqing.streamlakeapi.com/api/gateway/v1/endpoints",
        "model": "kat-coder-pro-v2.5"
      },
      "openai_responses": {
        "base_url": "https://wanqing.streamlakeapi.com/api/gateway/v1/endpoints",
        "model": "kat-coder-pro-v2.5"
      }
    },
    "website_url": "https://www.streamlake.com",
    "api_key_url": "https://console.streamlake.com/console/wanqing/api-key",
    "family": "streamlake",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://wanqing.streamlakeapi.com/api/gateway/v1/endpoints"
    ]
  },
  {
    "id": "streamlake-en",
    "name": "StreamLake en",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://vanchin.streamlake.ai/api/gateway/v1/endpoints/kat-coder-pro-v2.5/claude-code-proxy",
        "model": "kat-coder-pro-v2.5"
      },
      "openai_chat": {
        "base_url": "https://vanchin.streamlake.ai/api/gateway/v1/endpoints",
        "model": "kat-coder-pro-v2.5"
      },
      "openai_responses": {
        "base_url": "https://vanchin.streamlake.ai/api/gateway/v1/endpoints",
        "model": "kat-coder-pro-v2.5"
      }
    },
    "website_url": "https://console.streamlake.ai",
    "api_key_url": "https://console.streamlake.ai/console/api-key",
    "family": "streamlake",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://vanchin.streamlake.ai/api/gateway/v1/endpoints"
    ]
  },
  {
    "id": "stringai",
    "name": "StringAI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://www.string.ink/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://www.string.ink/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://www.string.ink/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://www.string.ink",
    "api_key_url": "https://www.string.ink",
    "category": "aggregator"
  },
  {
    "id": "subrouter",
    "name": "SubRouter",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://subrouter.ai/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://subrouter.ai/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://subrouter.ai/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://subrouter.ai",
    "api_key_url": "https://subrouter.ai",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://subrouter.ai/v1",
      "https://subrouter.ai/v1beta"
    ]
  },
  {
    "id": "sudocode-chat",
    "name": "SudoCode.chat",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.sudocode.chat/",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.sudocode.chat/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://sudocode.chat",
    "api_key_url": "https://links.sudocode.chat/cc-switch-app",
    "family": "sudocode",
    "category": "third_party",
    "endpoint_candidates": [
      "https://api.sudocode.chat/",
      "https://api.sudorelay.com/",
      "https://api.sudocode.chat/v1",
      "https://api.sudorelay.com/v1"
    ]
  },
  {
    "id": "sudocode-us",
    "name": "SudoCode.us",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://sudocode.us/",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://sudocode.us/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://sudocode.us",
    "api_key_url": "https://sudocode.us",
    "family": "sudocode",
    "category": "third_party",
    "endpoint_candidates": [
      "https://sudocode.us/",
      "https://sudocode.run/",
      "https://sudocode.us/v1",
      "https://sudocode.run/v1"
    ]
  },
  {
    "id": "teamorouter",
    "name": "TeamoRouter",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.teamorouter.com/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://api.teamorouter.com/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://api.teamorouter.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://teamorouter.com",
    "api_key_url": "https://teamorouter.com",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.teamorouter.com/",
      "https://api.teamorouter.com/v1"
    ]
  },
  {
    "id": "teamorouter-claude",
    "name": "TeamoRouter Claude",
    "vendor": "anthropic",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.teamorouter.com/",
        "model": "claude-opus-5-5"
      }
    },
    "website_url": "https://teamorouter.com",
    "api_key_url": "https://teamorouter.com",
    "category": "aggregator"
  },
  {
    "id": "tencent-hunyuan",
    "name": "Tencent Hunyuan",
    "vendor": "hunyuan",
    "protocols": {
      "openai_responses": {
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        "model": "hy3"
      }
    },
    "website_url": "https://cloud.tencent.com/product/tokenhub",
    "api_key_url": "https://console.cloud.tencent.com/tokenhub/apikey",
    "family": "tencent",
    "plan": "payg",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://tokenhub.tencentmaas.com/v1",
      "https://tokenhub.tencentmaas.cn/v1"
    ]
  },
  {
    "id": "tencent-token-plan",
    "name": "Tencent Token Plan",
    "vendor": "hunyuan",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.lkeap.cloud.tencent.com/plan/anthropic",
        "model": "tc-code-latest"
      },
      "openai_chat": {
        "base_url": "https://api.lkeap.cloud.tencent.com/plan/v3",
        "model": "tc-code-latest"
      }
    },
    "website_url": "https://cloud.tencent.com/product/tokenhub",
    "api_key_url": "https://console.cloud.tencent.com/tokenhub/tokenplan",
    "family": "tencent",
    "plan": "tokenPlan",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.lkeap.cloud.tencent.com/plan/anthropic",
      "https://api.lkeap.cloud.tencent.com/plan/v3"
    ]
  },
  {
    "id": "tencent-token-plan-intl",
    "name": "Tencent Token Plan (Intl)",
    "vendor": "hunyuan",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://tokenhub-intl.tencentcloudmaas.com/plan/anthropic",
        "model": "auto"
      },
      "openai_chat": {
        "base_url": "https://tokenhub-intl.tencentcloudmaas.com/plan/v3",
        "model": "auto"
      }
    },
    "website_url": "https://www.tencentcloud.com/products/tokenhub",
    "api_key_url": "https://console.tencentcloud.com/tokenhub/tokenplan",
    "family": "tencent",
    "plan": "tokenPlan",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://tokenhub-intl.tencentcloudmaas.com/plan/anthropic",
      "https://tokenhub-intl.tencentcloudmaas.com/plan/v3"
    ]
  },
  {
    "id": "tencent-token-plan-enterprise-lite",
    "name": "Tencent Token Plan Enterprise Lite",
    "vendor": "hunyuan",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://tokenhub.tencentmaas.com/plan/anthropic",
        "model": "auto"
      },
      "openai_chat": {
        "base_url": "https://tokenhub.tencentmaas.com/plan/v3",
        "model": "auto"
      }
    },
    "website_url": "https://cloud.tencent.com/product/tokenhub",
    "api_key_url": "https://console.cloud.tencent.com/tokenhub/tokenplan-e",
    "family": "tencent",
    "plan": "enterpriseLite",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://tokenhub.tencentmaas.com/plan/anthropic",
      "https://tokenhub-intl.tencentmaas.com/plan/anthropic",
      "https://tokenhub.tencentmaas.com/plan/v3",
      "https://tokenhub-intl.tencentmaas.com/plan/v3"
    ]
  },
  {
    "id": "tencent-token-plan-enterprise-lite-intl",
    "name": "Tencent Token Plan Enterprise Lite (Intl)",
    "vendor": "hunyuan",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://tokenhub-intl.tencentcloudmaas.com/plan/anthropic",
        "model": "auto"
      },
      "openai_chat": {
        "base_url": "https://tokenhub-intl.tencentcloudmaas.com/plan/v3",
        "model": "auto"
      }
    },
    "website_url": "https://www.tencentcloud.com/products/tokenhub",
    "api_key_url": "https://console.tencentcloud.com/tokenhub/tokenplan-e",
    "family": "tencent",
    "plan": "enterpriseLite",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://tokenhub-intl.tencentcloudmaas.com/plan/anthropic",
      "https://tokenhub.tencentcloudmaas.com/plan/anthropic",
      "https://tokenhub-intl.tencentcloudmaas.com/plan/v3",
      "https://tokenhub.tencentcloudmaas.com/plan/v3"
    ]
  },
  {
    "id": "tencent-token-plan-enterprise-pro",
    "name": "Tencent Token Plan Enterprise Pro",
    "vendor": "hunyuan",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://tokenhub.tencentmaas.com/plan/anthropic",
        "model": "auto"
      },
      "openai_chat": {
        "base_url": "https://tokenhub.tencentmaas.com/plan/v3",
        "model": "auto"
      }
    },
    "website_url": "https://cloud.tencent.com/product/tokenhub",
    "api_key_url": "https://console.cloud.tencent.com/tokenhub/tokenplan-e",
    "family": "tencent",
    "plan": "enterprisePro",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://tokenhub.tencentmaas.com/plan/anthropic",
      "https://tokenhub-intl.tencentmaas.com/plan/anthropic",
      "https://tokenhub.tencentmaas.com/plan/v3",
      "https://tokenhub-intl.tencentmaas.com/plan/v3"
    ]
  },
  {
    "id": "tencent-token-plan-enterprise-pro-intl",
    "name": "Tencent Token Plan Enterprise Pro (Intl)",
    "vendor": "hunyuan",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://tokenhub-intl.tencentcloudmaas.com/plan/anthropic",
        "model": "auto"
      },
      "openai_chat": {
        "base_url": "https://tokenhub-intl.tencentcloudmaas.com/plan/v3",
        "model": "auto"
      }
    },
    "website_url": "https://www.tencentcloud.com/products/tokenhub",
    "api_key_url": "https://console.tencentcloud.com/tokenhub/tokenplan-e",
    "family": "tencent",
    "plan": "enterprisePro",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://tokenhub-intl.tencentcloudmaas.com/plan/anthropic",
      "https://tokenhub.tencentcloudmaas.com/plan/anthropic",
      "https://tokenhub-intl.tencentcloudmaas.com/plan/v3",
      "https://tokenhub.tencentcloudmaas.com/plan/v3"
    ]
  },
  {
    "id": "tencent-tokenhub",
    "name": "Tencent TokenHub",
    "vendor": "hunyuan",
    "protocols": {
      "openai_chat": {
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        "model": "hy4-preview"
      }
    },
    "website_url": "https://cloud.tencent.com/product/tokenhub",
    "api_key_url": "https://console.cloud.tencent.com/tokenhub/apikey",
    "family": "tencent",
    "plan": "payg",
    "region": "cn",
    "category": "cn_official"
  },
  {
    "id": "tencent-tokenhub-intl",
    "name": "Tencent TokenHub (Intl)",
    "vendor": "hunyuan",
    "protocols": {
      "openai_chat": {
        "base_url": "https://tokenhub-intl.tencentcloudmaas.com/v1",
        "model": "hy4-preview"
      }
    },
    "website_url": "https://www.tencentcloud.com/products/tokenhub",
    "api_key_url": "https://console.tencentcloud.com/tokenhub/apikey",
    "family": "tencent",
    "plan": "payg",
    "region": "intl",
    "category": "cn_official"
  },
  {
    "id": "therouter",
    "name": "TheRouter",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.therouter.ai/",
        "model": "anthropic/claude-sonnet-5-5"
      },
      "openai_chat": {
        "base_url": "https://api.therouter.ai/v1",
        "model": "anthropic/claude-sonnet-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.therouter.ai/v1",
        "model": "openai/gpt-6.2-sol"
      }
    },
    "website_url": "https://therouter.ai",
    "api_key_url": "https://dashboard.therouter.ai",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.therouter.ai/",
      "https://api.therouter.ai/v1"
    ]
  },
  {
    "id": "together-ai",
    "name": "Together AI",
    "vendor": "together",
    "protocols": {
      "openai_chat": {
        "base_url": "https://api.together.xyz/v1",
        "model": "Qwen/Qwen3.7-Max"
      }
    },
    "website_url": "https://together.ai",
    "api_key_url": "https://api.together.ai/settings/api-keys",
    "category": "aggregator"
  },
  {
    "id": "tokenfactory",
    "name": "TokenFactory",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.tokenfactory.cn/anthropic",
        "model": "glm-5.3"
      },
      "openai_chat": {
        "base_url": "https://api.tokenfactory.cn/v1",
        "model": "glm-5.3"
      },
      "openai_responses": {
        "base_url": "https://api.tokenfactory.cn/v1",
        "model": "glm-5.3"
      }
    },
    "website_url": "https://tokenfactory.cn",
    "api_key_url": "https://console.tokenfactory.cn/login",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.tokenfactory.cn/anthropic",
      "https://api.tokenfactory.cn/v1"
    ]
  },
  {
    "id": "tokenflux",
    "name": "TokenFlux",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://tokenflux.com/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://tokenflux.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://tokenflux.com",
    "api_key_url": "https://tokenflux.com/keys",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://tokenflux.com/",
      "https://tokenflux.dev/",
      "https://tokenflux.com/v1",
      "https://tokenflux.dev/v1"
    ]
  },
  {
    "id": "tokenplus",
    "name": "TokenPlus",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.tokenplus.cn/",
        "model": "deepseek/deepseek-v4.1-flash-1017"
      },
      "openai_chat": {
        "base_url": "https://api.tokenplus.cn/v1",
        "model": "deepseek/deepseek-v4.1-flash-1017"
      }
    },
    "website_url": "https://www.tokenplus.cn",
    "api_key_url": "https://www.tokenplus.cn/workspace",
    "category": "aggregator"
  },
  {
    "id": "tu-zi",
    "name": "Tu-zi",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.tu-zi.com/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://api.tu-zi.com/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://api.tu-zi.com",
    "api_key_url": "https://api.tu-zi.com/token",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://api.tu-zi.com/",
      "https://api.ourzhishi.top/",
      "https://api.sydney-ai.com/",
      "https://apicdn.tu-zi.com/",
      "https://api.tu-zi.com/v1",
      "https://api.ourzhishi.top/v1",
      "https://api.sydney-ai.com/v1",
      "https://apicdn.tu-zi.com/v1"
    ]
  },
  {
    "id": "vercel-ai-gateway",
    "name": "Vercel AI Gateway",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://ai-gateway.vercel.sh/claude-code",
        "model": "anthropic/claude-sonnet-5.5"
      },
      "openai_chat": {
        "base_url": "https://ai-gateway.vercel.sh/coding-agent/v1",
        "model": "anthropic/claude-opus-5.5"
      },
      "openai_responses": {
        "base_url": "https://ai-gateway.vercel.sh/codex/v1",
        "model": "openai/gpt-6.2-sol"
      }
    },
    "website_url": "https://vercel.com/ai-gateway",
    "api_key_url": "https://vercel.com/d",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://ai-gateway.vercel.sh/claude-code",
      "https://ai-gateway.vercel.sh/codex/v1"
    ]
  },
  {
    "id": "vllm",
    "name": "vLLM",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "http://localhost:8000/",
        "model": "Qwen/Qwen3.6-27B"
      },
      "openai_chat": {
        "base_url": "http://localhost:8000/v1",
        "model": "Qwen/Qwen3.6-27B"
      },
      "openai_responses": {
        "base_url": "http://localhost:8000/v1",
        "model": "Qwen/Qwen3.6-27B"
      }
    },
    "website_url": "https://vllm.ai",
    "category": "local",
    "endpoint_candidates": [
      "http://localhost:8000/",
      "http://127.0.0.1:8000/",
      "http://localhost:8000/v1",
      "http://127.0.0.1:8000/v1"
    ]
  },
  {
    "id": "volcengine-doubao",
    "name": "Volcengine Doubao",
    "vendor": "volcengine",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://ark.cn-beijing.volces.com/api/compatible",
        "model": "doubao-seed-2-1-pro-260915"
      },
      "openai_chat": {
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-seed-2-1-pro-260915"
      },
      "openai_responses": {
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-seed-2-1-pro-260915"
      }
    },
    "website_url": "https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey",
    "api_key_url": "https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey",
    "family": "volcengine",
    "plan": "payg",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://ark.cn-beijing.volces.com/api/v3"
    ]
  },
  {
    "id": "xai-grok",
    "name": "xAI (Grok)",
    "vendor": "grok",
    "protocols": {
      "openai_responses": {
        "base_url": "https://api.x.ai/v1",
        "model": "grok-4.7"
      }
    },
    "website_url": "https://x.ai/grok",
    "api_key_url": "https://console.x.ai",
    "category": "third_party",
    "requires_oauth": true,
    "unsupported_reason": "OAuth 账号入口，当前平台仅支持 API Key 协议档",
    "endpoint_candidates": [
      "https://api.x.ai/v1"
    ]
  },
  {
    "id": "xai-grok-oauth",
    "name": "xAI (Grok) OAuth",
    "vendor": "grok",
    "protocols": {
      "openai_responses": {
        "base_url": "https://api.x.ai/v1",
        "model": "grok-4.7"
      }
    },
    "website_url": "https://x.ai/grok",
    "category": "third_party",
    "requires_oauth": true,
    "unsupported_reason": "OAuth 账号入口，当前平台仅支持 API Key 协议档"
  },
  {
    "id": "xiaomi-mimo",
    "name": "Xiaomi MiMo",
    "vendor": "mimo",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.xiaomimimo.com/anthropic",
        "model": "mimo-v2.6-pro"
      },
      "openai_chat": {
        "base_url": "https://api.xiaomimimo.com/v1",
        "model": "mimo-v2.6-pro"
      },
      "openai_responses": {
        "base_url": "https://api.xiaomimimo.com/v1",
        "model": "mimo-v2.6-pro"
      }
    },
    "website_url": "https://platform.xiaomimimo.com",
    "api_key_url": "https://platform.xiaomimimo.com",
    "family": "xiaomi-mimo",
    "plan": "payg",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.xiaomimimo.com/v1"
    ]
  },
  {
    "id": "xiaomi-mimo-token-plan-china",
    "name": "Xiaomi MiMo Token Plan (China)",
    "vendor": "mimo",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://token-plan-cn.xiaomimimo.com/anthropic",
        "model": "mimo-v2.6-pro"
      },
      "openai_chat": {
        "base_url": "https://token-plan-cn.xiaomimimo.com/v1",
        "model": "mimo-v2.6-pro"
      },
      "openai_responses": {
        "base_url": "https://token-plan-cn.xiaomimimo.com/v1",
        "model": "mimo-v2.6-pro"
      }
    },
    "website_url": "https://platform.xiaomimimo.com",
    "api_key_url": "https://platform.xiaomimimo.com",
    "family": "xiaomi-mimo",
    "plan": "tokenPlan",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://token-plan-cn.xiaomimimo.com/v1"
    ]
  },
  {
    "id": "xingchenagi",
    "name": "XingChenAGI",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api-maas.teleai.com.cn/",
        "model": "Xing4.1-Preview"
      },
      "openai_chat": {
        "base_url": "https://api-maas.teleai.com.cn/v1",
        "model": "Xing4.1-Preview"
      },
      "openai_responses": {
        "base_url": "https://api-maas.teleai.com.cn/v1",
        "model": "Xing4.1-Preview"
      }
    },
    "website_url": "https://www.teleai.com.cn",
    "api_key_url": "https://console.teleai.com.cn/model-service-web/system-management/api-key",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api-maas.teleai.com.cn/v1"
    ]
  },
  {
    "id": "xycai",
    "name": "XycAi",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://apicdn.xycai.us/",
        "model": "gpt-6.2-sol"
      },
      "openai_chat": {
        "base_url": "https://apicdn.xycai.us/v1",
        "model": "gpt-6.2-sol"
      },
      "openai_responses": {
        "base_url": "https://apicdn.xycai.us/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://xycai.us",
    "api_key_url": "https://xycai.us",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://apicdn.xycai.us/",
      "https://apicdn.xyc.ai/",
      "https://apicdn.xycai.us/v1",
      "https://apicdn.xyc.ai/v1"
    ]
  },
  {
    "id": "yylx",
    "name": "YYLX",
    "vendor": "custom",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://app.yylx.io/",
        "model": "claude-opus-5-5"
      },
      "openai_responses": {
        "base_url": "https://app.yylx.io/v1",
        "model": "gpt-6.2-sol"
      }
    },
    "website_url": "https://yylx.io",
    "api_key_url": "https://app.yylx.io/keys",
    "category": "aggregator",
    "endpoint_candidates": [
      "https://app.yylx.io/",
      "https://global.yylx.io/",
      "https://cn.yylx.io/",
      "https://app.yylx.io/v1",
      "https://global.yylx.io/v1",
      "https://cn.yylx.io/v1"
    ]
  },
  {
    "id": "z-ai-api-key",
    "name": "Z.ai API Key",
    "vendor": "zhipu",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.z.ai/api/anthropic",
        "model": "GLM-5.3"
      }
    },
    "website_url": "https://z.ai",
    "api_key_url": "https://z.ai/subscribe",
    "category": "cn_official"
  },
  {
    "id": "zhipu-glm",
    "name": "Zhipu GLM",
    "vendor": "zhipu",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://open.bigmodel.cn/api/anthropic",
        "model": "glm-5.3"
      },
      "openai_chat": {
        "base_url": "https://open.bigmodel.cn/api/coding/paas/v4",
        "model": "glm-5.3"
      },
      "openai_responses": {
        "base_url": "https://open.bigmodel.cn/api/v1",
        "model": "glm-5.3"
      }
    },
    "website_url": "https://open.bigmodel.cn",
    "api_key_url": "https://www.bigmodel.cn/claude-code",
    "family": "zhipu",
    "region": "cn",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://open.bigmodel.cn/api/v1"
    ]
  },
  {
    "id": "zhipu-glm-en",
    "name": "Zhipu GLM en",
    "vendor": "zhipu",
    "protocols": {
      "anthropic_messages": {
        "base_url": "https://api.z.ai/api/anthropic",
        "model": "glm-5.3"
      },
      "openai_chat": {
        "base_url": "https://api.z.ai/api/coding/paas/v4",
        "model": "glm-5.3"
      },
      "openai_responses": {
        "base_url": "https://api.z.ai/api/v1",
        "model": "glm-5.3"
      }
    },
    "website_url": "https://z.ai",
    "api_key_url": "https://z.ai/subscribe",
    "family": "zhipu",
    "region": "intl",
    "category": "cn_official",
    "endpoint_candidates": [
      "https://api.z.ai/api/v1"
    ]
  }
]
