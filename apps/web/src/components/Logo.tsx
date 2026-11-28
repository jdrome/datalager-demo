import { useId, useRef, useState } from "react";
import { APP_NAME, LOGO_VARIANT, type LogoVariant } from "../branding";

/*
 * The Data Lager logo, drawn as SVG so it stays sharp at any size and needs no image files.
 * The animation is plain CSS (see "logo" in styles.css) and is switched off automatically for
 * people who have asked their computer to reduce motion.
 */

/*
 * The logo's colours are the app's own palette (see the top of styles.css), so the mark belongs to the screens
 * around it. It always sits on navy (the sidebar, the sign-in panel, the favicon tile) in light and dark mode alike.
 *   beer        amber           halfway between the brand gold and the brand orange; also the colour of "Lager" in the name
 *   neck band   brand orange    the app's accent colour
 *   label       cream           the app's light text colour
 *   chart bars  navy, all four
 *   fizz        cream digits, mist bubbles
 * The amber is the only colour here that is not one of the five brand colours; it is the mid-point of gold and orange.
 * public/favicon.svg repeats these values (a favicon cannot import this file); Logo.test.tsx checks they match.
 */
export const LOGO_COLORS = { orange: "#fc7e31", amber: "#f89e19", navy: "#0c1e43", mist: "#d5e0e3", cream: "#f6efe0" };
const BEER = LOGO_COLORS.amber;
const BAND = LOGO_COLORS.orange;
const CREAM = LOGO_COLORS.cream;
const INK = LOGO_COLORS.navy;
const MIST = LOGO_COLORS.mist;
const BIT = LOGO_COLORS.cream; // the 1s and 0s in the beer
const MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";

const BOTTLE_PATH =
  "M82 66 H118 V112 C118 130 150 144 150 176 V238 Q150 252 136 252 H64 Q50 252 50 238 V176 C50 144 82 130 82 112 Z";

/** [x, y, digit, animation index] */
const BOTTLE_BITS: [number, number, string, number][] = [
  [100, 92, "1", 0], [93, 112, "0", 3], [108, 126, "1", 1], [72, 152, "0", 2],
  [123, 150, "1", 4], [98, 164, "0", 5], [66, 168, "1", 6], [134, 166, "0", 7],
  [72, 247, "1", 2], [100, 247, "0", 5], [128, 247, "1", 0],
];
const GLASS_BITS: [number, number, string, number][] = [
  [78, 150, "1", 0], [112, 138, "0", 3], [96, 176, "1", 1], [128, 168, "0", 4],
  [74, 200, "0", 2], [108, 212, "1", 5], [132, 226, "0", 6], [84, 238, "1", 7],
];
const BARS: [number, number][] = [[64, 14], [84, 26], [104, 19], [124, 34]]; // x, height

function Bits({ bits }: { bits: [number, number, string, number][] }) {
  return (
    <g className="logo-bits" fontFamily={MONO} fontSize="12" fontWeight="700" fill={BIT}>
      {bits.map(([x, y, d, i], n) => (
        <text key={n} x={x} y={y} textAnchor="middle" className={`logo-bit bit${i}`}>{d}</text>
      ))}
    </g>
  );
}

function Bottle({ id, bits, fizzDigits }: { id: string; bits: boolean; fizzDigits: boolean }) {
  return (
    <>
      <defs>
        <clipPath id={`${id}-clip`}><path d={BOTTLE_PATH} /></clipPath>
      </defs>

      {/* crown cap, popped off the bottle */}
      <g transform="translate(106 28) rotate(-14)">
        <g className="logo-cap">
          <rect x="-17" y="-6" width="34" height="12" rx="2.5" fill={CREAM} />
          {[-9, -3, 3, 9].map((x) => (
            <line key={x} x1={x} y1="-2.5" x2={x} y2="2.5" stroke={INK} strokeWidth="1.6" strokeLinecap="round" />
          ))}
        </g>
      </g>

      {/* fizz leaving the neck */}
      <g className="logo-fizz" fill={CREAM} fontFamily={MONO} fontSize="10" fontWeight="700">
        {fizzDigits ? (
          <>
            <text className="fz f1" x="86" y="50" textAnchor="middle">1</text>
            <text className="fz f2" x="103" y="42" textAnchor="middle">0</text>
            <text className="fz f3" x="120" y="52" textAnchor="middle">1</text>
          </>
        ) : (
          <>
            <rect className="fz f1" x="94" y="44" width="2" height="9" rx="1" />
            <rect className="fz f2" x="103" y="40" width="2" height="12" rx="1" />
            <rect className="fz f3" x="112" y="44" width="2" height="9" rx="1" />
          </>
        )}
        <circle className="fz f4" cx="76" cy="40" r="2.2" fill={MIST} />
        <circle className="fz f5" cx="132" cy="44" r="2.2" fill={MIST} />
        <circle className="fz f6" cx="68" cy="56" r="1.7" fill={MIST} />
        <circle className="fz f7" cx="138" cy="60" r="1.7" fill={MIST} />
      </g>

      <path d={BOTTLE_PATH} fill={BEER} />
      <rect x="78" y="58" width="44" height="11" rx="3" fill={BAND} />
      <g clipPath={`url(#${id}-clip)`}>
        {bits && <Bits bits={BOTTLE_BITS} />}
        <rect x="56" y="182" width="5" height="52" rx="2.5" fill="#fff" opacity=".22" />
        <rect x="50" y="176" width="100" height="56" fill={CREAM} />
        {BARS.map(([x, h], n) => (
          <rect key={x} className={`logo-bar bar${n}`} x={x} y={220 - h} width="13" height={h} rx="1.5" fill={INK} />
        ))}
      </g>
    </>
  );
}

const GLASS_OUTLINE = "M46 96 H154 L142 244 Q141 254 130 254 H70 Q59 254 58 244 Z";

function Glass({ id }: { id: string }) {
  return (
    <>
      <defs>
        <clipPath id={`${id}-clip`}><path d={GLASS_OUTLINE} /></clipPath>
        <path id={`${id}-stream`} d="M16 62 C50 50 88 66 110 112" />
      </defs>
      <g clipPath={`url(#${id}-clip)`}>
        <g className="logo-level">
          <rect x="40" y="116" width="120" height="145" fill={BEER} />
          <Bits bits={GLASS_BITS} />
        </g>
      </g>
      <g className="logo-foam" fill={CREAM}>
        <rect x="48" y="108" width="104" height="16" />
        <circle className="foam f1" cx="62" cy="106" r="12" />
        <circle className="foam f2" cx="82" cy="102" r="14" />
        <circle className="foam f3" cx="106" cy="100" r="15" />
        <circle className="foam f4" cx="128" cy="104" r="13" />
        <circle className="foam f5" cx="146" cy="108" r="10" />
      </g>
      <path d={GLASS_OUTLINE} fill="none" stroke={CREAM} strokeWidth="4" strokeLinejoin="round" />
      <use href={`#${id}-stream`} className="logo-stream" fill="none" stroke={BEER} strokeWidth="13" strokeLinecap="round" />
      <text className="logo-stream-bits" fontFamily={MONO} fontSize="9" fontWeight="700" fill={INK} dy="3.2" letterSpacing="3">
        <textPath href={`#${id}-stream`} startOffset="4">1 0 1 1 0 1 0 1</textPath>
      </text>
    </>
  );
}

interface MarkProps {
  variant?: LogoVariant;
  animate?: boolean;
  className?: string;
}

/** The picture only (no name). Hovering replays the animation when `animate` is on. */
export function LogoMark({ variant = LOGO_VARIANT, animate = false, className = "" }: MarkProps) {
  const id = useId().replace(/:/g, "");
  const [run, setRun] = useState(0);
  const last = useRef(0);

  function replay() {
    if (!animate || Date.now() - last.current < 3000) return;
    last.current = Date.now();
    setRun((n) => n + 1);
  }
  last.current = last.current || Date.now();

  return (
    <svg
      key={run}
      className={`logo-mark ${animate ? "is-animated" : ""} ${className}`}
      viewBox="0 0 200 270"
      role="img"
      aria-label={`${APP_NAME} logo`}
      onMouseEnter={replay}
    >
      {variant === "glass" ? <Glass id={id} /> : <Bottle id={id} bits={variant === "bottle-bits"} fizzDigits={variant === "bottle-bits"} />}
    </svg>
  );
}

/** The name in the logo's slab letters: "Data" in cream, "Lager" in the beer's amber. */
export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`wordmark ${className}`} aria-label={APP_NAME}>
      <span className="wm-data" aria-hidden="true">Data</span>
      <span className="wm-lager" style={{ color: LOGO_COLORS.amber }} aria-hidden="true">Lager</span>
    </span>
  );
}

/** Mark above the name, for the sign-in page. */
export default function Logo({ variant, animate = false }: { variant?: LogoVariant; animate?: boolean }) {
  return (
    <div className="logo-lockup">
      <LogoMark variant={variant} animate={animate} />
      <Wordmark />
    </div>
  );
}
