import json
import re
import requests
from typing import Dict, Any, Optional
from traders.cscalp_sdk_trader.sgs import pc_groups
from traders.online_sim_trader.sim_sgs import sim_pc_groups as pc_groups
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)



def get_moex_lot_info(ticker: str) -> Dict[str, Any]:
    """
    Получает актуальную цену и размер лота (LOTSIZE) строго из API Московской биржи (TQBR).
    Без заглушек и справочников по умолчанию.
    """
    clean_ticker = re.sub(r'\d+$', '', ticker).upper()
    host = ".".join(["iss", "moex", "com"])
    path = "/".join([
        "iss", "engines", "stock", "markets", "shares",
        "boards", "TQBR", "securities", f"{clean_ticker}.json"
    ])
    url = f"https://{host}/{path}"


    params = {
        'iss.meta': 'off',
        'iss.only': 'securities,marketdata',
        'securities.columns': 'SECID,LOTSIZE,PREVPRICE',
        'marketdata.columns': 'SECID,LAST,LCURRENTPRICE',
    }

    response = requests.get(url, params=params, timeout=10, verify=False)
    response.raise_for_status()
    data = response.json()

    sec_rows = data.get('securities', {}).get('data', [])
    if not sec_rows:
        raise ValueError(f"Тикер '{clean_ticker}' не найден на доске TQBR MOEX.")

    sec_cols = data['securities']['columns']
    first_sec_row = next(iter(sec_rows))
    sec_map = dict(zip(sec_cols, first_sec_row))


    raw_lot = sec_map.get('LOTSIZE')
    if raw_lot is None or int(raw_lot) <= 0:
        raise ValueError(f"API MOEX не вернул корректный LOTSIZE для '{clean_ticker}': {raw_lot}")
    lot_size = int(raw_lot)

    price = 0.0
    mkt_rows = data.get('marketdata', {}).get('data', [])
    if mkt_rows:
        mkt_cols = data['marketdata']['columns']
        first_mkt_row = next(iter(mkt_rows))
        mkt_map = dict(zip(mkt_cols, first_mkt_row))
        price = float(mkt_map.get('LAST') or mkt_map.get('LCURRENTPRICE') or 0.0)


    if price <= 0:
        price = float(sec_map.get('PREVPRICE') or 0.0)

    if price <= 0:
        raise ValueError(f"API MOEX не вернул актуальную цену для '{clean_ticker}'.")

    return {
        'ticker': clean_ticker,
        'price': price,
        'lot_size': lot_size,
        'lot_cost': round(price * lot_size, 6),
    }


def calculate_pc_groups_lots(
    groups: Dict[str, Any],
    budget_rub: float,
    pc_filter: Optional[str] = None,
    output_json_path: Optional[str] = None,
    detailed: bool = False,
) -> str:
    """
    Рассчитывает рекомендуемое количество лотов для структуры pc_groups на сумму budget_rub.
    Если budget_rub // lot_cost == 0, ставит 1.
    pc_filter: если указано имя ПК (например, 'MAIN_PC'), считает только его; иначе — все ПК.
    """
    if not groups:
        raise ValueError("Передан пустой словарь pc_groups.")
    if budget_rub <= 0:
        raise ValueError(f"Сумма budget_rub должна быть больше 0, получено: {budget_rub}")

    target_pcs = {pc_filter: groups[pc_filter]} if pc_filter else groups
    cache: Dict[str, Dict[str, Any]] = {}
    result: Dict[str, Any] = {}

    for pc_name, exchanges in target_pcs.items():
        result[pc_name] = {}
        for exchange_key, tickers_dict in exchanges.items():
            result[pc_name][exchange_key] = {}
            for ticker_key, cfg in tickers_dict.items():
                clean_ticker = re.sub(r'\d+$', '', str(ticker_key)).upper()
                if clean_ticker not in cache:
                    cache[clean_ticker] = get_moex_lot_info(clean_ticker)

                info = cache[clean_ticker]
                raw_lots = int(budget_rub // info['lot_cost'])
                rec_lots = max(1, raw_lots)

                if detailed:
                    tf = cfg if isinstance(cfg, (list, tuple)) and len(cfg) > 1 else None
                    result[pc_name][exchange_key][ticker_key] = {
                        'ticker': info['ticker'],
                        'price': info['price'],
                        'lot_size': info['lot_size'],
                        'lot_cost': info['lot_cost'],
                        'lots': rec_lots,
                        'tf': tf,
                        'total_cost': round(rec_lots * info['lot_cost'], 2),
                    }
                else:
                    result[pc_name][exchange_key][ticker_key] = rec_lots

    json_str = json.dumps(result, ensure_ascii=False, indent=4)

    if output_json_path:
        with open(output_json_path, 'w', encoding='utf-8') as f:
            f.write(json_str)

    return json_str


if __name__ == '__main__':
    BUDGET_RUB = 500.0

    # Расчёт по всем ПК из sgs.py (или укажи pc_filter='MAIN_PC')
    compact_json = calculate_pc_groups_lots(
        groups=pc_groups,
        budget_rub=BUDGET_RUB,
        pc_filter=None,
        output_json_path='sgs_lots.json',
        detailed=False,
    )
    print(compact_json)
