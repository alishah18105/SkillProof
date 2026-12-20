import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Toaster } from "sonner";
import { GuestRoute } from "@/components/routing/GuestRoute";
import { ProtectedRoute } from "@/components/routing/ProtectedRoute";
import { AuthProvider } from "@/contexts/AuthContext";
import { ThemeProvider, useTheme } from "@/contexts/ThemeContext";
import { HRRegisterPage } from "@/modules/auth/HRRegisterPage";
import { LoginPage } from "@/modules/auth/LoginPage";
import { ResetPasswordPage } from "@/modules/auth/ResetPasswordPage";
import { StudentRegisterPage } from "@/modules/auth/StudentRegisterPage";
import { HRApplicantsPage } from "@/modules/hr/HRApplicantsPage";
import { HRDashboardPage } from "@/modules/hr/HRDashboardPage";
import { HRJobAssessmentPage } from "@/modules/hr/HRJobAssessmentPage";
import { HRJobsPage } from "@/modules/hr/HRJobsPage";
import { HRLandingPage } from "@/modules/hr/HRLandingPage";
import { AssessmentResultPage } from "@/modules/student/AssessmentResultPage";
import { JobAssessmentInstructionsPage } from "@/modules/student/JobAssessmentInstructionsPage";
import { JobAssessmentResultPage } from "@/modules/student/JobAssessmentResultPage";
import { StudentApplicationsPage } from "@/modules/student/StudentApplicationsPage";
import { StudentAssessmentsPage } from "@/modules/student/StudentAssessmentsPage";
import { TakeAssessmentPage } from "@/modules/student/TakeAssessmentPage";
import { TakeJobAssessmentPage } from "@/modules/student/TakeJobAssessmentPage";
import { StudentDashboardPage } from "@/modules/student/StudentDashboardPage";
import { StudentJobsPage } from "@/modules/student/StudentJobsPage";
import { StudentLandingPage } from "@/modules/student/StudentLandingPage";
import { StudentProfilePage } from "@/modules/student/StudentProfilePage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { UnauthorizedPage } from "@/pages/UnauthorizedPage";

function AppToaster() {
  const { theme } = useTheme();
  return <Toaster theme={theme} richColors position="top-right" closeButton />;
}

export function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            {/* Public portal entry points */}
            <Route path="/" element={<StudentLandingPage />} />
            <Route path="/hr" element={<HRLandingPage />} />
            <Route path="/reset-password" element={<ResetPasswordPage />} />

            {/* Guest-only auth pages */}
            <Route element={<GuestRoute />}>
              <Route path="/login" element={<LoginPage portal="student" />} />
              <Route path="/register" element={<StudentRegisterPage />} />
              <Route path="/hr/login" element={<LoginPage portal="hr" />} />
              <Route path="/hr/register" element={<HRRegisterPage />} />
            </Route>

            {/* Student-only protected routes */}
            <Route element={<ProtectedRoute allowedRole="student" />}>
              <Route path="/student/dashboard" element={<StudentDashboardPage />} />
              <Route path="/student/jobs" element={<StudentJobsPage />} />
              <Route path="/student/applications" element={<StudentApplicationsPage />} />
              <Route path="/student/jobs/:jobId/assessment" element={<JobAssessmentInstructionsPage />} />
              <Route path="/student/job-assessments/:assessmentId/take" element={<TakeJobAssessmentPage />} />
              <Route path="/student/job-assessments/:assessmentId/result" element={<JobAssessmentResultPage />} />
              <Route path="/student/profile" element={<StudentProfilePage />} />
              <Route path="/student/assessments" element={<StudentAssessmentsPage />} />
              <Route path="/student/assessments/:assessmentId/take" element={<TakeAssessmentPage />} />
              <Route path="/student/assessments/:assessmentId/result" element={<AssessmentResultPage />} />
            </Route>

            {/* HR-only protected routes */}
            <Route element={<ProtectedRoute allowedRole="hr" />}>
              <Route path="/hr/dashboard" element={<HRDashboardPage />} />
              <Route path="/hr/jobs" element={<HRJobsPage />} />
              <Route path="/hr/jobs/:jobId/assessment" element={<HRJobAssessmentPage />} />
              <Route path="/hr/applicants" element={<HRApplicantsPage />} />
            </Route>

            {/* Shared fallback routes */}
            <Route path="/unauthorized" element={<UnauthorizedPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </BrowserRouter>
        <AppToaster />
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
