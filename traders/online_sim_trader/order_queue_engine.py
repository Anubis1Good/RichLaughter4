import uuid
import pandas as pd
from datetime import datetime
from dataclasses import dataclass
from typing import List, Dict, Any, Optional, Tuple


@dataclass
class VirtualLimitOrder:
    order_id: str
    side: str              # 'BUY' или 'SELL'
    price: float
    total_amount: int
    remain_amount: int
    queue_ahead: float     # Сколько объёма стоит перед нами в очереди на уровне price


class VirtualOrderBookAccount:
    """
    Независимый виртуальный счёт заявок для ОДНОГО робота по ОДНОМУ тикеру.
    Заявки разных роботов полностью изолированы друг от друга.
    """

    def __init__(self, step: float, decimals: int):
        self.step = step
        self.decimals = decimals
        self.active_orders: List[VirtualLimitOrder] = []

    def get_orders_payload(self) -> Dict[str, List[Dict[str, Any]]]:
        """Возвращает структуру, совместимую с CscalpClient.get_orders()."""
        return {
            'limitOrders': [
                {
                    'orderId': o.order_id,
                    'side': o.side,
                    'price': o.price,
                    'amount': o.total_amount,
                    'remainAmount': o.remain_amount,
                    'queueAhead': o.queue_ahead,
                }
                for o in self.active_orders
                if o.remain_amount > 0
            ]
        }

    def _get_level_volume(self, glass_df: pd.DataFrame, price: float) -> float:
        """Возвращает текущий объём в стакане на уровне price."""
        if glass_df is None or glass_df.empty:
            return 0.0
        matches = glass_df.loc[(glass_df['price'] - price).abs() < (self.step * 0.25), 'amount']
        return float(matches.sum()) if not matches.empty else 0.0

    def sync_orders(
        self,
        desired_orders: List[Dict[str, Any]],
        bp: Dict[str, Any],
        glass_df: pd.DataFrame,
    ):
        """
        Декларативная синхронизация лимитных ордеров (аналог C# /sync-orders):
        - Если цена/сторона/объём не изменились — оставляем старый ордер и сохраняем его место в очереди!
        - Если price=None — ставим пассивную лимитку в край стакана (bestBid для BUY, bestAsk для SELL).
        """
        bbid = round(float(bp.get('bestBid', 0.0)), self.decimals)
        bask = round(float(bp.get('bestAsk', 0.0)), self.decimals)
        if bbid <= 0 or bask <= 0:
            return

        resolved_desired = []
        for req in desired_orders:
            side = req['side'].upper()
            amt = int(req['amount'])
            if amt <= 0:
                continue

            raw_price = req.get('price')
            if raw_price is None:
                # Пассивная лимитка в край стакана (только лимитки, без удара в рынок!)
                price = bbid if side == 'BUY' else bask
            else:
                price = round(round(float(raw_price) / self.step) * self.step, self.decimals)
                # Защита от превращения лимитки в рыночную: не пересекаем спред
                if side == 'BUY' and price >= bask:
                    price = round(bask - self.step, self.decimals)
                elif side == 'SELL' and price <= bbid:
                    price = round(bbid + self.step, self.decimals)

            resolved_desired.append({'side': side, 'amount': amt, 'price': price})

        new_active: List[VirtualLimitOrder] = []
        unmatched_existing = list(self.active_orders)

        for req in resolved_desired:
            matched_idx = None
            for idx, ex in enumerate(unmatched_existing):
                if (
                    ex.side == req['side']
                    and abs(ex.price - req['price']) < (self.step * 0.25)
                    and ex.remain_amount == req['amount']
                ):
                    matched_idx = idx
                    break

            if matched_idx is not None:
                # Ордер не изменился — сохраняем его позицию в очереди!
                new_active.append(unmatched_existing.pop(matched_idx))
            else:
                # Новый ордер (или изменилась цена/объём) — встаём в конец очереди на уровне
                vol_ahead = self._get_level_volume(glass_df, req['price'])
                print(
                    f"[{datetime.now().strftime('%H:%M:%S')}] ORDER | {req['side']} {req['amount']} "
                    f"@ {req['price']} | впереди в очереди: {vol_ahead} лотов"
                )

                new_active.append(
                    VirtualLimitOrder(
                        order_id=uuid.uuid4().hex[:12],
                        side=req['side'],
                        price=req['price'],
                        total_amount=req['amount'],
                        remain_amount=req['amount'],
                        queue_ahead=vol_ahead,
                    )
                )

        self.active_orders = new_active

    def match_with_orderbook(self, bp: Dict[str, Any]) -> List[Tuple[str, int, float]]:
        """
        Если стакан (bestBid / bestAsk) уже пересёк или встал на уровень нашей лимитной заявки,
        значит уровень гарантированно разобран — исполняем заявку по её цене до перестановки.
        """
        if not self.active_orders or not bp:
            return []

        bbid = float(bp.get('bestBid', 0.0))
        bask = float(bp.get('bestAsk', 0.0))
        if bbid <= 0 or bask <= 0:
            return []

        fills: List[Tuple[str, int, float]] = []
        for order in self.active_orders:
            if order.remain_amount <= 0:
                continue

            if order.side == 'BUY' and bask <= order.price + (self.step * 0.25):
                filled = order.remain_amount
                order.remain_amount = 0
                fills.append(('BUY', filled, order.price))
            elif order.side == 'SELL' and bbid >= order.price - (self.step * 0.25):
                filled = order.remain_amount
                order.remain_amount = 0
                fills.append(('SELL', filled, order.price))

        self.active_orders = [o for o in self.active_orders if o.remain_amount > 0]
        return fills


    def match_with_ticks(self, new_ticks_df: pd.DataFrame) -> List[Tuple[str, int, float]]:
        """
        Продвигает очередь и исполняет заявки ИСКЛЮЧИТЕЛЬНО по реальным сделкам из ленты тиков.
        Возвращает список исполнений: [(side, filled_qty, fill_price), ...].
        """
        if not self.active_orders or new_ticks_df is None or new_ticks_df.empty:
            return []

        fills: List[Tuple[str, int, float]] = []

        for _, tick in new_ticks_df.iterrows():
            t_price = float(tick['price'])
            t_vol = float(tick.get('amount', tick.get('volume', 0.0)))
            if t_vol <= 0:
                continue

            for order in self.active_orders:
                if order.remain_amount <= 0:
                    continue

                if order.side == 'BUY':
                    # 1. Пробой уровня вниз (сделка прошла строго ниже нашей лимитки) -> мгновенное исполнение
                    if t_price < order.price - (self.step * 0.25):
                        filled = order.remain_amount
                        order.remain_amount = 0
                        fills.append(('BUY', filled, order.price))
                    # 2. Сделка на нашем уровне -> сначала пропускаем очередь впереди нас
                    elif abs(t_price - order.price) <= (self.step * 0.25):
                        if order.queue_ahead >= t_vol:
                            order.queue_ahead -= t_vol
                        else:
                            avail = t_vol - order.queue_ahead
                            order.queue_ahead = 0.0
                            filled = min(order.remain_amount, int(avail))
                            if filled > 0:
                                order.remain_amount -= filled
                                fills.append(('BUY', filled, order.price))

                elif order.side == 'SELL':
                    # 1. Пробой уровня вверх (сделка прошла строго выше нашей лимитки) -> мгновенное исполнение
                    if t_price > order.price + (self.step * 0.25):
                        filled = order.remain_amount
                        order.remain_amount = 0
                        fills.append(('SELL', filled, order.price))
                    # 2. Сделка на нашем уровне -> сначала пропускаем очередь впереди нас
                    elif abs(t_price - order.price) <= (self.step * 0.25):
                        if order.queue_ahead >= t_vol:
                            order.queue_ahead -= t_vol
                        else:
                            avail = t_vol - order.queue_ahead
                            order.queue_ahead = 0.0
                            filled = min(order.remain_amount, int(avail))
                            if filled > 0:
                                order.remain_amount -= filled
                                fills.append(('SELL', filled, order.price))

        # Удаляем полностью исполненные ордера из RAM
        self.active_orders = [o for o in self.active_orders if o.remain_amount > 0]
        return fills
