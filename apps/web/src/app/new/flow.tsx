"use client";

// New user flow (SPEC.md section 11.4): four questions one at a time, then the account.
// Answers are kept in sessionStorage so a reload does not lose them. The password never is.

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Intro } from "@/components/Intro";
import { Ring } from "@/components/Ring";
import { ApiError, api } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

type Answers = { shop_name: string; work_description: string; machines: string; biggest_time_loss: string };
type Account = { email: string; display_name: string; password: string };
const STORE = "rf-new-shop";
const EMPTY: Answers = { shop_name: "", work_description: "", machines: "", biggest_time_loss: "" };

type Saved = { step: number; answers: Partial<Answers> };

function loadSaved(): Saved | null {
  try {
    return JSON.parse(sessionStorage.getItem(STORE) ?? "null") as Saved | null;
  } catch {
    return null;
  }
}

// Rendered only in the browser (see page.tsx), so sessionStorage can be read on first render.
export function NewShopFlow() {
  const t = messages();
  const qs = t.newShop.questions;
  const router = useRouter();
  const saved = useState(loadSaved)[0];
  const [step, setStep] = useState(Math.min(Math.max(saved?.step ?? 0, 0), qs.length)); // 0..3 questions, 4 account
  const [answers, setAnswers] = useState<Answers>({ ...EMPTY, ...saved?.answers });
  const [account, setAccount] = useState<Account>({ email: "", display_name: "", password: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [kick, setKick] = useState(0);
  const [flip, setFlip] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    sessionStorage.setItem(STORE, JSON.stringify({ step, answers }));
  }, [step, answers]);

  useEffect(() => {
    input.current?.focus({ preventScroll: true });
  }, [step]);

  const shop = answers.shop_name.trim();
  const energy = step < qs.length ? 0.45 + step * 0.13 : 0.98;

  function go(next: number) {
    setErrors({});
    setFlip((f) => !f);
    setStep(next);
  }

  function answer(e: FormEvent) {
    e.preventDefault();
    if (step === 0 && !shop) {
      setErrors({ shop_name: errorText("shop_name_required") });
      return;
    }
    setKick((k) => k + 1);
    go(step + 1);
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    try {
      await api("/auth/new-shop", { method: "POST", body: { ...answers, ...account } });
      sessionStorage.removeItem(STORE);
      router.replace("/home");
    } catch (err) {
      const found: Record<string, string> = {};
      if (err instanceof ApiError && err.fields.length) {
        for (const f of err.fields) found[f.field] = errorText(f.code);
      } else if (err instanceof ApiError && err.code === "email_taken") {
        found.email = errorText("email_taken");
      } else {
        found.form = errorText(err instanceof ApiError ? err.code : "unknown");
      }
      setErrors(found);
      setBusy(false);
      if (found.shop_name) go(0);
    }
  }

  if (step < qs.length) {
    const q = qs[step]!;
    const key = q.key as keyof Answers;
    return (
      <Intro energy={energy} kick={kick}>
        <form onSubmit={answer} style={{ display: "flex", flexDirection: "column", gap: 30 }}>
          <div className="quiet">{t.newShop.count(step + 1, qs.length)}</div>
          <div key={`${step}-${flip}`} className="appear" style={{ display: "flex", flexDirection: "column", gap: 26 }}>
            <label htmlFor="q" className="h1" style={{ maxWidth: 560 }}>{q.text(shop)}</label>
            <input id="q" ref={input} className="input-line" type="text" autoComplete="off" maxLength={key === "shop_name" ? 200 : 4000}
              value={answers[key]} placeholder={q.hint}
              aria-invalid={errors[key] ? true : undefined} aria-describedby={errors[key] ? "q-error" : undefined}
              onChange={(e) => {
                setKick((k) => k + 1);
                setErrors({});
                setAnswers({ ...answers, [key]: e.target.value });
              }}
              style={{ maxWidth: 560 }} />
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, minHeight: 44 }}>
              {q.chips.map((c) => (
                <button key={c} type="button" className="chip" aria-pressed={answers[key] === c}
                  onClick={() => { setKick((k) => k + 1); setAnswers({ ...answers, [key]: c }); }}>
                  {c}
                </button>
              ))}
            </div>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
            <button type="submit" className="btn btn-main">{t.common.continue}</button>
            {step === 0
              ? <Link href="/" className="btn-link" style={{ display: "inline-flex", alignItems: "center" }}>{t.common.back}</Link>
              : <button type="button" className="btn-link" onClick={() => go(step - 1)}>{t.common.back}</button>}
            {errors[key] && <span id="q-error" role="alert" className="error">{errors[key]}</span>}
          </div>
        </form>
      </Intro>
    );
  }

  const field = (name: keyof Account, label: string, type: string, autoComplete: string, hint?: string) => (
    <label className="field">
      {label}
      <input className="input" type={type} autoComplete={autoComplete} required value={account[name]}
        aria-invalid={errors[name] ? true : undefined}
        aria-describedby={errors[name] || hint ? `${name}-note` : undefined}
        onChange={(e) => { setKick((k) => k + 1); setAccount({ ...account, [name]: e.target.value }); }} />
      {(errors[name] || hint) && (
        <span id={`${name}-note`} role={errors[name] ? "alert" : undefined} className={errors[name] ? "error" : "quiet"}>
          {errors[name] ?? hint}
        </span>
      )}
    </label>
  );

  return (
    <Intro energy={busy ? 1 : energy} kick={kick}>
      <form onSubmit={create} className="appear" style={{ maxWidth: 440, display: "flex", flexDirection: "column", gap: 20 }}>
        <div className="quiet">{t.newShop.count(qs.length, qs.length)}</div>
        <div>
          <h1>{t.newShop.accountTitle}</h1>
          <p className="quiet" style={{ margin: "8px 0 0" }}>{t.newShop.accountLead(shop)}</p>
        </div>
        {field("email", t.newShop.email, "email", "username")}
        {field("display_name", t.newShop.name, "text", "name")}
        {field("password", t.newShop.password, "password", "new-password", t.newShop.passwordHint)}
        {errors.form && <p role="alert" className="error" style={{ margin: 0 }}>{errors.form}</p>}
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
          <button type="submit" className="btn btn-main" disabled={busy}>
            {busy ? <><Ring label={t.newShop.working} /> {t.newShop.working}</> : t.newShop.submit}
          </button>
          <button type="button" className="btn-link" onClick={() => go(qs.length - 1)} disabled={busy}>{t.common.back}</button>
        </div>
      </form>
    </Intro>
  );
}
