"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { BookOpen, Plus } from "lucide-react";
import {
  MangaLibrary,
  type SortField,
  type SortOrder,
} from "@/components/library/manga-library";
import {
  AnimatedToastStack,
  useAnimatedToastStack,
} from "@/components/motion/animated-toast-stack";
import { Button } from "@/components/ui/button";
import { useLanguage } from "@/components/language-provider";
import { authChangeEvent, getAuthSession, type AuthSession } from "@/lib/auth";
import { translateCopy } from "@/lib/translate-copy";

export default function LibraryPage() {
  const { language } = useLanguage();
  const [session, setSession] = useState<AuthSession | null>(null);
  const [sort, setSort] = useState<{ by: SortField; order: SortOrder }>({
    by: "title",
    order: "asc",
  });
  const { toasts, showToast, dismissToast } = useAnimatedToastStack();
  const isIndonesian = language === "ID";

  useEffect(() => {
    const syncSession = () => {
      setSession(getAuthSession());
      const params = new URLSearchParams(window.location.search);
      const requestedSort = params.get("sort_by");
      setSort({
        by:
          requestedSort === "created_date" || requestedSort === "page_count"
            ? requestedSort
            : "title",
        order: params.get("order") === "desc" ? "desc" : "asc",
      });
    };
    syncSession();
    window.addEventListener(authChangeEvent, syncSession);
    window.addEventListener("storage", syncSession);
    return () => {
      window.removeEventListener(authChangeEvent, syncSession);
      window.removeEventListener("storage", syncSession);
    };
  }, []);

  useEffect(() => {
    const url = new URL(window.location.href);
    if (url.searchParams.get("notice") !== "manga-added") return;
    showToast({ title: translateCopy[language].mangaAdded, status: "success" });
    url.searchParams.delete("notice");
    window.history.replaceState(
      window.history.state,
      "",
      `${url.pathname}${url.search}${url.hash}`,
    );
  }, [language, showToast]);

  return (
    <main className="mx-auto w-full max-w-[1240px] flex-1 px-5 pb-20 pt-14 sm:px-8 sm:pt-20">
      <div className="flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-primary">
            KAI · {isIndonesian ? "RUANG BACA" : "YOUR READING SPACE"}
          </p>
          <h1 className="mt-3 text-5xl font-semibold tracking-[-0.07em]">
            {isIndonesian ? "Perpustakaan" : "Your library"}
          </h1>
          <p className="mt-3 text-sm text-muted-foreground">
            {isIndonesian
              ? "Semua manga yang kamu simpan, di satu tempat."
              : "Every manga you save, all in one place."}
          </p>
        </div>
        {session && (
          <Button asChild className="h-10 w-fit rounded-full px-4">
            <Link href="/">
              <Plus /> {isIndonesian ? "Terjemahkan & tambah manga" : "Translate & add manga"}
            </Link>
          </Button>
        )}
      </div>

      {!session ? (
        <section className="mt-10 flex min-h-64 flex-col items-center justify-center rounded-[28px] border border-dashed border-border bg-card px-6 text-center">
          <span className="grid size-12 place-items-center rounded-2xl bg-muted">
            <BookOpen className="size-5 text-muted-foreground" />
          </span>
          <h2 className="mt-4 text-lg font-semibold">
            {isIndonesian
              ? "Masuk untuk melihat perpustakaanmu"
              : "Sign in to see your library"}
          </h2>
          <p className="mt-1 max-w-sm text-sm text-muted-foreground">
            {isIndonesian
              ? "Masuk atau buat akun untuk menyimpan manga milikmu."
              : "Sign in or create an account to keep your manga together."}
          </p>
          <Button asChild className="mt-5 rounded-full">
            <Link href="/login">{isIndonesian ? "Masuk" : "Sign in"}</Link>
          </Button>
        </section>
      ) : (
        <MangaLibrary
          accessToken={session.accessToken}
          language={language}
          initialSortBy={sort.by}
          initialSortOrder={sort.order}
        />
      )}
      <AnimatedToastStack
        toasts={toasts}
        onDismiss={dismissToast}
        position="top-center"
        placement="fixed"
        classNames={{ root: "!top-[68px] lg:!top-[90px]" }}
        portal
      />
    </main>
  );
}
