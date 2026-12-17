# 결제 완료 웹훅 오탐 수정 실행 결과 (2026-12-17)

`docs/plans/webhook-done-advanced-order.md`(삭제)를 실행했다.

## 계기

운영 incident `f8e0aeee-bc26-4ff7-939c-15f8583cbfcc`(2026-12-17 09:50 KST, `webhook_done_mixed_state`).
결제가 확정된 repair 주문이 고객 송장 등록으로 `발송중`이 된 뒤에 Toss `DONE` 웹훅이 왔다. 키·orderId·금액(36,500원)은
모두 일치했다. 그런데 "이미 결제됨" 판정이 결제 직후 상태(`_post_status`)와 정확히 같은지만 봐서 `mixed_state`가 열렸다.
재확인도 같은 판정에 막혀 닫을 수 없었다.

## 바꾼 것

- `apps/api/src/api/domains/payments/service.py`의 `_payment_applied()`로 "결제 반영 상태" 판정을 하나로 모았다.
  - 판정: `{대기중,결제중,취소,실패}`가 아니고, `paid_at`이 있거나 결제 직후 상태인 주문.
  - 결제 직후 상태 조건은 기존 판정이다. `paid_at`이 없는 이관 주문의 동작을 유지하려고 남겼다. 플랜에 없던 보강이다.
  - 적용한 곳: 웹훅 `DONE`, `reconcile_confirmed_payment`, `confirmed_payment_is_consistent`(incident 재확인과 해결 판정).
- `_confirm`의 경합 양보 판정(`status == post_map`)은 바꾸지 않았다. 앞단의 `paid_at` 사전체크가 이미 막기 때문이다.
- `docs/api-spec/money.md` §5-6과 §9 웹훅 문단을 갱신했다.
- `apps/api/tests/test_payments.py`에 테스트 3개를 추가했다.
  - 결제 뒤 진행한 주문(repair 발송중·sale 배송중)에 온 `DONE`은 ACK된다.
  - 취소된 결제 주문에 온 `DONE`은 여전히 `mixed_state`로 남는다.
  - 기존 오탐 incident는 재확인 뒤 해결된다.

## 검증

`test_payments.py`(33개)·`test_admin_phase_d.py`·`test_admin_hardening.py` 통과, ruff·pyright 통과.

## 남은 확인

- 배포 뒤 admin에서 incident `f8e0aeee-…`를 재확인하고 해결 처리한다.
