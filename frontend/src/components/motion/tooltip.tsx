"use client";

import { autoUpdate, computePosition, flip, offset, shift } from "@floating-ui/dom";
import { AnimatePresence, motion, useIsPresent, useReducedMotion } from "motion/react";
import {
  cloneElement,
  type ReactElement,
  type ReactNode,
  type Ref,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { EASE_OUT } from "@/lib/ease";
import { cn } from "@/lib/utils";

const CLOSE_DELAY_MS = 80;

export function Tooltip({
  content,
  children,
  delay = 100,
  className,
}: {
  content: ReactNode;
  children: ReactElement<{ ref?: Ref<HTMLElement>; "aria-describedby"?: string }>;
  delay?: number;
  className?: string;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [trigger, setTrigger] = useState<HTMLElement | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const schedule = useCallback((next: boolean, wait: number) => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = wait > 0 ? setTimeout(() => setOpen(next), wait) : null;
    if (wait <= 0) setOpen(next);
  }, []);

  useEffect(() => {
    if (!trigger) return;
    let pressed = false;
    const onEnter = (event: PointerEvent) => {
      if (event.pointerType !== "touch" && !pressed) schedule(true, delay);
    };
    const onLeave = () => {
      pressed = false;
      schedule(false, CLOSE_DELAY_MS);
    };
    const onDown = () => {
      pressed = true;
      schedule(false, 0);
    };
    const onFocus = () => {
      if (trigger.matches(":focus-visible")) schedule(true, 0);
    };
    const onBlur = () => schedule(false, 0);
    trigger.addEventListener("pointerenter", onEnter);
    trigger.addEventListener("pointerleave", onLeave);
    trigger.addEventListener("pointerdown", onDown);
    trigger.addEventListener("focusin", onFocus);
    trigger.addEventListener("focusout", onBlur);
    return () => {
      trigger.removeEventListener("pointerenter", onEnter);
      trigger.removeEventListener("pointerleave", onLeave);
      trigger.removeEventListener("pointerdown", onDown);
      trigger.removeEventListener("focusin", onFocus);
      trigger.removeEventListener("focusout", onBlur);
      schedule(false, 0);
    };
  }, [delay, schedule, trigger]);

  useEffect(() => {
    if (!open) return;
    const close = () => schedule(false, 0);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("blur", close);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("blur", close);
    };
  }, [open, schedule]);

  return (
    <>
      {cloneElement(children, {
        ref: setTrigger,
        "aria-describedby": open ? id : undefined,
      })}
      {trigger
        ? createPortal(
            <AnimatePresence>
              {open ? (
                <TooltipSurface
                  key="tooltip"
                  id={id}
                  anchor={trigger}
                  className={className}
                  onPointerEnter={() => schedule(true, 0)}
                  onPointerLeave={() => schedule(false, CLOSE_DELAY_MS)}
                >
                  {content}
                </TooltipSurface>
              ) : null}
            </AnimatePresence>,
            document.body,
          )
        : null}
    </>
  );
}

function TooltipSurface({
  id,
  anchor,
  children,
  className,
  onPointerEnter,
  onPointerLeave,
}: {
  id: string;
  anchor: HTMLElement;
  children: ReactNode;
  className?: string;
  onPointerEnter: () => void;
  onPointerLeave: () => void;
}) {
  const reduce = useReducedMotion();
  const present = useIsPresent();
  const ref = useRef<HTMLSpanElement>(null);
  const closed = { opacity: 0, scale: reduce ? 1 : 0.94 };

  useLayoutEffect(() => {
    const floating = ref.current;
    if (!floating) return;
    return autoUpdate(anchor, floating, () => {
      void computePosition(anchor, floating, {
        strategy: "fixed",
        placement: "top",
        middleware: [offset(8), flip({ padding: 8 }), shift({ padding: 8 })],
      }).then(({ x, y, placement }) => {
        floating.style.left = `${x}px`;
        floating.style.top = `${y}px`;
        floating.style.setProperty(
          "--tooltip-origin",
          placement === "top" ? "center bottom" : "center top",
        );
      });
    });
  }, [anchor]);

  return (
    <span
      ref={ref}
      className="pointer-events-none fixed left-0 top-0 z-[9999] w-max max-w-[calc(100vw-16px)]"
    >
      <motion.span
        id={id}
        role="tooltip"
        initial={closed}
        animate={{ opacity: 1, scale: 1, transition: { duration: 0.18, ease: EASE_OUT } }}
        exit={{ ...closed, transition: { duration: 0.12, ease: EASE_OUT } }}
        style={{
          transformOrigin: "var(--tooltip-origin, center)",
          pointerEvents: present ? "auto" : "none",
        }}
        onPointerEnter={onPointerEnter}
        onPointerLeave={onPointerLeave}
        className={cn(
          "block max-w-[min(20rem,calc(100vw-16px))] whitespace-normal break-words border border-foreground bg-foreground px-2 py-1 text-xs font-medium text-background",
          className,
        )}
      >
        {children}
      </motion.span>
    </span>
  );
}
