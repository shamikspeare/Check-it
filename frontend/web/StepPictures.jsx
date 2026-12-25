// The three "How it works" pictures: the same browser window at each step.

const INK = "#0A0A0A", PINK = "#FF2E93", RED = "#B3321F", SKIN = "#F4C39C", NECK = "#EBB288";

const Label = ({ size = 15, weight = 700, fill = INK, ...props }) => <text fontSize={size} fontWeight={weight} fill={fill} {...props} />;

const Cursor = ({ x, y }) => (
  <path transform={`translate(${x} ${y})`} d="M0 0v29l7-6 5 12 7-3-5-12h10z" fill={INK} stroke="#fff" strokeWidth="2.5" strokeLinejoin="round" />
);

function Browser({ label, iconClicked, panel, children }) {
  return (
    <svg viewBox="0 0 420 300" role="img" aria-label={label}>
      <rect x="3" y="3" width="414" height="294" rx="18" fill="#fff" stroke={INK} strokeWidth="3" />
      <path d="M3 56h414" stroke={INK} strokeWidth="3" />
      {[26, 44, 62].map((x) => <circle key={x} cx={x} cy="29" r="5.5" fill={INK} />)}
      <rect x="86" y="18" width="256" height="22" rx="11" fill="#ECECF0" />
      {iconClicked && <circle cx="378" cy="29" r="25" fill={PINK} opacity=".2" />}
      <circle cx="378" cy="29" r="16" fill={PINK} />
      <path d="M370.5 29.5l5.5 5.5 10-11.5" fill="none" stroke="#fff" strokeWidth="4" />
      {panel && <path d="M226 56v241" stroke={INK} strokeWidth="3" />}
      {children}
    </svg>
  );
}

function Video({ x, width, caption }) {
  const c = x + width / 2; // the speaker stands in the middle
  return (
    <>
      <rect x={x} y="74" width={width} height="206" rx="12" fill="#DDE7FF" />
      <rect x={c - 13} y="160" width="26" height="40" fill={NECK} />
      <circle cx={c} cy="146" r="30" fill={SKIN} />
      <path d={`M${c - 31} 144a31 31 0 0 1 62 0q-20-2-30-14-10 12-32 14z`} fill={INK} />
      <path d={`M${c - 66} 280c2-62 26-90 66-90s64 28 66 90z`} fill="#3B6BFF" />
      <path d={`M${c - 14} 191l14 18 14-18z`} fill={NECK} />
      {caption.map((line, i) => (
        <g key={line}>
          <rect x={c - line.length * 4.3 - 9} y={218 + i * 24} width={line.length * 8.6 + 18} height="24.5" rx="5" fill="#fff" />
          <Label x={c} y={235 + i * 24} size={14.5} textAnchor="middle">{line}</Label>
        </g>
      ))}
    </>
  );
}

const SmallVideo = () => <Video x={18} width={193} caption={["They're closing", "all 40 libraries"]} />;

export const OpenPanel = () => (
  <Browser label="The Check it icon is clicked in Chrome's toolbar while a video plays." iconClicked>
    <Video x={20} width={380} caption={["They're closing all", "40 public libraries"]} />
    <Cursor x={384} y={36} />
  </Browser>
);

const OTHER_WAYS = [
  { name: "Post", color: "#C4D6FF", icon: "M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5" },
  { name: "Article", color: "#FFDFA3", icon: "M4 3h16v18H4zM8 8h8M8 12h8M8 16h4" },
  { name: "Claim", color: "#B3E6CC", icon: "M4 7V4h16v3M12 4v16M8.5 20h7" },
];

export const PickWhat = () => (
  <Browser label="The side panel opens beside the video with four choices: video, post, article and claim. Video is chosen." panel>
    <SmallVideo />
    <rect x="242" y="72" width="158" height="44" rx="12" fill="#FFC2DE" stroke={INK} strokeWidth="3" />
    <path transform="translate(255 85) scale(.75)" d="M5 2l16 10L5 22z" fill={INK} />
    <Label x="290" y="100" size={17}>Video</Label>
    {OTHER_WAYS.map(({ name, color, icon }, i) => (
      <g key={name} transform={`translate(0 ${125 + i * 53})`}>
        <rect x="242" width="158" height="44" rx="12" fill="#fff" stroke="#C9C9CF" strokeWidth="2" />
        <rect x="249" y="7" width="30" height="30" rx="8" fill={color} />
        <path transform="translate(255 13) scale(.75)" d={icon} fill="none" stroke={INK} strokeWidth="2.8" />
        <Label x="290" y="28" size={17}>{name}</Label>
      </g>
    ))}
    <Cursor x={362} y={94} />
  </Browser>
);

export const ReadResult = () => (
  <Browser label="The side panel shows a 12% score, likely false, and two outlets that dispute the claim." panel>
    <SmallVideo />
    <circle cx="321" cy="118" r="36" fill="none" stroke="#E4E4E8" strokeWidth="10" />
    <circle cx="321" cy="118" r="36" fill="none" stroke={RED} strokeWidth="10" pathLength="100" strokeDasharray="12 100" transform="rotate(-90 321 118)" />
    <Label x="321" y="125" size={19} weight={800} fill={RED} textAnchor="middle">12%</Label>
    <Label x="321" y="186" size={21} weight={800} textAnchor="middle">Likely false</Label>
    {["Example Daily", "Sample Times"].map((outlet, i) => (
      <g key={outlet} transform={`translate(0 ${204 + i * 40})`}>
        <path d="M242 0h158" stroke="#C9C9CF" strokeWidth="2" />
        <Label x="242" y="26" weight={600}>{outlet}</Label>
        <path d="M386 15l12 12m0-12l-12 12" stroke={RED} strokeWidth="3.5" />
      </g>
    ))}
  </Browser>
);
