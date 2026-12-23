// @vitest-environment happy-dom
import vm from "node:vm";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  BoardBlock,
  buildSandboxHtml,
  canonicalJson,
  computeTrajectoryCurve,
  createPlayableWorldKernel,
  evaluateTrajectory,
  fnv1a32Hex,
  GA_KERNEL_JS_SOURCE,
  MinigameBlock,
  mulberry32Step,
  parseMinigameSpec,
  PlayableWorldView,
  round4,
  STYLE_PACK_IDS,
  validateMinigameObject,
  type Block,
  type MinigameClientSubmitPayload,
  type MinigameCoachingNudge,
  type MinigameRemixRequestPayload,
  type MinigameTelemetryPayload,
  type PlayableWorldPublicSpec,
  type TrajectoryLabBeatConfig,
  type VerificationSummary,
} from "@companion-space/board";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let container: HTMLDivElement | null = null;

function mount(node: React.ReactNode): HTMLDivElement {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root!.render(node);
  });
  return container;
}

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  container?.remove();
  container = null;
  vi.restoreAllMocks();
});

function makeVerification(hash = "a1b2c3d4"): VerificationSummary {
  return {
    passed: true,
    score: 96,
    source: "synthesized_verified",
    checks: [
      { id: "opens_and_plays", label: "Opens & Plays", passed: true, detail: "All beats reachable" },
      { id: "newcomer_ready", label: "Newcomer Ready", passed: true, detail: "Beat 0 teach anchored" },
      { id: "visual_world", label: "Visual World", passed: true, detail: "Canvas-first stage" },
      { id: "fun_and_fair", label: "Fun & Fair", passed: true, detail: "Informed beats mono/random" },
      { id: "rules_decide_outcome", label: "Rules Decide", passed: true, detail: "Gap >= 0.45" },
      { id: "reproducible", label: "Reproducible", passed: true, detail: `Hash ${hash}` },
    ],
    metrics: {
      informed_win_rate: 1,
      random_win_rate: 0.25,
      idle_win_rate: 0,
      mono_max_win_rate: 0.2,
      min_misconception_gap: 0.75,
      determinism_hash: hash,
    },
  };
}

function makeSystemBalancerSpec(): PlayableWorldPublicSpec {
  return {
    game_id: "pw_bal_1",
    mechanic: "playable_world",
    schema_version: 1,
    title: "Central Bank Balance Desk",
    prompt: "Stabilize inflation and employment inside target bands.",
    tagline: "Balance drift and policy tradeoffs",
    practitioner: "Monetary Economist",
    core_verb: "Balance",
    archetype: "system_balancer",
    style_pack: "flat-vector",
    difficulty_tier: 1,
    seed: 101,
    knowledge_rules: [
      {
        id: "K1",
        kind: "skill",
        statement: "Modest rate hikes cool inflation without crashing growth.",
        misconception: "Cutting rates cools inflation.",
        boundary: "simplified",
        visible_consequence: "Inflation spikes into the red danger band.",
      },
      {
        id: "K2",
        kind: "skill",
        statement: "Balanced liquidity supports growth while preserving price stability.",
        misconception: "Extreme stimulus fixes all drift.",
        boundary: "simplified",
        visible_consequence: "Overheating drains stability.",
      },
    ],
    beats: [
      {
        index: 0,
        kind: "teach",
        title: "Cool Overheating",
        goal_hint: "Hold both meters inside green bands for 2 turns.",
        rules: ["K1", "K2"],
        new_concepts: ["Rate hike"],
        max_steps: 6,
        config: {
          meters: [
            {
              id: "inf",
              label: "Inflation",
              unit: "%",
              min: 0,
              max: 100,
              start: 68,
              target_min: 40,
              target_max: 60,
              danger_low: 15,
              danger_high: 82,
              drift: 4,
            },
            {
              id: "gro",
              label: "Growth",
              unit: "",
              min: 0,
              max: 100,
              start: 52,
              target_min: 40,
              target_max: 65,
              danger_low: 18,
              danger_high: 88,
              drift: -2,
            },
          ],
          levers: [
            {
              id: "hike",
              label: "Raise Rate",
              verb: "Tighten",
              effects: { inf: -16, gro: -2 },
              rule_id: "K1",
              cause_on_fail: "Over-tightening stalled growth.",
            },
            {
              id: "steady",
              label: "Open Market Hold",
              verb: "Stabilize",
              effects: { inf: -4, gro: 4 },
              rule_id: "K2",
              cause_on_fail: "Drift pushed indicators off band.",
            },
            {
              id: "cut_trap",
              label: "Emergency Cut",
              verb: "Stimulate",
              effects: { inf: 22, gro: 8 },
              rule_id: "K1",
              is_misconception: true,
              cause_on_fail: "Rate cut triggered inflation spike!",
            },
          ],
          hold_turns: 2,
        },
      },
      {
        index: 1,
        kind: "practice",
        title: "Sustained Balance",
        goal_hint: "Hold equilibrium for 1 turn.",
        rules: ["K1", "K2"],
        new_concepts: ["Drift"],
        max_steps: 5,
        config: {
          meters: [
            {
              id: "inf",
              label: "Inflation",
              unit: "%",
              min: 0,
              max: 100,
              start: 62,
              target_min: 40,
              target_max: 60,
              danger_low: 15,
              danger_high: 82,
              drift: 2,
            },
          ],
          levers: [
            {
              id: "cool",
              label: "Cool",
              verb: "Trim",
              effects: { inf: -12 },
              rule_id: "K1",
              cause_on_fail: "Deflation shock.",
            },
            {
              id: "spike",
              label: "Print Money",
              verb: "Boost",
              effects: { inf: 26 },
              rule_id: "K2",
              is_misconception: true,
              cause_on_fail: "Runaway inflation breach!",
            },
          ],
          hold_turns: 1,
        },
      },
    ],
    onboarding: {
      goal: "Stabilize inflation",
      first_action_id: "hike",
      prompt: "Try Raise Rate to bring inflation into target.",
      confirm: "Great! Inflation moved into the target zone.",
    },
    verification: makeVerification(),
    word_count: 68,
  };
}

function makeFlowRouterSpec(): PlayableWorldPublicSpec {
  return {
    game_id: "pw_flow_1",
    mechanic: "playable_world",
    schema_version: 1,
    title: "Clean Signal Switchboard",
    prompt: "Route signal through the filter without triggering a short circuit.",
    tagline: "Flip switches then pulse",
    practitioner: "Circuit Engineer",
    core_verb: "Route",
    archetype: "flow_router",
    style_pack: "neon-instrument",
    difficulty_tier: 1,
    seed: 202,
    knowledge_rules: [
      {
        id: "K1",
        kind: "skill",
        statement: "Filter raw signals before reaching the output sink.",
        misconception: "Bypassing the filter delivers valid output faster.",
        boundary: "exact",
        visible_consequence: "Unfiltered current trips the trap relay.",
      },
    ],
    beats: [
      {
        index: 0,
        kind: "teach",
        title: "Filter Route",
        goal_hint: "Set switch S1 to B, then Pulse.",
        rules: ["K1"],
        new_concepts: ["Filter gate"],
        max_steps: 5,
        config: {
          nodes: [
            { id: "src", label: "Source", kind: "source", x: 0.14, y: 0.5 },
            {
              id: "sw1",
              label: "Switch S1",
              kind: "switch",
              x: 0.45,
              y: 0.5,
              state_options: ["A", "B"],
              initial_state: "A",
              rule_id: "K1",
            },
            { id: "flt", label: "Filter", kind: "gate", x: 0.68, y: 0.3 },
            { id: "out", label: "Output", kind: "sink", x: 0.88, y: 0.5 },
          ],
          edges: [
            { id: "e1", from: "src", to: "sw1" },
            {
              id: "e_trap",
              from: "sw1",
              to: "out",
              active_when_state: "A",
              signal_transform: "corrupt",
              is_trap: true,
              trap_rule_id: "K1",
              trap_cause: "Short-circuit bypassed the filter!",
            },
            {
              id: "e_clean",
              from: "sw1",
              to: "flt",
              active_when_state: "B",
              signal_transform: "valid",
            },
            { id: "e_out", from: "flt", to: "out" },
          ],
          required_sinks: ["out"],
          target_signal: "valid",
        },
      },
    ],
    onboarding: {
      goal: "Route cleanly",
      first_action_id: "toggle:sw1",
      prompt: "Toggle Switch S1 to branch B.",
      confirm: "Path routed through Filter!",
    },
    verification: makeVerification(),
    word_count: 55,
  };
}

function makeConveyorTriageSpec(): PlayableWorldPublicSpec {
  return {
    game_id: "pw_triage_1",
    mechanic: "playable_world",
    schema_version: 1,
    title: "Membrane Transport Line",
    prompt: "Sort transport cases into Active or Passive chutes.",
    tagline: "Read clues before routing",
    practitioner: "Cell Biologist",
    core_verb: "Triage",
    archetype: "conveyor_triage",
    style_pack: "cozy-pixel",
    difficulty_tier: 1,
    seed: 303,
    knowledge_rules: [
      {
        id: "K1",
        kind: "skill",
        statement: "Transport against a concentration gradient consumes ATP (Active).",
        misconception: "Carrier proteins always mean passive diffusion.",
        boundary: "exact",
        visible_consequence: "Wrong chute jams the belt.",
      },
    ],
    beats: [
      {
        index: 0,
        kind: "teach",
        title: "Sort 2 Cases",
        goal_hint: "Route each transport mechanism to its bin.",
        rules: ["K1"],
        new_concepts: ["ATP gradient"],
        max_steps: 4,
        config: {
          bins: [
            { id: "passive", label: "Passive", color_role: "success", rule_id: "K1" },
            { id: "active", label: "Active", color_role: "accent", rule_id: "K1" },
          ],
          items: [
            {
              id: "i1",
              label: "O2 Diffusion",
              badges: ["High->Low", "No ATP"],
              correct_bin: "passive",
              trap_bin: "active",
              rule_id: "K1",
              trap_cause: "Down-gradient O2 needs no ATP.",
            },
            {
              id: "i2",
              label: "Na+/K+ Pump",
              badges: ["Low->High", "Uses ATP"],
              correct_bin: "active",
              trap_bin: "passive",
              rule_id: "K1",
              trap_cause: "Against-gradient pumping requires ATP!",
            },
          ],
          max_errors: 0,
        },
      },
      {
        index: 1,
        kind: "practice",
        title: "Shuffled Line",
        goal_hint: "Sort shuffled items accurately.",
        rules: ["K1"],
        new_concepts: ["Facilitated"],
        max_steps: 5,
        config: {
          bins: [
            { id: "passive", label: "Passive", color_role: "success", rule_id: "K1" },
            { id: "active", label: "Active", color_role: "accent", rule_id: "K1" },
          ],
          items: [
            {
              id: "i3",
              label: "Glucose Channel",
              badges: ["High->Low", "Channel"],
              correct_bin: "passive",
              rule_id: "K1",
              trap_cause: "Facilitated diffusion is passive.",
            },
            {
              id: "i4",
              label: "H+ Pump",
              badges: ["Low->High", "ATP"],
              correct_bin: "active",
              rule_id: "K1",
              trap_cause: "Proton pump consumes ATP.",
            },
            {
              id: "i5",
              label: "Osmosis",
              badges: ["Water", "No ATP"],
              correct_bin: "passive",
              rule_id: "K1",
              trap_cause: "Water moves passively.",
            },
          ],
          max_errors: 1,
        },
      },
    ],
    onboarding: {
      goal: "Sort first case",
      first_action_id: "route:passive",
      prompt: "Send O2 Diffusion to Passive.",
      confirm: "Sorted!",
    },
    verification: makeVerification(),
    word_count: 62,
  };
}

function makeSpatialForgeSpec(): PlayableWorldPublicSpec {
  return {
    game_id: "pw_forge_1",
    mechanic: "playable_world",
    schema_version: 1,
    title: "Stoichiometry Forge",
    prompt: "Combine exact reagent vectors to match the target compound.",
    tagline: "Match target ratios, avoid catalyst traps",
    practitioner: "Process Chemist",
    core_verb: "Synthesize",
    archetype: "spatial_forge",
    style_pack: "ink-and-paper",
    difficulty_tier: 1,
    seed: 404,
    knowledge_rules: [
      {
        id: "K1",
        kind: "skill",
        statement: "Balance both Carbon and Oxygen ratios exactly before forging.",
        misconception: "Adding unstable peroxide boosts reaction safely.",
        boundary: "exact",
        visible_consequence: "Peroxide contaminates the forge crucible.",
      },
    ],
    beats: [
      {
        index: 0,
        kind: "teach",
        title: "Target CO2",
        goal_hint: "Reach C=1, O=2 and strike Forge.",
        rules: ["K1"],
        new_concepts: ["Stoichiometric ratio"],
        max_steps: 6,
        config: {
          axes: [
            { id: "c", label: "Carbon" },
            { id: "o", label: "Oxygen" },
          ],
          target_profile: { c: 1, o: 2 },
          tolerance: 0,
          ingredients: [
            { id: "co", label: "CO", symbol: "CO", vector: { c: 1, o: 1 }, max_qty: 2, rule_id: "K1" },
            { id: "o1", label: "O Radical", symbol: "O", vector: { c: 0, o: 1 }, max_qty: 2, rule_id: "K1" },
            {
              id: "trap",
              label: "Peroxide",
              symbol: "PX",
              vector: { c: 1, o: 2 },
              max_qty: 1,
              rule_id: "K1",
              is_trap: true,
              trap_cause: "Unstable peroxide ruined the synthesis!",
            },
          ],
          max_slots: 3,
        },
      },
    ],
    onboarding: {
      goal: "Add CO reagent",
      first_action_id: "add:co",
      prompt: "Add 1 unit of CO.",
      confirm: "Crucible charged!",
    },
    verification: makeVerification(),
    word_count: 58,
  };
}

function makeTrajectoryLabSpec(): PlayableWorldPublicSpec {
  return {
    game_id: "pw_traj_1",
    mechanic: "playable_world",
    schema_version: 1,
    title: "Parabola Range Lab",
    prompt: "Tune launch impulse to clear the ridge and hit the beacon.",
    tagline: "Preview arc before launch",
    practitioner: "Ballistics Analyst",
    core_verb: "Calibrate",
    archetype: "trajectory_lab",
    style_pack: "paper-cut-theatre",
    difficulty_tier: 1,
    seed: 505,
    knowledge_rules: [
      {
        id: "K1",
        kind: "skill",
        statement: "Increasing initial upward velocity raises apex height and range.",
        misconception: "Default low launch clears mid-field obstacles.",
        boundary: "exact",
        visible_consequence: "Low trajectory collides with the ridge hazard.",
      },
    ],
    beats: [
      {
        index: 0,
        kind: "teach",
        title: "Clear the Ridge",
        goal_hint: "Increase Velocity to 60 then Launch.",
        rules: ["K1"],
        new_concepts: ["Apex height"],
        max_steps: 6,
        config: {
          controls: [
            { id: "vel", label: "Velocity", unit: "m/s", min: 20, max: 100, step: 20, start: 20 },
            { id: "grav", label: "Gravity", unit: "g", min: 1, max: 5, step: 1, start: 2 },
          ],
          curve_mode: "parabola",
          // At vel=60 (u0=0.5), grav=2 (u1=0.25), t=0.5 => x=0.50, y=0.85-(1.25*0.65*0.5 - 1.15*0.5625*0.25)=0.6055
          target_zone: { x: 0.5, y: 0.605, radius: 0.08, label: "Beacon" },
          // At vel=20 (u0=0.0), grav=2 (u1=0.25), t=0.5 => x=0.50, y=0.85-(1.25*0.3*0.5 - 1.15*0.5625*0.25)=0.8242
          hazards: [
            {
              x: 0.5,
              y: 0.82,
              radius: 0.08,
              label: "Ridge",
              rule_id: "K1",
              cause: "Low launch struck the ridge!",
            },
          ],
          rule_id: "K1",
          max_launches: 2,
        },
      },
    ],
    onboarding: {
      goal: "Boost velocity",
      first_action_id: "inc:vel",
      prompt: "Increase Velocity to clear the Ridge.",
      confirm: "Trajectory elevated!",
    },
    verification: makeVerification(),
    word_count: 60,
  };
}

function runEmbeddedKernel(spec: PlayableWorldPublicSpec) {
  const sandbox: Record<string, unknown> = {
    Math,
    JSON,
    Object,
    Array,
    Number,
    String,
    Boolean,
    TextEncoder,
  };
  sandbox.window = sandbox;
  vm.runInNewContext(GA_KERNEL_JS_SOURCE, sandbox);
  const runtime = sandbox.__GA_RUNTIME__ as {
    createPlayableWorldKernel: typeof createPlayableWorldKernel;
  };
  return runtime.createPlayableWorldKernel(spec);
}

describe("playable_world validation & parsing", () => {
  it("validates all 5 archetypes and allows up to 64KB payloads", () => {
    const specs = [
      makeSystemBalancerSpec(),
      makeFlowRouterSpec(),
      makeConveyorTriageSpec(),
      makeSpatialForgeSpec(),
      makeTrajectoryLabSpec(),
    ];
    for (const s of specs) {
      const parsed = parseMinigameSpec(JSON.stringify(s));
      expect(parsed).not.toBeNull();
      expect(parsed?.mechanic).toBe("playable_world");
    }

    // Verify > 24KB but < 64KB spec parses cleanly
    const padded = JSON.stringify(makeSystemBalancerSpec()) + " ".repeat(30_000);
    expect(padded.length).toBeGreaterThan(24_000);
    expect(parseMinigameSpec(padded)?.mechanic).toBe("playable_world");
  });

  it("rejects malformed playable_world specs cleanly", () => {
    const valid = makeSystemBalancerSpec();
    expect(validateMinigameObject({ ...valid, schema_version: 2 })).toBeNull();
    expect(validateMinigameObject({ ...valid, archetype: "unknown_arch" })).toBeNull();
    expect(validateMinigameObject({ ...valid, style_pack: "unknown-pack" })).toBeNull();
    expect(validateMinigameObject({ ...valid, knowledge_rules: [] })).toBeNull();
    expect(validateMinigameObject({ ...valid, beats: [] })).toBeNull();
    expect(
      validateMinigameObject({
        ...valid,
        beats: [{ ...valid.beats[0], config: { meters: [], levers: [], hold_turns: 1 } }],
      }),
    ).toBeNull();
    expect(parseMinigameSpec(" ".repeat(65_000))).toBeNull();
  });
});

describe("deterministic math & 5-archetype kernel parity (TS <-> embedded iframe JS)", () => {
  it("matches Mulberry32, round4, canonicalJson, and FNV-1a determinism", () => {
    const [s1, u1] = mulberry32Step(42);
    const [s2, u2] = mulberry32Step(s1);
    expect(s1).toBe(1831565855);
    expect(u1).toBeCloseTo(0.6011037519201636, 15);
    expect(s2).not.toBe(s1);
    expect(u2).toBeGreaterThanOrEqual(0);

    expect(round4(-0)).toBe(0);
    expect(Object.is(round4(-0.00001), -0)).toBe(false);
    expect(canonicalJson({ b: 50.0, a: [1.23456, -0] })).toBe('{"a":[1.2346,0],"b":50}');
    expect(fnv1a32Hex("hello")).toBe("4f9f2cab");
  });

  it("runs system_balancer win, misconception loss, non-mutating preview, and JS parity", () => {
    const spec = makeSystemBalancerSpec();
    const tsK = createPlayableWorldKernel(spec);
    const jsK = runEmbeddedKernel(spec);

    expect(tsK.stateHash()).toBe(jsK.stateHash());

    // preview + withoutNotifications must not mutate state or fire notifications
    const events: string[] = [];
    tsK.subscribe?.((e) => events.push(e.type));
    const hashBefore = tsK.stateHash();
    const prev = tsK.preview("cut_trap");
    expect(prev).not.toBeNull();
    expect(prev?.tags).toEqual(["K1:violate"]);
    expect(prev?.deltas.find((d) => d.key === "inf")?.tone).toBe("bad");
    expect(tsK.stateHash()).toBe(hashBefore);
    expect(events).toEqual([]);

    // Win path across both beats: hike -> steady -> cool (exact Python↔JS golden hashes)
    const expectedBalHashes = ["cf25648d", "f715bbd3", "2712a7b1", "f76b0ddc"];
    expect(tsK.stateHash()).toBe(expectedBalHashes[0]);
    const balActions = ["hike", "steady", "cool"];
    for (let idx = 0; idx < balActions.length; idx += 1) {
      const actId = balActions[idx]!;
      const r1 = tsK.step(actId);
      const r2 = jsK.step(actId);
      expect(r1.hash).toBe(expectedBalHashes[idx + 1]);
      expect(r1.hash).toBe(r2.hash);
      expect(r1.status).toBe(r2.status);
    }
    expect(tsK.status()).toBe("won");
    expect(tsK.progress()).toBe(1);
    expect(tsK.phase()).toBe("complete");

    // Loss path via misconception trap
    tsK.reset(spec.seed);
    jsK.reset(spec.seed);
    expect(tsK.stateHash()).toBe(hashBefore);
    for (let i = 0; i < 3; i += 1) {
      const r1 = tsK.step("cut_trap");
      const r2 = jsK.step("cut_trap");
      expect(r1.tags).toEqual(["K1:violate"]);
      expect(r1.hash).toBe(r2.hash);
    }
    expect(tsK.status()).toBe("lost");
    expect(tsK.state().last_cause).toContain("inflation spike");
  });

  it("runs flow_router, conveyor_triage, spatial_forge, and trajectory_lab with TS<->JS hash parity", () => {
    const cases: Array<{
      spec: PlayableWorldPublicSpec;
      winActions: string[];
      loseActions: string[];
      expectedHashes: string[];
    }> = [
      {
        spec: makeFlowRouterSpec(),
        winActions: ["toggle:sw1", "pulse"],
        loseActions: ["pulse", "pulse", "pulse"],
        expectedHashes: ["e62c50de", "0210a1a5", "19fe9ebf"],
      },
      {
        spec: makeConveyorTriageSpec(),
        // Beat 0 is teach (i1 passive, i2 active); beat 1 is shuffled practice via Mulberry32
        winActions: ["route:passive", "route:active", "route:passive", "route:active", "route:passive"],
        loseActions: ["route:active"],
        expectedHashes: ["f53efd3d", "b91dad0d", "2eb9e997", "7217e7f5", "d79befbf", "f1699c97"],
      },
      {
        spec: makeSpatialForgeSpec(),
        winActions: ["add:co", "add:o1", "forge"],
        loseActions: ["add:trap", "forge", "forge", "forge"],
        expectedHashes: ["f04f3634", "f893dd6a", "030d918c", "8f19a247"],
      },
      {
        spec: makeTrajectoryLabSpec(),
        winActions: ["inc:vel", "inc:vel", "launch"],
        loseActions: ["launch", "launch"],
        expectedHashes: ["901fe784", "778aedeb", "d3f40976", "f8cc5a68"],
      },
    ];

    for (const entry of cases) {
      const tsK = createPlayableWorldKernel(entry.spec);
      const jsK = runEmbeddedKernel(entry.spec);
      expect(tsK.stateHash()).toBe(entry.expectedHashes[0]);
      expect(tsK.stateHash()).toBe(jsK.stateHash());

      // Run win path and verify bit-for-bit Python <-> TS <-> embedded JS hash parity at every step
      for (let i = 0; i < entry.winActions.length; i += 1) {
        const a = entry.winActions[i]!;
        const rTs = tsK.step(a);
        const rJs = jsK.step(a);
        expect(rTs.applied).toBe(true);
        expect(rTs.hash).toBe(entry.expectedHashes[i + 1]);
        expect(rTs.hash).toBe(rJs.hash);
      }
      expect(tsK.status()).toBe("won");
      expect(jsK.status()).toBe("won");

      // Snapshot / restore + loss path
      tsK.reset(entry.spec.seed);
      jsK.reset(entry.spec.seed);
      const snap = tsK.snapshot();
      for (const a of entry.loseActions) {
        const rTs = tsK.step(a);
        const rJs = jsK.step(a);
        expect(rTs.hash).toBe(rJs.hash);
      }
      expect(tsK.status()).toBe("lost");
      expect(jsK.status()).toBe("lost");
      expect(tsK.state().last_cause).toBeTruthy();

      tsK.restore(snap);
      expect(tsK.status()).toBe("playing");
    }
  });

  it("computes trajectory minDist across all 25 sample points before hazard early-return (TS <-> embedded JS)", () => {
    const spec = makeTrajectoryLabSpec();
    const cfg = spec.beats[0]!.config as TrajectoryLabBeatConfig;
    // Place hazard early on the curve (near t=0.25) while target is later (near t=0.75)
    const testCfg: TrajectoryLabBeatConfig = {
      ...cfg,
      target_zone: { x: 0.71, y: 0.78, radius: 0.05, label: "FarBeacon" },
      hazards: [{ x: 0.29, y: 0.78, radius: 0.08, label: "EarlyRidge", rule_id: "K1", cause: "Early hit" }],
    };
    const pts = computeTrajectoryCurve(testCfg, { vel: 20, grav: 2 });
    const fullMin = Math.min(...pts.map((p) => Math.hypot(p.x - testCfg.target_zone.x, p.y - testCfg.target_zone.y)));

    const tsEval = evaluateTrajectory(testCfg, pts);
    expect(tsEval.outcome).toBe("hazard");
    expect(tsEval.minDist).toBeCloseTo(fullMin, 10);

    // Embedded JS runtime must produce the exact same minDist & outcome
    const sandbox: Record<string, unknown> = { Math, JSON, Object, Array, Number, String, Boolean, TextEncoder };
    sandbox.window = sandbox;
    vm.runInNewContext(GA_KERNEL_JS_SOURCE, sandbox);
    const runtime = sandbox.__GA_RUNTIME__ as {
      evaluateTrajectory: typeof evaluateTrajectory;
    };
    const jsEval = runtime.evaluateTrajectory(testCfg, pts);
    expect(jsEval.outcome).toBe(tsEval.outcome);
    expect(jsEval.minDist).toBeCloseTo(tsEval.minDist, 10);
  });
});

describe("buildSandboxHtml security & contract", () => {
  it("loads one script, from the app itself, and keeps the world's texts out of the markup", () => {
    const spec = makeSystemBalancerSpec();
    spec.title = 'Safe </script><script>alert("xss")</script> Lab';
    const html = buildSandboxHtml(spec, { stylePack: "neon-instrument", gameId: "g_safe" });

    expect(html).not.toMatch(/https?:\/\//i);
    expect(html).not.toMatch(/<link\b/i);
    const scripts = [...new DOMParser().parseFromString(html, "text/html").querySelectorAll("script")];
    expect(scripts.map((script) => script.getAttribute("src"))).toEqual([null, "/play/world.js"]);
    expect(scripts[0]!.type).toBe("application/json");
    expect(JSON.parse(scripts[0]!.textContent!).spec.title).toBe(spec.title);
    expect(html).toContain('data-ga-world="true"');
    expect(html).toContain('data-ga-preview="idle"');
    expect(html).toContain('data-ga-feedback="true"');
    expect(html).toContain('data-style-pack="neon-instrument"');
    expect(html).not.toContain('<script>alert("xss")</script>');
  });
});

describe("<PlayableWorldView>, <MinigameBlock>, and <BoardBlock> integration", () => {
  it("renders sandboxed iframe, verification drawer, style switcher postMessage, coaching nudge, remix, and auto-submit", async () => {
    const spec = makeSystemBalancerSpec();
    const submitted: MinigameClientSubmitPayload[] = [];
    const remixes: Array<{ gameId: string; req: MinigameRemixRequestPayload }> = [];
    const telemetries: Array<{ gameId: string; payload: MinigameTelemetryPayload }> = [];

    const host = mount(
      <MinigameBlock
        spec={spec}
        onSubmit={(payload) => {
          submitted.push(payload);
          return { verdict: "correct", status: "completed", score: 100 };
        }}
        onRemixMinigame={(gameId, req) => {
          remixes.push({ gameId, req });
        }}
        onMinigameTelemetry={(gameId, payload): MinigameCoachingNudge => {
          telemetries.push({ gameId, payload });
          return {
            rule_id: "K1",
            statement: "Modest rate hikes cool inflation.",
            misconception: "Cutting rates cools inflation.",
            visible_consequence: "Inflation breached the red danger band.",
          };
        }}
      />,
    );

    // 1. Sandboxed iframe rendered
    const iframe = host.querySelector<HTMLIFrameElement>('[data-testid="playable-world-iframe"]')!;
    expect(iframe).toBeTruthy();
    expect(iframe.getAttribute("sandbox")).toBe("allow-scripts");
    expect(iframe.getAttribute("srcdoc")).toContain('data-ga-world="true"');

    // Spy on iframe contentWindow.postMessage
    const postSpy = vi.fn();
    Object.defineProperty(iframe, "contentWindow", {
      value: { postMessage: postSpy },
      configurable: true,
    });

    // 2. Verification drawer opens and shows 6 checks + metrics
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="world-verify-toggle"]')!.click();
    });
    const drawer = host.querySelector('[data-testid="world-verify-drawer"]');
    expect(drawer?.textContent).toContain("正确策略 100%");
    expect(drawer?.textContent).toContain("随机乱点 25%");
    expect(drawer?.textContent).toContain("单键连点 20%");
    expect(drawer?.textContent).toContain("区分度 75%");
    expect(drawer?.textContent).toContain("Rules Decide");

    // 3. Style pack switcher posts set_style_pack command
    for (const packId of STYLE_PACK_IDS) {
      expect(host.querySelector(`[data-testid="world-style-${packId}"]`)).toBeTruthy();
    }
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="world-style-neon-instrument"]')!.click();
    });
    expect(postSpy).toHaveBeenCalledWith(
      { source: "ga-host", gameId: "pw_bal_1", type: "set_style_pack", stylePack: "neon-instrument" },
      "*",
    );

    // 4. Footer Undo / Hint / Reset post host commands
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="world-hint-btn"]')!.click();
    });
    expect(postSpy).toHaveBeenCalledWith({ source: "ga-host", gameId: "pw_bal_1", type: "hint" }, "*");

    // 5. Telemetry message from iframe triggers callback and shows coaching nudge
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            source: "ga-world",
            gameId: "pw_bal_1",
            type: "telemetry",
            beatIndex: 0,
            step: 1,
            status: "playing",
            progress: 0.15,
            actionId: "cut_trap",
            actionTags: ["K1:violate"],
            lastCause: "Rate cut triggered inflation spike!",
            causeRuleId: "K1",
            violatedRules: { K1: 1 },
            followedRules: {},
            previewsUsed: 2,
            observeText: "Beat 1/2 playing",
            hash: "12345678",
          },
        }),
      );
    });
    expect(telemetries).toHaveLength(1);
    expect(telemetries[0]?.payload.action_tags).toEqual(["K1:violate"]);
    const nudge = host.querySelector('[data-testid="world-coaching-nudge"]');
    expect(nudge?.textContent).toContain("K1");
    expect(nudge?.textContent).toContain("Modest rate hikes cool inflation.");

    // 6. Remix popover submits instruction
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="world-remix-toggle"]')!.click();
    });
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="world-remix-harder"]')!.click();
    });
    expect(remixes).toHaveLength(1);
    expect(remixes[0]?.gameId).toBe("pw_bal_1");
    expect(remixes[0]?.req.difficulty_delta).toBe(1);

    // 7. Completion message auto-submits replay payload exactly once
    const completeMsg = {
      source: "ga-world",
      gameId: "pw_bal_1",
      type: "complete",
      status: "won",
      seed: 101,
      actions: [
        { beat: 0, action_id: "hike" },
        { beat: 0, action_id: "steady" },
        { beat: 1, action_id: "cool" },
      ],
      telemetry: {
        elapsed_ms: 4200,
        hints_used: 1,
        previews_used: 2,
        completed: true,
        violated_rules: { K1: 1 },
        followed_rules: { K1: 2, K2: 1 },
        last_cause: null,
      },
      hash: "deadbeef",
    };
    await act(async () => {
      window.dispatchEvent(new MessageEvent("message", { data: completeMsg }));
    });
    await act(async () => {
      window.dispatchEvent(new MessageEvent("message", { data: completeMsg }));
    });
    expect(submitted).toHaveLength(1);
    expect(submitted[0]?.mechanic).toBe("playable_world");
    expect(submitted[0]?.finalize).toBe(true);
    expect(submitted[0]?.submission).toMatchObject({
      seed: 101,
      actions: completeMsg.actions,
    });
    expect(host.querySelector('[data-testid="world-coaching-nudge"]')).toBeNull();
    expect(host.querySelector('[data-testid="minigame-feedback-banner"]')?.getAttribute("data-verdict")).toBe(
      "correct",
    );
  });

  it("renders inside BoardBlock in readOnly replay mode without submit or remix buttons", () => {
    const spec = makeFlowRouterSpec();
    const block: Block = {
      id: "blk_world_1",
      type: "minigame",
      title: spec.title,
      content: JSON.stringify(spec),
    };
    const html = renderToStaticMarkup(<BoardBlock block={block} />);
    expect(html).toContain('data-testid="minigame-block-playable_world"');
    expect(html).toContain('data-readonly="true"');
    expect(html).toContain("课堂回放预览");
    expect(html).not.toContain("world-submit-btn");
    expect(html).not.toContain("world-remix-toggle");

    const directHtml = renderToStaticMarkup(<PlayableWorldView spec={spec} readOnly />);
    expect(directHtml).toContain("playable-world-iframe");
  });

  it("syncs beatIndex, status, Hint availability, coaching nudge, and action log on iframe undo/reset sync messages", async () => {
    const spec = makeSystemBalancerSpec();
    const submitted: MinigameClientSubmitPayload[] = [];
    const host = mount(
      <PlayableWorldView
        spec={spec}
        onSubmit={(payload) => {
          submitted.push(payload);
          return { verdict: "partial", status: "active", score: 50 };
        }}
      />,
    );

    // Advance to beat 1 and then lose on beat 1
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            source: "ga-world",
            gameId: "pw_bal_1",
            type: "telemetry",
            beatBefore: 0,
            beatIndex: 1,
            step: 0,
            status: "playing",
            progress: 0.5,
            actionId: "steady",
            actionTags: ["K2:follow"],
            actions: [
              { beat: 0, action_id: "hike" },
              { beat: 0, action_id: "steady" },
            ],
            lastCause: null,
            causeRuleId: null,
            violatedRules: {},
            followedRules: { K1: 1, K2: 1 },
            previewsUsed: 1,
            observeText: "Beat 2/2 playing",
            hash: "2712a7b1",
          },
        }),
      );
    });
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            source: "ga-world",
            gameId: "pw_bal_1",
            type: "telemetry",
            beatBefore: 1,
            beatIndex: 1,
            step: 1,
            status: "lost",
            progress: 0.5,
            actionId: "spike",
            actionTags: ["K2:violate"],
            actions: [
              { beat: 0, action_id: "hike" },
              { beat: 0, action_id: "steady" },
              { beat: 1, action_id: "spike" },
            ],
            lastCause: "Runaway inflation breach!",
            causeRuleId: "K2",
            violatedRules: { K2: 1 },
            followedRules: { K1: 1, K2: 1 },
            previewsUsed: 1,
            observeText: "Beat 2/2 lost",
            hash: "00001111",
          },
        }),
      );
    });

    const hintBtn = host.querySelector<HTMLButtonElement>('[data-testid="world-hint-btn"]')!;
    expect(hintBtn.disabled).toBe(true);
    expect(host.querySelector('[data-testid="world-coaching-nudge"]')).toBeTruthy();

    // Cross-beat undo sync restores beat 0, status=playing, re-enables Hint, clears nudge, and updates action log
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            source: "ga-world",
            gameId: "pw_bal_1",
            type: "sync",
            reason: "undo",
            beatIndex: 0,
            step: 1,
            status: "playing",
            progress: 0.25,
            actions: [{ beat: 0, action_id: "hike" }],
            violatedRules: {},
            followedRules: { K1: 1 },
            lastCause: null,
            previewsUsed: 1,
            hintsUsed: 0,
            hash: "f715bbd3",
          },
        }),
      );
    });

    expect(hintBtn.disabled).toBe(false);
    expect(host.querySelector('[data-testid="world-beat-0"]')?.getAttribute("data-state")).toBe("active");
    expect(host.querySelector('[data-testid="world-coaching-nudge"]')).toBeNull();

    // Manual submit sends the synced beat-0 action list cleanly
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="world-submit-btn"]')!.click();
    });
    expect(submitted).toHaveLength(1);
    expect(submitted[0]?.submission).toMatchObject({
      seed: 101,
      actions: [{ beat: 0, action_id: "hike" }],
    });

    // In-iframe reset ("Play Again" / R key) sync clears actions & beat state back to 0
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            source: "ga-world",
            gameId: "pw_bal_1",
            type: "sync",
            reason: "reset",
            beatIndex: 0,
            step: 0,
            status: "playing",
            progress: 0,
            actions: [],
            violatedRules: {},
            followedRules: {},
            lastCause: null,
            previewsUsed: 0,
            hintsUsed: 0,
            hash: "cf25648d",
          },
        }),
      );
    });
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="world-submit-btn"]')!.click();
    });
    expect(submitted).toHaveLength(2);
    expect(submitted[1]?.submission).toMatchObject({
      seed: 101,
      actions: [],
    });
  });
});
