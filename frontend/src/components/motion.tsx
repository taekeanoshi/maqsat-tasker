import { AnimatePresence, LazyMotion, MotionConfig, animate, domMax, useInView } from "motion/react";
import * as m from "motion/react-m";
import { useEffect, useRef, type ReactNode } from "react";

/** Motion (motion.dev) with lazy features; respects the OS "reduce motion" setting. */
export function MotionProvider({ children }: { children: ReactNode }) {
  return (
    <LazyMotion features={domMax} strict>
      <MotionConfig reducedMotion="user" transition={{ type: "spring", stiffness: 420, damping: 36, mass: 0.8 }}>
        {children}
      </MotionConfig>
    </LazyMotion>
  );
}

export const ease = [0.22, 1, 0.36, 1] as const;

export function Page({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <m.div
      className={className}
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -6 }}
      transition={{ duration: 0.28, ease }}
    >
      {children}
    </m.div>
  );
}

const listVariants = { hidden: {}, show: { transition: { staggerChildren: 0.035, delayChildren: 0.04 } } };
export const itemVariants = {
  hidden: { opacity: 0, y: 8 },
  show: { opacity: 1, y: 0, transition: { duration: 0.32, ease } },
};

export function Stagger({ children, className = "", as = "div" }: { children: ReactNode; className?: string; as?: "div" | "ul" | "ol" }) {
  const C = as === "ul" ? m.ul : as === "ol" ? m.ol : m.div;
  return <C className={className} variants={listVariants} initial="hidden" animate="show">{children}</C>;
}

export function StaggerItem({ children, className = "", as = "div" }: { children: ReactNode; className?: string; as?: "div" | "li" }) {
  const C = as === "li" ? m.li : m.div;
  return <C className={className} variants={itemVariants}>{children}</C>;
}

/** Number that counts up when it appears or changes. */
export function Counter({ value, className = "" }: { value: number; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const prev = useRef(0);
  const inView = useInView(ref, { once: true });
  useEffect(() => {
    if (!inView || !ref.current) return;
    const node = ref.current;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { node.textContent = String(value); prev.current = value; return; }
    const controls = animate(prev.current, value, {
      duration: 0.7, ease,
      onUpdate: (v) => { node.textContent = String(Math.round(v)); },
    });
    prev.current = value;
    return () => controls.stop();
  }, [value, inView]);
  return <span ref={ref} className={`tnum ${className}`}>0</span>;
}

export { AnimatePresence, m };
