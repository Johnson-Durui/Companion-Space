import type {
  ConveyorTriageBeatConfig,
  ConveyorTriageCoreState,
  FlowEdge,
  FlowNode,
  FlowRouterBeatConfig,
  FlowRouterCoreState,
  LevelBeatSpec,
  PlayableWorldKernel,
  PlayableWorldPublicSpec,
  SpatialForgeBeatConfig,
  SpatialForgeCoreState,
  SystemBalancerBeatConfig,
  SystemBalancerCoreState,
  TrajectoryLabBeatConfig,
  TrajectoryLabCoreState,
  WorldAction,
  WorldActionPreview,
  WorldCoreState,
  WorldKernelState,
  WorldKernelStepResult,
  WorldPreviewDelta,
  WorldStatus,
} from "./types";

export function imul32(x: number, y: number): number {
  return Math.imul(x >>> 0, y >>> 0) >>> 0;
}

export function mulberry32Step(a: number): [number, number] {
  const nextA = (a + 0x6d2b79f5) >>> 0;
  let t = Math.imul(nextA ^ (nextA >>> 15), 1 | nextA) >>> 0;
  const added = (t + (Math.imul(t ^ (t >>> 7), 61 | t) >>> 0)) >>> 0;
  t = (added ^ t) >>> 0;
  const out = ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  return [nextA, out];
}

export function round4(v: number): number {
  if (!Number.isFinite(v)) return 0;
  const r = Math.floor(v * 10000 + 0.5) / 10000;
  return Object.is(r, -0) || r === 0 ? 0 : r;
}

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

function distOutside(v: number, lo: number, hi: number): number {
  if (v < lo) return lo - v;
  if (v > hi) return v - hi;
  return 0;
}

export function canonicalJson(value: unknown): string {
  if (value === null || value === undefined) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    if (Number.isInteger(value)) return JSON.stringify(Object.is(value, -0) ? 0 : value);
    return JSON.stringify(round4(value));
  }
  if (typeof value === "string") return JSON.stringify(value);
  if (Array.isArray(value)) {
    return "[" + value.map((item) => canonicalJson(item)).join(",") + "]";
  }
  const obj = value as Record<string, unknown>;
  const keys = Object.keys(obj)
    .filter((k) => obj[k] !== undefined)
    .sort();
  return "{" + keys.map((k) => JSON.stringify(k) + ":" + canonicalJson(obj[k])).join(",") + "}";
}

function utf8Bytes(str: string): number[] {
  if (typeof TextEncoder !== "undefined") {
    return Array.from(new TextEncoder().encode(str));
  }
  const bytes: number[] = [];
  for (let i = 0; i < str.length; i += 1) {
    let code = str.charCodeAt(i);
    if (code >= 0xd800 && code <= 0xdbff && i + 1 < str.length) {
      const next = str.charCodeAt(i + 1);
      if (next >= 0xdc00 && next <= 0xdfff) {
        code = ((code - 0xd800) << 10) + (next - 0xdc00) + 0x10000;
        i += 1;
      }
    }
    if (code < 0x80) {
      bytes.push(code);
    } else if (code < 0x800) {
      bytes.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
    } else if (code < 0x10000) {
      bytes.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
    } else {
      bytes.push(
        0xf0 | (code >> 18),
        0x80 | ((code >> 12) & 0x3f),
        0x80 | ((code >> 6) & 0x3f),
        0x80 | (code & 0x3f),
      );
    }
  }
  return bytes;
}

export function fnv1a32Hex(str: string): string {
  const bytes = utf8Bytes(str);
  let h = 0x811c9dc5 >>> 0;
  for (let i = 0; i < bytes.length; i += 1) {
    h = Math.imul((h ^ bytes[i]!) >>> 0, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}

export function computeStateHash(state: WorldKernelState): string {
  const payload = {
    archetype: state.archetype,
    beat_index: state.beat_index,
    status: state.status,
    steps: state.steps,
    rng: state.rng >>> 0,
    core: state.core,
  };
  return fnv1a32Hex(canonicalJson(payload));
}

export interface FlowPropagationResult {
  energized_nodes: string[];
  sink_signals: Record<string, string>;
  hit_traps: FlowEdge[];
  active_edges: string[];
}

export function propagateFlow(
  config: FlowRouterBeatConfig,
  nodeStates: Record<string, string>,
): FlowPropagationResult {
  const nodeById = new Map<string, FlowNode>();
  for (const node of config.nodes) {
    nodeById.set(node.id, node);
  }
  const queue: Array<{ id: string; signal: string }> = [];
  for (const node of config.nodes) {
    if (node.kind === "source") {
      queue.push({ id: node.id, signal: "raw" });
    }
  }
  const visited = new Set<string>();
  const energizedSet = new Set<string>();
  const sinkSignals: Record<string, string> = {};
  const hitTraps: FlowEdge[] = [];
  const trapIds = new Set<string>();
  const activeEdges: string[] = [];
  const activeEdgeSet = new Set<string>();

  let head = 0;
  while (head < queue.length) {
    const cur = queue[head]!;
    head += 1;
    const visitKey = `${cur.id}\0${cur.signal}`;
    if (visited.has(visitKey)) continue;
    visited.add(visitKey);
    energizedSet.add(cur.id);

    const node = nodeById.get(cur.id);
    if (node && node.kind === "sink") {
      sinkSignals[cur.id] = cur.signal;
    }

    for (const edge of config.edges) {
      if (edge.from !== cur.id) continue;
      if (edge.active_when_state && nodeStates[cur.id] !== edge.active_when_state) continue;
      if (!activeEdgeSet.has(edge.id)) {
        activeEdgeSet.add(edge.id);
        activeEdges.push(edge.id);
      }
      if (edge.is_trap && !trapIds.has(edge.id)) {
        trapIds.add(edge.id);
        hitTraps.push(edge);
      }
      const nextSignal = edge.signal_transform || cur.signal;
      const nextKey = `${edge.to}\0${nextSignal}`;
      if (!visited.has(nextKey)) {
        queue.push({ id: edge.to, signal: nextSignal });
      }
    }
  }

  return {
    energized_nodes: Array.from(energizedSet).sort(),
    sink_signals: sinkSignals,
    hit_traps: hitTraps,
    active_edges: activeEdges,
  };
}

export function computeForgeProfile(
  config: SpatialForgeBeatConfig,
  counts: Record<string, number>,
): Record<string, number> {
  const profile: Record<string, number> = {};
  for (const axis of config.axes) {
    let total = 0;
    for (const ing of config.ingredients) {
      total += (counts[ing.id] || 0) * (ing.vector[axis.id] || 0);
    }
    profile[axis.id] = round4(total);
  }
  return profile;
}

function forgeL1Distance(config: SpatialForgeBeatConfig, profile: Record<string, number>): number {
  let dist = 0;
  for (const axis of config.axes) {
    dist += Math.abs((profile[axis.id] || 0) - (config.target_profile[axis.id] || 0));
  }
  return round4(dist);
}

export function computeTrajectoryCurve(
  config: TrajectoryLabBeatConfig,
  params: Record<string, number>,
): Array<{ x: number; y: number }> {
  const [c0, c1] = config.controls;
  const p0 = params[c0.id] ?? c0.start;
  const p1 = params[c1.id] ?? c1.start;
  const span0 = c0.max - c0.min;
  const span1 = c1.max - c1.min;
  const u0 = span0 !== 0 ? (p0 - c0.min) / span0 : 0;
  const u1 = span1 !== 0 ? (p1 - c1.min) / span1 : 0;
  const points: Array<{ x: number; y: number }> = [];

  for (let i = 0; i <= 24; i += 1) {
    const t = i / 24;
    let x = 0.08 + 0.84 * t;
    let y = 0.5;
    if (config.curve_mode === "parabola") {
      y = 0.85 - (1.25 * (0.3 + 0.7 * u0) * t - 1.15 * (0.35 + 0.85 * u1) * t * t);
    } else if (config.curve_mode === "wave") {
      const amp = 0.08 + 0.28 * u0;
      const freq = 1.0 + 3.0 * u1;
      y = 0.5 - amp * Math.sin(2 * Math.PI * freq * t);
    } else if (config.curve_mode === "decay") {
      const startH = 0.18 + 0.62 * u0;
      const rate = 0.5 + 4.5 * u1;
      y = 0.88 - startH * Math.exp(-rate * t);
    } else {
      const angle = -Math.PI / 2 + 2 * Math.PI * t * (0.55 + 0.45 * u1);
      const rx = 0.16 + 0.26 * u0;
      const ry = 0.14 + 0.24 * (1 - 0.5 * u1);
      x = 0.5 + rx * Math.cos(angle);
      y = 0.5 + ry * Math.sin(angle);
    }
    points.push({ x: round4(x), y: round4(y) });
  }
  return points;
}

export interface TrajectoryEvalResult {
  outcome: "hit" | "hazard" | "miss";
  hazard: TrajectoryLabBeatConfig["hazards"][number] | null;
  hitIndex: number;
  minDist: number;
}

export function evaluateTrajectory(
  config: TrajectoryLabBeatConfig,
  points: ReadonlyArray<{ x: number; y: number }>,
): TrajectoryEvalResult {
  let minDist = Infinity;
  const tz = config.target_zone;
  for (let i = 0; i < points.length; i += 1) {
    const pt = points[i]!;
    const dTarget = Math.hypot(pt.x - tz.x, pt.y - tz.y);
    if (dTarget < minDist) minDist = dTarget;
  }
  for (let i = 0; i < points.length; i += 1) {
    const pt = points[i]!;
    for (const h of config.hazards) {
      if (Math.hypot(pt.x - h.x, pt.y - h.y) <= h.radius) {
        return { outcome: "hazard", hazard: h, hitIndex: i, minDist };
      }
    }
    if (Math.hypot(pt.x - tz.x, pt.y - tz.y) <= tz.radius) {
      return { outcome: "hit", hazard: null, hitIndex: i, minDist };
    }
  }
  return { outcome: "miss", hazard: null, hitIndex: -1, minDist };
}

function deepClone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function initBeatCore(
  archetype: PlayableWorldPublicSpec["archetype"],
  beat: LevelBeatSpec,
  rngIn: number,
): { core: WorldCoreState; rng: number } {
  let rng = rngIn >>> 0;
  if (archetype === "system_balancer") {
    const cfg = beat.config as SystemBalancerBeatConfig;
    const meter_values: Record<string, number> = {};
    for (const m of cfg.meters) {
      meter_values[m.id] = round4(m.start);
    }
    const cooldowns: Record<string, number> = {};
    for (const lv of cfg.levers) {
      cooldowns[lv.id] = 0;
    }
    return {
      core: { meter_values, hold_streak: 0, cooldowns, stability: 3 } satisfies SystemBalancerCoreState,
      rng,
    };
  }

  if (archetype === "flow_router") {
    const cfg = beat.config as FlowRouterBeatConfig;
    const node_states: Record<string, string> = {};
    for (const node of cfg.nodes) {
      if (node.state_options && node.state_options.length > 0) {
        node_states[node.id] =
          node.initial_state && node.state_options.includes(node.initial_state)
            ? node.initial_state
            : node.state_options[0]!;
      }
    }
    const prop = propagateFlow(cfg, node_states);
    return {
      core: {
        node_states,
        energized_nodes: prop.energized_nodes,
        sink_signals: prop.sink_signals,
        integrity: 3,
        pulse_count: 0,
      } satisfies FlowRouterCoreState,
      rng,
    };
  }

  if (archetype === "conveyor_triage") {
    const cfg = beat.config as ConveyorTriageBeatConfig;
    const n = cfg.items.length;
    const order: number[] = [];
    for (let i = 0; i < n; i += 1) order.push(i);
    if (beat.kind !== "teach") {
      for (let i = n - 1; i > 0; i -= 1) {
        const [nextRng, u] = mulberry32Step(rng);
        rng = nextRng;
        const j = Math.floor(u * (i + 1));
        const tmp = order[i]!;
        order[i] = order[j]!;
        order[j] = tmp;
      }
    }
    return {
      core: { order, cursor: 0, sorted_count: 0, errors: 0, streak: 0 } satisfies ConveyorTriageCoreState,
      rng,
    };
  }

  if (archetype === "spatial_forge") {
    const cfg = beat.config as SpatialForgeBeatConfig;
    const counts: Record<string, number> = {};
    for (const ing of cfg.ingredients) {
      counts[ing.id] = 0;
    }
    return {
      core: { counts, attempts_left: 3 } satisfies SpatialForgeCoreState,
      rng,
    };
  }

  const cfg = beat.config as TrajectoryLabBeatConfig;
  const params: Record<string, number> = {};
  for (const c of cfg.controls) {
    params[c.id] = round4(c.start);
  }
  return {
    core: {
      params,
      launches_left: cfg.max_launches,
      last_outcome: "none",
    } satisfies TrajectoryLabCoreState,
    rng,
  };
}

export function createPlayableWorldKernel(spec: PlayableWorldPublicSpec): PlayableWorldKernel {
  const listeners = new Set<(event: { type: string; state: WorldKernelState }) => void>();
  let suppressNotifications = 0;

  const buildInitialState = (seed: number): WorldKernelState => {
    const cleanSeed = seed >>> 0;
    const beat = spec.beats[0]!;
    const { core, rng } = initBeatCore(spec.archetype, beat, cleanSeed);
    return {
      archetype: spec.archetype,
      seed: cleanSeed,
      rng,
      beat_index: 0,
      status: "playing",
      steps: 0,
      total_steps: 0,
      last_cause: null,
      cause_rule_id: null,
      last_action_id: null,
      last_action_tags: [],
      last_beat_won: false,
      violated_rules: {},
      followed_rules: {},
      core,
    };
  };

  let currentState: WorldKernelState = buildInitialState(spec.seed);

  const emit = (type: string) => {
    if (suppressNotifications > 0) return;
    const cloned = deepClone(currentState);
    for (const listener of listeners) {
      listener({ type, state: cloned });
    }
  };

  const currentBeat = (st: WorldKernelState): LevelBeatSpec =>
    spec.beats[Math.min(st.beat_index, spec.beats.length - 1)]!;

  const computeLegalActions = (st: WorldKernelState): WorldAction[] => {
    if (st.status !== "playing") return [];
    const beat = currentBeat(st);
    if (st.archetype === "system_balancer") {
      const cfg = beat.config as SystemBalancerBeatConfig;
      const core = st.core as SystemBalancerCoreState;
      const actions: WorldAction[] = [];
      for (const lv of cfg.levers) {
        if ((core.cooldowns[lv.id] || 0) === 0) {
          actions.push({
            id: lv.id,
            type: `lever_${lv.id}`,
            label: lv.label,
            target_id: lv.id,
          });
        }
      }
      return actions;
    }

    if (st.archetype === "flow_router") {
      const cfg = beat.config as FlowRouterBeatConfig;
      const actions: WorldAction[] = [];
      let sourceId = cfg.nodes[0]?.id ?? "source";
      for (const node of cfg.nodes) {
        if (node.kind === "source") sourceId = node.id;
        if (node.state_options && node.state_options.length >= 2) {
          actions.push({
            id: `toggle:${node.id}`,
            type: `toggle_${node.id}`,
            label: node.label,
            target_id: node.id,
          });
        }
      }
      actions.push({
        id: "pulse",
        type: "pulse",
        label: "Pulse",
        target_id: sourceId,
      });
      return actions;
    }

    if (st.archetype === "conveyor_triage") {
      const cfg = beat.config as ConveyorTriageBeatConfig;
      const core = st.core as ConveyorTriageCoreState;
      if (core.cursor >= core.order.length) return [];
      return cfg.bins.map((bin) => ({
        id: `route:${bin.id}`,
        type: `route_${bin.id}`,
        label: bin.label,
        target_id: bin.id,
      }));
    }

    if (st.archetype === "spatial_forge") {
      const cfg = beat.config as SpatialForgeBeatConfig;
      const core = st.core as SpatialForgeCoreState;
      const totalSlots = Object.values(core.counts).reduce((sum, n) => sum + n, 0);
      const actions: WorldAction[] = [];
      for (const ing of cfg.ingredients) {
        const qty = core.counts[ing.id] || 0;
        if (qty < ing.max_qty && totalSlots < cfg.max_slots) {
          actions.push({
            id: `add:${ing.id}`,
            type: `add_${ing.id}`,
            label: `+ ${ing.label}`,
            target_id: ing.id,
          });
        }
        if (qty > 0) {
          actions.push({
            id: `sub:${ing.id}`,
            type: `sub_${ing.id}`,
            label: `- ${ing.label}`,
            target_id: ing.id,
          });
        }
      }
      if (totalSlots > 0) {
        actions.push({
          id: "forge",
          type: "forge",
          label: "Forge",
          target_id: "anvil",
        });
      }
      return actions;
    }

    const cfg = beat.config as TrajectoryLabBeatConfig;
    const core = st.core as TrajectoryLabCoreState;
    const actions: WorldAction[] = [];
    for (const c of cfg.controls) {
      const val = core.params[c.id] ?? c.start;
      if (val + c.step <= c.max + 1e-6) {
        actions.push({
          id: `inc:${c.id}`,
          type: `inc_${c.id}`,
          label: `${c.label} +`,
          target_id: c.id,
        });
      }
      if (val - c.step >= c.min - 1e-6) {
        actions.push({
          id: `dec:${c.id}`,
          type: `dec_${c.id}`,
          label: `${c.label} -`,
          target_id: c.id,
        });
      }
    }
    actions.push({
      id: "launch",
      type: "launch",
      label: "Launch",
      target_id: "launcher",
    });
    return actions;
  };

  const computeActionTags = (st: WorldKernelState, actionId: string): string[] => {
    if (st.status !== "playing") return [];
    const beat = currentBeat(st);
    const defaultRule = beat.rules[0] ?? spec.knowledge_rules[0]?.id ?? "K1";

    if (st.archetype === "system_balancer") {
      const cfg = beat.config as SystemBalancerBeatConfig;
      const core = st.core as SystemBalancerCoreState;
      const lv = cfg.levers.find((item) => item.id === actionId);
      if (!lv) return [];
      let distBefore = 0;
      let distAfter = 0;
      let breach = false;
      for (const m of cfg.meters) {
        const cur = core.meter_values[m.id] ?? m.start;
        distBefore += distOutside(cur, m.target_min, m.target_max);
        const nxt = clamp(round4(cur + (lv.effects[m.id] || 0) + m.drift), m.min, m.max);
        distAfter += distOutside(nxt, m.target_min, m.target_max);
        if (nxt < m.danger_low || nxt > m.danger_high) {
          breach = true;
        }
      }
      if (lv.is_misconception || breach || distAfter > distBefore + 4) {
        return [`${lv.rule_id}:violate`];
      }
      return [`${lv.rule_id}:follow`];
    }

    if (st.archetype === "flow_router") {
      const cfg = beat.config as FlowRouterBeatConfig;
      const core = st.core as FlowRouterCoreState;
      if (actionId === "pulse") {
        const prop = propagateFlow(cfg, core.node_states);
        if (prop.hit_traps.length > 0) {
          return [`${prop.hit_traps[0]!.trap_rule_id || defaultRule}:violate`];
        }
        const allValid = cfg.required_sinks.every((s) => prop.sink_signals[s] === cfg.target_signal);
        return [allValid ? `${defaultRule}:follow` : `${defaultRule}:violate`];
      }
      if (actionId.startsWith("toggle:")) {
        const nodeId = actionId.slice(7);
        const node = cfg.nodes.find((n) => n.id === nodeId);
        if (!node || !node.state_options || node.state_options.length < 2) return [];
        const before = propagateFlow(cfg, core.node_states);
        const beforeTrapIds = new Set(before.hit_traps.map((e) => e.id));
        const curOpt = core.node_states[nodeId] ?? node.state_options[0]!;
        const idx = node.state_options.indexOf(curOpt);
        const nextStates = {
          ...core.node_states,
          [nodeId]: node.state_options[(idx + 1) % node.state_options.length]!,
        };
        const after = propagateFlow(cfg, nextStates);
        const newTrap = after.hit_traps.find((e) => !beforeTrapIds.has(e.id));
        if (newTrap) {
          return [`${newTrap.trap_rule_id || node.rule_id || defaultRule}:violate`];
        }
        const validBefore = cfg.required_sinks.filter((s) => before.sink_signals[s] === cfg.target_signal).length;
        const validAfter = cfg.required_sinks.filter((s) => after.sink_signals[s] === cfg.target_signal).length;
        if (after.hit_traps.length < before.hit_traps.length || validAfter > validBefore) {
          return [`${node.rule_id || defaultRule}:follow`];
        }
        return [];
      }
      return [];
    }

    if (st.archetype === "conveyor_triage") {
      const cfg = beat.config as ConveyorTriageBeatConfig;
      const core = st.core as ConveyorTriageCoreState;
      if (!actionId.startsWith("route:") || core.cursor >= core.order.length) return [];
      const binId = actionId.slice(6);
      const item = cfg.items[core.order[core.cursor]!];
      if (!item) return [];
      return [binId === item.correct_bin ? `${item.rule_id}:follow` : `${item.rule_id}:violate`];
    }

    if (st.archetype === "spatial_forge") {
      const cfg = beat.config as SpatialForgeBeatConfig;
      const core = st.core as SpatialForgeCoreState;
      if (actionId.startsWith("add:")) {
        const ingId = actionId.slice(4);
        const ing = cfg.ingredients.find((item) => item.id === ingId);
        if (!ing) return [];
        if (ing.is_trap) return [`${ing.rule_id}:violate`];
        const dBefore = forgeL1Distance(cfg, computeForgeProfile(cfg, core.counts));
        const dAfter = forgeL1Distance(
          cfg,
          computeForgeProfile(cfg, { ...core.counts, [ingId]: (core.counts[ingId] || 0) + 1 }),
        );
        return [dAfter < dBefore ? `${ing.rule_id}:follow` : `${ing.rule_id}:violate`];
      }
      if (actionId.startsWith("sub:")) {
        const ingId = actionId.slice(4);
        const ing = cfg.ingredients.find((item) => item.id === ingId);
        if (!ing) return [];
        if (ing.is_trap) return [`${ing.rule_id}:follow`];
        const dBefore = forgeL1Distance(cfg, computeForgeProfile(cfg, core.counts));
        const dAfter = forgeL1Distance(
          cfg,
          computeForgeProfile(cfg, { ...core.counts, [ingId]: Math.max(0, (core.counts[ingId] || 0) - 1) }),
        );
        return dAfter < dBefore ? [`${ing.rule_id}:follow`] : [];
      }
      if (actionId === "forge") {
        const trapIng = cfg.ingredients.find((ing) => ing.is_trap && (core.counts[ing.id] || 0) > 0);
        if (trapIng) return [`${trapIng.rule_id}:violate`];
        const profile = computeForgeProfile(cfg, core.counts);
        const ok = cfg.axes.every(
          (ax) => Math.abs((profile[ax.id] || 0) - (cfg.target_profile[ax.id] || 0)) <= cfg.tolerance + 1e-9,
        );
        return [ok ? `${defaultRule}:follow` : `${defaultRule}:violate`];
      }
      return [];
    }

    const cfg = beat.config as TrajectoryLabBeatConfig;
    const core = st.core as TrajectoryLabCoreState;
    if (actionId === "launch") {
      const ev = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, core.params));
      if (ev.outcome === "hit") return [`${cfg.rule_id}:follow`];
      if (ev.outcome === "hazard") return [`${ev.hazard?.rule_id || cfg.rule_id}:violate`];
      return [`${cfg.rule_id}:violate`];
    }
    if (actionId.startsWith("inc:") || actionId.startsWith("dec:")) {
      const isInc = actionId.startsWith("inc:");
      const cId = actionId.slice(4);
      const ctrl = cfg.controls.find((c) => c.id === cId);
      if (!ctrl) return [];
      const evBefore = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, core.params));
      const curVal = core.params[cId] ?? ctrl.start;
      const nextVal = round4(clamp(curVal + (isInc ? ctrl.step : -ctrl.step), ctrl.min, ctrl.max));
      const evAfter = evaluateTrajectory(
        cfg,
        computeTrajectoryCurve(cfg, { ...core.params, [cId]: nextVal }),
      );
      if (evAfter.outcome === "hazard") {
        return [`${evAfter.hazard?.rule_id || cfg.rule_id}:violate`];
      }
      if (evAfter.minDist < evBefore.minDist - 0.005) {
        return [`${cfg.rule_id}:follow`];
      }
      return [];
    }
    return [];
  };

  const computeProgress = (st: WorldKernelState): number => {
    if (st.status === "won") return 1;
    const totalBeats = Math.max(1, spec.beats.length);
    const beat = currentBeat(st);
    let sub = 0;

    if (st.archetype === "system_balancer") {
      const cfg = beat.config as SystemBalancerBeatConfig;
      const core = st.core as SystemBalancerCoreState;
      sub = core.hold_streak / Math.max(1, cfg.hold_turns);
    } else if (st.archetype === "flow_router") {
      const cfg = beat.config as FlowRouterBeatConfig;
      const core = st.core as FlowRouterCoreState;
      const valid = cfg.required_sinks.filter((s) => core.sink_signals[s] === cfg.target_signal).length;
      sub = (valid / Math.max(1, cfg.required_sinks.length)) * 0.85;
    } else if (st.archetype === "conveyor_triage") {
      const core = st.core as ConveyorTriageCoreState;
      sub = core.sorted_count / Math.max(1, core.order.length);
    } else if (st.archetype === "spatial_forge") {
      const cfg = beat.config as SpatialForgeBeatConfig;
      const core = st.core as SpatialForgeCoreState;
      const profile = computeForgeProfile(cfg, core.counts);
      const l1 = forgeL1Distance(cfg, profile);
      const targetNorm = Math.max(
        1,
        cfg.axes.reduce((sum, ax) => sum + Math.abs(cfg.target_profile[ax.id] || 0), 0),
      );
      sub = Math.max(0, 1 - l1 / targetNorm) * 0.85;
    } else {
      const cfg = beat.config as TrajectoryLabBeatConfig;
      const core = st.core as TrajectoryLabCoreState;
      const ev = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, core.params));
      sub = Math.max(0, 1 - ev.minDist / 0.6) * 0.85;
    }

    return round4(clamp((st.beat_index + clamp(sub, 0, 0.95)) / totalBeats, 0, 1));
  };

  const computePhase = (st: WorldKernelState): string => {
    if (st.status === "won") return "complete";
    if (st.status === "lost") return "failed";
    return currentBeat(st).kind;
  };

  const recordTags = (st: WorldKernelState, tags: string[]) => {
    for (const tag of tags) {
      const sep = tag.lastIndexOf(":");
      if (sep <= 0) continue;
      const ruleId = tag.slice(0, sep);
      const verb = tag.slice(sep + 1);
      if (verb === "violate") {
        st.violated_rules[ruleId] = (st.violated_rules[ruleId] || 0) + 1;
      } else if (verb === "follow") {
        st.followed_rules[ruleId] = (st.followed_rules[ruleId] || 0) + 1;
      }
    }
  };

  const stepAction = (actionId: string): WorldKernelStepResult => {
    const beatBefore = currentState.beat_index;
    const legal = computeLegalActions(currentState);
    if (currentState.status !== "playing" || !legal.some((a) => a.id === actionId)) {
      return {
        applied: false,
        beat_before: beatBefore,
        beat_after: currentState.beat_index,
        beat_won: false,
        status: currentState.status,
        tags: [],
        last_cause: currentState.last_cause,
        cause_rule_id: currentState.cause_rule_id,
        progress: computeProgress(currentState),
        hash: computeStateHash(currentState),
        state: deepClone(currentState),
      };
    }

    const beat = currentBeat(currentState);
    const defaultRule = beat.rules[0] ?? spec.knowledge_rules[0]?.id ?? "K1";
    const tags = computeActionTags(currentState, actionId);
    currentState.last_action_id = actionId;
    currentState.last_action_tags = tags;
    currentState.last_cause = null;
    currentState.cause_rule_id = null;
    currentState.last_beat_won = false;
    recordTags(currentState, tags);

    let beatWon = false;
    let beatLost = false;

    if (currentState.archetype === "system_balancer") {
      const cfg = beat.config as SystemBalancerBeatConfig;
      const core = currentState.core as SystemBalancerCoreState;
      const lv = cfg.levers.find((item) => item.id === actionId)!;

      for (const other of cfg.levers) {
        if ((core.cooldowns[other.id] || 0) > 0) {
          core.cooldowns[other.id] = core.cooldowns[other.id]! - 1;
        }
      }
      if (lv.cooldown && lv.cooldown > 0) {
        core.cooldowns[lv.id] = lv.cooldown;
      }

      let breached = false;
      let allInTarget = true;
      for (const m of cfg.meters) {
        const cur = core.meter_values[m.id] ?? m.start;
        const nxt = clamp(round4(cur + (lv.effects[m.id] || 0) + m.drift), m.min, m.max);
        core.meter_values[m.id] = nxt;
        if (nxt < m.danger_low || nxt > m.danger_high) {
          breached = true;
        }
        if (nxt < m.target_min || nxt > m.target_max) {
          allInTarget = false;
        }
      }

      if (breached) {
        core.stability -= 1;
        currentState.last_cause = lv.cause_on_fail;
        currentState.cause_rule_id = lv.rule_id;
      }
      core.hold_streak = allInTarget ? core.hold_streak + 1 : 0;
      currentState.steps += 1;
      currentState.total_steps += 1;

      if (core.stability <= 0) {
        beatLost = true;
      } else if (core.hold_streak >= cfg.hold_turns) {
        beatWon = true;
      } else if (currentState.steps >= beat.max_steps) {
        beatLost = true;
        if (!currentState.last_cause) {
          currentState.last_cause = "Out of steps before stabilizing";
          currentState.cause_rule_id = defaultRule;
        }
      }
    } else if (currentState.archetype === "flow_router") {
      const cfg = beat.config as FlowRouterBeatConfig;
      const core = currentState.core as FlowRouterCoreState;
      currentState.steps += 1;
      currentState.total_steps += 1;

      if (actionId.startsWith("toggle:")) {
        const nodeId = actionId.slice(7);
        const node = cfg.nodes.find((n) => n.id === nodeId)!;
        const opts = node.state_options!;
        const idx = opts.indexOf(core.node_states[nodeId] ?? opts[0]!);
        core.node_states[nodeId] = opts[(idx + 1) % opts.length]!;
        const prop = propagateFlow(cfg, core.node_states);
        core.energized_nodes = prop.energized_nodes;
        core.sink_signals = prop.sink_signals;
        if (currentState.steps >= beat.max_steps) {
          beatLost = true;
          currentState.last_cause = "Out of steps before routing signal";
          currentState.cause_rule_id = defaultRule;
        }
      } else if (actionId === "pulse") {
        core.pulse_count += 1;
        const prop = propagateFlow(cfg, core.node_states);
        core.energized_nodes = prop.energized_nodes;
        core.sink_signals = prop.sink_signals;
        if (prop.hit_traps.length > 0) {
          core.integrity -= 1;
          currentState.last_cause = prop.hit_traps[0]!.trap_cause || "Signal triggered a trap branch";
          currentState.cause_rule_id = prop.hit_traps[0]!.trap_rule_id || defaultRule;
        } else if (cfg.required_sinks.every((s) => prop.sink_signals[s] === cfg.target_signal)) {
          beatWon = true;
        } else {
          core.integrity -= 1;
          currentState.last_cause = "Signal did not reach all required outputs cleanly";
          currentState.cause_rule_id = defaultRule;
        }
        if (!beatWon && (core.integrity <= 0 || currentState.steps >= beat.max_steps)) {
          beatLost = true;
        }
      }
    } else if (currentState.archetype === "conveyor_triage") {
      const cfg = beat.config as ConveyorTriageBeatConfig;
      const core = currentState.core as ConveyorTriageCoreState;
      const binId = actionId.slice(6);
      const item = cfg.items[core.order[core.cursor]!]!;
      currentState.steps += 1;
      currentState.total_steps += 1;

      if (binId === item.correct_bin) {
        core.sorted_count += 1;
        core.streak += 1;
      } else {
        core.errors += 1;
        core.streak = 0;
        currentState.last_cause = item.trap_cause;
        currentState.cause_rule_id = item.rule_id;
      }
      core.cursor += 1;

      if (core.errors > cfg.max_errors) {
        beatLost = true;
      } else if (core.cursor >= core.order.length) {
        beatWon = true;
      } else if (currentState.steps >= beat.max_steps) {
        beatLost = true;
        if (!currentState.last_cause) {
          currentState.last_cause = "Conveyor run ended before triage completed";
          currentState.cause_rule_id = defaultRule;
        }
      }
    } else if (currentState.archetype === "spatial_forge") {
      const cfg = beat.config as SpatialForgeBeatConfig;
      const core = currentState.core as SpatialForgeCoreState;
      currentState.steps += 1;
      currentState.total_steps += 1;

      if (actionId.startsWith("add:")) {
        const ingId = actionId.slice(4);
        core.counts[ingId] = (core.counts[ingId] || 0) + 1;
        if (currentState.steps >= beat.max_steps) {
          beatLost = true;
          currentState.last_cause = "Out of steps before forging";
          currentState.cause_rule_id = defaultRule;
        }
      } else if (actionId.startsWith("sub:")) {
        const ingId = actionId.slice(4);
        core.counts[ingId] = Math.max(0, (core.counts[ingId] || 0) - 1);
        if (currentState.steps >= beat.max_steps) {
          beatLost = true;
          currentState.last_cause = "Out of steps before forging";
          currentState.cause_rule_id = defaultRule;
        }
      } else if (actionId === "forge") {
        const trapIng = cfg.ingredients.find((ing) => ing.is_trap && (core.counts[ing.id] || 0) > 0);
        if (trapIng) {
          core.attempts_left -= 1;
          currentState.last_cause = trapIng.trap_cause || "Unstable reagent contaminated the synthesis";
          currentState.cause_rule_id = trapIng.rule_id;
        } else {
          const profile = computeForgeProfile(cfg, core.counts);
          const matched = cfg.axes.every(
            (ax) => Math.abs((profile[ax.id] || 0) - (cfg.target_profile[ax.id] || 0)) <= cfg.tolerance + 1e-9,
          );
          if (matched) {
            beatWon = true;
          } else {
            core.attempts_left -= 1;
            currentState.last_cause = "Synthesis ratio out of balance";
            currentState.cause_rule_id = defaultRule;
          }
        }
        if (!beatWon && (core.attempts_left <= 0 || currentState.steps >= beat.max_steps)) {
          beatLost = true;
        }
      }
    } else {
      const cfg = beat.config as TrajectoryLabBeatConfig;
      const core = currentState.core as TrajectoryLabCoreState;
      currentState.steps += 1;
      currentState.total_steps += 1;

      if (actionId.startsWith("inc:") || actionId.startsWith("dec:")) {
        const isInc = actionId.startsWith("inc:");
        const cId = actionId.slice(4);
        const ctrl = cfg.controls.find((c) => c.id === cId)!;
        const curVal = core.params[cId] ?? ctrl.start;
        core.params[cId] = round4(clamp(curVal + (isInc ? ctrl.step : -ctrl.step), ctrl.min, ctrl.max));
        if (currentState.steps >= beat.max_steps) {
          beatLost = true;
          currentState.last_cause = "Out of steps before launching";
          currentState.cause_rule_id = cfg.rule_id;
        }
      } else if (actionId === "launch") {
        const ev = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, core.params));
        if (ev.outcome === "hazard") {
          core.launches_left -= 1;
          core.last_outcome = "hazard";
          currentState.last_cause = ev.hazard?.cause || "Trajectory struck a hazard zone";
          currentState.cause_rule_id = ev.hazard?.rule_id || cfg.rule_id;
        } else if (ev.outcome === "hit") {
          core.last_outcome = "hit";
          beatWon = true;
        } else {
          core.launches_left -= 1;
          core.last_outcome = "miss";
          currentState.last_cause = "Trajectory missed target zone";
          currentState.cause_rule_id = cfg.rule_id;
        }
        if (!beatWon && (core.launches_left <= 0 || currentState.steps >= beat.max_steps)) {
          beatLost = true;
        }
      }
    }

    if (beatWon) {
      currentState.last_beat_won = true;
      if (currentState.beat_index + 1 < spec.beats.length) {
        currentState.beat_index += 1;
        currentState.steps = 0;
        const nextBeat = spec.beats[currentState.beat_index]!;
        const initialized = initBeatCore(spec.archetype, nextBeat, currentState.rng);
        currentState.core = initialized.core;
        currentState.rng = initialized.rng;
        currentState.status = "playing";
      } else {
        currentState.status = "won";
      }
    } else if (beatLost) {
      currentState.status = "lost";
    }

    const result: WorldKernelStepResult = {
      applied: true,
      beat_before: beatBefore,
      beat_after: currentState.beat_index,
      beat_won: beatWon,
      status: currentState.status,
      tags,
      last_cause: currentState.last_cause,
      cause_rule_id: currentState.cause_rule_id,
      progress: computeProgress(currentState),
      hash: computeStateHash(currentState),
      state: deepClone(currentState),
    };
    emit("step");
    return result;
  };

  const withoutNotifications = <T,>(fn: () => T): T => {
    suppressNotifications += 1;
    try {
      return fn();
    } finally {
      suppressNotifications -= 1;
    }
  };

  const snapshot = (): string => JSON.stringify(currentState);

  const restore = (snap: string): WorldKernelState => {
    currentState = JSON.parse(snap) as WorldKernelState;
    emit("restore");
    return deepClone(currentState);
  };

  const preview = (actionId: string): WorldActionPreview | null => {
    if (currentState.status !== "playing") return null;
    const legal = computeLegalActions(currentState);
    if (!legal.some((a) => a.id === actionId)) return null;

    const beforeState = deepClone(currentState);
    const beat = currentBeat(beforeState);
    const snap = snapshot();

    return withoutNotifications(() => {
      try {
        const res = stepAction(actionId);
        const afterState = res.state;
        const deltas: WorldPreviewDelta[] = [];
        let curve_points: Array<{ x: number; y: number }> | undefined;
        let active_edges: string[] | undefined;
        let trap_edges: string[] | undefined;

        if (beforeState.archetype === "system_balancer") {
          const cfg = beat.config as SystemBalancerBeatConfig;
          const coreBefore = beforeState.core as SystemBalancerCoreState;
          const coreAfter = (res.beat_won && afterState.beat_index !== beforeState.beat_index
            ? null
            : (afterState.core as SystemBalancerCoreState));
          const lv = cfg.levers.find((item) => item.id === actionId)!;
          for (const m of cfg.meters) {
            const v0 = coreBefore.meter_values[m.id] ?? m.start;
            const v1 = coreAfter
              ? (coreAfter.meter_values[m.id] ?? v0)
              : clamp(round4(v0 + (lv.effects[m.id] || 0) + m.drift), m.min, m.max);
            const delta = round4(v1 - v0);
            const danger = v1 < m.danger_low || v1 > m.danger_high;
            const inTarget = v1 >= m.target_min && v1 <= m.target_max;
            deltas.push({
              key: m.id,
              label: m.label,
              delta,
              value: v1,
              tone: danger ? "bad" : inTarget ? "good" : "neutral",
              detail: danger ? "DANGER" : inTarget ? "TARGET" : undefined,
            });
          }
        } else if (beforeState.archetype === "flow_router") {
          const cfg = beat.config as FlowRouterBeatConfig;
          const coreBefore = beforeState.core as FlowRouterCoreState;
          const nextStates =
            actionId.startsWith("toggle:") && afterState.beat_index === beforeState.beat_index
              ? (afterState.core as FlowRouterCoreState).node_states
              : coreBefore.node_states;
          const prop = propagateFlow(cfg, nextStates);
          active_edges = prop.active_edges;
          trap_edges = prop.hit_traps.map((e) => e.id);
          for (const sinkId of cfg.required_sinks) {
            const sig = prop.sink_signals[sinkId] ?? "none";
            deltas.push({
              key: sinkId,
              label: cfg.nodes.find((n) => n.id === sinkId)?.label ?? sinkId,
              value: sig,
              tone:
                prop.hit_traps.length > 0
                  ? "bad"
                  : sig === cfg.target_signal
                    ? "good"
                    : "neutral",
            });
          }
        } else if (beforeState.archetype === "conveyor_triage") {
          const cfg = beat.config as ConveyorTriageBeatConfig;
          const binId = actionId.slice(6);
          const bin = cfg.bins.find((b) => b.id === binId);
          deltas.push({
            key: binId,
            label: bin?.label ?? binId,
            value: "route",
            tone: "neutral",
          });
        } else if (beforeState.archetype === "spatial_forge") {
          const cfg = beat.config as SpatialForgeBeatConfig;
          const coreBefore = beforeState.core as SpatialForgeCoreState;
          const profBefore = computeForgeProfile(cfg, coreBefore.counts);
          const nextCounts =
            afterState.beat_index === beforeState.beat_index
              ? (afterState.core as SpatialForgeCoreState).counts
              : coreBefore.counts;
          const profAfter = computeForgeProfile(cfg, nextCounts);
          for (const ax of cfg.axes) {
            const v0 = profBefore[ax.id] || 0;
            const v1 = profAfter[ax.id] || 0;
            const target = cfg.target_profile[ax.id] || 0;
            const delta = round4(v1 - v0);
            const matched = Math.abs(v1 - target) <= cfg.tolerance + 1e-9;
            deltas.push({
              key: ax.id,
              label: ax.label,
              delta,
              value: v1,
              tone: matched ? "good" : Math.abs(v1 - target) < Math.abs(v0 - target) ? "good" : "neutral",
            });
          }
        } else {
          const cfg = beat.config as TrajectoryLabBeatConfig;
          const coreBefore = beforeState.core as TrajectoryLabCoreState;
          const nextParams =
            afterState.beat_index === beforeState.beat_index
              ? (afterState.core as TrajectoryLabCoreState).params
              : coreBefore.params;
          curve_points = computeTrajectoryCurve(cfg, nextParams);
          const ev = evaluateTrajectory(cfg, curve_points);
          deltas.push({
            key: "trajectory",
            label: cfg.curve_mode,
            value: ev.outcome,
            tone: ev.outcome === "hit" ? "good" : ev.outcome === "hazard" ? "bad" : "neutral",
          });
        }

        return {
          action_id: actionId,
          tags: res.tags,
          status_after: res.status,
          beat_won: res.beat_won,
          beat_lost: res.status === "lost",
          deltas,
          cause_preview: res.last_cause,
          state_after: afterState,
          curve_points,
          active_edges,
          trap_edges,
        };
      } finally {
        restore(snap);
      }
    });
  };

  const observeText = (): string => {
    const st = currentState;
    const beat = currentBeat(st);
    const prefix = `Beat ${st.beat_index + 1}/${spec.beats.length} (${beat.kind}) ${st.status} | steps=${st.steps}/${beat.max_steps}`;
    if (st.archetype === "system_balancer") {
      const cfg = beat.config as SystemBalancerBeatConfig;
      const core = st.core as SystemBalancerCoreState;
      const meters = cfg.meters.map((m) => `${m.label}=${core.meter_values[m.id] ?? m.start}${m.unit}`).join(", ");
      return `${prefix} | stability=${core.stability}/3 | hold=${core.hold_streak}/${cfg.hold_turns} | ${meters}`;
    }
    if (st.archetype === "flow_router") {
      const cfg = beat.config as FlowRouterBeatConfig;
      const core = st.core as FlowRouterCoreState;
      const sinks = cfg.required_sinks.map((s) => `${s}:${core.sink_signals[s] ?? "none"}`).join(", ");
      return `${prefix} | integrity=${core.integrity}/3 | sinks=[${sinks}]`;
    }
    if (st.archetype === "conveyor_triage") {
      const cfg = beat.config as ConveyorTriageBeatConfig;
      const core = st.core as ConveyorTriageCoreState;
      const curItem = core.cursor < core.order.length ? cfg.items[core.order[core.cursor]!] : null;
      return `${prefix} | sorted=${core.sorted_count}/${core.order.length} | errors=${core.errors}/${cfg.max_errors} | item=${curItem ? curItem.label : "done"}`;
    }
    if (st.archetype === "spatial_forge") {
      const cfg = beat.config as SpatialForgeBeatConfig;
      const core = st.core as SpatialForgeCoreState;
      const profile = computeForgeProfile(cfg, core.counts);
      const axes = cfg.axes.map((ax) => `${ax.label}=${profile[ax.id] ?? 0}/${cfg.target_profile[ax.id] ?? 0}`).join(", ");
      return `${prefix} | attempts=${core.attempts_left}/3 | ${axes}`;
    }
    const cfg = beat.config as TrajectoryLabBeatConfig;
    const core = st.core as TrajectoryLabCoreState;
    const ctrlSummary = cfg.controls.map((c) => `${c.label}=${core.params[c.id] ?? c.start}${c.unit}`).join(", ");
    return `${prefix} | launches=${core.launches_left}/${cfg.max_launches} | ${ctrlSummary}`;
  };

  return {
    reset(seed?: number): WorldKernelState {
      currentState = buildInitialState(seed !== undefined ? seed : spec.seed);
      emit("reset");
      return deepClone(currentState);
    },
    state(): WorldKernelState {
      return deepClone(currentState);
    },
    status(): WorldStatus {
      return currentState.status;
    },
    legalActions(): WorldAction[] {
      return computeLegalActions(currentState);
    },
    step(actionId: string): WorldKernelStepResult {
      return stepAction(actionId);
    },
    progress(): number {
      return computeProgress(currentState);
    },
    phase(): string {
      return computePhase(currentState);
    },
    snapshot,
    restore,
    withoutNotifications,
    actionTags(actionId: string): string[] {
      return computeActionTags(currentState, actionId);
    },
    preview,
    stateHash(): string {
      return computeStateHash(currentState);
    },
    observeText,
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

/**
 * Self-contained ES2020 JavaScript source injected inside the sandboxed
 * `<iframe sandbox="allow-scripts">` to expose `window.__GA__` with exact
 * Mulberry32 + FNV-1a + 5-archetype parity with both TypeScript and Python.
 */
export const GA_KERNEL_JS_SOURCE = String.raw`
(function (global) {
  "use strict";

  function mulberry32Step(a) {
    var nextA = (a + 0x6d2b79f5) >>> 0;
    var t = Math.imul(nextA ^ (nextA >>> 15), 1 | nextA) >>> 0;
    var added = (t + (Math.imul(t ^ (t >>> 7), 61 | t) >>> 0)) >>> 0;
    t = (added ^ t) >>> 0;
    var out = ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    return [nextA, out];
  }

  function round4(v) {
    if (!Number.isFinite(v)) return 0;
    var r = Math.floor(v * 10000 + 0.5) / 10000;
    return Object.is(r, -0) || r === 0 ? 0 : r;
  }

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function distOutside(v, lo, hi) {
    if (v < lo) return lo - v;
    if (v > hi) return v - hi;
    return 0;
  }

  function canonicalJson(value) {
    if (value === null || value === undefined) return "null";
    if (typeof value === "boolean") return value ? "true" : "false";
    if (typeof value === "number") {
      if (Number.isInteger(value)) return JSON.stringify(Object.is(value, -0) ? 0 : value);
      return JSON.stringify(round4(value));
    }
    if (typeof value === "string") return JSON.stringify(value);
    if (Array.isArray(value)) {
      var arrParts = [];
      for (var i = 0; i < value.length; i += 1) arrParts.push(canonicalJson(value[i]));
      return "[" + arrParts.join(",") + "]";
    }
    var keys = Object.keys(value).filter(function (k) { return value[k] !== undefined; }).sort();
    var objParts = [];
    for (var j = 0; j < keys.length; j += 1) {
      var key = keys[j];
      objParts.push(JSON.stringify(key) + ":" + canonicalJson(value[key]));
    }
    return "{" + objParts.join(",") + "}";
  }

  function utf8Bytes(str) {
    if (typeof TextEncoder !== "undefined") {
      return Array.from(new TextEncoder().encode(str));
    }
    var bytes = [];
    for (var i = 0; i < str.length; i += 1) {
      var code = str.charCodeAt(i);
      if (code >= 0xd800 && code <= 0xdbff && i + 1 < str.length) {
        var next = str.charCodeAt(i + 1);
        if (next >= 0xdc00 && next <= 0xdfff) {
          code = ((code - 0xd800) << 10) + (next - 0xdc00) + 0x10000;
          i += 1;
        }
      }
      if (code < 0x80) bytes.push(code);
      else if (code < 0x800) bytes.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
      else if (code < 0x10000) bytes.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
      else bytes.push(0xf0 | (code >> 18), 0x80 | ((code >> 12) & 0x3f), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
    }
    return bytes;
  }

  function fnv1a32Hex(str) {
    var bytes = utf8Bytes(str);
    var h = 0x811c9dc5 >>> 0;
    for (var i = 0; i < bytes.length; i += 1) {
      h = Math.imul((h ^ bytes[i]) >>> 0, 0x01000193) >>> 0;
    }
    return h.toString(16).padStart(8, "0");
  }

  function computeStateHash(state) {
    return fnv1a32Hex(canonicalJson({
      archetype: state.archetype,
      beat_index: state.beat_index,
      status: state.status,
      steps: state.steps,
      rng: state.rng >>> 0,
      core: state.core
    }));
  }

  function deepClone(v) {
    return JSON.parse(JSON.stringify(v));
  }

  function propagateFlow(config, nodeStates) {
    var nodeById = {};
    var queue = [];
    for (var i = 0; i < config.nodes.length; i += 1) {
      var n = config.nodes[i];
      nodeById[n.id] = n;
      if (n.kind === "source") queue.push({ id: n.id, signal: "raw" });
    }
    var visited = {};
    var energizedMap = {};
    var sinkSignals = {};
    var hitTraps = [];
    var trapSeen = {};
    var activeEdges = [];
    var activeSeen = {};
    var head = 0;
    while (head < queue.length) {
      var cur = queue[head++];
      var vKey = cur.id + "\0" + cur.signal;
      if (visited[vKey]) continue;
      visited[vKey] = true;
      energizedMap[cur.id] = true;
      var node = nodeById[cur.id];
      if (node && node.kind === "sink") sinkSignals[cur.id] = cur.signal;
      for (var eIdx = 0; eIdx < config.edges.length; eIdx += 1) {
        var edge = config.edges[eIdx];
        if (edge.from !== cur.id) continue;
        if (edge.active_when_state && nodeStates[cur.id] !== edge.active_when_state) continue;
        if (!activeSeen[edge.id]) {
          activeSeen[edge.id] = true;
          activeEdges.push(edge.id);
        }
        if (edge.is_trap && !trapSeen[edge.id]) {
          trapSeen[edge.id] = true;
          hitTraps.push(edge);
        }
        var nextSig = edge.signal_transform || cur.signal;
        var nextKey = edge.to + "\0" + nextSig;
        if (!visited[nextKey]) queue.push({ id: edge.to, signal: nextSig });
      }
    }
    return {
      energized_nodes: Object.keys(energizedMap).sort(),
      sink_signals: sinkSignals,
      hit_traps: hitTraps,
      active_edges: activeEdges
    };
  }

  function computeForgeProfile(config, counts) {
    var profile = {};
    for (var i = 0; i < config.axes.length; i += 1) {
      var ax = config.axes[i];
      var total = 0;
      for (var j = 0; j < config.ingredients.length; j += 1) {
        var ing = config.ingredients[j];
        total += (counts[ing.id] || 0) * ((ing.vector && ing.vector[ax.id]) || 0);
      }
      profile[ax.id] = round4(total);
    }
    return profile;
  }

  function forgeL1Distance(config, profile) {
    var dist = 0;
    for (var i = 0; i < config.axes.length; i += 1) {
      var ax = config.axes[i];
      dist += Math.abs((profile[ax.id] || 0) - (config.target_profile[ax.id] || 0));
    }
    return round4(dist);
  }

  function computeTrajectoryCurve(config, params) {
    var c0 = config.controls[0];
    var c1 = config.controls[1];
    var p0 = params[c0.id] !== undefined ? params[c0.id] : c0.start;
    var p1 = params[c1.id] !== undefined ? params[c1.id] : c1.start;
    var span0 = c0.max - c0.min;
    var span1 = c1.max - c1.min;
    var u0 = span0 !== 0 ? (p0 - c0.min) / span0 : 0;
    var u1 = span1 !== 0 ? (p1 - c1.min) / span1 : 0;
    var points = [];
    for (var i = 0; i <= 24; i += 1) {
      var t = i / 24;
      var x = 0.08 + 0.84 * t;
      var y = 0.5;
      if (config.curve_mode === "parabola") {
        y = 0.85 - (1.25 * (0.3 + 0.7 * u0) * t - 1.15 * (0.35 + 0.85 * u1) * t * t);
      } else if (config.curve_mode === "wave") {
        var amp = 0.08 + 0.28 * u0;
        var freq = 1.0 + 3.0 * u1;
        y = 0.5 - amp * Math.sin(2 * Math.PI * freq * t);
      } else if (config.curve_mode === "decay") {
        var startH = 0.18 + 0.62 * u0;
        var rate = 0.5 + 4.5 * u1;
        y = 0.88 - startH * Math.exp(-rate * t);
      } else {
        var angle = -Math.PI / 2 + 2 * Math.PI * t * (0.55 + 0.45 * u1);
        var rx = 0.16 + 0.26 * u0;
        var ry = 0.14 + 0.24 * (1 - 0.5 * u1);
        x = 0.5 + rx * Math.cos(angle);
        y = 0.5 + ry * Math.sin(angle);
      }
      points.push({ x: round4(x), y: round4(y) });
    }
    return points;
  }

  function evaluateTrajectory(config, points) {
    var minDist = Infinity;
    var tz = config.target_zone;
    for (var m = 0; m < points.length; m += 1) {
      var mpt = points[m];
      var dMin = Math.hypot(mpt.x - tz.x, mpt.y - tz.y);
      if (dMin < minDist) minDist = dMin;
    }
    for (var i = 0; i < points.length; i += 1) {
      var pt = points[i];
      for (var hIdx = 0; hIdx < config.hazards.length; hIdx += 1) {
        var h = config.hazards[hIdx];
        if (Math.hypot(pt.x - h.x, pt.y - h.y) <= h.radius) {
          return { outcome: "hazard", hazard: h, hitIndex: i, minDist: minDist };
        }
      }
      if (Math.hypot(pt.x - tz.x, pt.y - tz.y) <= tz.radius) {
        return { outcome: "hit", hazard: null, hitIndex: i, minDist: minDist };
      }
    }
    return { outcome: "miss", hazard: null, hitIndex: -1, minDist: minDist };
  }

  function initBeatCore(archetype, beat, rngIn) {
    var rng = rngIn >>> 0;
    var cfg = beat.config;
    if (archetype === "system_balancer") {
      var meter_values = {};
      for (var i = 0; i < cfg.meters.length; i += 1) meter_values[cfg.meters[i].id] = round4(cfg.meters[i].start);
      var cooldowns = {};
      for (var j = 0; j < cfg.levers.length; j += 1) cooldowns[cfg.levers[j].id] = 0;
      return { core: { meter_values: meter_values, hold_streak: 0, cooldowns: cooldowns, stability: 3 }, rng: rng };
    }
    if (archetype === "flow_router") {
      var node_states = {};
      for (var k = 0; k < cfg.nodes.length; k += 1) {
        var n = cfg.nodes[k];
        if (n.state_options && n.state_options.length > 0) {
          node_states[n.id] = (n.initial_state && n.state_options.indexOf(n.initial_state) >= 0)
            ? n.initial_state
            : n.state_options[0];
        }
      }
      var prop = propagateFlow(cfg, node_states);
      return {
        core: {
          node_states: node_states,
          energized_nodes: prop.energized_nodes,
          sink_signals: prop.sink_signals,
          integrity: 3,
          pulse_count: 0
        },
        rng: rng
      };
    }
    if (archetype === "conveyor_triage") {
      var count = cfg.items.length;
      var order = [];
      for (var idx = 0; idx < count; idx += 1) order.push(idx);
      if (beat.kind !== "teach") {
        for (var p = count - 1; p > 0; p -= 1) {
          var step = mulberry32Step(rng);
          rng = step[0];
          var swapIdx = Math.floor(step[1] * (p + 1));
          var tmp = order[p];
          order[p] = order[swapIdx];
          order[swapIdx] = tmp;
        }
      }
      return { core: { order: order, cursor: 0, sorted_count: 0, errors: 0, streak: 0 }, rng: rng };
    }
    if (archetype === "spatial_forge") {
      var counts = {};
      for (var f = 0; f < cfg.ingredients.length; f += 1) counts[cfg.ingredients[f].id] = 0;
      return { core: { counts: counts, attempts_left: 3 }, rng: rng };
    }
    var params = {};
    for (var c = 0; c < cfg.controls.length; c += 1) params[cfg.controls[c].id] = round4(cfg.controls[c].start);
    return { core: { params: params, launches_left: cfg.max_launches, last_outcome: "none" }, rng: rng };
  }

  function createPlayableWorldKernel(spec) {
    var listeners = [];
    var suppressNotifications = 0;

    function buildInitialState(seed) {
      var cleanSeed = seed >>> 0;
      var init = initBeatCore(spec.archetype, spec.beats[0], cleanSeed);
      return {
        archetype: spec.archetype,
        seed: cleanSeed,
        rng: init.rng,
        beat_index: 0,
        status: "playing",
        steps: 0,
        total_steps: 0,
        last_cause: null,
        cause_rule_id: null,
        last_action_id: null,
        last_action_tags: [],
        last_beat_won: false,
        violated_rules: {},
        followed_rules: {},
        core: init.core
      };
    }

    var currentState = buildInitialState(spec.seed);

    function emit(type) {
      if (suppressNotifications > 0) return;
      var cloned = deepClone(currentState);
      for (var i = 0; i < listeners.length; i += 1) listeners[i]({ type: type, state: cloned });
    }

    function currentBeat(st) {
      return spec.beats[Math.min(st.beat_index, spec.beats.length - 1)];
    }

    function computeLegalActions(st) {
      if (st.status !== "playing") return [];
      var beat = currentBeat(st);
      var cfg = beat.config;
      var core = st.core;
      var actions = [];
      if (st.archetype === "system_balancer") {
        for (var i = 0; i < cfg.levers.length; i += 1) {
          var lv = cfg.levers[i];
          if ((core.cooldowns[lv.id] || 0) === 0) {
            actions.push({ id: lv.id, type: "lever_" + lv.id, label: lv.label, target_id: lv.id });
          }
        }
        return actions;
      }
      if (st.archetype === "flow_router") {
        var sourceId = cfg.nodes[0] ? cfg.nodes[0].id : "source";
        for (var j = 0; j < cfg.nodes.length; j += 1) {
          var node = cfg.nodes[j];
          if (node.kind === "source") sourceId = node.id;
          if (node.state_options && node.state_options.length >= 2) {
            actions.push({ id: "toggle:" + node.id, type: "toggle_" + node.id, label: node.label, target_id: node.id });
          }
        }
        actions.push({ id: "pulse", type: "pulse", label: "Pulse", target_id: sourceId });
        return actions;
      }
      if (st.archetype === "conveyor_triage") {
        if (core.cursor >= core.order.length) return [];
        for (var b = 0; b < cfg.bins.length; b += 1) {
          var bin = cfg.bins[b];
          actions.push({ id: "route:" + bin.id, type: "route_" + bin.id, label: bin.label, target_id: bin.id });
        }
        return actions;
      }
      if (st.archetype === "spatial_forge") {
        var totalSlots = 0;
        var keys = Object.keys(core.counts);
        for (var s = 0; s < keys.length; s += 1) totalSlots += core.counts[keys[s]] || 0;
        for (var g = 0; g < cfg.ingredients.length; g += 1) {
          var ing = cfg.ingredients[g];
          var qty = core.counts[ing.id] || 0;
          if (qty < ing.max_qty && totalSlots < cfg.max_slots) {
            actions.push({ id: "add:" + ing.id, type: "add_" + ing.id, label: "+ " + ing.label, target_id: ing.id });
          }
          if (qty > 0) {
            actions.push({ id: "sub:" + ing.id, type: "sub_" + ing.id, label: "- " + ing.label, target_id: ing.id });
          }
        }
        if (totalSlots > 0) actions.push({ id: "forge", type: "forge", label: "Forge", target_id: "anvil" });
        return actions;
      }
      for (var c = 0; c < cfg.controls.length; c += 1) {
        var ctrl = cfg.controls[c];
        var val = core.params[ctrl.id] !== undefined ? core.params[ctrl.id] : ctrl.start;
        if (val + ctrl.step <= ctrl.max + 1e-6) {
          actions.push({ id: "inc:" + ctrl.id, type: "inc_" + ctrl.id, label: ctrl.label + " +", target_id: ctrl.id });
        }
        if (val - ctrl.step >= ctrl.min - 1e-6) {
          actions.push({ id: "dec:" + ctrl.id, type: "dec_" + ctrl.id, label: ctrl.label + " -", target_id: ctrl.id });
        }
      }
      actions.push({ id: "launch", type: "launch", label: "Launch", target_id: "launcher" });
      return actions;
    }

    function computeActionTags(st, actionId) {
      if (st.status !== "playing") return [];
      var beat = currentBeat(st);
      var cfg = beat.config;
      var core = st.core;
      var defaultRule = (beat.rules && beat.rules[0]) || (spec.knowledge_rules[0] && spec.knowledge_rules[0].id) || "K1";
      if (st.archetype === "system_balancer") {
        var lv = cfg.levers.find(function (x) { return x.id === actionId; });
        if (!lv) return [];
        var distBefore = 0;
        var distAfter = 0;
        var breach = false;
        for (var i = 0; i < cfg.meters.length; i += 1) {
          var m = cfg.meters[i];
          var cur = core.meter_values[m.id] !== undefined ? core.meter_values[m.id] : m.start;
          distBefore += distOutside(cur, m.target_min, m.target_max);
          var nxt = clamp(round4(cur + (lv.effects[m.id] || 0) + m.drift), m.min, m.max);
          distAfter += distOutside(nxt, m.target_min, m.target_max);
          if (nxt < m.danger_low || nxt > m.danger_high) breach = true;
        }
        return [lv.rule_id + (lv.is_misconception || breach || distAfter > distBefore + 4 ? ":violate" : ":follow")];
      }
      if (st.archetype === "flow_router") {
        if (actionId === "pulse") {
          var prop = propagateFlow(cfg, core.node_states);
          if (prop.hit_traps.length > 0) return [(prop.hit_traps[0].trap_rule_id || defaultRule) + ":violate"];
          var allOk = cfg.required_sinks.every(function (s) { return prop.sink_signals[s] === cfg.target_signal; });
          return [defaultRule + (allOk ? ":follow" : ":violate")];
        }
        if (actionId.indexOf("toggle:") === 0) {
          var nodeId = actionId.slice(7);
          var node = cfg.nodes.find(function (n) { return n.id === nodeId; });
          if (!node || !node.state_options || node.state_options.length < 2) return [];
          var before = propagateFlow(cfg, core.node_states);
          var beforeTrapIds = {};
          for (var t = 0; t < before.hit_traps.length; t += 1) beforeTrapIds[before.hit_traps[t].id] = true;
          var curOpt = core.node_states[nodeId] !== undefined ? core.node_states[nodeId] : node.state_options[0];
          var nextStates = Object.assign({}, core.node_states);
          nextStates[nodeId] = node.state_options[(node.state_options.indexOf(curOpt) + 1) % node.state_options.length];
          var after = propagateFlow(cfg, nextStates);
          for (var u = 0; u < after.hit_traps.length; u += 1) {
            if (!beforeTrapIds[after.hit_traps[u].id]) {
              return [(after.hit_traps[u].trap_rule_id || node.rule_id || defaultRule) + ":violate"];
            }
          }
          var vBefore = cfg.required_sinks.filter(function (s) { return before.sink_signals[s] === cfg.target_signal; }).length;
          var vAfter = cfg.required_sinks.filter(function (s) { return after.sink_signals[s] === cfg.target_signal; }).length;
          if (after.hit_traps.length < before.hit_traps.length || vAfter > vBefore) {
            return [(node.rule_id || defaultRule) + ":follow"];
          }
          return [];
        }
        return [];
      }
      if (st.archetype === "conveyor_triage") {
        if (actionId.indexOf("route:") !== 0 || core.cursor >= core.order.length) return [];
        var binId = actionId.slice(6);
        var item = cfg.items[core.order[core.cursor]];
        if (!item) return [];
        return [item.rule_id + (binId === item.correct_bin ? ":follow" : ":violate")];
      }
      if (st.archetype === "spatial_forge") {
        if (actionId.indexOf("add:") === 0) {
          var addId = actionId.slice(4);
          var addIng = cfg.ingredients.find(function (x) { return x.id === addId; });
          if (!addIng) return [];
          if (addIng.is_trap) return [addIng.rule_id + ":violate"];
          var nextAdd = Object.assign({}, core.counts);
          nextAdd[addId] = (nextAdd[addId] || 0) + 1;
          var dB = forgeL1Distance(cfg, computeForgeProfile(cfg, core.counts));
          var dA = forgeL1Distance(cfg, computeForgeProfile(cfg, nextAdd));
          return [addIng.rule_id + (dA < dB ? ":follow" : ":violate")];
        }
        if (actionId.indexOf("sub:") === 0) {
          var subId = actionId.slice(4);
          var subIng = cfg.ingredients.find(function (x) { return x.id === subId; });
          if (!subIng) return [];
          if (subIng.is_trap) return [subIng.rule_id + ":follow"];
          var nextSub = Object.assign({}, core.counts);
          nextSub[subId] = Math.max(0, (nextSub[subId] || 0) - 1);
          var dB2 = forgeL1Distance(cfg, computeForgeProfile(cfg, core.counts));
          var dA2 = forgeL1Distance(cfg, computeForgeProfile(cfg, nextSub));
          return dA2 < dB2 ? [subIng.rule_id + ":follow"] : [];
        }
        if (actionId === "forge") {
          var trapIng = cfg.ingredients.find(function (x) { return x.is_trap && (core.counts[x.id] || 0) > 0; });
          if (trapIng) return [trapIng.rule_id + ":violate"];
          var prof = computeForgeProfile(cfg, core.counts);
          var ok = cfg.axes.every(function (ax) {
            return Math.abs((prof[ax.id] || 0) - (cfg.target_profile[ax.id] || 0)) <= cfg.tolerance + 1e-9;
          });
          return [defaultRule + (ok ? ":follow" : ":violate")];
        }
        return [];
      }
      if (actionId === "launch") {
        var ev = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, core.params));
        if (ev.outcome === "hit") return [cfg.rule_id + ":follow"];
        if (ev.outcome === "hazard") return [(ev.hazard.rule_id || cfg.rule_id) + ":violate"];
        return [cfg.rule_id + ":violate"];
      }
      if (actionId.indexOf("inc:") === 0 || actionId.indexOf("dec:") === 0) {
        var isInc = actionId.indexOf("inc:") === 0;
        var cId = actionId.slice(4);
        var ctrl = cfg.controls.find(function (c) { return c.id === cId; });
        if (!ctrl) return [];
        var evBefore = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, core.params));
        var curV = core.params[cId] !== undefined ? core.params[cId] : ctrl.start;
        var nextParams = Object.assign({}, core.params);
        nextParams[cId] = round4(clamp(curV + (isInc ? ctrl.step : -ctrl.step), ctrl.min, ctrl.max));
        var evAfter = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, nextParams));
        if (evAfter.outcome === "hazard") return [(evAfter.hazard.rule_id || cfg.rule_id) + ":violate"];
        if (evAfter.minDist < evBefore.minDist - 0.005) return [cfg.rule_id + ":follow"];
        return [];
      }
      return [];
    }

    function computeProgress(st) {
      if (st.status === "won") return 1;
      var totalBeats = Math.max(1, spec.beats.length);
      var beat = currentBeat(st);
      var cfg = beat.config;
      var core = st.core;
      var sub = 0;
      if (st.archetype === "system_balancer") {
        sub = core.hold_streak / Math.max(1, cfg.hold_turns);
      } else if (st.archetype === "flow_router") {
        var valid = cfg.required_sinks.filter(function (s) { return core.sink_signals[s] === cfg.target_signal; }).length;
        sub = (valid / Math.max(1, cfg.required_sinks.length)) * 0.85;
      } else if (st.archetype === "conveyor_triage") {
        sub = core.sorted_count / Math.max(1, core.order.length);
      } else if (st.archetype === "spatial_forge") {
        var prof = computeForgeProfile(cfg, core.counts);
        var l1 = forgeL1Distance(cfg, prof);
        var targetNorm = Math.max(1, cfg.axes.reduce(function (s, ax) { return s + Math.abs(cfg.target_profile[ax.id] || 0); }, 0));
        sub = Math.max(0, 1 - l1 / targetNorm) * 0.85;
      } else {
        var ev = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, core.params));
        sub = Math.max(0, 1 - ev.minDist / 0.6) * 0.85;
      }
      return round4(clamp((st.beat_index + clamp(sub, 0, 0.95)) / totalBeats, 0, 1));
    }

    function computePhase(st) {
      if (st.status === "won") return "complete";
      if (st.status === "lost") return "failed";
      return currentBeat(st).kind;
    }

    function stepAction(actionId) {
      var beatBefore = currentState.beat_index;
      var legal = computeLegalActions(currentState);
      if (currentState.status !== "playing" || !legal.some(function (a) { return a.id === actionId; })) {
        return {
          applied: false,
          beat_before: beatBefore,
          beat_after: currentState.beat_index,
          beat_won: false,
          status: currentState.status,
          tags: [],
          last_cause: currentState.last_cause,
          cause_rule_id: currentState.cause_rule_id,
          progress: computeProgress(currentState),
          hash: computeStateHash(currentState),
          state: deepClone(currentState)
        };
      }
      var beat = currentBeat(currentState);
      var cfg = beat.config;
      var core = currentState.core;
      var defaultRule = (beat.rules && beat.rules[0]) || (spec.knowledge_rules[0] && spec.knowledge_rules[0].id) || "K1";
      var tags = computeActionTags(currentState, actionId);
      currentState.last_action_id = actionId;
      currentState.last_action_tags = tags;
      currentState.last_cause = null;
      currentState.cause_rule_id = null;
      currentState.last_beat_won = false;
      for (var t = 0; t < tags.length; t += 1) {
        var sep = tags[t].lastIndexOf(":");
        if (sep > 0) {
          var rId = tags[t].slice(0, sep);
          var verb = tags[t].slice(sep + 1);
          if (verb === "violate") currentState.violated_rules[rId] = (currentState.violated_rules[rId] || 0) + 1;
          else if (verb === "follow") currentState.followed_rules[rId] = (currentState.followed_rules[rId] || 0) + 1;
        }
      }

      var beatWon = false;
      var beatLost = false;
      if (currentState.archetype === "system_balancer") {
        var lv = cfg.levers.find(function (x) { return x.id === actionId; });
        for (var i = 0; i < cfg.levers.length; i += 1) {
          var oId = cfg.levers[i].id;
          if ((core.cooldowns[oId] || 0) > 0) core.cooldowns[oId] -= 1;
        }
        if (lv.cooldown && lv.cooldown > 0) core.cooldowns[lv.id] = lv.cooldown;
        var breached = false;
        var allIn = true;
        for (var mIdx = 0; mIdx < cfg.meters.length; mIdx += 1) {
          var m = cfg.meters[mIdx];
          var cur = core.meter_values[m.id] !== undefined ? core.meter_values[m.id] : m.start;
          var nxt = clamp(round4(cur + (lv.effects[m.id] || 0) + m.drift), m.min, m.max);
          core.meter_values[m.id] = nxt;
          if (nxt < m.danger_low || nxt > m.danger_high) breached = true;
          if (nxt < m.target_min || nxt > m.target_max) allIn = false;
        }
        if (breached) {
          core.stability -= 1;
          currentState.last_cause = lv.cause_on_fail;
          currentState.cause_rule_id = lv.rule_id;
        }
        core.hold_streak = allIn ? core.hold_streak + 1 : 0;
        currentState.steps += 1;
        currentState.total_steps += 1;
        if (core.stability <= 0) beatLost = true;
        else if (core.hold_streak >= cfg.hold_turns) beatWon = true;
        else if (currentState.steps >= beat.max_steps) {
          beatLost = true;
          if (!currentState.last_cause) {
            currentState.last_cause = "Out of steps before stabilizing";
            currentState.cause_rule_id = defaultRule;
          }
        }
      } else if (currentState.archetype === "flow_router") {
        currentState.steps += 1;
        currentState.total_steps += 1;
        if (actionId.indexOf("toggle:") === 0) {
          var nId = actionId.slice(7);
          var node = cfg.nodes.find(function (n) { return n.id === nId; });
          var opts = node.state_options;
          var idx = opts.indexOf(core.node_states[nId] !== undefined ? core.node_states[nId] : opts[0]);
          core.node_states[nId] = opts[(idx + 1) % opts.length];
          var pToggle = propagateFlow(cfg, core.node_states);
          core.energized_nodes = pToggle.energized_nodes;
          core.sink_signals = pToggle.sink_signals;
          if (currentState.steps >= beat.max_steps) {
            beatLost = true;
            currentState.last_cause = "Out of steps before routing signal";
            currentState.cause_rule_id = defaultRule;
          }
        } else {
          core.pulse_count += 1;
          var pPulse = propagateFlow(cfg, core.node_states);
          core.energized_nodes = pPulse.energized_nodes;
          core.sink_signals = pPulse.sink_signals;
          if (pPulse.hit_traps.length > 0) {
            core.integrity -= 1;
            currentState.last_cause = pPulse.hit_traps[0].trap_cause || "Signal triggered a trap branch";
            currentState.cause_rule_id = pPulse.hit_traps[0].trap_rule_id || defaultRule;
          } else if (cfg.required_sinks.every(function (s) { return pPulse.sink_signals[s] === cfg.target_signal; })) {
            beatWon = true;
          } else {
            core.integrity -= 1;
            currentState.last_cause = "Signal did not reach all required outputs cleanly";
            currentState.cause_rule_id = defaultRule;
          }
          if (!beatWon && (core.integrity <= 0 || currentState.steps >= beat.max_steps)) beatLost = true;
        }
      } else if (currentState.archetype === "conveyor_triage") {
        var binId = actionId.slice(6);
        var item = cfg.items[core.order[core.cursor]];
        currentState.steps += 1;
        currentState.total_steps += 1;
        if (binId === item.correct_bin) {
          core.sorted_count += 1;
          core.streak += 1;
        } else {
          core.errors += 1;
          core.streak = 0;
          currentState.last_cause = item.trap_cause;
          currentState.cause_rule_id = item.rule_id;
        }
        core.cursor += 1;
        if (core.errors > cfg.max_errors) beatLost = true;
        else if (core.cursor >= core.order.length) beatWon = true;
        else if (currentState.steps >= beat.max_steps) {
          beatLost = true;
          if (!currentState.last_cause) {
            currentState.last_cause = "Conveyor run ended before triage completed";
            currentState.cause_rule_id = defaultRule;
          }
        }
      } else if (currentState.archetype === "spatial_forge") {
        currentState.steps += 1;
        currentState.total_steps += 1;
        if (actionId.indexOf("add:") === 0) {
          var aId = actionId.slice(4);
          core.counts[aId] = (core.counts[aId] || 0) + 1;
          if (currentState.steps >= beat.max_steps) {
            beatLost = true;
            currentState.last_cause = "Out of steps before forging";
            currentState.cause_rule_id = defaultRule;
          }
        } else if (actionId.indexOf("sub:") === 0) {
          var sId = actionId.slice(4);
          core.counts[sId] = Math.max(0, (core.counts[sId] || 0) - 1);
          if (currentState.steps >= beat.max_steps) {
            beatLost = true;
            currentState.last_cause = "Out of steps before forging";
            currentState.cause_rule_id = defaultRule;
          }
        } else {
          var trapIng = cfg.ingredients.find(function (x) { return x.is_trap && (core.counts[x.id] || 0) > 0; });
          if (trapIng) {
            core.attempts_left -= 1;
            currentState.last_cause = trapIng.trap_cause || "Unstable reagent contaminated the synthesis";
            currentState.cause_rule_id = trapIng.rule_id;
          } else {
            var prof = computeForgeProfile(cfg, core.counts);
            var ok = cfg.axes.every(function (ax) {
              return Math.abs((prof[ax.id] || 0) - (cfg.target_profile[ax.id] || 0)) <= cfg.tolerance + 1e-9;
            });
            if (ok) beatWon = true;
            else {
              core.attempts_left -= 1;
              currentState.last_cause = "Synthesis ratio out of balance";
              currentState.cause_rule_id = defaultRule;
            }
          }
          if (!beatWon && (core.attempts_left <= 0 || currentState.steps >= beat.max_steps)) beatLost = true;
        }
      } else {
        currentState.steps += 1;
        currentState.total_steps += 1;
        if (actionId.indexOf("inc:") === 0 || actionId.indexOf("dec:") === 0) {
          var isInc = actionId.indexOf("inc:") === 0;
          var cId = actionId.slice(4);
          var ctrl = cfg.controls.find(function (c) { return c.id === cId; });
          var curV = core.params[cId] !== undefined ? core.params[cId] : ctrl.start;
          core.params[cId] = round4(clamp(curV + (isInc ? ctrl.step : -ctrl.step), ctrl.min, ctrl.max));
          if (currentState.steps >= beat.max_steps) {
            beatLost = true;
            currentState.last_cause = "Out of steps before launching";
            currentState.cause_rule_id = cfg.rule_id;
          }
        } else {
          var ev = evaluateTrajectory(cfg, computeTrajectoryCurve(cfg, core.params));
          if (ev.outcome === "hazard") {
            core.launches_left -= 1;
            core.last_outcome = "hazard";
            currentState.last_cause = ev.hazard.cause || "Trajectory struck a hazard zone";
            currentState.cause_rule_id = ev.hazard.rule_id || cfg.rule_id;
          } else if (ev.outcome === "hit") {
            core.last_outcome = "hit";
            beatWon = true;
          } else {
            core.launches_left -= 1;
            core.last_outcome = "miss";
            currentState.last_cause = "Trajectory missed target zone";
            currentState.cause_rule_id = cfg.rule_id;
          }
          if (!beatWon && (core.launches_left <= 0 || currentState.steps >= beat.max_steps)) beatLost = true;
        }
      }

      if (beatWon) {
        currentState.last_beat_won = true;
        if (currentState.beat_index + 1 < spec.beats.length) {
          currentState.beat_index += 1;
          currentState.steps = 0;
          var nextInit = initBeatCore(spec.archetype, spec.beats[currentState.beat_index], currentState.rng);
          currentState.core = nextInit.core;
          currentState.rng = nextInit.rng;
          currentState.status = "playing";
        } else {
          currentState.status = "won";
        }
      } else if (beatLost) {
        currentState.status = "lost";
      }

      var result = {
        applied: true,
        beat_before: beatBefore,
        beat_after: currentState.beat_index,
        beat_won: beatWon,
        status: currentState.status,
        tags: tags,
        last_cause: currentState.last_cause,
        cause_rule_id: currentState.cause_rule_id,
        progress: computeProgress(currentState),
        hash: computeStateHash(currentState),
        state: deepClone(currentState)
      };
      emit("step");
      return result;
    }

    function withoutNotifications(fn) {
      suppressNotifications += 1;
      try { return fn(); }
      finally { suppressNotifications -= 1; }
    }

    function snapshot() { return JSON.stringify(currentState); }

    function restore(snap) {
      currentState = JSON.parse(snap);
      emit("restore");
      return deepClone(currentState);
    }

    function preview(actionId) {
      if (currentState.status !== "playing") return null;
      var legal = computeLegalActions(currentState);
      if (!legal.some(function (a) { return a.id === actionId; })) return null;
      var beforeState = deepClone(currentState);
      var beat = currentBeat(beforeState);
      var snap = snapshot();
      return withoutNotifications(function () {
        try {
          var res = stepAction(actionId);
          var afterState = res.state;
          var deltas = [];
          var curve_points;
          var active_edges;
          var trap_edges;
          if (beforeState.archetype === "system_balancer") {
            var cfgB = beat.config;
            var lv = cfgB.levers.find(function (x) { return x.id === actionId; });
            var coreAfter = res.beat_won && afterState.beat_index !== beforeState.beat_index ? null : afterState.core;
            for (var i = 0; i < cfgB.meters.length; i += 1) {
              var m = cfgB.meters[i];
              var v0 = beforeState.core.meter_values[m.id] !== undefined ? beforeState.core.meter_values[m.id] : m.start;
              var v1 = coreAfter ? coreAfter.meter_values[m.id] : clamp(round4(v0 + (lv.effects[m.id] || 0) + m.drift), m.min, m.max);
              var danger = v1 < m.danger_low || v1 > m.danger_high;
              var inT = v1 >= m.target_min && v1 <= m.target_max;
              deltas.push({ key: m.id, label: m.label, delta: round4(v1 - v0), value: v1, tone: danger ? "bad" : inT ? "good" : "neutral", detail: danger ? "DANGER" : inT ? "TARGET" : undefined });
            }
          } else if (beforeState.archetype === "flow_router") {
            var cfgF = beat.config;
            var nextStates = actionId.indexOf("toggle:") === 0 && afterState.beat_index === beforeState.beat_index
              ? afterState.core.node_states
              : beforeState.core.node_states;
            var prop = propagateFlow(cfgF, nextStates);
            active_edges = prop.active_edges;
            trap_edges = prop.hit_traps.map(function (e) { return e.id; });
            for (var s = 0; s < cfgF.required_sinks.length; s += 1) {
              var sinkId = cfgF.required_sinks[s];
              var sig = prop.sink_signals[sinkId] || "none";
              var node = cfgF.nodes.find(function (n) { return n.id === sinkId; });
              deltas.push({ key: sinkId, label: node ? node.label : sinkId, value: sig, tone: prop.hit_traps.length > 0 ? "bad" : sig === cfgF.target_signal ? "good" : "neutral" });
            }
          } else if (beforeState.archetype === "conveyor_triage") {
            var bId = actionId.slice(6);
            var bin = beat.config.bins.find(function (b) { return b.id === bId; });
            deltas.push({ key: bId, label: bin ? bin.label : bId, value: "route", tone: "neutral" });
          } else if (beforeState.archetype === "spatial_forge") {
            var cfgS = beat.config;
            var p0 = computeForgeProfile(cfgS, beforeState.core.counts);
            var nextC = afterState.beat_index === beforeState.beat_index ? afterState.core.counts : beforeState.core.counts;
            var p1 = computeForgeProfile(cfgS, nextC);
            for (var a = 0; a < cfgS.axes.length; a += 1) {
              var ax = cfgS.axes[a];
              var vBefore = p0[ax.id] || 0;
              var vAfter = p1[ax.id] || 0;
              var target = cfgS.target_profile[ax.id] || 0;
              var matched = Math.abs(vAfter - target) <= cfgS.tolerance + 1e-9;
              deltas.push({ key: ax.id, label: ax.label, delta: round4(vAfter - vBefore), value: vAfter, tone: matched || Math.abs(vAfter - target) < Math.abs(vBefore - target) ? "good" : "neutral" });
            }
          } else {
            var cfgT = beat.config;
            var nextP = afterState.beat_index === beforeState.beat_index ? afterState.core.params : beforeState.core.params;
            curve_points = computeTrajectoryCurve(cfgT, nextP);
            var ev = evaluateTrajectory(cfgT, curve_points);
            deltas.push({ key: "trajectory", label: cfgT.curve_mode, value: ev.outcome, tone: ev.outcome === "hit" ? "good" : ev.outcome === "hazard" ? "bad" : "neutral" });
          }
          return {
            action_id: actionId,
            tags: res.tags,
            status_after: res.status,
            beat_won: res.beat_won,
            beat_lost: res.status === "lost",
            deltas: deltas,
            cause_preview: res.last_cause,
            state_after: afterState,
            curve_points: curve_points,
            active_edges: active_edges,
            trap_edges: trap_edges
          };
        } finally {
          restore(snap);
        }
      });
    }

    function observeText() {
      var st = currentState;
      var beat = currentBeat(st);
      var cfg = beat.config;
      var core = st.core;
      var prefix = "Beat " + (st.beat_index + 1) + "/" + spec.beats.length + " (" + beat.kind + ") " + st.status + " | steps=" + st.steps + "/" + beat.max_steps;
      if (st.archetype === "system_balancer") {
        var meters = cfg.meters.map(function (m) { return m.label + "=" + (core.meter_values[m.id] !== undefined ? core.meter_values[m.id] : m.start) + m.unit; }).join(", ");
        return prefix + " | stability=" + core.stability + "/3 | hold=" + core.hold_streak + "/" + cfg.hold_turns + " | " + meters;
      }
      if (st.archetype === "flow_router") {
        var sinks = cfg.required_sinks.map(function (s) { return s + ":" + (core.sink_signals[s] || "none"); }).join(", ");
        return prefix + " | integrity=" + core.integrity + "/3 | sinks=[" + sinks + "]";
      }
      if (st.archetype === "conveyor_triage") {
        var item = core.cursor < core.order.length ? cfg.items[core.order[core.cursor]] : null;
        return prefix + " | sorted=" + core.sorted_count + "/" + core.order.length + " | errors=" + core.errors + "/" + cfg.max_errors + " | item=" + (item ? item.label : "done");
      }
      if (st.archetype === "spatial_forge") {
        var prof = computeForgeProfile(cfg, core.counts);
        var axes = cfg.axes.map(function (ax) { return ax.label + "=" + (prof[ax.id] || 0) + "/" + (cfg.target_profile[ax.id] || 0); }).join(", ");
        return prefix + " | attempts=" + core.attempts_left + "/3 | " + axes;
      }
      var ctrls = cfg.controls.map(function (c) { return c.label + "=" + (core.params[c.id] !== undefined ? core.params[c.id] : c.start) + c.unit; }).join(", ");
      return prefix + " | launches=" + core.launches_left + "/" + cfg.max_launches + " | " + ctrls;
    }

    return {
      reset: function (seed) { currentState = buildInitialState(seed !== undefined ? seed : spec.seed); emit("reset"); return deepClone(currentState); },
      state: function () { return deepClone(currentState); },
      status: function () { return currentState.status; },
      legalActions: function () { return computeLegalActions(currentState); },
      step: stepAction,
      progress: function () { return computeProgress(currentState); },
      phase: function () { return computePhase(currentState); },
      snapshot: snapshot,
      restore: restore,
      withoutNotifications: withoutNotifications,
      actionTags: function (actionId) { return computeActionTags(currentState, actionId); },
      preview: preview,
      stateHash: function () { return computeStateHash(currentState); },
      observeText: observeText,
      subscribe: function (fn) { listeners.push(fn); return function () { listeners = listeners.filter(function (x) { return x !== fn; }); }; }
    };
  }

  global.__GA_RUNTIME__ = {
    mulberry32Step: mulberry32Step,
    round4: round4,
    canonicalJson: canonicalJson,
    fnv1a32Hex: fnv1a32Hex,
    computeStateHash: computeStateHash,
    propagateFlow: propagateFlow,
    computeForgeProfile: computeForgeProfile,
    computeTrajectoryCurve: computeTrajectoryCurve,
    evaluateTrajectory: evaluateTrajectory,
    createPlayableWorldKernel: createPlayableWorldKernel
  };
})(window);
`;
