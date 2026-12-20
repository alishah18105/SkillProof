import { initializeApp, type FirebaseApp } from "firebase/app";
import { getAnalytics, isSupported as isAnalyticsSupported } from "firebase/analytics";
import {
  getToken as getFirebaseAppCheckToken,
  initializeAppCheck,
  ReCaptchaEnterpriseProvider,
  type AppCheck,
} from "firebase/app-check";
import {
  browserLocalPersistence,
  getAuth,
  GoogleAuthProvider,
  setPersistence,
  type Auth,
} from "firebase/auth";

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET,
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID,
  appId: import.meta.env.VITE_FIREBASE_APP_ID,
  measurementId: import.meta.env.VITE_FIREBASE_MEASUREMENT_ID,
};

export const isFirebaseConfigured = Boolean(
  firebaseConfig.apiKey &&
    firebaseConfig.authDomain &&
    firebaseConfig.projectId &&
    firebaseConfig.appId
);

let appInstance: FirebaseApp | null = null;
let authInstance: Auth | null = null;
let appCheckInstance: AppCheck | null = null;

if (isFirebaseConfigured) {
  appInstance = initializeApp(firebaseConfig);
  authInstance = getAuth(appInstance);

  // Explicitly persist auth state across reloads and OAuth redirects.
  if (typeof window !== "undefined") {
    setPersistence(authInstance, browserLocalPersistence).catch((err) => {
      console.warn("[SkillProof Auth] Could not set browserLocalPersistence:", err?.code || err?.message);
    });
  }

  // Optional App Check with Google reCAPTCHA Enterprise (activated once site key is set)
  const recaptchaSiteKey = import.meta.env.VITE_RECAPTCHA_ENTERPRISE_SITE_KEY?.trim();
  if (recaptchaSiteKey && typeof window !== "undefined") {
    appCheckInstance = initializeAppCheck(appInstance, {
      provider: new ReCaptchaEnterpriseProvider(recaptchaSiteKey),
      isTokenAutoRefreshEnabled: true,
    });
  }

  // Optional Firebase Analytics (browser-only & safe in unsupported environments)
  if (firebaseConfig.measurementId && typeof window !== "undefined") {
    isAnalyticsSupported()
      .then((supported) => {
        if (supported && appInstance) {
          getAnalytics(appInstance);
        }
      })
      .catch(() => {
        // Ignore analytics init failures (e.g. ad blockers / local tests)
      });
  }
}

export const firebaseApp = appInstance;
export const auth = authInstance;
export const googleProvider = new GoogleAuthProvider();
googleProvider.setCustomParameters({ prompt: "select_account" });

export async function getAppCheckToken(): Promise<string | null> {
  if (!appCheckInstance) return null;
  try {
    const result = await getFirebaseAppCheckToken(appCheckInstance, false);
    return result.token;
  } catch {
    return null;
  }
}
