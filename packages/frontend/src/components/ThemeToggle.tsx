import { Moon, Sun } from "lucide-react";

import type { Theme } from "../theme";

interface Props {
  theme: Theme;
  onToggle: () => void;
}

export function ThemeToggle({ theme, onToggle }: Props) {
  const nextLabel = theme === "dark" ? "浅色" : "深色";
  return (
    <button
      type="button"
      className="icon-button"
      onClick={onToggle}
      aria-label={`切换到${nextLabel}模式`}
      title={`切换到${nextLabel}模式`}
    >
      {theme === "dark" ? (
        <Sun className="icon" aria-hidden="true" />
      ) : (
        <Moon className="icon" aria-hidden="true" />
      )}
    </button>
  );
}
