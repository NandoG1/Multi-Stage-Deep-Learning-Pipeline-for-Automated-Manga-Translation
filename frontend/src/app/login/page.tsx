"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  AnimatedToastStack,
  useAnimatedToastStack,
} from "@/components/motion/animated-toast-stack";
import { SignInForm } from "@/components/motion/signin-form";
import { useCopy, useLanguage } from "@/components/language-provider";
import { apiRequest } from "@/lib/api";
import { saveAuthSession, type AuthSession } from "@/lib/auth";
import { localizeError } from "@/lib/translate-copy";

export default function LoginPage() {
  const router = useRouter();
  const { language } = useLanguage();
  const copy = useCopy();
  const text = copy.auth;
  const loginRequired = copy.translate.loginRequired;
  // Kept as the thrown error, not its text, so the message follows the
  // language switch instead of freezing in the language it failed in.
  const [failure, setFailure] = useState<unknown>(null);
  const [formKey, setFormKey] = useState(0);
  const { toasts, showToast, dismissToast } = useAnimatedToastStack();

  useEffect(() => {
    return () => {
      setFailure(null);
      setFormKey((k) => k + 1);
    };
  }, [])

  useEffect(() => {
    const url = new URL(window.location.href);
    if (url.searchParams.get("notice") !== "login-required") return;
    showToast({ title: loginRequired, status: "info" });
    url.searchParams.delete("notice");
    window.history.replaceState(
      window.history.state,
      "",
      `${url.pathname}${url.search}${url.hash}`,
    );
  }, [loginRequired, showToast]);

  return (
    <main className="flex flex-1 items-center justify-center px-4 py-12">
      <SignInForm
        key={formKey}
        errorMessage={
          failure ? localizeError(failure, language, text.loginFailed) : undefined
        }
        onSubmit={async (values) => {
          setFailure(null);
          try {
            const response = await apiRequest<AuthSession>("/kai/authentication/login", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                email: values.email,
                password: values.password,
              }),
            });
            saveAuthSession(response);
            const next = new URLSearchParams(window.location.search).get("next");
            const destination =
              next?.startsWith("/") &&
              !next.startsWith("//") &&
              !next.includes("\\")
                ? next
                : "/";
            router.push(destination);
          } catch (err) {
            setFailure(err);
            throw err;
          }
        }}
        footer={
          <>
            {text.noAccount}{" "}
            <Link
              href="/register"
              className="font-semibold text-foreground underline decoration-primary decoration-2 underline-offset-4 outline-none transition-colors hover:text-primary focus-visible:text-primary"
            >
              {copy.nav.signUp}
            </Link>
          </>
        }
      />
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
