"use client";

import { Check, Loader2, X } from "lucide-react";
import {
  AnimatePresence,
  type HTMLMotionProps,
  motion,
  useReducedMotion,
  type Variants,
} from "motion/react";
import {
  type ReactNode,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { EASE_OUT, SPRING_PRESS, SPRING_SWAP } from "@/lib/ease";
import { cn } from "@/lib/utils";

export type ButtonState = "idle" | "loading" | "success" | "error";

interface StatefulButtonProps extends Omit<HTMLMotionProps<"button">, "children"> {
  state: ButtonState;
  children: string;
  loadingText: string;
  successText: string;
  errorText: string;
}

const CASCADE_STAGGER = 0.025;
const ROLL_BLUR = "blur(6px)";

const CASCADE_LETTER_VARIANTS: Variants = {
  initial: { opacity: 0, y: "105%", filter: ROLL_BLUR },
  animate: (delay: number = 0) => ({
    opacity: 1,
    y: "0%",
    filter: "blur(0px)",
    transition: { ...SPRING_SWAP, delay },
  }),
  exit: (delay: number = 0) => ({
    opacity: 0,
    y: "-105%",
    filter: ROLL_BLUR,
    transition: { duration: 0.16, ease: EASE_OUT, delay: delay * 0.5 },
  }),
};

const FADE_VARIANTS: Variants = {
  initial: { opacity: 0, y: "0%", filter: "blur(0px)" },
  animate: { opacity: 1, y: "0%", filter: "blur(0px)", transition: { duration: 0.15 } },
  exit: { opacity: 0, transition: { duration: 0.15 } },
};

const ICON_VARIANTS: Variants = {
  initial: { opacity: 0, width: 0, scale: 0.7, filter: ROLL_BLUR },
  animate: {
    opacity: 1,
    width: "1.5rem",
    scale: 1,
    filter: "blur(0px)",
    transition: SPRING_SWAP,
  },
  exit: {
    opacity: 0,
    width: 0,
    scale: 0.7,
    filter: ROLL_BLUR,
    transition: { duration: 0.16, ease: EASE_OUT },
  },
};

function IconSlot({ children }: { children: ReactNode }) {
  const reduce = useReducedMotion();
  return (
    <motion.span
      variants={ICON_VARIANTS}
      initial={reduce ? { opacity: 0 } : "initial"}
      animate={reduce ? { opacity: 1 } : "animate"}
      exit={reduce ? { opacity: 0 } : "exit"}
      transition={reduce ? { duration: 0.15 } : undefined}
      className="inline-grid shrink-0 place-items-center overflow-hidden"
    >
      {children}
    </motion.span>
  );
}

function TextSlot({ value, label }: { value: string; label: string }) {
  const reduce = useReducedMotion();
  const measureRef = useRef<HTMLSpanElement>(null);
  const [width, setWidth] = useState<number>();
  const letters = label.split("");

  useLayoutEffect(() => {
    const element = measureRef.current;
    if (!element) return;
    const measure = () => setWidth(element.offsetWidth || undefined);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <motion.span
      initial={false}
      animate={{ width }}
      transition={reduce ? { duration: 0 } : SPRING_SWAP}
      className="relative inline-block overflow-hidden whitespace-nowrap align-bottom"
    >
      <span ref={measureRef} aria-hidden className="invisible inline-block whitespace-nowrap">
        {letters.map((letter, index) => (
          <span key={index} className="inline-block whitespace-pre">
            {letter}
          </span>
        ))}
      </span>

      <span className="sr-only">{label}</span>
      <AnimatePresence initial={false}>
        <motion.span
          key={value}
          aria-hidden
          initial="initial"
          animate="animate"
          exit="exit"
          className="absolute left-0 top-0 inline-block whitespace-pre"
        >
          {letters.map((letter, index) => (
            <motion.span
              key={index}
              custom={reduce ? 0 : index * CASCADE_STAGGER}
              variants={reduce ? FADE_VARIANTS : CASCADE_LETTER_VARIANTS}
              className="inline-block whitespace-pre will-change-[opacity,filter,transform]"
            >
              {letter}
            </motion.span>
          ))}
        </motion.span>
      </AnimatePresence>
    </motion.span>
  );
}

export function StatefulButton({
  state,
  children,
  loadingText,
  successText,
  errorText,
  disabled,
  className,
  ...rest
}: StatefulButtonProps) {
  const reduce = useReducedMotion();
  const isBusy = state === "loading";
  const text = {
    idle: children,
    loading: loadingText,
    success: successText,
    error: errorText,
  }[state];

  return (
    <motion.button
      type="button"
      disabled={disabled || isBusy}
      aria-busy={isBusy}
      whileTap={{ scale: reduce ? 1 : 0.98 }}
      transition={SPRING_PRESS}
      className={cn(
        "inline-flex h-12 items-center justify-center gap-2 bg-primary px-6 text-base font-semibold text-primary-foreground select-none outline-none",
        "transition-colors hover:bg-foreground hover:text-background focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
        "disabled:pointer-events-none disabled:bg-muted disabled:text-muted-foreground",
        className,
      )}
      {...rest}
    >
      <span
        aria-live="polite"
        className="relative inline-flex items-center justify-center overflow-hidden"
      >
        <AnimatePresence initial={false}>
          {state === "loading" ? (
            <IconSlot key="loading">
              <Loader2 className="h-4 w-4 animate-spin" />
            </IconSlot>
          ) : null}
          {state === "success" ? (
            <IconSlot key="success">
              <Check className="h-4 w-4" />
            </IconSlot>
          ) : null}
          {state === "error" ? (
            <IconSlot key="error">
              <X className="h-4 w-4" />
            </IconSlot>
          ) : null}
        </AnimatePresence>

        <TextSlot value={`${state}-${text}`} label={text} />
      </span>
    </motion.button>
  );
}
