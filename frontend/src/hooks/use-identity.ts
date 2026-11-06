"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname } from "next/navigation";
import { identityRequest } from "@/services/api-client";

export function useIdentity() {
  const pathname = usePathname();
  return useQuery({ queryKey: ["identity"], queryFn: identityRequest, enabled: pathname !== "/login", retry: false, staleTime: 30_000 });
}
