"use client";

import { Eye, EyeOff, Lock, Mail, User } from "lucide-react";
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
import { EASE_OUT, SPRING_LAYOUT } from "@/lib/ease";
import type { Copy } from "@/lib/translate-copy";
import { cn } from "@/lib/utils";

type SignUpValues = {
  name: string;
  email: string;
  password: string;
  confirmPassword: string;
};

type SignUpErrors = Partial<Record<keyof SignUpValues, string>>;

interface SignUpFormProps {
  onSubmit: (values: SignUpValues) => Promise<void>;
  errorMessage?: string;
  footer: ReactNode;
}

const EMPTY_VALUES: SignUpValues = {
  name: "",
  email: "",
  password: "",
  confirmPassword: "",
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const MIN_PASSWORD_LENGTH = 8;

const STRENGTH_COLORS = [
  "bg-destructive",
  "bg-destructive",
  "bg-amber-500",
  "bg-amber-400",
  "bg-(--color-success)",
] as const;

function passwordStrength(password: string): number {
  if (password.length < MIN_PASSWORD_LENGTH) return 0;

  let score = 1;
  if (password.length >= 12) score += 1;
  if (password.length >= 16) score += 1;

  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((pattern) =>
    pattern.test(password),
  ).length;
  if (classes >= 3) score += 1;

  return Math.min(score, 4);
}

function validate(values: SignUpValues, text: Copy["auth"]): SignUpErrors {
  const errors: SignUpErrors = {};

  if (!values.name.trim()) {
    errors.name = text.nameRequired;
  }

  if (!values.email.trim()) {
    errors.email = text.emailRequired;
  } else if (!EMAIL_PATTERN.test(values.email)) {
    errors.email = text.emailInvalid;
  }

  if (!values.password) {
    errors.password = text.passwordChoose;
  } else if (values.password.length < MIN_PASSWORD_LENGTH) {
    errors.password = text.passwordTooShort(MIN_PASSWORD_LENGTH);
  }

  if (!values.confirmPassword) {
    errors.confirmPassword = text.confirmRequired;
  } else if (values.confirmPassword !== values.password) {
    errors.confirmPassword = text.confirmMismatch;
  }

  return errors;
}

export function SignUpForm({ onSubmit, errorMessage, footer }: SignUpFormProps) {
  const reduce = useReducedMotion();
  const baseId = useId();
  const copy = useCopy();
  const text = copy.auth;

  const [values, setValues] = useState<SignUpValues>(EMPTY_VALUES);
  const [status, setStatus] = useState<ButtonState>("idle");
  const [revealPassword, setRevealPassword] = useState(false);

  const [touched, setTouched] = useState<Partial<Record<keyof SignUpValues, boolean>>>(
    {},
  );

  const errors = useMemo(() => validate(values, text), [values, text]);

  const setValue = (key: keyof SignUpValues, next: string) => {
    setValues((current) => ({ ...current, [key]: next }));
    setStatus((current) =>
      current === "success" || current === "error" ? "idle" : current,
    );
  };

  const touch = useCallback((key: keyof SignUpValues) => {
    setTouched((prev) => (prev[key] ? prev : { ...prev, [key]: true }));
  }, []);

  const shownError = (key: keyof SignUpValues) =>
    touched[key] ? errors[key] : undefined;

  const isValid = (key: keyof SignUpValues) =>
    Boolean(touched[key]) && !errors[key] && Boolean(values[key]);

  const strength = passwordStrength(values.password);
  const showStrength = values.password.length > 0;
  const isSubmitting = status === "loading";

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    setTouched({
      name: true,
      email: true,
      password: true,
      confirmPassword: true,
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
        <h1 className="lettering text-2xl text-foreground">{text.registerTitle}</h1>
        <p className="text-sm leading-6 text-muted-foreground">{text.registerDescription}</p>
      </div>

      <div className="flex flex-col gap-1">
        <Input
          label={text.name}
          autoComplete="username"
          placeholder={text.namePlaceholder}
          leftIcon={<User />}
          disabled={isSubmitting}
          value={values.name}
          onChange={(next) => setValue("name", next)}
          onBlur={() => touch("name")}
          error={shownError("name")}
          reserveErrorLine
          success={isValid("name")}
        />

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

        <div className="flex flex-col gap-2">
          <Input
            label={text.password}
            type={revealPassword ? "text" : "password"}
            autoComplete="new-password"
            placeholder={text.newPasswordPlaceholder}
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

          <AnimatePresence initial={false}>
            {showStrength ? (
              <motion.div
                initial={reduce ? { opacity: 0 } : { opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={reduce ? { opacity: 0 } : { opacity: 0, y: -4 }}
                transition={{ duration: 0.18, ease: EASE_OUT }}
                className="flex flex-col gap-1.5"
              >
                <div className="flex gap-1" aria-hidden>
                  {[0, 1, 2, 3].map((index) => (
                    <span
                      key={index}
                      className="h-1.5 flex-1 overflow-hidden bg-muted-foreground/20"
                    >
                      <motion.span
                        initial={false}
                        animate={{ scaleX: index < strength ? 1 : 0 }}
                        transition={reduce ? { duration: 0 } : SPRING_LAYOUT}
                        className={cn(
                          "block h-full w-full origin-left",
                          STRENGTH_COLORS[strength],
                        )}
                      />
                    </span>
                  ))}
                </div>
                <p
                  aria-live="polite"
                  className="text-xs text-muted-foreground"
                >
                  {text.strength}: {text.strengthLabels[strength]}
                </p>
              </motion.div>
            ) : null}
          </AnimatePresence>
        </div>

        <Input
          label={text.confirmPassword}
          type={revealPassword ? "text" : "password"}
          autoComplete="new-password"
          placeholder={text.confirmPasswordPlaceholder}
          leftIcon={<Lock />}
          disabled={isSubmitting}
          value={values.confirmPassword}
          onChange={(next) => setValue("confirmPassword", next)}
          onBlur={() => touch("confirmPassword")}
          error={shownError("confirmPassword")}
          reserveErrorLine
          success={isValid("confirmPassword")}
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
        loadingText={text.creatingAccount}
        successText={text.accountCreated}
        errorText={copy.common.tryAgain}
        aria-describedby={errorMessage ? formErrorId : undefined}
        className="w-full"
      >
        {text.registerSubmit}
      </StatefulButton>

      <div className="border-t border-border pt-4 text-sm text-muted-foreground">
        {footer}
      </div>
    </form>
  );
}
