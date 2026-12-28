"use client";

import { AnimatePresence, motion, useReducedMotion, type Variants } from "motion/react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

const TRANSITION = { duration: 0.2, ease: "easeInOut" } as const;
const HIDDEN = { opacity: 0, scale: 0.25, filter: "blur(8px)" };
const VISIBLE = { opacity: 1, scale: 1, filter: "blur(0px)" };

const ICON_VARIANTS: Variants = {
  initial: HIDDEN,
  animate: { ...VISIBLE, transition: TRANSITION },
  exit: { ...HIDDEN, transition: TRANSITION },
};

export function ActionSwapIcon({
  value,
  children,
  className,
}: {
  value: string;
  children: ReactNode;
  className?: string;
}) {
  const reduce = useReducedMotion();

  return (
    <span className={cn("relative inline-grid shrink-0 place-items-center overflow-hidden", className)}>
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span
          key={value}
          aria-hidden
          variants={ICON_VARIANTS}
          initial={reduce ? false : "initial"}
          animate={reduce ? VISIBLE : "animate"}
          exit={reduce ? undefined : "exit"}
          className="col-start-1 row-start-1 inline-flex items-center justify-center will-change-[opacity,filter,transform]"
        >
          {children}
        </motion.span>
      </AnimatePresence>
    </span>
  );
}
