import { create } from "zustand";

type ResultState = {
  lastType: string | null;
  lastResult: unknown;
  setResult: (type: string, result: unknown) => void;
  clear: () => void;
};

export const useResultsStore = create<ResultState>((set) => ({
  lastType: null,
  lastResult: null,
  setResult: (type, result) => set({ lastType: type, lastResult: result }),
  clear: () => set({ lastType: null, lastResult: null }),
}));
