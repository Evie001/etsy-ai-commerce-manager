"use client";

import { createContext, useContext } from "react";
import { Any } from "@/lib/api";

export type Me = { user: Any; onboarded: boolean; simple: boolean; workspace: "live" | "simulation"; currency: string; mode: string; emergency_stop: boolean; live_actions_enabled: boolean; live_latch: boolean };
export const MeCtx = createContext<Me | null>(null);
export const useMe = () => useContext(MeCtx)!;
