import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { PortalShell } from "@/components/layout/PortalShell";
import { AssessmentHistoryList } from "@/modules/student/components/AssessmentHistoryList";
import { SelfAssessmentSetupCard } from "@/modules/student/components/SelfAssessmentSetupCard";
import {
  createSelfAssessment,
  listSelfAssessments,
} from "@/services/assessmentService";
import { getStudentSkills } from "@/services/skillsService";
import type {
  AssessmentSummaryItem,
  CreateSelfAssessmentPayload,
} from "@/types/assessment";
import type { StudentSkillItem } from "@/types/skills";

const DEFAULT_COUNTS = [10, 15, 25, 30];

export function StudentAssessmentsPage() {
  const navigate = useNavigate();

  const [confirmedSkills, setConfirmedSkills] = useState<StudentSkillItem[]>([]);
  const [history, setHistory] = useState<AssessmentSummaryItem[]>([]);
  const [allowedCounts, setAllowedCounts] = useState<number[]>(DEFAULT_COUNTS);
  const [defaultCount, setDefaultCount] = useState<number>(15);
  const [maxSkills, setMaxSkills] = useState<number>(5);

  const [loadingSkills, setLoadingSkills] = useState(true);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoadingSkills(true);
    setLoadingHistory(true);
    try {
      const skillsData = await getStudentSkills();
      setConfirmedSkills(skillsData.confirmed_skills);
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Could not load your confirmed skills."
      );
    } finally {
      setLoadingSkills(false);
    }

    try {
      const historyData = await listSelfAssessments();
      setHistory(historyData.assessments);
      if (historyData.allowed_question_counts.length > 0) {
        setAllowedCounts(historyData.allowed_question_counts);
      }
      setDefaultCount(historyData.default_question_count || 15);
      setMaxSkills(historyData.max_selected_skills || 5);
    } catch (err) {
      toast.error(
        err instanceof Error
          ? err.message
          : "Could not load your assessment history."
      );
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleStartAssessment(payload: CreateSelfAssessmentPayload) {
    setCreating(true);
    setCreateError(null);
    try {
      const session = await createSelfAssessment(payload);
      toast.success("Assessment ready! Take your time — answers save automatically.");
      navigate(`/student/assessments/${session.assessment.id}/take`);
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Could not generate your assessment. Please try again.";
      setCreateError(msg);
      toast.error(msg);
    } finally {
      setCreating(false);
    }
  }

  return (
    <PortalShell
      portal="student"
      pageTitle="Skill Self-Assessment"
      pageDescription="Practice with AI-generated MCQs from your confirmed skills and track your progress."
    >
      <SelfAssessmentSetupCard
        confirmedSkills={confirmedSkills}
        allowedQuestionCounts={allowedCounts}
        defaultQuestionCount={defaultCount}
        maxSelectedSkills={maxSkills}
        loadingSkills={loadingSkills}
        creating={creating}
        error={createError}
        onStart={handleStartAssessment}
      />

      <AssessmentHistoryList items={history} loading={loadingHistory} />
    </PortalShell>
  );
}
