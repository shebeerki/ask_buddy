import { Clock, LogOut, RefreshCw, ShieldX } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useAuth } from "../auth/AuthProvider";
import { RolePicker, SchoolClassPicker, type Placement } from "../components/SchoolClassPicker";
import { Alert, Button, Logo } from "../components/ui";
import { ApiError, api } from "../lib/api";

/** Everything a signed-in account sees until it is approved (spec 016 AC-2, AC-7). */
export default function AccountStatusPage() {
  const { user, logout, refresh } = useAuth();
  const [checking, setChecking] = useState(false);
  if (!user) return null;

  const check = async () => {
    setChecking(true);
    try {
      await refresh();
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="grid min-h-full place-items-center bg-canvas px-4 py-10">
      <div className="w-full max-w-lg rounded-[2rem] border border-line bg-surface p-7 shadow-lift sm:p-9">
        <Logo className="mb-6" />
        {user.status === "incomplete" && <CompleteProfile />}
        {user.status === "pending" && (
          <>
            <Clock className="size-8 text-warn-ink" aria-hidden />
            <h1 className="mt-3 font-display text-2xl font-semibold tracking-tight">Waiting for approval</h1>
            <p className="mt-2 text-sm text-ink-2">
              {user.role === "teacher"
                ? "An administrator checks every teacher account. You'll get access as soon as yours is approved."
                : "A teacher of your class approves your account. You'll get access as soon as they do."}
            </p>
            <Placement />
            <div className="mt-6 flex flex-wrap gap-2">
              <Button onClick={check} loading={checking}>
                <RefreshCw className="size-4" aria-hidden /> Check again
              </Button>
              <Button variant="secondary" onClick={logout}>
                <LogOut className="size-4" aria-hidden /> Sign out
              </Button>
            </div>
          </>
        )}
        {user.status === "rejected" && (
          <>
            <ShieldX className="size-8 text-danger-ink" aria-hidden />
            <h1 className="mt-3 font-display text-2xl font-semibold tracking-tight">Your account was not approved</h1>
            {user.review_note ? (
              <p className="mt-2 text-sm text-ink-2">
                Reason: <span className="font-medium text-ink">{user.review_note}</span>
              </p>
            ) : (
              <p className="mt-2 text-sm text-ink-2">Contact your school if you think this is a mistake.</p>
            )}
            <Button variant="secondary" className="mt-6" onClick={logout}>
              <LogOut className="size-4" aria-hidden /> Sign out
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

function Placement() {
  const { user } = useAuth();
  const classes = user?.student_class ? [user.student_class] : (user?.teacher_classes ?? []);
  if (!user?.school && classes.length === 0) return null;
  return (
    <dl className="mt-5 rounded-2xl bg-surface-2 p-4 text-sm">
      {user?.school && (
        <div className="flex gap-2">
          <dt className="text-ink-3">School</dt>
          <dd className="font-medium">
            {user.school.name} · {user.school.emirate}
          </dd>
        </div>
      )}
      {classes.length > 0 && (
        <div className="mt-1 flex gap-2">
          <dt className="text-ink-3">{classes.length > 1 ? "Classes" : "Class"}</dt>
          <dd className="font-medium">{classes.map((c) => c.grade_name).join(", ")}</dd>
        </div>
      )}
    </dl>
  );
}

/** A new Google account chooses its role, school and class (AC-7). */
function CompleteProfile() {
  const { refresh, logout } = useAuth();
  const [role, setRole] = useState<"student" | "teacher">("student");
  const [placement, setPlacement] = useState<Placement>({ schoolId: null, classIds: [] });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!placement.schoolId || placement.classIds.length === 0) {
      setError("Choose your school and class.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api("/api/v1/auth/complete-profile", {
        method: "POST",
        body: JSON.stringify({ role, school_id: placement.schoolId, class_ids: placement.classIds }),
      });
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="font-display text-2xl font-semibold tracking-tight">Finish setting up</h1>
      <p className="text-sm text-ink-2">Tell us where you study or teach.</p>
      <RolePicker role={role} onChange={setRole} />
      <SchoolClassPicker role={role} value={placement} onChange={setPlacement} />
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={saving}>
          Continue
        </Button>
        <Button type="button" variant="secondary" onClick={logout}>
          Sign out
        </Button>
      </div>
    </form>
  );
}
