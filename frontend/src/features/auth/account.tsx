"use client";
import { confirmAction } from "@/components/confirmation";
import {PasswordInput} from "@/components/ui/password-input";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useAuth } from "./auth-context";

export function AccountPage() {
  const { user, changePassword, logoutAll } = useAuth();
  const [current, setCurrent] = useState(""), [replacement, setReplacement] = useState(""), [repeat, setRepeat] = useState(""), [pending, setPending] = useState(false), [error, setError] = useState<string | null>(null);
  async function change(event: React.FormEvent<HTMLFormElement>) { event.preventDefault(); if (!(await confirmAction("Change password and sign out every session?"))) return; setPending(true); setError(null); try { await changePassword(current, replacement); } catch (failure) { setError(failure instanceof Error ? failure.message : "Password change failed."); } finally { setPending(false); } }
  async function all() { if (!(await confirmAction("Sign out all sessions, including this one?"))) return; setPending(true); setError(null); try { await logoutAll(); } catch (failure) { setError(failure instanceof Error ? failure.message : "Could not sign out all sessions."); } finally { setPending(false); } }
  return <div className="space-y-5"><h2 className="text-2xl font-bold">My account</h2><Card className="space-y-2"><h3 className="font-semibold">Profile</h3><p>Name: {user?.full_name}</p><p>Username: {user?.username}</p><p>Email: {user?.email}</p><p>Role: {user?.role}</p></Card><Card className="space-y-3"><h3 className="font-semibold">Change password</h3><p className="text-sm text-muted">A successful change ends every session. Sign in again with the new password.</p><form onSubmit={event => void change(event)} className="grid max-w-md gap-3"><label className="text-sm">Current password<PasswordInput autoComplete="current-password" value={current} onChange={e => setCurrent(e.target.value)} required /></label><label className="text-sm">New password<PasswordInput autoComplete="new-password" minLength={12} maxLength={128} value={replacement} onChange={e => setReplacement(e.target.value)} required /></label><label className="text-sm">Repeat new password<PasswordInput autoComplete="new-password" value={repeat} onChange={e => setRepeat(e.target.value)} required /></label><Button type="submit" disabled={pending || replacement.length < 12 || replacement !== repeat}>Change password</Button></form></Card><Card className="space-y-3"><h3 className="font-semibold">Sessions</h3><Button variant="outline" disabled={pending} onClick={() => void all()}>Log out all sessions</Button></Card>{error && <p role="alert" className="text-sm text-red-700">{error}</p>}</div>;
}
