import { create } from "zustand";

export type Basis = "reliability" | "availability";
type ResultState = {
  basis: Basis;
  setBasis: (basis: Basis) => void;
  lastType: string | null;
  lastSystem: string | null;
  lastResult: unknown;
  setResult: (type: string, system: string, result: unknown) => void;
  clear: () => void;
};

export const useResultsStore = create<ResultState>((set) => ({
  basis: "availability",
  setBasis: basis => set({basis}),
  lastType: null,
  lastSystem: null,
  lastResult: null,
  setResult: (type, system, result) => set({ basis:"availability", lastType: type, lastSystem: system, lastResult: result }),
  clear: () => set({ lastType: null, lastSystem: null, lastResult: null }),
}));
