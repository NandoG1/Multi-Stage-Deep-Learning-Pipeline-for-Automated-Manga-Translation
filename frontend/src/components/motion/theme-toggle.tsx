"use client";

import { Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import { ActionSwapIcon } from "@/components/motion/action-swap";
import { useCopy } from "@/components/language-provider";
import { cn } from "@/lib/utils";

const VT_STYLE_ID = "kai-theme-toggle-vt";

const VT_CSS = `
html[data-theme-vt]::view-transition-old(root) {
  animation: none;
  mix-blend-mode: normal;
}
html[data-theme-vt]::view-transition-new(root) {
  mix-blend-mode: normal;
  animation: theme-reveal 400ms ease-out;
}
@keyframes theme-reveal {
  from { clip-path: inset(100% 0 0 0); }
  to   { clip-path: inset(0 0 0 0); }
}
`;

export function useThemeToggle() {
  const { setTheme, resolvedTheme } = useTheme();
  const reduce = useReducedMotion() ?? false;
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  useEffect(() => {
    if (document.getElementById(VT_STYLE_ID)) return;
    const el = document.createElement("style");
    el.id = VT_STYLE_ID;
    el.textContent = VT_CSS;
    document.head.appendChild(el);
  }, []);
  const isDark = mounted && resolvedTheme === "dark";

  const toggle = () => {
    const next = isDark ? "light" : "dark";

    if (reduce || !("startViewTransition" in document)) {
      setTheme(next);
      return;
    }

    const root = document.documentElement;
    root.dataset.themeVt = "";
    document.startViewTransition(() => setTheme(next)).finished.finally(() => {
      delete root.dataset.themeVt;
    });
  };

  return { isDark, mounted, toggle };
}

export function ThemeToggle({
  className,
  iconClassName,
}: {
  className?: string;
  iconClassName?: string;
}) {
  const { isDark, mounted, toggle } = useThemeToggle();
  const copy = useCopy();

  return (
    <button
      type="button"
      aria-label={mounted && isDark ? copy.nav.switchToLight : copy.nav.switchToDark}
      onClick={toggle}
      className={cn("flex items-center justify-center", className)}
    >
      {mounted ? (
        <ActionSwapIcon value={isDark ? "dark" : "light"} className={iconClassName}>
          {isDark ? (
            <Sun className={iconClassName} />
          ) : (
            <Moon className={iconClassName} />
          )}
        </ActionSwapIcon>
      ) : (
        <span className={iconClassName} aria-hidden="true" />
      )}
    </button>
  );
}
