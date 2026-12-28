"use client";

import { Eye, EyeOff, Lock, Mail } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  type FormEvent,
  type ReactNode,
  useCallback,
  useId,
  useMemo,
  useState,
} from "react";
import { useCopy } from "@/components/language-provider";
import { type ButtonState, StatefulButton } from "@/components/motion/stateful-button";
import { Input } from "@/components/motion/input";
import type { Copy } from "@/lib/translate-copy";

type SignInValues = {
  email: string;
  password: string;
};

type SignInErrors = Partial<Record<keyof SignInValues, string>>;

interface SignInFormProps {
  onSubmit: (values: SignInValues) => Promise<void>;
  errorMessage?: string;
  footer: ReactNode;
}

const EMPTY_VALUES: SignInValues = {
  email: "",
  password: "",
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function validate(values: SignInValues, text: Copy["auth"]): SignInErrors {
  const errors: SignInErrors = {};

  if (!values.email.trim()) {
    errors.email = text.emailRequired;
  } else if (!EMAIL_PATTERN.test(values.email)) {
    errors.email = text.emailInvalid;
  }

  if (!values.password) {
    errors.password = text.passwordRequired;
  }

  return errors;
}

export function SignInForm({ onSubmit, errorMessage, footer }: SignInFormProps) {
  const reduce = useReducedMotion();
  const baseId = useId();
  const copy = useCopy();
  const text = copy.auth;

  const [values, setValues] = useState<SignInValues>(EMPTY_VALUES);
  const [status, setStatus] = useState<ButtonState>("idle");
  const [revealPassword, setRevealPassword] = useState(false);

  const [touched, setTouched] = useState<Partial<Record<keyof SignInValues, boolean>>>(
    {},
  );

  const errors = useMemo(() => validate(values, text), [values, text]);

  const setValue = (key: keyof SignInValues, next: string) => {
    setValues((current) => ({ ...current, [key]: next }));
    setStatus((current) =>
      current === "success" || current === "error" ? "idle" : current,
    );
  };

  const touch = useCallback((key: keyof SignInValues) => {
    setTouched((prev) => (prev[key] ? prev : { ...prev, [key]: true }));
  }, []);

  const shownError = (key: keyof SignInValues) =>
    touched[key] ? errors[key] : undefined;

  const isValid = (key: keyof SignInValues) =>
    Boolean(touched[key]) && !errors[key] && Boolean(values[key]);

  const isSubmitting = status === "loading";

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    setTouched({
      email: true,
      password: true,
    });

    if (Object.keys(errors).length > 0) return;
    setStatus("loading");
    try {
      await onSubmit(values);
      setStatus("success");
    } catch {
      setStatus("error");
    }
  };

  const formErrorId = `${baseId}-form-error`;

  return (
    <form
      noValidate
      onSubmit={handleSubmit}
      className="panel flex w-full max-w-sm flex-col gap-5 p-6 sm:p-7"
    >
      <div className="flex flex-col gap-2">
        <h1 className="lettering text-2xl text-foreground">{text.loginTitle}</h1>
        <p className="text-sm leading-6 text-muted-foreground">{text.loginDescription}</p>
      </div>

      <div className="flex flex-col gap-1">
        <Input
          label={text.email}
          type="email"
          inputMode="email"
          autoComplete="email"
          placeholder={text.emailPlaceholder}
          leftIcon={<Mail />}
          disabled={isSubmitting}
          value={values.email}
          onChange={(next) => setValue("email", next)}
          onBlur={() => touch("email")}
          error={shownError("email")}
          reserveErrorLine
          success={isValid("email")}
        />

        <Input
          label={text.password}
          type={revealPassword ? "text" : "password"}
          autoComplete="current-password"
          placeholder={text.passwordPlaceholder}
          leftIcon={<Lock />}
          rightIcon={
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => setRevealPassword((prev) => !prev)}
              aria-label={revealPassword ? text.hidePassword : text.showPassword}
              aria-pressed={revealPassword}
              className="text-muted-foreground outline-none transition-colors hover:text-foreground focus-visible:text-foreground"
            >
              {revealPassword ? <EyeOff /> : <Eye />}
            </button>
          }
          disabled={isSubmitting}
          value={values.password}
          onChange={(next) => setValue("password", next)}
          onBlur={() => touch("password")}
          error={shownError("password")}
          reserveErrorLine
        />
      </div>

      <AnimatePresence initial={false}>
        {errorMessage ? (
          <motion.p
            id={formErrorId}
            role="alert"
            initial={reduce ? { opacity: 0 } : { opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={reduce ? { opacity: 0 } : { opacity: 0, y: -4 }}
            transition={{ duration: 0.2 }}
            className="border-l-4 border-destructive bg-destructive/10 px-3 py-2 text-sm text-destructive"
          >
            {errorMessage}
          </motion.p>
        ) : null}
      </AnimatePresence>

      <StatefulButton
        type="submit"
        state={status}
        loadingText={text.loggingIn}
        successText={text.loggedIn}
        errorText={copy.common.tryAgain}
        aria-describedby={errorMessage ? formErrorId : undefined}
        className="w-full"
      >
        {text.loginSubmit}
      </StatefulButton>

      <div className="border-t border-border pt-4 text-sm text-muted-foreground">
        {footer}
      </div>
    </form>
  );
}
