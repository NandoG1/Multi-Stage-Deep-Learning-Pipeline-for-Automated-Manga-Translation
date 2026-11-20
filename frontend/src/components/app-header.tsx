"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ChevronDown, LogOut, Menu, Moon, Sun, X } from "lucide-react";
import { Tabs, TabsList, TabsTrigger } from "@/components/motion/tabs";
import { ThemeToggle, useThemeToggle } from "@/components/motion/theme-toggle";
import { Drawer } from "@/components/motion/drawer";
import { MorphPopover, MorphPopoverContent, MorphPopoverTrigger } from "@/components/motion/popover-morph";
import { Button } from "@/components/ui/button";
import { useCopy, useLanguage } from "@/components/language-provider";
import { authChangeEvent, clearAuthSession, getAuthSession, type AuthSession } from "@/lib/auth";
import { AppLogo } from "@/components/dynamic-logo";
import { cn } from "@/lib/utils";

const ICON_BUTTON =
  "grid size-9 place-items-center text-foreground outline-none transition-colors hover:bg-foreground hover:text-background focus-visible:ring-2 focus-visible:ring-ring";

function LanguageSwitch({ label }: { label: string }) {
  const { language, setLanguage } = useLanguage();
  return (
    <Tabs
      value={language}
      onValueChange={(value) => setLanguage(value === "ID" ? "ID" : "EN")}
      variant="pill"
      className="shrink-0"
    >
      <TabsList wrapperClassName="w-auto" aria-label={label}>
        <TabsTrigger value="ID" className="h-[34px] px-3 py-0">ID</TabsTrigger>
        <TabsTrigger value="EN" className="h-[34px] px-3 py-0">EN</TabsTrigger>
      </TabsList>
    </Tabs>
  );
}

/** Light and dark side by side, built like the language switch next to it. */
function ThemeSwitch({
  label,
  isDark,
  onToggle,
}: {
  label: string;
  isDark: boolean;
  onToggle: () => void;
}) {
  const text = useCopy().nav;
  const value = isDark ? "dark" : "light";
  return (
    <Tabs
      value={value}
      onValueChange={(next) => {
        if (next !== value) onToggle();
      }}
      variant="pill"
      className="shrink-0"
    >
      <TabsList wrapperClassName="w-auto" aria-label={label}>
        <TabsTrigger
          value="light"
          className="h-[34px] px-3 py-0"
          aria-label={text.themeLight}
          title={text.themeLight}
        >
          <Sun className="size-4" />
        </TabsTrigger>
        <TabsTrigger
          value="dark"
          className="h-[34px] px-3 py-0"
          aria-label={text.themeDark}
          title={text.themeDark}
        >
          <Moon className="size-4" />
        </TabsTrigger>
      </TabsList>
    </Tabs>
  );
}

export function AppHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const copy = useCopy();
  const text = copy.nav;
  const [session, setSession] = useState<AuthSession | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [isDesktop, setIsDesktop] = useState(false);
  const theme = useThemeToggle({ variant: "rectangle", start: "bottom-up" });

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
    const checkScreen = () => setIsDesktop(window.innerWidth >= 1024);
    checkScreen();
    window.addEventListener("resize", checkScreen);
    return () => window.removeEventListener("resize", checkScreen);
  }, []);

  useEffect(() => {
    if (isDesktop) setMobileMenuOpen(false);
    else setAccountOpen(false);
  }, [isDesktop]);

  const handleLogout = () => {
    clearAuthSession();
    setMobileMenuOpen(false);
    router.replace("/");
  };

  const links = [
    { href: "/", label: text.translate, active: pathname === "/" },
    { href: "/library", label: text.library, active: pathname.startsWith("/library") },
  ];

  return (
    <header className="sticky top-0 z-40 border-b-2 border-foreground bg-background">
      <div className="relative mx-auto flex h-[60px] max-w-[1200px] items-center gap-8 px-4 sm:px-8">
        <button
          type="button"
          aria-label={text.openMenu}
          onClick={() => setMobileMenuOpen(true)}
          className={cn(ICON_BUTTON, "-ml-2 lg:hidden")}
        >
          <Menu className="size-5" />
        </button>

        <Link
          href="/"
          aria-label={text.home}
          className="flex shrink-0 items-center gap-2.5 outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-4 focus-visible:ring-offset-background max-lg:absolute max-lg:left-1/2 max-lg:-translate-x-1/2"
        >
          <AppLogo className="size-9" />
          <span className="lettering text-[1.35rem]">KAI</span>
        </Link>

        {/* The active page is marked by a block that sits on the header's own
            ink rule, like a tab cut into the edge of the page. */}
        <nav className="hidden h-full items-stretch lg:flex" aria-label={text.main}>
          {links.map((link) => (
            <Link
              key={link.href}
              href={link.href}
              aria-current={link.active ? "page" : undefined}
              className={cn(
                "relative flex items-center px-4 text-sm font-semibold outline-none transition-colors focus-visible:bg-muted",
                link.active
                  ? "text-foreground after:absolute after:inset-x-0 after:-bottom-0.5 after:h-[5px] after:bg-primary"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {link.label}
            </Link>
          ))}
        </nav>

        <div className="ml-auto hidden shrink-0 items-center gap-2 lg:flex">
          {isDesktop && <LanguageSwitch label={text.language} />}

          <ThemeToggle
            variant="rectangle"
            start="bottom-up"
            className={cn(ICON_BUTTON, "border border-foreground")}
            iconClassName="size-[18px]"
          />

          {session ? (
            isDesktop ? (
              <MorphPopover open={accountOpen} onOpenChange={setAccountOpen}>
                <MorphPopoverTrigger>
                  <button
                    type="button"
                    aria-label={text.account}
                    className="flex h-9 items-center gap-2 border border-foreground pl-1.5 pr-2 text-sm font-semibold outline-none transition-colors hover:bg-foreground hover:text-background focus-visible:ring-2 focus-visible:ring-ring aria-expanded:bg-foreground aria-expanded:text-background"
                  >
                    <span className="grid size-6 place-items-center bg-primary text-xs font-bold text-primary-foreground">
                      {session.user.username.slice(0, 1).toUpperCase()}
                    </span>
                    <span className="max-w-28 truncate">{session.user.username}</span>
                    <ChevronDown
                      className={cn(
                        "size-3.5 transition-transform duration-200",
                        accountOpen && "rotate-180",
                      )}
                    />
                  </button>
                </MorphPopoverTrigger>

                <MorphPopoverContent side="bottom" align="end" className="w-60 p-0" sideOffset={6}>
                  <p className="truncate border-b border-border px-3 py-2.5 text-xs text-muted-foreground">
                    {session.user.email}
                  </p>
                  <button
                    type="button"
                    className="flex min-h-10 w-full items-center gap-2 px-3 text-left text-sm font-semibold text-destructive outline-none transition-colors hover:bg-destructive hover:text-background focus-visible:bg-destructive focus-visible:text-background"
                    onClick={() => {
                      setAccountOpen(false);
                      handleLogout();
                    }}
                  >
                    <LogOut className="size-4" />
                    {text.logOut}
                  </button>
                </MorphPopoverContent>
              </MorphPopover>
            ) : null
          ) : (
            <div className="flex items-center gap-2">
              <Button asChild variant="outline">
                <Link href="/login">{text.logIn}</Link>
              </Button>
              <Button asChild className="border-foreground">
                <Link href="/register">{text.signUp}</Link>
              </Button>
            </div>
          )}
        </div>

        <Drawer
          open={mobileMenuOpen}
          onOpenChange={setMobileMenuOpen}
          side="left"
          ariaLabel={text.menu}
          className="w-[min(88vw,360px)] p-0"
        >
          <div className="flex h-[60px] shrink-0 items-center justify-between border-b-2 border-foreground pl-5 pr-3">
            <div className="flex items-center gap-2.5">
              <AppLogo className="size-8" />
              <span className="lettering text-lg">KAI</span>
            </div>
            <button
              type="button"
              aria-label={text.closeMenu}
              className={ICON_BUTTON}
              onClick={() => setMobileMenuOpen(false)}
            >
              <X className="size-5" />
            </button>
          </div>

          <div className="flex flex-1 flex-col overflow-y-auto">
            <nav className="flex flex-col" aria-label={text.main}>
              {links.map((link) => (
                <Link
                  key={link.href}
                  href={link.href}
                  onClick={() => setMobileMenuOpen(false)}
                  aria-current={link.active ? "page" : undefined}
                  className={cn(
                    "flex h-14 items-center border-b border-border px-5 text-base font-semibold outline-none transition-colors focus-visible:bg-muted",
                    link.active
                      ? "border-l-[6px] border-l-primary pl-3.5 text-foreground"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {link.label}
                </Link>
              ))}
            </nav>

            <div className="flex h-14 items-center justify-between border-b border-border px-5">
              <span className="text-sm font-semibold">{text.language}</span>
              <LanguageSwitch label={text.language} />
            </div>

            <div className="flex h-14 items-center justify-between border-b border-border px-5">
              <span className="text-sm font-semibold">{text.appearance}</span>
              <ThemeSwitch
                label={text.appearance}
                isDark={theme.isDark}
                onToggle={theme.toggle}
              />
            </div>

            <div className="mt-auto flex flex-col gap-2 border-t-2 border-foreground p-5">
              {session ? (
                <>
                  <div className="pb-2">
                    <p className="truncate text-sm font-semibold">{session.user.username}</p>
                    <p className="mt-0.5 truncate text-xs text-muted-foreground">{session.user.email}</p>
                  </div>
                  <Button variant="destructive" size="lg" onClick={handleLogout}>
                    <LogOut /> {text.logOut}
                  </Button>
                </>
              ) : (
                <>
                  <Button asChild variant="outline" size="lg">
                    <Link href="/login" onClick={() => setMobileMenuOpen(false)}>{text.logIn}</Link>
                  </Button>
                  <Button asChild size="lg" className="border-foreground">
                    <Link href="/register" onClick={() => setMobileMenuOpen(false)}>{text.signUp}</Link>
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
