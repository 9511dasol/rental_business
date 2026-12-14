import { PageHeader } from "@/components/shared/page-header";
import { PlannedSection } from "@/components/shared/empty-state";

/** 알림(기획서 §5.6). 읽음·처리 상태를 여기서 관리한다. */
export default function NotificationsPage() {
  return (
    <>
      <PageHeader title="알림" />
      <PlannedSection title="알림" step="§9 8번" />
    </>
  );
}
