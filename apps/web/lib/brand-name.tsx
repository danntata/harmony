"use client";

import { createContext, useContext } from "react";

/* The tenant's brand name, for client components.
 *
 * The layout fetches it server-side and hands it to AppShell. Everything
 * inside the shell reads it from props, but the pre-auth surfaces render
 * *bare* — outside the rail and topbar — and were hardcoding "Harmony
 * Capital". A rebranded tenant therefore saw the wrong name on the sign-in
 * screen, which is the first thing anyone sees.
 *
 * A context rather than a fetch: the value is already on the server render,
 * so asking the API again would only buy a flash of the default name.
 */

const BrandNameContext = createContext("Harmony Capital");

export function BrandNameProvider({
  value,
  children,
}: {
  value: string;
  children: React.ReactNode;
}) {
  return (
    <BrandNameContext.Provider value={value}>{children}</BrandNameContext.Provider>
  );
}

export function useBrandName(): string {
  return useContext(BrandNameContext);
}
