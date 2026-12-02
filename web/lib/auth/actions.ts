"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { config } from "@/lib/config";
import { mintToken, TOKEN_COOKIE, TOKEN_TTL_SECONDS } from "./jwt";
import { findUserByKey } from "./users";

function safeNext(next: FormDataEntryValue | null): string {
  const n = typeof next === "string" ? next : "";
  // Only same-origin relative paths.
  return n.startsWith("/") && !n.startsWith("//") && !n.startsWith("/login") ? n : "/";
}

/** Dev login: mint a Supabase-shaped JWT for a demo user and store it in an httpOnly cookie. */
export async function signIn(formData: FormData) {
  const user = findUserByKey(String(formData.get("user") ?? ""));
  if (!user) redirect("/login?error=unknown-user");
  const token = await mintToken(user, config.jwtSecret);
  (await cookies()).set(TOKEN_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: TOKEN_TTL_SECONDS,
  });
  redirect(safeNext(formData.get("next")));
}

export async function signOut() {
  (await cookies()).delete(TOKEN_COOKIE);
  redirect("/login");
}
