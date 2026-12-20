import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  confirmPasswordReset as firebaseConfirmPasswordReset,
  createUserWithEmailAndPassword,
  getRedirectResult,
  onAuthStateChanged,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
  signInWithRedirect,
  signOut as firebaseSignOut,
  updateProfile,
  verifyPasswordResetCode,
  type User as FirebaseUser,
} from "firebase/auth";
import { auth, googleProvider, isFirebaseConfigured } from "@/lib/firebase";
import { ApiError } from "@/lib/api";
import {
  fetchMyProfile,
  registerHROnBackend,
  registerStudentOnBackend,
} from "@/services/authService";
import type { UserProfile, UserRole } from "@/types/auth";

export interface HRRegistrationExtra {
  fullName: string;
  companyName: string;
  jobTitle?: string;
  inviteCode?: string;
}

interface AuthContextValue {
  firebaseUser: FirebaseUser | null;
  profile: UserProfile | null;
  role: UserRole | null;
  loading: boolean;
  isConfigured: boolean;
  authError: string | null;
  clearAuthError: () => void;
  refreshProfile: () => Promise<UserProfile | null>;
  loginWithEmail: (
    email: string,
    password: string,
    expectedRole: UserRole
  ) => Promise<UserProfile>;
  registerStudentWithEmail: (
    fullName: string,
    email: string,
    password: string
  ) => Promise<UserProfile>;
  registerHRWithEmail: (
    email: string,
    password: string,
    extra: HRRegistrationExtra
  ) => Promise<UserProfile>;
  loginWithGoogle: (expectedRole: UserRole) => Promise<UserProfile | null>;
  registerStudentWithGoogle: () => Promise<UserProfile | null>;
  registerHRWithGoogle: (extra: {
    companyName: string;
    jobTitle?: string;
    inviteCode?: string;
  }) => Promise<UserProfile | null>;
  logout: () => Promise<void>;
  requestPasswordReset: (email: string) => Promise<void>;
  verifyResetCode: (oobCode: string) => Promise<string>;
  completePasswordReset: (oobCode: string, newPassword: string) => Promise<void>;
  getIdToken: () => Promise<string | null>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const PENDING_REDIRECT_KEY = "skillproof_google_redirect_pending";
const PENDING_REDIRECT_TTL_MS = 10 * 60 * 1000;

type PendingGoogleRedirect =
  | { mode: "login"; expectedRole: UserRole; createdAt: number }
  | {
      mode: "hr_register";
      companyName: string;
      jobTitle?: string;
      inviteCode?: string;
      createdAt: number;
    };

function savePendingRedirect(payload: PendingGoogleRedirect): void {
  try {
    sessionStorage.setItem(PENDING_REDIRECT_KEY, JSON.stringify(payload));
  } catch {
    // Ignore storage quota/privacy restrictions
  }
}

function logAuthDiag(event: string, meta?: Record<string, string | number | boolean | null>): void {
  // Safe diagnostic logging: NEVER log tokens, passwords, emails, or invite codes.
  console.info(`[SkillProof Auth] ${event}`, meta ?? {});
}

function consumePendingRedirect(): PendingGoogleRedirect | null {
  try {
    const raw = sessionStorage.getItem(PENDING_REDIRECT_KEY);
    if (!raw) return null;
    // Remove immediately to prevent any redirect or processing loop.
    sessionStorage.removeItem(PENDING_REDIRECT_KEY);
    const parsed = JSON.parse(raw) as PendingGoogleRedirect;
    if (!parsed || typeof parsed.createdAt !== "number") return null;
    if (Date.now() - parsed.createdAt > PENDING_REDIRECT_TTL_MS) return null;
    if (
      parsed.mode === "login" &&
      (parsed.expectedRole === "student" || parsed.expectedRole === "hr")
    ) {
      return parsed;
    }
    if (parsed.mode === "hr_register" && typeof parsed.companyName === "string") {
      return parsed;
    }
    return null;
  } catch {
    try {
      sessionStorage.removeItem(PENDING_REDIRECT_KEY);
    } catch {
      // ignore
    }
    return null;
  }
}

function clearPendingRedirect(): void {
  try {
    sessionStorage.removeItem(PENDING_REDIRECT_KEY);
  } catch {
    // ignore
  }
}

function getFirebaseErrorCode(error: unknown): string | null {
  if (typeof error === "object" && error !== null && "code" in error) {
    return String((error as { code: string }).code);
  }
  return null;
}

function mapFirebaseError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  const code = getFirebaseErrorCode(error);
  if (code) {
    switch (code) {
      case "auth/invalid-credential":
      case "auth/wrong-password":
      case "auth/user-not-found":
        return "Invalid email or password.";
      case "auth/email-already-in-use":
        return "An account with this email already exists. Please sign in instead.";
      case "auth/weak-password":
        return "Password must be at least 6 characters long.";
      case "auth/invalid-email":
        return "Please enter a valid email address.";
      case "auth/popup-blocked":
        return "Your browser blocked the Google sign-in popup. Redirecting to Google instead.";
      case "auth/popup-closed-by-user":
        return "Google sign-in popup was closed before completing.";
      case "auth/cancelled-popup-request":
        return "Sign-in was cancelled. Please try again.";
      case "auth/redirect-cancelled-by-user":
        return "Google sign-in redirect was cancelled before completing.";
      case "auth/redirect-operation-pending":
        return "A Google sign-in redirect is already in progress. Please wait a moment.";
      case "auth/unauthorized-domain":
        return "This domain is not authorized for Google Sign-In in Firebase Authentication.";
      case "auth/web-storage-unsupported":
        return "Your browser blocks storage required for Google sign-in redirect. Enable cookies/storage and try again.";
      case "auth/too-many-requests":
        return "Too many attempts. Please wait a moment and try again.";
      case "auth/network-request-failed":
        return "Network error while contacting Firebase Authentication.";
      case "auth/expired-action-code":
      case "auth/invalid-action-code":
        return "This password reset link is invalid or has expired.";
      case "auth/operation-not-allowed":
        return "This sign-in method is not enabled in Firebase Console yet.";
      default:
        break;
    }
  }
  return error instanceof Error ? error.message : "Authentication failed.";
}

function ensureFirebaseAuth() {
  if (!auth || !isFirebaseConfigured) {
    throw new Error(
      "Firebase is not configured. Add VITE_FIREBASE_* values to frontend/.env."
    );
  }
  return auth;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [firebaseUser, setFirebaseUser] = useState<FirebaseUser | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [authError, setAuthError] = useState<string | null>(null);

  const googleInFlightRef = useRef(false);
  const redirectTaskRef = useRef<Promise<void> | null>(null);
  const redirectFinalizedUidRef = useRef<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const clearAuthError = useCallback(() => setAuthError(null), []);

  const syncProfileFromBackend = useCallback(
    async (user: FirebaseUser): Promise<UserProfile | null> => {
      try {
        const token = await user.getIdToken();
        const serverProfile = await fetchMyProfile(token);
        setProfile(serverProfile);
        setAuthError(null);
        logAuthDiag("profile_resolved", { role: serverProfile.role });
        return serverProfile;
      } catch (err) {
        setProfile(null);
        if (err instanceof ApiError && err.status === 404) {
          logAuthDiag("profile_not_found_404", {});
          // Authenticated in Firebase, but no SkillProof profile row yet.
          return null;
        }
        logAuthDiag("profile_fetch_failed", {
          status: err instanceof ApiError ? err.status : null,
          code: err instanceof ApiError ? err.code : getFirebaseErrorCode(err),
        });
        setAuthError(mapFirebaseError(err));
        return null;
      }
    },
    []
  );

  const completeGoogleLogin = useCallback(
    async (user: FirebaseUser, expectedRole: UserRole): Promise<UserProfile> => {
      const firebaseAuth = ensureFirebaseAuth();
      const token = await user.getIdToken(true);

      let serverProfile: UserProfile | null = null;
      try {
        serverProfile = await fetchMyProfile(token);
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          if (expectedRole === "student") {
            // Students may auto-onboard via Google; HR NEVER auto-onboards via Google
            const registered = await registerStudentOnBackend(
              user.displayName || user.email?.split("@")[0] || "Student",
              token
            );
            await user.getIdToken(true);
            setFirebaseUser(user);
            setProfile(registered.user);
            setAuthError(null);
            return registered.user;
          }
          await firebaseSignOut(firebaseAuth);
          setProfile(null);
          throw new Error(
            "No authorized HR account exists for this Google user. Please complete HR registration with an invite code or approved corporate email."
          );
        }
        throw err;
      }

      if (serverProfile.role !== expectedRole) {
        await firebaseSignOut(firebaseAuth);
        setProfile(null);
        const actualName = serverProfile.role === "hr" ? "HR" : "Student";
        throw new Error(
          `This Google account is registered as ${actualName}. Please sign in via the ${actualName} portal.`
        );
      }

      setFirebaseUser(user);
      setProfile(serverProfile);
      setAuthError(null);
      return serverProfile;
    },
    []
  );

  const completeGoogleHRRegister = useCallback(
    async (
      user: FirebaseUser,
      extra: {
        companyName: string;
        jobTitle?: string;
        inviteCode?: string;
      }
    ): Promise<UserProfile> => {
      const firebaseAuth = ensureFirebaseAuth();
      try {
        const token = await user.getIdToken(true);
        const res = await registerHROnBackend(
          {
            fullName: user.displayName || user.email?.split("@")[0] || "HR User",
            companyName: extra.companyName,
            jobTitle: extra.jobTitle,
            inviteCode: extra.inviteCode,
          },
          token
        );
        await user.getIdToken(true);
        setFirebaseUser(user);
        setProfile(res.user);
        setAuthError(null);
        return res.user;
      } catch (err) {
        await firebaseSignOut(firebaseAuth).catch(() => {});
        setProfile(null);
        throw err;
      }
    },
    []
  );

  useEffect(() => {
    if (!auth) {
      setLoading(false);
      return;
    }

    let active = true;
    const firebaseAuth = auth;

    // Resolve any pending Google redirect sign-in ONCE and share the promise
    // across React 18 StrictMode double-mounts so results are never dropped or duplicated.
    if (!redirectTaskRef.current) {
      redirectTaskRef.current = (async () => {
        try {
          const result = await getRedirectResult(firebaseAuth);
          // Wait for persisted auth hydration so currentUser is authoritative.
          if (typeof firebaseAuth.authStateReady === "function") {
            await firebaseAuth.authStateReady();
          }
          const hasResultUser = Boolean(result?.user);
          const hasLiveUser = Boolean(firebaseAuth.currentUser);
          const pending = consumePendingRedirect();

          logAuthDiag("redirect_result_checked", {
            hasResultUser,
            hasLiveUser,
            hadPendingIntent: Boolean(pending),
            pendingMode: pending?.mode ?? null,
            pendingRole: pending?.mode === "login" ? pending.expectedRole : pending?.mode === "hr_register" ? "hr" : null,
          });

          const redirectUser = result?.user ?? (pending ? firebaseAuth.currentUser : null);

          if (redirectUser && pending) {
            try {
              if (pending.mode === "hr_register") {
                await completeGoogleHRRegister(redirectUser, pending);
              } else {
                await completeGoogleLogin(redirectUser, pending.expectedRole);
              }
              redirectFinalizedUidRef.current = redirectUser.uid;
              logAuthDiag("redirect_auth_completed", {
                mode: pending.mode,
                expectedRole: pending.mode === "login" ? pending.expectedRole : "hr",
              });
            } catch (err) {
              logAuthDiag("redirect_role_or_backend_failed", {
                code: err instanceof ApiError ? err.code : getFirebaseErrorCode(err),
              });
              if (mountedRef.current) {
                setAuthError(mapFirebaseError(err));
              }
            }
          } else if (result?.user && !pending) {
            // No pending intent metadata (e.g. expired/cleared): sync only, never auto-assign role.
            logAuthDiag("redirect_user_without_pending_intent", {});
            if (mountedRef.current) setFirebaseUser(result.user);
            await syncProfileFromBackend(result.user);
            redirectFinalizedUidRef.current = result.user.uid;
          } else if (pending && !redirectUser) {
            // Returned from redirect with intent set, but browser dropped auth state
            // (classic cross-origin third-party storage partitioning on Chrome/Safari).
            const crossOrigin =
              typeof window !== "undefined" &&
              firebaseAuth.config.authDomain &&
              firebaseAuth.config.authDomain !== window.location.hostname;
            logAuthDiag("redirect_returned_empty_user", {
              crossOriginAuthDomain: Boolean(crossOrigin),
            });
            if (mountedRef.current) {
              setAuthError(
                crossOrigin
                  ? "Google sign-in redirect did not restore a session because the browser partitioned cross-origin auth storage. Please allow popups for this site and try again, or finish configuring the same-origin authDomain proxy."
                  : "Google sign-in redirect did not return an authenticated session. Please try signing in again."
              );
            }
          }
        } catch (err) {
          clearPendingRedirect();
          logAuthDiag("redirect_result_error", {
            code: getFirebaseErrorCode(err),
          });
          if (mountedRef.current) {
            setAuthError(
              `Google redirect sign-in failed: ${mapFirebaseError(err)}`
            );
          }
        }
      })();
    }
    const redirectTask = redirectTaskRef.current;

    const unsubscribe = onAuthStateChanged(firebaseAuth, async (user) => {
      await redirectTask;
      if (!active) return;

      // Read live auth user in case the redirect handler signed out due to role mismatch.
      const effectiveUser = firebaseAuth.currentUser ?? null;
      logAuthDiag("auth_state_changed", {
        callbackHasUser: Boolean(user),
        liveHasUser: Boolean(effectiveUser),
      });

      if (!effectiveUser) {
        redirectFinalizedUidRef.current = null;
        setFirebaseUser(null);
        setProfile(null);
        if (active) setLoading(false);
        return;
      }

      if (redirectFinalizedUidRef.current === effectiveUser.uid) {
        redirectFinalizedUidRef.current = null;
        if (active) setLoading(false);
        return;
      }

      setFirebaseUser(user ?? effectiveUser);
      await syncProfileFromBackend(effectiveUser);
      if (active) {
        setLoading(false);
      }
    });

    return () => {
      active = false;
      unsubscribe();
    };
  }, [completeGoogleHRRegister, completeGoogleLogin, syncProfileFromBackend]);

  const refreshProfile = useCallback(async () => {
    if (!auth?.currentUser) return null;
    return syncProfileFromBackend(auth.currentUser);
  }, [syncProfileFromBackend]);

  const loginWithEmail = useCallback(
    async (
      email: string,
      password: string,
      expectedRole: UserRole
    ): Promise<UserProfile> => {
      const firebaseAuth = ensureFirebaseAuth();
      setAuthError(null);
      try {
        const cred = await signInWithEmailAndPassword(
          firebaseAuth,
          email.trim(),
          password
        );
        const token = await cred.user.getIdToken(true);
        const serverProfile = await fetchMyProfile(token);

        if (serverProfile.role !== expectedRole) {
          await firebaseSignOut(firebaseAuth);
          setProfile(null);
          const portalName = expectedRole === "hr" ? "HR" : "Student";
          const actualName = serverProfile.role === "hr" ? "HR" : "Student";
          throw new Error(
            `This account is registered as ${actualName}. Please sign in through the ${actualName} portal instead of the ${portalName} portal.`
          );
        }

        setFirebaseUser(cred.user);
        setProfile(serverProfile);
        return serverProfile;
      } catch (err) {
        const message = mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      }
    },
    []
  );

  const registerStudentWithEmail = useCallback(
    async (
      fullName: string,
      email: string,
      password: string
    ): Promise<UserProfile> => {
      const firebaseAuth = ensureFirebaseAuth();
      setAuthError(null);
      let createdUser: FirebaseUser | null = null;
      try {
        const cred = await createUserWithEmailAndPassword(
          firebaseAuth,
          email.trim(),
          password
        );
        createdUser = cred.user;
        await updateProfile(cred.user, { displayName: fullName.trim() });
        const token = await cred.user.getIdToken(true);
        const res = await registerStudentOnBackend(fullName.trim(), token);
        await cred.user.getIdToken(true); // refresh to include custom claims
        setFirebaseUser(cred.user);
        setProfile(res.user);
        return res.user;
      } catch (err) {
        if (createdUser) {
          // Clean up orphaned Firebase user when backend registration fails
          await createdUser.delete().catch(async () => {
            await firebaseSignOut(firebaseAuth).catch(() => {});
          });
        }
        const message = mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      }
    },
    []
  );

  const registerHRWithEmail = useCallback(
    async (
      email: string,
      password: string,
      extra: HRRegistrationExtra
    ): Promise<UserProfile> => {
      const firebaseAuth = ensureFirebaseAuth();
      setAuthError(null);
      let createdUser: FirebaseUser | null = null;
      try {
        const cred = await createUserWithEmailAndPassword(
          firebaseAuth,
          email.trim(),
          password
        );
        createdUser = cred.user;
        await updateProfile(cred.user, { displayName: extra.fullName.trim() });
        const token = await cred.user.getIdToken(true);
        const res = await registerHROnBackend(extra, token);
        await cred.user.getIdToken(true);
        setFirebaseUser(cred.user);
        setProfile(res.user);
        return res.user;
      } catch (err) {
        if (createdUser) {
          // Clean up half-provisioned Firebase user when HR authorization fails
          await createdUser.delete().catch(async () => {
            await firebaseSignOut(firebaseAuth).catch(() => {});
          });
        }
        const message = mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      }
    },
    []
  );

  const loginWithGoogle = useCallback(
    async (expectedRole: UserRole): Promise<UserProfile | null> => {
      const firebaseAuth = ensureFirebaseAuth();
      if (googleInFlightRef.current) {
        return null;
      }
      googleInFlightRef.current = true;
      setAuthError(null);
      clearPendingRedirect();
      try {
        const cred = await signInWithPopup(firebaseAuth, googleProvider);
        return await completeGoogleLogin(cred.user, expectedRole);
      } catch (err) {
        if (getFirebaseErrorCode(err) === "auth/popup-blocked") {
          logAuthDiag("popup_blocked_falling_back_to_redirect", {
            mode: "login",
            expectedRole,
          });
          savePendingRedirect({
            mode: "login",
            expectedRole,
            createdAt: Date.now(),
          });
          try {
            await signInWithRedirect(firebaseAuth, googleProvider);
            return null;
          } catch (redirectErr) {
            clearPendingRedirect();
            const message = `Google popup was blocked and redirect sign-in failed: ${mapFirebaseError(redirectErr)}`;
            setAuthError(message);
            throw new Error(message);
          }
        }
        const message = mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      } finally {
        googleInFlightRef.current = false;
      }
    },
    [completeGoogleLogin]
  );

  const registerStudentWithGoogle = useCallback(async (): Promise<UserProfile | null> => {
    return loginWithGoogle("student");
  }, [loginWithGoogle]);

  const registerHRWithGoogle = useCallback(
    async (extra: {
      companyName: string;
      jobTitle?: string;
      inviteCode?: string;
    }): Promise<UserProfile | null> => {
      const firebaseAuth = ensureFirebaseAuth();
      if (googleInFlightRef.current) {
        return null;
      }
      googleInFlightRef.current = true;
      setAuthError(null);
      clearPendingRedirect();
      try {
        const cred = await signInWithPopup(firebaseAuth, googleProvider);
        return await completeGoogleHRRegister(cred.user, extra);
      } catch (err) {
        if (getFirebaseErrorCode(err) === "auth/popup-blocked") {
          logAuthDiag("popup_blocked_falling_back_to_redirect", {
            mode: "hr_register",
            expectedRole: "hr",
          });
          savePendingRedirect({
            mode: "hr_register",
            companyName: extra.companyName,
            jobTitle: extra.jobTitle,
            inviteCode: extra.inviteCode,
            createdAt: Date.now(),
          });
          try {
            await signInWithRedirect(firebaseAuth, googleProvider);
            return null;
          } catch (redirectErr) {
            clearPendingRedirect();
            const message = `Google popup was blocked and redirect sign-in failed: ${mapFirebaseError(redirectErr)}`;
            setAuthError(message);
            throw new Error(message);
          }
        }
        await firebaseSignOut(firebaseAuth).catch(() => {});
        setProfile(null);
        const message = mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      } finally {
        googleInFlightRef.current = false;
      }
    },
    [completeGoogleHRRegister]
  );

  const logout = useCallback(async () => {
    const firebaseAuth = ensureFirebaseAuth();
    clearPendingRedirect();
    await firebaseSignOut(firebaseAuth);
    setFirebaseUser(null);
    setProfile(null);
    setAuthError(null);
  }, []);

  const requestPasswordReset = useCallback(async (email: string) => {
    const firebaseAuth = ensureFirebaseAuth();
    try {
      await sendPasswordResetEmail(firebaseAuth, email.trim(), {
        url: `${window.location.origin}/reset-password`,
        handleCodeInApp: false,
      });
    } catch (err) {
      throw new Error(mapFirebaseError(err));
    }
  }, []);

  const verifyResetCode = useCallback(async (oobCode: string) => {
    const firebaseAuth = ensureFirebaseAuth();
    try {
      return await verifyPasswordResetCode(firebaseAuth, oobCode);
    } catch (err) {
      throw new Error(mapFirebaseError(err));
    }
  }, []);

  const completePasswordReset = useCallback(
    async (oobCode: string, newPassword: string) => {
      const firebaseAuth = ensureFirebaseAuth();
      try {
        await firebaseConfirmPasswordReset(firebaseAuth, oobCode, newPassword);
      } catch (err) {
        throw new Error(mapFirebaseError(err));
      }
    },
    []
  );

  const getIdToken = useCallback(async () => {
    if (!auth?.currentUser) return null;
    return auth.currentUser.getIdToken();
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      firebaseUser,
      profile,
      role: profile?.role ?? null,
      loading,
      isConfigured: isFirebaseConfigured,
      authError,
      clearAuthError,
      refreshProfile,
      loginWithEmail,
      registerStudentWithEmail,
      registerHRWithEmail,
      loginWithGoogle,
      registerStudentWithGoogle,
      registerHRWithGoogle,
      logout,
      requestPasswordReset,
      verifyResetCode,
      completePasswordReset,
      getIdToken,
    }),
    [
      firebaseUser,
      profile,
      loading,
      authError,
      clearAuthError,
      refreshProfile,
      loginWithEmail,
      registerStudentWithEmail,
      registerHRWithEmail,
      loginWithGoogle,
      registerStudentWithGoogle,
      registerHRWithGoogle,
      logout,
      requestPasswordReset,
      verifyResetCode,
      completePasswordReset,
      getIdToken,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}
