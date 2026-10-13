import { useId } from "react";
import { m } from "./motion";

/** Small emblem of a glass of water: the level animates between empty and full. */
export function WaterGlass({ filled, size = 44, label }: { filled: boolean; size?: number; label?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg width={size} height={size * 1.33} viewBox="0 0 48 64" role="img" aria-label={label ?? (filled ? "Выпито" : "Пусто")}>
      <defs>
        <clipPath id={`c${id}`}><path d="M10 8h28l-4.4 47.6a3 3 0 0 1-3 2.4H17.4a3 3 0 0 1-3-2.4z" /></clipPath>
        <linearGradient id={`g${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#5aa2ff" /><stop offset="1" stopColor="#2f7df0" />
        </linearGradient>
      </defs>
      <g clipPath={`url(#c${id})`}>
        <m.g initial={false} animate={{ y: filled ? 0 : 46 }} transition={{ type: "spring", stiffness: 180, damping: 18 }}>
          <path d="M0 22q6-4 12 0t12 0 12 0 12 0V70H0z" fill={`url(#g${id})`} />
        </m.g>
      </g>
      <path d="M10 8h28l-4.4 47.6a3 3 0 0 1-3 2.4H17.4a3 3 0 0 1-3-2.4z" fill="none" stroke="var(--hint)" strokeWidth="2.4" strokeLinejoin="round" />
    </svg>
  );
}
