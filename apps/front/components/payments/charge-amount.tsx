import { wonPlain } from "@/lib/format";
import type { Charge } from "@/lib/types";

/**
 * 청구액 칸. 금액은 부가세 포함 합계이고, 부가세가 있으면 그 안의 부가세액을 아래에 적는다(§3.1.5).
 * 잔액·부분 납부는 합계 기준이라, 공급가만 들어오면 부가세만큼 잔액이 남는다.
 */
export function ChargeAmount({ charge }: { charge: Charge }) {
  return (
    <>
      {wonPlain(charge.amount)}
      {charge.vat_amount > 0 && (
        <span className="text-muted-foreground block text-[11px]">
          부가세 {wonPlain(charge.vat_amount)} 포함
        </span>
      )}
    </>
  );
}
