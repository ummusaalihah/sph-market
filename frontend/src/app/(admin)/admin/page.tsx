"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/features/auth/auth-context";
import { loginDestination } from "@/features/auth/destination";
export default function StaffEntry() {
  const { user } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (user) router.replace(loginDestination("", user.permissions));
  }, [user, router]);
  return <p role="status">Opening your workspace…</p>;
}
