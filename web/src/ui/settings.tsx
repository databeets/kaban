import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { STORAGE_KEYS, readStored, writeStored } from "../app/storage";

export type Density = "compact" | "comfortable";
export type Theme = "auto" | "light" | "dark";

export interface Settings {
  density: Density;
  theme: Theme;
  setDensity: (value: Density) => void;
  setTheme: (value: Theme) => void;
}

const SettingsContext = createContext<Settings>({
  density: "compact",
  theme: "auto",
  setDensity: () => undefined,
  setTheme: () => undefined,
});

function storedDensity(): Density {
  return readStored(STORAGE_KEYS.density) === "comfortable" ? "comfortable" : "compact";
}

function storedTheme(): Theme {
  const value = readStored(STORAGE_KEYS.theme);
  return value === "light" || value === "dark" ? value : "auto";
}

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [density, setDensityState] = useState<Density>(storedDensity);
  const [theme, setThemeState] = useState<Theme>(storedTheme);

  useEffect(() => {
    document.documentElement.dataset["density"] = density;
    document.documentElement.dataset["theme"] = theme;
  }, [density, theme]);

  const setDensity = useCallback((value: Density) => {
    setDensityState(value);
    writeStored(STORAGE_KEYS.density, value);
  }, []);
  const setTheme = useCallback((value: Theme) => {
    setThemeState(value);
    writeStored(STORAGE_KEYS.theme, value);
  }, []);

  const value = useMemo(
    () => ({ density, theme, setDensity, setTheme }),
    [density, theme, setDensity, setTheme],
  );
  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}

export function useSettings(): Settings {
  return useContext(SettingsContext);
}
