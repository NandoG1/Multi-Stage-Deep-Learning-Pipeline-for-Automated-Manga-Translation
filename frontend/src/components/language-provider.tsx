"use client";

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useSyncExternalStore,
  type ReactNode,
} from "react";

type Language = "EN" | "ID";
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
