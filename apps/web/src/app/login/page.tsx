"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { Intro } from "@/components/Intro";
import { Ring } from "@/components/Ring";
import { ApiError, api } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

export default function Login() {
  const t = messages();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/auth/login", { method: "POST", body: { email, password } });
      router.replace("/home");
    } catch (err) {
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
      setBusy(false);
    }
  }

  return (
    <Intro>
      <form onSubmit={submit} className="appear" style={{ maxWidth: 400, display: "flex", flexDirection: "column", gap: 20 }}>
        <h1>{t.login.title}</h1>
        <label className="field">
          {t.login.email}
          <input className="input" type="email" autoComplete="username" required value={email}
            onChange={(e) => setEmail(e.target.value)} placeholder="you@yourshop.com" />
        </label>
        <label className="field">
          {t.login.password}
          <input className="input" type="password" autoComplete="current-password" required value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <p role="alert" className="error" style={{ margin: 0 }}>{error}</p>}
        <button type="submit" className="btn btn-main" disabled={busy}>
          {busy ? <><Ring label={t.login.working} /> {t.login.working}</> : t.login.submit}
        </button>
        <Link href="/" className="btn-link" style={{ alignSelf: "center", display: "inline-flex", alignItems: "center" }}>
          {t.common.back}
        </Link>
      </form>
    </Intro>
  );
}
