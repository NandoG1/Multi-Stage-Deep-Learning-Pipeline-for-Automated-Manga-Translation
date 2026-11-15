"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { SignUpForm } from "@/components/motion/signup-form";
import { useCopy, useLanguage } from "@/components/language-provider";
import { apiRequest } from "@/lib/api";
import { saveAuthSession, type AuthSession } from "@/lib/auth";
import { localizeError } from "@/lib/translate-copy";

export default function RegisterPage() {
  const router = useRouter();
  const { language } = useLanguage();
  const copy = useCopy();
  const text = copy.auth;
  // Kept as the thrown error, not its text, so the message follows the
  // language switch instead of freezing in the language it failed in.
  const [failure, setFailure] = useState<unknown>(null);
  const [formKey, setFormKey] = useState(0);

  useEffect(() => {
    return () => {
      setFailure(null);
      setFormKey((k) => k + 1);
    };
  }, [])

  return (
    <main className="flex flex-1 items-center justify-center px-4 py-12">
      <SignUpForm
        key={formKey}
        strengthMeter={true}
        errorMessage={
          failure ? localizeError(failure, language, text.registerFailed) : undefined
        }
        onSubmit={async (values) => {
          setFailure(null);
          try {
            const response = await apiRequest<AuthSession>("/kai/authentication/register", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                username: values.name,
                email: values.email,
                password: values.password,
              }),
            });
            saveAuthSession(response);
            router.push("/");
          } catch (err) {
            setFailure(err);
            throw err;
          }
        }}
        footer={
          <>
            {text.haveAccount}{" "}
            <Link
              href="/login"
              className="font-semibold text-foreground underline decoration-primary decoration-2 underline-offset-4 outline-none transition-colors hover:text-primary focus-visible:text-primary"
            >
              {copy.nav.logIn}
            </Link>
          </>
        }
      />
    </main>
  );
}
