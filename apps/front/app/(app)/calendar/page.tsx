import { PageHeader } from "@/components/shared/page-header";
import { PlannedSection } from "@/components/shared/empty-state";

/** 전체 일정(기획서 §5.6). 계약 만료·납기·점검 일정을 모은다. */
export default function CalendarPage() {
  return (
    <>
      <PageHeader title="전체 일정" />
      <PlannedSection title="일정" step="§9 8번" />
    </>
  );
}
