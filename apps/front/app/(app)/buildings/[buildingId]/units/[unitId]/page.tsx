import Link from "next/link";
import { notFound } from "next/navigation";

import { LeaseTypeBadge, MaintenanceTerm, RentTerm } from "@/components/contracts/lease-terms";
import { DepositLedger } from "@/components/deposits/deposit-ledger";
import { ChargeBadge } from "@/components/shared/charge-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  CHARGE_TYPE_LABEL,
  UNIT_NOUN,
  businessRegNo,
  daysBetween,
  fullDate,
  monthDay,
  monthLabel,
  won,
} from "@/lib/format";
import { getUnitDetail } from "@/lib/mock/api";
import { CURRENT_MONTH, TODAY } from "@/lib/mock/data";

/** 호실 상세(기획서 §5.3). 공실이면 희망 조건과 공실 기간을 보여준다. */
export default async function UnitDetailPage({
  params,
}: PageProps<"/buildings/[buildingId]/units/[unitId]">) {
  const { buildingId, unitId } = await params;
  const detail = await getUnitDetail(unitId, CURRENT_MONTH);
  if (!detail) notFound();

  const noun = UNIT_NOUN[detail.building.type];
  const { unit, lease, tenant } = detail;
  // 부가세가 붙은 청구가 하나라도 있을 때만 공급가·부가세 열을 보인다(§3.1.5).
  const showVat = detail.charges.some(({ charge }) => charge.vat_amount > 0);

  return (
    <>
      <div className="mb-4 flex items-center gap-3">
        <Button asChild size="sm" variant="ghost" className="-ml-2">
          <Link href={`/buildings/${buildingId}/units`}>← {noun} 목록</Link>
        </Button>
        <h2 className="text-lg font-semibold">
          {unit.label}
          {noun === "점포" ? "" : "호"}
        </h2>
        {!lease && (
          <Badge
            variant="outline"
            className="border-amber-600/30 bg-amber-600/10 font-normal text-amber-700 dark:text-amber-500"
          >
            공실
          </Badge>
        )}
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{noun} 정보</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-[6rem_1fr] gap-y-2 text-sm">
              <dt className="text-muted-foreground">층</dt>
              <dd>{unit.floor ?? "—"}</dd>
              <dt className="text-muted-foreground">면적</dt>
              <dd>{unit.area_m2 ? `${unit.area_m2} m²` : "—"}</dd>
              <dt className="text-muted-foreground">메모</dt>
              <dd className="text-muted-foreground">{unit.memo ?? "—"}</dd>
            </dl>
          </CardContent>
        </Card>

        {lease && tenant ? (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">현재 계약</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="grid grid-cols-[6rem_1fr] gap-y-2 text-sm">
                <dt className="text-muted-foreground">임차인</dt>
                <dd>
                  {tenant.name}
                  {tenant.phone && (
                    <span className="text-muted-foreground ml-2 text-xs">{tenant.phone}</span>
                  )}
                </dd>
                {tenant.business_name && (
                  <>
                    <dt className="text-muted-foreground">상호</dt>
                    <dd>{tenant.business_name}</dd>
                  </>
                )}
                {tenant.business_reg_no && (
                  <>
                    <dt className="text-muted-foreground">사업자번호</dt>
                    <dd className="tabular-nums">{businessRegNo(tenant.business_reg_no)}</dd>
                  </>
                )}
                <dt className="text-muted-foreground">계약 유형</dt>
                <dd>
                  <LeaseTypeBadge type={lease.lease_type} />
                </dd>
                <dt className="text-muted-foreground">계약 기간</dt>
                <dd>
                  {fullDate(lease.start_date)} ~ {fullDate(lease.end_date)}
                </dd>
                <dt className="text-muted-foreground">보증금</dt>
                <dd className="tabular-nums">{won(lease.deposit)}</dd>
                <dt className="text-muted-foreground">월세</dt>
                <dd className="tabular-nums">
                  <RentTerm lease={lease} full />
                </dd>
                <dt className="text-muted-foreground">관리비</dt>
                <dd className="tabular-nums">
                  <MaintenanceTerm lease={lease} full />
                </dd>
                <dt className="text-muted-foreground">납부일</dt>
                <dd>매월 {lease.payment_day}일</dd>
              </dl>
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">공실</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="grid grid-cols-[6rem_1fr] gap-y-2 text-sm">
                <dt className="text-muted-foreground">공실 시작</dt>
                <dd>{unit.vacancy_started_at ? fullDate(unit.vacancy_started_at) : "—"}</dd>
                <dt className="text-muted-foreground">공실 기간</dt>
                <dd>
                  {unit.vacancy_started_at
                    ? `${daysBetween(unit.vacancy_started_at, TODAY)}일`
                    : "—"}
                </dd>
                <dt className="text-muted-foreground">희망 보증금</dt>
                <dd className="tabular-nums">
                  {unit.asking_deposit ? won(unit.asking_deposit) : "—"}
                </dd>
                <dt className="text-muted-foreground">희망 월세</dt>
                <dd className="tabular-nums">{unit.asking_rent ? won(unit.asking_rent) : "—"}</dd>
                <dt className="text-muted-foreground">희망 관리비</dt>
                <dd className="tabular-nums">
                  {unit.asking_maintenance_fee ? won(unit.asking_maintenance_fee) : "—"}
                </dd>
              </dl>
              <Button size="sm" className="mt-4" disabled>
                신규 계약 등록
              </Button>
            </CardContent>
          </Card>
        )}
      </div>

      <Card className="mt-3">
        <CardHeader>
          <CardTitle className="text-base">{monthLabel(CURRENT_MONTH)} 청구</CardTitle>
        </CardHeader>
        <CardContent className="px-0 pb-0">
          {detail.charges.length === 0 ? (
            <p className="text-muted-foreground px-6 pb-6 text-sm">이 달 청구가 없습니다.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>종류</TableHead>
                  {showVat && <TableHead className="text-right">공급가</TableHead>}
                  {showVat && <TableHead className="text-right">부가세</TableHead>}
                  <TableHead className="text-right">청구액</TableHead>
                  <TableHead className="text-right">수납액</TableHead>
                  <TableHead className="text-right">잔액</TableHead>
                  <TableHead>납기</TableHead>
                  <TableHead className="w-36">상태</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {detail.charges.map(({ charge, status }) => (
                  <TableRow key={charge.id}>
                    <TableCell>
                      {CHARGE_TYPE_LABEL[charge.type]}
                      {charge.is_prorated && (
                        <Badge variant="secondary" className="ml-2 font-normal">
                          일할
                        </Badge>
                      )}
                    </TableCell>
                    {showVat && (
                      <TableCell className="text-muted-foreground text-right tabular-nums">
                        {won(charge.supply_amount)}
                      </TableCell>
                    )}
                    {showVat && (
                      <TableCell className="text-muted-foreground text-right tabular-nums">
                        {won(charge.vat_amount)}
                      </TableCell>
                    )}
                    <TableCell className="text-right tabular-nums">{won(charge.amount)}</TableCell>
                    <TableCell className="text-right tabular-nums">{won(status.allocated)}</TableCell>
                    <TableCell className="text-right tabular-nums">{won(status.balance)}</TableCell>
                    <TableCell>{monthDay(charge.due_date)}</TableCell>
                    <TableCell>
                      <ChargeBadge status={status} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {detail.deposit && <DepositLedger summary={detail.deposit} />}
      {detail.pastDeposits.map((past) => (
        <DepositLedger
          key={past.lease.id}
          summary={past.summary}
          title={`지난 계약 보증금 · ${past.tenant.name} · ${fullDate(past.lease.end_date)} 종료`}
          outstanding
        />
      ))}
    </>
  );
}
