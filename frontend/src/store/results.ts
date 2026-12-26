import { create } from "zustand";

type ResultState = {
  lastType: string | null;
  lastSystem: string | null;
  lastResult: unknown;
  setResult: (type: string, system: string, result: unknown) => void;
  clear: () => void;
};

export const useResultsStore = create<ResultState>((set) => ({
  lastType: null,
  lastSystem: null,
  lastResult: null,
  setResult: (type, system, result) => set({ lastType: type, lastSystem: system, lastResult: result }),
  clear: () => set({ lastType: null, lastSystem: null, lastResult: null }),
}));
