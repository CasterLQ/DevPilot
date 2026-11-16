import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { SESSION_COOKIE } from "@/lib/server/session";
import { readWebSession } from "@/lib/server/web-session-store";

export default async function ProtectedLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const session = readWebSession((await cookies()).get(SESSION_COOKIE)?.value);
  if (!session) redirect("/login");
  return children;
}
