"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, ChevronDown, LogOut, Menu, X } from "lucide-react";
import { Tabs, TabsList, TabsTrigger } from "@/components/motion/tabs";
import { ThemeToggle } from "@/components/motion/theme-toggle";
import { Drawer } from "@/components/motion/drawer";
import { MorphPopover, MorphPopoverContent, MorphPopoverTrigger } from "@/components/motion/popover-morph";
import { Button } from "@/components/ui/button";
import { useLanguage } from "@/components/language-provider";
import { authChangeEvent, clearAuthSession, getAuthSession, type AuthSession } from "@/lib/auth";
import { AppLogo } from "@/components/dynamic-logo";

export function AppHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const { language, setLanguage } = useLanguage();
  const [session, setSession] = useState<AuthSession | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [isScrolled, setIsScrolled] = useState(false);
  const [isDesktop, setIsDesktop] = useState(false);

  useEffect(() => {
    const syncSession = () => setSession(getAuthSession());
    syncSession();
    window.addEventListener(authChangeEvent, syncSession);
    window.addEventListener("storage", syncSession);
    return () => {
      window.removeEventListener(authChangeEvent, syncSession);
      window.removeEventListener("storage", syncSession);
    };
  }, []);

  useEffect(() => {
    const updateScrollState = () => setIsScrolled(window.scrollY > 8);
    updateScrollState();
    window.addEventListener("scroll", updateScrollState, { passive: true });
    return () => window.removeEventListener("scroll", updateScrollState);
  }, []);

  useEffect(() => {
    const checkScreen = () => setIsDesktop(window.innerWidth >= 1024);
    checkScreen();
    window.addEventListener("resize", checkScreen);
    return () => window.removeEventListener("resize", checkScreen);
  }, []);

  useEffect(() => {
    if (isDesktop) setMobileMenuOpen(false);
  }, [isDesktop]);

  const handleLogout = () => {
    clearAuthSession();
    setMobileMenuOpen(false);
    router.replace("/");
  };

  const navRules = [
    { tab: "/", match: (pathname: string) => pathname === "/" },
    { tab: "/library", match: (pathname: string) => pathname.startsWith("/library") },
  ];
  const activeTab = navRules.find((rule) => rule.match(pathname))?.tab || "";

  const navigate = (href: string) => router.push(href);
  
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!isDesktop) setOpen(false);
  }, [isDesktop]);

  return (
    <header className={`sticky top-0 z-40 px-4 pt-3 transition-[background-color,backdrop-filter,box-shadow] duration-300 max-lg:px-0 max-lg:pt-0 ${isScrolled ? "max-lg:bg-background/85 max-lg:shadow-sm max-lg:backdrop-blur-2xl" : "max-lg:bg-transparent max-lg:shadow-none max-lg:backdrop-blur-none"}`}>
      <div className="relative mx-auto flex h-[66px] max-w-[1240px] items-center justify-between gap-3 rounded-[22px] border border-border/80 bg-background/85 px-3 shadow-[0_8px_36px_-28px_rgba(24,24,27,0.28)] backdrop-blur-xl sm:px-5 max-lg:h-[58px] max-lg:rounded-none max-lg:border-transparent max-lg:bg-transparent max-lg:px-3 max-lg:shadow-none max-lg:backdrop-blur-none">
        <Link className="relative z-10 flex shrink-0 items-center gap-2.5 max-lg:absolute max-lg:left-1/2 max-lg:-translate-x-1/2" href="/" aria-label="KAI home">
          <AppLogo className="size-9 max-lg:size-8" />
          <span className="block text-[20px] font-bold tracking-[-0.05em]">KAI</span>
        </Link>

        {isDesktop && (
        <div className="absolute left-1/2 top-1/2 hidden -translate-x-1/2 -translate-y-1/2 lg:block">
          <Tabs
            value={activeTab}
            onValueChange={navigate}
            variant="pill"
          >
            <TabsList className="gap-0.5 bg-muted p-0.5" wrapperClassName="w-auto">
              <TabsTrigger value="/" className="cursor-pointer px-5">Translate</TabsTrigger>
              <TabsTrigger value="/library" className="cursor-pointer px-5">Library</TabsTrigger>
            </TabsList>
          </Tabs>
        </div>
      )}

        <div className="hidden shrink-0 items-center gap-1.5 lg:flex lg:gap-2">
          {isDesktop && (
            <Tabs
              value={language}
              onValueChange={(value) => setLanguage(value === "ID" ? "ID" : "EN")}
              variant="pill"
              className="shrink-0"
            >
              <TabsList className="gap-0.5 bg-muted p-0.5" wrapperClassName="w-auto">
                <TabsTrigger value="ID" className="cursor-pointer px-3.5 py-1.5 text-sm font-medium leading-5">ID</TabsTrigger>
                <TabsTrigger value="EN" className="cursor-pointer px-3.5 py-1.5 text-sm font-medium leading-5">EN</TabsTrigger>
              </TabsList>
            </Tabs>
          )}

          <ThemeToggle
            variant="circle-blur"
            start="bottom-up"
            className="cursor-pointer size-9 rounded-full bg-muted p-0 text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
            iconClassName="size-4.5 stroke-[2.25]"
          />

          {session ? (
            isDesktop ? (
              <MorphPopover open={open} onOpenChange={setOpen}>
                <MorphPopoverTrigger>
                  <button
                    type="button"
                    className="flex h-9 cursor-pointer items-center gap-1.5 rounded-full bg-muted px-2.5 text-sm font-medium transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span className="grid size-6 place-items-center rounded-full bg-primary text-[10px] font-bold text-primary-foreground">
                      {session.user.username.slice(0, 1).toUpperCase()}
                    </span>
                    <span className="hidden max-w-24 truncate sm:inline">
                      {session.user.username}
                    </span>
                    <ChevronDown
                      className={`size-3.5 text-muted-foreground transition-transform duration-200 ${
                        open ? "rotate-180" : ""
                      }`}
                    />
                  </button>
                </MorphPopoverTrigger>

                <MorphPopoverContent side="top" align="end" className="w-56 p-2 bg-muted" sideOffset={8} shadow={true} >
                  <p className="truncate px-3 py-2 text-xs text-muted-foreground border-b border-border mb-1">
                    {session.user.email}
                  </p>
                  <button
                    type="button"
                    className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm text-destructive hover:bg-destructive/10 transition-colors disabled:opacity-60"
                    onClick={() => {
                      setOpen(false);
                      handleLogout();
                    }}
                  >
                    <LogOut className="size-4" />
                    Log out
                  </button>
                </MorphPopoverContent>
              </MorphPopover>
            ) : null
          ) : (
            <div className="flex items-center gap-1">
              <Button
                asChild
                variant="ghost"
                className="hidden h-9 rounded-full bg-muted px-3 text-sm hover:bg-muted sm:inline-flex"
              >
                <Link href="/login">Log in</Link>
              </Button>
              <Button asChild className="h-9 rounded-full px-3 text-sm sm:px-4">
                <Link href="/register">
                  <span className="hidden sm:inline">Get started</span>
                  <span className="sm:hidden">Join</span>
                  <ArrowRight className="ml-0.5 size-3.5" />
                </Link>
              </Button>
            </div>
          )}
        </div>

        <button
          type="button"
          aria-label="Open navigation menu"
          onClick={() => setMobileMenuOpen(true)}
          className="cursor-pointer absolute left-3 z-10 grid size-9 place-items-center rounded-full transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden"
        >
          <Menu className="size-5" />
        </button>
        <Drawer
          open={mobileMenuOpen}
          onOpenChange={setMobileMenuOpen}
          side="left"
          ariaLabel="KAI navigation menu"
          className="w-[min(88vw,360px)] p-0"
        >
          <div className="flex items-center justify-between border-b border-border/70 px-5 py-4">
            <div className="flex items-center gap-2.5">
              <AppLogo className="size-8" />
              <span className="text-sm font-semibold">KAI</span>
            </div>
            <Button type="button" variant="ghost" size="icon" aria-label="Close menu" className="cursor-pointer rounded-full" onClick={() => setMobileMenuOpen(false)}>
              <X />
            </Button>
          </div>

          <div className="flex flex-1 flex-col gap-6 overflow-y-auto p-5">
            <nav className="flex flex-col gap-2" aria-label="Main navigation">
              <Link
                href="/"
                onClick={() => setMobileMenuOpen(false)}
                aria-current={activeTab === "/" ? "page" : undefined}
                className={`rounded-2xl px-4 py-3 text-sm font-semibold transition-colors ${activeTab === "/" ? "bg-primary text-primary-foreground" : "bg-muted text-foreground hover:bg-muted"}`}
              >
                Translate
              </Link>
              <Link
                href="/library"
                onClick={() => setMobileMenuOpen(false)}
                aria-current={activeTab === "/library" ? "page" : undefined}
                className={`rounded-2xl px-4 py-3 text-sm font-semibold transition-colors ${activeTab === "/library" ? "bg-primary text-primary-foreground" : "bg-muted text-foreground hover:bg-muted"}`}
              >
                Library
              </Link>
            </nav>

            <div className="border-t border-border/70 pt-6">
              <div className="flex flex-col gap-2">
                <div
                  onClick={() => setLanguage(language === "ID" ? "EN" : "ID")}
                  className="flex h-[44px] shrink-0 cursor-pointer items-center justify-between rounded-2xl bg-muted px-4 text-sm font-semibold transition-colors hover:bg-muted"
                >
                  <span className="text-sm font-semibold">Language</span>
                  <div className="shrink-0" onClick={(e) => e.stopPropagation()}>
                    <Tabs
                      value={language}
                      onValueChange={(value) => setLanguage(value === "ID" ? "ID" : "EN")}
                      variant="pill"
                      className="shrink-0"
                    >
                      <TabsList className="gap-0.5 bg-background p-0.5" wrapperClassName="w-auto">
                        <TabsTrigger value="ID" className="cursor-pointer px-3.5 py-1.5 text-xs font-semibold">ID</TabsTrigger>
                        <TabsTrigger value="EN" className="cursor-pointer px-3.5 py-1.5 text-xs font-semibold">EN</TabsTrigger>
                      </TabsList>
                    </Tabs>
                  </div>
                </div>

                <div
                  onClick={() => {
                    const themeButton = document.querySelector('header button[aria-label*="theme"], header button:has(svg.lucide-sun, svg.lucide-moon)') as HTMLButtonElement;
                    themeButton?.click();
                  }}
                  className="group flex h-[44px] shrink-0 cursor-pointer items-center justify-between rounded-2xl bg-muted px-4 text-sm font-semibold transition-colors hover:bg-muted"
                >
                  <span className="text-sm font-semibold">Appearance</span>
                  <div className="pointer-events-none shrink-0">
                    <ThemeToggle
                      variant="circle-blur"
                      start="bottom-up"
                      className="size-9 rounded-full bg-background p-0 text-muted-foreground transition-colors group-hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      iconClassName="size-4 stroke-[2.25]"
                    />
                  </div>
                </div>
              </div>
            </div>

            <div className="mt-auto flex flex-col gap-2 border-t border-border/70 pt-6">
              {session ? (
                <>
                  <div className="px-1 pb-2">
                    <p className="text-sm font-semibold">{session.user.username}</p>
                    <p className="mt-0.5 truncate text-xs text-muted-foreground">{session.user.email}</p>
                  </div>
                  <Button
                    className="cursor-pointer h-11 justify-start rounded-2xl bg-muted px-4 text-sm font-semibold text-destructive hover:bg-destructive/10 hover:text-destructive"
                    onClick={handleLogout}
                  >
                    <LogOut className="size-4" /> Log out
                  </Button>
                </>
              ) : (
                <>
                  <Button
                    asChild
                    variant="ghost"
                    className="h-11 justify-start rounded-2xl bg-muted px-4 text-sm font-semibold hover:bg-muted"
                  >
                    <Link href="/login" onClick={() => setMobileMenuOpen(false)}>Log in</Link>
                  </Button>
                  <Button
                    asChild
                    className="h-11 justify-between rounded-2xl px-4 text-sm font-semibold"
                  >
                    <Link href="/register" onClick={() => setMobileMenuOpen(false)}>
                      Get started <ArrowRight className="size-4" />
                    </Link>
                  </Button>
                </>
              )}
            </div>
          </div>
        </Drawer>
      </div>
    </header>
  );
}