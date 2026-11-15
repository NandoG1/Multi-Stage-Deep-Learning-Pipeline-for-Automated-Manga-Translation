"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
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
import { useCopy, useLanguage } from "@/components/language-provider";
import { authChangeEvent, getAuthSession, type AuthSession } from "@/lib/auth";

export default function LibraryPage() {
  const { language } = useLanguage();
  const copy = useCopy();
  const text = copy.library;
  const mangaAdded = copy.translate.mangaAdded;
  const [session, setSession] = useState<AuthSession | null>(null);
  const [sort, setSort] = useState<{ by: SortField; order: SortOrder }>({
    by: "title",
    order: "asc",
  });
  const { toasts, showToast, dismissToast } = useAnimatedToastStack();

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
    showToast({ title: mangaAdded, status: "success" });
    url.searchParams.delete("notice");
    window.history.replaceState(
      window.history.state,
      "",
      `${url.pathname}${url.search}${url.hash}`,
    );
  }, [mangaAdded, showToast]);

  return (
    <main className="mx-auto w-full max-w-[1200px] flex-1 px-4 pb-20 pt-8 sm:px-8 sm:pt-14">
      <div className="flex flex-col justify-between gap-5 border-b-2 border-foreground pb-6 sm:flex-row sm:items-end">
        <div>
          <h1 className="lettering text-[clamp(2rem,6vw,3rem)]">{text.heading}</h1>
          <p className="mt-3 text-base text-muted-foreground">{text.subheading}</p>
        </div>
        {session && (
          <Button asChild size="lg" className="w-fit">
            <Link href="/">
              <Plus /> {text.translateAdd}
            </Link>
          </Button>
        )}
      </div>

      {!session ? (
        <section className="tone mt-8 flex min-h-72 flex-col items-center justify-center border-2 border-foreground px-6 py-10 text-center">
          <div className="max-w-md border-2 border-foreground bg-card px-6 py-7">
            <h2 className="text-lg font-bold">{text.signedOutTitle}</h2>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              {text.signedOutDescription}
            </p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              <Button asChild size="lg">
                <Link href="/login">{copy.nav.logIn}</Link>
              </Button>
              <Button asChild size="lg" variant="outline">
                <Link href="/register">{copy.nav.signUp}</Link>
              </Button>
            </div>
          </div>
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
        classNames={{ root: "!top-[76px]" }}
        portal
      />
    </main>
  );
}
