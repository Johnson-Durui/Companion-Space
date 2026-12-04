// Crisp Inline SVG Illustrations for Robot Bobo, Scenarios, and Future Robot Builder

export function renderBoboSvg(mood = "happy", size = 180) {
  const sleeping = mood === "sleep";
  const dizzy = mood === "dizzy";
  const cheer = mood === "cheer" || mood === "wave";
  const eyeContent = sleeping
    ? `<path d="M58 76 Q66 84 74 76" stroke="#62E5FF" stroke-width="4" fill="none" stroke-linecap="round"/>
       <path d="M96 76 Q104 84 112 76" stroke="#62E5FF" stroke-width="4" fill="none" stroke-linecap="round"/>
       <text x="132" y="42" font-size="18" font-weight="900" fill="#7D62E8">Z</text>
       <text x="148" y="30" font-size="14" font-weight="900" fill="#7D62E8">z</text>`
    : dizzy
      ? `<text x="58" y="83" font-size="20" font-weight="900" fill="#FFCE47">@</text>
         <text x="97" y="83" font-size="20" font-weight="900" fill="#FFCE47">@</text>
         <text x="132" y="44" font-size="22" font-weight="900" fill="#D9532F">?</text>`
      : `<circle cx="66" cy="76" r="8" fill="#62E5FF"/>
         <circle cx="69" cy="73" r="3" fill="#FFFFFF"/>
         <circle cx="104" cy="76" r="8" fill="#62E5FF"/>
         <circle cx="107" cy="73" r="3" fill="#FFFFFF"/>`;

  const mouth = sleeping
    ? `<line x1="78" y1="92" x2="92" y2="92" stroke="#62E5FF" stroke-width="4" stroke-linecap="round"/>`
    : dizzy
      ? `<path d="M74 93 Q80 87 86 93 T98 93" stroke="#FFCE47" stroke-width="3.5" fill="none" stroke-linecap="round"/>`
      : `<path d="M74 90 Q85 101 96 90" stroke="#62E5FF" stroke-width="4" fill="none" stroke-linecap="round"/>`;

  const leftArm = cheer
    ? `<path d="M36 122 L16 92" stroke="#2468D4" stroke-width="14" stroke-linecap="round"/><circle cx="15" cy="90" r="9" fill="#FFCE47" stroke="#1B2A4A" stroke-width="3"/>`
    : `<path d="M38 122 L24 148" stroke="#2468D4" stroke-width="14" stroke-linecap="round"/><circle cx="23" cy="150" r="9" fill="#FFCE47" stroke="#1B2A4A" stroke-width="3"/>`;

  const rightArm = cheer
    ? `<path d="M134 122 L154 92" stroke="#2468D4" stroke-width="14" stroke-linecap="round"/><circle cx="155" cy="90" r="9" fill="#FFCE47" stroke="#1B2A4A" stroke-width="3"/>`
    : `<path d="M132 122 L146 148" stroke="#2468D4" stroke-width="14" stroke-linecap="round"/><circle cx="147" cy="150" r="9" fill="#FFCE47" stroke="#1B2A4A" stroke-width="3"/>`;

  return `
    <svg viewBox="0 0 170 185" width="${size}" height="${Math.round(size * 1.08)}" aria-label="机器人波波">
      <ellipse cx="85" cy="174" rx="54" ry="9" fill="#D2E4F7"/>
      <line x1="85" y1="22" x2="85" y2="42" stroke="#1B2A4A" stroke-width="5" stroke-linecap="round"/>
      <circle cx="85" cy="18" r="9" fill="${sleeping ? "#CBD5E1" : "#FF8A1F"}" stroke="#1B2A4A" stroke-width="3.5"/>
      <rect x="26" y="66" width="12" height="28" rx="6" fill="#FFCE47" stroke="#1B2A4A" stroke-width="3.5"/>
      <rect x="132" y="66" width="12" height="28" rx="6" fill="#FFCE47" stroke="#1B2A4A" stroke-width="3.5"/>
      <rect x="36" y="42" width="98" height="70" rx="22" fill="#2E8BFF" stroke="#1B2A4A" stroke-width="4.5"/>
      <rect x="48" y="54" width="74" height="48" rx="14" fill="#1B2A4A"/>
      ${eyeContent}
      <circle cx="56" cy="91" r="5" fill="#FF6B9C" opacity="0.85"/>
      <circle cx="114" cy="91" r="5" fill="#FF6B9C" opacity="0.85"/>
      ${mouth}
      ${leftArm}
      ${rightArm}
      <rect x="44" y="114" width="82" height="46" rx="16" fill="#2E8BFF" stroke="#1B2A4A" stroke-width="4.5"/>
      <rect x="64" y="124" width="42" height="24" rx="8" fill="#FFFDF8" stroke="#1B2A4A" stroke-width="3.5"/>
      <circle cx="85" cy="136" r="6.5" fill="${sleeping ? "#94A3B8" : "#FF5D8F"}" stroke="#1B2A4A" stroke-width="2.5"/>
      <rect x="52" y="158" width="66" height="16" rx="8" fill="#1B2A4A"/>
      <circle cx="65" cy="166" r="4.5" fill="#94A3B8"/>
      <circle cx="85" cy="166" r="4.5" fill="#94A3B8"/>
      <circle cx="105" cy="166" r="4.5" fill="#94A3B8"/>
    </svg>
  `;
}

export function renderTrueFalseVisual(key) {
  const visuals = {
    mars: `<svg viewBox="0 0 150 130" width="142" height="122" aria-hidden="true">
      <rect width="150" height="130" rx="14" fill="#FCE7D6"/>
      <ellipse cx="75" cy="116" rx="70" ry="22" fill="#D97343"/>
      <rect x="46" y="64" width="56" height="26" rx="6" fill="#FFFDF8" stroke="#1B2A4A" stroke-width="3.5"/>
      <line x1="74" y1="40" x2="74" y2="64" stroke="#1B2A4A" stroke-width="4"/>
      <rect x="62" y="28" width="24" height="14" rx="4" fill="#2E8BFF" stroke="#1B2A4A" stroke-width="3"/>
      <rect x="18" y="66" width="28" height="12" rx="3" fill="#3B82F6" stroke="#1B2A4A" stroke-width="2.5"/>
      <rect x="102" y="66" width="28" height="12" rx="3" fill="#3B82F6" stroke="#1B2A4A" stroke-width="2.5"/>
      <circle cx="52" cy="96" r="9" fill="#1B2A4A"/><circle cx="74" cy="96" r="9" fill="#1B2A4A"/><circle cx="96" cy="96" r="9" fill="#1B2A4A"/>
    </svg>`,
    sea: `<svg viewBox="0 0 150 130" width="142" height="122" aria-hidden="true">
      <rect width="150" height="130" rx="14" fill="#0F3557"/>
      <circle cx="30" cy="30" r="5" fill="#7DD3FC" opacity="0.6"/>
      <circle cx="122" cy="24" r="4" fill="#7DD3FC" opacity="0.5"/>
      <ellipse cx="74" cy="68" rx="40" ry="24" fill="#FFCE47" stroke="#FFFDF8" stroke-width="3.5"/>
      <circle cx="92" cy="64" r="10" fill="#38BDF8" stroke="#1B2A4A" stroke-width="3"/>
      <polygon points="34,68 18,54 18,82" fill="#FF8A1F" stroke="#FFFDF8" stroke-width="2.5"/>
      <path d="M112 68 L142 54 L142 82 Z" fill="#FDE047" opacity="0.32"/>
    </svg>`,
    eye: `<svg viewBox="0 0 150 130" width="142" height="122" aria-hidden="true">
      <rect width="150" height="130" rx="14" fill="#EEF4FF"/>
      <rect x="26" y="20" width="98" height="90" rx="12" fill="#1B2A4A"/>
      <g font-size="14" font-weight="800" fill="#62E5FF" text-anchor="middle">
        <text x="48" y="44">0</text><text x="74" y="44">1</text><text x="100" y="44">4</text>
        <text x="48" y="70">1</text><text x="74" y="70">2</text><text x="100" y="70">1</text>
        <text x="48" y="96">3</text><text x="74" y="96">0</text><text x="100" y="96">4</text>
      </g>
    </svg>`,
    dance: `<svg viewBox="0 0 150 130" width="142" height="122" aria-hidden="true">
      <rect width="150" height="130" rx="14" fill="#FDE8EC"/>
      <circle cx="75" cy="34" r="14" fill="#1F2937"/>
      <rect x="57" y="50" width="36" height="40" rx="8" fill="#DC2626" stroke="#1B2A4A" stroke-width="3"/>
      <line x1="57" y1="60" x2="32" y2="46" stroke="#1F2937" stroke-width="7" stroke-linecap="round"/>
      <line x1="93" y1="60" x2="118" y2="46" stroke="#1F2937" stroke-width="7" stroke-linecap="round"/>
      <rect x="18" y="32" width="18" height="18" rx="3" fill="#FF5D8F" transform="rotate(18 27 41)"/>
      <line x1="66" y1="90" x2="58" y2="114" stroke="#1F2937" stroke-width="7" stroke-linecap="round"/>
      <line x1="84" y1="90" x2="96" y2="114" stroke="#1F2937" stroke-width="7" stroke-linecap="round"/>
    </svg>`,
    human: `<svg viewBox="0 0 150 130" width="142" height="122" aria-hidden="true">
      <rect width="150" height="130" rx="14" fill="#F2EEFA"/>
      <rect x="22" y="28" width="66" height="48" rx="8" fill="#1E293B" stroke="#8A55C4" stroke-width="3"/>
      <line x1="34" y1="44" x2="72" y2="44" stroke="#62E5FF" stroke-width="4" stroke-linecap="round"/>
      <line x1="34" y1="58" x2="60" y2="58" stroke="#FFCE47" stroke-width="4" stroke-linecap="round"/>
      <circle cx="114" cy="48" r="14" fill="#FBBF24" stroke="#1B2A4A" stroke-width="3"/>
      <path d="M96 96 C96 74 132 74 132 96" fill="#3F66D8" stroke="#1B2A4A" stroke-width="3"/>
    </svg>`,
    taxi: `<svg viewBox="0 0 150 130" width="142" height="122" aria-hidden="true">
      <rect width="150" height="130" rx="14" fill="#E6F4EC"/>
      <rect x="64" y="34" width="22" height="12" rx="4" fill="#2E8BFF" stroke="#1B2A4A" stroke-width="2.5"/>
      <path d="M36 74 L48 48 L102 48 L114 74 Z" fill="#FFFDF8" stroke="#1B2A4A" stroke-width="3.5"/>
      <rect x="22" y="72" width="106" height="26" rx="10" fill="#22C55E" stroke="#1B2A4A" stroke-width="3.5"/>
      <circle cx="48" cy="98" r="11" fill="#1B2A4A"/><circle cx="102" cy="98" r="11" fill="#1B2A4A"/>
      <path d="M122 64 Q138 72 122 80" stroke="#2E8BFF" stroke-width="3" fill="none" stroke-linecap="round"/>
    </svg>`,
  };
  return visuals[key] || visuals.mars;
}

export function renderCustomRobotSvg(cfg) {
  const c = cfg.colorHex || "#2E8BFF";
  const headSvg =
    cfg.head === "radar"
      ? `<line x1="90" y1="14" x2="90" y2="38" stroke="#1B2A4A" stroke-width="4.5"/>
         <path d="M68 22 Q90 6 112 22" stroke="#FF8A1F" stroke-width="4" fill="none" stroke-linecap="round"/>
         <circle cx="90" cy="18" r="6" fill="#FF8A1F"/>`
      : cfg.head === "bulb"
        ? `<circle cx="90" cy="22" r="13" fill="#FFD23F" stroke="#1B2A4A" stroke-width="3.5"/>
           <line x1="90" y1="35" x2="90" y2="44" stroke="#1B2A4A" stroke-width="4"/>`
        : `<rect x="74" y="20" width="32" height="18" rx="6" fill="#1B2A4A"/>
           <circle cx="90" cy="29" r="6" fill="#62E5FF"/>`;

  const bodySvg =
    cfg.body === "cyl"
      ? `<rect x="52" y="96" width="76" height="54" rx="26" fill="${c}" stroke="#1B2A4A" stroke-width="4"/>`
      : cfg.body === "ball"
        ? `<circle cx="90" cy="122" r="32" fill="${c}" stroke="#1B2A4A" stroke-width="4"/>`
        : `<rect x="48" y="96" width="84" height="52" rx="12" fill="${c}" stroke="#1B2A4A" stroke-width="4"/>`;

  const moveSvg =
    cfg.move === "legs"
      ? `<line x1="72" y1="150" x2="66" y2="182" stroke="#1B2A4A" stroke-width="9" stroke-linecap="round"/>
         <line x1="108" y1="150" x2="114" y2="182" stroke="#1B2A4A" stroke-width="9" stroke-linecap="round"/>`
      : cfg.move === "jet"
        ? `<polygon points="74,150 64,178 84,178" fill="#FF8A1F" stroke="#1B2A4A" stroke-width="2.5"/>
           <polygon points="106,150 96,178 116,178" fill="#FF8A1F" stroke="#1B2A4A" stroke-width="2.5"/>
           <polygon points="90,152 82,184 98,184" fill="#FFD23F"/>`
        : `<rect x="56" y="150" width="68" height="18" rx="9" fill="#1B2A4A"/>
           <circle cx="70" cy="159" r="5" fill="#CBD5E1"/><circle cx="90" cy="159" r="5" fill="#CBD5E1"/><circle cx="110" cy="159" r="5" fill="#CBD5E1"/>`;

  const toolSvg =
    cfg.tool === "brush"
      ? `<line x1="132" y1="118" x2="156" y2="104" stroke="#1B2A4A" stroke-width="7" stroke-linecap="round"/>
         <rect x="148" y="88" width="22" height="16" rx="4" fill="#FFD23F" stroke="#1B2A4A" stroke-width="3"/>`
      : cfg.tool === "can"
        ? `<line x1="132" y1="118" x2="152" y2="112" stroke="#1B2A4A" stroke-width="7" stroke-linecap="round"/>
           <rect x="146" y="96" width="22" height="22" rx="5" fill="#38BDF8" stroke="#1B2A4A" stroke-width="3"/>`
        : `<line x1="132" y1="118" x2="154" y2="108" stroke="#1B2A4A" stroke-width="7" stroke-linecap="round"/>
           <path d="M154 96 L168 102 L156 112 L168 120 L154 124" stroke="#1B2A4A" stroke-width="4" fill="none" stroke-linecap="round"/>`;

  return `
    <svg viewBox="0 0 180 194" width="176" height="190" aria-label="我设计的未来机器人">
      ${headSvg}
      <rect x="48" y="42" width="84" height="50" rx="18" fill="${c}" stroke="#1B2A4A" stroke-width="4"/>
      <rect x="58" y="52" width="64" height="30" rx="10" fill="#1B2A4A"/>
      <circle cx="75" cy="67" r="6" fill="#62E5FF"/>
      <circle cx="105" cy="67" r="6" fill="#62E5FF"/>
      <path d="M82 75 Q90 81 98 75" stroke="#62E5FF" stroke-width="3" fill="none" stroke-linecap="round"/>
      <line x1="48" y1="118" x2="28" y2="134" stroke="#1B2A4A" stroke-width="8" stroke-linecap="round"/>
      ${toolSvg}
      ${bodySvg}
      <rect x="74" y="110" width="32" height="22" rx="6" fill="#FFFDF8" stroke="#1B2A4A" stroke-width="3"/>
      <circle cx="90" cy="121" r="5" fill="#FF5D8F"/>
      ${moveSvg}
    </svg>
  `;
}
