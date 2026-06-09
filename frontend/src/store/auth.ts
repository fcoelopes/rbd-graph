import { create } from "zustand";

const TOKEN_KEY = "rbdGraphToken";
const USER_KEY = "rbdGraphUser";

type AuthState = {
  token: string;
  username: string;
  setSession: (token: string, username: string) => void;
  logout: () => void;
};

export const useAuthStore = create<AuthState>((set) => ({
  token: sessionStorage.getItem(TOKEN_KEY) || "",
  username: sessionStorage.getItem(USER_KEY) || "",
  setSession: (token, username) => {
    sessionStorage.setItem(TOKEN_KEY, token);
    sessionStorage.setItem(USER_KEY, username);
    set({ token, username });
  },
  logout: () => {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(USER_KEY);
    set({ token: "", username: "" });
  },
}));
