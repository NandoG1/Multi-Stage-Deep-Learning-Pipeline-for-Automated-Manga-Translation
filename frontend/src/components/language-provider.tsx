"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { translateCopy, type Copy, type Language } from "@/lib/translate-copy";

type LanguageContextValue = {
  language: Language;
  setLanguage: (language: Language) => void;
};

const LanguageContext = createContext<LanguageContextValue | null>(null);

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener("kai-language-change", onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener("kai-language-change", onChange);
  };
}

function getLanguageSnapshot(): Language {
  return window.localStorage.getItem("kai-language") === "ID" ? "ID" : "EN";
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const language = useSyncExternalStore(
    subscribe,
    getLanguageSnapshot,
    (): Language => "EN",
  );

  const setLanguage = useCallback((nextLanguage: Language) => {
    window.localStorage.setItem("kai-language", nextLanguage);
    window.dispatchEvent(new Event("kai-language-change"));
  }, []);

  // Screen readers and the browser's own translate prompt read this.
  useEffect(() => {
    document.documentElement.lang = language === "ID" ? "id" : "en";
  }, [language]);

  const value = useMemo(
    () => ({ language, setLanguage }),
    [language, setLanguage]
  );

  return (
    <LanguageContext.Provider value={value}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  const context = useContext(LanguageContext);
  if (!context) {
    throw new Error("useLanguage must be used within a LanguageProvider");
  }
  return context;
}

/** The interface text in the current language. */
export function useCopy(): Copy {
  return translateCopy[useLanguage().language];
}
