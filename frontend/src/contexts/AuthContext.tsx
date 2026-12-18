import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  confirmPasswordReset as firebaseConfirmPasswordReset,
  createUserWithEmailAndPassword,
  onAuthStateChanged,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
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
  loginWithGoogle: (expectedRole: UserRole) => Promise<UserProfile>;
  registerStudentWithGoogle: () => Promise<UserProfile>;
  registerHRWithGoogle: (extra: {
    companyName: string;
    jobTitle?: string;
    inviteCode?: string;
  }) => Promise<UserProfile>;
  logout: () => Promise<void>;
  requestPasswordReset: (email: string) => Promise<void>;
  verifyResetCode: (oobCode: string) => Promise<string>;
  completePasswordReset: (oobCode: string, newPassword: string) => Promise<void>;
  getIdToken: () => Promise<string | null>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function mapFirebaseError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (typeof error === "object" && error !== null && "code" in error) {
    const code = String((error as { code: string }).code);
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
      case "auth/popup-closed-by-user":
        return "Google sign-in popup was closed before completing.";
      case "auth/cancelled-popup-request":
        return "Sign-in was cancelled. Please try again.";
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

  const clearAuthError = useCallback(() => setAuthError(null), []);

  const syncProfileFromBackend = useCallback(
    async (user: FirebaseUser): Promise<UserProfile | null> => {
      try {
        const token = await user.getIdToken();
        const serverProfile = await fetchMyProfile(token);
        setProfile(serverProfile);
        setAuthError(null);
        return serverProfile;
      } catch (err) {
        setProfile(null);
        if (err instanceof ApiError && err.status === 404) {
          // Authenticated in Firebase, but no SkillProof profile row yet.
          return null;
        }
        setAuthError(mapFirebaseError(err));
        return null;
      }
    },
    []
  );

  useEffect(() => {
    if (!auth) {
      setLoading(false);
      return;
    }

    const unsubscribe = onAuthStateChanged(auth, async (user) => {
      setFirebaseUser(user);
      if (user) {
        await syncProfileFromBackend(user);
      } else {
        setProfile(null);
      }
      setLoading(false);
    });

    return () => unsubscribe();
  }, [syncProfileFromBackend]);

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
    async (expectedRole: UserRole): Promise<UserProfile> => {
      const firebaseAuth = ensureFirebaseAuth();
      setAuthError(null);
      try {
        const cred = await signInWithPopup(firebaseAuth, googleProvider);
        const token = await cred.user.getIdToken(true);

        let serverProfile: UserProfile | null = null;
        try {
          serverProfile = await fetchMyProfile(token);
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) {
            if (expectedRole === "student") {
              // Students may auto-onboard via Google; HR NEVER auto-onboards via Google
              const registered = await registerStudentOnBackend(
                cred.user.displayName || cred.user.email?.split("@")[0] || "Student",
                token
              );
              await cred.user.getIdToken(true);
              setFirebaseUser(cred.user);
              setProfile(registered.user);
              return registered.user;
            }
            await firebaseSignOut(firebaseAuth);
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

  const registerStudentWithGoogle = useCallback(async (): Promise<UserProfile> => {
    return loginWithGoogle("student");
  }, [loginWithGoogle]);

  const registerHRWithGoogle = useCallback(
    async (extra: {
      companyName: string;
      jobTitle?: string;
      inviteCode?: string;
    }): Promise<UserProfile> => {
      const firebaseAuth = ensureFirebaseAuth();
      setAuthError(null);
      try {
        const cred = await signInWithPopup(firebaseAuth, googleProvider);
        const token = await cred.user.getIdToken(true);
        const res = await registerHROnBackend(
          {
            fullName:
              cred.user.displayName || cred.user.email?.split("@")[0] || "HR User",
            companyName: extra.companyName,
            jobTitle: extra.jobTitle,
            inviteCode: extra.inviteCode,
          },
          token
        );
        await cred.user.getIdToken(true);
        setFirebaseUser(cred.user);
        setProfile(res.user);
        return res.user;
      } catch (err) {
        await firebaseSignOut(firebaseAuth).catch(() => {});
        setProfile(null);
        const message = mapFirebaseError(err);
        setAuthError(message);
        throw new Error(message);
      }
    },
    []
  );

  const logout = useCallback(async () => {
    const firebaseAuth = ensureFirebaseAuth();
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
