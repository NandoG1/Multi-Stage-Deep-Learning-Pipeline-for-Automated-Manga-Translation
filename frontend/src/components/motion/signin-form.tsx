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
import { StatefulButton } from "@/components/motion/button";
import { Input } from "@/components/motion/input";
import type { Copy } from "@/lib/translate-copy";
import { cn } from "@/lib/utils";

export type SignInStatus = "idle" | "loading" | "success" | "error";

export type SignInValues = {
  email: string;
  password: string;
};

export type SignInErrors = Partial<Record<keyof SignInValues, string>>;

export type SignInFormClassNames = {
  root?: string;
  header?: string;
  title?: string;
  description?: string;
  fields?: string;
  submit?: string;
  footer?: string;
};

export interface SignInFormProps {
  /** Controlled values. Omit for uncontrolled. */
  values?: SignInValues;
  defaultValues?: Partial<SignInValues>;
  onValuesChange?: (values: SignInValues) => void;
  /** Called with valid values only. Return a promise to drive the button state. */
  onSubmit?: (values: SignInValues) => void | Promise<void>;
  /** Replace the built-in rules — return a message per invalid field. */
  validate?: (values: SignInValues) => SignInErrors;
  /** Controlled submit state. Omit to let the form track it. */
  status?: SignInStatus;
  /** Form-level failure message, shown above the submit button. */
  errorMessage?: string;
  /** Heading, description and button label default to the dictionary's. */
  title?: ReactNode;
  description?: ReactNode;
  submitLabel?: string;
  footer?: ReactNode;
  className?: string;
  classNames?: SignInFormClassNames;
}

const EMPTY_VALUES: SignInValues = {
  email: "",
  password: "",
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function defaultValidate(values: SignInValues, text: Copy["auth"]): SignInErrors {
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

export function SignInForm({
  values: valuesProp,
  defaultValues,
  onValuesChange,
  onSubmit,
  validate,
  status: statusProp,
  errorMessage,
  title,
  description,
  submitLabel,
  footer,
  className,
  classNames,
}: SignInFormProps) {
  const reduce = useReducedMotion();
  const baseId = useId();
  const copy = useCopy();
  const text = copy.auth;
  const heading = title ?? text.loginTitle;
  const summary = description ?? text.loginDescription;

  const controlled = valuesProp !== undefined;
  const [internalValues, setInternalValues] = useState<SignInValues>({
    ...EMPTY_VALUES,
    ...defaultValues,
  });
  const values = controlled ? valuesProp : internalValues;

  const [internalStatus, setInternalStatus] = useState<SignInStatus>("idle");
  const status = statusProp ?? internalStatus;

  const [revealPassword, setRevealPassword] = useState(false);

  const [touched, setTouched] = useState<Partial<Record<keyof SignInValues, boolean>>>(
    {},
  );

  const errors = useMemo(
    () => (validate ? validate(values) : defaultValidate(values, text)),
    [values, validate, text],
  );

  const setValue = useCallback(
    <K extends keyof SignInValues>(key: K, next: SignInValues[K]) => {
      const nextValues = { ...values, [key]: next };
      if (!controlled) {
        setInternalValues(nextValues);
        if (statusProp === undefined) {
          setInternalStatus((current) =>
            current === "success" || current === "error" ? "idle" : current,
          );
        }
      }
      onValuesChange?.(nextValues);
    },
    [controlled, onValuesChange, statusProp, values],
  );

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
    if (!onSubmit) return;

    if (statusProp === undefined) setInternalStatus("loading");
    try {
      await onSubmit(values);
      if (statusProp === undefined) setInternalStatus("success");
    } catch {
      if (statusProp === undefined) setInternalStatus("error");
    }
  };

  const formErrorId = `${baseId}-form-error`;

  return (
    <form
      noValidate
      onSubmit={handleSubmit}
      className={cn(
        "panel flex w-full max-w-sm flex-col gap-5 p-6 sm:p-7",
        className,
        classNames?.root,
      )}
    >
      {heading || summary ? (
        <div className={cn("flex flex-col gap-2", classNames?.header)}>
          {heading ? (
            <h1 className={cn("lettering text-2xl text-foreground", classNames?.title)}>
              {heading}
            </h1>
          ) : null}
          {summary ? (
            <p
              className={cn(
                "text-sm leading-6 text-muted-foreground",
                classNames?.description,
              )}
            >
              {summary}
            </p>
          ) : null}
        </div>
      ) : null}

      <div className={cn("flex flex-col gap-1", classNames?.fields)}>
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
        size="lg"
        state={status}
        loadingText={text.loggingIn}
        successText={text.loggedIn}
        errorText={copy.common.tryAgain}
        aria-describedby={errorMessage ? formErrorId : undefined}
        className={cn("w-full", classNames?.submit)}
      >
        {submitLabel ?? text.loginSubmit}
      </StatefulButton>

      {footer ? (
        <div
          className={cn(
            "border-t border-border pt-4 text-sm text-muted-foreground",
            classNames?.footer,
          )}
        >
          {footer}
        </div>
      ) : null}
    </form>
  );
}
