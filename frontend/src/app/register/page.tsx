"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { SignUpForm } from "@/components/motion/signup-form";
import { apiRequest } from "@/lib/api";
import { saveAuthSession, type AuthSession } from "@/lib/auth";

export default function RegisterPage() {
  const router = useRouter();
  const [error, setError] = useState<string>();
  const [formKey, setFormKey] = useState(0);
  
  useEffect(() => {
    return () => {
      setError(undefined);
      setFormKey((k) => k + 1);
    };
  }, [])

  return (
    <div className="flex flex-1 items-center justify-center py-12 px-4">
      <SignUpForm
        key={formKey}
        title="Create a new account"
        description=""
        submitLabel="Get started"
        strengthMeter={true}
        errorMessage={error}
        onSubmit={async (values) => {
          setError(undefined);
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
            const message = err instanceof Error ? err.message : "Registration failed.";
            setError(message);
            throw err;
          }
        }}
        footer={
          <>
            Already have an account?{" "}
            <Link
              href="/login"
              className="font-medium text-foreground underline underline-offset-4 hover:text-primary transition-colors"
            >
              Log in
            </Link>
          </>
        }
      />
    </div>
  );
}