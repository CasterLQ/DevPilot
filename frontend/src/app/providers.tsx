"use client";

import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useIdentity } from "@/hooks/use-identity";
import { useWorkspaceStore } from "@/stores/workspace-store";

function IdentityBoundary() {
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();
  const identity = useIdentity();
  const previous = useRef<{ userId: string; projectId: string } | undefined>(undefined);
  const setIdentity = useWorkspaceStore((state) => state.setIdentity);
  const reset = useWorkspaceStore((state) => state.reset);

  useEffect(() => {
    if (pathname === "/login") return;
    if (identity.data) {
      const projectIds = identity.data.projects.map((project) => project.project_id);
      const active = useWorkspaceStore.getState().projectId;
      const projectId = active && projectIds.includes(active) ? active : projectIds[0] ?? "";
      const prior = previous.current;
      if (prior && (prior.userId !== identity.data.user_id || prior.projectId !== projectId)) {
        queryClient.clear();
        queryClient.setQueryData(["identity"], identity.data);
      }
      setIdentity(identity.data.user_id, projectIds, projectId);
      previous.current = { userId: identity.data.user_id, projectId };
    }
  }, [identity.data, pathname, queryClient, setIdentity]);

  useEffect(() => {
    const expire = () => {
      queryClient.clear();
      reset();
      previous.current = undefined;
      if (pathname !== "/login") router.replace("/login?error=credentials");
    };
    window.addEventListener("devpilot:session-expired", expire);
    return () => window.removeEventListener("devpilot:session-expired", expire);
  }, [pathname, queryClient, reset, router]);

  useEffect(() => {
    if (identity.error && pathname !== "/login") {
      queryClient.clear();
      reset();
      if ("status" in identity.error && identity.error.status === 401) router.replace("/login?error=credentials");
    }
  }, [identity.error, pathname, queryClient, reset, router]);
  return null;
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, retry: false, refetchOnWindowFocus: false }, mutations: { retry: false } } }),
  );

  return <QueryClientProvider client={client}><IdentityBoundary />{children}</QueryClientProvider>;
}
