import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { Spinner } from "../components/ui";

/** Google sign-in lands here with `#token=...` or `#error=...` in the URL fragment. */
export default function AuthCallbackPage() {
  const { acceptToken } = useAuth();
  const navigate = useNavigate();
  const handled = useRef(false);

  useEffect(() => {
    if (handled.current) return; // StrictMode runs effects twice in development
    handled.current = true;
    const params = new URLSearchParams(window.location.hash.slice(1));
    window.history.replaceState(null, "", window.location.pathname); // drop the token from the URL
    const token = params.get("token");
    if (!token) {
      navigate("/", { replace: true, state: { error: params.get("error") ?? "Sign-in failed." } });
      return;
    }
    acceptToken(token)
      .then(() => navigate("/chat", { replace: true }))
      .catch(() => navigate("/", { replace: true, state: { error: "Sign-in failed. Please try again." } }));
  }, [acceptToken, navigate]);

  return (
    <div className="grid h-full place-items-center">
      <div className="flex items-center gap-3 text-ink-2">
        <Spinner /> Signing you in…
      </div>
    </div>
  );
}
