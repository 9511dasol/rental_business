/**
 * 화면이 호출하는 조회 계층. **교체 지점이다.**
 *
 * 지금은 더미 데이터를 합성해 돌려주지만, 함수 시그니처는 앞으로 생길
 * FastAPI 엔드포인트와 같은 모양으로 맞춰 두었다. §9 4~6번 단계에서
 * 이 파일 내부만 `fetch(...)`로 바꾸면 화면은 그대로 둘 수 있다.
 * 모든 함수가 async인 것도 그래서다.
 */

import {
  chargeStatus,
  generateCharges,
  type ChargeStatus,
} from "@/lib/mock/billing";
import { daysBetween } from "@/lib/format";
import { depositSummary, expiryStatus, isExpiringSoon } from "@/lib/mock/deposits";
import {
  TODAY,
  allocations,
  buildings,
  depositEntries,
  leases,
  maintenances,
  receipts,
  tenants,
  units,
} from "@/lib/mock/data";
import type {
  Building,
  BuildingType,
  Charge,
  DepositSummary,
  ExpiringLease,
  Lease,
  LeaseType,
  Maintenance,
  MonthString,
  Receipt,
  Tenant,
  Unit,
  Won,
} from "@/lib/types";

/** 계약 만료 '예정'으로 볼 기간. 기획서 §5.4의 D-90 후보를 따른다. 화면 문구도 이 값을 쓴다. */
export const EXPIRY_WINDOW_DAYS = 90;

function chargesOf(month: MonthString): Charge[] {
  return leases.flatMap((lease) => generateCharges(lease, month));
}

// ---------------------------------------------------------------------------
// 건물
// ---------------------------------------------------------------------------

export async function getBuildings(): Promise<Building[]> {
  return buildings;
}

export async function getBuildingsByType(type: BuildingType): Promise<Building[]> {
  return buildings.filter((b) => b.type === type);
}

export async function getBuilding(buildingId: string): Promise<Building | null> {
  return buildings.find((b) => b.id === buildingId) ?? null;
}

export interface BuildingSummary {
  building: Building;
  unitCount: number;
  occupiedCount: number;
  vacantCount: number;
  /** 선택 월 기준 청구 합계(부가세 포함) */
  billed: Won;
  /** billed 안의 부가세 합계(§5.1) */
  vat: Won;
  collected: Won;
  outstanding: Won;
  overdue: Won;
  expiringCount: number;
  openMaintenanceCount: number;
}

export async function getBuildingSummary(
  buildingId: string,
  month: MonthString,
): Promise<BuildingSummary | null> {
  const building = buildings.find((b) => b.id === buildingId);
  if (!building) return null;

  const buildingUnits = units.filter((u) => u.building_id === buildingId);
  const unitIds = new Set(buildingUnits.map((u) => u.id));
  const buildingLeases = leases.filter((l) => unitIds.has(l.unit_id) && l.status === "ACTIVE");
  const occupiedUnitIds = new Set(buildingLeases.map((l) => l.unit_id));

  const leaseIds = new Set(buildingLeases.map((l) => l.id));
  const totals = sumCharges(chargesOf(month).filter((c) => leaseIds.has(c.lease_id)));

  return {
    building,
    unitCount: buildingUnits.length,
    occupiedCount: occupiedUnitIds.size,
    vacantCount: buildingUnits.length - occupiedUnitIds.size,
    ...totals,
    expiringCount: buildingLeases.filter((l) =>
      isExpiringSoon(l.status, l.end_date, TODAY, EXPIRY_WINDOW_DAYS),
    ).length,
    openMaintenanceCount: maintenances.filter(
      (m) => m.building_id === buildingId && m.status !== "COMPLETED",
    ).length,
  };
}

function sumCharges(list: Charge[]) {
  let billed = 0;
  let vat = 0;
  let collected = 0;
  let outstanding = 0;
  let overdue = 0;

  for (const charge of list) {
    const status = chargeStatus(charge, allocations, TODAY);
    if (status.state === "CANCELED") continue;
    billed += charge.amount;
    vat += charge.vat_amount;
    collected += status.allocated;
    outstanding += status.balance;
    // 미수액은 납기 전후를 모두 포함하고, 연체액은 납기가 지난 것만 센다(§3.1.3).
    if (status.overdue) overdue += status.balance;
  }

  return { billed, vat, collected, outstanding, overdue };
}

// ---------------------------------------------------------------------------
// 호실
// ---------------------------------------------------------------------------

export interface UnitRow {
  unit: Unit;
  lease: Lease | null;
  tenant: Tenant | null;
  rent: ChargeStatus | null;
  fee: ChargeStatus | null;
  occupied: boolean;
}

export async function getUnitRows(buildingId: string, month: MonthString): Promise<UnitRow[]> {
  const monthCharges = chargesOf(month);

  return units
    .filter((u) => u.building_id === buildingId)
    .map((unit) => {
      const lease = leases.find((l) => l.unit_id === unit.id && l.status === "ACTIVE") ?? null;
      const tenant = lease ? (tenants.find((t) => t.id === lease.tenant_id) ?? null) : null;

      const pick = (type: "RENT" | "MAINTENANCE") => {
        if (!lease) return null;
        const charge = monthCharges.find((c) => c.lease_id === lease.id && c.type === type);
        return charge ? chargeStatus(charge, allocations, TODAY) : null;
      };

      return { unit, lease, tenant, rent: pick("RENT"), fee: pick("MAINTENANCE"), occupied: !!lease };
    })
    .sort((a, b) => a.unit.label.localeCompare(b.unit.label, "ko"));
}

/** 끝난 계약인데 돌려줄 보증금이 남은 것. 만기 목록에서 호실로 들어왔을 때 보이게 한다. */
export interface PastDeposit {
  lease: Lease;
  tenant: Tenant;
  summary: DepositSummary;
}

export interface UnitDetail extends UnitRow {
  building: Building;
  /** 현재 계약의 보증금 기록. 공실이면 null */
  deposit: DepositSummary | null;
  /** 지난 계약 중 보유 보증금이 남은 것 */
  pastDeposits: PastDeposit[];
  charges: { charge: Charge; status: ChargeStatus }[];
  pastLeases: Lease[];
  maintenances: Maintenance[];
}

export async function getUnitDetail(
  unitId: string,
  month: MonthString,
): Promise<UnitDetail | null> {
  const unit = units.find((u) => u.id === unitId);
  if (!unit) return null;
  const building = buildings.find((b) => b.id === unit.building_id);
  if (!building) return null;

  const rows = await getUnitRows(unit.building_id, month);
  const row = rows.find((r) => r.unit.id === unitId)!;

  const charges = row.lease
    ? chargesOf(month)
        .filter((c) => c.lease_id === row.lease!.id)
        .map((charge) => ({ charge, status: chargeStatus(charge, allocations, TODAY) }))
    : [];

  const pastLeases = leases.filter((l) => l.unit_id === unitId && l.status !== "ACTIVE");

  return {
    ...row,
    building,
    deposit: row.lease ? depositSummary(row.lease, depositEntries) : null,
    pastDeposits: pastLeases.flatMap((lease): PastDeposit[] => {
      const summary = depositSummary(lease, depositEntries);
      if (summary.held <= 0) return [];
      return [{ lease, tenant: tenants.find((t) => t.id === lease.tenant_id)!, summary }];
    }),
    charges,
    pastLeases,
    maintenances: maintenances.filter((m) => m.unit_id === unitId),
  };
}

// ---------------------------------------------------------------------------
// 계약 · 수납
// ---------------------------------------------------------------------------

export interface LeaseRow {
  lease: Lease;
  unit: Unit;
  building: Building;
  tenant: Tenant;
  daysToExpiry: number;
}

/** GET /leases 의 building_id, lease_type 조건과 같다. 비우면 거르지 않는다. */
export interface LeaseFilters {
  buildingId?: string;
  leaseType?: LeaseType | null;
}

export async function getLeaseRows({ buildingId, leaseType }: LeaseFilters = {}): Promise<
  LeaseRow[]
> {
  return leases
    .filter((lease) => !leaseType || lease.lease_type === leaseType)
    .map((lease) => {
      const unit = units.find((u) => u.id === lease.unit_id)!;
      const building = buildings.find((b) => b.id === unit.building_id)!;
      const tenant = tenants.find((t) => t.id === lease.tenant_id)!;
      const daysToExpiry = daysBetween(TODAY, lease.end_date);
      return { lease, unit, building, tenant, daysToExpiry };
    })
    .filter((row) => !buildingId || row.building.id === buildingId)
    .sort((a, b) => a.daysToExpiry - b.daysToExpiry);
}

/**
 * 계약 만기 목록(§3.1.6). GET /leases/expiring 과 같은 모양이다.
 * 만기가 withinDays 안인 진행 중 계약과, 끝났는데 보증금이 남은 계약. 초안은 넣지 않는다.
 */
export async function getExpiringLeases(withinDays = EXPIRY_WINDOW_DAYS): Promise<ExpiringLease[]> {
  return leases
    .filter((lease) => lease.status !== "DRAFT")
    .flatMap((lease): ExpiringLease[] => {
      const { held } = depositSummary(lease, depositEntries);
      const expiry = expiryStatus(lease.status, lease.end_date, held, TODAY, withinDays);
      if (!expiry.listed) return [];

      const unit = units.find((u) => u.id === lease.unit_id)!;
      const building = buildings.find((b) => b.id === unit.building_id)!;
      const tenant = tenants.find((t) => t.id === lease.tenant_id)!;
      return [
        {
          lease_id: lease.id,
          lease_type: lease.lease_type,
          status: lease.status,
          end_date: lease.end_date,
          days_left: expiry.daysLeft,
          deposit: lease.deposit,
          held_deposit: held,
          deposit_mismatch: held !== lease.deposit,
          deposit_outstanding: expiry.outstanding,
          unit_id: unit.id,
          unit_label: unit.label,
          building_id: building.id,
          building_name: building.name,
          tenant_id: tenant.id,
          tenant_name: tenant.name,
        },
      ];
    })
    .sort((a, b) => a.end_date.localeCompare(b.end_date));
}

export interface ChargeRow {
  charge: Charge;
  status: ChargeStatus;
  unit: Unit;
  building: Building;
  tenant: Tenant;
}

export async function getChargeRows(
  month: MonthString,
  buildingId?: string,
): Promise<ChargeRow[]> {
  return chargesOf(month)
    .map((charge) => {
      const lease = leases.find((l) => l.id === charge.lease_id)!;
      const unit = units.find((u) => u.id === lease.unit_id)!;
      const building = buildings.find((b) => b.id === unit.building_id)!;
      const tenant = tenants.find((t) => t.id === lease.tenant_id)!;
      return { charge, status: chargeStatus(charge, allocations, TODAY), unit, building, tenant };
    })
    .filter((row) => !buildingId || row.building.id === buildingId)
    .sort((a, b) => a.charge.due_date.localeCompare(b.charge.due_date));
}

export async function getReceipts(): Promise<Receipt[]> {
  return [...receipts].sort((a, b) => b.received_at.localeCompare(a.received_at));
}

export interface MaintenanceRow {
  maintenance: Maintenance;
  building: Building;
  /** null이면 건물 공용부 건이다(§5.6). */
  unit: Unit | null;
}

export async function getMaintenanceRows(buildingId?: string): Promise<MaintenanceRow[]> {
  return maintenances
    .filter((m) => !buildingId || m.building_id === buildingId)
    .map((maintenance) => ({
      maintenance,
      building: buildings.find((b) => b.id === maintenance.building_id)!,
      unit: maintenance.unit_id ? (units.find((u) => u.id === maintenance.unit_id) ?? null) : null,
    }))
    .sort((a, b) => b.maintenance.opened_at.localeCompare(a.maintenance.opened_at));
}

// ---------------------------------------------------------------------------
// 대시보드
// ---------------------------------------------------------------------------

export interface AttentionItem {
  kind: "OVERDUE" | "EXPIRING" | "MAINTENANCE";
  title: string;
  detail: string;
  href: string;
}

export interface DashboardData {
  month: MonthString;
  billed: Won;
  collected: Won;
  outstanding: Won;
  overdue: Won;
  unitCount: number;
  occupiedCount: number;
  vacantCount: number;
  expiringCount: number;
  attention: AttentionItem[];
}

export async function getDashboard(month: MonthString): Promise<DashboardData> {
  const activeLeases = leases.filter((l) => l.status === "ACTIVE");
  const occupied = new Set(activeLeases.map((l) => l.unit_id));
  const totals = sumCharges(chargesOf(month));

  const chargeRows = await getChargeRows(month);
  const expiring = await getExpiringLeases();

  const attention: AttentionItem[] = [
    ...chargeRows
      .filter((r) => r.status.overdue)
      .map((r) => ({
        kind: "OVERDUE" as const,
        title: `${r.building.name} ${r.unit.label}호 ${r.tenant.name}`,
        detail: `납기 ${r.charge.due_date} · 잔액 ${r.status.balance.toLocaleString("ko-KR")}원`,
        href: `/buildings/${r.building.id}/units/${r.unit.id}`,
      })),
    // 만기 목록과 같은 항목이다. 끝났는데 돌려줄 보증금이 남은 계약도 여기 올린다(§3.1.6).
    ...expiring.map((r) => ({
      kind: "EXPIRING" as const,
      title: `${r.building_name} ${r.unit_label}호 ${r.tenant_name}`,
      detail: expiringDetail(r),
      href: "/contracts/expiring",
    })),
    ...maintenances
      .filter((m) => m.status !== "COMPLETED")
      .map((m) => {
        const building = buildings.find((b) => b.id === m.building_id)!;
        const unit = m.unit_id ? units.find((u) => u.id === m.unit_id) : null;
        return {
          kind: "MAINTENANCE" as const,
          title: `${building.name} ${unit ? `${unit.label}호` : "공용부"}`,
          detail: m.title,
          href: `/buildings/${building.id}/maintenance`,
        };
      }),
  ];

  return {
    month,
    ...totals,
    unitCount: units.length,
    occupiedCount: occupied.size,
    vacantCount: units.length - occupied.size,
    expiringCount: activeLeases.filter((l) =>
      isExpiringSoon(l.status, l.end_date, TODAY, EXPIRY_WINDOW_DAYS),
    ).length,
    attention,
  };
}

function expiringDetail(row: ExpiringLease): string {
  if (row.deposit_outstanding) {
    return `${row.end_date} 종료 · 돌려줄 보증금 ${row.held_deposit.toLocaleString("ko-KR")}원`;
  }
  const when = row.days_left < 0 ? `${-row.days_left}일 지남` : `D-${row.days_left}`;
  return `${when} · ${row.end_date} 만료`;
}
