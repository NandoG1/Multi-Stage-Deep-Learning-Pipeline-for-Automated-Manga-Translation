"use client";
// beui.dev/components/motion/select

import { Check, ChevronDown } from "lucide-react";
import {
  AnimatePresence,
  motion,
} from "motion/react";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";

// Trigger and panel header share this row so the morph stays seamless.
const ROW = "flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-sm";

type MorphSelectPosition = {
  top: number;
  left: number;
  width: number;
  maxHeight: number;
};

interface MorphContextValue {
  value: string | undefined;
  open: boolean;
  setOpen: (open: boolean) => void;
  select: (value: string) => void;
  register: (value: string, label: string) => void;
  unregister: (value: string) => void;
  labelFor: (value: string | undefined) => string | undefined;
  placeholder: string;
  setPlaceholder: (p: string) => void;
  triggerId: string;
  listId: string;
  disabled: boolean;
  showIndicator: boolean;
  portal: boolean;
  position: MorphSelectPosition | null;
  setPosition: (position: MorphSelectPosition) => void;
}

const MorphContext = createContext<MorphContextValue | null>(null);

function useMorphContext(component: string) {
  const ctx = useContext(MorphContext);
  if (!ctx) throw new Error(`${component} must be used within <MorphSelect>`);
  return ctx;
}

export interface MorphSelectProps {
  value?: string;
  defaultValue?: string;
  onValueChange?: (value: string) => void;
  disabled?: boolean;
  showIndicator?: boolean;
  portal?: boolean;
  className?: string;
  children: ReactNode;
}

/** Composable select with a portaled menu that stays anchored while scrolling. */
export function MorphSelect({
  value,
  defaultValue,
  onValueChange,
  disabled = false,
  showIndicator = true,
  portal = false,
  className,
  children,
}: MorphSelectProps) {
  const baseId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<MorphSelectPosition | null>(null);
  const [internal, setInternal] = useState(defaultValue);
  // ref-counted: items render twice (hidden registrar + open panel), so a
  // label is only dropped once every copy with that value has unmounted.
  const [labels, setLabels] = useState<
    Map<string, { label: string; count: number }>
  >(new Map());
  const [placeholder, setPlaceholder] = useState("Select");

  const controlled = value !== undefined;
  const current = controlled ? value : internal;

  const select = useCallback(
    (next: string) => {
      if (!controlled) setInternal(next);
      onValueChange?.(next);
      setOpen(false);
    },
    [controlled, onValueChange],
  );

  const register = useCallback((v: string, label: string) => {
    setLabels((m) => {
      const next = new Map(m);
      next.set(v, { label, count: (m.get(v)?.count ?? 0) + 1 });
      return next;
    });
  }, []);
  const unregister = useCallback((v: string) => {
    setLabels((m) => {
      const entry = m.get(v);
      if (!entry) return m;
      const next = new Map(m);
      if (entry.count <= 1) next.delete(v);
      else next.set(v, { label: entry.label, count: entry.count - 1 });
      return next;
    });
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const onPointer = (e: PointerEvent) => {
      const target = e.target as Node;
      const panel = document.getElementById(`${baseId}-list`);
      if (
        rootRef.current &&
        !rootRef.current.contains(target) &&
        !panel?.contains(target)
      )
        setOpen(false);
    };
    const updatePosition = () => {
      const anchor = rootRef.current;
      if (!anchor) return;
      const rect = anchor.getBoundingClientRect();
      setPosition({
        top: rect.top,
        left: rect.left,
        width: rect.width,
        maxHeight: Math.max(120, window.innerHeight - rect.top - 16),
      });
    };
    const onScroll = () => updatePosition();
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onPointer);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", updatePosition);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("pointerdown", onPointer);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", updatePosition);
    };
  }, [baseId, open]);

  const ctx = useMemo<MorphContextValue>(
    () => ({
      value: current,
      open,
      setOpen,
      select,
      register,
      unregister,
      labelFor: (v) => (v === undefined ? undefined : labels.get(v)?.label),
      placeholder,
      setPlaceholder,
      triggerId: `${baseId}-trigger`,
      listId: `${baseId}-list`,
      disabled,
      showIndicator,
      portal,
      position,
      setPosition,
    }),
    [
      current,
      open,
      select,
      register,
      unregister,
      labels,
      placeholder,
      baseId,
      disabled,
      showIndicator,
      portal,
      position,
    ],
  );

  return (
    <MorphContext.Provider value={ctx}>
      <div ref={rootRef} className={cn("relative", className)}>
        {children}
      </div>
    </MorphContext.Provider>
  );
}

export interface MorphSelectValueProps {
  placeholder?: string;
  className?: string;
}

export function MorphSelectValue({
  placeholder,
  className,
}: MorphSelectValueProps) {
  const ctx = useMorphContext("MorphSelectValue");
  const setPlaceholder = ctx.setPlaceholder;
  // surface the placeholder so the morph header (rendered by content) matches
  useEffect(() => {
    if (placeholder) setPlaceholder(placeholder);
  }, [placeholder, setPlaceholder]);
  const label = ctx.labelFor(ctx.value);
  return (
    <span
      className={cn(label ? "text-foreground" : "text-muted-foreground", className)}
    >
      {label ?? placeholder ?? "Select"}
    </span>
  );
}

export interface MorphSelectTriggerProps {
  "aria-label"?: string;
  className?: string;
  children: ReactNode;
}

export function MorphSelectTrigger({
  "aria-label": ariaLabel,
  className,
  children,
}: MorphSelectTriggerProps) {
  const ctx = useMorphContext("MorphSelectTrigger");
  return (
    <>
      {/* invisible sizer reserves the closed height (the morph surface is
          absolute, so this keeps surrounding layout from shifting) */}
      <div
        aria-hidden
        inert
        className={cn(ROW, "invisible rounded-xl border border-border")}
      >
        {children}
        {ctx.showIndicator ? <ChevronDown className="h-4 w-4" /> : null}
      </div>

      <AnimatePresence initial={false} mode="popLayout">
        {!ctx.open ? (
          <motion.button
            key="trigger"
            type="button"
            id={ctx.triggerId}
            disabled={ctx.disabled}
            aria-label={ariaLabel}
            aria-haspopup="listbox"
            aria-expanded={ctx.open}
            aria-controls={ctx.listId}
            onClick={(event) => {
              if (ctx.portal) {
                const rect = event.currentTarget.getBoundingClientRect();
                ctx.setPosition({
                  top: rect.top,
                  left: rect.left,
                  width: rect.width,
                  maxHeight: Math.max(120, window.innerHeight - rect.top - 16),
                });
              }
              ctx.setOpen(true);
            }}
            transition={{ duration: 0 }}
            style={{ borderRadius: 12 }}
            className={cn(
              ROW,
              "absolute inset-x-0 top-0 border border-border bg-background text-foreground outline-none transition-colors",
              "hover:border-(--color-border-strong) focus-visible:ring-2 focus-visible:ring-foreground/20",
              "disabled:pointer-events-none disabled:opacity-50",
              className,
            )}
          >
            <motion.span className="min-w-0 flex-1 truncate">
              {children}
            </motion.span>
            {ctx.showIndicator ? (
              <motion.span className="text-muted-foreground">
                <ChevronDown className="h-4 w-4" />
              </motion.span>
            ) : null}
          </motion.button>
        ) : null}
      </AnimatePresence>
    </>
  );
}

export interface MorphSelectContentProps {
  className?: string;
  headerClassName?: string;
  headerValueClassName?: string;
  children: ReactNode;
}

export function MorphSelectContent({
  className,
  headerClassName,
  headerValueClassName,
  children,
}: MorphSelectContentProps) {
  const ctx = useMorphContext("MorphSelectContent");
  const label = ctx.labelFor(ctx.value);

  const panel = ctx.open ? (
    <motion.div
      key="panel"
      id={ctx.listId}
      role="listbox"
      aria-labelledby={ctx.triggerId}
      transition={{ duration: 0 }}
      style={{
        borderRadius: 12,
        visibility: ctx.portal && !ctx.position ? "hidden" : undefined,
        ...(ctx.portal && ctx.position
          ? {
              position: "fixed" as const,
              top: ctx.position.top,
              left: ctx.position.left,
              width: ctx.position.width,
              maxHeight: ctx.position.maxHeight,
            }
          : {}),
      }}
      className={cn(
        ctx.portal
          ? "fixed z-[120] overflow-hidden border border-border bg-background shadow-lg"
          : "absolute inset-x-0 top-0 z-30 overflow-hidden border border-border bg-background shadow-lg",
        className,
      )}
    >
      <motion.button
        type="button"
        aria-expanded
        onClick={() => ctx.setOpen(false)}
        className={cn(ROW, "outline-none", headerClassName)}
      >
        <span
          className={cn(
            "min-w-0 truncate",
            label ? "text-foreground" : "text-muted-foreground",
            headerValueClassName,
          )}
        >
          {label ?? ctx.placeholder}
        </span>
        {ctx.showIndicator ? (
          <motion.span
            animate={{ rotate: 180 }}
            transition={{ duration: 0 }}
            className="text-muted-foreground"
          >
            <ChevronDown className="h-4 w-4" />
          </motion.span>
        ) : null}
      </motion.button>

      <div className="h-px bg-border" />

      <motion.ul
        initial={false}
        className="max-h-[inherit] overflow-y-auto p-1"
      >
        {children}
      </motion.ul>
    </motion.div>
  ) : null;
  const panelPresence = (
    <AnimatePresence initial={false} mode="popLayout">
      {panel}
    </AnimatePresence>
  );

  return (
    <>
      {/* always-mounted, hidden — keeps item label registrations alive while
          closed so the trigger shows the selected value before first open */}
      <div className="hidden">{children}</div>

      {ctx.portal
        ? typeof document !== "undefined"
          ? createPortal(panelPresence, document.body)
          : null
        : panelPresence}
    </>
  );
}

export interface MorphSelectItemProps {
  value: string;
  disabled?: boolean;
  className?: string;
  children: ReactNode;
}

export function MorphSelectItem({
  value,
  disabled = false,
  className,
  children,
}: MorphSelectItemProps) {
  const ctx = useMorphContext("MorphSelectItem");
  const register = ctx.register;
  const unregister = ctx.unregister;
  const selected = ctx.value === value;
  const label = typeof children === "string" ? children : value;

  useLayoutEffect(() => {
    register(value, label);
    return () => unregister(value);
  }, [register, unregister, value, label]);

  return (
    <motion.li>
      <button
        type="button"
        role="option"
        aria-selected={selected}
        disabled={disabled}
        onClick={() => ctx.select(value)}
        className={cn(
          "flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm outline-none transition-colors",
          selected
            ? "bg-muted text-foreground"
            : "text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:bg-muted",
          "disabled:pointer-events-none disabled:opacity-50",
          className,
        )}
      >
        {children}
        {selected ? <Check className="h-3.5 w-3.5 shrink-0" /> : null}
      </button>
    </motion.li>
  );
}
