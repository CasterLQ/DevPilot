import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { SESSION_COOKIE } from "@/lib/server/session";

export default async function ProtectedLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const session = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!session) redirect("/login");
  return children;
}
