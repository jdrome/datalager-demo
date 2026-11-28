import { useState } from "react";
import { avatarSrc, type User } from "../api";

/** The first letters of a name: "Amaya Brooks" -> "AB". */
function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const first = parts[0][0];
  const last = parts.length > 1 ? parts[parts.length - 1][0] : "";
  return (first + last).toUpperCase();
}

/** A round profile picture, or the person's initials when they have none (or it fails to load). */
export default function Avatar({ user, size = 40 }: { user: Pick<User, "display_name" | "avatar_version">; size?: number }) {
  const src = avatarSrc(user);
  const [failedFor, setFailedFor] = useState<string | null>(null);
  const style = { width: size, height: size, fontSize: Math.round(size * 0.4) };
  if (src && failedFor !== src) {
    return <img className="avatar" style={style} src={src} alt="" onError={() => setFailedFor(src)} />;
  }
  return (
    <span className="avatar avatar-initials" style={style} aria-hidden="true">
      {initials(user.display_name)}
    </span>
  );
}
