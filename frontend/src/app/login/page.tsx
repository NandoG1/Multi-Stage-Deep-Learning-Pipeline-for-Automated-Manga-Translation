"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  AnimatedToastStack,
  useAnimatedToastStack,
} from "@/components/motion/animated-toast-stack";
import { SignInForm } from "@/components/motion/signin-form";
import { useLanguage } from "@/components/language-provider";
import { apiRequest } from "@/lib/api";
import { saveAuthSession, type AuthSession } from "@/lib/auth";
import { translateCopy } from "@/lib/translate-copy";

export default function LoginPage() {
  const router = useRouter();
  const { language } = useLanguage();
  const [error, setError] = useState<string>();
  const [formKey, setFormKey] = useState(0);
  const { toasts, showToast, dismissToast } = useAnimatedToastStack();

  useEffect(() => {
    return () => {
      setError(undefined);
      setFormKey((k) => k + 1);
    };
  }, [])

  useEffect(() => {
    const url = new URL(window.location.href);
    if (url.searchParams.get("notice") !== "login-required") return;
    showToast({
      title: translateCopy[language].loginRequired,
      status: "info",
    });
    url.searchParams.delete("notice");
    window.history.replaceState(
      window.history.state,
      "",
      `${url.pathname}${url.search}${url.hash}`,
    );
  }, [language, showToast]);

  return (
    <div className="flex flex-1 items-center justify-center py-12 px-4">
      <SignInForm
        key={formKey}
        title="Welcome back to KAI"
        description="Enter your credentials to access your manga library."
        submitLabel="Log in"
        errorMessage={error}
        onSubmit={async (values) => {
          setError(undefined);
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
            const message = err instanceof Error ? err.message : "Invalid email or password.";
            setError(message);
            throw err;
          }
        }}
        footer={
          <>
            Don&apos;t have an account?{" "}
            <Link
              href="/register"
              className="font-medium text-foreground underline underline-offset-4 hover:text-primary transition-colors"
            >
              Sign up
            </Link>
          </>
        }
      />
      <AnimatedToastStack
        toasts={toasts}
        onDismiss={dismissToast}
        position="top-center"
        placement="fixed"
        classNames={{ root: "!top-[68px] lg:!top-[90px]" }}
        portal
      />
    </div>
  );
}