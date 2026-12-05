import { browserApiFetch } from "@companion-space/api-client";
import { ensureOK } from "../../app/api";

export type LocalCliId = "antigravity" | "codex" | "claude-code" | "gemini-cli" | "copilot-cli";
export type LocalRoleKey = "live" | "analysis" | "checker" | "vision" | "embedding" | "tts" | "stt";
export type LocalAuthState = "logged_in" | "logged_out" | "unknown" | "not_installed";
export type LocalCliStatusCode =
  | "ready"
  | "cli_not_logged_in"
  | "cli_not_installed"
  | "vscode_shim_only"
  | "offline_mode_blocked"
  | "binary_check_failed";
export type LocalModelTag = "chat" | "vision" | "embedding";

export interface LocalCliDiagnostic {
  cli_id: LocalCliId;
  preset_id: string;
  adapter: string;
  label: string;
  installed: boolean;
  executable_path: string | null;
  custom_path: string | null;
  env_var: string;
  version: string | null;
  auth_state: LocalAuthState;
  available_in_current_mode: boolean;
  status_code: LocalCliStatusCode;
  models: string[];
  recommended_models: Partial<Record<LocalRoleKey, string>>;
  login_command: string;
  install_command: string;
  install_url: string;
}

export interface LocalRuntimeModelInfo {
  id: string;
  capabilities: LocalModelTag[];
}

export interface LocalRuntimeDiagnostic {
  runtime_id: string;
  preset_id: string;
  adapter: string;
  label: string;
  base_url: string;
  reachable: boolean;
  models: LocalRuntimeModelInfo[];
  recommended_models: Partial<Record<LocalRoleKey, string>>;
  install_url: string | null;
}

export interface RecommendedRoleSlot {
  source_kind: "cli" | "runtime";
  preset_id: string;
  adapter: string;
  label: string;
  base_url: string | null;
  model: string;
}

export interface LocalEnvironmentScanResponse {
  offline_mode: boolean;
  cli_subscriptions: LocalCliDiagnostic[];
  local_runtimes: LocalRuntimeDiagnostic[];
  recommended_plan: Partial<Record<LocalRoleKey, RecommendedRoleSlot>>;
  independent_checker_ready: boolean;
}

export interface QuickConnectSlotInput {
  preset_id: string;
  model: string;
  base_url?: string | null;
  label?: string | null;
}

export interface LocalRoleTestResult {
  role: LocalRoleKey;
  ok: boolean;
  latency_ms: number;
  code?: string | null;
  message?: string | null;
}

export interface LocalQuickConnectResponse {
  connections: Array<{
    id: string;
    provider: string;
    label: string;
    base_url: string | null;
    capabilities: string[];
  }>;
  roles: Partial<Record<LocalRoleKey, { connection_id: string; model: string; params: Record<string, unknown> }>>;
  test_results: LocalRoleTestResult[];
}

export interface ProbeModelsResponse {
  models: string[];
  capabilities: Record<string, LocalModelTag[]>;
  recommended_models: Partial<Record<LocalRoleKey, string>>;
}

export const LOCAL_CLI_ADAPTERS = new Set([
  "antigravity-acp",
  "codex-app-server",
  "claude-cli",
  "gemini-cli",
  "copilot-cli",
]);

export const NO_KEY_ADAPTERS = new Set([
  "local-neural",
  ...LOCAL_CLI_ADAPTERS,
]);

export const ADAPTER_LOGIN_COMMANDS: Record<string, { cliId: LocalCliId; loginCmd: string; installCmd: string }> = {
  "antigravity-acp": {
    cliId: "antigravity",
    loginCmd: "agy",
    installCmd: "agy install",
  },
  "codex-app-server": {
    cliId: "codex",
    loginCmd: "codex login",
    installCmd: "npm install -g @openai/codex",
  },
  "claude-cli": {
    cliId: "claude-code",
    loginCmd: "claude auth login",
    installCmd: "npm install -g @anthropic-ai/claude-code",
  },
  "gemini-cli": {
    cliId: "gemini-cli",
    loginCmd: "gemini",
    installCmd: "npm install -g @google/gemini-cli",
  },
  "copilot-cli": {
    cliId: "copilot-cli",
    loginCmd: "copilot login",
    installCmd: "npm install -g @github/copilot",
  },
};

export const localAiCopy = {
  heading: "本机已登录订阅与本地模型自动检测",
  subtitle: "零 API 密钥接入本机 CLI 订阅或本地推理服务，一键配齐讲课、分析、核题与看图。",
  scanButton: "一键扫描本机已登录订阅与本地模型",
  rescanButton: "重新扫描本机环境",
  scanning: "正在检测本机 CLI 登录态与本地服务端口…",
  recommendedTitle: "已发现可直接使用的零密钥组合",
  recommendedHint: "自动覆盖实时讲课、资料拆解、图片识别，并尽可能分配独立核题模型。",
  independentCheckerBadge: "含跨模型独立核题",
  overwriteLabel: "覆盖已有模型能力分配",
  applyAndTest: "一键接入并测试全部角色",
  applying: "正在接入并验证各角色…",
  cliSectionTitle: "本机订阅命令行（0 API Key）",
  runtimeSectionTitle: "本机离线/回环模型服务",
  badgeLoggedIn: "已登录可用",
  badgeInstalled: "已安装 · 可直接测",
  badgeLoggedOut: "尚未登录",
  badgeNotInstalled: "未检测到",
  badgeShimOnly: "仅 VS Code 垫片",
  badgeOfflineBlocked: "完全离线档禁用",
  badgeRunning: "运行中 · {count} 个模型",
  badgeStopped: "未启动",
  pathLabel: "路径：{path}",
  customPathLabel: "自定义可执行文件完整路径",
  customPathPlaceholder: "例如 D:\\tools\\claude.exe 或 /usr/local/bin/claude",
  editPathToggle: "指定 CLI 路径",
  savePath: "保存路径并重扫",
  clearPath: "恢复自动查找",
  loginHint: "请先在终端运行下方命令完成登录，再点重新扫描：",
  installHint: "本机尚未安装该命令行工具，可在终端运行：",
  shimHint: "仅检测到 VS Code 引导垫片，请在终端运行以下命令安装独立 CLI：",
  offlineCliHint: "完全离线档仅允许回环本地服务（Ollama / LM Studio），切回在线档可用订阅。",
  copyCommand: "复制命令",
  copied: "已复制",
  openDocs: "查看官方文档",
  chooseModel: "主力模型",
  connectThisCli: "用此订阅一键接入",
  connectThisRuntime: "用此本地服务接入",
  noRuntimeModels: "服务已启动但尚未下载模型，请先拉取模型后再试。",
  runtimeStoppedHint: "启动本机服务后点击重新扫描即可自动发现模型。",
  tagChat: "对话/分析",
  tagVision: "看图识题",
  tagEmbedding: "向量检索",
  probeModelsBtn: "获取可用模型列表",
  probingModels: "正在获取模型…",
  pickModelLabel: "选择要使用的模型",
  pickModelPlaceholder: "先点击获取模型列表，或手动输入模型 ID",
  optionalKeyHint: "本地服务默认免填密钥；如开启了鉴权可在下方高级项填写。",
  fixLoginTitle: "检测到本机 CLI 尚未完成登录",
  fixUnavailableTitle: "本机服务或 CLI 进程暂不可用",
  fixModelTitle: "所选模型在当前账号下不可用，请刷新模型列表后重选。",
  assignIndependentChecker: "去分配独立核题模型",
} as const;

export async function fetchLocalEnvironmentScan(deep = true): Promise<LocalEnvironmentScanResponse> {
  const response = await browserApiFetch(`/api/v2/providers/local-scan?deep=${deep ? "true" : "false"}`);
  ensureOK(response, response.ok ? undefined : await response.json().catch(() => undefined));
  return (await response.json()) as LocalEnvironmentScanResponse;
}

export async function updateLocalCliPaths(
  paths: Partial<Record<LocalCliId, string | null>>,
): Promise<{ paths: Record<string, string> }> {
  const response = await browserApiFetch("/api/v2/providers/local-cli-paths", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paths }),
  });
  ensureOK(response, response.ok ? undefined : await response.json().catch(() => undefined));
  return (await response.json()) as { paths: Record<string, string> };
}

export async function probeUnsavedModels(body: {
  preset_id?: string | null;
  provider?: string | null;
  base_url?: string | null;
  api_key?: string;
}): Promise<ProbeModelsResponse> {
  const response = await browserApiFetch("/api/v2/providers/probe-models", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  ensureOK(response, response.ok ? undefined : await response.json().catch(() => undefined));
  return (await response.json()) as ProbeModelsResponse;
}

export async function quickConnectLocal(body: {
  slots: Partial<Record<LocalRoleKey, QuickConnectSlotInput>>;
  overwrite_roles?: boolean;
  run_test?: boolean;
}): Promise<LocalQuickConnectResponse> {
  const response = await browserApiFetch("/api/v2/providers/local-quick-connect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  ensureOK(response, response.ok ? undefined : await response.json().catch(() => undefined));
  return (await response.json()) as LocalQuickConnectResponse;
}
